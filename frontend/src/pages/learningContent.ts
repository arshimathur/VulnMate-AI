export type LearningModule = {
  id: string
  code: string
  title: string
  category: string
  cwes: string[]
  summary: string
  beginner: string
  advanced: string
  remediation: string[]
  lab: { scenario: string; steps: string[] }
  quiz: { prompt: string; options: string[]; answer: number; explanation: string }
}

export const learningModules: LearningModule[] = [
  {
    id: 'broken-access-control', code: 'A01:2025', title: 'Broken Access Control', category: 'Authorization', cwes: ['CWE-862', 'CWE-639', 'CWE-284'],
    summary: 'A request reaches data or actions that the current identity is not allowed to use.',
    beginner: 'A front desk checks your badge, then checks whether that badge opens this particular room. Signing in proves who you are; authorization decides what you may do.',
    advanced: 'Enforce authorization at each resource boundary. Derive tenant scope from the authenticated principal, bind object lookups to that tenant, and deny unknown roles. Treat identifiers supplied by clients as selectors, never as proof of access.',
    remediation: ['Authorize every operation on the server, including reads.', 'Scope database lookups by workspace and resource ID together.', 'Test object-ID substitution across users and workspaces.', 'Default-deny unknown roles and permissions.'],
    lab: { scenario: 'Synthetic help-desk app: a member can view ticket T-104. A second ticket belongs to another workspace.', steps: ['Identify the identity and workspace context attached to the request.', 'Decide whether changing only the ticket ID should change access.', 'Choose the safe control: a workspace-scoped lookup plus a membership check.'] },
    quiz: { prompt: 'A user is signed in and changes /invoices/12 to /invoices/13. What must the server do?', options: ['Trust the identifier because the user has a valid session.', 'Check authorization for invoice 13 within the user’s authorized workspace.', 'Hide the link in the interface only.'], answer: 1, explanation: 'Authentication alone is not authorization. The server must enforce access on the requested object and tenant.' },
  },
  {
    id: 'security-misconfiguration', code: 'A02:2025', title: 'Security Misconfiguration', category: 'Configuration', cwes: ['CWE-16', 'CWE-611', 'CWE-942'],
    summary: 'Unsafe defaults or inconsistent configuration leave security controls missing or ineffective.',
    beginner: 'A door can have a strong lock but still be unsafe if it was left propped open. Secure settings need to be enabled, consistent, and checked in the environment where the app runs.',
    advanced: 'Configuration risk includes permissive CORS, debug exposure, default credentials, unnecessary services, parser behavior, and drift between environments. Manage settings explicitly, fail closed for required production secrets, and continuously validate deployed configuration.',
    remediation: ['Use secure defaults and remove unused components.', 'Separate development and production settings.', 'Set explicit allowed origins and cookie policy.', 'Review error handling and debug settings before deployment.'],
    lab: { scenario: 'Synthetic staging portal: a diagnostic page reveals environment details and accepts requests from any origin.', steps: ['Mark the exposed diagnostic surface.', 'Identify the browser boundary affected by a wildcard origin.', 'Write down a least-privilege configuration and a production verification check.'] },
    quiz: { prompt: 'Which is the strongest configuration practice?', options: ['Reuse permissive development settings in production.', 'Set explicit secure defaults and verify them in each deployment environment.', 'Rely on obscurity of the settings file.'], answer: 1, explanation: 'Explicit, environment-appropriate configuration is reviewable and testable; obscurity and inherited defaults are not controls.' },
  },
  {
    id: 'software-supply-chain', code: 'A03:2025', title: 'Software Supply Chain Failures', category: 'Dependencies', cwes: ['CWE-1104', 'CWE-494', 'CWE-829'],
    summary: 'Untrusted, compromised, or poorly maintained software and build inputs undermine application integrity.',
    beginner: 'An application is assembled from many parts. If a part or the process that delivers it cannot be trusted, the finished product may not be trustworthy either.',
    advanced: 'Assess dependency provenance, maintainer health, transitive exposure, artifact integrity, build isolation, and release controls. Pin and review dependencies, verify artifacts where supported, and protect CI credentials and publishing paths.',
    remediation: ['Inventory direct and transitive dependencies.', 'Use reviewed versions and update through a controlled process.', 'Protect build and release credentials.', 'Verify package and artifact provenance when available.'],
    lab: { scenario: 'Synthetic build review: an application includes an old helper package and the build downloads an unpinned artifact.', steps: ['List the trust boundaries from source to release.', 'Choose a reproducible dependency reference.', 'Add a review and integrity check to the release process.'] },
    quiz: { prompt: 'Why does pinning a dependency alone not solve supply-chain risk?', options: ['It does solve every supply-chain risk.', 'A pinned version can still be vulnerable or untrusted; provenance and update review still matter.', 'Pinning prevents code execution.'], answer: 1, explanation: 'Pinning improves reproducibility but does not establish that a version is safe or that its distribution path is trustworthy.' },
  },
  {
    id: 'cryptographic-failures', code: 'A04:2025', title: 'Cryptographic Failures', category: 'Data protection', cwes: ['CWE-327', 'CWE-326', 'CWE-312'],
    summary: 'Sensitive data is not protected appropriately in transit, at rest, or during its lifecycle.',
    beginner: 'Encryption is like a sealed envelope, but the recipient still needs a safe key and the data should not be left where everyone can reach it.',
    advanced: 'Map sensitive data and trust boundaries first. Select maintained protocols and libraries, manage keys separately from ciphertext, minimize retention, and use password-specific hashing rather than reversible encryption for credentials.',
    remediation: ['Classify data and minimize what is collected.', 'Use maintained cryptographic libraries and modern protocol defaults.', 'Store keys separately and rotate them with a plan.', 'Use Argon2id or another approved password hash for passwords.'],
    lab: { scenario: 'Synthetic profile service: a private note is stored in plaintext, while an old password hash uses a fast general-purpose digest.', steps: ['Identify which data needs confidentiality and which needs one-way verification.', 'Select encryption for recoverable secrets and a password hash for passwords.', 'Describe where keys and algorithm parameters should be managed.'] },
    quiz: { prompt: 'Which approach is appropriate for verifying a user password?', options: ['Store an encrypted password that the app can decrypt.', 'Store a salted, adaptive password hash such as Argon2id.', 'Store a fast unsalted digest.'], answer: 1, explanation: 'Passwords should be verified using a salted, deliberately expensive password hashing function, not stored in recoverable form.' },
  },
  {
    id: 'injection', code: 'A05:2025', title: 'Injection', category: 'Input handling', cwes: ['CWE-89', 'CWE-79', 'CWE-78'],
    summary: 'Untrusted input is interpreted as part of a command, query, or document rather than as data.',
    beginner: 'If a form field is mixed directly into a database instruction, the database may treat some of the input as instructions. Keep the data and the instruction separate.',
    advanced: 'Prefer parameterized APIs and context-aware output encoding. Validate semantics at boundaries, avoid string-built interpreters, and use least-privilege service identities. Escaping must be specific to the output context.',
    remediation: ['Use parameterized SQL rather than query concatenation.', 'Encode output for its HTML, JavaScript, URL, or other context.', 'Avoid shell construction; use safe APIs and argument arrays when subprocesses are necessary.', 'Apply least privilege to database and service accounts.'],
    lab: { scenario: 'Synthetic catalog app: a search value is interpolated into a database query string.', steps: ['Point out the boundary where data becomes query text.', 'Replace interpolation with a parameter placeholder in your design notes.', 'Add a test that confirms unusual input is treated as a literal value.'] },
    quiz: { prompt: 'What is the preferred SQL injection defense?', options: ['Remove a few suspicious characters.', 'Build the query with parameterized values.', 'Hide database error messages only.'], answer: 1, explanation: 'Parameterized statements keep SQL structure separate from user-controlled values; filtering alone is incomplete.' },
  },
  {
    id: 'insecure-design', code: 'A06:2025', title: 'Insecure Design', category: 'Architecture', cwes: ['CWE-657', 'CWE-840'],
    summary: 'A feature lacks security requirements or a design control for an identified threat.',
    beginner: 'It is cheaper to plan where the locks belong while designing a building than to add them after people move in.',
    advanced: 'Use abuse cases and threat modeling to connect assets, actors, trust boundaries, and controls. Make security requirements testable and build protections into the workflow instead of depending on operator memory.',
    remediation: ['Define security requirements alongside product behavior.', 'Model abuse cases and trust boundaries.', 'Use safe default workflows and explicit approvals.', 'Turn design controls into automated and manual acceptance tests.'],
    lab: { scenario: 'Synthetic coupon service: one coupon can be applied repeatedly because the design never defines whether use is single-use.', steps: ['State the business invariant that is missing.', 'Identify where the invariant must be enforced atomically.', 'Write an acceptance test for concurrent redemption attempts.'] },
    quiz: { prompt: 'What is the best time to identify abuse cases for a new feature?', options: ['During design, before implementation choices become costly.', 'Only after a scan reports a weakness.', 'After release, if users report abuse.'], answer: 0, explanation: 'Threat modeling and security requirements are most effective when they shape the feature design and acceptance criteria.' },
  },
  {
    id: 'authentication-failures', code: 'A07:2025', title: 'Authentication Failures', category: 'Identity', cwes: ['CWE-287', 'CWE-521', 'CWE-613'],
    summary: 'Identity verification, credential handling, or session lifecycle controls can be bypassed or misused.',
    beginner: 'A password proves identity at one moment. A secure system must also protect the session badge issued after sign-in and take it back at logout.',
    advanced: 'Use adaptive password hashing, generic login responses, abuse throttling, short-lived server-side sessions, rotation where appropriate, secure cookie flags, CSRF controls, and reliable revocation.',
    remediation: ['Hash passwords with a maintained password hashing library.', 'Use generic login errors and bounded throttling.', 'Protect sessions with secure cookies and server-side revocation.', 'Test expiration, logout, CSRF, and account recovery paths.'],
    lab: { scenario: 'Synthetic account portal: logout only hides the current page but leaves the server session valid.', steps: ['Trace what happens to the session at logout.', 'Define a server-side revocation action.', 'Add a replay check showing the old session no longer authenticates.'] },
    quiz: { prompt: 'What should logout do in a server-side session design?', options: ['Only navigate to the login page.', 'Revoke the server-side session and clear the browser cookie.', 'Keep the token valid until the user closes the browser.'], answer: 1, explanation: 'A UI redirect does not invalidate a stolen or copied token. Revoke the server-side session and clear the cookie.' },
  },
  {
    id: 'software-data-integrity', code: 'A08:2025', title: 'Software or Data Integrity Failures', category: 'Integrity', cwes: ['CWE-502', 'CWE-345', 'CWE-494'],
    summary: 'The application trusts software or data without validating its origin, integrity, or safe interpretation.',
    beginner: 'A package arriving in a sealed box is not trustworthy unless you know who sent it and whether the seal is intact.',
    advanced: 'Validate signed or authenticated artifacts, constrain deserialization to expected types, enforce integrity at trust boundaries, and make update and rollback behavior explicit.',
    remediation: ['Avoid unsafe deserialization of untrusted data.', 'Verify authenticity and integrity of updates and artifacts.', 'Use explicit schemas and reject unexpected fields.', 'Protect the process that signs or publishes trusted artifacts.'],
    lab: { scenario: 'Synthetic import feature: uploaded structured data is deserialized into runtime objects without a schema check.', steps: ['Identify the untrusted boundary.', 'Replace general object reconstruction with a narrow schema.', 'Reject unknown or invalid fields before processing.'] },
    quiz: { prompt: 'A client sends serialized data. What should the service do?', options: ['Deserialize arbitrary object types and inspect afterward.', 'Parse into a constrained schema and reject unexpected structures.', 'Assume the client application already validated it.'], answer: 1, explanation: 'The server must treat client data as untrusted and constrain parsing to a known schema.' },
  },
  {
    id: 'security-logging-alerting', code: 'A09:2025', title: 'Security Logging & Alerting Failures', category: 'Detection', cwes: ['CWE-778', 'CWE-532', 'CWE-117'],
    summary: 'Important security events are missing, unsafe to interpret, or not routed to someone who can respond.',
    beginner: 'A smoke alarm that never sounds does not help, and an alarm that records private details can create another problem.',
    advanced: 'Define event schemas, actor/resource identifiers, integrity and retention, alert thresholds, access controls, and incident response ownership. Exclude secrets and protect against log injection.',
    remediation: ['Record security-relevant successes and failures.', 'Avoid passwords, tokens, keys, and sensitive bodies in logs.', 'Normalize fields to resist log injection.', 'Connect actionable alerts to an owner and response process.'],
    lab: { scenario: 'Synthetic admin portal: role changes are not auditable, while login logs include a credential field.', steps: ['Choose the minimum fields needed to audit a role change.', 'Remove credential-bearing fields from the log event.', 'Define a useful alert and response owner.'] },
    quiz: { prompt: 'Which audit event is safest and useful?', options: ['Full request body and session cookie.', 'Event type plus actor and target identifiers, without secrets.', 'No event, to avoid sensitive logs.'], answer: 1, explanation: 'Structured identifiers support accountability while avoiding credentials and unnecessary request data.' },
  },
  {
    id: 'exceptional-conditions', code: 'A10:2025', title: 'Mishandling of Exceptional Conditions', category: 'Reliability and safety', cwes: ['CWE-755', 'CWE-703', 'CWE-209'],
    summary: 'Unexpected conditions are ignored, leak details, or leave the application in an unsafe state.',
    beginner: 'A safe system needs a plan for the fire alarm, power outage, and broken elevator—not just the sunny-day route.',
    advanced: 'Model failure states and invariants. Fail closed for authorization, use bounded retries, make mutations idempotent where possible, sanitize public errors, and ensure rollback covers related audit records.',
    remediation: ['Define safe failure behavior for every trust boundary.', 'Do not retry non-idempotent operations blindly.', 'Return generic public errors and keep sanitized diagnostics internally.', 'Test timeouts, partial failures, rollback, and concurrency.'],
    lab: { scenario: 'Synthetic payment workflow: a downstream timeout occurs after a record is partly written.', steps: ['Identify which changes must commit atomically.', 'Choose a bounded timeout and safe retry policy.', 'Add a rollback test that checks no partial record remains.'] },
    quiz: { prompt: 'An authorization service times out. What is the safe default?', options: ['Allow the request so the feature stays available.', 'Fail closed and return a safe error.', 'Retry forever.'], answer: 1, explanation: 'Authorization failures must not grant access. Use bounded timeouts and fail closed.' },
  },
]
