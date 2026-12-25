# 예측·판단 규격

`AI/`가 저장한 예측을 `Back/`이 조회하고 `Front/`가 보여 준다. 담당자의 판단은 같은 키로 기록한다.

## 공통 키

예측 한 건은 **`(run_id, snapshot_date, account_id)`** 로 구분한다.

| 필드 | 형식 | 설명 |
|---|---|---|
| `run_id` | 문자열 `[a-z0-9-]+` | 모델 실행 하나. 예: `track-a-m1-s42-001` |
| `snapshot_date` | `YYYY-MM-DD` | 기준일 |
| `account_id` | 정수 | 내부 계좌 번호 |

같은 계좌를 여러 모델이 다르게 평가해도, 담당자가 어떤 결과를 보고 판단했는지 추적할 수 있다.

## 1. AI가 저장하는 파일

```text
AI/artifacts/predictions/run_id=<run_id>/snapshot_date=<YYYY-MM-DD>/
├── predictions.parquet      # 전체 후보
└── review_details.parquet   # 상위 500개의 근거
```

### predictions.parquet

| 필드 | 형식 | 설명 |
|---|---|---|
| 공통 키 | | |
| `account_key` | 문자열 | 화면 표시용. 예: `001_ABC123` |
| `model_version` | 문자열 | 예: `m1-lightgbm-0.1.0` |
| `risk_score` | 실수 | 클수록 위험하다. 확률이라고 가정하지 않는다 |
| `rank` | 정수 | 1부터 시작하고 중복이 없다 |
| `recommendation` | `pass`, `step_up_auth`, `hold`, 또는 null | 통과, 추가 인증, 보류. 기준값을 정하기 전에는 null |

실제 정답과 세탁 여부는 넣지 않는다.

### review_details.parquet

근거 하나가 한 행이며, 키는 공통 키 + `reason_order`다.

| 필드 | 형식 | 설명 |
|---|---|---|
| 공통 키 | | |
| `reason_order` | 정수 | 1부터 시작하는 표시 순서 |
| `reason_type` | `rule`, `shap`, `occlusion` | 적중 규칙, SHAP 기여, 거래를 가렸을 때의 점수 변화 |
| `feature` | 문자열 | 특징 이름 또는 `transaction:<transaction_id>` |
| `observed_value` | 문자열 | 관측값 |
| `contribution` | 실수 또는 null | 양수면 위험 점수를 높인 근거 |
| `message` | 문자열 | 화면에 보일 문장 |

## 2. Back API

오류 응답은 모두 `{"detail": "..."}` 형식이다.

| 메서드·경로 | 역할 |
|---|---|
| `GET /runs` | 실행 목록과 실행별 기준일 |
| `GET /alerts?run_id=&snapshot_date=&limit=500` | 순위 목록. `limit`은 1~1000 |
| `GET /alerts/{run_id}/{snapshot_date}/{account_id}` | 계좌 상세와 근거 |
| `POST /reviews` | 판단 저장 |
| `GET /reviews?run_id=&snapshot_date=&account_id=` | 판단 이력 (오래된 순) |

없는 실행·기준일·계좌를 조회하면 404, 형식이 틀리면 422를 반환한다.

### GET /alerts 응답

```json
{
  "run_id": "track-a-m1-s42-001",
  "snapshot_date": "2022-09-03",
  "total_candidates": 7,
  "items": [
    {
      "account_id": 4,
      "account_key": "002_MID002",
      "model_version": "m1-lightgbm-0.1.0",
      "risk_score": 0.91,
      "rank": 1,
      "recommendation": "hold",
      "review_status": "unreviewed"
    },
    {
      "account_id": 7,
      "account_key": "003_SNK001",
      "model_version": "m1-lightgbm-0.1.0",
      "risk_score": 0.47,
      "rank": 2,
      "recommendation": "step_up_auth",
      "review_status": "rejected"
    }
  ]
}
```

`review_status`는 마지막 판단으로 정한다: `unreviewed`, `approved`, `rejected`, `needs_review`.

### 상세 응답

목록의 한 항목에 공통 키와 `reasons`를 더한다.

