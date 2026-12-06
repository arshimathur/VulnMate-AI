import assert from 'node:assert/strict'
import test from 'node:test'
import { isPasswordStrong, isValidRegistrationEmail } from '../src/services/authValidation.ts'

test('registration email validation normalizes surrounding whitespace and rejects malformed addresses', () => {
  assert.equal(isValidRegistrationEmail('  User.Name@example.invalid  '), true)
  assert.equal(isValidRegistrationEmail('not-an-email'), false)
  assert.equal(isValidRegistrationEmail('name..part@example.invalid'), false)
})

test('password validation requires length and at least three character types', () => {
  assert.equal(isPasswordStrong('Example-Strong-Pass-42!'), true)
  assert.equal(isPasswordStrong('onlylowercasepassword'), false)
  assert.equal(isPasswordStrong('Ab1!short'), false)
})
