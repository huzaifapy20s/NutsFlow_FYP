# Product variants, quality and stable SKUs

Implemented in the existing Flask/SQLAlchemy/PostgreSQL and React/Redux application. The completed UOM arithmetic, weighted average costing, double-entry journals, purchase/payment workflows, compact POS and receipt formatting are retained.

## Product hierarchy and ownership

`Category → Parent product → Sellable item/variant → Stable SKU`

For example, Dry Fruits → Almonds → American Almonds – Standard → `ALM-AME-STD`.

The existing `items.id` remains the inventory identity referenced by purchases, sales and stock movements. Each variant owns its stock, actual weighted average cost (WAC), reference purchase rate, selling rate, low-stock threshold and UOM settings. Parent products have no separate stock balance and cannot be added directly to a sale.

Varieties belong to a parent product; grades are reusable across products. Variety, grade, origin, size, processing and form are optional. Variant identity includes the parent, variety, grade and four optional distinguishing attributes, normalized for whitespace and case. Price, supplier, quantity and entry unit are excluded.

The Product Catalog page provides dynamic category, parent, variety and grade administration, searching, active status and links to a parent's variants. Referenced catalog records cannot be deleted, including records referenced only by invoice history. Deactivate them instead. Deactivating a category, parent, variety or grade also makes its variants unavailable for new purchases and sales.

## SKU generation and permissions

- New SKUs use `PRODUCT-VARIETY-GRADE`, such as `ALM-AME-STD` or `CSH-W320-STD`.
- Configure codes in Product Catalog. Codes are uppercase alphanumeric, at most 20 characters each; meaningful codes such as W320 are retained. Omitted variety/grade use `GEN`/`NA`.
- A distinct variant sharing those codes receives a suffix, such as `ALM-AME-STD-001`. An equivalent variant is rejected rather than silently assigned another SKU.
- The frontend requests an authoritative backend preview. Creation generates the final identifier again under the PostgreSQL commerce lock. The preview is advisory: another administrator may create an item before save.
- Current SKU and normalized variant identity have database uniqueness constraints. SKU aliases have their own unique primary key. Commerce writes and row locks serialize relevant changes; concurrent creation and overselling are tested on PostgreSQL.
- Renaming a parent, variety or grade, changing its code, changing prices or supplier, or entering kg/g/mg does not change an existing SKU.
- Admins can explicitly correct a SKU from Edit Variant with a required reason. The audit records old/new identifiers, administrator and timestamp. Old identifiers remain reserved searchable aliases and historical invoice identifiers stay unchanged.
- Catalog/item mutations and SKU corrections require the existing `admin` role on the backend. Staff may read/search and use active variants in transactions. Frontend controls follow the same roles.

## Item, purchase and POS workflows

Add/Edit Item uses a shared variant form: filtered category/parent/variety selectors, reusable grades, optional attributes, generated name/SKU, reference purchase rate, selling rate, estimated gross profit/margin, UOM and inventory settings. Quick creation of catalog records is available to administrators without leaving the form. Equivalent variants are identified before submission and the existing item can be selected.

Reference purchase price is an estimate, separate from actual WAC. New variants start at zero stock. Inventory offers an explicit opening-stock option with actual valuation cost and the existing stock movement/journal workflow. Creating an item from a purchase never creates opening stock. Ordinary metadata edits omit stock and WAC unless stock was explicitly adjusted, avoiding an accidental overwrite of a concurrent purchase.

On a purchase line, search by name, parent, variety, grade, current SKU or old SKU alias. **Add new item** opens the reusable variant form while the purchase draft stays mounted. Saving selects the new item into that exact line and preserves supplier, other lines, quantities, notes, discount and payment data. Stock increases only after the purchase is finalized. Staff use existing variants; administrative quick creation remains restricted.

The POS keeps its search-only, single-screen flow and inline quantity/rate editing. Search returns active sellable variants; exact current/old SKU matches rank first. The cart stores exact item IDs, so two grades of the same parent stay separate. Both weight and amount selling use that variant's price, stock and weighing increment. Checkout, customer/payment choices and discounts use the existing sale service.

