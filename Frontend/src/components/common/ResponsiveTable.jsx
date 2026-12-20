import "./list-scroll.css";
import { Children, Fragment, cloneElement, isValidElement } from "react";

function text(node) {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(text).join("");
  return isValidElement(node) ? text(node.props.children) : "";
}
function cells(nodes) {
  return Children.toArray(nodes).flatMap(node => isValidElement(node) && node.type === Fragment ? cells(node.props.children) : [node]);
}

/** Keep native table markup and actions, adding readable mobile record labels. */
export default function ResponsiveTable({ children, className = "", listing = true }) {
  const table = Children.toArray(children).find(node => isValidElement(node) && node.type === "table");
  if (!table) return <div className={className}>{children}</div>;
  const sections = Children.toArray(table.props.children);
  const head = sections.find(node => node.type === "thead");
  const headerRow = head && cells(head.props.children).find(node => node.type === "tr");
  const headers = headerRow ? cells(headerRow.props.children).map(cell => text(cell.props.children).trim()) : [];
  const mapRows = (node, body = false) => {
    if (!isValidElement(node)) return node;
    if (node.type === "tr" && body) {
      const rowCells = cells(node.props.children);
      const group = rowCells.length === 1 && rowCells[0]?.props.colSpan > 1;
      let columnIndex = 0;
      return cloneElement(node, { "data-record": group ? undefined : "true", "data-group": group ? "true" : undefined, role: "row" }, rowCells.map((cell, index) => isValidElement(cell) ? cloneElement(cell, {
        "data-label": group ? undefined : headers.slice(columnIndex, columnIndex += Number(cell.props.colSpan || 1)).join(" / "), role: "cell", key: cell.key || index,
      }) : cell));
    }
    return cloneElement(node, {}, Children.map(node.props.children, child => mapRows(child, body || node.type === "tbody" || node.type === "tfoot")));
  };
  return <div className={`table-responsive ${className}`} data-columns={headers.length}>
    {cloneElement(table, { className: `erp-table ${listing ? "listing-table" : ""} ${table.props.className || ""}`, role: "table", "data-first-number": /^(#|no\.?|item no|rank)$/i.test(headers[0]) ? "true" : undefined }, sections.map(node => mapRows(node)))}
  </div>;
}
