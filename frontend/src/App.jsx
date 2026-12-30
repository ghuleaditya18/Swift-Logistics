import { lazy, Suspense } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { ShieldAlert } from "lucide-react";

import { AuthProvider } from "./context/AuthContext.jsx";
import { ThemeProvider } from "./context/ThemeContext.jsx";
import { getDefaultRouteForRole, useAuth } from "./context/useAuth.js";
import Button from "./components/common/Button";
import Login from "./pages/auth/Login";

const AppLayout = lazy(() => import("./components/layout/AppLayout"));
const Dashboard = lazy(() => import("./pages/dashboard/Dashboard"));
const Users = lazy(() => import("./pages/users/Users"));
const Drivers = lazy(() => import("./pages/drivers/Drivers"));
const Notifications = lazy(() => import("./pages/notifications/Notifications"));
const Orders = lazy(() => import("./pages/orders/Orders"));
const OrderDetails = lazy(() => import("./pages/orders/OrderDetails"));
const NewOrder = lazy(() => import("./pages/orders/NewOrder"));
const Settings = lazy(() => import("./pages/settings/Settings"));
const AuditLog = lazy(() => import("./pages/auditLog/AuditLog"));
const DriverDashboard = lazy(() => import("./pages/driver/DriverDashboard"));
const DriverJobDetails = lazy(() => import("./pages/driver/DriverJobDetails"));
const DriverLocationPage = lazy(() => import("./pages/driver/DriverLocationPage"));
const LiveMap = lazy(() => import("./pages/liveMap/LiveMap"));
const PublicOrderTracking = lazy(
  () => import("./pages/tracking/PublicOrderTracking"),
);
const DialogTest = lazy(() => import("./pages/dashboard/DialogTest"));

function SessionLoadingScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F5F7FC] p-6">
      <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-5 py-4 text-sm font-medium text-slate-600 shadow-xs">
        <span className="data-table__spinner" />
        <span>Verifying session...</span>
      </div>
    </div>
  );
}

function AccessDenied() {
  const navigate = useNavigate();
  const { role } = useAuth();
  const fallbackRoute = getDefaultRouteForRole(role);

  return (
    <section
      role="alert"
      className="mx-auto my-8 max-w-lg rounded-xl border border-red-200 bg-white p-6 text-center shadow-xs"
    >
      <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-red-50 text-red-600">
        <ShieldAlert size={24} />
      </div>
      <h2 className="text-lg font-bold text-[#111A33]">Access Denied</h2>
      <p className="mt-1.5 text-sm text-slate-500">
        Your current role ({role || "unknown"}) does not have permission to view
        this page.
      </p>
      <div className="mt-5 flex justify-center">
        <Button onClick={() => navigate(fallbackRoute, { replace: true })}>
          Return to Workspace
        </Button>
      </div>
    </section>
  );
}

function ProtectedRoute({ allowedRoles, children }) {
  const location = useLocation();
  const { isAuthenticated, loading, role } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(role)) {
    return <AccessDenied />;
  }

  return children;
}

function PublicOnlyLoginRoute() {
  const { isAuthenticated, loading, role } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (isAuthenticated) {
    return <Navigate to={getDefaultRouteForRole(role)} replace />;
  }

  return <Login />;
}

function RootRedirect() {
  const { isAuthenticated, loading, role } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  return (
    <Navigate
      to={isAuthenticated ? getDefaultRouteForRole(role) : "/login"}
      replace
    />
  );
}

function ModulePlaceholder() {
  return (
    <div className="p-4 md:p-7">
      <section className="rounded-xl border border-slate-200 bg-white p-8">
        <p className="text-sm text-slate-500">
          This module is scheduled for implementation.
        </p>
      </section>
    </div>
  );
}

function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<SessionLoadingScreen />}>
            <Routes>
          <Route path="/login" element={<PublicOnlyLoginRoute />} />
          <Route path="/track/:code" element={<PublicOrderTracking />} />
          <Route path="/" element={<RootRedirect />} />

          <Route
            element={
              <ProtectedRoute>
                <AppLayout />
              </ProtectedRoute>
            }
          >
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <Dashboard />
                </ProtectedRoute>
              }
            />

            <Route
              path="/orders"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <Orders />
                </ProtectedRoute>
              }
            />

            <Route
              path="/orders/new"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <NewOrder />
                </ProtectedRoute>
              }
            />

            <Route
              path="/orders/:id"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher", "driver"]}>
                  <OrderDetails />
                </ProtectedRoute>
              }
            />

            <Route
              path="/live-map"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <LiveMap />
                </ProtectedRoute>
              }
            />

            <Route
              path="/invoices"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <ModulePlaceholder />
                </ProtectedRoute>
              }
            />

            <Route
              path="/reports"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <ModulePlaceholder />
                </ProtectedRoute>
              }
            />

            <Route
              path="/drivers"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <Drivers />
                </ProtectedRoute>
              }
            />

            <Route
              path="/notifications"
              element={
                <ProtectedRoute allowedRoles={["admin", "dispatcher"]}>
                  <Notifications />
                </ProtectedRoute>
              }
            />

            <Route
              path="/users"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <Users />
                </ProtectedRoute>
              }
            />

            <Route
              path="/settings"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <Settings />
                </ProtectedRoute>
              }
            />

            <Route
              path="/audit-log"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <AuditLog />
                </ProtectedRoute>
              }
            />

            <Route
              path="/audit-logs"
              element={<Navigate to="/audit-log" replace />}
            />

            <Route
              path="/jobs"
              element={
                <ProtectedRoute allowedRoles={["driver"]}>
                  <DriverDashboard />
                </ProtectedRoute>
              }
            />

            <Route
              path="/jobs/:id"
              element={
                <ProtectedRoute allowedRoles={["driver"]}>
                  <DriverJobDetails />
                </ProtectedRoute>
              }
            />

            <Route
              path="/job-history"
              element={
                <ProtectedRoute allowedRoles={["driver"]}>
                  <ModulePlaceholder />
                </ProtectedRoute>
              }
            />

            <Route
              path="/location"
              element={
                <ProtectedRoute allowedRoles={["driver"]}>
                  <DriverLocationPage />
                </ProtectedRoute>
              }
            />

            <Route path="/dialog-test" element={<DialogTest />} />
            <Route path="*" element={<ModulePlaceholder />} />
          </Route>
        </Routes>
          </Suspense>
      </BrowserRouter>
    </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
