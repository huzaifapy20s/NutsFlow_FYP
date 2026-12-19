import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BarChart3, Box, ChevronLeft, ChevronRight, LayoutDashboard, Receipt, ShoppingCart, Store, Users, Wallet, Landmark, FileText, TrendingUp, Star, X } from "lucide-react";
import { NavLink } from "react-router-dom";
import logo from "../../../logo.png";

const navItems = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/items", label: "Items", icon: Box },
  { to: "/catalog", label: "Product Catalog", icon: Store },
  { to: "/customers", label: "Customers", icon: Users },
  { to: "/suppliers", label: "Suppliers", icon: Store },
  { to: "/purchases", label: "Purchases", icon: Receipt },
  { to: "/sales/pos", label: "POS", icon: ShoppingCart },
  { to: "/bills", label: "Bills", icon: FileText },
  { to: "/expenses", label: "Expenses", icon: Wallet },
  { to: "/accounts", label: "Accounts", icon: Landmark },
  { to: "/reports/profit-loss", label: "Profit & Loss", icon: BarChart3 },
  { to: "/reports/income-statement", label: "Income Statement", icon: TrendingUp },
  { to: "/reports/sales", label: "Sales Report", icon: BarChart3 },
  { to: "/reports/stock", label: "Stock Report", icon: BarChart3 },
  { to: "/reports/products", label: "Product Analysis", icon: TrendingUp },
  { to: "/reports/best-selling", label: "Best Selling", icon: Star },
];

export default function Sidebar({ collapsed, onToggle, mobileOpen, onClose }) {
  const ref = useRef(null);
  const [tooltip, setTooltip] = useState(null);
  const showTooltip = (event, label) => {
    if (collapsed && matchMedia("(min-width: 1024px)").matches) setTooltip({ label, top: event.currentTarget.getBoundingClientRect().top + 5 });
  };
  useEffect(() => {
    if (!mobileOpen) return;
    const previous = document.querySelector(".mobile-menu-button") || document.activeElement;
    const root = ref.current;
    root.querySelector('.sidebar-mobile-close')?.focus();
    const trap = event => {
      if (event.key !== "Tab") return;
      const controls = [...root.querySelectorAll('button,a[href]')].filter(node => node.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    root.addEventListener("keydown", trap);
    return () => { root.removeEventListener("keydown", trap); requestAnimationFrame(() => previous?.focus({ preventScroll: true })); };
  }, [mobileOpen]);
  return <>
    <a className="skip-link" href="#main-content">Skip to content</a>
    {mobileOpen && <button type="button" className="sidebar-backdrop" aria-label="Close navigation" onClick={onClose} tabIndex={-1} />}
    <aside id="app-sidebar" ref={ref} className={`erp-sidebar ${mobileOpen ? "is-open" : ""}`} data-collapsed={collapsed} aria-label="Application navigation" role={mobileOpen ? "dialog" : undefined} aria-modal={mobileOpen ? "true" : undefined}>
      <div className="sidebar-brand"><img src={logo} alt="Nuts Flow" /><div className="sidebar-brand-name"><strong>Nuts Flow</strong><span>ERP & Point of Sale</span></div>
        <button type="button" className="icon-button sidebar-mobile-close" aria-label="Close navigation" onClick={onClose}><X size={18} /></button>
      </div>
      <button type="button" className="sidebar-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed} aria-controls="sidebar-navigation" title={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={onToggle}>
        {collapsed ? <ChevronRight size={17} /> : <><span>Workspace</span><ChevronLeft size={17} /></>}
      </button>
      <nav id="sidebar-navigation" aria-label="Main navigation" className="sidebar-nav">
        {navItems.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} end={to === "/"} aria-label={label} aria-describedby={tooltip?.label === label ? "sidebar-nav-tooltip" : undefined} onFocus={event => showTooltip(event, label)} onMouseEnter={event => showTooltip(event, label)} onBlur={() => setTooltip(null)} onMouseLeave={() => setTooltip(null)} onClick={() => { setTooltip(null); onClose(); }} className={({ isActive }) => `sidebar-link ${isActive ? "is-active" : ""}`}>
          <Icon size={17} strokeWidth={1.8} /><span className="sidebar-label">{label}</span><span className="sidebar-tooltip" role="tooltip">{label}</span>
        </NavLink>)}
      </nav>
      <div className="sidebar-foot"><span className="sidebar-label">NutsFlow ERP</span><span className="sidebar-version">NF</span></div>
    </aside>
    {collapsed && tooltip && createPortal(<span id="sidebar-nav-tooltip" className="sidebar-floating-tooltip" role="tooltip" style={{ top: tooltip.top }}>{tooltip.label}</span>, document.body)}
  </>;
}
