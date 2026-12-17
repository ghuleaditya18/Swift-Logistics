import { ROLE_LABELS } from './permissions'

export function formatRole(role) {
  return ROLE_LABELS[role] || role || 'Unknown'
}

export function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en-IN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

export function isUserLocked(user) {
  if (!user?.locked_until) return false
  return new Date(user.locked_until).getTime() > Date.now()
}

export function extractApiError(error, fallback = 'An unexpected error occurred.') {
  if (!error) return fallback

  const detail = error.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item?.msg) {
          const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : null
          return field && field !== 'body' ? `${field}: ${item.msg}` : item.msg
        }
        return null
      })
      .filter(Boolean)
    if (messages.length > 0) {
      return messages.join('. ')
    }
  }

  if (error.message === 'Network Error') {
    return 'Unable to reach the server. Please verify the backend API is running.'
  }

  return error.message || fallback
}
