import {
  Activity,
  BarChart3,
  Bell,
  BrainCircuit,
  CalendarClock,
  Camera,
  ChevronUp,
  Kanban,
  LayoutDashboard,
  LogOut,
  Megaphone,
  MessageSquareWarning,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  Settings,
  Trash2,
  User,
  UserCog,
  Users,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { NavLink } from 'react-router-dom'
import {
  deleteMyAvatar,
  getMyProfile,
  updateMyProfile,
  uploadMyAvatar,
} from '../../services/userService'
import { extractApiError, formatRole } from '../../utils/formatters'
import { getVisibleNavItems } from '../../utils/permissions'
import { Button } from '../ui/Button'
import { Input } from '../ui/Input'
import { Modal } from '../ui/Modal'
import { AvatarCropModal } from './AvatarCropModal'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(
  /\/$/,
  ''
)

function resolveAvatarUrl(avatarUrl) {
  if (!avatarUrl) return null
  if (avatarUrl.startsWith('http://') || avatarUrl.startsWith('https://')) {
    return avatarUrl
  }
  return `${API_BASE_URL}${avatarUrl}`
}

const NAV_ICONS = {
  dashboard: LayoutDashboard,
  customers: Users,
  leads: Kanban,
  'follow-ups': CalendarClock,
  complaints: MessageSquareWarning,
  'ai-classification': BrainCircuit,
  notifications: Bell,
  campaigns: Megaphone,
  reports: BarChart3,
  activities: Activity,
  users: UserCog,
  'audit-logs': ScrollText,
  settings: Settings,
}

function getUserInitials(email) {
  if (!email) return 'U'
  const local = email.split('@')[0] || email
  const parts = local.split(/[._-]+/).filter(Boolean)
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase()
  }
  return local.slice(0, 2).toUpperCase()
}

