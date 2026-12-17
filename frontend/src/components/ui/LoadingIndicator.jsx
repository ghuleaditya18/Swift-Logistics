import { Loader2 } from 'lucide-react'

export function LoadingIndicator({
  label = 'Loading...',
  fullPage = false,
  className = '',
}) {
  if (fullPage) {
    return (
      <div
        role="status"
        aria-live="polite"
        className={`flex min-h-[60vh] flex-col items-center justify-center gap-3 text-slate-600 ${className}`}
      >
        <Loader2 className="h-8 w-8 animate-spin text-orange-600" aria-hidden="true" />
        <p className="text-sm font-medium">{label}</p>
      </div>
    )
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2 text-sm text-slate-600 ${className}`}
    >
      <Loader2 className="h-4 w-4 animate-spin text-orange-600" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}
