"""손으로 적은 정답 표로 계좌 정답과 탐색 집계를 확인한다."""

from pathlib import Path

import pytest
from src.data import explore
from src.labels.ground_truth import create_ground_truth

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def labeled(con):
    con.execute(f"CREATE TABLE transaction_labels AS FROM '{FIXTURES / 'transaction_labels.csv'}'")
    con.execute(
        f"""
        ALTER TABLE transaction_labels ALTER is_laundering TYPE BOOLEAN;
        ALTER TABLE transactions ADD COLUMN transaction_date DATE;
        UPDATE transactions SET transaction_date = CAST(timestamp AS DATE);
        CREATE TABLE accounts AS
        SELECT CAST(a.account_id AS INTEGER) AS account_id, a.account_key,
               min(t.transaction_date) AS first_seen_date
        FROM '{FIXTURES / "accounts.csv"}' a
        JOIN transactions t ON a.account_id IN (t.src_id, t.dst_id)
        GROUP BY ALL
        """
    )
    create_ground_truth(con)
    return con


def test_ground_truth_matches_hand_written_table(labeled, read_fixture):
    columns = list(read_fixture("expected_accounts.csv")[0])
    rows = labeled.sql(f"SELECT {', '.join(columns)} FROM ground_truth").fetchall()
    actual = [
        {c: "" if v is None else str(v) for c, v in zip(columns, row, strict=True)} for row in rows
    ]
    assert actual == read_fixture("expected_accounts.csv")


def test_positives_by_date(labeled):
    rows = explore.positives_by_date(labeled)
    assert [r["observed_accounts"] for r in rows] == [4, 6, 8, 10, 10, 10, 10, 10]
    assert [r["started"] for r in rows] == [0, 1, 1, 0, 1, 0, 0, 0]
    assert [r["positives"] for r in rows] == [0, 1, 2, 2, 3, 3, 3, 3]
    assert [r["qualified"] for r in rows] == [0, 0, 1, 2, 2, 2, 2, 3]


def test_training_targets_by_gap(labeled):
    """9월 5일 기준: 3·4번은 확정됐고, 5번은 9월 8일에 확정되므로 간격이 3일일 때만 포함된다."""
    rows = {
        r["gap_days"]: (r["labeled"], r["missed"])
        for r in explore.training_targets_by_gap(labeled)
        if str(r["date"]) == "2022-09-05"
    }
    assert rows == {1: (2, 1), 2: (2, 1), 3: (3, 0)}


def test_in_to_out_delay(labeled):
    delay = explore.in_to_out_delay(labeled)
    assert (delay["positives"], delay["same_day"]) == (3, 1)
    assert [(r["days"], r["accounts"]) for r in delay["by_days"]] == [(0, 1), (2, 1), (3, 1)]
    # 6시간, 47시간, 71시간
    assert (float(delay["hours_p50"]), float(delay["hours_max"])) == (47.0, 71.0)


def test_transaction_summaries(labeled):
    per_role = {r["account_role"]: r for r in explore.transactions_per_account(labeled)}
    assert per_role["sink"]["max"] == 9  # 7번 계좌
    groups = explore.by_transaction_attribute(labeled)
    for rows in groups.values():
        assert sum(r["transactions"] for r in rows) == 36
        assert sum(r["laundering"] for r in rows) == 11
    self_rows = {
        r["value"]: (r["transactions"], r["laundering"]) for r in groups["self_transaction"]
    }
    assert self_rows == {False: (34, 10), True: (2, 1)}


def test_bank_codes_differing_by_zeros(labeled):
    assert explore.bank_codes_differing_by_zeros(labeled)["bank_groups"] == 0
    labeled.execute(
        "INSERT INTO accounts VALUES (11, '1_NRM001', '2022-09-08'), (12, '01_X', '2022-09-08')"
    )
    summary = explore.bank_codes_differing_by_zeros(labeled)
    assert summary["bank_groups"] == 1
    assert summary["shared_account_numbers"] == 1
