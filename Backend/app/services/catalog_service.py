import json

from sqlalchemy.exc import IntegrityError

from app.models import Category, ParentProduct, ProductVariety, QualityGrade, Item, SaleItem, PurchaseItem, SkuChange, db
from app.services.sku_service import normalize_code, suggested_code, generate_sku, register_sku, sku_owner
from app.services.transaction_service import atomic_commerce
from app.utils.validators import parse_int, require_fields

MODELS = {"categories": Category, "products": ParentProduct, "varieties": ProductVariety, "grades": QualityGrade}
ATTRIBUTES = ("origin", "size", "processing", "form")


def clean_name(value, limit=150):
    name = " ".join(str(value or "").split())
    if not name or len(name) > limit:
        raise ValueError(f"A name of 1–{limit} characters is required.")
    return name


def identity_key(parent_id, variety_id=None, grade_id=None, **attributes):
    return json.dumps([parent_id, variety_id, grade_id] +
        [" ".join(str(attributes.get(name) or "").split()).casefold() for name in ATTRIBUTES], separators=(",", ":"), ensure_ascii=False)


def variant_name(parent, variety=None, grade=None, **attributes):
    name = f"{variety.name} {parent.name}" if variety else parent.name
    if grade:
        name += f" – {grade.name}"
    extras = [attributes[name] for name in ATTRIBUTES if attributes.get(name)]
    if extras:
        name += " · " + ", ".join(extras)
    if len(name) > 300:
        raise ValueError("Generated variant name exceeds 300 characters. Shorten the optional attributes.")
    return name


def metadata(item):
    parent = item.parent_product
    return {"parent_product_id": item.parent_product_id, "parent_product_name": parent.name if parent else item.item_name,
        "category_id": parent.category_id if parent else None, "category": parent.category.name if parent else item.category,
        "variety_id": item.variety_id, "variety_name": item.variety.name if item.variety else None,
        "grade_id": item.grade_id, "grade_name": item.grade.name if item.grade else None,
        "origin": item.origin, "size": item.size, "processing": item.processing, "form": item.form,
        "description": item.description, "is_sellable": item.is_sellable}


def snapshot(item):
    values = metadata(item)
    return {"item_name_snapshot": item.item_name, "sku_snapshot": item.sku,
        "parent_name_snapshot": values["parent_product_name"], "category_snapshot": values["category"],
        "variety_snapshot": values["variety_name"], "grade_snapshot": values["grade_name"],
        **{f"{name}_snapshot": values[name] for name in ("parent_product_id", "category_id", "variety_id", "grade_id")}}


def serialize_snapshot(line):
    return {"item_name": line.item_name_snapshot or line.item.item_name, "sku": line.sku_snapshot or line.item.sku,
        "parent_product_name": line.parent_name_snapshot, "category": line.category_snapshot,
        "variety_name": line.variety_snapshot, "grade_name": line.grade_snapshot,
        **{name: getattr(line, f"{name}_snapshot") for name in ("parent_product_id", "category_id", "variety_id", "grade_id")}}


