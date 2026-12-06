import { parseRetryAfterSeconds } from './chatCooldown'
import { addWorkspaceHeader, persistWorkspaceSelection, restoreWorkspaceSelection } from './workspaceSelection'
import type { WorkspaceSelectionStorage } from './workspaceSelection'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api'
export type HealthResponse = { status: string; service: string; database: { status: string } }
export type Mode = 'beginner' | 'expert'
export type ChatMessage = { id: number; session_id: string; role: 'user' | 'assistant'; content: string; provider: string; model: string; created_at: string }
export type ChatSession = { id: string; title: string; mode: Mode; created_at: string; updated_at: string; messages?: ChatMessage[] }
export type AIStatus = { provider: string; model: string; simulated: boolean; ready: boolean }
export type AuthWorkspace = { id: string; name: string; role: 'owner' | 'member' }
export type AuthResponse = { user: { id: string; email: string; name: string | null }; workspaces: AuthWorkspace[]; csrf_token: string }
export type WorkspaceRole = AuthWorkspace['role']
export type WorkspaceMember = { user_id: string; email: string; role: WorkspaceRole; created_at: string }
export type AssetType = 'domain' | 'ip' | 'web_app'
export type AssetStatus = 'active' | 'archived'
export type Asset = {
  id: string; workspace_id: string; asset_type: AssetType; canonical_value: string; display_value: string
  display_name: string | null; description: string | null; status: AssetStatus; created_by_user_id: string
  created_at: string; updated_at: string
}
export type AssetList = { items: Asset[]; total: number; limit: number; offset: number }
export type AssetScopeSummary = {
  id: string; asset_id: string | null; status: 'draft' | 'active' | 'revoked'; effective_status: 'draft' | 'active' | 'expired' | 'revoked'
  expires_at: string | null; created_at: string; updated_at: string
}
export type ScopeStatus = 'draft' | 'active' | 'revoked'
export type EffectiveScopeStatus = ScopeStatus | 'expired'
export type ScopeRuleType = 'domain' | 'ip' | 'cidr' | 'web_url'
export type ScopeRuleEffect = 'include' | 'exclude'
export type ScopeRule = { id: string; rule_type: ScopeRuleType; effect: ScopeRuleEffect; canonical_value: string; created_at: string }
export type EvidenceType = 'contract_reference' | 'ticket_reference' | 'email_reference' | 'other_reference'
export type AuthorizationEvidence = {
  id: string; evidence_type: EvidenceType; reference_code: string; valid_from: string | null
  expires_at: string | null; created_by_user_id: string; created_at: string
}
export type Scope = {
  id: string; workspace_id: string; asset_id: string | null; status: ScopeStatus; effective_status: EffectiveScopeStatus
  expires_at: string | null; activated_at: string | null; revoked_at: string | null
  private_network_acknowledged_at: string | null; private_network_acknowledged_by_user_id: string | null
  created_by_user_id: string; created_at: string; updated_at: string; rules: ScopeRule[]; evidence: AuthorizationEvidence[]
}
export type ScopeList = { items: Scope[]; total: number; limit: number; offset: number }
export type AssetListFilters = { limit?: number; offset?: number; asset_type?: AssetType; status?: AssetStatus; search?: string }
export type ScopeListFilters = { limit?: number; offset?: number; status?: EffectiveScopeStatus }
export type AssessmentStatus = 'draft' | 'pending_authorization' | 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
export type AssessmentType = 'web_baseline' | 'tls_observation' | 'configuration_review'
export type Assessment = {
  id: string; workspace_id: string; asset_id: string; scope_id: string; created_by_user_id: string
  assessment_type: AssessmentType; target_type: string; target_value: string; status: AssessmentStatus
  authorization_confirmed_at: string | null; started_at: string | null; completed_at: string | null
  failure_code: string | null; findings_count: number; risk_summary: string | null; created_at: string; updated_at: string
}
export type AssessmentList = { items: Assessment[]; total: number; limit: number; offset: number }
export type FindingSeverity = 'critical' | 'high' | 'medium' | 'low' | 'informational' | 'unknown'
export type FindingStatus = 'open' | 'confirmed' | 'in_progress' | 'fixed' | 'accepted_risk' | 'false_positive'
export type FindingEvent = { id: string; event_type: string; previous_status: string | null; new_status: string | null; created_at: string }
export type Finding = {
  id: string; workspace_id: string; assessment_id: string | null; asset_id: string; created_by_user_id: string
  title: string; description: string; evidence: string | null; evidence_source: string; severity: FindingSeverity
  cvss_score: number | null; cvss_version: string | null; cvss_verified: boolean; cwe_id: string | null
  cwe_verified: boolean; owasp_category: string | null; affected_component: string | null; root_cause: string | null; impact: string | null
  remediation: string | null; verification_guidance: string | null; status: FindingStatus; remediation_notes: string | null
  fix_verified: boolean; first_detected_at: string; last_detected_at: string; created_at: string; updated_at: string; events: FindingEvent[]
}
export type FindingList = { items: Finding[]; total: number; counts: Record<string, number>; limit: number; offset: number }
export type LearningProgressResponse = {
  curriculum_version: string; completed_lessons: string[]; legacy_completed_lessons: string[]; bookmarks: string[]; legacy_quiz_scores: Record<string, number>
  legacy_lab_state: Record<string, Record<string, unknown>>; last_lesson_id: string | null; lesson_activity_at: Record<string, string>
  exercise_steps: Record<string, number>
  updated_at: string | null; quiz_attempts: number; quiz_best_scores: Record<string, number>; lab_state: Record<string, LearningLabAttempt>
  achievements: Array<{ achievement_id: string; earned_at: string }>; legacy_imported: boolean
}
export type LearningLabAttempt = {
  attempt_id: string; lab_id: string; status: 'in_progress' | 'completed'; challenge_complete: boolean
  challenge_correct: number; challenge_total: number; hints_used: number; fix_verified: boolean; started_at: string; completed_at: string | null
}
export type LearningActivityRecord = { id: string; event_type: string; lesson_id: string | null; score: number | null; occurred_at: string }
export type QuizAttemptResult = { id: string; quiz_id: string; topic_id: string; curriculum_version: string; score: number; total_questions: number; correct_answers: number; attempted_at: string }
export type ReportSummary = { report_id: string; report_type: 'assessment' | 'finding'; title: string; status: string; generated_on_demand: boolean; created_at: string; asset_id: string; asset_label: string; finding_count: number }
export type ReportIndex = { assessment_reports: ReportSummary[]; finding_reports: ReportSummary[] }
export type ActivityRecord = { id: string; category: 'assessment' | 'finding' | 'workspace' | 'learning' | 'security'; event_type: string; occurred_at: string; target_type: string | null; target_id: string | null; actor_user_id: string | null; lesson_id: string | null; score: number | null }
export type ActivityList = { items: ActivityRecord[]; total: number; limit: number; offset: number }
export type OverviewAnalytics = { assets: Record<string, number>; scopes: Record<string, number>; assessments: Record<string, number>; findings_by_severity: Record<string, number>; findings_by_status: Record<string, number>; remediation: Record<string, number>; learning: Record<string, number | string | null>; recent_activity: ActivityRecord[] }

