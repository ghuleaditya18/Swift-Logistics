import {
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  GitMerge,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Button,
  Card,
  ConfirmDialog,
  ErrorMessage,
  LoadingIndicator,
  Modal,
  StatusBadge,
  Table,
} from '../components/ui'
import {
  listDuplicateCustomers,
  mergeCustomers,
} from '../services/customerService'
import { extractApiError, formatDateTime } from '../utils/formatters'

const PAGE_SIZE = 15

function formatLabel(value) {
  if (!value) return '—'
  if (value === 'vip') return 'VIP'
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

function formatReassignedSummary(counts = {}) {
  const entries = Object.entries(counts).filter(([, value]) => value > 0)
  if (entries.length === 0) return 'No child records needed reassignment.'
  return entries
    .map(([key, value]) => `${value} ${key.replace(/_/g, ' ')}`)
    .join(', ')
}

function CustomerComparisonCard({ customer, isTarget, onSelectTarget }) {
  return (
    <div
      className={`flex flex-col rounded-xl border p-4 transition-colors ${
        isTarget
          ? 'border-orange-500 bg-orange-50/40'
          : 'border-slate-200 bg-slate-50/60'
      }`}
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <span
          className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wider ${
            isTarget
              ? 'bg-orange-600 text-white'
              : 'bg-slate-200 text-slate-700'
          }`}
        >
          {isTarget ? 'Keep (Target)' : 'Merge (Source)'}
        </span>
        <Button
          type="button"
          size="sm"
          variant={isTarget ? 'primary' : 'secondary'}
          onClick={onSelectTarget}
        >
          {isTarget ? 'Selected to Keep' : 'Keep This Record'}
        </Button>
      </div>

      <dl className="space-y-2 text-xs">
        <div>
          <dt className="font-semibold uppercase tracking-wider text-slate-500">
            Name
          </dt>
          <dd className="mt-0.5 text-sm font-semibold text-navy-900">
            {customer.name}
          </dd>
        </div>
        <div>
          <dt className="font-semibold uppercase tracking-wider text-slate-500">
            Phone
          </dt>
          <dd className="mt-0.5 font-mono text-slate-700">{customer.phone}</dd>
        </div>
        <div>
          <dt className="font-semibold uppercase tracking-wider text-slate-500">
            Email
          </dt>
          <dd className="mt-0.5 break-all text-slate-700">
            {customer.email || '—'}
          </dd>
        </div>
        <div>
          <dt className="font-semibold uppercase tracking-wider text-slate-500">
            Company
          </dt>
          <dd className="mt-0.5 text-slate-700">{customer.company || '—'}</dd>
        </div>
        <div className="flex flex-wrap gap-3 pt-1">
          <div>
            <dt className="font-semibold uppercase tracking-wider text-slate-500">
              Status
            </dt>
            <dd className="mt-0.5">
              <StatusBadge
                variant={customer.status === 'active' ? 'active' : 'inactive'}
                label={formatLabel(customer.status)}
              />
            </dd>
          </div>
          <div>
            <dt className="font-semibold uppercase tracking-wider text-slate-500">
              Priority
            </dt>
            <dd className="mt-0.5">
              <StatusBadge
                variant={customer.priority === 'vip' ? 'admin' : 'agent'}
                label={formatLabel(customer.priority)}
              />
            </dd>
          </div>
        </div>
        <div>
          <dt className="font-semibold uppercase tracking-wider text-slate-500">
            Last Contacted
          </dt>
          <dd className="mt-0.5 text-slate-700">
            {formatDateTime(customer.last_contact_at)}
          </dd>
        </div>
        <div>
          <dt className="font-semibold uppercase tracking-wider text-slate-500">
            Version
          </dt>
          <dd className="mt-0.5 font-mono text-slate-600">
            v{customer.version}
          </dd>
        </div>
      </dl>
    </div>
  )
}

export function CustomerDuplicatesPage() {
  const [pairs, setPairs] = useState([])
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [totalCount, setTotalCount] = useState(0)

  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)
  const [successInfo, setSuccessInfo] = useState(null)

  const [selectedPair, setSelectedPair] = useState(null)
  const [keepCustomerId, setKeepCustomerId] = useState(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [merging, setMerging] = useState(false)
  const [mergeError, setMergeError] = useState(null)

  const applyResult = (data) => {
    setPairs(data.items || [])
    setTotalCount(data.total || 0)
    setTotalPages(data.pages || 1)
    setErrorMessage(null)
  }

  const reloadPairs = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listDuplicateCustomers({ page, pageSize: PAGE_SIZE })
      applyResult(data)
    } catch (error) {
      setErrorMessage(
        extractApiError(error, 'Failed to load duplicate customer candidates.')
      )
    } finally {
      setLoading(false)
    }
  }, [page])

  useEffect(() => {
    const controller = new AbortController()
    listDuplicateCustomers(
      { page, pageSize: PAGE_SIZE },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!controller.signal.aborted) {
          applyResult(data)
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setErrorMessage(
            extractApiError(
              error,
              'Failed to load duplicate customer candidates.'
            )
          )
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })
    return () => controller.abort()
  }, [page])

  const openReviewModal = (pair) => {
    setSelectedPair(pair)
    setKeepCustomerId(pair.customer_a.id)
    setMergeError(null)
  }

  const targetCustomer =
    selectedPair &&
    (keepCustomerId === selectedPair.customer_a.id
      ? selectedPair.customer_a
      : selectedPair.customer_b)

  const sourceCustomer =
    selectedPair &&
    (keepCustomerId === selectedPair.customer_a.id
      ? selectedPair.customer_b
      : selectedPair.customer_a)

  const handleConfirmMerge = async () => {
    if (!sourceCustomer || !targetCustomer) return
    setMerging(true)
    setMergeError(null)

    try {
      const result = await mergeCustomers({
        source_customer_id: sourceCustomer.id,
        target_customer_id: targetCustomer.id,
        source_version: sourceCustomer.version,
        target_version: targetCustomer.version,
      })
      setConfirmOpen(false)
      setSelectedPair(null)
      setSuccessInfo({
        targetId: result.target_customer.id,
        targetName: result.target_customer.name,
        sourceName: sourceCustomer.name,
        summary: formatReassignedSummary(result.reassigned_counts),
      })
      await reloadPairs()
    } catch (error) {
      setConfirmOpen(false)
      const status = error.response?.status
      const message = extractApiError(error, 'Failed to merge customers.')
      setMergeError(
        status === 409
          ? `Conflict: ${message} Please close this dialog, refresh the list, and try again.`
          : message
      )
    } finally {
      setMerging(false)
    }
  }

  const columns = [
    {
      key: 'customer_a',
      label: 'Customer A',
      render: (row) => (
        <div className="flex flex-col">
          <span className="font-medium text-navy-900">
            {row.customer_a.name}
          </span>
          <span className="font-mono text-xs text-slate-500">
            {row.customer_a.phone}
          </span>
          {row.customer_a.email && (
            <span className="text-xs text-slate-500">
              {row.customer_a.email}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'customer_b',
      label: 'Customer B',
      render: (row) => (
        <div className="flex flex-col">
          <span className="font-medium text-navy-900">
            {row.customer_b.name}
          </span>
          <span className="font-mono text-xs text-slate-500">
            {row.customer_b.phone}
          </span>
          {row.customer_b.email && (
            <span className="text-xs text-slate-500">
              {row.customer_b.email}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'match_reasons',
      label: 'Match Reasons',
      render: (row) => (
        <div className="flex flex-wrap gap-1.5">
          {(row.match_reasons || []).map((reason) => (
            <StatusBadge
              key={reason}
              variant={reason === 'email' ? 'manager' : 'agent'}
              label={formatLabel(reason)}
            />
          ))}
        </div>
      ),
    },
    {
      key: 'actions',
      label: 'Action',
      headerClassName: 'text-right',
      cellClassName: 'text-right',
      render: (row) => (
        <Button
          type="button"
          size="sm"
          variant="accent"
          onClick={() => openReviewModal(row)}
        >
          <GitMerge className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Review &amp; Merge</span>
        </Button>
      ),
    },
  ]

  return (
    <div className="space-y-6">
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
            Duplicate Customers
          </h2>
          <p className="mt-1 text-sm font-normal text-slate-600">
            Review potential duplicate accounts detected by matching email or
            name and merge them safely without losing history.
          </p>
        </div>
      </div>

      {successInfo && (
        <div
          role="status"
          aria-live="polite"
          className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <div className="flex items-start gap-2">
            <CheckCircle2
              className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600"
              aria-hidden="true"
            />
            <div>
              <p className="font-medium">
                Merged &ldquo;{successInfo.sourceName}&rdquo; into{' '}
                <Link
                  to={`/customers/${successInfo.targetId}`}
                  className="underline hover:text-emerald-950"
                >
                  {successInfo.targetName}
                </Link>
                .
              </p>
              <p className="mt-0.5 text-xs text-emerald-700">
                Reassigned: {successInfo.summary}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSuccessInfo(null)}
            aria-label="Dismiss notification"
            className="crm-control inline-flex h-7 w-7 items-center justify-center rounded-md text-emerald-600 hover:bg-emerald-100 cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      {errorMessage && (
        <ErrorMessage
          title="Duplicate Detection Error"
          message={errorMessage}
          onRetry={reloadPairs}
          onDismiss={() => setErrorMessage(null)}
        />
      )}

      <div className="space-y-3">
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>
            Showing {pairs.length} of {totalCount} duplicate pair
            {totalCount === 1 ? '' : 's'}
          </span>
          {loading && pairs.length > 0 && (
            <LoadingIndicator label="Refreshing..." />
          )}
        </div>

        <Table
          caption="Potential Duplicate Customer Pairs"
          columns={columns}
          data={pairs}
          rowKey={(row) => `${row.customer_a.id}-${row.customer_b.id}`}
          loading={loading}
          emptyState={
            <Card className="border-0 shadow-none" padding="p-4">
              <h3 className="text-sm font-semibold text-navy-900">
                No duplicate candidates found
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                All active customer records look unique by email and name.
              </p>
            </Card>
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
                onClick={() => {
                  setLoading(true)
                  setPage((prev) => Math.max(1, prev - 1))
                }}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                <span>Previous</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={page >= totalPages || loading}
                onClick={() => {
                  setLoading(true)
                  setPage((prev) => Math.min(totalPages, prev + 1))
                }}
              >
                <span>Next</span>
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        )}
      </div>

      <Modal
        isOpen={Boolean(selectedPair)}
        onClose={() => {
          if (!merging) {
            setSelectedPair(null)
            setMergeError(null)
          }
        }}
        title="Compare & Merge Customers"
        description="Choose which customer record to keep. All history from the other record will be reassigned atomically."
        size="lg"
      >
        {selectedPair && (
          <div className="space-y-5">
            {mergeError && (
              <ErrorMessage
                title="Merge Failed"
                message={mergeError}
                onDismiss={() => setMergeError(null)}
              />
            )}

            <div className="grid gap-4 md:grid-cols-2">
              <CustomerComparisonCard
                customer={selectedPair.customer_a}
                isTarget={keepCustomerId === selectedPair.customer_a.id}
                onSelectTarget={() =>
                  setKeepCustomerId(selectedPair.customer_a.id)
                }
              />
              <CustomerComparisonCard
                customer={selectedPair.customer_b}
                isTarget={keepCustomerId === selectedPair.customer_b.id}
                onSelectTarget={() =>
                  setKeepCustomerId(selectedPair.customer_b.id)
                }
              />
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-slate-100 pt-4">
              <Button
                type="button"
                variant="secondary"
                onClick={() => setSelectedPair(null)}
                disabled={merging}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="accent"
                onClick={() => setConfirmOpen(true)}
                disabled={merging}
              >
                <GitMerge className="h-4 w-4" aria-hidden="true" />
                <span>Merge Customers</span>
              </Button>
            </div>
          </div>
        )}
      </Modal>

      <ConfirmDialog
        isOpen={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={handleConfirmMerge}
        loading={merging}
        variant="warning"
        title="Confirm Customer Merge?"
        message={
          sourceCustomer && targetCustomer
            ? `Merge "${sourceCustomer.name}" into "${targetCustomer.name}"? All activities, follow-ups, complaints, addresses, tags, leads, campaign messages, and sample orders will be reassigned to "${targetCustomer.name}", and "${sourceCustomer.name}" will be marked inactive.`
            : ''
        }
        confirmLabel="Confirm Merge"
      />
    </div>
  )
}
