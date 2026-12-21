import useServerList from "../hooks/useServerList";
import ListFeedback from "./common/ListFeedback";
import Pagination from "./common/Pagination";
import { formatCurrency, formatDate } from "../utils/formatters";

const recorded = stamp => stamp ? new Date(stamp).toLocaleString("en-PK", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true }) : "Time unavailable";

export default function InvoiceHistory({ kind, invoiceId }) {
  const payments = useServerList(`/api/payments/${kind}/invoices/${invoiceId}/history`);
  const audit = useServerList(`/api/${kind === "supplier" ? "purchases" : "sales"}/${invoiceId}/history`);
  const data = payments.data;
  return <div className="space-y-5">
    <ListFeedback list={payments} />
    {data && <>
      <div className="grid grid-cols-3 gap-2">{[["Invoice total", data.total_amount], ["Paid", data.paid_amount], ["Remaining", data.balance_due]].map(([label, value]) => <div key={label} className="rounded-lg border border-slate-200 bg-slate-50 p-3"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 font-semibold tabular-nums">{formatCurrency(value)}</p></div>)}</div>
      <section><div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h4 className="font-semibold">Payment history</h4><span className="status-badge">{data.paid_in_installments ? "Paid in installments" : data.paid_later ? "Paid later" : `${data.payment_count} active payment${data.payment_count === 1 ? "" : "s"}`}</span></div>
        {!data.payments.length && <p className="rounded-lg border border-dashed p-4 text-sm text-slate-500">No payments recorded against this invoice.</p>}
        <ol className="space-y-3">{data.payments.map(payment => <li key={payment.id} className={`rounded-xl border p-4 ${payment.status === "reversed" ? "border-slate-200 bg-slate-50" : "border-emerald-200 bg-white"}`}>
          <div className="flex flex-wrap items-start justify-between gap-2"><div><p className="text-sm font-semibold">{payment.reference}</p><p className="mt-1 text-xs text-slate-500">Payment date: {formatDate(payment.payment_date)}</p></div><div className="text-right"><p className={`text-lg font-bold tabular-nums ${payment.status === "reversed" ? "text-slate-400 line-through" : "text-emerald-700"}`}>{formatCurrency(payment.amount)}</p><span className="text-xs text-slate-500">{payment.status === "reversed" ? "Reversed · excluded from paid total" : "Applied to this invoice"}</span></div></div>
          <div className="mt-3 grid gap-2 border-t border-slate-100 pt-3 text-xs sm:grid-cols-2"><p><span className="text-slate-500">Recorded: </span>{recorded(payment.recorded_at)}</p><p><span className="text-slate-500">Cash / Bank: </span>{payment.account_name}</p><p><span className="text-slate-500">Recorded by: </span>{payment.user}</p>{payment.reversed_at && <p><span className="text-slate-500">Reversed: </span>{recorded(payment.reversed_at)}</p>}</div>
          {payment.notes && <p className="mt-2 break-words text-xs text-slate-600">{payment.notes}</p>}
        </li>)}</ol>
      </section>
    </>}
    <section className="border-t border-slate-200 pt-4"><h4 className="mb-3 font-semibold">Invoice activity</h4><ListFeedback list={audit}/>
      <div className="space-y-2">{audit.rows.map(row => <div key={row.id} className="rounded-lg border border-slate-200 p-3 text-xs"><div className="flex flex-wrap justify-between gap-2"><span className="font-semibold capitalize">{row.action}</span><span className="text-slate-500">{recorded(row.created_at)}</span></div><p className="mt-1 text-slate-500">{row.performed_by}</p>{row.reason && <p className="mt-2 break-words">{row.reason}</p>}{row.old_values && row.old_values.total_amount !== row.new_values?.total_amount && <p className="mt-2">Invoice total: {formatCurrency(row.old_values.total_amount)} → {formatCurrency(row.new_values?.total_amount)}</p>}</div>)}</div>
      <Pagination pagination={audit.pagination} onPageChange={audit.setPage} loading={audit.loading}/>
    </section>
  </div>;
}
