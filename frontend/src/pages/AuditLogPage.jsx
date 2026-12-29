import {
  ChevronLeft,
  ChevronRight,
  Eye,
  RotateCcw,
  ScrollText,
  Search,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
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
import { useDebounce } from '../hooks/useDebounce'
import { listAuditLogs } from '../services/auditService'
import {
  extractApiError,
  formatDateTime,
  formatRole,
} from '../utils/formatters'

const PAGE_SIZE = 15

const ACTION_OPTIONS = [
  { value: 'all', label: 'All Actions' },
  { value: 'user.created', label: 'User Created' },
  { value: 'user.updated', label: 'User Updated' },
  { value: 'user.role_updated', label: 'Role Updated' },
  { value: 'user.activated', label: 'User Activated' },
  { value: 'user.deactivated', label: 'User Deactivated' },
  { value: 'user.unlocked', label: 'Account Unlocked' },
  { value: 'settings.updated', label: 'Settings Updated' },
  { value: 'customer.exported', label: 'Customer Exported' },
  { value: 'customer.erased', label: 'Customer Erased' },
]

const ENTITY_OPTIONS = [
  { value: 'all', label: 'All Entities' },
  { value: 'user', label: 'User' },
  { value: 'setting', label: 'Setting' },
]

const ACTION_LABELS = {
  'user.created': 'User Created',
  'user.updated': 'User Updated',
  'user.role_updated': 'Role Updated',
  'user.activated': 'User Activated',
  'user.deactivated': 'User Deactivated',
  'user.unlocked': 'Account Unlocked',
  'settings.updated': 'Settings Updated',
}

function getActionBadgeVariant(action) {
  if (action === 'user.deactivated') return 'locked'
  if (action === 'user.created' || action === 'user.activated') return 'active'
  if (action === 'settings.updated') return 'manager'
  return 'admin'
}

function JsonSnapshot({ title, data }) {
  return (
    <div className="space-y-1.5">
      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
        {title}
      </h4>
      {data && Object.keys(data).length > 0 ? (
        <pre className="max-h-64 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs leading-relaxed text-slate-800">
          {JSON.stringify(data, null, 2)}
        </pre>
      ) : (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50/60 px-3 py-4 text-xs text-slate-500">
          No recorded values
        </div>
      )}
    </div>
  )
}

export function AuditLogPage() {
  const [logs, setLogs] = useState([])
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [totalCount, setTotalCount] = useState(0)

  const [userSearchInput, setUserSearchInput] = useState('')
  const debouncedUserSearch = useDebounce(userSearchInput, 300)
  const [actionFilter, setActionFilter] = useState('all')
  const [entityFilter, setEntityFilter] = useState('all')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)
  const [selectedLog, setSelectedLog] = useState(null)

  const applyAuditResult = (data) => {
    setLogs(data.items || [])
    setTotalCount(data.total || 0)
    setTotalPages(data.total_pages || 1)
    setErrorMessage(null)
  }

  const reloadLogs = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listAuditLogs({
        userEmail: debouncedUserSearch,
        action: actionFilter,
        entityType: entityFilter,
        dateFrom,
        dateTo,
        page,
        pageSize: PAGE_SIZE,
      })
      applyAuditResult(data)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load audit logs.'))
    } finally {
      setLoading(false)
    }
  }, [debouncedUserSearch, actionFilter, entityFilter, dateFrom, dateTo, page])

  useEffect(() => {
    const controller = new AbortController()

    listAuditLogs(
      {
        userEmail: debouncedUserSearch,
        action: actionFilter,
        entityType: entityFilter,
        dateFrom,
        dateTo,
        page,
        pageSize: PAGE_SIZE,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!controller.signal.aborted) {
          applyAuditResult(data)
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setErrorMessage(
            extractApiError(error, 'Failed to load audit logs.')
          )
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [debouncedUserSearch, actionFilter, entityFilter, dateFrom, dateTo, page])

  const hasFilters =
    Boolean(userSearchInput.trim()) ||
    actionFilter !== 'all' ||
    entityFilter !== 'all' ||
    Boolean(dateFrom) ||
    Boolean(dateTo)

  const handleResetFilters = () => {
    setLoading(true)
    setUserSearchInput('')
    setActionFilter('all')
    setEntityFilter('all')
    setDateFrom('')
    setDateTo('')
    setPage(1)
  }

  const columns = [
    {
      key: 'created_at',
      label: 'Date & Time',
      render: (row) => (
        <span className="whitespace-nowrap text-xs font-medium text-navy-900">
          {formatDateTime(row.created_at)}
        </span>
      ),
    },
    {
      key: 'user_email',
      label: 'User',
      render: (row) => (
        <div className="flex flex-col">
          <span className="text-sm font-medium text-navy-900">
            {row.user_email || 'System'}
          </span>
          {row.user_role && (
            <span className="text-xs text-slate-500">
              {formatRole(row.user_role)}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'action',
      label: 'Action',
      render: (row) => (
        <StatusBadge
          variant={getActionBadgeVariant(row.action)}
          label={ACTION_LABELS[row.action] || row.action}
        />
      ),
    },
    {
      key: 'entity_type',
      label: 'Entity',
      render: (row) => (
        <span className="capitalize text-sm text-slate-700">
          {row.entity_type}
        </span>
      ),
    },
    {
      key: 'entity_id',
      label: 'Record Reference',
      render: (row) => {
        const refText =
          row.new_values?.section ||
          row.old_values?.section ||
          (row.entity_id ? `${row.entity_id.slice(0, 8)}…` : '—')
        return (
          <span
            title={row.entity_id || ''}
            className="font-mono text-xs text-slate-600"
          >
            {refText}
          </span>
        )
      },
    },
    {
      key: 'actions',
      label: 'Details',
      headerClassName: 'text-right',
      cellClassName: 'text-right',
      render: (row) => (
        <Button
          type="button"
          size="sm"
          variant="secondary"
          onClick={() => setSelectedLog(row)}
        >
          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
          <span>View Details</span>
        </Button>
      ),
    },
  ]

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Audit Log
        </h2>
        <p className="mt-1 text-sm font-normal text-slate-600">
          Immutable record of administrative and configuration changes across
          the CRM workspace.
        </p>
      </div>

      {errorMessage && (
        <ErrorMessage
          title="Audit Log Error"
          message={errorMessage}
          onRetry={reloadLogs}
          onDismiss={() => setErrorMessage(null)}
        />
      )}

      <search aria-label="Filter audit logs">
        <div className="grid gap-2.5 rounded-xl border border-slate-200/90 bg-white p-3 shadow-xs sm:grid-cols-2 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-3">
            <Input
              label="User Email"
              name="audit-user-email"
              type="search"
              icon={Search}
              placeholder="Filter by user email..."
              value={userSearchInput}
              onChange={(event) => {
                setUserSearchInput(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-3">
            <Select
              label="Action"
              name="audit-action-filter"
              value={actionFilter}
              options={ACTION_OPTIONS}
              onChange={(event) => {
                setActionFilter(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-2">
            <Select
              label="Entity"
              name="audit-entity-filter"
              value={entityFilter}
              options={ENTITY_OPTIONS}
              onChange={(event) => {
                setEntityFilter(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-2">
            <Input
              label="From Date"
              name="audit-date-from"
              type="date"
              value={dateFrom}
              onChange={(event) => {
                setDateFrom(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-1">
            <Input
              label="To Date"
              name="audit-date-to"
              type="date"
              value={dateTo}
              onChange={(event) => {
                setDateTo(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="flex lg:col-span-1 lg:justify-end">
            <Button
              type="button"
              variant="secondary"
              onClick={handleResetFilters}
              disabled={!hasFilters}
              title="Reset filters"
              className="w-full lg:w-auto"
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              <span className="lg:sr-only">Reset</span>
            </Button>
          </div>
        </div>
      </search>

      <div className="space-y-3">
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>
            Showing {logs.length} of {totalCount} audit record
            {totalCount === 1 ? '' : 's'}
          </span>
          {loading && logs.length > 0 && (
            <LoadingIndicator label="Refreshing..." />
          )}
        </div>

        <Table
          caption="CRM Audit Logs"
          columns={columns}
          data={logs}
          loading={loading}
          emptyState={
            <div className="mx-auto flex max-w-sm flex-col items-center">
              <div className="flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                <ScrollText className="h-5 w-5" aria-hidden="true" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-navy-900">
                No audit records found
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                {hasFilters
                  ? 'Adjust your filters or date range to view matching records.'
                  : 'Changes to users and CRM settings will appear here automatically.'}
              </p>
              {hasFilters && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={handleResetFilters}
                  className="mt-4"
                >
                  Reset Filters
                </Button>
              )}
            </div>
          }
        />

        {totalPages > 1 && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
            <span className="text-slate-600">
              Page <strong className="text-navy-900">{page}</strong> of{' '}
              <strong className="text-navy-900">{totalPages}</strong>
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={page <= 1 || loading}
                onClick={() => setPage((prev) => Math.max(1, prev - 1))}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                <span>Previous</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={page >= totalPages || loading}
                onClick={() => setPage((prev) => Math.min(totalPages, prev + 1))}
              >
                <span>Next</span>
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        )}
      </div>

      <Modal
        isOpen={Boolean(selectedLog)}
        onClose={() => setSelectedLog(null)}
        title="Audit Event Details"
        description={
          selectedLog
            ? `${ACTION_LABELS[selectedLog.action] || selectedLog.action} • ${formatDateTime(selectedLog.created_at)}`
            : undefined
        }
        size="lg"
      >
        {selectedLog && (
          <div className="space-y-5">
            <dl className="grid gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs sm:grid-cols-2">
              <div>
                <dt className="font-semibold uppercase tracking-wider text-slate-500">
                  Performed By
                </dt>
                <dd className="mt-1 text-sm font-medium text-navy-900">
                  {selectedLog.user_email || 'System'}
                </dd>
              </div>
              <div>
                <dt className="font-semibold uppercase tracking-wider text-slate-500">
                  Entity & Reference
                </dt>
                <dd className="mt-1 font-mono text-xs text-slate-700 break-all">
                  {selectedLog.entity_type} •{' '}
                  {selectedLog.entity_id || 'N/A'}
                </dd>
              </div>
            </dl>

            <div className="grid gap-4 md:grid-cols-2">
              <JsonSnapshot
                title="Previous Values"
                data={selectedLog.old_values}
              />
              <JsonSnapshot
                title="Updated Values"
                data={selectedLog.new_values}
              />
            </div>

            <div className="flex justify-end border-t border-slate-100 pt-4">
              <Button
                type="button"
                variant="secondary"
                onClick={() => setSelectedLog(null)}
                autoFocus
              >
                Close
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
