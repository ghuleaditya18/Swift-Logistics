import apiClient from './apiClient'

export async function listSegments() {
  const response = await apiClient.get('/api/segments')
  return response.data
}

export async function createSegment(payload) {
  const response = await apiClient.post('/api/segments', payload)
  return response.data
}

export async function previewSegment(segmentId) {
  const response = await apiClient.get(`/api/segments/${segmentId}/preview`)
  return response.data
}

export async function listTemplates() {
  const response = await apiClient.get('/api/templates')
  return response.data
}

export async function createTemplate(payload) {
  const response = await apiClient.post('/api/templates', payload)
  return response.data
}

export async function listCampaigns() {
  const response = await apiClient.get('/api/campaigns')
  return response.data
}

export async function createCampaign(payload) {
  const response = await apiClient.post('/api/campaigns', payload)
  return response.data
}

export async function launchCampaign(campaignId) {
  const response = await apiClient.post(`/api/campaigns/${campaignId}/launch`)
  return response.data
}

export async function listOutbox(params = {}) {
  const response = await apiClient.get('/api/outbox', {
    params: {
      campaign_id: params.campaignId,
      status: params.status && params.status !== 'all' ? params.status : undefined,
      page: params.page || 1,
      page_size: params.pageSize || 20,
    },
  })
  return response.data
}

export async function retryOutboxMessage(messageId) {
  const response = await apiClient.post(`/api/outbox/${messageId}/retry`)
  return response.data
}
