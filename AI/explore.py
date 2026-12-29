"""계좌 정답을 만들고 데이터 탐색 결과를 저장하는 실행 파일. 적재(AI/ingest.py) 뒤에 실행한다.

uv run python AI/explore.py hi_small
"""

import argparse
import json
import sys
from pathlib import Path

from src.data.explore import explore
from src.data.ingest import dataset_paths, open_dataset
from src.labels.ground_truth import attach_labels, create_ground_truth, save_ground_truth

DATA_DIR = Path(__file__).resolve().parent / "data"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="계좌 정답을 만들고 데이터를 탐색합니다.")
    parser.add_argument("dataset", choices=["hi_small", "hi_medium", "hi_large"])
    args = parser.parse_args()

    processed = dataset_paths(DATA_DIR, args.dataset)["processed"]
    if not (processed / "accounts.parquet").is_file():
        print(
            f"적재된 데이터가 없습니다. 먼저 실행하세요: uv run python AI/ingest.py {args.dataset}",
            file=sys.stderr,
        )
        return 1

    con = open_dataset(DATA_DIR, args.dataset)
    try:
        attach_labels(con, DATA_DIR, args.dataset)
        create_ground_truth(con)
        save_ground_truth(con, DATA_DIR, args.dataset)
        result = explore(con)
    finally:
        con.close()

    lines = [f"[{args.dataset}] 탐색 완료"]
    for name, value in result.items():
        lines.append(f"## {name}")
        lines.extend(_format(value))
    print("\n".join(lines))
    path = processed / "explore_report.json"
    path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(f"저장: {path}")
    return 0


def _format(value) -> list[str]:
    if isinstance(value, list):
        if not value:
            return ["(없음)"]
        return [" | ".join(value[0])] + [" | ".join(str(v) for v in row.values()) for row in value]
    lines = []
    for key, item in value.items():
        if isinstance(item, list):
            lines.extend([f"- {key}", *_format(item)])
        else:
            lines.append(f"{key}: {item}")
    return lines


if __name__ == "__main__":
    raise SystemExit(main())
