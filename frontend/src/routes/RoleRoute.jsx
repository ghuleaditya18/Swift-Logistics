import { Outlet } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { UnauthorizedPage } from '../pages/UnauthorizedPage'
import { hasAllowedRole } from '../utils/permissions'

export function RoleRoute({ allowedRoles }) {
  const { user } = useAuth()

  if (!hasAllowedRole(user?.role, allowedRoles)) {
    return <UnauthorizedPage />
  }

  return <Outlet />
}
