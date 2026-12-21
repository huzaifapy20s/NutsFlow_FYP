# Cash and Bank reconciliation — 21 December 2026

## Subsequent approved corrections

After this report, the user approved the Bank opening and then the Cash demo corrections. Bank opening journal #58 posted Dr 1010 / Cr 3300, 100,000, dated 12 December; Bank cache was not incremented again and reconciles at 14,800.

Following the user's approval of the Cash correction questions, journals #41, #43 and #44 were reversed through linked journals #59, #60 and #61. Original journal lines were preserved. To avoid introducing another unverified 100,000, the existing Cash funding entry #29 was linked as the recorded opening and its operation metadata classified as `opening_balance`; its original 20 December date, Cash/3100 amounts and description were preserved. No additional Cash opening or equity adjustment was fabricated.

The Cash cache was rebuilt from posted GL to 69,280; Bank remained 14,800. Both Cash/Bank reconciliation differences are zero and the Cash account ledger reports a 100,000 posted opening. BASIT's payable cache and supplier ledger were restored to 727,500, matching its existing unpaid invoices. Stock quantities/costs, sales/purchase totals/paid amounts, and all payment allocation rows were checked unchanged.

This correction was atomic and idempotently audited in AccountingCommand `approved-demo-cash-reconciliation-20261221`, including before/after caches, linked reversal IDs, and opening metadata changes. A verified backup was created before execution: `Backend/backups/before_approved_demo_cash_repair_20261221T180512179522Z.dump`.

The separate Wahid purchase #8 / AP control discrepancy of 35,000 remains unresolved; its missing settlement account/date was not inferred or changed. The remaining report below records the original investigation and conditional proposals before these approvals.

Status: code fixes implemented; historical corrections proposed only. No historical journal, cache, invoice, allocation or opening link was changed by this investigation. The read-only verification observed 47 journal entries before and after. PostgreSQL regression tests used disposable schemas.

## Verified amounts

| Account | Recorded opening, unposted | Cached balance | Posted debits | Posted credits | Authoritative GL closing | Cache minus GL |
|---|---:|---:|---:|---:|---:|---:|
| Bank 1010, financial account 5 | 100,000.00 | 14,800.00 | 9,300.00 | 94,500.00 | -85,200.00 | 100,000.00 |
| Cash 1000, financial account 4 | 100,000.00 | 11,500.00 | 277,180.00 | 1,369,288.00 | -1,092,108.00 | 1,103,608.00 |

Both `opening_journal_id` values are NULL; neither has a posted opening operation. Recording an opening field never made it a posted journal. Before this fix the reconciliation service added that unposted field to GL as an “expected” balance, masking Bank's difference. It now reports GL, cache, difference, and a separately labelled hypothetical balance if an opening were approved. No synthetic opening row is inserted into reports.

Cash's difference decomposes exactly as follows:

* Missing recorded opening: 100,000.00.
* Journal #41: supplier payment 944,444.00. Reconstructing the cash trajectory with the recorded opening gives 157,780.00 before payment and -786,664.00 afterwards. The old `max(0, balance - payment)` cache behavior instead left zero, losing a 786,664.00 reduction.
* Journal #43: supplier payment 216,944.00. Cash was already clamped to zero; the entire 216,944.00 reduction was lost from the cache.
* Total: 100,000 + 786,664 + 216,944 = 1,103,608.00.

The complete chronological clamping simulation finishes at exactly the stored 11,500.00. With the recorded opening but without clamping, the closing would be -992,108.00. Without any unposted addition, the authoritative GL remains -1,092,108.00. Whether the large payments happened in reality cannot be established from these balanced journals alone.

## Other journals traced

