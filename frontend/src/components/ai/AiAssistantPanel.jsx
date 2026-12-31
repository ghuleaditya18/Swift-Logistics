import { Bot, Send, Sparkles, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  chatWithAi,
  confirmAiFollowUp,
  rejectAiFollowUp,
} from '../../services/aiService'
import { extractApiError } from '../../utils/formatters'
import { Button } from '../ui/Button'

const STARTER_PROMPTS = [
  'Show overdue follow-ups',
  'Show complaints',
  'Aaj ke pending follow-ups dikhao',
  'Classify: Shipment delayed by 3 days',
]

export function AiAssistantPanel() {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [actionBusyId, setActionBusyId] = useState(null)
  const bottomRef = useRef(null)

  useEffect(() => {
    if (open) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, open])

  const sendMessage = async (text) => {
    const trimmed = text.trim()
    if (!trimmed || sending) return

    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: 'user', text: trimmed },
    ])
    setInput('')
    setSending(true)

    try {
      const res = await chatWithAi({ message: trimmed })
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          text: res.reply,
          sources: res.sources || [],
          pendingAction: res.pending_action || null,
          isMock: res.is_mock,
          toolUsed: res.tool_used,
          actionStatus: null,
        },
      ])
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          isError: true,
          text: extractApiError(error, 'AI assistant is currently unavailable.'),
        },
      ])
    } finally {
      setSending(false)
    }
  }

  const handleConfirm = async (msgId, actionId) => {
    setActionBusyId(actionId)
    try {
      await confirmAiFollowUp(actionId, {})
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId ? { ...m, actionStatus: 'confirmed' } : m
        )
      )
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          isError: true,
          text: extractApiError(error, 'Failed to confirm action.'),
        },
      ])
    } finally {
      setActionBusyId(null)
    }
  }

  const handleReject = async (msgId, actionId) => {
    setActionBusyId(actionId)
    try {
      await rejectAiFollowUp(actionId)
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId ? { ...m, actionStatus: 'rejected' } : m
        )
      )
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          isError: true,
          text: extractApiError(error, 'Failed to reject action.'),
        },
      ])
    } finally {
      setActionBusyId(null)
    }
  }

  return (
    <>
      {/* Floating AI Toggle Button */}
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Open AI Assistant"
          className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full bg-navy-900 px-4 py-3 text-sm font-semibold text-white shadow-lg transition hover:bg-orange-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-600 cursor-pointer"
        >
          <Sparkles className="h-4 w-4 text-orange-400" aria-hidden="true" />
          <span className="hidden sm:inline">AI Assistant</span>
        </button>
      )}

      {/* Right-side Slide-over Panel */}
      {open && (
        <aside
          aria-label="AI Assistant"
          className="fixed inset-y-0 right-0 z-50 flex w-full max-w-sm flex-col border-l border-slate-200 bg-white shadow-2xl"
        >
          {/* Header */}
          <div className="flex h-14 shrink-0 items-center justify-between border-b border-navy-800 bg-navy-900 px-4 text-white">
            <div className="flex items-center gap-2">
              <Bot className="h-5 w-5 text-orange-400" aria-hidden="true" />
              <div className="leading-tight">
                <p className="text-sm font-semibold">Swift AI Assistant</p>
                <p className="text-[11px] text-slate-300">
                  English &amp; Hinglish supported
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close AI Assistant"
              className="rounded-lg p-1.5 text-slate-300 hover:bg-navy-800 hover:text-white cursor-pointer"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {/* Messages */}
          <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50/70 p-4">
            {messages.length === 0 ? (
              <div className="space-y-3 py-6 text-center">
                <Sparkles
                  className="mx-auto h-7 w-7 text-orange-500"
                  aria-hidden="true"
                />
                <p className="text-sm font-semibold text-navy-900">
                  How can I help today?
                </p>
                <div className="flex flex-col gap-1.5">
                  {STARTER_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => sendMessage(prompt)}
                      className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs text-slate-700 transition hover:border-orange-400 hover:text-navy-900 cursor-pointer"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex flex-col ${
                    msg.role === 'user' ? 'items-end' : 'items-start'
                  }`}
                >
                  <div
                    className={`max-w-[90%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                      msg.role === 'user'
                        ? 'bg-navy-900 text-white'
                        : msg.isError
                          ? 'border border-rose-200 bg-rose-50 text-rose-700'
                          : 'border border-slate-200 bg-white text-slate-800 shadow-2xs'
                    }`}
                  >
                    {msg.isMock && (
                      <span className="mb-1 inline-block rounded bg-orange-50 px-1.5 py-0.5 text-[10px] font-medium text-orange-700">
                        Mock preview
                      </span>
                    )}
                    <p>{msg.text}</p>

                    {msg.sources?.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1 border-t border-slate-100 pt-2">
                        {msg.sources.map((src) => (
                          <Link
                            key={`${src.type}-${src.id}`}
                            to={src.path}
                            className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-medium text-navy-900 hover:border-orange-400 hover:text-orange-700"
                          >
                            {src.label}
                          </Link>
                        ))}
                      </div>
                    )}

                    {msg.pendingAction && (
                      <div className="mt-2 space-y-2 rounded-lg border border-orange-200 bg-orange-50/70 p-2">
                        <p className="font-semibold text-navy-900">
                          {msg.pendingAction.summary}
                        </p>
                        {msg.actionStatus ? (
                          <p className="text-[11px] font-medium capitalize text-emerald-700">
                            Action {msg.actionStatus}.
                          </p>
                        ) : (
                          <div className="flex gap-1.5">
                            <Button
                              type="button"
                              variant="accent"
                              size="sm"
                              loading={
                                actionBusyId === msg.pendingAction.action_id
                              }
                              onClick={() =>
                                handleConfirm(
                                  msg.id,
                                  msg.pendingAction.action_id
                                )
                              }
                            >
                              Confirm
                            </Button>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              disabled={
                                actionBusyId === msg.pendingAction.action_id
                              }
                              onClick={() =>
                                handleReject(
                                  msg.id,
                                  msg.pendingAction.action_id
                                )
                              }
                            >
                              Reject
                            </Button>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
            {sending && (
              <p className="text-xs text-slate-500">Thinking...</p>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Input */}
          <form
            onSubmit={(event) => {
              event.preventDefault()
              sendMessage(input)
            }}
            className="flex shrink-0 items-center gap-2 border-t border-slate-200 bg-white p-3"
          >
            <input
              type="text"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Ask in English or Hinglish..."
              className="crm-input h-9 flex-1 rounded-lg border border-slate-200 bg-slate-100/75 px-3 text-[13px] text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:bg-white focus:outline-none"
            />
            <Button
              type="submit"
              variant="accent"
              size="sm"
              disabled={!input.trim() || sending}
              aria-label="Send message"
            >
              <Send className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </form>
        </aside>
      )}
    </>
  )
}
