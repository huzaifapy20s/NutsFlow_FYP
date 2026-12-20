import { formatDecimal } from "./formatters.js";

// Fixed-point decimal arithmetic (24 places); no binary-float price/weight math.
const SCALE = 10n ** 24n;
const FACTORS = { kg: "1000", g: "1", mg: "0.001" };
const rounded = (a, b) => (a + b / 2n) / b;
function decimal(value) {
  const text = String(value ?? "");
  if (!/^\d+(\.\d{0,24})?$/.test(text)) throw new Error("Enter a valid non-negative decimal.");
  const [whole, fraction = ""] = text.split(".");
  return BigInt(whole) * SCALE + BigInt(fraction.padEnd(24, "0"));
}
function display(value) {
  return `${value / SCALE}.${String(value % SCALE).padStart(24, "0")}`.replace(/\.?0+$/, "") || "0";
}
const multiply = (a, b) => rounded(a * b, SCALE);
const divide = (a, b) => {
  if (b <= 0n) throw new Error("Rate must be greater than zero.");
  return rounded(a * SCALE, b);
};
export function unitFactor(unit, base = "g") {
  if (base === "g" && FACTORS[unit]) return FACTORS[unit];
  if (base !== "g" && unit === base) return "1";
  throw new Error("Unsupported unit for this product.");
}
export function calculateLine(item, row, purchase = false) {
  try {
    const base = item.base_unit || item.unit;
    const selected = row.selected_unit || (purchase ? item.default_purchase_unit : item.default_selling_unit) || base;
    const allowed = purchase ? item.allowed_purchase_units : item.allowed_selling_units;
    if (allowed && !allowed.includes(selected)) throw new Error("This quantity unit is not allowed for this product.");
    if (!purchase && row.selling_mode === "amount" && base !== "g") throw new Error("Amount selling is available for weight products.");
    const pricing = row.pricing_unit || (purchase ? item.purchase_pricing_unit : item.sale_pricing_unit) || base;
    const conversion = decimal(unitFactor(selected, base));
    const priceFactor = decimal(unitFactor(pricing, base));
    const rate = decimal(row[purchase ? "unit_cost" : "unit_price"] ?? (purchase ? item.purchase_price : item.sale_price));
    if (rate <= 0n) throw new Error("Rate must be greater than zero.");
    if (rate % (SCALE / 10n ** 8n)) throw new Error("Rate supports at most eight decimal places.");
    const increment = decimal(item.weight_precision || "0.001");
    if (!increment) throw new Error("Weighing increment must be greater than zero.");
    let target;
    let quantity;
    if (!purchase && row.selling_mode === "amount") {
      const amount = decimal(row.requested_amount);
      if (!amount) throw new Error("Requested amount must be greater than zero.");
      if (amount % (SCALE / 100n)) throw new Error("Requested amount supports at most two decimal places.");
      target = divide(multiply(amount, priceFactor), rate);
      quantity = rounded(target, increment) * increment;
    } else {
      quantity = multiply(decimal(row.quantity), conversion);
      target = quantity;
    }
    if (!purchase && row.actual_measured_quantity !== "" && row.actual_measured_quantity != null) {
      quantity = multiply(decimal(row.actual_measured_quantity), conversion);
    }
    if (!quantity) throw new Error("Quantity must be greater than zero.");
    if (quantity % (SCALE / 10n ** 6n)) throw new Error("Quantity exceeds six decimal places in the base unit.");
    if (!purchase && quantity % increment) throw new Error(`Measured weight must match the ${item.weight_precision} ${base} increment.`);
    const total = rounded(divide(multiply(quantity, rate), priceFactor), SCALE / 100n);
    if (!total) throw new Error("Line amount must be at least 0.01.");
    if (total > 9999999999n) throw new Error("Line amount exceeds the supported invoice limit of 99,999,999.99.");
    return { base_quantity: display(quantity), target_base_quantity: display(target),
      actual_measured_quantity: display(divide(quantity, conversion)),
      line_total: `${total / 100n}.${String(total % 100n).padStart(2, "0")}`, error: null };
  } catch (error) {
    return { base_quantity: "0", target_base_quantity: "0", actual_measured_quantity: "0", line_total: "0.00", error: error.message };
  }
}
export function sumMoney(values) {
  return display(values.reduce((sum, value) => sum + decimal(value), 0n));
}
export function exceedsQuantity(requested, available) {
  return decimal(requested) > decimal(available);
}
export function invoiceTotals(subtotal, { discount = "0", tax = "0", paid = "0", percent } = {}) {
  const cents = value => rounded(decimal(value || "0"), SCALE / 100n);
  const sub = cents(subtotal);
  const disc = percent == null ? cents(discount) : rounded(sub * decimal(percent || "0"), 100n * SCALE);
  const total = sub - disc + cents(tax);
  if (total < 0n) throw new Error("Discount cannot exceed subtotal plus tax.");
  const enteredPaid = cents(paid);
  const received = enteredPaid > total ? total : enteredPaid;
  const text = n => `${n / 100n}.${String(n % 100n).padStart(2, "0")}`;
  return { discount: text(disc), total: text(total), paid: text(received), balance: text(total - received) };
}
// Keep an already fully paid bill settled when its discount changes.
// A manually entered partial payment remains unchanged unless it exceeds the new total.
export function paidAfterDiscountChange(subtotal, previousPercent, nextPercent, paid, { tax = "0", previousDiscount } = {}) {
  try {
    const percent = value => String(Math.min(100, Math.max(0, Number(String(value || "0").replace(/,/g, ".")) || 0)));
    const oldTotal = invoiceTotals(subtotal, { ...(previousDiscount != null ? {discount:previousDiscount} : {percent:percent(previousPercent)}), tax }).total;
    const newTotal = invoiceTotals(subtotal, { percent: percent(nextPercent), tax }).total;
    const amount = decimal(String(paid ?? "0").replace(/,/g, "."));
    return amount >= decimal(oldTotal) || amount > decimal(newTotal) ? newTotal : paid;
  } catch { return paid; }
}

