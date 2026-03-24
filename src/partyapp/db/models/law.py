from __future__ import annotations
from typing import Optional
from datetime import date, datetime

from sqlalchemy import CHAR, String, Text, Date, DateTime, Enum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from partyapp.db.base import Base
from .enums import LAW_TYPE_VALUES


class Law(Base):
    __tablename__ = "T_LAW"

    id: Mapped[str] = mapped_column(CHAR(18), primary_key=True, comment="内部ID（Snowflake型）")
    law_id: Mapped[Optional[str]] = mapped_column(String(20), comment="e-GovのlawId")
    law_num: Mapped[Optional[str]] = mapped_column(String(50), comment="e-GovのlawNum（例: 令和4年法律第75号）")
    law_type: Mapped[Optional[str]] = mapped_column(
        Enum(*(val for val, _ in LAW_TYPE_VALUES), name="law_type"),
        comment="法令種別（憲法改正案 / 法律）"
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, comment="法令名")
    promulgation_date: Mapped[Optional[date]] = mapped_column(Date, comment="公布日")
    enforcement_date: Mapped[Optional[date]] = mapped_column(Date, comment="施行日")
    summary: Mapped[Optional[str]] = mapped_column(Text, comment="概要")
    law_url: Mapped[Optional[str]] = mapped_column(Text, comment="e-GovのURL")
    created_at: Mapped[datetime] = mapped_column(DateTime, comment="作成日時")
    updated_at: Mapped[datetime] = mapped_column(DateTime, comment="更新日時")
    
    # 法律 ↔ カテゴリ（多対多）
    categories: Mapped[list["Category"]] = relationship(
        "Category",
        secondary="T_LAW_CATEGORY_MAP",
        back_populates="laws"
    )

    # 法律 ↔ 政党役割（多対多 + 属性付き中間テーブル）
    party_roles: Mapped[list["PartyLawRole"]] = relationship(
        back_populates="law"
    )