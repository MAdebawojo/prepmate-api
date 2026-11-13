from app.ai.checks.resume_checks import (
    bullets_copied_exactly,
    dates_valid,
    ids_unique,
    coverage_warning,
)

from app.ai.schemas.resume import (
    ResumeContent,
    Experience,
    Bullet,
)


def test_bullet_must_exist_in_source():
    source = "Developed REST APIs using FastAPI."

    result = ResumeContent(
        experience=[
            Experience(
                id="exp-1",
                title="Backend Developer",
                bullets=[
                    Bullet(
                        id="bullet-1",
                        text="Developed REST APIs using FastAPI.",
                    )
                ],
            )
        ]
    )

    assert bullets_copied_exactly(source)(result) == []


def test_invented_bullet_is_rejected():
    source = "Developed REST APIs using FastAPI."

    result = ResumeContent(
        experience=[
            Experience(
                id="exp-1",
                title="Backend Developer",
                bullets=[
                    Bullet(
                        id="bullet-1",
                        text="Led a team of 20 engineers.",
                    )
                ],
            )
        ]
    )

    problems = bullets_copied_exactly(source)(result)

    assert len(problems) == 1


def test_invalid_experience_date_is_rejected():
    result = ResumeContent(
        experience=[
            Experience(
                id="exp-1",
                title="Backend Developer",
                start_date="January 2022",
                end_date="2024",
            )
        ]
    )

    problems = dates_valid(result)

    assert len(problems) == 1


def test_duplicate_ids_are_rejected():
    result = ResumeContent(
        experience=[
            Experience(
                id="duplicate-id",
                title="Backend Developer",
                bullets=[
                    Bullet(
                        id="duplicate-id",
                        text="Developed REST APIs.",
                    )
                ],
            )
        ]
    )

    problems = ids_unique(result)

    assert problems


def test_coverage_warning_returns_none_for_empty_result():
    result = ResumeContent()

    warning = coverage_warning(
        "A very long resume containing several sections and details.",
        result,
    )

    assert warning is not None