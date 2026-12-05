import { LearningModule, learningModules } from './learningContent'

export type CurriculumLesson = {
  id: string
  title: string
  summary: string
  minutes: number
  moduleId?: string
  kind: 'reading' | 'module' | 'lab'
  beginner?: string
  advanced?: string
  keyPoints?: string[]
  exercise?: string
  exerciseSteps?: string[]
}
export type CurriculumLevel = { id: string; number: number; title: string; description: string; lessons: CurriculumLesson[] }

const reading = (id: string, title: string, summary: string, minutes: number, beginner: string, advanced: string, keyPoints: string[], exercise: string): CurriculumLesson => ({ id, title, summary, minutes, kind: 'reading', beginner, advanced, keyPoints, exercise })
const moduleLesson = (module: LearningModule, minutes = 15, id = `owasp-${module.id}`): CurriculumLesson => ({ id, title: module.title, summary: module.summary, minutes, moduleId: module.id, kind: 'module' })
const labLesson = (id: string, title: string, summary: string, minutes: number, moduleId?: string, exerciseSteps?: string[]): CurriculumLesson => ({ id, title, summary, minutes, moduleId, kind: 'lab', exerciseSteps })
const modules = new Map(learningModules.map((module) => [module.id, module]))

export const curriculum: CurriculumLevel[] = [
  {
    id: 'foundations', number: 1, title: 'Cybersecurity Foundations', description: 'Build the vocabulary and mental models used throughout application security.', lessons: [
      reading('intro-cybersecurity', 'Introduction to cybersecurity', 'Understand assets, threats, risk, and defense in depth.', 12, 'Cybersecurity protects the things people value—accounts, data, services—from misuse or disruption. Start by asking what must be protected and what could go wrong.', 'Frame security as risk reduction across confidentiality, integrity, and availability. Identify assets, adversaries, trust boundaries, likely abuse cases, and layered controls.', ['Security is a process, not a single product.', 'Risk combines likelihood and impact.', 'Controls should match the assets and threat model.'], 'Choose a fictional campus portal. List one important asset, one plausible threat, and one preventive control.'),
      reading('networking-fundamentals', 'Networking fundamentals', 'Follow a request across clients, networks, and services.', 14, 'A network is a delivery system. Addresses identify endpoints, ports identify services, and protocols describe how the endpoints communicate.', 'Trace name resolution, routing, transport, and application layers. Distinguish endpoint identity from service identity and avoid assuming that an internal network is inherently trusted.', ['IP addresses route packets.', 'Ports identify transport-layer services.', 'Every network boundary is a trust boundary.'], 'Draw the path from a browser to a fictional application API. Mark where identity and access checks should happen.'),
      reading('http-https', 'HTTP and HTTPS', 'Learn how web requests, responses, cookies, and TLS fit together.', 16, 'HTTP is the conversation between a browser and a web server. HTTPS protects that conversation in transit using TLS, but the application still has to decide which requests are allowed.', 'Inspect methods, status codes, headers, cookies, origin boundaries, and TLS termination. Transport encryption does not replace authorization, CSRF defenses, or safe application logic.', ['HTTPS protects data in transit and authenticates the server endpoint.', 'Cookies carry state and need appropriate flags.', 'A successful HTTP response does not prove an action was authorized.'], 'For a synthetic login request, label the method, origin, cookie, response code, and one server-side authorization decision.'),
      reading('linux-fundamentals', 'Linux fundamentals', 'Understand users, permissions, processes, and files at a beginner level.', 15, 'Linux separates users and groups and applies permissions to files and processes. Least privilege means a service receives only the access it needs.', 'Review ownership, mode bits, process identities, environment boundaries, and service capabilities. Prefer narrowly scoped permissions over broad access such as world-writable files.', ['Processes run with an identity and permissions.', 'File ownership and mode determine access.', 'Service accounts should be least-privileged.'], 'A fictional web service only needs to read one configuration directory. Describe a restrictive ownership and permission approach.'),
      reading('web-architecture', 'Web application architecture', 'Map the browser, application, database, and external service trust boundaries.', 14, 'A web application is usually several components working together. Each handoff is a place where data and identity need to be checked.', 'Model the browser, reverse proxy, application services, persistence layer, and integrations. Place validation and authorization at the server-side boundary that owns the decision.', ['Client-side checks improve usability but are not security controls.', 'Treat data from each boundary as untrusted.', 'Keep secrets out of the browser.'], 'Sketch a three-tier app and mark where you would validate input, check authorization, and store secrets.'),
    ],
  },
  {
    id: 'web-fundamentals', number: 2, title: 'Web Security Fundamentals', description: 'Learn the security concepts that appear repeatedly in modern web applications.', lessons: [
      reading('authentication-authorization-basics', 'Authentication and authorization', 'Separate proving identity from deciding what an identity may do.', 13, 'Authentication asks “who are you?” Authorization asks “may you do this here?” A signed-in user still needs permission for each resource.', 'Bind principal, workspace, role, and resource in each server-side decision. Enforce object-level authorization on reads and writes and deny unknown roles by default.', ['Authentication establishes an identity.', 'Authorization checks an action against a resource and policy.', 'Check permissions on every request.'], 'A signed-in student requests another student’s private grade. State the authorization check the server must perform.'),
      reading('sessions-cookies', 'Sessions and cookies', 'Understand how a browser session is created, protected, and ended.', 14, 'After login, a browser often carries a session cookie. The cookie is like a claim ticket; the server must be able to expire and revoke the matching session.', 'Use opaque, unpredictable identifiers, server-side expiry and revocation, HttpOnly/Secure/SameSite cookie attributes, Origin and CSRF validation for state changes, and avoid long-lived tokens in local storage.', ['HttpOnly prevents JavaScript from reading a cookie.', 'Secure restricts cookies to HTTPS.', 'Logout should revoke the server-side session.'], 'Review a fictional logout flow. Write the server action and browser action needed to invalidate a session.'),
      reading('databases-and-sql', 'Databases and SQL', 'Learn tables, keys, relationships, and safe query construction.', 15, 'A database stores related records. A foreign key connects records, while a parameterized query keeps user input separate from SQL instructions.', 'Understand primary and foreign keys, transactions, constraints, tenant-scoped lookups, and parameter binding. Use transaction boundaries to keep related writes and audit events consistent.', ['Constraints protect data invariants.', 'Transactions make related changes atomic.', 'Parameterized queries separate values from SQL syntax.'], 'A fictional search form builds a query from a term. Describe how a parameter placeholder prevents the term becoming query syntax.'),
      reading('common-web-risks', 'Common web vulnerability patterns', 'Recognize recurring failure patterns before studying the OWASP categories.', 12, 'Many web risks happen when an app trusts input too much, checks permissions in the wrong place, or handles failure unsafely.', 'Group weaknesses by trust boundary: injection, access control, identity, configuration, integrity, and error paths. Use an established taxonomy to classify root causes without assuming a finding from a symptom.', ['Input handling and authorization are different controls.', 'One symptom may have several root causes.', 'Classification supports communication, not proof.'], 'A synthetic page exposes another workspace’s record. Decide whether the primary concern is input validation or object authorization.'),
      reading('secure-coding-fundamentals', 'Secure coding fundamentals', 'Build validation, least privilege, safe errors, and tests into ordinary development.', 14, 'Secure coding is a set of habits: treat input as untrusted, ask permission on the server, use safe libraries, and check what happens when something fails.', 'Apply secure defaults, explicit schemas, parameterization, output-context encoding, least privilege, safe error normalization, and regression tests at trust boundaries.', ['Use a safe API rather than hand-built interpreters.', 'Fail closed for security decisions.', 'Turn security expectations into tests.'], 'Take a fictional profile update endpoint and identify one input rule, one authorization check, and one failure-path test.'),
    ],
  },
  {
    id: 'owasp-top-10', number: 3, title: 'OWASP Top 10', description: 'Study the current OWASP awareness categories with the existing lessons, quizzes, and examples.', lessons: learningModules.map((module) => moduleLesson(module, 18)),
  },
  {
    id: 'hands-on-labs', number: 4, title: 'Hands-on Security Labs', description: 'Practice reasoning through synthetic, isolated application scenarios. No real target is contacted.', lessons: [
      labLesson('lab-sql-injection', 'SQL Injection lab', 'Trace an unsafe query boundary and design parameterized remediation.', 18, 'injection'),
      labLesson('lab-xss', 'Cross-Site Scripting lab', 'Review a synthetic comment-rendering flow and select context-safe output handling.', 18, undefined, ['Locate where untrusted text enters the page.', 'Identify the output context before choosing an encoding strategy.', 'Add a regression check that content renders as text, not markup.']),
      labLesson('lab-csrf', 'CSRF lab', 'Review a synthetic state-changing browser request and identify defenses.', 16, undefined, ['Identify why a browser attaches ambient credentials.', 'Add an unpredictable session-bound CSRF token and validate Origin.', 'Confirm read-only requests do not perform state changes.']),
      labLesson('lab-idor', 'IDOR / BOLA lab', 'Practice workspace-scoped object authorization with the existing access-control lesson.', 18, 'broken-access-control'),
      labLesson('lab-auth-weaknesses', 'Authentication weaknesses lab', 'Review a synthetic login and session lifecycle using the existing identity lesson.', 18, 'authentication-failures'),
      labLesson('lab-security-misconfiguration', 'Security misconfiguration lab', 'Find unsafe defaults in a synthetic service configuration.', 16, 'security-misconfiguration'),
    ],
  },
  {
    id: 'vulnerability-analysis', number: 5, title: 'Vulnerability Analysis', description: 'Learn to explain evidence, impact, root cause, and remediation clearly.', lessons: [
      reading('understanding-evidence', 'Understanding vulnerability evidence', 'Separate observed facts from assumptions and record reproducible, minimal evidence.', 13, 'Evidence is what you observed. A good explanation says what happened, where it happened, and what the observation does—and does not—prove.', 'Preserve provenance, affected component, preconditions, expected versus observed behavior, and confidence. Minimize sensitive data and avoid claims beyond the evidence.', ['Evidence should be reproducible and relevant.', 'Redact secrets and personal data.', 'State uncertainty and limits.'], 'A synthetic test shows a user can read a second record. List the minimum safe evidence and one claim you cannot make from that observation alone.'),
      reading('cvss-fundamentals', 'CVSS fundamentals', 'Understand what a severity score communicates and what it leaves out.', 14, 'A severity score summarizes technical characteristics. It is not a complete business-risk decision or a promise that every system is equally affected.', 'Record the CVSS version and vector, validate the assumptions for attack vector, complexity, privileges, user interaction, and impact, then combine technical severity with local exposure and business context.', ['Always preserve the version and vector.', 'A score depends on assumptions.', 'Business risk also depends on environment and exposure.'], 'A hypothetical issue requires an authenticated local account. Identify which scoring assumptions need review before assigning a score.'),
      reading('cwe-classifications', 'CWE classifications', 'Use CWE to describe the weakness class behind an observed issue.', 12, 'CWE is a library of weakness types. It helps teams use a shared name for a coding or design problem.', 'Map the root cause to the most specific supported CWE without confusing a weakness classification with a vulnerability instance or a CVE identifier.', ['CWE describes weakness types.', 'A finding is a specific observed issue.', 'Choose a mapping supported by evidence.'], 'A query is assembled by concatenating user input. Pick the root-cause category you would investigate before finalizing a CWE mapping.'),
      reading('root-cause-analysis', 'Root cause analysis', 'Move from the visible symptom to the control failure that allowed it.', 14, 'A symptom is what you notice. Root cause asks why the system allowed it and what design or implementation choice should change.', 'Trace the causal chain through assumptions, trust boundaries, missing controls, and test gaps. Recommend controls that address the cause rather than only suppressing an observed payload.', ['Avoid stopping at the symptom.', 'Find the missing invariant or control.', 'Verify the fix against the original failure path.'], 'A synthetic access check exists in the UI but not the API. State the root cause and a server-side correction.'),
      reading('security-impact', 'Security impact', 'Explain confidentiality, integrity, availability, and scope in concrete terms.', 12, 'Impact explains what could happen to people or systems if the weakness is used. Avoid dramatic claims that the evidence does not support.', 'Bound impact by data sensitivity, reachable principals, required privileges, attack preconditions, blast radius, and compensating controls. Separate demonstrated behavior from plausible consequence.', ['Describe who and what is affected.', 'State necessary preconditions.', 'Avoid unsupported impact claims.'], 'For a synthetic read-only disclosure of one test record, write one precise impact sentence and one limitation.'),
      reading('remediation-recommendations', 'Remediation recommendations', 'Write actionable changes and a clear way to verify them.', 13, 'A useful fix tells a developer what control to add and how to check that it works.', 'Tie recommendations to the root cause, prioritize defensive APIs and invariant enforcement, and define positive and negative regression cases without expanding scope.', ['Prefer specific controls over “sanitize input.”', 'Include a verification step.', 'Check nearby regression paths.'], 'Write a fix and a verification test for a fictional cross-workspace object access issue.'),
    ],
  },
  {
    id: 'secure-development', number: 6, title: 'Secure Development', description: 'Turn security concepts into repeatable implementation and verification habits.', lessons: [
      reading('input-validation', 'Input validation', 'Validate data shape and meaning at the boundary where it enters your application.', 13, 'Validation checks whether data has the expected shape and meaning. It does not replace output encoding or authorization.', 'Use explicit schemas, allowlists for structured values, length bounds, canonicalization at defined boundaries, and reject ambiguous representations. Keep validation and context-specific output encoding distinct.', ['Validate shape, range, and meaning.', 'Canonicalize once at a clear boundary.', 'Validation is not an authorization check.'], 'For a synthetic date field, define a format, valid range, and safe response to malformed input.'),
      moduleLesson(modules.get('injection')!, 14, 'secure-parameterized-sql'),
      moduleLesson(modules.get('authentication-failures')!, 15, 'secure-authentication'),
      moduleLesson(modules.get('broken-access-control')!, 15, 'authorization-checks'),
      reading('secure-session-management', 'Secure session management', 'Apply expiration, revocation, cookie, and CSRF controls to browser sessions.', 15, 'A session should be hard to guess, expire when appropriate, and stop working after logout. Browser cookies should be protected from scripts and unintended cross-site use.', 'Use high-entropy opaque tokens with server-side hashes, rotate and revoke sessions when needed, bind CSRF tokens to sessions, validate Origin on mutations, and configure cookie attributes per environment.', ['Never persist plaintext session tokens in the database.', 'Revoke sessions on logout.', 'Protect state-changing cookie-authenticated requests.'], 'List what a browser and server must each do when a user logs out of a cookie-backed session.'),
      reading('fixing-verifying-vulnerabilities', 'Fixing and verifying vulnerabilities', 'Close the loop from evidence to a tested remediation.', 14, 'A fix is not finished when the code changes. Recheck the original problem and make sure nearby safe behavior still works.', 'Preserve a regression case, validate the intended control at the right trust boundary, test negative and positive paths, and record residual limitations without exposing sensitive evidence.', ['Retest the original path.', 'Add a regression test.', 'Document remaining assumptions.'], 'Write a two-case verification plan for a corrected synthetic access-control flaw.'),
    ],
  },
]

