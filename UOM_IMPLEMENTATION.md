# NutsFlow centralized UOM implementation

## Delivered behavior

Weight inventory has one authoritative balance in grams. Purchases, POS sales, opening stock, adjustments, thresholds, reversals, valuation, WAC, and COGS use this balance. Kilograms, grams, and milligrams are entry/display units, with factors `1000`, `1`, and `0.001`. Non-weight items retain their own base unit and cannot use amount selling or weight conversions.

Item forms configure allowed purchase/selling units, defaults, pricing units, purchase/sale rates, and the weighing increment. Dry-fruit defaults are grams internally, kilograms for purchases, selling, and pricing, all three allowed weight units, and a 0.001 g increment. Average cost is explicitly shown per base unit and maintained by purchases. Opening stock and stock adjustments create stock movements and balanced inventory journals using the existing accounting service. Existing stock cost cannot be overwritten through item editing.

POS selection opens a compact editor within the existing layout. By Weight accepts a quantity, unit, and rate. By Amount accepts a budget and shows the target weight, rounded deliverable weight, and final payable. PKR 100/200/300/500/1,000 buttons only populate the amount. Cashiers can enter actual measured weight; the final charge and stock deduction follow that measurement. The form supports tab navigation, Enter to add, and Escape to cancel. Cart lines have independent IDs, so the same product can occur in multiple units/modes. Existing customers, invoice discounts, payments, credit statuses, and printing remain available.

Bill editing reuses the weight/amount editor. Saved receipts display actual delivered quantity, its unit, and the historical rate/pricing unit. Purchase editing, deletion, and undo use the same UOM rules. Stock reports show unit labels and divide retail rates by their pricing-unit factor. Quantity summaries group units. Best-selling products are ranked by revenue, which permits meaningful comparisons between weight and count products; each quantity keeps its own base-unit label. Existing dashboards, ledgers, income statements, and profit reports consume normalized stock and validated financial totals.

## Calculations and rounding

Backend arithmetic is centralized in `Backend/app/services/uom_service.py` and uses Python Decimal. Frontend arithmetic is centralized in `Frontend/src/utils/uom.js` and uses BigInt fixed-point values with 24 decimal places; no new dependencies were added.

```text
base_quantity = entered_quantity × quantity_unit_factor
price_per_base = transaction_rate ÷ pricing_unit_factor
line_total = actual_base_quantity × price_per_base
amount_target = requested_amount × pricing_unit_factor ÷ transaction_rate
```

Currency rounds once per line to two decimal places with ROUND_HALF_UP. The target weight rounds to the nearest multiple of the configured base-unit weighing increment, also half-up. Explicit actual measurements must match that increment. The requested budget and final charge appear separately; rounding is visible. Quantities support six decimal places in the base unit and nine in entered/display units; transaction rates support eight and base costs twelve. The existing money columns remain NUMERIC(10,2), with a maximum invoice amount of PKR 99,999,999.99.

At PKR 2,500/kg, 1 kg = PKR 2,500; 250 g = PKR 625; 500 mg = PKR 1.25; PKR 300 targets 120 g; PKR 100 targets 40 g. If the actual delivery for the PKR 300 request is 121 g, the payable is PKR 302.50 and stock decreases by 121 g.

Backend totals are authoritative. Client line totals/base quantities are ignored; supplied conversion factors must match the centralized factors. Duplicate cart lines are checked together against stock. Invalid amounts, quantities, rates, units, and weighing increments are rejected.

## Database changes

Revision `2b7f0c9d8e10` follows `196aba981137`.

| Table | Changes |
| --- | --- |
| items | Existing `unit` is the base unit. Added allowed purchase/selling units as JSON, default purchase/selling units, sale/purchase pricing units, purchase price, and weighing increment. Stock/threshold/increment are NUMERIC(24,6), average cost NUMERIC(24,12), rates NUMERIC(24,8). |
| sale_items | Existing `quantity` stores normalized base quantity; existing price stores the historical pricing-unit rate; cost snapshot is per base unit. Added entered/actual quantities, selected/base/pricing units, conversion factor, selling mode, and requested amount. |
| purchase_items | Existing quantity/cost are base quantity and landed base cost. Added entered/actual quantities, selected/base/pricing units, conversion factor, and historical purchase rate. |
| stock_movements | Quantity widened to NUMERIC(24,6), base cost to NUMERIC(24,12). Quantities/costs normalized with their products. |

Transaction constraints enforce positive entered/actual quantities and conversion factors, valid weight factors/pricing units, and `quantity = actual_measured_quantity × conversion_factor`. Existing nonnegative stock, prices, and financial constraints remain.

