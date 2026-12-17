import { Loader2 } from 'lucide-react'

const VARIANT_CLASSES = {
  primary:
    'bg-navy-900 text-white hover:bg-navy-800 border border-navy-900 shadow-xs',
  accent:
    'bg-orange-600 text-white hover:bg-orange-700 border border-orange-600 shadow-xs',
  secondary:
    'bg-white text-slate-700 hover:bg-slate-50 border border-slate-300 shadow-xs',
  danger:
    'bg-red-600 text-white hover:bg-red-700 border border-red-600 shadow-xs',
  ghost:
    'bg-transparent text-slate-700 hover:bg-slate-100 border border-transparent',
}

const SIZE_CLASSES = {
  sm: 'px-3 py-1.5 text-xs font-medium rounded-md gap-1.5',
  md: 'px-4 py-2 text-sm font-medium rounded-lg gap-2',
  lg: 'px-5 py-2.5 text-base font-medium rounded-lg gap-2',
}

export function Button({
  children,
  type = 'button',
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  className = '',
  ...props
}) {
  const isDisabled = disabled || loading

  return (
    <button
      type={type}
      disabled={isDisabled}
      className={`crm-control inline-flex items-center justify-center whitespace-nowrap transition-colors cursor-pointer disabled:opacity-55 disabled:cursor-not-allowed ${
        VARIANT_CLASSES[variant] || VARIANT_CLASSES.primary
      } ${SIZE_CLASSES[size] || SIZE_CLASSES.md} ${className}`}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin shrink-0" aria-hidden="true" />}
      {children}
    </button>
  )
}
