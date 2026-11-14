import asyncio
import json
import logging
import re
import time
from collections.abc import Iterable

from pydantic import BaseModel, ValidationError

from app.ai.checks import Check
from app.ai.client import LLMClient, get_llm_client
from app.ai.errors import AIOutputError, AIProviderError
from app.ai.loader import read_contract, read_prompt
from app.ai.registry import PROMPTS, SHARED_SYSTEM_VERSION
from app.ai.sanitize import clean_text, escape_tags
from app.ai.schemas import TaskError
from app.core.config import settings
from app.core.errors import AppError

log = logging.getLogger(__name__)

_SEMAPHORE = asyncio.Semaphore(5)      # at most 5 model calls at the same time
_P5_SEMAPHORE = asyncio.Semaphore(2)
CALL_TIMEOUT_SECONDS = 90


async def _complete_with_limit(
    prompt_id: str,
    client: LLMClient,
    system: str,
    user: str,
    temperature: float,
) -> str:
    if prompt_id == "P5":
        async with _P5_SEMAPHORE:
            async with _SEMAPHORE:
                return await asyncio.wait_for(
                    client.complete(system, user, temperature),
                    timeout=CALL_TIMEOUT_SECONDS,
                )

    async with _SEMAPHORE:
        return await asyncio.wait_for(
            client.complete(system, user, temperature),
            timeout=CALL_TIMEOUT_SECONDS,
        )


def _safe_check_summary(problems: list[str]) -> str:
    categories = set()
    for problem in problems:
        if problem.startswith("quote not found in the resume:"):
            categories.add("evidence quote not found in resume")
        elif problem.startswith("resume_path does not exist:"):
            categories.add("evidence path not found in resume")
        else:
            categories.add("other validation check")
    return f"{len(problems)} check problem(s): {', '.join(sorted(categories))}"


def strip_code_fences(raw: str) -> str:
    text = raw.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1) if match else text


def build_messages(prompt_id: str, data: dict[str, str], mode_block: str = "") -> tuple[str, str]:
    spec = PROMPTS[prompt_id]
    parts = [
        read_prompt("shared_system", SHARED_SYSTEM_VERSION),
        read_prompt(f"{prompt_id}_{spec.name}", spec.version),
        mode_block,
        "OUTPUT CONTRACT\n" + read_contract(prompt_id),
    ]
    system = "\n\n".join(p for p in parts if p).strip()
    blocks = [
        f"<{tag}>\n{escape_tags(clean_text(str(value)))}\n</{tag}>"
        for tag, value in data.items()
    ]
    user = "\n\n".join(blocks) + "\n\nReturn the JSON now."
    return system, user


def _meta(prompt_id: str, attempts: int, started: float) -> dict:
    spec = PROMPTS[prompt_id]
    return {
        "prompt_id": prompt_id,
        "prompt_name": spec.name,
        "prompt_version": spec.version,
        "model": settings.llm_model,
        "attempts": attempts,
        "seconds": round(time.monotonic() - started, 2),
    }


async def run_task(
    prompt_id: str,
    data: dict[str, str],
    *,
    mode_block: str = "",
    checks: Iterable[Check] = (),
) -> tuple[BaseModel | TaskError, dict]:
    spec = PROMPTS[prompt_id]
    system, user = build_messages(prompt_id, data, mode_block)
    client = get_llm_client()
    checks = tuple(checks)
    hint = ""
    started = time.monotonic()
    last_reason = "reply failed validation"
    
    for attempt in (1, 2):
        try:
            raw = await _complete_with_limit(
                prompt_id,
                client,
                system,
                user + hint,
                spec.temperature,
            )
        except asyncio.TimeoutError as exc:
            raise AIProviderError("The model call timed out") from exc

        try:
            parsed = json.loads(strip_code_fences(raw))
            if isinstance(parsed, dict) and "error" in parsed:
                error = TaskError.model_validate(parsed)
                log.info("ai task error prompt=%s version=%s code=%s",
                         prompt_id, spec.version, error.error)
                return error, _meta(prompt_id, attempt, started)

            result = spec.model.model_validate(parsed)
            problems = [p for check in checks for p in check(result)]
            if not problems:
                meta = _meta(prompt_id, attempt, started)
                log.info("ai call ok prompt=%s version=%s attempts=%s seconds=%s",
                         prompt_id, spec.version, attempt, meta["seconds"])
                return result, meta

            reason = _safe_check_summary(problems)
            last_reason = reason
            hint = ("\n\nYour last reply had these problems. Fix them and reply "
                    "with JSON only:\n- " + "\n- ".join(problems[:5]))

        except json.JSONDecodeError:
            reason = "reply was not valid JSON"
            last_reason = reason
            hint = "\n\nYour last reply was not valid JSON. Reply with valid JSON only."

        except ValidationError as exc:
            errors = exc.errors()[:5]
            reason = "schema errors at " + ", ".join(
                ".".join(str(part) for part in e["loc"]) + f" ({e['type']})" for e in errors)
            last_reason = reason
            hint = ("\n\nYour last reply did not match the schema. Fix these and reply "
                    "with JSON only:\n- " + "\n- ".join(
                        ".".join(str(part) for part in e["loc"]) + ": " + e["msg"]
                        for e in errors))

        log.warning("ai reply rejected prompt=%s version=%s attempt=%s reason=%s",
                    prompt_id, spec.version, attempt, reason)

    log.error("ai call failed prompt=%s version=%s", prompt_id, spec.version)
    raise AIOutputError(
        prompt_id,
        f"reply failed validation after one retry; last failure: {last_reason}",
    )


def unwrap(result: BaseModel | TaskError) -> BaseModel:
    """Turn a model-reported error into an API error the candidate can read."""
    if isinstance(result, TaskError):
        raise AppError(422, result.message)
    return result