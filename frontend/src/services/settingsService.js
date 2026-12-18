import apiClient from './apiClient'

export async function getSettings(options = {}) {
  const response = await apiClient.get('/api/settings', {
    signal: options.signal,
  })
  return response.data
}

export async function updateSettings(payload) {
  const response = await apiClient.patch('/api/settings', payload)
  return response.data
}
