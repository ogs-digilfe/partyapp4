# ==============================================================
# Standard Library
# ==============================================================
import json
import random
from datetime import datetime, timezone
from typing import Any, Iterable, Literal

# ==============================================================
# Third-Party Libraries
# ==============================================================
import pandas as pd
import requests
from openai import OpenAI
from sqlalchemy import select
from sqlalchemy.orm import Session

# ==============================================================
# partyapp Internal Packages
# ==============================================================
from partyapp.db.base import engine, SessionLocal
from partyapp.db.models import Category  # M_CATEGORY
from partyapp.db.models import Party  # M_PARTY
from partyapp.db.models import Law  # T_LAW
from partyapp.db.models import LawCategoryMap  # T_LAW_CATEGORY_MAP
from partyapp.db.models import PartyLawRole  # T_PARTY_LAW_ROLE

# ==============================================================
# Local Modules
# ==============================================================

# ここは必要なときに from .xxx import yyy を追記

# ==============================================================
# ID 生成ユーティリティ（CHAR(18)）
# ==============================================================
# Crockford Base32（0-9 A-Z ただし I L O U を除く）
_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _to_base32(n: int) -> str:
    """
    整数値を Crockford Base32 形式の文字列に変換する内部関数。

    Parameters
    ----------
    n : int
        0 以上の整数。通常はミリ秒単位のタイムスタンプを想定。

    Returns
    ----------
    str
        変換後の Base32 文字列（使用文字は 0-9, A-Z のうち I, L, O, U を除外）。

    主な責務
    ----------
    - `make_char18_id()` のための内部ヘルパー関数。
    - 桁数は固定しない。桁の調整（切り詰め・パディング）は呼び出し側が行う。
    - Crockford Base32 を使用することで、視認性の高い ID を生成できる。
    """
    if n == 0:
        return "0"
    s = []
    while n > 0:
        n, r = divmod(n, 32)
        s.append(_B32[r])
    return "".join(reversed(s))


def make_char18_id() -> str:
    """
    時刻 + ランダム値を組み合わせた 18 文字の一意な ID（CHAR(18)）を生成する。

    Returns
    ----------
    str
        18 文字固定の ID。先頭はミリ秒タイムスタンプを Base32 化した値、
        残りはランダムな Base32 文字でパディングされる。

    主な責務
    ----------
    - 時系列順に並べやすい（タイムスタンプを先頭に含むため）。
    - ランダム文字を加えることで衝突確率を大幅に低減。
    - Snowflake ID の考え方を簡易的に取り入れた ID 体系。
    - MariaDB の主キー（CHAR(18)）として使用することを前提に設計。

    注意
    ----------
    - 既存行に対する upsert 時は、`ON DUPLICATE KEY UPDATE id = id`
      のように、ID を更新しない運用を前提とする。
    - 同一プロセス内で高頻度に連続生成しても、ランダム部分により
      衝突しにくい設計になっている。
    """
    millis = int(datetime.now(timezone.utc).timestamp() * 1000)
    head = _to_base32(millis)
    if len(head) > 18:
        head = head[:18]
    pad = "".join(random.choice(_B32) for _ in range(18 - len(head)))
    return (head + pad)[:18]


# ==============================================================
# e-govクライアントユーティリティ（CHAR(18)）
# ==============================================================
#
# api client　base utility
#
class BaseApiClient:
    """
    外部 HTTP API を扱うための共通クライアント。

    本クラスは ETL の「上流」に属し、個別サービスごとの
    クライアント（例: LawsApiV2Client, SmartNewsScraper）の
    基底クラスとして利用する。

    主な責務
    ----------
    - ベース URL の管理（末尾スラッシュの正規化を含む）
    - GET リクエストの発行とステータスコード検証
    - 派生クラスが扱う API ごとのルート組み立ての共通化
    """

    def __init__(self, api_server_url: str, wait: int = 0):
        """
        Parameters
        ----------
        api_server_url : str
            利用する API サーバのベース URL。
            末尾のスラッシュは内部で削除される。
        wait : int, default 0
            将来的にレートリミット等で使用する待機秒数。
            現時点では予約パラメータ。
        """
        self.base_url = api_server_url.rstrip("/")
        self.wait = wait

    def get(self, route: str, params: dict | None = None):
        """
        指定ルートに対して HTTP GET を発行する。

        派生クラスから呼び出されるユーティリティであり、
        レスポンスのステータスコードが 200 でない場合は
        例外を送出する。

        Parameters
        ----------
        route : str
            ベース URL からの相対パス。
            先頭にスラッシュがない場合は自動で付与する。
        params : dict | None
            クエリパラメータの辞書。

        Returns
        -------
        str
            レスポンスボディのテキスト（通常は JSON 文字列）。
        """
        # routeを正規化
        if not route.startswith("/"):
            route = "/" + route
        api_url = f"{self.base_url}{route}"
        res = requests.get(api_url, params=params)
        # debug
        print(params)
        if res.status_code == 200:
            return res.text  # XML文字列を返す
        else:
            res.raise_for_status()


