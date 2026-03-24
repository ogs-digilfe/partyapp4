# 50_CLASS.md

- [50\_CLASS.md](#50_classmd)
  - [目的](#目的)
  - [共通方針（クラス設計の前提）](#共通方針クラス設計の前提)
  - [クラス作成の基本手順](#クラス作成の基本手順)
    - [Step 1. Notebook での検証](#step-1-notebook-での検証)
    - [Step 2. 型だけを先に決める](#step-2-型だけを先に決める)
    - [Step 3. Notebook 上でメソッド本体を試作](#step-3-notebook-上でメソッド本体を試作)
    - [Step 4. utils に移植（正式化）](#step-4-utils-に移植正式化)
  - [デバッグ方針（共通）](#デバッグ方針共通)
  - [現在作成済みクラス](#現在作成済みクラス)
  - [1. e-Gov から M\_CATEGORY を重複排除して insert](#1-e-gov-から-m_category-を重複排除して-insert)
    - [概要](#概要)
    - [メソッド構成](#メソッド構成)
      - [メソッド（ETL 上流）](#メソッドetl-上流)
      - [メソッド（ETL 中流）](#メソッドetl-中流)
      - [メソッド（ETL 下流）](#メソッドetl-下流)
  - [2. 議案データベースから M\_PARTY を重複排除して insert](#2-議案データベースから-m_party-を重複排除して-insert)
    - [概要](#概要-1)
    - [メソッド構成](#メソッド構成-1)
      - [メソッド（ETL 上流）](#メソッドetl-上流-1)
      - [メソッド（ETL 中流）](#メソッドetl-中流-1)
      - [メソッド（ETL 下流）](#メソッドetl-下流-1)
  - [3. e-Gov から T\_LAW を重複排除して insert](#3-e-gov-から-t_law-を重複排除して-insert)
    - [概要](#概要-2)
    - [メソッド構成](#メソッド構成-2)
      - [メソッド（ETL 上流）](#メソッドetl-上流-2)
      - [メソッド（ETL 中流：一次事実抽出）](#メソッドetl-中流一次事実抽出)
      - [メソッド（ETL 中流：派生属性生成）](#メソッドetl-中流派生属性生成)
      - [メソッド（ETL 中流：差分抽出）](#メソッドetl-中流差分抽出)
      - [メソッド（ETL 中流：意味付与・拡張）](#メソッドetl-中流意味付与拡張)
      - [メソッド（ETL 下流）](#メソッドetl-下流-2)
  - [4. e-Gov から T\_LAW\_CATEGORY\_MAP を重複排除して insert](#4-e-gov-から-t_law_category_map-を重複排除して-insert)
    - [概要](#概要-3)
    - [メソッド構成](#メソッド構成-3)
      - [メソッド（ETL 上流）](#メソッドetl-上流-3)
      - [メソッド（ETL 中流）](#メソッドetl-中流-2)
      - [メソッド（ETL 下流・Load 前処理）](#メソッドetl-下流load-前処理)
      - [メソッド（ETL 下流・Load）](#メソッドetl-下流load)
  - [5. T\_PARTY\_LAW\_ROLE：政党 × 法令 役割テーブル（ETL設計）](#5-t_party_law_role政党--法令-役割テーブルetl設計)
    - [1. テーブルの目的](#1-テーブルの目的)
    - [2. 前提条件（必須）](#2-前提条件必須)
    - [3. モデル設計（方針）](#3-モデル設計方針)
      - [3.1 カラム設計の考え方](#31-カラム設計の考え方)
      - [3.2 推奨カラム構成](#32-推奨カラム構成)
    - [4. ETL 全体像](#4-etl-全体像)
      - [4.1 ETL 上流（抽出）](#41-etl-上流抽出)
      - [4.2 ETL 中流（意味付け・解決）](#42-etl-中流意味付け解決)
        - [(1) 法令タイトルと議案タイトルの対応付け](#1-法令タイトルと議案タイトルの対応付け)
        - [(2) 政党ロールの判定](#2-政党ロールの判定)
        - [(3) note（補足情報）の生成](#3-note補足情報の生成)
      - [4.3 ETL 下流（Load）](#43-etl-下流load)
    - [5. 設計上の注意点](#5-設計上の注意点)
    - [6. 今後の拡張余地（現時点では未実装）](#6-今後の拡張余地現時点では未実装)
  - [補足（設計方針）](#補足設計方針)
  - [補足](#補足)

## 目的

本資料は、partyapp 開発において **各クラス・メソッドをどのような思考手順で作成したか** を後から思い出すための記録である。
設計の正解集ではなく、「自分がどう考えてここに至ったか」を保存することを目的とする。

---

## 共通方針（クラス設計の前提）

- いきなり `.py` に書かない
- **必ず JupyterLab Notebook で生データを確認してから** クラス化する
- Notebook → utils へ _コピーできる形_ でコードを書く
- 上流（取得）→ 中流（抽出）→ 下流（DB）の順に責務を分離する

---

## クラス作成の基本手順

### Step 1. Notebook での検証

- API / JSON / CSV などの **生データを直接取得**
- `print` / `len` / `data[0]` などで構造を確認
- 「どの index / key に何が入っているか」を確定させる

> この段階では class を完成させる必要はない

---

### Step 2. 型だけを先に決める

Notebook 冒頭に以下を **コメントアウトで宣言** する。

```python
# def fetch_all(self) -> list[list[Any]]:
#     pass
```

- 引数
- 戻り値

をこの段階で固定する。

---

### Step 3. Notebook 上でメソッド本体を試作

- `self = インスタンス` を使い、class 内コードを外で動かす
- import / パラメータを明示的に分離
- 正しく動くことだけを確認

---

### Step 4. utils に移植（正式化）

- Notebook のコードを **ほぼそのまま** `.py` にコピー
- debug 用コードは引数やフラグで制御できる形に整理
- docstring を記述して責務を言語化

docstring のテンプレート

```
class の docstring
"""
クラスの概要説明

主な責務：

- 箇条書きで責務を記載

"""

method の docstring
"""
ETL 上流/中流/下流処理：
メソッドの概要説明

Parameters
----------
params : dict | None
    パラメータの概要説明と型ヒント

Returns
-------
set[str]
    戻り値の概要説明と型ヒント
"""
```

---

## デバッグ方針（共通）

- データ件数が多い API / JSON は、必ず制限付きで確認する
- `[:3]` などのスライスは **Notebook 用**
- utils 側では `limit` / `debug` フラグで制御する

---

## 現在作成済みクラス

- BaseApiClient
- LawsApiV2Client
- ModelUtils
- SmartNewsScraper

各クラスは、ETL のどの段階を担当するかを docstring に必ず明記する。
クラス及びメソッドの並び順は、アルファベット順とする。
以下、作成済みの処理。

---

## 1. e-Gov から M_CATEGORY を重複排除して insert

### 概要

e-Gov 法令 API から取得した法令データをもとに、
法令カテゴリ（M_CATEGORY）を抽出・差分判定し、新規カテゴリのみを登録する。

### メソッド構成

#### メソッド（ETL 上流）

- e-Gov 法令 API から法令データを取得する
- current_revision_info.category を含む raw データを取得する

#### メソッド（ETL 中流）

- 法令データから category のみを抽出する
- 重複を排除し、カテゴリ名の集合（set）を生成する
- ChatGPT（LLM）を用いてカテゴリ説明文（description）を生成する
- insert 用の pandas.DataFrame（id, name, description）を構築する

#### メソッド（ETL 下流）

- partyappdb の M_CATEGORY 全件を取得する
- name をキーとして既存カテゴリとの差集合を求める
- 完全新規カテゴリのみを 1 行ずつ insert する

---

## 2. 議案データベースから M_PARTY を重複排除して insert

### 概要

SmartNews が提供する国会議案データベースをもとに、
提出会派（政党）情報を抽出・正規化し、新規政党のみを登録する。

### メソッド構成

#### メソッド（ETL 上流）

- SmartNews GitHub 上の gian_summary.json を全件取得する

#### メソッド（ETL 中流）

- 議案データから提出会派名を抽出する
- 複合表記（例：「民主党・無所属クラブ」）を分解する
- 表記ゆれを正規化する
- ChatGPT（LLM）を用いて以下のメタ情報を生成する
  - 正式名称（canonical_name）
  - 略称（short_name）
  - 成立日（founded_on）
  - 解散日（dissolved_on）
- 正規化済み政党情報を pandas.DataFrame に整形する

#### メソッド（ETL 下流）

- partyappdb の M_PARTY 全件を取得する
- name（正式名称）をキーとして差集合を求める
- 完全新規の政党のみを 1 行ずつ insert する

---

## 3. e-Gov から T_LAW を重複排除して insert

### 概要

e-Gov 法令 API から取得した法令データをもとに、
既存 T_LAW と比較して新規法令のみを抽出し、概要（summary）を生成した上で登録する。

### メソッド構成

#### メソッド（ETL 上流）

- e-Gov 法令 API から法令データを取得する
- API の raw レスポンスを self.laws として保持する

#### メソッド（ETL 中流：一次事実抽出）

- law_info / current_revision_info から以下の項目のみを抽出する
  - law_id
  - law_num
  - law_type
  - law_title
  - promulgation_date
  - amendment_enforcement_date
- API 構造を壊さず、意味解釈を行わない一次事実として保持する

#### メソッド（ETL 中流：派生属性生成）

- law_id をもとに e-Gov 法令参照 URL（law_url）を機械的に生成する

#### メソッド（ETL 中流：差分抽出）

- partyappdb の T_LAW 全件を取得する
- law_id をキーとして e-Gov 側との差集合を求める
- 新規法令のみを pandas.DataFrame（new_law_df）として構築する
  - この時点では summary は未生成（None）

#### メソッド（ETL 中流：意味付与・拡張）

- 差分確定済み new_law_df のみを対象とする
- ChatGPT（LLM）を用いて法令 summary を生成する
- summary を付与した「insert 可能な完成形 DataFrame」を構築する

#### メソッド（ETL 下流）

- partyappdb の T_LAW 全件を取得する（二重安全）
- law_id をキーとして重複を排除する
- 完全新規の法令のみを 1 行ずつ insert する

---

## 4. e-Gov から T_LAW_CATEGORY_MAP を重複排除して insert

### 概要

【前提条件】

- M_CATEGORY：insert 完了
- T_LAW：insert 完了

どちらも 内部 ID が確定している状態で、
T_LAWとM_CATEGORYをつなぐ中間テーブルT_LAW_CATEGORY_MAPにデータをinsertする。

### メソッド構成

#### メソッド（ETL 上流）

- e-Gov 法令 API から法令データを取得する
  → 既存メソッド get_all_laws
- 以下だけを保持する
  → 新メソッドextract_law_category_sources
  - law_info.law_id
  - current_revision_info.category

#### メソッド（ETL 中流）

- ID 解決（照合のみ）
  → 新メソッド get_law_category_pairs
  - partyappdb.T_LAW を全件取得　→ここは既存メソッドselect_all_Laws
    - law_info.law_id → T_LAW.id を解決
    - 解決できない law はログ出力してスキップ
      （「まだ insert されていない法令」）

  - partyappdb.M_CATEGORY を全件取得　→ここは既存メソッドselect_all_Categories
    - current_revision_info.category → M_CATEGORY.id（name で照合）
    - 解決できない category は即エラー or 明示スキップ
      ※ 原則「起きない前提」

  - 解決できたもののみを以下の形式で返す
    ```
    law_id (CHAR18, = T_LAW.id)
    category_id (CHAR18, = M_CATEGORY.id)
    ```

#### メソッド（ETL 下流・Load 前処理）

- 既存 T_LAW_CATEGORY_MAP 全件取得
  → 新メソッドselect_all_LawCategoryMaps
- (law_id, category_id) の既存組み合わせを除外
- 完全新規のみ DataFrame として抽出
  → 新メソッドget_new_LawCategoryMaps

#### メソッド（ETL 下流・Load）

- T_LAW_CATEGORY_MAP に insert
  → 新メソッドinsert_new_LawCategoryMaps

---

## 5. T_PARTY_LAW_ROLE：政党 × 法令 役割テーブル（ETL設計）

### 1. テーブルの目的

T_PARTY_LAW_ROLE は、  
**「ある法令に対して、各政党がどのように関与したか」**  
を保持するための関連テーブルである。

本テーブルは以下の事実を保持する。

- どの政党が、その法令の成立過程に関与したか
- 提出会派であったか
- 衆議院審議において賛成・反対の立場を取ったか
- 補足的な文脈情報（ChatGPT 要約）

※ 法令そのものの事実（公布日・条文内容等）は T_LAW に集約し、  
※ 政党そのものの事実は M_PARTY に集約する。  
本テーブルは **あくまで「関係」と「役割」だけを扱う。**

---

### 2. 前提条件（必須）

以下の ETL が完了していること。

1. e-Gov から M_CATEGORY を重複排除して insert
2. 議案データベースから M_PARTY を重複排除して insert
3. e-Gov から T_LAW を重複排除して insert
4. e-Gov から T_LAW_CATEGORY_MAP を重複排除して insert

この時点で、

- T_LAW.id
- M_PARTY.id

は **内部IDとして確定している状態**であること。

---

### 3. モデル設計（方針）

#### 3.1 カラム設計の考え方

政党の関与は以下を同時に満たしうる。

- 提出会派である
- 賛成に回る
- 反対に回る（修正案など）

そのため、単一の Enum ではなく、  
**事実をそのまま保持できる Boolean フラグ設計**とする。

#### 3.2 推奨カラム構成

- law_id (CHAR18, PK, FK → T_LAW.id)
- party_id (CHAR18, PK, FK → M_PARTY.id)
- submission_flag (Boolean)
- vote_for_flag (Boolean)
- vote_against_flag (Boolean)
- note (Text, nullable)
- created_at
- updated_at

※ 集計・分析・将来拡張を考慮し、正規化しすぎない。

---

### 4. ETL 全体像

#### 4.1 ETL 上流（抽出）

**目的：判断材料の収集（insert はしない）**

- T_LAW 全件取得
  - 利用カラム：id, title

- M_PARTY 全件取得
  - 利用カラム：id, name

- 議案データベース（gian.json）取得　※審議情報＝成立のもののみ取得
  - 議案タイトル
  - 議案提出会派
  - 衆議院審議時 賛成会派
  - 衆議院審議時 反対会派

※ gian.json は「議案」単位であり、「法令」と 1 対 1 ではない点に注意。

---

#### 4.2 ETL 中流（意味付け・解決）

**目的：法令 × 政党の役割を確定させる**

##### (1) 法令タイトルと議案タイトルの対応付け

- T_LAW.title と gian.json の議案タイトルを照合
- 完全一致を基本とし、必要に応じて部分一致・正規化一致を行う
- 解決できないものはログ出力しスキップ
  - （「未対応」「曖昧」扱いとする）

※ この工程は最も不安定なため、必要に応じて LLM 補助を許容する。

---

##### (2) 政党ロールの判定

対応付けが完了した法令について、

- M_PARTY.name が「提出会派」に含まれる → submission_flag = True
- M_PARTY.name が「賛成会派」に含まれる → vote_for_flag = True
- M_PARTY.name が「反対会派」に含まれる → vote_against_flag = True

該当しない場合は False とする。

---

##### (3) note（補足情報）の生成

- このメソッドは、既存組み合わせを除外した後で実施する
- 法令ごとの政党関与の概要を ChatGPT で要約
- note は **補足情報**であり、生成失敗時でも insert 可能とする
- LLM は「判断」ではなく「説明」にのみ使用する

---

#### 4.3 ETL 下流（Load）

**目的：既存データを壊さず、新規関係のみを登録する**

- T_PARTY_LAW_ROLE 全件取得
- (law_id, party_id) の既存組み合わせを除外
- 完全新規のみを DataFrame として抽出
- T_PARTY_LAW_ROLE に insert

※ 本工程は冪等性を持つ設計とする。

---

### 5. 設計上の注意点

- 本テーブルは「確定事実」を扱う
- 推測・解釈は note に閉じ込める
- 不明・曖昧なケースは無理に埋めない
- 後続の分析・可視化を阻害しない構造を優先する

---

### 6. 今後の拡張余地（現時点では未実装）

- 参議院審議の賛否
- 修正案単位の賛否
- 会派単位と政党単位の分離

※ 初期実装では扱わない。

---

## 補足（設計方針）

- ETL 各段階で **責務を厳密に分離**する
- LLM 呼び出しは「差分確定後」に限定し、コストを最小化する
- DB insert ロジックは ModelUtils に集約し、上流・中流は DB を直接操作しない
- 各中間成果物は DataFrame / list[dict] として明示的に受け渡す

この構造により、初回投入・定期実行・部分再実行のいずれにも耐える ETL を実現している。

---

## 補足

この資料は、

- 時間が空いたあと
- 設計を忘れたとき
- なぜこの構造にしたか思い出せないとき

に読むためのもの。
