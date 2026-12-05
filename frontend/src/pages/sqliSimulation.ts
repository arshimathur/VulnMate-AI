export const sqliLabId = 'lab-sql-injection'
export const syntheticInjectionInput = "student' OR '1'='1' --"
export const syntheticLabPassword = 'synthetic-password'

export const sqliChallengeQuestions = [
  { prompt: 'Which design creates the SQL injection risk?', options: ['Concatenating the username into SQL text', 'Using a bound parameter for the username', 'Checking the password hash after lookup'], answer: 0, hint: 'Look for the point where input is joined to the instruction string.', explanation: 'Concatenation lets input affect SQL syntax. The query structure must remain separate from values.' },
  { prompt: 'Why can the synthetic input change the vulnerable query logic?', options: ['It changes the database schema', 'Quote and boolean syntax are interpreted as part of the query', 'It encrypts the password field'], answer: 1, hint: 'Think about how a parser treats characters when they are inserted into a quoted string.', explanation: 'In this teaching example, concatenated text is parsed as SQL syntax, so a boolean expression can alter the intended condition.' },
  { prompt: 'What is the preferred remediation?', options: ['Remove a few punctuation characters', 'Hide database errors', 'Bind the username as a parameter and verify the stored password hash'], answer: 2, hint: 'Keep the query template fixed and pass user input separately.', explanation: 'Parameterized queries separate SQL structure from values. Password verification should compare against a stored password hash.' },
]

export type SqlLoginMode = 'vulnerable' | 'secure'
export type SqlLoginResult = { accepted: boolean; reason: 'missing_input' | 'simulated_bypass' | 'training_account' | 'rejected' }
export type SqlLoginEvaluator = (mode: SqlLoginMode, username: string, password: string) => SqlLoginResult

/** Deterministic teaching model. It does not parse or execute SQL. */
export const evaluateSyntheticLogin: SqlLoginEvaluator = (mode, username, password) => {
  const submitted = username.trim()
  if (!submitted || !password) return { accepted: false, reason: 'missing_input' }
  if (mode === 'vulnerable' && submitted === syntheticInjectionInput) return { accepted: true, reason: 'simulated_bypass' }
  if (mode === 'secure' && submitted === 'demo.student' && password === 'training-only') return { accepted: true, reason: 'training_account' }
  return { accepted: false, reason: 'rejected' }
}

export function isSqliChallengeComplete(answers: Record<number, number>): boolean {
  return sqliChallengeQuestions.every((question, index) => answers[index] === question.answer)
}

/** Compare both models using exactly the same synthetic input and password. */
export function verifySqliFix(evaluate: SqlLoginEvaluator = evaluateSyntheticLogin) {
  const vulnerable = evaluate('vulnerable', syntheticInjectionInput, syntheticLabPassword)
  const secure = evaluate('secure', syntheticInjectionInput, syntheticLabPassword)
  return { passed: vulnerable.accepted && !secure.accepted, vulnerable, secure }
}

export type SqliLabProgress = { challengeComplete: boolean; hintsUsed: number; correctAnswers: number; fixVerified: boolean; hintedQuestionIds: string[] }
export function markSqliLabVerified(progress: SqliLabProgress): SqliLabProgress | null {
  if (!progress.challengeComplete || progress.correctAnswers !== sqliChallengeQuestions.length) return null
  return { ...progress, fixVerified: true }
}
