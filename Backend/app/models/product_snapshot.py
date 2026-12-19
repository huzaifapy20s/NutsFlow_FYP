from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column


class ProductSnapshotMixin:
    item_name_snapshot: Mapped[str | None] = mapped_column(String(300))
    sku_snapshot: Mapped[str | None] = mapped_column(String(100))
    parent_name_snapshot: Mapped[str | None] = mapped_column(String(150))
    variety_snapshot: Mapped[str | None] = mapped_column(String(100))
    grade_snapshot: Mapped[str | None] = mapped_column(String(100))
    category_snapshot: Mapped[str | None] = mapped_column(String(150))
    parent_product_id_snapshot: Mapped[int | None] = mapped_column(ForeignKey("parent_products.id", ondelete="RESTRICT"), index=True)
    category_id_snapshot: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), index=True)
    variety_id_snapshot: Mapped[int | None] = mapped_column(ForeignKey("product_varieties.id", ondelete="RESTRICT"))
    grade_id_snapshot: Mapped[int | None] = mapped_column(ForeignKey("quality_grades.id", ondelete="RESTRICT"))
