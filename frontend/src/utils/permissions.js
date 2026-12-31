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
    key: 'leads',
    label: 'Leads',
    path: '/leads',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'Sales pipeline and stage tracking',
  },
  {
    key: 'follow-ups',
    label: 'Follow-ups',
    path: '/follow-ups',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'Overdue, today and upcoming follow-ups',
  },
  {
    key: 'complaints',
    label: 'Complaints',
    path: '/complaints',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'SLA tracking, comments and attachments',
  },
  {
    key: 'ai-classification',
    label: 'AI Classification',
    path: '/ai-classification',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'Smart complaint categorization preview',
  },
  {
    key: 'notifications',
    label: 'Notifications',
    path: '/notifications',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER, ROLES.AGENT],
    description: 'In-app alerts and SLA escalations',
  },
  {
    key: 'campaigns',
    label: 'Campaigns',
    path: '/campaigns',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER],
    description: 'Segments, templates and outbox',
  },
  {
    key: 'reports',
    label: 'Reports',
    path: '/reports',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER],
    description: 'CRM metrics, SLA and CSV exports',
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
    key: 'audit-logs',
    label: 'Audit Log',
    path: '/audit-logs',
    allowedRoles: [ROLES.ADMIN, ROLES.MANAGER],
    description: 'Team activity and change history',
  },
  {
    key: 'settings',
    label: 'Settings',
    path: '/settings',
    allowedRoles: [ROLES.ADMIN],
    description: 'CRM configuration and SLAs',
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
