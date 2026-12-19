"""Rollback failed service calls and serialize commerce writes on PostgreSQL.

An advisory transaction lock also protects invoice numbering and shared account
balances. Item rows additionally use FOR UPDATE. Locks last until commit/rollback.
"""
from functools import wraps
from sqlalchemy import text
from app.models import db, Item


def acquire_commerce_lock():
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text("SELECT pg_advisory_xact_lock(724021, 1)"))


def atomic_commerce(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            acquire_commerce_lock()
            return function(*args, **kwargs)
        except Exception:
            db.session.rollback()
            raise
    return wrapped


def lock_items(ids):
    ids = sorted(set(int(value) for value in ids))
    return {item.id: item for item in Item.query.filter(Item.id.in_(ids)).order_by(Item.id)
            .with_for_update().populate_existing().all()}
