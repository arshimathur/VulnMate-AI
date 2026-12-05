export type GuidedLabId = 'lab-xss' | 'lab-csrf' | 'lab-idor'

export type GuidedLabQuestion = {
  prompt: string
  options: [string, string, string]
  answer: number
  hint: string
  explanation: string
}

export type GuidedLabDefinition = {
  id: GuidedLabId
  title: string
  concept: string
  learning: string[]
  syntheticScenario: string
  vulnerableOutcome: string
  secureOutcome: string
  questions: [GuidedLabQuestion, GuidedLabQuestion, GuidedLabQuestion]
  fix: string[]
  verify: () => { vulnerable: boolean; secure: boolean }
}

export const guidedLabs: Record<GuidedLabId, GuidedLabDefinition> = {
  'lab-xss': {
    id: 'lab-xss', title: 'Cross-Site Scripting (XSS) Lab', concept: 'A rendering-boundary lesson with synthetic markup. The page displays text and never interprets the sample as HTML.',
    learning: [
      'Reflected XSS can occur when request data is returned unsafely in a response.',
      'Stored XSS can occur when saved user content is later rendered unsafely to another viewer.',
      'The correct encoding depends on the output context; a safe text API is preferable to an HTML interpreter.',
    ],
    syntheticScenario: 'Synthetic comment: <script>TRAINING_MARKER</script>. In the vulnerable model this string reaches an HTML interpretation sink. In the secure model it is encoded and rendered as literal text. No markup is executed in this lab.',
    vulnerableOutcome: 'Unsafe rendering would interpret the synthetic string as markup, creating a script execution risk for a viewer.',
    secureOutcome: 'Context-aware output encoding keeps the same synthetic string inert and visible as text.',
    questions: [
      { prompt: 'Which boundary creates the XSS risk?', options: ['Rendering untrusted content through an HTML interpretation sink', 'Storing a comment as plain text', 'Checking the request method'], answer: 0, hint: 'Focus on what the browser is asked to interpret.', explanation: 'The risk is at the output context where untrusted text becomes markup.' },
      { prompt: 'What should a secure renderer do?', options: ['Remove only the word “script”', 'Trust content because it was stored earlier', 'Encode data for its output context or render it through a safe text API'], answer: 2, hint: 'Think about whether filtering a few strings covers every context.', explanation: 'Context-aware encoding or safe text rendering preserves the data/instruction boundary.' },
      { prompt: 'What should the regression check prove?', options: ['The sample disappears from the page', 'The sample is rendered as text, not active markup', 'The browser blocks all scripts everywhere'], answer: 1, hint: 'A safe fix should preserve content while changing how it is interpreted.', explanation: 'Verify the original value remains inert text in the intended output context.' },
    ],
    fix: ['Avoid assigning untrusted data to HTML parsing sinks.', 'Use framework-safe text rendering or context-aware encoding.', 'Retest both reflected and stored rendering paths with synthetic markup.'],
    verify: () => {
      const payload = '<script>TRAINING_MARKER</script>'
      const unsafeSinkWouldInterpretMarkup = payload.startsWith('<')
      const encodedText = payload.split('&').join('&amp;').split('<').join('&lt;').split('>').join('&gt;')
      return { vulnerable: unsafeSinkWouldInterpretMarkup, secure: encodedText === payload }
    },
  },
  'lab-csrf': {
    id: 'lab-csrf', title: 'Cross-Site Request Forgery (CSRF) Lab', concept: 'A local request model demonstrates ambient cookies and server-side request validation. It sends no browser or network request.',
    learning: [
      'Browsers can attach cookies automatically when a request matches cookie rules.',
      'An attacker may try to cause a signed-in browser to submit an unwanted state-changing request.',
      'Validate Origin and a session-bound CSRF token; SameSite cookies are useful defense in depth.',
    ],
    syntheticScenario: 'A fictional signed-in browser receives an imagined cross-site POST. The vulnerable model includes an ambient session cookie but no request token. The secure model rejects an untrusted Origin or missing session-bound token.',
    vulnerableOutcome: 'Without request validation, the synthetic state-changing request could be accepted with the browser-attached cookie.',
    secureOutcome: 'The server rejects the request when Origin or the session-bound CSRF token is invalid; SameSite further limits some cross-site cookie sends.',
    questions: [
      { prompt: 'Why can a cross-site request carry a session cookie?', options: ['The browser may attach matching cookies automatically', 'The attacker learns the cookie value from the page', 'The request is signed by the server'], answer: 0, hint: 'The browser manages cookies independently of the page’s JavaScript.', explanation: 'Cookies are ambient browser credentials and may accompany matching requests automatically.' },
      { prompt: 'Which server-side checks should protect a state change?', options: ['Hide the submit button', 'Check only that the user is logged in', 'Validate Origin and a CSRF token bound to the current session'], answer: 2, hint: 'Authentication establishes identity; it does not prove the request was intentionally initiated.', explanation: 'Origin validation and a session-bound token help distinguish trusted user intent from a forged request.' },
      { prompt: 'How should SameSite be treated?', options: ['As a replacement for authorization', 'As defense in depth alongside request validation', 'As a way to validate user input'], answer: 1, hint: 'Cookie attributes help, but they are only one layer.', explanation: 'SameSite reduces some cross-site cookie behavior but should complement explicit server checks.' },
    ],
    fix: ['Require a valid CSRF token bound to the authenticated session.', 'Validate the request Origin for state-changing operations.', 'Set an appropriate SameSite cookie policy as defense in depth.'],
    verify: () => {
      const browserAttachesCookie = true
      const requestHasValidSessionToken = false
      const originIsTrusted = false
      const vulnerableHandlerAccepts = browserAttachesCookie
      const secureHandlerAccepts = originIsTrusted && requestHasValidSessionToken
      return { vulnerable: vulnerableHandlerAccepts, secure: secureHandlerAccepts }
    },
  },
  'lab-idor': {
    id: 'lab-idor', title: 'IDOR / Broken Object Level Authorization Lab', concept: 'Two fictional users and two isolated sample resources demonstrate why each object needs a server-side authorization check.',
    learning: [
      'Authentication answers who is signed in; authorization decides which object that identity may access.',
      'Changing an object identifier is a common way to probe for a missing resource-level check.',
      'The server must scope the object lookup and verify the current user’s permission on every operation.',
    ],
    syntheticScenario: 'Synthetic workspace: user A owns note-A; user B owns note-B. The vulnerable model checks only that a session exists. The secure model checks user A’s access to note-B on the server and denies it.',
    vulnerableOutcome: 'A login-only check would expose the other synthetic user’s resource after its identifier is substituted.',
    secureOutcome: 'A server-side owner/workspace check denies user A access to user B’s resource, regardless of a valid login.',
    questions: [
      { prompt: 'What is wrong with a login-only resource handler?', options: ['It uses an identifier in the URL', 'It returns a resource after authentication', 'It never checks whether the current user is authorized for that specific object'], answer: 2, hint: 'Signing in does not grant access to every record.', explanation: 'Object-level authorization must be evaluated for the requested resource.' },
      { prompt: 'Where should the ownership or workspace check happen?', options: ['On the server, bound to the authenticated user and requested object', 'Only in a hidden frontend button', 'In a client-supplied owner_id field'], answer: 0, hint: 'The client can change its own fields and identifiers.', explanation: 'Derive identity from the authenticated request and apply authorization server-side.' },
      { prompt: 'Which test best verifies the fix?', options: ['Confirm user A can read note-A', 'Confirm user A is denied note-B while user B can still read it', 'Confirm a random identifier returns a blank page'], answer: 1, hint: 'Test both the intended denial and the legitimate owner path.', explanation: 'A positive owner case and negative cross-user case show authorization is scoped correctly.' },
    ],
    fix: ['Load resources using the authenticated principal and authorized workspace context.', 'Check permission on the specific object for every read and mutation.', 'Add a regression test where user A substitutes user B’s resource identifier.'],
    verify: () => {
      const authenticated = true
      const currentUserOwnsSyntheticNote = false
      const vulnerableHandlerReturnsNote = authenticated
      const secureHandlerReturnsNote = authenticated && currentUserOwnsSyntheticNote
      return { vulnerable: vulnerableHandlerReturnsNote, secure: secureHandlerReturnsNote }
    },
  },
}

export function evaluateGuidedLab(labId: GuidedLabId) {
  const simulation = guidedLabs[labId].verify()
  return { passed: simulation.vulnerable && !simulation.secure, ...simulation }
}

export function scoreGuidedAnswers(labId: GuidedLabId, selected: Record<number, number>): number {
  return guidedLabs[labId].questions.filter((question, index) => selected[index] === question.answer).length
}
