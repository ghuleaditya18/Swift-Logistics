import apiClient from './apiClient'

export async function listUsers(params = {}, options = {}) {
  const queryParams = {}

  if (params.search && params.search.trim()) {
    queryParams.search = params.search.trim()
  }
  if (params.role && params.role !== 'all') {
    queryParams.role = params.role
  }
  if (params.status === 'active') {
    queryParams.is_active = true
  } else if (params.status === 'inactive') {
    queryParams.is_active = false
  }
  if (params.page) {
    queryParams.page = params.page
  }
  if (params.pageSize) {
    queryParams.page_size = params.pageSize
  }

  const response = await apiClient.get('/api/users', {
    params: queryParams,
    signal: options.signal,
  })
  return response.data
}

export async function createUser(payload) {
  const response = await apiClient.post('/api/users', payload)
  return response.data
}

export async function updateUser(userId, payload) {
  const response = await apiClient.patch(`/api/users/${userId}`, payload)
  return response.data
}

export async function updateUserStatus(userId, isActive) {
  const response = await apiClient.patch(`/api/users/${userId}/status`, {
    is_active: isActive,
  })
  return response.data
}

export async function updateUserRole(userId, role) {
  const response = await apiClient.patch(`/api/users/${userId}/role`, {
    role,
  })
  return response.data
}

export async function getMyProfile(options = {}) {
  const response = await apiClient.get('/api/users/me', {
    signal: options.signal,
  })
  return response.data
}

export async function updateMyProfile(payload) {
  const response = await apiClient.patch('/api/users/me', payload)
  return response.data
}

export async function uploadMyAvatar(file) {
  const formData = new FormData()
  formData.append('file', file)
  const response = await apiClient.post('/api/users/me/avatar', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return response.data
}

export async function deleteMyAvatar() {
  const response = await apiClient.delete('/api/users/me/avatar')
  return response.data
}
