import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from flask_jwt_extended import create_access_token
from flask_migrate import upgrade
from sqlalchemy import text

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import (
    ChartAccountType,
    ChartOfAccount,
    FinancialAccount,
    FinancialAccountType,
    Sale,
    User,
    UserRole,
)
from app.services.accounting_service import AccountingService
from app.services.financial_report_service import FinancialReportService
import test_uom


class DueDatesAndPeriodsTestCase(unittest.TestCase):
    config_class = test_uom.TestConfig

    def setUp(self):
        test_uom.CommerceTests.setUp(self)
        self.client = self.app.test_client()

        # Reconcile cash opening balance so GL matches stored balances
        AccountingService.post_opening_balance(
            {
                "entity_type": "financial_account",
                "entity_id": self.cash.id,
                "amount": str(self.cash.opening_balance),
                "confirm_legacy_unposted": True,
            },
            self.user_id,
        )

        # Add a Bank account and a staff user for permission tests
        bank_chart = ChartOfAccount.query.filter_by(account_code="1010").first()
        if not bank_chart:
            bank_chart = ChartOfAccount(
                account_code="1010",
                account_name="Bank Account",
                account_type=ChartAccountType.ASSET,
                is_active=True,
            )
            db.session.add(bank_chart)
            db.session.flush()
        self.bank = FinancialAccount(
            account_name="Shop Bank",
            account_type=FinancialAccountType.BANK,
            chart_account_id=bank_chart.id,
            opening_balance=Decimal("0.00"),
            current_balance=Decimal("0.00"),
            is_active=True,
        )
        staff = User(
            full_name="Staff Operator",
            email="staff_dp@test.local",
            password_hash="not-used",
            role=UserRole.STAFF,
        )
        db.session.add_all([self.bank, staff])
        db.session.flush()

        # Give item stock so sales can proceed cleanly
        self.item.stock_quantity = Decimal("100000.000")  # 100 kg in grams
        db.session.commit()

        self.staff_id = staff.id
        self.cash_id = self.cash.id
        self.bank_id = self.bank.id
        self.customer_id = self.customer.id
        self.supplier_id = self.supplier.id
        self.item_id = self.item.id

    def tearDown(self):
        test_uom.CommerceTests.tearDown(self)

    def _headers(self, role="admin"):
        uid = self.user_id if role == "admin" else self.staff_id
        token = create_access_token(identity=str(uid), additional_claims={"role": role})
        return {"Authorization": f"Bearer {token}"}

    # ------------------------------------------------------------------
    # 1. Invoice Due Dates: creation, validation, cash vs credit, overdue
    # ------------------------------------------------------------------
    def test_credit_and_cash_sale_due_dates_and_validation(self):
        headers = self._headers("admin")
        today = date.today()
        due_future = (today + timedelta(days=15)).isoformat()
        due_past = (today - timedelta(days=1)).isoformat()

        # Cash sale works simply without due_date
        cash_resp = self.client.post(
            "/api/sales",
            headers=headers,
            json={
                "payment_method": "cash",
                "paid_amount": "900.00",
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "1", "selected_unit": "kg", "unit_price": "900.00"}
                ],
            },
        )
        self.assertEqual(cash_resp.status_code, 201, cash_resp.get_data(as_text=True))
        cash_sale = cash_resp.get_json()["data"]
        self.assertIsNone(cash_sale["due_date"])
        self.assertFalse(cash_sale["is_overdue"])
        self.assertEqual(cash_sale["overdue_days"], 0)

        # Credit sale rejects due_date earlier than invoice date
        bad_resp = self.client.post(
            "/api/sales",
            headers=headers,
            json={
                "customer_id": self.customer_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "due_date": due_past,
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "2", "selected_unit": "kg", "unit_price": "900.00"}
                ],
            },
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn("earlier", bad_resp.get_json()["message"].lower())

        # Partial credit sale accepts valid due_date
        credit_resp = self.client.post(
            "/api/sales",
            headers=headers,
            json={
                "customer_id": self.customer_id,
                "payment_method": "cash",
                "paid_amount": "500.00",
                "due_date": due_future,
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "2", "selected_unit": "kg", "unit_price": "900.00"}
                ],
            },
        )
        self.assertEqual(credit_resp.status_code, 201, credit_resp.get_data(as_text=True))
        credit_sale = credit_resp.get_json()["data"]
        self.assertEqual(credit_sale["due_date"], due_future)
        self.assertFalse(credit_sale["is_overdue"])
        self.assertEqual(credit_sale["overdue_days"], 0)

        # Backdate sale_date and due_date directly to verify overdue calculation
        sale_obj = db.session.get(Sale, credit_sale["id"])
        sale_obj.sale_date = datetime.now(timezone.utc) - timedelta(days=20)
        sale_obj.due_date = today - timedelta(days=5)
        db.session.commit()

        detail = self.client.get(f"/api/sales/{credit_sale['id']}", headers=headers).get_json()["data"]
        self.assertTrue(detail["is_overdue"])
        self.assertEqual(detail["overdue_days"], 5)

        # Payment context and party statement expose due_date & overdue status
        pay_ctx = self.client.get(
            f"/api/payments/customer/{self.customer_id}/context", headers=headers
        ).get_json()["data"]
        inv_ctx = next(i for i in pay_ctx["invoices"] if i["id"] == credit_sale["id"])
        self.assertEqual(inv_ctx["due_date"], (today - timedelta(days=5)).isoformat())
        self.assertTrue(inv_ctx["is_overdue"])
        self.assertEqual(inv_ctx["overdue_days"], 5)

        stmt = self.client.get(
            f"/api/reports/parties/customer/{self.customer_id}/statement", headers=headers
        ).get_json()["data"]
        open_inv = next(i for i in stmt["open_invoices"] if i["id"] == credit_sale["id"])
        self.assertEqual(open_inv["due_date"], (today - timedelta(days=5)).isoformat())
        self.assertTrue(open_inv["is_overdue"])
        self.assertEqual(open_inv["overdue_days"], 5)

        # Settling the remaining balance clears is_overdue while preserving due_date
        settle = self.client.post(
            "/api/payments/customer",
            headers=headers,
            json={
                "request_key": "due-date-settle-1",
                "customer_id": self.customer_id,
                "account_id": self.cash_id,
                "amount": "1300.00",
                "payment_date": today.isoformat(),
                "allocations": [{"invoice_id": credit_sale["id"], "amount": "1300.00"}],
            },
        )
        self.assertEqual(settle.status_code, 201, settle.get_data(as_text=True))

        paid_detail = self.client.get(f"/api/sales/{credit_sale['id']}", headers=headers).get_json()["data"]
        self.assertEqual(paid_detail["due_date"], (today - timedelta(days=5)).isoformat())
        self.assertFalse(paid_detail["is_overdue"])
        self.assertEqual(paid_detail["overdue_days"], 0)

    def test_purchase_due_dates_validation_and_non_financial_edit(self):
        headers = self._headers("admin")
        today = date.today()
        due_future = (today + timedelta(days=30)).isoformat()
        due_past = (today - timedelta(days=2)).isoformat()

        # Reject due_date earlier than purchase date
        bad_resp = self.client.post(
            "/api/purchases",
            headers=headers,
            json={
                "supplier_id": self.supplier_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "due_date": due_past,
                "purchase_items": [
                    {"item_id": self.item_id, "quantity": "5", "selected_unit": "kg", "unit_cost": "700.00"}
                ],
            },
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn("earlier", bad_resp.get_json()["message"].lower())

        # Create credit purchase with due_date
        ok_resp = self.client.post(
            "/api/purchases",
            headers=headers,
            json={
                "supplier_id": self.supplier_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "due_date": due_future,
                "purchase_items": [
                    {"item_id": self.item_id, "quantity": "5", "selected_unit": "kg", "unit_cost": "700.00"}
                ],
            },
        )
        self.assertEqual(ok_resp.status_code, 201, ok_resp.get_data(as_text=True))
        pur = ok_resp.get_json()["data"]
        self.assertEqual(pur["due_date"], due_future)
        self.assertFalse(pur["is_overdue"])

        # Non-financial edit updating due_date preserves history
        new_due = (today + timedelta(days=45)).isoformat()
        edit_resp = self.client.put(
            f"/api/purchases/{pur['id']}",
            headers=headers,
            json={
                "supplier_id": self.supplier_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "due_date": new_due,
                "expected_revision": pur["revision"],
                "reason": "Extended supplier credit terms",
                "purchase_items": [
                    {"item_id": self.item_id, "quantity": "5", "selected_unit": "kg", "unit_cost": "700.00"}
                ],
            },
        )
        self.assertEqual(edit_resp.status_code, 200, edit_resp.get_data(as_text=True))
        self.assertEqual(edit_resp.get_json()["data"]["due_date"], new_due)

    # ------------------------------------------------------------------
    # 2. Ageing Reports: actual due_date vs legacy invoice-date fallback
    # ------------------------------------------------------------------
    def test_ageing_uses_actual_due_dates_and_retains_legacy_fallback(self):
        headers = self._headers("admin")
        today = date.today()

        # Invoice 1: due_date 10 days in the FUTURE (even though sale_date is 40 days ago) -> Not Yet Due
        r1 = self.client.post(
            "/api/sales",
            headers=headers,
            json={
                "customer_id": self.customer_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "due_date": (today + timedelta(days=10)).isoformat(),
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "1", "selected_unit": "kg", "unit_price": "1000.00"}
                ],
            },
        )
        self.assertEqual(r1.status_code, 201, r1.get_data(as_text=True))
        s1 = db.session.get(Sale, r1.get_json()["data"]["id"])
        s1.sale_date = datetime.combine(today - timedelta(days=40), datetime.min.time(), tzinfo=timezone.utc)

        # Invoice 2: due_date 20 days PAST DUE -> 1-30 Days bucket
        r2 = self.client.post(
            "/api/sales",
            headers=headers,
            json={
                "customer_id": self.customer_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "due_date": (today + timedelta(days=1)).isoformat(),
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "2", "selected_unit": "kg", "unit_price": "1000.00"}
                ],
            },
        )
        self.assertEqual(r2.status_code, 201, r2.get_data(as_text=True))
        s2 = db.session.get(Sale, r2.get_json()["data"]["id"])
        s2.sale_date = datetime.combine(today - timedelta(days=50), datetime.min.time(), tzinfo=timezone.utc)
        s2.due_date = today - timedelta(days=20)
        db.session.commit()

        # Pure due_date ageing
        rep = self.client.get(
            "/api/reports/parties",
            headers=headers,
            query_string={"kind": "customer", "as_of": today.isoformat()},
        ).get_json()
        summary = rep["summary"]
        self.assertEqual(summary["ageing_basis"], "due_date")
        self.assertEqual(summary["due_date_invoice_count"], 2)
        self.assertEqual(summary["legacy_invoice_date_count"], 0)
        self.assertIsNone(summary["due_date_limitation"])
        row = rep["data"][0]
        self.assertEqual(Decimal(row["not_yet_due"]), Decimal("1000.00"))
        self.assertEqual(Decimal(row["days_1_30"]), Decimal("2000.00"))
        self.assertEqual(row["overdue_invoice_count"], 1)
        self.assertEqual(row["max_overdue_days"], 20)
        self.assertTrue(summary["reconciliation"]["is_reconciled"])

        # Invoice 3: legacy invoice WITHOUT due_date, dated 70 days ago -> 61-90 Days via invoice-age fallback
        r3 = self.client.post(
            "/api/sales",
            headers=headers,
            json={
                "customer_id": self.customer_id,
                "payment_method": "cash",
                "paid_amount": "0.00",
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "3", "selected_unit": "kg", "unit_price": "1000.00"}
                ],
            },
        )
        self.assertEqual(r3.status_code, 201, r3.get_data(as_text=True))
        s3 = db.session.get(Sale, r3.get_json()["data"]["id"])
        self.assertIsNone(s3.due_date)
        s3.sale_date = datetime.combine(today - timedelta(days=70), datetime.min.time(), tzinfo=timezone.utc)
        db.session.commit()

        mixed = self.client.get(
            "/api/reports/parties",
            headers=headers,
            query_string={"kind": "customer", "as_of": today.isoformat()},
        ).get_json()
        ms = mixed["summary"]
        self.assertEqual(ms["ageing_basis"], "mixed")
        self.assertEqual(ms["due_date_invoice_count"], 2)
        self.assertEqual(ms["legacy_invoice_date_count"], 1)
        self.assertIn("legacy", ms["due_date_limitation"].lower())
        mrow = mixed["data"][0]
        self.assertEqual(Decimal(mrow["not_yet_due"]), Decimal("1000.00"))
        self.assertEqual(Decimal(mrow["days_1_30"]), Decimal("2000.00"))
        self.assertEqual(Decimal(mrow["days_61_90"]), Decimal("3000.00"))
        self.assertTrue(ms["reconciliation"]["is_reconciled"])

    # ------------------------------------------------------------------
    # 3. Accounting Periods: permissions, overlap, mandatory reopen reason,
    #    pagination, audit history, and locked-period enforcement
    # ------------------------------------------------------------------
    def test_accounting_periods_permissions_overlap_reopen_reason_and_locks(self):
        admin_h = self._headers("admin")
        staff_h = self._headers("staff")
        today = date.today()
        p_start = (today - timedelta(days=5)).isoformat()
        p_end = (today + timedelta(days=5)).isoformat()

        # Staff cannot create accounting periods
        staff_create = self.client.post(
            "/api/accounts/periods",
            headers=staff_h,
            json={"name": "Unauthorized Period", "start_date": p_start, "end_date": p_end},
        )
        self.assertEqual(staff_create.status_code, 403)

        # Admin creates period
        create = self.client.post(
            "/api/accounts/periods",
            headers=admin_h,
            json={"name": "Current Month Lock", "start_date": p_start, "end_date": p_end},
        )
        self.assertEqual(create.status_code, 201, create.get_data(as_text=True))
        period = create.get_json()["data"]
        period_id = period["id"]
        self.assertFalse(period["is_closed"])

        # Overlapping period is rejected
        overlap = self.client.post(
            "/api/accounts/periods",
            headers=admin_h,
            json={
                "name": "Overlap Attempt",
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=20)).isoformat(),
            },
        )
        self.assertEqual(overlap.status_code, 400)
        self.assertIn("overlap", overlap.get_json()["message"].lower())

        # Create a sale while period is open so we can verify edit & cancel lock later
        sale_resp = self.client.post(
            "/api/sales",
            headers=admin_h,
            json={
                "customer_id": self.customer_id,
                "payment_method": "cash",
                "paid_amount": "900.00",
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "1", "selected_unit": "kg", "unit_price": "900.00"}
                ],
            },
        )
        self.assertEqual(sale_resp.status_code, 201, sale_resp.get_data(as_text=True))
        sale = sale_resp.get_json()["data"]

        # Staff cannot close period
        self.assertEqual(
            self.client.post(f"/api/accounts/periods/{period_id}/close", headers=staff_h, json={}).status_code,
            403,
        )

        # Admin closes period
        close = self.client.post(
            f"/api/accounts/periods/{period_id}/close",
            headers=admin_h,
            json={"reason": "Month-end close completed"},
        )
        self.assertEqual(close.status_code, 200)
        self.assertTrue(close.get_json()["data"]["is_closed"])

        # Locked period blocks: (a) new posting, (b) invoice cancellation
        blocked_transfer = self.client.post(
            "/api/accounts/transfers",
            headers=admin_h,
            json={
                "from_account_id": self.cash_id,
                "to_account_id": self.bank_id,
                "amount": "1000.00",
                "entry_date": today.isoformat(),
            },
        )
        self.assertEqual(blocked_transfer.status_code, 400)
        self.assertIn("closed", blocked_transfer.get_json()["message"].lower())

        blocked_cancel = self.client.post(
            f"/api/sales/{sale['id']}/cancel",
            headers=admin_h,
            json={
                "expected_revision": sale["revision"],
                "reason": "Attempt cancel in locked period",
                "stock_recovery_confirmed": True,
                "payment_correction_confirmed": True,
            },
        )
        self.assertEqual(blocked_cancel.status_code, 400)
        self.assertIn("closed", blocked_cancel.get_json()["message"].lower())

        # Reopen requires mandatory reason
        reopen_no_reason = self.client.post(
            f"/api/accounts/periods/{period_id}/reopen",
            headers=admin_h,
            json={"reason": "   "},
        )
        self.assertEqual(reopen_no_reason.status_code, 400)
        self.assertIn("reason", reopen_no_reason.get_json()["message"].lower())

        # Staff cannot reopen
        self.assertEqual(
            self.client.post(
                f"/api/accounts/periods/{period_id}/reopen",
                headers=staff_h,
                json={"reason": "Staff attempt"},
            ).status_code,
            403,
        )

        # Admin reopens with valid reason and audit_history records full trail
        reopen_ok = self.client.post(
            f"/api/accounts/periods/{period_id}/reopen",
            headers=admin_h,
            json={"reason": "Auditor approved adjustment"},
        )
        self.assertEqual(reopen_ok.status_code, 200)
        reopened = reopen_ok.get_json()["data"]
        self.assertFalse(reopened["is_closed"])
        actions = [e["action"] for e in reopened["audit_history"]]
        self.assertEqual(actions, ["created_open", "closed", "reopened"])
        self.assertEqual(reopened["audit_history"][-1]["reason"], "Auditor approved adjustment")

        # Paginated listing respects per_page <= 10 and status filter
        for idx in range(11):
            d0 = today + timedelta(days=30 + idx * 5)
            d1 = d0 + timedelta(days=3)
            resp = self.client.post(
                "/api/accounts/periods",
                headers=admin_h,
                json={"name": f"Future P{idx}", "start_date": d0.isoformat(), "end_date": d1.isoformat()},
            )
            self.assertEqual(resp.status_code, 201)

        page1 = self.client.get(
            "/api/accounts/periods", headers=admin_h, query_string={"page": 1, "per_page": 25}
        ).get_json()
        self.assertEqual(len(page1["data"]), 10)
        self.assertEqual(page1["pagination"]["per_page"], 10)
        self.assertEqual(page1["pagination"]["total_records"], 12)

        closed_only = self.client.get(
            "/api/accounts/periods", headers=admin_h, query_string={"status": "closed"}
        ).get_json()
        self.assertEqual(closed_only["pagination"]["total_records"], 0)

    def test_same_day_bill_cancel_with_remote_server_timezone_nets_today_profit_to_zero(self):
        from app.services.accounting_service import local_business_date
        from app.services.report_service import ReportService

        # Simulate a PostgreSQL server in UTC-8 returning the same instant as local today
        now_local = datetime.now().astimezone()
        pg_minus8 = now_local.astimezone(timezone(timedelta(hours=-8)))
        self.assertEqual(local_business_date(pg_minus8), date.today())

        admin_h = self._headers("admin")
        sale_resp = self.client.post(
            "/api/sales",
            headers=admin_h,
            json={
                "payment_method": "cash",
                "paid_amount": "900.00",
                "sale_items": [
                    {"item_id": self.item_id, "quantity": "1", "selected_unit": "kg", "unit_price": "900.00"}
                ],
            },
        )
        self.assertEqual(sale_resp.status_code, 201, sale_resp.get_data(as_text=True))
        sale = sale_resp.get_json()["data"]

        cancel_resp = self.client.post(
            f"/api/sales/{sale['id']}/cancel",
            headers=admin_h,
            json={
                "expected_revision": sale["revision"],
                "reason": "Customer returned goods immediately",
                "stock_recovery_confirmed": True,
                "payment_correction_confirmed": True,
            },
        )
        self.assertEqual(cancel_resp.status_code, 200, cancel_resp.get_data(as_text=True))

        today = date.today()
        pnl = FinancialReportService.profit_and_loss(today, today)
        self.assertEqual(Decimal(pnl["gross_sales"]), Decimal("0.00"))
        self.assertEqual(Decimal(pnl["total_cogs"]), Decimal("0.00"))
        self.assertEqual(Decimal(pnl["net_profit"]), Decimal("0.00"))

        dash = ReportService.get_dashboard_summary()
        self.assertEqual(Decimal(dash["today_sales"]), Decimal("0.00"))


