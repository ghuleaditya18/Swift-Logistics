import {
  AlertCircle,
  ArrowUpRight,
  CalendarClock,
  CalendarCheck2,
  CheckCircle2,
  Clock,
  Kanban,
  TrendingUp,
  Users,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { listAuditLogs } from '../services/auditService'
import { listCustomers } from '../services/customerService'
import { listFollowUps } from '../services/followUpService'
import { listLeads } from '../services/leadService'
import { formatDateTime } from '../utils/formatters'
import { ROLES } from '../utils/permissions'

const LEAD_STAGES = [
  { key: 'new', label: 'New', barClass: 'bg-slate-400' },
  { key: 'contacted', label: 'Contacted', barClass: 'bg-navy-700' },
  { key: 'qualified', label: 'Qualified', barClass: 'bg-navy-900' },
  { key: 'proposal', label: 'Proposal', barClass: 'bg-orange-500' },
  { key: 'won', label: 'Won', barClass: 'bg-emerald-500' },
  { key: 'lost', label: 'Lost', barClass: 'bg-rose-400' },
]

const OPEN_STAGE_KEYS = new Set(['new', 'contacted', 'qualified', 'proposal'])

function formatCurrency(value) {
  const num = Number(value || 0)
  if (Number.isNaN(num)) return '₹0'
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(num)
}

function formatActionLabel(action) {
  if (!action) return 'Activity'
  return action
    .replace(/\./g, ' · ')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

function WidgetSkeleton({ lines = 3 }) {
  return (
    <div className="animate-pulse space-y-2.5">
      {Array.from({ length: lines }).map((_, idx) => (
        <div key={idx} className="h-4 rounded bg-slate-200/80" />
      ))}
    </div>
  )
}

export function DashboardPage() {
  const { user } = useAuth()
  const canViewAudit =
    user?.role === ROLES.ADMIN || user?.role === ROLES.MANAGER

  const [loading, setLoading] = useState(true)
  const [customerCount, setCustomerCount] = useState(null)
  const [leadStats, setLeadStats] = useState(null)
  const [followUpStats, setFollowUpStats] = useState(null)
  const [recentActivity, setRecentActivity] = useState(null)
  const [errors, setErrors] = useState({})

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    const opts = { signal: controller.signal }

    async function loadDashboard() {
      const nextErrors = {}

      const tasks = [
        listCustomers({ page: 1, pageSize: 1 }, opts),
        listLeads({ page: 1, pageSize: 100 }, opts),
        listFollowUps({ view: 'overdue', page: 1, pageSize: 1 }, opts),
        listFollowUps({ view: 'today', page: 1, pageSize: 1 }, opts),
        listFollowUps({ view: 'upcoming', page: 1, pageSize: 1 }, opts),
        listFollowUps({ view: 'completed', page: 1, pageSize: 1 }, opts),
        canViewAudit
          ? listAuditLogs({ page: 1, pageSize: 5 }, opts)
          : Promise.resolve(null),
      ]

      const results = await Promise.allSettled(tasks)
      if (!active) return

      const [
        custRes,
        leadRes,
        fuOverdue,
        fuToday,
        fuUpcoming,
        fuCompleted,
        auditRes,
      ] = results

      if (custRes.status === 'fulfilled') {
        setCustomerCount(custRes.value?.total ?? 0)
      } else {
        nextErrors.customers = true
      }

      if (leadRes.status === 'fulfilled') {
        const items = leadRes.value?.items || []
        const byStage = {
          new: 0,
          contacted: 0,
          qualified: 0,
          proposal: 0,
          won: 0,
          lost: 0,
        }
        let openLeads = 0
        let openExpectedValue = 0
        let proposalValue = 0

        for (const lead of items) {
          if (byStage[lead.stage] !== undefined) {
            byStage[lead.stage] += 1
          }
          if (OPEN_STAGE_KEYS.has(lead.stage)) {
            openLeads += 1
            openExpectedValue += Number(lead.expected_value || 0)
          }
          if (lead.stage === 'proposal' || lead.stage === 'won') {
            proposalValue += Number(lead.proposal_amount || 0)
          }
        }

        const totalLeads = leadRes.value?.total ?? items.length
        const closedCount = byStage.won + byStage.lost
        const winRate =
          closedCount > 0 ? Math.round((byStage.won / closedCount) * 100) : 0

        setLeadStats({
          total: totalLeads,
          openLeads,
          byStage,
          openExpectedValue,
          proposalValue,
          winRate,
        })
      } else {
        nextErrors.leads = true
      }

      if (
        fuOverdue.status === 'fulfilled' &&
        fuToday.status === 'fulfilled' &&
        fuUpcoming.status === 'fulfilled' &&
        fuCompleted.status === 'fulfilled'
      ) {
        setFollowUpStats({
          overdue: fuOverdue.value?.total ?? 0,
          today: fuToday.value?.total ?? 0,
          upcoming: fuUpcoming.value?.total ?? 0,
          completed: fuCompleted.value?.total ?? 0,
        })
      } else {
        nextErrors.followUps = true
      }

      if (canViewAudit) {
        if (auditRes.status === 'fulfilled') {
          setRecentActivity(auditRes.value?.items || [])
        } else {
          nextErrors.audit = true
        }
      }

      setErrors(nextErrors)
      setLoading(false)
    }

    loadDashboard().catch(() => {
      if (active) setLoading(false)
    })

    return () => {
      active = false
      controller.abort()
    }
  }, [canViewAudit])

  const maxStageCount = leadStats
    ? Math.max(1, ...Object.values(leadStats.byStage))
    : 1

  const kpiCards = [
    {
      key: 'customers',
      label: 'Total Customers',
      value: errors.customers ? '—' : customerCount,
      icon: Users,
      iconBg: 'bg-navy-900/5 text-navy-900',
      to: '/customers',
    },
    {
      key: 'open-leads',
      label: 'Open Leads',
      value: errors.leads ? '—' : leadStats?.openLeads,
      icon: Kanban,
      iconBg: 'bg-orange-50 text-orange-600',
      to: '/leads',
    },
    {
      key: 'overdue',
      label: 'Overdue Follow-ups',
      value: errors.followUps ? '—' : followUpStats?.overdue,
      icon: AlertCircle,
      iconBg: 'bg-rose-50 text-rose-600',
      to: '/follow-ups',
    },
    {
      key: 'today',
      label: 'Due Today',
      value: errors.followUps ? '—' : followUpStats?.today,
      icon: CalendarCheck2,
      iconBg: 'bg-emerald-50 text-emerald-600',
      to: '/follow-ups',
    },
  ]

  const followUpRows = followUpStats
    ? [
        {
          key: 'overdue',
          label: 'Overdue',
          count: followUpStats.overdue,
          icon: AlertCircle,
          color: 'text-rose-600',
          bar: 'bg-rose-500',
        },
        {
          key: 'today',
          label: 'Due Today',
          count: followUpStats.today,
          icon: Clock,
          color: 'text-orange-600',
          bar: 'bg-orange-500',
        },
        {
          key: 'upcoming',
          label: 'Upcoming',
          count: followUpStats.upcoming,
          icon: CalendarClock,
          color: 'text-navy-900',
          bar: 'bg-navy-700',
        },
        {
          key: 'completed',
          label: 'Completed',
          count: followUpStats.completed,
          icon: CheckCircle2,
          color: 'text-emerald-600',
          bar: 'bg-emerald-500',
        },
      ]
    : []

  const totalFollowUps = followUpRows.reduce((sum, r) => sum + r.count, 0) || 1

  return (
    <div className="space-y-6">
      {/* Heading */}
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Welcome to Dashboard
        </h2>
        <p className="mt-1 text-sm text-slate-600">
          Real-time overview of your customers, lead pipeline, and follow-ups.
        </p>
      </div>

      {/* KPI Row */}
      <section
        aria-label="Key metrics"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        {kpiCards.map((card) => {
          const Icon = card.icon
          return (
            <Link
              key={card.key}
              to={card.to}
              className="crm-glass-card group flex items-center justify-between rounded-xl p-4"
            >
              <div className="min-w-0">
                <p className="text-xs font-medium text-slate-500">
                  {card.label}
                </p>
                <p className="mt-1.5 text-2xl font-bold tracking-tight text-navy-900">
                  {loading ? (
                    <span className="inline-block h-7 w-14 animate-pulse rounded bg-slate-200" />
                  ) : (
                    (card.value ?? 0).toLocaleString()
                  )}
                </p>
              </div>
              <div
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg transition-transform duration-150 group-hover:scale-105 ${card.iconBg}`}
              >
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
            </Link>
          )
        })}
      </section>

      {/* Analytics Row: Lead Pipeline + Sales Overview */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Lead Pipeline Chart */}
        <div className="crm-glass-card rounded-xl p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                Lead Pipeline
              </h3>
              <p className="text-xs text-slate-500">
                Leads grouped by current stage
              </p>
            </div>
            <Link
              to="/leads"
              className="inline-flex items-center gap-1 text-xs font-medium text-orange-600 hover:text-orange-700"
            >
              <span>View Board</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>

          {loading ? (
            <WidgetSkeleton lines={5} />
          ) : errors.leads ? (
            <p className="text-sm text-rose-600">
              Unable to load lead pipeline data.
            </p>
          ) : leadStats?.total === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No leads recorded yet.
            </p>
          ) : (
            <div className="space-y-3">
              {LEAD_STAGES.map((stage) => {
                const count = leadStats?.byStage?.[stage.key] ?? 0
                const widthPct = Math.round((count / maxStageCount) * 100)
                return (
                  <div
                    key={stage.key}
                    className="grid grid-cols-[90px_1fr_36px] items-center gap-3 text-sm"
                  >
                    <span className="font-medium text-slate-700">
                      {stage.label}
                    </span>
                    <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${stage.barClass}`}
                        style={{ width: `${count > 0 ? Math.max(widthPct, 4) : 0}%` }}
                      />
                    </div>
                    <span className="text-right font-semibold text-navy-900">
                      {count}
                    </span>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Sales Overview */}
        <div className="crm-glass-card rounded-xl p-5">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                Sales Overview
              </h3>
              <p className="text-xs text-slate-500">
                Actual lead values recorded
              </p>
            </div>
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-orange-50 text-orange-600">
              <TrendingUp className="h-4 w-4" aria-hidden="true" />
            </div>
          </div>

          {loading ? (
            <WidgetSkeleton lines={4} />
          ) : errors.leads ? (
            <p className="text-sm text-rose-600">
              Unable to load sales overview.
            </p>
          ) : (
            <div className="space-y-4">
              <div className="rounded-lg bg-slate-50 p-3.5">
                <p className="text-xs font-medium text-slate-500">
                  Open Pipeline Expected Value
                </p>
                <p className="mt-1 text-xl font-bold text-navy-900">
                  {formatCurrency(leadStats?.openExpectedValue)}
                </p>
              </div>

              <div className="rounded-lg bg-orange-50/70 p-3.5">
                <p className="text-xs font-medium text-orange-700">
                  Proposal &amp; Won Amount
                </p>
                <p className="mt-1 text-xl font-bold text-navy-900">
                  {formatCurrency(leadStats?.proposalValue)}
                </p>
              </div>

              <div className="flex items-center justify-between border-t border-slate-100 pt-3 text-sm">
                <span className="text-slate-600">Win Rate (Won / Closed)</span>
                <span className="font-semibold text-emerald-700">
                  {leadStats?.winRate ?? 0}%
                </span>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Follow-up Overview & Recent Activity */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Follow-up Overview */}
        <div className="crm-glass-card rounded-xl p-5">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                Follow-up Overview
              </h3>
              <p className="text-xs text-slate-500">
                Schedule breakdown by status
              </p>
            </div>
            <Link
              to="/follow-ups"
              className="inline-flex items-center gap-1 text-xs font-medium text-orange-600 hover:text-orange-700"
            >
              <span>Manage</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>

          {loading ? (
            <WidgetSkeleton lines={4} />
          ) : errors.followUps ? (
            <p className="text-sm text-rose-600">
              Unable to load follow-up summary.
            </p>
          ) : (
            <div className="space-y-3">
              {followUpRows.map((row) => {
                const Icon = row.icon
                const pct = Math.round((row.count / totalFollowUps) * 100)
                return (
                  <div key={row.key} className="space-y-1">
                    <div className="flex items-center justify-between text-sm">
                      <span className="inline-flex items-center gap-2 font-medium text-slate-700">
                        <Icon
                          className={`h-4 w-4 ${row.color}`}
                          aria-hidden="true"
                        />
                        {row.label}
                      </span>
                      <span className="font-semibold text-navy-900">
                        {row.count}
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${row.bar}`}
                        style={{ width: `${row.count > 0 ? Math.max(pct, 4) : 0}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Recent CRM Activity (Admin & Manager only) */}
        <div className="crm-glass-card rounded-xl p-5">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-navy-900">
                Recent CRM Activity
              </h3>
              <p className="text-xs text-slate-500">
                Latest team audit events
              </p>
            </div>
            {canViewAudit && (
              <Link
                to="/audit-logs"
                className="inline-flex items-center gap-1 text-xs font-medium text-orange-600 hover:text-orange-700"
              >
                <span>View All</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            )}
          </div>

          {!canViewAudit ? (
            <p className="py-6 text-center text-sm text-slate-500">
              Team audit activity is available to Managers and Administrators.
            </p>
          ) : loading ? (
            <WidgetSkeleton lines={5} />
          ) : errors.audit ? (
            <p className="text-sm text-rose-600">
              Unable to load recent activity.
            </p>
          ) : !recentActivity || recentActivity.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No recent activity recorded.
            </p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {recentActivity.map((event) => (
                <li
                  key={event.id}
                  className="flex items-start justify-between gap-3 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-navy-900">
                      {formatActionLabel(event.action)}
                    </p>
                    <p className="truncate text-xs text-slate-500">
                      {event.user_email || 'System'}
                    </p>
                  </div>
                  <span className="shrink-0 text-[11px] text-slate-400">
                    {formatDateTime(event.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  )
}
