import { AlertCircle, ChevronDown } from 'lucide-react'
import { useId } from 'react'

export function Select({
  label,
  id,
  name,
  options = [],
  hint,
  error,
  required = false,
  className = '',
  selectClassName = '',
  ...props
}) {
  const generatedId = useId()
  const selectId = id || generatedId
  const hintId = `${selectId}-hint`
  const errorId = `${selectId}-error`

  const describedByIds = []
  if (hint) describedByIds.push(hintId)
  if (error) describedByIds.push(errorId)

  return (
    <div className={`flex flex-col gap-1 ${className}`}>
      {label && (
        <label
          htmlFor={selectId}
          className="text-xs font-medium text-navy-900 flex items-center gap-1"
        >
          <span>{label}</span>
          {required && (
            <span className="text-orange-600" aria-hidden="true">
              *
            </span>
          )}
        </label>
      )}

      {hint && (
        <span id={hintId} className="text-xs text-slate-500">
          {hint}
        </span>
      )}

      <div className="relative">
        <select
          id={selectId}
          name={name}
          required={required}
          aria-invalid={error ? 'true' : 'false'}
          aria-describedby={
            describedByIds.length > 0 ? describedByIds.join(' ') : undefined
          }
          className={`crm-input h-9 w-full appearance-none rounded-lg border bg-slate-100/75 pl-3 pr-8 py-1.5 text-[13px] text-slate-900 transition-all duration-150 focus:bg-white disabled:bg-slate-100 disabled:text-slate-500 cursor-pointer ${
            error
              ? 'border-red-500 bg-red-50/40'
              : 'border-slate-200 hover:border-slate-300 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15'
          } ${selectClassName}`}
          {...props}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown
          className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-500"
          aria-hidden="true"
        />
      </div>

      {error && (
        <p
          id={errorId}
          className="flex items-start gap-1.5 text-xs font-medium text-red-600"
        >
          <AlertCircle className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </p>
      )}
    </div>
  )
}
