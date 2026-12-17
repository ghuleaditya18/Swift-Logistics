export const ROLES = Object.freeze({
  ADMIN: 'admin',
  MANAGER: 'manager',
  AGENT: 'agent',
})

export const ROLE_LABELS = Object.freeze({
  [ROLES.ADMIN]: 'Administrator',
  [ROLES.MANAGER]: 'Manager',
  [ROLES.AGENT]: 'Agent',
})

export const NAV_ITEMS = [
  {
    key: 'dashboard',
    label: 'Dashboard',
    path: '/dashboard',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'CRM overview and quick module access',
  },
  {
    key: 'customers',
    label: 'Customers',
    path: '/customers',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'Customer accounts and contacts',
  },
  {
    key: 'activities',
    label: 'Activities',
    path: '/activities',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'Calls, follow-ups and notes',
  },
  {
    key: 'users',
    label: 'User Management',
    path: '/users',
    allowedRoles: [ROLES.ADMIN],
    description: 'Users, roles and account access',
  },
  {
    key: 'settings',
    label: 'Settings',
    path: '/settings',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER],
    description: 'Workspace configuration',
  },
]

export function hasAllowedRole(userRole, allowedRoles) {
  if (!allowedRoles || allowedRoles.length === 0) return true
  if (!userRole) return false
  return allowedRoles.includes(userRole)
}

export function getVisibleNavItems(userRole) {
  return NAV_ITEMS.filter((item) => hasAllowedRole(userRole, item.allowedRoles))
}
