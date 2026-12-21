import { useEffect, useMemo, useRef, useState } from "react";
import { nanoid } from "@reduxjs/toolkit";
import { ArrowLeftRight, CheckCircle2, PiggyBank, Wallet, XCircle } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import { formatCurrency } from "../../utils/formatters";

const CONFIG = {
  transfer: {
    title: "Transfer Money",
    subtitle: "Move funds between Cash and Bank accounts without affecting profit.",
    endpoint: "/api/accounts/transfers",
    icon: ArrowLeftRight,
    submitLabel: "Confirm Transfer",
  },
  investment: {
    title: "Owner Investment",
    subtitle: "Record capital added by the owner into a Cash or Bank account.",
    endpoint: "/api/accounts/owner-investment",
    icon: PiggyBank,
    submitLabel: "Confirm Investment",
  },
  withdrawal: {
    title: "Owner Withdrawal",
    subtitle: "Record personal drawings taken by the owner from a Cash or Bank account.",
    endpoint: "/api/accounts/owner-withdrawal",
    icon: Wallet,
    submitLabel: "Confirm Withdrawal",
  },
};

export default function AccountOperationModal({ mode, onClose, onSaved }) {
  const cfg = CONFIG[mode] || CONFIG.transfer;
  const Icon = cfg.icon;
  const [accounts, setAccounts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [fromAccountId, setFromAccountId] = useState("");
  const [toAccountId, setToAccountId] = useState("");
  const [accountId, setAccountId] = useState("");
  const [amount, setAmount] = useState("");
  const [entryDate, setEntryDate] = useState(() => new Date().toLocaleDateString("en-CA"));
  const [description, setDescription] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const pending = useRef(null);
  const saving = useRef(false);

  useEffect(() => {
    let live = true;
    axiosClient
      .get("/api/accounts/financial-accounts", { params: { lookup: true } })
      .then((res) => {
        if (!live) return;
        const list = (res.data?.data || []).filter(
          (a) => a.is_active && ["cash", "bank"].includes(a.account_type),
        );
        setAccounts(list);
      })
      .catch((err) => {
        if (live) setError(err.response?.data?.message || "Unable to load Cash and Bank accounts.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, []);

  const fromAccount = useMemo(
    () => accounts.find((a) => String(a.id) === String(fromAccountId)),
    [accounts, fromAccountId],
  );
  const toAccount = useMemo(
    () => accounts.find((a) => String(a.id) === String(toAccountId)),
    [accounts, toAccountId],
  );
  const selectedAccount = useMemo(
    () => accounts.find((a) => String(a.id) === String(accountId)),
    [accounts, accountId],
  );

  const numericAmount = Number(amount || 0);
  const sourceBalance =
    mode === "transfer"
      ? Number(fromAccount?.current_balance || 0)
      : mode === "withdrawal"
        ? Number(selectedAccount?.current_balance || 0)
        : null;
  const insufficient = sourceBalance !== null && numericAmount > sourceBalance;
  const sameAccount = mode === "transfer" && fromAccountId && fromAccountId === toAccountId;

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (saving.current) return;
    setError("");
    setSuccess("");

    if (!(numericAmount > 0)) {
      setError("Enter a valid positive amount.");
      return;
    }
    if (sameAccount) {
      setError("Source and destination accounts must be different.");
      return;
    }
    if (insufficient) {
      setError(`Insufficient balance. Available: ${formatCurrency(sourceBalance)}.`);
      return;
    }
    if (!confirmed) {
      setError("Please confirm the transaction details before saving.");
      return;
    }

    const payload =
      mode === "transfer"
        ? {
            from_account_id: Number(fromAccountId),
            to_account_id: Number(toAccountId),
            amount,
            entry_date: entryDate,
            description: description.trim(),
          }
        : {
            account_id: Number(accountId),
            amount,
            entry_date: entryDate,
            description: description.trim(),
          };

    const signature = JSON.stringify([cfg.endpoint, payload]);
    if (pending.current?.signature !== signature) {
      pending.current = { signature, key: nanoid() };
    }

    saving.current = true;
    setBusy(true);
    try {
      await axiosClient.post(cfg.endpoint, { ...payload, request_key: pending.current.key });
      pending.current = null;
      setSuccess(`${cfg.title} posted successfully.`);
      onSaved?.();
      setTimeout(() => {
        onClose();
      }, 650);
    } catch (err) {
      setError(err.response?.data?.message || `Unable to save ${cfg.title.toLowerCase()}.`);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  };

  return (
    <ModalFrame label={cfg.title} onClose={() => !saving.current && onClose()}>
      <div className="w-full max-w-xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              <Icon size={17} />
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">{cfg.title}</h3>
              <p className="mt-0.5 text-xs text-slate-500">{cfg.subtitle}</p>
            </div>
          </div>
          <button type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
            Close
          </button>
        </header>

        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-4">
          <fieldset disabled={busy || loading} className="space-y-3">
            {mode === "transfer" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="label">
                  From Account
                  <select
                    required
                    value={fromAccountId}
                    onChange={(e) => {
                      setFromAccountId(e.target.value);
                      setConfirmed(false);
                    }}
                  >
                    <option value="">Select source account</option>
                    {accounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.account_name} ({formatCurrency(a.current_balance)})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="label">
                  To Account
                  <select
                    required
                    value={toAccountId}
                    onChange={(e) => {
                      setToAccountId(e.target.value);
                      setConfirmed(false);
                    }}
                  >
                    <option value="">Select destination account</option>
                    {accounts
                      .filter((a) => String(a.id) !== String(fromAccountId))
                      .map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.account_name} ({formatCurrency(a.current_balance)})
                        </option>
                      ))}
                  </select>
                </label>
              </div>
            ) : (
              <label className="label">
                {mode === "investment" ? "Receiving Account (Cash / Bank)" : "Payment Account (Cash / Bank)"}
                <select
                  required
                  value={accountId}
                  onChange={(e) => {
                    setAccountId(e.target.value);
                    setConfirmed(false);
                  }}
                >
                  <option value="">Select Cash or Bank account</option>
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_name} ({a.account_type}) — {formatCurrency(a.current_balance)}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="label">
                Amount
                <input
                  required
                  type="number"
                  min="0.01"
                  step="0.01"
                  placeholder="0.00"
                  value={amount}
                  onChange={(e) => {
                    setAmount(e.target.value);
                    setConfirmed(false);
                  }}
                />
              </label>

              <label className="label">
                Date
                <input
                  required
                  type="date"
                  max={new Date().toLocaleDateString("en-CA")}
                  value={entryDate}
                  onChange={(e) => {
                    setEntryDate(e.target.value);
                    setConfirmed(false);
                  }}
                />
              </label>
            </div>

            <label className="label">
              {mode === "transfer" ? "Reference / Notes" : "Notes"}
              <input
                type="text"
                maxLength={250}
                placeholder={
                  mode === "transfer"
                    ? "e.g., Cash deposited to Meezan Bank"
                    : mode === "investment"
                      ? "e.g., Additional shop capital"
                      : "e.g., Monthly owner drawings"
                }
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>

            {sourceBalance !== null && (fromAccount || selectedAccount) && (
              <div
                className={`rounded-xl border px-3 py-2 text-xs ${
                  insufficient
                    ? "border-rose-200 bg-rose-50 text-rose-700"
                    : "border-slate-200 bg-slate-50 text-slate-600"
                }`}
              >
                Available balance in{" "}
                <strong className="text-slate-900">
                  {(fromAccount || selectedAccount)?.account_name}
                </strong>
                : <strong className="tabular-nums">{formatCurrency(sourceBalance)}</strong>
                {insufficient ? " — Amount exceeds available funds." : ""}
              </div>
            )}

            {numericAmount > 0 &&
              ((mode === "transfer" && fromAccount && toAccount) ||
                (mode !== "transfer" && selectedAccount)) && (
                <label className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.target.checked)}
                  />
                  <span>
                    {mode === "transfer"
                      ? `Confirm transferring ${formatCurrency(numericAmount)} from ${fromAccount.account_name} to ${toAccount.account_name} on ${entryDate}.`
                      : mode === "investment"
                        ? `Confirm recording ${formatCurrency(numericAmount)} owner investment into ${selectedAccount.account_name} on ${entryDate}.`
                        : `Confirm recording ${formatCurrency(numericAmount)} owner withdrawal from ${selectedAccount.account_name} on ${entryDate}.`}
                  </span>
                </label>
              )}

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
              <button
                type="submit"
                className="primary-btn"
                disabled={busy || loading || insufficient || sameAccount || !confirmed}
              >
                {busy ? "Saving..." : cfg.submitLabel}
              </button>
            </div>
          </fieldset>
        </form>
      </div>
    </ModalFrame>
  );
}
