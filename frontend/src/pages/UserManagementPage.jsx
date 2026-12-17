import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  LockOpen,
  Pencil,
  Power,
  UserPlus,
  Users,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import {
  Button,
  Card,
  ConfirmDialog,
  ErrorMessage,
  LoadingIndicator,
  StatusBadge,
  Table,
} from '../components/ui'
import { UserFilters } from '../components/users/UserFilters'
import { UserFormModal } from '../components/users/UserFormModal'
import { useAuth } from '../hooks/useAuth'
import { useDebounce } from '../hooks/useDebounce'
import {
  createUser,
  listUsers,
  updateUser,
  updateUserStatus,
} from '../services/userService'
import {
  extractApiError,
  formatDateTime,
  formatRole,
  isUserLocked,
} from '../utils/formatters'

const PAGE_SIZE = 10

export function UserManagementPage() {
  const { user: currentUser } = useAuth()

  const [users, setUsers] = useState([])
  const [summary, setSummary] = useState({
    total_users: 0,
    active_users: 0,
    inactive_users: 0,
    admin_count: 0,
    locked_users: 0,
  })
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [totalCount, setTotalCount] = useState(0)

  const [searchInput, setSearchInput] = useState('')
  const debouncedSearch = useDebounce(searchInput, 300)
  const [roleFilter, setRoleFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')

  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)

  const [formModalOpen, setFormModalOpen] = useState(false)
  const [editingUser, setEditingUser] = useState(null)

  const [confirmTarget, setConfirmTarget] = useState(null)
  const [statusUpdating, setStatusUpdating] = useState(false)

  const applyUserListResult = (data) => {
    setUsers(data.items || [])
    setTotalCount(data.total || 0)
    setTotalPages(data.total_pages || 1)
    if (data.summary) {
      setSummary(data.summary)
    }
    setErrorMessage(null)
  }

  const reloadUsers = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listUsers({
        search: debouncedSearch,
        role: roleFilter,
        status: statusFilter,
        page,
        pageSize: PAGE_SIZE,
      })
      applyUserListResult(data)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load users.'))
    } finally {
      setLoading(false)
    }
  }, [debouncedSearch, roleFilter, statusFilter, page])

  useEffect(() => {
    const controller = new AbortController()

    listUsers(
      {
        search: debouncedSearch,
        role: roleFilter,
        status: statusFilter,
        page,
        pageSize: PAGE_SIZE,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!controller.signal.aborted) {
          applyUserListResult(data)
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted && error.code !== 'ERR_CANCELED') {
          setErrorMessage(extractApiError(error, 'Failed to load users.'))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [debouncedSearch, roleFilter, statusFilter, page])

  const handleOpenCreate = () => {
    setEditingUser(null)
    setFormModalOpen(true)
  }

  const handleOpenEdit = (targetUser) => {
    setEditingUser(targetUser)
    setFormModalOpen(true)
  }

  const handleSaveUser = async (payload) => {
    if (editingUser) {
      const updated = await updateUser(editingUser.id, payload)
      setSuccessMessage(`Updated user ${updated.email}.`)
    } else {
      const created = await createUser(payload)
      setSuccessMessage(`Created user ${created.email}.`)
    }
    await reloadUsers()
  }

  const handleConfirmStatusToggle = async () => {
    if (!confirmTarget) return

    setStatusUpdating(true)
    setErrorMessage(null)
    const nextActiveState = !confirmTarget.is_active

    try {
      const updated = await updateUserStatus(confirmTarget.id, nextActiveState)
      setSuccessMessage(
        `${updated.email} has been ${
          updated.is_active ? 'activated' : 'deactivated'
        }.`
      )
      setConfirmTarget(null)
      await reloadUsers()
    } catch (error) {
      setErrorMessage(
        extractApiError(error, 'Unable to update user account status.')
      )
      setConfirmTarget(null)
    } finally {
      setStatusUpdating(false)
    }
  }

  const handleUnlockUser = async (targetUser) => {
    setErrorMessage(null)
    try {
      const updated = await updateUser(targetUser.id, { unlock_account: true })
      setSuccessMessage(`Unlocked account for ${updated.email}.`)
      await reloadUsers()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to unlock user account.'))
    }
  }

  const handleResetFilters = () => {
    setLoading(true)
    setSearchInput('')
    setRoleFilter('all')
    setStatusFilter('all')
    setPage(1)
  }

  const columns = [
    {
      key: 'email',
      label: 'User Email',
      render: (row) => {
        const isSelf = currentUser?.id === row.id
        return (
          <div className="flex flex-col">
            <span className="font-medium text-navy-900">
              {row.email}
              {isSelf && (
                <span className="ml-2 rounded bg-orange-100 px-1.5 py-0.5 text-[11px] font-semibold text-orange-700">
                  You
                </span>
              )}
            </span>
            <span className="text-xs text-slate-500">
              Added {formatDateTime(row.created_at)}
            </span>
          </div>
        )
      },
    },
    {
      key: 'role',
      label: 'Role',
      render: (row) => (
        <StatusBadge variant={row.role} label={formatRole(row.role)} />
      ),
    },
    {
      key: 'status',
      label: 'Account Status',
      render: (row) => {
        const locked = isUserLocked(row)
        return (
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge
              variant={row.is_active ? 'active' : 'inactive'}
              label={row.is_active ? 'Active' : 'Inactive'}
            />
            {locked && <StatusBadge variant="locked" label="Locked" />}
          </div>
        )
      },
    },
    {
      key: 'updated_at',
      label: 'Last Updated',
      render: (row) => (
        <span className="text-xs text-slate-600 whitespace-nowrap">
          {formatDateTime(row.updated_at)}
        </span>
      ),
    },
    {
      key: 'actions',
      label: 'Actions',
      headerClassName: 'text-right',
      cellClassName: 'text-right',
      render: (row) => {
        const isSelf = currentUser?.id === row.id
        const locked = isUserLocked(row)

        return (
          <div className="flex items-center justify-end gap-2">
            {locked && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => handleUnlockUser(row)}
                title={`Unlock ${row.email}`}
              >
                <LockOpen className="h-3.5 w-3.5 text-orange-600" aria-hidden="true" />
                <span>Unlock</span>
              </Button>
            )}

            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => handleOpenEdit(row)}
              aria-label={`Edit ${row.email}`}
            >
              <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Edit</span>
            </Button>

            <Button
              type="button"
              size="sm"
              variant={row.is_active ? 'ghost' : 'accent'}
              disabled={isSelf}
              title={
                isSelf
                  ? 'You cannot deactivate your own account'
                  : row.is_active
                    ? `Deactivate ${row.email}`
                    : `Activate ${row.email}`
              }
              onClick={() => setConfirmTarget(row)}
              className={
                row.is_active
                  ? 'text-red-600 hover:bg-red-50 hover:text-red-700'
                  : ''
              }
            >
              <Power className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{row.is_active ? 'Deactivate' : 'Activate'}</span>
            </Button>
          </div>
        )
      },
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            User Management
          </h2>
          <p className="mt-1 text-sm font-normal text-slate-600">
            Provision accounts, assign CRM roles, and control active access.
          </p>
        </div>

        <Button type="button" variant="accent" onClick={handleOpenCreate}>
          <UserPlus className="h-4 w-4" aria-hidden="true" />
          <span>Add User</span>
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card padding="p-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Total Users
          </p>
          <p className="mt-1 text-2xl font-bold text-navy-900">
            {summary.total_users}
          </p>
        </Card>
        <Card padding="p-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Active Accounts
          </p>
          <p className="mt-1 text-2xl font-bold text-emerald-700">
            {summary.active_users}
          </p>
        </Card>
        <Card padding="p-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Inactive Accounts
          </p>
          <p className="mt-1 text-2xl font-bold text-slate-700">
            {summary.inactive_users}
          </p>
        </Card>
        <Card padding="p-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Active Admins
          </p>
          <p className="mt-1 text-2xl font-bold text-orange-600">
            {summary.admin_count}
          </p>
        </Card>
      </div>

      {successMessage && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2
              className="h-4 w-4 text-emerald-600 shrink-0"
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

      {errorMessage && (
        <ErrorMessage
          title="User Management Error"
          message={errorMessage}
          onRetry={reloadUsers}
          onDismiss={() => setErrorMessage(null)}
        />
      )}

      <UserFilters
        search={searchInput}
        onSearchChange={(value) => {
          setSearchInput(value)
          setPage(1)
        }}
        roleFilter={roleFilter}
        onRoleFilterChange={(value) => {
          setRoleFilter(value)
          setPage(1)
        }}
        statusFilter={statusFilter}
        onStatusFilterChange={(value) => {
          setStatusFilter(value)
          setPage(1)
        }}
        onReset={handleResetFilters}
      />

      <div className="space-y-3">
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>
            Showing {users.length} of {totalCount} matching user
            {totalCount === 1 ? '' : 's'}
          </span>
          {loading && users.length > 0 && (
            <LoadingIndicator label="Refreshing..." />
          )}
        </div>

        <Table
          caption="Swift Logistics CRM Users"
          columns={columns}
          data={users}
          loading={loading}
          emptyState={
            <div className="mx-auto flex max-w-sm flex-col items-center">
              <div className="flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                <Users className="h-5 w-5" aria-hidden="true" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-navy-900">
                No matching users found
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Try adjusting your search query or role and status filters.
              </p>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={handleResetFilters}
                className="mt-4"
              >
                Reset Filters
              </Button>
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

      <UserFormModal
        isOpen={formModalOpen}
        user={editingUser}
        currentUserId={currentUser?.id}
        onClose={() => {
          setFormModalOpen(false)
          setEditingUser(null)
        }}
        onSubmit={handleSaveUser}
      />

      <ConfirmDialog
        isOpen={Boolean(confirmTarget)}
        onClose={() => setConfirmTarget(null)}
        onConfirm={handleConfirmStatusToggle}
        loading={statusUpdating}
        variant={confirmTarget?.is_active ? 'danger' : 'warning'}
        title={
          confirmTarget?.is_active
            ? 'Deactivate User Account?'
            : 'Activate User Account?'
        }
        message={
          confirmTarget?.is_active
            ? `Deactivating ${confirmTarget?.email} will immediately block sign-in and revoke active refresh tokens.`
            : `Reactivating ${confirmTarget?.email} will restore their ability to sign in with their assigned role.`
        }
        confirmLabel={confirmTarget?.is_active ? 'Deactivate' : 'Activate'}
      />
    </div>
  )
}