const DEFAULT_REQUEST_TIMEOUT_MS = 15_000
const CHAT_MESSAGE_TIMEOUT_MS = 105_000

export class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly retryAfterSeconds: number | null,
    readonly providerErrorCode: string | null,
  ) {
    super(message)
    this.name = 'ApiRequestError'
  }
}

let csrfToken: string | null = null
let activeWorkspaceId: string | null = null
let authorizedWorkspaceIds: string[] = []
let activeUserId: string | null = null

function workspaceStorage(): WorkspaceSelectionStorage {
  try { return window.localStorage } catch {
    return { getItem: () => null, setItem: () => undefined, removeItem: () => undefined }
  }
}

function rememberAuth(auth: AuthResponse): AuthResponse {
  csrfToken = auth.csrf_token
  activeUserId = auth.user.id
  authorizedWorkspaceIds = auth.workspaces.map((workspace) => workspace.id)
  activeWorkspaceId = restoreWorkspaceSelection(activeUserId, authorizedWorkspaceIds, workspaceStorage())
  return auth
}

export function getActiveWorkspaceId(): string | null { return activeWorkspaceId }
export function selectWorkspace(id: string): boolean {
  if (!authorizedWorkspaceIds.includes(id)) return false
  activeWorkspaceId = id
  if (activeUserId) persistWorkspaceSelection(activeUserId, id, workspaceStorage())
  return true
}

