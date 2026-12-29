# 데이터 사전

## 테이블

| 테이블 | 한 행 | 기본 키 | 모델 접근 |
|---|---|---|:---:|
| `transactions` | 거래 | `transaction_id` | O |
| `transaction_labels` | 거래별 세탁 여부 | `transaction_id` | X |
| `accounts` | 계좌 | `account_id` | O |
| `ground_truth` | 계좌 정답 | `account_id` | X |
| `simulated_reports` | 모의 신고 | `account_id`, `scenario`, `seed` | 기준일까지만 |
| `account_daily_stats` | 계좌·일·통화 | `account_id`, `date`, `currency` | 기준일까지만 |
| `graph_daily_edges` | 계좌 쌍·일·통화 | `date`, `src_id`, `dst_id`, `currency` | 기준일까지만 |
| `account_features` | 계좌·기준일 | `account_id`, `snapshot_date` | O |
| `predictions` | 예측 | `run_id`, `snapshot_date`, `account_id` | 결과 |
| `review_logs` | 담당자 판단 | `review_id` | X |

실험 결과 테이블에는 `run_id`와 `data_version`을 둔다. 관계는 [ERD](erd.md)에 있다.

## 계좌 식별자

은행 코드와 계좌번호를 합친 `account_key`(예: `001_ABC123`)로 계좌를 구분한다.
계좌번호만으로는 은행이 다른 계좌가 겹칠 수 있다.
은행 코드의 앞자리 0은 원본 그대로 둔다.
연산에는 `account_key`에 붙인 정수 `account_id`를 쓰며, 모델 특징으로는 쓰지 않는다.

## transactions

| 컬럼 | 자료형 | 설명 |
|---|---|---|
| `transaction_id` | BIGINT | 거래 식별자 |
| `timestamp` | TIMESTAMP | 거래 시각 |
| `transaction_date` | DATE | 거래일 |
| `src_id`, `dst_id` | INTEGER | 송금 계좌, 수신 계좌 |
| `amount_paid`, `amount_received` | DECIMAL(24, 6) | 지급 금액, 수취 금액 |
| `payment_currency`, `receiving_currency` | VARCHAR | 지급 통화, 수취 통화 |
| `payment_format` | VARCHAR | 결제 방식 |

원본의 세탁 여부는 `transaction_labels(transaction_id, is_laundering)`에만 저장한다.
특징 코드가 정답을 실수로 읽지 못하게 하기 위해서다.
소수 6자리보다 정밀한 금액이 원본에 있으면 반올림하지 않고 적재를 중단한다.
`transaction_id`는 원본 CSV의 행 번호(1부터)다. 원본은 시각 순이 아니므로 시간 순서에는 `timestamp`를 쓴다.

## ground_truth

| 컬럼 | 자료형 | 설명 |
|---|---|---|
| `account_id` | INTEGER | 계좌 |
| `true_label` | TINYINT | 양성 1, 나머지 0 |
| `account_role` | VARCHAR | `middle`, `source`, `sink`, `ambiguous`, `normal` |
| `first_illicit_in_time` | TIMESTAMP | 첫 세탁 입금 시각 |
| `first_illicit_out_after_in` | TIMESTAMP | 그보다 늦은 첫 세탁 출금 시각 |
| `activity_start_date` | DATE | 활동 시작일 (양성만) |
| `qualification_date` | DATE | 정답 확정일 (양성만) |
| `illicit_in_count`, `illicit_out_count` | INTEGER | 세탁 입금·출금 건수 (자기 거래 제외) |

## simulated_reports

| 컬럼 | 자료형 | 설명 |
|---|---|---|
| `account_id` | INTEGER | 계좌 |
| `scenario` | VARCHAR | `scar`, `size_bias`, `delay` |
| `seed` | INTEGER | 난수 시드 |
| `report_date` | DATE | 신고일 |
| `delay_days` | INTEGER | 신고 지연 일수 |

참 신고 확률과 기준일 이후의 신고일은 조회 결과에 넣지 않는다.

## account_daily_stats

| 컬럼 | 자료형 | 설명 |
|---|---|---|
| `account_id`, `date`, `currency` | INTEGER, DATE, VARCHAR | 기본 키 |
| `in_count`, `in_amount` | INTEGER, DECIMAL | 입금 건수와 금액. 수취 통화·수취 금액 기준 |
| `out_count`, `out_amount` | INTEGER, DECIMAL | 출금 건수와 금액. 지급 통화·지급 금액 기준 |
| `self_count`, `self_amount` | INTEGER, DECIMAL | 자기 거래. 입출금에는 넣지 않으며 지급 통화·지급 금액 기준 |

거래가 없는 날은 행이 없다.

## graph_daily_edges

| 컬럼 | 자료형 | 설명 |
|---|---|---|
| `date`, `src_id`, `dst_id`, `currency` | DATE, INTEGER, INTEGER, VARCHAR | 기본 키. 통화는 지급 통화 |
| `tx_count`, `amount` | INTEGER, DECIMAL | 송금 건수와 지급 금액 |

자기 거래는 넣지 않는다.

## 값 처리 원칙

- 기본 키와 날짜에는 결측을 허용하지 않는다.
- 중복으로 보이는 거래도 실제 반복 송금일 수 있으므로 일괄 삭제하지 않는다.
- 통화가 다른 금액은 더하지 않는다. 통화별로 집계하거나 같은 통화 안의 비율을 쓴다.
- 값이 없는 것과 0은 구분한다. 예를 들어 출금이 없는 계좌의 "입금 후 출금까지 시간"은 0이 아니라 결측이다.

## 저장 위치

| 경로 (`AI/data/` 기준) | 내용 |
|---|---|
| `raw/HI-Small_Trans.csv` | 원본 |
| `processed/hi_small/transactions/transaction_date=*/` | 날짜별 거래 |
| `processed/hi_small/accounts.parquet` | 계좌 |
| `processed/hi_small/account_daily_stats/date=*/` | 계좌별 일일 집계 |
| `processed/hi_small/graph_daily_edges/date=*/` | 일별 거래 관계 |
| `processed/hi_small/daily_report.json` | 집계 대조 결과 |
| `processed/hi_small/ingest_report.json` | 적재 검증 결과와 날짜별 건수 |
| `ground_truth/hi_small/transaction_labels.parquet` | 거래별 세탁 여부. 정답 전용 |
| `processed/hi_small/explore_report.json` | 탐색 집계 결과 |
| `ground_truth/hi_small/ground_truth.parquet` | 계좌 정답. 정답 전용 |
