import { AlertCircle, RefreshCw, X } from 'lucide-react'
import { Button } from './Button'

export function ErrorMessage({
  title = 'Something went wrong',
  message,
  onRetry,
  onDismiss,
  className = '',
}) {
  if (!message) return null

  return (
    <div
      role="alert"
      className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-red-800 ${className}`}
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="h-5 w-5 text-red-600 mt-0.5 shrink-0" aria-hidden="true" />
        <div className="text-sm">
          {title && <p className="font-semibold text-red-900">{title}</p>}
          <p className="text-red-700">{message}</p>
        </div>
      </div>

      <div className="flex items-center gap-2">
        {onRetry && (
          <Button type="button" size="sm" variant="secondary" onClick={onRetry}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </Button>
        )}
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Dismiss error"
            className="crm-control inline-flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-100 hover:text-red-700 cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  )
}
