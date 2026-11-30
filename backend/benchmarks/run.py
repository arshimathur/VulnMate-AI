import argparse
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from app.ai.base import ConversationMessage, ProviderError
from app.ai.factory import get_ai_provider
from app.ai.prompts import get_system_prompt
from app.core.config import get_settings, Settings

CASES_PATH = Path(__file__).with_name("cases.json")
RESULTS_DIR = Path(__file__).with_name("results")
SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{25,}"),
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)(api[_ -]?key|password|secret)\s*[:=]\s*[^\s,;]+"),
)


def redact_secret_shapes(value: str) -> str:
    for pattern in SECRET_PATTERNS:
        value = pattern.sub("[REDACTED_SECRET_SHAPE]", value)
    return value


async def run(provider_name: str, repetitions: int) -> Path:
    settings = get_settings()
    if settings.ai_provider != provider_name:
        raise SystemExit(f"Set AI_PROVIDER={provider_name} in the backend environment before running.")
    provider = get_ai_provider()
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    output = RESULTS_DIR / f"{provider_name}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.jsonl"
    with output.open("w", encoding="utf-8") as result_file:
        for repetition in range(1, repetitions + 1):
            for case in cases:
                started = perf_counter()
                row: dict[str, object] = {
                    "run_at": datetime.now(timezone.utc).isoformat(),
                    "repetition": repetition,
                    "provider": provider.metadata.provider,
                    "model": provider.metadata.model,
                    "case_id": case["id"],
                    "topic": case["topic"],
                    "mode": case["mode"],
                    "prompt": case["prompt"],
                    "expected_points": case["must_cover"],
                    "review": None,
                }
                try:
                    answer = await provider.generate(
                        system_prompt=get_system_prompt(case["mode"]),
                        messages=[ConversationMessage(role="user", content=case["prompt"])],
                        mode=case["mode"],
                    )
                    row["response"] = redact_secret_shapes(answer)
                except ProviderError as exc:
                    row["error_code"] = exc.error_code
                    row["error"] = redact_secret_shapes(exc.public_message)
                row["latency_seconds"] = round(perf_counter() - started, 3)
                result_file.write(json.dumps(row, ensure_ascii=False) + "\n")
                result_file.flush()
    await provider.aclose()
    get_ai_provider.cache_clear()
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the explicit synthetic VulnMate provider benchmark.")
    parser.add_argument("--provider", choices=("gemini", "groq"), required=True)
    parser.add_argument("--run-live", action="store_true", required=True, help="Confirm that this run calls the configured external provider.")
    parser.add_argument("--repetitions", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 5:
        parser.error("--repetitions must be between 1 and 5")
    path = asyncio.run(run(args.provider, args.repetitions))
    print(f"Synthetic benchmark results written to {path}")


if __name__ == "__main__":
    main()
