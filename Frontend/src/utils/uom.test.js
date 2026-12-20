import test from "node:test";
import assert from "node:assert/strict";
import { calculateLine, groupedQuantities, retailValue, stockDisplay, sumMoney, invoiceTotals, convertQuantity, exceedsQuantity, quantityParts, paidAfterDiscountChange } from "./uom.js";
import { formatDecimal, formatInputDecimal, formatRate } from "./formatters.js";
import { averageCostDisplay, stockSummary } from "./presentation.js";

test("inventory displays WAC per kilogram without changing the stored gram cost", () => {
  const variant = Object.freeze({ unit: "g", average_cost: "3.77948718" });
  assert.equal(averageCostDisplay(variant), "Rs 3,779.49/kg");
  assert.equal(variant.average_cost, "3.77948718");
  assert.equal(averageCostDisplay({ unit: "box", average_cost: "125.500000" }), "Rs 125.5/box");
});

test("server stock summaries keep incompatible units separate", () => {
  assert.equal(stockSummary({ g: "80500", box: "3" }), "80.5 kg · 3 box");
  assert.equal(stockSummary({}), "0");
});

const item = { unit: "g", base_unit: "g", default_selling_unit: "kg", default_purchase_unit: "kg",
  sale_pricing_unit: "kg", purchase_pricing_unit: "kg", sale_price: "2500", purchase_price: "1800", weight_precision: "0.001" };

test("weight and amount previews match the decimal backend", () => {
  for (const [quantity, unit, total] of [["1", "kg", "2500.00"], ["250", "g", "625.00"], ["500", "mg", "1.25"]]) {
    assert.equal(calculateLine(item, { quantity, selected_unit: unit }).line_total, total);
  }
  assert.equal(calculateLine(item, { selling_mode: "amount", requested_amount: "300" }).base_quantity, "120");
  assert.equal(calculateLine(item, { selling_mode: "amount", requested_amount: "100" }).base_quantity, "40");
});
test("actual measurement keeps the requested amount separate", () => {
  const line = calculateLine(item, { selling_mode: "amount", requested_amount: "300", selected_unit: "g", actual_measured_quantity: "121" });
  assert.equal(line.line_total, "302.50");
  assert.equal(line.target_base_quantity, "120");
});
test("fractional target is rounded to the weighing increment with an explicit final total", () => {
  const line = calculateLine({ ...item, weight_precision: "1" }, { selling_mode: "amount", requested_amount: "101" });
  assert.equal(line.target_base_quantity, "40.4");
  assert.equal(line.base_quantity, "40");
  assert.equal(line.line_total, "100.00");
});
test("purchases and retail valuation respect the pricing basis", () => {
  assert.equal(calculateLine(item, { quantity: "50", selected_unit: "kg", unit_cost: "1800" }, true).line_total, "90000.00");
  assert.equal(retailValue({ ...item, stock_quantity: "50000" }), "125000.00");
});
test("decimal money sums and unit grouping stay exact", () => {
  assert.equal(sumMoney(["0.1", "0.2"]), "0.3");
  assert.equal(stockDisplay("47630", "g"), "47.63 kg");
  assert.equal(groupedQuantities([{ stock_quantity: "500", unit: "g" }, { stock_quantity: "1", unit: "box" }]), "500 g · 1 box");
});
test("invalid quantities, rates, units and scale increments fail", () => {
  for (const row of [{ quantity: "0" }, { quantity: "-1" }, { quantity: "NaN" },
    { quantity: "1", unit_price: "0" }, { quantity: "1", selected_unit: "oz" },
    { quantity: "0.0001", selected_unit: "g" }]) assert.ok(calculateLine(item, row).error);
});
test("invoice discounts and payments round half-up with exact cents", () => {
  assert.deepEqual(invoiceTotals("100.50", { percent: "1", paid: "10" }), {
    discount: "1.01", total: "99.49", paid: "10.00", balance: "89.49",
  });
  assert.throws(() => invoiceTotals("100", { discount: "101" }));
  assert.equal(convertQuantity("50000", "g", "kg"), "50");
  assert.equal(exceedsQuantity("0.300001", "0.3"), true);
});
test("receipt quantities use short consistent units without padding or repeating decimals", () => {
  assert.equal(stockDisplay("116.866666666666666666666666", "g"), "116.87 g");
  assert.equal(stockDisplay("1.000000000", "kg"), "1 kg");
  assert.equal(stockDisplay("0.000151", "kg"), "0.15 g");
  assert.equal(stockDisplay("0.151333333333333333333333", "g"), "0.15 g");
  assert.equal(stockDisplay("0.000001", "g"), "0 mg");
  assert.equal(stockDisplay("1116.866667", "g"), "1.12 kg");
  assert.equal(quantityParts("0.116867000", "kg").exactValue, "116.867");
});
test("rates and editable input lose database zero padding without losing precision", () => {
  assert.equal(formatInputDecimal("3000.00000000"), "3000");
  assert.equal(formatInputDecimal("1.230000000"), "1.23");
  assert.equal(formatInputDecimal("0.000151000"), "0.000151");
  assert.equal(formatInputDecimal("0.123456789"), "0.123456789");
  assert.equal(formatInputDecimal(""), "");
  assert.equal(formatRate("3000.00000000", "kg", { currency: false }), "3,000/kg");
  assert.equal(formatRate("0.00250000", "mg"), "Rs 0/mg");
  assert.equal(formatDecimal("999.9995"), "1000");
  assert.equal(formatDecimal("1000.100", { useGrouping: true }), "1,000.1");
});
test("display rounding leaves measured stock and financial calculations unchanged", () => {
  const line = calculateLine(item, { selling_mode: "amount", requested_amount: "350", selected_unit: "g", unit_price: "3000.00000000" });
  assert.equal(stockDisplay(line.base_quantity, "g"), "116.67 g");
  assert.equal(line.base_quantity, "116.667");
  assert.equal(line.line_total, "350.00");
  const precise = "1234.567891";
  assert.equal(stockDisplay(precise, "g"), "1.23 kg");
  assert.equal(precise, "1234.567891");
});

