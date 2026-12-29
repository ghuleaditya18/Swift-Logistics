import { Plus, RefreshCw, Send } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import {
  Button,
  ErrorMessage,
  Input,
  LoadingIndicator,
  Select,
  StatusBadge,
  Table,
} from '../components/ui'
import {
  createCampaign,
  createSegment,
  createTemplate,
  launchCampaign,
  listCampaigns,
  listOutbox,
  listSegments,
  listTemplates,
  previewSegment,
  retryOutboxMessage,
} from '../services/campaignService'
import { extractApiError, formatDateTime } from '../utils/formatters'

const TABS = [
  { key: 'segments', label: 'Segments' },
  { key: 'templates', label: 'Templates' },
  { key: 'campaigns', label: 'Campaigns' },
  { key: 'outbox', label: 'Outbox' },
]

export function CampaignsPage() {
  const [tab, setTab] = useState('segments')
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)

  const [segments, setSegments] = useState([])
  const [templates, setTemplates] = useState([])
  const [campaigns, setCampaigns] = useState([])
  const [outbox, setOutbox] = useState([])
  const [previewInfo, setPreviewInfo] = useState(null)

  const [segForm, setSegForm] = useState({ name: '', priority: '', status: 'active' })
  const [tplForm, setTplForm] = useState({
    name: '',
    channel: 'sms',
    subject: '',
    body: 'Hello {{name}}, thanks for shipping with Swift Logistics!',
  })
  const [campForm, setCampForm] = useState({ name: '', segment_id: '', template_id: '' })

  const loadAll = useCallback(async () => {
    setLoading(true)
    setErrorMessage(null)
    try {
      const [segs, tpls, camps, ob] = await Promise.all([
        listSegments(),
        listTemplates(),
        listCampaigns(),
        listOutbox({ page: 1, pageSize: 50 }),
      ])
      setSegments(segs || [])
      setTemplates(tpls || [])
      setCampaigns(camps || [])
      setOutbox(ob.items || [])
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to load campaign data.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([
      listSegments(),
      listTemplates(),
      listCampaigns(),
      listOutbox({ page: 1, pageSize: 50 }),
    ])
      .then(([segs, tpls, camps, ob]) => {
        if (!active) return
        setSegments(segs || [])
        setTemplates(tpls || [])
        setCampaigns(camps || [])
        setOutbox(ob.items || [])
        setLoading(false)
      })
      .catch((error) => {
        if (!active) return
        setErrorMessage(extractApiError(error, 'Failed to load campaign data.'))
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const handleCreateSegment = async (e) => {
    e.preventDefault()
    try {
      const filters = {}
      if (segForm.status) filters.status = segForm.status
      if (segForm.priority) filters.priority = segForm.priority
      await createSegment({ name: segForm.name, filters })
      setSegForm({ name: '', priority: '', status: 'active' })
      setSuccessMessage('Segment created.')
      await loadAll()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to create segment.'))
    }
  }

  const handlePreview = async (id) => {
    try {
      const res = await previewSegment(id)
      setPreviewInfo(res)
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Preview failed.'))
    }
  }

  const handleCreateTemplate = async (e) => {
    e.preventDefault()
    try {
      await createTemplate(tplForm)
      setTplForm({ name: '', channel: 'sms', subject: '', body: '' })
      setSuccessMessage('Template created.')
      await loadAll()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to create template.'))
    }
  }

  const handleCreateCampaign = async (e) => {
    e.preventDefault()
    try {
      await createCampaign(campForm)
      setCampForm({ name: '', segment_id: '', template_id: '' })
      setSuccessMessage('Campaign draft created.')
      await loadAll()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to create campaign.'))
    }
  }

  const handleLaunch = async (id) => {
    try {
      const res = await launchCampaign(id)
      setSuccessMessage(
        `Queued ${res.queued_messages} message(s) in simulated outbox (${res.skipped_opted_out} opted-out skipped).`
      )
      await loadAll()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Failed to launch campaign.'))
    }
  }

  const handleRetry = async (id) => {
    try {
      await retryOutboxMessage(id)
      setSuccessMessage('Message re-queued in outbox.')
      await loadAll()
    } catch (error) {
      setErrorMessage(extractApiError(error, 'Retry failed.'))
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
            Segments &amp; Campaigns
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">
            Build opted-in audiences, manage templates, launch campaigns, and track outbox delivery (simulated mode).
          </p>
        </div>
        <Button type="button" variant="secondary" size="sm" onClick={loadAll}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Refresh</span>
        </Button>
      </div>

      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
              tab === t.key
                ? 'bg-navy-900 text-white'
                : 'text-slate-600 hover:bg-slate-100 hover:text-navy-900'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {errorMessage && <ErrorMessage title="Error" message={errorMessage} />}
      {successMessage && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
          {successMessage}
        </div>
      )}

      {loading ? (
        <LoadingIndicator label="Loading..." />
      ) : tab === 'segments' ? (
        <div className="space-y-4">
          <form
            onSubmit={handleCreateSegment}
            className="grid gap-2.5 rounded-xl border border-slate-200 bg-white p-3 sm:grid-cols-4 sm:items-end"
          >
            <Input
              label="Segment Name"
              required
              value={segForm.name}
              onChange={(e) => setSegForm((p) => ({ ...p, name: e.target.value }))}
            />
            <Select
              label="Status"
              value={segForm.status}
              options={[
                { value: 'active', label: 'Active' },
                { value: 'inactive', label: 'Inactive' },
              ]}
              onChange={(e) => setSegForm((p) => ({ ...p, status: e.target.value }))}
            />
            <Select
              label="Priority"
              value={segForm.priority}
              options={[
                { value: '', label: 'Any' },
                { value: 'vip', label: 'VIP' },
                { value: 'high', label: 'High' },
                { value: 'normal', label: 'Normal' },
              ]}
              onChange={(e) => setSegForm((p) => ({ ...p, priority: e.target.value }))}
            />
            <Button type="submit" variant="accent" size="sm">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Add Segment</span>
            </Button>
          </form>

          {previewInfo && (
            <div className="rounded-lg border border-orange-200 bg-orange-50/70 px-4 py-2.5 text-sm text-navy-900">
              Audience preview: <strong>{previewInfo.total_matching}</strong> opted-in customer(s) match this segment.
            </div>
          )}

          <Table
            caption="Segments"
            data={segments}
            columns={[
              { key: 'name', label: 'Name' },
              {
                key: 'filters',
                label: 'Filters',
                render: (s) => JSON.stringify(s.filters || {}),
              },
              {
                key: 'actions',
                label: 'Action',
                render: (s) => (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => handlePreview(s.id)}
                  >
                    Preview Audience
                  </Button>
                ),
              },
            ]}
            emptyState={<p className="text-sm text-slate-500">No segments yet.</p>}
          />
        </div>
      ) : tab === 'templates' ? (
        <div className="space-y-4">
          <form
            onSubmit={handleCreateTemplate}
            className="grid gap-2.5 rounded-xl border border-slate-200 bg-white p-3 sm:grid-cols-4 sm:items-end"
          >
            <Input
              label="Template Name"
              required
              value={tplForm.name}
              onChange={(e) => setTplForm((p) => ({ ...p, name: e.target.value }))}
            />
            <Select
              label="Channel"
              value={tplForm.channel}
              options={[
                { value: 'sms', label: 'SMS' },
                { value: 'email', label: 'Email' },
                { value: 'whatsapp', label: 'WhatsApp' },
              ]}
              onChange={(e) => setTplForm((p) => ({ ...p, channel: e.target.value }))}
            />
            <Input
              label="Body"
              required
              value={tplForm.body}
              onChange={(e) => setTplForm((p) => ({ ...p, body: e.target.value }))}
            />
            <Button type="submit" variant="accent" size="sm">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Add Template</span>
            </Button>
          </form>

          <Table
            caption="Templates"
            data={templates}
            columns={[
              { key: 'name', label: 'Name' },
              { key: 'channel', label: 'Channel' },
              { key: 'body', label: 'Body' },
            ]}
            emptyState={<p className="text-sm text-slate-500">No templates yet.</p>}
          />
        </div>
      ) : tab === 'campaigns' ? (
        <div className="space-y-4">
          <form
            onSubmit={handleCreateCampaign}
            className="grid gap-2.5 rounded-xl border border-slate-200 bg-white p-3 sm:grid-cols-4 sm:items-end"
          >
            <Input
              label="Campaign Name"
              required
              value={campForm.name}
              onChange={(e) => setCampForm((p) => ({ ...p, name: e.target.value }))}
            />
            <Select
              label="Segment"
              required
              value={campForm.segment_id}
              options={[
                { value: '', label: 'Select...' },
                ...segments.map((s) => ({ value: s.id, label: s.name })),
              ]}
              onChange={(e) => setCampForm((p) => ({ ...p, segment_id: e.target.value }))}
            />
            <Select
              label="Template"
              required
              value={campForm.template_id}
              options={[
                { value: '', label: 'Select...' },
                ...templates.map((t) => ({ value: t.id, label: t.name })),
              ]}
              onChange={(e) => setCampForm((p) => ({ ...p, template_id: e.target.value }))}
            />
            <Button type="submit" variant="accent" size="sm">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Create Draft</span>
            </Button>
          </form>

          <Table
            caption="Campaigns"
            data={campaigns}
            columns={[
              { key: 'name', label: 'Name' },
              {
                key: 'status',
                label: 'Status',
                render: (c) => (
                  <StatusBadge
                    variant={c.status === 'queued' ? 'active' : 'inactive'}
                    label={c.status}
                  />
                ),
              },
              {
                key: 'sent_at',
                label: 'Queued At',
                render: (c) => (c.sent_at ? formatDateTime(c.sent_at) : '—'),
              },
              {
                key: 'actions',
                label: 'Action',
                render: (c) => (
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    onClick={() => handleLaunch(c.id)}
                  >
                    <Send className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Launch</span>
                  </Button>
                ),
              },
            ]}
            emptyState={<p className="text-sm text-slate-500">No campaigns yet.</p>}
          />
        </div>
      ) : (
        <Table
          caption="Outbox"
          data={outbox}
          columns={[
            { key: 'recipient', label: 'Recipient' },
            {
              key: 'status',
              label: 'Delivery Status',
              render: (m) => <StatusBadge variant="manager" label={m.status} />,
            },
            { key: 'attempts', label: 'Attempts' },
            { key: 'error_message', label: 'Note' },
            {
              key: 'actions',
              label: 'Action',
              render: (m) => (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => handleRetry(m.id)}
                >
                  Retry
                </Button>
              ),
            },
          ]}
          emptyState={<p className="text-sm text-slate-500">Outbox is empty.</p>}
        />
      )}
    </div>
  )
}
