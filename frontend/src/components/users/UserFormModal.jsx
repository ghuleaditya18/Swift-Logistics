import { useState } from 'react'
import { extractApiError, isUserLocked } from '../../utils/formatters'
import { ROLES } from '../../utils/permissions'
import { Button, ErrorMessage, Input, Modal, Select } from '../ui'

const ROLE_OPTIONS = [
  { value: ROLES.AGENT, label: 'Agent' },
  { value: ROLES.MANAGER, label: 'Manager' },
  { value: ROLES.ADMIN, label: 'Administrator' },
]

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function validatePasswordComplexity(password) {
  if (password.length < 8) {
    return 'Password must be at least 8 characters long.'
  }
  if (!/[A-Z]/.test(password)) {
    return 'Password must include at least one uppercase letter.'
  }
  if (!/[a-z]/.test(password)) {
    return 'Password must include at least one lowercase letter.'
  }
  if (!/\d/.test(password)) {
    return 'Password must include at least one number.'
  }
  if (!/[^A-Za-z0-9]/.test(password)) {
    return 'Password must include at least one special character.'
  }
  return ''
}

function UserFormContent({
  user,
  isSelf,
  onClose,
  onSubmit,
}) {
  const isEditMode = Boolean(user)
  const locked = isEditMode && isUserLocked(user)

  const [email, setEmail] = useState(user?.email || '')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState(user?.role || ROLES.AGENT)
  const [isActive, setIsActive] = useState(user ? Boolean(user.is_active) : true)
  const [unlockAccount, setUnlockAccount] = useState(false)
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitError, setSubmitError] = useState(null)
  const [saving, setSaving] = useState(false)

  const validateField = (fieldName, value) => {
    if (fieldName === 'email') {
      const trimmed = value.trim()
      if (!trimmed) return 'Email address is required.'
      if (!EMAIL_PATTERN.test(trimmed)) {
        return 'Enter an email address in the format user@example.com.'
      }
    }
    if (fieldName === 'password') {
      if (!isEditMode && !value) {
        return 'Password is required for new users.'
      }
      if (value) {
        return validatePasswordComplexity(value)
      }
    }
    return ''
  }

  const handleBlur = (fieldName, value) => {
    const errorMsg = validateField(fieldName, value)
    setFieldErrors((prev) => ({
      ...prev,
      [fieldName]: errorMsg || undefined,
    }))
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setSubmitError(null)

    const emailError = validateField('email', email)
    const passwordError = validateField('password', password)

    if (emailError || passwordError) {
      setFieldErrors({
        email: emailError || undefined,
        password: passwordError || undefined,
      })
      return
    }

    const payload = {
      email: email.trim().toLowerCase(),
      role,
      is_active: isActive,
    }

    if (password) {
      payload.password = password
    }
    if (isEditMode && unlockAccount) {
      payload.unlock_account = true
    }

    setSaving(true)
    try {
      await onSubmit(payload)
      onClose()
    } catch (error) {
      setSubmitError(
        extractApiError(
          error,
          isEditMode ? 'Failed to update user.' : 'Failed to create user.'
        )
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {submitError && (
        <ErrorMessage
          title="Unable to save user"
          message={submitError}
          onDismiss={() => setSubmitError(null)}
        />
      )}

      <Input
        label="Corporate Email"
        name="email"
        type="email"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        placeholder="user@swift.example"
        value={email}
        autoFocus
        required
        onChange={(event) => {
          setEmail(event.target.value)
          if (fieldErrors.email) {
            setFieldErrors((prev) => ({ ...prev, email: undefined }))
          }
        }}
        onBlur={(event) => handleBlur('email', event.target.value)}
        error={fieldErrors.email}
      />

      <Input
        label={isEditMode ? 'Reset Password (Optional)' : 'Password'}
        name="password"
        type="password"
        autoComplete="new-password"
        placeholder={
          isEditMode
            ? 'Leave blank to keep current password'
            : 'Create a strong password'
        }
        hint="Minimum 8 characters with uppercase, lowercase, number, and special character."
        value={password}
        showPasswordToggle
        required={!isEditMode}
        onChange={(event) => {
          setPassword(event.target.value)
          if (fieldErrors.password) {
            setFieldErrors((prev) => ({ ...prev, password: undefined }))
          }
        }}
        onBlur={(event) => handleBlur('password', event.target.value)}
        error={fieldErrors.password}
      />

      <Select
        label="Role"
        name="role"
        value={role}
        options={ROLE_OPTIONS}
        disabled={isSelf}
        hint={
          isSelf
            ? 'You cannot change the role of your own active session.'
            : 'Determines permitted CRM modules and administrative capabilities.'
        }
        onChange={(event) => setRole(event.target.value)}
        required
      />

      <div className="space-y-2.5 rounded-lg border border-slate-200 bg-slate-50 p-3.5">
        <div className="flex items-start gap-2.5">
          <input
            id="user-active-checkbox"
            type="checkbox"
            checked={isActive}
            disabled={isSelf}
            onChange={(event) => setIsActive(event.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-orange-600 cursor-pointer disabled:cursor-not-allowed"
          />
          <div>
            <label
              htmlFor="user-active-checkbox"
              className="text-sm font-medium text-slate-800 cursor-pointer"
            >
              Active account
            </label>
            <p className="text-xs text-slate-500">
              {isSelf
                ? 'You cannot deactivate your own account.'
                : 'Inactive users cannot sign in or refresh existing tokens.'}
            </p>
          </div>
        </div>

        {locked && (
          <div className="flex items-start gap-2.5 border-t border-slate-200 pt-2.5">
            <input
              id="user-unlock-checkbox"
              type="checkbox"
              checked={unlockAccount}
              onChange={(event) => setUnlockAccount(event.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-orange-600 cursor-pointer"
            />
            <div>
              <label
                htmlFor="user-unlock-checkbox"
                className="text-sm font-medium text-red-700 cursor-pointer"
              >
                Unlock locked account
              </label>
              <p className="text-xs text-slate-500">
                Clears failed login attempts and removes the temporary lockout.
              </p>
            </div>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-slate-100 pt-4">
        <Button
          type="button"
          variant="secondary"
          onClick={onClose}
          disabled={saving}
        >
          Cancel
        </Button>
        <Button type="submit" variant="primary" loading={saving}>
          {isEditMode ? 'Save Changes' : 'Create User'}
        </Button>
      </div>
    </form>
  )
}

export function UserFormModal({
  isOpen,
  user,
  currentUserId,
  onClose,
  onSubmit,
}) {
  const isEditMode = Boolean(user)
  const isSelf = Boolean(user && currentUserId && user.id === currentUserId)

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEditMode ? 'Edit User Account' : 'Add New User'}
      description={
        isEditMode
          ? `Update profile, role, or access status for ${user.email}.`
          : 'Provision a new Swift Logistics CRM user with role-based permissions.'
      }
      size="md"
    >
      {isOpen && (
        <UserFormContent
          key={user?.id || 'create'}
          user={user}
          isSelf={isSelf}
          onClose={onClose}
          onSubmit={onSubmit}
        />
      )}
    </Modal>
  )
}
