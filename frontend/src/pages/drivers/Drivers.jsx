import { useContext, useEffect, useState } from "react";
import {
  Search,
  Plus,
  Pencil,
  ShieldCheck,
  ShieldAlert,
  Truck,
  CheckCircle2,
  Clock,
  RotateCcw,
  Eye,
  EyeOff,
  UserX,
  UserCheck,
  BarChart3,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";
import SummaryCard from "../../components/common/SummaryCard";
import PaginationBar from "../../components/common/PaginationBar";
import DriverPerformanceDialog from "../../components/drivers/DriverPerformanceDialog";
import { SelectInput, TextInput } from "../../components/common/FormField";
import { AuthContext } from "../../context/useAuth";
import { getDrivers, updateDriver } from "../../api/drivers";
import { createUser } from "../../api/users";
import {
  extractApiErrors,
  formatFieldLabel,
  getErrorMessage,
  validateEmailInput,
} from "../../utils/formatters";

const PAGE_SIZE = 10;

const VEHICLE_OPTIONS = [
  { value: "bicycle", label: "Bicycle" },
  { value: "motorcycle", label: "Motorcycle" },
  { value: "car", label: "Car" },
  { value: "van", label: "Van" },
  { value: "truck", label: "Truck" },
];

const DRIVER_STATUS_OPTIONS = [
  { value: "available", label: "Available" },
  { value: "busy", label: "Busy" },
  { value: "offline", label: "Offline" },
];

const MANUAL_DRIVER_STATUS_OPTIONS = [
  { value: "available", label: "Available" },
  { value: "offline", label: "Offline" },
];

const STATUS_BADGE_CLASSES = {
  available: "border-emerald-200 bg-emerald-50 text-emerald-700",
  busy: "border-amber-200 bg-amber-50 text-amber-700",
  offline: "border-slate-200 bg-slate-100 text-slate-600",
};

const EMPTY_CREATE_FORM = {
  full_name: "",
  email: "",
  password: "",
  licence_no: "",
  vehicle_type: "",
  vehicle_no: "",
};

const EMPTY_EDIT_FORM = {
  full_name: "",
  email: "",
  licence_no: "",
  vehicle_type: "",
  vehicle_no: "",
  status: "offline",
  is_verified: false,
  is_active: true,
};

function DriverStatusBadge({ status }) {
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11.5px] font-semibold ${
        STATUS_BADGE_CLASSES[status] ||
        "border-slate-200 bg-slate-100 text-slate-600"
      }`}
    >
      {formatFieldLabel(status)}
    </span>
  );
}

function VerificationBadge({ verified }) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11.5px] font-semibold ${
        verified
          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
          : "border-amber-200 bg-amber-50 text-amber-700"
      }`}
    >
      {verified ? (
        <ShieldCheck size={12} aria-hidden="true" />
      ) : (
        <ShieldAlert size={12} aria-hidden="true" />
      )}
      <span>{verified ? "Verified" : "Unverified"}</span>
    </span>
  );
}

