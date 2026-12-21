import apiClient from './apiClient'

export async function listCustomers(params = {}, options = {}) {
  const queryParams = {}

  if (params.q && params.q.trim()) {
    queryParams.q = params.q.trim()
  }
  if (params.status && params.status !== 'all') {
    queryParams.status = params.status
  }
  if (params.priority && params.priority !== 'all') {
    queryParams.priority = params.priority
  }
  if (params.tag && params.tag.trim()) {
    queryParams.tag = params.tag.trim()
  }
  if (params.owner && params.owner.trim()) {
    queryParams.owner = params.owner.trim()
  }
  if (params.contactedBefore) {
    queryParams.contacted_before = params.contactedBefore
  }
  if (params.sortBy) {
    queryParams.sort_by = params.sortBy
  }
  if (params.sortOrder) {
    queryParams.sort_order = params.sortOrder
  }
  if (params.page) {
    queryParams.page = params.page
  }
  if (params.pageSize) {
    queryParams.page_size = params.pageSize
  }

  const response = await apiClient.get('/api/customers', {
    params: queryParams,
    signal: options.signal,
  })
  return response.data
}
