from app.models.base import db, RATE_PRECISION
from app.models.mixins import TimestampMixin


class PriceChange(TimestampMixin, db.Model):
    __tablename__ = "price_changes"
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    old_rate = db.Column(RATE_PRECISION, nullable=True)
    new_rate = db.Column(RATE_PRECISION, nullable=False)
    unit = db.Column(db.String(30), nullable=False)
    source = db.Column(db.String(30), nullable=False)
    reference_id = db.Column(db.Integer, nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
