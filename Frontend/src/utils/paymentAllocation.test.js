import test from "node:test";
import assert from "node:assert/strict";
import { allocatePayment } from "./paymentAllocation.js";

test("5000 invoice paid 3000 allocates exactly 3000 without an advance", () => {
  assert.deepEqual(allocatePayment([{ id: 23, balance_due: "5000" }], "3000", 23), { 23: "3000.00" });
});
test("invoice selection takes priority and only excess becomes an advance", () => {
  const invoices = [{ id: 1, balance_due: "2000" }, { id: 2, balance_due: "5000" }];
  assert.deepEqual(allocatePayment(invoices, "6000", 2), { 1: "1000.00", 2: "5000.00" });
  assert.deepEqual(allocatePayment(invoices, "8000", 2), { 1: "2000.00", 2: "5000.00" });
});
test("changing payment amount recalculates allocation in cents", () => {
  assert.deepEqual(allocatePayment([{ id: 23, balance_due: "5000" }], "1000.25", 23), { 23: "1000.25" });
  assert.deepEqual(allocatePayment([{ id: 23, balance_due: "5000" }], "", 23), {});
});
