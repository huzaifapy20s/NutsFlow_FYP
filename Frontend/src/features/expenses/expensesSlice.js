import { createAsyncThunk, createSlice, nanoid } from "@reduxjs/toolkit";
import axiosClient from "../../api/axiosClient";

const initialDraft = {
  expense_date: new Date().toISOString().slice(0, 10),
  expense_category_account_id: "",
  paid_from_account_id: "",
  amount: "0.00",
  description: "",
  reference_number: "",
};

export const fetchExpenses = createAsyncThunk("expenses/fetchExpenses", async (_, { rejectWithValue }) => {
  try {
    const response = await axiosClient.get("/api/expenses");
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch expenses.");
  }
});

export const createExpense = createAsyncThunk("expenses/createExpense", async (_, { getState, rejectWithValue }) => {
  try {
    const payload = getState().expenses.draft;
    const response = payload.id ? await axiosClient.put(`/api/expenses/${payload.id}`, { ...payload, expected_updated_at: payload.updated_at, expected_revision: payload.revision }) : await axiosClient.post("/api/expenses", payload);
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to create expense.");
  }
});

const expensesSlice = createSlice({
  name: "expenses",
  initialState: {
    list: [],
    draft: { ...initialDraft, request_key: nanoid() },
    loading: false,
    submitting: false,
    error: null,
  },
  reducers: {
    setExpenseField: (state, action) => {
      const { field, value } = action.payload;
      state.draft[field] = value;
    },
    setExpenseDraft: (state, action) => { state.draft = action.payload; state.error = null; },
    resetExpenseDraft: (state) => {
      state.error = null;
      state.draft = { ...initialDraft, request_key: nanoid() };
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchExpenses.pending, (state) => {
        state.loading = true;
      })
      .addCase(fetchExpenses.fulfilled, (state, action) => {
        state.loading = false;
        state.list = action.payload;
      })
      .addCase(createExpense.pending, (state) => {
        state.submitting = true;
        state.error = null;
      })
      .addCase(createExpense.fulfilled, (state) => {
        state.submitting = false;
        state.draft = { ...initialDraft, request_key: nanoid() };
      })
      .addCase(createExpense.rejected, (state, action) => {
        state.submitting = false;
        state.error = action.payload;
      });
  },
});

export const { setExpenseField, resetExpenseDraft, setExpenseDraft } = expensesSlice.actions;
export default expensesSlice.reducer;