"""Dated purchase effects for reports and supplier ledgers, from immutable snapshots."""
from datetime import datetime

from app.models import db, PurchaseAudit, JournalEntry


def posted_purchase_events():
    audits = PurchaseAudit.query.filter(PurchaseAudit.action.in_(("created", "corrected", "cancelled"))).order_by(PurchaseAudit.id).all()
    events, seen = [], set()

    def append(audit, values, sign, journal_id, action):
        journal = db.session.get(JournalEntry, journal_id) if journal_id else None
        stamp = journal.entry_date if journal else datetime.fromisoformat(values["purchase_date"]).date()
        events.append(dict(purchase_id=audit.purchase_id, values=values, sign=sign, date=stamp, action=action))

    for audit in audits:
        if audit.purchase_id not in seen and audit.action != "created":
            append(audit, audit.old_values, 1, audit.original_journal_id, "original")
        seen.add(audit.purchase_id)
        if audit.action in ("corrected", "cancelled"):
            append(audit, audit.old_values, -1, audit.reversal_id,
                   "correction reversal" if audit.action == "corrected" else "cancelled")
        if audit.action in ("created", "corrected"):
            append(audit, audit.new_values, 1, audit.journal_id, audit.action)
    return seen, events
