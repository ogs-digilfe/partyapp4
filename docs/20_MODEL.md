# モデル定義（SQLAlchemy 2.x）

- DB: MariaDB/MySQL（utf8mb4）
- 文字列長・型は仕様どおり（char(18), varchar(…), enum, date, text, datetime）
- ENUM は `src/partyapp/db/models/enums.py` に一元管理し、モデルから参照する。

---

## 目次

- [モデル定義（SQLAlchemy 2.x）](#モデル定義sqlalchemy-2x)
  - [目次](#目次)
  - [ER 図](#er-図)
  - [T\_LAW](#t_law)
  - [M\_CATEGORY](#m_category)
  - [T\_LAW\_CATEGORY\_MAP](#t_law_category_map)
  - [M\_PARTY](#m_party)
  - [T\_PARTY\_LAW\_ROLE](#t_party_law_role)
  - [モデル一括 import](#モデル一括-import)
  - [今後の拡張予定](#今後の拡張予定)

---

## ER 図

```mermaid
erDiagram

  T_LAW {
    char(18) id PK "内部ID（Snowflake型）"
    varchar(20) law_id "e-GovのlawId"
    varchar(50) law_num "e-GovのlawNum（例: 令和4年法律第75号）"
    enum law_type "法令種別（constitution:憲法改正案 / law:法律）"
    varchar(200) title "法令名"
    date promulgation_date "公布日"
    date enforcement_date "施行日"
    text summary "概要（e-Govに無いため生成）"
    text law_url "e-GovのURL"
    datetime created_at
    datetime updated_at
  }

  M_CATEGORY {
    char(18) id PK "内部ID（Snowflake型 or category_cd）"
    varchar(3) category_cd "e-Gov分類コード（例: 030）"
    varchar(100) name "分類名（厚生など）"
    text description "分類の説明（生成補完予定）"
    datetime created_at
    datetime updated_at
  }

  T_LAW_CATEGORY_MAP {
    char(18) law_id FK "T_LAW.id"
    char(18) category_id FK "M_CATEGORY.id"
    datetime created_at
    datetime updated_at
  }

  M_PARTY {
    char(18) id PK "内部ID（Snowflake型）"
    varchar(50) name "政党名"
    varchar(50) short_name "略称"
    date founded_on "成立日"
    date dissolved_on "解散日"
    datetime created_at
    datetime updated_at
  }

  T_PARTY_LAW_ROLE {
    char(18) law_id FK "T_LAW.id"
    char(18) party_id FK "M_PARTY.id"
    boolean submission_flag "この政党が法案を提出したか（True/False）"
    boolean vote_for_flag "この政党が法案に賛成したか（True/False）"
    boolean vote_against_flag "この政党が法案に反対したか（True/False）"
    text note "補足情報・ChatGPT要約"
    datetime created_at
    datetime updated_at
  }

  %% リレーション
  T_LAW ||--o{ T_LAW_CATEGORY_MAP : "分類付与"
  M_CATEGORY ||--o{ T_LAW_CATEGORY_MAP : "カテゴリを持つ"

  T_LAW ||--o{ T_PARTY_LAW_ROLE : "関与する"
  M_PARTY ||--o{ T_PARTY_LAW_ROLE : "政党が関与"
```

---

## T_LAW

**ファイル**: `src/partyapp/db/models/law.py`

```python
from __future__ import annotations
from typing import Optional
from datetime import date, datetime

from sqlalchemy import CHAR, String, Text, Date, DateTime, Enum
from sqlalchemy.orm import Mapped, mapped_column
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
```

---

## M_CATEGORY

**ファイル**: `src/partyapp/db/models/category.py`

```python
from __future__ import annotations
from typing import Optional
from datetime import datetime

from sqlalchemy import CHAR, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from partyapp.db.base import Base


class Category(Base):
    __tablename__ = "M_CATEGORY"

    id: Mapped[str] = mapped_column(CHAR(18), primary_key=True, comment="内部ID（Snowflake型 or category_cd）")
    category_cd: Mapped[str] = mapped_column(String(3), nullable=False, unique=True, comment="e-Gov分類コード（例: 030）")
    name: Mapped[str] = mapped_column(String(100), nullable=False, comment="分類名（厚生など）")
    description: Mapped[Optional[str]] = mapped_column(Text, comment="分類の説明")
    created_at: Mapped[datetime] = mapped_column(DateTime, comment="作成日時")
    updated_at: Mapped[datetime] = mapped_column(DateTime, comment="更新日時")
```

---

## T_LAW_CATEGORY_MAP

> 中間テーブルは **複合主キー**（`(law_id, category_id)`）にする。

**ファイル**: `src/partyapp/db/models/associations.py`（前半）

```python
from __future__ import annotations
from datetime import datetime

from sqlalchemy import CHAR, ForeignKey, DateTime
from sqlalchemy.orm import Mapped, mapped_column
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
```

---

## M_PARTY

**ファイル**: `src/partyapp/db/models/party.py`

```python
from __future__ import annotations
from typing import Optional
from datetime import date, datetime

from sqlalchemy import CHAR, String, Date, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from partyapp.db.base import Base


class Party(Base):
    __tablename__ = "M_PARTY"

    id: Mapped[str] = mapped_column(CHAR(18), primary_key=True, comment="内部ID（Snowflake型）")
    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, comment="政党名")
    short_name: Mapped[Optional[str]] = mapped_column(String(50), comment="略称")
    founded_on: Mapped[Optional[date]] = mapped_column(Date, comment="成立日")
    dissolved_on: Mapped[Optional[date]] = mapped_column(Date, comment="解散日")
    created_at: Mapped[datetime] = mapped_column(DateTime, comment="作成日時")
    updated_at: Mapped[datetime] = mapped_column(DateTime, comment="更新日時")
```

---

## T_PARTY_LAW_ROLE

**ファイル**: `src/partyapp/db/models/associations.py`（後半）

```python
from __future__ import annotations
from typing import Optional
from datetime import datetime

from sqlalchemy import CHAR, ForeignKey, Enum, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from partyapp.db.base import Base


class PartyLawRole(Base):
    __tablename__ = "T_PARTY_LAW_ROLE"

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
```

---

## モデル一括 import

**ファイル**: `src/partyapp/db/models/__init__.py`

```python
from .law import Law
from .category import Category
from .party import Party
from .associations import LawCategoryMap, PartyLawRole
from .enums import (
    LAW_TYPE_VALUES,
)

__all__ = [
    "Law", "Category", "Party", "LawCategoryMap", "PartyLawRole",
    "LAW_TYPE_VALUES",
]
```

---

## 今後の拡張予定

- ENUM 日本語説明は UI でラベル表示に活用予定
- created_at, updated_at に Mixin を導入して自動更新対応
- Alembic によるマイグレーション管理
