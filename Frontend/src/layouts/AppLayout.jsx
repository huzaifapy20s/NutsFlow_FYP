import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import Sidebar from "../components/layout/Sidebar";
import Topbar from "../components/layout/Topbar";

export default function AppLayout() {
  const isPos = useLocation().pathname.replace(/\/$/, "") === "/sales/pos";
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("nutsflow_sidebar_collapsed") === "true"; } catch { return false; }
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const toggle = () => setCollapsed(current => {
    const next = !current;
    try { localStorage.setItem("nutsflow_sidebar_collapsed", String(next)); } catch { /* Storage can be disabled. */ }
    return next;
  });
  useEffect(() => {
    if (!mobileOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKey = event => { if (event.key === "Escape") setMobileOpen(false); };
    const media = matchMedia("(min-width: 1024px)");
    const handleWidth = event => { if (event.matches) setMobileOpen(false); };
    window.addEventListener("keydown", handleKey); media.addEventListener("change", handleWidth);
    return () => { document.body.style.overflow = previousOverflow; window.removeEventListener("keydown", handleKey); media.removeEventListener("change", handleWidth); };
  }, [mobileOpen]);
  return <div className={`erp-app ${isPos ? "erp-app-pos" : ""}`}>
    <Sidebar collapsed={collapsed} onToggle={toggle} mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} />
    <div className="workspace-column" inert={mobileOpen ? true : undefined}>
      <Topbar onOpenMenu={() => setMobileOpen(true)} mobileOpen={mobileOpen} />
      <main id="main-content" className={`workspace-main ${isPos ? "workspace-pos" : "workspace-page"}`} tabIndex={-1}><Outlet /></main>
    </div>
  </div>;
}