Weight-based items retain grams as the inventory base, kg/g/mg entry, default kg purchase/sale entry and kg price basis. Display formatting trims database zero padding and bounds receipt decimals without reducing stored precision or altering calculations.

Invoices now show the variant name and SKU. Sale/purchase lines store name, SKU, parent/category, variety/grade and grouping IDs as transaction snapshots, alongside the existing quantity/unit/rate/cost snapshots. Later label changes and SKU corrections do not rewrite old invoices. Edits retain original identity snapshots for retained items; newly added items capture current identity.

## Stock, WAC, accounting and reports

Purchases/sales continue through the existing inventory and accounting services, using only the selected variant ID. WAC uses remaining base stock and normalized purchase costs:

`(remaining stock × current WAC + purchase quantity × purchase cost) / new stock`

Verified example: 50 kg at PKR 1,800/kg followed by 30 kg at PKR 2,000/kg gives 80 kg, PKR 150,000 inventory value and PKR 1,875/kg WAC. A PKR 300 sale at PKR 2,500/kg consumes 120 g, posts PKR 225 COGS and produces PKR 75 gross profit. Other variants' stock/cost are unchanged. Purchase price changes do not change selling price or SKU.

Inventory supports category/parent/variety/grade/status/stock filters, optional parent grouping, variant valuation, low-stock thresholds and each variant's movement history. Parent totals sum compatible base units; count units and weight are never added together.

Sales, stock and best-selling reports share catalog filters. **Product Analysis** adds purchases, sales, inventory valuation, COGS, gross profit and low-stock counts grouped by variant, parent or category. It aggregates stock, purchases and sales separately to avoid multiplying rows through joins. Invoice discounts/tax are allocated proportionally with a final-line cent residual, so grouped amounts reconcile with invoice totals. Historical transaction filters use snapshot grouping IDs. Stock is the current balance; date filters apply to transactions.

Overall Profit & Loss continues to include the existing operating expenses. Product Analysis provides product gross profit and links to overall P&L; it does not invent an allocation of general business expenses to variants. Dashboard shows parent/variant counts and variant-specific sellable low-stock alerts.

## Schema and API

Migration: `3c8a1d2e4f50`, following UOM revision `2b7f0c9d8e10`.

| Schema | Purpose |
|---|---|
| `categories` | Unique normalized name, active state |
| `parent_products` | Category FK, unique product code, name unique within category |
| `product_varieties` | Parent FK, name/code unique within parent |
| `quality_grades` | Reusable unique normalized name and code |
| `items` additions | Catalog FKs, unique variant identity, optional attributes/description; display name widened to 300 |
| `sku_identifiers` | Reserved current and historical SKU ownership |
| `sku_changes` | Administrator SKU correction audit |
| `sale_items`, `purchase_items` additions | Historical identity labels and grouping FKs |

Foreign keys use restrictive deletion. Catalog/grouping and SKU ownership lookups are indexed. Existing quantities, numeric precision and financial tables are unchanged by this migration.

New API surfaces, under existing JWT authentication:

| Endpoint | Access/purpose |
|---|---|
| `GET /api/catalog/lookup` | Catalog selectors |
| `GET /api/catalog/{categories,products,varieties,grades}?q=...` | Search catalog |
| `POST /api/catalog/{kind}`; `PUT/DELETE /api/catalog/{kind}/{id}` | Admin configuration; delete unused only |
| `POST /api/items/sku-preview` | Authoritative name/SKU and equivalent variant detection |
| `POST /api/items/{id}/sku-correction` | Admin correction with reason |
| `GET /api/items/{id}/sku-history` | Admin correction audit |
| `GET /api/items/{id}/movements` | Variant stock history |
| `GET /api/reports/products` | Variant/parent/category analysis |

Existing item/report endpoints accept catalog ID filters. Items accept `q`, `include_inactive=true` and stock status. Reports accept `group_by=variant|parent|category`, catalog IDs, `item_id`, and transaction `date_from`/`date_to` where relevant. Existing transaction APIs still take exact `item_id` values. Old item-creation clients using item name/category receive managed legacy-compatible parent/category records; no quality is inferred.

