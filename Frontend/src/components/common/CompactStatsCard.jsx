import { createElement } from "react";

export default function CompactStatsCard({ title, value, helper, description, note, icon, accent, emphasis, tone }) {
  const hint = helper || description || note;
  return <div className={`stat-card ${accent || emphasis || tone === "accent" ? "stat-accent" : ""}`} title={hint || undefined} tabIndex={hint ? 0 : undefined} aria-label={hint ? `${title}: ${hint}` : undefined}>
    <div className="min-w-0"><p className="stat-label">{title}</p><p className="stat-value">{value ?? "—"}</p></div>
    {icon && <span className="stat-icon" aria-hidden="true">{createElement(icon, { size: 17, strokeWidth: 1.8 })}</span>}
    {hint && <span className="stat-hint" role="tooltip">{hint}</span>}
  </div>;
}
