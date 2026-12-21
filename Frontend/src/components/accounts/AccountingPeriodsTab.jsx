import { useState } from "react";
import { CalendarRange, History, Lock, LockOpen, Plus } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import useServerList from "../../hooks/useServerList";
import { formatDate } from "../../utils/formatters";
import SearchToolbar from "../common/SearchToolbar";
import PagedDataTable from "../common/PagedDataTable";
import ModalFrame from "../common/ModalFrame";
import ActionMenu from "../ActionMenu";

export default function AccountingPeriodsTab() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [openMenuId, setOpenMenuId] = useState(null);
  const [feedback, setFeedback] = useState("");

  // Modal states
  const [createOpen, setCreateOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState(null); // { mode: "close"|"reopen", period }
  const [historyPeriod, setHistoryPeriod] = useState(null);

  // Create form fields
  const [name, setName] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [closeImmediately, setCloseImmediately] = useState(false);
  const [createReason, setCreateReason] = useState("");

  // Action reason / busy / error
  const [actionReason, setActionReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState("");

  const list = useServerList("/api/accounts/periods", {
    search,
    status: statusFilter,
  });

  const resetCreateForm = () => {
    setName("");
    setStartDate("");
    setEndDate("");
    setCloseImmediately(false);
    setCreateReason("");
    setModalError("");
  };

  const handleCreateSubmit = async (event) => {
    event.preventDefault();
    if (busy) return;
    if (!name.trim()) {
      setModalError("Period name is required.");
      return;
    }
    if (!startDate || !endDate) {
      setModalError("Both start date and end date are required.");
      return;
    }
    if (endDate < startDate) {
      setModalError("End date cannot be earlier than start date.");
      return;
    }
    setBusy(true);
    setModalError("");
    try {
      await axiosClient.post("/api/accounts/periods", {
        name: name.trim(),
        start_date: startDate,
        end_date: endDate,
        is_closed: closeImmediately,
        reason: createReason.trim(),
      });
      setCreateOpen(false);
      resetCreateForm();
      setFeedback(`Accounting period "${name.trim()}" created.`);
      list.reload();
    } catch (err) {
      setModalError(err.response?.data?.message || "Unable to create accounting period.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmAction = async (event) => {
    event.preventDefault();
    if (busy || !confirmAction) return;
    const { mode, period } = confirmAction;
    if (mode === "reopen" && !actionReason.trim()) {
      setModalError("A reason is required to reopen a closed accounting period.");
      return;
    }
    setBusy(true);
    setModalError("");
    try {
      await axiosClient.post(`/api/accounts/periods/${period.id}/${mode}`, {
        reason: actionReason.trim(),
      });
      setConfirmAction(null);
      setActionReason("");
      setFeedback(
        mode === "close"
          ? `Period "${period.name}" is now closed. Financial postings, edits, cancellations and reversals in this range are locked.`
          : `Period "${period.name}" has been reopened.`,
      );
      list.reload();
    } catch (err) {
      setModalError(err.response?.data?.message || `Unable to ${mode} accounting period.`);
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    {
      key: "name",
      title: "Period Name",
      width: "30%",
      render: (row) => (
        <div>
          <span className="font-semibold text-slate-900">{row.name}</span>
          {row.is_closed && row.closed_at && (
            <p className="text-[10px] text-slate-500">Locked {formatDate(row.closed_at)}</p>
          )}
        </div>
      ),
    },
    {
      key: "start_date",
      title: "Start Date",
      render: (row) => <span className="whitespace-nowrap">{formatDate(row.start_date)}</span>,
    },
    {
      key: "end_date",
      title: "End Date",
      render: (row) => <span className="whitespace-nowrap">{formatDate(row.end_date)}</span>,
    },
    {
      key: "status",
      title: "Status",
      render: (row) => (
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
            row.is_closed
              ? "bg-rose-100 text-rose-700"
              : "bg-emerald-100 text-emerald-700"
          }`}
        >
          {row.is_closed ? <Lock size={11} /> : <LockOpen size={11} />}
          {row.is_closed ? "Closed" : "Open"}
        </span>
      ),
    },
    {
      key: "actions",
      title: "Actions",
      align: "right",
      width: "68px",
      render: (row) => (
        <ActionMenu
          open={openMenuId === `period-${row.id}`}
          onClose={() => setOpenMenuId(null)}
        >
          <button
            type="button"
            aria-label={`Actions for ${row.name}`}
            onClick={() =>
              setOpenMenuId(openMenuId === `period-${row.id}` ? null : `period-${row.id}`)
            }
          />
          <div className="space-y-0.5 p-1.5 text-xs">
            {row.is_closed ? (
              <button
                type="button"
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-amber-800 hover:bg-amber-50"
                onClick={() => {
                  setOpenMenuId(null);
                  setModalError("");
                  setActionReason("");
                  setConfirmAction({ mode: "reopen", period: row });
                }}
              >
                <LockOpen size={13} /> Reopen Period
              </button>
            ) : (
              <button
                type="button"
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-rose-700 hover:bg-rose-50"
                onClick={() => {
                  setOpenMenuId(null);
                  setModalError("");
                  setActionReason("");
                  setConfirmAction({ mode: "close", period: row });
                }}
              >
                <Lock size={13} /> Close Period
              </button>
            )}
            <button
              type="button"
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
              onClick={() => {
                setOpenMenuId(null);
                setHistoryPeriod(row);
              }}
            >
              <History size={13} /> Audit History
            </button>
          </div>
        </ActionMenu>
      ),
    },
  ];

  return (
    <div className="space-y-2.5">
      <p className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
        Closing an accounting period locks all financial postings, invoice edits, cancellations, and reversals dated within that period.
      </p>

      {feedback && (
        <div
          role="status"
          className="flex items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800"
        >
          <span>{feedback}</span>
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => setFeedback("")}
          >
            Dismiss
          </button>
        </div>
      )}

      <SearchToolbar
        value={search}
        onChange={setSearch}
        placeholder="Search accounting periods..."
        count={list.pagination?.total_records}
      >
        <select
          className="toolbar-sort"
          aria-label="Filter period status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="closed">Closed</option>
        </select>
        <button
          type="button"
          className="primary-btn"
          onClick={() => {
            resetCreateForm();
            setCreateOpen(true);
          }}
        >
          <Plus size={14} /> New Period
        </button>
      </SearchToolbar>

      <PagedDataTable list={list} columns={columns} className="record-list-scroll" />

      {/* Create Period Modal */}
      {createOpen && (
        <ModalFrame
          label="Create Accounting Period"
          onClose={() => {
            if (!busy) setCreateOpen(false);
          }}
        >
          <div className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 bg-[#ffcf83]" />
            <header className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div className="flex items-center gap-2">
                <CalendarRange size={16} className="text-slate-700" />
                <h3 className="text-base font-bold text-slate-950">New Accounting Period</h3>
              </div>
              <button
                type="button"
                className="secondary-btn"
                disabled={busy}
                onClick={() => setCreateOpen(false)}
              >
                Cancel
              </button>
            </header>
            <form className="space-y-3 px-5 py-4" onSubmit={handleCreateSubmit}>
              {modalError && (
                <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                  {modalError}
                </p>
              )}
              <div>
                <label className="label" htmlFor="period-name">Period Name</label>
                <input
                  id="period-name"
                  required
                  maxLength={100}
                  placeholder="e.g. FY 2026 — Q1 or Jan 2026"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label" htmlFor="period-start">Start Date</label>
                  <input
                    id="period-start"
                    type="date"
                    required
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                  />
                </div>
                <div>
                  <label className="label" htmlFor="period-end">End Date</label>
                  <input
                    id="period-end"
                    type="date"
                    required
                    min={startDate || undefined}
                    value={endDate}
                    onChange={(e) => setEndDate(e.target.value)}
                  />
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={closeImmediately}
                  onChange={(e) => setCloseImmediately(e.target.checked)}
                />
                Close and lock this period immediately
              </label>
              <div>
                <label className="label" htmlFor="period-create-reason">Note / Reason (optional)</label>
                <input
                  id="period-create-reason"
                  maxLength={250}
                  placeholder="Optional audit note"
                  value={createReason}
                  onChange={(e) => setCreateReason(e.target.value)}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  className="secondary-btn"
                  disabled={busy}
                  onClick={() => setCreateOpen(false)}
                >
                  Cancel
                </button>
                <button type="submit" className="primary-btn" disabled={busy}>
                  {busy ? "Creating..." : "Create Period"}
                </button>
              </div>
            </form>
          </div>
        </ModalFrame>
      )}

      {/* Close / Reopen Confirmation Modal */}
      {confirmAction && (
        <ModalFrame
          label={confirmAction.mode === "close" ? "Close Accounting Period" : "Reopen Accounting Period"}
          onClose={() => {
            if (!busy) setConfirmAction(null);
          }}
        >
          <div className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 bg-[#ffcf83]" />
            <header className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div className="flex items-center gap-2">
                {confirmAction.mode === "close" ? (
                  <Lock size={16} className="text-rose-700" />
                ) : (
                  <LockOpen size={16} className="text-amber-700" />
                )}
                <h3 className="text-base font-bold text-slate-950">
                  {confirmAction.mode === "close" ? "Close Accounting Period" : "Reopen Accounting Period"}
                </h3>
              </div>
              <button
                type="button"
                className="secondary-btn"
                disabled={busy}
                onClick={() => setConfirmAction(null)}
              >
                Cancel
              </button>
            </header>
            <form className="space-y-3 px-5 py-4" onSubmit={handleConfirmAction}>
              {modalError && (
                <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                  {modalError}
                </p>
              )}
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
                <p className="font-semibold text-slate-900">{confirmAction.period.name}</p>
                <p className="mt-0.5 text-slate-500">
                  {formatDate(confirmAction.period.start_date)} — {formatDate(confirmAction.period.end_date)}
                </p>
                <p className="mt-2">
                  {confirmAction.mode === "close"
                    ? "Closing this period will block new financial postings, edits, cancellations, and reversals dated within this period."
                    : "Reopening this period allows authorized financial adjustments within this date range. A reason is mandatory and will be permanently recorded in audit history."}
                </p>
              </div>
              <div>
                <label className="label" htmlFor="period-action-reason">
                  {confirmAction.mode === "reopen" ? "Reopen Reason (required)" : "Closing Note (optional)"}
                </label>
                <textarea
                  id="period-action-reason"
                  rows={2}
                  required={confirmAction.mode === "reopen"}
                  placeholder={
                    confirmAction.mode === "reopen"
                      ? "Explain why this locked period must be reopened"
                      : "e.g. Monthly books reconciled and reviewed"
                  }
                  value={actionReason}
                  onChange={(e) => setActionReason(e.target.value)}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  className="secondary-btn"
                  disabled={busy}
                  onClick={() => setConfirmAction(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className={confirmAction.mode === "close" ? "danger-btn" : "primary-btn"}
                  disabled={busy}
                >
                  {busy
                    ? "Saving..."
                    : confirmAction.mode === "close"
                      ? "Confirm Close Period"
                      : "Confirm Reopen"}
                </button>
              </div>
            </form>
          </div>
        </ModalFrame>
      )}

      {/* Period Audit History Modal */}
      {historyPeriod && (
        <ModalFrame label="Period Audit History" onClose={() => setHistoryPeriod(null)}>
          <div className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 bg-[#ffcf83]" />
            <header className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div>
                <h3 className="text-base font-bold text-slate-950">
                  Audit History — {historyPeriod.name}
                </h3>
                <p className="text-xs text-slate-500">
                  {formatDate(historyPeriod.start_date)} — {formatDate(historyPeriod.end_date)}
                </p>
              </div>
              <button
                type="button"
                className="secondary-btn"
                onClick={() => setHistoryPeriod(null)}
              >
                Close
              </button>
            </header>
            <div className="space-y-2.5 px-5 py-4">
              {(historyPeriod.audit_history || []).length === 0 ? (
                <p className="text-xs text-slate-500">No audit history recorded for this period yet.</p>
              ) : (
                historyPeriod.audit_history.map((entry, idx) => (
                  <div
                    key={`${entry.at || idx}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold capitalize text-slate-900">
                        {String(entry.action || "updated").replaceAll("_", " ")}
                      </span>
                      <span className="text-slate-500">
                        {entry.at ? new Date(entry.at).toLocaleString() : "—"}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-600">
                      By: <strong>{entry.by_username || (entry.by_user_id ? `User #${entry.by_user_id}` : "System")}</strong>
                    </p>
                    {entry.reason && (
                      <p className="mt-1 text-slate-700">Reason: {entry.reason}</p>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </ModalFrame>
      )}
    </div>
  );
}