The API exposes item `base_unit` as an alias for `unit`. Transaction responses expose `quantity` as actual delivered quantity in `selected_unit`, plus an explicit `base_quantity`. Purchase `unit_cost` in responses is the entered historical rate; `base_unit_cost` exposes the normalized landed cost. This keeps forms and invoices readable without a second independent stock balance. Legacy item requests using `unit=kg` and a kilogram average cost are normalized, while new forms send explicit stock/pricing units. Transaction requests without units use the product defaults.

## Inventory and accounting

WAC uses `(old_base_stock × old_base_cost + purchased_base_quantity × landed_base_cost) ÷ new_base_stock`, retaining twelve cost decimals. Purchase discount/tax is allocated by line value into landed cost so the inventory addition agrees with the purchase journal. Sales snapshot base cost, and the existing accounting service posts the validated revenue and actual base quantity × snapshot cost as COGS. Profit reports use the same per-line COGS currency rounding as journals.

Sale edits/deletions reverse stock, customer balance, receipt-account balance, and accounting before applying replacement values. Purchase edits/deletions reverse supplier/account effects, inventory, WAC, and accounting. Purchases with unreversed downstream quantity/value effects are rejected to avoid rewriting historical WAC/COGS. Fully reversed downstream transactions do not block a safe purchase reversal. Historical purchases missing original stock movements require reconciliation. Transactions with linked subsequent payments require those payments to be reversed before editing/deleting the invoice. Original invoice IDs, numbers, and dates survive editing.

PostgreSQL commerce writes share a transaction-scoped advisory lock, including sales, purchases, items, payments, expenses, and manual journal posting. Product rows also use FOR UPDATE and fresh values. The lock protects stock, shared balances, and invoice numbering; failed service calls roll back. This deliberately serializes commerce writes for a small retail installation. SQLite is used for portable regression tests; PostgreSQL is required for production concurrency guarantees. Row locking and the nonnegative-stock constraint provide additional protection.

## Migration performed in this workspace

Inspection established that all three existing items were labeled `kg`; the original transaction services multiplied quantities by per-item rates without conversion. The migration converted stock and thresholds ×1,000 and base costs ÷1,000. Original transaction quantities and kilogram pricing units were copied into snapshot fields; rates, totals, journals, and balances were retained.

The configured PostgreSQL database is now at `2b7f0c9d8e10`. The verification script confirmed all **63 existing records across 18 tables** remained, with unchanged invoice totals, journals, customer/supplier/account balances, and inventory valuation. No records or relationships were deleted. Other recognized weight labels convert using their factors. Familiar count-unit labels stay unchanged; unfamiliar legacy labels stop the migration before DDL/data conversion for clarification.

Verified PostgreSQL custom-format backup:

`Backend/backups/before_uom_20261219T103306514819Z.dump` (77,613 bytes).

The archive was checked with `pg_restore --list`. An earlier backup is also present. Backups are excluded from Git because they contain private records. The migration intentionally refuses downgrade: restoring a verified pre-migration backup into a separate database is the safe rollback path; narrowing quantities or dropping snapshots would lose information.

For another copy of the original database, stop its API and run from `Backend`:

```powershell
..\.venv\Scripts\python.exe scripts/migrate_uom.py
```

This takes a backup, upgrades, then checks preservation. On this already-upgraded workspace it exits without changing data. The conventional separate commands are:

```powershell
..\.venv\Scripts\python.exe scripts/backup_database.py
..\.venv\Scripts\python.exe -m flask --app app:create_app db upgrade
```

Do not run the old backend code against the normalized database. Start/restart the updated application after migration.

## Verification results

- Backend: 40 unittest tests passed, including actual PostgreSQL migration and simultaneous-sale tests. The suite covers the numerical acceptance examples, mixed-product PKR 6,350 invoice, fractional-unit persistence, actual-weight adjustments, COGS/profit, balanced journals, rollback, edits/deletions, non-weight products, historical rates, login, authenticated APIs, customer payments, and expenses.
- Frontend: 7 Node tests passed for conversions, amounts, measured weight, scale rounding, purchase/retail pricing, grouping, validation, and cent rounding.
- `npm run lint`: successful, zero errors; 13 existing React hook warnings remain.
- `npm run build`: successful. Existing bundle-size and stale Browserslist-data warnings remain.
- Read-only smoke checks against the migrated configured database returned HTTP 200 for items, stock, best-selling and profit reports, dashboard summary/low-stock, and an existing purchase detail.
- `git diff --check`: successful.
- Additional `flask db check`: **not clean**, because of a pre-existing unrelated mismatch: `financial_accounts.account_type` is VARCHAR(4) from the original CASH/BANK migration, while its model includes ASSET. No UOM schema drift was reported. This was left unchanged to keep the UOM scope focused.
- No automated browser interaction or physical weighing-scale integration was executed. Weight entry is manual. Existing SQLAlchemy legacy API deprecation warnings remain.

