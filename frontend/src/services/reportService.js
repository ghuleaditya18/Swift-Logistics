import apiClient from './apiClient'

export async function getReportsSummary(options = {}) {
  const response = await apiClient.get('/api/reports/summary', {
    signal: options.signal,
  })
  return response.data
}

export async function exportReportsCsv() {
  const response = await apiClient.get('/api/reports/export', {
    responseType: 'blob',
  })
  const url = window.URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', 'crm_report_summary.csv')
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}
