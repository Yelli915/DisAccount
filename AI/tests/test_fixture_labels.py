"""손으로 적은 계좌 정답이 docs/label_definition.md의 규칙과 맞는지 확인한다."""

from collections import Counter


def illicit_transactions(read_fixture):
    labels = {
        r["transaction_id"]: r["is_laundering"] for r in read_fixture("transaction_labels.csv")
    }
    transactions = read_fixture("transactions.csv")
    assert labels.keys() == {t["transaction_id"] for t in transactions}
    return [t for t in transactions if labels[t["transaction_id"]] == "1"]


def label_account(account_id, illicit):
    ins = sorted(
        t["timestamp"] for t in illicit if t["dst_id"] == account_id and t["src_id"] != account_id
    )
    outs = sorted(
        t["timestamp"] for t in illicit if t["src_id"] == account_id and t["dst_id"] != account_id
    )
    self_only = any(t["src_id"] == t["dst_id"] == account_id for t in illicit)
    out_after_in = next((o for o in outs if ins and o > ins[0]), None)

    if out_after_in:
        role = "middle"
    elif ins and outs:
        role = "ambiguous"
    elif ins:
        role = "sink"
    elif outs:
        role = "source"
    else:
        role = "ambiguous" if self_only else "normal"

    positive = role == "middle"
    return {
        "account_id": account_id,
        "account_role": role,
        "true_label": str(int(positive)),
        "illicit_in_count": str(len(ins)),
        "illicit_out_count": str(len(outs)),
        "activity_start_date": ins[0][:10] if positive else "",
        "qualification_date": out_after_in[:10] if positive else "",
    }


def test_expected_accounts_follow_label_rules(read_fixture):
    illicit = illicit_transactions(read_fixture)
    accounts = read_fixture("accounts.csv")
    actual = [label_account(a["account_id"], illicit) for a in accounts]
    assert actual == read_fixture("expected_accounts.csv")


def test_fixture_covers_every_role(read_fixture):
    roles = Counter(a["account_role"] for a in read_fixture("expected_accounts.csv"))
    assert roles == {"normal": 2, "middle": 3, "source": 1, "sink": 1, "ambiguous": 3}


def test_report_can_precede_qualification(read_fixture):
    expected = {a["account_id"]: a for a in read_fixture("expected_accounts.csv")}
    report = next(r for r in read_fixture("simulated_reports.csv") if r["account_id"] == "3")
    assert (
        expected["3"]["activity_start_date"]
        < report["report_date"]
        < expected["3"]["qualification_date"]
    )
