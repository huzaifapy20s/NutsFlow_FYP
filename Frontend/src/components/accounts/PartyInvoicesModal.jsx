import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FileText } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import ResponsiveTable from "../common/ResponsiveTable";
import { formatCurrency, formatDate, paymentStatusLabel } from "../../utils/formatters";

export default function PartyInvoicesModal({ kind, party, isAdmin, onPayInvoice, onClose }) {
  const navigate = useNavigate();
  const [context, setContext] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    axiosClient
      .get(`/api/payments/${kind}/${party.id}/context`)
      .then((res) => {
        if (live) setContext(res.data?.data || null);
      })
      .catch((err) => {
        if (live) setError(err.response?.data?.message || "Unable to load outstanding invoices.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [kind, party.id]);

  const title =
    kind === "customer"
      ? `Outstanding Bills — ${party.full_name}`
      : `Outstanding Purchases — ${party.supplier_name}`;
  const outstanding = (context?.invoices || []).filter((inv) => Number(inv.balance_due || 0) > 0);

  return (
    <ModalFrame label={title} onClose={onClose}>
      <div className="max-h-[88vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              <FileText size={17} />
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">{title}</h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Net balance: {formatCurrency(context?.party_balance ?? party.current_balance)}
              </p>
            </div>
          </div>
          <button type="button" className="secondary-btn" onClick={onClose}>
            Close
          </button>
        </header>

        <div className="space-y-3 px-5 py-4">
          {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
          {loading ? (
            <p className="text-sm text-slate-500">Loading invoices...</p>
          ) : outstanding.length === 0 ? (
            <div className="empty-state">
              No outstanding {kind === "customer" ? "bills" : "purchases"} for this{" "}
              {kind === "customer" ? "customer" : "supplier"}.
            </div>
          ) : (
            <ResponsiveTable>
              <table>
                <thead>
                  <tr>
                    <th>Invoice</th>
                    <th>Due Date</th>
                    <th>Status</th>
                    <th className="text-right">Total</th>
                    <th className="text-right">Paid</th>
                    <th className="text-right">Outstanding</th>
                    <th className="text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {outstanding.map((inv) => (
                    <tr key={inv.id}>
                      <td className="font-semibold text-slate-900">
                        {inv.invoice_number || `#${inv.id}`}
                      </td>
                      <td className="whitespace-nowrap">
                        {inv.due_date ? (
                          <div className="flex flex-col gap-0.5">
                            <span>{formatDate(inv.due_date)}</span>
                            {inv.is_overdue && (
                              <span className="inline-flex w-fit rounded-full bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                                Overdue {inv.overdue_days}d
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-xs text-slate-400">Not set</span>
                        )}
                      </td>
                      <td>
                        <span className="status-badge">{paymentStatusLabel(inv.payment_status)}</span>
                      </td>
                      <td className="cell-numeric">{formatCurrency(inv.total_amount)}</td>
                      <td className="cell-numeric">{formatCurrency(inv.paid_amount)}</td>
                      <td className="cell-numeric font-semibold">{formatCurrency(inv.balance_due)}</td>
                      <td className="text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {kind === "customer" && (
                            <button
                              type="button"
                              className="secondary-btn"
                              onClick={() => {
                                onClose();
                                navigate(`/bills/${inv.id}`);
                              }}
                            >
                              View
                            </button>
                          )}
                          {isAdmin && (
                            <button
                              type="button"
                              className="primary-btn"
                              onClick={() => onPayInvoice?.(inv.id)}
                            >
                              {kind === "customer" ? "Receive" : "Pay"}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ResponsiveTable>
          )}
        </div>
      </div>
    </ModalFrame>
  );
}
