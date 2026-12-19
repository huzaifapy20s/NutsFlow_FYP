import { convertRate, stockDisplay } from "./uom.js";
import { formatDecimal } from "./formatters.js";

export function stockSummary(quantities = {}) {
  return Object.entries(quantities).map(([unit, value]) => stockDisplay(value, unit)).join(" · ") || "0";
}

export function averageCostDisplay(item) {
  const unit = item.unit === "g" ? "kg" : item.unit;
  const cost = convertRate(item.average_cost || "0", item.unit, unit, item.unit);
  return `Rs ${formatDecimal(cost, { maximumFractionDigits: 2, useGrouping: true })}/${unit}`;
}
