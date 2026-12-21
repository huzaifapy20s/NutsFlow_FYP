from __future__ import annotations

from typing import TYPE_CHECKING

from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import MONEY_PRECISION, db
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.customer_payment import CustomerPayment
    from app.models.journal_entry import JournalEntry
    from app.models.sale import Sale


class Customer(TimestampMixin, db.Model):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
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
            name="fk_customers_opening_journal_id",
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

    sales: Mapped[list["Sale"]] = relationship(back_populates="customer")
    payments: Mapped[list["CustomerPayment"]] = relationship(back_populates="customer")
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