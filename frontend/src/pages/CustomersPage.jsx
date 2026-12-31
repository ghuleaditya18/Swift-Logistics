import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  ChevronLeft,
  ChevronRight,
  Download,
  GitMerge,
  RotateCcw,
  Search,
  Sparkles,
  Upload,
  Users,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Button,
  ErrorMessage,
  Input,
  LoadingIndicator,
  Select,
  StatusBadge,
  Table,
} from '../components/ui'
import { useAuth } from '../hooks/useAuth'
import { useDebounce } from '../hooks/useDebounce'
import { naturalLanguageCustomerSearch } from '../services/aiService'
import { exportCustomersCsv, listCustomers } from '../services/customerService'
import { extractApiError, formatDateTime } from '../utils/formatters'
import { ROLES } from '../utils/permissions'

const STATUS_OPTIONS = [
  { value: 'all', label: 'All Statuses' },
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
  { value: 'blocked', label: 'Blocked' },
]

const PRIORITY_OPTIONS = [
  { value: 'all', label: 'All Priorities' },
  { value: 'vip', label: 'VIP' },
  { value: 'high', label: 'High' },
  { value: 'normal', label: 'Normal' },
  { value: 'low', label: 'Low' },
]

const SORT_FIELD_OPTIONS = [
  { value: 'created_at', label: 'Created Date' },
  { value: 'updated_at', label: 'Updated Date' },
  { value: 'name', label: 'Customer Name' },
  { value: 'company', label: 'Company' },
  { value: 'priority', label: 'Priority' },
  { value: 'status', label: 'Status' },
  { value: 'last_contact_at', label: 'Last Contacted' },
]

const PAGE_SIZE_OPTIONS = [
  { value: '10', label: '10 / page' },
  { value: '20', label: '20 / page' },
  { value: '50', label: '50 / page' },
  { value: '100', label: '100 / page' },
]

function getStatusBadgeVariant(status) {
  if (status === 'active') return 'active'
  if (status === 'blocked') return 'locked'
  return 'inactive'
}

function getPriorityBadgeVariant(priority) {
  if (priority === 'vip') return 'admin'
  if (priority === 'high') return 'manager'
  if (priority === 'normal') return 'agent'
  return 'inactive'
}

function formatLabel(value) {
  if (!value) return '—'
  if (value === 'vip') return 'VIP'
  return value.charAt(0).toUpperCase() + value.slice(1)
}

