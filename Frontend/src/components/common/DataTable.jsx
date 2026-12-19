import ResponsiveTable from "./ResponsiveTable";

export default function DataTable({ columns, rows, emptyText = "No data found.", offset = 0, className = "" }) {
  const safeRows = Array.isArray(rows) ? rows : [];
  if (!safeRows.length) {
    return <div className="empty-state">{emptyText}</div>;
  }

  return (
    <ResponsiveTable className={className}>
      <table>
        <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
          <tr>
            {columns.map((column) => (
              <th key={column.key} className={column.align === "right" ? "text-right" : ""} style={column.width ? { width: column.width } : undefined}>
                {column.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {safeRows.map((row, index) => (
            <tr key={`${row.id ?? row.item_id ?? row.period ?? index}-${row.unit || ""}`}>
              {columns.map((column) => (
                <td key={column.key} className={column.align === "right" ? "cell-numeric" : ""}>
                  {column.render ? column.render(row, offset + index) : row[column.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </ResponsiveTable>
  );
}
