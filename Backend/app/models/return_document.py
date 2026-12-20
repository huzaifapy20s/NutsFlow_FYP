from app.models.base import db
from app.models.mixins import TimestampMixin


class ReturnDocument(TimestampMixin, db.Model):
    __tablename__ = "return_documents"
    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), unique=True, nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id", ondelete="RESTRICT"))
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id", ondelete="RESTRICT"))
    request_key = db.Column(db.String(80), unique=True, nullable=False)
    fingerprint = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="completed")
    revision = db.Column(db.Integer, nullable=False, default=1)
    reason = db.Column(db.Text, nullable=False)
    settlement = db.Column(db.String(30), nullable=False)
    amount = db.Column(db.Numeric(14,2), nullable=False)
    due_applied = db.Column(db.Numeric(14,2), nullable=False)
    refund = db.Column(db.Numeric(14,2), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey("financial_accounts.id"))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    journal_id = db.Column(db.Integer, db.ForeignKey("journal_entries.id"))
    reversal_id = db.Column(db.Integer, db.ForeignKey("journal_entries.id"))
    snapshot = db.Column(db.JSON, nullable=False)
    lines = db.Column(db.JSON, nullable=False)
    audit = db.Column(db.JSON, nullable=False)
