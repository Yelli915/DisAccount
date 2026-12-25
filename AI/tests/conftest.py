import csv
from pathlib import Path

import duckdb
import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def read_fixture():
    def read(name: str) -> list[dict[str, str]]:
        with open(FIXTURES / name, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    return read


@pytest.fixture
def con():
    """소형 거래 예제를 넣은 메모리 DB."""
    connection = duckdb.connect()
    connection.execute(
        """
        CREATE TABLE transactions (
            transaction_id BIGINT PRIMARY KEY,
            timestamp TIMESTAMP NOT NULL,
            src_id INTEGER NOT NULL,
            dst_id INTEGER NOT NULL,
            amount_paid DECIMAL(18, 2) NOT NULL,
            payment_currency VARCHAR NOT NULL,
            amount_received DECIMAL(18, 2) NOT NULL,
            receiving_currency VARCHAR NOT NULL,
            payment_format VARCHAR NOT NULL
        );
        CREATE TABLE simulated_reports (
            account_id INTEGER,
            scenario VARCHAR,
            seed INTEGER,
            report_date DATE NOT NULL,
            delay_days INTEGER NOT NULL,
            PRIMARY KEY (account_id, scenario, seed)
        );
        """
    )
    for table in ("transactions", "simulated_reports"):
        connection.execute(f"COPY {table} FROM '{FIXTURES / table}.csv' (HEADER)")
    yield connection
    connection.close()
