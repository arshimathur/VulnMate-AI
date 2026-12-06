import { FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Bot, MessageSquare, Plus, Send, ShieldCheck, Sparkles, Trash2, X } from 'lucide-react'
import { AIStatus, ApiRequestError, ChatMessage, ChatSession, Mode, createSession, deleteSession, getAIStatus, getSession, listSessions, sendMessage } from '../services/api'
import { canSendChatMessage, getProviderCooldownSeconds, getRemainingCooldownSeconds } from '../services/chatCooldown'

export function AIMentorPage({ initialPrompt, onPromptConsumed }: { initialPrompt?: string | null; onPromptConsumed?: () => void } = {}) {
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [selected, setSelected] = useState<ChatSession | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [mode, setMode] = useState<Mode>('beginner')
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null)
  const [providerStatusChecked, setProviderStatusChecked] = useState(false)
  const [providerLabel, setProviderLabel] = useState('Checking AI provider…')
  const [externalProvider, setExternalProvider] = useState(false)
  const [externalDataConfirmed, setExternalDataConfirmed] = useState(false)
  const [retryDeadline, setRetryDeadline] = useState<number | null>(null)
  const [retryRemaining, setRetryRemaining] = useState(0)
  const [historyOpen, setHistoryOpen] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const historyToggleRef = useRef<HTMLButtonElement>(null)
  const historyWasOpen = useRef(false)

  const refreshSessions = useCallback(async () => setSessions(await listSessions()), [])
  useEffect(() => {
    let active = true
    setLoading(true)
    Promise.all([listSessions(), getAIStatus()]).then(([items, status]) => {
      if (!active) return
      setSessions(items)
      setAiStatus(status)
      setProviderStatusChecked(true)
      setProviderLabel(status.ready ? `${status.provider} · ${status.model} · ${status.simulated ? 'simulated' : 'live'}` : `${status.provider} · not configured`)
      setExternalProvider(status.ready && !status.simulated)
    }).catch((reason: unknown) => {
      if (active) {
        setProviderStatusChecked(true)
        setProviderLabel('AI provider status unavailable')
        setError(reason instanceof Error ? reason.message : 'Could not load AI Mentor.')
      }
    })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, sending])
  useEffect(() => {
    if (retryDeadline === null) return
    const updateCountdown = () => {
      const remaining = getRemainingCooldownSeconds(retryDeadline)
      setRetryRemaining(remaining)
      if (remaining === 0) setRetryDeadline(null)
    }
    updateCountdown()
    const timer = window.setInterval(updateCountdown, 1000)
    return () => window.clearInterval(timer)
  }, [retryDeadline])
  useEffect(() => {
    if (!historyOpen) {
      if (historyWasOpen.current) historyToggleRef.current?.focus()
      historyWasOpen.current = false
      return
    }
    historyWasOpen.current = true
    document.querySelector<HTMLButtonElement>('#mentor-conversation-history .conversation-close')?.focus()
    const handleHistoryKeys = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setHistoryOpen(false); return }
      if (event.key !== 'Tab') return
      const drawer = document.getElementById('mentor-conversation-history')
      const items = drawer?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],select:not(:disabled),input:not(:disabled)')
      if (!items?.length) return
      const first = items[0]; const last = items[items.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
    }
    window.addEventListener('keydown', handleHistoryKeys)
    return () => window.removeEventListener('keydown', handleHistoryKeys)
  }, [historyOpen])
  useEffect(() => {
    if (!initialPrompt) return
    setSelected(null)
    setMessages([])
    setDraft(initialPrompt)
    setError('')
    setExternalDataConfirmed(false)
    onPromptConsumed?.()
  }, [initialPrompt, onPromptConsumed])

  async function openSession(session: ChatSession) {
    setHistoryOpen(false)
    setSelected(session); setMode(session.mode); setExternalDataConfirmed(false); setError(''); setLoading(true)
    try { const detail = await getSession(session.id); setSelected(detail); setMessages(detail.messages ?? []) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not load conversation.') }
    finally { setLoading(false) }
  }

  const providerBadge = !providerStatusChecked
    ? 'CHECKING PROVIDER'
    : !aiStatus
      ? 'STATUS UNAVAILABLE'
      : !aiStatus.ready
        ? 'PROVIDER NOT READY'
        : aiStatus.simulated
          ? 'SIMULATED MOCK'
          : 'LIVE AI'
  const canSend = canSendChatMessage(draft, sending, retryRemaining)
  function startNew() { setSelected(null); setMessages([]); setDraft(''); setExternalDataConfirmed(false); setError(''); setHistoryOpen(false) }
  function switchMode(nextMode: Mode) {
    if (mode === nextMode) return
    startNew()
    setMode(nextMode)
  }

  async function removeSession(event: React.MouseEvent, session: ChatSession) {
    event.stopPropagation(); setError('')
    try {
      await deleteSession(session.id)
      setSessions((current) => current.filter((item) => item.id !== session.id))
      if (selected?.id === session.id) startNew()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not delete conversation.') }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const content = draft.trim()
    if (!canSend) return
    if (externalProvider && !externalDataConfirmed) { setError('Confirm that this prompt and conversation history contain no credentials or confidential client data before sending it to an external AI provider.'); return }
    setSending(true); setError('')
    try {
      let session = selected
      if (!session) session = await createSession(mode)
      const updated = await sendMessage(session.id, content, externalDataConfirmed)
      setSelected(updated); setMode(updated.mode); setMessages(updated.messages ?? []); setDraft(''); setExternalDataConfirmed(false)
      await refreshSessions()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not send message.')
      if (reason instanceof ApiRequestError) {
        const cooldown = getProviderCooldownSeconds(reason.providerErrorCode, reason.retryAfterSeconds)
        if (cooldown > 0) {
          setRetryRemaining(cooldown)
          setRetryDeadline(Date.now() + cooldown * 1000)
        }
      }
    }
    finally { setSending(false) }
  }

  return <div className="mentor-layout">
    {historyOpen && <button className="conversation-backdrop" type="button" aria-label="Close conversation history" onClick={() => setHistoryOpen(false)} />}
    <aside id="mentor-conversation-history" className={`conversation-rail${historyOpen ? ' history-open' : ''}`} aria-label="Conversation history" role={historyOpen ? 'dialog' : undefined} aria-modal={historyOpen || undefined}><div className="conversation-title"><div><span className="eyebrow">AI SECURITY MENTOR</span><h2>Conversations</h2></div><button className="mentor-new-button" aria-label="New conversation" onClick={startNew}><Plus size={17} /></button><button className="conversation-close" aria-label="Close conversation history" onClick={() => setHistoryOpen(false)}><X size={18}/></button></div>
      <button className="new-conversation" onClick={startNew}><Plus size={15} /> New conversation</button>
      <div className="conversation-list">{sessions.map((session) => <div key={session.id} className={`conversation-item ${selected?.id === session.id ? 'selected' : ''}`}><button className="conversation-open" onClick={() => void openSession(session)}><MessageSquare size={15} /><span>{session.title}</span></button><button className="conversation-delete" onClick={(event) => void removeSession(event, session)} aria-label={`Delete ${session.title}`}><Trash2 size={13} /></button></div>)}{sessions.length === 0 && <p className="conversation-empty">Your saved conversations will appear here.</p>}</div>
      <div className="mock-rail-note"><span className="mock-indicator"><Bot size={14} /></span><div><b>{aiStatus?.simulated ? 'Mock provider' : aiStatus?.ready ? `${aiStatus.provider} provider` : providerStatusChecked ? 'Provider unavailable' : 'Checking provider'}</b><small>{aiStatus?.simulated ? 'Simulated responses only' : aiStatus?.ready ? 'Live AI responses' : 'AI status not confirmed'}</small></div></div>
    </aside>
    <section className="mentor-chat"><header className="mentor-chat-header"><button ref={historyToggleRef} className="mobile-history-toggle" type="button" aria-label="Open conversation history" aria-controls="mentor-conversation-history" aria-expanded={historyOpen} onClick={() => setHistoryOpen(true)}><MessageSquare size={17}/></button><div className="mentor-heading-icon"><Bot size={18} /></div><div className="mentor-title-copy"><h2>AI Security Mentor</h2><p>Ask questions and learn at your pace.</p></div><span className={`simulated-badge ${!providerStatusChecked || !aiStatus?.ready ? 'neutral' : aiStatus.simulated ? '' : 'live'}`}><span /> {providerBadge}</span></header>
      <div className="mentor-mode-row"><span>Learning mode</span><div className="mode-control"><button className={mode === 'beginner' ? 'active' : ''} onClick={() => switchMode('beginner')} disabled={loading || sending}>Beginner</button><button className={mode === 'expert' ? 'active' : ''} onClick={() => switchMode('expert')} disabled={loading || sending}>Expert</button></div><span className="provider-label"><Sparkles size={13} /> {providerLabel}</span></div>
      <div className="chat-scroll">{messages.length === 0 && !loading ? <div className="mentor-welcome"><div className="welcome-bot"><Bot size={27} /></div><span className="eyebrow">A SAFE SPACE TO LEARN</span><h3>What would you like to understand?</h3><p>Explore security concepts with a mentor that adapts to your experience.</p><div className="suggestion-grid"><button onClick={() => setDraft('What is the principle of least privilege?')}>What is least privilege?</button><button onClick={() => setDraft('How does input validation help prevent security issues?')}>Explain input validation</button></div></div> : <div className="message-stack">{messages.map((message) => <MessageBubble key={message.id} message={message} />)}{sending && <div className="chat-message assistant"><div className="message-avatar"><Bot size={15} /></div><div className="message-body"><b>VulnMate Mentor</b><div className="typing-indicator">Thinking<span>·</span><span>·</span><span>·</span></div></div></div>}<div ref={endRef} /></div>}
        {loading && <div className="chat-loading">Loading conversation…</div>}
      </div>
      {error && <div role="alert" className="mentor-error">{error}</div>}
      {retryRemaining > 0 && <div role="status" className="mentor-error">You can retry in {Math.floor(retryRemaining / 60)}:{String(retryRemaining % 60).padStart(2, '0')}. Your prompt is still in the composer; click Send when the countdown ends.</div>}
      {externalProvider && <label className="external-data-confirm"><input type="checkbox" checked={externalDataConfirmed} onChange={(event) => setExternalDataConfirmed(event.target.checked)} />I confirm this message and included conversation history contain no API keys, private credentials, or confidential client data. I will use only public, synthetic, or sanitized content.</label>}
      <form className="composer" onSubmit={(event) => void submit(event)}><textarea aria-label="Message the AI Mentor" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Ask a security question…" maxLength={8000} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void submit(event as unknown as FormEvent) } }} /><div className="composer-footer"><span>{draft.length}/8000 · Shift + Enter for a new line</span><button type="submit" disabled={!canSend || (externalProvider && !externalDataConfirmed)} aria-label="Send message"><Send size={16} /></button></div></form>
      <div className="mentor-disclaimer"><ShieldCheck size={13} /> {aiStatus?.simulated ? 'Simulated educational responses only.' : aiStatus?.ready ? 'AI-generated educational guidance. Verify before applying it to systems you are authorized to test.' : 'Provider status is unavailable. Verify AI guidance before applying it to systems you are authorized to test.'}</div>
    </section>
  </div>
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const assistant = message.role === 'assistant'
  return <div className={`chat-message ${assistant ? 'assistant' : 'user'}`}><div className="message-avatar">{assistant ? <Bot size={15} /> : 'JD'}</div><div className="message-body"><div className="message-author">{assistant ? 'VulnMate Mentor' : 'You'} {assistant && <span>{message.provider === 'mock' ? 'SIMULATED' : 'LIVE'}</span>}</div><div className="message-content">{message.content}</div></div></div>
}
