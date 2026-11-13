import re
import unicodedata

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)

# Every tag name that can wrap data in a prompt. A resume, job description,
# or answer must never be able to open or close one of these.
TAGS = (
    "resume_text", "resume_json", "resume_snapshot", "job_description",
    "job_description_snapshot", "requirements", "matches", "finding",
    "clarification_answer", "question", "candidate_answer", "previous_attempt",
    "answer_source", "ledger", "suggested_text", "evaluations",
    "target_role", "company_name", "context_note", "max_questions",
)
_TAG_PATTERN = re.compile(r"</?\s*(?:" + "|".join(TAGS) + r")\s*>", re.IGNORECASE)


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return re.sub(r"[ \t]+", " ", text).strip()


def escape_tags(text: str) -> str:
    return _TAG_PATTERN.sub("", text)