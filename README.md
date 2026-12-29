# DisAccount

신고 전 대포계좌 조기 탐지.

기준일까지의 거래만 보고 계좌별 위험 점수를 매겨, 담당자가 먼저 검토할 상위 500개 계좌를 고른다.
신고되지 않은 계좌는 "정상"이 아니라 "미확인"으로 다룬다.
계좌를 자동으로 막지 않으며 최종 판단은 담당자가 한다.

## 연구 질문

| ID | 질문 |
|---|---|
| Q1 | PU 학습은 어떤 신고 방식에서 일반 분류보다 나은가 |
| Q2 | 그래프 특징은 탐지율과 탐지 속도를 얼마나 높이는가 |
| Q3 | 라벨 누수와 구조 누수는 성능을 얼마나 부풀리는가 |
| Q4 | 신고 지연과 비용 조건이 바뀌면 결론도 바뀌는가 |
| Q5 | 거래 순서를 읽는 GRU는 집계 특징만 쓰는 모델보다 나은가 |

## 두 트랙

| | 트랙 A: 시계열 모델 비교 | 트랙 B: 신고 환경 연구 |
|---|---|---|
| 데이터 | IBM AML HI-Small | IBM AML HI-Large |
| 학습 라벨 | 라벨 마감일까지 확정된 정답 | 라벨 마감일까지의 모의 신고 |
| 질문 | Q5 | Q1~Q4, Q5 재확인 |

IBM AML은 합성 데이터다. 결과는 방법 간 비교로만 해석한다.

## 시작하기

[uv](https://docs.astral.sh/uv/)가 필요하다.

```bash
uv sync
uv run pytest
```

## 데이터 적재

[IBM Transactions for Anti Money Laundering](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml)에서
`HI-Small_Trans.csv`를 받아 `AI/data/raw/`에 둔다. 데이터 라이선스는 CDLA-Sharing-1.0이며 저장소에는 데이터를 올리지 않는다.

```bash
uv run python AI/ingest.py hi_small    # 원본 적재와 대조
uv run python AI/explore.py hi_small   # 계좌 정답 생성과 탐색
uv run python AI/aggregate.py hi_small # 일별 계좌·거래 관계 집계
```

## 문서

- [폴더 안내](FOLDERS.md)
- [GitHub 작업 규칙](docs/github_workflow.md)
- [문제 정의](docs/problem_definition.md)
- [라벨 정의](docs/label_definition.md)
- [평가 규약](docs/evaluation_protocol.md)
- [데이터 사전](docs/data_dictionary.md) · [ERD](docs/erd.md)
- [예측·판단 규격](docs/CONTRACTS.md)
- [소형 거래 예제](AI/tests/fixtures/README.md)
- [HI-Small 데이터 탐색](AI/reports/track_a/eda_hi_small.md)
