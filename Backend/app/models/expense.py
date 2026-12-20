from __future__ import annotations

from typing import TYPE_CHECKING

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, JSON, Date, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import MONEY_PRECISION, db
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.chart_of_account import ChartOfAccount
    from app.models.financial_account import FinancialAccount
    from app.models.journal_entry import JournalEntry
    from app.models.user import User


class Expense(TimestampMixin, db.Model):
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_expenses_amount_positive"),
        Index("ix_expenses_expense_date", "expense_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    status = db.Column(String(20), nullable=False, default="posted", server_default="posted")
    notes = db.Column(Text)
    cancelled_at = db.Column(DateTime(timezone=True))
    cancelled_by_id = db.Column(db.Integer, ForeignKey("users.id"))
    cancellation_reason = db.Column(Text)
    request_key = db.Column(String(80), unique=True)

    expense_date: Mapped[date] = mapped_column(Date, nullable=False)
    expense_category_account_id: Mapped[int] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    paid_from_account_id: Mapped[int] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(MONEY_PRECISION, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    expense_category_account: Mapped["ChartOfAccount"] = relationship(
        back_populates="expenses"
    )
    paid_from_account: Mapped["FinancialAccount"] = relationship(
        back_populates="expenses_paid"
    )
    created_by: Mapped["User"] = relationship(back_populates="expenses_created", foreign_keys=[created_by_id])
    journal_entries: Mapped[list["JournalEntry"]] = relationship(
        back_populates="expense"
    )

class ExpenseAudit(TimestampMixin, db.Model):
    __tablename__ = "expense_audits"
    id = db.Column(db.Integer, primary_key=True)
    expense_id = db.Column(db.Integer, ForeignKey("expenses.id", ondelete="RESTRICT"), nullable=False, index=True)
    action = db.Column(String(30), nullable=False)
    old_values = db.Column(JSON)
    new_values = db.Column(JSON)
    reason = db.Column(Text)
    user_id = db.Column(db.Integer, ForeignKey("users.id"), nullable=False)
    journal_id = db.Column(db.Integer, ForeignKey("journal_entries.id"))
    reversal_id = db.Column(db.Integer, ForeignKey("journal_entries.id"))
    original_journal_id = db.Column(db.Integer, ForeignKey("journal_entries.id"))
