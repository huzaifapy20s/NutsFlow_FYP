"""Central SKU generation. Prices, suppliers, quantities and UOM never enter identity."""
import re
import unicodedata

from sqlalchemy import func
from app.models import Item, SkuIdentifier, db


def normalize_code(value, *, fallback=None):
    raw = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    code = re.sub(r"[^A-Z0-9]", "", raw.upper())
    if not code:
        if fallback:
            return fallback
        raise ValueError("Code must contain a letter or number.")
    if len(code) > 20:
        raise ValueError("Catalog codes support at most 20 letters/numbers.")
    return code


def suggested_code(name):
    code = normalize_code(name, fallback="PROD")
    return code if any(char.isdigit() for char in code) else code[:3]


def sku_owner(sku):
    key = str(sku).upper()
    identifier = db.session.get(SkuIdentifier, key)
    return identifier.item_id if identifier else db.session.query(Item.id).filter(func.upper(Item.sku) == key).scalar()


def generate_sku(parent=None, variety=None, grade=None):
    if parent is None:
        prefix = "SKU"
    else:
        prefix = f"{parent.code}-{variety.code if variety else 'GEN'}-{grade.code if grade else 'NA'}"
    candidate, suffix = prefix, 1
    while sku_owner(candidate) is not None:
        candidate = f"{prefix}-{suffix:03d}"
        suffix += 1
    return candidate


def register_sku(item):
    key = item.sku.upper()
    owner = sku_owner(key)
    if owner is not None and owner != item.id:
        raise ValueError("This SKU is already assigned, including historical SKU aliases.")
    if not db.session.get(SkuIdentifier, key):
        db.session.add(SkuIdentifier(sku=key, item_id=item.id))
