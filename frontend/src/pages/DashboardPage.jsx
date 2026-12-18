import {
  Activity,
  ArrowUpRight,
  ScrollText,
  Settings,
  UserCog,
  Users,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { getVisibleNavItems } from '../utils/permissions'

const MODULE_ICONS = {
  customers: Users,
  activities: Activity,
  users: UserCog,
  'audit-logs': ScrollText,
  settings: Settings,
}

export function DashboardPage() {
  const { user } = useAuth()
  const moduleItems = getVisibleNavItems(user?.role).filter(
    (item) => item.key !== 'dashboard'
  )

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Welcome back
        </h2>
        <p className="mt-1 text-sm font-normal text-slate-600">
          Access and manage your CRM operations from a single workspace.
        </p>
      </div>

      <section aria-labelledby="crm-modules-heading" className="space-y-3">
        <h3
          id="crm-modules-heading"
          className="text-[18px] font-semibold text-navy-900"
        >
          Operations
        </h3>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {moduleItems.map((item) => {
            const Icon = MODULE_ICONS[item.key] || Users
            return (
              <Link
                key={item.key}
                to={item.path}
                className="crm-control group flex h-[106px] flex-col justify-between rounded-lg border border-slate-200 bg-white p-4 shadow-2xs transition-colors hover:border-orange-500"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-navy-900/5 text-navy-900 transition-colors group-hover:bg-orange-50 group-hover:text-orange-600">
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </div>
                    <h4 className="truncate text-[15px] font-semibold text-navy-900">
                      {item.label}
                    </h4>
                  </div>
                  <ArrowUpRight
                    className="h-4 w-4 shrink-0 text-slate-400 transition-colors group-hover:text-orange-600"
                    aria-hidden="true"
                  />
                </div>

                <p className="line-clamp-2 text-[13px] font-normal leading-snug text-slate-500">
                  {item.description}
                </p>
              </Link>
            )
          })}
        </div>
      </section>
    </div>
  )
}
