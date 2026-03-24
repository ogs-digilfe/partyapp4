from __future__ import annotations
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

# 実行するタスクをimport
from airflow_tasks.sample_dag.sample_tasks import (
    sample_task1,
    sample_task2,
)

# うまく動かなかった時のリトライ回数やリトライ間隔の設定
default_args = {
    "owner": "partyapp",  ## タグのようなもので、任意。
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}

# dagの動作定義
with DAG(
    # dag_idは、airflow/dagsの全dagでユニークなidとして設定。
    # dag, taskを編集したときにバージョン番号を変更すると古い実行履歴が見えなくなり、すっきりするので
    # 必要に応じて書き換える。
    dag_id="partyapp_sample_v1.05",
    description="airflowの動きを理解するためのサンプル",
    default_args=default_args,
    schedule="0 9 * * 7",  # cron書式でスケジューリング毎週日曜 09:00
    start_date=datetime(2026, 3, 1),
    catchup=False,
    tags=["partyapp", "sample"],
) as dag:
    # コールする関数オブジェクトのセット
    # PythonOperatorは、Pythonスクリプトを実行するairflowのライブラリ関数
    t1 = PythonOperator(
        task_id="log_output_sample1",
        python_callable=sample_task1,
    )

    t2 = PythonOperator(
        task_id="log_output_sample2",
        python_callable=sample_task2,
    )

    # 演算子">>"でtaskflowを記述する
    t1 >> t2
