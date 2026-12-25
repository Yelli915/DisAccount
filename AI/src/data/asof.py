"""기준일까지 알 수 있었던 거래와 신고만 돌려주는 조회 함수.

모든 함수는 기준일(as_of)을 필수로 받으며, 기준일 당일의 거래와 신고를 포함한다.
특징 코드는 원본 테이블을 직접 읽지 않고 이 함수들을 거친다.
"""

from datetime import date, datetime, timedelta

import duckdb


def _check_date(as_of: date) -> None:
    # datetime은 date의 하위 자료형이라 따로 막는다. 하루의 중간을 기준으로 삼지 않기 위해서다.
    if isinstance(as_of, datetime) or not isinstance(as_of, date):
        raise TypeError("as_of는 datetime.date여야 합니다.")


def get_transactions_as_of(con: duckdb.DuckDBPyConnection, as_of: date) -> duckdb.DuckDBPyRelation:
    """기준일 마감까지의 거래를 (시각, 거래 ID) 순으로 돌려준다."""
    _check_date(as_of)
    return con.sql(
        """
        SELECT transaction_id, timestamp, src_id, dst_id,
               amount_paid, payment_currency, amount_received, receiving_currency, payment_format
        FROM transactions
        WHERE timestamp < $end
        ORDER BY timestamp, transaction_id
        """,
        params={"end": datetime.combine(as_of + timedelta(days=1), datetime.min.time())},
    )


def get_reports_as_of(
    con: duckdb.DuckDBPyConnection, as_of: date, *, scenario: str, seed: int
) -> duckdb.DuckDBPyRelation:
    """기준일까지 접수된 모의 신고를 돌려준다. 이후의 신고는 존재 여부도 드러내지 않는다."""
    _check_date(as_of)
    return con.sql(
        """
        SELECT account_id, report_date
        FROM simulated_reports
        WHERE scenario = $scenario AND seed = $seed AND report_date <= $as_of
        ORDER BY account_id
        """,
        params={"scenario": scenario, "seed": seed, "as_of": as_of},
    )


def get_accounts_as_of(con: duckdb.DuckDBPyConnection, as_of: date) -> duckdb.DuckDBPyRelation:
    """기준일까지 한 번 이상 거래한 계좌와 최초 관측일을 돌려준다."""
    _check_date(as_of)
    return con.sql(
        """
        SELECT account_id, CAST(min(timestamp) AS DATE) AS first_seen_date
        FROM (
            SELECT src_id AS account_id, timestamp FROM transactions WHERE timestamp < $end
            UNION ALL
            SELECT dst_id AS account_id, timestamp FROM transactions WHERE timestamp < $end
        )
        GROUP BY account_id
        ORDER BY account_id
        """,
        params={"end": datetime.combine(as_of + timedelta(days=1), datetime.min.time())},
    )


def get_candidates_as_of(
    con: duckdb.DuckDBPyConnection, as_of: date, *, scenario: str, seed: int
) -> list[int]:
    """기준일까지 관측됐고 아직 신고되지 않은 계좌 ID를 돌려준다 (트랙 B의 평가 후보)."""
    observed = {row[0] for row in get_accounts_as_of(con, as_of).fetchall()}
    reports = get_reports_as_of(con, as_of, scenario=scenario, seed=seed)
    reported = {row[0] for row in reports.fetchall()}
    return sorted(observed - reported)
