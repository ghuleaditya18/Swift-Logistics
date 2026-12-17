const REFRESH_TOKEN_KEY = 'swift_crm_refresh_token'

let inMemoryAccessToken = null

export function getAccessToken() {
  return inMemoryAccessToken
}

export function getRefreshToken() {
  try {
    return window.sessionStorage.getItem(REFRESH_TOKEN_KEY)
  } catch {
    return null
  }
}

export function setTokens({ accessToken, refreshToken }) {
  inMemoryAccessToken = accessToken || null
  try {
    if (refreshToken) {
      window.sessionStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
    } else {
      window.sessionStorage.removeItem(REFRESH_TOKEN_KEY)
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
}

export function clearTokens() {
  inMemoryAccessToken = null
  try {
    window.sessionStorage.removeItem(REFRESH_TOKEN_KEY)
  } catch {
    // Ignore storage errors in restricted environments
  }
}
