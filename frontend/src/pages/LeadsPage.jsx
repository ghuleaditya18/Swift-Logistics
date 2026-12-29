
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import {
  AlertCircle,
  Columns3,
  List,
  Plus,
  RefreshCw,
  Search,
  UserCheck,
} from 'lucide-react'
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
import { useDebounce } from '../hooks/useDebounce'
import { createFollowUp } from '../services/followUpService'
import {
  changeLeadStage,
  createLead,
  createLeadActivity,
  listLeads,
  updateLead,
} from '../services/leadService'
import { extractApiError } from '../utils/formatters'
import { ROLES } from '../utils/permissions'

const STAGES = [
  { key: 'new', label: 'New', headerClass: 'border-t-slate-400' },
  { key: 'contacted', label: 'Contacted', headerClass: 'border-t-blue-500' },
  { key: 'qualified', label: 'Qualified', headerClass: 'border-t-indigo-500' },
  { key: 'proposal', label: 'Proposal', headerClass: 'border-t-orange-500' },
  { key: 'won', label: 'Won', headerClass: 'border-t-emerald-500' },
  { key: 'lost', label: 'Lost', headerClass: 'border-t-rose-500' },
]

const STAGE_FILTER_OPTIONS = [
  { value: 'all', label: 'All Stages' },
  ...STAGES.map((stage) => ({ value: stage.key, label: stage.label })),
]

const SOURCE_OPTIONS = [
  { value: 'website', label: 'Website' },
  { value: 'referral', label: 'Referral' },
  { value: 'call', label: 'Call' },
  { value: 'walk_in', label: 'Walk-in' },
  { value: 'import', label: 'Import' },
  { value: 'other', label: 'Other' },
]

const ACTIVITY_TYPE_OPTIONS = [
  { value: 'call', label: 'Call' },
  { value: 'email', label: 'Email' },
  { value: 'meeting', label: 'Meeting' },
  { value: 'note', label: 'Note' },
]

function getStageBadgeVariant(stage) {
  if (stage === 'won') return 'active'
  if (stage === 'lost') return 'locked'
  if (stage === 'proposal') return 'admin'
  if (stage === 'qualified') return 'manager'
  if (stage === 'contacted') return 'agent'
  return 'inactive'
}

function formatCurrency(value) {
  if (value === null || value === undefined || value === '') return '—'
  const num = Number(value)
  if (Number.isNaN(num)) return '—'
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(num)
}

