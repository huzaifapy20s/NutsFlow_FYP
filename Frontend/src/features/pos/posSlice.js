import { createAsyncThunk, createSlice, nanoid } from "@reduxjs/toolkit";
import { formatInputDecimal, formatDecimal } from "../../utils/formatters";
import axiosClient from "../../api/axiosClient";

import { calculateLine, sumMoney, exceedsQuantity, invoiceTotals, paidAfterDiscountChange } from "../../utils/uom";

const initialState = {
  request_key: nanoid(),
  revision: null,
  correction_reason: "", stock_recovery_confirmed:false, payment_correction_confirmed:false,
  original_paid:"0",
  editingSaleId: null,
  originalQuantities: {},
  discount_amount_override: null,
  tax_amount: "0.00",
  invoice_number: "",
  customer_id: "",
  receipt_account_id: "",
  paid_amount: "0.00",
  payment_method: "cash",
  due_date: "",
  notes: "",
  /** 0–100, applied to line subtotal */
  discount_percent: "0",
  cartItems: [],
  submitting: false,
  error: null,
};

function roundMoney(value) {
  return Math.round((Number.isFinite(value) ? value : 0) * 100) / 100;
}

/** Per-line cent rounding; matches API line totals. */
export function subtotalFromCart(cartItems) {
  return Number(sumMoney(cartItems.map(row => calculateLine(row, row).line_total)));
}

export const submitSale = createAsyncThunk("pos/submitSale", async (_, { getState, rejectWithValue }) => {
  try {
    const state = getState().pos;
    const totals = {};
    for (const row of state.cartItems) {
      const computed = calculateLine(row, row);
      if (computed.error) return rejectWithValue(`${row.item_name}: ${computed.error}`);
      totals[row.item_id] = sumMoney([totals[row.item_id] || "0", computed.base_quantity]);
      if (exceedsQuantity(totals[row.item_id], row.available_stock)) return rejectWithValue(`Insufficient stock for ${row.item_name}.`);
    }
    const customerId = String(state.customer_id || "").trim();
    const subtotal = subtotalFromCart(state.cartItems);
    let pct = Number(String(state.discount_percent ?? "0").replace(/,/g, "."));
    if (!Number.isFinite(pct) || pct < 0) pct = 0;
    if (pct > 100) pct = 100;
    const billTotals = invoiceTotals(String(subtotal), { ...(state.discount_amount_override != null ? {discount:state.discount_amount_override} : {percent:String(pct)}), tax:state.tax_amount || "0" });
    const discount_amount = Number(billTotals.discount);
    const totalAfterDiscount = Number(billTotals.total);
    if (totalAfterDiscount < 0) {
      return rejectWithValue("Invalid discount: total would be negative.");
    }

    let paidNum = Number(String(state.paid_amount ?? "0").replace(/,/g, "."));
    if (!Number.isFinite(paidNum) || paidNum < 0) paidNum = 0;
    if (paidNum > totalAfterDiscount) {
      paidNum = totalAfterDiscount;
    }
    if (!customerId && roundMoney(totalAfterDiscount - paidNum) > 0) {
      return rejectWithValue("Select a customer when the paid amount is less than the bill total.");
    }
    if (!["cash", "bank_transfer"].includes(state.payment_method)) {
      return rejectWithValue("Choose Cash or Bank Account as the payment method.");
    }
    const paidStr = roundMoney(paidNum).toFixed(2);

    const payload = {
      request_key:state.request_key, expected_revision:state.revision, reason:state.correction_reason,
      stock_recovery_confirmed:state.stock_recovery_confirmed, payment_correction_confirmed:state.payment_correction_confirmed,
      invoice_number: state.invoice_number,
      customer_id: customerId || null,
      // The API resolves the active Cash/Bank account from the selected method.
      receipt_account_id: state.editingSaleId ? state.receipt_account_id || null : null,
      paid_amount: paidStr,
      payment_method: state.payment_method,
      due_date: state.due_date || null,
      notes: state.notes,
      discount_amount: String(discount_amount.toFixed(2)),
      tax_amount: state.tax_amount || "0.00",
      sale_items: state.cartItems.map((item) => ({
        item_id: item.item_id,
        quantity: item.quantity,
        unit_price: item.unit_price,
        selected_unit: item.selected_unit,
        pricing_unit: item.pricing_unit,
        selling_mode: item.selling_mode,
        requested_amount: item.selling_mode === "amount" ? item.requested_amount : null,
        actual_measured_quantity: calculateLine(item, item).actual_measured_quantity,
      })),
    };
    const response = state.editingSaleId ? await axiosClient.put(`/api/sales/${state.editingSaleId}`, payload) : await axiosClient.post("/api/sales", payload);
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to submit sale.");
  }
});

