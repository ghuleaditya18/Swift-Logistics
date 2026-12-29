import apiClient from './apiClient'

export async function listLeads(params = {}, options = {}) {
  const queryParams = {}

  if (params.q && params.q.trim()) {
    queryParams.q = params.q.trim()
  }
  if (params.stage && params.stage !== 'all') {
    queryParams.stage = params.stage
  }
  if (params.ownerId) {
    queryParams.owner_id = params.ownerId
  }
  if (params.page) {
    queryParams.page = params.page
  }
  if (params.pageSize) {
    queryParams.page_size = params.pageSize
  }

  const response = await apiClient.get('/api/leads', {
    params: queryParams,
    signal: options.signal,
  })
  return response.data
}

export async function getLead(leadId, options = {}) {
  const response = await apiClient.get(`/api/leads/${leadId}`, {
    signal: options.signal,
  })
  return response.data
}

export async function createLead(payload) {
  const response = await apiClient.post('/api/leads', payload)
  return response.data
}

export async function updateLead(leadId, payload) {
  const response = await apiClient.patch(`/api/leads/${leadId}`, payload)
  return response.data
}

export async function createLeadActivity(leadId, payload) {
  const response = await apiClient.post(
    `/api/leads/${leadId}/activities`,
    payload
  )
  return response.data
}

export async function changeLeadStage(leadId, payload) {
  const response = await apiClient.post(`/api/leads/${leadId}/stage`, payload)
  return response.data
}
