import {
  AlertTriangle,
  BrainCircuit,
  Download,
  Paperclip,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Button,
  ConfirmDialog,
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
import { classifyComplaintAi } from '../services/aiService'
import {
  addComplaintComment,
  createComplaint,
  deleteComplaintAttachment,
  downloadComplaintAttachment,
  getComplaintDetail,
  listComplaints,
  runSlaCheck,
  updateComplaint,
  uploadComplaintAttachment,
} from '../services/complaintService'
import { listCustomers } from '../services/customerService'
import { extractApiError, formatDateTime } from '../utils/formatters'
import { ROLES } from '../utils/permissions'

const STATUS_OPTIONS = [
  { value: 'all', label: 'All Statuses' },
  { value: 'open', label: 'Open' },
  { value: 'in_progress', label: 'In Progress' },
  { value: 'resolved', label: 'Resolved' },
  { value: 'closed', label: 'Closed' },
]

const URGENCY_OPTIONS = [
  { value: 'all', label: 'All Urgencies' },
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
]

export function ComplaintsPage() {
  const { user } = useAuth()
  const canRunSla =
    user?.role === ROLES.ADMIN || user?.role === ROLES.MANAGER

  const [complaints, setComplaints] = useState([])
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)
  const successTimerRef = useRef(null)

  useEffect(() => {
    if (successTimerRef.current) {
      clearTimeout(successTimerRef.current)
      successTimerRef.current = null
    }
    if (!successMessage) return undefined

    successTimerRef.current = setTimeout(() => {
      setSuccessMessage(null)
      successTimerRef.current = null
    }, 3000)

    return () => {
      if (successTimerRef.current) {
        clearTimeout(successTimerRef.current)
        successTimerRef.current = null
      }
    }
  }, [successMessage])

  const [searchInput, setSearchInput] = useState('')
  const debouncedSearch = useDebounce(searchInput, 300)
  const [statusFilter, setStatusFilter] = useState('all')
  const [urgencyFilter, setUrgencyFilter] = useState('all')

  const [createOpen, setCreateOpen] = useState(false)
  const [customerOptions, setCustomerOptions] = useState([])
  const [form, setForm] = useState({
    customer_id: '',
    order_number: '',
    category: 'Delayed Delivery',
    urgency: 'medium',
    description: '',
  })
  const [creating, setCreating] = useState(false)
  const [pendingFiles, setPendingFiles] = useState([])
  const [aiSuggestion, setAiSuggestion] = useState(null)
  const [classifying, setClassifying] = useState(false)
  const [classifyError, setClassifyError] = useState(null)

  const handleClassifyWithAi = async () => {
    if (!form.description || form.description.trim().length < 3) {
      setClassifyError('Enter a complaint description first (min 3 characters).')
      return
    }
    setClassifying(true)
    setClassifyError(null)
    try {
      const res = await classifyComplaintAi({
        title: form.category,
        description: form.description.trim(),
      })
      setAiSuggestion(res)
    } catch (error) {
      setClassifyError(
        extractApiError(error, 'Unable to classify complaint with AI.')
      )
    } finally {
      setClassifying(false)
    }
  }

  const [detail, setDetail] = useState(null)
  const [commentText, setCommentText] = useState('')
  const [updatingStatus, setUpdatingStatus] = useState(false)
  const [attachmentToDelete, setAttachmentToDelete] = useState(null)
  const [deletingAttachment, setDeletingAttachment] = useState(false)

  const reload = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listComplaints({
        q: debouncedSearch,
        status: statusFilter,
        urgency: urgencyFilter,
        page: 1,
        pageSize: 50,
      })
      setComplaints(data.items || [])
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load complaints.'))
    } finally {
      setLoading(false)
    }
  }, [debouncedSearch, statusFilter, urgencyFilter])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    listComplaints(
      {
        q: debouncedSearch,
        status: statusFilter,
        urgency: urgencyFilter,
        page: 1,
        pageSize: 50,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!active) return
        setComplaints(data.items || [])
        setErrorMessage(null)
        setLoading(false)
      })
      .catch((error) => {
        if (!active || error?.name === 'CanceledError') return
        setErrorMessage(extractApiError(error, 'Failed to load complaints.'))
        setLoading(false)
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [debouncedSearch, statusFilter, urgencyFilter])

  const openCreateModal = async () => {
    setCreateOpen(true)
    try {
      const res = await listCustomers({ page: 1, pageSize: 100 })
      setCustomerOptions(
        (res.items || []).map((c) => ({
          value: c.id,
          label: `${c.name} (${c.phone})`,
        }))
      )
    } catch {
      // Keep modal open
    }
  }

  const handleCreate = async (event) => {
    event.preventDefault()
    if (!form.customer_id) return
    setCreating(true)
    setErrorMessage(null)
    try {
      const created = await createComplaint(form)
      if (pendingFiles.length > 0) {
        for (const file of pendingFiles) {
          await uploadComplaintAttachment(created.id, file)
        }
      }
      setCreateOpen(false)
      setPendingFiles([])
      setAiSuggestion(null)
      setClassifyError(null)
      setForm({
        customer_id: '',
        order_number: '',
        category: 'Delayed Delivery',
        urgency: 'medium',
        description: '',
      })
      setSuccessMessage('Complaint logged with SLA due times.')
      await reload()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to create complaint.'))
    } finally {
      setCreating(false)
    }
  }

  const handleConfirmDeleteAttachment = async () => {
    if (!detail || !attachmentToDelete) return
    setDeletingAttachment(true)
    setErrorMessage(null)
    try {
      await deleteComplaintAttachment(detail.id, attachmentToDelete.id)
      setAttachmentToDelete(null)
      setSuccessMessage('Attachment deleted successfully.')
      await openDetail(detail.id)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to delete attachment.'))
      setAttachmentToDelete(null)
    } finally {
      setDeletingAttachment(false)
    }
  }

  const openDetail = async (id) => {
    try {
      const data = await getComplaintDetail(id)
      setDetail(data)
      setCommentText('')
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load complaint.'))
    }
  }

  const handleStatusChange = async (newStatus) => {
    if (!detail) return
    setUpdatingStatus(true)
    try {
      await updateComplaint(detail.id, { status: newStatus })
      await openDetail(detail.id)
      await reload()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to update status.'))
    } finally {
      setUpdatingStatus(false)
    }
  }

  const handleAddComment = async (event) => {
    event.preventDefault()
    if (!detail || !commentText.trim()) return
    try {
      await addComplaintComment(detail.id, commentText.trim())
      setCommentText('')
      await openDetail(detail.id)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to add comment.'))
    }
  }

  const handleAttachment = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!detail || !file) return
    try {
      await uploadComplaintAttachment(detail.id, file)
      await openDetail(detail.id)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to upload attachment.'))
    }
  }

  const handleSlaCheck = async () => {
    try {
      const res = await runSlaCheck()
      setSuccessMessage(
        `SLA check complete: ${res.newly_breached} newly breached, ${res.notifications_sent} alert(s) sent.`
      )
      await reload()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'SLA check failed.'))
    }
  }

  const columns = [
    {
      key: 'number',
      label: 'Ticket',
      render: (c) => (
        <button
          type="button"
          onClick={() => openDetail(c.id)}
          className="font-medium text-navy-900 hover:text-orange-600 hover:underline cursor-pointer"
        >
          {c.number}
        </button>
      ),
    },
    {
      key: 'customer_name',
      label: 'Customer',
      render: (c) => c.customer_name || '—',
    },
    { key: 'category', label: 'Category' },
    {
      key: 'urgency',
      label: 'Urgency',
      render: (c) => (
        <StatusBadge
          variant={
            c.urgency === 'high'
              ? 'locked'
              : c.urgency === 'medium'
                ? 'manager'
                : 'inactive'
          }
          label={c.urgency.toUpperCase()}
        />
      ),
    },
    {
      key: 'status',
      label: 'Status',
      render: (c) => (
        <StatusBadge
          variant={c.status === 'resolved' || c.status === 'closed' ? 'active' : 'agent'}
          label={c.status.replace('_', ' ')}
        />
      ),
    },
    {
      key: 'sla',
      label: 'SLA',
      render: (c) =>
        c.breached ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">
            <AlertTriangle className="h-3 w-3" aria-hidden="true" />
            Breached
          </span>
        ) : (
          <span className="text-xs text-slate-600">
            Due {formatDateTime(c.resolve_due)}
          </span>
        ),
    },
  ]

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Complaints
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">
            Track customer complaints, SLA due times, comments, and attachments.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link to="/ai-classification">
            <Button type="button" variant="secondary" size="sm">
              <BrainCircuit className="h-3.5 w-3.5" aria-hidden="true" />
              <span>AI Classification</span>
            </Button>
          </Link>
          {canRunSla && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={handleSlaCheck}
            >
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Run SLA Check</span>
            </Button>
          )}
          <Button type="button" variant="secondary" size="sm" onClick={reload}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Button type="button" variant="accent" size="sm" onClick={openCreateModal}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>New Complaint</span>
          </Button>
        </div>
      </div>

      <div className="grid gap-2.5 rounded-xl border border-slate-200/90 bg-white p-3 shadow-xs sm:grid-cols-3">
        <Input
          label="Search"
          name="comp-search"
          icon={Search}
          placeholder="Ticket, customer, category..."
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
        />
        <Select
          label="Status"
          name="comp-status"
          value={statusFilter}
          options={STATUS_OPTIONS}
          onChange={(e) => setStatusFilter(e.target.value)}
        />
        <Select
          label="Urgency"
          name="comp-urgency"
          value={urgencyFilter}
          options={URGENCY_OPTIONS}
          onChange={(e) => setUrgencyFilter(e.target.value)}
        />
      </div>

      {errorMessage && <ErrorMessage title="Error" message={errorMessage} />}
      {successMessage && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
          {successMessage}
        </div>
      )}

      {loading ? (
        <LoadingIndicator label="Loading complaints..." />
      ) : (
        <Table
          caption="Complaints"
          columns={columns}
          data={complaints}
          emptyState={
            <p className="text-sm text-slate-500">No complaints found.</p>
          }
        />
      )}

      {/* Create Complaint Modal */}
      <Modal
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Complaint"
        size="md"
      >
        <form onSubmit={handleCreate} className="space-y-4">
          <Select
            label="Customer"
            name="new-comp-customer"
            value={form.customer_id}
            options={[{ value: '', label: 'Select a customer...' }, ...customerOptions]}
            onChange={(e) => setForm((p) => ({ ...p, customer_id: e.target.value }))}
            required
          />
          <Input
            label="Category"
            name="new-comp-category"
            required
            value={form.category}
            onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}
          />
          <Select
            label="Urgency"
            name="new-comp-urgency"
            value={form.urgency}
            options={URGENCY_OPTIONS.filter((o) => o.value !== 'all')}
            onChange={(e) => setForm((p) => ({ ...p, urgency: e.target.value }))}
          />
          <Input
            label="Order Number (optional)"
            name="new-comp-order"
            value={form.order_number}
            onChange={(e) => setForm((p) => ({ ...p, order_number: e.target.value }))}
          />
          <Input
            label="Description"
            name="new-comp-desc"
            required
            value={form.description}
            onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
          />
          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-navy-900">
                AI Classification Assistant
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={classifying}
                onClick={handleClassifyWithAi}
              >
                <Sparkles className="h-3.5 w-3.5 text-orange-600" aria-hidden="true" />
                <span>Classify with AI</span>
              </Button>
            </div>
            {classifyError && (
              <p className="text-xs text-rose-600">{classifyError}</p>
            )}
            {aiSuggestion && (
              <div className="space-y-1.5 rounded-md border border-orange-200 bg-orange-50/50 p-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-navy-900">
                    {aiSuggestion.suggested_category} ·{' '}
                    <span className="uppercase text-orange-700">
                      {aiSuggestion.suggested_urgency}
                    </span>
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {Math.round(aiSuggestion.confidence * 100)}% confidence
                    {aiSuggestion.is_mock ? ' · Mock' : ''}
                  </span>
                </div>
                <p className="text-slate-700">{aiSuggestion.reason}</p>
                <div className="flex justify-end pt-1">
                  <Button
                    type="button"
                    variant="accent"
                    size="sm"
                    onClick={() =>
                      setForm((p) => ({
                        ...p,
                        category: aiSuggestion.suggested_category,
                        urgency: aiSuggestion.suggested_urgency,
                      }))
                    }
                  >
                    Apply Suggestion
                  </Button>
                </div>
              </div>
            )}
          </div>
          <div className="space-y-2">
            <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-navy-900 hover:bg-slate-100 cursor-pointer">
              <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Attach Files (optional)</span>
              <input
                type="file"
                multiple
                accept=".png,.jpg,.jpeg,.webp,.pdf,.txt,.csv,.doc,.docx"
                className="hidden"
                onChange={(e) => {
                  const files = Array.from(e.target.files || [])
                  e.target.value = ''
                  if (files.length > 0) {
                    setPendingFiles((prev) => [...prev, ...files])
                  }
                }}
              />
            </label>
            {pendingFiles.length > 0 && (
              <ul className="space-y-1">
                {pendingFiles.map((file, idx) => (
                  <li
                    key={`${file.name}-${idx}`}
                    className="flex items-center justify-between rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
                  >
                    <span className="truncate text-slate-700">{file.name}</span>
                    <button
                      type="button"
                      aria-label={`Remove ${file.name}`}
                      onClick={() =>
                        setPendingFiles((prev) => prev.filter((_, i) => i !== idx))
                      }
                      className="ml-2 text-slate-400 hover:text-rose-600 cursor-pointer"
                    >
                      <X className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="accent" loading={creating}>
              Create Complaint
            </Button>
          </div>
        </form>
      </Modal>

      {/* Complaint Detail Modal */}
      <Modal
        isOpen={Boolean(detail)}
        onClose={() => setDetail(null)}
        title={detail ? `${detail.number} — ${detail.category}` : 'Complaint'}
        size="lg"
      >
        {detail && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 p-3 text-sm">
              <div>
                <p className="font-semibold text-navy-900">{detail.customer_name}</p>
                <p className="text-xs text-slate-500">
                  Resolve due: {formatDateTime(detail.resolve_due)}
                </p>
              </div>
              <Select
                label="Status"
                name="detail-comp-status"
                value={detail.status}
                disabled={updatingStatus}
                options={STATUS_OPTIONS.filter((o) => o.value !== 'all')}
                onChange={(e) => handleStatusChange(e.target.value)}
              />
            </div>

            <p className="text-sm text-slate-700">{detail.description}</p>

            {/* Attachments */}
            <div className="space-y-2 border-t border-slate-100 pt-3">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-navy-900">Attachments</h4>
                <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-navy-900 hover:bg-slate-50 cursor-pointer">
                  <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Upload</span>
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp,.pdf,.txt,.csv,.doc,.docx"
                    className="hidden"
                    onChange={handleAttachment}
                  />
                </label>
              </div>
              {detail.attachments.length === 0 ? (
                <p className="text-xs text-slate-400">No attachments.</p>
              ) : (
                <ul className="space-y-1">
                  {detail.attachments.map((att) => (
                    <li
                      key={att.id}
                      className="flex items-center justify-between gap-2 rounded-md border border-slate-100 bg-slate-50 px-3 py-1.5 text-xs"
                    >
                      <span className="truncate">{att.file_name}</span>
                      <div className="flex shrink-0 items-center gap-2.5">
                        <button
                          type="button"
                          onClick={() => downloadComplaintAttachment(detail.id, att)}
                          className="inline-flex items-center gap-1 font-medium text-orange-600 hover:underline cursor-pointer"
                        >
                          <Download className="h-3 w-3" aria-hidden="true" />
                          Download
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${att.file_name}`}
                          onClick={() => setAttachmentToDelete(att)}
                          className="text-slate-400 hover:text-rose-600 cursor-pointer"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Comments */}
            <div className="space-y-2 border-t border-slate-100 pt-3">
              <h4 className="text-sm font-semibold text-navy-900">Comments</h4>
              <ul className="max-h-40 space-y-2 overflow-y-auto">
                {detail.comments.map((cm) => (
                  <li key={cm.id} className="rounded-lg bg-slate-50 p-2.5 text-xs">
                    <div className="flex justify-between text-[11px] text-slate-500">
                      <span>{cm.author_email}</span>
                      <span>{formatDateTime(cm.created_at)}</span>
                    </div>
                    <p className="mt-1 text-slate-800">{cm.text}</p>
                  </li>
                ))}
              </ul>
              <form onSubmit={handleAddComment} className="flex gap-2 pt-1">
                <Input
                  name="comp-comment"
                  placeholder="Write a comment..."
                  value={commentText}
                  onChange={(e) => setCommentText(e.target.value)}
                  className="flex-1"
                />
                <Button type="submit" variant="primary" size="sm">
                  Post
                </Button>
              </form>
            </div>
          </div>
        )}
      </Modal>

      <ConfirmDialog
        isOpen={Boolean(attachmentToDelete)}
        onClose={() => setAttachmentToDelete(null)}
        onConfirm={handleConfirmDeleteAttachment}
        title="Delete Attachment"
        message="Are you sure you want to delete this attachment?"
        confirmLabel="Delete"
        confirmVariant="danger"
        loading={deletingAttachment}
      />
    </div>
  )
}
