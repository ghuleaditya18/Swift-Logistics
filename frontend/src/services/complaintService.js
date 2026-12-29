import apiClient from './apiClient'

export async function listComplaints(params = {}, options = {}) {
  const queryParams = {
    page: params.page || 1,
    page_size: params.pageSize || 20,
  }
  if (params.q?.trim()) queryParams.q = params.q.trim()
  if (params.status && params.status !== 'all') queryParams.status = params.status
  if (params.urgency && params.urgency !== 'all') queryParams.urgency = params.urgency
  if (params.breached === true || params.breached === false) {
    queryParams.breached = params.breached
  }
  const response = await apiClient.get('/api/complaints', {
    params: queryParams,
    signal: options.signal,
  })
  return response.data
}

export async function getComplaintDetail(id, options = {}) {
  const response = await apiClient.get(`/api/complaints/${id}`, {
    signal: options.signal,
  })
  return response.data
}

export async function createComplaint(payload) {
  const response = await apiClient.post('/api/complaints', payload)
  return response.data
}

export async function updateComplaint(id, payload) {
  const response = await apiClient.patch(`/api/complaints/${id}`, payload)
  return response.data
}

export async function addComplaintComment(id, text) {
  const response = await apiClient.post(`/api/complaints/${id}/comments`, { text })
  return response.data
}

export async function uploadComplaintAttachment(id, file) {
  const formData = new FormData()
  formData.append('file', file)
  const response = await apiClient.post(
    `/api/complaints/${id}/attachments`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } }
  )
  return response.data
}

export async function downloadComplaintAttachment(complaintId, attachment) {
  const response = await apiClient.get(
    `/api/complaints/${complaintId}/attachments/${attachment.id}`,
    { responseType: 'blob' }
  )
  const url = window.URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', attachment.file_name)
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

export async function runSlaCheck() {
  const response = await apiClient.post('/api/complaints/sla-check')
  return response.data
}

export async function deleteComplaintAttachment(complaintId, attachmentId) {
  await apiClient.delete(
    `/api/complaints/${complaintId}/attachments/${attachmentId}`
  )
}
