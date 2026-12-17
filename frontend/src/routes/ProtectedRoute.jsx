import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { LoadingIndicator } from '../components/ui'
import { useAuth } from '../hooks/useAuth'

export function ProtectedRoute() {
  const { isAuthenticated, isInitializing } = useAuth()
  const location = useLocation()

  if (isInitializing) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-slate-50">
        <LoadingIndicator fullPage label="Restoring your CRM session..." />
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  return <Outlet />
}
