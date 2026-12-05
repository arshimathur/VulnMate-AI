import { useState } from 'react'
import { ArrowLeft, Bot, CheckCircle2, Lightbulb, ShieldCheck, Sparkles } from 'lucide-react'
import { LearningProgress, addLearningActivity } from './learningProgress'
import { evaluateGuidedLab, guidedLabs, GuidedLabId, scoreGuidedAnswers } from './guidedLabContent'

type SavedLab = NonNullable<LearningProgress['interactiveLabs']>[string]
type ServerUpdate = (labId: GuidedLabId, input: { selected_options?: number[]; hinted_question_ids: number[]; verify_fix: boolean }) => Promise<boolean>

type Props = { labId: GuidedLabId; progress: LearningProgress; onSave: (next: LearningProgress) => void; onBack: () => void; onAskMentor: (prompt: string) => void; onServerUpdate: ServerUpdate }

export function GuidedSecurityLab({ labId, progress, onSave, onBack, onAskMentor, onServerUpdate }: Props) {
  const lab = guidedLabs[labId]
  const saved: SavedLab = progress.interactiveLabs?.[labId] ?? { challengeComplete: false, hintsUsed: 0, correctAnswers: 0, fixVerified: false, hintedQuestionIds: [] }
  const [answers, setAnswers] = useState<Record<number, number>>({})
  const [checked, setChecked] = useState(false)
  const [hints, setHints] = useState<number[]>([])
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  function saveLab(next: SavedLab, complete = false) {
    const alreadyComplete = progress.completed.includes(labId)
    const nextProgress: LearningProgress = {
      ...progress,
      interactiveLabs: { ...progress.interactiveLabs, [labId]: next },
      completed: complete && !alreadyComplete ? [...progress.completed, labId] : progress.completed,
      activity: complete && !saved.fixVerified ? addLearningActivity(progress, { type: 'lab_completed', lessonId: labId }) : progress.activity,
    }
    onSave(nextProgress)
  }

  function revealHint(questionIndex: number) {
    setHints((current) => current.includes(questionIndex) ? current : [...current, questionIndex])
    if (saved.hintedQuestionIds.includes(String(questionIndex))) return
    const next = { ...saved, hintsUsed: Math.min(3, saved.hintsUsed + 1), hintedQuestionIds: [...saved.hintedQuestionIds, String(questionIndex)] }
    saveLab(next)
  }

  async function checkAnswers() {
    const correct = scoreGuidedAnswers(labId, answers)
    const complete = correct === lab.questions.length
    const hintedQuestionIds = Array.from(new Set([...saved.hintedQuestionIds, ...hints.map(String)]))
    const next = { ...saved, correctAnswers: correct, challengeComplete: complete, hintedQuestionIds, hintsUsed: Math.max(saved.hintsUsed, hintedQuestionIds.length) }
    saveLab(next)
    setChecked(true)
    setBusy(true)
    const synced = await onServerUpdate(labId, { selected_options: lab.questions.map((_, index) => answers[index] ?? -1), hinted_question_ids: hintedQuestionIds.map(Number), verify_fix: false })
    setBusy(false)
    setStatus(synced ? `${complete ? 'Challenge complete' : 'Challenge recorded'} · ${correct}/3 answers correct. Progress synchronized.` : `${complete ? 'Challenge complete' : 'Review the answers'} · ${correct}/3 correct. Local progress is saved; server sync is unconfirmed.`)
  }

  async function verifyFix() {
    if (saved.fixVerified && !saved.serverFixVerified) {
      setBusy(true)
      setStatus('Retrying account synchronization for the previously passed local verification…')
      const synced = await onServerUpdate(labId, { selected_options: lab.questions.map((question) => question.answer), hinted_question_ids: saved.hintedQuestionIds.map(Number), verify_fix: true })
      setBusy(false)
      setStatus(synced ? 'Fix verification synchronized to your account.' : 'Local verification remains saved. Account sync is still pending; retry while online.')
      return
    }
    if (!saved.challengeComplete || saved.correctAnswers !== lab.questions.length) {
      setStatus('Complete all three challenge questions correctly before verifying the remediation.')
      return
    }
    const result = evaluateGuidedLab(labId)
    if (!result.passed) {
      setStatus('The local baseline and secure model did not produce the expected distinct outcomes. Review the control and try again.')
      return
    }
    const next = { ...saved, fixVerified: true, challengeComplete: true }
    saveLab(next, true)
    setBusy(true)
    const synced = await onServerUpdate(labId, { selected_options: lab.questions.map((question) => question.answer), hinted_question_ids: saved.hintedQuestionIds.map(Number), verify_fix: true })
    setBusy(false)
    setStatus(synced ? 'Verified in the deterministic local model and synchronized to your account.' : 'The local simulation passed. Account confirmation is pending; retry verification while online to synchronize it.')
  }

  return <article className="module-detail panel signature-lab guided-security-lab">
    <button className="text-button module-back" onClick={onBack}><ArrowLeft size={14}/> Back to Hands-on Security Labs</button>
    <div className="module-detail-heading"><div><span className="learning-module-code">LEVEL 4 · SYNTHETIC LOCAL SIMULATION</span><h2>{lab.title}</h2><p>{lab.concept}</p></div><span className={`roadmap-status ${saved.serverFixVerified ? 'completed' : 'in-progress'}`}>{saved.serverFixVerified ? 'Fix verified · synced' : saved.fixVerified ? 'Local verification · sync pending' : 'In progress'}</span></div>
    <div className="lab-safety-note"><ShieldCheck size={16}/><span>Educational simulation only. Uses fixed synthetic scenarios; no network requests, real users, targets, or executable student input.</span></div>
    {saved.legacyUnverified && <p className="notice warning" role="status">An earlier device attempt was retained as unverified history. Repeat this lab’s challenge and verification to record a server-confirmed result.</p>}

    <section className="module-lesson"><div className="module-section-title"><span><Sparkles size={15}/></span><div><h3>1 · Learn the security boundary</h3><small>Concepts and safe implementation guidance</small></div></div><ul>{lab.learning.map((item) => <li key={item}>{item}</li>)}</ul><p className="lab-scenario">{lab.syntheticScenario}</p></section>

    <section className="module-lesson"><div className="module-section-title"><span><Lightbulb size={15}/></span><div><h3>2 · Explore both local models</h3><small>The simulation displays text outcomes only</small></div></div><div className="query-comparison"><div><small>VULNERABLE MODEL · SIMULATED OUTCOME</small><p>{lab.vulnerableOutcome}</p></div><div><small>SECURE MODEL · SIMULATED OUTCOME</small><p>{lab.secureOutcome}</p></div></div></section>

    <section className="module-quiz"><div className="module-section-title"><span><Sparkles size={15}/></span><div><h3>3 · Identify and reason through the weakness</h3><small>Answer all three questions. Hints are optional and counted.</small></div></div>
      {lab.questions.map((question, questionIndex) => <fieldset className="signature-question" key={question.prompt}><legend>{question.prompt}</legend>{question.options.map((option, optionIndex) => <label className={`quiz-option ${checked && optionIndex === question.answer ? 'correct' : ''} ${checked && answers[questionIndex] === optionIndex && optionIndex !== question.answer ? 'incorrect' : ''}`} key={option}><input type="radio" name={`${labId}-question-${questionIndex}`} checked={answers[questionIndex] === optionIndex} disabled={checked} onChange={() => setAnswers((current) => ({ ...current, [questionIndex]: optionIndex }))}/><span>{option}</span></label>)}{hints.includes(questionIndex) && <p className="signature-hint">Hint: {question.hint}</p>}{checked && <><p className="signature-explanation">{answers[questionIndex] === question.answer ? 'Correct. ' : 'Review. '}{question.explanation}</p>{answers[questionIndex] !== question.answer && <button className="text-button" onClick={() => onAskMentor(`I am studying the synthetic ${lab.title} lesson. Explain why this answer is incorrect and give me one step toward the correct reasoning: “${question.prompt}” Use a brief, safe educational explanation only.`)}><Bot size={13}/> Ask AI Mentor why</button>}</>}{!checked && <button className="text-button" type="button" disabled={busy || hints.includes(questionIndex)} onClick={() => revealHint(questionIndex)}>Show hint</button>}</fieldset>)}
      {saved.challengeComplete && <div className="quiz-explanation correct"><b>Challenge complete · {saved.correctAnswers}/3 correct</b><span>Hints used: {saved.hintsUsed}. Next, review the remediation and run the local verification.</span></div>}
      <div className="quiz-actions">{checked ? <button className="secondary-button" onClick={() => { setChecked(false); setAnswers({}); setStatus('') }}>Try challenge again</button> : <button className="primary-button" disabled={Object.keys(answers).length !== lab.questions.length || busy} onClick={() => void checkAnswers()}>{busy ? 'Checking…' : 'Check answers'}</button>}</div>
    </section>

    <section className="module-lesson"><div className="module-section-title"><span><CheckCircle2 size={15}/></span><div><h3>4 · Apply and verify the secure fix</h3><small>Verification uses fixed synthetic model outcomes, not external execution</small></div></div><ul>{lab.fix.map((item) => <li key={item}>{item}</li>)}</ul><button className="primary-button" disabled={!saved.challengeComplete || saved.correctAnswers !== 3 || Boolean(saved.serverFixVerified) || busy} onClick={() => void verifyFix()}>{saved.serverFixVerified ? <><CheckCircle2 size={14}/> Fix verified · synced</> : busy ? 'Verifying…' : saved.fixVerified ? 'Retry account sync' : 'Verify secure model'}</button>{status && <p className="lab-simulation-result" role="status">{status}</p>}</section>
    <div className="module-completion-row"><span>{saved.fixVerified ? 'Lab complete. Progress sync status is shown above.' : 'Complete the challenge and verify the secure model to finish.'}</span><span>{saved.correctAnswers}/3 · {saved.hintsUsed} hints</span></div>
    <div className="guided-lab-mentor-actions"><button className="secondary-button" onClick={() => onAskMentor(`I am studying VulnMate AI’s synthetic ${lab.title}. Explain why the secure remediation works and how a developer could verify it. Keep the advice educational and bounded; do not propose target testing or commands.`)}><Bot size={14}/> Ask AI Mentor about this lab</button><button className="text-button" onClick={() => onAskMentor(`I am studying the relationship between ${lab.title} and its related OWASP or CWE concepts. Suggest a short practice question and include the answer explanation only after I ask for it. Keep everything synthetic and educational.`)}>Explore related concepts</button></div>
  </article>
}
