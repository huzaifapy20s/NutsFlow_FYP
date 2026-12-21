import axios from "axios";
import { notify } from "../utils/notifications";
import { successNotice, errorNotice } from "../utils/requestNotifications";

const axiosClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "http://localhost:5000",
  headers: {
    "Content-Type": "application/json",
  },
});

axiosClient.interceptors.request.use((config) => {
  const session = localStorage.getItem("dfms_auth");
  if (session) {
    const parsed = JSON.parse(session);
    if (parsed?.accessToken) {
      config.headers.Authorization = `Bearer ${parsed.accessToken}`;
    }
  }
  return config;
});

axiosClient.interceptors.response.use(response => {
  const method = response.config.method?.toLowerCase();
  const url = response.config.url || "";
  if (["post", "put", "delete", "patch"].includes(method) && !url.includes("sku-preview") && !url.endsWith("/purchases/preview") && !url.includes("/auth/")) {
    window.dispatchEvent(new Event("nutsflow:records-changed"));
  }
  const message = successNotice(response.config, response.data?.message);
  if (message) notify.success(message);
  return response;
}, error => {
  const message = errorNotice(error.config, error.response?.status, error.response?.data?.message, error.code);
  if (message) notify.error(message);
  return Promise.reject(error);
});

export default axiosClient;
