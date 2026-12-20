import { createAsyncThunk, createSlice, nanoid } from "@reduxjs/toolkit";
import axiosClient from "../../api/axiosClient";

import { calculateLine, sumMoney, exceedsQuantity, invoiceTotals, paidAfterDiscountChange } from "../../utils/uom";

const initialState = {
  invoice_number: "",
  customer_id: "",
  receipt_account_id: "",
  paid_amount: "0.00",
  payment_method: "cash",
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
    const discount_amount = Number(invoiceTotals(String(subtotal), { percent: String(pct) }).discount);
    const totalAfterDiscount = roundMoney(subtotal - discount_amount);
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
      invoice_number: state.invoice_number,
      customer_id: customerId || null,
      // The API resolves the active Cash/Bank account from the selected method.
      receipt_account_id: null,
      paid_amount: paidStr,
      payment_method: state.payment_method,
      notes: state.notes,
      discount_amount: String(discount_amount.toFixed(2)),
      tax_amount: "0.00",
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
    const response = await axiosClient.post("/api/sales", payload);
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to submit sale.");
  }
});

const posSlice = createSlice({
  name: "pos",
  initialState,
  reducers: {
    setPosField: (state, action) => {
      const { field, value } = action.payload;
      if (field === "discount_percent") {
        const subtotal = sumMoney(state.cartItems.map(row => calculateLine(row, row).line_total));
        state.paid_amount = paidAfterDiscountChange(subtotal, state.discount_percent, value, state.paid_amount);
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
      return { ...initialState };
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(submitSale.pending, (state) => {
        state.submitting = true;
        state.error = null;
      })
      .addCase(submitSale.fulfilled, () => {
        return { ...initialState };
      })
      .addCase(submitSale.rejected, (state, action) => {
        state.submitting = false;
        state.error = action.payload;
      });
  },
});

export const { setPosField, addToCart, updateCartItem, removeFromCart, clearCart } = posSlice.actions;
export default posSlice.reducer;
