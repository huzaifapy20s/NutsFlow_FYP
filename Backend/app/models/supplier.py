from __future__ import annotations

from typing import TYPE_CHECKING

from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import MONEY_PRECISION, db
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.journal_entry import JournalEntry
    from app.models.purchase import Purchase
    from app.models.supplier_payment import SupplierPayment


class Supplier(TimestampMixin, db.Model):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    contact_person: Mapped[str | None] = mapped_column(String(150), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    opening_balance: Mapped[Decimal] = mapped_column(
        MONEY_PRECISION,
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    current_balance: Mapped[Decimal] = mapped_column(
        MONEY_PRECISION,
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )
    opening_journal_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "journal_entries.id",
            name="fk_suppliers_opening_journal_id",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
        unique=True,
    )
    legacy_balance_migrated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    purchases: Mapped[list["Purchase"]] = relationship(back_populates="supplier")
    payments: Mapped[list["SupplierPayment"]] = relationship(back_populates="supplier")
    opening_journal: Mapped["JournalEntry | None"] = relationship(
        foreign_keys=[opening_journal_id]
    )

    def __init__(self, **kwargs):
        if (
            "current_balance" not in kwargs
            and "opening_balance" in kwargs
            and kwargs["opening_balance"] is not None
        ):
            kwargs["current_balance"] = kwargs["opening_balance"]
        super().__init__(**kwargs)