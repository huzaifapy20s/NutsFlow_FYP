"""Allocation history is independent of cash posting; legacy rows stay untouched."""
from app.models.base import db, MONEY_PRECISION
from app.models.mixins import TimestampMixin


class PaymentAllocation(TimestampMixin, db.Model):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_payment_allocation_positive"),
        db.CheckConstraint("(customer_payment_id IS NOT NULL AND sale_id IS NOT NULL AND supplier_payment_id IS NULL AND purchase_id IS NULL) OR (supplier_payment_id IS NOT NULL AND purchase_id IS NOT NULL AND customer_payment_id IS NULL AND sale_id IS NULL)", name="ck_payment_allocation_kind"),
    )
    id = db.Column(db.Integer, primary_key=True)
    customer_payment_id = db.Column(db.Integer, db.ForeignKey("customer_payments.id", ondelete="RESTRICT"), index=True)
    supplier_payment_id = db.Column(db.Integer, db.ForeignKey("supplier_payments.id", ondelete="RESTRICT"), index=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id", ondelete="RESTRICT"), index=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id", ondelete="RESTRICT"), index=True)
    amount = db.Column(MONEY_PRECISION, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)


class PaymentCommand(TimestampMixin, db.Model):
    __tablename__ = "payment_commands"
    id = db.Column(db.Integer, primary_key=True)
    request_key = db.Column(db.String(80), nullable=False, unique=True)
    fingerprint = db.Column(db.String(64), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    result = db.Column(db.JSON, nullable=False)
