from __future__ import annotations

from typing import TYPE_CHECKING

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import MONEY_PRECISION, db, enum_column
from app.models.enums import PaymentMethod
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.financial_account import FinancialAccount
    from app.models.journal_entry import JournalEntry
    from app.models.purchase import Purchase
    from app.models.supplier import Supplier
    from app.models.user import User


class SupplierPayment(TimestampMixin, db.Model):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_supplier_payments_amount_positive"),
        Index("ix_supplier_payments_payment_date", "payment_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    purchase_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchases.id", ondelete="SET NULL"),
        nullable=True,
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    payment_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    amount: Mapped[Decimal] = mapped_column(MONEY_PRECISION, nullable=False)
    payment_method: Mapped[PaymentMethod] = enum_column(PaymentMethod)
    reference_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Nullable source leaves unverified historical payments unchanged.
    source_journal_id = db.Column(db.Integer, ForeignKey("journal_entries.id", use_alter=True, name="fk_supplier_payments_source"), unique=True)
    verification_note = db.Column(Text)
    cancelled_at = db.Column(DateTime(timezone=True))
    cancelled_by_id = db.Column(db.Integer, ForeignKey("users.id"))
    cancellation_reason = db.Column(Text)
    reversal_id = db.Column(db.Integer, ForeignKey("journal_entries.id", use_alter=True, name="fk_supplier_payments_reversal"), unique=True)

    supplier: Mapped["Supplier"] = relationship(back_populates="payments")
    purchase: Mapped["Purchase"] = relationship(back_populates="supplier_payments")
    account: Mapped["FinancialAccount"] = relationship(back_populates="supplier_payments")
    created_by: Mapped["User"] = relationship(back_populates="supplier_payments_created", foreign_keys=[created_by_id])
    journal_entries: Mapped[list["JournalEntry"]] = relationship(
        back_populates="supplier_payment", foreign_keys="JournalEntry.supplier_payment_id"
    )