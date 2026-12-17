import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Building2,
  Globe,
  Coins,
  Scale,
  Percent,
  SlidersHorizontal,
  Save,
  RotateCcw,
  RefreshCw,
  Info,
  Mail,
  Lock,
  Eye,
  EyeOff,
} from "lucide-react";

import Button from "../../components/common/Button";
import {
  TextInput,
  SelectInput,
  TextArea,
} from "../../components/common/FormField";
import { useAuth } from "../../context/useAuth";
import {
  changePasswordRequest,
  updateEmailRequest,
} from "../../api/auth";
import { getSettings, updateSettings } from "../../api/settings";

// --------------------------------------------------
// CONSTANTS
// --------------------------------------------------

const CURRENCY_OPTIONS = [
  { value: "INR", label: "INR — Indian Rupee" },
  { value: "USD", label: "USD — US Dollar" },
  { value: "EUR", label: "EUR — Euro" },
  { value: "GBP", label: "GBP — British Pound" },
  { value: "AED", label: "AED — UAE Dirham" },
  { value: "SGD", label: "SGD — Singapore Dollar" },
  { value: "AUD", label: "AUD — Australian Dollar" },
  { value: "CAD", label: "CAD — Canadian Dollar" },
];

const TIMEZONE_OPTIONS = [
  { value: "Asia/Kolkata", label: "Asia/Kolkata (IST)" },
  { value: "UTC", label: "UTC" },
  { value: "Asia/Dubai", label: "Asia/Dubai (GST)" },
  { value: "Asia/Singapore", label: "Asia/Singapore (SGT)" },
  { value: "Europe/London", label: "Europe/London (GMT/BST)" },
  { value: "Europe/Berlin", label: "Europe/Berlin (CET)" },
  { value: "America/New_York", label: "America/New_York (EST)" },
  { value: "America/Los_Angeles", label: "America/Los_Angeles (PST)" },
  { value: "Australia/Sydney", label: "Australia/Sydney (AEST)" },
];

const EMPTY_FORM = {
  company_name: "",
  company_email: "",
  company_phone: "",
  company_address: "",
  currency_code: "INR",
  time_zone: "Asia/Kolkata",
  country_code: "+91",
  base_amount: "5.00",
  rate_per_km: "1.50",
  free_weight_kg: "5.00",
  rate_per_kg: "0.50",
  tax_rate: "0.18",
  auto_dispatch_enabled: false,
  notifications_enabled: true,
  tracking_enabled: true,
};

// --------------------------------------------------
// HELPERS
// --------------------------------------------------

function mapApiToForm(data) {
  return {
    company_name: data?.company_name ?? "",
    company_email: data?.company_email ?? "",
    company_phone: data?.company_phone ?? "",
    company_address: data?.company_address ?? "",
    currency_code: data?.currency_code ?? "INR",
    time_zone: data?.time_zone ?? "Asia/Kolkata",
    country_code: data?.country_code ?? "+91",
    base_amount: data?.base_amount != null ? String(data.base_amount) : "0.00",
    rate_per_km: data?.rate_per_km != null ? String(data.rate_per_km) : "0.00",
    free_weight_kg:
      data?.free_weight_kg != null ? String(data.free_weight_kg) : "0.00",
    rate_per_kg: data?.rate_per_kg != null ? String(data.rate_per_kg) : "0.00",
    tax_rate: data?.tax_rate != null ? String(data.tax_rate) : "0.00",
    auto_dispatch_enabled: Boolean(data?.auto_dispatch_enabled),
    notifications_enabled: Boolean(data?.notifications_enabled),
    tracking_enabled: Boolean(data?.tracking_enabled),
  };
}

