import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, Landmark, Truck, UsersRound, ArrowUpRight } from "lucide-react";
import useServerList from "../hooks/useServerList";
import { formatCurrency } from "../utils/formatters";
import CompactPageHeader from "./common/CompactPageHeader";
import CompactStatsCard from "./common/CompactStatsCard";
import SearchToolbar from "./common/SearchToolbar";
import PagedDataTable from "./common/PagedDataTable";

const TABS = [
  ["chart", "Chart of Accounts", "/api/accounts/chart-of-accounts"],
  ["financial", "Financial Accounts", "/api/accounts/financial-accounts"],
  ["customers", "Customer Accounts", "/api/customers"],
  ["suppliers", "Supplier Accounts", "/api/suppliers"],
];

export default function AccountWorkspace() {
  const navigate = useNavigate();
  const [kind, setKind] = useState("chart");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("id");
  const [type, setType] = useState("");
  const tab = TABS.find(row => row[0] === kind);
  const summary = useServerList("/api/accounts/summary").data || {};
  const list = useServerList(tab[2], { search, sort_by: sort, sort_order: sort === "id" ? "desc" : "asc", account_type: type });
  const party = kind === "customers" || kind === "suppliers";
  const selectTab = value => { setKind(value); setSearch(""); setSort("id"); setType(""); };
  const openLedger = row => {
    const entityType = kind === "customers" ? "customer" : kind === "suppliers" ? "supplier" : "chart";
    const account = { ...row, account_name: row.account_name || row.full_name || row.supplier_name, entity_type: entityType };
    const id = kind === "financial" ? row.chart_account_id : row.id;
    navigate(`/accounts/general-ledger/${id}?type=${entityType}`, { state: { entityType, account } });
  };
  const columns = [
    { key: "number", title: "No.", width: "48px", render: (_, index) => <span className="cell-number">{(list.pagination?.total_records ?? list.rows.length) - index}</span> },
    ...(kind === "chart" ? [{ key: "account_code", title: "Code", width: "14%" }] : []),
    { key: "name", title: party ? kind === "customers" ? "Customer" : "Supplier" : "Account name", width: "37%", render: row => <div><button type="button" className="cell-name font-semibold text-slate-900" title={row.account_name || row.full_name || row.supplier_name} onClick={() => openLedger(row)}>{row.account_name || row.full_name || row.supplier_name}</button>{kind === "financial" && (row.bank_name || row.account_number) && <p className="cell-name text-[10px] text-slate-500" title={`${row.bank_name || ""} ${row.account_number || ""}`}>{row.bank_name} {row.account_number}</p>}</div> },
    { key: "type", title: "Type", render: row => <span className="status-badge">{party ? kind === "customers" ? "Asset" : "Liability" : row.account_type}</span> },
    ...(kind !== "chart" ? [{ key: "balance", title: party ? "Balance due" : "Balance", align: "right", render: row => formatCurrency(party ? row.opening_balance : row.current_balance) }] : []),
    { key: "ledger", title: "Ledger", width: "90px", render: row => <button type="button" className="secondary-btn" onClick={() => openLedger(row)}><ArrowUpRight size={13} />Open</button> },
  ];
  return <div><CompactPageHeader title="Accounts" subtitle="Chart, cash/bank, receivables and payables" />
    <section className="stats-grid"><CompactStatsCard title="Chart accounts" value={summary.chart_count || 0} icon={BookOpen} />
      <CompactStatsCard title="Cash / Bank" value={formatCurrency(summary.financial_balance)} helper={`${summary.financial_count || 0} financial accounts`} icon={Landmark} />
      <CompactStatsCard title="Receivables" value={formatCurrency(summary.receivables)} helper={`${summary.customer_count || 0} customer accounts`} icon={UsersRound} />
      <CompactStatsCard title="Payables" value={formatCurrency(summary.payables)} helper={`${summary.supplier_count || 0} supplier accounts`} icon={Truck} /></section>
    <section className="panel"><div role="tablist" aria-label="Account groups" className="tabs" onKeyDown={event => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const index = (TABS.findIndex(row => row[0] === kind) + (event.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length;
      selectTab(TABS[index][0]); event.currentTarget.querySelectorAll('[role="tab"]')[index].focus();
    }}>{TABS.map(([key, label]) => <button key={key} type="button" role="tab" id={`account-tab-${key}`} aria-controls="accounts-panel" tabIndex={key === kind ? 0 : -1} aria-selected={key === kind} onClick={() => selectTab(key)}>{label}</button>)}</div>
      <div id="accounts-panel" role="tabpanel" aria-labelledby={`account-tab-${kind}`}><SearchToolbar value={search} onChange={setSearch} placeholder={`Search ${tab[1].toLowerCase()}...`} count={list.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id", "Latest first"], ["name", "Name A–Z"]]}>
        {!party && <select className="toolbar-sort" aria-label="Account type" value={type} onChange={event => setType(event.target.value)}><option value="">All types</option>{(kind === "chart" ? ["asset", "liability", "equity", "income", "cogs", "expense"] : ["cash", "bank", "asset"]).map(value => <option key={value} value={value}>{value}</option>)}</select>}
      </SearchToolbar><PagedDataTable list={list} columns={columns} className="record-list-scroll" /></div>
    </section>
  </div>;
}
