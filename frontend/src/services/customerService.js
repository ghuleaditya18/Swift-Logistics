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

export async function getCustomerProfile(customerId, options = {}) {
  const response = await apiClient.get(`/api/customers/${customerId}/profile`, {
    signal: options.signal,
  })
  return response.data
}

export async function listCustomerActivities(
  customerId,
  params = {},
  options = {}
) {
  const queryParams = {}
  if (params.type && params.type !== 'all') {
    queryParams.type = params.type
  }
  if (params.page) {
    queryParams.page = params.page
  }
  if (params.pageSize) {
    queryParams.page_size = params.pageSize
  }

  const response = await apiClient.get(
    `/api/customers/${customerId}/activities`,
    {
      params: queryParams,
      signal: options.signal,
    }
  )
  return response.data
}

export async function createCustomerActivity(customerId, payload) {
  const response = await apiClient.post(
    `/api/customers/${customerId}/activities`,
    payload
  )
  return response.data
}

export async function updateCustomerNote(customerId, activityId, payload) {
  const response = await apiClient.patch(
    `/api/customers/${customerId}/activities/${activityId}`,
    payload
  )
  return response.data
}

export async function previewCustomerImport(file) {
  const formData = new FormData()
  formData.append('file', file)
  const response = await apiClient.post(
    '/api/customers/imports/preview',
    formData,
    {
      headers: { 'Content-Type': 'multipart/form-data' },
    }
  )
  return response.data
}

export async function startCustomerImport(importId, columnMapping) {
  const response = await apiClient.post(
    `/api/customers/imports/${importId}/start`,
    { column_mapping: columnMapping }
  )
  return response.data
}

export async function listCustomerImports(params = {}, options = {}) {
  const response = await apiClient.get('/api/customers/imports', {
    params: {
      page: params.page || 1,
      page_size: params.pageSize || 10,
    },
    signal: options.signal,
  })
  return response.data
}

export async function getCustomerImport(importId, options = {}) {
  const response = await apiClient.get(`/api/customers/imports/${importId}`, {
    signal: options.signal,
  })
  return response.data
}

export async function downloadImportErrorCsv(importId) {
  const response = await apiClient.get(
    `/api/customers/imports/${importId}/errors`,
    { responseType: 'blob' }
  )
  const url = window.URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', `import_${importId}_errors.csv`)
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

export async function listDuplicateCustomers(params = {}, options = {}) {
  const response = await apiClient.get('/api/customers/duplicates', {
    params: {
      page: params.page || 1,
      page_size: params.pageSize || 20,
    },
    signal: options.signal,
  })
  return response.data
}

export async function mergeCustomers(payload) {
  const response = await apiClient.post('/api/customers/merge', payload)
  return response.data
}

export async function exportCustomersCsv(params = {}) {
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

  const response = await apiClient.get('/api/customers/export', {
    params: queryParams,
    responseType: 'blob',
  })

  const url = window.URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', 'customers_export.csv')
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

export async function eraseCustomer(customerId, payload = {}) {
  const response = await apiClient.post(
    `/api/customers/${customerId}/erase`,
    payload
  )
  return response.data
}
