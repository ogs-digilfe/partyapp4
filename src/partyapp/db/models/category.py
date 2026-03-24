from __future__ import annotations
from typing import Optional
from datetime import datetime

from sqlalchemy import CHAR, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from partyapp.db.base import Base


class Category(Base):
    __tablename__ = "M_CATEGORY"

    id: Mapped[str] = mapped_column(CHAR(18), primary_key=True, comment="内部ID（Snowflake型）")
    # category_cd: Mapped[str] = mapped_column(String(3), nullable=False, unique=True, comment="e-Gov分類コード（例: 030）")
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="分類名（厚生など）")
    description: Mapped[Optional[str]] = mapped_column(Text, comment="分類の説明")
    created_at: Mapped[datetime] = mapped_column(DateTime, comment="作成日時")
    updated_at: Mapped[datetime] = mapped_column(DateTime, comment="更新日時")
    
    # カテゴリ ↔ 法律（多対多）
    laws: Mapped[list["Law"]] = relationship(
        "Law",
        secondary="T_LAW_CATEGORY_MAP",
        back_populates="categories"
    )