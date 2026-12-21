NutsFlow invoice payment allocation
==================================

Run the migration before starting the updated backend. From Backend, with the project's Python environment active:

    python -m flask --app app:create_app db upgrade

The new revision is `9c407d8ea516`, following `8b3f6c7d9405`. It adds payment allocations, idempotent command history and nullable journal/reversal audit fields to the existing customer/supplier payment tables. It does not backfill allocations or alter historical invoice, party or cash balances. A downgrade refuses to discard populated payment command history.

Use Make Payment / Receive Payment from invoice actions or the corresponding party ledger. Both open the same dialog and use PaymentService. Existing payment-at-checkout behavior stays in the purchase/sale services. Subsequent payments never call inventory, costing, revenue or expense services.

API contract
------------

All mutations require both an admin JWT and an active admin user. `kind` is `supplier` or `customer`.

* `GET /api/payments/{kind}/{party_id}/context`: completed invoices and payment/allocation/reversal history.
* `POST /api/payments/{kind}`: new cash posting, optional invoice allocations, and an explicitly confirmed advance remainder.
* `POST /api/payments/{kind}/{payment_id}/allocate`: allocate the unused advance; no new cash/party posting.
* `POST /api/payments/{kind}/adopt-journal`: explicitly verify and link an existing journal; no new cash/party posting.
* `POST /api/payments/{kind}/{payment_id}/cancel`: reverse the source journal, restore invoice allocations and reverse the party/cash movement. Requires `reason`.

Every mutation needs a stable `request_key` (maximum 80 characters). Retry an uncertain request with the same key and identical payload. Reusing a key with different data is rejected. Separate keys represent separate intended payments. The UI retains the key for unchanged retries. PostgreSQL's existing commerce advisory lock and row locks serialize payments with purchases, sales, returns and journal adjustments. Unique constraints also protect command keys and journal adoption.

Example supplier payment:

```json
{
  "request_key": "unique-client-request-id",
  "supplier_id": 12,
  "account_id": 2,
  "payment_date": "2026-12-21",
  "amount": "750.00",
  "reference_number": "BANK-123",
  "allocations": [
    {"invoice_id": 30, "amount": "500.00"},
    {"invoice_id": 31, "amount": "200.00"}
  ],
  "allow_advance": true
}
```

This reduces the supplier and Cash/Bank balance by 750, settles 700 of invoice dues, and retains 50 as an advance. Customer receipts reverse the cash direction. Party balances may be negative for advances; invoice dues remain nonnegative. Applying the remaining 50 later changes invoice balances only. The party balance equals net invoice dues less advances, plus independently verified opening balances/adjustments. Advances use the existing AR/AP control accounts as debit/credit balances.

`payment_method` is optional and inferred from the explicitly selected Cash/Bank account. If supplied, it must agree with that account. Other asset accounts and control/inventory/profit chart accounts cannot serve as payment accounts. Dates are required and cannot be future dated. Existing single `purchase_id` / `sale_id` payloads remain supported, with the new required request key and payment date.

Historical payments
-------------------

An admin must reconcile the original bank/cash statement, party identity and financial balance, then provide `journal_id`, the explicit `account_id`, party ID, `verification_note`, `verified_cash_posting: true`, optional `allocations`, and `request_key` in the Link Verified Journal workflow.

The service accepts only an exact balanced two-line payment. A manual journal must contain the existing `manual_gje:{kind}:{party_id}` and `manual_gje_offset:{kind}:{party_id}` tags, correct AR/AP and Cash/Bank accounts, and the correct payment direction. An existing unallocated CustomerPayment/SupplierPayment can be verified using its sole original linked payment journal; the existing payment row is reused. Already linked invoice payments, reversals, mismatched amounts/accounts/dates, multiple journals or missing identity evidence require separate reconciliation and are not changed.

Verification is an admin attestation, not an inference from the current balance. In particular, the old generic supplier workflow could clamp an insufficient cash balance to zero: such a record must have its cash discrepancy resolved before verification. No historical records are automatically marked paid.

Adopted manual journals appear once in party ledgers, through their payment history. Original journal lines remain unchanged. Cancellation appends the opposite accounting entry and keeps allocation/audit history. Financial invoice correction/cancellation is blocked while an active allocation exists; harmless purchase/bill note edits are retained. Returns keep their existing settlement logic and can coexist with payment reversal.

Generic journal posting rejects ordinary customer credits and supplier debits and directs users to allocation. Posting directly against AR/AP, including as a generic offset, is also blocked. Other nonpayment adjustments retain their existing workflow.

Focused verification
--------------------

From Backend:

    python -W ignore -m unittest discover -s tests -p "test_payment*.py"

PostgreSQL checks use the existing test harness and create/drop only uniquely named disposable schemas:

    $env:NUTSFLOW_TEST_POSTGRES = '1'
    python -W ignore -m unittest discover -s tests -p test_postgres_payments.py

The tests cover full/partial/multiple allocations, advances, verified existing postings, reversals, rollback, authorization, duplicate requests, concurrent payments/reversals, party and financial journal reconciliation, and migration preservation of legacy balances.
