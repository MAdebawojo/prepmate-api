import html
from io import BytesIO
from typing import Any

from docx import Document

from app.ai.schemas import ResumeContent


def _validated_content(content: dict[str, Any]) -> ResumeContent:
    return ResumeContent.model_validate(content)


def _contact_line(content: ResumeContent) -> str:
    return " | ".join(
        value
        for value in (
            content.contact.email,
            content.contact.phone,
            content.contact.location,
            *content.contact.links,
        )
        if value
    )


def build_docx(content: dict[str, Any]) -> bytes:
    resume = _validated_content(content)
    document = Document()
    document.add_heading(resume.contact.name or "Resume", level=0)

    contact_line = _contact_line(resume)
    if contact_line:
        document.add_paragraph(contact_line)
    if resume.summary:
        document.add_heading("Summary", level=1)
        document.add_paragraph(resume.summary)

    if resume.experience:
        document.add_heading("Experience", level=1)
        for job in resume.experience:
            document.add_heading(
                ", ".join(value for value in (job.title, job.company) if value),
                level=2,
            )
            dates = " to ".join(
                value for value in (job.start_date, job.end_date) if value
            )
            if dates:
                document.add_paragraph(dates)
            if job.location:
                document.add_paragraph(job.location)
            for bullet in job.bullets:
                document.add_paragraph(bullet.text, style="List Bullet")

    if resume.education:
        document.add_heading("Education", level=1)
        for education in resume.education:
            document.add_heading(
                " ".join(
                    value
                    for value in (
                        education.degree,
                        education.field,
                        education.institution,
                    )
                    if value
                ),
                level=2,
            )
            if education.end_date:
                document.add_paragraph(education.end_date)

    if resume.skills:
        document.add_heading("Skills", level=1)
        document.add_paragraph(
            ", ".join(skill.name for skill in resume.skills)
        )

    if resume.projects:
        document.add_heading("Projects", level=1)
        for project in resume.projects:
            document.add_heading(project.name or "Project", level=2)
            for bullet in project.bullets:
                document.add_paragraph(bullet.text, style="List Bullet")

    if resume.certifications:
        document.add_heading("Certifications", level=1)
        for certification in resume.certifications:
            document.add_paragraph(
                ", ".join(
                    value
                    for value in (
                        certification.name,
                        certification.issuer,
                        certification.date,
                    )
                    if value
                )
            )

    for section in resume.other_sections:
        if section.heading:
            document.add_heading(section.heading, level=1)
        if section.text:
            document.add_paragraph(section.text)

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pdf(content: dict[str, Any]) -> bytes:
    from weasyprint import HTML

    resume = _validated_content(content)
    sections = []

    contact_line = _contact_line(resume)
    if contact_line:
        sections.append(f"<p class=\"contact\">{html.escape(contact_line)}</p>")
    if resume.summary:
        sections.append(
            "<section><h2>Summary</h2>"
            f"<p>{html.escape(resume.summary)}</p></section>"
        )

    if resume.experience:
        entries = []
        for job in resume.experience:
            heading = ", ".join(
                value for value in (job.title, job.company) if value
            )
            dates = " to ".join(
                value for value in (job.start_date, job.end_date) if value
            )
            details = [html.escape(value) for value in (dates, job.location) if value]
            bullets = "".join(
                f"<li>{html.escape(bullet.text)}</li>"
                for bullet in job.bullets
            )
            entries.append(
                f"<article><h3>{html.escape(heading)}</h3>"
                f"{''.join(f'<p>{detail}</p>' for detail in details)}"
                f"<ul>{bullets}</ul></article>"
            )
        sections.append(
            "<section><h2>Experience</h2>" + "".join(entries) + "</section>"
        )

    if resume.education:
        entries = []
        for education in resume.education:
            heading = " ".join(
                value
                for value in (
                    education.degree,
                    education.field,
                    education.institution,
                )
                if value
            )
            details = (
                f"<p>{html.escape(education.end_date)}</p>"
                if education.end_date
                else ""
            )
            entries.append(
                f"<article><h3>{html.escape(heading)}</h3>{details}</article>"
            )
        sections.append(
            "<section><h2>Education</h2>" + "".join(entries) + "</section>"
        )

    if resume.skills:
        skills = ", ".join(skill.name for skill in resume.skills)
        sections.append(
            "<section><h2>Skills</h2>"
            f"<p>{html.escape(skills)}</p></section>"
        )

    if resume.projects:
        entries = []
        for project in resume.projects:
            bullets = "".join(
                f"<li>{html.escape(bullet.text)}</li>"
                for bullet in project.bullets
            )
            entries.append(
                f"<article><h3>{html.escape(project.name)}</h3>"
                f"<ul>{bullets}</ul></article>"
            )
        sections.append(
            "<section><h2>Projects</h2>" + "".join(entries) + "</section>"
        )

    if resume.certifications:
        certifications = "".join(
            "<li>"
            + html.escape(
                ", ".join(
                    value
                    for value in (
                        item.name,
                        item.issuer,
                        item.date,
                    )
                    if value
                )
            )
            + "</li>"
            for item in resume.certifications
        )
        sections.append(
            "<section><h2>Certifications</h2>"
            f"<ul>{certifications}</ul></section>"
        )

    for section in resume.other_sections:
        heading = (
            f"<h2>{html.escape(section.heading)}</h2>"
            if section.heading
            else ""
        )
        text = f"<p>{html.escape(section.text)}</p>" if section.text else ""
        if heading or text:
            sections.append(f"<section>{heading}{text}</section>")

    name = html.escape(resume.contact.name or "Resume")
    markup = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
@page {{ size: A4; margin: 18mm; }}
body {{ color: #222; font: 10pt sans-serif; line-height: 1.4; }}
h1 {{ border-bottom: 2px solid #444; font-size: 24pt; margin-bottom: 4pt; }}
h2 {{ border-bottom: 1px solid #aaa; font-size: 14pt; margin-top: 16pt; }}
h3 {{ font-size: 11pt; margin-bottom: 2pt; }}
p {{ margin: 3pt 0; }}
article {{ break-inside: avoid; margin: 8pt 0; }}
ul {{ margin: 3pt 0; padding-left: 18pt; }}
.contact {{ color: #444; }}
</style>
</head>
<body>
<h1>{name}</h1>
{''.join(sections)}
</body>
</html>"""
    return HTML(string=markup).write_pdf()
