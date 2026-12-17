import { api } from "./client";

export const loginRequest = async (email, password) => {
  const response = await api.post("/auth/login", {
    email,
    password,
  });
  return response.data;
};

export const refreshTokenRequest = async (refreshToken) => {
  const response = await api.post("/auth/refresh", {
    refresh_token: refreshToken,
  });
  return response.data;
};

export const logoutRequest = async (refreshToken) => {
  const response = await api.post("/auth/logout", {
    refresh_token: refreshToken,
  });
  return response.data;
};

export const getCurrentUserRequest = async () => {
  const response = await api.get("/auth/me");
  return response.data;
};

export const changePasswordRequest = async (
  currentPassword,
  newPassword,
) => {
  const response = await api.post("/auth/change-password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
  return response.data;
};

export const updateEmailRequest = async (
  newEmail,
  currentPassword,
) => {
  const response = await api.patch("/auth/me/email", {
    new_email: newEmail,
    current_password: currentPassword,
  });
  return response.data;
};
