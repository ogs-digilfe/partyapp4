# セットアップメモ

- [セットアップメモ](#セットアップメモ)
  - [前提](#前提)
  - [OS](#os)
    - [sudoersの設定](#sudoersの設定)
    - [apt pkgのupdate/upgrade](#apt-pkgのupdateupgrade)
    - [タイムゾーン設定](#タイムゾーン設定)
  - [アプリケーションの導入](#アプリケーションの導入)
  - [リポジトリのclone](#リポジトリのclone)
  - [python環境の仮想環境の構築](#python環境の仮想環境の構築)
    - [apt packageの追加](#apt-packageの追加)
    - [pipの最新化](#pipの最新化)
    - [仮想環境の作成](#仮想環境の作成)
    - [pythonパッケージのインストール](#pythonパッケージのインストール)
    - [srcパッケージのライブラリ化](#srcパッケージのライブラリ化)
  - [apache airflowの構築](#apache-airflowの構築)
    - [dockerのinstall](#dockerのinstall)
      - [dockerリポジトリのgpg鍵の取得](#dockerリポジトリのgpg鍵の取得)
      - [dockerリポジトリの追加](#dockerリポジトリの追加)
      - [aptリストに反映](#aptリストに反映)
      - [docker関連のaptパッケージのinstall](#docker関連のaptパッケージのinstall)
      - [OSの設定](#osの設定)
      - [airflowネットワークの作成](#airflowネットワークの作成)
  - [airflow-dbコンテナの作成](#airflow-dbコンテナの作成)
    - [airflow-dbコンテナのPJディレクトリを作成](#airflow-dbコンテナのpjディレクトリを作成)
    - [docker-compose.ymlの作成](#docker-composeymlの作成)
    - [.envで環境変数を設定](#envで環境変数を設定)
    - [コンテナのアップ](#コンテナのアップ)
    - [確認](#確認)
      - [コンテナの起動状況](#コンテナの起動状況)
      - [mariadbにログインしてみる](#mariadbにログインしてみる)
  - [airflowコンテナの作成](#airflowコンテナの作成)
    - [airflowコンテナのPJディレクトリを作成](#airflowコンテナのpjディレクトリを作成)
    - [airflow: Dockerfileの作成](#airflow-dockerfileの作成)
    - [airflow: docker-compose.ymlの作成](#airflow-docker-composeymlの作成)
    - [airflow: .envで環境変数を設定](#airflow-envで環境変数を設定)
    - [requirements.txtのコピー](#requirementstxtのコピー)
    - [airflow: コンテナのアップ](#airflow-コンテナのアップ)
    - [ログファイルの所有者変更](#ログファイルの所有者変更)
    - [partyapp/airflow/dagsの所有者変更](#partyappairflowdagsの所有者変更)
    - [airflow-dbの初期化](#airflow-dbの初期化)
    - [db接続確認](#db接続確認)
    - [airflow-webserver起動確認](#airflow-webserver起動確認)
    - [airflow-webserverに初期ユーザを登録する](#airflow-webserverに初期ユーザを登録する)
  - [デバッグに使う確認コマンド](#デバッグに使う確認コマンド)
    - [コンテナが起動に失敗するとき](#コンテナが起動に失敗するとき)
    - [コンテナを作り直したいとき](#コンテナを作り直したいとき)
    - [コンテナを落としたいとき](#コンテナを落としたいとき)
  - [dagの作成](#dagの作成)
    - [task用フォルダの作成](#task用フォルダの作成)
    - [dagとtaskの作成](#dagとtaskの作成)

## 前提

ホストにsshでアクセス可能

参考: 操作ホストのssh公開鍵をリモートホストにコピー

```text
cd ~/.ssh
ssh-copy-id -i <公開鍵のファイルパス(.pub)> <sshサーバのユーザ名>@<sshサーバホスト>
```

## OS

### sudoersの設定

```bash
sudo visudo
```

最終行に以下を追加

```text
<username> ALL=NOPASSWD: AL
```

確認

```bash
sudo visudo
```

### apt pkgのupdate/upgrade

```bash
sudo apt update
sudo apt upgrade
```

### タイムゾーン設定

utcを日本時間に変更する

```bash
sudo timedatectl set-timezone Asia/Tokyo
timedatectl
```

## アプリケーションの導入

(作ってなければ)workspaceフォルダの作成

```bash
mkdir workspace-partyapp
```

## リポジトリのclone

workspaceフォルダにgit clone

```bash
git clone https://github.com/Sen-Megaten4649/partyapp
```

## python環境の仮想環境の構築

### apt packageの追加

```bash
sudo apt update
sudo apt install python3-pip python3-venv
```

### pipの最新化

```bash
pip install --upgrade pip
```

### 仮想環境の作成

workspaceに作成する

```bash
python3 -m venv .venv
```

シェルの仮想環境をactivate
workspaceフォルダから、以下のコマンドを実行

```bash
source .venv/bin/activate
```

### pythonパッケージのインストール

pratyapp/requirements.txtからpythonパッケージをinstall

```bash
cd partyapp
pip install -r requirements.txt
```

### srcパッケージのライブラリ化

pratyapp/src配下のモジュールをライブラリとして利用できるようにする。  
partyappフォルダで以下を実行。

```bash
cd partyapp
pip install -e .
```

## apache airflowの構築

### dockerのinstall

#### dockerリポジトリのgpg鍵の取得

```bash
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
```

#### dockerリポジトリの追加

```bash
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu \
  noble stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
```

#### aptリストに反映

```bash
sudo apt update
```

#### docker関連のaptパッケージのinstall

```bash
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
```

#### OSの設定

- sudoなしでDockerを使えるように、＄USERをdockerグループに追加して接続中のシェルセッションに反映

```bash
sudo usermod -aG docker $USER
groups
```

`groups`コマンドで、ユーザが所属しているグループの一覧を出力。  
`docker`グループが出力することを確認。

#### airflowネットワークの作成

airflowコンテナを接続する仮想ネットワークを作成。

```bash
docker network create airflow_nw
docker network ls
```

`docker network ls`で、`airflow_nw`という名前のネットワークが作成されていることを確認。

## airflow-dbコンテナの作成

### airflow-dbコンテナのPJディレクトリを作成

workspaceフォルダに作成する

```bash
cd ~/workspace-partyapp
mkdir airflow-db
```

### docker-compose.ymlの作成

`airflow-db`フォルダに、docker-compose.ymlを作成する

```yaml
services:
  airflow-db:
    container_name: airflow-db
    image: mariadb:10.11
    command:
      - --character-set-server=utf8mb4
      - --collation-server=utf8mb4_unicode_ci
    volumes:
      - db_data:/var/lib/mysql
      - ./restore_data:/tmp/restore_data
      - ./backup_data:/tmp/backup_data
    # ports:
    #   - "127.0.0.1:3306:3306"   # ← コンテナ間通信なら不要。残したいなら残してOK
    environment:
      MYSQL_ROOT_PASSWORD: ${MYSQL_ROOT_PASSWORD}
      MYSQL_DATABASE: airflowdb
      MYSQL_USER: airflow
      MYSQL_PASSWORD: ${MYSQL_USER_PASSWORD}
    restart: always
    healthcheck:
      test:
        [
          "CMD",
          "mariadb-admin",
          "ping",
          "-h",
          "127.0.0.1",
          "-u",
          "root",
          "-p${MYSQL_ROOT_PASSWORD}",
        ]
      interval: 10s
      timeout: 5s
      retries: 10
    networks:
      - airflow_nw

volumes:
  db_data:

networks:
  airflow_nw:
    external: true
```

### .envで環境変数を設定

docker-compose.ymlが利用する環境変数をairflow-db/.envに保存  
(airflow-db/.env.exampleを編集)

```yml
# ==========================
# MariaDB for Airflow
# ==========================

# rootユーザーのパスワード
MYSQL_ROOT_PASSWORD=your_strong_root_password

# airflowユーザーのパスワード
MYSQL_USER_PASSWORD=your_strong_airflow_password
```

### コンテナのアップ

```bash
cd ~/workspace-partyapp/airflow-db
docker compose up -d
```

### 確認

#### コンテナの起動状況

```bash
docker ps
```

```text
$ docker ps
CONTAINER ID   IMAGE           COMMAND                  CREATED              STATUS                        PORTS      NAMES
5bcb67009700   mariadb:10.11   "docker-entrypoint.s…"   About a minute ago   Up About a minute (healthy)   3306/tcp   airflow-db
```

#### mariadbにログインしてみる

- mariadbクライアントのaptパッケージをホストにインストール

```bash
sudo apt install mariadb-client
```

- コンテナのバッシュに入る

```bash
docker exec -it airflow-db bash
```

- mysqlにログインしてみる

```bash
mariadb -u root -p
```

mysqlのcliに入れたらok。`quit`で抜ける。  
コンテナのbashからは、`exit`で抜ける。

同様に、airflowユーザでログイン

```bash
docker exec -it airflow-db bash
```

```bash
mariadb -u airflow -p
```

## airflowコンテナの作成

### airflowコンテナのPJディレクトリを作成

```bash
cd ~/workspace-partyapp
mkdir airflow
```

### airflow: Dockerfileの作成

~~ubuntu24.04は、python 3.12.xがインストールされている~~
airflow:2.9.3はpython3.12だと動かなかったため、python3.11にした。

```Dockerfile
FROM apache/airflow:2.9.3-python3.11

USER root
RUN apt-get update \
    && apt-get install -y default-libmysqlclient-dev build-essential \
    && rm -rf /var/lib/apt/lists/*

USER airflow
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt
```

### airflow: docker-compose.ymlの作成

```yaml
services:
  webserver:
    build: .
    container_name: airflow-webserver
    command: airflow webserver
    ports:
      - "8080:8080"
    env_file:
      - .env
    environment:
      AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: "mysql+pymysql://airflow:${MYSQL_USER_PASSWORD}@airflow-db:3306/airflowdb?charset=utf8mb4"
    volumes:
      - ./dags:/opt/airflow/dags
      - ${SRC}:/opt/airflow/src
      - ./logs:/opt/airflow/logs
    networks:
      - airflow_nw
    restart: unless-stopped
    depends_on:
      - scheduler

  scheduler:
    build: .
    container_name: airflow-scheduler
    command: airflow scheduler
    env_file:
      - .env
    environment:
      AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: "mysql+pymysql://airflow:${MYSQL_USER_PASSWORD}@airflow-db:3306/airflowdb?charset=utf8mb4"
    volumes:
      - ./dags:/opt/airflow/dags
      - ${SRC}:/opt/airflow/src
      - ./logs:/opt/airflow/logs
    networks:
      - airflow_nw
    restart: unless-stopped

  triggerer:
    build: .
    container_name: airflow-triggerer
    command: airflow triggerer
    env_file:
      - .env
    environment:
      AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: "mysql+pymysql://airflow:${MYSQL_USER_PASSWORD}@airflow-db:3306/airflowdb?charset=utf8mb4"
    volumes:
      - ./dags:/opt/airflow/dags
      - ${SRC}:/opt/airflow/src
      - ./logs:/opt/airflow/logs
    networks:
      - airflow_nw
    restart: unless-stopped

networks:
  airflow_nw:
    external: true
```

### airflow: .envで環境変数を設定

docker-compose.ymlが利用する環境変数をairflow/.envに保存  
(airflow/.env.exampleを編集)

```env
MYSQL_ROOT_PASSWORD=mariadb_root_pass
MYSQL_USER_PASSWORD=mariadb_user_pass
# ホストの環境変数~/.bashrcなどに記載のもののうち、airflow関連の設定を除くもの
# airflow関連の設定は、あらかじめコンテナimageで定義済であるため
PYTHONPATH=/opt/airflow/src

# Airflow設定
AIRFLOW__CORE__LOAD_EXAMPLES=false
AIRFLOW__LOGGING__BASE_LOG_FOLDER=/opt/airflow/logs/task-logs
# コンテナが3つバラバラに動いているので、各コンテナのairflow secret_keyは共通にする
# 本来は、ランダムで長い文字列を設定することが推奨される
AIRFLOW__API__SECRET_KEY=your-long-random-secret

# ホストパス関連
SRC=/home/your_linux_user/workspace-partyapp/partyapp/src
```

### requirements.txtのコピー

コンテナのpython実行環境上でtaskを動かすため、基本的にホスト側と同じpypiパッケージをインストールする。
しかし「ローカルに合っても良いがDockerには入れないもの」は消すのが吉。
今回は以下3点を消去。

```python
SQLAlchemy>=2.0 # airflow2.9でサポートしていない
-e . # project.tomlはローカルにしか存在しない
jupyterlab # Dockerに不要
```

```bash
cp ~/workspace-partyapp/partyapp/requirements.txt ~/workspace-partyapp/partyapp/airflow/requirements.txt
```

### airflow: コンテナのアップ

airflowフォルダからアップ。その時、dagsとlogsディレクトリができる。

```bash
cd workspace-partyapp/partyapp/airflow
docker compose up -d
```

### ログファイルの所有者変更

airflow/logsフォルダが自動作成されるが、root所有者で作成されるので、ここは手動で変更する。  
`50000`はairflowコンテナがホストを操作する際のユーザ`airflow`のuid。

```bash
cd ~/workspace-partyapp/partyapp/airflow
sudo chown -R 50000:0 ./logs
sudo chmod -R 775 ./logs
```

### partyapp/airflow/dagsの所有者変更

partyapp/airflow/dagsは、docker-compose.ymlが所有者権限rootで作成するので、所有者を変更してフォルダ内のファイルを編集できるようにする。

```bash
cd ~/workspace-partyapp/partyapp/airflow
sudo chown $USER:$USER dags
```

確認すると以下のようになる。

```bash
ls -l
total 20
drwxr-xr-x 3 sen   sen  4096 Mar 21 17:21 dags
-rw-rw-r-- 1 sen   sen  1560 Mar 21 17:21 docker-compose.yml
-rw-rw-r-- 1 sen   sen   280 Mar 20 16:18 Dockerfile
drwxrwxr-x 4 50000 root 4096 Mar 15 15:34 logs
-rw-rw-r-- 1 sen   sen    57 Mar 20 16:30 requirements.txt
```

### airflow-dbの初期化

一度だけ実行する。

```bash
docker compose run --rm webserver airflow db migrate
```

### db接続確認

2行目は出力。Cennection successfulと出れば成功!!  
airflow-scheduler, airflow-trigererからもやってみる。

```bash
docker exec -it airflow-webserver airflow db check
[2026-02-23T05:59:57.680+0000] {db.py:1760} INFO - Connection successful.
```

### airflow-webserver起動確認

とりあえず、ログイン画面が表示されればok。

```url
http://192.168.x.y:8080
```

### airflow-webserverに初期ユーザを登録する

role以外は、適宜好みの設定に変えること。

```bash
docker exec -it airflow-webserver airflow users create \
  --username admin \
  --password admin \
  --firstname Admin \
  --lastname User \
  --role Admin \
  --email admin@example.com
```

今度は、実際にログインしてみる。

```url
http://192.168.x.y:8080
```

もしくは

```url
http://localhost:8080/home
```

## デバッグに使う確認コマンド

### コンテナが起動に失敗するとき

コンテナ名を指定して、ログの出力内容を確認。

```bash
docker logs --tail 200 airflow-webserver
```

### コンテナを作り直したいとき

もう一度ビルドしなおしたほうが無難。
downして、強制的にbuildしなおして、再度upする。

`docker compose`コマンドは、docker-compose.ymlが保存されたところでのみ利用できる。  
ターゲットコンテナは、docker-compose.ymlに記載されたコンテナのみ。

```bash
docker compose down
docker compose build --no-cache
docker compose up -d
```

### コンテナを落としたいとき

```bash
docker compose down
```

## dagの作成

### task用フォルダの作成

taskとは、スケジュールして動かしたい関数のこと。
docker-compolse.ymlで、コンテナの`/opt/airflow/src`を`${SRC}`にbindしているので、`${SRC}`配下に、`airflow_tasks`などのフォルダ名で作成すると良い。

```bash
cd ~/workspace-partyapp/partyapp/src
mkdir airflow_tasks
```

### dagとtaskの作成

- dag: ~/workspace-partyapp/partyapp/airflow/dagsの配下に作成する。  
  sample_dag.py参照
- task: ~/workspace-partyapp/partyapp/src/airflow_tasksの配下に作成する。  
  sample_tasks.py参照