const posSlice = createSlice({
  name: "pos",
  initialState,
  reducers: {
    loadBillForEdit: (state, action) => {
      const { bill, items } = action.payload;
      const originalQuantities = {};
      for (const line of bill.sale_items) originalQuantities[line.item_id] = sumMoney([originalQuantities[line.item_id] || "0", line.base_quantity]);
      const cartItems = bill.sale_items.map(line => {
        const item = items.find(i => i.id === line.item_id);
        if (!item) throw new Error("A bill item is no longer available.");
        const row = { ...item, ...line, id:item.id, cart_id:nanoid(),
          quantity:formatInputDecimal(line.entered_quantity || line.quantity), unit_price:formatInputDecimal(line.unit_price),
          actual_measured_quantity:formatInputDecimal(line.actual_measured_quantity),
          stock_quantity:sumMoney([item.stock_quantity, originalQuantities[item.id]]),
          available_stock:sumMoney([item.stock_quantity, originalQuantities[item.id]]) };
        return {...row, ...calculateLine(row,row)};
      });
      return {...initialState, request_key:nanoid(), revision:bill.revision, original_paid:bill.paid_amount, editingSaleId:bill.id, originalQuantities, cartItems, invoice_number:bill.invoice_number,
        customer_id:bill.customer_id ? String(bill.customer_id) : "", receipt_account_id:bill.receipt_account_id ? String(bill.receipt_account_id) : "",
        paid_amount:formatInputDecimal(bill.paid_amount), payment_method:bill.payment_method || "cash", due_date:bill.due_date || "", notes:bill.notes || "",
        discount_percent:Number(bill.subtotal) ? formatDecimal(Number(bill.discount_amount)/Number(bill.subtotal)*100) : "0",
        discount_amount_override:bill.discount_amount, tax_amount:bill.tax_amount || "0"};
    },
    setPosField: (state, action) => {
      const { field, value } = action.payload;
      if (field === "payment_method" && value !== state.payment_method) state.receipt_account_id = "";
      if (field === "discount_percent") {
        const subtotal = sumMoney(state.cartItems.map(row => calculateLine(row, row).line_total));
        state.paid_amount = paidAfterDiscountChange(subtotal, state.discount_percent, value, state.paid_amount, {tax:state.tax_amount || "0", previousDiscount:state.discount_amount_override});
        state.discount_amount_override = null;
      }
      state[field] = value;
    },
    addToCart: (state, action) => {
      const item = action.payload;
      const row = { ...item, cart_id: nanoid(), item_id: item.item_id || item.id,
        item_name: item.item_name, available_stock: item.stock_quantity,
        quantity: item.quantity || "1", selected_unit: item.selected_unit || item.default_selling_unit,
        pricing_unit: item.pricing_unit || item.sale_pricing_unit,
        selling_mode: item.selling_mode || "weight", unit_price: item.unit_price || item.sale_price,
      };
      const calculation = calculateLine(row, row);
      state.cartItems.push({ ...row, ...calculation, entered_quantity: row.quantity });
    },
    updateCartItem: (state, action) => {
      const { itemId, field, value, patch } = action.payload;
      const row = state.cartItems.find((item) => item.cart_id === itemId);
      if (row) {
        if (patch) Object.assign(row, patch);
        else row[field] = value;
        Object.assign(row, calculateLine(row, row), { entered_quantity: row.quantity });
      }
    },
    removeFromCart: (state, action) => {
      state.cartItems = state.cartItems.filter((item) => item.cart_id !== action.payload);
    },
    clearCart: () => {
      return { ...initialState,request_key:nanoid() };
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(submitSale.pending, (state) => {
        state.submitting = true;
        state.error = null;
      })
      .addCase(submitSale.fulfilled, () => {
        return { ...initialState,request_key:nanoid() };
      })
      .addCase(submitSale.rejected, (state, action) => {
        state.submitting = false;
        state.error = action.payload;
      });
  },
});

export const { loadBillForEdit, setPosField, addToCart, updateCartItem, removeFromCart, clearCart } = posSlice.actions;
export default posSlice.reducer;
