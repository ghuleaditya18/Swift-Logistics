import { useEffect, useState } from "react";
import {
  Search,
  Plus,
  Pencil,
  UserX,
  UserCheck,
  Trash2,
  Users as UsersIcon,
  Crown,
  Headset,
  Truck,
  RotateCcw,
  Eye,
  EyeOff,
  Info,
  AlertTriangle,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";
import SummaryCard from "../../components/common/SummaryCard";
import PaginationBar from "../../components/common/PaginationBar";
import { TextInput, SelectInput } from "../../components/common/FormField";

import {
  getUsers,
  createUser,
  updateUser,
  deleteUser,
} from "../../api/users";
import {
  extractApiErrors,
  formatDateTime,
  getErrorMessage,
  validateEmailInput,
} from "../../utils/formatters";

// --------------------------------------------------
// CONSTANTS
// --------------------------------------------------

const PAGE_SIZE = 10;

const roleOptions = [
  { value: "admin", label: "Admin" },
  { value: "dispatcher", label: "Dispatcher" },
  { value: "driver", label: "Driver" },
];

const vehicleOptions = [
  { value: "bicycle", label: "Bicycle" },
  { value: "motorcycle", label: "Motorcycle" },
  { value: "car", label: "Car" },
  { value: "van", label: "Van" },
  { value: "truck", label: "Truck" },
];

const statusOptions = [
  { value: "active", label: "Active" },
  { value: "inactive", label: "Inactive" },
];

const initialForm = {
  full_name: "",
  email: "",
  password: "",
  role: "",
  is_active: true,
  licence_no: "",
  vehicle_type: "",
  vehicle_no: "",
};

// --------------------------------------------------
// VALIDATION HELPER
// --------------------------------------------------

function formatUserLabel(user) {
  if (!user) return "";
  return user.full_name ? `${user.full_name} (${user.email})` : user.email;
}

function validateUserForm(form, isEditing, hadExistingName = false) {
  const errors = {};
  const trimmedName = String(form.full_name || "").trim();

  if (!isEditing) {
    if (!trimmedName) {
      errors.full_name = "Full name is required.";
    } else if (trimmedName.length > 120) {
      errors.full_name = "Full name cannot exceed 120 characters.";
    }
  } else if (hadExistingName && !trimmedName) {
    errors.full_name = "Full name cannot be empty.";
  } else if (trimmedName.length > 120) {
    errors.full_name = "Full name cannot exceed 120 characters.";
  }

  const emailError = validateEmailInput(form.email);
  if (emailError) {
    errors.email = emailError;
  }

  if (!form.role) {
    errors.role = "Please select a user role.";
  }

  if (!isEditing) {
    if (!form.password) {
      errors.password = "Password is required.";
    } else if (form.password.length < 10) {
      errors.password = "Password must be at least 10 characters.";
    }
  }

  return errors;
}

// --------------------------------------------------
// BADGES
// --------------------------------------------------

function StatusBadge({ active }) {
  return (
    <span
      className={`inline-flex items-center gap-2 text-[13px] font-semibold ${
        active ? "text-emerald-600" : "text-red-600"
      }`}
    >
      <span
        aria-hidden="true"
        className={`h-2 w-2 rounded-full ${
          active ? "bg-emerald-500" : "bg-red-500"
        }`}
      />
      {active ? "Active" : "Inactive"}
    </span>
  );
}

function RoleBadge({ role }) {
  const styles = {
    admin: "bg-amber-50 text-amber-700 border-amber-200/70",
    dispatcher: "bg-indigo-50 text-indigo-700 border-indigo-200/70",
    driver: "bg-blue-50 text-blue-700 border-blue-200/70",
  };

  const label = role ? role.charAt(0).toUpperCase() + role.slice(1) : "Unknown";

  return (
    <span
      className={`inline-flex rounded-full border px-2.5 py-0.5 text-[12.5px] font-semibold ${
        styles[role] || "border-slate-200 bg-slate-100 text-slate-600"
      }`}
    >
      {label}
    </span>
  );
}

// --------------------------------------------------
// DIRECT ACTION ICON BUTTON
// --------------------------------------------------

function ActionIconButton({ label, onClick, className, children }) {
  return (
    <div className="group relative inline-flex">
      <button
        type="button"
        onClick={onClick}
        aria-label={label}
        className={`flex h-10 w-10 items-center justify-center rounded-lg border border-transparent text-slate-500 transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] md:h-7 md:w-7 md:rounded-md ${className}`}
      >
        {children}
      </button>

      <span
        role="tooltip"
        className="pointer-events-none absolute right-full top-1/2 z-40 mr-2 hidden -translate-y-1/2 whitespace-nowrap rounded-md bg-[#111A33] px-2 py-1 text-[11px] font-medium text-white opacity-0 shadow-md transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100 sm:block"
      >
        {label}
      </span>
    </div>
  );
}

function UserActions({ user, onEdit, onToggleAvailability, onDelete }) {
  const statusActionLabel = user.is_active
    ? "Deactivate User"
    : "Activate User";

  return (
    <div className="flex items-center justify-end gap-1">
      <ActionIconButton
        label="Edit"
        onClick={() => onEdit(user)}
        className="hover:border-indigo-100 hover:bg-indigo-50 hover:text-[#3144D3]"
      >
        <Pencil size={16} />
      </ActionIconButton>

      <ActionIconButton
        label={statusActionLabel}
        onClick={() => onToggleAvailability(user)}
        className={
          user.is_active
            ? "hover:border-amber-200 hover:bg-amber-50 hover:text-amber-700"
            : "hover:border-emerald-200 hover:bg-emerald-50 hover:text-emerald-700"
        }
      >
        {user.is_active ? <UserX size={16} /> : <UserCheck size={16} />}
      </ActionIconButton>

      <ActionIconButton
        label="Delete"
        onClick={() => onDelete(user)}
        className="hover:border-red-200 hover:bg-red-50 hover:text-red-600"
      >
        <Trash2 size={16} />
      </ActionIconButton>
    </div>
  );
}

// --------------------------------------------------
// USERS PAGE
// --------------------------------------------------

function Users() {
  // User records and summary
  const [users, setUsers] = useState([]);
  const [total, setTotal] = useState(0);

  const [summary, setSummary] = useState({
    total_users: 0,
    admins: 0,
    dispatchers: 0,
    drivers: 0,
  });

  // Loading and mutation states
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [togglingStatus, setTogglingStatus] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // Notifications
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Search and filters
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // Pagination and refreshing
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);

  // Dialogs
  const [dialogOpen, setDialogOpen] = useState(false);
  const [selectedUser, setSelectedUser] = useState(null);
  const [showPassword, setShowPassword] = useState(false);

  const [pendingAvailabilityUser, setPendingAvailabilityUser] = useState(null);
  const [pendingDeleteUser, setPendingDeleteUser] = useState(null);

  const [form, setForm] = useState({ ...initialForm });
  const [fieldErrors, setFieldErrors] = useState({});

  // ------------------------------------------------
  // DEBOUNCED SEARCH
  // ------------------------------------------------

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setPage(1);
    }, 350);

    return () => window.clearTimeout(timer);
  }, [searchInput]);

  // ------------------------------------------------
  // FETCH USERS
  // ------------------------------------------------

  useEffect(() => {
    let isCurrent = true;

    const params = {
      page,
      page_size: PAGE_SIZE,
    };

    if (search) {
      params.search = search;
    }

    if (roleFilter) {
      params.role = roleFilter;
    }

    if (statusFilter) {
      params.is_active = statusFilter === "active";
    }

    const timer = window.setTimeout(() => {
      if (!isCurrent) return;

      setLoading(true);
      setError("");

      getUsers(params)
        .then((response) => {
          if (!isCurrent) return;

          setUsers(response.items || []);
          setTotal(response.total || 0);

          setSummary({
            total_users: response.summary?.total_users ?? 0,
            admins: response.summary?.admins ?? 0,
            dispatchers: response.summary?.dispatchers ?? 0,
            drivers: response.summary?.drivers ?? 0,
          });
        })
        .catch((err) => {
          if (!isCurrent) return;

          setError(getErrorMessage(err));
        })
        .finally(() => {
          if (isCurrent) {
            setLoading(false);
          }
        });
    }, 0);

    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [page, search, roleFilter, statusFilter, reloadKey]);

  // ------------------------------------------------
  // RESET FILTERS
  // ------------------------------------------------

  const resetFilters = () => {
    setSearchInput("");
    setSearch("");
    setRoleFilter("");
    setStatusFilter("");
    setPage(1);
    setError("");
    setSuccess("");
  };

  // ------------------------------------------------
  // CREATE / EDIT USER DIALOG
  // ------------------------------------------------

  const openCreateDialog = () => {
    setSelectedUser(null);
    setForm({ ...initialForm });
    setFieldErrors({});
    setShowPassword(false);
    setError("");
    setDialogOpen(true);
  };

  const openEditDialog = (user) => {
    setSelectedUser(user);
    setForm({
      ...initialForm,
      full_name: user.full_name || "",
      email: user.email,
      role: user.role,
      is_active: user.is_active,
      licence_no: user.driver_details?.licence_no || "",
      vehicle_type: user.driver_details?.vehicle_type || "",
      vehicle_no: user.driver_details?.vehicle_no || "",
    });
    setFieldErrors({});
    setShowPassword(false);
    setError("");
    setDialogOpen(true);
  };

  const closeDialog = () => {
    if (saving) return;

    setDialogOpen(false);
    setSelectedUser(null);
    setForm({ ...initialForm });
    setFieldErrors({});
    setShowPassword(false);
    setError("");
  };

  // ------------------------------------------------
  // FORM CHANGE
  // ------------------------------------------------

  const handleChange = (event) => {
    const { name, value } = event.target;

    setForm((previous) => ({
      ...previous,
      [name]: name === "is_active" ? value === "true" : value,
    }));

    setFieldErrors((previous) => ({
      ...previous,
      [name]: "",
    }));
  };

  // ------------------------------------------------
  // SUBMIT CREATE / UPDATE
  // ------------------------------------------------

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (saving) return;

    const validationErrors = validateUserForm(
      form,
      Boolean(selectedUser),
      Boolean(selectedUser?.full_name),
    );

    const needsDriverDetails =
      form.role === "driver" &&
      (!selectedUser || selectedUser.role !== "driver");

    const hasDriverDetails = Boolean(
      form.licence_no.trim() || form.vehicle_type || form.vehicle_no.trim(),
    );

    if (needsDriverDetails || (form.role === "driver" && hasDriverDetails)) {
      if (!form.licence_no.trim()) {
        validationErrors.licence_no = "Licence number is required.";
      }
      if (!form.vehicle_type) {
        validationErrors.vehicle_type = "Vehicle type is required.";
      }
      if (!form.vehicle_no.trim()) {
        validationErrors.vehicle_no = "Vehicle number is required.";
      }
    }

    if (Object.keys(validationErrors).length > 0) {
      setFieldErrors(validationErrors);
      return;
    }

    try {
      setSaving(true);
      setError("");
      setFieldErrors({});
      setSuccess("");

      const trimmedName = form.full_name.trim();
      const payload = {
        email: form.email.trim().toLowerCase(),
        role: form.role,
        is_active: form.is_active,
      };

      if (!selectedUser || trimmedName) {
        payload.full_name = trimmedName;
      }

      if (!selectedUser) {
        payload.password = form.password;
      }

      if (needsDriverDetails || (form.role === "driver" && hasDriverDetails)) {
        payload.driver_details = {
          licence_no: form.licence_no.trim(),
          vehicle_type: form.vehicle_type,
          vehicle_no: form.vehicle_no.trim(),
        };
      }

      if (selectedUser) {
        await updateUser(selectedUser.id, payload);
        setSuccess("User updated successfully.");
      } else {
        await createUser(payload);
        setSuccess("User created successfully.");
      }

      setDialogOpen(false);
      setSelectedUser(null);
      setForm({ ...initialForm });
      setShowPassword(false);

      setLoading(true);
      setReloadKey((previous) => previous + 1);
    } catch (err) {
      const parsed = extractApiErrors(err, "Unable to save user.");
      setError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setFieldErrors((previous) => ({ ...previous, ...parsed.fieldErrors }));
      }
    } finally {
      setSaving(false);
    }
  };

  // ------------------------------------------------
  // AVAILABILITY TOGGLE DIALOG
  // ------------------------------------------------

  const openAvailabilityDialog = (user) => {
    setPendingAvailabilityUser(user);
    setError("");
  };

  const closeAvailabilityDialog = () => {
    if (togglingStatus) return;

    setPendingAvailabilityUser(null);
    setError("");
  };

  const confirmAvailabilityToggle = async () => {
    if (!pendingAvailabilityUser) return;

    const nextActive = !pendingAvailabilityUser.is_active;

    try {
      setTogglingStatus(true);
      setError("");
      setSuccess("");

      await updateUser(pendingAvailabilityUser.id, { is_active: nextActive });

      setSuccess(
        `${formatUserLabel(pendingAvailabilityUser)} is now ${
          nextActive ? "active" : "inactive"
        }.`,
      );

      setPendingAvailabilityUser(null);
      setLoading(true);
      setReloadKey((previous) => previous + 1);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setTogglingStatus(false);
    }
  };

  // ------------------------------------------------
  // DELETE USER DIALOG
  // ------------------------------------------------

  const openDeleteDialog = (user) => {
    setPendingDeleteUser(user);
    setError("");
  };

  const closeDeleteDialog = () => {
    if (deleting) return;

    setPendingDeleteUser(null);
    setError("");
  };

  const confirmDelete = async () => {
    if (!pendingDeleteUser) return;

    try {
      setDeleting(true);
      setError("");
      setSuccess("");

      await deleteUser(pendingDeleteUser.id);

      setSuccess(`${formatUserLabel(pendingDeleteUser)} has been deleted.`);
      setPendingDeleteUser(null);

      if (users.length === 1 && page > 1) {
        setPage((previous) => previous - 1);
      } else {
        setLoading(true);
        setReloadKey((previous) => previous + 1);
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setDeleting(false);
    }
  };

  // ------------------------------------------------
  // TABLE COLUMNS
  // ------------------------------------------------

  const columns = [
    {
      key: "full_name",
      label: "User",
      width: "24%",
      render: (value) =>
        value ? (
          <span className="block truncate font-semibold text-[#111A33]">
            {value}
          </span>
        ) : (
          <span className="block text-xs font-medium italic text-slate-400">
            Name not set
          </span>
        ),
    },
    {
      key: "email",
      label: "Email",
      width: "23%",
      render: (value) => (
        <span className="block truncate text-slate-600" title={value}>
          {value}
        </span>
      ),
    },
    {
      key: "role",
      label: "Role",
      width: "12%",
      render: (value) => <RoleBadge role={value} />,
    },
    {
      key: "is_active",
      label: "Status",
      width: "12%",
      render: (value) => <StatusBadge active={value} />,
    },
    {
      key: "created_at",
      label: "Created At",
      width: "15%",
      render: (value) => (
        <span className="whitespace-nowrap text-slate-600">
          {formatDateTime(value)}
        </span>
      ),
    },
    {
      key: "actions",
      label: "Actions",
      width: "14%",
      headerClassName: "text-right!",
      cellClassName: "text-right!",
      render: (_, user) => (
        <UserActions
          user={user}
          onEdit={openEditDialog}
          onToggleAvailability={openAvailabilityDialog}
          onDelete={openDeleteDialog}
        />
      ),
    },
  ];

  // ------------------------------------------------
  // PAGINATION
  // ------------------------------------------------

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const hasOpenModal =
    dialogOpen ||
    Boolean(pendingAvailabilityUser) ||
    Boolean(pendingDeleteUser);

  // ------------------------------------------------
  // PAGE UI
  // ------------------------------------------------

  return (
    <div className="page-shell">
      {/* TOP SUBTITLE & PRIMARY ACTION */}

      <div className="page-toolbar">
        <div className="page-toolbar__copy">
          <p className="page-toolbar__subtitle">
            Manage system users, their roles, and account access.
          </p>
        </div>

        <div className="page-toolbar__actions">
          <Button size="small" onClick={openCreateDialog}>
            <Plus size={15} aria-hidden="true" />
            <span>Add User</span>
          </Button>
        </div>
      </div>

      {/* SUCCESS MESSAGE */}

      {success && (
        <div
          role="status"
          className="flex items-center justify-between rounded-lg border border-green-200 bg-green-50 px-3.5 py-2 text-xs font-medium text-green-700"
        >
          <span>{success}</span>

          <button
            type="button"
            onClick={() => setSuccess("")}
            className="font-semibold"
            aria-label="Dismiss success message"
          >
            ×
          </button>
        </div>
      )}

      {/* ERROR MESSAGE */}

      {error && !hasOpenModal && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      {/* SUMMARY CARDS */}

      <div className="summary-grid">
        <SummaryCard
          title="Total Users"
          value={summary.total_users}
          icon={UsersIcon}
          tone="blue"
        />

        <SummaryCard
          title="Admins"
          value={summary.admins}
          icon={Crown}
          tone="amber"
        />

        <SummaryCard
          title="Dispatchers"
          value={summary.dispatchers}
          icon={Headset}
          tone="indigo"
        />

        <SummaryCard
          title="Drivers"
          value={summary.drivers}
          icon={Truck}
          tone="emerald"
        />
      </div>

      {/* FILTER TOOLBAR */}

      <div className="filter-card">
        <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center">
          <div className="relative flex-1">
            <Search
              size={15}
              aria-hidden="true"
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search by name or email..."
              className="filter-control filter-control--search w-full"
              aria-label="Search users by name or email"
            />
          </div>

          <div className="grid grid-cols-2 items-center gap-2.5 sm:flex sm:flex-wrap">
            <select
              value={roleFilter}
              onChange={(event) => {
                setRoleFilter(event.target.value);
                setPage(1);
              }}
              className="filter-control w-full min-w-0 sm:w-40 lg:w-44"
              aria-label="Filter by role"
            >
              <option value="">All Roles</option>

              {roleOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            <select
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setPage(1);
              }}
              className="filter-control w-full min-w-0 sm:w-40 lg:w-44"
              aria-label="Filter by status"
            >
              <option value="">All Statuses</option>

              {statusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            <div className="col-span-2 flex justify-end sm:col-span-1">
              <Button variant="secondary" size="small" onClick={resetFilters}>
                <RotateCcw size={14} aria-hidden="true" />
                <span>Reset</span>
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* USER DATA TABLE / MOBILE CARDS */}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        {/* Mobile Cards (< 768px) */}
        <div className="md:hidden" aria-busy={loading}>
          {loading ? (
            <div className="data-table__state" role="status" aria-live="polite">
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading data...</span>
            </div>
          ) : users.length === 0 ? (
            <div className="data-table__state px-4 text-center">
              <span className="data-table__empty-title">
                No users found matching your filters.
              </span>
            </div>
          ) : (
            <div className="divide-y divide-slate-200">
              {users.map((user) => (
                <article key={user.id} className="space-y-2.5 p-3.5">
                  <div className="flex items-start justify-between gap-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13.5px] font-semibold text-[#111A33]">
                        {user.full_name || user.email}
                      </p>
                      {user.full_name && (
                        <p className="mt-0.5 break-all text-xs text-slate-500">
                          {user.email}
                        </p>
                      )}
                      <p className="mt-0.5 text-xs text-slate-400">
                        {formatDateTime(user.created_at)}
                      </p>
                    </div>

                    <div className="shrink-0">
                      <StatusBadge active={user.is_active} />
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-0.5">
                    <RoleBadge role={user.role} />

                    <UserActions
                      user={user}
                      onEdit={openEditDialog}
                      onToggleAvailability={openAvailabilityDialog}
                      onDelete={openDeleteDialog}
                    />
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>

        {/* Desktop & Tablet Table (>= 768px) */}
        <div className="hidden md:block">
          <DataTable
            columns={columns}
            data={users}
            loading={loading}
            compact
            emptyMessage="No users found matching your filters."
            className="rounded-none! border-0!"
          />
        </div>

        {/* TABLE FOOTER / PAGINATION */}

        <PaginationBar
          total={total}
          page={page}
          pageSize={PAGE_SIZE}
          totalPages={totalPages}
          itemLabel="users"
          loading={loading}
          onPageChange={setPage}
          showPageCount
          navAriaLabel="Users pagination"
        />
      </section>

      {/* CREATE / EDIT USER DIALOG */}

      <Dialog
        open={dialogOpen}
        onClose={closeDialog}
        title={selectedUser ? "Edit User" : "Add User"}
        description={
          selectedUser
            ? "Update account details, role, and access status."
            : "Create a new account for Swift Logistics."
        }
        size="medium"
        footer={
          <>
            <Button variant="secondary" onClick={closeDialog} disabled={saving}>
              Cancel
            </Button>

            <Button type="submit" form="user-form" loading={saving}>
              {selectedUser ? "Save Changes" : "Create User"}
            </Button>
          </>
        }
      >
        <form
          id="user-form"
          onSubmit={handleSubmit}
          noValidate
          className="space-y-2.5 [&_.form-field]:mb-2.5"
        >
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            >
              {error}
            </div>
          )}

          <TextInput
            name="full_name"
            label="Full Name"
            value={form.full_name}
            onChange={handleChange}
            placeholder="Enter full name (e.g. Aditya Ghule)"
            error={fieldErrors.full_name}
            maxLength={120}
            required={!selectedUser || Boolean(selectedUser.full_name)}
            autoComplete="name"
          />

          <TextInput
            name="email"
            label="Email"
            type="email"
            value={form.email}
            onChange={handleChange}
            placeholder="Enter email address"
            error={fieldErrors.email}
            required
            autoComplete="email"
          />

          <SelectInput
            name="role"
            label="Role"
            value={form.role}
            onChange={handleChange}
            options={roleOptions}
            placeholder="Select role"
            error={fieldErrors.role}
            required
          />

          {!selectedUser && (
            <div className="form-field">
              <label className="form-field__label" htmlFor="user-password">
                Password{" "}
                <span className="form-field__required" aria-hidden="true">
                  *
                </span>
              </label>

              <div className="relative">
                <input
                  id="user-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  value={form.password}
                  onChange={handleChange}
                  placeholder="Enter password"
                  required
                  minLength={10}
                  autoComplete="new-password"
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={
                    fieldErrors.password
                      ? "user-password-error"
                      : "user-password-hint"
                  }
                  className={`form-control pr-10 ${
                    fieldErrors.password ? "form-control--error" : ""
                  }`}
                />

                <button
                  type="button"
                  onClick={() => setShowPassword((previous) => !previous)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 transition hover:text-slate-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
                >
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>

              {fieldErrors.password ? (
                <span
                  id="user-password-error"
                  className="form-field__error"
                  role="alert"
                >
                  {fieldErrors.password}
                </span>
              ) : (
                <span id="user-password-hint" className="form-field__hint">
                  Minimum 10 characters.
                </span>
              )}
            </div>
          )}

          {selectedUser && (
            <SelectInput
              name="is_active"
              label="Account Status"
              value={String(form.is_active)}
              onChange={handleChange}
              options={[
                { value: "true", label: "Active" },
                { value: "false", label: "Inactive" },
              ]}
              required
            />
          )}

          {form.role === "driver" && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <div className="flex items-center gap-2 rounded-lg border border-blue-100 bg-blue-50 px-3 py-2 text-xs font-medium text-[#3144D3]">
                <Info size={15} className="shrink-0" />
                <span>Additional details are required for a Driver account.</span>
              </div>

              <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
                <TextInput
                  name="licence_no"
                  label="Licence Number"
                  value={form.licence_no}
                  onChange={handleChange}
                  placeholder="Enter licence number"
                  error={fieldErrors.licence_no}
                  required={!selectedUser || selectedUser.role !== "driver"}
                />

                <SelectInput
                  name="vehicle_type"
                  label="Vehicle Type"
                  value={form.vehicle_type}
                  onChange={handleChange}
                  options={vehicleOptions}
                  placeholder="Select vehicle type"
                  error={fieldErrors.vehicle_type}
                  required={!selectedUser || selectedUser.role !== "driver"}
                />
              </div>

              <TextInput
                name="vehicle_no"
                label="Vehicle Number"
                value={form.vehicle_no}
                onChange={handleChange}
                placeholder="Enter vehicle registration number"
                error={fieldErrors.vehicle_no}
                required={!selectedUser || selectedUser.role !== "driver"}
              />

              {selectedUser?.role === "driver" && (
                <p className="text-xs text-slate-500">
                  Leave all three fields empty to retain the existing Driver
                  record.
                </p>
              )}
            </div>
          )}
        </form>
      </Dialog>

      {/* ACCOUNT STATUS CONFIRMATION DIALOG */}

      <Dialog
        open={Boolean(pendingAvailabilityUser)}
        onClose={closeAvailabilityDialog}
        title={
          pendingAvailabilityUser?.is_active
            ? "Deactivate User?"
            : "Activate User?"
        }
        size="small"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={closeAvailabilityDialog}
              disabled={togglingStatus}
            >
              Cancel
            </Button>

            <Button
              variant={
                pendingAvailabilityUser?.is_active ? "danger" : "primary"
              }
              onClick={confirmAvailabilityToggle}
              loading={togglingStatus}
            >
              {pendingAvailabilityUser?.is_active ? "Deactivate" : "Activate"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            >
              {error}
            </div>
          )}

          <div
            className={`flex h-11 w-11 items-center justify-center rounded-full ${
              pendingAvailabilityUser?.is_active
                ? "bg-amber-50 text-amber-600"
                : "bg-emerald-50 text-emerald-600"
            }`}
          >
            {pendingAvailabilityUser?.is_active ? (
              <AlertTriangle size={22} />
            ) : (
              <UserCheck size={22} />
            )}
          </div>

          <p className="text-sm leading-6 text-slate-600">
            Are you sure you want to{" "}
            {pendingAvailabilityUser?.is_active ? "deactivate" : "activate"}{" "}
            <strong className="font-semibold text-[#111A33]">
              {formatUserLabel(pendingAvailabilityUser)}
            </strong>
            ?
          </p>

          <p className="text-xs leading-5 text-slate-500">
            {pendingAvailabilityUser?.is_active
              ? "The user will not be able to sign in until their account is activated again."
              : "The user will be able to sign in and access their account again."}
          </p>
        </div>
      </Dialog>

      {/* DELETE USER CONFIRMATION DIALOG */}

      <Dialog
        open={Boolean(pendingDeleteUser)}
        onClose={closeDeleteDialog}
        title="Delete User?"
        size="small"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={closeDeleteDialog}
              disabled={deleting}
            >
              Cancel
            </Button>

            <Button
              variant="danger"
              onClick={confirmDelete}
              loading={deleting}
            >
              Delete
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            >
              {error}
            </div>
          )}

          <div className="flex h-11 w-11 items-center justify-center rounded-full bg-red-50 text-red-600">
            <Trash2 size={21} />
          </div>

          <p className="text-sm leading-6 text-slate-600">
            Are you sure you want to permanently delete{" "}
            <strong className="font-semibold text-[#111A33]">
              {formatUserLabel(pendingDeleteUser)}
            </strong>
            ?
          </p>

          <p className="text-xs leading-5 text-slate-500">
            This action cannot be undone and will remove the user account.
          </p>
        </div>
      </Dialog>
    </div>
  );
}

export default Users;
