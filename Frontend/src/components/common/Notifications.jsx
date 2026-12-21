import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion as Motion, useReducedMotion } from "framer-motion";
import { Check, X, AlertTriangle, Info, CircleAlert } from "lucide-react";
import { subscribeNotifications, getNotifications, dismissNotification } from "../../utils/notifications";

const appearance = {
  success: { icon: Check, title: "Done", color: "#047857", tint: "#ecfdf5", line: "#a7f3d0" },
  error: { icon: CircleAlert, title: "Something needs attention", color: "#be123c", tint: "#fff1f2", line: "#fecdd3" },
  warning: { icon: AlertTriangle, title: "Please check", color: "#b45309", tint: "#fffbeb", line: "#fde68a" },
  info: { icon: Info, title: "Just so you know", color: "#2563eb", tint: "#eff6ff", line: "#bfdbfe" },
};

function Notification({ item, reducedMotion }) {
  const theme = appearance[item.type];
  const Icon = theme.icon;
  const [hovered, setHovered] = useState(false), [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(() => document.hidden);
  const remaining = useRef(item.duration);
  const paused = hovered || focused || hidden;
  useEffect(() => {
    const change = () => setHidden(document.hidden);
    document.addEventListener("visibilitychange", change);
    return () => document.removeEventListener("visibilitychange", change);
  }, []);
  useEffect(() => {
    if (paused || item.duration === 0) return;
    const started = Date.now();
    const timer = setTimeout(() => dismissNotification(item.id), remaining.current);
    return () => { clearTimeout(timer); remaining.current = Math.max(0, remaining.current - (Date.now() - started)); };
  }, [paused, item.id, item.duration]);
  return <Motion.li layout={!reducedMotion}
    initial={{ opacity: 0, x: reducedMotion ? 0 : 28, scale: reducedMotion ? 1 : .97 }}
    animate={{ opacity: 1, x: 0, scale: 1 }}
    exit={{ opacity: 0, x: reducedMotion ? 0 : 28, scale: reducedMotion ? 1 : .97 }}
    transition={reducedMotion ? { duration: .1 } : { type: "spring", stiffness: 380, damping: 32 }}
    onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
    onFocusCapture={() => setFocused(true)} onBlurCapture={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false); }}
    style={{ pointerEvents: "auto", listStyle: "none", position: "relative", overflow: "hidden", display: "flex", alignItems: "flex-start", gap: 12,
      padding: "15px 14px", border: `1px solid ${theme.line}`, borderRadius: 14, background: "rgba(255,255,255,.98)",
      boxShadow: "0 12px 36px #0f172a14, 0 2px 6px #0f172a08", color: "#0f172a" }}>
    <span style={{ position: "absolute", inset: "0 auto 0 0", width: 3, background: theme.color }} />
    <span style={{ display: "grid", placeItems: "center", width: 34, height: 34, borderRadius: 11, background: theme.tint, color: theme.color, flexShrink: 0 }}><Icon size={18} strokeWidth={2} /></span>
    <div role={item.type === "error" ? "alert" : "status"} aria-atomic="true" style={{ flex: 1, minWidth: 0 }}>
      <p style={{ margin: 0, fontSize: 13, fontWeight: 700, lineHeight: "18px" }}>{item.title || theme.title}</p>
      <p style={{ margin: "4px 0 0", fontSize: 12, lineHeight: "18px", color: "#475569", overflowWrap: "anywhere", whiteSpace: "pre-line" }}>{item.message}</p>
    </div>
    <button type="button" aria-label="Dismiss notification" onClick={() => dismissNotification(item.id)}
      className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" style={{ flexShrink: 0, marginTop: -2 }}><X size={15} /></button>
  </Motion.li>;
}

export default function Notifications() {
  const items = useSyncExternalStore(subscribeNotifications, getNotifications);
  const reducedMotion = useReducedMotion();
  return createPortal(<section aria-label="Notifications" className="print:hidden" style={{ position: "fixed", zIndex: 10000, top: "max(16px, env(safe-area-inset-top))", right: "max(16px, env(safe-area-inset-right))", width: "min(380px, calc(100vw - 32px))", pointerEvents: "none" }}>
    <ol style={{ display: "flex", flexDirection: "column", gap: 10, padding: 0, margin: 0 }}>
      <AnimatePresence initial={false}>{items.map(item => <Notification key={item.id} item={item} reducedMotion={reducedMotion} />)}</AnimatePresence>
    </ol>
  </section>, document.body);
}
