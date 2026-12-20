import { createAsyncThunk, createSlice } from "@reduxjs/toolkit";
import axiosClient from "../../api/axiosClient";

export const fetchProfitLoss = createAsyncThunk("reports/fetchProfitLoss", async (filters = {}, { rejectWithValue, signal }) => {
  try {
    const response = await axiosClient.get("/api/reports/profit-loss", { params: filters, signal });
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch profit/loss.");
  }
});

export const fetchSalesReport = createAsyncThunk("reports/fetchSalesReport", async (filters, { getState, rejectWithValue }) => {
  try {
    const period = getState().reports.salesPeriod;
    const response = await axiosClient.get("/api/reports/sales", { params: { period, ...(filters || {}) } });
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch sales report.");
  }
});

export const fetchStockReport = createAsyncThunk("reports/fetchStockReport", async (_, { rejectWithValue }) => {
  try {
    const response = await axiosClient.get("/api/reports/stock");
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch stock report.");
  }
});

export const fetchRecentBills = createAsyncThunk("reports/fetchRecentBills", async (_, { rejectWithValue }) => {
  try {
    const response = await axiosClient.get("/api/sales");
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch recent bills.");
  }
});

export const fetchBestSelling = createAsyncThunk("reports/fetchBestSelling", async (options = 20, { rejectWithValue }) => {
  try {
    const response = await axiosClient.get("/api/reports/best-selling", { params: typeof options === "object" ? { limit: options.limit || 20, ...(options.filters || {}) } : { limit: options } });
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch best-selling products.");
  }
});

export const fetchIncomeStatement = createAsyncThunk("reports/fetchIncomeStatement", async (filters = {}, { rejectWithValue, signal }) => {
  try {
    const response = await axiosClient.get("/api/reports/income-statement", { params: filters, signal });
    return response.data.data;
  } catch (error) {
    return rejectWithValue(error.response?.data?.message || "Failed to fetch income statement.");
  }
});

const reportsSlice = createSlice({
  name: "reports",
  initialState: {
    profitLoss: null,
    salesReport: [],
    stockReport: [],
    recentBills: [],
    bestSelling: [],
    incomeStatement: null,
    salesPeriod: "daily",
    loading: false,
    error: null,
  },
  reducers: {
    setSalesPeriod: (state, action) => {
      state.salesPeriod = action.payload;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchProfitLoss.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchProfitLoss.fulfilled, (state, action) => {
        state.loading = false;
        state.profitLoss = action.payload;
      })
      .addCase(fetchProfitLoss.rejected, (state, action) => {
        if (action.meta.aborted) return;
        state.loading = false;
        state.error = action.payload;
      })
      .addCase(fetchSalesReport.fulfilled, (state, action) => {
        state.salesReport = action.payload;
      })
      .addCase(fetchStockReport.fulfilled, (state, action) => {
        state.stockReport = action.payload;
      })
      .addCase(fetchRecentBills.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchRecentBills.fulfilled, (state, action) => {
        state.loading = false;
        state.recentBills = action.payload;
      })
      .addCase(fetchRecentBills.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
      })
      .addCase(fetchBestSelling.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchBestSelling.fulfilled, (state, action) => {
        state.loading = false;
        state.bestSelling = Array.isArray(action.payload) ? action.payload : [];
      })
      .addCase(fetchBestSelling.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
      })
      .addCase(fetchIncomeStatement.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchIncomeStatement.fulfilled, (state, action) => {
        state.loading = false;
        state.incomeStatement = action.payload;
      })
      .addCase(fetchIncomeStatement.rejected, (state, action) => {
        if (action.meta.aborted) return;
        state.loading = false;
        state.error = action.payload;
      });
  },
});

export const { setSalesPeriod } = reportsSlice.actions;
export default reportsSlice.reducer;
