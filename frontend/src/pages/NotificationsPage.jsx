import { Bell, CheckCheck, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import {
  Button,
  ErrorMessage,
  LoadingIndicator,
  StatusBadge,
} from '../components/ui'
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../services/notificationService'
import { extractApiError, formatDateTime } from '../utils/formatters'

export function NotificationsPage() {
  const [items, setItems] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [filter, setFilter] = useState('all')
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)

  const reload = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const data = await listNotifications({
        isRead: filter === 'unread' ? false : undefined,
        page: 1,
        pageSize: 50,
      })
      setItems(data.items || [])
      setUnreadCount(data.unread_count || 0)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load notifications.'))
    } finally {
      setLoading(false)
    }
  }, [filter])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    listNotifications(
      { isRead: filter === 'unread' ? false : undefined, page: 1, pageSize: 50 },
      { signal: controller.signal }
    )
      .then((data) => {
        if (!active) return
        setItems(data.items || [])
        setUnreadCount(data.unread_count || 0)
        setErrorMessage(null)
        setLoading(false)
      })
      .catch((error) => {
        if (!active || error?.name === 'CanceledError') return
        setErrorMessage(extractApiError(error, 'Failed to load notifications.'))
        setLoading(false)
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [filter])

  const handleMarkRead = async (id) => {
    try {
      await markNotificationRead(id)
      await reload()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to mark as read.'))
    }
  }

  const handleMarkAll = async () => {
    try {
      await markAllNotificationsRead()
      await reload()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to mark all as read.'))
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Notifications
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">
            {unreadCount} unread alert{unreadCount === 1 ? '' : 's'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={reload}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh</span>
          </Button>
          <Button
            type="button"
            variant="accent"
            size="sm"
            disabled={unreadCount === 0}
            onClick={handleMarkAll}
          >
            <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Mark All Read</span>
          </Button>
        </div>
      </div>

      <div className="flex gap-2">
        {['all', 'unread'].map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setFilter(tab)}
            className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
              filter === tab
                ? 'bg-navy-900 text-white'
                : 'border border-slate-200 bg-white text-slate-600 hover:text-navy-900'
            }`}
          >
            {tab === 'all' ? 'All' : 'Unread'}
          </button>
        ))}
      </div>

      {errorMessage && (
        <ErrorMessage title="Error" message={errorMessage} />
      )}

      {loading ? (
        <LoadingIndicator label="Loading notifications..." />
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center">
          <Bell className="mx-auto h-8 w-8 text-slate-300" aria-hidden="true" />
          <p className="mt-2 text-sm font-medium text-slate-700">
            No notifications
          </p>
        </div>
      ) : (
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-xs">
          {items.map((n) => (
            <li
              key={n.id}
              className={`flex flex-col gap-2 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between ${
                !n.is_read ? 'bg-orange-50/40' : ''
              }`}
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-semibold text-navy-900">
                    {n.title}
                  </p>
                  {!n.is_read && <StatusBadge variant="admin" label="Unread" />}
                </div>
                <p className="text-xs text-slate-600">{n.message}</p>
                <p className="text-[11px] text-slate-400">
                  {formatDateTime(n.created_at)}
                </p>
              </div>
              {!n.is_read && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => handleMarkRead(n.id)}
                >
                  Mark Read
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
