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
    <div className="flex min-h-dvh flex-col bg-white lg:grid lg:grid-cols-12">
      <section className="flex flex-col justify-between bg-navy-900 px-6 py-8 text-white sm:px-10 lg:col-span-5 lg:px-12 lg:py-12">
        <div>
          <p className="text-lg font-semibold tracking-tight text-white">
            Swift Logistics
          </p>
          <p className="mt-0.5 text-[13px] font-medium text-orange-400">
            CRM Workspace
          </p>
        </div>

        <div className="my-8 max-w-md space-y-4 lg:my-0">
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight text-white sm:text-[32px]">
            Better relationships.
            <br />
            Smarter logistics.
          </h1>
          <p className="text-sm font-normal leading-relaxed text-slate-300">
            Manage customers, interactions and business operations in one
            workspace.
          </p>
        </div>

        <div className="hidden h-px w-12 bg-orange-500/80 lg:block" aria-hidden="true" />
      </section>

      <main className="flex flex-1 items-center justify-center bg-white px-6 py-12 sm:px-10 lg:col-span-7">
        <div className="w-full max-w-[400px]">
          <div className="mb-8">
            <h2 className="text-[30px] font-semibold leading-tight tracking-tight text-navy-900 sm:text-[32px]">
              Welcome back
            </h2>
            <p className="mt-2 text-sm font-normal text-slate-500">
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
              required
            />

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
              required
            />

            <Button
              type="submit"
              variant="primary"
              size="lg"
              loading={submitting}
              className="mt-1 w-full"
            >
              <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
            </Button>
          </form>
        </div>
      </main>
    </div>
  )
}
