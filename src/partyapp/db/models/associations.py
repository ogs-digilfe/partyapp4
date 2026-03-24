from __future__ import annotations
from typing import Optional
from datetime import datetime

from sqlalchemy import CHAR, ForeignKey, DateTime, Enum, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from partyapp.db.base import Base


class LawCategoryMap(Base):
    __tablename__ = "T_LAW_CATEGORY_MAP"

    law_id: Mapped[str] = mapped_column(
        CHAR(18),
        ForeignKey("T_LAW.id"),
        primary_key=True,
        comment="T_LAW.id"
    )
    category_id: Mapped[str] = mapped_column(
        CHAR(18),
        ForeignKey("M_CATEGORY.id"),
        primary_key=True,
        comment="M_CATEGORY.id"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, comment="作成日時")
    updated_at: Mapped[datetime] = mapped_column(DateTime, comment="更新日時")
    
    # リレーション定義は secondary で吸収するので不要


# 政党と法令の紐づけ
class PartyLawRole(Base):
    __tablename__ = "T_PARTY_LAW_ROLE"

    law_id: Mapped[str] = mapped_column(
        CHAR(18),
        ForeignKey("T_LAW.id"),
        primary_key=True,
        comment="T_LAW.id"
    )
    party_id: Mapped[str] = mapped_column(
        CHAR(18),
        ForeignKey("M_PARTY.id"),
        primary_key=True,
        comment="M_PARTY.id"
    )

    submission_flag: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="この政党が法案を提出したか（True/False）"
    )
    vote_for_flag: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="衆議院審議時 賛成会派であるか（True/False）"
    )
    vote_against_flag: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="衆議院審議時 反対会派であるか（True/False）"
    )
    note: Mapped[str] = mapped_column(
        Text,
        nullable=True,
        comment="補足情報・ChatGPT要約"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, comment="作成日時")
    updated_at: Mapped[datetime] = mapped_column(DateTime, comment="更新日時")
    
    # この役割が属する法律（単数）
    law: Mapped["Law"] = relationship(
        back_populates="party_roles"
    )

    # この役割を持つ政党（単数）
    party: Mapped["Party"] = relationship(
        back_populates="law_roles"
    )