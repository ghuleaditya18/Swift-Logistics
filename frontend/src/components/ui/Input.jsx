import { AlertCircle, Eye, EyeOff } from 'lucide-react'
import { useId, useState } from 'react'

export function Input({
  label,
  id,
  name,
  type = 'text',
  hint,
  error,
  required = false,
  className = '',
  inputClassName = '',
  showPasswordToggle = false,
  ...props
}) {
  const generatedId = useId()
  const inputId = id || generatedId
  const hintId = `${inputId}-hint`
  const errorId = `${inputId}-error`
  const [passwordVisible, setPasswordVisible] = useState(false)

  const isPasswordType = type === 'password'
  const effectiveType =
    isPasswordType && showPasswordToggle && passwordVisible ? 'text' : type

  const describedByIds = []
  if (hint) describedByIds.push(hintId)
  if (error) describedByIds.push(errorId)

  return (
    <div className={`flex flex-col gap-1.5 ${className}`}>
      {label && (
        <label
          htmlFor={inputId}
          className="text-sm font-medium text-slate-800 flex items-center gap-1"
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

      <div className="relative flex items-center">
        <input
          id={inputId}
          name={name}
          type={effectiveType}
          required={required}
          aria-invalid={error ? 'true' : 'false'}
          aria-describedby={
            describedByIds.length > 0 ? describedByIds.join(' ') : undefined
          }
          className={`crm-input w-full rounded-lg border bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 transition-colors disabled:bg-slate-100 disabled:text-slate-500 ${
            error
              ? 'border-red-500 bg-red-50/40'
              : 'border-slate-300 hover:border-slate-400'
          } ${isPasswordType && showPasswordToggle ? 'pr-11' : ''} ${inputClassName}`}
          {...props}
        />

        {isPasswordType && showPasswordToggle && (
          <button
            type="button"
            onClick={() => setPasswordVisible((prev) => !prev)}
            aria-pressed={passwordVisible}
            aria-label={passwordVisible ? 'Hide password' : 'Show password'}
            className="crm-control absolute right-2 inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
          >
            {passwordVisible ? (
              <EyeOff className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Eye className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        )}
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
