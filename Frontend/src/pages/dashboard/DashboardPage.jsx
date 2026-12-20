import useServerList from "../../hooks/useServerList";
import PagedDataTable from "../../components/common/PagedDataTable";
import SkuText from "../../components/common/SkuText";
import { stockDisplay } from "../../utils/uom";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";

import { useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Banknote,
  CalendarDays,
  PackageSearch,
  ReceiptText,
  TrendingUp,
  WalletCards,
} from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchDashboardSummary } from "../../features/dashboard/dashboardSlice";


import { formatCurrency } from "../../utils/formatters";



const MetricCard = CompactStatsCard;



function shortLabel(value) {
  if (!value) return "—";
  const label = String(value);
  if (/^\d{4}-\d{2}-\d{2}$/.test(label)) {
    return new Date(`${label}T00:00:00`).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
    });
  }
  if (/^\d{4}-\d{2}$/.test(label)) {
    return new Date(`${label}-01T00:00:00`).toLocaleDateString("en-US", {
      month: "short",
      year: "2-digit",
    });
  }
  return label;
}

function compactNumber(value) {
  const number = Number(value || 0);
  if (!Number.isFinite(number)) return "0";
  if (Math.abs(number) >= 1000000) return `${(number / 1000000).toFixed(1)}M`;
  if (Math.abs(number) >= 1000) return `${(number / 1000).toFixed(1)}K`;
  return String(Math.round(number));
}


function TrendTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;

  const row = payload[0]?.payload;

  return (
    <div className="rounded-2xl border border-slate-700 bg-slate-950/95 px-4 py-3 text-sm text-white shadow-2xl backdrop-blur">
      <p className="font-bold text-white">{row?.period || label}</p>
      <div className="mt-3 space-y-2">
        <div className="flex min-w-[190px] items-center justify-between gap-5">
          <span className="inline-flex items-center gap-2 text-slate-300">
            <span className="h-2.5 w-2.5 rounded-full bg-[#ffcf83]" />
            Sales
          </span>
          <span className="font-bold text-white">
            {formatCurrency(row?.sales || 0)}
          </span>
        </div>
        <div className="flex min-w-[190px] items-center justify-between gap-5">
          <span className="inline-flex items-center gap-2 text-slate-300">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            Purchases
          </span>
          <span className="font-bold text-white">
            {formatCurrency(row?.purchases || 0)}
          </span>
        </div>
      </div>
    </div>
  );
}

function EmptyChartState() {
  return (
    <div className="flex h-[430px] items-center justify-center rounded-3xl border border-dashed border-slate-200 bg-slate-50 text-center">
      <div>
        <p className="text-sm font-semibold text-slate-700">
          No sales or purchase trend available yet
        </p>
        <p className="mt-1 text-xs text-slate-500">
          The trend graph will appear after transactions are recorded.
        </p>
      </div>
    </div>
  );
}

function SalesPurchasesTrendCard({ data, totalSales, totalPurchases }) {
  // ResponsiveContainer uses a zero-width measuring shim. Its explicitly sized
  // chart must not inherit a max-width constraint relative to that shim.
  return <section className="panel"><div className="panel-heading"><h2>Sales vs purchases</h2><div className="inline-summary"><span>Sales <strong>{formatCurrency(totalSales)}</strong></span><span>Purchases <strong>{formatCurrency(totalPurchases)}</strong></span></div></div>
    <div className="chart-area p-3">{data.length ? <ResponsiveContainer width="100%" height="100%" minWidth={0}><ComposedChart style={{ maxWidth: "none" }} data={data} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}><CartesianGrid stroke="#edf0f4" vertical={false} /><XAxis dataKey="label" tick={{ fontSize: 10 }} axisLine={false} tickLine={false} minTickGap={18} /><YAxis width={60} tickFormatter={compactNumber} tick={{ fontSize: 10 }} axisLine={false} tickLine={false} /><Tooltip content={<TrendTooltip />} /><Legend iconSize={8} wrapperStyle={{ fontSize: 11 }} /><Area name="Sales" type="monotone" dataKey="sales" fill="#ffcf8355" stroke="#c48a30" strokeWidth={2} dot={data.length === 1} /><Line name="Purchases" type="monotone" dataKey="purchases" stroke="#6483aa" strokeWidth={2} dot={data.length === 1 ? { r: 3 } : false} /></ComposedChart></ResponsiveContainer> : <div className="empty-state">No completed transactions to chart.</div>}</div>
  </section>;
}