export const lessonIndex = new Map(curriculum.flatMap((level) => level.lessons.map((lesson) => [lesson.id, { level, lesson }] as const)))
export const moduleIndex = new Map(learningModules.map((module) => [module.id, module]))

export function lessonProgressKey(lesson: CurriculumLesson): string { return lesson.id === 'lab-sql-injection' ? lesson.id : lesson.moduleId ?? lesson.id }
export function lessonComplete(lesson: CurriculumLesson, completed: string[], labSteps: Record<string, number>): boolean {
  if (lesson.id === 'lab-sql-injection') return completed.includes(lesson.id)
  if (lesson.kind === 'lab') {
    const module = lesson.moduleId ? moduleIndex.get(lesson.moduleId) : undefined
    const total = module?.lab.steps.length ?? lesson.exerciseSteps?.length ?? 0
    return total > 0 && (labSteps[lessonProgressKey(lesson)] ?? 0) >= total
  }
  return completed.includes(lessonProgressKey(lesson))
}
export function curriculumProgress(completed: string[], labSteps: Record<string, number>) {
  const units = new Map<string, CurriculumLesson>()
  for (const level of curriculum) for (const lesson of level.lessons) {
    const kind = lesson.kind === 'lab' ? 'lab' : 'lesson'
    units.set(`${kind}:${lessonProgressKey(lesson)}`, lesson)
  }
  const total = units.size
  const done = Array.from(units.values()).filter((lesson) => lessonComplete(lesson, completed, labSteps)).length
  return { completed: done, total, percent: total ? Math.round((done / total) * 100) : 0 }
}
export function levelStats(level: CurriculumLevel, completed: string[], labSteps: Record<string, number>) {
  const count = level.lessons.filter((lesson) => lessonComplete(lesson, completed, labSteps)).length
  return { completed: count, total: level.lessons.length, percent: level.lessons.length ? Math.round((count / level.lessons.length) * 100) : 0, status: count === level.lessons.length ? 'Completed' : count ? 'In Progress' : 'Available' }
}
export function recommendedLesson(progress: { completed: string[]; labSteps: Record<string, number>; lastLessonId?: string }): { level: CurriculumLevel; lesson: CurriculumLesson } {
  const last = progress.lastLessonId
    ? lessonIndex.get(progress.lastLessonId) ?? curriculum.flatMap((level) => level.lessons.map((lesson) => ({ level, lesson }))).find(({ lesson }) => lesson.moduleId === progress.lastLessonId)
    : undefined
  if (last && !lessonComplete(last.lesson, progress.completed, progress.labSteps)) return last
  for (const level of curriculum) {
    const next = level.lessons.find((lesson) => !lessonComplete(lesson, progress.completed, progress.labSteps))
    if (next) return { level, lesson: next }
  }
  const level = curriculum[curriculum.length - 1]
  return { level, lesson: level.lessons[level.lessons.length - 1] }
}
