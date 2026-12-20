import "./report-workspace.css";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useDispatch, useSelector } from "react-redux";
import { Boxes, CircleDollarSign, PackageSearch, ReceiptText, TrendingUp, WalletCards } from "lucide-react";
import useServerList from "../hooks/useServerList";
import { setSalesPeriod } from "../features/reports/reportsSlice";
import { formatCurrency, formatDecimal, formatRate } from "../utils/formatters";
import { stockDisplay } from "../utils/uom";
import { averageCostDisplay, stockSummary } from "../utils/presentation";
import CompactPageHeader from "./common/CompactPageHeader";
import CompactStatsCard from "./common/CompactStatsCard";
import SearchToolbar from "./common/SearchToolbar";
import PagedDataTable from "./common/PagedDataTable";
import SkuText from "./common/SkuText";
import VariantFilters from "./VariantFilters";

const SETTINGS = {
  stock: { title: "Stock report", subtitle: "Availability, inventory cost and retail value", endpoint: "stock" },
  sales: { title: "Sales report", subtitle: "Sales by period and product", endpoint: "sales" },
  best: { title: "Best selling products", subtitle: "Completed sales ranked by net revenue", endpoint: "best-selling" },
  products: { title: "Product & variant analysis", subtitle: "Purchases, stock, sales and gross profit", endpoint: "products" },
};

const itemCell = row => <div><Link className="cell-name font-semibold text-slate-900" title={row.item_name || row.name} to={`/items?search=${encodeURIComponent(row.sku || row.name || row.item_name)}&status=all`}>{row.item_name || row.name}</Link>{row.sku && <SkuText value={row.sku} />}</div>;