function validateForm(form) {
  const errors = {};

  if (!form.company_name.trim()) {
    errors.company_name = "Company name is required.";
  } else if (form.company_name.trim().length > 150) {
    errors.company_name = "Company name cannot exceed 150 characters.";
  }

  if (form.company_email.trim()) {
    const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(
      form.company_email.trim(),
    );
    if (!emailValid) {
      errors.company_email = "Enter a valid company email address.";
    }
  }

  if (form.company_phone.trim()) {
    const compactPhone = form.company_phone.trim().replace(/[\s().-]+/g, "");
    const phoneValid =
      /^\+[1-9]\d{6,14}$/.test(compactPhone) || /^\d{7,15}$/.test(compactPhone);
    if (!phoneValid) {
      errors.company_phone =
        "Enter a valid phone number (for example +919876543210).";
    }
  }

  if (form.company_address.trim().length > 1000) {
    errors.company_address = "Company address cannot exceed 1000 characters.";
  }

  if (!/^[A-Z]{3}$/.test(form.currency_code.trim().toUpperCase())) {
    errors.currency_code = "Currency code must be a 3-letter ISO code.";
  }

  if (!form.time_zone.trim()) {
    errors.time_zone = "Time zone is required.";
  }

  if (!/^\+[1-9]\d{0,3}$/.test(form.country_code.trim())) {
    errors.country_code =
      "Country code must start with + followed by 1 to 4 digits (e.g. +91).";
  }

  const nonNegativeFields = [
    ["base_amount", "Base amount"],
    ["rate_per_km", "Rate per kilometre"],
    ["free_weight_kg", "Free weight"],
    ["rate_per_kg", "Rate per additional kilogram"],
  ];

  for (const [key, label] of nonNegativeFields) {
    const raw = String(form[key]).trim();
    const numeric = Number(raw);
    if (!raw || Number.isNaN(numeric) || numeric < 0) {
      errors[key] = `${label} must be 0 or greater.`;
    }
  }

  const rawTax = String(form.tax_rate).trim();
  const taxNumeric = Number(rawTax);
  if (!rawTax || Number.isNaN(taxNumeric) || taxNumeric < 0 || taxNumeric > 1) {
    errors.tax_rate =
      "Tax rate must be between 0 and 1 (for example 0.18 for 18%).";
  }

  return errors;
}

function extractApiErrors(err) {
  const errorBody = err.response?.data?.error;
  const fieldErrors = {};

  if (errorBody?.fields && typeof errorBody.fields === "object") {
    for (const [key, message] of Object.entries(errorBody.fields)) {
      fieldErrors[key] = String(message);
    }
  }

  const message =
    errorBody?.message ||
    (typeof err.response?.data?.detail === "string"
      ? err.response.data.detail
      : null) ||
    err.message ||
    "Unable to process settings request.";

  return { message, fieldErrors };
}

// --------------------------------------------------
// SUB-COMPONENTS
// --------------------------------------------------

function SectionCard({ icon: Icon, title, description, children }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
      <div className="mb-4 flex items-start gap-3 border-b border-slate-100 pb-3.5">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#EEF1FF] text-[#3144D3]">
          <Icon size={18} />
        </div>

        <div className="min-w-0">
          <h2 className="text-sm font-bold text-[#111A33] sm:text-base">
            {title}
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">{description}</p>
        </div>
      </div>

      {children}
    </section>
  );
}

function PreferenceToggle({
  id,
  name,
  label,
  description,
  checked,
  onChange,
  disabled,
}) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-lg border border-slate-200/80 bg-slate-50/50 p-3.5">
      <div className="min-w-0">
        <label
          htmlFor={id}
          className="block cursor-pointer text-sm font-semibold text-[#111A33]"
        >
          {label}
        </label>
        <p className="mt-0.5 text-xs leading-5 text-slate-500">{description}</p>
      </div>

      <div className="flex shrink-0 items-center gap-2.5">
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            checked
              ? "bg-emerald-50 text-emerald-700"
              : "bg-slate-100 text-slate-600"
          }`}
        >
          {checked ? "Enabled" : "Disabled"}
        </span>

        <button
          id={id}
          type="button"
          role="switch"
          aria-checked={checked}
          disabled={disabled}
          onClick={() =>
            onChange({
              target: {
                name,
                type: "checkbox",
                checked: !checked,
              },
            })
          }
          className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border-2 border-transparent transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] disabled:cursor-not-allowed disabled:opacity-50 ${
            checked ? "bg-[#3144D3]" : "bg-slate-300"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 rounded-full bg-white shadow-xs transition-transform ${
              checked ? "translate-x-5" : "translate-x-0.5"
            }`}
          />
        </button>
      </div>
    </div>
  );
}

