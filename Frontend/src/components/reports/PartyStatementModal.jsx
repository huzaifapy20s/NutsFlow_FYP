import { useEffect, useState } from "react";
import { Download, FileText, Printer } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import ResponsiveTable from "../common/ResponsiveTable";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { exportCsv } from "../../utils/reportExport";

export default function PartyStatementModal({ kind, partyId, initialDates, onClose }) {
  const [dateFrom, setDateFrom] = useState(initialDates?.date_from || "");
  const [dateTo, setDateTo] = useState(initialDates?.date_to || "");
  const [view, setView] = useState(null);
  const requestKey = JSON.stringify([kind, partyId, dateFrom, dateTo]);
  const current = view?.key === requestKey ? view : null;
  const data = current?.data || null;
  const loading = !current;
  const error = current?.error || "";

  useEffect(() => {
    let live = true;
    const params = {};
    if (dateFrom) params.date_from = dateFrom;
    if (dateTo) params.date_to = dateTo;
    axiosClient
      .get(`/api/reports/parties/${kind}/${partyId}/statement`, { params })
      .then((res) => {
        if (live) setView({ key: requestKey, data: res.data?.data || null, error: "" });
      })
      .catch((err) => {
        if (live) setView({ key: requestKey, data: null, error: err.response?.data?.message || "Unable to load statement." });
      });
    return () => {
      live = false;
    };
  }, [kind, partyId, dateFrom, dateTo, requestKey]);

  const title =
    kind === "customer"
      ? `Customer Statement${data?.party ? ` — ${data.party.name}` : ""}`
      : `Supplier Statement${data?.party ? ` — ${data.party.name}` : ""}`;

  const handleExport = () => {
    if (!data) return;
    exportCsv(
      `${kind}-statement-${partyId}.csv`,
      ["Date", "Reference", "Description", "Debit", "Credit", "Balance"],
      (data.entries || []).map((row) => [
        row.date,
        row.reference,
        row.description,
        row.debit,
        row.credit,
        row.balance,
      ]),
    );
  };

  return (
    <ModalFrame label={title} onClose={onClose}>
      <div className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              <FileText size={16} />
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">{title}</h3>
              {data?.party?.phone && <p className="text-xs text-slate-500">{data.party.phone}</p>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" className="secondary-btn" disabled={!data} onClick={handleExport}>
              <Download size={13} /> CSV
            </button>
            <button type="button" className="secondary-btn" disabled={!data} onClick={() => window.print()}>
              <Printer size={13} /> Print
            </button>
            <button type="button" className="secondary-btn" onClick={onClose}>
              Close
            </button>
          </div>
        </header>

        <div className="space-y-3 px-5 py-4">
          <div className="filter-bar" style={{ alignItems: "flex-end" }}>
            <label>
              From
              <input
                type="date"
                style={{ height: 34 }}
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </label>
            <label>
              To
              <input
                type="date"
                style={{ height: 34 }}
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </label>
            {(dateFrom || dateTo) && (
              <button
                type="button"
                className="clear-filters"
                style={{ height: 34 }}
                onClick={() => {
                  setDateFrom("");
                  setDateTo("");
                }}
              >
                Clear dates
              </button>
            )}
          </div>

          {error && <p role="alert" className="list-feedback list-error">{error}</p>}
          {loading ? (
            <p className="text-sm text-slate-500">Loading statement...</p>
          ) : !data ? null : (
            <>
              <div className="grid gap-2.5 sm:grid-cols-4 text-xs">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
                  <p className="text-slate-500">Period Opening</p>
                  <p className="mt-1 font-bold tabular-nums">{formatCurrency(data.period_opening_balance)}</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
                  <p className="text-slate-500">Total Debit / Credit</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {formatCurrency(data.period_debit)} / {formatCurrency(data.period_credit)}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
                  <p className="text-slate-500">Unallocated Advances</p>
                  <p className="mt-1 font-semibold tabular-nums text-emerald-700">
                    {formatCurrency(data.party.unallocated_advances)}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
                  <p className="text-slate-500">Closing Balance</p>
                  <p className="mt-1 font-bold tabular-nums text-slate-950">
                    {formatCurrency(data.closing_balance)}
                  </p>
                </div>
              </div>

              <ResponsiveTable>
                <table>
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Reference</th>
                      <th>Description</th>
                      <th className="text-right">Debit</th>
                      <th className="text-right">Credit</th>
                      <th className="text-right">Balance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(data.entries || []).length === 0 ? (
                      <tr>
                        <td colSpan={6} className="text-center text-slate-500 py-6">
                          No transactions in this period.
                        </td>
                      </tr>
                    ) : (
                      data.entries.map((row, idx) => (
                        <tr key={`${row.reference}-${idx}`}>
                          <td className="whitespace-nowrap">
                            {row.date === "Opening" ? "Opening" : formatDate(row.date)}
                          </td>
                          <td className="font-medium">{row.reference}</td>
                          <td>{row.description}</td>
                          <td className="cell-numeric">
                            {Number(row.debit) > 0 ? formatCurrency(row.debit) : "—"}
                          </td>
                          <td className="cell-numeric">
                            {Number(row.credit) > 0 ? formatCurrency(row.credit) : "—"}
                          </td>
                          <td className="cell-numeric font-semibold">{formatCurrency(row.balance)}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </ResponsiveTable>

              {(data.open_invoices || []).length > 0 && (
                <div>
                  <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Open Invoices ({data.open_invoices.length})
                  </h4>
                  <ResponsiveTable>
                    <table>
                      <thead>
                        <tr>
                          <th>Invoice</th>
                          <th>Date</th>
                          <th>Due Date</th>
                          <th className="text-right">Total</th>
                          <th className="text-right">Paid</th>
                          <th className="text-right">Outstanding</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.open_invoices.map((inv) => (
                          <tr key={inv.id}>
                            <td className="font-semibold">{inv.invoice_number}</td>
                            <td className="whitespace-nowrap">{formatDate(inv.date)}</td>
                            <td className="whitespace-nowrap">
                              {inv.due_date ? (
                                <div className="flex flex-wrap items-center gap-1">
                                  <span>{formatDate(inv.due_date)}</span>
                                  {inv.is_overdue && (
                                    <span className="rounded-full bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                                      Overdue {inv.overdue_days}d
                                    </span>
                                  )}
                                </div>
                              ) : (
                                <span className="text-xs text-slate-400">—</span>
                              )}
                            </td>
                            <td className="cell-numeric">{formatCurrency(inv.total_amount)}</td>
                            <td className="cell-numeric">{formatCurrency(inv.paid_amount)}</td>
                            <td className="cell-numeric font-semibold">{formatCurrency(inv.balance_due)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </ResponsiveTable>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </ModalFrame>
  );
}
