"""분할 날짜와 특징 설계를 정하기 위한 데이터 탐색.

세탁 여부와 전체 기간의 정답을 쓴다. 결과는 설계 판단에만 쓰고 특징으로 쓰지 않는다.
필요한 테이블: transactions, accounts, transaction_labels, ground_truth
"""

import duckdb


def _rows(con: duckdb.DuckDBPyConnection, query: str) -> list[dict]:
    result = con.sql(query)
    columns = result.columns
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def account_roles(con) -> list[dict]:
    return _rows(
        con,
        "SELECT account_role, count(*) AS accounts FROM ground_truth GROUP BY 1 ORDER BY 2 DESC",
    )


def positives_by_date(con) -> list[dict]:
    """날짜별 관측 계좌, 그날까지 활동을 시작한 양성, 정답이 확정된 양성."""
    return _rows(
        con,
        """
        WITH days AS (SELECT DISTINCT transaction_date AS d FROM transactions)
        SELECT d AS date,
               (SELECT count(*) FROM accounts WHERE first_seen_date <= d) AS observed_accounts,
               (SELECT count(*) FROM ground_truth WHERE activity_start_date = d) AS started,
               (SELECT count(*) FROM ground_truth WHERE activity_start_date <= d) AS positives,
               (SELECT count(*) FROM ground_truth WHERE qualification_date <= d) AS qualified
        FROM days ORDER BY d
        """,
    )


def training_targets_by_gap(con, gaps: tuple[int, ...] = (1, 2, 3)) -> list[dict]:
    """라벨 마감 간격별로, 트랙 A 학습 타깃이 1이 되는 양성과 아직 확정되지 않아 0이 되는 양성."""
    return [
        row
        for gap in gaps
        for row in _rows(
            con,
            f"""
            WITH days AS (SELECT DISTINCT transaction_date AS d FROM transactions)
            SELECT {gap} AS gap_days, d AS date,
                   count(g.account_id) FILTER (g.qualification_date <= d + {gap}) AS labeled,
                   count(g.account_id) FILTER (g.qualification_date > d + {gap}) AS missed
            FROM days LEFT JOIN ground_truth g ON g.activity_start_date <= d
            GROUP BY d ORDER BY d
            """,
        )
    ]


def in_to_out_delay(con) -> dict:
    """양성 계좌의 첫 세탁 입금부터 첫 세탁 출금까지 걸린 시간."""
    summary = _rows(
        con,
        """
        WITH delay AS (
            SELECT date_diff('minute', first_illicit_in_time, first_illicit_out_after_in)
                       / 60.0 AS h,
                   qualification_date = activity_start_date AS same_day
            FROM ground_truth WHERE true_label = 1
        )
        SELECT count(*) AS positives,
               count(*) FILTER (same_day) AS same_day,
               round(quantile_cont(h, 0.25), 1) AS hours_p25,
               round(quantile_cont(h, 0.5), 1) AS hours_p50,
               round(quantile_cont(h, 0.75), 1) AS hours_p75,
               round(max(h), 1) AS hours_max
        FROM delay
        """,
    )[0]
    summary["by_days"] = _rows(
        con,
        """
        SELECT qualification_date - activity_start_date AS days, count(*) AS accounts
        FROM ground_truth WHERE true_label = 1 GROUP BY 1 ORDER BY 1
        """,
    )
    return summary


def transactions_per_account(con) -> list[dict]:
    """역할별 계좌당 거래 건수. 자기 거래는 한 건으로 센다."""
    return _rows(
        con,
        """
        WITH sides AS (
            SELECT src_id AS account_id FROM transactions
            UNION ALL
            SELECT dst_id FROM transactions WHERE src_id <> dst_id
        ),
        counts AS (SELECT account_id, count(*) AS n FROM sides GROUP BY 1)
        SELECT account_role, count(*) AS accounts,
               quantile_disc(n, 0.5) AS p50, quantile_disc(n, 0.9) AS p90,
               quantile_disc(n, 0.99) AS p99, max(n) AS max,
               count(*) FILTER (n > 50) AS over_50
        FROM counts JOIN ground_truth USING (account_id)
        GROUP BY 1 ORDER BY 2 DESC
        """,
    )


def by_transaction_attribute(con) -> dict:
    """시간대·결제 방식·거래 유형별 거래 건수와 세탁 건수."""
    groups = {
        "hour": "hour(t.timestamp)",
        "payment_format": "t.payment_format",
        "self_transaction": "t.src_id = t.dst_id",
        "cross_currency": "t.payment_currency <> t.receiving_currency",
    }
    return {
        name: _rows(
            con,
            f"""
            SELECT {expression} AS value, count(*) AS transactions,
                   count(*) FILTER (l.is_laundering) AS laundering
            FROM transactions t JOIN transaction_labels l USING (transaction_id)
            GROUP BY 1 ORDER BY 1
            """,
        )
        for name, expression in groups.items()
    }


def bank_codes_differing_by_zeros(con) -> dict:
    """앞자리 0만 다른 은행 코드에 같은 계좌번호가 있는지 확인한다.

    같은 은행이라면 양쪽 코드에 같은 계좌번호가 나타날 것이다.
    """
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE bank_accounts AS
        SELECT account_id,
               split_part(account_key, '_', 1) AS bank,
               ltrim(split_part(account_key, '_', 1), '0') AS bank_number,
               split_part(account_key, '_', 2) AS account_number
        FROM accounts
        """
    )
    summary = _rows(
        con,
        """
        WITH mixed AS (
            SELECT bank_number FROM bank_accounts GROUP BY 1 HAVING count(DISTINCT bank) > 1
        ),
        shared AS (
            SELECT bank_number, account_number FROM bank_accounts
            GROUP BY 1, 2 HAVING count(DISTINCT bank) > 1
        )
        SELECT (SELECT count(*) FROM mixed) AS bank_groups,
               (SELECT count(*) FROM bank_accounts WHERE bank_number IN (FROM mixed)) AS accounts,
               (SELECT count(*) FROM shared) AS shared_account_numbers
        """,
    )[0]
    summary["examples"] = _rows(
        con,
        """
        SELECT bank_number, string_agg(bank || ':' || n, ' ' ORDER BY bank) AS accounts_by_code
        FROM (SELECT bank_number, bank, count(*) AS n FROM bank_accounts GROUP BY 1, 2)
        GROUP BY 1 HAVING count(*) > 1 ORDER BY sum(n) DESC LIMIT 10
        """,
    )
    return summary


def explore(con: duckdb.DuckDBPyConnection) -> dict:
    return {
        "account_roles": account_roles(con),
        "positives_by_date": positives_by_date(con),
        "training_targets_by_gap": training_targets_by_gap(con),
        "in_to_out_delay": in_to_out_delay(con),
        "transactions_per_account": transactions_per_account(con),
        "by_transaction_attribute": by_transaction_attribute(con),
        "bank_codes_differing_by_zeros": bank_codes_differing_by_zeros(con),
    }
