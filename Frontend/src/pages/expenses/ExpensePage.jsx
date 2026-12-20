import ExpenseDetailsModal from "../../components/ExpenseDetailsModal";
import ActionMenu from "../../components/ActionMenu";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../../components/common/ModalFrame";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import {
  Banknote,
  CalendarDays,
  FileText,
  Plus,
  ReceiptText,
  Save,
  Search,
  WalletCards,
  X,
} from "lucide-react";
import {
  fetchFinancialAccounts,
  fetchChartOfAccounts,
} from "../../features/accounts/accountsSlice";
import {
  createExpense,
  setExpenseField, resetExpenseDraft, setExpenseDraft,
} from "../../features/expenses/expensesSlice";
import { formatCurrency } from "../../utils/formatters";

const accentColor = "#ffcf83";



function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString();
}

const ExpenseMetric = CompactStatsCard;

export default function ExpensePage() {
  const dispatch = useDispatch();
  const { draft, submitting, error } = useSelector(
    (state) => state.expenses,
  );
  const { chartAccounts, financialAccounts } = useSelector(
    (state) => state.accounts,
  );
  const admin = useSelector(state => state.auth.user?.role) === "admin";
  const [selection,setSelection] = useState(null), [activeAction,setActiveAction] = useState(null), [status,setStatus] = useState("all");
  const [actionError,setActionError] = useState("");
  const editExpense = async id => {try{const r=await axiosClient.get(`/api/expenses/${id}`);dispatch(setExpenseDraft(r.data.data));setExpenseModalOpen(true);setActiveAction(null);setActionError("");}catch(e){setActionError(e.response?.data?.message || "Unable to load expense.");}};
  const [expenseModalOpen, setExpenseModalOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [sort, setSort] = useState("id:desc");
  const listing = useServerList("/api/expenses", { status, search: searchTerm, sort_by: sort.split(":")[0], sort_order: sort.split(":")[1] });
  const expenses = listing.rows;
  const filteredExpenses = listing.rows;

  const loading = listing.loading;
  const expenseAccounts = Array.isArray(chartAccounts)
    ? chartAccounts.filter((account) => account.account_type === "expense")
    : [];
  const accountOptions = Array.isArray(financialAccounts)
    ? financialAccounts
    : [];

  useEffect(() => {
    if (!expenseModalOpen) return;
    dispatch(fetchChartOfAccounts()); dispatch(fetchFinancialAccounts());
  }, [dispatch, expenseModalOpen]);

  const expenseStats = { totalAmount: listing.summary.total_amount || "0", currentMonthAmount: listing.summary.current_month || "0", largestExpense: listing.summary.largest_expense || "0" };

  const handleSubmit = async (event) => {
    event.preventDefault();
    const result = await dispatch(createExpense());
    listing.reload();
    if (!result?.error) {
      setExpenseModalOpen(false);
    }
  };

  return (
    <div className="space-y-6">
      <CompactPageHeader title="Expenses" subtitle="Operating costs and payment accounts" />

      <div className="stats-grid">
        <ExpenseMetric
          title="Total records"
          value={listing.summary.records || 0}
          helper="Saved expense entries"
          icon={ReceiptText}
          accent
        />
        <ExpenseMetric
          title="This month"
          value={formatCurrency(expenseStats.currentMonthAmount)}
          helper="Current month spend"
          icon={CalendarDays}
        />
        <ExpenseMetric
          title="Largest expense"
          value={formatCurrency(expenseStats.largestExpense)}
          helper="Highest single entry"
          icon={Banknote}
        />
        <ExpenseMetric
          title="Expense accounts"
          value={listing.summary.expense_account_count || 0}
          helper="Available categories"
          icon={FileText}
        />
      <ExpenseMetric title="Total Expenses" value={formatCurrency(expenseStats.totalAmount)} icon={WalletCards} />
      </div>

      <section className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
        <SearchToolbar value={searchTerm} onChange={setSearchTerm} placeholder="Search expense, date or reference..." count={listing.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id:desc","Latest first"],["id:asc","Oldest first"],["date:desc","Latest date"],["amount:desc","Highest amount"]]}><button type="button" className="primary-btn" onClick={() => {dispatch(resetExpenseDraft());setExpenseModalOpen(true);}}><Plus size={14} />Add Expense</button></SearchToolbar>
        <div className="filter-bar"><select aria-label="Expense status" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All statuses</option><option value="posted">Posted</option><option value="cancelled">Cancelled</option></select></div>
        {actionError && <p role="alert" className="list-feedback list-error">{actionError}</p>}
        <ListFeedback list={listing} />
        {listing.error || (loading && !filteredExpenses.length) ? null : filteredExpenses.length > 0 ? (
          <div className="">
            <ResponsiveTable><table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase tracking-[0.12em] text-slate-500">
                <tr>
                  <th className="px-5 py-4 font-semibold">No.</th>
                  <th className="px-5 py-4 font-semibold">Expense</th>
                  <th className="px-5 py-4 font-semibold">Date</th>
                  <th className="px-5 py-4 font-semibold">Reference</th>
                  <th className="px-5 py-4 text-right font-semibold">Amount</th>
                  <th>Status</th><th>Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredExpenses.map((expense, index) => (
                  <tr
                    key={expense.id || index}
                    className="bg-white transition hover:bg-slate-50/80"
                  >
                    <td className="px-5 py-4 align-middle text-slate-500">
                      <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-full border border-slate-200 bg-slate-50 px-2 text-xs font-semibold text-slate-600">
                        {(listing.pagination?.total_records ?? listing.rows.length) - listing.offset - index}
                      </span>
                    </td>
                    <td className="px-5 py-4 align-middle">
                      <div className="flex items-center gap-3">
                        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[#ffcf83] bg-[#ffcf83]/25 text-slate-950">
                          <ReceiptText size={16} />
                        </div>
                        <div className="min-w-0">
                          <p className="break-words font-bold text-slate-950">
                            {expense.description || "Expense entry"}
                          </p>
                          <p className="mt-1 text-xs font-medium text-slate-500">
                            Expense ID: {expense.id || "—"}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-4 align-middle text-slate-600">
                      <div className="flex items-center gap-2">
                        <CalendarDays size={15} className="text-slate-400" />
                        {formatDate(expense.expense_date)}
                      </div>
                    </td>
                    <td className="px-5 py-4 align-middle text-slate-600">
                      <span className="inline-flex rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-600">
                        {expense.reference_number || "—"}
                      </span>
                    </td>
                    <td className="px-5 py-4 text-right align-middle font-bold text-slate-950">
                      {formatCurrency(expense.amount)}
                    </td>
                    <td><span className={`status-badge ${expense.status === "cancelled" ? "status-due" : "status-good"}`}>{expense.status === "cancelled" ? "Cancelled" : "Posted"}</span></td>
                    <td><ActionMenu open={activeAction === expense.id} onClose={()=>setActiveAction(null)}><button type="button" className="secondary-btn" onClick={()=>setActiveAction(expense.id)}>Actions</button><div className="flex flex-col gap-1 p-2"><button type="button" className="secondary-btn" onClick={()=>{setSelection({id:expense.id});setActiveAction(null);}}>View Expense</button>{admin && <button type="button" className="secondary-btn" onClick={()=>{setSelection({id:expense.id,tab:"History"});setActiveAction(null);}}>View History</button>}{admin && expense.status !== "cancelled" && <><button type="button" className="secondary-btn" onClick={()=>editExpense(expense.id)}>Edit Expense</button><button type="button" className="secondary-btn text-rose-700" onClick={()=>{setSelection({id:expense.id,cancel:true});setActiveAction(null);}}>Cancel Expense</button></>}</div></ActionMenu></td>

                  </tr>
                ))}
              </tbody>
            </table></ResponsiveTable>
          </div>
        ) : (
          <div className="px-6 py-14 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/30 text-slate-950">
              <ReceiptText size={22} />
            </div>
            <h3 className="mt-4 text-base font-bold text-slate-950">
              {expenses.length ? "No matching expenses found" : "No expenses found"}
            </h3>
            <p className="mt-2 text-sm text-slate-500">
              {expenses.length
                ? "Try another description, date, reference number, or amount."
                : "Record your first operating expense to see it here."}
            </p>
            {expenses.length ? (
              <button
                type="button"
                className="mt-5 inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50"
                onClick={() => setSearchTerm("")}
              >
                <X size={16} />
                Clear Search
              </button>
            ) : null}
          </div>
        )}
      <Pagination pagination={listing.pagination} onPageChange={listing.setPage} loading={listing.loading} />
      </section>

      {selection && <ExpenseDetailsModal key={`${selection.id}-${selection.tab}-${selection.cancel}`} selection={selection} admin={admin} onClose={()=>setSelection(null)} onSaved={listing.reload} />}
      {expenseModalOpen ? (
        <ModalFrame label="Add expense" onClose={() => setExpenseModalOpen(false)}>
          <form
            className="relative flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
            onSubmit={handleSubmit}
            role="dialog"
            aria-modal="true"
            aria-labelledby="expense-modal-title"
          >
            <div
              className="h-1.5 w-full"
              style={{ backgroundColor: accentColor }}
            />
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-5">
              <div className="flex items-start gap-3">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/30 text-slate-950">
                  <Plus size={20} />
                </div>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
                    Expense Entry
                  </p>
                  <h2
                    id="expense-modal-title"
                    className="mt-1 text-xl font-bold text-slate-950"
                  >
                    {draft.id ? "Edit Expense" : "Add Expense"}
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">
                    Enter expense details and post them to accounting.
                  </p>
                </div>
              </div>
              <button
                type="button"
                className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-500 transition hover:border-slate-300 hover:text-slate-950"
                onClick={() => setExpenseModalOpen(false)}
                disabled={submitting}
              >
                <X size={18} />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-6">
              <div className="space-y-4">
                {error ? (
                  <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-700">
                    {error}
                  </div>
                ) : null}

                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
                      Expense Date
                    </label>
                    <input
                      className="focus:border-[#ffcf83] focus:ring-[#ffcf83]/30"
                      type="date"
                      value={draft.expense_date}
                      onChange={(e) =>
                        dispatch(
                          setExpenseField({
                            field: "expense_date",
                            value: e.target.value,
                          }),
                        )
                      }
                    />
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
                      Amount
                    </label>
                    <input
                      className="focus:border-[#ffcf83] focus:ring-[#ffcf83]/30"
                      value={draft.amount}
                      onChange={(e) =>
                        dispatch(
                          setExpenseField({
                            field: "amount",
                            value: e.target.value,
                          }),
                        )
                      }
                    />
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
                      Expense Account
                    </label>
                    <select
                      className="focus:border-[#ffcf83] focus:ring-[#ffcf83]/30"
                      value={draft.expense_category_account_id}
                      onChange={(e) =>
                        dispatch(
                          setExpenseField({
                            field: "expense_category_account_id",
                            value: e.target.value,
                          }),
                        )
                      }
                    >
                      <option value="">Select expense account</option>
                      {expenseAccounts.map((account) => (
                        <option key={account.id} value={account.id}>
                          {account.account_name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
                      Paid From
                    </label>
                    <select
                      className="focus:border-[#ffcf83] focus:ring-[#ffcf83]/30"
                      value={draft.paid_from_account_id}
                      onChange={(e) =>
                        dispatch(
                          setExpenseField({
                            field: "paid_from_account_id",
                            value: e.target.value,
                          }),
                        )
                      }
                    >
                      <option value="">Select financial account</option>
                      {accountOptions.map((account) => (
                        <option key={account.id} value={account.id}>
                          {account.account_name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
                    Description
                  </label>
                  <textarea
                    className="min-h-32 focus:border-[#ffcf83] focus:ring-[#ffcf83]/30"
                    value={draft.description}
                    onChange={(e) =>
                      dispatch(
                        setExpenseField({
                          field: "description",
                          value: e.target.value,
                        }),
                      )
                    }
                  />
                </div>
                <div><label className="label">Notes (optional)<textarea rows={2} value={draft.notes || ""} onChange={e=>dispatch(setExpenseField({field:"notes",value:e.target.value}))} /></label></div>
              </div>
            </div>

            <div className="flex flex-col gap-2 border-t border-slate-200 bg-slate-50 px-6 py-4 sm:flex-row sm:justify-end">
              <button
                type="button"
                className="secondary-btn"
                onClick={() => setExpenseModalOpen(false)}
                disabled={submitting}
              >
                Cancel
              </button>
              <button
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-slate-950 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
                type="submit"
                disabled={submitting}
              >
                {submitting ? (
                  <span className="h-4 w-4 animate-spin rounded-full border-b-2 border-white" />
                ) : (
                  <Save size={16} />
                )}
                {submitting ? "Saving Expense..." : "Save Expense"}
              </button>
            </div>
          </form>
        </ModalFrame>
      ) : null}
    </div>
  );
}
