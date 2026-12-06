export const passwordRequirements = [
  { id: 'length', label: 'At least 12 characters', test: (value: string) => value.length >= 12 },
  { id: 'lowercase', label: 'A lowercase letter', test: (value: string) => /[a-z]/.test(value) },
  { id: 'uppercase', label: 'An uppercase letter', test: (value: string) => /[A-Z]/.test(value) },
  { id: 'number', label: 'A number', test: (value: string) => /\d/.test(value) },
  { id: 'symbol', label: 'A symbol', test: (value: string) => /[^A-Za-z0-9]/.test(value) },
] as const

const emailPattern = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/i

export function isValidRegistrationEmail(value: string): boolean {
  const normalized = value.trim().toLowerCase()
  const local = normalized.split('@')[0] ?? ''
  return local.length <= 64 && !local.startsWith('.') && !local.endsWith('.') && !local.includes('..') && emailPattern.test(normalized)
}

export function getPasswordRequirementState(value: string): Array<{ id: string; label: string; valid: boolean }> {
  return passwordRequirements.map(({ id, label, test }) => ({ id, label, valid: test(value) }))
}

export function isPasswordStrong(value: string): boolean {
  const [length, ...complexity] = passwordRequirements.map(({ test }) => test(value))
  return length === true && complexity.filter(Boolean).length >= 3
}