| Journal | Posting | Finding |
|---|---|---|
| #9, 12 Dec | Dr Cash 50,000 / Cr Retained Earnings 3100 50,000 | Described as “cash added”; funding evidence and equity classification need confirmation. |
| #29, 20 Dec | Dr Cash 100,000 / Cr Retained Earnings 3100 100,000 | “cash added manually”; may be a separate top-up or the recorded Cash opening. Do not post another Cash opening until that distinction is verified. |
| #41, 21 Dec | Dr AP 2000 944,444 / Cr Cash 1000 944,444 | Tagged `manual_gje:supplier:6`; BASIT Steel wala. No SupplierPayment/allocation record. |
| #43, 21 Dec | Dr AP 2000 216,944 / Cr Cash 1000 216,944 | Same supplier; no SupplierPayment/allocation record. |
| #44, 21 Dec | Dr Retained Earnings 3100 433,888 / Cr AP 2000 433,888 | Supplier credit adjustment. Exactly offsets the excess payment over BASIT's 727,500 invoice dues. Its business justification needs verification. |
| #31/#33, #34/#35, #36/#37 | Expense postings and matching opposite cash postings | All three expense/reversal pairs net to zero in Cash; retained in the ledger, not omitted or deleted. |
| #48/#49 | Original Bank supplier payment 5,000 and linked reversal 5,000 | Net zero, original history preserved. |
| #50/#51/#52 | Bank supplier payments 3,000 + 1,000 + 1,000 | Active allocations to purchase #23 total 5,000. These are separate installment records, not automatically treated as duplicates. |

Supplier-payment source journal IDs are unique. Purchase #23 allocations reconcile to its 5,000 paid amount; cancelled payment #8 is excluded. Existing idempotency, source-journal uniqueness, allocation limits, and dedicated payment reversals remain in use. Ordinary supplier/customer payments remain blocked in generic journals.

There is also an independent 35,000 AP control discrepancy: Wahid's legacy purchase #8 has total 35,000, paid 35,000, due zero, but its only journal #8 is Dr Inventory 35,000 / Cr AP 35,000. No payment journal or purchase audit explains its paid flag. The other supplier's tagged AP postings net to zero. Thus AP GL is 35,000 while summed supplier caches are zero. Do not mark or pay this invoice again without resolving the evidence.

## Code fixes and before/after behavior

* Accounts lists, account detail/lookup, account totals and Dashboard cash/bank totals now read posted GL balances. Stored caches remain separately exposed and unchanged.
* Trial Balance and Balance Sheet already used posted GL; they continue to do so. All Cash/Bank displays now agree with their individual account balances and combined -1,177,308.00 total. Agreement does **not** mean the historical transactions are verified. Trial Balance debits and credits both remain 3,013,078.16; balanced books can still contain incorrect transactions.
* Before the fix, Accounts displayed Cash 11,500 and Bank 14,800 while GL/TB/BS used -1,092,108 and -85,200. Afterwards, all monetary Cash/Bank displays use those posted GL figures, and the old positive amounts are identified as cached discrepancies. No financial data was forced to match.
* Account GL running balances follow entry date, journal ID, line ID across all rows. Creation timestamps and manual-vs-module presentation categories no longer reorder accounting chronology.
* Date-ranged, multi-account report running balances now include each account's prior-period postings, not only the selected account's opening.
* Calculation precedes search, presentation sorting and pagination. The existing maximum of 10 records per page is preserved.
* The account GL shows Posted Opening and Closing Balance. Recorded-but-unposted openings and cache differences appear in a reconciliation notice using existing UI styles.
* Future account creation already posts Dr Cash/Bank / Cr Opening Balance Equity 3300 and links the journal atomically. Added duplicate protection rejects an existing opening journal whose entity link was lost; it does not post a second opening or silently relink legacy data.
* Existing cash/bank delta code rejects overdrafts rather than clamping balances. Historical cash caches are not recalculated or overwritten in this change; operating against their unresolved discrepancy remains a reconciliation blocker.

## Exact historical proposal — NOT EXECUTED

Each step below requires explicit approval and evidence. No balancing “plug” entry is proposed.

