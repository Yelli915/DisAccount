"""IBM AML 거래 CSV를 Parquet로 적재한다.

- 거래와 세탁 여부를 다른 폴더에 저장해 특징 코드가 정답을 읽지 못하게 한다.
- 적재한 파일을 다시 읽어 원본과 건수·통화별 합계를 대조하고, 다르면 실패한다.
"""

import json
import shutil
import time
from pathlib import Path

import duckdb

# 원본에는 Account라는 컬럼이 두 번 나오므로 이름이 아니라 순서로 읽는다.
HEADER = [
    "Timestamp",
    "From Bank",
    "Account",
    "To Bank",
    "Account",
    "Amount Received",
    "Receiving Currency",
    "Amount Paid",
    "Payment Currency",
    "Payment Format",
    "Is Laundering",
]
COLUMNS = [
    "ts",
    "from_bank",
    "from_account",
    "to_bank",
    "to_account",
    "amount_received",
    "receiving_currency",
    "amount_paid",
    "payment_currency",
    "payment_format",
    "is_laundering",
]
AMOUNT = "DECIMAL(24, 6)"


class IngestError(Exception):
    """원본이 예상과 다르거나 적재 결과가 원본과 맞지 않는다."""


def dataset_paths(data_dir: Path, name: str) -> dict[str, Path]:
    return {
        "processed": data_dir / "processed" / name,
        "ground_truth": data_dir / "ground_truth" / name,
    }


def open_dataset(data_dir: Path, name: str) -> duckdb.DuckDBPyConnection:
    """적재한 거래와 계좌를 기준일 조회 함수가 읽을 수 있게 연다. 세탁 여부는 연결하지 않는다."""
    processed = dataset_paths(data_dir, name)["processed"]
    con = duckdb.connect()
    con.from_parquet(
        str(processed / "transactions" / "**" / "*.parquet"), hive_partitioning=True
    ).create_view("transactions")
    con.from_parquet(str(processed / "accounts.parquet")).create_view("accounts")
    return con