class MigrationDueDateTestCase(unittest.TestCase):
    # ------------------------------------------------------------------
    # 4. Safe Migration Verification: a1b2c3d4e5f6 -> b2c3d4e5f6a7
    # ------------------------------------------------------------------
    def test_migration_b2c3d4e5f6a7_preserves_legacy_invoices_with_null_due_date(self):
        fd, mig_db = tempfile.mkstemp(prefix="nutsflow_mig_due_", suffix=".db")
        os.close(fd)
        try:
            class MigConfig(Config):
                TESTING = True
                SQLALCHEMY_DATABASE_URI = f"sqlite:///{mig_db}"

            mig_app = create_app(MigConfig)
            with mig_app.app_context():
                try:
                    mig_dir = os.path.join(os.path.dirname(__file__), "..", "migrations")
                    upgrade(directory=mig_dir, revision="a1b2c3d4e5f6")
                    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                    db.session.execute(
                        text(
                            "INSERT INTO users (full_name, email, password_hash, role, is_active, created_at, updated_at) "
                            "VALUES ('Mig Admin', 'mig@test.local', 'x', 'ADMIN', 1, :ts, :ts)"
                        ),
                        {"ts": ts},
                    )
                    uid = db.session.execute(text("SELECT id FROM users WHERE email = 'mig@test.local'")).scalar()
                    db.session.execute(
                        text(
                            "INSERT INTO sales (invoice_number, sale_date, subtotal, discount_amount, tax_amount, total_amount, paid_amount, balance_due, payment_status, payment_method, sale_status, created_by_id, created_at, updated_at) "
                            "VALUES ('LEGACY-S1', :ts, 1000, 0, 0, 1000, 0, 1000, 'UNPAID', 'CASH', 'COMPLETED', :uid, :ts, :ts)"
                        ),
                        {"ts": ts, "uid": uid},
                    )
                    db.session.execute(
                        text(
                            "INSERT INTO suppliers (supplier_name, opening_balance, current_balance, is_active, created_at, updated_at) "
                            "VALUES ('Legacy Supp', 0, 500, 1, :ts, :ts)"
                        ),
                        {"ts": ts},
                    )
                    supp_id = db.session.execute(text("SELECT id FROM suppliers WHERE supplier_name = 'Legacy Supp'")).scalar()
                    db.session.execute(
                        text(
                            "INSERT INTO purchases (supplier_id, invoice_number, purchase_date, subtotal, discount_amount, tax_amount, total_amount, paid_amount, balance_due, payment_status, payment_method, purchase_status, created_by_id, created_at, updated_at) "
                            "VALUES (:sid, 'LEGACY-P1', :ts, 500, 0, 0, 500, 0, 500, 'UNPAID', 'CASH', 'COMPLETED', :uid, :ts, :ts)"
                        ),
                        {"sid": supp_id, "uid": uid, "ts": ts},
                    )
                    db.session.commit()
                    db.session.remove()

                    # Upgrade to head (b2c3d4e5f6a7)
                    upgrade(directory=mig_dir, revision="head")

                    sale_due = db.session.execute(
                        text("SELECT due_date FROM sales WHERE invoice_number = 'LEGACY-S1'")
                    ).scalar()
                    pur_due = db.session.execute(
                        text("SELECT due_date FROM purchases WHERE invoice_number = 'LEGACY-P1'")
                    ).scalar()
                    self.assertIsNone(sale_due)
                    self.assertIsNone(pur_due)

                    # Legacy ageing retains invoice_date fallback without inventing due dates
                    report = FinancialReportService.party_report("supplier")
                    self.assertEqual(report["ageing_basis"], "invoice_date")
                    self.assertEqual(report["legacy_invoice_date_count"], 1)
                    self.assertEqual(report["due_date_invoice_count"], 0)
                finally:
                    db.session.remove()
                    db.engine.dispose()
        finally:
            if os.path.exists(mig_db):
                os.remove(mig_db)


if __name__ == "__main__":
    unittest.main()
