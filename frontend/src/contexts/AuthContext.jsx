import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  refreshAccessToken,
  setAuthFailureHandler,
} from '../services/apiClient'
import {
  getCurrentUserProfile,
  loginRequest,
  logoutRequest,
} from '../services/authService'
import {
  clearTokens,
  getRefreshToken,
  setTokens,
} from '../utils/tokenStorage'
import { AuthContext } from './authContextValue'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [isInitializing, setIsInitializing] = useState(true)
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  const handleAuthFailure = useCallback(() => {
    clearTokens()
    setUser(null)
  }, [])

  useEffect(() => {
    setAuthFailureHandler(handleAuthFailure)
    return () => setAuthFailureHandler(null)
  }, [handleAuthFailure])

  useEffect(() => {
    let isMounted = true

    async function initializeSession() {
      const existingRefreshToken = getRefreshToken()
      if (!existingRefreshToken) {
        if (isMounted) setIsInitializing(false)
        return
      }

      try {
        await refreshAccessToken()
        const profile = await getCurrentUserProfile()
        if (isMounted) {
          setUser(profile)
        }
      } catch {
        clearTokens()
        if (isMounted) {
          setUser(null)
        }
      } finally {
        if (isMounted) {
          setIsInitializing(false)
        }
      }
    }

    initializeSession()
    return () => {
      isMounted = false
    }
  }, [])

  const login = useCallback(async ({ email, password }) => {
    const tokens = await loginRequest({ email, password })
    setTokens({
      accessToken: tokens.access_token,
      refreshToken: tokens.refresh_token,
    })

    try {
      const profile = await getCurrentUserProfile()
      setUser(profile)
      return profile
    } catch (error) {
      clearTokens()
      setUser(null)
      throw error
    }
  }, [])

  const logout = useCallback(async () => {
    setIsLoggingOut(true)
    const refreshToken = getRefreshToken()

    try {
      if (refreshToken) {
        await logoutRequest(refreshToken)
      }
    } catch {
      // Clear local session even if token was already expired or revoked
    } finally {
      clearTokens()
      setUser(null)
      setIsLoggingOut(false)
    }
  }, [])

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isInitializing,
      isLoggingOut,
      login,
      logout,
    }),
    [user, isInitializing, isLoggingOut, login, logout]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
