import {
  CheckCircle2,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Button,
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
  ConfirmDialog,
  ErrorMessage,
  Input,
  LoadingIndicator,
  Select,
} from '../components/ui'
import { getSettings, updateSettings } from '../services/settingsService'
import { extractApiError, formatDateTime } from '../utils/formatters'

const TABS = [
  { id: 'company', label: 'Company Details' },
  { id: 'regional', label: 'Regional Settings' },
  { id: 'categories', label: 'Categories' },
  { id: 'priority', label: 'Priority Configuration' },
  { id: 'sla', label: 'Complaint Service Times' },
]

const COMMON_COUNTRY_CODES = [
  { code: '+91', label: '+91 (India)' },
  { code: '+1', label: '+1 (US / Canada)' },
  { code: '+44', label: '+44 (United Kingdom)' },
  { code: '+971', label: '+971 (UAE)' },
  { code: '+65', label: '+65 (Singapore)' },
  { code: '+61', label: '+61 (Australia)' },
  { code: '+49', label: '+49 (Germany)' },
]

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const PHONE_PATTERN = /^\+[1-9]\d{6,14}$/
const COUNTRY_CODE_PATTERN = /^\+[1-9]\d{0,3}$/

function extractSettingsSections(data) {
  return {
    company_details: {
      company_name: data.company_details?.company_name ?? '',
      company_email: data.company_details?.company_email ?? '',
      company_phone: data.company_details?.company_phone ?? '',
      company_address: data.company_details?.company_address ?? '',
    },
    regional_settings: {
      timezone: data.regional_settings?.timezone ?? '',
      default_country_code: data.regional_settings?.default_country_code ?? '',
    },
    categories: {
      complaint_categories: [
        ...(data.categories?.complaint_categories ?? []),
      ],
      customer_categories: [
        ...(data.categories?.customer_categories ?? []),
      ],
    },
    priority_limits: {
      vip_min_order_value: Number(
        data.priority_limits?.vip_min_order_value ?? 0
      ),
      high_min_order_value: Number(
        data.priority_limits?.high_min_order_value ?? 0
      ),
      lookback_days: Number(data.priority_limits?.lookback_days ?? 0),
    },
    complaint_service_times: {
      high: {
        first_response_hours: Number(
          data.complaint_service_times?.high?.first_response_hours ?? 0
        ),
        resolution_hours: Number(
          data.complaint_service_times?.high?.resolution_hours ?? 0
        ),
      },
      medium: {
        first_response_hours: Number(
          data.complaint_service_times?.medium?.first_response_hours ?? 0
        ),
        resolution_hours: Number(
          data.complaint_service_times?.medium?.resolution_hours ?? 0
        ),
      },
      low: {
        first_response_hours: Number(
          data.complaint_service_times?.low?.first_response_hours ?? 0
        ),
        resolution_hours: Number(
          data.complaint_service_times?.low?.resolution_hours ?? 0
        ),
      },
    },
  }
}

