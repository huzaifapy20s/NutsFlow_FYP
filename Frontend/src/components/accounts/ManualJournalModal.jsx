import { useEffect, useMemo, useRef, useState } from "react";
import { nanoid } from "@reduxjs/toolkit";
import { CheckCircle2, NotebookPen, Plus, Trash2, XCircle } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import ResponsiveTable from "../common/ResponsiveTable";
import { formatCurrency } from "../../utils/formatters";

const toCents = (value) => Math.round(Number(value || 0) * 100);
const CONTROL_CODES = new Set(["1100", "2000"]);

const emptyLine = (accountId = "") => ({
  key: nanoid(),
  account_id: accountId ? String(accountId) : "",
  debit_amount: "",
  credit_amount: "",
  line_description: "",
  financial_account_id: "",
});

export default function ManualJournalModal({ defaultChartAccountId = "", onClose, onSaved }) {
  const [chartAccounts, setChartAccounts] = useState([]);
  const [financialAccounts, setFinancialAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [entryDate, setEntryDate] = useState(() => new Date().toLocaleDateString("en-CA"));
  const [operationType, setOperationType] = useState("owner_investment");
  const [description, setDescription] = useState("");
  const [lines, setLines] = useState(() => [emptyLine(defaultChartAccountId)]);
  const simple = ["owner_investment", "owner_withdrawal"].includes(operationType);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const pending = useRef(null);
  const saving = useRef(false);

  useEffect(() => {
    let live = true;
    Promise.all([
      axiosClient.get("/api/accounts/chart-of-accounts", { params: { lookup: true } }),
      axiosClient.get("/api/accounts/financial-accounts", { params: { lookup: true } }),
    ])
      .then(([chartRes, finRes]) => {
        if (!live) return;
        const charts = (chartRes.data?.data || []).filter(
          (a) => a.is_active && !CONTROL_CODES.has(a.account_code),
        );
        const fins = (finRes.data?.data || []).filter(
          (a) => a.is_active && ["cash", "bank"].includes(a.account_type),
        );
        setChartAccounts(charts);
        setFinancialAccounts(fins);
        if (defaultChartAccountId) {
          const matchedFa = fins.find((f) => String(f.chart_account_id) === String(defaultChartAccountId));

          setLines((prev) =>
            prev.map((row, idx) =>
              idx === 0 && matchedFa
                ? { ...row, financial_account_id: String(matchedFa.id) }
                : row,
            ),
          );
        }
      })
      .catch((err) => {
        if (live) setError(err.response?.data?.message || "Unable to load Chart of Accounts.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [defaultChartAccountId]);

  const financialByChartId = useMemo(() => {
    const map = new Map();
    financialAccounts.forEach((fa) => map.set(String(fa.chart_account_id), fa));
    return map;
  }, [financialAccounts]);

  const totals = useMemo(() => {
    let debit = 0;
    let credit = 0;
    lines.forEach((line) => {
      debit += toCents(line.debit_amount);
      credit += toCents(line.credit_amount);
    });
    return { debit, credit, balanced: debit > 0 && debit === credit };
  }, [lines]);

  const updateLine = (key, field, value) => {
    setLines((prev) =>
      prev.map((row) => {
        if (row.key !== key) return row;
        const next = { ...row, [field]: value };
        if (field === "debit_amount" && toCents(value) > 0) next.credit_amount = "";
        if (field === "credit_amount" && toCents(value) > 0) next.debit_amount = "";
        if (field === "account_id") {
          const matched = financialByChartId.get(String(value));
          next.financial_account_id = matched ? String(matched.id) : "";
        }
        return next;
      }),
    );
  };

  const addLine = () => setLines((prev) => [...prev, emptyLine()]);
  const removeLine = (key) => {
    if (lines.length <= 1) return;
    setLines((prev) => prev.filter((row) => row.key !== key));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (saving.current) return;
    setError("");
    setSuccess("");

    if (!simple && !description.trim()) {
      setError("Enter a clear description for this journal entry.");
      return;
    }
    if (!simple && !totals.balanced) {
      setError("Total debits must equal total credits and be greater than zero.");
      return;
    }

    const payloadLines = [];
    for (const row of lines) {
      if (!row.account_id) {
        setError("Select a chart account for every journal line.");
        return;
      }
      const d = toCents(row.debit_amount);
      const c = toCents(row.credit_amount);
      if ((d > 0 && c > 0) || (d <= 0 && c <= 0)) {
        setError("Each line must have either a positive Debit or a positive Credit amount.");
        return;
      }
      const linkedFa = financialByChartId.get(String(row.account_id));
      if (linkedFa && !row.financial_account_id) {
        setError(`Confirm the Cash/Bank account for ${linkedFa.account_name}.`);
        return;
      }
      payloadLines.push({
        account_id: Number(row.account_id),
        debit_amount: d > 0 ? row.debit_amount : "0.00",
        credit_amount: c > 0 ? row.credit_amount : "0.00",
        line_description: row.line_description.trim() || description.trim(),
        ...(linkedFa ? { financial_account_id: Number(row.financial_account_id) } : {}),
      });
    }

    const endpoint = simple ? `/api/accounts/${operationType === "owner_investment" ? "owner-investment" : "owner-withdrawal"}` : "/api/accounts/general-journal-entry";
    if (simple && !payloadLines[0]?.financial_account_id) { setError("Select a Cash or Bank account."); return; }
    const payload = simple ? { account_id: payloadLines[0].financial_account_id, amount: operationType === "owner_investment" ? payloadLines[0].debit_amount : payloadLines[0].credit_amount, entry_date: entryDate, description: description.trim() || (operationType === "owner_investment" ? "Owner capital added to Cash / Bank" : "Owner drawings from Cash / Bank") } : {
      entry_date: entryDate,
      operation_type: operationType,
      description: description.trim(),
      lines: payloadLines,
    };
    const signature = JSON.stringify([endpoint, payload]);
    if (pending.current?.signature !== signature) {
      pending.current = { signature, key: nanoid() };
    }

    saving.current = true;
    setBusy(true);
    try {
      await axiosClient.post(endpoint, {
        ...payload,
        request_key: pending.current.key,
      });
      pending.current = null;
      setSuccess(simple ? "Account updated successfully. Balanced accounting entry recorded." : "Balanced journal entry posted successfully.");
      onSaved?.();
      setTimeout(() => onClose(), 650);
    } catch (err) {
      setError(err.response?.data?.message || "Unable to save journal entry.");
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  return (
    <ModalFrame label="Journal Entry" onClose={() => !saving.current && onClose()}>
      <div className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              <NotebookPen size={17} />
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">Account Entry (Admin)</h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Cash/Bank: green Debit adds money; red Credit takes money out. Customer and supplier payments use Receive / Make Payment.
              </p>
            </div>
          </div>
          <button type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
            Close
          </button>
        </header>

        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-4">
          <fieldset disabled={busy || loading} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="label">
                Entry Date
                <input
                  required
                  type="date"
                  max={new Date().toLocaleDateString("en-CA")}
                  value={entryDate}
                  onChange={(e) => setEntryDate(e.target.value)}
                />
              </label>
              <label className="label">
                Entry Category
                <select value={operationType} onChange={(e) => {
                  const value = e.target.value;
                  setOperationType(value);
                  setLines(prev => {
                    const first = prev[0];
                    if (!["owner_investment", "owner_withdrawal"].includes(value)) return prev;
                    const fa = financialByChartId.get(String(first.account_id));
                    const amount = first.debit_amount || first.credit_amount;
                    return [{ ...emptyLine(fa ? first.account_id : ""), financial_account_id: fa ? String(fa.id) : "", debit_amount: value === "owner_investment" ? amount : "", credit_amount: value === "owner_withdrawal" ? amount : "" }];
                  });
                }}>
                  <option value="owner_investment">Add money (Owner capital)</option>
                  <option value="owner_withdrawal">Take money out (Owner drawings)</option>
                  <option value="manual_journal">Advanced: balanced journal (2+ lines)</option>
                  <option value="adjustment">Advanced: accounting adjustment</option>
                </select>
              </label>
              <label className="label">
                Description
                <input
                  required={!simple}
                  type="text"
                  maxLength={300}
                  placeholder={simple ? "Optional note" : "Reason / narration"}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </label>
            </div>

            {!simple && lines.length === 1 && financialByChartId.has(String(lines[0].account_id)) && <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
              <p>To add your own money to Cash / Bank, use Add Money. This advanced journal needs a matching credit line.</p>
              <button type="button" className="primary-btn mt-2" onClick={() => {
                setOperationType("owner_investment");
                setLines(prev => [{ ...prev[0], debit_amount: prev[0].debit_amount || prev[0].credit_amount, credit_amount: "" }]);
              }}>Switch to Add Money {formatCurrency((totals.debit || totals.credit) / 100)}</button>
            </div>}
            {simple && <p className="text-xs text-slate-500">{operationType === "owner_investment" ? "Owner money added to the selected account. The matching credit goes to Capital automatically." : "Owner money taken from the selected account. The matching debit goes to Owner Drawings automatically."}</p>}
            <ResponsiveTable>
              <table>
                <thead>
                  <tr>
                    <th style={{ width: "36%" }}>Account</th>
                    <th className="text-right" style={{ width: "18%", color: "#047857", background: "#ecfdf5" }}>
                      Debit {simple ? "(Money in)" : ""}
                    </th>
                    <th className="text-right" style={{ width: "18%", color: "#be123c", background: "#fff1f2" }}>
                      Credit {simple ? "(Money out)" : ""}
                    </th>
                    {!simple && <th style={{ width: "22%" }}>Line Note</th>}
                    <th style={{ width: "6%" }} />
                  </tr>
                </thead>
                <tbody>
                  {lines.map((row) => {
                    const linkedFa = financialByChartId.get(String(row.account_id));
                    return (
                      <tr key={row.key}>
                        <td>
                          <select
                            required
                            className="w-full"
                            value={row.account_id}
                            onChange={(e) => updateLine(row.key, "account_id", e.target.value)}
                          >
                            <option value="">Select account</option>
                            {chartAccounts.filter(acc => !simple || financialByChartId.has(String(acc.id))).map((acc) => (
                              <option key={acc.id} value={acc.id}>
                                {acc.account_code} — {acc.account_name} ({acc.account_type})
                              </option>
                            ))}
                          </select>
                          {linkedFa && (
                            <p className="mt-1 text-[11px] text-slate-600">
                              Cash/Bank: <strong>{linkedFa.account_name}</strong> (Avail:{" "}
                              {formatCurrency(linkedFa.current_balance)})
                            </p>
                          )}
                        </td>
                        <td>
                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            placeholder="0.00"
                            className="w-full text-right border-emerald-300 bg-emerald-50 text-emerald-800"
                            aria-label="Debit amount - Cash/Bank money in"
                            disabled={simple && operationType === "owner_withdrawal"}
                            value={row.debit_amount}
                            onChange={(e) => updateLine(row.key, "debit_amount", e.target.value)}
                          />
                        </td>
                        <td>
                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            placeholder="0.00"
                            className="w-full text-right border-rose-300 bg-rose-50 text-rose-800"
                            aria-label="Credit amount - Cash/Bank money out"
                            disabled={simple && operationType === "owner_investment"}
                            value={row.credit_amount}
                            onChange={(e) => updateLine(row.key, "credit_amount", e.target.value)}
                          />
                        </td>
                        {!simple && <td>
                          <input
                            type="text"
                            placeholder="Optional note"
                            className="w-full"
                            value={row.line_description}
                            onChange={(e) => updateLine(row.key, "line_description", e.target.value)}
                          />
                        </td>}
                        <td className="text-right">
                          {!simple && lines.length > 1 && (
                            <button
                              type="button"
                              className="secondary-btn"
                              aria-label="Remove line"
                              onClick={() => removeLine(row.key)}
                            >
                              <Trash2 size={13} />
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </ResponsiveTable>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
              {!simple && <button type="button" className="secondary-btn" onClick={addLine}>
                <Plus size={13} /> Add Line
              </button>}
              <div className="flex flex-wrap items-center gap-4 font-semibold tabular-nums">
                {simple ? <span className={operationType === "owner_investment" ? "text-emerald-700" : "text-rose-700"}>
                  {formatCurrency((totals.debit + totals.credit) / 100)} {operationType === "owner_investment" ? "will be added to the account" : "will be taken from the account"}. Matching entry is automatic.
                </span> : <>
                  <span className="text-emerald-700">Total Debit: {formatCurrency(totals.debit / 100)}</span>
                  <span className="text-rose-700">Total Credit: {formatCurrency(totals.credit / 100)}</span>
                  <span className={totals.balanced ? "text-emerald-700" : "text-rose-700"}>{totals.balanced ? "Balanced" : `Difference: ${formatCurrency(Math.abs(totals.debit - totals.credit) / 100)}`}</span>
                </>}

              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
              >
                <XCircle size={15} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {success && (
              <div
                role="status"
                className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700"
              >
                <CheckCircle2 size={15} className="mt-0.5 shrink-0" />
                <span>{success}</span>
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-3">
              <button type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
                Cancel
              </button>
              <button type="submit" className="primary-btn" disabled={busy || loading || (simple ? !(operationType === "owner_investment" ? totals.debit > 0 : totals.credit > 0) : !totals.balanced)}>
                {busy ? "Posting..." : simple ? operationType === "owner_investment" ? "Add Money" : "Withdraw Money" : "Post Balanced Entry"}
              </button>
            </div>
          </fieldset>
        </form>
      </div>
    </ModalFrame>
  );
}