#
# e-gov api client utility
#
class LawsApiV2Client(BaseApiClient):
    """
    e-Gov 法令 API v2 を扱うためのクライアント。

    本クラスは ETL の「上流」に属し、法令データの取得・ページング制御・中間形式への変換を担当する。
    取得したデータは self.laws にキャッシュされ、
    後続の中流処理（カテゴリ抽出、差分判定）に利用される。

    主な責務:
    - /laws エンドポイントの全件取得
    - current_revision_info からカテゴリ情報を抽出
    - カテゴリ説明文の生成（OpenAI API）
    - ETL 中流以降で使うための整形済みデータセットの構築
    """

    def __init__(self):
        api_server_url = "https://laws.e-gov.go.jp/api/2"
        super().__init__(api_server_url)

        # 変数初期化

        # ETL中流：M_CATEGORY 用に生成した説明文
        self.Category_description_base_prompt = (
            "{Category}のカテゴリに分類される法令について、カテゴリの説明文を簡潔に要約してください。"
            "要約は50文字以内で行い、専門用語を避け、一般の人にも理解しやすい表現を使用してください。"
        )
        # ETL中流：M_CATEGORY 用に抽出・整形したDataFrame
        self.category_df = pd.DataFrame()

        # ETL中流：T_LAW用・一次事実抽出レコード
        self.egov_law_records: list[dict[str, Any]] = []

        # ETL上流：e-Govから取得した全法令の生データ
        self.laws = []

        # ETL 上流→中流 境界処理：法令 ID とカテゴリ名のペア
        self.law_category_sources: list[dict[str, str]] = []

        # ETL中流：T_LAW 用に生成した要約文
        self.law_summary_base_prompt = (
            "法令：{law_title}について、簡潔に要約してください。"
            "要約は100文字以内で行い、専門用語を避け、一般の人にも理解しやすい表現を使用してください。"
        )

        # ETL中流：T_LAW summary生成前のinsert用差集合→summary込のinsert用差集合
        self.new_law_df = pd.DataFrame()

        # ETL上流：e-Govから取得した全法令の件数
        self.total_count = None

    def build_law_urls(self) -> list[dict[str, Any]]:
        """
        ETL 中流処理（派生属性生成）：
        extract_law_records() により抽出された法令レコードに対し、
        e-Gov 法令 API の参照 URL（law_url）を付与する。

        本メソッドは以下の責務のみを持つ。

        - law_id から law_url を機械的に組み立てる
        - 既存のレコード構造を壊さず、項目を追加する
        - API 呼び出しや DB 参照は行わない

        前提条件
        ----------
        - self.egov_law_records が存在すること
        （存在しない場合は extract_law_records() を実行する）

        Returns
        -------
        list[dict[str, Any]]
            law_url を付与した法令レコードのリスト。
        """
        if not hasattr(self, "egov_law_records") or not self.egov_law_records:
            self.extract_law_records()

        base_url = self.base_url

        records_with_url: list[dict[str, Any]] = []

        for record in self.egov_law_records:
            law_id = record.get("law_id")
            if not law_id:
                continue

            # 派生属性の生成（一次事実 + law_url）
            law_url = f"{base_url}/laws?law_id={law_id}"

            new_record = record.copy()
            new_record["law_url"] = law_url

            records_with_url.append(new_record)

        # キャッシュ更新
        self.egov_law_records = records_with_url
        return records_with_url

    def enrich_law_summaries(self, limit: int | None = None) -> pd.DataFrame:
        """
        ETL 中流処理（意味付与・拡張）：
        差分確定済みの new_law_df を入力として、summary を LLM で生成し、T_LAW 用 DataFrame を完成させる。

        本メソッドは **複数法令を対象とした制御レイヤー** であり、
        get_law_summary() を内部で反復呼び出すことで、
        件数制御・失敗耐性・構造拡張を担う。

        処理内容
        ----------
        1. self.new_law_df を入力データとして取得
        2. limit が指定されている場合は対象件数を制限
        3. 各レコードについて get_law_summary() を呼び出し
        4. summary を付与した新しい dict を生成（浅いコピー）
        5. 拡張済みレコード群を pd.DataFrame として返却

        Parameters
        ----------
        limit : int | None, optional
            要約対象とする法令件数の上限。
            Notebook 検証・段階的実行・API 負荷制御用途を想定。
            None の場合は全件対象。

        Returns
        -------
        pd.DataFrame
            summary を追加した法令レコードのリスト。

        Notes
        -----
        - 本メソッドは **DB insert を行わない**。
        - OpenAI API 呼び出し失敗時は該当レコードのみをスキップする設計を想定。
        - 初期投入時の大量件数処理では、
        limit 制御や Airflow 側での分割実行を前提とする。
        - 処理結果は次工程（insert）の入力として利用する。
        """
        if self.new_law_df is None or self.new_law_df.empty:
            return pd.DataFrame()

        records = self.new_law_df.to_dict(orient="records")

        enriched_records: list[dict[str, Any]] = []

        target_records = records[:limit] if limit else records

        for idx, record in enumerate(target_records, start=1):
            law_title = record.get("title")
            if not law_title:
                continue

            print(f"[{idx}] generating summary:", law_title)

            try:
                summary = self.get_law_summary(law_title)
            except Exception as e:
                print("❌ summary failed:", law_title, e)
                continue

            new_record = record.copy()
            new_record["summary"] = summary

            enriched_records.append(new_record)

        # 再び DataFrame に戻す
        final_df = pd.DataFrame(enriched_records, columns=self.new_law_df.columns)

        # キャッシュ更新
        self.new_law_df = final_df
        return final_df

    # paramsで指定した条件のlawsを全件取得する
    # 最初にデータを取得したときに使う
    def extract_Categories(self, params: dict | None = None):
        """
        ETL 中流処理：
        e-Gov 法令データからカテゴリのみを抽出し、重複排除した set を返す。

        Parameters
        ----------
        params : dict | None
            /laws API に渡すクエリパラメータ。
            None の場合、offset=0, law_num_type="Act" で取得する。

        Returns
        -------
        set[str]
            current_revision_info.category のユニーク集合。
        """

        if params is None:
            params = {"offset": 0, "law_num_type": "Act"}
        if self.laws == []:
            laws = self.get_all_laws(params=params)
        else:
            laws = self.laws
        egov_categories = {
            info.get("category")
            for r in laws
            if (info := r.get("current_revision_info")) and info.get("category")
        }
        return egov_categories

    def extract_law_category_sources(self) -> list[dict[str, str]]:
        """
        ETL 上流→中流 境界処理：
        e-Gov 法令 API から取得した raw 法令データ（self.laws）を走査し、
        法令とカテゴリの対応関係に必要な最小情報のみを抽出する。

        本メソッドは **T_LAW_CATEGORY_MAP 作成のための一次素材生成** を目的とし、
        DB の内部 ID や差分判定には一切関与しない。

        抽出対象
        ----------
        - law_info.law_id
            e-Gov 側で付与される法令の一意 ID（外部 ID）
        - current_revision_info.category
            当該法令に付与されているカテゴリ名（文字列）

        処理内容
        ----------
        1. self.laws（e-Gov API の raw データ）が存在することを前提とする
        2. 各法令について law_info / current_revision_info を安全に参照
        3. law_id または category が欠損しているレコードは除外
        4. 法令 ID とカテゴリ名のペアのみを辞書として抽出する

        Returns
        -------
        list[dict[str, str]]
            法令とカテゴリの対応関係リスト。
            各要素は以下のキーを持つ。

            - law_info_law_id : str
                e-Gov 側の法令 ID（外部 ID）
            - category_name : str
                e-Gov 側のカテゴリ名

            例:
            [
                {
                    "law_info_law_id": "507AC0000000079",
                    "category_name": "行政組織"
                },
                ...
            ]

        Raises
        ------
        RuntimeError
            self.laws が空の場合。
            本メソッドは get_all_laws() 実行後に呼び出されることを前提とする。

        Notes
        -----
        - 本メソッドは **純粋な抽出処理** であり、副作用を持たない。
        - DB 参照・ID 解決・insert は後続の ETL 中流／下流処理で行う。
        - e-Gov API の構造変更時に影響を局所化するため、
        raw データへの直接アクセスは本メソッド内に閉じ込める設計としている。
        """
        if not self.laws:
            raise RuntimeError("laws is empty. get_all_laws() must be called first.")

        pairs = []

        for law in self.laws:
            law_info = law.get("law_info") or {}
            current = law.get("current_revision_info") or {}

            law_id = law_info.get("law_id")
            category = current.get("category")

            if not law_id or not category:
                continue  # 防御的スキップ

            pairs.append(
                {
                    "law_info_law_id": law_id,
                    "category_name": category,
                }
            )

        # キャッシュ更新
        self.law_category_sources = pairs
        return pairs

    def extract_law_records(self) -> list[dict[str, Any]]:
        """
        ETL 中流処理（構造抽出）：
        e-Gov 法令 API から取得した laws データを走査し、
        T_LAW に登録するための一次事実のみを抽出する。

        本メソッドの役割は以下に限定される。

        - e-Gov API のレスポンス構造を壊さずに読み取る
        - law_info / current_revision_info から必要最小限の項目を抜き出す
        - 意味解釈・要約・正規化・DB 参照は一切行わない

        設計方針
        --------
        - 本メソッドは **純粋関数的な抽出処理** として扱う
        - 欠損があるレコード（law_id / law_title が None）は除外する

        前提条件
        --------
        - self.laws に e-Gov API の取得結果が格納されていること
        （未取得の場合は get_all_laws() を事前に実行する）

        Returns
        -------
        list[dict[str, Any]]
            T_LAW に対応する法令レコードのリスト。
            各要素は 1 法令分の一次事実を表す辞書。

        Notes
        -----
        - 戻り値は次工程（差分判定・DataFrame 化・insert）の入力として使用する
        """
        records: list[dict[str, Any]] = []

        for law in self.laws:
            law_info = law.get("law_info") or {}
            current = law.get("current_revision_info") or {}

            # 1法令分のdict
            record = {
                "law_id": law_info.get("law_id"),
                "law_num": law_info.get("law_num"),
                "law_type": law_info.get("law_type"),
                "law_title": current.get("law_title"),
                "promulgation_date": law_info.get("promulgation_date"),
                "amendment_enforcement_date": current.get("amendment_enforcement_date"),
            }

            # 必須キーが欠けているものは除外（防御）
            if not record["law_id"] or not record["law_title"]:
                continue

            records.append(record)

        # キャッシュ更新
        self.egov_law_records = records
        return records

    def get_all_laws(
        self,
        params: dict | None = None,
    ):
        """
        ETL 上流処理：
        /laws API を offset/limit でページングしながら全件取得する。
        API を複数回叩き、全レスポンスを self.laws に格納する。

        Parameters
        ----------
        params : dict | None
            offset, limit を含む API クエリパラメータ。
            None の場合、offset=0, limit=100 として初期化。

        Returns
        -------
        list[dict]
        /laws の raw JSON から抽出した law オブジェクトのリスト。
        """
        # paramsがNoneの場合は最初から全件取得
        if params is None:
            params = {}
            params["offset"] = 0
            params["limit"] = 100
        # paramsにoffsetが設定されてない場合は最初から最初から全件取得
        if "offset" not in params.keys():
            params["offset"] = 0
        if "limit" not in params.keys():
            params["limit"] = 100  # APIの最大値
        all_laws = []
        offset = params["offset"]
        limit = params["limit"]
        while True:
            # lawsの取得
            plaws = self.get_laws(params=params)
            # lawsを追加
            all_laws += plaws
            # 件数の取得
            total_count = self.total_count
            # debug
            print(offset, limit, total_count)
            # 次のページへ
            offset += limit
            params["offset"] = offset
            # 全件取得したら終了
            if offset >= total_count:
                break
        self.laws = all_laws
        return all_laws

    # paramsで指定した条件でlawsを取得する
    # limitはデフォルト100(最大100)で、offsetでページングする

    def get_Category_description(self, Category: str, model: str = "gpt-4o") -> str:
        """
        OpenAI API を使い、カテゴリ説明文を 50 文字以内で生成する。

        この処理は ETL 下流（DB挿入前の整形）に属し、
        M_CATEGORY.description の生成に使用する。

        Parameters
        ----------
        Category : str
            e-Gov カテゴリ名。
        model : str
            使用する LLM モデル名。

        Returns
        -------
        str
        生成されたカテゴリ説明文。
        """
        client = OpenAI()
        prompt = self.Category_description_base_prompt.format(Category=Category)
        resp = client.chat.completions.create(
            model=model,  # モデル名を変更すればgpt-5などもOK
            messages=[{"role": "user", "content": prompt}],
        )
        content = resp.choices[0].message.content
        return content

    def get_laws(
        self,
        params: dict | None = None,
        response_type: Literal["dict", "json", "str", "text", "list"] = "list",
    ):
        """
        ページング 1 回分の API 呼び出しを行う補助メソッド。
        /laws API から単一ページ分のデータを取得し、
        total_count を更新する。

        ※ このメソッド単体は業務ロジックを持たず、get_all_laws の内部ユーティリティとして働く。

        Parameters
        ----------
        params : dict | None
            offset, limit を含むクエリパラメータ。
        response_type : {"dict","json","str","text","list"}
            返却形式を選択。

        Returns
        -------
        Any
        response_type に応じた形式。
        """
        if params is None:
            params = {"offset": 0, "law_num_type": "Act"}
        # text response
        res_text = self.get("laws", params=params)
        # json response
        res_json = json.loads(res_text)
        # 全件数の取得
        self.total_count = res_json["total_count"]
        # response.textをjson形式で返す
        if response_type == "dict" or response_type == "json":
            return res_json
        elif response_type == "str" or response_type == "text":
            return res_text
        # response.textのjsonからres["laws"]をリスト形式で返す
        elif response_type == "list":
            return res_json["laws"]

    # lawsの件数を取得する
    def get_laws_count(self, params: dict | None = None) -> int:
        """
        /laws API の total_count を最小コストで取得する。
        すでに get_laws が呼ばれて total_count がセットされている場合はそれを返し、
        未設定なら limit=1 で API を呼んで件数のみ取得する。

        Returns
        -------
        int
            /laws の総件数。
        """
        # parameterの指定がなく、instanceがself.get_laws()を実行済であれば、
        # self.get_laws()のresponseの"total_count"を返す
        if self.total_count is not None and params is None:
            return self.total_count
        # self.total_count がNoneでparameterの指定もない場合は全件の件数を取得
        elif self.total_count is None and params is None:
            params = {"limit": 1}
        # params != None の場合は、paramsをそのまま使用して件数を取得
        else:
            params["limit"] = 1
        res = self.get_laws(params=params, response_type="dict")
        return res["total_count"]

    def get_law_summary(self, law_title: str, model: str = "gpt-4o") -> str:
        """
        ETL 中流処理（意味付与・要約）：
        単一の法令タイトルを入力として受け取り、
        LLM（OpenAI）を用いて法令概要（summary）を生成する。

        本メソッドは **1 法令・1 要約** に責務を限定した
        最小単位のユーティリティであり、
        ループ処理・件数制御・キャッシュ更新は行わない。

        処理内容
        ----------
        1. law_title をプロンプトに埋め込み
        2. OpenAI API を 1 回呼び出し
        3. 生成された要約テキストをそのまま返却

        Parameters
        ----------
        law_title : str
            要約対象となる法令名（正式名称）。
        model : str, default "gpt-4o"
            使用する LLM モデル名。

        Returns
        -------
        str
            法令の概要要約文（100文字以内を想定）。

        Notes
        -----
        - 本メソッドは **DB・DataFrame・self.egov_law_records に一切依存しない**。
        - 再試行制御・件数制限・レート制御は上位メソッドで管理する。
        - Airflow 等のバッチ処理から安全に呼び出せるよう、
        副作用を持たない設計としている。
        """
        client = OpenAI()
        prompt = self.law_summary_base_prompt.format(law_title=law_title)
        resp = client.chat.completions.create(
            model=model,  # モデル名を変更すればgpt-5などもOK
            messages=[{"role": "user", "content": prompt}],
        )
        content = resp.choices[0].message.content

        return content

    def get_new_Categories(self, params: dict | None = None) -> pd.DataFrame:
        """
        M_CATEGORY に新規 insert すべきカテゴリを DataFrame 形式で生成する。
        ETL 下流の “Load 前処理” に該当する。

        処理内容:
        - e-Gov API からカテゴリ一覧を抽出（中流）
        - partyappdb の M_CATEGORY と差分類を取得
        - カテゴリ説明文を生成
        - id, name, description を行データとして DataFrame に整形

        Returns
        -------
        pandas.DataFrame
        新規追加すべきカテゴリ行の DataFrame。
        """

        egov_category_set = self.extract_Categories(params=params)
        MU = ModelUtils()
        partyapp_Category_df = MU.select_all_Categories()
        partyapp_Category_set = set(partyapp_Category_df["name"].values.tolist())
        # 新規Categoryを取得
        new_Categories = egov_category_set - partyapp_Category_set

        new_Categories = list(new_Categories)
        # debug
        # new_Categories = new_Categories[:1]

        # 更新レコードの作成
        data = []
        for nc in new_Categories:
            # idの取得
            Category_id = make_char18_id()
            # Categoryのdescriptionの取得
            Category_description = self.get_Category_description(nc)

            data.append([Category_id, nc, Category_description])

        return pd.DataFrame(data=data, columns=partyapp_Category_df.columns[:-2])

    def get_new_Laws(self) -> pd.DataFrame:
        """
        ETL 中流処理（差分抽出・Load 前処理）：
        e-Gov API 由来の法令データと partyappdb（T_LAW）を突き合わせ、
        **新規に insert すべき法令のみ**を pandas.DataFrame として生成する。

        本メソッドは、法令データの ETL における
        「中流の最終段（Load 直前）」を担う。

        前提条件
        ----------
        以下の中流処理が事前に完了していること。
        - extract_law_records() により、法令の一次事実が抽出されていること
        - build_law_urls() により、各法令に e-Gov URL が付与されていること
        （結果は self.egov_law_records に格納されている想定）

        処理内容
        ----------
        1. partyappdb から既存の T_LAW 全件を select_all_Laws() で取得
        2. law_id をキーとして e-Gov 側との差集合を計算
        3. 新規法令のみを抽出
        4. T_LAW に対応した列構成で pandas.DataFrame を生成

        Returns
        -------
        pandas.DataFrame
            T_LAW に新規 insert すべき法令行のみを保持した DataFrame。
            created_at / updated_at は DB 側で付与される前提のため含まれない。

        Raises
        ------
        RuntimeError
            enriched_law_records が空のまま呼び出された場合。

        Notes
        -----
        - 本メソッドは **DB への insert 処理は行わない**。
        insert は ModelUtils.insert_new_Laws() に責務を分離する。
        - 差分判定は law_id（e-Gov の一意ID）をキーとして行う。
        """
        new_law_records: list[dict[str, Any]] = []

        MU = ModelUtils()
        existing_Law_df = MU.select_all_Laws()
        existing_Law_df.head()

        # DB 側に存在する law_id 集合を作る
        existing_Law_id_set = set(existing_Law_df["law_id"].dropna().tolist())

        # e-Gov 側の law_id 集合を作る
        egov_law_id_set = {
            r["law_id"] for r in self.egov_law_records if r.get("law_id")
        }

        new_law_id_set = egov_law_id_set - existing_Law_id_set

        # law_id → record を復元する
        new_law_records = [
            r for r in self.egov_law_records if r.get("law_id") in new_law_id_set
        ]

        # DataFrame 用データ作成
        data = []

        for record in new_law_records:
            Law_id = make_char18_id()

            data.append(
                [
                    Law_id,
                    record.get("law_id"),
                    record.get("law_num"),
                    record.get("law_type"),
                    record.get("law_title"),
                    record.get("promulgation_date"),
                    record.get("amendment_enforcement_date"),
                    record.get("None"),  # summary は enrich_law_summaries() で付与
                    record.get("law_url"),
                ]
            )

        new_law_df = pd.DataFrame(
            data=data,
            columns=[
                "id",
                "law_id",
                "law_num",
                "law_type",
                "title",
                "promulgation_date",
                "enforcement_date",
                "summary",
                "law_url",
            ],
        )

        # キャッシュ更新
        self.new_law_df = new_law_df
        return new_law_df


