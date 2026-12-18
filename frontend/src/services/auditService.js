import apiClient from './apiClient'

export async function listAuditLogs(params = {}, options = {}) {
  const queryParams = {}

  if (params.userEmail && params.userEmail.trim()) {
    queryParams.user_email = params.userEmail.trim()
  }
  if (params.action && params.action !== 'all') {
    queryParams.action = params.action
  }
  if (params.entityType && params.entityType !== 'all') {
    queryParams.entity_type = params.entityType
  }
  if (params.dateFrom) {
    queryParams.date_from = params.dateFrom
  }
  if (params.dateTo) {
    queryParams.date_to = params.dateTo
  }
  if (params.page) {
    queryParams.page = params.page
  }
  if (params.pageSize) {
    queryParams.page_size = params.pageSize
  }

  const response = await apiClient.get('/api/audit-logs', {
    params: queryParams,
    signal: options.signal,
  })
  return response.data
}
