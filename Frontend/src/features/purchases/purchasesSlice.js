import { formatInputDecimal } from "../../utils/formatters";
import { createAsyncThunk, createSlice, nanoid } from "@reduxjs/toolkit";
import axiosClient from "../../api/axiosClient";

const initialDraft = {
  supplier_id: "",
  payment_account_id: "",
  invoice_number: "",
  discount_amount: "0.00",
  paid_amount: "0.00",
  payment_method: "cash",
  due_date: "",
  notes: "",
  purchase_items: [{ item_id: "", quantity: "0.00", unit_cost: "0.00" }],
};
const newDraft = () => ({...initialDraft, request_key:nanoid(), purchase_items:initialDraft.purchase_items.map(row=>({...row}))});

export const fetchPurchases = createAsyncThunk("purchases/fetchPurchases", async (_, { rejectWithValue }) => {
  try {
    const response = await axiosClient.get("/api/purchases");
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch purchases.");
  }
});

export const submitPurchase = createAsyncThunk("purchases/submitPurchase", async (purchaseDraft, { getState, rejectWithValue }) => {
  try {
    const payload = purchaseDraft ?? getState().purchases.draft;
    const response = await axiosClient.post("/api/purchases", payload);
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to submit purchase.");
  }
});

export const updatePurchase = createAsyncThunk(
  "purchases/updatePurchase",
  async ({ purchaseId, payload }, { rejectWithValue }) => {
    try {
      const response = await axiosClient.put(`/api/purchases/${purchaseId}`, payload);
      return response.data.data;
    } catch (error) {
      return rejectWithValue(error.response?.data?.message || "Failed to update purchase.");
    }
  }
);

const purchasesSlice = createSlice({
  name: "purchases",
  initialState: {
    list: [],
    draft: newDraft(),
    loading: false,
    submitting: false,
    error: null,
  },
  reducers: {
    setPurchaseField: (state, action) => {
      const { field, value } = action.payload;
      state.draft[field] = value;
    },
    setPurchaseDraft: (state, action) => {
      state.draft = { ...action.payload, due_date: action.payload.due_date || "", purchase_items: action.payload.purchase_items.map(row => ({
        ...row, quantity: formatInputDecimal(row.quantity), unit_cost: formatInputDecimal(row.unit_cost),
      })) };
      for (const name of ["discount_amount", "tax_amount", "paid_amount"]) {
        if (state.draft[name] != null) state.draft[name] = formatInputDecimal(state.draft[name]);
      }
    },
    addPurchaseLine: (state) => {
      state.draft.purchase_items.push({ item_id: "", quantity: "0.00", unit_cost: "0.00" });
    },
    updatePurchaseLine: (state, action) => {
      const { index, field, value } = action.payload;
      state.draft.purchase_items[index][field] = value;
    },
    removePurchaseLine: (state, action) => {
      if (state.draft.purchase_items.length > 1) {
        state.draft.purchase_items.splice(action.payload, 1);
      }
    },
    resetPurchaseDraft: (state) => {
      state.draft = newDraft();
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchPurchases.pending, (state) => {
        state.loading = true;
      })
      .addCase(fetchPurchases.fulfilled, (state, action) => {
        state.loading = false;
        state.list = action.payload;
      })
      .addCase(submitPurchase.pending, (state) => {
        state.submitting = true;
        state.error = null;
      })
      .addCase(submitPurchase.fulfilled, (state) => {
        state.submitting = false;
        state.draft = newDraft();
      })
      .addCase(submitPurchase.rejected, (state, action) => {
        state.submitting = false;
        state.error = action.payload;
      })
      .addCase(updatePurchase.pending, (state) => {
        state.submitting = true;
        state.error = null;
      })
      .addCase(updatePurchase.fulfilled, (state) => {
        state.submitting = false;
        state.draft = newDraft();
      })
      .addCase(updatePurchase.rejected, (state, action) => {
        state.submitting = false;
        state.error = action.payload;
      });
  },
});

export const { setPurchaseField, setPurchaseDraft, addPurchaseLine, updatePurchaseLine, removePurchaseLine, resetPurchaseDraft } =
  purchasesSlice.actions;
export default purchasesSlice.reducer;
