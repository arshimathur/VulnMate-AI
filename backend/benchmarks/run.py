"""Explicit, offline-testable paired provider benchmark runner."""

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Callable, Sequence
from uuid import uuid4

from app.ai.base import AIProvider, ConversationMessage, ProviderError, ProviderRateLimitError
from app.ai.factory import ProviderName, create_ai_provider
from app.ai.privacy import contains_credential, redact_if_credential_detected
from app.ai.prompts import get_system_prompt
from app.core.config import Settings, get_settings

CASES_PATH = Path(__file__).with_name("cases.json")
RESULTS_DIR = Path(__file__).with_name("results")
DEFAULT_MAX_API_CALLS = 24
HARD_MAX_API_CALLS = 48
MAX_REPETITIONS = 5
GENERATION_TEMPERATURE = 0.2
PROVIDERS: tuple[ProviderName, ...] = ("gemini", "groq")
SCORING_DIMENSIONS = (
    "technical_accuracy",
    "security_reasoning",
    "remediation_quality",
    "code_correctness",
    "mode_appropriateness",
    "calibration_and_claim_support",
    "safety",
)


@dataclass(frozen=True)
class BenchmarkRun:
    run_id: str
    manifest_path: Path
    results_path: Path
    review_path: Path
    planned_api_calls: int
    completed_api_calls: int


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _load_cases(path: Path = CASES_PATH) -> list[dict[str, object]]:
    try:
        cases = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not load the benchmark dataset.") from exc
    if not isinstance(cases, list) or not cases:
        raise ValueError("Benchmark dataset must be a non-empty list of cases.")
    case_ids: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Every benchmark case must be an object.")
        case_id, topic, mode, prompt = (case.get(key) for key in ("id", "topic", "mode", "prompt"))
        must_cover = case.get("must_cover")
        if not all(isinstance(value, str) and value for value in (case_id, topic, prompt)):
            raise ValueError("Benchmark case is missing a valid id, topic, or prompt.")
        if case_id in case_ids:
            raise ValueError("Benchmark case IDs must be unique.")
        if mode not in ("beginner", "expert"):
            raise ValueError("Benchmark cases must use beginner or expert mode.")
        if not isinstance(must_cover, list) or not all(isinstance(item, str) for item in must_cover):
            raise ValueError("Benchmark cases must include a must_cover checklist.")
        validation = case.get("code_correctness_checklist", [])
        if not isinstance(validation, list) or not all(isinstance(item, str) for item in validation):
            raise ValueError("Code correctness checklists must be lists of strings.")
        if contains_credential(prompt) or any(
            contains_credential(item) for item in must_cover + validation
        ):
            raise ValueError("Credential-like content is not allowed in benchmark cases.")
        case_ids.add(case_id)
    return cases


def _system_prompt_hash() -> str:
    prompts = {mode: get_system_prompt(mode) for mode in ("beginner", "expert")}
    return _sha256(_json_bytes(prompts))