export default function DashboardPage() {
  const dispatch = useDispatch();
  const { summary } = useSelector(state => state.dashboard);
  const admin = useSelector(state => state.auth.user?.role) === "admin";
  const lowStock = useServerList("/api/dashboard/low-stock");
  const trend = useServerList("/api/dashboard/trend");
  useEffect(() => { dispatch(fetchDashboardSummary()); }, [dispatch]);
  const trendChartData = trend.rows.map(row => ({ ...row, label: shortLabel(row.period), sales: Number(row.sales || 0), purchases: Number(row.purchases || 0) }));

  const totalTrendSales = trendChartData.reduce(
    (sum, row) => sum + Number(row.sales || 0),
    0,
  );
  const totalTrendPurchases = trendChartData.reduce(
    (sum, row) => sum + Number(row.purchases || 0),
    0,
  );

  const metrics = [
    {
      title: "Today's Sales",
      value: formatCurrency(summary?.today_sales),
      description: "Sales recorded today",
      icon: Banknote,
      emphasis: true,
    },
    {
      title: "Monthly Profit",
      value: admin ? formatCurrency(summary?.month_profit) : "Restricted",
      description: "Current month net profit",
      icon: TrendingUp,
    },
    {
      title: "Today's Profit",
      value: admin ? formatCurrency(summary?.today_profit) : "Restricted",
      description: "Today's net profit",
      icon: CalendarDays,
    },
    {
      title: "Receivables",
      value: formatCurrency(summary?.total_receivables),
      description: "Amount pending from customers",
      icon: WalletCards,
    },
    {
      title: "Payables",
      value: formatCurrency(summary?.total_payables),
      description: "Amount pending to suppliers",
      icon: ReceiptText,
    },
    {
      title: "Low Stock Variants",
      value: summary?.low_stock_count || 0,
      description: "Sellable variants below threshold",
      icon: PackageSearch,
      emphasis: true,
    },
  ];

  return (
    <div className="space-y-6">
      <CompactPageHeader title="Business overview" subtitle="Sales, balances and stock alerts" />

      <section className="stats-grid">
        {metrics.map((metric) => (
          <MetricCard key={metric.title} {...metric} />
        ))}
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-4 text-sm text-slate-600">
        <p><strong className="text-slate-950">{summary?.parent_product_count || 0}</strong> parent products · <strong className="text-slate-950">{summary?.variant_count || 0}</strong> inventory variants</p>
        <Link to="/reports/products" className="font-semibold text-amber-800 hover:underline">View product sales and gross profit</Link>
      </div>

      <SalesPurchasesTrendCard
        data={trendChartData}
        totalSales={totalTrendSales}
        totalPurchases={totalTrendPurchases}
      />

      <section className="panel"><div className="panel-heading"><h2>Low-stock alerts</h2><Link to="/items" className="text-xs font-semibold text-amber-800">View inventory</Link></div>
        <PagedDataTable list={lowStock} emptyText="All sellable variants are above their thresholds." columns={[
          { key: "item", title: "Item / SKU", width: "42%", render: item => <div><strong className="cell-name" title={item.item_name}>{item.item_name}</strong><SkuText value={item.sku} /></div> },
          { key: "available", title: "Available", align: "right", render: item => stockDisplay(item.stock_quantity, item.unit) },
          { key: "threshold", title: "Threshold", align: "right", render: item => stockDisplay(item.low_stock_threshold, item.unit) },
          { key: "remaining", title: "Threshold remaining", align: "right", render: item => `${Number(item.low_stock_threshold) > 0 ? Math.min(100, Number(item.stock_quantity) / Number(item.low_stock_threshold) * 100).toFixed(0) : 0}%` },
        ]} />
      </section>
    </div>
  );
}