function SidebarContent({
  user,
  collapsed = false,
  onToggleCollapse,
  onNavigate,
  onClose,
  onLogout,
  isLoggingOut = false,
  showDesktopToggle = false,
}) {
  const navItems = getVisibleNavItems(user?.role)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [profileModalOpen, setProfileModalOpen] = useState(false)
  const [profileData, setProfileData] = useState(null)
  const [fullNameInput, setFullNameInput] = useState('')
  const [phoneInput, setPhoneInput] = useState('')
  const [designationInput, setDesignationInput] = useState('')
  const [pendingAvatarFile, setPendingAvatarFile] = useState(null)
  const [pendingAvatarPreview, setPendingAvatarPreview] = useState(null)
  const [cropSourceUrl, setCropSourceUrl] = useState(null)
  const [cropSourceName, setCropSourceName] = useState('')
  const [removeAvatarPending, setRemoveAvatarPending] = useState(false)
  const [phoneError, setPhoneError] = useState(null)
  const [savingProfile, setSavingProfile] = useState(false)
  const [profileFeedback, setProfileFeedback] = useState(null)
  const profileRef = useRef(null)
  const fileInputRef = useRef(null)

  useEffect(() => {
    if (!user?.id) return undefined
    let active = true
    const controller = new AbortController()
    getMyProfile({ signal: controller.signal })
      .then((data) => {
        if (!active) return
        setProfileData(data)
        setFullNameInput(data.full_name || '')
        setPhoneInput(data.phone || '')
        setDesignationInput(data.designation || '')
      })
      .catch(() => {
        // Fallback to auth context user
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [user?.id])

  useEffect(() => {
    return () => {
      if (pendingAvatarPreview) {
        URL.revokeObjectURL(pendingAvatarPreview)
      }
    }
  }, [pendingAvatarPreview])

  useEffect(() => {
    return () => {
      if (cropSourceUrl) {
        URL.revokeObjectURL(cropSourceUrl)
      }
    }
  }, [cropSourceUrl])

  useEffect(() => {
    if (!profileMenuOpen) return undefined
    const handlePointerDown = (event) => {
      if (profileRef.current && !profileRef.current.contains(event.target)) {
        setProfileMenuOpen(false)
      }
    }
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setProfileMenuOpen(false)
      }
    }
    document.addEventListener('pointerdown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [profileMenuOpen])

  const displayName =
    profileData?.full_name || user?.full_name || user?.email || 'Account'
  const savedAvatarSrc = resolveAvatarUrl(
    profileData?.avatar_url || user?.avatar_url
  )
  const modalAvatarSrc = removeAvatarPending
    ? null
    : pendingAvatarPreview || savedAvatarSrc
  const initials = getUserInitials(displayName)

  const openProfileModal = () => {
    const existingPhone = profileData?.phone || ''
    setFullNameInput(profileData?.full_name || '')
    setPhoneInput(existingPhone)
    setPhoneError(
      existingPhone && !/^\d{10}$/.test(existingPhone)
        ? 'Phone number must contain exactly 10 digits.'
        : null
    )
    setDesignationInput(profileData?.designation || '')
    if (pendingAvatarPreview) {
      URL.revokeObjectURL(pendingAvatarPreview)
    }
    if (cropSourceUrl) {
      URL.revokeObjectURL(cropSourceUrl)
    }
    setPendingAvatarFile(null)
    setPendingAvatarPreview(null)
    setCropSourceUrl(null)
    setCropSourceName('')
    setRemoveAvatarPending(false)
    setProfileFeedback(null)
    setProfileModalOpen(true)
  }

  const closeProfileModal = () => {
    if (pendingAvatarPreview) {
      URL.revokeObjectURL(pendingAvatarPreview)
    }
    if (cropSourceUrl) {
      URL.revokeObjectURL(cropSourceUrl)
    }
    setPendingAvatarFile(null)
    setPendingAvatarPreview(null)
    setCropSourceUrl(null)
    setCropSourceName('')
    setRemoveAvatarPending(false)
    setPhoneError(null)
    setProfileFeedback(null)
    setProfileModalOpen(false)
  }

  const handleAvatarSelected = (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const allowed = ['image/png', 'image/jpeg', 'image/webp']
    if (!allowed.includes(file.type)) {
      setProfileFeedback({
        type: 'error',
        message: 'Only PNG, JPG, and WEBP images are supported.',
      })
      return
    }
    if (file.size > 5 * 1024 * 1024) {
      setProfileFeedback({
        type: 'error',
        message: 'Profile picture must be 5 MB or smaller.',
      })
      return
    }
    if (cropSourceUrl) {
      URL.revokeObjectURL(cropSourceUrl)
    }
    setCropSourceName(file.name)
    setCropSourceUrl(URL.createObjectURL(file))
    setProfileFeedback(null)
  }

  const handleCropCancel = () => {
    if (cropSourceUrl) {
      URL.revokeObjectURL(cropSourceUrl)
    }
    setCropSourceUrl(null)
    setCropSourceName('')
  }

  const handleCropConfirm = (croppedFile) => {
    if (cropSourceUrl) {
      URL.revokeObjectURL(cropSourceUrl)
    }
    setCropSourceUrl(null)
    setCropSourceName('')
    if (pendingAvatarPreview) {
      URL.revokeObjectURL(pendingAvatarPreview)
    }
    setRemoveAvatarPending(false)
    setPendingAvatarFile(croppedFile)
    setPendingAvatarPreview(URL.createObjectURL(croppedFile))
    setProfileFeedback(null)
  }

  const handlePhoneChange = (event) => {
    const digitsOnly = event.target.value.replace(/\D/g, '').slice(0, 10)
    setPhoneInput(digitsOnly)
    if (digitsOnly.length > 0 && digitsOnly.length !== 10) {
      setPhoneError('Phone number must contain exactly 10 digits.')
    } else {
      setPhoneError(null)
    }
  }

  const handleSaveProfile = async (event) => {
    event.preventDefault()
    if (phoneInput.length > 0 && !/^\d{10}$/.test(phoneInput)) {
      setPhoneError('Phone number must contain exactly 10 digits.')
      return
    }
    setSavingProfile(true)
    setProfileFeedback(null)
    try {
      let updated = await updateMyProfile({
        full_name: fullNameInput.trim() || null,
        phone: phoneInput.trim() || null,
        designation: designationInput.trim() || null,
      })
      if (pendingAvatarFile) {
        updated = await uploadMyAvatar(pendingAvatarFile)
      } else if (removeAvatarPending && savedAvatarSrc) {
        updated = await deleteMyAvatar()
      }
      setProfileData(updated)
      setFullNameInput(updated.full_name || '')
      setPhoneInput(updated.phone || '')
      setDesignationInput(updated.designation || '')
      setPhoneError(null)
      if (pendingAvatarPreview) {
        URL.revokeObjectURL(pendingAvatarPreview)
      }
      setPendingAvatarFile(null)
      setPendingAvatarPreview(null)
      setRemoveAvatarPending(false)
      setProfileFeedback({
        type: 'success',
        message: 'Profile saved successfully.',
      })
    } catch (error) {
      setProfileFeedback({
        type: 'error',
        message: extractApiError(error, 'Failed to save profile.'),
      })
    } finally {
      setSavingProfile(false)
    }
  }

  return (
    <div className="flex h-full flex-col bg-navy-900 text-white">
      <div
        className={`flex h-16 shrink-0 items-center border-b border-navy-800 ${
          collapsed ? 'justify-center px-2' : 'justify-between px-4'
        }`}
      >
        {!collapsed && (
          <div className="min-w-0 leading-tight">
            <p className="truncate text-[15px] font-semibold tracking-tight text-white">
              Swift Logistics
            </p>
            <p className="truncate text-[12px] font-medium text-orange-400">
              CRM Workspace
            </p>
          </div>
        )}

        {showDesktopToggle && (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="crm-control inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-navy-800 hover:text-white cursor-pointer"
          >
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        )}

        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation menu"
            className="crm-control inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-navy-800 hover:text-white lg:hidden cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav
        aria-label="Primary navigation"
        className={`min-h-0 flex-1 overflow-y-auto py-4 ${
          collapsed
            ? 'overflow-visible px-2'
            : 'overflow-y-auto overflow-x-hidden px-3'
        }`}
      >
        <ul className="space-y-1">
          {navItems.map((item) => {
            const Icon = NAV_ICONS[item.key] || LayoutDashboard
            return (
              <li key={item.key} className="relative">
                <NavLink
                  to={item.path}
                  onClick={onNavigate}
                  aria-label={collapsed ? item.label : undefined}
                  title={collapsed ? item.label : undefined}
                  className={({ isActive }) =>
                    `crm-control group relative flex items-center rounded-lg text-sm font-medium transition-colors duration-150 ${
                      collapsed
                        ? 'mx-auto h-10 w-10 justify-center px-0'
                        : 'gap-3 px-3 py-2.5'
                    } ${
                      isActive
                        ? collapsed
                          ? 'bg-navy-800 text-white ring-1 ring-orange-500/70'
                          : 'border-l-3 border-orange-500 bg-navy-800 pl-2.5 text-white'
                        : 'text-slate-300 hover:bg-navy-800/70 hover:text-white'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          isActive ? 'text-orange-400' : 'text-slate-400 group-hover:text-slate-200'
                        }`}
                        aria-hidden="true"
                      />
                      {!collapsed && (
                        <span className="truncate">{item.label}</span>
                      )}
                      {collapsed && (
                        <span
                          aria-hidden="true"
                          className="pointer-events-none absolute left-full z-40 ml-3 whitespace-nowrap rounded-md border border-navy-700 bg-navy-950 px-2.5 py-1 text-xs font-medium text-white opacity-0 shadow-md transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100"
                        >
                          {item.label}
                        </span>
                      )}
                    </>
                  )}
                </NavLink>
              </li>
            )
          })}
        </ul>
      </nav>

      {/* Bottom Profile Section */}
      <div
        ref={profileRef}
        className="relative mt-auto shrink-0 border-t border-navy-800 p-2"
      >
        <button
          type="button"
          onClick={() => setProfileMenuOpen((prev) => !prev)}
          aria-haspopup="menu"
          aria-expanded={profileMenuOpen}
          title={collapsed ? user?.email || 'Profile' : undefined}
          className={`flex w-full items-center gap-2.5 rounded-lg p-2 text-left transition-colors hover:bg-navy-800 cursor-pointer ${
            collapsed ? 'justify-center' : ''
          }`}
        >
          {savedAvatarSrc ? (
            <img
              src={savedAvatarSrc}
              alt={displayName}
              className="h-8 w-8 shrink-0 rounded-full object-cover ring-1 ring-white/20"
            />
          ) : (
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-orange-600 text-xs font-semibold text-white">
              {initials}
            </span>
          )}
          {!collapsed && (
            <>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium text-white">
                  {displayName}
                </p>
                <p className="truncate text-[11px] text-slate-400">
                  {formatRole(user?.role)}
                </p>
              </div>
              <ChevronUp
                className={`h-4 w-4 shrink-0 text-slate-400 transition-transform duration-150 ${
                  profileMenuOpen ? 'rotate-180' : ''
                }`}
                aria-hidden="true"
              />
            </>
          )}
        </button>

        {profileMenuOpen && (
          <div
            role="menu"
            className={`absolute bottom-full z-50 mb-2 rounded-lg border border-slate-200 bg-white py-1 text-slate-800 shadow-lg ${
              collapsed ? 'left-full ml-2 w-56 bottom-0 mb-0' : 'left-2 right-2'
            }`}
          >
            <div className="border-b border-slate-100 px-3 py-2">
              <p className="truncate text-xs font-semibold text-navy-900">
                {user?.email}
              </p>
              <p className="text-[11px] text-slate-500">
                {formatRole(user?.role)}
              </p>
            </div>
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setProfileMenuOpen(false)
                openProfileModal()
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 hover:text-navy-900 cursor-pointer"
            >
              <User className="h-4 w-4 text-slate-500" aria-hidden="true" />
              <span>My Profile</span>
            </button>
            <button
              type="button"
              role="menuitem"
              disabled={isLoggingOut}
              onClick={() => {
                setProfileMenuOpen(false)
                onClose?.()
                onLogout?.()
              }}
              className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 hover:text-navy-900 disabled:opacity-60 cursor-pointer"
            >
              <LogOut className="h-4 w-4 text-orange-600" aria-hidden="true" />
              <span>{isLoggingOut ? 'Signing out...' : 'Logout'}</span>
            </button>
          </div>
        )}
      </div>

      <Modal
        isOpen={profileModalOpen}
        onClose={closeProfileModal}
        title="My Profile"
        size="sm"
      >
        <div className="space-y-4">
          <div className="flex items-center gap-4">
            <div className="relative shrink-0">
              {modalAvatarSrc ? (
                <img
                  src={modalAvatarSrc}
                  alt={displayName}
                  className="h-16 w-16 rounded-full object-cover ring-2 ring-slate-200"
                />
              ) : (
                <span className="flex h-16 w-16 items-center justify-center rounded-full bg-orange-600 text-lg font-semibold text-white">
                  {initials}
                </span>
              )}
              <button
                type="button"
                disabled={savingProfile}
                onClick={() => fileInputRef.current?.click()}
                aria-label="Choose profile picture"
                className="absolute -bottom-1 -right-1 flex h-6 w-6 items-center justify-center rounded-full border border-white bg-navy-900 text-white shadow hover:bg-orange-600 disabled:opacity-60 cursor-pointer"
              >
                <Camera className="h-3 w-3" aria-hidden="true" />
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={handleAvatarSelected}
                className="hidden"
              />
            </div>
            <div className="min-w-0 space-y-1">
              <p className="truncate text-sm font-semibold text-navy-900">
                {displayName}
              </p>
              <p className="truncate text-xs text-slate-500">
                {user?.email}
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-0.5">
                <button
                  type="button"
                  disabled={savingProfile}
                  onClick={() => fileInputRef.current?.click()}
                  className="text-xs font-medium text-orange-600 hover:text-orange-700 hover:underline disabled:opacity-60 cursor-pointer"
                >
                  {modalAvatarSrc ? 'Change photo' : 'Upload photo'}
                </button>
                {modalAvatarSrc && (
                  <button
                    type="button"
                    disabled={savingProfile}
                    onClick={() => {
                      if (pendingAvatarPreview) {
                        URL.revokeObjectURL(pendingAvatarPreview)
                      }
                      setPendingAvatarFile(null)
                      setPendingAvatarPreview(null)
                      setRemoveAvatarPending(true)
                    }}
                    className="inline-flex items-center gap-1 text-xs font-medium text-rose-600 hover:text-rose-700 hover:underline disabled:opacity-60 cursor-pointer"
                  >
                    <Trash2 className="h-3 w-3" aria-hidden="true" />
                    <span>Remove</span>
                  </button>
                )}
              </div>
              {pendingAvatarFile && (
                <p className="text-[11px] text-amber-700">
                  Preview ready — click Save Changes to upload.
                </p>
              )}
              {removeAvatarPending && (
                <p className="text-[11px] text-rose-600">
                  Photo will be removed when you save.
                </p>
              )}
            </div>
          </div>

          {profileFeedback && (
            <div
              className={`rounded-lg border px-3 py-2 text-xs font-medium ${
                profileFeedback.type === 'success'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-rose-200 bg-rose-50 text-rose-700'
              }`}
            >
              {profileFeedback.message}
            </div>
          )}

          <form onSubmit={handleSaveProfile} className="space-y-3">
            <Input
              label="Full Name"
              name="profile-full-name"
              placeholder="Enter your full name"
              value={fullNameInput}
              onChange={(event) => setFullNameInput(event.target.value)}
            />
            <Input
              label="Phone Number"
              name="profile-phone"
              type="tel"
              inputMode="numeric"
              maxLength={10}
              placeholder="10-digit mobile number"
              value={phoneInput}
              onChange={handlePhoneChange}
              error={phoneError}
            />
            <Input
              label="Designation"
              name="profile-designation"
              placeholder="e.g., Operations Manager"
              value={designationInput}
              onChange={(event) => setDesignationInput(event.target.value)}
            />

            <dl className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-slate-50 text-sm">
              <div className="flex items-center justify-between px-3.5 py-2">
                <dt className="text-slate-500">Email</dt>
                <dd className="truncate pl-4 font-medium text-navy-900">
                  {user?.email || '—'}
                </dd>
              </div>
              <div className="flex items-center justify-between px-3.5 py-2">
                <dt className="text-slate-500">Role</dt>
                <dd className="font-medium text-navy-900">
                  {formatRole(user?.role)}
                </dd>
              </div>
            </dl>

            <div className="flex justify-end gap-2 pt-1">
              <Button
                type="button"
                variant="secondary"
                onClick={closeProfileModal}
                disabled={savingProfile}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="accent"
                loading={savingProfile}
                disabled={Boolean(phoneError) || savingProfile}
              >
                Save Changes
              </Button>
            </div>
          </form>
        </div>
      </Modal>

      <AvatarCropModal
        isOpen={Boolean(cropSourceUrl)}
        imageUrl={cropSourceUrl}
        fileName={cropSourceName}
        onCancel={handleCropCancel}
        onConfirm={handleCropConfirm}
      />
    </div>
  )
}

export function Sidebar({
  user,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  onLogout,
  isLoggingOut,
}) {
  const drawerDialogRef = useRef(null)
  const drawerId = 'mobile-crm-navigation-drawer'

  useEffect(() => {
    const dialog = drawerDialogRef.current
    if (!dialog) return

    if (mobileOpen && !dialog.open) {
      dialog.showModal()
    } else if (!mobileOpen && dialog.open) {
      dialog.close()
    }
  }, [mobileOpen])

  useEffect(() => {
    const dialog = drawerDialogRef.current
    if (!dialog) return

    const handleClose = () => {
      if (mobileOpen) {
        onCloseMobile()
      }
    }

    dialog.addEventListener('close', handleClose)
    return () => dialog.removeEventListener('close', handleClose)
  }, [mobileOpen, onCloseMobile])

  return (
    <>
      <aside
        className={`hidden lg:flex lg:h-dvh lg:shrink-0 lg:flex-col lg:border-r lg:border-navy-800 bg-navy-900 transition-[width] duration-200 ease-in-out ${
          collapsed ? 'lg:w-[60px]' : 'lg:w-[240px]'
        }`}
      >
        <SidebarContent
          user={user}
          collapsed={collapsed}
          onToggleCollapse={onToggleCollapse}
          onLogout={onLogout}
          isLoggingOut={isLoggingOut}
          showDesktopToggle
        />
      </aside>

      <dialog
        id={drawerId}
        ref={drawerDialogRef}
        aria-label="CRM Navigation Drawer"
        closedby="any"
        onClick={(event) => {
          if (event.target === drawerDialogRef.current) {
            onCloseMobile()
          }
        }}
        className="m-0 h-dvh max-h-dvh w-64 max-w-[85vw] border-0 bg-transparent p-0 lg:hidden"
      >
        {mobileOpen && (
          <div className="h-full w-full shadow-2xl">
            <SidebarContent
              user={user}
              collapsed={false}
              onNavigate={onCloseMobile}
              onClose={onCloseMobile}
              onLogout={onLogout}
              isLoggingOut={isLoggingOut}
            />
          </div>
        )}
      </dialog>
    </>
  )
}
