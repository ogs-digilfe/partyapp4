# ==============================================================
# 1. class import
# ==============================================================
from partyapp.utils import SmartNewsScraper, LawsApiV2Client, ModelUtils

# ==============================================================
# 2. インスタンス化
# ==============================================================
MU = ModelUtils()
SNS = SmartNewsScraper()
LAC = LawsApiV2Client()


def update_all(debug: bool = False) -> None:
    """
    partyapp 全体のデータ更新パイプライン。

    処理順：
    1. M_CATEGORY 更新
    2. M_PARTY 更新
    3. T_LAW 更新
    4. T_LAW_CATEGORY_MAP 更新
    5. T_PARTY_LAW_ROLE 更新

    Parameters
    ----------
    debug : bool
        True の場合は件数ログを出力する。
    """
    # ==========================================
    # 1. CATEGORY
    # ==========================================
    if debug:
        print("Updating Categories...")

    # 上流：e-Gov からカテゴリ抽出
    new_categories_df = LAC.get_new_Categories()

    # 下流：insert
    if not new_categories_df.empty:
        MU.insert_new_Categories(new_categories_df)

    # ==========================================
    # 2. PARTY
    # ==========================================
    if debug:
        print("Updating Parties...")

    SNS.fetch_all()
    SNS.extract_Parties()
    SNS.normalize_parties()
    SNS.enrich_party_metadata()

    new_party_df = SNS.get_new_Parties()

    if not new_party_df.empty:
        MU.insert_new_Parties(new_party_df)

    # ==========================================
    # 3. LAW
    # ==========================================
    if debug:
        print("Updating Laws...")

    # 上流：全件取得
    LAC.get_all_laws(params={"offset": 2000, "limit": 100, "law_num_type": "Act"})

    # 中流：構造抽出
    LAC.extract_law_records()
    LAC.build_law_urls()

    # 差分抽出
    new_law_df = LAC.get_new_Laws()

    # 必要なら要約生成（重いので最初は limit 付き推奨）
    new_law_df = LAC.enrich_law_summaries()

    # 下流
    if not new_law_df.empty:
        MU.insert_new_Laws(new_law_df)

    # ==========================================
    # 4. LAW_CATEGORY_MAP
    # ==========================================
    if debug:
        print("Updating LawCategoryMap...")

    # 上流→中流境界：raw抽出
    law_category_sources = LAC.extract_law_category_sources()

    # 中流：ID解決
    pairs = MU.get_law_category_pairs(law_category_sources)

    # 差分抽出
    new_law_category_df = MU.get_new_LawCategoryMaps(pairs)

    # 下流：insert
    if not new_law_category_df.empty:
        MU.insert_new_LawCategoryMaps(new_law_category_df)

    # ==========================================
    # 5. PARTY_LAW_ROLE
    # ==========================================
    if debug:
        print("Updating PartyLawRoles...")

    bills = SNS.fetch_all()
    passed = SNS.filter_passed_bills(bills)
    bill_roles = SNS.extract_bill_roles(passed)

    Law_df = MU.select_all_Laws()
    # フェーズ1: 完全一致
    matched = SNS.match_laws_with_bills_exact(Law_df, bill_roles)

    # フェーズ2: 正規化一致（完全一致で漏れたものだけ）
    if not matched:
        matched = SNS.match_laws_with_bills_normalized(Law_df, bill_roles)

    Party_df = MU.select_all_Parties()
    candidates = SNS.resolve_party_roles(matched, Party_df)

    existing_df = MU.select_all_PartyLawRoles()
    new_df = MU.get_new_PartyLawRoles(candidates, existing_df)

    if not new_df.empty:
        aggregated_df = MU.aggregate_party_role_flags(new_df)
        final_df = MU.generate_party_role_notes(aggregated_df, matched)
        MU.insert_new_PartyLawRoles(final_df)

    if debug:
        print("Update complete.")
