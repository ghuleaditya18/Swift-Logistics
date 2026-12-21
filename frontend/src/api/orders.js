import { api } from "./client";

export const getOrders = async (params = {}) => {
  const response = await api.get("/orders", { params });
  return response.data;
};

export const createOrder = async (payload) => {
  const response = await api.post("/orders", payload);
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
