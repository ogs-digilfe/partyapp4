- [Airflow タスク設計と実装手順](#airflow-タスク設計と実装手順)
- [1. 前提：現在の処理構造](#1-前提現在の処理構造)
- [2. 推奨ディレクトリ構造](#2-推奨ディレクトリ構造)
- [3. 実装の流れ（全体）](#3-実装の流れ全体)
- [4. Step1：airflow\_tasks を作成](#4-step1airflow_tasks-を作成)
  - [補足：task分解の心得](#補足task分解の心得)
- [5. Step2：DAG を作成する](#5-step2dag-を作成する)
- [6. Step3：DAG 依存関係](#6-step3dag-依存関係)
- [7. Step4：import エラーの確認](#7-step4import-エラーの確認)
- [8. 動作確認](#8-動作確認)

# Airflow タスク設計と実装手順

本手順書では、**partyapp の ETL 処理を Airflow へ組み込む方法**を整理する。  
目的は、既存の更新処理を **Airflow の Task 単位へ分解し、定期実行可能なパイプラインとして管理すること**である。

# 1. 前提：現在の処理構造

現在の更新処理は、以下の関数に集約されている。
`update_all()`
内部では以下の処理を実行している。

- CATEGORY 更新
- PARTY 更新
- LAW 更新
- LAW_CATEGORY_MAP 更新
- PARTY_LAW_ROLE 更新

Airflow へ移行する際の基本思想は次である。

> **ETL の各ステップ = Airflow Task**

つまり、パイプラインを **Task 単位に分解して管理する**。

---

# 2. 推奨ディレクトリ構造

現在の `partyapp` の構成を前提に、Airflow 用コードは次のように整理する。

```
partyapp
└ src
└ airflow_tasks
    ├ init.py
    ├ category_tasks.py
    ├ party_tasks.py
    ├ law_tasks.py
    ├ law_category_tasks.py
    └ party_law_role_tasks.py
```

```
airflow
└ dags
└ partyapp_update_dag.py
```

役割分担は次の通り。

| 層                  | 役割                   |
| ------------------- | ---------------------- |
| `src/partyapp/jobs` | ビジネスロジック       |
| `src/airflow_tasks` | Airflow 用タスクラッパ |
| `airflow/dags`      | DAG 定義               |

---

# 3. 実装の流れ（全体）

Airflow 組み込みは次の順序で進める。

1. `airflow_tasks` を作成
2. DAG を作成
3. Task の依存関係を定義
4. Airflow で動作確認

---

# 4. Step1：airflow_tasks を作成

Airflow 用のタスクラッパを作成する。

`src/airflow_tasks/law_tasks.py`

```python
from partyapp.jobs.update_pipeline import update_all

def update_laws_task() -> None:
    """
    LAW更新タスク
    """
    update_all(debug=True)
```

ただし理想的には update_all() をそのまま呼ぶのではなく、
処理を段階ごとに分解することが望ましい。

```python
update_categories()
update_parties()
update_laws()
update_law_category_map()
update_party_law_roles()
```

## 補足：task分解の心得

理由は Airflow の本質にある。

Airflow の価値は次の 3 つ。

1. 再実行
2. リトライ
3. 可視化

もし すべてを1つの Task にまとめてしまうと、途中失敗→最初から再実行になってしまう。
Taskを分解すれば、失敗したTaskだけ再実行が可能になる。

# 5. Step2：DAG を作成する

Airflow の DAG を作成する。
`airflow/dags/partyapp_update_dag.py`

```python
from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from src.airflow_tasks.law_tasks import update_laws_task

default_args = {
    "owner": "partyapp",
    "retries": 1,
}

with DAG(
    dag_id="partyapp_update_pipeline",
    default_args=default_args,
    description="partyapp data update pipeline",
    schedule="0 9 * * 7",
    start_date=datetime(2026, 3, 1),
    catchup=False,
    tags=["partyapp"],
) as dag:

    update_pipeline = PythonOperator(
        task_id="update_pipeline",
        python_callable=update_laws_task,
    )
```

# 6. Step3：DAG 依存関係

将来的に ETL を Task 分解した場合、依存関係は次のようになる。

```
update_categories
        ↓
update_parties
        ↓
update_laws
        ↓
update_law_category_map
        ↓
update_party_law_roles
```

Airflow では次のように記述する。

```
categories >> parties >> laws >> law_category_map >> party_law_roles
```

# 7. Step4：import エラーの確認

Airflow で最も多いトラブルは モジュール import エラーである。
今回の docker-compose では`${SRC}:/opt/airflow/src`がマウントされているため、DAG からは次の import が可能になる。

```python
from src.airflow_tasks.law_tasks import update_laws_task
```

他にも色々エラーは出たので、順次対応。

# 8. 動作確認

Airflow UI でImport Errors=0であることを確認する。

```

```