function validateSettingsForm(values, validTimezones) {
  const errors = {}

  const company = values.company_details
  if (company.company_name.trim().length < 2) {
    errors.company_name = 'Company name must be at least 2 characters.'
  }
  if (!EMAIL_PATTERN.test(company.company_email.trim())) {
    errors.company_email = 'Enter a valid company email address.'
  }
  if (!PHONE_PATTERN.test(company.company_phone.trim())) {
    errors.company_phone =
      'Enter an international phone number (e.g. +912200000000).'
  }
  if (company.company_address.trim().length < 2) {
    errors.company_address = 'Company address must be at least 2 characters.'
  }

  const regional = values.regional_settings
  if (
    !regional.timezone.trim() ||
    (validTimezones.length > 0 &&
      !validTimezones.includes(regional.timezone.trim()))
  ) {
    errors.timezone = 'Select a valid IANA time zone.'
  }
  if (!COUNTRY_CODE_PATTERN.test(regional.default_country_code.trim())) {
    errors.default_country_code =
      'Country code must start with + followed by 1 to 4 digits (e.g. +91).'
  }

  if (values.categories.complaint_categories.length === 0) {
    errors.complaint_categories =
      'At least one complaint category is required.'
  }
  if (values.categories.customer_categories.length === 0) {
    errors.customer_categories = 'At least one customer category is required.'
  }

  const priority = values.priority_limits
  if (!Number.isFinite(priority.vip_min_order_value) || priority.vip_min_order_value < 1) {
    errors.vip_min_order_value = 'VIP threshold must be at least 1.'
  }
  if (
    !Number.isFinite(priority.high_min_order_value) ||
    priority.high_min_order_value < 1
  ) {
    errors.high_min_order_value = 'High threshold must be at least 1.'
  }
  if (
    Number.isFinite(priority.vip_min_order_value) &&
    Number.isFinite(priority.high_min_order_value) &&
    priority.vip_min_order_value <= priority.high_min_order_value
  ) {
    errors.vip_min_order_value =
      'VIP threshold must be greater than High priority threshold.'
  }
  if (
    !Number.isInteger(priority.lookback_days) ||
    priority.lookback_days < 1 ||
    priority.lookback_days > 3650
  ) {
    errors.lookback_days = 'Lookback window must be between 1 and 3650 days.'
  }

  const sla = values.complaint_service_times
  for (const level of ['high', 'medium', 'low']) {
    const target = sla[level]
    if (
      !Number.isInteger(target.first_response_hours) ||
      target.first_response_hours < 1
    ) {
      errors[`sla_${level}_first`] = 'First response must be at least 1 hour.'
    }
    if (
      !Number.isInteger(target.resolution_hours) ||
      target.resolution_hours < 1
    ) {
      errors[`sla_${level}_resolution`] = 'Resolution must be at least 1 hour.'
    } else if (target.resolution_hours < target.first_response_hours) {
      errors[`sla_${level}_resolution`] =
        'Resolution hours must be greater than or equal to first response hours.'
    }
  }

  if (
    !(
      sla.high.first_response_hours <= sla.medium.first_response_hours &&
      sla.medium.first_response_hours <= sla.low.first_response_hours
    )
  ) {
    errors.sla_progression =
      'First response hours must follow High <= Medium <= Low urgency.'
  } else if (
    !(
      sla.high.resolution_hours <= sla.medium.resolution_hours &&
      sla.medium.resolution_hours <= sla.low.resolution_hours
    )
  ) {
    errors.sla_progression =
      'Resolution hours must follow High <= Medium <= Low urgency.'
  }

  return errors
}

function findErrorTab(errors) {
  const keys = Object.keys(errors)
  if (keys.length === 0) return null
  if (
    keys.some((k) =>
      ['company_name', 'company_email', 'company_phone', 'company_address'].includes(
        k
      )
    )
  ) {
    return 'company'
  }
  if (keys.some((k) => ['timezone', 'default_country_code'].includes(k))) {
    return 'regional'
  }
  if (
    keys.some((k) =>
      ['complaint_categories', 'customer_categories'].includes(k)
    )
  ) {
    return 'categories'
  }
  if (
    keys.some((k) =>
      ['vip_min_order_value', 'high_min_order_value', 'lookback_days'].includes(
        k
      )
    )
  ) {
    return 'priority'
  }
  return 'sla'
}