export function CustomersPage() {
  const { user: currentUser } = useAuth()
  const canImport =
    currentUser?.role === ROLES.ADMIN || currentUser?.role === ROLES.MANAGER

  const [customers, setCustomers] = useState([])
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [totalPages, setTotalPages] = useState(1)
  const [totalCount, setTotalCount] = useState(0)

  const [searchInput, setSearchInput] = useState('')
  const debouncedSearch = useDebounce(searchInput, 300)
  const [statusFilter, setStatusFilter] = useState('all')
  const [priorityFilter, setPriorityFilter] = useState('all')
  const [tagInput, setTagInput] = useState('')
  const debouncedTag = useDebounce(tagInput, 300)
  const [ownerInput, setOwnerInput] = useState('')
  const debouncedOwner = useDebounce(ownerInput, 300)
  const [contactedBefore, setContactedBefore] = useState('')

  const [sortBy, setSortBy] = useState('created_at')
  const [sortOrder, setSortOrder] = useState('desc')

  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [errorMessage, setErrorMessage] = useState(null)

  const [nlQuery, setNlQuery] = useState('')
  const [nlLoading, setNlLoading] = useState(false)
  const [nlNotice, setNlNotice] = useState(null)

  const handleNaturalSearch = async (event) => {
    event.preventDefault()
    if (!nlQuery.trim()) return
    setNlLoading(true)
    setNlNotice(null)
    setErrorMessage(null)
    try {
      const res = await naturalLanguageCustomerSearch({
        query: nlQuery.trim(),
        page: 1,
        pageSize,
      })
      const f = res.filters || {}
      setSearchInput(f.q || '')
      setStatusFilter(f.status || 'all')
      setPriorityFilter(f.priority || 'all')
      setTagInput(f.tag || '')
      setOwnerInput(f.owner || '')
      setContactedBefore(f.contacted_before || '')
      setPage(1)
      applyResult(res.results)
      const activePairs = Object.entries(f)
        .filter(([, v]) => v !== null && v !== undefined && v !== '')
        .map(([k, v]) => `${k}: ${v}`)
      setNlNotice(
        activePairs.length > 0
          ? `Applied AI filters — ${activePairs.join(', ')}${res.is_mock ? ' (Mock)' : ''}`
          : 'No specific filters detected; showing matching customers.'
      )
    } catch (error) {
      setErrorMessage(
        extractApiError(error, 'Unable to run AI natural language search.')
      )
    } finally {
      setNlLoading(false)
    }
  }

  const handleExportCsv = async () => {
    setExporting(true)
    setErrorMessage(null)
    try {
      await exportCustomersCsv({
        q: debouncedSearch,
        status: statusFilter,
        priority: priorityFilter,
        tag: debouncedTag,
        owner: debouncedOwner,
        contactedBefore,
        sortBy,
        sortOrder,
      })
    } catch (error) {
      setErrorMessage(
        extractApiError(error, 'Failed to export customers CSV.')
      )
    } finally {
      setExporting(false)
    }
  }

  const applyResult = (data) => {
    setCustomers(data.items || [])
    setTotalCount(data.total || 0)
    setTotalPages(data.pages || 1)
    setErrorMessage(null)
  }

  const reloadCustomers = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listCustomers({
        q: debouncedSearch,
        status: statusFilter,
        priority: priorityFilter,
        tag: debouncedTag,
        owner: debouncedOwner,
        contactedBefore,
        sortBy,
        sortOrder,
        page,
        pageSize,
      })
      applyResult(data)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load customers.'))
    } finally {
      setLoading(false)
    }
  }, [
    debouncedSearch,
    statusFilter,
    priorityFilter,
    debouncedTag,
    debouncedOwner,
    contactedBefore,
    sortBy,
    sortOrder,
    page,
    pageSize,
  ])

  useEffect(() => {
    const controller = new AbortController()

    listCustomers(
      {
        q: debouncedSearch,
        status: statusFilter,
        priority: priorityFilter,
        tag: debouncedTag,
        owner: debouncedOwner,
        contactedBefore,
        sortBy,
        sortOrder,
        page,
        pageSize,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!controller.signal.aborted) {
          applyResult(data)
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setErrorMessage(extractApiError(error, 'Failed to load customers.'))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [
    debouncedSearch,
    statusFilter,
    priorityFilter,
    debouncedTag,
    debouncedOwner,
    contactedBefore,
    sortBy,
    sortOrder,
    page,
    pageSize,
  ])

  const hasFilters =
    Boolean(searchInput.trim()) ||
    statusFilter !== 'all' ||
    priorityFilter !== 'all' ||
    Boolean(tagInput.trim()) ||
    Boolean(ownerInput.trim()) ||
    Boolean(contactedBefore)

  const handleResetFilters = () => {
    setLoading(true)
    setSearchInput('')
    setStatusFilter('all')
    setPriorityFilter('all')
    setTagInput('')
    setOwnerInput('')
    setContactedBefore('')
    setSortBy('created_at')
    setSortOrder('desc')
    setPage(1)
  }

  const columns = [
    {
      key: 'name',
      label: 'Customer',
      render: (row) => (
        <div className="flex flex-col">
          <Link
            to={`/customers/${row.id}`}
            className="font-medium text-navy-900 hover:text-orange-600 hover:underline"
          >
            {row.name}
          </Link>
          {row.company && (
            <span className="text-xs text-slate-500">{row.company}</span>
          )}
        </div>
      ),
    },
    {
      key: 'phone',
      label: 'Phone',
      render: (row) => (
        <span className="whitespace-nowrap font-mono text-xs text-slate-700">
          {row.phone}
        </span>
      ),
    },
    {
      key: 'email',
      label: 'Email',
      render: (row) => (
        <span className="text-xs text-slate-600">{row.email || '—'}</span>
      ),
    },
    {
      key: 'status',
      label: 'Status',
      render: (row) => (
        <StatusBadge
          variant={getStatusBadgeVariant(row.status)}
          label={formatLabel(row.status)}
        />
      ),
    },
    {
      key: 'priority',
      label: 'Priority',
      render: (row) => (
        <StatusBadge
          variant={getPriorityBadgeVariant(row.priority)}
          label={formatLabel(row.priority)}
        />
      ),
    },
    {
      key: 'owner_email',
      label: 'Owner',
      render: (row) => (
        <span className="text-xs text-slate-600">
          {row.owner_email || 'Unassigned'}
        </span>
      ),
    },
    {
      key: 'tags',
      label: 'Tags',
      render: (row) =>
        row.tags?.length > 0 ? (
          <div className="flex flex-wrap gap-1">
            {row.tags.map((tagName) => (
              <span
                key={tagName}
                className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
              >
                {tagName}
              </span>
            ))}
          </div>
        ) : (
          <span className="text-xs text-slate-400">—</span>
        ),
    },
    {
      key: 'last_contact_at',
      label: 'Last Contacted',
      render: (row) => (
        <span className="whitespace-nowrap text-xs text-slate-600">
          {formatDateTime(row.last_contact_at)}
        </span>
      ),
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Customers
          </h2>
          <p className="mt-1 text-sm font-normal text-slate-600">
            Search, filter, and browse customer accounts across the CRM
            directory.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canImport && (
            <>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={handleExportCsv}
                loading={exporting}
                disabled={exporting}
                className="px-2.5 py-1.5 text-xs"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Export CSV</span>
              </Button>
              <Link to="/customers/duplicates">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="px-2.5 py-1.5 text-xs"
                >
                  <GitMerge className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Duplicates</span>
                </Button>
              </Link>
              <Link to="/customers/import">
                <Button
                  type="button"
                  variant="accent"
                  size="sm"
                  className="px-2.5 py-1.5 text-xs"
                >
                  <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Import CSV</span>
                </Button>
              </Link>
            </>
          )}
          <div className="w-44">
            <Select
              aria-label="Sort customers by"
              name="customer-sort-by"
              value={sortBy}
              options={SORT_FIELD_OPTIONS}
              onChange={(event) => {
                setLoading(true)
                setSortBy(event.target.value)
                setPage(1)
              }}
            />
          </div>
          <Button
            type="button"
            variant="secondary"
            onClick={() => {
              setLoading(true)
              setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'))
              setPage(1)
            }}
            aria-label={
              sortOrder === 'asc' ? 'Sort descending' : 'Sort ascending'
            }
            title={
              sortOrder === 'asc'
                ? 'Sorted ascending (click for descending)'
                : 'Sorted descending (click for ascending)'
            }
          >
            {sortOrder === 'asc' ? (
              <ArrowUpNarrowWide className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ArrowDownWideNarrow className="h-4 w-4" aria-hidden="true" />
            )}
            <span className="hidden sm:inline">
              {sortOrder === 'asc' ? 'Asc' : 'Desc'}
            </span>
          </Button>
        </div>
      </div>

      {errorMessage && (
        <ErrorMessage
          title="Customers Error"
          message={errorMessage}
          onRetry={reloadCustomers}
          onDismiss={() => setErrorMessage(null)}
        />
      )}

      <form
        onSubmit={handleNaturalSearch}
        className="flex flex-col gap-2 rounded-xl border border-slate-200/90 bg-white p-3 shadow-xs sm:flex-row sm:items-end"
      >
        <div className="flex-1">
          <Input
            label="AI Natural Language Search"
            name="customer-nl-search"
            icon={Sparkles}
            placeholder='Try: "VIP customers not contacted for 30 days"'
            value={nlQuery}
            onChange={(event) => setNlQuery(event.target.value)}
          />
        </div>
        <Button
          type="submit"
          variant="accent"
          size="sm"
          loading={nlLoading}
          disabled={!nlQuery.trim() || nlLoading}
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Ask AI</span>
        </Button>
      </form>
      {nlNotice && (
        <div className="rounded-lg border border-orange-200 bg-orange-50/70 px-3.5 py-2 text-xs font-medium text-navy-900">
          {nlNotice}
        </div>
      )}

      <search aria-label="Search and filter customers">
        <div className="grid gap-2.5 rounded-xl border border-slate-200/90 bg-white p-3 shadow-xs sm:grid-cols-2 lg:grid-cols-12 lg:items-end">
          <div className="sm:col-span-2 lg:col-span-4">
            <div className="relative">
              <Input
                label="Global Search"
                name="customer-search"
                type="search"
                placeholder="Search name, phone, email, or company..."
                value={searchInput}
                onChange={(event) => {
                  setSearchInput(event.target.value)
                  setPage(1)
                }}
                inputClassName="pl-9"
              />
              <Search
                className="pointer-events-none absolute left-3 bottom-3 h-4 w-4 text-slate-400"
                aria-hidden="true"
              />
            </div>
          </div>

          <div className="lg:col-span-2">
            <Select
              label="Status"
              name="customer-status-filter"
              value={statusFilter}
              options={STATUS_OPTIONS}
              onChange={(event) => {
                setLoading(true)
                setStatusFilter(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-2">
            <Select
              label="Priority"
              name="customer-priority-filter"
              value={priorityFilter}
              options={PRIORITY_OPTIONS}
              onChange={(event) => {
                setLoading(true)
                setPriorityFilter(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-2">
            <Input
              label="Tag"
              name="customer-tag-filter"
              type="text"
              placeholder="e.g. VIP"
              value={tagInput}
              onChange={(event) => {
                setTagInput(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="lg:col-span-2">
            <Input
              label="Owner"
              name="customer-owner-filter"
              type="text"
              placeholder="Email or ID"
              value={ownerInput}
              onChange={(event) => {
                setOwnerInput(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="sm:col-span-1 lg:col-span-3">
            <Input
              label="Contacted Before"
              name="customer-contacted-before"
              type="date"
              value={contactedBefore}
              onChange={(event) => {
                setLoading(true)
                setContactedBefore(event.target.value)
                setPage(1)
              }}
            />
          </div>

          <div className="flex items-end justify-end gap-2 sm:col-span-1 lg:col-span-9">
            <Button
              type="button"
              variant="secondary"
              onClick={handleResetFilters}
              disabled={!hasFilters && sortBy === 'created_at' && sortOrder === 'desc'}
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              <span>Reset</span>
            </Button>
          </div>
        </div>
      </search>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>
            Showing {customers.length} of {totalCount.toLocaleString()} customer
            {totalCount === 1 ? '' : 's'}
          </span>
          {loading && customers.length > 0 && (
            <LoadingIndicator label="Refreshing..." />
          )}
        </div>

        <Table
          caption="Swift Logistics CRM Customers"
          columns={columns}
          data={customers}
          loading={loading}
          emptyState={
            <div className="mx-auto flex max-w-sm flex-col items-center">
              <div className="flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                <Users className="h-5 w-5" aria-hidden="true" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-navy-900">
                No matching customers found
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                {hasFilters
                  ? 'Try adjusting your search query or filters.'
                  : 'No customer records are available yet.'}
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

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
          <div className="flex items-center gap-3">
            <span className="text-slate-600">
              Page <strong className="text-navy-900">{page}</strong> of{' '}
              <strong className="text-navy-900">{totalPages}</strong>
            </span>
            <div className="w-32">
              <Select
                aria-label="Customers per page"
                name="customer-page-size"
                value={String(pageSize)}
                options={PAGE_SIZE_OPTIONS}
                onChange={(event) => {
                  setLoading(true)
                  setPageSize(Number(event.target.value))
                  setPage(1)
                }}
              />
            </div>
          </div>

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
      </div>
    </div>
  )
}
