import { api } from "./client";

export const getSettings = async () => {
  const response = await api.get("/api/v1/settings");
  return response.data;
};

export const updateSettings = async (payload) => {
  const response = await api.put("/api/v1/settings", payload);
  return response.data;
};
