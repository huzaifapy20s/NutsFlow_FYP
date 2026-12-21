import { useEffect, useState } from "react";
import { CheckCircle2, Landmark, XCircle } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import { formatCurrency } from "../../utils/formatters";

const RESERVED_CODES = new Set(["1100", "1200", "2000", "4000", "5000"]);

export default function FinancialAccountModal({ mode = "create", account = null, onClose, onSaved }) {
  const isView = mode === "view";
  const isEdit = mode === "edit";
  const isCreate = mode === "create";

  const [detail, setDetail] = useState(account);
  const [availableCharts, setAvailableCharts] = useState([]);
  const [accountName, setAccountName] = useState(account?.account_name || "");
  const [accountType, setAccountType] = useState(account?.account_type || "bank");
  const [bankName, setBankName] = useState(account?.bank_name || "");
  const [accountNumber, setAccountNumber] = useState(account?.account_number || "");
  const [openingBalance, setOpeningBalance] = useState(account?.opening_balance || "0.00");
  const [chartAccountId, setChartAccountId] = useState("");
  const [isActive, setIsActive] = useState(account?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    let live = true;
    if ((isView || isEdit) && account?.id) {
      axiosClient
        .get(`/api/accounts/financial-accounts/${account.id}`)
        .then((res) => {
          if (!live) return;
          const row = res.data?.data;
          setDetail(row);
          setAccountName(row.account_name || "");
          setBankName(row.bank_name || "");
          setAccountNumber(row.account_number || "");
          setIsActive(Boolean(row.is_active));
        })
        .catch(() => {});
    }
    if (isCreate) {
      Promise.all([
        axiosClient.get("/api/accounts/chart-of-accounts", { params: { lookup: true } }),
        axiosClient.get("/api/accounts/financial-accounts", { params: { lookup: true } }),
      ])
        .then(([chartRes, finRes]) => {
          if (!live) return;
          const usedChartIds = new Set((finRes.data?.data || []).map((f) => f.chart_account_id));
          const freeAssets = (chartRes.data?.data || []).filter(
            (c) =>
              c.is_active &&
              c.account_type === "asset" &&
              !RESERVED_CODES.has(c.account_code) &&
              !usedChartIds.has(c.id),
          );
          setAvailableCharts(freeAssets);
        })
        .catch(() => {});
    }
    return () => {
      live = false;
    };
  }, [isCreate, isEdit, isView, account?.id]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy) return;
    setError("");
    setSuccess("");
    setBusy(true);
    try {
      if (isCreate) {
        await axiosClient.post("/api/accounts/financial-accounts", {
          account_name: accountName.trim(),
          account_type: accountType,
          bank_name: bankName.trim() || null,
          account_number: accountNumber.trim() || null,
          opening_balance: openingBalance || "0.00",
          ...(chartAccountId
            ? { chart_account_id: Number(chartAccountId) }
            : { auto_create_chart_account: true }),
        });
        setSuccess("Account created successfully.");
      } else if (isEdit && account?.id) {
        await axiosClient.put(`/api/accounts/financial-accounts/${account.id}`, {
          account_name: accountName.trim(),
          bank_name: bankName.trim() || null,
          account_number: accountNumber.trim() || null,
          is_active: isActive,
        });
        setSuccess("Account details updated.");
      }
      onSaved?.();
      setTimeout(() => onClose(), 550);
    } catch (err) {
      setError(err.response?.data?.message || "Unable to save financial account.");
    } finally {
      setBusy(false);
    }
  };

  const title = isCreate
    ? "Add Cash / Bank Account"
    : isEdit
      ? "Edit Cash / Bank Account"
      : "Account Details";

  return (
    <ModalFrame label={title} onClose={() => !busy && onClose()}>
      <div className="w-full max-w-lg overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              <Landmark size={17} />
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">{title}</h3>
              <p className="mt-0.5 text-xs text-slate-500">
                {isCreate
                  ? "Opening balance posts automatically to the General Ledger."
                  : "Balances are ledger-controlled and cannot be edited directly."}
              </p>
            </div>
          </div>
          <button type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
            Close
          </button>
        </header>

        {isView && detail ? (
          <div className="space-y-3 px-5 py-4 text-sm">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Account Name</p>
                <p className="mt-1 font-semibold text-slate-900">{detail.account_name}</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Type / Status</p>
                <p className="mt-1 font-semibold capitalize text-slate-900">
                  {detail.account_type} • {detail.is_active ? "Active" : "Inactive"}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Opening Balance</p>
                <p className="mt-1 font-semibold tabular-nums text-slate-900">
                  {formatCurrency(detail.opening_balance)}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Current Balance</p>
                <p className="mt-1 font-bold tabular-nums text-slate-950">
                  {formatCurrency(detail.current_balance)}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Bank / Reference</p>
                <p className="mt-1 text-slate-800">
                  {detail.bank_name || "—"} {detail.account_number ? `(${detail.account_number})` : ""}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Linked GL Account</p>
                <p className="mt-1 text-slate-800">
                  {detail.chart_account_code ? `${detail.chart_account_code} — ${detail.chart_account_name || ""}` : `#${detail.chart_account_id}`}
                </p>
              </div>
            </div>
            <p className="text-xs text-slate-500">
              Posted financial accounts are retained for audit integrity and cannot be permanently deleted.
            </p>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-3 px-5 py-4">
            <fieldset disabled={busy} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="label">
                  Account Name
                  <input
                    required
                    type="text"
                    placeholder="e.g., Shop Cash Drawer or Meezan Bank"
                    value={accountName}
                    onChange={(e) => setAccountName(e.target.value)}
                  />
                </label>

                <label className="label">
                  Account Type
                  <select
                    disabled={isEdit}
                    value={accountType}
                    onChange={(e) => setAccountType(e.target.value)}
                  >
                    <option value="cash">Cash</option>
                    <option value="bank">Bank</option>
                  </select>
                </label>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="label">
                  Bank Name (Optional)
                  <input
                    type="text"
                    placeholder="e.g., Meezan Bank"
                    value={bankName}
                    onChange={(e) => setBankName(e.target.value)}
                  />
                </label>

                <label className="label">
                  Account Number (Optional)
                  <input
                    type="text"
                    placeholder="Last digits or IBAN"
                    value={accountNumber}
                    onChange={(e) => setAccountNumber(e.target.value)}
                  />
                </label>
              </div>

              {isCreate ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="label">
                    Opening Balance
                    <input
                      required
                      type="number"
                      min="0"
                      step="0.01"
                      value={openingBalance}
                      onChange={(e) => setOpeningBalance(e.target.value)}
                    />
                  </label>

                  <label className="label">
                    Ledger Account Mapping
                    <select value={chartAccountId} onChange={(e) => setChartAccountId(e.target.value)}>
                      <option value="">Auto-create dedicated GL account</option>
                      {availableCharts.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.account_code} — {c.account_name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="grid gap-3 sm:grid-cols-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                    <div>
                      <span className="text-slate-500">Opening Balance (Immutable):</span>
                      <p className="font-semibold tabular-nums text-slate-900">
                        {formatCurrency(detail?.opening_balance)}
                      </p>
                    </div>
                    <div>
                      <span className="text-slate-500">Current Balance (Ledger Controlled):</span>
                      <p className="font-semibold tabular-nums text-slate-900">
                        {formatCurrency(detail?.current_balance)}
                      </p>
                    </div>
                  </div>
                  <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
                    <input
                      type="checkbox"
                      checked={isActive}
                      onChange={(e) => setIsActive(e.target.checked)}
                    />
                    Account is active (deactivate instead of deleting posted accounts)
                  </label>
                </div>
              )}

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

              <div className="flex justify-end gap-2 border-t border-slate-200 pt-3">
                <button type="button" className="secondary-btn" disabled={busy} onClick={onClose}>
                  Cancel
                </button>
                <button type="submit" className="primary-btn" disabled={busy}>
                  {busy ? "Saving..." : isCreate ? "Create Account" : "Save Changes"}
                </button>
              </div>
            </fieldset>
          </form>
        )}
      </div>
    </ModalFrame>
  );
}
