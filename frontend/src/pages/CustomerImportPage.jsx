import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Play,
  Upload,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Button,
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorMessage,
  LoadingIndicator,
  Select,
  StatusBadge,
  Table,
} from '../components/ui'
import {
  downloadImportErrorCsv,
  getCustomerImport,
  listCustomerImports,
  previewCustomerImport,
  startCustomerImport,
} from '../services/customerService'
import { extractApiError, formatDateTime } from '../utils/formatters'

const FIELD_LABELS = {
  name: 'Customer Name (required)',
  phone: 'Phone Number (required)',
  email: 'Email Address',
  company: 'Company',
  source: 'Source',
  status: 'Status',
  priority: 'Priority',
  opted_out: 'Opted Out',
}

function getJobStatusVariant(status) {
  if (status === 'completed') return 'active'
  if (status === 'completed_with_errors') return 'manager'
  if (status === 'failed') return 'locked'
  if (status === 'processing') return 'agent'
  return 'inactive'
}

export function CustomerImportPage() {
  const [selectedFile, setSelectedFile] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [preview, setPreview] = useState(null)
  const [mapping, setMapping] = useState({})
  const [starting, setStarting] = useState(false)
  const [activeJob, setActiveJob] = useState(null)
  const [errorMessage, setErrorMessage] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)

  const [jobs, setJobs] = useState([])
  const [jobsLoading, setJobsLoading] = useState(true)

  const loadJobs = useCallback(async () => {
    setJobsLoading(true)
    try {
      const data = await listCustomerImports({ page: 1, pageSize: 10 })
      setJobs(data.items || [])
    } catch {
      // Ignore secondary history fetch errors silently
    } finally {
      setJobsLoading(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    listCustomerImports({ page: 1, pageSize: 10 }, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) {
          setJobs(data.items || [])
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!controller.signal.aborted) {
          setJobsLoading(false)
        }
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!activeJob || activeJob.status !== 'processing') return undefined
    const timer = window.setInterval(async () => {
      try {
        const latest = await getCustomerImport(activeJob.id)
        setActiveJob(latest)
        if (latest.status !== 'processing') {
          loadJobs()
        }
      } catch {
        window.clearInterval(timer)
      }
    }, 1500)
    return () => window.clearInterval(timer)
  }, [activeJob, loadJobs])

  const handleUploadPreview = async () => {
    if (!selectedFile) {
      setErrorMessage('Please choose a CSV file first.')
      return
    }
    setUploading(true)
    setErrorMessage(null)
    setSuccessMessage(null)
    setActiveJob(null)
    try {
      const data = await previewCustomerImport(selectedFile)
      setPreview(data)
      setMapping(data.suggested_mapping || {})
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to preview CSV file.'))
    } finally {
      setUploading(false)
    }
  }

  const handleStartImport = async () => {
    if (!preview) return
    if (!mapping.name || !mapping.phone) {
      setErrorMessage('Please map both Name and Phone columns before importing.')
      return
    }
    setStarting(true)
    setErrorMessage(null)
    setSuccessMessage(null)
    try {
      const job = await startCustomerImport(preview.import_id, mapping)
      setActiveJob(job)
      setSuccessMessage('Import started in the background.')
      await loadJobs()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to start import.'))
    } finally {
      setStarting(false)
    }
  }

  const handleDownloadErrors = async (importId) => {
    try {
      await downloadImportErrorCsv(importId)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to download error CSV.'))
    }
  }

  const progressPct =
    activeJob && activeJob.total_rows > 0
      ? Math.round((activeJob.processed_rows / activeJob.total_rows) * 100)
      : 0

  const headerOptions = [
    { value: '', label: '— Do not map —' },
    ...(preview?.headers || []).map((h) => ({ value: h, label: h })),
  ]

  const previewErrorByRow = new Map(
    (preview?.row_errors || []).map((item) => [item.row_number, item.error])
  )

  const jobColumns = [
    {
      key: 'file_name',
      label: 'File Name',
      render: (row) => (
        <span className="font-medium text-navy-900">{row.file_name}</span>
      ),
    },
    {
      key: 'status',
      label: 'Status',
      render: (row) => (
        <StatusBadge
          variant={getJobStatusVariant(row.status)}
          label={row.status.replace(/_/g, ' ')}
        />
      ),
    },
    {
      key: 'counts',
      label: 'Processed / Success / Failed',
      render: (row) => (
        <span className="text-xs text-slate-700">
          {row.processed_rows} /{' '}
          <strong className="text-emerald-700">{row.success_rows}</strong> /{' '}
          <strong className="text-red-600">{row.failed_rows}</strong>
        </span>
      ),
    },
    {
      key: 'created_at',
      label: 'Started',
      render: (row) => (
        <span className="text-xs text-slate-600 whitespace-nowrap">
          {formatDateTime(row.created_at)}
        </span>
      ),
    },
    {
      key: 'actions',
      label: 'Errors',
      headerClassName: 'text-right',
      cellClassName: 'text-right',
      render: (row) =>
        row.error_file_available ? (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            onClick={() => handleDownloadErrors(row.id)}
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Download CSV</span>
          </Button>
        ) : (
          <span className="text-xs text-slate-400">None</span>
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
            Import Customers
          </h2>
          <p className="mt-1 text-sm font-normal text-slate-600">
            Upload a CSV file (up to 10,000 rows), map columns, preview
            validation results, and run imports in the background.
          </p>
        </div>
      </div>

      {errorMessage && (
        <ErrorMessage
          title="Import Error"
          message={errorMessage}
          onDismiss={() => setErrorMessage(null)}
        />
      )}

      {successMessage && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800"
        >
          <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />
          <span>{successMessage}</span>
        </div>
      )}

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <FileSpreadsheet
              className="h-4 w-4 text-orange-600"
              aria-hidden="true"
            />
            <div>
              <CardTitle>1. Upload CSV File</CardTitle>
              <CardDescription>
                UTF-8 encoded CSV files up to 10,000 customer rows.
              </CardDescription>
            </div>
          </div>
        </CardHeader>

        <div className="flex flex-wrap items-center gap-3">
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => {
              setSelectedFile(event.target.files?.[0] || null)
              setErrorMessage(null)
            }}
            className="text-sm text-slate-700 file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-white file:px-3 file:py-2 file:text-xs file:font-medium file:text-navy-900 hover:file:bg-slate-50"
          />
          <Button
            type="button"
            variant="primary"
            loading={uploading}
            onClick={handleUploadPreview}
          >
            <Upload className="h-4 w-4 text-orange-400" aria-hidden="true" />
            <span>{uploading ? 'Validating...' : 'Upload & Preview'}</span>
          </Button>
        </div>
      </Card>

      {preview && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>2. Column Mapping & Full-File Validation</CardTitle>
              <CardDescription>
                {preview.file_name} • {preview.total_rows} total rows •{' '}
                <strong className="text-emerald-700">
                  {preview.valid_rows} valid
                </strong>{' '}
                •{' '}
                <strong className="text-red-600">
                  {preview.invalid_rows} invalid
                </strong>
              </CardDescription>
            </div>
          </CardHeader>

          {preview.duplicate_file_warning && (
            <div className="mb-4 flex items-start gap-2 rounded-lg border border-orange-200 bg-orange-50 px-4 py-3 text-sm text-orange-800">
              <AlertTriangle
                className="mt-0.5 h-4 w-4 shrink-0 text-orange-600"
                aria-hidden="true"
              />
              <span>
                This exact file was uploaded previously. Re-importing will safely
                skip existing active phone numbers so no duplicates are created.
              </span>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {(preview.available_fields || []).map((field) => (
              <Select
                key={field}
                label={FIELD_LABELS[field] || field}
                name={`map-${field}`}
                value={mapping[field] || ''}
                options={headerOptions}
                onChange={(event) => {
                  const value = event.target.value
                  setMapping((prev) => {
                    const next = { ...prev }
                    if (value) next[field] = value
                    else delete next[field]
                    return next
                  })
                }}
              />
            ))}
          </div>

          <div className="mt-5 flex justify-end border-t border-slate-100 pt-4">
            <Button
              type="button"
              variant="accent"
              loading={starting}
              onClick={handleStartImport}
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              <span>{starting ? 'Starting...' : 'Start Background Import'}</span>
            </Button>
          </div>
        </Card>
      )}

      {preview && preview.preview_rows?.length > 0 && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>3. Preview (First 20 Rows)</CardTitle>
              <CardDescription>
                Showing {preview.preview_rows.length} of {preview.total_rows}{' '}
                rows from the uploaded file.
              </CardDescription>
            </div>
          </CardHeader>

          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2 font-semibold whitespace-nowrap">
                    Row
                  </th>
                  {preview.headers.map((header) => (
                    <th key={header} className="px-3 py-2 font-semibold">
                      {header}
                    </th>
                  ))}
                  <th className="px-3 py-2 font-semibold">Validation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {preview.preview_rows.map((row, idx) => {
                  const rowNumber = idx + 2
                  const rowError = previewErrorByRow.get(rowNumber)
                  return (
                    <tr
                      key={rowNumber}
                      className={rowError ? 'bg-red-50/50' : ''}
                    >
                      <td className="px-3 py-2 font-mono text-slate-500 whitespace-nowrap">
                        {rowNumber}
                      </td>
                      {preview.headers.map((header) => (
                        <td key={header} className="px-3 py-2 text-slate-700">
                          {row[header] || '—'}
                        </td>
                      ))}
                      <td className="px-3 py-2">
                        {rowError ? (
                          <span className="inline-flex items-start gap-1.5 font-medium text-red-700">
                            <AlertTriangle
                              className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600"
                              aria-hidden="true"
                            />
                            <span>{rowError}</span>
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                            <CheckCircle2
                              className="h-3.5 w-3.5 shrink-0"
                              aria-hidden="true"
                            />
                            <span>Valid</span>
                          </span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {preview && preview.row_errors?.length > 0 && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <AlertTriangle
                className="h-4 w-4 text-red-600"
                aria-hidden="true"
              />
              <div>
                <CardTitle>
                  Validation Errors ({preview.invalid_rows})
                </CardTitle>
                <CardDescription>
                  Rows with errors will be skipped and included in the
                  downloadable error CSV after import.
                  {preview.errors_truncated
                    ? ` Showing first ${preview.row_errors.length} errors.`
                    : ''}
                </CardDescription>
              </div>
            </div>
          </CardHeader>

          <div className="overflow-x-auto rounded-lg border border-red-200">
            <table className="w-full min-w-[520px] text-left text-xs">
              <thead className="bg-red-50 text-red-800">
                <tr>
                  <th className="px-3 py-2 font-semibold whitespace-nowrap">
                    Row #
                  </th>
                  <th className="px-3 py-2 font-semibold">Error Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-red-100 bg-white">
                {preview.row_errors.map((item, idx) => (
                  <tr key={`${item.row_number}-${idx}`}>
                    <td className="px-3 py-2 font-mono font-medium text-red-700 whitespace-nowrap">
                      {item.row_number}
                    </td>
                    <td className="px-3 py-2 text-red-800">{item.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {activeJob && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Import Progress</CardTitle>
              <CardDescription>{activeJob.file_name}</CardDescription>
            </div>
            <StatusBadge
              variant={getJobStatusVariant(activeJob.status)}
              label={activeJob.status.replace(/_/g, ' ')}
            />
          </CardHeader>

          <div className="space-y-3">
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full bg-orange-600 transition-all duration-200"
                style={{ width: `${progressPct}%` }}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <div className="flex flex-wrap gap-4 text-xs text-slate-600">
                <span>
                  Processed: <strong>{activeJob.processed_rows}</strong> /{' '}
                  {activeJob.total_rows}
                </span>
                <span className="text-emerald-700">
                  Success: <strong>{activeJob.success_rows}</strong>
                </span>
                <span className="text-red-600">
                  Failed: <strong>{activeJob.failed_rows}</strong>
                </span>
              </div>

              {activeJob.error_file_available && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => handleDownloadErrors(activeJob.id)}
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Download Error CSV</span>
                </Button>
              )}
            </div>
          </div>
        </Card>
      )}

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Recent Import Jobs</CardTitle>
            <CardDescription>
              History of uploaded customer CSV imports.
            </CardDescription>
          </div>
        </CardHeader>

        {jobsLoading ? (
          <div className="py-6 flex justify-center">
            <LoadingIndicator label="Loading import history..." />
          </div>
        ) : (
          <Table
            caption="Customer Import History"
            columns={jobColumns}
            data={jobs}
            emptyState={
              <p className="text-xs text-slate-500">
                No customer imports have been run yet.
              </p>
            }
          />
        )}
      </Card>
    </div>
  )
}