def ingest(
    csv_path: Path, data_dir: Path, name: str, *, memory_limit: str = "4GB", overwrite: bool = False
) -> dict:
    """CSV를 적재하고 검증 결과를 돌려준다."""
    started = time.perf_counter()
    _check_header(csv_path)

    paths = dataset_paths(data_dir, name)
    existing = [p for p in paths.values() if p.exists()]
    if existing and not overwrite:
        raise IngestError(
            f"이미 적재된 데이터가 있습니다: {existing[0]} (다시 만들려면 --overwrite)"
        )

    work = data_dir / f".ingest_{name}"
    shutil.rmtree(work, ignore_errors=True)
    staged = dataset_paths(work, name)
    for path in staged.values():
        path.mkdir(parents=True)

    try:
        con = duckdb.connect(str(work / "work.duckdb"))
        try:
            con.execute(f"SET memory_limit = '{memory_limit}'")
            _load_raw(con, csv_path)
            _check_raw(con)
            _write(con, staged)
            checks = _compare(con, staged)
            report = {
                "dataset": name,
                "source": csv_path.name,
                "checks": checks,
                "quality": _quality(con),
                "daily": _daily(con),
            }
        finally:
            con.close()

        # 검증을 통과한 뒤에만 기존 결과를 바꾼다.
        for key, path in paths.items():
            shutil.rmtree(path, ignore_errors=True)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(staged[key], path)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    report["parquet_mb"] = round(
        sum(f.stat().st_size for p in paths.values() for f in p.rglob("*.parquet")) / 1e6, 1
    )
    report["seconds"] = round(time.perf_counter() - started, 1)
    (paths["processed"] / "ingest_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    return report


def _check_header(csv_path: Path) -> None:
    with open(csv_path, encoding="utf-8-sig") as f:
        header = f.readline().strip().split(",")
    if header != HEADER:
        raise IngestError(f"컬럼이 예상과 다릅니다: {header}")


def _load_raw(con: duckdb.DuckDBPyConnection, csv_path: Path) -> None:
    # 은행 코드의 앞자리 0과 금액 자릿수를 지키기 위해 모두 문자열로 읽는다.
    columns = ", ".join(f"'{c}': 'VARCHAR'" for c in COLUMNS)
    con.execute(
        f"""
        CREATE TABLE raw AS
        SELECT row_number() OVER () AS transaction_id, *
        FROM read_csv(?, header = true, auto_detect = false, delim = ',', quote = '"',
                      columns = {{{columns}}})
        """,
        [str(csv_path)],
    )


def _check_raw(con: duckdb.DuckDBPyConnection) -> None:
    missing = " OR ".join(f"{c} IS NULL OR trim({c}) = ''" for c in COLUMNS)
    problems = {
        "결측값": missing,
        "시각 형식": "try_strptime(ts, '%Y/%m/%d %H:%M') IS NULL",
        "세탁 여부 값": "is_laundering NOT IN ('0', '1')",
        # 소수 6자리보다 정밀한 금액이 있으면 반올림되므로 막는다.
        "금액 형식": " OR ".join(
            f"NOT regexp_full_match({c}, '-?[0-9]{{1,18}}([.][0-9]{{1,6}}0*)?')"
            for c in ("amount_paid", "amount_received")
        ),
    }
    if con.sql("SELECT count(*) FROM raw").fetchall()[0][0] == 0:
        raise IngestError("거래가 한 건도 없습니다.")
    for label, condition in problems.items():
        count, first = con.sql(
            f"SELECT count(*), min(transaction_id) FROM raw WHERE {condition}"
        ).fetchall()[0]
        if count:
            raise IngestError(f"{label} 오류 {count}건 (첫 거래: {first}번째 행)")


def _write(con: duckdb.DuckDBPyConnection, staged: dict[str, Path]) -> None:
    # 같은 원본이면 항상 같은 계좌 ID가 나오도록 account_key 순서로 번호를 붙인다.
    con.execute(
        """
        CREATE TABLE accounts AS
        SELECT CAST(row_number() OVER (ORDER BY account_key) AS INTEGER) AS account_id,
               account_key,
               min(CAST(strptime(ts, '%Y/%m/%d %H:%M') AS DATE)) AS first_seen_date
        FROM (
            SELECT from_bank || '_' || from_account AS account_key, ts FROM raw
            UNION ALL
            SELECT to_bank || '_' || to_account, ts FROM raw
        )
        GROUP BY account_key
        """
    )
    con.execute(
        f"""
        CREATE VIEW typed AS
        SELECT r.transaction_id,
               strptime(r.ts, '%Y/%m/%d %H:%M') AS timestamp,
               CAST(strptime(r.ts, '%Y/%m/%d %H:%M') AS DATE) AS transaction_date,
               s.account_id AS src_id,
               d.account_id AS dst_id,
               CAST(r.amount_paid AS {AMOUNT}) AS amount_paid,
               r.payment_currency,
               CAST(r.amount_received AS {AMOUNT}) AS amount_received,
               r.receiving_currency,
               r.payment_format,
               r.is_laundering = '1' AS is_laundering
        FROM raw r
        JOIN accounts s ON s.account_key = r.from_bank || '_' || r.from_account
        JOIN accounts d ON d.account_key = r.to_bank || '_' || r.to_account
        """
    )
    processed, ground_truth = staged["processed"], staged["ground_truth"]
    _copy(con, "SELECT * FROM accounts ORDER BY account_id", processed / "accounts.parquet")
    _copy(
        con,
        "SELECT * EXCLUDE (is_laundering) FROM typed ORDER BY timestamp, transaction_id",
        processed / "transactions",
        ", PARTITION_BY (transaction_date)",
    )
    _copy(
        con,
        "SELECT transaction_id, is_laundering FROM typed ORDER BY transaction_id",
        ground_truth / "transaction_labels.parquet",
    )


def _copy(con: duckdb.DuckDBPyConnection, query: str, target: Path, options: str = "") -> None:
    path = str(target).replace("'", "''")
    con.execute(f"COPY ({query}) TO '{path}' (FORMAT parquet, COMPRESSION zstd{options})")


def _compare(con: duckdb.DuckDBPyConnection, staged: dict[str, Path]) -> dict:
    """저장한 Parquet를 다시 읽어 원본 문자열에서 바로 계산한 값과 대조한다."""
    saved = con.from_parquet(
        str(staged["processed"] / "transactions" / "**" / "*.parquet"), hive_partitioning=True
    )
    saved.create_view("saved")
    con.from_parquet(str(staged["ground_truth"] / "transaction_labels.parquet")).create_view(
        "saved_labels"
    )

    def rows(query: str) -> list[tuple]:
        return con.sql(query).fetchall()

    def sums(table: str, amount: str, currency: str) -> list[tuple]:
        return rows(
            f"""
            SELECT {currency}, count(*), CAST(sum(CAST({amount} AS DECIMAL(38, 6))) AS VARCHAR)
            FROM {table} GROUP BY 1 ORDER BY 1
            """
        )

    pairs = {
        "거래 건수": (
            rows("SELECT count(*) FROM raw"),
            rows("SELECT count(DISTINCT transaction_id) FROM saved"),
        ),
        "날짜별 건수": (
            rows("SELECT replace(ts[1:10], '/', '-'), count(*) FROM raw GROUP BY 1 ORDER BY 1"),
            rows("SELECT transaction_date::VARCHAR, count(*) FROM saved GROUP BY 1 ORDER BY 1"),
        ),
        "통화별 지급 합계": (
            sums("raw", "amount_paid", "payment_currency"),
            sums("saved", "amount_paid", "payment_currency"),
        ),
        "통화별 수취 합계": (
            sums("raw", "amount_received", "receiving_currency"),
            sums("saved", "amount_received", "receiving_currency"),
        ),
        "세탁 거래": (
            rows("SELECT transaction_id FROM raw WHERE is_laundering = '1' ORDER BY 1"),
            rows("SELECT transaction_id FROM saved_labels WHERE is_laundering ORDER BY 1"),
        ),
        "라벨 건수": (
            rows("SELECT count(*) FROM raw"),
            rows("SELECT count(*) FROM saved_labels JOIN saved USING (transaction_id)"),
        ),
    }
    failed = [label for label, (raw, loaded) in pairs.items() if raw != loaded]
    if "is_laundering" in saved.columns:
        failed.append("거래 파일에 세탁 여부 포함")
    if failed:
        raise IngestError(f"원본과 적재본이 다릅니다: {', '.join(failed)}")
    return dict.fromkeys(pairs, "일치")


def _quality(con: duckdb.DuckDBPyConnection) -> dict:
    result = con.sql(
        """
        SELECT count(*) AS transactions,
               count(*) FILTER (is_laundering) AS laundering_transactions,
               min(timestamp) AS first_timestamp,
               max(timestamp) AS last_timestamp,
               count(*) FILTER (src_id = dst_id) AS self_transactions,
               count(*) FILTER (amount_paid <= 0 OR amount_received <= 0) AS non_positive_amounts,
               count(*) FILTER (payment_currency <> receiving_currency) AS cross_currency
        FROM typed
        """
    )
    quality = dict(zip(result.columns, result.fetchall()[0], strict=True))
    quality["accounts"] = con.sql("SELECT count(*) FROM accounts").fetchall()[0][0]
    quality["repeated_rows"] = con.sql(
        f"SELECT coalesce(sum(n - 1), 0)::BIGINT FROM "
        f"(SELECT count(*) AS n FROM raw GROUP BY {', '.join(COLUMNS)})"
    ).fetchall()[0][0]
    # 계좌번호가 같고 은행이 다른 경우. 계좌번호만 쓰면 서로 섞인다.
    quality["account_numbers_in_many_banks"] = con.sql(
        """
        SELECT count(*) FROM (
            SELECT split_part(account_key, '_', 2) FROM accounts GROUP BY 1 HAVING count(*) > 1
        )
        """
    ).fetchall()[0][0]
    # 001과 1처럼 앞자리 0만 다른 은행 코드. 0이 아니면 같은 은행인지 확인해야 한다.
    quality["bank_codes_differing_by_zeros"] = con.sql(
        """
        SELECT count(*) FROM (
            SELECT ltrim(split_part(account_key, '_', 1), '0') FROM accounts
            GROUP BY 1 HAVING count(DISTINCT split_part(account_key, '_', 1)) > 1
        )
        """
    ).fetchall()[0][0]
    quality["payment_currencies"] = dict(
        con.sql("SELECT payment_currency, count(*) FROM raw GROUP BY 1 ORDER BY 2 DESC").fetchall()
    )
    quality["payment_formats"] = dict(
        con.sql("SELECT payment_format, count(*) FROM raw GROUP BY 1 ORDER BY 2 DESC").fetchall()
    )
    return quality


def _daily(con: duckdb.DuckDBPyConnection) -> list[dict]:
    result = con.sql(
        """
        SELECT transaction_date AS date, count(*) AS transactions,
               count(*) FILTER (is_laundering) AS laundering
        FROM typed GROUP BY 1 ORDER BY 1
        """
    )
    return [dict(zip(result.columns, row, strict=True)) for row in result.fetchall()]