## Migration, backup and rollback

**This workspace's configured database has already been migrated and verified.** A private custom-format backup was written to:

`Backend/backups/before_variants_20261219T120858011413Z.dump`

The backup archive was checked using `pg_restore --list`. The migration helper compared **all original columns of all 83 existing records across 18 original tables**, with no differences. Three existing item IDs and SKUs remain intact. New grouping and identity snapshots were checked separately. No demonstration purchases or sales were inserted into the real database.

Each legacy item gets its own parent with code `LEGACY{id}`; original items are never merged. Existing category labels are mapped to normalized catalog categories. Variety and grade remain unspecified. Administrators can later assign known attributes and configure useful parent codes through the UI. Existing SKUs remain unchanged even if they do not match the new format.

On another existing installation, stop its API and other writers before running these commands from the repository root:

```powershell
Set-Location Backend
# If still on the initial revision, normalize and verify UOM first:
..\.venv\Scripts\python.exe scripts\migrate_uom.py
# From the UOM revision, back up, migrate and verify every original record:
..\.venv\Scripts\python.exe scripts\migrate_variants.py
..\.venv\Scripts\python.exe -m flask --app app:create_app db current
```

Both helpers return without changing an already migrated database. The UOM helper targets its own revision explicitly. PostgreSQL client tools (`pg_dump`, `pg_restore`) must be installed; backup credentials are obtained from the configured database URL without logging them. Backups are gitignored and contain private records.

The direct Alembic command, for an installation with its own verified backup/verification process, is:

```powershell
..\.venv\Scripts\python.exe -m flask --app app:create_app db upgrade 3c8a1d2e4f50
```

The migration takes the commerce advisory lock and exclusive locks on item/invoice-line tables, and PostgreSQL DDL is transactional. Unexpected revisions or conflicting case-insensitive legacy SKUs stop the helper. An administrator must resolve ambiguous SKU ownership before retrying; no automatic merging or renumbering is performed. Other database engines are not the supported production migration target.

An in-place downgrade deliberately stops rather than dropping SKU audit or invoice history. For rollback, stop writers, preserve a fresh backup of the post-migration database, and restore the pre-variant backup into a **separate new database**. Example commands from Backend, with PostgreSQL client tools on PATH:

```powershell
createdb -U postgres nutsflow_variant_rollback
pg_restore -U postgres --no-owner --dbname nutsflow_variant_rollback .\backups\before_variants_20261219T120858011413Z.dump
```

Use your deployment's host/port/user as appropriate and authenticate without placing passwords in command text. Verify original item IDs, stocks, invoice totals, balances and journals in that restored database, then point a matching pre-variant application version at it and restart. Transactions entered after the backup require explicit reconciliation; restoring an older backup does not preserve those newer transactions. Do not restore over or drop the current database.

## Executed verification

| Check | Actual result |
|---|---|
| Backend `unittest discover`, PostgreSQL enabled | **90 passed**, final run 49.402 seconds; includes purchase/sale snapshot retention after edits and selling-price changes |
| PostgreSQL migration/concurrency tests | Included in the 90: isolated schema migration, same/different variant concurrent creation, sale overselling, rollback |
| Frontend `npm test` | **13 passed** |
| Frontend `npm run lint` | **0 errors, 13 existing hook warnings** |
| Frontend `npm run build` | Passed; bundle-size and stale Browserslist-data warnings remain |
| Browser purchase/catalog/report smoke check | Passed with isolated fixture APIs: quick grade creation, variant creation, zero stock, exact line selection, preserved supplier/first-line quantity/notes, duplicate selection, inventory/catalog/analysis navigation |
| Browser POS/receipt regression check | Passed with isolated fixture APIs: search-only results, inline entry/editing, amount/weight sale, payment, keyboard save, seven viewport sizes, long-cart internal scroll, receipt screen/print column bounds |
| Migrated configured database | 21 authenticated read-only API checks passed, including catalog, stock/history, purchases, sales, dashboard and reports |
| Migration helper reruns | Both UOM and variant helpers returned safely without changes |
| `git diff --check` | Passed |
| Alembic `db check` | Reports only the pre-existing financial-account enum/column-width mismatch described below; no new variant schema differences |

