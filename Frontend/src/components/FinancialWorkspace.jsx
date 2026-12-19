import { useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";
import { Link } from "react-router-dom";
import { CircleDollarSign, ReceiptText, TrendingUp, WalletCards } from "lucide-react";
import { fetchIncomeStatement, fetchProfitLoss } from "../features/reports/reportsSlice";
import { formatCurrency, formatDecimal } from "../utils/formatters";
import CompactPageHeader from "./common/CompactPageHeader";
import CompactStatsCard from "./common/CompactStatsCard";

export default function FinancialWorkspace({ statement = false }) {
  const dispatch = useDispatch();
  const reports = useSelector(state => state.reports);
  const data = statement ? reports.incomeStatement : reports.profitLoss;
  useEffect(() => { dispatch(statement ? fetchIncomeStatement() : fetchProfitLoss()); }, [dispatch, statement]);
  const revenue = Number(data?.total_revenue || 0), cogs = Number(data?.total_cogs || 0), expenses = Number(data?.total_expenses || 0);
  const gross = Number(data?.gross_profit || 0), net = Number(data?.net_profit || 0);
  const maximum = Math.max(revenue, cogs, expenses, Math.abs(gross), Math.abs(net), 1);
  const ratios = [["Gross margin", revenue > 0 ? gross / revenue * 100 : 0], ["Net margin", revenue > 0 ? net / revenue * 100 : 0], ["Expense ratio", revenue > 0 ? expenses / revenue * 100 : 0]];
  const rows = [["Total revenue", revenue, false], ["Less: Cost of goods sold", -cogs, false], ["Gross profit", gross, true], ["Less: Operating expenses", -expenses, false], [net < 0 ? "Net loss" : "Net profit", net, true]];
  return <div><CompactPageHeader title={statement ? "Income statement" : "Profit & Loss"} subtitle="Complete financial totals"><Link className="secondary-btn" to={statement ? "/reports/profit-loss" : "/reports/income-statement"}>{statement ? "Profit & Loss" : "Income statement"}</Link></CompactPageHeader>
    <section className="stats-grid"><CompactStatsCard title="Revenue" value={formatCurrency(revenue)} icon={CircleDollarSign} /><CompactStatsCard title="COGS" value={formatCurrency(cogs)} icon={WalletCards} /><CompactStatsCard title="Expenses" value={formatCurrency(expenses)} icon={ReceiptText} /><CompactStatsCard title={net < 0 ? "Net loss" : "Net profit"} value={formatCurrency(net)} icon={TrendingUp} accent /></section>
    {reports.error && <p role="alert" className="list-feedback list-error">{reports.error}</p>}
    {!data && <p className="list-feedback" role="status">Loading financial statement…</p>}
    {data && <section className="panel"><div className="panel-heading"><h2>{statement ? "Income statement" : "Financial result"}</h2><span className="toolbar-count">All completed sales and recorded expenses</span></div>
      <dl className="financial-statement">{rows.map(([label, value, subtotal]) => <div key={label} className={`statement-line ${subtotal ? "statement-subtotal" : ""}`}><dt>{label}</dt><dd><span className="statement-comparison" aria-hidden="true"><span style={{ width: `${Math.min(100, Math.abs(value) / maximum * 100)}%`, background: value < 0 ? "#fbbf24" : "#94cba9" }} /></span><strong className={subtotal && value < 0 ? "text-rose-700" : ""}>{formatCurrency(value)}</strong></dd></div>)}</dl>
      <div className="financial-ratios">{ratios.map(([label, value]) => <span key={label}>{label} <strong className={value < 0 ? "text-rose-700" : ""}>{formatDecimal(value, { maximumFractionDigits: 1 })}%</strong></span>)}</div>
    </section>}
    <p className="report-note">Revenue and cost come from completed sales. Gross profit is revenue less COGS; net profit also deducts operating expenses. <Link to="/reports/products" className="text-amber-800 underline">View product gross profit</Link></p>
  </div>;
}
