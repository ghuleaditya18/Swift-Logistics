import { api } from "./client";

export const getOrders = async (params = {}) => {
  const response = await api.get("/orders", { params });
  return response.data;
};

export const getOrderDetail = async (orderId) => {
  const response = await api.get(`/orders/${orderId}`);
  return response.data;
};

export const getOrderDrivers = async (params = {}) => {
  const response = await api.get("/orders/drivers", { params });
  return response.data;
};

export const updateOrderStatus = async (orderId, payload) => {
  const response = await api.post(`/orders/${orderId}/status`, payload);
  return response.data;
};

export const assignOrder = async (orderId, payload) => {
  const response = await api.post(`/orders/${orderId}/assign`, payload);
  return response.data;
};

export const getOrderEvents = async (orderId) => {
  const response = await api.get(`/orders/${orderId}/events`);
  return response.data;
};

export const createOrder = async (payload) => {
  const response = await api.post("/orders", payload);
  return response.data;
};

export const updateOrder = async (orderId, payload) => {
  const response = await api.patch(`/orders/${orderId}`, payload);
  return response.data;
};

export const archiveOrder = async (orderId, payload = {}) => {
  const response = await api.post(`/orders/${orderId}/archive`, payload);
  return response.data;
};

export const bulkArchiveOrders = async (payload) => {
  const response = await api.post("/orders/bulk-archive", payload);
  return response.data;
};

export const restoreOrder = async (orderId) => {
  const response = await api.post(`/orders/${orderId}/restore`);
  return response.data;
};

export const quoteOrder = async (payload) => {
  const response = await api.post("/orders/quote", payload);
  return response.data;
};

export const lookupCustomerByPhone = async (phone) => {
  const response = await api.get("/orders/customers/lookup", {
    params: { phone },
  });
  return response.data;
};

export const searchLocations = async (
  query,
  limit = 5,
  mode = "autocomplete",
) => {
  const response = await api.get("/orders/locations/search", {
    params: { q: query, limit, mode },
  });
  return response.data;
};

export const reverseGeocodeLocation = async (lat, lon) => {
  const response = await api.get("/orders/locations/reverse", {
    params: { lat, lon },
  });
  return response.data;
};

export const getLocationConfig = async () => {
  const response = await api.get("/orders/locations/config");
  return response.data;
};

export const previewOrdersCsv = async (file) => {
  const formData = new FormData();
  formData.append("file", file);
  const response = await api.post("/orders/import/preview", formData, {
    timeout: 60000,
  });
  return response.data;
};

export const confirmOrdersCsv = async (file, expectedChecksum = "") => {
  const formData = new FormData();
  formData.append("file", file);
  if (expectedChecksum) {
    formData.append("expected_checksum", expectedChecksum);
  }
  const response = await api.post("/orders/import/confirm", formData, {
    timeout: 60000,
  });
  return response.data;
};

export const getOrderProofBlob = async (orderId) => {
  const response = await api.get(`/orders/${orderId}/proof`, {
    responseType: "blob",
  });
  return response.data;
};
