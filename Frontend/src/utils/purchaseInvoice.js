import { formatCurrency, formatDate, formatRate, paymentStatusLabel } from "./formatters";
import { quantityParts } from "./uom";

const escape = value => String(value ?? "-").replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
const number = value => escape(formatCurrency(value).replace(/^Rs\s*/, ""));
const meta = (label, value) => `<div class="meta-row"><span>${escape(label)}</span><strong>${escape(value)}</strong></div>`;

export function purchaseInvoiceDocument(purchase) {
  const cancelled = purchase.purchase_status === "cancelled";
  const items = purchase.purchase_items || [];
  const date = purchase.purchase_date ? new Date(purchase.purchase_date).toLocaleString("en-GB", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: true }) : "-";
  const status = cancelled ? "Cancelled" : purchase.paid_in_installments ? "Paid in installments" : paymentStatusLabel(purchase.payment_status);
  return `<!doctype html><html><head><meta charset="utf-8"><title>${escape(purchase.invoice_number || `Purchase ${purchase.id}`)}</title>
  <style>
    *{box-sizing:border-box}html,body{margin:0;padding:0;background:white;color:#111827;font-family:Arial,Helvetica,sans-serif}
    .receipt{width:80mm;padding:10px 8px 14px;line-height:1.25}.center{text-align:center}
    .brand-mark{width:44px;height:44px;margin:0 auto 6px;border:1.6px solid #111827;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:15px;letter-spacing:.08em}
    .store-name{font-size:18px;font-weight:800;letter-spacing:.06em;margin:2px 0}.store-meta{font-size:11px;margin-top:2px}
    h1{margin:10px 0 8px;font-size:13px;text-transform:uppercase}.section{border-top:1px dashed #111827;padding-top:8px;margin-top:8px}
    .meta-row{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;font-size:11px;margin-bottom:4px}.meta-row>span{min-width:74px;color:#374151}.meta-row>strong{flex:1;text-align:right;overflow-wrap:anywhere;font-weight:600}
    .currency{margin-top:8px;text-align:right;font-size:9px;color:#475569}table{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:8px;font-size:10.5px}
    th,td{border:1px solid #111827;padding:4px 3px;vertical-align:top;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}th{font-size:10px;text-transform:uppercase;letter-spacing:.04em;background:#f8fafc;text-align:center}
    .item{width:32%;text-align:left}.qty{width:20%;text-align:center}.rate,.total{width:24%;text-align:right}.item-name{font-weight:600}.sub{display:block;color:#475569;font-size:9px;margin-top:2px}
    .summary{width:64%;margin:10px 0 0 auto;border:1px solid #111827;padding:6px 7px}.summary-row{display:flex;justify-content:space-between;gap:8px;font-size:11px;padding:3px 0;font-variant-numeric:tabular-nums}.strong{font-weight:700;border-top:1px dashed #111827;margin-top:3px;padding-top:5px}
    .items-count{margin-top:10px;font-size:10px;border:1px dashed #111827;padding:5px;text-align:center}.footer{text-align:center;border-top:1px dashed #111827;margin-top:12px;padding-top:10px;font-size:11px}.footer strong{display:block;margin-top:6px;letter-spacing:.06em}.software{font-size:9px;margin-top:4px}.notes{border-top:1px dashed #111827;padding-top:8px;margin-top:8px;font-size:10px;white-space:pre-wrap;overflow-wrap:anywhere}
    @page{size:80mm auto;margin:0}@media print{html,body,.receipt{width:80mm}.receipt{box-shadow:none;border-radius:0}thead{display:table-header-group}tr,.summary,.footer{break-inside:avoid}body{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
  </style></head><body><main class="receipt">
    <header class="center"><div class="brand-mark">NF</div><div class="store-name">NUTS FLOW</div><div class="store-meta">Dry Fruits ERP &amp; POS</div><div class="store-meta">M.Zahid Trader Raja Bazar Rawalpindi, Pakistan</div><div class="store-meta">03293366565</div><h1>${cancelled ? "Cancelled Purchase Receipt" : "Purchase Receipt"}</h1></header>
    <section class="section">${meta("Invoice No:", purchase.invoice_number || `#${purchase.id}`)}${meta("Date:", date)}${meta("Supplier:", purchase.supplier?.supplier_name || purchase.supplier_name || "-")}${meta("Status:", status)}${purchase.due_date ? meta("Due Date:", formatDate(purchase.due_date)) : ""}${purchase.payment_method ? meta("Method:", String(purchase.payment_method).replaceAll("_", " ")) : ""}</section>
    <div class="currency">All amounts in PKR</div><table><thead><tr><th class="item">Item</th><th class="qty">Qty</th><th class="rate">Price</th><th class="total">Total</th></tr></thead><tbody>
    ${items.map(line => {
      const quantity = quantityParts(line.base_quantity ?? line.quantity, line.base_quantity != null ? line.base_unit : line.selected_unit);
      return `<tr><td class="item"><span class="item-name">${escape(line.item_name)}</span>${line.sku ? `<span class="sub">${escape(line.sku)}</span>` : ""}</td><td class="qty">${escape(quantity.value)}<span class="sub">${escape(quantity.unit)}</span></td><td class="rate">${escape(formatRate(line.unit_cost, null, { currency: false }))}<span class="sub">/ ${escape(line.pricing_unit || line.selected_unit)}</span></td><td class="total">${number(line.line_total)}</td></tr>`;
    }).join("") || '<tr><td colspan="4" class="center">No items found</td></tr>'}</tbody></table>
    <section class="summary">${[["Subtotal", purchase.subtotal], ...(Number(purchase.discount_amount) > 0 ? [["Discount", purchase.discount_amount]] : []), ...(Number(purchase.tax_amount) > 0 ? [["Tax", purchase.tax_amount]] : []), ["Paid", purchase.paid_amount], ["Balance", purchase.balance_due], ["Total", purchase.total_amount]].map(([label, value]) => `<div class="summary-row ${["Balance", "Total"].includes(label) ? "strong" : ""}"><span>${label}:</span><span>${number(value)}</span></div>`).join("")}</section>
    <div class="items-count">Items: ${items.length}</div><footer class="footer">Purchase recorded successfully<strong>NUTS FLOW</strong><div class="software">Powered by NutsFlow</div></footer>
    ${purchase.notes ? `<div class="notes">Note: ${escape(purchase.notes)}</div>` : ""}${cancelled ? `<div class="notes"><strong>CANCELLED</strong><br>${escape(purchase.cancellation_reason || "")}</div>` : ""}
  </main></body></html>`;
}

export function printPurchaseInvoice(purchase) {
  const frame = document.createElement("iframe");
  frame.title = "Purchase receipt print";
  Object.assign(frame.style, { position: "fixed", width: "0", height: "0", border: "0" });
  frame.onload = () => {
    const printWindow = frame.contentWindow;
    printWindow.addEventListener("afterprint", () => frame.remove(), { once: true });
    printWindow.focus();
    printWindow.print();
    setTimeout(() => frame.remove(), 60000);
  };
  frame.srcdoc = purchaseInvoiceDocument(purchase);
  document.body.appendChild(frame);
}
