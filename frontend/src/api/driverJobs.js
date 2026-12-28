import { api } from "./client";

export const getDriverJobs = async () => {
  const response = await api.get("/driver/jobs");
  return response.data;
};

export const getDriverJobDetail = async (orderId) => {
  const response = await api.get(`/driver/jobs/${orderId}`);
  return response.data;
};

export const acceptDriverJob = async (orderId, payload = {}) => {
  const response = await api.post(`/driver/jobs/${orderId}/accept`, payload);
  return response.data;
};

export const releaseDriverJob = async (orderId, payload) => {
  const response = await api.post(`/driver/jobs/${orderId}/release`, payload);
  return response.data;
};

export const startDriverJob = async (orderId, payload = {}) => {
  const response = await api.post(`/driver/jobs/${orderId}/start`, payload);
  return response.data;
};

export const failDriverJob = async (orderId, payload) => {
  const response = await api.post(`/driver/jobs/${orderId}/fail`, payload);
  return response.data;
};

export const deliverDriverJob = async (orderId, formData) => {
  const response = await api.post(`/driver/jobs/${orderId}/deliver`, formData);
  return response.data;
};
