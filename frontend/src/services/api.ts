const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api'
export type HealthResponse = { status: string; service: string; database: { status: string } }
export type Mode = 'beginner' | 'expert'
export type ChatMessage = { id: number; session_id: string; role: 'user' | 'assistant'; content: string; provider: string; model: string; created_at: string }
export type ChatSession = { id: string; title: string; mode: Mode; created_at: string; updated_at: string; messages?: ChatMessage[] }
export type AIStatus = { provider: string; model: string; simulated: boolean; ready: boolean }

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
    signal: AbortSignal.timeout(15000),
  })
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try { const body = await response.json() as { detail?: string }; detail = body.detail ?? detail } catch { /* retain status message */ }
    throw new Error(detail)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function getHealth(): Promise<HealthResponse> { return request('/health') }
export function getAIStatus(): Promise<AIStatus> { return request('/ai/status') }
export function listSessions(): Promise<ChatSession[]> { return request('/chat/sessions') }
export function createSession(mode: Mode): Promise<ChatSession> {
  return request('/chat/sessions', { method: 'POST', body: JSON.stringify({ mode }) })
}
export function getSession(id: string): Promise<ChatSession> { return request(`/chat/sessions/${id}`) }
export function deleteSession(id: string): Promise<void> { return request(`/chat/sessions/${id}`, { method: 'DELETE' }) }
export function sendMessage(id: string, content: string, externalDataConfirmed = false): Promise<ChatSession> {
  return request(`/chat/sessions/${id}/messages`, { method: 'POST', body: JSON.stringify({ content, external_data_confirmed: externalDataConfirmed }) })
}
