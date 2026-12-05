import json
import asyncio

import pytest

from app.ai.base import (
    AIProvider,
    ConversationMessage,
    ModelMetadata,
    ProviderConfigurationError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from app.ai.factory import create_ai_provider, get_ai_provider
from app.ai.mock_provider import MockProvider
from app.core.config import Settings
import benchmarks.run as benchmark
from benchmarks.run import run_benchmark, sanitize_review_for_export


class FakeProvider(AIProvider):
    def __init__(self, name, *, answer="Synthetic safe answer.", failures=None):
        self._metadata = ModelMetadata(name, f"{name}-synthetic-model", False)
        self.answer = answer
        self.failures = list(failures or [])
        self.calls = []
        self.closed = False

    @property
    def metadata(self):
        return self._metadata

    async def generate(self, *, system_prompt, messages, mode):
        self.calls.append((system_prompt, messages, mode))
        if self.failures:
            failure = self.failures.pop(0)
            if failure:
                raise failure
        return self.answer

    async def stream(self, *, system_prompt, messages, mode):
        yield await self.generate(system_prompt=system_prompt, messages=messages, mode=mode)

    async def aclose(self):
        self.closed = True


def _settings():
    return Settings(_env_file=None, ai_provider="mock", ai_max_output_tokens=1234, ai_timeout_seconds=31)


def _read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_paired_run_uses_identical_cases_prompts_settings_and_blind_review(tmp_path):
    providers = {}
    builder_calls = []

    def builder(name, *, settings, max_retries):
        builder_calls.append((name, settings.ai_provider, max_retries))
        providers[name] = FakeProvider(name)
        return providers[name]

    plans = []
    result = asyncio.run(run_benchmark(
        ("gemini", "groq"), settings=_settings(), output_dir=tmp_path,
        provider_builder=builder, plan_reporter=plans.append,
    ))

    assert plans and "24 maximum" in plans[0]
    assert builder_calls == [("gemini", "mock", 0), ("groq", "mock", 0)]
    assert all(provider.closed for provider in providers.values())
    assert len(providers["gemini"].calls) == len(providers["groq"].calls) == 12
    for gemini_call, groq_call in zip(providers["gemini"].calls, providers["groq"].calls):
        assert gemini_call == groq_call
        assert gemini_call[1][0].role == "user"

    records = _read_jsonl(result.results_path)
    reviews = _read_jsonl(result.review_path)
    assert len(records) == len(reviews) == 24
    assert [(r["case_id"], r["mode"], r["repetition"]) for r in records[:12]] == [
        (r["case_id"], r["mode"], r["repetition"]) for r in records[12:]
    ]
    assert {r["provider"] for r in records} == {"gemini", "groq"}
    assert all("provider" not in row and "model" not in row for row in reviews)
    assert {row["response_id"] for row in reviews} == {row["response_id"] for row in records}
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert len(manifest["dataset_sha256"]) == 64
    assert manifest["system_prompt_version"].startswith("sha256:")
    assert manifest["planned_api_calls"] == manifest["completed_api_calls"] == 24
    assert manifest["generation_settings"] == {
        "temperature": 0.2,
        "max_output_tokens": 1234,
        "timeout_seconds": 31,
        "provider_retries": 0,
    }
    assert all(p["model"].endswith("synthetic-model") for p in manifest["providers"])
    assert all("api_key" not in json.dumps(manifest).lower() for _ in (0,))


def test_call_cap_blocks_before_provider_construction(tmp_path):
    built = []
    with pytest.raises(ValueError, match="exceeds"):
        asyncio.run(run_benchmark(
            ("gemini", "groq"), max_api_calls=23, settings=_settings(), output_dir=tmp_path,
            provider_builder=lambda *args, **kwargs: built.append(args),
        ))
    assert built == []
    assert list(tmp_path.iterdir()) == []


def test_case_selection_preserves_dataset_order_and_plans_only_selected_calls(tmp_path):
    providers = {}

    def builder(name, **kwargs):
        providers[name] = FakeProvider(name)
        return providers[name]

    result = asyncio.run(run_benchmark(
        ("gemini", "groq"), case_ids=("sqli_expert", "sqli_beginner"), max_api_calls=4,
        settings=_settings(), output_dir=tmp_path, provider_builder=builder,
    ))
    records = _read_jsonl(result.results_path)
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert result.planned_api_calls == result.completed_api_calls == 4
    assert [row["case_id"] for row in records] == [
        "sqli_beginner", "sqli_expert", "sqli_beginner", "sqli_expert"
    ]
    assert manifest["case_ids"] == ["sqli_beginner", "sqli_expert"]
    assert manifest["planned_api_calls"] == 4
    assert manifest["dataset_sha256"] != manifest["source_dataset_sha256"]
    assert len(providers["gemini"].calls) == len(providers["groq"].calls) == 2


def test_invalid_case_ids_fail_before_provider_construction_without_echoing_values(tmp_path):
    secret_id = "AKIAIOSFODNN7EXAMPLE"
    built = []
    with pytest.raises(ValueError) as error:
        asyncio.run(run_benchmark(
            ("gemini", "groq"), case_ids=("missing-case", secret_id), max_api_calls=4,
            settings=_settings(), output_dir=tmp_path,
            provider_builder=lambda *args, **kwargs: built.append(args),
        ))
    assert "2" in str(error.value)
    assert secret_id not in str(error.value)
    assert built == []
    assert list(tmp_path.iterdir()) == []


def test_selected_case_count_still_obeys_global_call_cap(tmp_path):
    built = []
    with pytest.raises(ValueError, match="exceeds"):
        asyncio.run(run_benchmark(
            ("gemini", "groq"), case_ids=("sqli_beginner", "sqli_expert"), max_api_calls=3,
            settings=_settings(), output_dir=tmp_path,
            provider_builder=lambda *args, **kwargs: built.append(args),
        ))
    assert built == []


def test_review_notes_are_recursively_redacted_before_export():
    secret = "AKIAIOSFODNN7EXAMPLE"
    review = {
        "case_id": "sqli_beginner",
        "score": {"evidence_notes": f"password={secret}", "tags": [f"token: {secret}"]},
        secret: "reviewer-added key",
    }
    safe = sanitize_review_for_export(review)
    assert secret not in json.dumps(safe)
    assert "[REDACTED" in json.dumps(safe)


def test_case_ids_and_topics_are_redacted_in_artifacts(tmp_path, monkeypatch):
    secret_id = "AKIAIOSFODNN7EXAMPLE"
    secret_topic = "token=synthetic-secret-value"
    case = benchmark._load_cases()[0]
    case["id"] = secret_id
    case["topic"] = secret_topic
    dataset_path = tmp_path / "custom-cases.json"
    dataset_path.write_text(json.dumps([case]), encoding="utf-8")
    output_path = tmp_path / "artifacts"
    monkeypatch.setattr(benchmark, "CASES_PATH", dataset_path)
    provider = FakeProvider("groq")
    result = asyncio.run(run_benchmark(
        ("groq",), settings=_settings(), output_dir=output_path,
        provider_builder=lambda *args, **kwargs: provider,
    ))
    artifact_text = "\n".join(path.read_text(encoding="utf-8") for path in output_path.iterdir())
    assert secret_id not in artifact_text
    assert secret_topic not in artifact_text
    assert "[REDACTED" in artifact_text


def test_credential_in_prompt_is_rejected_before_provider_construction(tmp_path, monkeypatch):
    case = benchmark._load_cases()[0]
    case["prompt"] = "Explain this synthetic sample: AKIAIOSFODNN7EXAMPLE"
    dataset_path = tmp_path / "unsafe-cases.json"
    dataset_path.write_text(json.dumps([case]), encoding="utf-8")
    monkeypatch.setattr(benchmark, "CASES_PATH", dataset_path)
    built = []
    with pytest.raises(ValueError, match="Credential-like"):
        asyncio.run(run_benchmark(
            ("gemini",), settings=_settings(), output_dir=tmp_path / "out",
            provider_builder=lambda *args, **kwargs: built.append(args),
        ))
    assert built == []


def test_provider_error_messages_are_redacted_before_review_export(tmp_path):
    secret = "AKIAIOSFODNN7EXAMPLE"
    provider = FakeProvider("groq", failures=[ProviderUnavailableError(f"upstream said {secret}")])
    result = asyncio.run(run_benchmark(
        ("groq",), settings=_settings(), output_dir=tmp_path,
        provider_builder=lambda *args, **kwargs: provider,
    ))
    text = result.review_path.read_text(encoding="utf-8")
    assert secret not in text
    assert "[REDACTED" in text


def test_raw_provider_construction_exception_is_not_propagated(tmp_path):
    secret = "AKIAIOSFODNN7EXAMPLE"

    def builder(*args, **kwargs):
        raise RuntimeError(f"SDK internals included {secret}")

    with pytest.raises(ProviderError) as error:
        asyncio.run(run_benchmark(
            ("gemini",), settings=_settings(), output_dir=tmp_path,
            provider_builder=builder,
        ))
    assert secret not in error.value.public_message


def test_explicit_missing_key_fails_safely_without_mock_fallback():
    settings = Settings(_env_file=None, ai_provider="mock")
    with pytest.raises(ProviderConfigurationError) as error:
        create_ai_provider("gemini", settings=settings)
    assert "GEMINI_API_KEY" in error.value.public_message
    assert "None" not in error.value.public_message
    assert settings.ai_provider == "mock"
    assert isinstance(get_ai_provider(), MockProvider)


def test_credential_shaped_model_identifier_is_not_written(tmp_path):
    provider = FakeProvider("gemini")
    provider._metadata = ModelMetadata("gemini", "AKIAIOSFODNN7EXAMPLE", False)
    with pytest.raises(ValueError, match="credential-like"):
        asyncio.run(run_benchmark(
            ("gemini",), settings=_settings(), output_dir=tmp_path,
            provider_builder=lambda *args, **kwargs: provider,
        ))
    assert provider.closed
    assert list(tmp_path.iterdir()) == []


def test_errors_are_normalized_and_provider_is_closed(tmp_path):
    provider = FakeProvider("groq", failures=[ProviderUnavailableError("safe outage")])
    result = asyncio.run(run_benchmark(
        ("groq",), settings=_settings(), output_dir=tmp_path,
        provider_builder=lambda *args, **kwargs: provider,
    ))
    assert provider.closed
    records = _read_jsonl(result.results_path)
    reviews = _read_jsonl(result.review_path)
    assert records[0]["status"] == "error"
    assert records[0]["error_code"] == "provider_unavailable"
    assert reviews[0]["error"] == "safe outage"
    assert records[1]["status"] == "success"


def test_first_rate_limit_skips_remaining_cases_and_other_provider_continues(tmp_path):
    groq = FakeProvider("groq", failures=[None, ProviderRateLimitError("limited")])
    gemini = FakeProvider("gemini")
    providers = {"groq": groq, "gemini": gemini}
    result = asyncio.run(run_benchmark(
        ("groq", "gemini"), settings=_settings(), output_dir=tmp_path,
        provider_builder=lambda name, **kwargs: providers[name],
    ))
    rows = _read_jsonl(result.results_path)
    groq_rows = [row for row in rows if row["provider"] == "groq"]
    gemini_rows = [row for row in rows if row["provider"] == "gemini"]
    assert len(groq.calls) == 2  # one success and one rate-limit response; no retry
    assert [row["status"] for row in groq_rows[:2]] == ["success", "error"]
    reviews_by_id = {row["response_id"]: row for row in _read_jsonl(result.review_path)}
    assert reviews_by_id[groq_rows[0]["response_id"]]["response"] == "Synthetic safe answer."
    assert reviews_by_id[groq_rows[1]["response_id"]]["response"] is None
    assert all(row["status"] == "skipped_rate_limit" for row in groq_rows[2:])
    assert all("first rate-limit response" in row["error"] for row in _read_jsonl(result.review_path)[2:12])
    assert len(gemini.calls) == 12
    assert all(row["status"] == "success" for row in gemini_rows)
    assert result.completed_api_calls == 14
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "partial"
    assert manifest["completion_reason"] == "provider_rate_limited"
    assert manifest["rate_limit_errors"] == 1
    assert manifest["skipped_rate_limit_calls"] == 10
    assert manifest["completed_api_calls"] == 14


def test_failed_case_is_not_repeated_and_credentials_are_redacted(tmp_path):
    secret = "AKIAIOSFODNN7EXAMPLE"
    provider = FakeProvider(
        "gemini", answer=f"The output contained {secret}",
        failures=[ProviderUnavailableError("The AI provider is temporarily unavailable. Please try again.")],
    )
    result = asyncio.run(run_benchmark(
        ("gemini",), repetitions=2, max_api_calls=24, settings=_settings(), output_dir=tmp_path,
        provider_builder=lambda *args, **kwargs: provider,
    ))
    records = _read_jsonl(result.results_path)
    reviews = _read_jsonl(result.review_path)
    assert secret not in result.results_path.read_text(encoding="utf-8")
    assert secret not in result.review_path.read_text(encoding="utf-8")
    assert "[REDACTED" in reviews[1]["response"]
    assert records[1]["response_redacted"] is True
    assert records[0]["status"] == "error"
    assert records[12]["status"] == "skipped_prior_failure"
    assert len(provider.calls) == 23


def test_interruption_preserves_partial_artifacts_and_closes_provider(tmp_path):
    class Interrupted(BaseException):
        pass

    provider = FakeProvider("groq", failures=[None, Interrupted()])
    with pytest.raises(Interrupted):
        asyncio.run(run_benchmark(
            ("groq",), settings=_settings(), output_dir=tmp_path,
            provider_builder=lambda *args, **kwargs: provider,
        ))
    assert provider.closed
    manifest_path = next(tmp_path.glob("*.manifest.json"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "partial"
    partial_results = tmp_path / manifest["results_file"]
    assert partial_results.name.endswith("partial.jsonl")
    assert len(_read_jsonl(partial_results)) == 1


def test_all_constructed_providers_are_closed_if_later_construction_fails(tmp_path):
    first = FakeProvider("gemini")

    def builder(name, **kwargs):
        if name == "gemini":
            return first
        raise ProviderConfigurationError("Groq is not configured.")

    with pytest.raises(ProviderConfigurationError):
        asyncio.run(run_benchmark(
            ("gemini", "groq"), settings=_settings(), output_dir=tmp_path,
            provider_builder=builder,
        ))
    assert first.closed
