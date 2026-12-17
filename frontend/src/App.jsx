import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";

import Users from "./pages/users/Users";
import Settings from "./pages/settings/Settings";
import AuditLog from "./pages/auditLog/AuditLog";
import Dashboard from "./pages/dashboard/Dashboard";
import AppLayout from "./components/layout/AppLayout";
import DialogTest from "./pages/dashboard/DialogTest";

function ModulePlaceholder() {
  const location = useLocation();

  const title = location.pathname
    .split("/")
    .filter(Boolean)
    .pop()
    ?.replace(/-/g, " ");

  const pageTitle = title
    ? title.replace(/\b\w/g, (char) => char.toUpperCase())
    : "Module";

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-8">
      <h2 className="text-xl font-bold text-[#111A33]">{pageTitle}</h2>

      <p className="mt-2 text-sm text-slate-500">
        This module is scheduled for implementation.
      </p>
    </section>
  );
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout role="admin" userName="Admin Preview" />}>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />

          <Route path="/dashboard" element={<Dashboard />} />

          <Route path="/users" element={<Users />} />

          <Route path="/settings" element={<Settings />} />

          <Route path="/audit-log" element={<AuditLog />} />

          <Route path="/dialog-test" element={<DialogTest />} />

          <Route path="*" element={<ModulePlaceholder />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