// --------------------------------------------------
// SETTINGS PAGE
// --------------------------------------------------

function Settings() {
  const navigate = useNavigate();
  const { user, setUser, logout } = useAuth();

  const [form, setForm] = useState(EMPTY_FORM);
  const [savedForm, setSavedForm] = useState(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [reloadKey, setReloadKey] = useState(0);

  // Admin Account Email Update State
  const [emailForm, setEmailForm] = useState({
    new_email: "",
    current_password: "",
  });
  const [showEmailPassword, setShowEmailPassword] = useState(false);
  const [savingEmail, setSavingEmail] = useState(false);
  const [emailError, setEmailError] = useState("");
  const [emailSuccess, setEmailSuccess] = useState("");

  // Admin Account Password Update State
  const [passwordForm, setPasswordForm] = useState({
    current_password: "",
    new_password: "",
    confirm_password: "",
  });
  const [showCurrentPwd, setShowCurrentPwd] = useState(false);
  const [showNewPwd, setShowNewPwd] = useState(false);
  const [savingPassword, setSavingPassword] = useState(false);
  const [passwordError, setPasswordError] = useState("");
  const [passwordSuccess, setPasswordSuccess] = useState("");

  useEffect(() => {
    let active = true;

    const timer = window.setTimeout(() => {
      if (!active) return;

      setLoading(true);
      setLoadError("");

      getSettings()
        .then((data) => {
          if (!active) return;
          const mapped = mapApiToForm(data);
          setForm(mapped);
          setSavedForm(mapped);
          setFieldErrors({});
        })
        .catch((err) => {
          if (!active) return;
          const parsed = extractApiErrors(err);
          setLoadError(parsed.message);
        })
        .finally(() => {
          if (active) {
            setLoading(false);
          }
        });
    }, 0);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [reloadKey]);

  const isDirty = useMemo(
    () => JSON.stringify(form) !== JSON.stringify(savedForm),
    [form, savedForm],
  );

  const currencyOptions = useMemo(() => {
    if (
      form.currency_code &&
      !CURRENCY_OPTIONS.some((opt) => opt.value === form.currency_code)
    ) {
      return [
        { value: form.currency_code, label: form.currency_code },
        ...CURRENCY_OPTIONS,
      ];
    }
    return CURRENCY_OPTIONS;
  }, [form.currency_code]);

  const timezoneOptions = useMemo(() => {
    if (
      form.time_zone &&
      !TIMEZONE_OPTIONS.some((opt) => opt.value === form.time_zone)
    ) {
      return [
        { value: form.time_zone, label: form.time_zone },
        ...TIMEZONE_OPTIONS,
      ];
    }
    return TIMEZONE_OPTIONS;
  }, [form.time_zone]);

  const taxPercentLabel = useMemo(() => {
    const val = Number(form.tax_rate);
    if (Number.isNaN(val) || val < 0 || val > 1) {
      return "Enter a decimal between 0 and 1 (e.g. 0.18 for 18%).";
    }
    return `Equals ${(val * 100).toFixed(2)}% tax applied to future orders.`;
  }, [form.tax_rate]);

  const handleChange = (event) => {
    const { name, value, type, checked } = event.target;
    const nextValue = type === "checkbox" ? checked : value;

    setForm((previous) => ({
      ...previous,
      [name]: nextValue,
    }));

    setSuccess("");
    setError("");
    setFieldErrors((previous) => {
      if (!previous[name]) return previous;
      const next = { ...previous };
      delete next[name];
      return next;
    });
  };

  const handleCancel = () => {
    setForm(savedForm);
    setFieldErrors({});
    setError("");
    setSuccess("");
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setSuccess("");

    const validationErrors = validateForm(form);
    if (Object.keys(validationErrors).length > 0) {
      setFieldErrors(validationErrors);
      setError("Please fix the highlighted validation errors before saving.");
      return;
    }

    try {
      setSaving(true);
      setFieldErrors({});

      const payload = {
        company_name: form.company_name.trim() || null,
        company_email: form.company_email.trim().toLowerCase() || null,
        company_phone: form.company_phone.trim() || null,
        company_address: form.company_address.trim() || null,
        currency_code: form.currency_code.trim().toUpperCase(),
        time_zone: form.time_zone.trim(),
        country_code: form.country_code.trim(),
        base_amount: String(form.base_amount).trim(),
        rate_per_km: String(form.rate_per_km).trim(),
        free_weight_kg: String(form.free_weight_kg).trim(),
        rate_per_kg: String(form.rate_per_kg).trim(),
        tax_rate: String(form.tax_rate).trim(),
        auto_dispatch_enabled: Boolean(form.auto_dispatch_enabled),
        notifications_enabled: Boolean(form.notifications_enabled),
        tracking_enabled: Boolean(form.tracking_enabled),
      };

      const updated = await updateSettings(payload);
      const mapped = mapApiToForm(updated);
      setForm(mapped);
      setSavedForm(mapped);
      setSuccess(
        "Settings saved successfully. Changes apply to future orders and have been recorded in the Audit Log.",
      );
    } catch (err) {
      const parsed = extractApiErrors(err);
      setError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setFieldErrors(parsed.fieldErrors);
      }
    } finally {
      setSaving(false);
    }
  };

  const handleEmailSubmit = async (event) => {
    event.preventDefault();
    setEmailError("");
    setEmailSuccess("");

    const trimmedEmail = emailForm.new_email.trim().toLowerCase();
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setEmailError("Enter a valid new email address.");
      return;
    }

    if (!emailForm.current_password) {
      setEmailError("Enter your current password to confirm this change.");
      return;
    }

    try {
      setSavingEmail(true);
      const updatedUser = await updateEmailRequest(
        trimmedEmail,
        emailForm.current_password,
      );
      setUser(updatedUser);
      setEmailForm({ new_email: "", current_password: "" });
      setEmailSuccess(
        `Account email updated to ${updatedUser.email} and recorded in the Audit Log.`,
      );
    } catch (err) {
      const parsed = extractApiErrors(err);
      setEmailError(parsed.message);
    } finally {
      setSavingEmail(false);
    }
  };

  const handlePasswordSubmit = async (event) => {
    event.preventDefault();
    setPasswordError("");
    setPasswordSuccess("");

    if (!passwordForm.current_password) {
      setPasswordError("Enter your current password.");
      return;
    }

    if (passwordForm.new_password.length < 10) {
      setPasswordError("New password must contain at least 10 characters.");
      return;
    }

    if (passwordForm.new_password !== passwordForm.confirm_password) {
      setPasswordError("New password and confirmation do not match.");
      return;
    }

    try {
      setSavingPassword(true);
      const res = await changePasswordRequest(
        passwordForm.current_password,
        passwordForm.new_password,
      );
      setPasswordSuccess(
        res?.message || "Password changed successfully. Please sign in again.",
      );
      setPasswordForm({
        current_password: "",
        new_password: "",
        confirm_password: "",
      });
      await logout();
      navigate("/login", { replace: true });
    } catch (err) {
      const parsed = extractApiErrors(err);
      setPasswordError(parsed.message);
    } finally {
      setSavingPassword(false);
    }
  };

  if (loading) {
    return (
      <div className="w-full space-y-4 px-4 py-4 min-[769px]:px-7">
        <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-2xs">
          <span className="data-table__spinner" />
          <span>Loading system settings...</span>
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="w-full space-y-4 px-4 py-4 min-[769px]:px-7">
        <div
          role="alert"
          className="flex flex-col justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 sm:flex-row sm:items-center"
        >
          <span>{loadError}</span>

          <Button
            size="small"
            variant="secondary"
            onClick={() => setReloadKey((prev) => prev + 1)}
          >
            <RefreshCw size={14} />
            Retry
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full space-y-4 px-4 py-3.5 min-[769px]:px-7 min-[769px]:py-4">
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {/* PAGE DESCRIPTION */}

        <p className="text-[13px] text-slate-500 sm:text-sm">
          Configure company details, regional defaults, pricing rules, and
          operational switches.
        </p>

        {/* INFO NOTICE */}

        <div className="flex items-center gap-2 rounded-lg border border-blue-100 bg-blue-50/70 px-3.5 py-2.5 text-xs font-medium text-[#3144D3]">
          <Info size={15} className="shrink-0" />
          <span>
            Settings changes apply only to future orders. Existing order totals
            remain unchanged.
          </span>
        </div>

        {/* SUCCESS / ERROR ALERTS */}

        {success && (
          <div
            role="status"
            className="flex items-center justify-between rounded-lg border border-green-200 bg-green-50 px-3.5 py-2.5 text-xs font-medium text-green-700"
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

        {error && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
          >
            {error}
          </div>
        )}

        {/* SECTION 1: COMPANY DETAILS */}

        <SectionCard
          icon={Building2}
          title="Company Details"
          description="Business identity and contact information printed on invoices and customer notifications."
        >
          <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
            <TextInput
              name="company_name"
              label="Company Name"
              value={form.company_name}
              onChange={handleChange}
              placeholder="Swift Logistics"
              required
              error={fieldErrors.company_name}
              maxLength={150}
              disabled={saving}
            />

            <TextInput
              name="company_email"
              label="Company Email"
              type="email"
              value={form.company_email}
              onChange={handleChange}
              placeholder="support@swiftlogistics.com"
              error={fieldErrors.company_email}
              maxLength={255}
              disabled={saving}
            />

            <TextInput
              name="company_phone"
              label="Company Phone"
              type="tel"
              value={form.company_phone}
              onChange={handleChange}
              placeholder="+919876543210"
              hint="Stored in E.164 format; local numbers use the default country code."
              error={fieldErrors.company_phone}
              maxLength={20}
              disabled={saving}
            />

            <div className="md:col-span-2">
              <TextArea
                name="company_address"
                label="Company Address"
                value={form.company_address}
                onChange={handleChange}
                placeholder="Enter registered office or dispatch hub address"
                rows={3}
                error={fieldErrors.company_address}
                maxLength={1000}
                disabled={saving}
              />
            </div>
          </div>
        </SectionCard>

        {/* SECTION 2: REGIONAL SETTINGS */}

        <SectionCard
          icon={Globe}
          title="Regional Settings"
          description="Currency formatting, operational time zone, and default E.164 phone country code."
        >
          <div className="grid grid-cols-1 gap-x-4 md:grid-cols-3">
            <SelectInput
              name="currency_code"
              label="Currency Code"
              value={form.currency_code}
              onChange={handleChange}
              options={currencyOptions}
              required
              error={fieldErrors.currency_code}
              disabled={saving}
            />

            <SelectInput
              name="time_zone"
              label="Time Zone"
              value={form.time_zone}
              onChange={handleChange}
              options={timezoneOptions}
              required
              error={fieldErrors.time_zone}
              disabled={saving}
            />

            <TextInput
              name="country_code"
              label="Country Code"
              value={form.country_code}
              onChange={handleChange}
              placeholder="+91"
              hint="Prefix for local phone numbers (for example +91)."
              required
              error={fieldErrors.country_code}
              maxLength={5}
              disabled={saving}
            />
          </div>
        </SectionCard>

        {/* SECTIONS 3, 4 & 5: PRICING & TAX */}

        <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
          <SectionCard
            icon={Coins}
            title="Base Pricing"
            description="Fixed order fee and per-kilometre distance charge."
          >
            <TextInput
              name="base_amount"
              label={`Base Amount (${form.currency_code || "INR"})`}
              type="number"
              step="0.01"
              min="0"
              value={form.base_amount}
              onChange={handleChange}
              required
              error={fieldErrors.base_amount}
              disabled={saving}
            />

            <TextInput
              name="rate_per_km"
              label={`Rate Per Kilometre (${form.currency_code || "INR"})`}
              type="number"
              step="0.01"
              min="0"
              value={form.rate_per_km}
              onChange={handleChange}
              required
              error={fieldErrors.rate_per_km}
              disabled={saving}
            />
          </SectionCard>

          <SectionCard
            icon={Scale}
            title="Weight Pricing"
            description="Included parcel weight allowance and extra-kilogram charge."
          >
            <TextInput
              name="free_weight_kg"
              label="Free Weight (kg)"
              type="number"
              step="0.01"
              min="0"
              value={form.free_weight_kg}
              onChange={handleChange}
              required
              error={fieldErrors.free_weight_kg}
              disabled={saving}
            />

            <TextInput
              name="rate_per_kg"
              label={`Rate Per Additional Kilogram (${form.currency_code || "INR"})`}
              type="number"
              step="0.01"
              min="0"
              value={form.rate_per_kg}
              onChange={handleChange}
              required
              error={fieldErrors.rate_per_kg}
              disabled={saving}
            />
          </SectionCard>

          <SectionCard
            icon={Percent}
            title="Tax Configuration"
            description="Decimal tax rate applied to calculated order subtotals."
          >
            <TextInput
              name="tax_rate"
              label="Tax Rate (0 to 1)"
              type="number"
              step="0.0001"
              min="0"
              max="1"
              value={form.tax_rate}
              onChange={handleChange}
              hint={taxPercentLabel}
              required
              error={fieldErrors.tax_rate}
              disabled={saving}
            />
          </SectionCard>
        </div>

        {/* SECTION 6: OPERATIONAL PREFERENCES */}

        <SectionCard
          icon={SlidersHorizontal}
          title="Operational Preferences"
          description="System switches for automatic dispatch, customer notifications, and live tracking."
        >
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
            <PreferenceToggle
              id="pref-auto-dispatch"
              name="auto_dispatch_enabled"
              label="Automatic Dispatch"
              description="Assign pending orders automatically every 5 minutes to the nearest eligible driver."
              checked={form.auto_dispatch_enabled}
              onChange={handleChange}
              disabled={saving}
            />

            <PreferenceToggle
              id="pref-notifications"
              name="notifications_enabled"
              label="Notifications"
              description="Queue email and SMS updates to the outbox on delivery milestones."
              checked={form.notifications_enabled}
              onChange={handleChange}
              disabled={saving}
            />

            <PreferenceToggle
              id="pref-tracking"
              name="tracking_enabled"
              label="Live Tracking"
              description="Enable real-time driver location updates and customer tracking pages."
              checked={form.tracking_enabled}
              onChange={handleChange}
              disabled={saving}
            />
          </div>
        </SectionCard>

        {/* BOTTOM ACTION BAR */}

        <div className="flex flex-col-reverse gap-2 border-t border-slate-200 pt-3 sm:flex-row sm:justify-end">
          <Button
            type="button"
            variant="secondary"
            disabled={!isDirty || saving}
            onClick={handleCancel}
          >
            <RotateCcw size={14} />
            Cancel
          </Button>

          <Button type="submit" loading={saving} disabled={!isDirty || saving}>
            <Save size={14} />
            Save Settings
          </Button>
        </div>
      </form>

      {/* SECTION 7: ADMIN ACCOUNT CREDENTIALS (EMAIL & PASSWORD) */}

      <div className="grid grid-cols-1 gap-4 pt-2 lg:grid-cols-2">
        {/* UPDATE ACCOUNT EMAIL */}
        <SectionCard
          icon={Mail}
          title="Update Account Email"
          description={`Currently signed in as ${user?.email || "Admin"}.`}
        >
          <form onSubmit={handleEmailSubmit} noValidate className="space-y-2">
            {emailSuccess && (
              <div
                role="status"
                className="rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs font-medium text-green-700"
              >
                {emailSuccess}
              </div>
            )}

            {emailError && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
              >
                {emailError}
              </div>
            )}

            <TextInput
              name="new_email"
              label="New Email Address"
              type="email"
              value={emailForm.new_email}
              onChange={(event) => {
                setEmailForm((prev) => ({
                  ...prev,
                  new_email: event.target.value,
                }));
                setEmailError("");
                setEmailSuccess("");
              }}
              placeholder="new-admin@swiftlogistics.com"
              required
              disabled={savingEmail}
            />

            <div className="form-field">
              <label
                className="form-field__label"
                htmlFor="email-current-password"
              >
                Current Password <span className="form-field__required">*</span>
              </label>

              <div className="relative">
                <input
                  id="email-current-password"
                  type={showEmailPassword ? "text" : "password"}
                  value={emailForm.current_password}
                  onChange={(event) => {
                    setEmailForm((prev) => ({
                      ...prev,
                      current_password: event.target.value,
                    }));
                    setEmailError("");
                  }}
                  placeholder="Enter current password"
                  required
                  disabled={savingEmail}
                  className="form-control pr-10"
                />

                <button
                  type="button"
                  onClick={() => setShowEmailPassword((prev) => !prev)}
                  aria-label={
                    showEmailPassword ? "Hide password" : "Show password"
                  }
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 transition hover:text-slate-600"
                >
                  {showEmailPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="flex justify-end pt-1">
              <Button type="submit" size="small" loading={savingEmail}>
                Update Email
              </Button>
            </div>
          </form>
        </SectionCard>

        {/* CHANGE PASSWORD */}
        <SectionCard
          icon={Lock}
          title="Update Password"
          description="Changing your password revokes existing sessions and requires signing in again."
        >
          <form
            onSubmit={handlePasswordSubmit}
            noValidate
            className="space-y-2"
          >
            {passwordSuccess && (
              <div
                role="status"
                className="rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs font-medium text-green-700"
              >
                {passwordSuccess}
              </div>
            )}

            {passwordError && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
              >
                {passwordError}
              </div>
            )}

            <div className="form-field">
              <label
                className="form-field__label"
                htmlFor="pwd-current-password"
              >
                Current Password <span className="form-field__required">*</span>
              </label>

              <div className="relative">
                <input
                  id="pwd-current-password"
                  type={showCurrentPwd ? "text" : "password"}
                  value={passwordForm.current_password}
                  onChange={(event) => {
                    setPasswordForm((prev) => ({
                      ...prev,
                      current_password: event.target.value,
                    }));
                    setPasswordError("");
                  }}
                  placeholder="Enter current password"
                  required
                  disabled={savingPassword}
                  className="form-control pr-10"
                />

                <button
                  type="button"
                  onClick={() => setShowCurrentPwd((prev) => !prev)}
                  aria-label={
                    showCurrentPwd ? "Hide password" : "Show password"
                  }
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 transition hover:text-slate-600"
                >
                  {showCurrentPwd ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
              <div className="form-field">
                <label className="form-field__label" htmlFor="pwd-new-password">
                  New Password <span className="form-field__required">*</span>
                </label>

                <div className="relative">
                  <input
                    id="pwd-new-password"
                    type={showNewPwd ? "text" : "password"}
                    value={passwordForm.new_password}
                    onChange={(event) => {
                      setPasswordForm((prev) => ({
                        ...prev,
                        new_password: event.target.value,
                      }));
                      setPasswordError("");
                    }}
                    placeholder="Minimum 10 characters"
                    minLength={10}
                    required
                    disabled={savingPassword}
                    className="form-control pr-10"
                  />

                  <button
                    type="button"
                    onClick={() => setShowNewPwd((prev) => !prev)}
                    aria-label={showNewPwd ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 transition hover:text-slate-600"
                  >
                    {showNewPwd ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
              </div>

              <TextInput
                name="confirm_password"
                label="Confirm New Password"
                type={showNewPwd ? "text" : "password"}
                value={passwordForm.confirm_password}
                onChange={(event) => {
                  setPasswordForm((prev) => ({
                    ...prev,
                    confirm_password: event.target.value,
                  }));
                  setPasswordError("");
                }}
                placeholder="Re-enter new password"
                minLength={10}
                required
                disabled={savingPassword}
              />
            </div>

            <div className="flex justify-end pt-1">
              <Button type="submit" size="small" loading={savingPassword}>
                Update Password
              </Button>
            </div>
          </form>
        </SectionCard>
      </div>
    </div>
  );
}

export default Settings;
