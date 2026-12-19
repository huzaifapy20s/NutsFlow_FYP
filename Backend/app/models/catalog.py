"""Catalog metadata. Only Item (a variant) owns stock, cost and UOM settings."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import db
from app.models.mixins import TimestampMixin


class Category(TimestampMixin, db.Model):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    name_key: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    products: Mapped[list["ParentProduct"]] = relationship(back_populates="category")


class ParentProduct(TimestampMixin, db.Model):
    __tablename__ = "parent_products"
    __table_args__ = (UniqueConstraint("category_id", "name_key", name="uq_parent_category_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    name_key: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    category: Mapped["Category"] = relationship(back_populates="products")
    varieties: Mapped[list["ProductVariety"]] = relationship(back_populates="parent_product")
    items: Mapped[list["Item"]] = relationship(back_populates="parent_product")


class ProductVariety(TimestampMixin, db.Model):
    __tablename__ = "product_varieties"
    __table_args__ = (UniqueConstraint("parent_product_id", "name_key", name="uq_variety_parent_name"),
                      UniqueConstraint("parent_product_id", "code", name="uq_variety_parent_code"))
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_product_id: Mapped[int] = mapped_column(ForeignKey("parent_products.id", ondelete="RESTRICT"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_key: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    parent_product: Mapped["ParentProduct"] = relationship(back_populates="varieties")


class QualityGrade(TimestampMixin, db.Model):
    __tablename__ = "quality_grades"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class SkuIdentifier(db.Model):
    """Current and historical SKU lookup keys; old identifiers are never reused."""
    __tablename__ = "sku_identifiers"
    sku: Mapped[str] = mapped_column(String(100), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False, index=True)
    item: Mapped["Item"] = relationship(back_populates="sku_identifiers")


class SkuChange(db.Model):
    __tablename__ = "sku_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), nullable=False, index=True)
    old_sku: Mapped[str] = mapped_column(String(100), nullable=False)
    new_sku: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
