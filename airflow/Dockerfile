FROM apache/airflow:2.9.3-python3.11

# rootでpython仮想環境構築
USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        default-libmysqlclient-dev \
        build-essential \
    && python -m venv /opt/venvs/appenv \
    && chown -R airflow:0 /opt/venvs \
    && chmod -R g+rwX /opt/venvs \
    && rm -rf /var/lib/apt/lists/*

# airflowのセッティングはユーザairflowで実行
USER airflow

# Airflow本体側で使う依存
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt

# app側専用の依存
COPY requirements-app.txt /requirements-app.txt
RUN /opt/venvs/appenv/bin/pip install --no-cache-dir --upgrade pip setuptools wheel \
    && /opt/venvs/appenv/bin/pip install --no-cache-dir -r /requirements-app.txt