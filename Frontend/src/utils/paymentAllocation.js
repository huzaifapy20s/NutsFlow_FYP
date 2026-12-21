const cents = value => Math.round(Number(value || 0) * 100);

// Prefer the invoice opened by the user, then the displayed invoice order.
export function allocatePayment(invoices, amount, invoiceId) {
  let remaining = Math.max(0, cents(amount));
  const ordered = [...invoices].sort((a, b) => Number(b.id === invoiceId) - Number(a.id === invoiceId));
  const rows = {};
  for (const invoice of ordered) {
    const allocated = Math.min(remaining, Math.max(0, cents(invoice.balance_due)));
    if (allocated > 0) rows[invoice.id] = (allocated / 100).toFixed(2);
    remaining -= allocated;
  }
  return rows;
}
