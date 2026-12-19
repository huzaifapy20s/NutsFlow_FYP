from __future__ import annotations

from typing import TYPE_CHECKING

from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, String, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.product_snapshot import ProductSnapshotMixin
from app.models.base import MONEY_PRECISION, QUANTITY_PRECISION, COST_PRECISION, RATE_PRECISION, db

if TYPE_CHECKING:
    from app.models.item import Item
    from app.models.sale import Sale


class SaleItem(ProductSnapshotMixin, db.Model):
    __tablename__ = "sale_items"
    __table_args__ = (
        CheckConstraint("entered_quantity > 0", name="ck_sale_items_entered_positive"),
        CheckConstraint("quantity = actual_measured_quantity * conversion_factor", name="ck_sale_items_normalized_quantity"),
        CheckConstraint("(base_unit = 'g' AND ((selected_unit = 'kg' AND conversion_factor = 1000) OR (selected_unit = 'g' AND conversion_factor = 1) OR (selected_unit = 'mg' AND conversion_factor = 0.001))) OR (base_unit <> 'g' AND selected_unit = base_unit AND conversion_factor = 1)", name="ck_sale_items_unit_factor"),
        CheckConstraint("(base_unit = 'g' AND pricing_unit IN ('kg', 'g', 'mg')) OR (base_unit <> 'g' AND pricing_unit = base_unit)", name="ck_sale_items_pricing_unit"),
        CheckConstraint("selling_mode IN ('weight', 'amount')", name="ck_sale_items_mode"),
        CheckConstraint("requested_amount > 0 OR requested_amount IS NULL", name="ck_sale_items_requested_positive"),
        CheckConstraint("conversion_factor > 0", name="ck_sale_items_conversion_positive"),
        CheckConstraint("actual_measured_quantity > 0", name="ck_sale_items_actual_positive"),
        CheckConstraint("quantity > 0", name="ck_sale_items_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_sale_items_unit_price_non_negative"),
        CheckConstraint("unit_cost_snapshot >= 0", name="ck_sale_items_unit_cost_snapshot_non_negative"),
        CheckConstraint("line_total >= 0", name="ck_sale_items_line_total_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(
        ForeignKey("sales.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="RESTRICT"),
        nullable=False,
    )
    selling_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="weight")
    requested_amount: Mapped[Decimal | None] = mapped_column(MONEY_PRECISION, nullable=True)
    entered_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 9), nullable=False)
    actual_measured_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 9), nullable=False)
    selected_unit: Mapped[str] = mapped_column(String(30), nullable=False)
    base_unit: Mapped[str] = mapped_column(String(30), nullable=False)
    conversion_factor: Mapped[Decimal] = mapped_column(QUANTITY_PRECISION, nullable=False)
    pricing_unit: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY_PRECISION, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(RATE_PRECISION, nullable=False)
    unit_cost_snapshot: Mapped[Decimal] = mapped_column(COST_PRECISION, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(MONEY_PRECISION, nullable=False)

    sale: Mapped["Sale"] = relationship(back_populates="sale_items")
    item: Mapped["Item"] = relationship(back_populates="sale_items")