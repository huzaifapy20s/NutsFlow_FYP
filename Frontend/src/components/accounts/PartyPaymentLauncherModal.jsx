import { useEffect, useState } from "react";
import { UsersRound, Truck } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import ModalFrame from "../common/ModalFrame";
import { formatCurrency } from "../../utils/formatters";

export default function PartyPaymentLauncherModal({ kind, onSelectParty, onClose }) {
  const [parties, setParties] = useState([]);
  const [partyId, setPartyId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const isCustomer = kind === "customer";
  const title = isCustomer ? "Receive Payment — Select Customer" : "Make Payment — Select Supplier";

  useEffect(() => {
    let live = true;
    axiosClient
      .get(isCustomer ? "/api/customers" : "/api/suppliers", { params: { lookup: true } })
      .then((res) => {
        if (live) setParties((res.data?.data || []).filter((p) => p.is_active));
      })
      .catch((err) => {
        if (live) setError(err.response?.data?.message || "Unable to load accounts.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [isCustomer]);

  const handleContinue = (event) => {
    event.preventDefault();
    if (!partyId) return;
    onSelectParty(Number(partyId));
  };

  return (
    <ModalFrame label={title} onClose={onClose}>
      <div className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="h-1.5 bg-[#ffcf83]" />
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-800">
              {isCustomer ? <UsersRound size={17} /> : <Truck size={17} />}
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-950">
                {isCustomer ? "Receive Payment" : "Make Payment"}
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Choose a {isCustomer ? "customer" : "supplier"} to open invoice payment allocation.
              </p>
            </div>
          </div>
          <button type="button" className="secondary-btn" onClick={onClose}>
            Close
          </button>
        </header>

        <form onSubmit={handleContinue} className="space-y-4 px-5 py-4">
          {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}
          <label className="label">
            {isCustomer ? "Customer" : "Supplier"}
            <select
              required
              disabled={loading}
              value={partyId}
              onChange={(e) => setPartyId(e.target.value)}
            >
              <option value="">
                {loading ? "Loading..." : `Select ${isCustomer ? "customer" : "supplier"}`}
              </option>
              {parties.map((p) => (
                <option key={p.id} value={p.id}>
                  {isCustomer ? p.full_name : p.supplier_name} — Balance:{" "}
                  {formatCurrency(p.current_balance ?? p.opening_balance)}
                </option>
              ))}
            </select>
          </label>
          <div className="flex justify-end gap-2 border-t border-slate-200 pt-3">
            <button type="button" className="secondary-btn" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="primary-btn" disabled={!partyId || loading}>
              Continue to Payment
            </button>
          </div>
        </form>
      </div>
    </ModalFrame>
  );
}
