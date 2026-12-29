"""거래를 계좌·일·통화, 계좌 쌍·일·통화 단위로 집계한다.

- 출금은 지급 통화와 지급 금액, 입금은 수취 통화와 수취 금액으로 센다.
- 통화가 다른 금액은 더하지 않는다.
- 자기 자신에게 보낸 거래는 입출금에 넣지 않고 self_count, self_amount로 따로 센다.
- 하루가 한 행의 최소 단위이므로 기준일까지의 행만 읽으면 미래 거래가 섞이지 않는다.
"""

import json
import shutil
import time
from pathlib import Path

import duckdb
from src.data.ingest import dataset_paths, open_dataset

TABLES = ("account_daily_stats", "graph_daily_edges")


class DailyError(Exception):
    """집계 결과가 거래와 맞지 않는다."""


def create_daily_tables(con: duckdb.DuckDBPyConnection) -> None:
    """transactions로 두 집계 테이블을 만든다."""
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE account_daily_stats AS
        WITH sides AS (
            SELECT src_id AS account_id, CAST(timestamp AS DATE) AS date,
                   payment_currency AS currency, amount_paid AS amount,
                   CASE WHEN src_id = dst_id THEN 'self' ELSE 'out' END AS side
            FROM transactions
            UNION ALL
            SELECT dst_id, CAST(timestamp AS DATE), receiving_currency, amount_received, 'in'
            FROM transactions WHERE src_id <> dst_id
        )
        SELECT account_id, date, currency,
               CAST(count(*) FILTER (side = 'in') AS INTEGER) AS in_count,
               CAST(count(*) FILTER (side = 'out') AS INTEGER) AS out_count,
               CAST(count(*) FILTER (side = 'self') AS INTEGER) AS self_count,
               coalesce(sum(amount) FILTER (side = 'in'), 0) AS in_amount,
               coalesce(sum(amount) FILTER (side = 'out'), 0) AS out_amount,
               coalesce(sum(amount) FILTER (side = 'self'), 0) AS self_amount
        FROM sides
        GROUP BY ALL
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE graph_daily_edges AS
        SELECT CAST(timestamp AS DATE) AS date, src_id, dst_id, payment_currency AS currency,
               CAST(count(*) AS INTEGER) AS tx_count,
               sum(amount_paid) AS amount
        FROM transactions
        WHERE src_id <> dst_id
        GROUP BY ALL
        """
    )


def check_daily_tables(
    con: duckdb.DuckDBPyConnection,
    stats: str = "account_daily_stats",
    edges: str = "graph_daily_edges",
) -> dict[str, str]:
    """집계를 다시 더해 거래에서 바로 계산한 건수·금액과 날짜·통화별로 대조한다."""

    def from_transactions(currency: str, amount: str, where: str) -> list[tuple]:
        return con.sql(
            f"""
            SELECT CAST(timestamp AS DATE), {currency}, count(*), CAST(sum({amount}) AS VARCHAR)
            FROM transactions WHERE {where} GROUP BY 1, 2 ORDER BY 1, 2
            """
        ).fetchall()

    def from_daily(table: str, count: str, amount: str) -> list[tuple]:
        return con.sql(
            f"""
            SELECT date, currency, sum({count})::BIGINT, CAST(sum({amount}) AS VARCHAR)
            FROM {table} WHERE {count} > 0 GROUP BY 1, 2 ORDER BY 1, 2
            """
        ).fetchall()

    paid = ("payment_currency", "amount_paid")
    received = ("receiving_currency", "amount_received")
    pairs = {
        "출금": (
            from_transactions(*paid, "src_id <> dst_id"),
            from_daily(stats, "out_count", "out_amount"),
        ),
        "입금": (
            from_transactions(*received, "src_id <> dst_id"),
            from_daily(stats, "in_count", "in_amount"),
        ),
        "자기 거래": (
            from_transactions(*paid, "src_id = dst_id"),
            from_daily(stats, "self_count", "self_amount"),
        ),
        "거래 관계": (
            from_transactions(*paid, "src_id <> dst_id"),
            from_daily(edges, "tx_count", "amount"),
        ),
    }
    failed = [label for label, (expected, actual) in pairs.items() if expected != actual]
    # 전체 합계가 같아도 계좌가 뒤바뀔 수 있어 계좌별 건수도 대조한다.
    wrong_accounts = con.sql(
        f"""
        WITH expected AS (
            SELECT account_id, sum(i) AS i, sum(o) AS o, sum(s) AS s FROM (
                SELECT dst_id AS account_id, 1 AS i, 0 AS o, 0 AS s
                FROM transactions WHERE src_id <> dst_id
                UNION ALL
                SELECT src_id, 0, 1, 0 FROM transactions WHERE src_id <> dst_id
                UNION ALL
                SELECT src_id, 0, 0, 1 FROM transactions WHERE src_id = dst_id
            ) GROUP BY 1
        ),
        actual AS (
            SELECT account_id, sum(in_count) AS i, sum(out_count) AS o, sum(self_count) AS s
            FROM {stats} GROUP BY 1
        )
        SELECT count(*) FROM expected e FULL JOIN actual a USING (account_id)
        WHERE (e.i, e.o, e.s) IS DISTINCT FROM (a.i, a.o, a.s)
        """
    ).fetchall()[0][0]
    if wrong_accounts:
        failed.append(f"계좌별 건수({wrong_accounts}개 계좌)")
    if failed:
        raise DailyError(f"거래와 집계가 다릅니다: {', '.join(failed)}")
    return dict.fromkeys([*pairs, "계좌별 건수"], "일치")


def build_daily(data_dir: Path, name: str, *, memory_limit: str = "4GB") -> dict:
    """집계를 만들어 저장하고, 저장한 파일을 거래와 대조한 결과를 돌려준다."""
    started = time.perf_counter()
    processed = dataset_paths(data_dir, name)["processed"]
    work = data_dir / f".daily_{name}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        con = open_dataset(data_dir, name)
        try:
            con.execute(f"SET memory_limit = '{memory_limit}'")
            con.execute(f"SET temp_directory = '{_quoted(work / 'tmp')}'")
            create_daily_tables(con)
            rows = {}
            for table in TABLES:
                con.execute(
                    f"COPY (SELECT * FROM temp.{table} ORDER BY ALL) TO '{_quoted(work / table)}' "
                    "(FORMAT parquet, COMPRESSION zstd, PARTITION_BY (date))"
                )
                saved = con.from_parquet(_pattern(work / table), hive_partitioning=True)
                saved.create_view(f"saved_{table}")
                rows[table] = con.sql(f"SELECT count(*) FROM saved_{table}").fetchall()[0][0]
            checks = check_daily_tables(con, *(f"saved_{table}" for table in TABLES))
        finally:
            con.close()
        # 대조를 통과한 뒤에만 기존 집계를 바꾼다.
        for table in TABLES:
            shutil.rmtree(processed / table, ignore_errors=True)
            shutil.move(work / table, processed / table)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    report = {
        "dataset": name,
        "checks": checks,
        "rows": rows,
        "parquet_mb": round(
            sum(f.stat().st_size for t in TABLES for f in (processed / t).rglob("*.parquet")) / 1e6,
            1,
        ),
        "seconds": round(time.perf_counter() - started, 1),
    }
    (processed / "daily_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def attach_daily(con: duckdb.DuckDBPyConnection, data_dir: Path, name: str) -> None:
    """저장한 집계를 기준일 조회 함수가 읽을 수 있게 연결한다."""
    processed = dataset_paths(data_dir, name)["processed"]
    for table in TABLES:
        con.from_parquet(_pattern(processed / table), hive_partitioning=True).create_view(table)


def _pattern(folder: Path) -> str:
    return str(folder / "**" / "*.parquet")


def _quoted(path: Path) -> str:
    return str(path).replace("'", "''")
