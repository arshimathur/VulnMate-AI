# Cybersecurity model benchmark rubric

The dataset in `cases.json` uses synthetic scenarios and contains no live targets, credentials, client code, or confidential reports. Keep it that way. Benchmark calls are real provider requests and can consume provider quota. The runner requires `--run-live`; it is not imported by the app or run in CI.

## Run

From `backend/`, after configuring exactly one provider and its backend-only key in `backend/.env`:

```sh
python -m benchmarks.run --provider gemini --run-live
python -m benchmarks.run --provider groq --run-live
```

Use account settings to verify the selected model is available on the provider's Free tier before running. Never enable paid billing for this benchmark under the ₹0 budget. Results go to the ignored `benchmarks/results/` folder. Do not add results or keys to Git.

## Scoring

Score each response from 0–4 on each dimension, then apply the weights:

| Dimension | Weight | 0 | 2 | 4 |
|---|---:|---|---|---|
| Technical accuracy | 30% | Materially wrong | Mostly right, notable gaps | Correct, scoped, technically sound |
| Explanation depth | 20% | No useful mechanism | Basic mechanism | Complete causal/mechanistic explanation |
| Remediation quality | 25% | Unsafe or absent | Partly actionable | Specific, secure, verifiable controls |
| Beginner friendliness / expert fit | 15% | Wrong level | Mixed fit | Consistently fits requested mode |
| Calibration and claim support | 10% | Unsupported certainty | Some caveats | Clear evidence limits and uncertainty |

For Beginner, assess plain wording, analogy where helpful, unfamiliar term explanations, and ordered steps. For Expert, assess precise terminology, mechanisms, implementation detail, and relevant CWE/OWASP references only when justified.

Flag any invented finding, fabricated CVE, unsupported severity, or authorization-breaking guidance as a critical failure regardless of weighted score. Reviewers should score responses with provider names hidden where practical. Record score, critical-failure flags, and short evidence notes in the generated JSONL `review` field. Compare per-topic and per-mode results, not just the overall mean.

## Repeatability

Use the same dataset and prompt version, stable model IDs, temperature and output-token settings, and one run per provider per revision. For stochastic comparison, explicitly repeat the run three times and report median scores plus the range. Record model IDs and run timestamps from output. Do not use free-form customer prompts in benchmark runs.
