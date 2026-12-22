import { useEffect, useState } from "react";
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
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";
import { SelectInput, TextInput } from "../../components/common/FormField";
import { getDrivers, updateDriver } from "../../api/drivers";
import { createUser } from "../../api/users";
import {
  extractApiErrors,
  formatFieldLabel,
  getErrorMessage,
  getPageNumbers,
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

function SummaryCard({ title, value, icon: Icon, cardClass, iconClass }) {
  return (
    <div
      className={`flex items-center justify-between gap-2.5 rounded-xl border px-3.5 py-2.5 shadow-2xs sm:px-4 sm:py-3 ${cardClass}`}
    >
      <div className="min-w-0">
        <p className="truncate text-[11px] font-medium text-slate-600 sm:text-xs">
          {title}
        </p>
        <h3 className="mt-0.5 text-lg font-bold leading-tight text-[#111A33] sm:text-2xl">
          {value ?? 0}
        </h3>
      </div>
      <div
        aria-hidden="true"
        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl sm:h-10 sm:w-10 ${iconClass}`}
      >
        <Icon size={18} />
      </div>
    </div>
  );
}

function Drivers() {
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
  }, [page, search, statusFilter, vehicleFilter, verifiedFilter, reloadKey]);

  const resetFilters = () => {
    setSearchInput("");
    setSearch("");
    setStatusFilter("");
    setVehicleFilter("");
    setVerifiedFilter("");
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
        status: editForm.status,
        is_verified: Boolean(editForm.is_verified),
        is_active: Boolean(editForm.is_active),
      };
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
    try {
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
    }
  };

  const columns = [
    {
      key: "full_name",
      label: "Driver",
      width: "25%",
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
      width: "19%",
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
      label: "Licence No.",
      width: "16%",
      render: (val) => (
        <span className="font-mono text-xs text-slate-700">{val}</span>
      ),
    },
    {
      key: "status",
      label: "Status",
      width: "13%",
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
      width: "14%",
      render: (val) => <VerificationBadge verified={val} />,
    },
    {
      key: "actions",
      label: "Actions",
      width: "13%",
      headerClassName: "text-right!",
      cellClassName: "text-right!",
      render: (_, drv) => (
        <div className="inline-flex items-center justify-end gap-1.5">
          <Button
            size="small"
            variant="secondary"
            onClick={() => handleToggleVerify(drv)}
          >
            {drv.is_verified ? "Unverify" : "Verify"}
          </Button>
          <button
            type="button"
            onClick={() => openEditModal(drv)}
            aria-label={`Edit ${drv.full_name || drv.email}`}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-600 transition hover:border-[#3144D3] hover:text-[#3144D3]"
          >
            <Pencil size={14} aria-hidden="true" />
          </button>
        </div>
      ),
    },
  ];

  const startRecord = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const endRecord = Math.min(page * PAGE_SIZE, total);
  const pageNumbers = getPageNumbers(page, pages);

  return (
    <div className="w-full space-y-3 px-4 py-3 lg:px-7 lg:py-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-[#111A33]">Drivers</h1>
          <p className="text-[13px] text-slate-500">
            Manage driver profiles, vehicle registrations, availability, and verification status.
          </p>
        </div>

        <Button size="small" onClick={openCreateModal}>
          <Plus size={15} aria-hidden="true" />
          <span>Add Driver</span>
        </Button>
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

      <div className="grid grid-cols-2 gap-2.5 sm:gap-3 xl:grid-cols-4">
        <SummaryCard
          title="Total Drivers"
          value={summary.total_drivers}
          icon={Truck}
          cardClass="border-[#E2E8FF] bg-[#F5F7FF]"
          iconClass="bg-[#E5EBFF] text-[#3144D3]"
        />
        <SummaryCard
          title="Available"
          value={summary.available}
          icon={CheckCircle2}
          cardClass="border-[#D8F5E1] bg-[#F0FDF4]"
          iconClass="bg-[#DCFCE7] text-[#16A34A]"
        />
        <SummaryCard
          title="Verified"
          value={summary.verified}
          icon={ShieldCheck}
          cardClass="border-[#DCE7FF] bg-[#F0F5FF]"
          iconClass="bg-[#E0EAFF] text-[#2563EB]"
        />
        <SummaryCard
          title="Unverified"
          value={summary.unverified}
          icon={Clock}
          cardClass="border-[#FDEFC7] bg-[#FFFBEB]"
          iconClass="bg-[#FEF3C7] text-[#D97706]"
        />
      </div>

      {/* Filters */}
      <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-2xs">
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
              placeholder="Search by driver name, email, vehicle or licence..."
              aria-label="Search drivers"
              className="h-9 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-[13px] text-[#111A33] outline-none focus:border-[#3144D3]"
            />
          </div>

          <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-center">
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by driver status"
              className="h-9 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none focus:border-[#3144D3]"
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
              className="h-9 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none focus:border-[#3144D3]"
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
              className="h-9 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none focus:border-[#3144D3]"
            >
              <option value="">All Verification</option>
              <option value="true">Verified</option>
              <option value="false">Unverified</option>
            </select>

            <Button variant="secondary" size="small" onClick={resetFilters}>
              <RotateCcw size={14} aria-hidden="true" />
              <span>Reset</span>
            </Button>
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
                    </div>
                  </div>
                  <div className="flex items-center justify-end gap-2 pt-1">
                    <Button
                      size="small"
                      variant="secondary"
                      onClick={() => handleToggleVerify(drv)}
                    >
                      {drv.is_verified ? "Unverify" : "Verify"}
                    </Button>
                    <Button
                      size="small"
                      variant="secondary"
                      onClick={() => openEditModal(drv)}
                    >
                      Edit
                    </Button>
                  </div>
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

        <div className="flex flex-col items-center justify-between gap-2.5 border-t border-slate-200 px-3.5 py-2.5 sm:flex-row">
          <p className="text-xs text-slate-500">
            Showing{" "}
            <span className="font-semibold text-[#111A33]">
              {startRecord}–{endRecord}
            </span>{" "}
            of <span className="font-semibold text-[#111A33]">{total}</span>{" "}
            drivers
          </p>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => p - 1)}
              aria-label="Previous page"
              className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-600 disabled:opacity-40"
            >
              <ChevronLeft size={14} />
            </button>
            {pageNumbers.map((num) => (
              <button
                key={num}
                type="button"
                disabled={loading}
                onClick={() => setPage(num)}
                className={`h-8 min-w-[28px] rounded-md border px-2 text-xs font-semibold ${
                  num === page
                    ? "border-[#3144D3] bg-[#3144D3] text-white"
                    : "border-slate-200 bg-white text-slate-600"
                }`}
              >
                {num}
              </button>
            ))}
            <button
              type="button"
              disabled={page >= pages || loading}
              onClick={() => setPage((p) => p + 1)}
              aria-label="Next page"
              className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-600 disabled:opacity-40"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </section>

      {/* Add Driver Dialog */}
      <Dialog
        open={createOpen}
        onClose={saving ? undefined : () => setCreateOpen(false)}
        title="Add Driver"
        description="Create a linked driver user account and vehicle profile."
        size="medium"
        footer={
          <div className="flex justify-end gap-2">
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
          </div>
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
          <div className="flex justify-end gap-2">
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
          </div>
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
              options={DRIVER_STATUS_OPTIONS}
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
              onChange={(e) =>
                setEditForm((p) => ({
                  ...p,
                  is_active: e.target.value === "true",
                }))
              }
              options={[
                { value: "true", label: "Active" },
                { value: "false", label: "Inactive" },
              ]}
            />
          </div>
        </form>
      </Dialog>
    </div>
  );
}

export default Drivers;
