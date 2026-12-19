import { createAsyncThunk, createSlice } from "@reduxjs/toolkit";
import axiosClient from "../../api/axiosClient";

export const fetchCatalog = createAsyncThunk("catalog/fetch", async (_, { rejectWithValue }) => {
  try { return (await axiosClient.get("/api/catalog/lookup")).data.data; }
  catch (error) { return rejectWithValue(error.response?.data?.message || "Unable to load product catalog."); }
});
export const saveCatalogRecord = createAsyncThunk("catalog/save", async ({ kind, id, payload }, { dispatch, rejectWithValue }) => {
  try {
    const response = id ? await axiosClient.put(`/api/catalog/${kind}/${id}`, payload) : await axiosClient.post(`/api/catalog/${kind}`, payload);
    await dispatch(fetchCatalog()).unwrap();
    return response.data.data;
  } catch (error) { return rejectWithValue(error.response?.data?.message || String(error)); }
});
export const deleteCatalogRecord = createAsyncThunk("catalog/delete", async ({ kind, id }, { dispatch, rejectWithValue }) => {
  try { await axiosClient.delete(`/api/catalog/${kind}/${id}`); await dispatch(fetchCatalog()).unwrap(); return id; }
  catch (error) { return rejectWithValue(error.response?.data?.message || "Unable to delete catalog record."); }
});
const catalogSlice = createSlice({ name: "catalog", initialState: {
  categories: [], products: [], varieties: [], grades: [], loading: false, error: null,
}, reducers: {}, extraReducers: builder => builder
  .addCase(fetchCatalog.pending, state => { state.loading = true; state.error = null; })
  .addCase(fetchCatalog.fulfilled, (state, action) => { Object.assign(state, action.payload); state.loading = false; })
  .addCase(fetchCatalog.rejected, (state, action) => { state.loading = false; state.error = action.payload; }),
});
export default catalogSlice.reducer;
