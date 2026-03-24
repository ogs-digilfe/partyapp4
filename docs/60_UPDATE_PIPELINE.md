# 60_UPDATE_PIPELINE.md

## 概要

partyapp におけるデータ更新処理を、
単発実行ではなく **冪等な更新パイプライン** として再設計した。

目的は以下：

- 毎回同じ処理で最新データへ更新できること
- 重複を発生させないこと
- 既存データを壊さないこと
- Airflow で定期実行可能な構造にすること

---

## 完成した更新フロー

`partyapp/src/partyapp/jobs/update_pipeline.py`

### update_all()

処理順：

1. M_CATEGORY
2. M_PARTY
3. T_LAW
4. T_LAW_CATEGORY_MAP
5. T_PARTY_LAW_ROLE

すべて **差分抽出 → insert** の構造で統一。

---

## 設計原則

### 1. 冪等性（Idempotency）

- 同じ update_all() を何度実行しても
  DB状態が変わらない
- 重複 insert は発生しない

実現方法：

- 既存全件取得
- 主キー（または自然キー）で差集合を計算
- 完全新規のみ insert

---

### 2. 上流・中流・下流の分離

#### 上流（取得）

- API / JSON から生データ取得

#### 中流（整形）

- 正規化
- ID解決
- 構造展開
- フラグ集約
- note生成

#### 下流（Load）

- 差分抽出
- insert

---

### 3. PARTY_LAW_ROLE 特有設計

#### 問題

- 議案タイトルと法令タイトルが一致しない
- 「〜法律案」と「〜法律」の差異がある

#### 解決

二段階マッチ戦略：

1. 完全一致
2. 正規化一致（normalize_bill_title）

---

### 4. PARTY_LAW_ROLE 登録構造

1. resolve_party_roles()
   → (law_id, party_id, role_flag=True) の候補行を生成

2. get_new_PartyLawRoles()
   → 既存組み合わせ除外

3. aggregate_party_role_flags()
   → submission / vote_for / vote_against を統合

4. generate_party_role_notes()
   → bill_title と roles を JSON 文字列で保持

5. insert_new_PartyLawRoles()

---

## 検証項目

### 重複チェックSQL

```sql
SELECT law_id, party_id, COUNT(*) as cnt
FROM T_PARTY_LAW_ROLE
GROUP BY law_id, party_id
HAVING cnt > 1;
```

→ 重複なし確認済み。

---

運用前チェック

- update_all() を2回連続実行
- 2回目で insert 件数 0 であることを確認
- FKエラーが発生しないこと

---

今後

- Airflow で定期実行
- ログ整備（件数 / 処理時間）
- 異常系監視追加

---

本日の成果

- 全テーブル差分更新構造完成
- PARTY_LAW_ROLE 正規化一致実装
- 冪等更新パイプライン確立
- Airflow 移行準備完了
