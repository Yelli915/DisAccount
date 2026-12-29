from datetime import date
from decimal import Decimal

import pytest
from src.data import daily
from src.data.asof import get_daily_edges_as_of, get_daily_stats_as_of
from src.data.daily import (
    DailyError,
    attach_daily,
    build_daily,
    check_daily_tables,
    create_daily_tables,
)
from src.data.ingest import HEADER, ingest, open_dataset


@pytest.fixture
def daily_con(con):
    create_daily_tables(con)
    return con


def stats_of(con, account_id, day):
    rows = con.execute(
        """
        SELECT currency, in_count, out_count, self_count, in_amount, out_amount, self_amount
        FROM account_daily_stats WHERE account_id = ? AND date = ? ORDER BY currency
        """,
        [account_id, date(2022, 9, day)],
    ).fetchall()
    return {row[0]: tuple(int(v) for v in row[1:]) for row in rows}


def test_hand_checked_days(daily_con):
    # 1번 9월 1일: 3번에게 100, 6번에게 60을 보내고 3번에게 40, 7번에게 25를 받았다.
    assert stats_of(daily_con, 1, 1) == {"USD": (2, 2, 0, 65, 160, 0)}
    # 3번 9월 5일: 내용이 같은 송금 두 건을 모두 센다.
    assert stats_of(daily_con, 3, 5) == {"USD": (2, 0, 0, 200, 0, 0)}
    # 1번 9월 7일: 자기 거래 200은 입출금에 넣지 않는다.
    assert stats_of(daily_con, 1, 7) == {"USD": (0, 0, 1, 0, 0, 200)}


def test_cross_currency_uses_each_side(daily_con):
    """5번이 9번에게 50 EUR를 보내 9번은 55 USD를 받았다."""
    assert stats_of(daily_con, 5, 7) == {"EUR": (0, 1, 0, 0, 50, 0)}
    assert stats_of(daily_con, 9, 7) == {"USD": (1, 0, 0, 55, 0, 0)}


def test_edges(daily_con):
    edges = daily_con.sql(
        "SELECT src_id, dst_id, tx_count, amount FROM graph_daily_edges "
        "WHERE date = '2022-09-05' ORDER BY ALL"
    ).fetchall()
    assert edges == [
        (1, 3, 2, Decimal("200")),
        (2, 9, 1, Decimal("65")),
        (6, 5, 1, Decimal("3000")),
        (8, 1, 1, Decimal("22")),
    ]
    assert daily_con.sql("SELECT * FROM graph_daily_edges WHERE src_id = dst_id").fetchall() == []


def test_checks_pass_and_detect_errors(daily_con):
    assert set(check_daily_tables(daily_con).values()) == {"일치"}

    daily_con.execute(
        "UPDATE account_daily_stats SET in_amount = in_amount + 1 "
        "WHERE account_id = 3 AND date = '2022-09-05'"
    )
    with pytest.raises(DailyError, match="입금"):
        check_daily_tables(daily_con)


def test_checks_detect_swapped_accounts(daily_con):
    """날짜별 합계는 그대로지만 계좌가 바뀐 경우."""
    daily_con.execute(
        """
        UPDATE account_daily_stats SET account_id = CASE account_id WHEN 3 THEN 5 ELSE 3 END
        WHERE account_id IN (3, 5)
        """
    )
    with pytest.raises(DailyError, match="계좌별 건수"):
        check_daily_tables(daily_con)


def test_asof_window(daily_con):
    def dates(relation):
        return sorted({row[relation.columns.index("date")].day for row in relation.fetchall()})

    as_of = date(2022, 9, 4)
    assert dates(get_daily_stats_as_of(daily_con, as_of)) == [1, 2, 3, 4]
    assert dates(get_daily_stats_as_of(daily_con, as_of, days=3)) == [2, 3, 4]
    assert dates(get_daily_edges_as_of(daily_con, as_of, days=1)) == [4]
    with pytest.raises(ValueError):
        get_daily_stats_as_of(daily_con, as_of, days=0)
    with pytest.raises(TypeError):
        get_daily_edges_as_of(daily_con, "2022-09-04")


def test_future_transactions_do_not_change_past_days(con):
    def snapshot():
        create_daily_tables(con)
        as_of = date(2022, 9, 4)
        return (
            sorted(get_daily_stats_as_of(con, as_of).fetchall()),
            sorted(get_daily_edges_as_of(con, as_of).fetchall()),
        )

    before = snapshot()
    con.execute("UPDATE transactions SET amount_paid = 999 WHERE timestamp >= '2022-09-05'")
    con.execute("DELETE FROM transactions WHERE transaction_id = 36")
    assert snapshot() == before


@pytest.fixture
def ingested(tmp_path):
    rows = [
        "2022/09/01 10:00,001,A,002,B,10.00,Euro,11.00,US Dollar,ACH,0",
        "2022/09/01 11:00,001,A,001,A,5.00,Euro,5.00,Euro,Reinvestment,0",
        "2022/09/02 12:00,002,B,001,A,0.000009,Bitcoin,0.000009,Bitcoin,Bitcoin,1",
    ]
    path = tmp_path / "sample.csv"
    path.write_text("\n".join([",".join(HEADER), *rows]) + "\n", encoding="utf-8")
    ingest(path, tmp_path, "sample")
    return tmp_path


def test_build_save_and_attach(ingested):
    for _ in range(2):  # 다시 실행해도 결과가 같다
        report = build_daily(ingested, "sample")
    assert set(report["checks"].values()) == {"일치"}
    # 계좌 집계: A는 9/1 USD·EUR와 9/2 BTC, B는 9/1 EUR와 9/2 BTC
    assert report["rows"] == {"account_daily_stats": 5, "graph_daily_edges": 2}
    with open_dataset(ingested, "sample") as con:
        attach_daily(con, ingested, "sample")
        assert len(get_daily_stats_as_of(con, date(2022, 9, 1)).fetchall()) == 3
        bitcoin = con.sql(
            "SELECT amount FROM graph_daily_edges WHERE currency = 'Bitcoin'"
        ).fetchall()
        assert bitcoin == [(Decimal("0.000009"),)]


def test_failed_check_keeps_previous_result(ingested, monkeypatch):
    build_daily(ingested, "sample")
    processed = ingested / "processed" / "sample"
    before = sorted(p.name for p in processed.rglob("*.parquet"))

    def fail(*args):
        raise DailyError("대조 실패")

    monkeypatch.setattr(daily, "check_daily_tables", fail)
    with pytest.raises(DailyError):
        build_daily(ingested, "sample")
    assert sorted(p.name for p in processed.rglob("*.parquet")) == before
    assert not (ingested / ".daily_sample").exists()
