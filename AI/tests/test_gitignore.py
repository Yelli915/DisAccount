"""원본 데이터·모델·로컬 DB가 Git에 올라가지 않는지 확인한다."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def is_ignored(path: str) -> bool:
    result = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT)
    assert result.returncode in (0, 1), "git check-ignore 실행 실패"
    return result.returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        "AI/data/raw/HI-Small_Trans.csv",
        "AI/data/processed/transactions.parquet",
        "AI/artifacts/m5/model.pt",
        "AI/artifacts/predictions/predictions.parquet",
        "Back/db/reviews.sqlite3",
        ".env",
    ],
)
def test_local_outputs_are_ignored(path):
    assert is_ignored(path)


@pytest.mark.parametrize(
    "path",
    [
        "AI/src/data/asof.py",
        "AI/data/.gitkeep",
        "AI/tests/fixtures/transactions.csv",
        "Back/db/schema.sql",
        ".env.example",
    ],
)
def test_sources_are_tracked(path):
    assert not is_ignored(path)
