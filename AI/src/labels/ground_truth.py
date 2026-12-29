"""거래별 세탁 여부로 계좌 정답을 만든다. 규칙은 docs/label_definition.md를 따른다.

전체 기간의 세탁 정보를 쓰므로 특징 코드에서 불러오면 안 된다.
"""

from pathlib import Path

import duckdb
from src.data.ingest import dataset_paths


def attach_labels(con: duckdb.DuckDBPyConnection, data_dir: Path, name: str) -> None:
    """정답 생성과 탐색에서만 세탁 여부를 연결한다."""
    path = dataset_paths(data_dir, name)["ground_truth"] / "transaction_labels.parquet"
    con.from_parquet(str(path)).create_view("transaction_labels")


def create_ground_truth(con: duckdb.DuckDBPyConnection) -> None:
    """transactions, accounts, transaction_labels로 ground_truth 테이블을 만든다."""
    con.execute(
        """
        CREATE TABLE ground_truth AS
        WITH illicit AS (
            SELECT t.src_id, t.dst_id, t.timestamp
            FROM transactions t JOIN transaction_labels l USING (transaction_id)
            WHERE l.is_laundering
        ),
        ins AS (
            SELECT dst_id AS account_id, min(timestamp) AS first_in, count(*) AS n
            FROM illicit WHERE src_id <> dst_id GROUP BY 1
        ),
        outs AS (
            SELECT src_id AS account_id, count(*) AS n
            FROM illicit WHERE src_id <> dst_id GROUP BY 1
        ),
        out_after_in AS (
            SELECT i.src_id AS account_id, min(i.timestamp) AS first_out
            FROM illicit i JOIN ins ON ins.account_id = i.src_id
            WHERE i.src_id <> i.dst_id AND i.timestamp > ins.first_in
            GROUP BY 1
        ),
        self_only AS (SELECT DISTINCT src_id AS account_id FROM illicit WHERE src_id = dst_id)
        SELECT a.account_id,
               CAST(o.first_out IS NOT NULL AS TINYINT) AS true_label,
               CASE
                   WHEN o.first_out IS NOT NULL THEN 'middle'
                   WHEN ins.n > 0 AND outs.n > 0 THEN 'ambiguous'
                   WHEN ins.n > 0 THEN 'sink'
                   WHEN outs.n > 0 THEN 'source'
                   WHEN s.account_id IS NOT NULL THEN 'ambiguous'
                   ELSE 'normal'
               END AS account_role,
               ins.first_in AS first_illicit_in_time,
               o.first_out AS first_illicit_out_after_in,
               CASE WHEN o.first_out IS NOT NULL
                    THEN CAST(ins.first_in AS DATE) END AS activity_start_date,
               CAST(o.first_out AS DATE) AS qualification_date,
               CAST(coalesce(ins.n, 0) AS INTEGER) AS illicit_in_count,
               CAST(coalesce(outs.n, 0) AS INTEGER) AS illicit_out_count
        FROM accounts a
        LEFT JOIN ins USING (account_id)
        LEFT JOIN outs USING (account_id)
        LEFT JOIN out_after_in o USING (account_id)
        LEFT JOIN self_only s USING (account_id)
        ORDER BY a.account_id
        """
    )


def save_ground_truth(con: duckdb.DuckDBPyConnection, data_dir: Path, name: str) -> Path:
    path = dataset_paths(data_dir, name)["ground_truth"] / "ground_truth.parquet"
    con.table("ground_truth").order("account_id").write_parquet(str(path), compression="zstd")
    return path
