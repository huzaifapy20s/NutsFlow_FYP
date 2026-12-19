from __future__ import annotations

from typing import TYPE_CHECKING

from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, JSON, String, Text, ForeignKey, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import MONEY_PRECISION, QUANTITY_PRECISION, COST_PRECISION, RATE_PRECISION, db
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.purchase_item import PurchaseItem
    from app.models.sale_item import SaleItem
    from app.models.stock_movement import StockMovement


class Item(TimestampMixin, db.Model):
    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint("weight_precision > 0", name="ck_items_weight_precision_positive"),
        CheckConstraint("purchase_price >= 0", name="ck_items_purchase_price_non_negative"),
        CheckConstraint("stock_quantity >= 0", name="ck_items_stock_quantity_non_negative"),
        CheckConstraint("low_stock_threshold >= 0", name="ck_items_low_stock_threshold_non_negative"),
        CheckConstraint("average_cost >= 0", name="ck_items_average_cost_non_negative"),
        CheckConstraint("sale_price >= 0", name="ck_items_sale_price_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    parent_product_id: Mapped[int | None] = mapped_column(ForeignKey("parent_products.id", ondelete="RESTRICT"), index=True)
    variety_id: Mapped[int | None] = mapped_column(ForeignKey("product_varieties.id", ondelete="RESTRICT"), index=True)
    grade_id: Mapped[int | None] = mapped_column(ForeignKey("quality_grades.id", ondelete="RESTRICT"), index=True)
    variant_key: Mapped[str | None] = mapped_column(String(600), unique=True)
    origin: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")
    size: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")
    processing: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")
    form: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")
    description: Mapped[str | None] = mapped_column(Text)
    parent_product: Mapped["ParentProduct | None"] = relationship(back_populates="items")
    variety: Mapped["ProductVariety | None"] = relationship()
    grade: Mapped["QualityGrade | None"] = relationship()
    sku_identifiers: Mapped[list["SkuIdentifier"]] = relationship(back_populates="item")
    unit: Mapped[str] = mapped_column(String(30), nullable=False)
    default_purchase_unit: Mapped[str] = mapped_column(String(30), nullable=False, default="kg")
    default_selling_unit: Mapped[str] = mapped_column(String(30), nullable=False, default="kg")
    allowed_purchase_units: Mapped[list] = mapped_column(JSON, nullable=False, default=lambda: ["kg", "g", "mg"])
    allowed_selling_units: Mapped[list] = mapped_column(JSON, nullable=False, default=lambda: ["kg", "g", "mg"])
    sale_pricing_unit: Mapped[str] = mapped_column(String(30), nullable=False, default="kg")
    purchase_pricing_unit: Mapped[str] = mapped_column(String(30), nullable=False, default="kg")
    purchase_price: Mapped[Decimal] = mapped_column(RATE_PRECISION, nullable=False, default=Decimal("0"))
    weight_precision: Mapped[Decimal] = mapped_column(QUANTITY_PRECISION, nullable=False, default=Decimal("0.001"))
    average_cost: Mapped[Decimal] = mapped_column(
        COST_PRECISION,
        nullable=False,
        server_default=text("0.00"),
    )
    sale_price: Mapped[Decimal] = mapped_column(
        RATE_PRECISION,
        nullable=False,
        server_default=text("0.00"),
    )
    stock_quantity: Mapped[Decimal] = mapped_column(
        QUANTITY_PRECISION,
        nullable=False,
        server_default=text("0.00"),
    )
    low_stock_threshold: Mapped[Decimal] = mapped_column(
        QUANTITY_PRECISION,
        nullable=False,
        server_default=text("0.00"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )

    purchase_items: Mapped[list["PurchaseItem"]] = relationship(back_populates="item")
    sale_items: Mapped[list["SaleItem"]] = relationship(back_populates="item")
    stock_movements: Mapped[list["StockMovement"]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
    )

    @property
    def is_low_stock(self) -> bool:
        return self.stock_quantity <= self.low_stock_threshold
    @property
    def is_sellable(self) -> bool:
        return self.is_active and (not self.parent_product or
            (self.parent_product.is_active and self.parent_product.category.is_active)) and (
            not self.variety or self.variety.is_active) and (not self.grade or self.grade.is_active)
