import { Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from '../components/layout/AppLayout'
import { ActivitiesPage } from '../pages/ActivitiesPage'
import { AuditLogPage } from '../pages/AuditLogPage'
import { CustomerDuplicatesPage } from '../pages/CustomerDuplicatesPage'
import { CustomerImportPage } from '../pages/CustomerImportPage'
import { CustomerProfilePage } from '../pages/CustomerProfilePage'
import { CustomersPage } from '../pages/CustomersPage'
import { DashboardPage } from '../pages/DashboardPage'
import { FollowUpsPage } from '../pages/FollowUpsPage'
import { LeadsPage } from '../pages/LeadsPage'
import { LoginPage } from '../pages/LoginPage'
import { NotFoundPage } from '../pages/NotFoundPage'
import { SettingsPage } from '../pages/SettingsPage'
import { UserManagementPage } from '../pages/UserManagementPage'
import { ROLES } from '../utils/permissions'
import { ProtectedRoute } from './ProtectedRoute'
import { RoleRoute } from './RoleRoute'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/customers" element={<CustomersPage />} />
          <Route
            path="/customers/:customerId"
            element={<CustomerProfilePage />}
          />
          <Route path="/leads" element={<LeadsPage />} />
          <Route path="/follow-ups" element={<FollowUpsPage />} />
          <Route path="/activities" element={<ActivitiesPage />} />

          <Route element={<RoleRoute allowedRoles={[ROLES.ADMIN]} />}>
            <Route path="/users" element={<UserManagementPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>

          <Route
            element={<RoleRoute allowedRoles={[ROLES.ADMIN, ROLES.MANAGER]} />}
          >
            <Route path="/audit-logs" element={<AuditLogPage />} />
            <Route path="/customers/import" element={<CustomerImportPage />} />
            <Route
              path="/customers/duplicates"
              element={<CustomerDuplicatesPage />}
            />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