function formatLabel(value) {
  if (!value) return '—'
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

const INITIAL_NEW_LEAD = {
  name: '',
  phone: '',
  email: '',
  source: 'website',
  need: '',
  expected_value: '',
}

export function LeadsPage() {
  const { user: currentUser } = useAuth()
  const canReopenLost =
    currentUser?.role === ROLES.ADMIN || currentUser?.role === ROLES.MANAGER

  const [viewMode, setViewMode] = useState('board')
  const [leads, setLeads] = useState([])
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

  const [searchInput, setSearchInput] = useState('')
  const debouncedSearch = useDebounce(searchInput, 300)
  const [stageFilter, setStageFilter] = useState('all')

  // Drag-and-drop state
  const [draggedLeadId, setDraggedLeadId] = useState(null)
  const [dragOverStage, setDragOverStage] = useState(null)
  const [transitioningId, setTransitioningId] = useState(null)

  // New Lead modal
  const [createOpen, setCreateOpen] = useState(false)
  const [newLead, setNewLead] = useState(INITIAL_NEW_LEAD)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState(null)

  // Detail modal
  const [selectedLead, setSelectedLead] = useState(null)
  const [detailForm, setDetailForm] = useState({})
  const [savingDetail, setSavingDetail] = useState(false)
  const [detailError, setDetailError] = useState(null)
  const [activityType, setActivityType] = useState('call')
  const [activityTitle, setActivityTitle] = useState('')
  const [activityDetails, setActivityDetails] = useState('')
  const [loggingActivity, setLoggingActivity] = useState(false)
  const [followUpType, setFollowUpType] = useState('call')
  const [followUpDueAt, setFollowUpDueAt] = useState('')
  const [schedulingFollowUp, setSchedulingFollowUp] = useState(false)
  const [targetStage, setTargetStage] = useState('new')

  const loadLeads = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listLeads({
        q: debouncedSearch,
        stage: viewMode === 'list' ? stageFilter : 'all',
        page: 1,
        pageSize: 100,
      })
      setLeads(data.items || [])
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load leads.'))
    } finally {
      setLoading(false)
    }
  }, [debouncedSearch, stageFilter, viewMode])

  useEffect(() => {
    let active = true
    const controller = new AbortController()

    listLeads(
      {
        q: debouncedSearch,
        stage: viewMode === 'list' ? stageFilter : 'all',
        page: 1,
        pageSize: 100,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!active) return
        setLeads(data.items || [])
        setErrorMessage(null)
        setLoading(false)
      })
      .catch((error) => {
        if (!active || error?.name === 'CanceledError') return
        setErrorMessage(extractApiError(error, 'Failed to load leads.'))
        setLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [debouncedSearch, stageFilter, viewMode])

  const leadsByStage = useMemo(() => {
    const grouped = {}
    for (const stage of STAGES) {
      grouped[stage.key] = []
    }
    for (const lead of leads) {
      if (grouped[lead.stage]) {
        grouped[lead.stage].push(lead)
      }
    }
    return grouped
  }, [leads])

  const performStageTransition = async (lead, nextStage, extraPayload = {}) => {
    if (!lead || lead.stage === nextStage) return

    const previousStage = lead.stage
    setErrorMessage(null)
    setSuccessMessage(null)
    setTransitioningId(lead.id)

    // Optimistically move card
    setLeads((prev) =>
      prev.map((item) =>
        item.id === lead.id ? { ...item, stage: nextStage } : item
      )
    )

    try {
      const result = await changeLeadStage(lead.id, {
        stage: nextStage,
        ...extraPayload,
      })
      if (result.linked_existing_customer) {
        setSuccessMessage(
          `Lead "${lead.name}" marked as Won and linked to existing customer.`
        )
      } else if (result.converted_customer_id) {
        setSuccessMessage(
          `Lead "${lead.name}" marked as Won and converted to a new customer.`
        )
      } else {
        setSuccessMessage(
          `Lead "${lead.name}" moved from ${formatLabel(previousStage)} to ${formatLabel(nextStage)}.`
        )
      }
      await loadLeads()
      if (selectedLead?.id === lead.id && result.lead) {
        setSelectedLead(result.lead)
        setTargetStage(result.lead.stage)
      }
    } catch (error) {
      // Restore card to its original stage and display backend reason
      setLeads((prev) =>
        prev.map((item) =>
          item.id === lead.id ? { ...item, stage: previousStage } : item
        )
      )
      setErrorMessage(
        extractApiError(
          error,
          `Unable to move lead to ${formatLabel(nextStage)}.`
        )
      )
    } finally {
      setTransitioningId(null)
    }
  }

  const handleDragStart = (event, lead) => {
    setDraggedLeadId(lead.id)
    event.dataTransfer.setData('text/plain', lead.id)
    event.dataTransfer.effectAllowed = 'move'
  }

  const handleDragOver = (event, stageKey) => {
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
    if (dragOverStage !== stageKey) {
      setDragOverStage(stageKey)
    }
  }

  const handleDragLeave = (stageKey) => {
    if (dragOverStage === stageKey) {
      setDragOverStage(null)
    }
  }

  const handleDrop = async (event, stageKey) => {
    event.preventDefault()
    const id = event.dataTransfer.getData('text/plain') || draggedLeadId
    setDraggedLeadId(null)
    setDragOverStage(null)

    const lead = leads.find((item) => item.id === id)
    if (!lead || lead.stage === stageKey) return

    await performStageTransition(lead, stageKey)
  }

  const openLeadDetail = (lead) => {
    setSelectedLead(lead)
    setDetailForm({
      name: lead.name || '',
      phone: lead.phone || '',
      email: lead.email || '',
      source: lead.source || 'website',
      need: lead.need || '',
      expected_value: lead.expected_value ?? '',
      proposal_amount: lead.proposal_amount ?? '',
      lost_reason: lead.lost_reason || '',
    })
    setTargetStage(lead.stage)
    setDetailError(null)
    setActivityType('call')
    setActivityTitle('')
    setActivityDetails('')
  }

  const handleCreateLead = async (event) => {
    event.preventDefault()
    setCreating(true)
    setCreateError(null)
    try {
      await createLead({
        name: newLead.name.trim(),
        phone: newLead.phone.trim(),
        email: newLead.email.trim() || undefined,
        source: newLead.source,
        need: newLead.need.trim() || undefined,
        expected_value:
          newLead.expected_value !== ''
            ? Number(newLead.expected_value)
            : undefined,
      })
      setCreateOpen(false)
      setNewLead(INITIAL_NEW_LEAD)
      setSuccessMessage('Lead created successfully.')
      await loadLeads()
    } catch (error) {
      setCreateError(extractApiError(error, 'Failed to create lead.'))
    } finally {
      setCreating(false)
    }
  }

  const handleSaveDetail = async (event) => {
    event.preventDefault()
    if (!selectedLead) return
    setSavingDetail(true)
    setDetailError(null)
    try {
      const updated = await updateLead(selectedLead.id, {
        name: detailForm.name.trim() || undefined,
        phone: detailForm.phone.trim() || undefined,
        email: detailForm.email.trim() || undefined,
        source: detailForm.source,
        need: detailForm.need.trim() || undefined,
        expected_value:
          detailForm.expected_value !== ''
            ? Number(detailForm.expected_value)
            : undefined,
        proposal_amount:
          detailForm.proposal_amount !== ''
            ? Number(detailForm.proposal_amount)
            : undefined,
        lost_reason: detailForm.lost_reason.trim() || undefined,
      })
      setSelectedLead(updated)
      setSuccessMessage(`Lead "${updated.name}" updated.`)
      await loadLeads()
    } catch (error) {
      setDetailError(extractApiError(error, 'Failed to update lead.'))
    } finally {
      setSavingDetail(false)
    }
  }

  const handleScheduleFollowUp = async (event) => {
    event.preventDefault()
    if (!selectedLead || !followUpDueAt) return
    setSchedulingFollowUp(true)
    setDetailError(null)
    try {
      await createFollowUp({
        lead_id: selectedLead.id,
        type: followUpType,
        due_at: new Date(followUpDueAt).toISOString(),
      })
      setFollowUpDueAt('')
      setSuccessMessage(`Follow-up scheduled for "${selectedLead.name}".`)
    } catch (error) {
      setDetailError(
        extractApiError(error, 'Failed to schedule follow-up.')
      )
    } finally {
      setSchedulingFollowUp(false)
    }
  }

  const handleLogActivity = async (event) => {
    event.preventDefault()
    if (!selectedLead || !activityTitle.trim()) return
    setLoggingActivity(true)
    setDetailError(null)
    try {
      await createLeadActivity(selectedLead.id, {
        type: activityType,
        title: activityTitle.trim(),
        details: activityDetails.trim() || undefined,
      })
      setActivityTitle('')
      setActivityDetails('')
      setSuccessMessage(`Activity logged for "${selectedLead.name}".`)
    } catch (error) {
      setDetailError(extractApiError(error, 'Failed to log activity.'))
    } finally {
      setLoggingActivity(false)
    }
  }

  const tableColumns = [
    {
      key: 'name',
      header: 'Lead',
      render: (lead) => (
        <div className="min-w-0">
          <button
            type="button"
            onClick={() => openLeadDetail(lead)}
            className="font-medium text-navy-900 hover:text-accent-600 hover:underline"
          >
            {lead.name}
          </button>
          <p className="text-xs text-slate-500">{lead.phone}</p>
        </div>
      ),
    },
    {
      key: 'stage',
      header: 'Stage',
      render: (lead) => (
        <StatusBadge
          variant={getStageBadgeVariant(lead.stage)}
          label={formatLabel(lead.stage)}
        />
      ),
    },
    {
      key: 'source',
      header: 'Source',
      render: (lead) => (
        <span className="text-sm text-slate-600">
          {formatLabel(lead.source)}
        </span>
      ),
    },
    {
      key: 'expected_value',
      header: 'Expected Value',
      render: (lead) => (
        <span className="text-sm text-slate-700">
          {formatCurrency(lead.expected_value)}
        </span>
      ),
    },
    {
      key: 'proposal_amount',
      header: 'Proposal',
      render: (lead) => (
        <span className="text-sm text-slate-700">
          {formatCurrency(lead.proposal_amount)}
        </span>
      ),
    },
    {
      key: 'match',
      header: 'Customer Match',
      render: (lead) =>
        lead.existing_customer_match ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700">
            <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Existing
          </span>
        ) : (
          <span className="text-xs text-slate-400">New</span>
        ),
    },
    {
      key: 'actions',
      header: '',
      render: (lead) => (
        <Button
          type="button"
          variant="secondary"
          onClick={() => openLeadDetail(lead)}
        >
          Manage
        </Button>
      ),
    },
  ]

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Lead Pipeline
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">
            Track leads across stages, drag cards to update status, and convert
            won deals to customers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
            <button
              type="button"
              onClick={() => setViewMode('board')}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                viewMode === 'board'
                  ? 'bg-navy-900 text-white'
                  : 'text-slate-600 hover:text-navy-900'
              }`}
            >
              <Columns3 className="h-4 w-4" aria-hidden="true" />
              <span>Board</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode('list')}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                viewMode === 'list'
                  ? 'bg-navy-900 text-white'
                  : 'text-slate-600 hover:text-navy-900'
              }`}
            >
              <List className="h-4 w-4" aria-hidden="true" />
              <span>List</span>
            </button>
          </div>

          <Button
            type="button"
            variant="secondary"
            onClick={loadLeads}
            disabled={loading}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            <span>Refresh</span>
          </Button>

          <Button
            type="button"
            variant="accent"
            onClick={() => {
              setCreateError(null)
              setNewLead(INITIAL_NEW_LEAD)
              setCreateOpen(true)
            }}
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>New Lead</span>
          </Button>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-col gap-2.5 rounded-xl border border-slate-200/90 bg-white p-3 shadow-xs sm:flex-row sm:items-end">
        <div className="flex-1">
          <Input
            label="Search Leads"
            name="lead-search"
            placeholder="Search by name, phone, or email..."
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            icon={Search}
          />
        </div>
        {viewMode === 'list' && (
          <div className="sm:w-52">
            <Select
              label="Stage"
              name="lead-stage-filter"
              value={stageFilter}
              options={STAGE_FILTER_OPTIONS}
              onChange={(event) => setStageFilter(event.target.value)}
            />
          </div>
        )}
      </div>

      {errorMessage && (
        <ErrorMessage title="Lead Action Rejected" message={errorMessage} />
      )}

      {successMessage && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {successMessage}
        </div>
      )}

      {loading ? (
        <LoadingIndicator label="Loading leads..." />
      ) : viewMode === 'board' ? (
        <div className="grid grid-cols-1 gap-4 overflow-x-auto pb-2 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          {STAGES.map((stage) => {
            const stageLeads = leadsByStage[stage.key] || []
            const isOver = dragOverStage === stage.key
            return (
              <div
                key={stage.key}
                onDragOver={(event) => handleDragOver(event, stage.key)}
                onDragLeave={() => handleDragLeave(stage.key)}
                onDrop={(event) => handleDrop(event, stage.key)}
                className={`flex min-h-[260px] flex-col rounded-xl border border-t-4 bg-slate-50/80 transition-colors ${
                  stage.headerClass
                } ${
                  isOver
                    ? 'border-orange-400 bg-orange-50/40 ring-2 ring-orange-200'
                    : 'border-slate-200'
                }`}
              >
                <div className="flex items-center justify-between border-b border-slate-200 px-3 py-2.5">
                  <span className="text-sm font-semibold text-navy-900">
                    {stage.label}
                  </span>
                  <span className="rounded-full bg-white px-2 py-0.5 text-xs font-medium text-slate-600 ring-1 ring-slate-200">
                    {stageLeads.length}
                  </span>
                </div>

                <div className="flex flex-1 flex-col gap-2.5 p-2.5">
                  {stageLeads.length === 0 ? (
                    <div className="flex flex-1 items-center justify-center rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-400">
                      Drop leads here
                    </div>
                  ) : (
                    stageLeads.map((lead) => (
                      <div
                        key={lead.id}
                        draggable={
                          lead.stage !== 'won' && transitioningId !== lead.id
                        }
                        onDragStart={(event) => handleDragStart(event, lead)}
                        onClick={() => openLeadDetail(lead)}
                        className={`cursor-pointer rounded-lg border border-slate-200 bg-white p-3 shadow-xs transition hover:border-slate-300 hover:shadow-sm ${
                          transitioningId === lead.id ? 'opacity-60' : ''
                        }`}
                      >
                        <p className="truncate text-sm font-semibold text-navy-900">
                          {lead.name}
                        </p>
                        <p className="mt-0.5 truncate text-xs text-slate-500">
                          {lead.phone}
                        </p>

                        <div className="mt-2 flex flex-wrap items-center justify-between gap-1">
                          <span className="text-xs font-medium text-slate-700">
                            {formatCurrency(
                              lead.proposal_amount ?? lead.expected_value
                            )}
                          </span>
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
                            {formatLabel(lead.source)}
                          </span>
                        </div>

                        {lead.existing_customer_match && (
                          <div className="mt-2 inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-700">
                            <UserCheck className="h-3 w-3" aria-hidden="true" />
                            Existing customer
                          </div>
                        )}

                        {lead.stage === 'lost' && lead.lost_reason && (
                          <p className="mt-1.5 line-clamp-2 flex items-start gap-1 text-[11px] text-rose-600">
                            <AlertCircle
                              className="mt-0.5 h-3 w-3 shrink-0"
                              aria-hidden="true"
                            />
                            <span>{lead.lost_reason}</span>
                          </p>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <Table
          columns={tableColumns}
          data={leads}
          keyExtractor={(lead) => lead.id}
          emptyTitle="No leads found"
          emptyDescription="Create a new lead or adjust your filters."
        />
      )}

      {/* New Lead Modal */}
      <Modal
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Lead"
        size="md"
      >
        <form onSubmit={handleCreateLead} className="space-y-4">
          {createError && (
            <ErrorMessage title="Unable to Create Lead" message={createError} />
          )}
          <Input
            label="Full Name"
            name="new-lead-name"
            required
            value={newLead.name}
            onChange={(event) =>
              setNewLead((prev) => ({ ...prev, name: event.target.value }))
            }
          />
          <Input
            label="Phone"
            name="new-lead-phone"
            required
            placeholder="+91 98765 43210"
            value={newLead.phone}
            onChange={(event) =>
              setNewLead((prev) => ({ ...prev, phone: event.target.value }))
            }
          />
          <Input
            label="Email"
            name="new-lead-email"
            type="email"
            value={newLead.email}
            onChange={(event) =>
              setNewLead((prev) => ({ ...prev, email: event.target.value }))
            }
          />
          <Select
            label="Source"
            name="new-lead-source"
            value={newLead.source}
            options={SOURCE_OPTIONS}
            onChange={(event) =>
              setNewLead((prev) => ({ ...prev, source: event.target.value }))
            }
          />
          <Input
            label="Need / Requirement"
            name="new-lead-need"
            value={newLead.need}
            onChange={(event) =>
              setNewLead((prev) => ({ ...prev, need: event.target.value }))
            }
          />
          <Input
            label="Expected Value (INR)"
            name="new-lead-expected-value"
            type="number"
            min="0"
            value={newLead.expected_value}
            onChange={(event) =>
              setNewLead((prev) => ({
                ...prev,
                expected_value: event.target.value,
              }))
            }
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
              Create Lead
            </Button>
          </div>
        </form>
      </Modal>

      {/* Lead Detail & Stage Modal */}
      <Modal
        isOpen={Boolean(selectedLead)}
        onClose={() => setSelectedLead(null)}
        title={selectedLead ? selectedLead.name : 'Lead Details'}
        size="lg"
      >
        {selectedLead && (
          <div className="space-y-6">
            {detailError && (
              <ErrorMessage title="Update Failed" message={detailError} />
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="text-xs font-medium text-slate-500">
                  Current Stage:
                </span>
                <StatusBadge
                  variant={getStageBadgeVariant(selectedLead.stage)}
                  label={formatLabel(selectedLead.stage)}
                />
              </div>

              {selectedLead.stage !== 'won' && (
                <div className="flex items-center gap-2">
                  <select
                    aria-label="Move to stage"
                    value={targetStage}
                    onChange={(event) => setTargetStage(event.target.value)}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
                  >
                    {STAGES.filter((stage) => {
                      if (
                        selectedLead.stage === 'lost' &&
                        stage.key === 'new' &&
                        !canReopenLost
                      ) {
                        return false
                      }
                      return true
                    }).map((stage) => (
                      <option key={stage.key} value={stage.key}>
                        {stage.label}
                      </option>
                    ))}
                  </select>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={
                      targetStage === selectedLead.stage ||
                      transitioningId === selectedLead.id
                    }
                    loading={transitioningId === selectedLead.id}
                    onClick={() =>
                      performStageTransition(selectedLead, targetStage, {
                        expected_value:
                          detailForm.expected_value !== ''
                            ? Number(detailForm.expected_value)
                            : undefined,
                        need: detailForm.need?.trim() || undefined,
                        proposal_amount:
                          detailForm.proposal_amount !== ''
                            ? Number(detailForm.proposal_amount)
                            : undefined,
                        lost_reason:
                          detailForm.lost_reason?.trim() || undefined,
                      })
                    }
                  >
                    Move Stage
                  </Button>
                </div>
              )}
            </div>

            <form onSubmit={handleSaveDetail} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Input
                  label="Full Name"
                  name="detail-lead-name"
                  value={detailForm.name || ''}
                  onChange={(event) =>
                    setDetailForm((prev) => ({
                      ...prev,
                      name: event.target.value,
                    }))
                  }
                />
                <Input
                  label="Phone"
                  name="detail-lead-phone"
                  value={detailForm.phone || ''}
                  onChange={(event) =>
                    setDetailForm((prev) => ({
                      ...prev,
                      phone: event.target.value,
                    }))
                  }
                />
                <Input
                  label="Email"
                  name="detail-lead-email"
                  type="email"
                  value={detailForm.email || ''}
                  onChange={(event) =>
                    setDetailForm((prev) => ({
                      ...prev,
                      email: event.target.value,
                    }))
                  }
                />
                <Select
                  label="Source"
                  name="detail-lead-source"
                  value={detailForm.source || 'website'}
                  options={SOURCE_OPTIONS}
                  onChange={(event) =>
                    setDetailForm((prev) => ({
                      ...prev,
                      source: event.target.value,
                    }))
                  }
                />
                <Input
                  label="Expected Value (INR)"
                  name="detail-lead-expected"
                  type="number"
                  min="0"
                  value={detailForm.expected_value ?? ''}
                  onChange={(event) =>
                    setDetailForm((prev) => ({
                      ...prev,
                      expected_value: event.target.value,
                    }))
                  }
                />
                <Input
                  label="Proposal Amount (INR)"
                  name="detail-lead-proposal"
                  type="number"
                  min="0"
                  value={detailForm.proposal_amount ?? ''}
                  onChange={(event) =>
                    setDetailForm((prev) => ({
                      ...prev,
                      proposal_amount: event.target.value,
                    }))
                  }
                />
              </div>

              <Input
                label="Need / Requirement"
                name="detail-lead-need"
                value={detailForm.need || ''}
                onChange={(event) =>
                  setDetailForm((prev) => ({
                    ...prev,
                    need: event.target.value,
                  }))
                }
              />

              <Input
                label="Lost Reason"
                name="detail-lead-lost-reason"
                placeholder="Required when moving to Lost"
                value={detailForm.lost_reason || ''}
                onChange={(event) =>
                  setDetailForm((prev) => ({
                    ...prev,
                    lost_reason: event.target.value,
                  }))
                }
              />

              <div className="flex justify-end">
                <Button type="submit" variant="secondary" loading={savingDetail}>
                  Save Details
                </Button>
              </div>
            </form>

            {/* Quick Activity Log */}
            <form
              onSubmit={handleLogActivity}
              className="space-y-3 border-t border-slate-200 pt-4"
            >
              <h4 className="text-sm font-semibold text-navy-900">
                Log Activity
              </h4>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <Select
                  label="Type"
                  name="lead-activity-type"
                  value={activityType}
                  options={ACTIVITY_TYPE_OPTIONS}
                  onChange={(event) => setActivityType(event.target.value)}
                />
                <div className="sm:col-span-2">
                  <Input
                    label="Title"
                    name="lead-activity-title"
                    required
                    placeholder="e.g., Discovery call"
                    value={activityTitle}
                    onChange={(event) => setActivityTitle(event.target.value)}
                  />
                </div>
              </div>
              <Input
                label="Details (optional)"
                name="lead-activity-details"
                value={activityDetails}
                onChange={(event) => setActivityDetails(event.target.value)}
              />
              <div className="flex justify-end">
                <Button type="submit" variant="primary" loading={loggingActivity}>
                  Log Activity
                </Button>
              </div>
            </form>

            {/* Quick Schedule Follow-up */}
            <form
              onSubmit={handleScheduleFollowUp}
              className="space-y-3 border-t border-slate-200 pt-4"
            >
              <h4 className="text-sm font-semibold text-navy-900">
                Schedule Follow-up
              </h4>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Select
                  label="Type"
                  name="lead-followup-type"
                  value={followUpType}
                  options={[
                    { value: 'call', label: 'Call' },
                    { value: 'email', label: 'Email' },
                    { value: 'meeting', label: 'Meeting' },
                  ]}
                  onChange={(event) => setFollowUpType(event.target.value)}
                />
                <Input
                  label="Due Date & Time"
                  name="lead-followup-due"
                  type="datetime-local"
                  required
                  value={followUpDueAt}
                  onChange={(event) => setFollowUpDueAt(event.target.value)}
                />
              </div>
              <div className="flex justify-end">
                <Button
                  type="submit"
                  variant="accent"
                  loading={schedulingFollowUp}
                >
                  Schedule Follow-up
                </Button>
              </div>
            </form>
          </div>
        )}
      </Modal>
    </div>
  )
}
