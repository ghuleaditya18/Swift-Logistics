import { api } from "./client";

export const getNotifications = async (params = {}) => {
  const response = await api.get("/notifications", { params });
  return response.data;
};

export const getNotificationDetails = async (notificationId) => {
  const response = await api.get(`/notifications/${notificationId}`);
  return response.data;
};

export const resendNotification = async (notificationId, payload = null) => {
  const response = await api.post(
    `/notifications/${notificationId}/resend`,
    payload || undefined,
  );
  return response.data;
};