```json
{
  "run_id": "track-a-m1-s42-001",
  "snapshot_date": "2022-09-03",
  "account_id": 4,
  "account_key": "002_MID002",
  "model_version": "m1-lightgbm-0.1.0",
  "risk_score": 0.91,
  "rank": 1,
  "recommendation": "hold",
  "review_status": "unreviewed",
  "reasons": [
    {
      "reason_order": 1,
      "reason_type": "shap",
      "feature": "avg_in_to_out_hours",
      "observed_value": "6.0",
      "contribution": 0.32,
      "message": "입금 후 다음 출금까지 평균 6시간이 걸렸습니다."
    }
  ]
}
```

근거가 없으면 `reasons`는 빈 배열이다. 근거는 모델 판단의 설명이며 범죄 사실의 증거가 아니다.

## 3. 담당자 판단

### POST /reviews 요청

```json
{
  "request_id": "7f6c1d0e-52a3-4b57-9a53-0d3a1f1b7c11",
  "run_id": "track-a-m1-s42-001",
  "snapshot_date": "2022-09-03",
  "account_id": 4,
  "reviewer_id": "reviewer-01",
  "decision": "approve",
  "previous_review_id": null,
  "reversal_reason": null
}
```

| `decision` | 화면 버튼 | 뜻 |
|---|---|---|
| `approve` | 승인 | 시스템의 권고를 받아들인다 |
| `reject` | 기각 | 시스템의 권고를 받아들이지 않는다 |
| `needs_review` | 추가 검토 | 판단을 미룬다 |

### 저장 규칙

1. **중복 제출**: 같은 `request_id`와 같은 내용이 다시 오면 새로 저장하지 않고 기존 판단을 200으로 돌려준다. 내용이 다르면 409를 반환한다.
2. **첫 판단**: `previous_review_id`와 `reversal_reason`은 null이다.
3. **판단 변경**: 기존 행을 고치지 않고 새 행을 추가한다. `previous_review_id`에는 마지막 판단의 ID를 넣고, 마지막 판단이 아니면 409를 반환한다.
4. **번복 사유**: `approve`와 `reject` 사이를 바꿀 때는 `reversal_reason`이 필요하다. 없으면 422를 반환한다.
5. **당시 값 보존**: `Back/`은 저장 시점의 점수, 권고, 근거, 모델 버전을 함께 기록한다. 이 값들은 요청으로 받지 않는다.

새로 저장하면 201을 반환한다.

### review_logs

| 필드 | 설명 |
|---|---|
| `review_id` | 서버가 만드는 UUID |
| `request_id` | 고유 제약. 중복 제출을 막는다 |
| 공통 키 | |
| `model_version`, `risk_score`, `recommendation`, `explanation` | 판단 당시의 값. `explanation`은 `reasons`의 JSON |
| `reviewer_id`, `decision` | 담당자와 판단 |
| `previous_review_id`, `reversal_reason` | 직전 판단과 번복 사유 |
| `reviewed_at` | 서버 시각 (UTC, ISO 8601) |

`previous_review_id`에도 고유 제약을 둔다. 두 담당자가 같은 판단을 동시에 바꾸면 하나만 저장된다.
첫 판단이 동시에 두 건 저장되지 않도록, 공통 키별로 `previous_review_id`가 null인 행도 하나로 제한한다.

`reviewer_id`는 시연용 입력값이다. 로그인과 권한은 이 규격에서 다루지 않는다.

## 필드 연결

| AI 파일 | Back 응답 | Front 표시 |
|---|---|---|
| `rank` | `items[].rank` | 순위 |
| `account_key` | `items[].account_key` | 계좌 |
| `risk_score` | `items[].risk_score` | 위험 점수 |
| `recommendation` | `items[].recommendation` | 권고. null이면 "기준 미정" |
| `review_details.message` | `reasons[].message` | 판단 근거 |
| (없음) | `items[].review_status` | 검토 상태 |

## 규격 변경

필드를 바꿀 때는 이 문서와 세 폴더의 코드를 한 PR에서 고친다.
