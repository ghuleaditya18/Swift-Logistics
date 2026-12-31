import apiClient from './apiClient'

export async function getCustomerAiSummary(customerId) {
  const response = await apiClient.post(
    `/api/ai/customers/${customerId}/summary`
  )
  return response.data
}

export async function suggestNextFollowUp(customerId) {
  const response = await apiClient.post(
    `/api/ai/customers/${customerId}/suggest-follow-up`
  )
  return response.data
}

export async function confirmAiFollowUp(actionId, payload = {}) {
  const response = await apiClient.post(
    `/api/ai/pending-actions/${actionId}/confirm`,
    payload
  )
  return response.data
}

export async function rejectAiFollowUp(actionId) {
  const response = await apiClient.post(
    `/api/ai/pending-actions/${actionId}/reject`
  )
  return response.data
}

export async function classifyComplaintAi(payload) {
  const response = await apiClient.post('/api/ai/complaints/classify', payload)
  return response.data
}

export async function naturalLanguageCustomerSearch(payload) {
  const response = await apiClient.post('/api/ai/customers/search', payload)
  return response.data
}

export async function chatWithAi(payload) {
  const response = await apiClient.post('/api/ai/chat', payload)
  return response.data
}