1. **Bank opening, if the Rs 100,000 balance is verified:** post Dr Bank 1010 100,000 / Cr Opening Balance Equity 3300 100,000 dated 12 Dec 2026, before the first Bank transaction on 19 Dec (or another verified true opening date). Link it to financial account 5. The cached 14,800 is not incremented again. Result: GL 14,800, cache 14,800, difference zero. Reject repeats. Confirm the source, amount, date and equity treatment before execution.
2. **Cash opening needs clarification first.** If Rs 100,000 was a distinct actual opening, in addition to the deposits in #9 and #29, post Dr Cash 1000 100,000 / Cr 3300 100,000 on the verified opening date (proposed 12 Dec). Result before any other correction: GL -992,108, unchanged cache 11,500, difference 1,003,608. If #29 represents that same opening, do **not** add another 100,000. Prepare an approved classification/link correction of that existing posting instead, preserving its original lines and audit history. GL would remain -1,092,108 in that alternative.
3. **If #41 and #43 were erroneous transactions that never occurred:** append two linked reversals: Dr Cash 944,444 / Cr AP 944,444, and Dr Cash 216,944 / Cr AP 216,944, on an approved open correction date. If #44 was merely an erroneous offset to them, reverse it separately: Dr AP 433,888 / Cr Retained Earnings 433,888. Do not reverse #44 if it has a genuine independent basis. Full reversal of these three restores BASIT's payable to 727,500, matching its two unpaid invoices (365,000 + 362,500). Cash GL becomes 169,280 **if** the additional Cash opening in step 2 is verified; otherwise it becomes 69,280. Those are conditional ledger outcomes, not statements of physical cash on hand.
4. **If #41/#43 were genuine payments:** retain them, reconcile the funding shortfall and verify #44's reason. Only after bank/cash evidence is reconciled, adopt the exact tagged journals through the verified-existing-payment workflow. Allocate verified amounts explicitly to the correct invoices and retain any genuine remainder as an advance, without posting cash twice. Payment/allocation creation alone cannot resolve missing cash funding or justify #44.
5. **Purchase #8, 35,000:** confirm whether settlement actually occurred, from which account, on what date and with what reference. If genuine, prepare the missing Dr AP / Cr verified Cash/Bank settlement linked to the legacy invoice **without increasing its already saved paid amount a second time**. If its paid flag is wrong, prepare a separately approved invoice/subledger correction. No payment, allocation or paid-flag change has been made. The account choice determines the final Cash/Bank totals; no final combined repaired balance can yet be asserted.
6. **Cache rebuild only after approved postings and opening links are resolved:** replace each derived cache with its verified posted GL balance under a transaction lock and record before/after values in an audit record. Do not create an adjustment journal to preserve today's cached number, and do not apply reversal deltas to an already clamped cache and call that reconciled.

Approval therefore needs: opening-balance evidence/date; whether #29 is the same opening or separate funding; whether #41/#43 were real; #44's justification; and purchase #8's settlement evidence. No historical correction is approved merely by requesting this investigation.

## Modified files

* `Backend/app/services/accounting_service.py`: GL-only financial balance diagnostics, Cash/Bank totals, duplicate-opening guard.
* `Backend/app/api/account_routes.py`: GL-backed account responses, chronological account ledger, opening/cache diagnostics.
* `Backend/app/services/listing_service.py`: GL-backed account list and summary.
* `Backend/app/services/report_service.py`: Dashboard Cash/Bank totals from GL.
* `Backend/app/services/financial_report_service.py`: each account's prior-period running balance.
* `Frontend/src/pages/accounts/GeneralLedgerPage.jsx`: posted opening metric and historical reconciliation notice.
* `Frontend/src/components/AccountWorkspace.jsx`: “Ledger Balance” column label.
* `Backend/tests/test_cash_bank_reconciliation.py`: consistency, chronology/pagination, date ranges and duplicate opening regressions, including disposable PostgreSQL checks.

No global CSS or schema migration changes are required.

## Actual validation

* 55 focused SQLite accounting, reporting, pagination and payment tests passed.
* Four focused PostgreSQL regressions passed in a disposable schema.
* Frontend lint and production build passed.
* Eight actual-database read-only API checks passed: paginated/lookup financial accounts, Accounts summary, Dashboard summary, both account ledgers, Trial Balance and Balance Sheet.
* Actual ledger pages contain no more than 10 rows. Live account caches, opening links and journal count were unchanged before/after verification.
