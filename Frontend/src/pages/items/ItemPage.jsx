import ModalFrame from "../../components/common/ModalFrame";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import SkuText from "../../components/common/SkuText";
import { stockSummary, averageCostDisplay } from "../../utils/presentation";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import VariantForm from "../../components/VariantForm";
import VariantFilters from "../../components/VariantFilters";


import { stockDisplay } from "../../utils/uom";
import ActionMenu from "../../components/ActionMenu";
import { Fragment, useEffect, useState, useRef } from "react";
import { useDispatch, useSelector } from "react-redux";
import { Link, useLocation } from "react-router-dom";
import {
  AlertTriangle,
  Boxes,
  ChevronDown,
  Eye,
  PackagePlus,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Tags,
  Trash2,
  Warehouse,
  X,
} from "lucide-react";
import {
  deleteItem,
  editItem,
  resetItemDraft,
  restoreItem,
} from "../../features/items/itemsSlice";
import { formatCurrency, formatRate } from "../../utils/formatters";

const accentColor = "#ffcf83";

const InventoryMetric = CompactStatsCard;

function StockStatus({ stock, threshold }) {
  const quantity = Number(stock || 0), low = quantity <= Number(threshold || 0);
  return <span className={`status-badge ${low ? "status-due" : "status-good"}`}>{quantity <= 0 ? "Out of stock" : low ? "Low" : "Available"}</span>;
}

function DetailBlock({ label, value }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">{label}</p>
      <p className="mt-1 text-sm font-semibold text-slate-950">{value}</p>
    </div>
  );
}

