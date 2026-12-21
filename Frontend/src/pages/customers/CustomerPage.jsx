import ModalFrame from "../../components/common/ModalFrame";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import ActionMenu from "../../components/ActionMenu";
import { useEffect, useState, useRef } from "react";
import { useDispatch, useSelector } from "react-redux";
import {
  AlertCircle,
  BadgeDollarSign,
  ChevronDown,
  Eye,
  Mail,
  MapPin,
  Pencil,
  Phone,
  Plus,
  RotateCcw,
  Save,
  Search,
  Trash2,
  UserRound,
  UsersRound,
  X,
} from "lucide-react";
import {
  createCustomer,
  deleteCustomer,
  editCustomer,
  resetCustomerDraft,
  restoreCustomer,
  setCustomerDraftField,
  updateCustomer,
} from "../../features/customers/customersSlice";
import { formatCurrency } from "../../utils/formatters";

const accentColor = "#ffcf83";

const CustomerMetric = CompactStatsCard;

function DetailBlock({ label, value, wide = false }) {
  return (
    <div className={`rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 ${wide ? "sm:col-span-2" : ""}`}>
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">{label}</p>
      <p className="mt-1 break-words text-sm font-semibold leading-6 text-slate-950">{value}</p>
    </div>
  );
}

export default function CustomerPage() {
  const dispatch = useDispatch();
  const { draft, editingId, submitting, error } = useSelector((state) => state.customers);
  const [activeActionItem, setActiveActionItem] = useState(null);
  const [selectedCustomer, setSelectedCustomer] = useState(null);
  const [isCustomerModalOpen, setIsCustomerModalOpen] = useState(false);
  const [undoItemId, setUndoItemId] = useState(null);
  const [errors, setErrors] = useState({});
  const [searchTerm, setSearchTerm] = useState("");
  const undoTimerRef = useRef(null);

  const [sort, setSort] = useState("id:desc");
  const listing = useServerList("/api/customers", { search: searchTerm, sort_by: sort.split(":")[0], sort_order: sort.split(":")[1] });
  const customers = listing.rows;
  const filteredCustomers = customers;


  const customerStats = { totalCustomers: listing.summary.records || 0, customersWithBalance: listing.summary.with_balance || 0, customersWithEmail: listing.summary.with_email || 0, totalBalance: Number(listing.summary.balance || 0) };

  const clearUndo = () => {
    if (undoTimerRef.current) {
      clearTimeout(undoTimerRef.current);
      undoTimerRef.current = null;
    }
    setUndoItemId(null);
  };

  useEffect(() => () => clearTimeout(undoTimerRef.current), []);

  const validate = () => {
    const newErrors = {};
    const requiredFields = ["full_name", "phone", "email", "address", "opening_balance"];

    requiredFields.forEach((field) => {
      if (!draft[field] || draft[field].toString().trim() === "") {
        newErrors[field] = "This field is required";
      }
    });

    if (draft.phone && !/^\d{11}$/.test(draft.phone)) {
      newErrors.phone = "Phone must be exactly 11 digits";
    }

    if (draft.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(draft.email)) {
      newErrors.email = "Invalid email format";
    }

    if (draft.opening_balance && isNaN(draft.opening_balance)) {
      newErrors.opening_balance = "Opening balance must be a number";
    }

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleOpenCreateModal = () => {
    dispatch(resetCustomerDraft());
    setErrors({});
    setActiveActionItem(null);
    clearUndo();
    setIsCustomerModalOpen(true);
  };

  const handleCloseCustomerModal = () => {
    dispatch(resetCustomerDraft());
    setErrors({});
    setActiveActionItem(null);
    setIsCustomerModalOpen(false);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!validate()) return;

    if (editingId) {
      const resultAction = await dispatch(updateCustomer());
      if (updateCustomer.fulfilled.match(resultAction)) {
        listing.reload();
        setIsCustomerModalOpen(false);
        setErrors({});
      }
    } else {
      const resultAction = await dispatch(createCustomer());
      if (createCustomer.fulfilled.match(resultAction)) {
        listing.reload();
        setIsCustomerModalOpen(false);
        setErrors({});
      }
    }
  };

  const handleFieldChange = (field, value) => {
    dispatch(setCustomerDraftField({ field, value }));
    if (errors[field]) {
      setErrors({ ...errors, [field]: "" });
    }
  };

  const handleEdit = (customer) => {
    dispatch(editCustomer(customer));
    setActiveActionItem(null);
    setErrors({});
    clearUndo();
    setIsCustomerModalOpen(true);
  };

  const handleView = (customer) => {
    setSelectedCustomer(customer);
    setActiveActionItem(null);
    clearUndo();
  };

  const handleCloseView = () => {
    setSelectedCustomer(null);
  };

  const handleDelete = async (customer) => {
    const confirmed = window.confirm(
      `Delete "${customer.full_name}"? This action can be undone for 5 seconds.`,
    );
    if (!confirmed) {
      return;
    }

    const resultAction = await dispatch(deleteCustomer(customer.id));
    if (deleteCustomer.fulfilled.match(resultAction)) {
      listing.reload();
      if (activeActionItem === customer.id) {
        setActiveActionItem(null);
      }
      if (editingId === customer.id) {
        setIsCustomerModalOpen(false);
      }
      clearUndo();
      setUndoItemId(customer.id);
      undoTimerRef.current = setTimeout(() => {
        clearUndo();
      }, 5000);
    }
  };

  const handleUndo = async () => {
    if (!undoItemId) {
      return;
    }

    const resultAction = await dispatch(restoreCustomer(undoItemId));
    clearUndo();

    if (restoreCustomer.fulfilled.match(resultAction)) {
      listing.reload();
    }
  };

  const handleCancelEdit = () => {
    dispatch(resetCustomerDraft());
    setActiveActionItem(null);
    setErrors({});
    setIsCustomerModalOpen(false);
    clearUndo();
  };

  const inputFields = [
    ["full_name", "Full Name", "text", "Enter full name"],
    ["phone", "Phone", "tel", "11 digits phone number (e.g., 01234567890)"],
    ["email", "Email", "email", "example@email.com"],
    ["address", "Address", "textarea", "Enter full address"],
    ["opening_balance", "Opening Balance", "number", "Enter opening balance amount"],
  ];

  return (
    <div className="space-y-6">
      <CompactPageHeader title="Customers" subtitle="Contacts and receivables" />

      <section className="stats-grid">
        <CustomerMetric title="Total Customers" value={customerStats.totalCustomers} helper="Registered customer records" icon={UsersRound} accent />
        <CustomerMetric title="Balance Due" value={formatCurrency(customerStats.totalBalance)} helper="Total customer balance" icon={BadgeDollarSign} />
        <CustomerMetric title="With Balance" value={customerStats.customersWithBalance} helper="Customers with pending amount" icon={AlertCircle} accent />
        <CustomerMetric title="Email Records" value={customerStats.customersWithEmail} helper="Customers with email saved" icon={Mail} />
      </section>

      {undoItemId ? (
        <section className="rounded-2xl border border-amber-200 bg-amber-50 p-4 shadow-sm">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-amber-700 shadow-sm">
                <RotateCcw size={18} />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">Customer deleted</p>
                <p className="text-sm text-slate-600">You can undo this action within 5 seconds.</p>
              </div>
            </div>
            <div className="flex gap-2">
              <button type="button" className="secondary-btn" onClick={handleUndo}>
                Undo
              </button>
              <button type="button" className="secondary-btn" onClick={clearUndo}>
                Dismiss
              </button>
            </div>
          </div>
        </section>
      ) : null}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <SearchToolbar value={searchTerm} onChange={value => { setSearchTerm(value); setActiveActionItem(null); }} placeholder="Search customers, phone, email..." count={listing.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id:desc","Latest first"],["id:asc","Oldest first"],["name:asc","Name A-Z"],["balance:desc","Highest balance"]]}>
          <button type="button" className="primary-btn" onClick={handleOpenCreateModal}><Plus size={14} />Add Customer</button>
        </SearchToolbar>
        <ListFeedback list={listing} />
        {listing.error || (listing.loading && !filteredCustomers.length) ? null : filteredCustomers.length ? (
          <div className="">
            <ResponsiveTable><table className="person-table">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase tracking-[0.12em] text-slate-500">
                <tr>
                  <th className="w-[82px] px-5 py-3 font-semibold">No.</th>
                  <th className="w-[120px] px-5 py-3 font-semibold">Customer ID</th>
                  <th className="px-5 py-3 font-semibold">Customer</th>
                  <th className="px-5 py-3 font-semibold">Phone</th>
                  <th className="px-5 py-3 font-semibold">Email</th>
                  <th className="px-5 py-3 text-right font-semibold">Opening Balance</th>
                  <th className="w-[130px] px-5 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {filteredCustomers.map((customer, index) => {
                  const currentBalance = customer.current_balance ?? customer.opening_balance;
                  const hasBalance = Number(currentBalance || 0) > 0;

                  return (
                    <tr key={customer.id || index} className="group transition hover:bg-[#ffcf83]/[0.08]">
                      <td className="px-5 py-4 align-middle">
                        <span className="inline-flex h-8 min-w-8 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-2 text-xs font-bold tabular-nums text-slate-600 group-hover:border-[#ffcf83]/70 group-hover:bg-white">
                          #{(listing.pagination?.total_records ?? listing.rows.length) - listing.offset - index}
                        </span>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <span className="inline-flex rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-bold tabular-nums text-slate-700 shadow-sm">
                          {customer.id}
                        </span>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <div className="">
                          <button
                            type="button"
                            className="cell-name text-left font-semibold text-slate-950" title={customer.full_name}
                            onClick={() => handleView(customer)}
                          >
                            {customer.full_name}
                          </button>
                          <div className="mt-1.5 flex max-w-[360px] items-center gap-1.5 text-xs font-medium text-slate-500">
                            <MapPin size={13} className="shrink-0 text-slate-400" />
                            <span className="truncate">{customer.address || "No address"}</span>
                          </div>
                        </div>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <div className="contact-cell">
                          <Phone size={14} className="text-slate-400" />
                          <span className="tabular-nums">{customer.phone || "-"}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <div className="flex max-w-[270px] items-center gap-2 font-medium text-slate-700">
                          <Mail size={14} className="shrink-0 text-slate-400" />
                          <span className="truncate">{customer.email || "-"}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4 text-right align-middle">
                        <div
                          className="balance-cell"
                        >
                          <span className="font-semibold tabular-nums">{formatCurrency(currentBalance)}</span>
                          <span className="mt-0.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500">
                            {hasBalance ? "Due" : "Clear"}
                          </span>
                        </div>
                      </td>
                      <td className="px-5 py-4 text-right align-middle">
                        <ActionMenu open={activeActionItem === customer.id} onClose={() => setActiveActionItem(null)}>
                          <button
                            type="button"
                            className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm transition hover:border-slate-300 hover:bg-slate-50"
                            onClick={() => setActiveActionItem(activeActionItem === customer.id ? null : customer.id)}
                          >
                            Actions
                            <ChevronDown size={15} />
                          </button>

                          {activeActionItem === customer.id ? (
                            <div className="bg-white">
                              <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3 py-2">
                                <span className="text-sm font-semibold text-slate-700">Quick actions</span>
                                <button
                                  type="button"
                                  className="rounded-lg p-1 text-slate-500 hover:bg-white hover:text-slate-900"
                                  onClick={() => setActiveActionItem(null)}
                                  aria-label="Close actions"
                                >
                                  <X size={15} />
                                </button>
                              </div>
                              <div className="flex flex-col gap-1 p-2">
                                <button
                                  type="button"
                                  className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                  onClick={() => handleView(customer)}
                                >
                                  <Eye size={16} />
                                  View
                                </button>
                                <button
                                  type="button"
                                  className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                  onClick={() => handleEdit(customer)}
                                >
                                  <Pencil size={16} />
                                  Update
                                </button>
                                <button
                                  type="button"
                                  className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-red-600 transition hover:bg-red-50"
                                  onClick={() => handleDelete(customer)}
                                >
                                  <Trash2 size={16} />
                                  Delete
                                </button>
                              </div>
                            </div>
                          ) : null}
                        </ActionMenu>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table></ResponsiveTable>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/25 text-slate-950">
              <UserRound size={26} />
            </div>
            <h3 className="text-base font-semibold text-slate-950">
              {customers.length ? "No matching customers found" : "No customers found"}
            </h3>
            <p className="mt-2 max-w-md text-sm leading-6 text-slate-500">
              {customers.length
                ? "Try another name, phone number, email, address, or balance."
                : "Create your first customer record from the add customer modal to start managing balances and ledgers."}
            </p>
            {customers.length ? (
              <button
                type="button"
                className="mt-5 inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50"
                onClick={() => {
                  setSearchTerm("");
                  setActiveActionItem(null);
                }}
              >
                <X size={16} />
                Clear Search
              </button>
            ) : null}
          </div>
        )}
      <Pagination pagination={listing.pagination} onPageChange={listing.setPage} loading={listing.loading} />
      </section>

      {isCustomerModalOpen ? (
        <ModalFrame label="Add or edit customer" onClose={handleCloseCustomerModal}>
          <div className="max-h-[92vh] w-full max-w-2xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 w-full" style={{ backgroundColor: accentColor }} />
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-5">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">
                  {editingId ? "Update Customer" : "New Customer"}
                </p>
                <h3 className="mt-2 text-xl font-bold tracking-tight text-slate-950">
                  {editingId ? "Edit Customer Record" : "Create Customer"}
                </h3>
                <p className="mt-1 text-sm text-slate-500">
                  {editingId
                    ? "Update customer details without changing the existing workflow."
                    : "Enter customer details and save the record to the master directory."}
                </p>
              </div>
              <button
                type="button"
                className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-950"
                onClick={handleCloseCustomerModal}
                aria-label="Close customer form"
              >
                <X size={18} />
              </button>
            </div>

            <div className="max-h-[calc(92vh-118px)] overflow-y-auto p-6">
              {error ? (
                <div className="mb-4 flex items-start gap-2 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-700">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <p>{error}</p>
                </div>
              ) : null}

              <form className="space-y-4" onSubmit={handleSubmit}>
                <div className="grid gap-4 sm:grid-cols-2">
                  {inputFields.map(([field, label, type, placeholder]) => (
                    <div key={field} className={type === "textarea" ? "sm:col-span-2" : ""}>
                      <label className="label" htmlFor={`customer-${field}`}>{label}</label>
                      {type === "textarea" ? (
                        <textarea
                          id={`customer-${field}`}
                          aria-invalid={Boolean(errors[field])}
                          value={draft[field] ?? ""}
                          onChange={(e) => handleFieldChange(field, e.target.value)}
                          placeholder={placeholder}
                          rows="3"
                          className={`mt-1.5 border px-3 py-2.5 shadow-sm ${
                            errors[field]
                              ? "border-red-300 focus:border-red-500 focus:ring-red-100"
                              : "border-slate-300 focus:border-slate-500 focus:ring-slate-200"
                          }`}
                        />
                      ) : (
                        <input
                          id={`customer-${field}`}
                          aria-invalid={Boolean(errors[field])}
                          type={type}
                          step={type === "number" ? "0.01" : undefined}
                          min={type === "number" ? "0" : undefined}
                          value={draft[field] ?? ""}
                          onChange={(e) => handleFieldChange(field, e.target.value)}
                          placeholder={placeholder}
                          className={`mt-1.5 border px-3 py-2.5 shadow-sm ${
                            errors[field]
                              ? "border-red-300 focus:border-red-500 focus:ring-red-100"
                              : "border-slate-300 focus:border-slate-500 focus:ring-slate-200"
                          }`}
                        />
                      )}
                      {errors[field] ? <p className="mt-1.5 text-sm font-medium text-red-500">{errors[field]}</p> : null}
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap justify-end gap-3 border-t border-slate-200 pt-5">
                  <button className="secondary-btn" type="button" onClick={handleCloseCustomerModal}>
                    Cancel
                  </button>
                  <button className="secondary-btn" type="button" onClick={() => dispatch(resetCustomerDraft())}>
                    Reset
                  </button>
                  {editingId ? (
                    <button className="secondary-btn" type="button" onClick={handleCancelEdit}>
                      Cancel Edit
                    </button>
                  ) : null}
                  <button className="primary-btn inline-flex items-center gap-2" type="submit" disabled={submitting}>
                    <Save size={16} />
                    {editingId ? "Update Customer" : "Save Customer"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </ModalFrame>
      ) : null}

      {selectedCustomer ? (
        <ModalFrame label="Customer details" onClose={handleCloseView}>
          <div className="w-full max-w-2xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 w-full" style={{ backgroundColor: accentColor }} />
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-5">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Customer Details</p>
                <h3 className="mt-2 text-xl font-bold tracking-tight text-slate-950">{selectedCustomer.full_name}</h3>
                <p className="mt-1 text-sm text-slate-500">Complete customer information and current balance due.</p>
              </div>
              <button
                type="button"
                className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-950"
                onClick={handleCloseView}
                aria-label="Close customer details"
              >
                <X size={18} />
              </button>
            </div>

            <div className="grid gap-4 p-6 sm:grid-cols-2">
              <DetailBlock label="Customer ID" value={selectedCustomer.id} />
              <DetailBlock label="Name" value={selectedCustomer.full_name || "-"} />
              <DetailBlock label="Phone" value={selectedCustomer.phone || "-"} />
              <DetailBlock label="Email" value={selectedCustomer.email || "-"} />
              <DetailBlock label="Opening Balance" value={formatCurrency(selectedCustomer.opening_balance)} />
              <DetailBlock label="Balance Due" value={formatCurrency(selectedCustomer.current_balance ?? selectedCustomer.opening_balance)} />
              <DetailBlock label="Address" value={selectedCustomer.address || "-"} wide />
            </div>
          </div>
        </ModalFrame>
      ) : null}
    </div>
  );
}
