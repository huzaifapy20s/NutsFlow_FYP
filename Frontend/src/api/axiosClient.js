import axios from "axios";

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
  return response;
});

export default axiosClient;
