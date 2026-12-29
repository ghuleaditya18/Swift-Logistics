import apiClient from './apiClient'

export async function listNotifications(params = {}, options = {}) {
  const response = await apiClient.get('/api/notifications', {
    params: {
      is_read: params.isRead,
      page: params.page || 1,
      page_size: params.pageSize || 20,
    },
    signal: options.signal,
  })
  return response.data
}

export async function markNotificationRead(id) {
  const response = await apiClient.patch(`/api/notifications/${id}/read`)
  return response.data
}

export async function markAllNotificationsRead() {
  const response = await apiClient.post('/api/notifications/read-all')
  return response.data
}