export function convertQuantity(quantity, from, to, base = "g") {
  return display(divide(multiply(decimal(quantity || "0"), decimal(unitFactor(from, base))), decimal(unitFactor(to, base))));
}
export function quantityParts(quantity, unit = "g") {
  try {
    let value = decimal(quantity);
    if (FACTORS[unit]) {
      value = multiply(value, decimal(FACTORS[unit]));
      // Keep normal retail weights in g/kg; use mg only when g would lose detail.
      unit = value >= decimal("1000") ? "kg" : value > 0n && value < decimal("0.001") ? "mg" : "g";
      value = divide(value, decimal(FACTORS[unit]));
    }
    const exactValue = display(value);
    return { value: formatDecimal(exactValue), unit, exactValue };
  } catch { return { value: formatDecimal(quantity), unit, exactValue: String(quantity) }; }
}
export function stockDisplay(quantity, unit = "g") {
  const parts = quantityParts(quantity, unit);
  return `${parts.value} ${parts.unit}`;
}
export function groupedQuantities(rows, quantityKey = "stock_quantity", unitKey = "unit") {
  const groups = {};
  for (const row of rows) {
    const unit = row[unitKey] || row.base_unit || row.selected_unit || "units";
    (groups[unit] ||= []).push(String(row[quantityKey] || 0));
  }
  return Object.entries(groups).map(([unit, values]) => stockDisplay(sumMoney(values), unit)).join(" · ") || "0";
}
export function retailValue(row) {
  const value = divide(multiply(decimal(row.stock_quantity), decimal(row.sale_price)), decimal(unitFactor(row.sale_pricing_unit, row.unit)));
  const cents = rounded(value, SCALE / 100n);
  return `${cents / 100n}.${String(cents % 100n).padStart(2, "0")}`;
}

// Reference pricing estimates only; inventory WAC remains authoritative on the API.
export function convertRate(rate, fromUnit, toUnit, baseUnit = "g") {
  return display(divide(multiply(decimal(rate || "0"), decimal(unitFactor(toUnit, baseUnit))), decimal(unitFactor(fromUnit, baseUnit))));
}
export function pricingEstimate(saleRate, purchaseRate, saleUnit, purchaseUnit, baseUnit = "g") {
  try {
    const sale = decimal(saleRate || "0");
    const cost = decimal(convertRate(purchaseRate, purchaseUnit, saleUnit, baseUnit));
    const difference = sale - cost, absolute = difference < 0n ? -difference : difference;
    return { profit: `${difference < 0n ? "-" : ""}${display(absolute)}`,
      margin: sale ? `${difference < 0n ? "-" : ""}${display(multiply(divide(absolute, sale), decimal("100")))}` : "0" };
  } catch { return { profit: "0", margin: "0" }; }
}
