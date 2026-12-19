export default function CompactPageHeader({ title, subtitle, children }) {
  return <header className="page-heading"><div className="min-w-0"><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{children && <div className="page-heading-actions">{children}</div>}</header>;
}