class ModelUtils:
    """
    partyappdb（MariaDB）に対する基本的な CRUD 操作を扱うユーティリティ。
    他クラスが生成した DataFrame を受け取り、insertやselectを行う。

    本クラスは ETL の「下流（Load）」に属し、
    DB 操作を専任で担当するレイヤーである。
    """

    def __init__(self, db: Session | None = None):
        if db is None:
            self.db = SessionLocal()
        else:
            self.db = db

        # 変数初期化
        self.Category_df = pd.DataFrame()
        self.LawCategoryMap_df = pd.DataFrame()
        self.Law_df = pd.DataFrame()
        self.PartyLawRole_df = pd.DataFrame()
        self.Party_df = pd.DataFrame()

    def aggregate_party_role_flags(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        ETL 中流処理：
        同一 (law_id, party_id) の複数行を1行に統合し、
        submission_flag / vote_for_flag / vote_against_flag を
        OR 集約する。

        Parameters
        ----------
        df : pd.DataFrame
            get_new_PartyLawRoles() などで生成された、
            縦展開済みの候補データ。

        Returns
        -------
        pd.DataFrame
            フラグ統合済みの DataFrame。
            - 同一 (law_id, party_id) は1行に集約
            - NaN は False に変換
            - すべて bool 型に統一
        """
        if df.empty:
            return df

        flag_cols = [
            "submission_flag",
            "vote_for_flag",
            "vote_against_flag",
        ]

        for col in flag_cols:
            if col not in df.columns:
                df[col] = False

        # ここで明示的に bool 型へ変換
        for col in flag_cols:
            df[col] = df[col].fillna(False).astype(bool)

        grouped = df.groupby(["law_id", "party_id"], as_index=False).agg(
            {
                "submission_flag": "any",
                "vote_for_flag": "any",
                "vote_against_flag": "any",
            }
        )

        return grouped

    def generate_party_role_notes(
        self,
        aggregated_df: pd.DataFrame,
        matched_laws: list[dict],
    ) -> pd.DataFrame:
        """
        ETL 中流処理：
        集約済み PartyLawRole DataFrame に note 列を付与する。

        Parameters
        ----------
        aggregated_df : pd.DataFrame
            aggregate_party_role_flags() 後の DataFrame。
            law_id, party_id, *_flag を含む。

        matched_laws : list[dict]
            match_laws_with_bills_exact() の結果。
            bill_title を参照するために使用する。

        Returns
        -------
        pd.DataFrame
            note 列を追加した DataFrame。
        """
        if aggregated_df.empty:
            return aggregated_df

        # law_id → bill_title マップ作成
        law_title_map = {item["law_id"]: item["bill_title"] for item in matched_laws}

        notes = []

        for _, row in aggregated_df.iterrows():
            roles = []

            if row.get("submission_flag"):
                roles.append("submission")

            if row.get("vote_for_flag"):
                roles.append("vote_for")

            if row.get("vote_against_flag"):
                roles.append("vote_against")

            note_dict = {
                "bill_title": law_title_map.get(row["law_id"]),
                "roles": roles,
            }

            notes.append(json.dumps(note_dict, ensure_ascii=False))

        aggregated_df = aggregated_df.copy()
        aggregated_df["note"] = notes

        return aggregated_df

    def get_law_category_pairs(
        self,
        law_category_sources: list[dict[str, str]],
        strict_category: bool = True,
    ) -> list[dict[str, str]]:
        """
        ETL 中流処理（ID 解決）：
        e-Gov 由来の (law_info_law_id, category_name) ペアを、
        partyappdb 内部 ID (T_LAW.id, M_CATEGORY.id) に解決する。

        Parameters
        ----------
        law_category_sources : list[dict[str, str]]
            上流で抽出済みの法令-カテゴリ対応。
            例:
            {
                "law_info_law_id": "...",
                "category_name": "行政組織"
            }

        strict_category : bool, default True
            category 解決不能時の挙動。
            True の場合は例外、False の場合はスキップ。

        Returns
        -------
        list[dict[str, str]]
            以下のキーを持つ辞書のリスト。
            - law_id (T_LAW.id)
            - category_id (M_CATEGORY.id)
        """
        # --- DB 全件取得 ---
        Law_df = self.select_all_Laws()
        Category_df = self.select_all_Categories()

        # --- lookup 辞書作成 ---
        law_map = dict(zip(Law_df["law_id"], Law_df["id"]))
        category_map = dict(zip(Category_df["name"], Category_df["id"]))

        pairs: list[dict[str, str]] = []

        for pair in law_category_sources:
            raw_law_id = pair["law_info_law_id"]
            category_name = pair["category_name"]

            # law 解決
            law_id = law_map.get(raw_law_id)
            if not law_id:
                print(f"⚠️ skip law (not inserted yet): {raw_law_id}")
                continue

            # category 解決
            category_id = category_map.get(category_name)
            if not category_id:
                msg = f"❌ category not found: {category_name}"
                if strict_category:
                    raise RuntimeError(msg)
                print(msg)
                continue

            pairs.append(
                {
                    "law_id": law_id,
                    "category_id": category_id,
                }
            )

        return pairs

    def get_new_LawCategoryMaps(
        self,
        pairs: list[dict[str, str]],
    ) -> pd.DataFrame:
        """
        ETL 下流前処理（差分抽出）：
        解決済みの (law_id, category_id) 候補から、
        T_LAW_CATEGORY_MAP に未登録の組み合わせのみを抽出する。

        Parameters
        ----------
        pairs : list[dict[str, str]]
            get_law_category_pairs() により解決済みの ID ペア。
            例:
            {
                "law_id": "...",
                "category_id": "..."
            }

        Returns
        -------
        pandas.DataFrame
            新規に insert すべき law-category マッピング。
            列:
            - law_id
            - category_id
        """
        # --- ① 候補を DataFrame 化 ---
        pairs_df = pd.DataFrame(pairs, columns=["law_id", "category_id"])

        if pairs_df.empty:
            print("⚠️ no candidate pairs")
            pairs_df

        # --- ② 既存 MAP を取得 ---
        existing_df = self.select_all_LawCategoryMaps()

        existing_df = existing_df[["law_id", "category_id"]]

        # --- ③ 差集合を求める ---
        merged = pairs_df.merge(
            existing_df,
            on=["law_id", "category_id"],
            how="left",
            indicator=True,
        )

        new_map_df = merged[merged["_merge"] == "left_only"][["law_id", "category_id"]]

        return new_map_df

    def get_new_PartyLawRoles(
        self,
        candidates: list[dict],
        existing_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        ETL 下流前処理（差分抽出）：
        PartyLawRole 候補行から、
        既存の (law_id, party_id) 組み合わせを除外し、
        完全に新規な関係のみを抽出する。

        Parameters
        ----------
        candidates : list[dict]
            resolve_party_roles() の戻り値。
            各要素は以下のキーを持つ辞書。
            - law_id
            - party_id
            - submission_flag / vote_for_flag / vote_against_flag のいずれか

        existing_df : pandas.DataFrame
            select_all_PartyLawRoles() の戻り値。
            少なくとも以下のカラムを含むこと。
            - law_id
            - party_id

        Returns
        -------
        pandas.DataFrame
            完全に新規な PartyLawRole 行のみを含む DataFrame。
        """
        cand_df = pd.DataFrame(candidates)

        if cand_df.empty:
            return pd.DataFrame()

        # ----------------------------------
        # ② 既存 (law_id, party_id) の集合を作成
        # ----------------------------------
        existing_pairs = set(zip(existing_df["law_id"], existing_df["party_id"]))

        # ----------------------------------
        # ③ 新規行のみ抽出
        # ----------------------------------
        is_new = ~cand_df.apply(
            lambda r: (r["law_id"], r["party_id"]) in existing_pairs,
            axis=1,
        )

        new_partylawrole_df = cand_df[is_new].reset_index(drop=True)
        return new_partylawrole_df

    def insert_new_Categories(self, new_Category_df: pd.DataFrame):
        """
        get_new_Categories で生成されたカテゴリ DataFrame を受け取り、
        M_CATEGORY に 1 行ずつ insert する。

        処理の流れ:
        - 既存カテゴリの DataFrame を取得
        - name をキーに差分を判定
        - 追加カテゴリについて SQLAlchemy ORM で insert
        - コミット／ロールバックを適切に制御

        Parameters
        ----------
        new_Category_df : pandas.DataFrame
        id, name, description を含むカテゴリ DataFrame。
        """
        # 追加Categoryと既存Categoryをdf1, df2にセット
        df1 = new_Category_df
        if self.Category_df.shape[0] == 0:
            df2 = self.select_all_Categories()
        else:
            df2 = self.Category_df

        # 差分抽出(こちらでも差分チェックをつける)
        new_df = df1[~df1["name"].isin(df2["name"])]

        # 差分(新カテゴリ)を1行ずつinsert
        db = self.db
        for i, s in new_df.iterrows():
            try:
                new_category = Category(
                    id=s["id"],
                    name=s["name"],
                    description=s["description"],
                    created_at=datetime.now(),
                    updated_at=datetime.now(),
                )

                db.add(new_category)
                db.commit()
                db.refresh(new_category)  # 返却値がある場合は念のため

                print("Inserted:", new_category.name)

            except Exception as e:
                db.rollback()
                raise
            finally:
                db.close()

            # キャッシュ更新
            self.Category_df = self.select_all_Categories()

    def insert_new_LawCategoryMaps(self, new_map_df: pd.DataFrame) -> None:
        """
        ETL 下流処理（Load）：
        get_new_LawCategoryMaps() により抽出された
        **新規 (law_id, category_id) ペア**を、
        partyappdb の T_LAW_CATEGORY_MAP テーブルへ insert する。

        本メソッドは **DB 書き込み専用** の責務を持ち、
        差分判定・ID 解決・e-Gov 参照などの判断ロジックは一切含まない。

        処理内容
        ----------
        1. new_map_df を 1 行ずつ走査
        2. 各行について LawCategoryMap ORM オブジェクトを生成
        3. created_at / updated_at を付与して insert
        4. 各 insert ごとに commit / rollback を制御
        5. insert 完了後、T_LAW_CATEGORY_MAP の全件キャッシュを更新

        Parameters
        ----------
        new_map_df : pandas.DataFrame
            T_LAW_CATEGORY_MAP に insert すべき新規行のみを保持した DataFrame。
            以下のカラムを含むことを前提とする。

            - law_id (T_LAW.id)
            - category_id (M_CATEGORY.id)

        Returns
        -------
        None

        Raises
        ------
        Exception
            DB insert 中に例外が発生した場合は rollback を行い、
            例外を呼び出し元へ送出する。

        Notes
        -----
        - 本メソッドは **冪等性を前段の差分抽出に依存**する。
          ここでは重複チェックは行わない。
        - 主キーは (law_id, category_id) の複合キーであることを前提とする。
        - トランザクション境界は 1 行単位とし、
          一部失敗時でも他レコードへの影響を最小化する設計としている。
        - DB セッションの close は本メソッドでは行わない。
        """
        db = self.db

        for idx, row in new_map_df.iterrows():
            try:
                new_map = LawCategoryMap(
                    law_id=row["law_id"],
                    category_id=row["category_id"],
                    created_at=datetime.now(),
                    updated_at=datetime.now(),
                )

                db.add(new_map)
                db.commit()

                print(
                    "Inserted LawCategoryMap:",
                    row["law_id"],
                    row["category_id"],
                )

            except Exception as e:
                db.rollback()
                print(
                    "❌ Insert failed:",
                    row["law_id"],
                    row["category_id"],
                    e,
                )
                raise

            # キャッシュ更新
            self.LawCategoryMap_df = self.select_all_LawCategoryMaps()

    def insert_new_Laws(self, new_law_df: pd.DataFrame) -> None:
        """
        ETL 下流処理（Load）：
        get_new_Laws() により生成された新規法令 DataFrame を受け取り、
        partyappdb（MariaDB）の T_LAW テーブルへ insert を行う。

        本メソッドは **DB 書き込み専用** の責務を持ち、
        法令データの取得・抽出・要約・差分判定などの判断ロジックは一切含まない。

        処理内容
        ----------
        1. new_law_df が空の場合は何もせず終了
        2. T_LAW の既存レコードを select_all_Laws() で取得（キャッシュ再利用可）
        3. law_id をキーとして重複行を除外（二重安全）
        4. 差分となる法令のみを SQLAlchemy ORM を用いて 1 行ずつ insert
        5. 各 insert ごとに commit / rollback を制御
        6. insert 完了後、T_LAW のキャッシュを最新状態に更新

        Parameters
        ----------
        new_law_df : pandas.DataFrame
            get_new_Laws() により生成された DataFrame。
            以下のカラムを含むことを前提とする。

            - id
            - law_id
            - law_num
            - law_type
            - title
            - promulgation_date
            - enforcement_date
            - summary
            - law_url

        Returns
        -------
        None

        Raises
        ------
        Exception
            DB insert 中に例外が発生した場合は rollback を行い、
            呼び出し元へ例外を送出する。

        Notes
        -----
        - 本メソッドは **冪等性を担保** するため、
        law_id をキーとした二重 insert 防止処理を内部で行う。
        - created_at / updated_at は insert 時点で付与される。
        - トランザクション境界は 1 行単位とし、
        一部失敗時でも他レコードへの影響を最小化する設計としている。
        - 本メソッドは Airflow 等の定期実行から呼ばれることを想定している。
        """
        db = self.db

        for idx, row in new_law_df.iterrows():
            try:
                new_law = Law(
                    id=row["id"],
                    law_id=row["law_id"],
                    law_num=row["law_num"],
                    law_type=row["law_type"],
                    title=row["title"],
                    promulgation_date=row["promulgation_date"],
                    enforcement_date=row["enforcement_date"],
                    summary=row["summary"],
                    law_url=row["law_url"],
                    created_at=datetime.now(),
                    updated_at=datetime.now(),
                )

                db.add(new_law)
                db.commit()
                db.refresh(new_law)

                print("Inserted:", new_law.law_id, new_law.title)

            except Exception as e:
                db.rollback()
                print("❌ Insert failed:", row["law_id"], e)
                raise

            # キャッシュ更新
            self.Law_df = self.select_all_Laws()

    def insert_new_Parties(self, new_party_df: pd.DataFrame) -> None:
        """
        ETL 下流処理（Load）：
        get_new_Parties() で生成された新規政党 DataFrame を受け取り、
        partyappdb（MariaDB）の M_PARTY テーブルへ insert を行う。

        本メソッドは **DB 書き込み専用** の責務を持ち、
        差分判定・正規化・メタ情報生成などの判断ロジックは一切含まない。

        処理内容
        ----------
        1. 既存 M_PARTY の全件を select_all_Parties() で取得（キャッシュ再利用あり）
        2. name をキーとして new_party_df との重複行を除外
        3. 差分となる政党のみを SQLAlchemy ORM を用いて 1 行ずつ insert
        4. 各 insert ごとに commit / rollback を適切に制御
        5. insert 完了後、最新の M_PARTY をキャッシュ更新する

        Parameters
        ----------
        new_party_df : pandas.DataFrame
            get_new_Parties() により生成された DataFrame。

        Returns
        -------
        None

        Raises
        ------
        Exception
            DB insert 中に例外が発生した場合は rollback を行い、
            呼び出し元へ例外を送出する。

        補足
        ----
        - created_at / updated_at は DB insert 時点で自動付与される。
        - 本メソッドは冪等性を担保するためname をキーとした二重 insert 防止処理を内部で行う。
        - トランザクション境界は 1 行単位とし、
        一部失敗時でも他レコードへの影響を最小化する設計としている。
        """
        if new_party_df.empty:
            print("No new parties to insert.")
            return

        # 既存 Party を取得（二重安全）
        if self.Party_df.shape[0] == 0:
            existing_df = self.select_all_Parties()
        else:
            existing_df = self.Party_df

        # name をキーに差分抽出
        insert_df = new_party_df[~new_party_df["name"].isin(existing_df["name"])]

        db = self.db

        for _, row in insert_df.iterrows():
            try:
                new_party = Party(
                    id=row["id"],
                    name=row["name"],
                    short_name=row["short_name"],
                    founded_on=row["founded_on"],
                    dissolved_on=row["dissolved_on"],
                    created_at=datetime.now(),
                    updated_at=datetime.now(),
                )

                db.add(new_party)
                db.commit()
                db.refresh(new_party)

                print("Inserted Party:", new_party.name)

            except Exception as e:
                db.rollback()
                print("❌ Insert failed:", row["name"])
                raise

            # キャッシュ更新
            self.Party_df = self.select_all_Parties()

    def insert_new_PartyLawRoles(self, new_df: pd.DataFrame) -> None:
        """
        ETL 下流処理（Load）：
        新規 T_PARTY_LAW_ROLE レコードを DB に insert する。

        Parameters
        ----------
        new_df : pandas.DataFrame
            aggregate_party_role_flags() と note 生成後の DataFrame。
            以下のカラムを含むことを前提とする。

            - law_id
            - party_id
            - submission_flag
            - vote_for_flag
            - vote_against_flag
            - note

        Notes
        -----
        - 本メソッドは既存データの更新を行わない。
        - 失敗時は rollback する。
        - insert 成功後は PartyLawRole_df を再取得してキャッシュ更新する。
        """
        if new_df.empty:
            print("⚠️ No new PartyLawRole rows to insert.")
            return

        db = self.db

        for _, row in new_df.iterrows():
            try:
                new_role = PartyLawRole(
                    law_id=row["law_id"],
                    party_id=row["party_id"],
                    submission_flag=bool(row.get("submission_flag", False)),
                    vote_for_flag=bool(row.get("vote_for_flag", False)),
                    vote_against_flag=bool(row.get("vote_against_flag", False)),
                    note=row.get("note"),
                    created_at=datetime.now(),
                    updated_at=datetime.now(),
                )

                db.add(new_role)
                db.commit()

                print(
                    "Inserted PartyLawRole:",
                    row["law_id"],
                    row["party_id"],
                )

            except Exception as e:
                db.rollback()
                print(
                    "❌ Insert failed:",
                    row["law_id"],
                    row["party_id"],
                    e,
                )
                raise

        # キャッシュ更新
        self.PartyLawRole_df = self.select_all_PartyLawRoles()

    def select_all_Categories(self) -> pd.DataFrame:
        """
        M_CATEGORY の全レコードを取得し、DataFrame に変換して返す。
        ETL 下流の “現状把握” として用いられる。

        Returns
        -------
        pandas.DataFrame
            M_CATEGORY の全行を id, name, description,
            created_at, updated_at 列として保持した DataFrame。
        """
        columns = Category.__table__.columns.keys()
        data = self.db.query(Category).all()
        self.Category_df = pd.DataFrame(
            columns=columns,
            data=[
                (d.id, d.name, d.description, d.created_at, d.updated_at) for d in data
            ],
        )

        return self.Category_df

    def select_all_LawCategoryMaps(self) -> pd.DataFrame:
        """
        ETL 下流処理（参照専用）：
        partyappdb（MariaDB）に存在する T_LAW_CATEGORY_MAP の全レコードを取得し、
        pandas.DataFrame として整形・保持する。

        本テーブルは「法令 × カテゴリ」の多対多対応を表す中間テーブルであり、
        差分 insert 判定や冪等性担保のために全件参照される。

        Returns
        -------
        pandas.DataFrame
            T_LAW_CATEGORY_MAP の全行を以下の列構成で保持した DataFrame。
            - law_id
            - category_id
            - created_at
            - updated_at

        Notes
        -----
        - 本メソッドは **参照専用** であり、insert / update / delete は行わない。
        - 取得結果は self.LawCategoryMap_df にキャッシュされ、
        get_new_LawCategoryMaps() 等の差分判定処理で再利用される。
        - 主キーは (law_id, category_id) の複合キーである点に注意。
        """
        columns = LawCategoryMap.__table__.columns.keys()
        data = self.db.query(LawCategoryMap).all()

        self.LawCategoryMap_df = pd.DataFrame(
            columns=columns,
            data=[
                (
                    d.law_id,
                    d.category_id,
                    d.created_at,
                    d.updated_at,
                )
                for d in data
            ],
        )

        return self.LawCategoryMap_df

    def select_all_Laws(self) -> pd.DataFrame:
        """
        ETL 下流処理（現状把握）：
        partyappdb（MariaDB）に存在する T_LAW の全レコードを取得し、
        pandas.DataFrame として整形・保持する。

        本メソッドは **差分判定の基準となる既存データ取得** を目的とし、
        insert / update / delete といった書き込み処理は一切行わない。

        主な利用箇所
        ------------
        - e-Gov 由来の法令データとの差集合判定
        - 新規法令のみを抽出する ETL 中流処理の入力
        - insert_new_Laws 実行前の安全確認

        Returns
        -------
        pandas.DataFrame
            T_LAW の全行を以下の列構成で保持した DataFrame。

            - id
            - law_id
            - law_num
            - law_type
            - title
            - promulgation_date
            - enforcement_date
            - summary
            - law_url
            - created_at
            - updated_at

        Notes
        -----
        - 取得結果は self.Law_df にキャッシュされ、後続の差分判定処理で再利用される。
        - 本メソッドは DB の状態をそのまま反映する「参照専用処理」である。
        """
        columns = Law.__table__.columns.keys()
        data = self.db.query(Law).all()
        self.Law_df = pd.DataFrame(
            columns=columns,
            data=[
                (
                    d.id,
                    d.law_id,
                    d.law_num,
                    d.law_type,
                    d.title,
                    d.promulgation_date,
                    d.enforcement_date,
                    d.summary,
                    d.law_url,
                    d.created_at,
                    d.updated_at,
                )
                for d in data
            ],
        )

        return self.Law_df

    def select_all_PartyLawRoles(self) -> pd.DataFrame:
        """
        ETL 下流処理（参照専用）：
        T_PARTY_LAW_ROLE の全レコードを取得し、
        pandas.DataFrame として返す。

        Returns
        -------
        pandas.DataFrame
            以下のカラムを含む DataFrame。
            - law_id
            - party_id
            - submission_flag
            - vote_for_flag
            - vote_against_flag
            - note
            - created_at
            - updated_at
        """
        columns = PartyLawRole.__table__.columns.keys()
        data = self.db.query(PartyLawRole).all()

        self.PartyLawRole_df = pd.DataFrame(
            columns=columns,
            data=[
                (
                    d.law_id,
                    d.party_id,
                    d.submission_flag,
                    d.vote_for_flag,
                    d.vote_against_flag,
                    d.note,
                    d.created_at,
                    d.updated_at,
                )
                for d in data
            ],
        )

        return self.PartyLawRole_df

    def select_all_Parties(self) -> pd.DataFrame:
        """
        ETL 下流処理：
        partyappdb（MariaDB）に存在する M_PARTY の全レコードを取得し、
        pandas.DataFrame として整形・保持する。

        Parameters
        ----------
        self : ModelUtils
            DB セッションを保持した ModelUtils インスタンス。

        Returns
        -------
        pandas.DataFrame
            M_PARTY の全行を以下の列構成で保持した DataFrame。
            - id
            - name
            - short_name
            - founded_on
            - dissolved_on
            - created_at
            - updated_at

        補足
        ----
        - 本メソッドは DB の状態をそのまま反映する「参照専用処理」であり、insert / update は行わない。
        - 取得結果は self.Party_df にキャッシュされ、後続の差分判定処理で再利用される。
        """
        columns = Party.__table__.columns.keys()
        data = self.db.query(Party).all()
        self.Party_df = pd.DataFrame(
            columns=columns,
            data=[
                (
                    d.id,
                    d.name,
                    d.short_name,
                    d.founded_on,
                    d.dissolved_on,
                    d.created_at,
                    d.updated_at,
                )
                for d in data
            ],
        )

        return self.Party_df


class SmartNewsScraper(BaseApiClient):
    """
    SmartNews「国会議案データベース：衆議院」の JSON を扱うクライアント。
    URL:https://github.com/smartnews-smri/house-of-representatives

    本クラスは partyapp の ETL パイプラインにおいて、
    議案データベースから M_PARTY に登録すべき政党情報を
    取り出すための役割を担う。

    ETL における位置づけ
    ----------------------
    - 上流: /data/gian_summary.json を GitHub Raw から取得する
    - 中流: 提出会派（政党名）をユニーク集合として抽出する
    - 下流: 既存 M_PARTY と比較し、新規政党分の行データを
            pandas.DataFrame として生成する

    備考
    ----
    SmartNews の国会議案データベースは REST API ではなく、
    GitHub 上の静的 JSON ファイルで提供されているため、
    offset/limit のページングは不要で 1 回の取得で全量が揃う。
    """

    SMARTNEWS_BASE_URL: str = (
        "https://raw.githubusercontent.com/"
        "smartnews-smri/house-of-representatives/main"
    )

    # ===============================
    # gian.json index definitions
    # ===============================
    # ===== bill（議案） =====
    IDX_BILL_TITLE = 3
    IDX_BILL_RESULT = 5
    IDX_SUBMISSION_PARTIES = 7
    IDX_HISTORY = 10

    # ===== history（経過情報） =====
    IDX_HOUSE_VOTE_FOR = 14
    IDX_HOUSE_VOTE_AGAINST = 15

    # ===============================
    # party role mapping definitions
    # ===============================
    # 議案データ（gian.json）から抽出した
    # 「政党の関与ロール項目」と、
    # T_PARTY_LAW_ROLE に立てるフラグ名の対応定義。
    #
    # key   : extract_bill_roles() が生成する議案ロール項目名
    # value : T_PARTY_LAW_ROLE における role フラグ名
    ROLE_FIELDS = {
        "submission_parties": "submission_flag",
        "house_vote_for": "vote_for_flag",
        "house_vote_against": "vote_against_flag",
    }

    def __init__(self, base_url: str | None = None, wait: int = 0) -> None:
        """
        Parameters
        ----------
        base_url : str | None
            SmartNews 議案データベースの GitHub Raw ベース URL。
            None の場合はデフォルトの SMARTNEWS_BASE_URL を使用する。
        wait : int, default 0
            将来的なレート制御用の待機秒数。現時点では未使用。
        """
        super().__init__(api_server_url=base_url or self.SMARTNEWS_BASE_URL, wait=wait)

        # キャッシュ
        # ETL 上流で取得した /data/gian_summary.json
        self.gian_summary: list[dict[str, Any]] = []
        # ETL 中流で取得した /data/gian_summary.json の提出会派セット
        self.parties: set[str] = set()
        # ETL 上流で取得した /data/gian_summary.json の成立議案
        self.passed_bills: list[list] = []
        # ETL 中流で取得した parties の正規化セット
        self.normalized: set[str] = set()
        # ETL 中流で取得した entities の正規化辞書
        self.entities: dict[str, dict[str, Any]] = {}
        # ETL 下流で利用する既存政党 DataFrame
        self.Party_df: pd.DataFrame = pd.DataFrame()
        # ETL 下流で利用する新規政党 DataFrame
        self.new_party_df: pd.DataFrame = pd.DataFrame()
        # OpenAI で政党メタ情報を生成する際のベースプロンプト（予定）
        self.party_description_base_prompt: str = (
            "{party_name}という政党の略称・成立日・解散日を、"
            "日本語で簡潔に回答してください。"
        )

    def enrich_party_metadata(self) -> list[dict[str, Any]]:
        """
        ETL 中流処理（正規化・意味付与）：
        正規化済みの政党名集合に対して LLM（OpenAI）を用いた意味解釈を行い、
        表記ゆれ・略称・別名を「同一政党（canonical）」へ集約する。

        本メソッドの役割は以下の通り。

        - normalize_parties() により得られた政党名（生データ由来）を入力とする
        - 各政党名について、正式名称（canonical_name）を 1 つに特定する
        - 略称（short_name）、成立日、解散日を付与する
        - canonical_name をキーとした辞書に集約し、重複を排除する
        （例：「民主」「民主党」→ canonical_name =「民主党」）

        重要な設計方針
        ----------------
        - 本メソッドは **DB への書き込みを行わない**
        - LLM の解釈結果を「正」とし、曖昧または不明な政党は除外する
        - 辞書キーによる上書きを利用し、集合（set）的な重複排除を行う
        - 結果は後続の ETL 下流（DataFrame 化・DB insert）で利用する

        Returns
        -------
        dict[str, dict[str, Any]]
            canonical_name をキーとした政党メタ情報辞書。

            例:
            {
                "民主党": {
                    "canonical_name": "民主党",
                    "short_name": "民主",
                    "founded_on": "1998-04-27",
                    "dissolved_on": "2016-03-27",
                    "input_name": "民主"
                },
                ...
            }

        Notes
        -----
        - self.entities に結果をキャッシュする
        - OpenAI API の応答形式変更に備え、JSON parse は safe_parse_json に委譲する
        """
        if not self.normalized:
            self.normalize_parties()

        client = OpenAI()
        entities: dict[str, dict[str, Any]] = {}

        for party_name in self.normalized:
            print("processing:", party_name)

            prompt = f"""
            次の日本の政党名について、
            それが指す正式な政党を 1 つに特定してください。

            入力名: {party_name}

            以下の JSON 形式で出力してください。
            出力は JSON のみ。

            {{
            "canonical_name": "...",
            "short_name": "...",
            "founded_on": "YYYY-MM-DD or null",
            "dissolved_on": "YYYY-MM-DD or null"
            }}
            """

            resp = client.chat.completions.create(
                model="gpt-4o",
                messages=[{"role": "user", "content": prompt}],
            )

            content = resp.choices[0].message.content
            print("raw content:", content)

            try:
                data = self.safe_parse_json(content)
            except Exception as e:
                print("❌ parse failed:", party_name, e)
                continue

            canonical = data.get("canonical_name")
            if not canonical or canonical == "N/A":
                print("⚠️ skip ambiguous:", party_name)
                continue
            data["input_name"] = party_name  # 追跡用

            # canonical_name をキーにして重複排除
            entities[canonical] = data

        # キャッシュ更新
        self.entities = entities
        return entities

    def extract_bill_roles(
        self,
        passed_bills: list[list[Any]],
    ) -> list[dict[str, Any]]:
        """
        ETL 中流処理：
        「成立」した議案データから、
        法令 × 政党の役割判定に必要な最小情報を抽出する。

        本メソッドは以下の情報を議案単位で抽出する。

        - 議案タイトル
        - 議案提出会派
        - 衆議院審議時 賛成会派
        - 衆議院審議時 反対会派

        Parameters
        ----------
        passed_bills : list[list[Any]]
            filter_passed_bills() により抽出された「成立議案」の配列。
            各要素は gian.json 由来の index ベース配列。

        Returns
        -------
        list[dict[str, Any]]
            議案ごとの役割情報を保持した辞書のリスト。

            例:
            {
                "bill_title": "...",
                "submission_parties": [...],
                "house_vote_for": [...],
                "house_vote_against": [...]
            }

        Notes
        -----
        - 本メソッドは DB への insert を行わない。
        - 抽出結果は T_PARTY_LAW_ROLE 生成の中間データとして使用する。
        - 不明・空データは空配列として扱い、例外は送出しない。
        """
        results: list[dict] = []

        for bill in passed_bills:
            try:
                # -----------------------------
                # bill レベル
                # -----------------------------
                title = bill[self.IDX_BILL_TITLE]

                submission_raw = bill[self.IDX_SUBMISSION_PARTIES]
                submission_parties = (
                    [p.strip() for p in submission_raw.split(";") if p.strip()]
                    if submission_raw
                    else []
                )

                # -----------------------------
                # history レベル（通常 1 件）
                # -----------------------------
                history = bill[self.IDX_HISTORY]
                if not history or not history[0]:
                    continue

                h = history[0]

                house_vote_for = h[self.IDX_HOUSE_VOTE_FOR]
                house_vote_against = h[self.IDX_HOUSE_VOTE_AGAINST]

                vote_for = (
                    [p.strip() for p in house_vote_for.split(";") if p.strip()]
                    if house_vote_for
                    else []
                )
                vote_against = (
                    [p.strip() for p in house_vote_against.split(";") if p.strip()]
                    if house_vote_against
                    else []
                )

                results.append(
                    {
                        "bill_title": title,
                        "submission_parties": submission_parties,
                        "house_vote_for": vote_for,
                        "house_vote_against": vote_against,
                    }
                )

            except (IndexError, TypeError) as e:
                print("⚠️ skip invalid bill:", e)
                continue
        return results

    def extract_Parties(self) -> set[str]:
        """
        ETL 中流処理：
        SmartNews「国会議案データベース：衆議院」から取得した
        gian_summary（生データ）を入力とし、
        提出会派名をそのままの表記で抽出・重複排除する。

        本メソッドは「正規化・分解」を一切行わず、
        SmartNews が提供する会派表記を忠実に保存することを目的とする。
        （例：「民主党・無所属クラブ」も 1 要素として扱う）

        Parameters
        ----------
        self : SmartNewsScraper
            gian_summary を内部に保持している SmartNewsScraper インスタンス。
            fetch_all() が事前に実行されていることを前提とする。

        Returns
        -------
        set[str]
            提出会派名のユニーク集合。
            各要素は SmartNews 上の会派表記そのままの文字列。
        """
        if not self.gian_summary:
            self.fetch_all()

        parties: set[str] = set()

        for row in self.gian_summary:
            # 提出会派は index=7
            raw = row[7]

            if not raw:
                continue

            # ";" 区切りで分解し、前後空白を除去
            for name in raw.split(";"):
                name = name.strip()
                if name:
                    parties.add(name)

        # キャッシュ更新
        self.parties = parties
        return parties

    def fetch_all(self, limit: int | None = None) -> list[list[Any]]:
        """
        ETL 上流処理：
        SmartNews「国会議案データベース：衆議院」から
        /data/gian_summary.json を GitHub Raw 経由で取得する。

        Parameters
        ----------
        limit : int | None, optional
            取得件数の上限。
            指定した場合は先頭から limit 件のみ返す。
            主に Notebook などでのデバッグ用途を想定。
            None の場合は全件取得する。

        Returns
        -------
        list[list[Any]]
            取得した議案データのリスト。
            各行は配列形式で提供され、提出会派は index=7 に格納されている。
        """
        url = f"{self.base_url}/data/gian_summary.json"
        res = requests.get(url)
        res.raise_for_status()

        data = res.json()

        if limit is not None:
            data = data[:limit]

        # キャッシュ更新
        self.gian_summary = data
        return data

    def filter_passed_bills(self, bills: list[list]) -> list[list]:
        """
        ETL 上流処理：
        議案配列から「成立」した議案のみを抽出する。

        Parameters
        ----------
        bills : list[list]
            fetch_all() により取得した議案データの配列。

        Returns
        -------
        list[list]
            成立議案のみを含む配列。

        Notes
        -----
        - 本メソッドは ETL 上流の「入口フィルタ」として使用する。
        - ここを通過したデータのみが LAW との対応付け対象となる。
        """
        passed_bills = [bill for bill in bills if self.is_passed_bill(bill)]
        self.passed_bills = passed_bills
        return passed_bills

    def get_new_Parties(self) -> pd.DataFrame:
        """
        ETL 下流処理（Load 前処理）：
        SmartNews 由来の政党データと partyappdb（M_PARTY）を突き合わせ、
        **新規に insert すべき政党のみ**を pandas.DataFrame として生成する。

        本メソッドは以下の処理結果を前提とする。

        前提条件
        ----------
        - extract_Parties() により提出会派の生表記が抽出されていること
        - normalize_parties() により表記ゆれが分解・正規化されていること
        - enrich_party_metadata() により、正規化済み政党について
        canonical_name / short_name / founded_on / dissolved_on が確定していること

        処理内容
        ----------
        1. enrich_party_metadata() により得られた entities（正規化済み政党辞書）を取得
        2. partyappdb の M_PARTY 全件を ModelUtils.select_all_Parties() で取得
        3. 政党名（name）をキーに差集合を計算し、新規政党のみを抽出
        4. 新規政党についてDataFrame を生成

        Returns
        -------
        pandas.DataFrame
            M_PARTY に新規 insert すべき政党行のみを保持した DataFrame。
            created_at / updated_at は DB 側で付与される前提のため含まれない。

        Raises
        ------
        RuntimeError
            enrich_party_metadata() が事前に実行されておらず、
            entities が空のまま呼び出された場合。

        補足
        ----
        - 本メソッドは **DB への insert 自体は行わない**。
        insert 処理は ModelUtils 側に責務を分離する。
        - 差分判定は name（正式政党名）をキーとして行う。
        """
        if not self.entities:
            raise RuntimeError(
                "entities is empty. enrich_party_metadata() must be called first."
            )

        sns_party_set = set(self.entities)

        MU = ModelUtils()
        partyapp_Party_df = MU.select_all_Parties()
        existing_Party_set = set(partyapp_Party_df["name"].values.tolist())

        # 新規 Party を取得
        new_Parties = sns_party_set - existing_Party_set

        # debug
        # new_Parties = list(new_Parties)
        # new_Parties = new_Parties[:1]

        data = []
        for np in new_Parties:
            Party_id = make_char18_id()
            entity = self.entities[np]

            data.append(
                [
                    Party_id,
                    np,
                    entity.get("short_name"),
                    entity.get("founded_on"),
                    entity.get("dissolved_on"),
                ]
            )

        new_party_df = pd.DataFrame(
            data=data,
            columns=[
                "id",
                "name",
                "short_name",
                "founded_on",
                "dissolved_on",
            ],
        )

        # キャッシュ更新
        self.new_party_df = new_party_df
        return new_party_df

    def is_passed_bill(self, bill: list) -> bool:
        """
        ETL 上流処理：
        議案データ（gian.json の1件）が「成立」しているかを判定する。

        Parameters
        ----------
        bill : list
            gian.json における議案1件分の配列データ。

        Returns
        -------
        bool
            審議結果が「成立」の場合 True、それ以外は False。

        Notes
        -----
        - 本メソッドは「1議案のみ」を対象とする。
        - fetch_all() が返す「議案配列全体」を直接渡してはならない。
        - ETL 上流におけるフィルタ条件専用。
        """
        try:
            return bill[self.IDX_BILL_RESULT] == "成立"
        except (IndexError, TypeError):
            return False

    def match_laws_with_bills_exact(
        self,
        Law_df: pd.DataFrame,
        bill_roles: list[dict],
    ) -> list[dict]:
        """
        ETL 中流処理（法令 × 議案 対応付け：完全一致フェーズ）：

        T_LAW.title と、議案データベース（gian.json）由来の
        議案タイトル（bill_title）を **完全一致** で照合し、
        対応付け可能な法令のみを抽出する。

        本メソッドは、後続の政党ロール解決
        （提出会派・賛成会派・反対会派の紐づけ）の
        **前提となる対応関係を確定させるためのもの**である。

        処理方針
        ----------
        - 照合は「完全一致」のみを対象とする
        - 一致しない議案は例外を投げず、ログ出力のうえスキップする
        - 曖昧な対応付けや推測は一切行わない

        Parameters
        ----------
        Law_df : pandas.DataFrame
            select_all_Laws() により、partyappdb.T_LAW から取得した法令 DataFrame。
            以下のカラムを含むことを前提とする。

            - id : 内部法令ID（CHAR18）
            - title : 法令タイトル（正式名称）

        bill_roles : list[dict]
            extract_bill_roles() により生成された議案ロール情報。
            各要素は以下のキーを持つ辞書であることを想定する。

            - bill_title : 議案タイトル
            - submission_parties : 提出会派（list[str]）
            - house_vote_for : 衆議院審議時 賛成会派（list[str]）
            - house_vote_against : 衆議院審議時 反対会派（list[str]）

        Returns
        -------
        list[dict]
            法令と議案の対応付けが成功したデータのみを含むリスト。
            各要素は以下のキーを持つ。

            - law_id : T_LAW.id
            - bill_title
            - submission_parties
            - house_vote_for
            - house_vote_against

        Notes
        -----
        - 本メソッドは **DB への insert / update を行わない**
        - 表記ゆれ・部分一致・正規化・LLM 補助は本メソッドでは扱わない
        - 一致しなかった議案は「未対応」としてログ出力し、
        後続フェーズでの対応（正規化・LLM補助）の判断材料とする
        - 完全一致で得られた結果は、
        本 ETL パイプラインにおける **高信頼データの基準集合**となる
        """
        law_title_map = dict(zip(Law_df["title"], Law_df["id"]))

        matched = []
        unmatched = []

        for bill in bill_roles:
            bill_title = bill["bill_title"]

            law_id = law_title_map.get(bill_title)

            if not law_id:
                print(f"⚠️ unmatched bill title: {bill_title}")
                unmatched.append(bill_title)
                continue

            matched.append({"law_id": law_id, **bill})
            print(f"matched: {len(matched)}, unmatched: {len(unmatched)}")

        return matched

    def match_laws_with_bills_normalized(
        self,
        Law_df: pd.DataFrame,
        bill_roles: list[dict],
    ) -> list[dict]:
        """
        ETL 中流処理（法令 × 議案 対応付け：正規化一致フェーズ）：

        議案タイトルを normalize_bill_title() により正規化した上で、
        T_LAW.title と照合し、対応可能な法令のみを抽出する。

        本メソッドは「完全一致フェーズで漏れた候補を救済する」
        ための第2段階マッチング戦略である。

        処理方針
        ----------
        1. 議案タイトルを正規化
        2. 正規化後タイトルをキーに T_LAW.title と照合
        3. 一致した場合のみ対応付け
        4. 一致しない議案はログ出力してスキップ

        Parameters
        ----------
        Law_df : pandas.DataFrame
            T_LAW の全件 DataFrame。
            以下のカラムを含むことを前提とする。
            - id
            - title

        bill_roles : list[dict]
            extract_bill_roles() により生成された議案ロール情報。

        Returns
        -------
        list[dict]
            正規化一致に成功した法令 × 議案データのみを含むリスト。
            各要素は以下のキーを持つ。

            - law_id
            - bill_title
            - submission_parties
            - house_vote_for
            - house_vote_against

        Notes
        -----
        - 本メソッドは DB 書き込みを行わない。
        - 完全一致よりも信頼度は一段下がる。
        - 将来的に部分一致・正規表現一致を追加する場合も、
        本フェーズに段階的に拡張する設計とする。
        - 本メソッド単体では冪等性を保証しない。
        重複排除はパイプライン側で行う。
        """
        law_title_map = dict(zip(Law_df["title"], Law_df["id"]))

        matched = []

        for bill in bill_roles:
            normalized_title = self.normalize_bill_title(bill["bill_title"])
            law_id = law_title_map.get(normalized_title)

            if not law_id:
                print(f"⚠️ unmatched (normalized): {bill['bill_title']}")
                continue

            matched.append({"law_id": law_id, **bill})

        return matched

    def normalize_bill_title(self, title: str) -> str:
        """
        ETL 中流処理（議案タイトル正規化）：

        SmartNews 議案データベース由来の議案タイトルを、
        T_LAW.title との照合に適した形式へ正規化する。

        本メソッドは「比較可能な形へ整える」ことのみを責務とし、
        DB 参照や一致判定は行わない。

        現在の正規化ルール
        ------------------
        - 末尾の「案」を除去する
        例:
            生産性向上特別措置法案 → 生産性向上特別措置法
            ○○法案 → ○○法

        Parameters
        ----------
        title : str
            gian.json 由来の議案タイトル。

        Returns
        -------
        str
            正規化後の議案タイトル。
            一致判定に使用可能な比較用文字列。

        Notes
        -----
        - 本メソッドは可逆変換を保証しない。
        - 正規化ロジックは段階的に拡張可能（将来の部分一致・記号除去等）。
        - 正規化の責務は SmartNewsScraper に属する。
        """
        if title.endswith("案"):
            return title[:-1]
        return title

    def normalize_parties(self) -> set[str]:
        """
        ETL 中流処理：
        提出会派名を抽出した上で、複合表記を分解・正規化する。

        内部で extract_Parties() を呼び出し、
        「民主党・無所属クラブ」のような表記を
        個別の政党名に分解する。

        Parameters
        ----------
        self : SmartNewsScraper
            SmartNewsScraper インスタンス。

        Returns
        -------
        set[str]
            正規化後の政党名集合。
        """
        raw_parties = self.extract_Parties()
        normalized: set[str] = set()

        for name in raw_parties:
            # 全角セミコロンを半角に統一
            parts = name.replace("；", ";").split(";")
            for part in parts:
                part = part.strip()
                if not part:
                    continue

                # 中黒で分割
                if "・" in part:
                    subs = part.split("・")
                    for sub in subs:
                        sub = sub.strip()
                        if sub:
                            normalized.add(sub)
                else:
                    normalized.add(part)

        # キャッシュ更新
        self.normalized = normalized
        return normalized

    def resolve_party_roles(
        self,
        matched_laws: list[dict],
        Party_df: pd.DataFrame,
    ) -> list[dict]:
        """
        ETL 中流処理：
        法令と対応付け済みの議案データを入力として、
        法令 × 政党ごとの役割フラグ候補行を生成する。

        本メソッドは以下の役割を担う。

        - 提出会派・賛成会派・反対会派の各情報を走査
        - 政党表記を split_party_candidates() により分割
        - M_PARTY.name と一致する政党を検出
        - (law_id, party_id, role_flag=True) の行を生成

        **重要**
        ------
        - 本メソッドは「行を立てる」だけであり、
        フラグの集約（OR 結合）や重複排除は行わない。
        - 同一 (law_id, party_id) が複数行生成されることを前提とする。
        - 集約・差分判定・DB insert は後続フェーズの責務である。

        Parameters
        ----------
        matched_laws : list[dict]
            match_laws_with_bills_exact() により生成された、
            法令と議案の対応付け済みデータ。
            各要素は以下のキーを持つことを想定する。

            - law_id
            - submission_parties
            - house_vote_for
            - house_vote_against

        Party_df : pandas.DataFrame
            select_all_Parties() より、partyappdb の M_PARTY を表す DataFrame。
            少なくとも以下のカラムを含むこと。

            - id
            - name

        Returns
        -------
        list[dict]
            法令 × 政党 × 役割フラグの候補行リスト。

            例:
            {
                "law_id": "...",
                "party_id": "...",
                "submission_flag": True
            }

        Notes
        -----
        - 本メソッドは DB への insert / update を行わない。
        - 表記ゆれ解消や LLM 補助は本メソッドでは扱わない。
        - ETL 中流における「構造展開フェーズ」を担う。
        """
        rows = []

        for item in matched_laws:
            law_id = item["law_id"]

            for field, flag in self.ROLE_FIELDS.items():
                for raw_party in item[field]:
                    candidates = self.split_party_candidates(raw_party)

                    matched_parties = Party_df[Party_df["name"].isin(candidates)]

                    for _, p in matched_parties.iterrows():
                        rows.append(
                            {
                                "law_id": law_id,
                                "party_id": p["id"],
                                flag: True,
                            }
                        )
        return rows

    def safe_parse_json(self, text: str) -> dict:
        """
        LLM（OpenAI）出力から JSON 部分のみを抽出し、Python dict に変換する。

        OpenAI の応答は以下のような形式になることがあるため、
        そのまま json.loads() を行うと失敗する場合がある。

        - ```json ... ``` のコードフェンス付き出力
        - 余分な空白・改行を含む出力

        本メソッドは以下を保証する。

        - 先頭・末尾のコードフェンスを安全に除去する
        - 純粋な JSON 文字列のみを json.loads に渡す
        - JSON として解釈できない場合は例外を送出する
        （呼び出し元で握りつぶすか、スキップする）

        Parameters
        ----------
        text : str
            OpenAI API から返却された message.content の生文字列。

        Returns
        -------
        dict
            JSON をパースした辞書オブジェクト。

        Raises
        ------
        json.JSONDecodeError
            JSON として解釈できない場合。
        """
        raw = text.strip()

        # コードフェンス除去
        if raw.startswith("```"):
            raw = raw.removeprefix("```json").removeprefix("```")
            raw = raw.removesuffix("```")
            raw = raw.strip()

        return json.loads(raw)

    def split_party_candidates(self, raw: str) -> list[str]:
        """
        ETL 中流処理：
        議案データベース（gian.json）由来の政党・会派表記を、
        最小単位の政党名候補へ分割するユーティリティ。

        本メソッドは **正規化・同一性判定を行わず**、
        あくまで「構造的な分解」のみを責務とする。

        想定される入力例
        ----------------
        - "国民民主党・無所属クラブ"
        - "立憲民主党・市民クラブ"
        - "自由民主党; 公明党; 日本維新の会"

        処理内容
        ----------
        - 全角セミコロン（；）を半角（;）に正規化
        - セミコロン区切りで分割
        - 中黒（・）を含む場合はさらに分割
        - 前後空白を除去し、空要素は除外

        Parameters
        ----------
        raw : str
            議案側に記録された政党・会派の生表記。

        Returns
        -------
        list[str]
            分割後の政党名候補リスト。
            例:
            "国民民主党・無所属クラブ"
            → ["国民民主党", "無所属クラブ"]

        Notes
        -----
        - 本メソッドは DB や M_PARTY を参照しない。
        - 同一政党かどうかの判断は呼び出し元に委ねる。
        - ETL 中流で再利用可能な汎用ユーティリティとして設計している。
        """
        parts = raw.replace("；", ";").split(";")
        result = []
        for p in parts:
            p = p.strip()
            if not p:
                continue
            if "・" in p:
                result.extend(x.strip() for x in p.split("・") if x.strip())
            else:
                result.append(p)
        return result
