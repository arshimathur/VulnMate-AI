export type FindingReportFields = {
  remediation_notes?: string | null
  remediation?: string | null
}

function presentOrMissing(value: string | null | undefined): string {
  return value?.trim() ? value : 'Not provided'
}

export function getRemediationDisplay(finding: FindingReportFields): { notes: string; guidance: string } {
  return {
    notes: presentOrMissing(finding.remediation_notes),
    guidance: presentOrMissing(finding.remediation),
  }
}
