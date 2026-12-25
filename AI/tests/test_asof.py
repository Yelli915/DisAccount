from datetime import date, datetime

import pytest
from src.data.asof import (
    get_accounts_as_of,
    get_candidates_as_of,
    get_reports_as_of,
    get_transactions_as_of,
)

DELAY = {"scenario": "delay", "seed": 42}
DAYS = [date(2022, 9, day) for day in range(1, 9)]


def ids(text: str) -> list[int]:
    return [int(value) for value in text.split()]


@pytest.mark.parametrize("as_of", DAYS)
def test_matches_hand_written_table(con, read_fixture, as_of):
    expected = next(
        r for r in read_fixture("expected_by_date.csv") if r["snapshot_date"] == as_of.isoformat()
    )
    positives = {
        int(a["account_id"])
        for a in read_fixture("expected_accounts.csv")
        if a["true_label"] == "1" and a["activity_start_date"] <= as_of.isoformat()
    }
    candidates = get_candidates_as_of(con, as_of, **DELAY)

    assert len(get_transactions_as_of(con, as_of).fetchall()) == int(expected["transaction_count"])
    assert [r[0] for r in get_accounts_as_of(con, as_of).fetchall()] == ids(expected["observed"])
    assert [r[0] for r in get_reports_as_of(con, as_of, **DELAY).fetchall()] == ids(
        expected["reported"]
    )
    assert candidates == ids(expected["candidates"])
    assert sorted(positives & set(candidates)) == ids(expected["unreported_positives"])


def test_later_withdrawal_is_hidden(con):
    """3번 계좌: 9월 2일 입금은 보이고 9월 4일 출금은 9월 3일에 보이지 않는다."""

    def seen(as_of):
        return {row[0] for row in get_transactions_as_of(con, as_of).fetchall()}

    assert 8 in seen(date(2022, 9, 3))
    assert 17 not in seen(date(2022, 9, 3))
    assert 17 in seen(date(2022, 9, 4))


def test_day_boundary(con):
    """23:59:59 거래는 당일에, 00:00:00 거래는 다음 날에 속한다."""
    assert get_transactions_as_of(con, date(2022, 9, 1)).fetchall()[-1][0] == 5
    assert get_transactions_as_of(con, date(2022, 9, 2)).fetchall()[5][0] == 6


def test_future_changes_do_not_change_the_past(con):
    as_of = date(2022, 9, 4)

    def snapshot():
        return (
            get_transactions_as_of(con, as_of).fetchall(),
            get_accounts_as_of(con, as_of).fetchall(),
            get_reports_as_of(con, as_of, **DELAY).fetchall(),
            get_candidates_as_of(con, as_of, **DELAY),
        )

    before = snapshot()
    con.execute(
        """
        DELETE FROM transactions WHERE transaction_id = 34;
        UPDATE transactions SET amount_paid = 999999 WHERE timestamp >= '2022-09-05';
        INSERT INTO transactions VALUES
            (99, '2022-09-05 00:00:00', 11, 1, 1, 'USD', 1, 'USD', 'ACH');
        UPDATE simulated_reports SET report_date = '2022-09-05' WHERE account_id = 4;
        INSERT INTO simulated_reports VALUES (5, 'delay', 42, '2022-09-07', 2);
        """
    )
    assert snapshot() == before


def test_labels_are_not_exposed(con):
    as_of = date(2022, 9, 8)
    assert "is_laundering" not in get_transactions_as_of(con, as_of).columns
    assert get_reports_as_of(con, as_of, **DELAY).columns == ["account_id", "report_date"]


def test_other_seed_is_separate(con):
    assert get_reports_as_of(con, date(2022, 9, 8), scenario="delay", seed=7).fetchall() == []


@pytest.mark.parametrize("bad", ["2022-09-03", datetime(2022, 9, 3, 12), None])
def test_as_of_must_be_a_date(con, bad):
    with pytest.raises(TypeError):
        get_transactions_as_of(con, bad)
