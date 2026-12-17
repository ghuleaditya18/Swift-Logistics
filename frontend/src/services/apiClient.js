import axios from 'axios'
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
} from '../utils/tokenStorage'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 15000,
})

let inFlightRefreshPromise = null
let authFailureHandler = null

export function setAuthFailureHandler(handler) {
  authFailureHandler = handler
}

function isAuthEndpoint(url = '') {
  return (
    url.includes('/api/auth/login') ||
    url.includes('/api/auth/refresh') ||
    url.includes('/api/auth/logout')
  )
}

export async function refreshAccessToken() {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise
  }

  const refreshToken = getRefreshToken()
  if (!refreshToken) {
    return Promise.reject(new Error('No refresh token available'))
  }

  inFlightRefreshPromise = axios
    .post(
      `${API_BASE_URL}/api/auth/refresh`,
      { refresh_token: refreshToken },
      {
        headers: { 'Content-Type': 'application/json' },
        timeout: 15000,
      }
    )
    .then((response) => {
      const { access_token: accessToken, refresh_token: nextRefreshToken } =
        response.data
      if (!accessToken || !nextRefreshToken) {
        throw new Error('Malformed refresh token response')
      }
      setTokens({ accessToken, refreshToken: nextRefreshToken })
      return accessToken
    })
    .catch((error) => {
      clearTokens()
      if (typeof authFailureHandler === 'function') {
        authFailureHandler()
      }
      throw error
    })
    .finally(() => {
      inFlightRefreshPromise = null
    })

  return inFlightRefreshPromise
}

apiClient.interceptors.request.use(
  (config) => {
    const token = getAccessToken()
    if (token && !config.headers.Authorization) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config
    const status = error.response?.status

    if (
      !originalRequest ||
      status !== 401 ||
      originalRequest._retry ||
      isAuthEndpoint(originalRequest.url)
    ) {
      return Promise.reject(error)
    }

    if (!getRefreshToken()) {
      clearTokens()
      if (typeof authFailureHandler === 'function') {
        authFailureHandler()
      }
      return Promise.reject(error)
    }

    originalRequest._retry = true

    try {
      const newAccessToken = await refreshAccessToken()
      originalRequest.headers = originalRequest.headers || {}
      originalRequest.headers.Authorization = `Bearer ${newAccessToken}`
      return apiClient(originalRequest)
    } catch (refreshError) {
      return Promise.reject(refreshError)
    }
  }
)

export default apiClient