Run automated checks again from the repository root:

```powershell
Set-Location Backend
$env:NUTSFLOW_TEST_POSTGRES='1'
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location ..\Frontend
npm test
npm run lint
npm run build
```

The PostgreSQL tests use disposable isolated schemas in the configured server; the test account needs schema creation permission. Without `NUTSFLOW_TEST_POSTGRES=1`, PostgreSQL-only tests skip and are not verified by a SQLite-only run.

## Startup and manual acceptance

Using the existing configured virtual environment and PostgreSQL database, start the API in one terminal:

```powershell
Set-Location Backend
..\.venv\Scripts\python.exe -m flask --app app:create_app run --host 127.0.0.1 --port 5000
```

Start the frontend in a second terminal:

```powershell
Set-Location Frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Keep existing Backend/Frontend `.env` configuration. Restart an already running API after updating the code and migration. Open the Vite URL and log in with an existing administrator; no new default account was created.

1. In Product Catalog, create a category, Almonds (`ALM`), American (`AME`) and grades Standard (`STD`), Premium (`PRM`), Economy (`ECO`). Create two variants in Items. Confirm stable different SKUs and zero opening stock.
2. Attempt the same parent/variety/grade/optional attributes again. Confirm the duplicate warning and select the existing variant. Try a different processing attribute; it should receive a suffix rather than duplicate the SKU.
3. Create a purchase draft with supplier, first line and notes. From a second line, add a new variant (and optionally a new grade), save it, and confirm it is selected without losing the draft. Cancel the purchase and confirm the newly created variant still has zero stock.
4. Finalize 50 kg at 1,800/kg and another 30 kg at 2,000/kg for one variant. Confirm 80 kg and WAC 1,875/kg; its sibling should be unchanged.
5. In POS, confirm products are hidden before searching. Search Almonds, a grade and an exact SKU. Sell PKR 300 of the standard variant at 2,500/kg: target 120 g. Add a sibling as a separate line and try kg/g/mg weight entry. Confirm no item-selection popup and checkout stays visible.
6. Check the receipt's name, SKU, selected units, compact decimal formatting and print preview. Rename the parent/grade, change selling price and perform a reasoned SKU correction. Reopen the older purchase/sale: original identity/rate should remain, and the old SKU should still find the item.
7. Filter/group inventory and Product Analysis by parent, category and grade. Check purchases, net sales, COGS, stock value and gross profit against the invoices. Confirm compatible quantities group once. Check dashboard low-stock alerts and each variant's movements.
8. Deactivate a grade/variant; verify it disappears from new purchase/POS selection and backend rejects new transactions for it. Confirm referenced catalog deletion is rejected. Log in as staff and confirm catalog/item/SKU modification is forbidden.
9. On disposable test data, edit/delete sales and eligible purchases, check balances/journals and stock reversal. Purchases with unsafe downstream stock activity keep the existing atomic rejection rule.

## Files created and extended for this feature

Paths below are relative to the repository root. Earlier UOM/POS changes remain in the working tree; this list describes the variant feature's files rather than attributing all existing uncommitted changes to it.

| Created | Purpose |
|---|---|
| `Backend/app/models/catalog.py` | Catalog entities, SKU aliases and correction audit |
| `Backend/app/models/product_snapshot.py` | Historical invoice identity mixin |
| `Backend/app/services/catalog_service.py` | Catalog CRUD, variant identity, snapshots, preview/correction |
| `Backend/app/services/product_report_service.py` | Variant/parent/category financial and stock aggregation |
| `Backend/app/api/catalog_routes.py` | Catalog API and role enforcement |
| `Backend/migrations/versions/3c8a1d2e4f50_product_variants.py` | Additive migration and legacy mapping |
| `Backend/scripts/migrate_variants.py` | Verified backup, upgrade and preservation checks |
| `Backend/tests/test_variants.py` | Variant business, permissions, history and reporting tests |
| `Backend/tests/test_postgres_variants.py` | PostgreSQL migration and concurrency verification |
| `Frontend/src/features/catalog/catalogSlice.js` | Catalog Redux state and CRUD requests |
| `Frontend/src/components/CatalogRecordEditor.jsx` | Reusable catalog creation/editing |
| `Frontend/src/components/VariantForm.jsx` | Shared item/quick-purchase variant form |
| `Frontend/src/components/VariantFilters.jsx` | Shared hierarchical filters |
| `Frontend/src/components/VariantPicker.jsx` | Purchase search and quick creation entry |
| `Frontend/src/pages/items/CatalogPage.jsx` | Catalog administration |
| `Frontend/src/pages/reports/ProductReportPage.jsx` | Product Analysis |
| `Frontend/src/utils/catalog.js`, `catalog.test.js` | Variant searching/filtering and tests |
| `VARIANTS_IMPLEMENTATION.md` | Implementation, operations and acceptance guide |

| Extended | Changes |
|---|---|
| `Backend/app/models/__init__.py`, `item.py`, `sale_item.py`, `purchase_item.py` | Relationships, sellability and identity snapshots |
| `Backend/app/api/__init__.py`, `item_routes.py`, `report_routes.py` | Registration, variant/item permissions, search and reporting |
| `Backend/app/services/sku_service.py` | Semantic stable SKU generation and alias reservation |
| `Backend/app/services/sale_service.py`, `purchase_service.py` | Variant activity validation and immutable identity on creation/edit |
| `Backend/app/services/report_service.py` | Grouping filters and dashboard counts/low-stock metadata |
| `Backend/scripts/backup_database.py`, `migrate_uom.py` | Named verified backup archives; revision-specific idempotent UOM helper |
| `Frontend/src/app/store.js`, `router.jsx`, `components/layout/Sidebar.jsx` | Catalog state, routes and navigation |
| `Frontend/src/features/items/itemsSlice.js`, `features/reports/reportsSlice.js` | Reusable saved-item payloads and report filters |
| `Frontend/src/pages/items/ItemPage.jsx` | Shared variant form, filtering, grouping and movements |
| `Frontend/src/pages/purchases/PurchasePage.jsx` | Search, quick creation, line selection and historical SKU display |
| `Frontend/src/pages/sales/PosPage.jsx`, `pages/bills/BillDetailView.jsx` | Exact variant/alias search and receipt identity |
| `Frontend/src/pages/reports/{StockReportPage,SalesReportPage,BestSellingPage}.jsx` | Catalog filters and grouping |
| `Frontend/src/pages/dashboard/DashboardPage.jsx` | Parent/variant counts and analysis link |
| `Frontend/src/utils/uom.js`, `Frontend/package.json` | Exact reference-rate estimates and added test execution |

## Limits and existing issues

- Historical transactions made before this change did not store product names/SKUs separately. Migration snapshots the currently available legacy names/SKUs; earlier renames cannot be reconstructed. Future invoices have proper immutable snapshots.
- No existing product-image upload or batch allocation subsystem was found. No unrelated upload, expiry, FIFO or FEFO implementation was introduced. Purchase lines retain exact item, supplier through invoice, date, quantity and rate, leaving a clear item/line association for future batch tracking. Valuation remains WAC.
- Product Analysis aggregates completed invoices in the service. Very large deployments should move these aggregations into bounded SQL queries/paginated reporting. Commerce writes use the existing global advisory lock for consistency; higher write throughput would require narrower locking with equivalent account/invoice guarantees.
- The pre-existing `financial_accounts.account_type` database column is `VARCHAR(4)` for CASH/BANK while the model also defines ASSET. `flask db check` still reports that single mismatch. This feature does not alter account types or existing financial records; adding ASSET financial accounts needs a separate schema fix.
- Existing SQLAlchemy legacy-query warnings, the frontend's 13 hook warnings, large bundle/stale Browserslist warnings and a short configured JWT-secret warning remain. Authentication was regression-tested; deployment secret changes were outside this feature and were not made automatically.
