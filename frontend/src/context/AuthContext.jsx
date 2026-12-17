import { useCallback, useEffect, useMemo, useState } from "react";

import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  registerAuthFailureHandler,
  setTokens,
} from "../api/client";
import {
  getCurrentUserRequest,
  loginRequest,
  logoutRequest,
} from "../api/auth";
import { AuthContext } from "./useAuth";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const unregister = registerAuthFailureHandler(() => {
      setUser(null);
    });

    return unregister;
  }, []);

  useEffect(() => {
    let active = true;

    const restoreSession = async () => {
      const hasToken = Boolean(getAccessToken() || getRefreshToken());
      if (!hasToken) {
        if (active) setLoading(false);
        return;
      }

      try {
        const currentUser = await getCurrentUserRequest();
        if (active) {
          setUser(currentUser);
        }
      } catch {
        clearTokens();
        if (active) {
          setUser(null);
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    restoreSession();

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (email, password) => {
    const tokens = await loginRequest(email, password);
    setTokens(tokens.access_token, tokens.refresh_token);

    try {
      const currentUser = await getCurrentUserRequest();
      setUser(currentUser);
      return currentUser;
    } catch (error) {
      clearTokens();
      setUser(null);
      throw error;
    }
  }, []);

  const logout = useCallback(async () => {
    const refreshToken = getRefreshToken();

    try {
      if (refreshToken) {
        await logoutRequest(refreshToken);
      }
    } catch {
      // Clear local session even if the server-side refresh token already expired.
    } finally {
      clearTokens();
      setUser(null);
    }
  }, []);

  const refreshUser = useCallback(async () => {
    const currentUser = await getCurrentUserRequest();
    setUser(currentUser);
    return currentUser;
  }, []);

  const value = useMemo(
    () => ({
      user,
      role: user?.role || null,
      isAuthenticated: Boolean(user),
      loading,
      login,
      logout,
      refreshUser,
      setUser,
    }),
    [user, loading, login, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