async function request<T>(
  path: string,
  init?: RequestInit,
  options: { timeoutMs?: number; timeoutMessage?: string } = {},
): Promise<T> {
  let response: Response
  const method = (init?.method ?? 'GET').toUpperCase()
  const headers = new Headers(init?.headers)
  headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && !path.endsWith('/auth/login') && !path.endsWith('/auth/register') && csrfToken) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  addWorkspaceHeader(headers, activeWorkspaceId)
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      credentials: 'include',
      headers,
      signal: AbortSignal.timeout(options.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS),
    })
  } catch (reason) {
    const errorName = reason instanceof Error ? reason.name : ''
    if (options.timeoutMessage && (errorName === 'AbortError' || errorName === 'TimeoutError')) {
      throw new Error(options.timeoutMessage)
    }
    throw reason
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = await response.json() as { detail?: string | { message?: string } }
      if (typeof body.detail === 'string') detail = body.detail
      else if (body.detail && typeof body.detail.message === 'string') detail = body.detail.message
    } catch { /* retain status message */ }
    throw new ApiRequestError(
      detail,
      response.status,
      parseRetryAfterSeconds(response.headers.get('Retry-After')),
      response.headers.get('X-AI-Error-Code'),
    )
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

async function download(path: string, filename: string): Promise<void> {
  const headers = new Headers()
  addWorkspaceHeader(headers, activeWorkspaceId)
  const response = await fetch(`${API_BASE_URL}${path}`, { credentials: 'include', headers, signal: AbortSignal.timeout(DEFAULT_REQUEST_TIMEOUT_MS) })
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try { const body = await response.json() as { detail?: string }; if (body.detail) detail = body.detail } catch { /* generic response */ }
    throw new Error(detail)
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url; link.download = filename; link.click()
  URL.revokeObjectURL(url)
}

export function getHealth(): Promise<HealthResponse> { return request('/health') }
export function getOverviewAnalytics(): Promise<OverviewAnalytics> { return request('/analytics/overview') }
export function getActivity(filters: { limit?: number; offset?: number; category?: ActivityRecord['category'] | ''; date_from?: string; date_to?: string } = {}): Promise<ActivityList> {
  return request(`/activity${queryString(filters)}`)
}
export function getReports(): Promise<ReportIndex> { return request('/reports') }
export function getAssessmentReport(id: string): Promise<Record<string, any>> { return request(`/reports/assessments/${encodeURIComponent(id)}`) }
export function getFindingReport(id: string): Promise<Record<string, any>> { return request(`/reports/findings/${encodeURIComponent(id)}`) }
export function downloadAssessmentReport(id: string): Promise<void> { return download(`/reports/assessments/${encodeURIComponent(id)}/pdf`, `assessment-${id}.pdf`) }
export function downloadFindingReport(id: string): Promise<void> { return download(`/reports/findings/${encodeURIComponent(id)}/pdf`, `finding-${id}.pdf`) }
export function downloadFindingsCsv(): Promise<void> { return download('/reports/export/findings.csv', 'vulnmate-findings.csv') }
export function getAIStatus(): Promise<AIStatus> { return request('/ai/status') }
export async function login(email: string, password: string): Promise<AuthResponse> {
  return rememberAuth(await request<AuthResponse>(
    '/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) },
  ))
}
export async function registerAccount(input: { name: string; email: string; password: string; password_confirmation: string }): Promise<AuthResponse> {
  return rememberAuth(await request<AuthResponse>(
    '/auth/register', { method: 'POST', body: JSON.stringify(input) },
  ))
}
export async function getCurrentUser(): Promise<AuthResponse> {
  return rememberAuth(await request<AuthResponse>('/auth/me'))
}
export async function logout(): Promise<void> {
  try { await request<void>('/auth/logout', { method: 'POST' }) }
  finally { csrfToken = null; activeWorkspaceId = null; authorizedWorkspaceIds = []; activeUserId = null }
}
export function listSessions(): Promise<ChatSession[]> { return request('/chat/sessions') }
export function createSession(mode: Mode): Promise<ChatSession> {
  return request('/chat/sessions', { method: 'POST', body: JSON.stringify({ mode }) })
}
export function getSession(id: string): Promise<ChatSession> { return request(`/chat/sessions/${id}`) }
export function deleteSession(id: string): Promise<void> { return request(`/chat/sessions/${id}`, { method: 'DELETE' }) }
export function sendMessage(id: string, content: string, externalDataConfirmed = false): Promise<ChatSession> {
  return request(
    `/chat/sessions/${id}/messages`,
    { method: 'POST', body: JSON.stringify({ content, external_data_confirmed: externalDataConfirmed }) },
    { timeoutMs: CHAT_MESSAGE_TIMEOUT_MS, timeoutMessage: 'The AI response took too long. Please try again.' },
  )
}