function CategoryListEditor({
  title,
  description,
  items,
  onAdd,
  onRemove,
  placeholder,
  error,
}) {
  const [draft, setDraft] = useState('')
  const [localError, setLocalError] = useState(null)

  const handleAdd = () => {
    const trimmed = draft.trim()
    if (trimmed.length < 2 || trimmed.length > 60) {
      setLocalError('Category must be between 2 and 60 characters.')
      return
    }
    if (items.some((item) => item.toLowerCase() === trimmed.toLowerCase())) {
      setLocalError('This category already exists.')
      return
    }
    setLocalError(null)
    onAdd(trimmed)
    setDraft('')
  }

  return (
    <div className="space-y-3">
      <div>
        <h4 className="text-sm font-semibold text-navy-900">{title}</h4>
        <p className="text-[13px] font-normal text-slate-500">{description}</p>
      </div>

      <div className="flex flex-wrap gap-2">
        <div className="min-w-[220px] flex-1">
          <Input
            name={`add-${title.toLowerCase().replace(/\s+/g, '-')}`}
            placeholder={placeholder}
            value={draft}
            error={localError || error}
            onChange={(event) => {
              setDraft(event.target.value)
              if (localError) setLocalError(null)
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault()
                handleAdd()
              }
            }}
          />
        </div>
        <Button type="button" variant="secondary" onClick={handleAdd}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>Add</span>
        </Button>
      </div>

      <ul className="flex flex-wrap gap-2">
        {items.map((item) => (
          <li
            key={item}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-navy-900"
          >
            <span>{item}</span>
            <button
              type="button"
              onClick={() => onRemove(item)}
              aria-label={`Remove ${item}`}
              className="crm-control inline-flex h-4 w-4 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200 hover:text-red-600 cursor-pointer"
            >
              <Trash2 className="h-3 w-3" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function SettingsPage() {
  const [activeTab, setActiveTab] = useState('company')
  const [savedValues, setSavedValues] = useState(null)
  const [formValues, setFormValues] = useState(null)
  const [availableTimezones, setAvailableTimezones] = useState([])
  const [lastMeta, setLastMeta] = useState({ updated_at: null })

  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [loadError, setLoadError] = useState(null)
  const [saveError, setSaveError] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})
  const [successMessage, setSuccessMessage] = useState(null)
  const [discardDialogOpen, setDiscardDialogOpen] = useState(false)

  const applyApiResponse = (data) => {
    const sections = extractSettingsSections(data)
    setSavedValues(sections)
    setFormValues(sections)
    setAvailableTimezones(data.available_timezones || [])
    setLastMeta({ updated_at: data.updated_at || null })
    setLoadError(null)
  }

  const reloadSettings = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const data = await getSettings()
      applyApiResponse(data)
    } catch (error) {
      setLoadError(extractApiError(error, 'Failed to load CRM settings.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()

    getSettings({ signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          applyApiResponse(data)
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setLoadError(extractApiError(error, 'Failed to load CRM settings.'))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [])

  const isDirty = useMemo(() => {
    if (!savedValues || !formValues) return false
    return JSON.stringify(savedValues) !== JSON.stringify(formValues)
  }, [savedValues, formValues])

  useEffect(() => {
    if (!isDirty) return undefined
    const handleBeforeUnload = (event) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => window.removeEventListener('beforeunload', handleBeforeUnload)
  }, [isDirty])

  const timezoneOptions = useMemo(() => {
    return availableTimezones.map((tz) => ({ value: tz, label: tz }))
  }, [availableTimezones])

  const updateSectionField = (section, field, value) => {
    setSuccessMessage(null)
    setFormValues((prev) => ({
      ...prev,
      [section]: {
        ...prev[section],
        [field]: value,
      },
    }))
  }

  const updateSlaField = (urgency, field, rawValue) => {
    const parsed = rawValue === '' ? 0 : Number.parseInt(rawValue, 10)
    setSuccessMessage(null)
    setFormValues((prev) => ({
      ...prev,
      complaint_service_times: {
        ...prev.complaint_service_times,
        [urgency]: {
          ...prev.complaint_service_times[urgency],
          [field]: Number.isNaN(parsed) ? 0 : parsed,
        },
      },
    }))
  }

  const handleSave = async (event) => {
    event.preventDefault()
    if (!formValues) return

    setSaveError(null)
    setSuccessMessage(null)

    const errors = validateSettingsForm(formValues, availableTimezones)
    setFieldErrors(errors)
    if (Object.keys(errors).length > 0) {
      const errorTab = findErrorTab(errors)
      if (errorTab) setActiveTab(errorTab)
      return
    }

    setSaving(true)
    try {
      const updated = await updateSettings({
        company_details: {
          ...formValues.company_details,
          company_name: formValues.company_details.company_name.trim(),
          company_email: formValues.company_details.company_email.trim(),
          company_phone: formValues.company_details.company_phone.trim(),
          company_address: formValues.company_details.company_address.trim(),
        },
        regional_settings: {
          timezone: formValues.regional_settings.timezone.trim(),
          default_country_code:
            formValues.regional_settings.default_country_code.trim(),
        },
        categories: formValues.categories,
        priority_limits: formValues.priority_limits,
        complaint_service_times: formValues.complaint_service_times,
      })
      applyApiResponse(updated)
      setFieldErrors({})
      setSuccessMessage('Settings saved successfully.')
    } catch (error) {
      setSaveError(extractApiError(error, 'Unable to save settings.'))
    } finally {
      setSaving(false)
    }
  }

  const handleConfirmDiscard = () => {
    if (savedValues) {
      setFormValues(savedValues)
    }
    setFieldErrors({})
    setSaveError(null)
    setDiscardDialogOpen(false)
  }

  if (loading) {
    return (
      <div className="py-12">
        <LoadingIndicator fullPage label="Loading CRM settings..." />
      </div>
    )
  }

  if (loadError && !formValues) {
    return (
      <div className="space-y-4">
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Settings
        </h2>
        <ErrorMessage
          title="Unable to Load Settings"
          message={loadError}
          onRetry={reloadSettings}
        />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Settings
          </h2>
          <p className="mt-1 text-sm font-normal text-slate-600">
            Configure company profile, regional defaults, categories, priority
            rules, and complaint service targets.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {isDirty && (
            <span className="rounded-full border border-orange-200 bg-orange-50 px-3 py-1 text-xs font-medium text-orange-700">
              Unsaved changes
            </span>
          )}
          {lastMeta.updated_at && !isDirty && (
            <span className="text-xs text-slate-500">
              Last updated {formatDateTime(lastMeta.updated_at)}
            </span>
          )}
        </div>
      </div>

      {successMessage && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2
              className="h-4 w-4 shrink-0 text-emerald-600"
              aria-hidden="true"
            />
            <span className="font-medium">{successMessage}</span>
          </div>
          <button
            type="button"
            onClick={() => setSuccessMessage(null)}
            aria-label="Dismiss notification"
            className="crm-control inline-flex h-7 w-7 items-center justify-center rounded-md text-emerald-600 hover:bg-emerald-100 cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      {saveError && (
        <ErrorMessage
          title="Settings Update Failed"
          message={saveError}
          onDismiss={() => setSaveError(null)}
        />
      )}

      <form onSubmit={handleSave} noValidate className="space-y-5">
        <div
          role="tablist"
          aria-label="CRM settings sections"
          className="flex overflow-x-auto border-b border-slate-200 bg-white rounded-t-xl px-2"
        >
          {TABS.map((tab) => {
            const selected = activeTab === tab.id
            return (
              <button
                key={tab.id}
                id={`tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setActiveTab(tab.id)}
                className={`crm-control relative shrink-0 whitespace-nowrap px-4 py-3 text-sm font-medium transition-colors cursor-pointer ${
                  selected
                    ? 'text-navy-900 after:absolute after:inset-x-0 after:bottom-0 after:border-b-2 after:border-orange-600'
                    : 'text-slate-500 hover:text-navy-900'
                }`}
              >
                {tab.label}
              </button>
            )
          })}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-company"
          hidden={activeTab !== 'company'}
        >
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Company Details</CardTitle>
                <CardDescription>
                  Primary organization identity and official CRM contact
                  details.
                </CardDescription>
              </div>
            </CardHeader>

            <div className="grid gap-4 sm:grid-cols-2">
              <Input
                label="Company Name"
                name="company_name"
                value={formValues.company_details.company_name}
                onChange={(event) => {
                  updateSectionField(
                    'company_details',
                    'company_name',
                    event.target.value
                  )
                  setFieldErrors((prev) => ({ ...prev, company_name: undefined }))
                }}
                error={fieldErrors.company_name}
                required
              />

              <Input
                label="Support Email"
                name="company_email"
                type="email"
                value={formValues.company_details.company_email}
                onChange={(event) => {
                  updateSectionField(
                    'company_details',
                    'company_email',
                    event.target.value
                  )
                  setFieldErrors((prev) => ({
                    ...prev,
                    company_email: undefined,
                  }))
                }}
                error={fieldErrors.company_email}
                required
              />

              <Input
                label="Company Phone"
                name="company_phone"
                type="tel"
                hint="International E.164 format, e.g. +912200000000"
                value={formValues.company_details.company_phone}
                onChange={(event) => {
                  updateSectionField(
                    'company_details',
                    'company_phone',
                    event.target.value
                  )
                  setFieldErrors((prev) => ({
                    ...prev,
                    company_phone: undefined,
                  }))
                }}
                error={fieldErrors.company_phone}
                required
              />

              <Input
                label="Office Address"
                name="company_address"
                value={formValues.company_details.company_address}
                onChange={(event) => {
                  updateSectionField(
                    'company_details',
                    'company_address',
                    event.target.value
                  )
                  setFieldErrors((prev) => ({
                    ...prev,
                    company_address: undefined,
                  }))
                }}
                error={fieldErrors.company_address}
                required
              />
            </div>
          </Card>
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-regional"
          hidden={activeTab !== 'regional'}
        >
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Regional Settings</CardTitle>
                <CardDescription>
                  Default IANA time zone and phone country code used across CRM
                  operations.
                </CardDescription>
              </div>
            </CardHeader>

            <div className="grid gap-4 sm:grid-cols-2">
              <Select
                label="Time Zone (IANA)"
                name="timezone"
                value={formValues.regional_settings.timezone}
                options={timezoneOptions}
                hint="All timestamps and SLA schedules align to this IANA zone."
                onChange={(event) => {
                  updateSectionField(
                    'regional_settings',
                    'timezone',
                    event.target.value
                  )
                  setFieldErrors((prev) => ({ ...prev, timezone: undefined }))
                }}
                error={fieldErrors.timezone}
                required
              />

              <div>
                <Input
                  label="Default Country Code"
                  name="default_country_code"
                  list="country-calling-codes"
                  placeholder="+91"
                  hint="Calling code starting with + (e.g. +91, +1, +44)"
                  value={formValues.regional_settings.default_country_code}
                  onChange={(event) => {
                    updateSectionField(
                      'regional_settings',
                      'default_country_code',
                      event.target.value
                    )
                    setFieldErrors((prev) => ({
                      ...prev,
                      default_country_code: undefined,
                    }))
                  }}
                  error={fieldErrors.default_country_code}
                  required
                />
                <datalist id="country-calling-codes">
                  {COMMON_COUNTRY_CODES.map((item) => (
                    <option key={item.code} value={item.code}>
                      {item.label}
                    </option>
                  ))}
                </datalist>
              </div>
            </div>
          </Card>
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-categories"
          hidden={activeTab !== 'categories'}
        >
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Categories</CardTitle>
                <CardDescription>
                  Maintain standardized categories for complaint intake and
                  customer segmentation.
                </CardDescription>
              </div>
            </CardHeader>

            <div className="grid gap-6 lg:grid-cols-2">
              <CategoryListEditor
                title="Complaint Categories"
                description="Used when logging and classifying customer complaints."
                placeholder="Add complaint category..."
                items={formValues.categories.complaint_categories}
                error={fieldErrors.complaint_categories}
                onAdd={(item) => {
                  updateSectionField('categories', 'complaint_categories', [
                    ...formValues.categories.complaint_categories,
                    item,
                  ])
                  setFieldErrors((prev) => ({
                    ...prev,
                    complaint_categories: undefined,
                  }))
                }}
                onRemove={(item) => {
                  updateSectionField(
                    'categories',
                    'complaint_categories',
                    formValues.categories.complaint_categories.filter(
                      (existing) => existing !== item
                    )
                  )
                }}
              />

              <CategoryListEditor
                title="Customer Categories"
                description="Used for grouping customer accounts by business vertical."
                placeholder="Add customer category..."
                items={formValues.categories.customer_categories}
                error={fieldErrors.customer_categories}
                onAdd={(item) => {
                  updateSectionField('categories', 'customer_categories', [
                    ...formValues.categories.customer_categories,
                    item,
                  ])
                  setFieldErrors((prev) => ({
                    ...prev,
                    customer_categories: undefined,
                  }))
                }}
                onRemove={(item) => {
                  updateSectionField(
                    'categories',
                    'customer_categories',
                    formValues.categories.customer_categories.filter(
                      (existing) => existing !== item
                    )
                  )
                }}
              />
            </div>
          </Card>
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-priority"
          hidden={activeTab !== 'priority'}
        >
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Priority Configuration</CardTitle>
                <CardDescription>
                  Define cumulative order value thresholds within the configured
                  lookback window for VIP and High priority customers.
                </CardDescription>
              </div>
            </CardHeader>

            <div className="grid gap-4 sm:grid-cols-3">
              <Input
                label="VIP Minimum Order Value"
                name="vip_min_order_value"
                type="number"
                min={1}
                step="1"
                hint="Default: 5,000 or more"
                value={formValues.priority_limits.vip_min_order_value}
                onChange={(event) => {
                  const val =
                    event.target.value === ''
                      ? 0
                      : Number.parseFloat(event.target.value)
                  updateSectionField(
                    'priority_limits',
                    'vip_min_order_value',
                    Number.isNaN(val) ? 0 : val
                  )
                  setFieldErrors((prev) => ({
                    ...prev,
                    vip_min_order_value: undefined,
                  }))
                }}
                error={fieldErrors.vip_min_order_value}
                required
              />

              <Input
                label="High Minimum Order Value"
                name="high_min_order_value"
                type="number"
                min={1}
                step="1"
                hint="Default: 1,000 or more"
                value={formValues.priority_limits.high_min_order_value}
                onChange={(event) => {
                  const val =
                    event.target.value === ''
                      ? 0
                      : Number.parseFloat(event.target.value)
                  updateSectionField(
                    'priority_limits',
                    'high_min_order_value',
                    Number.isNaN(val) ? 0 : val
                  )
                  setFieldErrors((prev) => ({
                    ...prev,
                    high_min_order_value: undefined,
                  }))
                }}
                error={fieldErrors.high_min_order_value}
                required
              />

              <Input
                label="Evaluation Window (Days)"
                name="lookback_days"
                type="number"
                min={1}
                max={3650}
                step="1"
                hint="Default: last 90 days"
                value={formValues.priority_limits.lookback_days}
                onChange={(event) => {
                  const val =
                    event.target.value === ''
                      ? 0
                      : Number.parseInt(event.target.value, 10)
                  updateSectionField(
                    'priority_limits',
                    'lookback_days',
                    Number.isNaN(val) ? 0 : val
                  )
                  setFieldErrors((prev) => ({
                    ...prev,
                    lookback_days: undefined,
                  }))
                }}
                error={fieldErrors.lookback_days}
                required
              />
            </div>
          </Card>
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-sla"
          hidden={activeTab !== 'sla'}
        >
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Complaint Service Times</CardTitle>
                <CardDescription>
                  Target first response and full resolution hours by complaint
                  urgency level.
                </CardDescription>
              </div>
            </CardHeader>

            {fieldErrors.sla_progression && (
              <ErrorMessage
                title="Invalid SLA Progression"
                message={fieldErrors.sla_progression}
                className="mb-4"
              />
            )}

            <div className="space-y-4">
              {[
                { key: 'high', label: 'High Urgency', hint: 'Default: 2h / 24h' },
                {
                  key: 'medium',
                  label: 'Medium Urgency',
                  hint: 'Default: 8h / 72h',
                },
                { key: 'low', label: 'Low Urgency', hint: 'Default: 24h / 168h' },
              ].map((row) => (
                <div
                  key={row.key}
                  className="grid gap-4 rounded-lg border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-3 sm:items-start"
                >
                  <div className="sm:pt-2">
                    <p className="text-sm font-semibold text-navy-900">
                      {row.label}
                    </p>
                    <p className="text-xs text-slate-500">{row.hint}</p>
                  </div>

                  <Input
                    label="First Response (Hours)"
                    name={`sla-${row.key}-first`}
                    type="number"
                    min={1}
                    max={720}
                    value={
                      formValues.complaint_service_times[row.key]
                        .first_response_hours
                    }
                    onChange={(event) => {
                      updateSlaField(
                        row.key,
                        'first_response_hours',
                        event.target.value
                      )
                      setFieldErrors((prev) => ({
                        ...prev,
                        [`sla_${row.key}_first`]: undefined,
                        sla_progression: undefined,
                      }))
                    }}
                    error={fieldErrors[`sla_${row.key}_first`]}
                    required
                  />

                  <Input
                    label="Resolution (Hours)"
                    name={`sla-${row.key}-resolution`}
                    type="number"
                    min={1}
                    max={2160}
                    value={
                      formValues.complaint_service_times[row.key]
                        .resolution_hours
                    }
                    onChange={(event) => {
                      updateSlaField(
                        row.key,
                        'resolution_hours',
                        event.target.value
                      )
                      setFieldErrors((prev) => ({
                        ...prev,
                        [`sla_${row.key}_resolution`]: undefined,
                        sla_progression: undefined,
                      }))
                    }}
                    error={fieldErrors[`sla_${row.key}_resolution`]}
                    required
                  />
                </div>
              ))}
            </div>
          </Card>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-3 rounded-xl border border-slate-200 bg-white px-5 py-4 shadow-xs">
          <Button
            type="button"
            variant="secondary"
            disabled={!isDirty || saving}
            onClick={() => setDiscardDialogOpen(true)}
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Discard Changes</span>
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={saving}
            disabled={!isDirty}
          >
            <Save className="h-4 w-4 text-orange-400" aria-hidden="true" />
            <span>{saving ? 'Saving...' : 'Save Changes'}</span>
          </Button>
        </div>
      </form>

      <ConfirmDialog
        isOpen={discardDialogOpen}
        onClose={() => setDiscardDialogOpen(false)}
        onConfirm={handleConfirmDiscard}
        variant="warning"
        title="Discard unsaved settings?"
        message="All unsubmitted edits across the settings tabs will be reverted to the last saved configuration."
        confirmLabel="Discard Changes"
      />
    </div>
  )
}
