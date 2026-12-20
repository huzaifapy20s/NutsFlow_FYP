# Sales and Purchase Returns — verification

Full and partial returns are available through **Return Items** in the existing Bills and Purchases action menus. The modal shows original references/rates, original/previously returned/remaining quantities, available purchase stock, condition, reason, settlement and calculated amount. Original invoice lines, totals, rates, cost snapshots and payment records remain; current outstanding/payment status and derived return status reflect the linked returns.

Return documents use unique `SRET-yy-xxxxxx` / `PRET-yy-xxxxxx` references. They retain immutable item/financial snapshots, creator, timestamps, reason, journal and stock movement references. History pages are capped at 10 records. Posted documents have no edit/delete endpoint: correct an incorrect return by an authorized cancellation/reversal and a new document. Existing invoice financial editing/cancellation is blocked once it has return history; notes-only editing remains supported under existing safeguards.

## Accounting policy

- Refund values use the original invoice line's allocated discount/tax-inclusive value. Cumulative proportional rounding allocates the final cent correctly across repeated partial returns.
- Sales returns reverse revenue and historical COGS. Received sellable goods enter stock at their historical cost, blended with current WAC. Damaged goods use an immediate inventory adjustment/write-off at that historical cost; they never increase net sellable stock. Their damage loss remains in the existing COGS account.
- Purchase returns remove fungible SKU stock at current WAC and credit the supplier at original invoice value. The difference posts to existing account `5000` (COGS) as a current-period return valuation gain/loss. It does not change any prior sale's cost snapshot. Carrying value uses the rounded before/after inventory-value difference so repeated small returns do not leave a penny in inventory after stock reaches zero. Purchase defaults and selling prices remain unchanged.
- Invoice outstanding is adjusted first. Any remaining refund requires a matching active Cash/Bank asset account and explicit confirmation that money was actually paid/received and has not been posted separately. Valid customer/supplier payment history is preserved.
- Return cancellation uses linked opposite journals and stock adjustments dated today. Goods/payment correction confirmation is required. Later effective stock activity, changed invoice outstanding or insufficient refund reversal funds block unsafe cancellation.
- Revenue, COGS, valuation differences, party ledgers, invoice summaries, product/sales/purchase reports and dashboard trends recognize dated return/reversal effects. Original historical periods are retained.

## Actual tests

| Check | Result |
| --- | --- |
| Final backend discovery | **281 tests: 163 passed, 118 opt-in PostgreSQL tests skipped** |
| Focused return tests | **15 passed** |
| Isolated PostgreSQL return tests | **17 passed**, including concurrent over-return prevention and duplicate-request idempotency |
| PostgreSQL legacy migration chain through new head | **1 passed** |
| Frontend unit tests | **19 passed** |
| Frontend ESLint / production build | Passed |
| Fixture-only Chrome desktop/mobile | Passed at 1366×768 and 390×844; every API request intercepted |
| Whitespace validation | `git diff --check` passed |

Mandatory sales scenario passed: return 2 kg from a 5 kg sale at Rs 900/kg, historical cost Rs 700/kg, actual cash refund Rs 1,800. Stock increases 2 kg; net revenue Rs 2,700, net COGS Rs 2,100, gross profit Rs 600; original bill remains. Mandatory purchase scenario passed: return 5 kg from 20 kg at Rs 700/kg, payable Rs 4,000. Stock decreases 5 kg, inventory decreases Rs 3,500, remaining payable Rs 500; original purchase remains.

Other coverage includes full/multiple partial returns, over-return rejection, damaged goods, pending-refund rejection without posting, original discount/tax rounding, different WAC, supplier/customer outstanding, cash/bank settlement, payment/stock cancellation guards, historical reporting dates, authorization, rollback, retained invoices, pagination, balanced journals and fractional inventory exhaustion without rounding residue. Discovery also runs the existing Bills/Purchase/Expense CRUD, pricing and UOM regression suites.

Screenshots: [sales desktop](sales-1366.png), [sales mobile](sales-390.png), [purchase desktop](purchases-1366.png), [purchase mobile](purchases-390.png), [sales history](sales-history-390.png), [purchase history](purchases-history-390.png).

## Migration and remaining blockers

New head: `8b3f6c7d9405`, parent `7a2e5b6c8394`. The upgrade only adds the linked return-document table/indexes; it does not reset or remove existing records. The application database has **not** been migrated by this task. Only disposable PostgreSQL test schemas were migrated.

From `Backend`, with the virtual environment active:

```powershell
python -m flask --app app:create_app db upgrade
```

**Unavailable settlement dependency:** pending refunds/customer or supplier credits require a dedicated credit document/allocation/settlement workflow. That option is disabled in the form and explicitly rejected by the API without any posting. Cross-invoice credit allocation is also unavailable; outstanding adjustments are limited to the original invoice. No synthetic cash movement or untracked negative party credit is created.

Existing limitations remain: no formal accounting-period locks or dedicated Trial Balance/Balance Sheet views. Returns/reversals post today and retain original journals; account-level balancing and inventory/party/cash/P&L/report reconciliation were tested. Formal period locking and those missing report views cannot be verified. Build retains the existing bundle-size/Browserslist advisories; no dependencies were upgraded.

## Modified files

- `Backend/app/models/return_document.py`, `models/__init__.py`.
- `Backend/app/api/return_routes.py`, `api/__init__.py`, `account_routes.py`.
- `Backend/app/services/return_service.py`, `sale_service.py`, `purchase_service.py`, `listing_service.py`, `product_report_service.py`, `report_service.py`.
- `Backend/migrations/versions/8b3f6c7d9405_returns.py`.
- `Backend/tests/test_returns.py`, `test_postgres_returns.py`.
- `Frontend/src/components/ReturnModal.jsx`, `pages/bills/BillDetailsPage.jsx`, `pages/purchases/PurchasePage.jsx`.
- `Frontend/scripts/returns-review.cjs` and this directory's verification artifacts.

Global CSS, sidebar, shared design components, Item View Modal and dependencies were left unchanged.
