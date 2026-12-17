import { api } from "./client";

export const getUsers = async (params = {}) => {
  const response = await api.get("/users", { params });
  return response.data;
};

export const createUser = async (payload) => {
  const response = await api.post("/users", payload);
  return response.data;
};

export const updateUser = async (userId, payload) => {
  const response = await api.patch(
    `/users/${userId}`,
    payload
  );

  return response.data;
};

export const deactivateUser = async (userId) => {
  const response = await api.patch(
    `/users/${userId}/deactivate`
  );

  return response.data;
};

export const deleteUser = async (userId) => {
  const response = await api.delete(
    `/users/${userId}`
  );

  return response.data;
};