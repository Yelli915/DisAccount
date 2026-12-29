"""트랙 A 분할이 미래 라벨을 쓰지 않는 순서인지 확인한다."""

from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "configs" / "track_a.yaml"


def test_split_dates_do_not_leak():
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    train, validation, test = config["train"], config["validation"], config["test"]

    for split in (train, validation, test):
        assert split["snapshot_dates"] == sorted(set(split["snapshot_dates"]))
    for split in (train, validation):
        assert max(split["snapshot_dates"]) <= split["label_cutoff_date"]

    assert train["label_cutoff_date"] < min(validation["snapshot_dates"])
    assert validation["label_cutoff_date"] < min(test["snapshot_dates"])
    assert max(test["snapshot_dates"]) == config["last_snapshot_date"]
