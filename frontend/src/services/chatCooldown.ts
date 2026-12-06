export const GROQ_OTPM_ERROR_CODE = 'provider_rate_limited_otpm'
export const GROQ_OTPM_COOLDOWN_SECONDS = 60

export function parseRetryAfterSeconds(value: string | null, nowMs = Date.now()): number | null {
  if (!value?.trim()) return null
  const seconds = Number(value.trim())
  if (Number.isFinite(seconds) && seconds >= 0) return Math.ceil(seconds)

  const retryAt = Date.parse(value)
  return Number.isFinite(retryAt) ? Math.max(0, Math.ceil((retryAt - nowMs) / 1000)) : null
}

export function getProviderCooldownSeconds(
  errorCode: string | null,
  retryAfterSeconds: number | null,
): number {
  if (errorCode !== GROQ_OTPM_ERROR_CODE) return 0
  return Math.max(GROQ_OTPM_COOLDOWN_SECONDS, retryAfterSeconds ?? 0)
}

export function getRemainingCooldownSeconds(deadlineMs: number, nowMs = Date.now()): number {
  return Math.max(0, Math.ceil((deadlineMs - nowMs) / 1000))
}

export function canSendChatMessage(draft: string, sending: boolean, retryRemaining: number): boolean {
  return Boolean(draft.trim()) && !sending && retryRemaining <= 0
}