function Drivers() {
  const auth = useContext(AuthContext);
  const isAdmin = auth ? auth.role === "admin" : true;
  const canViewPerformance = auth
    ? ["admin", "dispatcher"].includes(auth.role)
    : true;

  const [drivers, setDrivers] = useState([]);
  const [total, setTotal] = useState(0);
  const [pages, setPages] = useState(1);
  const [summary, setSummary] = useState({
    total_drivers: 0,
    available: 0,
    busy: 0,
    offline: 0,
    verified: 0,
    unverified: 0,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [vehicleFilter, setVehicleFilter] = useState("");
  const [verifiedFilter, setVerifiedFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState("");

  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);

  // Create Driver dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE_FORM);
  const [createErrors, setCreateErrors] = useState({});
  const [showPassword, setShowPassword] = useState(false);

  // Edit Driver dialog
  const [editingDriver, setEditingDriver] = useState(null);
  const [editForm, setEditForm] = useState(EMPTY_EDIT_FORM);
  const [editErrors, setEditErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [dialogError, setDialogError] = useState("");

  // Verify & Account Deactivation/Activation states
  const [verifyingId, setVerifyingId] = useState(null);
  const [pendingAccountDriver, setPendingAccountDriver] = useState(null);
  const [togglingAccount, setTogglingAccount] = useState(false);
  const [accountDialogError, setAccountDialogError] = useState("");

  // Performance dialog state (DR-5)
  const [performanceDriver, setPerformanceDriver] = useState(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setPage(1);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    const params = { page, page_size: PAGE_SIZE };
    if (search) params.search = search;
    if (statusFilter) params.status = statusFilter;
    if (vehicleFilter) params.vehicle_type = vehicleFilter;
    if (verifiedFilter !== "") {
      params.is_verified = verifiedFilter === "true";
    }
    if (activeFilter !== "") {
      params.is_active = activeFilter === "true";
    }

    const timer = window.setTimeout(() => {
      if (!active) return;
      setLoading(true);
      setError("");

      getDrivers(params)
        .then((res) => {
          if (!active) return;
          setDrivers(res.items || []);
          setTotal(res.total || 0);
          setPages(Math.max(1, res.pages || 1));
          setSummary(
            res.summary || {
              total_drivers: 0,
              available: 0,
              busy: 0,
              offline: 0,
              verified: 0,
              unverified: 0,
            },
          );
        })
        .catch((err) => {
          if (!active) return;
          setError(getErrorMessage(err, "Unable to load drivers."));
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 0);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [
    page,
    search,
    statusFilter,
    vehicleFilter,
    verifiedFilter,
    activeFilter,
    reloadKey,
  ]);

  const resetFilters = () => {
    setSearchInput("");
    setSearch("");
    setStatusFilter("");
    setVehicleFilter("");
    setVerifiedFilter("");
    setActiveFilter("");
    setPage(1);
  };

  const openCreateModal = () => {
    setCreateForm(EMPTY_CREATE_FORM);
    setCreateErrors({});
    setDialogError("");
    setShowPassword(false);
    setCreateOpen(true);
  };

  const openEditModal = (drv) => {
    setEditingDriver(drv);
    setEditForm({
      full_name: drv.full_name || "",
      email: drv.email || "",
      licence_no: drv.licence_no || "",
      vehicle_type: drv.vehicle_type || "",
      vehicle_no: drv.vehicle_no || "",
      status: drv.status || "offline",
      is_verified: Boolean(drv.is_verified),
      is_active: Boolean(drv.is_active),
    });
    setEditErrors({});
    setDialogError("");
  };

  const handleCreateSubmit = async (event) => {
    event.preventDefault();
    if (saving) return;

    const errs = {};
    if (!createForm.full_name.trim()) {
      errs.full_name = "Full name is required.";
    }
    const emailErr = validateEmailInput(createForm.email);
    if (emailErr) errs.email = emailErr;
    if (!createForm.password || createForm.password.length < 10) {
      errs.password = "Password must be at least 10 characters.";
    }
    if (!createForm.licence_no.trim()) {
      errs.licence_no = "Licence number is required.";
    }
    if (!createForm.vehicle_type) {
      errs.vehicle_type = "Vehicle type is required.";
    }
    if (!createForm.vehicle_no.trim()) {
      errs.vehicle_no = "Vehicle registration number is required.";
    }

    if (Object.keys(errs).length > 0) {
      setCreateErrors(errs);
      return;
    }

    try {
      setSaving(true);
      setDialogError("");
      await createUser({
        full_name: createForm.full_name.trim(),
        email: createForm.email.trim().toLowerCase(),
        password: createForm.password,
        role: "driver",
        is_active: true,
        driver_details: {
          licence_no: createForm.licence_no.trim(),
          vehicle_type: createForm.vehicle_type,
          vehicle_no: createForm.vehicle_no.trim(),
        },
      });
      setCreateOpen(false);
      setSuccess(`Driver ${createForm.full_name.trim()} added cleanly.`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      const parsed = extractApiErrors(err, "Unable to create driver.");
      setDialogError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setCreateErrors((prev) => ({ ...prev, ...parsed.fieldErrors }));
      }
    } finally {
      setSaving(false);
    }
  };

  const handleEditSubmit = async (event) => {
    event.preventDefault();
    if (!editingDriver || saving) return;

    const errs = {};
    const trimmedName = editForm.full_name.trim();
    if (editingDriver.full_name && !trimmedName) {
      errs.full_name = "Full name cannot be empty.";
    }
    const emailErr = validateEmailInput(editForm.email);
    if (emailErr) errs.email = emailErr;
    if (!editForm.licence_no.trim()) {
      errs.licence_no = "Licence number is required.";
    }
    if (!editForm.vehicle_type) {
      errs.vehicle_type = "Vehicle type is required.";
    }
    if (!editForm.vehicle_no.trim()) {
      errs.vehicle_no = "Vehicle registration number is required.";
    }

    if (Object.keys(errs).length > 0) {
      setEditErrors(errs);
      return;
    }

    try {
      setSaving(true);
      setDialogError("");
      const payload = {
        email: editForm.email.trim().toLowerCase(),
        licence_no: editForm.licence_no.trim(),
        vehicle_type: editForm.vehicle_type,
        vehicle_no: editForm.vehicle_no.trim(),
        is_verified: Boolean(editForm.is_verified),
        is_active: Boolean(editForm.is_active),
      };
      if (editingDriver.status !== "busy") {
        payload.status = editForm.is_active ? editForm.status : "offline";
      }
      if (trimmedName) {
        payload.full_name = trimmedName;
      }

      const updated = await updateDriver(editingDriver.id, payload);
      setEditingDriver(null);
      setSuccess(
        `Driver ${updated.full_name || updated.email} updated cleanly.`,
      );
      setReloadKey((k) => k + 1);
    } catch (err) {
      const parsed = extractApiErrors(err, "Unable to update driver.");
      setDialogError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setEditErrors((prev) => ({ ...prev, ...parsed.fieldErrors }));
      }
    } finally {
      setSaving(false);
    }
  };

  const handleToggleVerify = async (drv) => {
    if (!isAdmin || verifyingId === drv.id) return;
    try {
      setVerifyingId(drv.id);
      setError("");
      setSuccess("");
      const nextVerified = !drv.is_verified;
      const updated = await updateDriver(drv.id, { is_verified: nextVerified });
      setSuccess(
        `${updated.full_name || updated.email} marked as ${
          nextVerified ? "Verified" : "Unverified"
        }.`,
      );
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(getErrorMessage(err, "Unable to update driver verification."));
    } finally {
      setVerifyingId(null);
    }
  };

  const openAccountStatusDialog = (drv) => {
    if (!isAdmin) return;
    setPendingAccountDriver(drv);
    setAccountDialogError("");
  };

  const closeAccountStatusDialog = () => {
    if (togglingAccount) return;
    setPendingAccountDriver(null);
    setAccountDialogError("");
  };

  const handleConfirmAccountToggle = async () => {
    if (!pendingAccountDriver || togglingAccount) return;
    const nextActive = !pendingAccountDriver.is_active;

    try {
      setTogglingAccount(true);
      setAccountDialogError("");
      setError("");
      setSuccess("");

      const updated = await updateDriver(pendingAccountDriver.id, {
        is_active: nextActive,
      });

      setPendingAccountDriver(null);
      setSuccess(
        `${updated.full_name || updated.email} account ${
          nextActive ? "activated" : "deactivated"
        }.`,
      );
      setReloadKey((k) => k + 1);
    } catch (err) {
      setAccountDialogError(
        getErrorMessage(err, "Unable to update driver account status."),
      );
    } finally {
      setTogglingAccount(false);
    }
  };

  const columns = [
    {
      key: "full_name",
      label: "Driver",
      width: "24%",
      render: (_, drv) => (
        <div className="min-w-0">
          <p className="truncate font-semibold text-[#111A33]">
            {drv.full_name || drv.email}
          </p>
          <p className="truncate text-xs text-slate-500">
            {drv.full_name ? drv.email : "Name not set"}
          </p>
        </div>
      ),
    },
    {
      key: "vehicle_no",
      label: "Vehicle",
      width: "18%",
      render: (_, drv) => (
        <div className="min-w-0">
          <p className="font-medium text-[#111A33]">{drv.vehicle_no}</p>
          <p className="text-xs text-slate-500">
            {formatFieldLabel(drv.vehicle_type)}
          </p>
        </div>
      ),
    },
    {
      key: "licence_no",
      label: "Licence Number",
      width: "15%",
      render: (val) => (
        <span className="font-mono text-xs text-slate-700">{val}</span>
      ),
    },
    {
      key: "status",
      label: "Status",
      width: "12%",
      render: (val, drv) => (
        <div className="flex flex-col items-start gap-1">
          <DriverStatusBadge status={val} />
          {!drv.is_active && (
            <span className="text-[11px] font-medium text-red-600">
              Account Inactive
            </span>
          )}
        </div>
      ),
    },
    {
      key: "is_verified",
      label: "Verification",
      width: "13%",
      render: (val) => <VerificationBadge verified={val} />,
    },
    ...(canViewPerformance || isAdmin
      ? [
          {
            key: "actions",
            label: "Actions",
            width: "18%",
            headerClassName: "text-right!",
            cellClassName: "text-right!",
            render: (_, drv) => (
              <div className="inline-flex items-center justify-end gap-1.5">
                {canViewPerformance && (
                  <button
                    type="button"
                    onClick={() => setPerformanceDriver(drv)}
                    aria-label={`View performance for ${drv.full_name || drv.email}`}
                    title="View Performance"
                    className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-[#3144D3] hover:text-[#3144D3]"
                  >
                    <BarChart3 size={14} aria-hidden="true" />
                  </button>
                )}
                {isAdmin && (
                  <>
                    <Button
                      size="small"
                      variant="secondary"
                      disabled={verifyingId === drv.id}
                      onClick={() => handleToggleVerify(drv)}
                      className="h-8! min-h-8! px-2.5! text-xs!"
                    >
                      {verifyingId === drv.id
                        ? "Saving..."
                        : drv.is_verified
                          ? "Unverify"
                          : "Verify"}
                    </Button>
                    <button
                      type="button"
                      onClick={() => openEditModal(drv)}
                      aria-label={`Edit ${drv.full_name || drv.email}`}
                      title="Edit Driver"
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-[#3144D3] hover:text-[#3144D3]"
                    >
                      <Pencil size={14} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      onClick={() => openAccountStatusDialog(drv)}
                      aria-label={`${drv.is_active ? "Deactivate" : "Activate"} ${
                        drv.full_name || drv.email
                      }`}
                      title={
                        drv.is_active ? "Deactivate Driver" : "Activate Driver"
                      }
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white transition ${
                        drv.is_active
                          ? "text-slate-600 hover:border-amber-300 hover:bg-amber-50 hover:text-amber-700"
                          : "text-slate-600 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700"
                      }`}
                    >
                      {drv.is_active ? (
                        <UserX size={14} aria-hidden="true" />
                      ) : (
                        <UserCheck size={14} aria-hidden="true" />
                      )}
                    </button>
                  </>
                )}
              </div>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="page-shell">
      <div className="page-toolbar">
        <div className="page-toolbar__copy">
          
        </div>

        {isAdmin && (
          <div className="page-toolbar__actions">
            <Button size="small" onClick={openCreateModal}>
              <Plus size={15} aria-hidden="true" />
              <span>Add Driver</span>
            </Button>
          </div>
        )}
      </div>

      {success && (
        <div
          role="status"
          className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-medium text-emerald-800"
        >
          <span>{success}</span>
          <button
            type="button"
            onClick={() => setSuccess("")}
            aria-label="Dismiss message"
            className="font-bold"
          >
            ×
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      <div className="summary-grid">
        <SummaryCard
          title="Total Drivers"
          value={summary.total_drivers}
          icon={Truck}
          tone="blue"
        />
        <SummaryCard
          title="Available"
          value={summary.available}
          icon={CheckCircle2}
          tone="emerald"
        />
        <SummaryCard
          title="Verified"
          value={summary.verified}
          icon={ShieldCheck}
          tone="indigo"
        />
        <SummaryCard
          title="Unverified"
          value={summary.unverified}
          icon={Clock}
          tone="amber"
        />
      </div>

      {/* Filters */}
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
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by driver name, email, vehicle, or licence..."
              aria-label="Search drivers"
              className="filter-control filter-control--search w-full"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:flex sm:flex-wrap sm:items-center">
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by driver status"
              className="filter-control w-full min-w-0 sm:w-36"
            >
              <option value="">All Statuses</option>
              {DRIVER_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <select
              value={vehicleFilter}
              onChange={(e) => {
                setVehicleFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by vehicle type"
              className="filter-control w-full min-w-0 sm:w-36"
            >
              <option value="">All Vehicles</option>
              {VEHICLE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <select
              value={verifiedFilter}
              onChange={(e) => {
                setVerifiedFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by verification"
              className="filter-control w-full min-w-0 sm:w-40"
            >
              <option value="">All Verification</option>
              <option value="true">Verified</option>
              <option value="false">Unverified</option>
            </select>

            <select
              value={activeFilter}
              onChange={(e) => {
                setActiveFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by account status"
              className="filter-control w-full min-w-0 sm:w-36"
            >
              <option value="">All Accounts</option>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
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

      {/* Table & Mobile Cards */}
      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="md:hidden" aria-busy={loading}>
          {loading ? (
            <div className="data-table__state" role="status">
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading drivers...</span>
            </div>
          ) : drivers.length === 0 ? (
            <div className="data-table__state px-4 text-center">
              <span className="data-table__empty-title">
                No drivers match your filters.
              </span>
            </div>
          ) : (
            <div className="divide-y divide-slate-200">
              {drivers.map((drv) => (
                <article key={drv.id} className="space-y-2 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-[13.5px] font-semibold text-[#111A33]">
                        {drv.full_name || drv.email}
                      </p>
                      <p className="truncate text-xs text-slate-500">
                        {drv.full_name ? drv.email : "Name not set"}
                      </p>
                      <p className="mt-1 text-xs font-medium text-slate-700">
                        {drv.vehicle_no} · {formatFieldLabel(drv.vehicle_type)}
                      </p>
                      <p className="font-mono text-[11px] text-slate-500">
                        Licence: {drv.licence_no}
                      </p>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <DriverStatusBadge status={drv.status} />
                      <VerificationBadge verified={drv.is_verified} />
                      {!drv.is_active && (
                        <span className="text-[11px] font-medium text-red-600">
                          Account Inactive
                        </span>
                      )}
                    </div>
                  </div>
                  {(canViewPerformance || isAdmin) && (
                    <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                      {canViewPerformance && (
                        <Button
                          size="small"
                          variant="secondary"
                          onClick={() => setPerformanceDriver(drv)}
                        >
                          <BarChart3 size={13} aria-hidden="true" />
                          <span>Performance</span>
                        </Button>
                      )}
                      {isAdmin && (
                        <>
                          <Button
                            size="small"
                            variant="secondary"
                            disabled={verifyingId === drv.id}
                            onClick={() => handleToggleVerify(drv)}
                          >
                            {verifyingId === drv.id
                              ? "Saving..."
                              : drv.is_verified
                                ? "Unverify"
                                : "Verify"}
                          </Button>
                          <Button
                            size="small"
                            variant="secondary"
                            onClick={() => openEditModal(drv)}
                          >
                            Edit
                          </Button>
                          <Button
                            size="small"
                            variant="secondary"
                            onClick={() => openAccountStatusDialog(drv)}
                          >
                            {drv.is_active ? "Deactivate" : "Activate"}
                          </Button>
                        </>
                      )}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>

        <div className="hidden md:block">
          <DataTable
            columns={columns}
            data={drivers}
            loading={loading}
            compact
            emptyMessage="No drivers match your filters."
            className="rounded-none! border-0!"
          />
        </div>

        <PaginationBar
          total={total}
          page={page}
          pageSize={PAGE_SIZE}
          totalPages={pages}
          itemLabel="drivers"
          loading={loading}
          onPageChange={setPage}
          showPageCount
          navAriaLabel="Drivers pagination"
        />
      </section>

      {/* Add Driver Dialog */}
      <Dialog
        open={createOpen}
        onClose={saving ? undefined : () => setCreateOpen(false)}
        title="Add Driver"
        description="Create a linked driver user account and vehicle profile."
        size="medium"
        footer={
          <>
            <Button
              variant="secondary"
              disabled={saving}
              onClick={() => setCreateOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" form="create-driver-form" loading={saving}>
              Create Driver
            </Button>
          </>
        }
      >
        <form
          id="create-driver-form"
          onSubmit={handleCreateSubmit}
          noValidate
          className="space-y-2.5 [&_.form-field]:mb-2"
        >
          {dialogError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700"
            >
              {dialogError}
            </div>
          )}

          <TextInput
            name="full_name"
            label="Full Name"
            value={createForm.full_name}
            onChange={(e) => {
              setCreateForm((p) => ({ ...p, full_name: e.target.value }));
              setCreateErrors((p) => ({ ...p, full_name: "" }));
            }}
            placeholder="Amit Patil"
            error={createErrors.full_name}
            maxLength={120}
            required
          />

          <TextInput
            name="email"
            label="Email"
            type="email"
            value={createForm.email}
            onChange={(e) => {
              setCreateForm((p) => ({ ...p, email: e.target.value }));
              setCreateErrors((p) => ({ ...p, email: "" }));
            }}
            placeholder="amit@swiftlogistics.com"
            error={createErrors.email}
            required
          />

          <div className="form-field">
            <label className="form-field__label" htmlFor="drv-create-pwd">
              Password <span className="form-field__required">*</span>
            </label>
            <div className="relative">
              <input
                id="drv-create-pwd"
                type={showPassword ? "text" : "password"}
                value={createForm.password}
                onChange={(e) => {
                  setCreateForm((p) => ({ ...p, password: e.target.value }));
                  setCreateErrors((p) => ({ ...p, password: "" }));
                }}
                placeholder="Minimum 10 characters"
                minLength={10}
                required
                className={`form-control pr-10 ${createErrors.password ? "form-control--error" : ""}`}
              />
              <button
                type="button"
                onClick={() => setShowPassword((s) => !s)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-slate-400"
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
            {createErrors.password && (
              <span className="form-field__error" role="alert">
                {createErrors.password}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <TextInput
              name="licence_no"
              label="Licence Number"
              value={createForm.licence_no}
              onChange={(e) => {
                setCreateForm((p) => ({ ...p, licence_no: e.target.value }));
                setCreateErrors((p) => ({ ...p, licence_no: "" }));
              }}
              error={createErrors.licence_no}
              required
            />
            <SelectInput
              name="vehicle_type"
              label="Vehicle Type"
              value={createForm.vehicle_type}
              onChange={(e) => {
                setCreateForm((p) => ({ ...p, vehicle_type: e.target.value }));
                setCreateErrors((p) => ({ ...p, vehicle_type: "" }));
              }}
              options={VEHICLE_OPTIONS}
              error={createErrors.vehicle_type}
              required
            />
          </div>

          <TextInput
            name="vehicle_no"
            label="Vehicle Registration Number"
            value={createForm.vehicle_no}
            onChange={(e) => {
              setCreateForm((p) => ({ ...p, vehicle_no: e.target.value }));
              setCreateErrors((p) => ({ ...p, vehicle_no: "" }));
            }}
            placeholder="MH20AB0001"
            error={createErrors.vehicle_no}
            required
          />
        </form>
      </Dialog>

      {/* Edit Driver Dialog */}
      <Dialog
        open={Boolean(editingDriver)}
        onClose={saving ? undefined : () => setEditingDriver(null)}
        title="Edit Driver"
        description="Update linked user identity, vehicle details, and verification status."
        size="medium"
        footer={
          <>
            <Button
              variant="secondary"
              disabled={saving}
              onClick={() => setEditingDriver(null)}
            >
              Cancel
            </Button>
            <Button type="submit" form="edit-driver-form" loading={saving}>
              Save Changes
            </Button>
          </>
        }
      >
        <form
          id="edit-driver-form"
          onSubmit={handleEditSubmit}
          noValidate
          className="space-y-2.5 [&_.form-field]:mb-2"
        >
          {dialogError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700"
            >
              {dialogError}
            </div>
          )}

          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <TextInput
              name="edit_full_name"
              label="Full Name"
              value={editForm.full_name}
              onChange={(e) => {
                setEditForm((p) => ({ ...p, full_name: e.target.value }));
                setEditErrors((p) => ({ ...p, full_name: "" }));
              }}
              error={editErrors.full_name}
              maxLength={120}
              required={Boolean(editingDriver?.full_name)}
            />
            <TextInput
              name="edit_email"
              label="Email"
              type="email"
              value={editForm.email}
              onChange={(e) => {
                setEditForm((p) => ({ ...p, email: e.target.value }));
                setEditErrors((p) => ({ ...p, email: "" }));
              }}
              error={editErrors.email}
              required
            />
          </div>

          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <TextInput
              name="edit_licence_no"
              label="Licence Number"
              value={editForm.licence_no}
              onChange={(e) => {
                setEditForm((p) => ({ ...p, licence_no: e.target.value }));
                setEditErrors((p) => ({ ...p, licence_no: "" }));
              }}
              error={editErrors.licence_no}
              required
            />
            <SelectInput
              name="edit_vehicle_type"
              label="Vehicle Type"
              value={editForm.vehicle_type}
              onChange={(e) => {
                setEditForm((p) => ({ ...p, vehicle_type: e.target.value }));
                setEditErrors((p) => ({ ...p, vehicle_type: "" }));
              }}
              options={VEHICLE_OPTIONS}
              error={editErrors.vehicle_type}
              required
            />
          </div>

          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <TextInput
              name="edit_vehicle_no"
              label="Vehicle Registration Number"
              value={editForm.vehicle_no}
              onChange={(e) => {
                setEditForm((p) => ({ ...p, vehicle_no: e.target.value }));
                setEditErrors((p) => ({ ...p, vehicle_no: "" }));
              }}
              error={editErrors.vehicle_no}
              required
            />
            <SelectInput
              name="edit_status"
              label="Driver Status"
              value={editForm.status}
              onChange={(e) =>
                setEditForm((p) => ({ ...p, status: e.target.value }))
              }
              options={
                editingDriver?.status === "busy"
                  ? [{ value: "busy", label: "Busy (Active Order)" }]
                  : MANUAL_DRIVER_STATUS_OPTIONS
              }
              disabled={
                editingDriver?.status === "busy" || !editForm.is_active || saving
              }
              hint={
                editingDriver?.status === "busy"
                  ? "Managed automatically by order assignment."
                  : !editForm.is_active
                    ? "Inactive drivers remain offline."
                    : undefined
              }
              required
            />
          </div>

          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <SelectInput
              name="edit_is_verified"
              label="Verification"
              value={String(editForm.is_verified)}
              onChange={(e) =>
                setEditForm((p) => ({
                  ...p,
                  is_verified: e.target.value === "true",
                }))
              }
              options={[
                { value: "true", label: "Verified" },
                { value: "false", label: "Unverified" },
              ]}
            />
            <SelectInput
              name="edit_is_active"
              label="Account Status"
              value={String(editForm.is_active)}
              onChange={(e) => {
                const nextActive = e.target.value === "true";
                setEditForm((p) => ({
                  ...p,
                  is_active: nextActive,
                  status:
                    !nextActive && p.status !== "busy" ? "offline" : p.status,
                }));
              }}
              options={[
                { value: "true", label: "Active" },
                { value: "false", label: "Inactive" },
              ]}
            />
          </div>
        </form>
      </Dialog>

      {/* Deactivate / Activate Driver Confirmation Dialog */}
      <Dialog
        open={Boolean(pendingAccountDriver)}
        onClose={togglingAccount ? undefined : closeAccountStatusDialog}
        title={
          pendingAccountDriver?.is_active
            ? "Deactivate Driver"
            : "Activate Driver"
        }
        description={
          pendingAccountDriver
            ? `${pendingAccountDriver.full_name || pendingAccountDriver.email} (${pendingAccountDriver.licence_no})`
            : undefined
        }
        size="small"
        closeOnOverlay={!togglingAccount}
        footer={
          <>
            <Button
              variant="secondary"
              disabled={togglingAccount}
              onClick={closeAccountStatusDialog}
            >
              Cancel
            </Button>
            <Button
              variant={pendingAccountDriver?.is_active ? "danger" : "primary"}
              loading={togglingAccount}
              disabled={togglingAccount}
              onClick={handleConfirmAccountToggle}
            >
              {pendingAccountDriver?.is_active ? "Deactivate" : "Activate"}
            </Button>
          </>
        }
      >
        <div className="space-y-2.5 text-xs leading-relaxed text-slate-600">
          {accountDialogError && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-2.5 font-medium text-red-700"
            >
              {accountDialogError}
            </div>
          )}

          {pendingAccountDriver?.is_active ? (
            <p>
              Deactivating this driver revokes active sessions, sets driver
              status to Offline, and blocks new order assignments. Drivers with
              an active order cannot be deactivated.
            </p>
          ) : (
            <p>
              Activating this driver restores account sign-in access. The
              driver remains Offline until marked Available.
            </p>
          )}
        </div>
      </Dialog>

      {/* Driver Performance Dialog (DR-5) */}
      <DriverPerformanceDialog
        driver={performanceDriver}
        onClose={() => setPerformanceDriver(null)}
      />
    </div>
  );
}

export default Drivers;