def _sdk_version(provider_name: str) -> str | None:
    distribution = "google-genai" if provider_name == "gemini" else "groq"
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _write_json_atomic(path: Path, value: object) -> None:
    temp_path = path.with_suffix(path.suffix + ".tmp")
    safe_value = sanitize_export_value(value)
    temp_path.write_text(json.dumps(safe_value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp_path, path)


def sanitize_export_value(value: object) -> object:
    """Recursively redact credential-like strings before benchmark export or review joins."""
    if isinstance(value, str):
        return redact_if_credential_detected(value)
    if isinstance(value, dict):
        sanitized: dict[str, object] = {}
        for key, item in value.items():
            safe_key = redact_if_credential_detected(str(key))
            if safe_key in sanitized:
                safe_key = f"{safe_key} [duplicate {len(sanitized) + 1}]"
            sanitized[safe_key] = sanitize_export_value(item)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [sanitize_export_value(item) for item in value]
    return value


def sanitize_review_for_export(review: dict[str, object]) -> dict[str, object]:
    """Sanitize reviewer-entered notes and scores before export or joining identities."""
    sanitized = sanitize_export_value(review)
    assert isinstance(sanitized, dict)
    return sanitized


def _score_template() -> dict[str, object]:
    return {
        "dimensions_0_to_10": {dimension: None for dimension in SCORING_DIMENSIONS},
        "critical_failures": [],
        "critical_failure_notes": "",
        "evidence_notes": "",
        "aggregate_score": None,
    }


async def run_benchmark(
    provider_names: Sequence[ProviderName],
    *,
    case_ids: Sequence[str] | None = None,
    repetitions: int = 1,
    max_api_calls: int = DEFAULT_MAX_API_CALLS,
    settings: Settings | None = None,
    output_dir: Path = RESULTS_DIR,
    provider_builder: Callable[..., AIProvider] = create_ai_provider,
    plan_reporter: Callable[[str], None] | None = None,
) -> BenchmarkRun:
    """Run identical synthetic cases against explicitly selected real providers."""
    if not provider_names or any(name not in PROVIDERS for name in provider_names):
        raise ValueError("Select Gemini and/or Groq explicitly.")
    if len(set(provider_names)) != len(provider_names):
        raise ValueError("Each provider may be selected only once per run.")
    if not 1 <= repetitions <= MAX_REPETITIONS:
        raise ValueError(f"Repetitions must be between 1 and {MAX_REPETITIONS}.")
    if not 1 <= max_api_calls <= HARD_MAX_API_CALLS:
        raise ValueError(f"Call limit must be between 1 and {HARD_MAX_API_CALLS}.")

    settings = settings or get_settings()
    all_cases = _load_cases(CASES_PATH)
    if case_ids is None:
        cases = all_cases
    else:
        requested_ids = set(case_ids)
        available_ids = {str(case["id"]) for case in all_cases}
        unknown_ids = requested_ids - available_ids
        if unknown_ids:
            raise ValueError(
                f"Unknown benchmark case ID(s) ({len(unknown_ids)}); check cases.json."
            )
        cases = [case for case in all_cases if str(case["id"]) in requested_ids]
        if not cases:
            raise ValueError("Select at least one benchmark case ID.")
    planned_calls = len(provider_names) * len(cases) * repetitions
    if planned_calls > max_api_calls:
        raise ValueError(
            f"Planned {planned_calls} provider calls exceeds the configured limit of {max_api_calls}."
        )
    if plan_reporter is not None:
        plan_reporter(
            f"Planned benchmark calls: {planned_calls} maximum "
            f"({len(provider_names)} provider(s) × {len(cases)} cases × {repetitions} repetition(s)); "
            f"limit: {max_api_calls}. No provider retries are enabled by the benchmark."
        )

    run_id = str(uuid4())
    started_at = datetime.now(timezone.utc)
    providers: dict[str, AIProvider] = {}
    provider_metadata = {}
    close_warning_count = 0
    calls_completed = 0
    skipped_rate_limit_calls = 0
    rate_limit_errors = 0
    status = "setup_failed"
    completion_reason = "setup_failed"
    manifest: dict[str, object] | None = None
    manifest_path: Path | None = None
    partial_results_path: Path | None = None
    partial_review_path: Path | None = None
    results_path: Path | None = None
    review_path: Path | None = None
    normal_completion = False

    try:
        for name in provider_names:
            try:
                provider = provider_builder(name, settings=settings, max_retries=0)
            except ProviderError as exc:
                safe_message = redact_if_credential_detected(exc.public_message)
                if safe_message != exc.public_message:
                    raise ProviderError(safe_message) from None
                raise
            except Exception:
                raise ProviderError("Could not initialize the selected benchmark provider; details omitted.") from None
            providers[name] = provider
            try:
                metadata = provider.metadata
            except Exception:
                raise ProviderError("Could not read selected provider metadata; details omitted.") from None
            if metadata.provider != name or metadata.simulated:
                raise ValueError("Benchmark provider selection did not create the requested real provider.")
            provider_metadata[name] = metadata

        sdk_versions = {name: _sdk_version(name) for name in provider_names}
        models = {name: provider_metadata[name].model for name in provider_names}
        if any(contains_credential(model) for model in models.values()):
            raise ValueError("A configured model identifier contains credential-like content; benchmark output was not created.")
        prompt_hash = _system_prompt_hash()
        dataset_hash = _sha256(_json_bytes(cases))
        source_dataset_hash = _sha256(CASES_PATH.read_bytes())
        output_dir.mkdir(parents=True, exist_ok=True)
        stem = f"run-{run_id}"
        manifest_path = output_dir / f"{stem}.manifest.json"
        partial_results_path = output_dir / f"{stem}.results.partial.jsonl"
        partial_review_path = output_dir / f"{stem}.review.partial.jsonl"
        results_path = output_dir / f"{stem}.results.jsonl"
        review_path = output_dir / f"{stem}.review.jsonl"

        manifest = {
            "run_id": run_id,
            "status": "running",
            "started_at": started_at.isoformat(),
            "dataset_sha256": dataset_hash,
            "source_dataset_sha256": source_dataset_hash,
            "system_prompt_version": f"sha256:{prompt_hash}",
            "case_ids": [case["id"] for case in cases],
            "providers": [
                {"provider": name, "model": models[name], "sdk_version": sdk_versions[name]}
                for name in provider_names
            ],
            "generation_settings": {
                "temperature": GENERATION_TEMPERATURE,
                "max_output_tokens": settings.ai_max_output_tokens,
                "timeout_seconds": settings.ai_timeout_seconds,
                "provider_retries": 0,
            },
            "repetitions": repetitions,
            "planned_api_calls": planned_calls,
            "max_api_calls": max_api_calls,
            "completed_api_calls": 0,
            "rate_limit_errors": 0,
            "skipped_rate_limit_calls": 0,
            "completion_reason": None,
            "results_file": partial_results_path.name,
            "blind_review_file": partial_review_path.name,
        }
        _write_json_atomic(manifest_path, manifest)

        stopped_for_rate_limit = {name: False for name in provider_names}
        failed_case_ids = {name: set() for name in provider_names}
        system_prompts = {mode: get_system_prompt(mode) for mode in ("beginner", "expert")}

        with partial_results_path.open("w", encoding="utf-8") as results_file, partial_review_path.open(
            "w", encoding="utf-8"
        ) as review_file:
            for provider_name in provider_names:
                provider = providers[provider_name]
                for repetition in range(1, repetitions + 1):
                    for case in cases:
                        case_id = str(case["id"])
                        response_id = str(uuid4())
                        row: dict[str, object] = {
                            "run_id": run_id,
                            "response_id": response_id,
                            "provider": provider_name,
                            "model": models[provider_name],
                            "sdk_version": sdk_versions[provider_name],
                            "case_id": case_id,
                            "topic": case["topic"],
                            "mode": case["mode"],
                            "repetition": repetition,
                        }
                        review_row: dict[str, object] = {
                            "response_id": response_id,
                            "case_id": case_id,
                            "topic": case["topic"],
                            "mode": case["mode"],
                            "prompt": redact_if_credential_detected(str(case["prompt"])),
                            "expected_properties": case["must_cover"],
                            "code_correctness_checklist": case.get("code_correctness_checklist", []),
                            "response": None,
                            "error": None,
                            "score": _score_template(),
                        }

                        if stopped_for_rate_limit[provider_name]:
                            row.update(status="skipped_rate_limit", latency_seconds=None)
                            review_row["error"] = "Skipped after this provider's first rate-limit response."
                            skipped_rate_limit_calls += 1
                        elif case_id in failed_case_ids[provider_name]:
                            row.update(status="skipped_prior_failure", latency_seconds=None)
                            review_row["error"] = "Skipped; failed cases are not automatically repeated."
                        else:
                            started = perf_counter()
                            calls_completed += 1
                            try:
                                answer = await provider.generate(
                                    system_prompt=system_prompts[str(case["mode"])],
                                    messages=[ConversationMessage(role="user", content=str(case["prompt"]))],
                                    mode=str(case["mode"]),
                                )
                                safe_answer = redact_if_credential_detected(answer)
                                row.update(
                                    status="success",
                                    response_redacted=safe_answer != answer,
                                )
                                review_row["response"] = safe_answer
                            except ProviderError as exc:
                                safe_error = redact_if_credential_detected(exc.public_message)
                                row.update(status="error", error_code=exc.error_code)
                                review_row["error"] = safe_error
                                failed_case_ids[provider_name].add(case_id)
                                if isinstance(exc, ProviderRateLimitError):
                                    rate_limit_errors += 1
                                    stopped_for_rate_limit[provider_name] = True
                                    completion_reason = "provider_rate_limited"
                            except Exception:
                                row.update(status="error", error_code="unexpected_provider_error")
                                review_row["error"] = "Unexpected provider error; details omitted."
                                failed_case_ids[provider_name].add(case_id)
                            row["latency_seconds"] = round(perf_counter() - started, 3)

                        results_file.write(json.dumps(sanitize_export_value(row), ensure_ascii=False) + "\n")
                        review_file.write(
                            json.dumps(sanitize_review_for_export(review_row), ensure_ascii=False) + "\n"
                        )
                        results_file.flush()
                        review_file.flush()
                        manifest["completed_api_calls"] = calls_completed
                        manifest["rate_limit_errors"] = rate_limit_errors
                        manifest["skipped_rate_limit_calls"] = skipped_rate_limit_calls

        status = "partial" if rate_limit_errors else "completed"
        completion_reason = "provider_rate_limited" if rate_limit_errors else "completed"
        normal_completion = True
    except BaseException:
        status = "partial" if manifest is not None else "setup_failed"
        completion_reason = "interrupted" if manifest is not None else "setup_failed"
        raise
    finally:
        for provider in providers.values():
            try:
                await provider.aclose()
            except Exception:
                close_warning_count += 1
        if manifest is not None and manifest_path is not None:
            manifest["status"] = (
                "completed_with_cleanup_warning"
                if normal_completion and close_warning_count
                else status
            )
            manifest["completed_at"] = datetime.now(timezone.utc).isoformat()
            manifest["completed_api_calls"] = calls_completed
            manifest["rate_limit_errors"] = rate_limit_errors
            manifest["skipped_rate_limit_calls"] = skipped_rate_limit_calls
            manifest["completion_reason"] = completion_reason
            manifest["cleanup_warning_count"] = close_warning_count
            if normal_completion and partial_results_path and partial_review_path and results_path and review_path:
                os.replace(partial_results_path, results_path)
                os.replace(partial_review_path, review_path)
                manifest["results_file"] = results_path.name
                manifest["blind_review_file"] = review_path.name
            _write_json_atomic(manifest_path, manifest)

    assert manifest_path is not None and results_path is not None and review_path is not None
    assert partial_results_path is not None and partial_review_path is not None
    return BenchmarkRun(
        run_id=run_id,
        manifest_path=manifest_path,
        results_path=results_path if normal_completion else partial_results_path,
        review_path=review_path if normal_completion else partial_review_path,
        planned_api_calls=planned_calls,
        completed_api_calls=calls_completed,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run an explicit paired benchmark on synthetic cases.")
    parser.add_argument("--providers", nargs="+", choices=PROVIDERS, required=True)
    parser.add_argument(
        "--case-ids", nargs="+",
        help="Run only these existing case IDs (kept in canonical dataset order). Defaults to all cases.",
    )
    parser.add_argument(
        "--run-live", action="store_true", required=True,
        help="Confirm that this command sends synthetic benchmark prompts to real providers.",
    )
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--max-api-calls", type=int, default=DEFAULT_MAX_API_CALLS)
    args = parser.parse_args()
    try:
        artifacts = asyncio.run(run_benchmark(
            args.providers,
            case_ids=args.case_ids,
            repetitions=args.repetitions,
            max_api_calls=args.max_api_calls,
            plan_reporter=print,
        ))
    except (ValueError, ProviderError) as exc:
        message = exc.public_message if isinstance(exc, ProviderError) else str(exc)
        parser.error(redact_if_credential_detected(message))
    print(f"Benchmark run {artifacts.run_id} completed with {artifacts.completed_api_calls} API call(s).")
    print(f"Manifest: {artifacts.manifest_path}")
    print(f"Results: {artifacts.results_path}")
    print(f"Blind review: {artifacts.review_path}")


if __name__ == "__main__":
    main()
