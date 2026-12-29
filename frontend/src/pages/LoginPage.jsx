import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import {
  Button,
  ErrorMessage,
  Input,
  LoadingIndicator,
} from '../components/ui'
import { useAuth } from '../hooks/useAuth'
import { extractApiError } from '../utils/formatters'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function LoginPage() {
  const { isAuthenticated, isInitializing, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [formError, setFormError] = useState(null)
  const [isLockedError, setIsLockedError] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [showForgotHelp, setShowForgotHelp] = useState(false)

  const redirectTo = location.state?.from?.pathname || '/dashboard'

  if (isInitializing) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-white">
        <LoadingIndicator fullPage label="Checking session..." />
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />
  }

  const validateField = (fieldName, value) => {
    if (fieldName === 'email') {
      const trimmed = value.trim()
      if (!trimmed) return 'Email address is required.'
      if (!EMAIL_PATTERN.test(trimmed)) {
        return 'Enter a valid email address (for example, name@company.com).'
      }
    }
    if (fieldName === 'password') {
      if (!value) return 'Password is required.'
    }
    return ''
  }

  const handleBlur = (fieldName, value) => {
    const message = validateField(fieldName, value)
    setFieldErrors((prev) => ({ ...prev, [fieldName]: message || undefined }))
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setFormError(null)
    setIsLockedError(false)

    const emailErr = validateField('email', email)
    const passwordErr = validateField('password', password)

    if (emailErr || passwordErr) {
      setFieldErrors({
        email: emailErr || undefined,
        password: passwordErr || undefined,
      })
      return
    }

    setSubmitting(true)
    try {
      await login({
        email: email.trim().toLowerCase(),
        password,
      })
      navigate(redirectTo, { replace: true })
    } catch (error) {
      const status = error.response?.status
      const message = extractApiError(
        error,
        'Unable to sign in. Please verify your credentials.'
      )
      setIsLockedError(status === 423)
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="relative flex min-h-dvh w-full flex-col items-center justify-center overflow-hidden bg-[#f7f8fa] px-6 py-12 sm:px-10">
      {/* Oversized curved pale blue/lavender gradient sweep (Indeed-style) */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 overflow-hidden"
      >
        <div
          className="absolute -left-[22%] -top-[34%] h-[115vh] w-[92vw] min-w-[720px] rounded-[50%]"
          style={{
            background:
              'linear-gradient(135deg, rgba(213, 224, 245, 0.72) 0%, rgba(226, 232, 248, 0.52) 42%, rgba(239, 242, 250, 0.22) 72%, rgba(247, 248, 250, 0) 100%)',
            transform: 'rotate(-16deg)',
            filter: 'blur(28px)',
          }}
        />
        <div
          className="absolute -left-[12%] -top-[18%] h-[78vh] w-[62vw] min-w-[520px] rounded-[50%]"
          style={{
            background:
              'linear-gradient(145deg, rgba(196, 211, 240, 0.42) 0%, rgba(221, 228, 246, 0.28) 55%, rgba(247, 248, 250, 0) 100%)',
            transform: 'rotate(-12deg)',
            filter: 'blur(42px)',
          }}
        />
      </div>

      <div className="relative z-10 w-full max-w-[400px]">
        <div className="mb-8 text-center">

          <h1 className="mt-6 text-[30px] font-semibold leading-tight tracking-tight text-navy-900 sm:text-[32px]">
            Welcome back
          </h1>
          <p className="mt-2 text-sm font-normal text-slate-600">
            Sign in to continue to your CRM workspace.
          </p>
        </div>

        {formError && (
          <ErrorMessage
            title={
              isLockedError ? 'Account Temporarily Locked' : 'Sign-in Failed'
            }
            message={
              isLockedError
                ? `${formError}. Too many failed attempts occurred. Wait for the lockout window to expire or contact an administrator.`
                : formError
            }
            onDismiss={() => setFormError(null)}
            className="mb-6"
          />
        )}

        <form onSubmit={handleSubmit} noValidate className="space-y-5">
          <Input
            label="Work Email"
            name="email"
            type="email"
            autoComplete="email"
            autoCapitalize="none"
            spellCheck={false}
            placeholder="name@swift.example"
            value={email}
            onChange={(event) => {
              const next = event.target.value
              setEmail(next)
              if (fieldErrors.email) {
                setFieldErrors((prev) => ({ ...prev, email: undefined }))
              }
            }}
            onBlur={(event) => handleBlur('email', event.target.value)}
            error={fieldErrors.email}
            className="rounded-xl"
            required
          />

          <div className="space-y-2">
            <Input
              label="Password"
              name="password"
              type="password"
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              showPasswordToggle
              onChange={(event) => {
                const next = event.target.value
                setPassword(next)
                if (fieldErrors.password) {
                  setFieldErrors((prev) => ({ ...prev, password: undefined }))
                }
              }}
              onBlur={(event) => handleBlur('password', event.target.value)}
              error={fieldErrors.password}
              className="rounded-xl"
              required
            />

            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setShowForgotHelp((prev) => !prev)}
                className="text-xs font-medium text-orange-600 transition-colors hover:text-orange-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-600"
              >
                Forgot password?
              </button>
            </div>

            {showForgotHelp && (
              <p className="text-xs leading-relaxed text-slate-600">
                Please contact your system administrator to reset your password.
              </p>
            )}
          </div>

          <Button
            type="submit"
            variant="accent"
            size="lg"
            loading={submitting}
            className="mt-1 w-full rounded-xl"
          >
            <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
          </Button>
        </form>
      </div>
    </main>
  )
}
