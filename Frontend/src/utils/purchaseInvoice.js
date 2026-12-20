import { formatCurrency, formatDate, formatRate } from "./formatters";
import { stockDisplay } from "./uom";

const escape = value => String(value ?? "-").replace(/[&<>"']/g, character=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[character]);

export function printPurchaseInvoice(purchase) {
  const frame = document.createElement("iframe");
  frame.title = "Purchase invoice print";
  Object.assign(frame.style,{position:"fixed",width:"0",height:"0",border:"0"});
  const cancelled = purchase.purchase_status === "cancelled";
  frame.onload = () => {
    const printWindow = frame.contentWindow;
    printWindow.addEventListener("afterprint",()=>frame.remove(),{once:true});
    printWindow.focus();printWindow.print();
    setTimeout(()=>frame.remove(),60000);
  };
  frame.srcdoc = `<!doctype html><html><head><title>${escape(purchase.invoice_number)}${cancelled?" - Cancelled":""}</title>
    <style>body{font:13px Arial,sans-serif;color:#0f172a;margin:30px}h1{font-size:22px}table{width:100%;border-collapse:collapse;margin:20px 0}th,td{padding:9px;border-bottom:1px solid #e2e8f0;text-align:left}th{background:#f8fafc}.number{text-align:right}.totals{margin-left:auto;max-width:320px}.cancelled{color:#b91c1c;font-weight:bold}@page{margin:15mm}</style></head><body>
    <h1>NutsFlow — Purchase Invoice</h1>${cancelled?'<p class="cancelled">CANCELLED</p>':""}
    <p><strong>${escape(purchase.invoice_number || `#${purchase.id}`)}</strong> · ${escape(formatDate(purchase.purchase_date))}</p>
    <p>Supplier: ${escape(purchase.supplier?.supplier_name)}</p>
    <p>Payment status: ${escape(purchase.payment_status)} · Transaction: ${cancelled?"Cancelled":"Completed"}</p>
    <table><thead><tr><th>Item</th><th class="number">Quantity</th><th class="number">Purchase Price</th><th class="number">Total Amount</th></tr></thead><tbody>
    ${(purchase.purchase_items || []).map(line=>`<tr><td>${escape(line.item_name)}</td><td class="number">${escape(stockDisplay(line.quantity,line.selected_unit))}</td><td class="number">${escape(formatRate(line.unit_cost,line.pricing_unit))}</td><td class="number">${escape(formatCurrency(line.line_total))}</td></tr>`).join("")}</tbody></table>
    <div class="totals">${[["Subtotal",purchase.subtotal],["Discount",purchase.discount_amount],["Tax",purchase.tax_amount],["Total",purchase.total_amount],["Paid",purchase.paid_amount],["Balance Due",purchase.balance_due]].map(([name,value])=>`<p>${name}: <strong>${escape(formatCurrency(value))}</strong></p>`).join("")}</div>
    <p>${escape(purchase.notes || "")}</p>${cancelled?`<p class="cancelled">Cancellation reason: ${escape(purchase.cancellation_reason)}</p>`:""}</body></html>`;
  document.body.appendChild(frame);
}
