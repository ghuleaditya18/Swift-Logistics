import { CalendarClock, CheckCircle2, Plus, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Button,
  ErrorMessage,
  Input,
  LoadingIndicator,
  Modal,
  Select,
  StatusBadge,
  Table,
} from '../components/ui'
import { useAuth } from '../hooks/useAuth'
import { listCustomers } from '../services/customerService'
import {
  completeFollowUp,
  createFollowUp,
  listFollowUps,
  updateFollowUp,
} from '../services/followUpService'
import { listLeads } from '../services/leadService'
import { extractApiError, formatDateTime } from '../utils/formatters'

const VIEW_TABS = [
  { key: 'overdue', label: 'Overdue' },
  { key: 'today', label: 'Today' },
  { key: 'upcoming', label: 'Upcoming' },
  { key: 'completed', label: 'Completed' },
  { key: 'all', label: 'All' },
]

const TYPE_OPTIONS = [
  { value: 'call', label: 'Call' },
  { value: 'email', label: 'Email' },
  { value: 'meeting', label: 'Meeting' },
]

const TARGET_TYPE_OPTIONS = [
  { value: 'lead', label: 'Lead' },
  { value: 'customer', label: 'Customer' },
]

function formatLabel(value) {
  if (!value) return '—'
  return value.charAt(0).toUpperCase() + value.slice(1)
}

function getStatusInfo(followUp) {
  if (followUp.done_at) {
    return { variant: 'active', label: 'Completed' }
  }
  const now = new Date()
  const todayStart = new Date(
    Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())
  )
  const due = new Date(followUp.due_at)
  if (due < todayStart) {
    return { variant: 'locked', label: 'Overdue' }
  }
  return { variant: 'manager', label: 'Pending' }
}

