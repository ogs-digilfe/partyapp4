"""
ENUM 定義モジュール
各 ENUM は「英語キー」と「日本語の説明」をセットで管理する。
"""

# 法令種別 law_type
"""
e-Gov：[法令種別と法令ID](https://laws.e-gov.go.jp/docs/law-data-basic/607318a-lawtypes-and-lawid/)

国：憲法, 法律, 政令, 勅令, 府省令, 規則
地方：条例, 規則

本アプリでは、国会での採決対象となる憲法, 法律に限り収集する。
"""

LAW_TYPE_VALUES = [
    ("Constitution", "憲法: 日本における最高位の法令"),
    ("Act", "法律: 国会の可決により成立"),
]