class CatalogService:
    @staticmethod
    def serialize(record):
        fields = ("id", "name", "code", "category_id", "parent_product_id", "description", "is_active")
        return {name: getattr(record, name) for name in fields if hasattr(record, name)}

    @staticmethod
    def lookup():
        return {kind: [CatalogService.serialize(row) for row in model.query.order_by(model.name).all()]
                for kind, model in MODELS.items()}

    @staticmethod
    @atomic_commerce
    def save(kind, payload, record_id=None):
        require_fields(payload, [])
        model = MODELS[kind]
        record = db.session.get(model, record_id) if record_id else model()
        if record_id and not record:
            raise LookupError("Catalog record not found.")
        name = clean_name(payload.get("name", getattr(record, "name", None)), 150 if kind in ("categories", "products") else 100)
        record.name, record.name_key = name, name.casefold()
        if kind != "categories":
            record.code = normalize_code(payload.get("code", record.code or suggested_code(name)))
        if kind == "products":
            category = db.session.get(Category, parse_int(payload.get("category_id", record.category_id), "category_id"))
            if not category or (not category.is_active and (not record_id or category.id != record.category_id)):
                raise ValueError("Choose an active category.")
            record.category = category
            record.description = str(payload.get("description", record.description or "")).strip() or None
        if kind == "varieties":
            parent_id = parse_int(payload.get("parent_product_id", record.parent_product_id), "parent_product_id")
            parent = db.session.get(ParentProduct, parent_id)
            if not parent or (not parent.is_active and (not record_id or parent_id != record.parent_product_id)):
                raise ValueError("Choose an active parent product.")
            if record_id and parent_id != record.parent_product_id and Item.query.filter_by(variety_id=record.id).first():
                raise ValueError("A variety used by items cannot be moved to another product.")
            record.parent_product = parent
        if "is_active" in payload:
            if not isinstance(payload["is_active"], bool):
                raise ValueError("is_active must be true or false.")
            record.is_active = payload["is_active"]
        db.session.add(record)
        try:
            db.session.flush()
            # Labels may change; existing SKUs and invoice snapshots never do.
            query = Item.query
            if kind == "products": query = query.filter_by(parent_product_id=record.id)
            elif kind == "varieties": query = query.filter_by(variety_id=record.id)
            elif kind == "grades": query = query.filter_by(grade_id=record.id)
            else: query = query.join(ParentProduct).filter(ParentProduct.category_id == record.id)
            for item in query.all():
                item.category = item.parent_product.category.name
                if kind != "categories":
                    item.item_name = variant_name(item.parent_product, item.variety, item.grade, **{name: getattr(item, name) for name in ATTRIBUTES})
            db.session.commit()
        except IntegrityError as exc:
            raise ValueError("That name or code already exists in this catalog scope.") from exc
        return CatalogService.serialize(record)

    @staticmethod
    @atomic_commerce
    def delete(kind, record_id):
        model = MODELS[kind]
        record = db.session.get(model, record_id)
        if not record:
            raise LookupError("Catalog record not found.")
        if kind == "categories":
            used = ParentProduct.query.filter_by(category_id=record_id).first()
        elif kind == "products":
            used = Item.query.filter_by(parent_product_id=record_id).first() or ProductVariety.query.filter_by(parent_product_id=record_id).first()
        else:
            used = Item.query.filter(getattr(Item, "variety_id" if kind == "varieties" else "grade_id") == record_id).first()
        for line_model in (SaleItem, PurchaseItem):
            column = getattr(line_model, {"categories": "category_id_snapshot", "products": "parent_product_id_snapshot",
                "varieties": "variety_id_snapshot", "grades": "grade_id_snapshot"}[kind])
            used = used or line_model.query.filter(column == record_id).first()
        if used:
            raise ValueError("This record is referenced by products or historical transactions. Deactivate it instead.")
        db.session.delete(record)
        db.session.commit()

    @staticmethod
    def resolve(payload, item=None, *, check_duplicate=True):
        require_fields(payload, [])
        parent_id = payload.get("parent_product_id", item.parent_product_id if item else None)
        if not parent_id:
            raise ValueError("Choose a parent product.")
        parent = db.session.get(ParentProduct, parse_int(parent_id, "parent_product_id"))
        if not parent or not parent.is_active or not parent.category.is_active:
            raise ValueError("The parent product and category must be active.")
        if payload.get("category_id") and parse_int(payload["category_id"], "category_id") != parent.category_id:
            raise ValueError("Parent product does not belong to the selected category.")
        selected = []
        for name, model in (("variety", ProductVariety), ("grade", QualityGrade)):
            value = payload.get(f"{name}_id", getattr(item, f"{name}_id", None))
            record = db.session.get(model, parse_int(value, f"{name}_id")) if value not in (None, "") else None
            if value not in (None, "") and (not record or not record.is_active):
                raise ValueError(f"Choose an active {name}.")
            if name == "variety" and record and record.parent_product_id != parent.id:
                raise ValueError("The variety does not belong to this parent product.")
            selected.append(record)
        variety, grade = selected
        attributes = {}
        for name in ATTRIBUTES:
            value = " ".join(str(payload.get(name, getattr(item, name, "")) or "").split())
            if len(value) > 80:
                raise ValueError(f"{name} supports at most 80 characters.")
            attributes[name] = value
        key = identity_key(parent.id, variety.id if variety else None, grade.id if grade else None, **attributes)
        if len(key) > 600:
            raise ValueError("Variant identity is too long. Shorten the optional attributes.")
        duplicate = Item.query.filter_by(variant_key=key).first()
        if check_duplicate and duplicate and (not item or duplicate.id != item.id):
            raise ValueError(f"Equivalent variant already exists: {duplicate.item_name} ({duplicate.sku}), item #{duplicate.id}. Select or reactivate it instead.")
        return parent, variety, grade, attributes, key

    @staticmethod
    def apply_identity(item, payload):
        parent, variety, grade, attributes, key = CatalogService.resolve(payload, item)
        item.parent_product, item.variety, item.grade = parent, variety, grade
        item.variant_key = key
        item.category = parent.category.name
        item.item_name = variant_name(parent, variety, grade, **attributes)
        for name, value in attributes.items(): setattr(item, name, value)
        item.description = str(payload.get("description", item.description or "")).strip() or None
        return parent, variety, grade

    @staticmethod
    def legacy_parent(payload):
        """Compatibility for old item clients: grouping, without inventing a grade."""
        name = clean_name(payload.get("item_name"))
        category_name = clean_name(payload.get("category"))
        category = Category.query.filter_by(name_key=category_name.casefold()).first()
        if not category:
            category = Category(name=category_name, name_key=category_name.casefold(), is_active=True)
            db.session.add(category)
            db.session.flush()
        parent = ParentProduct.query.filter_by(category_id=category.id, name_key=name.casefold()).first()
        if not parent:
            code, suffix = suggested_code(name), 1
            candidate = code
            while ParentProduct.query.filter_by(code=candidate).first():
                candidate, suffix = f"{code}{suffix}", suffix + 1
            parent = ParentProduct(name=name, name_key=name.casefold(), code=candidate, category=category, is_active=True)
            db.session.add(parent)
            db.session.flush()
        return parent.id

    @staticmethod
    def preview(payload):
        parent, variety, grade, attributes, key = CatalogService.resolve(payload, check_duplicate=False)
        duplicate = Item.query.filter_by(variant_key=key).first()
        return {"sku": generate_sku(parent, variety, grade), "item_name": variant_name(parent, variety, grade, **attributes),
            "duplicate": {"id": duplicate.id, "sku": duplicate.sku, "item_name": duplicate.item_name, "is_active": duplicate.is_active} if duplicate else None}

    @staticmethod
    @atomic_commerce
    def correct_sku(item_id, payload, user_id):
        require_fields(payload, [])
        item = Item.query.filter_by(id=item_id).with_for_update().first()
        if not item: raise LookupError("Item not found.")
        import re
        code = re.sub(r"[^A-Z0-9-]", "", str(payload.get("sku") or "").upper())
        code = re.sub(r"-+", "-", code).strip("-")
        reason = clean_name(payload.get("reason"), 500)
        if not code or len(code) > 100: raise ValueError("SKU must contain 1–100 letters, numbers or hyphens.")
        owner = sku_owner(code)
        if owner is not None and owner != item.id: raise ValueError("This SKU is owned by another item, including its historical aliases.")
        if code != item.sku:
            register_sku(item)
            db.session.add(SkuChange(item_id=item.id, old_sku=item.sku, new_sku=code, reason=reason, created_by_id=user_id))
            item.sku = code
            register_sku(item)
        db.session.commit()
        return item