function toDatetimeLocalValue(isoString) {
  if (!isoString) return ''
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate()
  )}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function FollowUpsPage() {
  const { user: currentUser } = useAuth()

  const [view, setView] = useState('today')
  const [followUps, setFollowUps] = useState([])
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)
  const notificationTimerRef = useRef(null)

  useEffect(() => {
    if (notificationTimerRef.current) {
      clearTimeout(notificationTimerRef.current)
      notificationTimerRef.current = null
    }
    if (!errorMessage && !successMessage) return undefined

    notificationTimerRef.current = setTimeout(() => {
      setErrorMessage(null)
      setSuccessMessage(null)
      notificationTimerRef.current = null
    }, 5000)

    return () => {
      if (notificationTimerRef.current) {
        clearTimeout(notificationTimerRef.current)
        notificationTimerRef.current = null
      }
    }
  }, [errorMessage, successMessage])

  // Targets for New Follow-up modal
  const [leadOptions, setLeadOptions] = useState([])
  const [customerOptions, setCustomerOptions] = useState([])

  // New Follow-up modal
  const [createOpen, setCreateOpen] = useState(false)
  const [targetType, setTargetType] = useState('lead')
  const [targetId, setTargetId] = useState('')
  const [fuType, setFuType] = useState('call')
  const [dueAt, setDueAt] = useState('')
  const [ownerId, setOwnerId] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState(null)

  // Complete modal
  const [completingItem, setCompletingItem] = useState(null)
  const [completeOutcome, setCompleteOutcome] = useState('')
  const [completing, setCompleting] = useState(false)

  // Reschedule modal
  const [rescheduleItem, setRescheduleItem] = useState(null)
  const [rescheduleDueAt, setRescheduleDueAt] = useState('')
  const [rescheduleType, setRescheduleType] = useState('call')
  const [rescheduling, setRescheduling] = useState(false)

  const reloadFollowUps = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listFollowUps({ view, page: 1, pageSize: 100 })
      setFollowUps(data.items || [])
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load follow-ups.'))
    } finally {
      setLoading(false)
    }
  }, [view])

  useEffect(() => {
    let active = true
    const controller = new AbortController()

    listFollowUps({ view, page: 1, pageSize: 100 }, { signal: controller.signal })
      .then((data) => {
        if (!active) return
        setFollowUps(data.items || [])
        setErrorMessage(null)
        setLoading(false)
      })
      .catch((error) => {
        if (!active || error?.name === 'CanceledError') return
        setErrorMessage(extractApiError(error, 'Failed to load follow-ups.'))
        setLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [view])

  const openCreateModal = async () => {
    setCreateError(null)
    setTargetType('lead')
    setTargetId('')
    setFuType('call')
    setDueAt('')
    setOwnerId(currentUser?.id || '')
    setCreateOpen(true)

    try {
      const [leadsData, customersData] = await Promise.all([
        listLeads({ page: 1, pageSize: 100 }),
        listCustomers({ page: 1, pageSize: 100 }),
      ])
      setLeadOptions(
        (leadsData.items || []).map((l) => ({
          value: l.id,
          label: `${l.name} (${l.phone})`,
        }))
      )
      setCustomerOptions(
        (customersData.items || []).map((c) => ({
          value: c.id,
          label: `${c.name} (${c.phone})`,
        }))
      )
    } catch {
      // Keep modal open even if dropdown pre-load fails
    }
  }

  const handleCreate = async (event) => {
    event.preventDefault()
    if (!targetId || !dueAt) {
      setCreateError('Please select a target and due date/time.')
      return
    }
    setCreating(true)
    setCreateError(null)
    try {
      await createFollowUp({
        lead_id: targetType === 'lead' ? targetId : undefined,
        customer_id: targetType === 'customer' ? targetId : undefined,
        owner_id: ownerId || undefined,
        type: fuType,
        due_at: new Date(dueAt).toISOString(),
      })
      setCreateOpen(false)
      setSuccessMessage('Follow-up scheduled successfully.')
      await reloadFollowUps()
    } catch (error) {
      setCreateError(extractApiError(error, 'Failed to create follow-up.'))
    } finally {
      setCreating(false)
    }
  }

  const handleComplete = async (event) => {
    event.preventDefault()
    if (!completingItem) return
    setCompleting(true)
    setErrorMessage(null)
    try {
      await completeFollowUp(completingItem.id, {
        outcome: completeOutcome.trim() || undefined,
      })
      setCompletingItem(null)
      setCompleteOutcome('')
      setSuccessMessage('Follow-up marked as completed.')
      await reloadFollowUps()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to complete follow-up.'))
    } finally {
      setCompleting(false)
    }
  }

  const handleReschedule = async (event) => {
    event.preventDefault()
    if (!rescheduleItem || !rescheduleDueAt) return
    setRescheduling(true)
    setErrorMessage(null)
    try {
      await updateFollowUp(rescheduleItem.id, {
        type: rescheduleType,
        due_at: new Date(rescheduleDueAt).toISOString(),
      })
      setRescheduleItem(null)
      setSuccessMessage('Follow-up rescheduled successfully.')
      await reloadFollowUps()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to reschedule follow-up.'))
    } finally {
      setRescheduling(false)
    }
  }

  const columns = [
    {
      key: 'type',
      header: 'Type',
      render: (item) => (
        <span className="font-medium text-navy-900">
          {formatLabel(item.type)}
        </span>
      ),
    },
    {
      key: 'target',
      header: 'Target',
      render: (item) => (
        <div>
          <p className="text-sm font-medium text-slate-900">
            {item.target_name || '—'}
          </p>
          <p className="text-xs text-slate-500">
            {item.lead_id ? 'Lead' : 'Customer'}
          </p>
        </div>
      ),
    },
    {
      key: 'due_at',
      header: 'Due Date',
      render: (item) => (
        <span className="text-sm text-slate-700">
          {formatDateTime(item.due_at)}
        </span>
      ),
    },
    {
      key: 'owner',
      header: 'Owner',
      render: (item) => (
        <span className="text-sm text-slate-600">
          {item.owner_email || '—'}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (item) => {
        const info = getStatusInfo(item)
        return <StatusBadge variant={info.variant} label={info.label} />
      },
    },
    {
      key: 'actions',
      header: 'Actions',
      render: (item) =>
        item.done_at ? (
          <span className="text-xs text-slate-500">
            {item.outcome || 'Done'}
          </span>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setRescheduleItem(item)
                setRescheduleType(item.type)
                setRescheduleDueAt(toDatetimeLocalValue(item.due_at))
              }}
            >
              <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Reschedule</span>
            </Button>
            <Button
              type="button"
              variant="primary"
              onClick={() => {
                setCompletingItem(item)
                setCompleteOutcome('')
              }}
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Complete</span>
            </Button>
          </div>
        ),
    },
  ]

  const currentTargetOptions =
    targetType === 'lead' ? leadOptions : customerOptions

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Follow-ups
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">
            Manage overdue, today&apos;s, upcoming, and completed follow-ups.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={reloadFollowUps}
            disabled={loading}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Button type="button" variant="accent" onClick={openCreateModal}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>New Follow-up</span>
          </Button>
        </div>
      </div>

      {/* View Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2">
        {VIEW_TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => setView(tab.key)}
            className={`rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
              view === tab.key
                ? 'bg-navy-900 text-white'
                : 'text-slate-600 hover:bg-slate-100 hover:text-navy-900'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {errorMessage && (
        <ErrorMessage title="Error" message={errorMessage} />
      )}
      {successMessage && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {successMessage}
        </div>
      )}

      {loading ? (
        <LoadingIndicator label="Loading follow-ups..." />
      ) : (
        <Table
          columns={columns}
          data={followUps}
          keyExtractor={(item) => item.id}
          emptyTitle="No follow-ups in this view"
          emptyDescription="Schedule a new follow-up or switch to another view."
        />
      )}

      {/* New Follow-up Modal */}
      <Modal
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Follow-up"
        size="md"
      >
        <form onSubmit={handleCreate} className="space-y-4">
          {createError && (
            <ErrorMessage title="Unable to Schedule" message={createError} />
          )}
          <Select
            label="Target Type"
            name="fu-target-type"
            value={targetType}
            options={TARGET_TYPE_OPTIONS}
            onChange={(event) => {
              setTargetType(event.target.value)
              setTargetId('')
            }}
          />
          <Select
            label={targetType === 'lead' ? 'Lead' : 'Customer'}
            name="fu-target-id"
            value={targetId}
            options={[
              {
                value: '',
                label: `Select a ${targetType}...`,
              },
              ...currentTargetOptions,
            ]}
            onChange={(event) => setTargetId(event.target.value)}
          />
          <Select
            label="Follow-up Type"
            name="fu-type"
            value={fuType}
            options={TYPE_OPTIONS}
            onChange={(event) => setFuType(event.target.value)}
          />
          <Input
            label="Due Date & Time"
            name="fu-due-at"
            type="datetime-local"
            required
            value={dueAt}
            onChange={(event) => setDueAt(event.target.value)}
          />
          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setCreateOpen(false)}
              disabled={creating}
            >
              Cancel
            </Button>
            <Button type="submit" variant="accent" loading={creating}>
              Schedule Follow-up
            </Button>
          </div>
        </form>
      </Modal>

      {/* Complete Modal */}
      <Modal
        isOpen={Boolean(completingItem)}
        onClose={() => setCompletingItem(null)}
        title="Complete Follow-up"
        size="sm"
      >
        <form onSubmit={handleComplete} className="space-y-4">
          <Input
            label="Outcome (optional)"
            name="fu-outcome"
            placeholder="e.g., Customer confirmed order"
            value={completeOutcome}
            onChange={(event) => setCompleteOutcome(event.target.value)}
          />
          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setCompletingItem(null)}
              disabled={completing}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={completing}>
              Mark Complete
            </Button>
          </div>
        </form>
      </Modal>

      {/* Reschedule Modal */}
      <Modal
        isOpen={Boolean(rescheduleItem)}
        onClose={() => setRescheduleItem(null)}
        title="Reschedule Follow-up"
        size="sm"
      >
        <form onSubmit={handleReschedule} className="space-y-4">
          <Select
            label="Follow-up Type"
            name="fu-reschedule-type"
            value={rescheduleType}
            options={TYPE_OPTIONS}
            onChange={(event) => setRescheduleType(event.target.value)}
          />
          <Input
            label="New Due Date & Time"
            name="fu-reschedule-due"
            type="datetime-local"
            required
            value={rescheduleDueAt}
            onChange={(event) => setRescheduleDueAt(event.target.value)}
          />
          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setRescheduleItem(null)}
              disabled={rescheduling}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={rescheduling}>
              Save Schedule
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
