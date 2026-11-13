from functools import lru_cache
from pathlib import Path

PROMPT_DIR = Path(__file__).parent / "prompts"
CONTRACT_DIR = Path(__file__).parent / "contracts"


def _read(path: Path) -> str:
    if not path.exists():
        raise RuntimeError(f"AI file is missing: {path}")
    return path.read_text(encoding="utf-8").strip()


@lru_cache
def read_prompt(file_stem: str, version: str) -> str:
    return _read(PROMPT_DIR / f"{file_stem}.{version}.txt")


@lru_cache
def read_contract(prompt_id: str) -> str:
    return _read(CONTRACT_DIR / f"S{prompt_id[1:]}.txt")