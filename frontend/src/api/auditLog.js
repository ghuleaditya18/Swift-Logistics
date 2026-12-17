import { api } from "./client";

export const getAuditLogs = async (params = {}) => {
  const response = await api.get("/api/v1/audit-log", { params });
  return response.data;
};
