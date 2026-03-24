# DATADESIGN.md

```mermaid
sequenceDiagram
    %% =====================================================
    %% 初期登録フェーズ
    %% =====================================================
    participant Airflow as Airflow (VM1: partyapp)
    participant eGov as e-Gov API
    participant SmartNews as SmartNews GitHub DB
    participant DB as MariaDB (VM3: partyappdb)

    Note over Airflow: 初回セットアップ実行

    %% M_CATEGORY 登録
    Airflow->>eGov: 分類情報を取得 (categories.json)
    eGov-->>Airflow: e-Gov分類データ
    Airflow->>DB: INSERT M_CATEGORY (分類コードで重複排除)

    %% M_PARTY 登録
    Airflow->>SmartNews: 議案データベースを取得 (gian_summary.json)
    SmartNews-->>Airflow: 政党情報を含むJSON
    Airflow->>DB: INSERT M_PARTY (政党名を重複排除して登録)

    Note over Airflow: 初期登録フェーズ完了

    %% =====================================================
    %% データ更新フェーズ (定期更新)
    %% =====================================================
    Note over Airflow: 定期実行（例：毎週/月次）

    %% Step 1: 政党更新
    Airflow->>SmartNews: 最新議案データを取得
    SmartNews-->>Airflow: gian_summary.json
    Airflow->>DB: INSERT M_PARTY (新規政党があれば追加)

    %% Step 2: 法令更新
    Airflow->>eGov: 法令情報を取得 (offset設定あり)
    eGov-->>Airflow: laws.json
    Airflow->>DB: INSERT T_LAW (lawId / lawNumで重複排除して新規insert)

    %% Step 3: カテゴリ新規確認
    Note over Airflow: T_LAW登録時にM_CATEGORYを参照し、新規分類があればINSERT

    %% Step 4: 法令-カテゴリ紐づけ
    Airflow->>DB: INSERT T_LAW_CATEGORY_MAP (law_id ⇄ category_id)

    %% Step 5: 政党と法令の紐づけ
    Airflow->>DB: SELECT T_LAW.title, T_LAW.id
    Airflow->>SmartNews: title一致検索 (完全一致 / 部分一致 / 正規化一致)
    SmartNews-->>Airflow: sponsor, vote_result
    Airflow->>DB: INSERT T_PARTY_LAW_ROLE (law_id, party_id, submission_flag, vote_role)

    Note over Airflow: 全処理UPSERTで実行、差分のみ更新
    Airflow->>DB: COMMIT
    DB-->>Airflow: 更新完了

    Note over Airflow: DAG完了 (init_setup, periodic_update)
```

---

### フェーズ概要

| フェーズ | 処理内容                                                     | 主な対象テーブル                                                 |
| -------- | ------------------------------------------------------------ | ---------------------------------------------------------------- |
| 初期登録 | M_CATEGORY と M_PARTY の初期登録                             | M_CATEGORY, M_PARTY                                              |
| 定期更新 | e-Gov, SmartNews 国会議案データベース からの差分更新・紐づけ | M_CATEGORY, M_PARTY, T_LAW, T_LAW_CATEGORY_MAP, T_PARTY_LAW_ROLE |

---

### Airflow DAG 構成例

| DAG 名          | 主タスク群                                                                      | 依存関係                |
| --------------- | ------------------------------------------------------------------------------- | ----------------------- |
| init_setup      | e-Gov / SmartNews から M_CATEGORY, M_PARTY 初期登録                             | 無し                    |
| periodic_update | e-Gov / SmartNews の差分取得 → T_LAW, T_LAW_CATEGORY_MAP, T_PARTY_LAW_ROLE 更新 | init_setup 後に定期実行 |

---

### 備考

- すべての INSERT は **UPSERT** (ON DUPLICATE KEY UPDATE) 実装。
- e-Gov 側は `offset` パラメータで段階的に取得。
- T_LAW 登録時に自動的に M_CATEGORY の新規レコードを検出・追加。
- タイトルマッチングは 3 段階方式（完全一致 → 部分一致 → 正規化一致）。
