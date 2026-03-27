from datetime import datetime

# dagのpython仮想環境はコンテナ!!
# コンテナにinstallされたairflowパッケージからimportする
from airflow import DAG
from airflow.operators.python import PythonOperator

from dag_util import task_runner

default_args = {
    "owner": "partyapp",
    "retries": 1,
}

def call_update_laws_task(**context):
    # 実行モジュールを指定すると、task_runnerがコンテナのapp実行用仮想環境でこのモジュールを実行してくれる
    task_runner("airflow_tasks.law_tasks", timeout=3600, **context)

with DAG(
    dag_id="partyapp_update_pipeline_v2.11",
    default_args=default_args,
    description="partyapp data update pipeline",
    schedule="0 9 * * 7",
    start_date=datetime(2026, 3, 1),
    catchup=False,
    tags=["partyapp"],
) as dag:

    # 修正したときに、task_idのバージョンを書き換えてあげるときちんと
    # 修正したファイルがよみこまれているかどうか判別しやすい
    update_pipeline = PythonOperator(
        task_id="update_pipeline_v1.00",
        python_callable=call_update_laws_task,
    )

    update_pipeline
