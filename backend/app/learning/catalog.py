"""Trusted, versioned learning identifiers and answer keys (no client grading)."""

CURRICULUM_VERSION = "2025-v1"

LESSON_IDS = frozenset({
    "intro-cybersecurity", "networking-fundamentals", "http-https", "linux-fundamentals", "web-architecture",
    "authentication-authorization-basics", "sessions-cookies", "databases-and-sql", "common-web-risks", "secure-coding-fundamentals",
    "broken-access-control", "security-misconfiguration", "software-supply-chain", "cryptographic-failures", "injection",
    "insecure-design", "authentication-failures", "software-data-integrity", "security-logging-alerting", "exceptional-conditions",
    "lab-sql-injection", "lab-xss", "lab-csrf", "lab-idor", "lab-auth-weaknesses", "lab-security-misconfiguration",
    "understanding-evidence", "cvss-fundamentals", "cwe-classifications", "root-cause-analysis", "security-impact", "remediation-recommendations",
    "input-validation", "secure-parameterized-sql", "secure-authentication", "authorization-checks", "secure-session-management", "fixing-verifying-vulnerabilities",
})

FOUNDATION_LESSONS = frozenset({"intro-cybersecurity", "networking-fundamentals", "http-https", "linux-fundamentals", "web-architecture"})
REFLECTION_LESSONS = LESSON_IDS - frozenset({
    "broken-access-control", "security-misconfiguration", "software-supply-chain", "cryptographic-failures", "injection", "insecure-design",
    "authentication-failures", "software-data-integrity", "security-logging-alerting", "exceptional-conditions",
    "lab-sql-injection", "lab-xss", "lab-csrf", "lab-idor", "lab-auth-weaknesses", "lab-security-misconfiguration",
})

# Answer indexes correspond to the existing OWASP module quiz definitions.
MODULE_QUIZ_ANSWERS = {
    "broken-access-control": 1,
    "security-misconfiguration": 1,
    "software-supply-chain": 1,
    "cryptographic-failures": 1,
    "injection": 1,
    "insecure-design": 0,
    "authentication-failures": 1,
    "software-data-integrity": 1,
    "security-logging-alerting": 1,
    "exceptional-conditions": 1,
}

SQLI_CHALLENGE_ANSWERS = (0, 1, 2)
LAB_CHALLENGE_ANSWERS = {
    "lab-sql-injection": SQLI_CHALLENGE_ANSWERS,
    "lab-xss": (1, 2, 1),
    "lab-csrf": (0, 2, 1),
    "lab-idor": (2, 0, 1),
}
SUPPORTED_LAB_IDS = frozenset(LAB_CHALLENGE_ANSWERS)

# Counts mirror the fixed synthetic learning exercises. Client values are capped
# against this catalog before they are accepted as progress.
EXERCISE_STEP_COUNTS = {
    "broken-access-control": 3, "security-misconfiguration": 3,
    "software-supply-chain": 3, "cryptographic-failures": 3,
    "injection": 3, "insecure-design": 3, "authentication-failures": 3,
    "software-data-integrity": 3, "security-logging-alerting": 3,
    "exceptional-conditions": 3, "lab-xss": 3, "lab-csrf": 3,
}

ACHIEVEMENT_IDS = {
    "first_lesson": "first-lesson-completed",
    "first_quiz": "first-quiz-completed",
    "first_lab": "first-lab-completed",
    "foundations": "foundations-completed",
    "perfect_quiz": "first-perfect-quiz",
}
