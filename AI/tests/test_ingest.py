import json
from datetime import date

import duckdb
import pytest
from src.data.asof import get_accounts_as_of, get_transactions_as_of
from src.data.ingest import HEADER, IngestError, ingest, open_dataset

SOURCE_HEADER = ",".join(HEADER)
ROWS = [
    "2022/09/01 00:20,010,8000EBD30,010,8000EBD30,369.34,US Dollar,369.34,US Dollar,Reinvestment,0",
    "2022/09/01 00:00,001,8000F5340,0245335,812ED62E0,0.000009,Bitcoin,0.000009,Bitcoin,Bitcoin,0",
    "2022/09/02 23:59,0245335,812ED62E0,002,8000F5340,1046302363293.48,Yen,9.50,Euro,ACH,1",
    "2022/09/03 00:00,001,8000F5340,010,8000EBD30,100.00,US Dollar,100.00,US Dollar,ACH,0",
    "2022/09/03 00:00,001,8000F5340,010,8000EBD30,100.00,US Dollar,100.00,US Dollar,ACH,0",
]


@pytest.fixture
def write_csv(tmp_path):
    def write(rows, header=SOURCE_HEADER):
        path = tmp_path / "sample.csv"
        path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
        return path

    return write


def labels(data_dir):
    path = data_dir / "ground_truth" / "sample" / "transaction_labels.parquet"
    return duckdb.sql(f"SELECT * FROM '{path}' ORDER BY 1").fetchall()


def test_ingest_matches_source(write_csv, tmp_path):
    report = ingest(write_csv(ROWS), tmp_path, "sample")

    assert set(report["checks"].values()) == {"일치"}
    quality = report["quality"]
    assert quality["transactions"] == 5
    assert quality["laundering_transactions"] == 1
    assert quality["accounts"] == 4
    assert quality["self_transactions"] == 1
    assert quality["cross_currency"] == 1
    assert quality["repeated_rows"] == 1
    assert quality["account_numbers_in_many_banks"] == 1
    assert quality["bank_codes_differing_by_zeros"] == 0
    assert [(str(d["date"]), d["transactions"], d["laundering"]) for d in report["daily"]] == [
        ("2022-09-01", 2, 0),
        ("2022-09-02", 1, 1),
        ("2022-09-03", 2, 0),
    ]
    saved = tmp_path / "processed" / "sample" / "ingest_report.json"
    assert json.loads(saved.read_text(encoding="utf-8"))["checks"] == report["checks"]


def test_loaded_data_works_with_asof_queries(write_csv, tmp_path):
    ingest(write_csv(ROWS), tmp_path, "sample")
    with open_dataset(tmp_path, "sample") as con:
        keys = [
            r[0] for r in con.sql("SELECT account_key FROM accounts ORDER BY account_id").fetchall()
        ]
        transactions = get_transactions_as_of(con, date(2022, 9, 2)).fetchall()
        assert keys == ["001_8000F5340", "002_8000F5340", "010_8000EBD30", "0245335_812ED62E0"]
        # 원본의 행 순서가 거래 ID이고, 조회는 시각 순이다.
        assert [t[0] for t in transactions] == [2, 1, 3]
        assert [str(t[4]) for t in transactions] == ["0.000009", "369.340000", "9.500000"]
        assert str(transactions[2][6]) == "1046302363293.480000"
        assert len(get_accounts_as_of(con, date(2022, 9, 1)).fetchall()) == 3


def test_labels_are_stored_apart_from_transactions(write_csv, tmp_path):
    ingest(write_csv(ROWS), tmp_path, "sample")
    assert labels(tmp_path) == [(1, False), (2, False), (3, True), (4, False), (5, False)]
    with open_dataset(tmp_path, "sample") as con:
        tables = {r[0] for r in con.sql("SHOW TABLES").fetchall()}
        assert tables == {"transactions", "accounts"}
        assert "is_laundering" not in con.table("transactions").columns


def test_row_order_is_kept_in_large_files(write_csv, tmp_path):
    """여러 스레드로 읽어도 거래 ID가 원본의 행 번호와 같아야 한다."""
    count = 300_000
    rows = [
        f"2022/09/0{i % 9 + 1} 10:00,001,A{i % 999},002,B{i % 777},{i}.00,Euro,{i}.00,Euro,ACH,0"
        for i in range(1, count + 1)
    ]
    ingest(write_csv(rows), tmp_path, "sample")
    with open_dataset(tmp_path, "sample") as con:
        mismatched = "SELECT count(*) FROM transactions WHERE transaction_id <> amount_paid"
        assert con.sql(mismatched).fetchall()[0][0] == 0
        assert con.sql("SELECT count(*) FROM transactions").fetchall()[0][0] == count


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("2022/09/01 00:20", "01-09-2022", "시각 형식"),
        ("369.34,US Dollar,Reinvestment", "0.0000001,US Dollar,Reinvestment", "금액 형식"),
        ("Reinvestment,0", "Reinvestment,2", "세탁 여부 값"),
        ("Reinvestment,0", ",0", "결측값"),
    ],
)
def test_bad_rows_are_rejected(write_csv, tmp_path, old, new, message):
    rows = [ROWS[0].replace(old, new), *ROWS[1:]]
    with pytest.raises(IngestError, match=message):
        ingest(write_csv(rows), tmp_path, "sample")
    assert not (tmp_path / "processed").exists()
    assert not (tmp_path / ".ingest_sample").exists()


def test_unexpected_header_is_rejected(write_csv, tmp_path):
    with pytest.raises(IngestError, match="컬럼"):
        ingest(write_csv(ROWS, header="a,b,c"), tmp_path, "sample")


def test_failed_reload_keeps_previous_result(write_csv, tmp_path):
    ingest(write_csv(ROWS), tmp_path, "sample")
    with pytest.raises(IngestError, match="이미 적재된"):
        ingest(write_csv(ROWS), tmp_path, "sample")
    with pytest.raises(IngestError, match="시각 형식"):
        ingest(write_csv([ROWS[0].replace("2022/", "")]), tmp_path, "sample", overwrite=True)
    assert len(labels(tmp_path)) == 5

    ingest(write_csv(ROWS[:2]), tmp_path, "sample", overwrite=True)
    assert len(labels(tmp_path)) == 2
