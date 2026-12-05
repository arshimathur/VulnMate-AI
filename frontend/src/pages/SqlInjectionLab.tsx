import { useState } from 'react'
import { ArrowLeft, Bot, CheckCircle2, LockKeyhole, ShieldCheck, Sparkles } from 'lucide-react'
import { LearningProgress, addLearningActivity } from './learningProgress'
import { evaluateSyntheticLogin, isSqliChallengeComplete, markSqliLabVerified, sqliChallengeQuestions, sqliLabId, syntheticInjectionInput, syntheticLabPassword, verifySqliFix } from './sqliSimulation'

type Props = { progress: LearningProgress; onSave: (next: LearningProgress) => void; onBack: () => void; onAskMentor: (prompt: string) => void; onServerUpdate: (input: { selected_options?: number[]; hinted_question_ids: number[]; verify_fix: boolean }) => Promise<boolean> }

export function SqlInjectionLab({ progress, onSave, onBack, onAskMentor, onServerUpdate }: Props) {
  const saved = progress.interactiveLabs?.[sqliLabId] ?? { challengeComplete: false, hintsUsed: 0, correctAnswers: 0, fixVerified: false, hintedQuestionIds: [] }
  const [mode, setMode] = useState<'vulnerable' | 'secure'>('vulnerable')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loginResult, setLoginResult] = useState('')
  const [answers, setAnswers] = useState<Record<number, number>>({})
  const [checked, setChecked] = useState(false)
  const [showHints, setShowHints] = useState<number[]>([])
  const [verifyMessage, setVerifyMessage] = useState('')

  function updateLab(next: typeof saved, completed = false) {
    const updated: LearningProgress = {
      ...progress,
      interactiveLabs: { ...progress.interactiveLabs, [sqliLabId]: next },
      completed: completed && !progress.completed.includes(sqliLabId) ? [...progress.completed, sqliLabId] : progress.completed,
      activity: completed && !saved.fixVerified ? addLearningActivity(progress, { type: 'lesson_completed', lessonId: sqliLabId }) : progress.activity,
    }
    onSave(updated)
  }
  function simulateLogin() {
    const result = evaluateSyntheticLogin(mode, username, password)
    if (result.reason === 'missing_input') { setLoginResult('Enter synthetic values in both fields to run the local demonstration.'); return }
    setLoginResult(result.reason === 'simulated_bypass'
      ? 'SIMULATED: the vulnerable example models an authentication bypass. No database or account was accessed.'
      : result.reason === 'training_account'
        ? 'SIMULATED: the training-only demo account matched. No database or account was accessed.'
        : 'SIMULATED: sign-in was not accepted. This local demonstration did not contact a service.')
  }
  function toggleHint(index: number) {
    setShowHints((current) => current.includes(index) ? current : [...current, index])
    if (!saved.hintedQuestionIds.includes(String(index))) updateLab({ ...saved, hintsUsed: saved.hintsUsed + 1, hintedQuestionIds: [...saved.hintedQuestionIds, String(index)] })
  }
  function checkChallenge() {
    const correctAnswers = sqliChallengeQuestions.filter((_, index) => answers[index] === sqliChallengeQuestions[index].answer).length
    setChecked(true)
    updateLab({ ...saved, correctAnswers, challengeComplete: isSqliChallengeComplete(answers) })
    void onServerUpdate({ selected_options: sqliChallengeQuestions.map((_, index) => answers[index] ?? -1), hinted_question_ids: saved.hintedQuestionIds.map(Number), verify_fix: false })
  }
  async function verifyFix() {
    if (saved.fixVerified && !saved.serverFixVerified) {
      setVerifyMessage('Retrying account synchronization for the previously passed local verification…')
      const serverSaved = await onServerUpdate({ selected_options: sqliChallengeQuestions.map((question) => question.answer), hinted_question_ids: saved.hintedQuestionIds.map(Number), verify_fix: true })
      setVerifyMessage(serverSaved ? 'Fix verification synchronized to your account.' : 'Local verification remains saved. Account sync is still pending; retry while online.')
      return
    }
    const completedChallenge = markSqliLabVerified(saved)
    if (!completedChallenge) {
      setVerifyMessage('Complete all three challenge questions correctly before verifying the fix.')
      return
    }
    const verification = verifySqliFix()
    setMode('secure')
    const updated = verification.passed ? completedChallenge : { ...saved, fixVerified: false }
    updateLab(updated, verification.passed)
    setUsername(syntheticInjectionInput); setPassword(syntheticLabPassword)
    setLoginResult(verification.passed
      ? 'PASS: the vulnerable model reproduced the simulated bypass; the parameterized model treated the same input as a literal value and rejected it.'
      : !verification.vulnerable.accepted
        ? 'The vulnerable baseline did not reproduce its expected simulated bypass, so the comparison could not verify the fix.'
        : 'The secure model accepted the synthetic injection input. A parameterized model should treat it literally and reject it.')
    if (verification.passed) {
      const serverSaved = await onServerUpdate({ selected_options: Object.keys(answers).length === sqliChallengeQuestions.length ? sqliChallengeQuestions.map((_, index) => answers[index]) : undefined, hinted_question_ids: saved.hintedQuestionIds.map(Number), verify_fix: true })
      setVerifyMessage(serverSaved ? 'Fix verified in the deterministic local simulation and synchronized to your account.' : 'Fix verified locally. Account sync is pending; repeat the challenge and retry while online to synchronize it.')
    } else setVerifyMessage('Fix verification did not pass. The vulnerable model must reproduce the bypass and the secure model must reject the same input.')
  }

  return <article className="module-detail panel signature-lab">
    <button className="text-button module-back" onClick={onBack}><ArrowLeft size={14}/> Back to Hands-on Security Labs</button>
    <div className="module-detail-heading"><div><span className="learning-module-code">LEVEL 4 · SYNTHETIC, LOCAL SIMULATION</span><h2>Signature SQL Injection Lab</h2><p>Follow a vulnerable query boundary, choose a safe fix, then verify it with the same synthetic input.</p></div><span className={`roadmap-status ${saved.serverFixVerified ? 'completed' : 'in-progress'}`}>{saved.serverFixVerified ? 'Fix verified · synced' : saved.fixVerified ? 'Local verification · sync pending' : 'In progress'}</span></div>
    <div className="lab-safety-note"><ShieldCheck size={16}/><span>Educational simulation only. This page has no database connection, sends no requests, and stores no form values. Use synthetic values only.</span></div>
    {saved.legacyUnverified && <p className="notice warning" role="status">An earlier device attempt was retained as unverified history. Repeat the challenge and secure-model check to record a server-confirmed result.</p>}
    <section className="module-lesson"><div className="module-section-title"><span><LockKeyhole size={15}/></span><div><h3>1 · Explore the simulated login</h3><small>Switch between unsafe and parameterized teaching models</small></div></div>
      <div className="lab-mode-toggle"><button className={mode === 'vulnerable' ? 'selected' : ''} onClick={() => { setMode('vulnerable'); setLoginResult('') }}>Vulnerable model</button><button className={mode === 'secure' ? 'selected' : ''} onClick={() => { setMode('secure'); setLoginResult('') }}>Secure model</button></div>
      <div className="lab-login-grid"><label>Synthetic username<input value={username} maxLength={80} autoComplete="off" onChange={(event) => { setUsername(event.target.value); setLoginResult('') }} placeholder="e.g. demo.student"/></label><label>Synthetic password<input type="password" value={password} maxLength={80} autoComplete="new-password" onChange={(event) => { setPassword(event.target.value); setLoginResult('') }} placeholder="Any synthetic value"/></label><button className="primary-button" onClick={simulateLogin}>Run local simulation</button></div>
      <div className="query-comparison"><div><small>{mode === 'vulnerable' ? 'UNSAFE STRING CONCATENATION · EXPLANATION ONLY' : 'SAFE PARAMETERIZED SHAPE · EXPLANATION ONLY'}</small><pre>{mode === 'vulnerable' ? 'query = "SELECT id FROM users WHERE username = \'" + username + "\' AND password = \'" + password + "\'"' : 'row = db.execute(\n  "SELECT id, password_hash FROM users WHERE username = ?",\n  (username,),\n).fetchone()\nif row and verify_password(password, row["password_hash"]):\n    return authenticated_user'}</pre></div><aside>{mode === 'vulnerable' ? 'Input is merged into SQL text, so syntax-like characters can change how the query is interpreted.' : 'The query template stays fixed. Values are bound separately, then the password is checked against its stored hash.'}</aside></div>
      <button className="secondary-button" onClick={() => { setUsername(syntheticInjectionInput); setPassword(syntheticLabPassword); setLoginResult('') }}>Load synthetic example input</button>
      {loginResult && <p className="lab-simulation-result" role="status">{loginResult}</p>}
    </section>
    <section className="module-quiz"><div className="module-section-title"><span><Sparkles size={15}/></span><div><h3>2 · Guided challenge</h3><small>Answer all three questions; hints are available</small></div></div>{sqliChallengeQuestions.map((question, questionIndex) => <fieldset className="signature-question" key={question.prompt}><legend>{question.prompt}</legend>{question.options.map((option, optionIndex) => <label className={`quiz-option ${checked && optionIndex === question.answer ? 'correct' : ''} ${checked && answers[questionIndex] === optionIndex && optionIndex !== question.answer ? 'incorrect' : ''}`} key={option}><input type="radio" name={`sqli-question-${questionIndex}`} checked={answers[questionIndex] === optionIndex} disabled={checked} onChange={() => setAnswers((current) => ({ ...current, [questionIndex]: optionIndex }))}/><span>{option}</span></label>)}{showHints.includes(questionIndex) && <p className="signature-hint">Hint: {question.hint}</p>}{checked && <p className="signature-explanation">{answers[questionIndex] === question.answer ? 'Correct. ' : 'Review. '}{question.explanation}</p>}<button className="text-button" type="button" disabled={checked} onClick={() => toggleHint(questionIndex)}>Show hint</button></fieldset>)}<div className="quiz-actions">{checked ? <button className="secondary-button" onClick={() => { setChecked(false); setAnswers({}) }}>Try challenge again</button> : <button className="primary-button" disabled={Object.keys(answers).length < sqliChallengeQuestions.length} onClick={checkChallenge}>Check answers</button>}</div>{saved.challengeComplete && <div className="quiz-explanation correct"><b>Challenge complete · {saved.correctAnswers}/3 correct</b><span>Next, review parameter binding and verify the fix below. Hints used: {saved.hintsUsed}.</span></div>}</section>
    <section className="module-lesson"><div className="module-section-title"><span><CheckCircle2 size={15}/></span><div><h3>3 · Verify the secure fix</h3><small>Completion requires this explicit verification</small></div></div><p>Keep the SQL template constant, bind the username as data, and verify the submitted password against the stored password hash. Do not put a plaintext password in the SQL statement.</p><pre className="secure-code-example">row = db.execute(\n  "SELECT id, password_hash FROM users WHERE username = ?",\n  (username,),\n).fetchone()\nif row and verify_password(password, row["password_hash"]):\n    return authenticated_user</pre><button className="primary-button" disabled={!saved.challengeComplete || saved.correctAnswers !== sqliChallengeQuestions.length || Boolean(saved.serverFixVerified)} onClick={verifyFix}>{saved.serverFixVerified ? <><CheckCircle2 size={14}/> Fix verified · synced</> : saved.fixVerified ? 'Retry account sync' : 'Verify fix with same synthetic input'}</button>{verifyMessage && <p className="lab-simulation-result" role="status">{verifyMessage}</p>}</section>
    <div className="module-completion-row"><span>{saved.fixVerified ? 'Lab complete. Progress is saved in this workspace’s browser storage.' : 'Complete the challenge and verify the secure model to finish.'}</span><span>{saved.correctAnswers}/3 · {saved.hintsUsed} hints</span></div>
    <button className="secondary-button" onClick={() => onAskMentor('I am working through VulnMate AI’s synthetic SQL injection learning lab. Explain why parameterized queries keep user input separate from SQL syntax, and suggest a safe way to verify the fix. Please keep the discussion educational and use no real credentials or targets.')}><Bot size={14}/> Ask AI Mentor about this lab</button>
  </article>
}
