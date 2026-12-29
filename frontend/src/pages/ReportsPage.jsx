import { Download, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button, ErrorMessage, LoadingIndicator } from '../components/ui'
import { exportReportsCsv, getReportsSummary } from '../services/reportService'
import { extractApiError } from '../utils/formatters'

export function ReportsPage() {
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [errorMessage, setErrorMessage] = useState(null)

  const loadSummary = () => {
    setLoading(true)
    setErrorMessage(null)
    getReportsSummary()
      .then((data) => {
        setSummary(data)
        setLoading(false)
      })
      .catch((error) => {
        setErrorMessage(extractApiError(error, 'Failed to load reports.'))
        setLoading(false)
      })
  }

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    getReportsSummary({ signal: controller.signal })
      .then((data) => {
        if (!active) return
        setSummary(data)
        setLoading(false)
      })
      .catch((error) => {
        if (!active || error?.name === 'CanceledError') return
        setErrorMessage(extractApiError(error, 'Failed to load reports.'))
        setLoading(false)
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [])

  const handleExport = async () => {
    setExporting(true)
    try {
      await exportReportsCsv()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to export CSV.'))
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Reports
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">
            Consolidated CRM KPIs, SLA compliance, and CSV export.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={loadSummary}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Button
            type="button"
            variant="accent"
            size="sm"
            loading={exporting}
            onClick={handleExport}
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Export CSV</span>
          </Button>
        </div>
      </div>

      {errorMessage && <ErrorMessage title="Error" message={errorMessage} />}

      {loading || !summary ? (
        <LoadingIndicator label="Loading reports..." />
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="crm-glass-card rounded-xl p-5">
            <h3 className="text-sm font-semibold text-navy-900">Customers</h3>
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Total</dt>
                <dd className="font-semibold text-navy-900">
                  {summary.customers.total.toLocaleString()}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Active</dt>
                <dd>{summary.customers.active.toLocaleString()}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Opted Out</dt>
                <dd>{summary.customers.opted_out.toLocaleString()}</dd>
              </div>
            </dl>
          </div>

          <div className="crm-glass-card rounded-xl p-5">
            <h3 className="text-sm font-semibold text-navy-900">Leads</h3>
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Total Leads</dt>
                <dd className="font-semibold text-navy-900">
                  {summary.leads.total}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Win Rate</dt>
                <dd className="font-semibold text-emerald-700">
                  {summary.leads.win_rate_percent}%
                </dd>
              </div>
            </dl>
          </div>

          <div className="crm-glass-card rounded-xl p-5">
            <h3 className="text-sm font-semibold text-navy-900">Follow-ups</h3>
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Total</dt>
                <dd>{summary.follow_ups.total}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Completed</dt>
                <dd>{summary.follow_ups.completed}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Completion Rate</dt>
                <dd className="font-semibold text-navy-900">
                  {summary.follow_ups.completion_rate_percent}%
                </dd>
              </div>
            </dl>
          </div>

          <div className="crm-glass-card rounded-xl p-5">
            <h3 className="text-sm font-semibold text-navy-900">
              Complaints &amp; SLA
            </h3>
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Total</dt>
                <dd>{summary.complaints.total}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Open</dt>
                <dd>{summary.complaints.open}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">SLA Breached</dt>
                <dd className="font-semibold text-rose-600">
                  {summary.complaints.breached}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">SLA Compliance</dt>
                <dd className="font-semibold text-emerald-700">
                  {summary.complaints.sla_compliance_percent}%
                </dd>
              </div>
            </dl>
          </div>

          <div className="crm-glass-card rounded-xl p-5">
            <h3 className="text-sm font-semibold text-navy-900">Campaigns</h3>
            <dl className="mt-3 space-y-1.5 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Outbox Messages</dt>
                <dd className="font-semibold text-navy-900">
                  {summary.campaigns.total_outbox_messages}
                </dd>
              </div>
            </dl>
          </div>
        </div>
      )}
    </div>
  )
}
