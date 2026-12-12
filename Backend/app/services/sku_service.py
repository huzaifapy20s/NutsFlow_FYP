import re

from sqlalchemy import text

from app.models import Item, db


def generate_sku() -> str:
    # Serialize item writes until commit so simultaneous creates get distinct SKUs.
    # Include inactive items to avoid reusing a deleted item's code.
    db.session.execute(text("LOCK TABLE items IN SHARE ROW EXCLUSIVE MODE"))
    existing_skus = db.session.query(Item.sku).filter(Item.sku.like("SKU-%")).all()
    latest_number = 0
    for (sku,) in existing_skus:
        match = re.fullmatch(r"SKU-(\d{6,12})", sku)
        if match:
            latest_number = max(latest_number, int(match.group(1)))
    return f"SKU-{latest_number + 1:06d}"