export default function ItemPage() {
  const dispatch = useDispatch();
  const location = useLocation();
  const { draft, editingId } = useSelector((state) => state.items);
  const [activeActionItem, setActiveActionItem] = useState(null);
  const [selectedItem, setSelectedItem] = useState(null);
  const [isItemModalOpen, setIsItemModalOpen] = useState(false);
  const [undoItemId, setUndoItemId] = useState(null);
  const [searchTerm, setSearchTerm] = useState(() => new URLSearchParams(location.search).get("search") || "");
  const undoTimerRef = useRef(null);

  const admin = useSelector(state => state.auth.user?.role) === "admin";
  const [filters, setFilters] = useState(() => ({ parent_product_id: new URLSearchParams(location.search).get("parent_product_id") || "", status: new URLSearchParams(location.search).get("status") || "active" }));
  const [grouped, setGrouped] = useState(false);
  const [sort, setSort] = useState("id:asc");
  const listing = useServerList("/api/items", { ...filters, search: searchTerm, sort_by: grouped ? "parent" : sort.split(":")[0], sort_order: grouped ? "asc" : sort.split(":")[1] });
  const safeItems = listing.rows;
  const filteredItems = listing.rows;
  const reloadItems = listing.reload;

  const totalStock = stockSummary(listing.summary.stock_by_unit);
  const totalInventoryValue = listing.summary.inventory_value || "0";
  const lowStockCount = listing.summary.low_stock_count || 0;
  const categoryCount = listing.summary.category_count || 0;
  const movementList = useServerList(selectedItem ? `/api/items/${selectedItem.id}/movements` : null, {}, { enabled: Boolean(selectedItem) });
  const movements = movementList.rows;
  const movementError = movementList.error;

  const clearUndo = () => {
    if (undoTimerRef.current) {
      clearTimeout(undoTimerRef.current);
      undoTimerRef.current = null;
    }
    setUndoItemId(null);
  };

  useEffect(() => () => clearTimeout(undoTimerRef.current), []);
  useEffect(() => {
    const onVisible = () => { if (document.visibilityState === "visible") reloadItems(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [reloadItems]);

  const handleOpenCreateModal = () => {
    dispatch(resetItemDraft());
    setActiveActionItem(null);
    clearUndo();
    setIsItemModalOpen(true);
  };

  const handleCloseItemModal = () => {
    dispatch(resetItemDraft());
    setActiveActionItem(null);
    setIsItemModalOpen(false);
  };

  const handleEdit = (item) => {
    dispatch(editItem(item));
    setActiveActionItem(null);
    clearUndo();
    setIsItemModalOpen(true);
  };

  const handleView = item => {
    setSelectedItem(item); setActiveActionItem(null); clearUndo();
  };

  const handleCloseView = () => {
    setSelectedItem(null);
  };

  const handleDelete = async (item) => {
    const confirmed = window.confirm(
      `Delete "${item.item_name}"? This action can be undone for 5 seconds.`,
    );
    if (!confirmed) {
      return;
    }

    const resultAction = await dispatch(deleteItem(item.id));
    if (deleteItem.fulfilled.match(resultAction)) {
      listing.reload();
      if (activeActionItem === item.id) {
        setActiveActionItem(null);
      }
      if (editingId === item.id) {
        setIsItemModalOpen(false);
      }
      clearUndo();
      setUndoItemId(item.id);
      undoTimerRef.current = setTimeout(() => {
        clearUndo();
      }, 5000);
    }
  };

  const handleUndo = async () => {
    if (!undoItemId) {
      return;
    }

    const resultAction = await dispatch(restoreItem(undoItemId));
    clearUndo();

    if (restoreItem.fulfilled.match(resultAction)) {
      listing.reload();
    }
  };

  return (
    <div className="space-y-6">
      <CompactPageHeader title="Items" subtitle="Variants, pricing and stock" />

      <section className="stats-grid">
        <InventoryMetric title="Total Items" value={listing.summary.records || 0} helper="Active product records" icon={Boxes} accent />
        <InventoryMetric title="Current Stock" value={totalStock} helper="Units available in inventory" icon={Warehouse} />
        <InventoryMetric title="Categories" value={categoryCount} helper="Product groups in use" icon={Tags} />
        <InventoryMetric title="Low Stock" value={lowStockCount} helper="Items at or below threshold" icon={AlertTriangle} accent />
        <InventoryMetric title="Inventory Value" value={formatCurrency(totalInventoryValue)} icon={Warehouse} />
      </section>

      {undoItemId ? (
        <section className="rounded-2xl border border-amber-200 bg-amber-50 p-4 shadow-sm">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-amber-700 shadow-sm">
                <RotateCcw size={18} />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">Item deleted</p>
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
        <SearchToolbar value={searchTerm} onChange={value => { setSearchTerm(value); setActiveActionItem(null); }} placeholder="Search item, SKU, variety or grade..." count={listing.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id:asc","Record order"],["name:asc","Name A-Z"],["sku:asc","SKU A-Z"],["stock:desc","Highest stock"]]}>
          <Link to="/catalog" className="secondary-btn">Catalog</Link><button type="button" className="primary-btn" disabled={!admin} onClick={handleOpenCreateModal}><Plus size={14} />Add Item</button>
        </SearchToolbar>
        <div className="filter-bar"><VariantFilters value={filters} onChange={setFilters} inventory /><label className="flex items-center gap-2"><input type="checkbox" checked={grouped} onChange={event => setGrouped(event.target.checked)} />Group by parent product</label></div>
        <ListFeedback list={listing} />
        {listing.error || (listing.loading && !filteredItems.length) ? null : filteredItems.length ? (
          <div className="">
            <ResponsiveTable><table className="inventory-table">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase tracking-[0.12em] text-slate-500">
                <tr>
                  <th className="w-[95px] px-5 py-3 font-semibold">No.</th>
                  <th className="px-5 py-3 font-semibold">Item</th>
                  <th className="px-5 py-3 font-semibold">Category</th>
                  <th className="px-5 py-3 font-semibold">Stock</th>
                  <th className="px-5 py-3 text-right font-semibold">Avg. Cost</th>
                  <th className="px-5 py-3 text-right font-semibold">Sale Price</th>
                  <th className="w-[130px] px-5 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {filteredItems.map((item, index) => (
                  <Fragment key={item.id}>
                  {grouped && (index === 0 || filteredItems[index - 1].parent_product_id !== item.parent_product_id) && <tr className="bg-amber-50/60"><td colSpan={7} className="px-5 py-3 font-semibold">{item.parent_product_name || item.item_name}<span className="ml-3 text-xs font-normal text-slate-500">{stockSummary(listing.summary.parent_stock?.[item.parent_product_id])}</span></td></tr>}
                  <tr key={item.id || index} className="group transition hover:bg-[#ffcf83]/[0.08]">
                    <td className="px-5 py-4 align-middle">
                      <span className="inline-flex h-8 min-w-8 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-2 text-xs font-bold tabular-nums text-slate-600 group-hover:border-[#ffcf83]/70 group-hover:bg-white">
                        #{listing.offset + index + 1}
                      </span>
                    </td>
                    <td className="px-5 py-4 align-middle">
                      <div className="">
                        <button
                          type="button"
                          className="cell-name text-left font-semibold text-slate-950" title={item.item_name}
                          onClick={() => handleView(item)}
                        >
                          {item.item_name}
                        </button>
                        <SkuText value={item.sku} /><span className="sr-only">{item.variety_name || "Unspecified variety"}; {item.grade_name || "Unspecified grade"}</span>
                      </div>
                    </td>
                    <td className="px-5 py-4 align-middle">
                      <p className="font-medium text-slate-700">{item.category || "Uncategorised"}</p>
                      <p className="mt-1 text-xs text-slate-400">{item.parent_product_name} &middot; {item.is_sellable ? "Active" : "Unavailable"}</p>
                    </td>
                    <td className="px-5 py-4 align-middle">
                      <div className="space-y-1.5">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold tabular-nums text-slate-950">{stockDisplay(item.stock_quantity, item.unit)}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <StockStatus stock={item.stock_quantity} threshold={item.low_stock_threshold} />
                          <span className="text-xs text-slate-400">Limit {stockDisplay(item.low_stock_threshold, item.unit)}</span>
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-4 text-right align-middle font-semibold tabular-nums text-slate-700">
                      {averageCostDisplay(item)}
                    </td>
                    <td className="px-5 py-4 text-right align-middle font-semibold tabular-nums text-slate-950">
                      {formatRate(item.sale_price, item.sale_pricing_unit)}
                    </td>
                    <td className="px-5 py-4 text-right align-middle">
                      <ActionMenu open={activeActionItem === item.id} onClose={() => setActiveActionItem(null)}>
                        <button
                          type="button"
                          className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm transition hover:border-slate-300 hover:bg-slate-50"
                          onClick={() => setActiveActionItem(activeActionItem === item.id ? null : item.id)}
                        >
                          Actions
                          <ChevronDown size={15} />
                        </button>

                        {activeActionItem === item.id ? (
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
                                onClick={() => handleView(item)}
                              >
                                <Eye size={16} />
                                View
                              </button>
                              <button
                                type="button"
                                className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                disabled={!admin}
                                onClick={() => handleEdit(item)}
                              >
                                <Pencil size={16} />
                                Update
                              </button>
                              <button
                                type="button"
                                className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-red-600 transition hover:bg-red-50"
                                disabled={!admin}
                                onClick={() => handleDelete(item)}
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
                  </Fragment>
                ))}
              </tbody>
            </table></ResponsiveTable>
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/25 text-slate-950">
              <PackagePlus size={26} />
            </div>
            <h3 className="text-base font-semibold text-slate-950">
              {safeItems.length ? "No matching items found" : "No items found"}
            </h3>
            <p className="mt-2 max-w-md text-sm leading-6 text-slate-500">
              {safeItems.length
                ? "Try another item name, SKU, category, unit, or price."
                : "Create your first product record from the add item modal to start managing stock and pricing."}
            </p>
            {safeItems.length ? (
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

      {isItemModalOpen ? (
        <ModalFrame label="Add or edit variant" onClose={handleCloseItemModal}>
          <div className="max-h-[92vh] w-full max-w-3xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 w-full" style={{ backgroundColor: accentColor }} />
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-5">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">
                  {editingId ? "Update Item" : "New Item"}
                </p>
                <h3 className="mt-2 text-xl font-bold tracking-tight text-slate-950">
                  {editingId ? "Edit Item Record" : "Create Item"}
                </h3>
                <p className="mt-1 text-sm text-slate-500">
                  {editingId
                    ? "Update item details without changing the existing inventory workflow."
                    : "Enter product details and save the record to the item catalogue."}
                </p>
              </div>
              <button
                type="button"
                className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-950"
                onClick={handleCloseItemModal}
                aria-label="Close item form"
              >
                <X size={18} />
              </button>
            </div>

            <div className="max-h-[calc(92vh-118px)] overflow-y-auto p-6">
              <VariantForm key={editingId || "new"} item={editingId ? draft : undefined}
                onCancel={handleCloseItemModal} onSaved={() => { listing.reload(); handleCloseItemModal(); }} />
            </div>
          </div>
        </ModalFrame>
      ) : null}

      {selectedItem ? (
        <ModalFrame label="Variant details" onClose={handleCloseView}>
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 w-full" style={{ backgroundColor: accentColor }} />
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-5">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Item Details</p>
                <h3 className="mt-2 text-xl font-bold tracking-tight text-slate-950">{selectedItem.item_name}</h3>
                <p className="mt-1 text-sm text-slate-500">Complete product information and inventory thresholds.</p>
              </div>
              <button
                type="button"
                className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-950"
                onClick={handleCloseView}
              >
                <X size={18} />
              </button>
            </div>

            <div className="grid gap-4 p-6 sm:grid-cols-2">
              <DetailBlock label="Item" value={selectedItem.item_name} />
              <DetailBlock label="SKU" value={selectedItem.sku || "-"} />
              <DetailBlock label="Parent product" value={selectedItem.parent_product_name || "-"} />
              <DetailBlock label="Variety / grade" value={`${selectedItem.variety_name || "Unspecified"} / ${selectedItem.grade_name || "Unspecified"}`} />
              <DetailBlock label="Inventory value" value={formatCurrency(selectedItem.inventory_value)} />
              <DetailBlock label="Category" value={selectedItem.category || "-"} />
              <DetailBlock label="Unit" value={selectedItem.unit || "-"} />
              <DetailBlock label="Stock Quantity" value={stockDisplay(selectedItem.stock_quantity, selectedItem.unit)} />
              <DetailBlock label="Average Cost" value={averageCostDisplay(selectedItem)} />
              <DetailBlock label="Sale Price" value={`${formatCurrency(selectedItem.sale_price)}/${selectedItem.sale_pricing_unit}`} />
              <DetailBlock label="Low Stock Threshold" value={stockDisplay(selectedItem.low_stock_threshold, selectedItem.unit)} />
            </div>
            <div className="border-t border-slate-200 p-6"><h4 className="mb-3 text-sm font-semibold">Variant stock movement history</h4>
              {movementError && <p className="text-sm text-rose-700">{movementError}</p>}
              <div className="text-xs">{movements.map(row => <div key={row.id} className="flex justify-between gap-3 border-b border-slate-100 py-2"><span>{row.movement_type} &middot; {row.note}</span><strong className="whitespace-nowrap">{stockDisplay(row.quantity, row.unit)}</strong></div>)}</div><Pagination pagination={movementList.pagination} onPageChange={movementList.setPage} loading={movementList.loading} label="Stock movements" />
            </div>
          </div>
        </ModalFrame>
      ) : null}
    </div>
  );
}
