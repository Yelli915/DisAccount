# 폴더 안내

한 저장소에서 `AI/`, `Front/`, `Back/`을 함께 관리한다.
세 폴더는 예측 한 건의 키 `(run_id, snapshot_date, account_id)`로 연결한다.

| 폴더 | 역할 |
|---|---|
| `AI/configs/` | 트랙 A·B의 데이터, 모델, 시드 설정 |
| `AI/src/data/` | 거래 적재, 계좌 ID 변환, 기준일 조회 |
| `AI/src/labels/` | 계좌 정답과 마감일별 학습 라벨 |
| `AI/src/simulation/` | 무작위·규모 편향·지연 신고 시뮬레이션 (트랙 B) |
| `AI/src/features/` | 계좌별 입출금·자금 흐름 특징 |
| `AI/src/graph/` | 1·2단계 거래 이웃과 신고 이웃 특징 |
| `AI/src/datasets/` | 계좌·일 학습 표본, 최근 거래 50건 시퀀스 |
| `AI/src/models/` | 규칙, LightGBM, MLP, GRU, PU 학습 |
| `AI/src/evaluation/` | 백테스트, Recall@500, 탐지 속도, 누수 검증 |
| `AI/src/decision/` | 확률 보정, 비용별 대응 권고, 판단 근거 |
| `AI/experiments/` | Q1~Q5 비교 실험 실행 파일 |
| `AI/notebooks/` | 데이터 탐색과 시각화 |
| `AI/tests/` | 자동 테스트와 소형 거래 예제 |
| `AI/reports/track_a/`, `track_b/` | 트랙별 결과표와 해석. 두 트랙의 수치는 섞지 않는다 |
| `AI/data/` | 원본·가공 데이터 (Git 제외) |
| `AI/artifacts/` | 학습 모델과 일별 예측 결과 (Git 제외) |
| `Front/components/` | 상위 계좌 목록, 상세 근거, 판단 입력 |
| `Back/routes/` | 순위·상세 조회와 판단 저장 API |
| `Back/stores/` | DuckDB 점수 조회, SQLite 판단 이력 |
| `Back/db/` | 판단 로그 테이블과 인덱스 |
| `docs/` | 문제 정의, 라벨·평가 기준, 데이터 사전, API 규격 |

`AI/src/data/`에는 데이터를 처리하는 코드를, `AI/data/`에는 데이터 파일을 둔다.
아직 코드가 없는 폴더는 `.gitkeep`으로 자리만 잡아 둔다.
