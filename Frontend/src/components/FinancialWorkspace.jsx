import { useEffect, useState } from "react";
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
  const [period, setPeriod] = useState("all");
  const [dates, setDates] = useState({ date_from: "", date_to: "" });
  const invalidRange = dates.date_from && dates.date_to && dates.date_from > dates.date_to;
  const data = reports.loading || reports.error || invalidRange ? null : statement ? reports.incomeStatement : reports.profitLoss;
  const changePeriod = value => {
    setPeriod(value);
    const today = new Date();
    const iso = date => `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,"0")}-${String(date.getDate()).padStart(2,"0")}`;
    const end = iso(today);
    setDates(value === "all" || value === "custom" ? {date_from:"",date_to:""} : {
      date_from: value === "daily" ? end : iso(value === "monthly" ? new Date(today.getFullYear(),today.getMonth(),1) : new Date(today.getFullYear(),0,1)), date_to:end,
    });
  };
  const changeDate = (name, value) => { setPeriod("custom"); setDates(current => ({...current,[name]:value})); };
  useEffect(() => {
    if (invalidRange) return;
    const filters = Object.fromEntries(Object.entries(dates).filter(([,value]) => value));
    const request = dispatch(statement ? fetchIncomeStatement(filters) : fetchProfitLoss(filters));
    return () => request.abort();
  }, [dispatch, statement, dates, invalidRange]);
  const revenue = Number(data?.total_revenue || 0), cogs = Number(data?.total_cogs || 0), expenses = Number(data?.total_expenses || 0);
  const gross = Number(data?.gross_profit || 0), net = Number(data?.net_profit || 0);
  const maximum = Math.max(revenue, cogs, expenses, Math.abs(gross), Math.abs(net), 1);
  const ratios = [["Gross margin", revenue > 0 ? gross / revenue * 100 : 0], ["Net margin", revenue > 0 ? net / revenue * 100 : 0], ["Expense ratio", revenue > 0 ? expenses / revenue * 100 : 0]];
  const rows = [["Total revenue", revenue, false], ["Less: Cost of goods sold", -cogs, false], ["Gross profit", gross, true], ["Less: Operating expenses", -expenses, false], [net < 0 ? "Net loss" : "Net profit", net, true]];
  return <div><CompactPageHeader title={statement ? "Income statement" : "Profit & Loss"} subtitle="Complete financial totals"><Link className="secondary-btn" to={statement ? "/reports/profit-loss" : "/reports/income-statement"}>{statement ? "Profit & Loss" : "Income statement"}</Link></CompactPageHeader>
    <section className="panel mb-3"><div className="filter-bar" style={{ alignItems: "flex-end" }}>
      <select style={{ height: 34 }} aria-label="Profit period" value={period} onChange={event => changePeriod(event.target.value)}>
        <option value="all">All time profit</option><option value="daily">Daily profit</option><option value="monthly">Monthly profit</option><option value="yearly">Yearly profit</option><option value="custom">Custom dates</option>
      </select>
      <label>From<input type="date" style={{ height: 34 }} aria-label="Profit from" value={dates.date_from} onChange={event => changeDate("date_from",event.target.value)} /></label>
      <label>To<input type="date" style={{ height: 34 }} aria-label="Profit to" value={dates.date_to} onChange={event => changeDate("date_to",event.target.value)} /></label>
      {(dates.date_from || dates.date_to) && <button type="button" className="clear-filters" style={{ height: 34 }} onClick={() => changePeriod("all")}>Clear dates</button>}
    </div>{invalidRange && <p role="alert" className="list-feedback list-error">From date cannot be after To date.</p>}</section>
    <section className="stats-grid"><CompactStatsCard title="Revenue" value={data ? formatCurrency(revenue) : "\u2014"} icon={CircleDollarSign} /><CompactStatsCard title="COGS" value={data ? formatCurrency(cogs) : "\u2014"} icon={WalletCards} /><CompactStatsCard title="Expenses" value={data ? formatCurrency(expenses) : "\u2014"} icon={ReceiptText} /><CompactStatsCard title={net < 0 ? "Net loss" : "Net profit"} value={data ? formatCurrency(net) : "\u2014"} icon={TrendingUp} accent /></section>
    {reports.error && <p role="alert" className="list-feedback list-error">{reports.error}</p>}
    {!data && !reports.error && !invalidRange && <p className="list-feedback" role="status">Loading financial statement…</p>}
    {data && <section className="panel"><div className="panel-heading"><h2>{statement ? "Income statement" : "Financial result"}</h2><span className="toolbar-count">{dates.date_from || dates.date_to ? `${dates.date_from || "Beginning"} to ${dates.date_to || "Present"}` : "All completed sales and recorded expenses"}</span></div>
      <dl className="financial-statement">{rows.map(([label, value, subtotal]) => <div key={label} className={`statement-line ${subtotal ? "statement-subtotal" : ""}`}><dt>{label}</dt><dd><span className="statement-comparison" aria-hidden="true"><span style={{ width: `${Math.min(100, Math.abs(value) / maximum * 100)}%`, background: value < 0 ? "#fbbf24" : "#94cba9" }} /></span><strong className={subtotal && value < 0 ? "text-rose-700" : ""}>{formatCurrency(value)}</strong></dd></div>)}</dl>
      <div className="financial-ratios">{ratios.map(([label, value]) => <span key={label}>{label} <strong className={value < 0 ? "text-rose-700" : ""}>{formatDecimal(value, { maximumFractionDigits: 1 })}%</strong></span>)}</div>
    </section>}
    <p className="report-note">Revenue and cost come from completed sales. Gross profit is revenue less COGS; net profit also deducts operating expenses. <Link to="/reports/products" className="text-amber-800 underline">View product gross profit</Link></p>
  </div>;
}