Run checks from `Backend` (the PostgreSQL checks create/drop uniquely named disposable schemas; they do not reset public/application tables):

```powershell
$env:NUTSFLOW_TEST_POSTGRES = "1"
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Without that environment flag, the PostgreSQL-only tests are explicitly skipped. From `Frontend`:

```powershell
npm test
npm run lint
npm run build
```

## Running and demonstration

Use the existing configured PostgreSQL database and Python environment. In one terminal, from `Backend`:

```powershell
..\.venv\Scripts\python.exe -m flask --app app:create_app run
```

In a second terminal, from `Frontend`:

```powershell
npm run dev
```

Keep the existing frontend API configuration. No new environment settings or dependencies are required for application runtime. PostgreSQL client tools are needed for backups, and CREATE SCHEMA permission is needed only for the opt-in PostgreSQL tests.

1. Create a demo item with base g, allowed kg/g/mg, default/pricing units kg, sale price 2,500, purchase price 1,800, zero opening stock, and weighing increment 0.001 g.
2. Purchase 50 kg at 1,800/kg. Confirm purchase total 90,000, stock 50 kg (50,000 g internally), and average cost 1.80/g.
3. At POS, add 1 kg, 250 g, and 500 mg in By Weight mode; verify 2,500, 625, and 1.25. Clear the cart without checking out if only previewing.
4. Choose By Amount and PKR 300. Confirm target/delivery 120 g. Change actual measurement to 121 g and confirm the separately displayed final 302.50 before adding.
5. Add several products or duplicate lines with different units/modes. Select a receipt account for a paid sale, or a customer for a credit/partial sale. Save and print; confirm actual quantity and rate unit on the receipt.
6. For a fresh 50 kg demo stock, complete sales of 2 kg, 250 g, and PKR 300 (120 g). Confirm remaining stock 47.63 kg / 47,630 g.
7. Edit/delete a demo sale and confirm the stock/balance/journal effects reverse. Attempt to delete its source purchase while downstream sales remain; confirm rejection, then reverse the sale and retry.
8. Check stock/profit reports and ledgers. At cost 1.80/g, a 120 g sale for 300 has COGS 216 and gross profit 84.

## Created and modified files

The complete source-file inventory follows. Generated build output and private database backups are excluded.

### Created

- `Backend/app/services/transaction_service.py`
- `Backend/app/services/uom_service.py`
- `Backend/migrations/versions/2b7f0c9d8e10_centralized_uom.py`
- `Backend/scripts/backup_database.py`
- `Backend/scripts/migrate_uom.py`
- `Backend/tests/test_postgres_uom.py`
- `Backend/tests/test_uom.py`
- `Frontend/src/components/UomLineEditor.jsx`
- `Frontend/src/utils/uom.js`
- `Frontend/src/utils/uom.test.js`
- `UOM_IMPLEMENTATION.md`

### Modified

- `.gitignore`
- `Backend/app/api/account_routes.py`
- `Backend/app/api/item_routes.py`
- `Backend/app/api/purchase_routes.py`
- `Backend/app/api/sale_routes.py`
- `Backend/app/models/base.py`
- `Backend/app/models/item.py`
- `Backend/app/models/purchase_item.py`
- `Backend/app/models/sale_item.py`
- `Backend/app/models/stock_movement.py`
- `Backend/app/services/accounting_service.py`
- `Backend/app/services/expense_service.py`
- `Backend/app/services/inventory_service.py`
- `Backend/app/services/invoice_number_service.py`
- `Backend/app/services/payment_service.py`
- `Backend/app/services/purchase_service.py`
- `Backend/app/services/report_service.py`
- `Backend/app/services/sale_service.py`
- `Backend/app/services/sku_service.py`
- `Backend/app/utils/validators.py`
- `Frontend/eslint.config.js`
- `Frontend/package.json`
- `Frontend/src/features/items/itemsSlice.js`
- `Frontend/src/features/pos/posSlice.js`
- `Frontend/src/features/purchases/purchasesSlice.js`
- `Frontend/src/pages/bills/BillDetailView.jsx`
- `Frontend/src/pages/bills/BillEditPage.jsx`
- `Frontend/src/pages/items/ItemPage.jsx`
- `Frontend/src/pages/purchases/PurchasePage.jsx`
- `Frontend/src/pages/reports/BestSellingPage.jsx`
- `Frontend/src/pages/reports/StockReportPage.jsx`
- `Frontend/src/pages/sales/PosPage.jsx`
- `Frontend/src/utils/formatters.js`
