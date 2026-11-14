from io import BytesIO

from docx import Document
from pypdf import PdfReader

from app.services.resume_export import build_docx, build_pdf


CONTENT = {
    "contact": {
        "name": "Alex Candidate",
        "email": "alex@example.com",
        "phone": "555-0100",
        "location": "London",
        "links": ["https://example.com"],
    },
    "summary": "Analyst with clear reporting experience.",
    "experience": [
        {
            "id": "exp_1",
            "title": "Data Analyst",
            "company": "Example Co",
            "location": "London",
            "start_date": "2021",
            "end_date": "2024",
            "bullets": [
                {"id": "exp_1_b1", "text": "Built reporting dashboards"}
            ],
        }
    ],
    "education": [
        {
            "id": "edu_1",
            "institution": "Example University",
            "degree": "BSc",
            "field": "Statistics",
            "end_date": "2020",
        }
    ],
    "skills": [{"name": "Python", "category": "technical"}],
    "projects": [
        {
            "id": "project_1",
            "name": "Reporting Project",
            "bullets": [
                {"id": "project_1_b1", "text": "Created a weekly report"}
            ],
        }
    ],
    "certifications": [
        {
            "id": "cert_1",
            "name": "Data Certificate",
            "issuer": "Example Institute",
            "date": "2022",
        }
    ],
    "other_sections": [
        {"heading": "Community", "text": "Volunteer data mentor"}
    ],
}


def test_build_docx_exports_resume_sections_and_contact():
    data = build_docx(CONTENT)
    document = Document(BytesIO(data))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)

    assert data.startswith(b"PK")
    assert "Alex Candidate" in text
    assert "alex@example.com" in text
    assert "Built reporting dashboards" in text
    assert "Example University" in text
    assert "Python" in text
    assert "Reporting Project" in text
    assert "Data Certificate" in text
    assert "Volunteer data mentor" in text


def test_build_pdf_renders_a_valid_document_and_escapes_resume_html():
    content = {
        **CONTENT,
        "summary": "Analyst & researcher <script>alert('x')</script>.",
    }

    data = build_pdf(content)
    reader = PdfReader(BytesIO(data))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)

    assert data.startswith(b"%PDF-")
    assert "Alex Candidate" in text
    assert "Analyst & researcher <script>alert('x')</script>." in text
    assert "Built reporting dashboards" in text