export default function ReportWorkspace({ kind }) {
  const settings = SETTINGS[kind];
  const dispatch = useDispatch();
  const period = useSelector(state => state.reports.salesPeriod);
  const [filters, setFilters] = useState(() => kind === "stock" ? { status: "all" } : kind === "sales" ? {} : { group_by: "variant" });
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("default");
  const list = useServerList(`/api/reports/${settings.endpoint}`, { ...filters, search, ...(kind === "sales" ? { period } : {}), ...(sort === "default" ? {} : { sort_by: sort.split(":")[0], sort_order: sort.split(":")[1] }) });
  const s = list.summary;
  const metric = (title, value, icon, helper) => <CompactStatsCard key={title} title={title} value={value} icon={icon} helper={helper} />;
  const metrics = kind === "stock" ? [
    metric("Variants", s.records || 0, Boxes), metric("Stock", stockSummary(s.stock_by_unit), Boxes), metric("Low stock", s.low_stock_count || 0, PackageSearch),
    metric("Inventory value", formatCurrency(s.inventory_value), CircleDollarSign), metric("Retail value", formatCurrency(s.retail_value), TrendingUp),
  ] : kind === "sales" ? [
    metric("Total sales", formatCurrency(s.total_sales), CircleDollarSign), metric("Periods", s.records || 0, ReceiptText),
    metric("Best period", s.best_period?.period || "—", TrendingUp, formatCurrency(s.best_period?.total_sales)), metric("Average sales", formatCurrency(s.average_sales), WalletCards),
  ] : kind === "best" ? [
    metric("Products / groups", s.records || 0, Boxes), metric("Quantity sold", stockSummary(s.quantity_by_unit), Boxes),
    metric("Net revenue", formatCurrency(s.total_revenue), CircleDollarSign), metric("Average revenue", formatCurrency(s.average_revenue), TrendingUp),
  ] : [
    metric("Inventory value", formatCurrency(s.inventory_value), Boxes), metric("Purchases", formatCurrency(s.purchase_amount), ReceiptText), metric("Net revenue", formatCurrency(s.sales_amount), CircleDollarSign),
    metric("COGS", formatCurrency(s.cogs), WalletCards), metric("Gross profit", formatCurrency(s.gross_profit), TrendingUp),
  ];
  const number = { key: "number", title: "No.", width: "48px", render: (_, index) => <span className="cell-number">{kind === "best" ? index + 1 : (list.pagination?.total_records ?? list.rows.length) - index}</span> };
  const columns = kind === "stock" ? [number,
    { key: "item", title: "Item / SKU", width: "28%", render: itemCell },
    { key: "stock_quantity", title: "Stock", align: "right", render: row => stockDisplay(row.stock_quantity, row.unit) },
    { key: "average_cost", title: "Avg. cost", align: "right", render: averageCostDisplay },
    { key: "sale_price", title: "Sale price", align: "right", render: row => formatRate(row.sale_price, row.sale_pricing_unit) },
    { key: "inventory_value", title: "Stock value", align: "right", render: row => formatCurrency(row.inventory_value) },
    { key: "status", title: "Status", render: row => <span className={`status-badge ${Number(row.stock_quantity) <= 0 || row.is_low_stock ? "status-due" : "status-good"}`}>{Number(row.stock_quantity) <= 0 ? "Out of stock" : row.is_low_stock ? "Low stock" : "Healthy"}</span> },
  ] : kind === "sales" ? [number,
    { key: "period", title: "Period" }, { key: "total_sales", title: "Total sales", align: "right", render: row => formatCurrency(row.total_sales) },
    { key: "share", title: "Contribution", render: row => <span className="contribution"><span style={{ width: `${Math.min(100, Number(s.total_sales) ? Number(row.total_sales) / Number(s.total_sales) * 100 : 0)}%` }} /><strong>{formatDecimal(Number(s.total_sales) ? Number(row.total_sales) / Number(s.total_sales) * 100 : 0, { maximumFractionDigits: 1 })}%</strong></span> },
  ] : kind === "best" ? [number,
    { key: "item", title: "Product / group", width: "48%", render: itemCell },
    { key: "total_quantity_sold", title: "Quantity sold", align: "right", render: row => stockDisplay(row.total_quantity_sold, row.unit) },
    { key: "total_sales_amount", title: "Net sales", align: "right", render: row => formatCurrency(row.total_sales_amount) },
  ] : [
    { key: "name", title: "Product / group", width: "24%", render: itemCell },
    { key: "stock_quantity", title: "Stock", align: "right", render: row => stockDisplay(row.stock_quantity, row.unit) },
    { key: "inventory_value", title: "Inventory value", align: "right", render: row => formatCurrency(row.inventory_value) },
    { key: "purchased_quantity", title: "Purchased", align: "right", render: row => stockDisplay(row.purchased_quantity, row.unit) },
    { key: "purchase_amount", title: "Purchase value", align: "right", render: row => formatCurrency(row.purchase_amount) },
    { key: "sales_quantity", title: "Sold", align: "right", render: row => stockDisplay(row.sales_quantity, row.unit) },
    { key: "sales_amount", title: "Net revenue", align: "right", render: row => formatCurrency(row.sales_amount) },
    { key: "cogs", title: "COGS", align: "right", render: row => formatCurrency(row.cogs) },
    { key: "gross_profit", title: "Gross profit", align: "right", render: row => <span className={Number(row.gross_profit) < 0 ? "text-rose-700" : "text-emerald-700"}>{formatCurrency(row.gross_profit)}</span> },
    { key: "low_stock_variants", title: "Low stock", align: "right" },
  ];
  const sortOptions = kind === "stock" ? [["default", "Record order"], ["name:asc", "Name A–Z"], ["stock:desc", "Highest stock"]] : kind === "sales" ? [["default", "Latest period"], ["period:asc", "Earliest period"], ["sales:desc", "Highest sales"]] : [["default", kind === "best" ? "Revenue rank" : "Product order"], ["name:asc", "Name A–Z"], ["sales:desc", "Highest sales"]];
  const changeDate = (key, value) => setFilters(current => ({ ...current, [key]: value }));
  return <div>
    <CompactPageHeader title={settings.title} subtitle={settings.subtitle}>{kind === "products" ? <Link to="/reports/profit-loss" className="secondary-btn">Overall P&L</Link> : <Link to="/reports/products" className="secondary-btn">Product analysis</Link>}</CompactPageHeader>
    <section className="stats-grid">{metrics}</section>
    <section className="panel">
      <SearchToolbar value={search} onChange={setSearch} placeholder={kind === "sales" ? "Search report period..." : "Search product, group or SKU..."} count={list.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={sortOptions} />
      <div className="filter-bar" style={(kind === "sales" || kind === "products") ? { alignItems: "flex-end" } : undefined}><VariantFilters value={filters} onChange={setFilters} inventory={kind === "stock"} />
        {kind === "sales" && <select style={{ height: 34 }} aria-label="Sales period" value={period} onChange={event => dispatch(setSalesPeriod(event.target.value))}><option value="daily">Daily sales</option><option value="monthly">Monthly sales</option><option value="yearly">Yearly sales</option></select>}
        {(kind === "best" || kind === "products") && <select style={kind === "products" ? { height: 34 } : undefined} aria-label="Report grouping" value={filters.group_by} onChange={event => changeDate("group_by", event.target.value)}><option value="variant">Individual variants</option><option value="parent">Parent products</option><option value="category">Categories</option></select>}
        {kind !== "stock" && <><label>From<input type="date" style={(kind === "sales" || kind === "products") ? { height: 34 } : undefined} aria-label="Report from" value={filters.date_from || ""} onChange={event => changeDate("date_from", event.target.value)} /></label><label>To<input type="date" style={(kind === "sales" || kind === "products") ? { height: 34 } : undefined} aria-label="Report to" value={filters.date_to || ""} onChange={event => changeDate("date_to", event.target.value)} /></label>{(filters.date_from || filters.date_to) && <button type="button" className="clear-filters" style={(kind === "sales" || kind === "products") ? { height: 34 } : undefined} onClick={() => setFilters(current => ({ ...current, date_from: "", date_to: "" }))}>Clear dates</button>}</>}
      </div>
      <PagedDataTable list={list} columns={columns} className={`${["stock", "products", "best"].includes(kind) ? "record-list-scroll" : ""} ${kind === "products" ? "product-analysis-table" : ""} ${kind === "best" && list.offset === 0 ? "best-selling-top" : ""}`} />
    </section>
    {kind === "stock" && <details className="panel report-insights"><summary>Inventory insights</summary><div><span><strong>{s.healthy_count || 0}</strong> healthy variants · Low-stock rate <strong>{formatDecimal(s.low_stock_rate || 0)}%</strong></span><span>Highest retail value: <strong>{s.top_value_item?.name || "—"}</strong> · {formatCurrency(s.top_value_item?.value)}</span></div></details>}
    {kind === "best" && s.top_product && <aside className="report-note">Leading product: <strong>{s.top_product.name || s.top_product.item_name}</strong> · {stockDisplay(s.top_product.total_quantity_sold || s.top_product.sales_quantity, s.top_product.unit)} · {formatCurrency(s.top_product.total_sales_amount || s.top_product.sales_amount)} · {formatDecimal(Number(s.total_revenue) ? Number(s.top_product.total_sales_amount || s.top_product.sales_amount) / Number(s.total_revenue) * 100 : 0, { maximumFractionDigits: 1 })}% of net revenue</aside>}
    {kind === "products" && <p className="report-note">Stock is the current balance; dates filter transactions. Compatible units are grouped separately. Revenue includes allocated invoice discount/tax. Operating expenses remain in overall Profit & Loss.</p>}
  </div>;
}
