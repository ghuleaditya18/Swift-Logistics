import { api } from "./client";

export const getDrivers = async (params = {}) => {
  const response = await api.get("/drivers", { params });
  return response.data;
};

export const updateDriver = async (driverId, payload) => {
  const response = await api.patch(`/drivers/${driverId}`, payload);
  return response.data;
};

export const getDriverPerformance = async (driverId) => {
  const response = await api.get(`/drivers/${driverId}/performance`);
  return response.data;
};