function queryString(values: Record<string, string | number | undefined>): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value !== undefined && value !== '') query.set(key, String(value))
  const encoded = query.toString()
  return encoded ? `?${encoded}` : ''
}

export function listAssets(filters: AssetListFilters = {}): Promise<AssetList> {
  return request(`/assets${queryString({ limit: filters.limit, offset: filters.offset, asset_type: filters.asset_type, status: filters.status, search: filters.search })}`)
}
export function createAsset(input: { asset_type: AssetType; value: string; display_name?: string | null; description?: string | null }): Promise<Asset> {
  return request('/assets', { method: 'POST', body: JSON.stringify(input) })
}
export function getAsset(id: string): Promise<Asset> { return request(`/assets/${encodeURIComponent(id)}`) }
export function updateAsset(id: string, changes: { display_name?: string | null; description?: string | null }): Promise<Asset> {
  return request(`/assets/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(changes) })
}
export function archiveAsset(id: string): Promise<Asset> {
  return request(`/assets/${encodeURIComponent(id)}/archive`, { method: 'POST' })
}
export function listAssetScopes(id: string): Promise<AssetScopeSummary[]> {
  return request(`/assets/${encodeURIComponent(id)}/scopes`)
}

export function listScopes(filters: ScopeListFilters = {}): Promise<ScopeList> {
  return request(`/scopes${queryString({ limit: filters.limit, offset: filters.offset, status: filters.status })}`)
}
export function listEligibleScopesForAsset(assetId: string): Promise<Scope[]> {
  return request(`/scopes/eligible-for-asset${queryString({ asset_id: assetId })}`)
}

export function listAssessments(filters: { limit?: number; offset?: number; status?: AssessmentStatus } = {}): Promise<AssessmentList> {
  return request(`/assessments${queryString({ limit: filters.limit, offset: filters.offset, status: filters.status })}`)
}
export function createAssessment(input: { asset_id: string; scope_id: string; assessment_type: AssessmentType }): Promise<Assessment> {
  return request('/assessments', { method: 'POST', body: JSON.stringify(input) })
}
export function getAssessment(id: string): Promise<Assessment> { return request(`/assessments/${encodeURIComponent(id)}`) }
export function confirmAssessmentAuthorization(id: string): Promise<Assessment> {
  return request(`/assessments/${encodeURIComponent(id)}/authorize`, { method: 'POST', body: JSON.stringify({ confirm_authorization: true }) })
}
export function startAssessment(id: string): Promise<Assessment> {
  return request(`/assessments/${encodeURIComponent(id)}/start`, { method: 'POST' })
}
export function cancelAssessment(id: string): Promise<Assessment> {
  return request(`/assessments/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
}
export function listFindings(filters: { limit?: number; offset?: number; severity?: FindingSeverity; status?: FindingStatus; asset_id?: string; search?: string; sort?: string } = {}): Promise<FindingList> {
  return request(`/findings${queryString({ limit: filters.limit, offset: filters.offset, severity: filters.severity, status: filters.status, asset_id: filters.asset_id, search: filters.search, sort: filters.sort })}`)
}
export function getFinding(id: string): Promise<Finding> { return request(`/findings/${encodeURIComponent(id)}`) }
export function createFinding(input: { asset_id: string; assessment_id?: string | null; title: string; description: string; evidence?: string | null; severity?: FindingSeverity; cvss_score?: number | null; cvss_version?: string | null; cwe_id?: string | null; owasp_category?: string | null; affected_component?: string | null; root_cause?: string | null; impact?: string | null; remediation?: string | null; verification_guidance?: string | null }): Promise<Finding> {
  return request('/findings', { method: 'POST', body: JSON.stringify(input) })
}
export function updateFinding(id: string, input: { status?: FindingStatus; remediation_notes?: string | null }): Promise<Finding> {
  return request(`/findings/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(input) })
}
export function requestFindingVerification(id: string): Promise<Finding> {
  return request(`/findings/${encodeURIComponent(id)}/request-verification`, { method: 'POST' })
}
export function analyzeFinding(id: string, input: { mode: Mode; external_data_confirmed: boolean }): Promise<{ provider: string; model: string; simulated: boolean; advisory: true; analysis: string }> {
  return request(`/findings/${encodeURIComponent(id)}/analysis`, { method: 'POST', body: JSON.stringify(input) }, { timeoutMs: CHAT_MESSAGE_TIMEOUT_MS, timeoutMessage: 'The AI analysis took too long. Please try again.' })
}

export function getLearningProgress(): Promise<LearningProgressResponse> { return request('/learning/progress') }
export function getLearningActivity(limit = 30): Promise<LearningActivityRecord[]> { return request(`/learning/activity${queryString({ limit })}`) }
export function getLearningAchievements(): Promise<Array<{ achievement_id: string; earned_at: string }>> { return request('/learning/achievements') }
export function recordLearningAccess(lessonId: string, eventId: string): Promise<LearningProgressResponse> {
  return request(`/learning/lessons/${encodeURIComponent(lessonId)}/access`, { method: 'POST', body: JSON.stringify({ event_id: eventId }) })
}
export function completeLearningLesson(lessonId: string): Promise<LearningProgressResponse> {
  return request(`/learning/lessons/${encodeURIComponent(lessonId)}/complete`, { method: 'POST' })
}
export function updateLearningBookmarks(bookmarks: string[]): Promise<LearningProgressResponse> {
  return request('/learning/progress/bookmarks', { method: 'PUT', body: JSON.stringify({ bookmarks }) })
}
export function updateLearningExerciseProgress(exerciseId: string, completedSteps: number): Promise<LearningProgressResponse> {
  return request(`/learning/progress/exercises/${encodeURIComponent(exerciseId)}`, { method: 'PUT', body: JSON.stringify({ completed_steps: completedSteps }) })
}
export function importLegacyLearningProgress(input: {
  source_id: string; completed_lessons: string[]; bookmarks: string[]; quiz_scores: Record<string, number>
  lab_state: Record<string, Record<string, unknown>>; exercise_steps: Record<string, number>
  lesson_activity_at: Record<string, string>
}): Promise<LearningProgressResponse> {
  return request('/learning/progress/import-legacy', { method: 'POST', body: JSON.stringify(input) })
}
export function submitLearningQuiz(quizId: string, requestId: string, selectedOptions: number[]): Promise<QuizAttemptResult> {
  return request(`/learning/quizzes/${encodeURIComponent(quizId)}/attempts`, { method: 'POST', body: JSON.stringify({ request_id: requestId, selected_options: selectedOptions }) })
}
export function startLearningLab(labId: string, clientAttemptId: string): Promise<LearningLabAttempt> {
  return request(`/learning/labs/${encodeURIComponent(labId)}/attempts`, { method: 'POST', body: JSON.stringify({ client_attempt_id: clientAttemptId }) })
}
export function updateLearningLab(labId: string, attemptId: string, input: { selected_options?: number[]; hinted_question_ids?: number[]; verify_fix?: boolean }): Promise<LearningLabAttempt> {
  return request(`/learning/labs/${encodeURIComponent(labId)}/attempts/${encodeURIComponent(attemptId)}`, { method: 'PATCH', body: JSON.stringify(input) })
}
export function listLearningQuizHistory(topicId?: string): Promise<{ items: QuizAttemptResult[]; performance: Array<{ topic_id: string; attempt_count: number; best_score: number; latest_score: number }> }> {
  return request(`/learning/quizzes/history${queryString({ topic_id: topicId })}`)
}
export function getLearningQuizAttempt(requestId: string): Promise<QuizAttemptResult> { return request(`/learning/quizzes/attempts/${encodeURIComponent(requestId)}`) }
export function listLearningLabHistory(): Promise<{ items: LearningLabAttempt[] }> { return request('/learning/labs/history') }
export function createScope(input: { asset_id?: string | null; expires_at?: string | null }): Promise<Scope> {
  return request('/scopes', { method: 'POST', body: JSON.stringify(input) })
}
export function getScope(id: string): Promise<Scope> { return request(`/scopes/${encodeURIComponent(id)}`) }
export function updateScope(id: string, changes: { asset_id?: string | null; expires_at?: string | null }): Promise<Scope> {
  return request(`/scopes/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(changes) })
}
export function addScopeRule(id: string, input: { rule_type: ScopeRuleType; effect: ScopeRuleEffect; value: string }): Promise<Scope> {
  return request(`/scopes/${encodeURIComponent(id)}/rules`, { method: 'POST', body: JSON.stringify(input) })
}
export function updateScopeRule(id: string, ruleId: string, changes: { rule_type?: ScopeRuleType; effect?: ScopeRuleEffect; value?: string }): Promise<Scope> {
  return request(`/scopes/${encodeURIComponent(id)}/rules/${encodeURIComponent(ruleId)}`, { method: 'PATCH', body: JSON.stringify(changes) })
}
export function deleteScopeRule(id: string, ruleId: string): Promise<void> {
  return request(`/scopes/${encodeURIComponent(id)}/rules/${encodeURIComponent(ruleId)}`, { method: 'DELETE' })
}
export function addScopeEvidence(id: string, input: { evidence_type: EvidenceType; reference_code: string; valid_from?: string | null; expires_at?: string | null }): Promise<AuthorizationEvidence> {
  return request(`/scopes/${encodeURIComponent(id)}/evidence`, { method: 'POST', body: JSON.stringify(input) })
}
export function getScopeEvidence(id: string, evidenceId: string): Promise<AuthorizationEvidence> {
  return request(`/scopes/${encodeURIComponent(id)}/evidence/${encodeURIComponent(evidenceId)}`)
}
export function deleteScopeEvidence(id: string, evidenceId: string): Promise<void> {
  return request(`/scopes/${encodeURIComponent(id)}/evidence/${encodeURIComponent(evidenceId)}`, { method: 'DELETE' })
}
export function activateScope(id: string, acknowledgePrivateNetworks: boolean): Promise<Scope> {
  return request(`/scopes/${encodeURIComponent(id)}/activate`, {
    method: 'POST', body: JSON.stringify({ acknowledge_private_networks: acknowledgePrivateNetworks }),
  })
}
export function revokeScope(id: string): Promise<Scope> {
  return request(`/scopes/${encodeURIComponent(id)}/revoke`, { method: 'POST' })
}

export function listWorkspaceMembers(): Promise<WorkspaceMember[]> { return request('/workspaces/current/members') }
export function renameWorkspace(name: string): Promise<void> {
  return request('/workspaces/current', { method: 'PATCH', body: JSON.stringify({ name }) })
}
export function addWorkspaceMember(userId: string, role: WorkspaceRole = 'member'): Promise<WorkspaceMember> {
  return request('/workspaces/current/members', { method: 'POST', body: JSON.stringify({ user_id: userId, role }) })
}
export function updateWorkspaceMember(userId: string, role: WorkspaceRole): Promise<WorkspaceMember> {
  return request(`/workspaces/current/members/${encodeURIComponent(userId)}`, { method: 'PATCH', body: JSON.stringify({ role }) })
}
export function removeWorkspaceMember(userId: string): Promise<void> {
  return request(`/workspaces/current/members/${encodeURIComponent(userId)}`, { method: 'DELETE' })
}