test("display decimals cap at two places with exact half-up rounding", () => {
  assert.equal(formatDecimal("12.345"), "12.35");
  assert.equal(formatDecimal("-12.345"), "-12.35");
  assert.equal(formatDecimal("999.999", { useGrouping: true }), "1,000");
  assert.equal(formatDecimal("1.23456789", { maximumFractionDigits: 8 }), "1.23");
  assert.equal(formatRate("1234.56789", "kg"), "Rs 1,234.57/kg");
  assert.equal(formatDecimal("15.4"), "15.4");
  assert.equal(formatDecimal("15.000000"), "15");
});

test("fully paid POS bills follow discount increases and decreases immediately", () => {
  let paid = paidAfterDiscountChange("1000", "0", "50", "1000.00");
  assert.equal(paid, "500.00");
  paid = paidAfterDiscountChange("1000", "50", "10", paid);
  assert.equal(paid, "900.00");
  paid = paidAfterDiscountChange("1000", "10", "0", paid);
  assert.equal(paid, "1000.00");
  assert.equal(paidAfterDiscountChange("100.50", "0", "1", "100.50"), "99.49");
  assert.equal(paidAfterDiscountChange("1000", "100", "0", "0.00"), "1000.00");
});
test("discount changes preserve partial payments and clamp overpayments", () => {
  assert.equal(paidAfterDiscountChange("1000", "50", "10", "200.00"), "200.00");
  assert.equal(paidAfterDiscountChange("1000", "0", "90", "200.00"), "100.00");
  assert.equal(paidAfterDiscountChange("1000", "50", "10", "0.00"), "0.00");
  assert.equal(paidAfterDiscountChange("1000", "50", "10", "invalid"), "invalid");
});

test("edited bill discount sync preserves fixed historical discounts and tax", () => {
  assert.equal(paidAfterDiscountChange("100", "7.77", "10", "104.23", {tax:"12",previousDiscount:"7.77"}), "102.00");
  assert.equal(paidAfterDiscountChange("100", "10", "0", "102.00", {tax:"12"}), "112.00");
});
