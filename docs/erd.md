# ERD

컬럼 설명은 [데이터 사전](data_dictionary.md)에 있다.

```mermaid
erDiagram
    accounts ||--o{ transactions : "src_id, dst_id"
    transactions ||--|| transaction_labels : "정답 전용"
    accounts ||--|| ground_truth : "정답 전용"
    ground_truth ||--o{ simulated_reports : "양성만"
    accounts ||--o{ account_daily_stats : ""
    accounts ||--o{ graph_daily_edges : "src_id, dst_id"
    accounts ||--o{ account_features : ""
    account_features ||--o{ predictions : ""
    predictions ||--o{ review_logs : ""

    accounts {
        int account_id PK
        string account_key UK
        date first_seen_date
    }
    transactions {
        bigint transaction_id PK
        timestamp timestamp
        date transaction_date
        int src_id FK
        int dst_id FK
        decimal amount_paid
        decimal amount_received
    }
    transaction_labels {
        bigint transaction_id PK
        boolean is_laundering
    }
    ground_truth {
        int account_id PK
        int true_label
        string account_role
        date activity_start_date
        date qualification_date
    }
    simulated_reports {
        int account_id PK
        string scenario PK
        int seed PK
        date report_date
    }
    account_daily_stats {
        int account_id PK
        date date PK
        string currency PK
        int in_count
        int out_count
    }
    graph_daily_edges {
        date date PK
        int src_id PK
        int dst_id PK
        string currency PK
        int tx_count
    }
    account_features {
        int account_id PK
        date snapshot_date PK
    }
    predictions {
        string run_id PK
        date snapshot_date PK
        int account_id PK
        float risk_score
        int rank
    }
    review_logs {
        string review_id PK
        string run_id FK
        date snapshot_date FK
        int account_id FK
        string decision
        string previous_review_id FK
    }
```
