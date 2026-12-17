import { RotateCcw, Search } from 'lucide-react'
import { Button, Input, Select } from '../ui'
import { ROLES } from '../../utils/permissions'

const ROLE_FILTER_OPTIONS = [
  { value: 'all', label: 'All Roles' },
  { value: ROLES.ADMIN, label: 'Administrator' },
  { value: ROLES.MANAGER, label: 'Manager' },
  { value: ROLES.AGENT, label: 'Agent' },
]

const STATUS_FILTER_OPTIONS = [
  { value: 'all', label: 'All Statuses' },
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
]

export function UserFilters({
  search,
  onSearchChange,
  roleFilter,
  onRoleFilterChange,
  statusFilter,
  onStatusFilterChange,
  onReset,
}) {
  const hasFilters =
    Boolean(search.trim()) || roleFilter !== 'all' || statusFilter !== 'all'

  return (
    <search aria-label="Filter users">
      <div className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-12 lg:items-end">
        <div className="sm:col-span-2 lg:col-span-5">
          <div className="relative">
            <Input
              label="Search by Email"
              name="user-search"
              type="search"
              placeholder="Search user email..."
              value={search}
              onChange={(event) => onSearchChange(event.target.value)}
              inputClassName="pl-9"
            />
            <Search
              className="pointer-events-none absolute left-3 bottom-3 h-4 w-4 text-slate-400"
              aria-hidden="true"
            />
          </div>
        </div>

        <div className="lg:col-span-3">
          <Select
            label="Role"
            name="role-filter"
            value={roleFilter}
            onChange={(event) => onRoleFilterChange(event.target.value)}
            options={ROLE_FILTER_OPTIONS}
          />
        </div>

        <div className="lg:col-span-3">
          <Select
            label="Status"
            name="status-filter"
            value={statusFilter}
            onChange={(event) => onStatusFilterChange(event.target.value)}
            options={STATUS_FILTER_OPTIONS}
          />
        </div>

        <div className="flex lg:col-span-1 lg:justify-end">
          <Button
            type="button"
            variant="secondary"
            size="md"
            onClick={onReset}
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
  )
}
