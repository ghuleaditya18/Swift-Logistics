import apiClient from './apiClient'

export async function listFollowUps(params = {}, options = {}) {
  const queryParams = {}

  if (params.view) {
    queryParams.view = params.view
  }
  if (params.ownerId) {
    queryParams.owner_id = params.ownerId
  }
  if (params.customerId) {
    queryParams.customer_id = params.customerId
  }
  if (params.leadId) {
    queryParams.lead_id = params.leadId
  }
  if (params.page) {
    queryParams.page = params.page
  }
  if (params.pageSize) {
    queryParams.page_size = params.pageSize
  }

  const response = await apiClient.get('/api/follow-ups', {
    params: queryParams,
    signal: options.signal,
  })
  return response.data
}

export async function getFollowUp(followUpId, options = {}) {
  const response = await apiClient.get(`/api/follow-ups/${followUpId}`, {
    signal: options.signal,
  })
  return response.data
}

export async function createFollowUp(payload) {
  const response = await apiClient.post('/api/follow-ups', payload)
  return response.data
}

export async function updateFollowUp(followUpId, payload) {
  const response = await apiClient.patch(
    `/api/follow-ups/${followUpId}`,
    payload
  )
  return response.data
}

export async function completeFollowUp(followUpId, payload = {}) {
  const response = await apiClient.post(
    `/api/follow-ups/${followUpId}/complete`,
    payload
  )
  return response.data
}
