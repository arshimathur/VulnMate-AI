import assert from 'node:assert/strict'
import test from 'node:test'
import {
  canSendChatMessage,
  getProviderCooldownSeconds,
  getRemainingCooldownSeconds,
  GROQ_OTPM_ERROR_CODE,
  parseRetryAfterSeconds,
} from '../src/services/chatCooldown.ts'

test('identified Groq OTPM errors apply a 60 second minimum cooldown', () => {
  assert.equal(getProviderCooldownSeconds(GROQ_OTPM_ERROR_CODE, null), 60)
  assert.equal(getProviderCooldownSeconds(GROQ_OTPM_ERROR_CODE, 20), 60)
})

test('identified Groq OTPM errors respect a longer Retry-After', () => {
  assert.equal(getProviderCooldownSeconds(GROQ_OTPM_ERROR_CODE, 95), 95)
})

test('unrelated provider errors do not start a cooldown', () => {
  assert.equal(getProviderCooldownSeconds('provider_rate_limited_tpm', 120), 0)
  assert.equal(getProviderCooldownSeconds('provider_unavailable', 120), 0)
})

test('composer remains blocked during cooldown and can be manually retried after it', () => {
  assert.equal(canSendChatMessage('failed prompt remains here', false, 60), false)
  assert.equal(canSendChatMessage('failed prompt remains here', false, 1), false)
  assert.equal(canSendChatMessage('failed prompt remains here', false, 0), true)
  assert.equal(canSendChatMessage('failed prompt remains here', true, 0), false)
  assert.equal(canSendChatMessage('   ', false, 0), false)
})

test('Retry-After parsing and countdown remain bounded and reach zero', () => {
  assert.equal(parseRetryAfterSeconds('75'), 75)
  assert.equal(parseRetryAfterSeconds('not-a-delay'), null)
  const deadline = 61_000
  assert.equal(getRemainingCooldownSeconds(deadline, 1_000), 60)
  assert.equal(getRemainingCooldownSeconds(deadline, 60_001), 1)
  assert.equal(getRemainingCooldownSeconds(deadline, 61_000), 0)
})
