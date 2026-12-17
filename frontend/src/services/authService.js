import apiClient from './apiClient'

export async function loginRequest({ email, password }) {
  const response = await apiClient.post('/api/auth/login', {
    email,
    password,
  })
  return response.data
}

export async function logoutRequest(refreshToken) {
  const response = await apiClient.post('/api/auth/logout', {
    refresh_token: refreshToken,
  })
  return response.data
}

export async function getCurrentUserProfile() {
  const response = await apiClient.get('/api/auth/me')
  return response.data
}
