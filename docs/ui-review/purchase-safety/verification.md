# Safe Purchase CRUD verification — 2026-12-20

Purchase corrections and cancellations now use the existing audit/reversal pattern. Invoice references, original snapshots and journal entries remain traceable. The existing purchase form, pricing preview, UOM inputs, Item View Modal, global CSS and sidebar were preserved.

## Confirmed defects and targeted changes

- Cancellation lacked a reason, revision check, cancellation metadata and dedicated history. Added administrator-only cancellation/history APIs, with no permanent deletion route.
- The frontend still offered Delete/Undo, which could recreate a cancelled purchase as another transaction. Removed that path and added Cancel Purchase, View History and Print Invoice.
- Notes-only edits unnecessarily reversed accounting and inventory. They now append history without financial/stock changes and remain possible with dependent stock activity or linked payments.
- Financial edits now retain original invoice/item snapshots, reverse only the effective posting and apply the corrected purchase atomically. Linked supplier payments block financial edits/cancellation. Payment reductions and paid cancellation require explicit prior settlement confirmation.
- Stock validation now checks effective quantity/cost evidence and dependent movements, rather than available quantity alone. It uses the current posting for each SKU, including an SKU added by a correction. Missing/inconsistent historical evidence rejects the change.
- Price reversals now follow effective ownership, including cancellation of a later purchase. Newer manual prices and purchase references are protected, including when another SKU is added to an older invoice. Actual purchase rates, current defaults, selling prices and WAC remain separate.
- Purchase reports/dashboard trends use immutable snapshots and journal posting/reversal dates. Supplier ledgers retain separate invoice/payment rows and dated correction/cancellation effects, without fabricated opening balances.
- Added create-request idempotency, changed-payload rejection, revision checks, transaction/row locking and rollback coverage. History/listing pages remain capped at 10 rows; cancelled purchases remain searchable and printable with a Cancelled label.

## Actual verification

| Check | Result |
| --- | --- |
| Backend unittest discovery | 249 discovered: **148 passed**, 101 opt-in PostgreSQL tests skipped |
| Isolated PostgreSQL purchase safety suite | **23 passed**, including concurrent edits, duplicate creates and duplicate cancellation |
| PostgreSQL legacy migration chain through `7a2e5b6c8394` | **1 passed**; existing records, invoice units and inventory valuation retained |
| Frontend unit tests | **19 passed** |
| Frontend ESLint and production build | Passed |
| Chrome desktop/mobile fixture checks | Passed at 1366×768 and 390×844; every API request intercepted, no application database writes |
| Whitespace validation | `git diff --check` passed |

Scenario A verified: 20 kg at Rs 700/kg, Rs 10,000 paid, Rs 4,000 payable → corrected to 15 kg, Rs 10,500 value, Rs 10,000 paid, Rs 500 payable. Original/corrected journals and audit snapshots remain. Scenario B verified: after selling 15 kg, cancellation rejects without changing stock, accounts, historical COGS or profit.

Other checks cover repeated edits, subsequent purchases/adjustments, safely reversed downstream transactions, linked payments, unresolved refunds, stale revisions, failed posting/price synchronization rollback, manual prices, added-SKU independence, kg/g/mg conversion, supplier reassignment, ledger rows, balanced journals, stock valuation, missing legacy evidence and history pagination. Existing Expense/Bills, pricing and UOM suites remain passing.

Browser checks cover the unchanged create form and average-cost/profit preview, editing the same invoice, Details/History, cancellation confirmation and printing a cancelled invoice. Screenshots: [create desktop](create-1366.png), [create mobile](create-390.png), [edit desktop](edit-1366.png), [edit mobile](edit-390.png), [history desktop](history-1366.png), [history mobile](history-390.png), [cancel mobile](cancel-390.png).

## Migration and blockers

New migration: `Backend/migrations/versions/7a2e5b6c8394_purchase_audit.py`, parent `6f1d4a5b7283`. It adds nullable cancellation/idempotency fields and the new audit table. No existing invoice data is removed and no legacy events are invented.

With the virtual environment activated, run from `Backend`:

```powershell
python -m flask --app app:create_app db upgrade
```

The application database has **not** been upgraded by this task. Migration verification used only newly created disposable test schemas; application/public tables were not modified.

The repository still lacks formal closed-period locks and dedicated Trial Balance/Balance Sheet report views. Original journals are retained and corrections post today. Account-level journal balancing, inventory, cash/bank, supplier/AP, P&L, purchase reporting and dashboard effects were checked; formal period enforcement and those report views remain unavailable. Unknown or inconsistent legacy history requires reconciliation. This phase adds no Purchase Returns, Sales Returns or supplier refund workflow.

The build retains its existing bundle-size and Browserslist-age advisories. No dependencies were upgraded.

## Modified files

- Models: `Backend/app/models/purchase.py`, `user.py`, `__init__.py`.
- Services: `Backend/app/services/purchase_service.py`, `purchase_history_service.py`, `inventory_service.py`, `pricing_service.py`, `accounting_service.py`, `listing_service.py`, `product_report_service.py`.
- APIs: `Backend/app/api/purchase_routes.py`, `account_routes.py` (supplier ledger only), `dashboard_routes.py` (purchase trend only).
- Migration: `Backend/migrations/versions/7a2e5b6c8394_purchase_audit.py`.
- Tests: `Backend/tests/test_purchase_safety.py`, `test_postgres_purchase_safety.py`; existing `test_uom.py`, `test_pricing.py`, `test_variants.py` calls updated to supply required reasons/revisions/settlement confirmations.
- Frontend: `Frontend/src/pages/purchases/PurchasePage.jsx`, `Frontend/src/features/purchases/purchasesSlice.js`, `Frontend/src/components/PurchaseSafety.jsx`, `Frontend/src/utils/purchaseInvoice.js`.
- Browser verification: `Frontend/scripts/purchase-safety-review.cjs` and this directory's report/screenshots.
