import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cog,
  Mail,
  MapPin,
  Pencil,
  Phone,
  Plus,
  ShoppingBag,
  Sparkles,
  StickyNote,
  Trash2,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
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
  Modal,
  Select,
  StatusBadge,
} from '../components/ui'
import { useAuth } from '../hooks/useAuth'
import {
  confirmAiFollowUp,
  getCustomerAiSummary,
  rejectAiFollowUp,
  suggestNextFollowUp,
} from '../services/aiService'
import {
  createCustomerActivity,
  eraseCustomer,
  getCustomerProfile,
  listCustomerActivities,
  updateCustomerNote,
} from '../services/customerService'
import { extractApiError, formatDateTime } from '../utils/formatters'
import { ROLES } from '../utils/permissions'

const ACTIVITY_TYPE_OPTIONS = [
  { value: 'call', label: 'Call' },
  { value: 'email', label: 'Email' },
  { value: 'meeting', label: 'Meeting' },
  { value: 'note', label: 'Note' },
  { value: 'system', label: 'System' },
]

const ACTIVITY_FILTER_OPTIONS = [
  { value: 'all', label: 'All Types' },
  ...ACTIVITY_TYPE_OPTIONS,
]

const ACTIVITY_META = {
  call: { label: 'Call', icon: Phone, variant: 'active' },
  email: { label: 'Email', icon: Mail, variant: 'agent' },
  meeting: { label: 'Meeting', icon: Calendar, variant: 'manager' },
  note: { label: 'Note', icon: StickyNote, variant: 'admin' },
  system: { label: 'System', icon: Cog, variant: 'inactive' },
}

const TWENTY_FOUR_HOURS_MS = 24 * 60 * 60 * 1000
const ACTIVITIES_PAGE_SIZE = 10

function formatLabel(value) {
  if (!value) return '—'
  if (value === 'vip') return 'VIP'
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

function formatCurrency(value) {
  const num = Number(value ?? 0)
  if (Number.isNaN(num)) return '0.00'
  return new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num)
}

function canEditNote(activity, currentUserId) {
  if (!activity || !currentUserId) return false
  if (activity.type !== 'note') return false
  if (activity.user_id !== currentUserId) return false
  const createdMs = new Date(activity.created_at).getTime()
  if (Number.isNaN(createdMs)) return false
  return Date.now() - createdMs <= TWENTY_FOUR_HOURS_MS
}

