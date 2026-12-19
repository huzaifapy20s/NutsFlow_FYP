import test from "node:test";
import assert from "node:assert/strict";
import { filterVariants, variantSearchText } from "./catalog.js";
import { convertRate, pricingEstimate } from "./uom.js";

const variants = [
  { id: 1, item_name: "American Almonds – Standard", sku: "ALM-AME-STD", sku_aliases: ["OLD-ALMOND"], parent_product_name: "Almonds", category_id: 1, parent_product_id: 10, variety_id: 20, grade_id: 30, is_active: true, is_sellable: true, stock_quantity: "50000", low_stock_threshold: "1000" },
  { id: 2, item_name: "American Almonds – Premium", sku: "ALM-AME-PRM", category_id: 1, parent_product_id: 10, variety_id: 20, grade_id: 31, is_active: true, is_sellable: true, stock_quantity: "200", low_stock_threshold: "1000" },
  { id: 3, item_name: "Mamra Almonds – Premium", sku: "ALM-MAM-PRM", category_id: 1, parent_product_id: 10, variety_id: 21, grade_id: 31, is_active: true, is_sellable: false, stock_quantity: "0", low_stock_threshold: "1000" },
];

test("parent, variety, grade and old SKU search identify the exact sellable variants", () => {
  assert.equal(filterVariants(variants, {}, "Almonds").length, 2);
  assert.deepEqual(filterVariants(variants, {}, "ALM-AME-PRM").map(row => row.id), [2]);
  assert.deepEqual(filterVariants(variants, {}, "old-almond").map(row => row.id), [1]);
  assert.ok(variantSearchText(variants[0]).includes("standard"));
});
test("variant filters isolate grade and low-stock rows without merging siblings", () => {
  assert.deepEqual(filterVariants(variants, { parent_product_id: "10", grade_id: "31" }).map(row => row.id), [2]);
  assert.deepEqual(filterVariants(variants, { stock_status: "low" }).map(row => row.id), [2]);
  assert.deepEqual(filterVariants(variants, { status: "inactive" }).map(row => row.id), [3]);
  assert.equal(filterVariants(variants, { status: "all" }).length, 3);
  assert.equal(filterVariants(variants, { category_id: 99 }).length, 0);
});
test("reference price estimates normalize rate bases without changing WAC", () => {
  assert.equal(convertRate("1.875", "g", "kg"), "1875");
  assert.equal(convertRate("2500", "kg", "g"), "2.5");
  assert.deepEqual(pricingEstimate("2500", "1.8", "kg", "g"), { profit: "700", margin: "28" });
  assert.deepEqual(pricingEstimate("150", "100", "box", "box", "box"), { profit: "50", margin: "33.3333333333333333333333" });
});
