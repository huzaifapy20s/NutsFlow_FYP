import { useEffect, useRef, useState } from "react";
import { nanoid } from "@reduxjs/toolkit";
import { CheckCircle2, History, RotateCcw, XCircle } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import ResponsiveTable from "../common/ResponsiveTable";
import { formatCurrency, formatDate } from "../../utils/formatters";

export default function TransactionDetailModal({ entryId, isAdmin, startReverse = false, onClose, onReversed }) {
  const [view, setView] = useState(null);
  const [revision, setRevision] = useState(0);
  const requestKey = `${entryId}:${revision}`;
  const current = view?.key === requestKey ? view : null;
  const detail = current?.data || null;
  const loading = !current;
  const [showReverse, setShowReverse] = useState(startReverse);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setError] = useState("");
  const error = actionError || current?.error || "";
  const [success, setSuccess] = useState("");
  const pending = useRef(null);
  const saving = useRef(false);

  const loadDetail = () => setRevision(value => value + 1);

  useEffect(() => {
    const controller = new AbortController();
    axiosClient.get(`/api/accounts/journal-entries/${entryId}`, { signal: controller.signal })
      .then(res => {
        if (!controller.signal.aborted) setView({ key: requestKey, data: res.data?.data || null, error: "" });
      })
      .catch(err => {
        if (!controller.signal.aborted) setView({ key: requestKey, data: null, error: err.response?.data?.message || "Unable to load transaction details." });
      });
    return () => controller.abort();
  }, [entryId, requestKey]);

  const handleReverse = async (event) => {
    event.preventDefault();
    if (saving.current || !detail?.can_reverse) return;
    if (!reason.trim()) {
      setError("Enter a clear reason for reversing this transaction.");
      return;
    }

    let url = `/api/accounts/journal-entries/${detail.id}/reverse`;
    if (detail.reverse_kind === "customer_payment") {
      url = `/api/payments/customer/${detail.reverse_target_id}/cancel`;
    } else if (detail.reverse_kind === "supplier_payment") {
      url = `/api/payments/supplier/${detail.reverse_target_id}/cancel`;
    }

    const payload = { reason: reason.trim() };
    const signature = JSON.stringify([url, payload]);
    if (pending.current?.signature !== signature) {
      pending.current = { signature, key: nanoid() };
    }

    saving.current = true;
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      await axiosClient.post(url, { ...payload, request_key: pending.current.key });
      pending.current = null;
      setSuccess("Linked reversal posted. Original record preserved for audit.");
      setShowReverse(false);
      setReason("");
      loadDetail();
      onReversed?.();
    } catch (err) {
      setError(err.response?.data?.message || "Unable to reverse this transaction.");
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  return (
    <ModalFrame label="Transaction Details" onClose={() => !saving.current && onClose()}>
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              <History size={17} />
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">
                Transaction Details {detail ? `• ${detail.reference}` : ""}
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Posted ledger records are immutable; authorized cancellations post a linked reversal.
              </p>
            </div>
          </div>
          <button type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
            Close
          </button>
        </header>

        <div className="space-y-4 px-5 py-4">
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <XCircle size={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}
          {success && (
            <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
              <CheckCircle2 size={15} className="mt-0.5 shrink-0" />
              <span>{success}</span>
            </div>
          )}

          {loading ? (
            <p className="text-sm text-slate-500">Loading transaction details...</p>
          ) : !detail ? null : (
            <>
              <div className="grid gap-3 sm:grid-cols-4 text-xs">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Date</p>
                  <p className="mt-1 font-semibold text-slate-900">{formatDate(detail.date)}</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Type</p>
                  <p className="mt-1 font-semibold text-slate-900">{detail.transaction_type_label}</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Amount</p>
                  <p className="mt-1 font-bold tabular-nums text-slate-950">
                    {formatCurrency(detail.amount)}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Status</p>
                  <p className="mt-1">
                    <span className="status-badge capitalize">{detail.status}</span>
                  </p>
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
                <p>
                  <strong className="text-slate-900">Account / Party:</strong> {detail.account_or_party}
                </p>
                <p className="mt-1">
                  <strong className="text-slate-900">Description:</strong> {detail.description}
                </p>
                <p className="mt-1">
                  <strong className="text-slate-900">Recorded By:</strong> {detail.created_by} (Journal #{detail.id})
                </p>
              </div>

              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Accounting Lines
                </h4>
                <ResponsiveTable>
                  <table>
                    <thead>
                      <tr>
                        <th>Code</th>
                        <th>Account</th>
                        <th>Line Note</th>
                        <th className="text-right">Debit</th>
                        <th className="text-right">Credit</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(detail.lines || []).map((line) => (
                        <tr key={line.id}>
                          <td className="font-mono text-xs">{line.account_code}</td>
                          <td className="font-medium text-slate-900">{line.account_name}</td>
                          <td className="text-xs text-slate-600">{line.line_description || "—"}</td>
                          <td className="cell-numeric">
                            {Number(line.debit_amount) > 0 ? formatCurrency(line.debit_amount) : "—"}
                          </td>
                          <td className="cell-numeric">
                            {Number(line.credit_amount) > 0 ? formatCurrency(line.credit_amount) : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </ResponsiveTable>
              </div>

              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Audit History
                </h4>
                <div className="space-y-1.5">
                  {(detail.audit || []).map((item, idx) => (
                    <div
                      key={idx}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-semibold text-slate-900">{item.event}</span>
                        {item.detail ? <span className="text-slate-600"> — {item.detail}</span> : null}
                      </div>
                      <span className="text-slate-500">
                        {item.by ? `${item.by} • ` : ""}
                        {item.at ? formatDate(item.at) : ""}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {isAdmin && detail.can_reverse && (
                <div className="border-t border-slate-200 pt-3">
                  {!showReverse ? (
                    <button
                      type="button"
                      className="secondary-btn"
                      onClick={() => setShowReverse(true)}
                    >
                      <RotateCcw size={14} /> Reverse Transaction
                    </button>
                  ) : (
                    <form onSubmit={handleReverse} className="space-y-2.5 rounded-xl border border-rose-200 bg-rose-50/60 p-3">
                      <p className="text-xs font-semibold text-rose-800">
                        Reversing this transaction creates a linked counter-entry and restores affected balances. The original record is preserved.
                      </p>
                      <label className="label">
                        Reversal Reason
                        <input
                          required
                          type="text"
                          placeholder="Explain why this entry is being reversed"
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                        />
                      </label>
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          className="secondary-btn"
                          disabled={busy}
                          onClick={() => {
                            setShowReverse(false);
                            setReason("");
                          }}
                        >
                          Cancel
                        </button>
                        <button type="submit" className="danger-btn" disabled={busy}>
                          {busy ? "Reversing..." : "Confirm Reversal"}
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              )}

              {detail.status === "posted" && !detail.can_reverse && (
                <p className="text-xs text-slate-500">
                  Module-linked entries (Bills, Purchases, Expenses, Returns, Opening Balances) must be cancelled from their respective module so stock and invoice records stay reconciled.
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </ModalFrame>
  );
}