export function CustomerProfilePage() {
  const { customerId } = useParams()
  const { user: currentUser } = useAuth()
  const canErase =
    currentUser?.role === ROLES.ADMIN || currentUser?.role === ROLES.MANAGER

  const [eraseOpen, setEraseOpen] = useState(false)
  const [erasing, setErasing] = useState(false)
  const [eraseError, setEraseError] = useState(null)

  const [aiSummary, setAiSummary] = useState(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState(null)

  const [fuSuggestion, setFuSuggestion] = useState(null)
  const [fuLoading, setFuLoading] = useState(false)
  const [fuType, setFuType] = useState('call')
  const [fuDueAt, setFuDueAt] = useState('')
  const [fuMessage, setFuMessage] = useState(null)
  const [fuConfirming, setFuConfirming] = useState(false)

  const handleSuggestFollowUp = async () => {
    if (!customerId) return
    setFuLoading(true)
    setFuMessage(null)
    try {
      const data = await suggestNextFollowUp(customerId)
      setFuSuggestion(data)
      setFuType(data.type)
      setFuDueAt(data.due_at ? data.due_at.slice(0, 16) : '')
    } catch (error) {
      setFuMessage({
        type: 'error',
        text: extractApiError(error, 'Unable to suggest next follow-up.'),
      })
    } finally {
      setFuLoading(false)
    }
  }

  const handleConfirmAiFollowUp = async () => {
    if (!fuSuggestion) return
    setFuConfirming(true)
    setFuMessage(null)
    try {
      await confirmAiFollowUp(fuSuggestion.action_id, {
        type: fuType,
        due_at: fuDueAt ? new Date(fuDueAt).toISOString() : undefined,
      })
      setFuSuggestion(null)
      setFuMessage({
        type: 'success',
        text: 'Follow-up confirmed and scheduled.',
      })
      await reloadProfile()
    } catch (error) {
      setFuMessage({
        type: 'error',
        text: extractApiError(error, 'Failed to confirm follow-up.'),
      })
    } finally {
      setFuConfirming(false)
    }
  }

  const handleRejectAiFollowUp = async () => {
    if (!fuSuggestion) return
    setFuConfirming(true)
    try {
      await rejectAiFollowUp(fuSuggestion.action_id)
      setFuSuggestion(null)
      setFuMessage({ type: 'success', text: 'Suggestion rejected.' })
    } catch (error) {
      setFuMessage({
        type: 'error',
        text: extractApiError(error, 'Failed to reject suggestion.'),
      })
    } finally {
      setFuConfirming(false)
    }
  }

  const handleGenerateAiSummary = async () => {
    if (!customerId) return
    setAiLoading(true)
    setAiError(null)
    try {
      const data = await getCustomerAiSummary(customerId)
      setAiSummary(data)
    } catch (error) {
      setAiError(
        extractApiError(error, 'Unable to generate AI customer summary.')
      )
    } finally {
      setAiLoading(false)
    }
  }

  const handleConfirmErase = async () => {
    if (!profile?.customer) return
    setErasing(true)
    setEraseError(null)
    try {
      await eraseCustomer(profile.customer.id, {
        version: profile.customer.version,
      })
      setEraseOpen(false)
      await reloadProfile()
    } catch (error) {
      setEraseError(
        extractApiError(error, 'Failed to erase customer personal data.')
      )
      setEraseOpen(false)
    } finally {
      setErasing(false)
    }
  }

  const [profile, setProfile] = useState(null)
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)

  const [activitiesData, setActivitiesData] = useState({
    items: [],
    total: 0,
    page: 1,
    pages: 1,
  })
  const [activityFilter, setActivityFilter] = useState('all')
  const [activityPage, setActivityPage] = useState(1)
  const [activitiesLoading, setActivitiesLoading] = useState(false)
  const [activityError, setActivityError] = useState(null)

  const [newType, setNewType] = useState('call')
  const [newTitle, setNewTitle] = useState('')
  const [newDetails, setNewDetails] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState(null)

  const [editingNote, setEditingNote] = useState(null)
  const [editTitle, setEditTitle] = useState('')
  const [editDetails, setEditDetails] = useState('')
  const [savingNote, setSavingNote] = useState(false)
  const [editError, setEditError] = useState(null)

  const reloadProfile = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await getCustomerProfile(customerId)
      setProfile(data)
      if (data.activities) {
        setActivitiesData(data.activities)
      }
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load customer profile.'))
    } finally {
      setLoading(false)
    }
  }, [customerId])

  useEffect(() => {
    const controller = new AbortController()

    getCustomerProfile(customerId, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setProfile(data)
          if (data.activities) {
            setActivitiesData(data.activities)
          }
          setErrorMessage(null)
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setErrorMessage(
            extractApiError(error, 'Failed to load customer profile.')
          )
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [customerId])

  const fetchActivities = useCallback(
    async (nextPage, nextFilter) => {
      setActivitiesLoading(true)
      setActivityError(null)
      try {
        const data = await listCustomerActivities(customerId, {
          type: nextFilter,
          page: nextPage,
          pageSize: ACTIVITIES_PAGE_SIZE,
        })
        setActivitiesData(data)
      } catch (error) {
        setActivityError(extractApiError(error, 'Failed to load activities.'))
      } finally {
        setActivitiesLoading(false)
      }
    },
    [customerId]
  )

  const handleCreateActivity = async (event) => {
    event.preventDefault()
    setCreateError(null)

    const trimmedTitle = newTitle.trim()
    if (trimmedTitle.length < 2) {
      setCreateError('Activity title must be at least 2 characters.')
      return
    }

    setCreating(true)
    try {
      await createCustomerActivity(customerId, {
        type: newType,
        title: trimmedTitle,
        details: newDetails.trim() || null,
      })
      setNewTitle('')
      setNewDetails('')
      setActivityPage(1)
      await reloadProfile()
    } catch (error) {
      setCreateError(extractApiError(error, 'Failed to add activity.'))
    } finally {
      setCreating(false)
    }
  }

  const openEditModal = (activity) => {
    setEditingNote(activity)
    setEditTitle(activity.title)
    setEditDetails(activity.details || '')
    setEditError(null)
  }

  const handleSaveNote = async (event) => {
    event.preventDefault()
    if (!editingNote) return
    setEditError(null)

    const trimmedTitle = editTitle.trim()
    if (trimmedTitle.length < 2) {
      setEditError('Title must be at least 2 characters.')
      return
    }

    setSavingNote(true)
    try {
      await updateCustomerNote(customerId, editingNote.id, {
        title: trimmedTitle,
        details: editDetails.trim() || null,
      })
      setEditingNote(null)
      await fetchActivities(activityPage, activityFilter)
    } catch (error) {
      setEditError(extractApiError(error, 'Unable to update note.'))
    } finally {
      setSavingNote(false)
    }
  }

  if (loading) {
    return (
      <div className="py-12">
        <LoadingIndicator fullPage label="Loading customer profile..." />
      </div>
    )
  }

  if (errorMessage && !profile) {
    return (
      <div className="space-y-4">
        <Link
          to="/customers"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-navy-900 hover:text-orange-600"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Customers
        </Link>
        <ErrorMessage
          title="Unable to Load Customer"
          message={errorMessage}
          onRetry={reloadProfile}
        />
      </div>
    )
  }

  const customer = profile.customer

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <Link
            to="/customers"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-orange-600"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Customers
          </Link>

          <div>
            <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
              {customer.name}
            </h2>
            <p className="mt-0.5 text-sm text-slate-600">
              {customer.company || 'Individual Customer'}
            </p>
          </div>
          {canErase && customer.phone !== 'erased' && (
            <div className="pt-2">
              <Button
                type="button"
                variant="danger"
                onClick={() => {
                  setEraseError(null)
                  setEraseOpen(true)
                }}
              >
                <Trash2 className="h-4 w-4" aria-hidden="true" />
                <span>Erase Personal Data</span>
              </Button>
            </div>
          )}
          {eraseError && (
            <ErrorMessage title="Erase Failed" message={eraseError} />
          )}

          {/* AI-1 Customer Summary Card */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-orange-600" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-navy-900">
                  AI Customer Summary
                </h3>
                {aiSummary?.is_mock && (
                  <span className="rounded-full border border-orange-200 bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-700">
                    Mock Preview
                  </span>
                )}
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={aiLoading}
                onClick={handleGenerateAiSummary}
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{aiSummary ? 'Refresh Summary' : 'Generate Summary'}</span>
              </Button>
            </div>

            {aiError && (
              <div className="mt-3">
                <ErrorMessage title="Summary Unavailable" message={aiError} />
              </div>
            )}

            {!aiSummary && !aiLoading && !aiError && (
              <p className="mt-2 text-xs text-slate-500">
                Generate a concise, evidence-based summary of recent contact, open
                complaints, overdue follow-ups, and risk level.
              </p>
            )}

            {aiSummary && (
              <div className="mt-3 space-y-2.5 text-xs text-slate-700">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <p className="font-semibold text-navy-900">Overview</p>
                    <p className="mt-0.5">{aiSummary.overview}</p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <p className="font-semibold text-navy-900">Recent Contact</p>
                    <p className="mt-0.5">{aiSummary.recent_contact}</p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <p className="font-semibold text-navy-900">Open Issues</p>
                    <p className="mt-0.5">{aiSummary.open_issues}</p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <p className="font-semibold text-navy-900">
                      Pending / Overdue Follow-ups
                    </p>
                    <p className="mt-0.5">{aiSummary.pending_follow_ups}</p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2">
                  <div>
                    <span className="font-semibold text-navy-900">Risk: </span>
                    <span
                      className={`font-semibold uppercase ${
                        aiSummary.risk?.level === 'high'
                          ? 'text-rose-600'
                          : aiSummary.risk?.level === 'medium'
                            ? 'text-amber-600'
                            : 'text-emerald-700'
                      }`}
                    >
                      {aiSummary.risk?.level}
                    </span>
                    <span className="ml-1.5 text-slate-600">
                      — {aiSummary.risk?.reason}
                    </span>
                  </div>
                </div>

                {aiSummary.sources?.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    <span className="font-semibold text-slate-500">Sources:</span>
                    {aiSummary.sources.map((src) => (
                      <Link
                        key={`${src.type}-${src.id}`}
                        to={src.path}
                        className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-medium text-navy-900 hover:border-orange-400 hover:text-orange-700"
                      >
                        {src.label}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            )}
          </Card>

          {/* AI-2 Suggested Next Follow-up Card */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Calendar className="h-4 w-4 text-orange-600" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-navy-900">
                  AI Suggested Next Follow-up
                </h3>
                {fuSuggestion?.is_mock && (
                  <span className="rounded-full border border-orange-200 bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-700">
                    Mock Preview
                  </span>
                )}
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={fuLoading}
                onClick={handleSuggestFollowUp}
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Suggest Next Follow-up</span>
              </Button>
            </div>

            {fuMessage && (
              <div
                className={`mt-2.5 rounded-lg border px-3 py-2 text-xs font-medium ${
                  fuMessage.type === 'success'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-rose-200 bg-rose-50 text-rose-700'
                }`}
              >
                {fuMessage.text}
              </div>
            )}

            {fuSuggestion && (
              <div className="mt-3 space-y-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs">
                <p className="text-slate-700">
                  <strong className="text-navy-900">Reason:</strong>{' '}
                  {fuSuggestion.reason}
                </p>
                <p className="rounded border border-slate-200 bg-white p-2 text-slate-700">
                  <strong className="text-navy-900">Draft message:</strong>{' '}
                  {fuSuggestion.draft_message}
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Select
                    label="Type"
                    name="ai-fu-type"
                    value={fuType}
                    options={[
                      { value: 'call', label: 'Call' },
                      { value: 'email', label: 'Email' },
                      { value: 'meeting', label: 'Meeting' },
                    ]}
                    onChange={(e) => setFuType(e.target.value)}
                  />
                  <Input
                    label="Recommended Date & Time"
                    name="ai-fu-due"
                    type="datetime-local"
                    value={fuDueAt}
                    onChange={(e) => setFuDueAt(e.target.value)}
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={fuConfirming}
                    onClick={handleRejectAiFollowUp}
                  >
                    Reject
                  </Button>
                  <Button
                    type="button"
                    variant="accent"
                    size="sm"
                    loading={fuConfirming}
                    onClick={handleConfirmAiFollowUp}
                  >
                    Confirm &amp; Schedule
                  </Button>
                </div>
              </div>
            )}
          </Card>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            variant={
              customer.status === 'active'
                ? 'active'
                : customer.status === 'blocked'
                  ? 'locked'
                  : 'inactive'
            }
            label={formatLabel(customer.status)}
          />
          <StatusBadge
            variant={
              customer.priority === 'vip'
                ? 'admin'
                : customer.priority === 'high'
                  ? 'manager'
                  : customer.priority === 'normal'
                    ? 'agent'
                    : 'inactive'
            }
            label={formatLabel(customer.priority)}
          />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div>
              <CardTitle>Customer Details</CardTitle>
              <CardDescription>
                Primary contact and ownership metadata.
              </CardDescription>
            </div>
          </CardHeader>

          <dl className="grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Phone
              </dt>
              <dd className="mt-1 font-mono text-xs text-navy-900">
                {customer.phone}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Email
              </dt>
              <dd className="mt-1 text-slate-700 break-all">
                {customer.email || '—'}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Source
              </dt>
              <dd className="mt-1 text-slate-700">
                {formatLabel(customer.source)}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Assigned Owner
              </dt>
              <dd className="mt-1 text-slate-700 break-all">
                {customer.owner_email || 'Unassigned'}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Last Contacted
              </dt>
              <dd className="mt-1 text-slate-700">
                {formatDateTime(customer.last_contact_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Tags
              </dt>
              <dd className="mt-1">
                {customer.tags?.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {customer.tags.map((tagName) => (
                      <span
                        key={tagName}
                        className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                      >
                        {tagName}
                      </span>
                    ))}
                  </div>
                ) : (
                  <span className="text-xs text-slate-400">No tags</span>
                )}
              </dd>
            </div>
          </dl>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 text-orange-600" aria-hidden="true" />
              <CardTitle>Addresses</CardTitle>
            </div>
          </CardHeader>

          {profile.addresses.length === 0 ? (
            <p className="text-xs text-slate-500">No addresses recorded.</p>
          ) : (
            <ul className="space-y-3 text-xs text-slate-700">
              {profile.addresses.map((addr) => (
                <li
                  key={addr.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3"
                >
                  {addr.is_primary && (
                    <span className="mb-1 inline-block rounded bg-orange-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-orange-700">
                      Primary
                    </span>
                  )}
                  <p className="font-medium text-navy-900">
                    {addr.address_line_1}
                  </p>
                  {addr.address_line_2 && <p>{addr.address_line_2}</p>}
                  <p className="text-slate-500">
                    {[addr.city, addr.state, addr.postal_code]
                      .filter(Boolean)
                      .join(', ')}
                  </p>
                  <p className="text-slate-500">{addr.country}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-7">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Add Activity</CardTitle>
                <CardDescription>
                  Calls, emails, and meetings update the customer&apos;s last
                  contact date automatically.
                </CardDescription>
              </div>
            </CardHeader>

            {createError && (
              <ErrorMessage
                title="Unable to Add Activity"
                message={createError}
                onDismiss={() => setCreateError(null)}
                className="mb-4"
              />
            )}

            <form onSubmit={handleCreateActivity} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-3">
                <Select
                  label="Type"
                  name="activity-type"
                  value={newType}
                  options={ACTIVITY_TYPE_OPTIONS}
                  onChange={(event) => setNewType(event.target.value)}
                />
                <div className="sm:col-span-2">
                  <Input
                    label="Title"
                    name="activity-title"
                    placeholder="e.g. Follow-up call about delivery quote"
                    value={newTitle}
                    onChange={(event) => setNewTitle(event.target.value)}
                    required
                  />
                </div>
              </div>

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="activity-details"
                  className="text-sm font-medium text-slate-800"
                >
                  Details
                </label>
                <textarea
                  id="activity-details"
                  rows={3}
                  value={newDetails}
                  onChange={(event) => setNewDetails(event.target.value)}
                  placeholder="Optional notes or call summary..."
                  className="crm-input w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400"
                />
              </div>

              <div className="flex justify-end">
                <Button type="submit" variant="accent" loading={creating}>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>{creating ? 'Saving...' : 'Log Activity'}</span>
                </Button>
              </div>
            </form>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Activity Timeline</CardTitle>
                <CardDescription>
                  Newest interactions and events ({activitiesData.total} total).
                </CardDescription>
              </div>
              <div className="w-36">
                <Select
                  aria-label="Filter activities by type"
                  name="activity-filter-type"
                  value={activityFilter}
                  options={ACTIVITY_FILTER_OPTIONS}
                  onChange={(event) => {
                    const nextFilter = event.target.value
                    setActivityFilter(nextFilter)
                    setActivityPage(1)
                    fetchActivities(1, nextFilter)
                  }}
                />
              </div>
            </CardHeader>

            {activityError && (
              <ErrorMessage
                title="Activity Error"
                message={activityError}
                onRetry={() => fetchActivities(activityPage, activityFilter)}
                className="mb-4"
              />
            )}

            {activitiesLoading ? (
              <div className="py-8 flex justify-center">
                <LoadingIndicator label="Loading activities..." />
              </div>
            ) : activitiesData.items.length === 0 ? (
              <p className="py-6 text-center text-sm text-slate-500">
                No activities recorded for this customer yet.
              </p>
            ) : (
              <ul className="space-y-3">
                {activitiesData.items.map((item) => {
                  const meta = ACTIVITY_META[item.type] || ACTIVITY_META.note
                  const Icon = meta.icon
                  const editable = canEditNote(item, currentUser?.id)

                  return (
                    <li
                      key={item.id}
                      className="rounded-lg border border-slate-200 bg-white p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex items-start gap-3">
                          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-navy-900/5 text-navy-900">
                            <Icon className="h-4 w-4" aria-hidden="true" />
                          </div>
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <p className="text-sm font-semibold text-navy-900">
                                {item.title}
                              </p>
                              <StatusBadge
                                variant={meta.variant}
                                label={meta.label}
                              />
                            </div>
                            <p className="mt-0.5 text-xs text-slate-500">
                              {item.user_email || 'System'} •{' '}
                              {formatDateTime(item.happened_at)}
                            </p>
                          </div>
                        </div>

                        {editable && (
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            onClick={() => openEditModal(item)}
                          >
                            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Edit</span>
                          </Button>
                        )}
                      </div>

                      {item.details && (
                        <p className="mt-2.5 whitespace-pre-wrap text-sm text-slate-700 pl-11">
                          {item.details}
                        </p>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}

            {activitiesData.pages > 1 && (
              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs">
                <span className="text-slate-500">
                  Page {activitiesData.page} of {activitiesData.pages}
                </span>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={activityPage <= 1 || activitiesLoading}
                    onClick={() => {
                      const prev = Math.max(1, activityPage - 1)
                      setActivityPage(prev)
                      fetchActivities(prev, activityFilter)
                    }}
                  >
                    <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    Prev
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={
                      activityPage >= activitiesData.pages || activitiesLoading
                    }
                    onClick={() => {
                      const next = Math.min(
                        activitiesData.pages,
                        activityPage + 1
                      )
                      setActivityPage(next)
                      fetchActivities(next, activityFilter)
                    }}
                  >
                    Next
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                </div>
              </div>
            )}
          </Card>

          {/* AI-2 Suggested Next Follow-up Card */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Calendar className="h-4 w-4 text-orange-600" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-navy-900">
                  AI Suggested Next Follow-up
                </h3>
                {fuSuggestion?.is_mock && (
                  <span className="rounded-full border border-orange-200 bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-700">
                    Mock Preview
                  </span>
                )}
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={fuLoading}
                onClick={handleSuggestFollowUp}
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Suggest Next Follow-up</span>
              </Button>
            </div>

            {fuMessage && (
              <div
                className={`mt-2.5 rounded-lg border px-3 py-2 text-xs font-medium ${
                  fuMessage.type === 'success'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-rose-200 bg-rose-50 text-rose-700'
                }`}
              >
                {fuMessage.text}
              </div>
            )}

            {fuSuggestion && (
              <div className="mt-3 space-y-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs">
                <p className="text-slate-700">
                  <strong className="text-navy-900">Reason:</strong>{' '}
                  {fuSuggestion.reason}
                </p>
                <p className="rounded border border-slate-200 bg-white p-2 text-slate-700">
                  <strong className="text-navy-900">Draft message:</strong>{' '}
                  {fuSuggestion.draft_message}
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Select
                    label="Type"
                    name="ai-fu-type"
                    value={fuType}
                    options={[
                      { value: 'call', label: 'Call' },
                      { value: 'email', label: 'Email' },
                      { value: 'meeting', label: 'Meeting' },
                    ]}
                    onChange={(e) => setFuType(e.target.value)}
                  />
                  <Input
                    label="Recommended Date & Time"
                    name="ai-fu-due"
                    type="datetime-local"
                    value={fuDueAt}
                    onChange={(e) => setFuDueAt(e.target.value)}
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={fuConfirming}
                    onClick={handleRejectAiFollowUp}
                  >
                    Reject
                  </Button>
                  <Button
                    type="button"
                    variant="accent"
                    size="sm"
                    loading={fuConfirming}
                    onClick={handleConfirmAiFollowUp}
                  >
                    Confirm &amp; Schedule
                  </Button>
                </div>
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-6 lg:col-span-5">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <ShoppingBag
                  className="h-4 w-4 text-orange-600"
                  aria-hidden="true"
                />
                <CardTitle>Sample Orders</CardTitle>
              </div>
              <div className="text-right">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Total Value (Excl. Cancelled)
                </p>
                <p className="text-lg font-semibold text-navy-900">
                  {formatCurrency(profile.total_sample_order_value)}
                </p>
              </div>
            </CardHeader>

            {profile.sample_orders.length === 0 ? (
              <p className="text-xs text-slate-500">
                No sample orders matched this customer&apos;s phone number.
              </p>
            ) : (
              <ul className="space-y-2.5 text-sm">
                {profile.sample_orders.map((order) => {
                  const isCancelled =
                    (order.status || '').toLowerCase() === 'cancelled' ||
                    (order.status || '').toLowerCase() === 'canceled'
                  return (
                    <li
                      key={order.id}
                      className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5"
                    >
                      <div>
                        <p className="font-mono text-xs font-semibold text-navy-900">
                          {order.number}
                        </p>
                        <p className="text-[11px] text-slate-500">
                          {order.date}
                        </p>
                      </div>
                      <div className="text-right">
                        <p
                          className={`text-xs font-semibold ${
                            isCancelled
                              ? 'text-slate-400 line-through'
                              : 'text-navy-900'
                          }`}
                        >
                          {formatCurrency(order.amount)}
                        </p>
                        <StatusBadge
                          variant={isCancelled ? 'locked' : 'active'}
                          label={formatLabel(order.status)}
                          className="mt-0.5"
                        />
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Clock className="h-4 w-4 text-orange-600" aria-hidden="true" />
                <CardTitle>Follow-Ups</CardTitle>
              </div>
            </CardHeader>

            {profile.follow_ups.length === 0 ? (
              <p className="text-xs text-slate-500">No follow-ups scheduled.</p>
            ) : (
              <ul className="space-y-2.5 text-xs">
                {profile.follow_ups.map((fu) => (
                  <li
                    key={fu.id}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-navy-900">
                        {formatLabel(fu.type)}
                      </span>
                      <StatusBadge
                        variant={fu.done_at ? 'active' : 'manager'}
                        label={fu.done_at ? 'Completed' : 'Pending'}
                      />
                    </div>
                    <p className="mt-1 text-slate-600">
                      Due: {formatDateTime(fu.due_at)}
                    </p>
                    {fu.owner_email && (
                      <p className="text-slate-500">Owner: {fu.owner_email}</p>
                    )}
                    {fu.outcome && (
                      <p className="mt-1 text-slate-700">{fu.outcome}</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <AlertTriangle
                  className="h-4 w-4 text-orange-600"
                  aria-hidden="true"
                />
                <CardTitle>Complaints</CardTitle>
              </div>
            </CardHeader>

            {profile.complaints.length === 0 ? (
              <p className="text-xs text-slate-500">No complaints recorded.</p>
            ) : (
              <ul className="space-y-2.5 text-xs">
                {profile.complaints.map((comp) => (
                  <li
                    key={comp.id}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-navy-900">
                        {comp.number}
                      </span>
                      <StatusBadge
                        variant={comp.breached ? 'locked' : 'manager'}
                        label={formatLabel(comp.status)}
                      />
                    </div>
                    <p className="mt-1 font-medium text-slate-800">
                      {comp.category} • {formatLabel(comp.urgency)} urgency
                    </p>
                    <p className="mt-0.5 text-slate-600">{comp.description}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <Modal
        isOpen={Boolean(editingNote)}
        onClose={() => setEditingNote(null)}
        title="Edit Note"
        description="Notes can only be edited by their author within 24 hours of creation."
        size="md"
      >
        <form onSubmit={handleSaveNote} className="space-y-4">
          {editError && (
            <ErrorMessage
              title="Unable to Save Note"
              message={editError}
              onDismiss={() => setEditError(null)}
            />
          )}

          <Input
            label="Title"
            name="edit-note-title"
            value={editTitle}
            onChange={(event) => setEditTitle(event.target.value)}
            required
          />

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="edit-note-details"
              className="text-sm font-medium text-slate-800"
            >
              Details
            </label>
            <textarea
              id="edit-note-details"
              rows={4}
              value={editDetails}
              onChange={(event) => setEditDetails(event.target.value)}
              className="crm-input w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900"
            />
          </div>

          <div className="flex justify-end gap-2.5 border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setEditingNote(null)}
              disabled={savingNote}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={savingNote}>
              Save Note
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        isOpen={eraseOpen}
        onClose={() => setEraseOpen(false)}
        onConfirm={handleConfirmErase}
        title="Erase Personal Data"
        message="This will replace the customer's personal fields (name, phone, email, company, addresses, linked leads, and message recipients) with 'erased' and set the customer status to inactive. Business totals and history will be preserved. This action cannot be undone."
        confirmLabel="Erase Personal Data"
        confirmVariant="danger"
        loading={erasing}
      />
    </div>
  )
}
