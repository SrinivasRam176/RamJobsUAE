"""Evidence-selected tailoring. Raw source text never leaves the app."""

from io import BytesIO
import json
from pathlib import Path
import re

from docx import Document
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from pydantic import BaseModel, ConfigDict, Field

SKILLS = (
    "accounting", "agile", "analytics", "aws", "azure", "budgeting", "clinical care",
    "compliance", "construction", "customer service", "cybersecurity", "data analysis",
    "docker", "excel", "financial reporting", "forecasting", "git", "inventory", "java",
    "javascript", "kubernetes", "logistics", "machine learning", "nursing", "operations",
    "payroll", "power bi", "procurement", "project management", "python", "quality assurance",
    "react", "reconciliation", "risk management", "sales", "sap", "scrum", "sql", "supply chain",
    "tableau", "terraform", "testing", "typescript", "warehouse", "workday", "revit", "autocad",
    "networking", "recruitment", "hospitality", "auditing", "safety", "leadership", "communication",
    "presentation", "research", "software development", "stakeholder management",
)
SKILL_PATTERNS = {
    name: re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I) for name in SKILLS
}
NEGATIVE = re.compile(r"\b(?:no|without|not|learning|aspiring|seeking|interested in|want to learn)\b", re.I)
CONTACT = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|https?://|\+?\d[\d ()-]{7,}\d", re.I)
DEFAULT_MODEL = "gemini-3.5-flash-lite"
INSTRUCTIONS = (
    "Select candidate evidence IDs for a targeted resume. Input consists only of "
    "application-defined skill labels and integer IDs. Select only listed IDs, strongest "
    "evidence first. Use evidence with target overlap when possible. Do not generate text, "
    "claims, skill names, qualifications or facts. Return only the requested schema."
)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary_ids: list[int] = Field(max_length=2)
    bullet_ids: list[int] = Field(max_length=6)


def skill_labels(text):
    return [label for label, pattern in SKILL_PATTERNS.items() if pattern.search(text)]


def evidence(cv_text, job_description, *, job_title=""):
    candidates = {}
    for index, raw in enumerate(cv_text.splitlines()):
        line = raw.strip().lstrip("•*- ").strip()
        if not 12 <= len(line) <= 350 or CONTACT.search(line) or NEGATIVE.search(line):
            continue
        labels = skill_labels(line)
        if labels:
            candidates[index] = (line, labels)
        if len(candidates) >= 150:
            break
    return candidates, skill_labels(f"{job_title}\n{job_description}")


def choose_locally(candidates, target):
    ordered = sorted(
        candidates, key=lambda key: -len(set(candidates[key][1]).intersection(target))
    )
    return Selection(summary_ids=ordered[:2], bullet_ids=ordered[:6])


def choose_with_gemini(api_key, model, candidates, target):
    from google import genai
    from google.genai import types

    # Only vocabulary labels owned by the app and non-identifying row IDs are shared.
    redacted = {"target_skills": target, "evidence": [
        {"id": key, "skills": labels} for key, (_, labels) in candidates.items()
    ]}
    config = types.GenerateContentConfig(
        system_instruction=INSTRUCTIONS, response_mime_type="application/json",
        response_schema=Selection, temperature=0, max_output_tokens=1024,
    )
    client = genai.Client(
        api_key=api_key, http_options=types.HttpOptions(
            timeout=15_000, retry_options=types.HttpRetryOptions(attempts=1)
        )
    )
    try:
        response = client.models.generate_content(
            model=model, contents=json.dumps(redacted, ensure_ascii=True), config=config
        )
        selected = Selection.model_validate_json(response.text or "")
    finally:
        client.close()
    for selected_ids in (selected.summary_ids, selected.bullet_ids):
        if len(selected_ids) != len(set(selected_ids)) or set(selected_ids) - candidates.keys():
            raise ValueError("The AI response referenced invalid evidence.")
    return selected


def tailor(cv_text, job, *, consent=False, api_key="", model=DEFAULT_MODEL, chooser=choose_with_gemini):
    if not cv_text.strip():
        raise ValueError("Provide a master CV first.")
    candidates, target = evidence(cv_text, job.get("description") or "", job_title=job.get("title") or "")
    method = "Local evidence selection"
    attempted = bool(consent and api_key and candidates)
    outcome = "not_requested"
    selection = choose_locally(candidates, target)
    if attempted:
        try:
            selection = chooser(api_key, model, candidates, target)
            method = "Gemini evidence selection"
            outcome = "succeeded"
        except Exception as error:
            outcome = "quota_or_rate_limit" if getattr(error, "code", None) == 429 else "failed"
    selected = dict.fromkeys([*selection.summary_ids, *selection.bullet_ids])
    labels = {label for item in selected for label in candidates[item][1]}
    return {
        "original": cv_text,
        "summary": [candidates[item][0] for item in selection.summary_ids],
        "skills": sorted(labels, key=lambda label: (label not in target, label)),
        "bullets": [candidates[item][0] for item in selection.bullet_ids],
        "method": method, "ai_attempted": attempted, "ai_outcome": outcome,
    }


def application_copy(job, tailored):
    title = " ".join(job["title"].split())[:180]
    employer = " ".join((job["company"] or "your company").split())[:150]
    evidence_block = ""
    if tailored["summary"]:
        evidence_block = "\n\nRelevant evidence from my resume:\n" + "\n".join(
            f"- {line}" for line in tailored["summary"]
        )
    letter = (
        f"Dear {employer} hiring team,\n\nI am applying for the {title} position. "
        f"I would welcome the opportunity to discuss how my background relates to the role."
        f"{evidence_block}\n\nThank you for considering my application.\n\nKind regards"
    )
    email = f"Hello {employer} hiring team,\n\nPlease find my resume attached for the {title} position."
    email += f"{evidence_block}\n\nThank you for your consideration.\n\nKind regards"
    return f"Application for {title}", letter, email


def resume_sections(tailored):
    return (
        ("Professional Summary", tailored["summary"]),
        ("Skills Referenced in the CV", [", ".join(tailored["skills"])] if tailored["skills"] else []),
        ("Experience Highlights", [f"- {line}" for line in tailored["bullets"]]),
        ("Master CV", tailored["original"].splitlines()),
    )


def render_docx(tailored):
    document = Document()
    for heading, lines in resume_sections(tailored):
        if lines:
            document.add_heading(heading, level=1)
            for line in lines:
                document.add_paragraph(line)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def render_pdf(tailored):
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not font.exists():
        raise ValueError("PDF fonts are unavailable. Use DOCX or install fonts-dejavu-core.")
    from fontTools.ttLib import TTFont

    with TTFont(font, lazy=True) as reader:
        supported = reader.getBestCmap()
    pdf = FPDF()
    pdf.add_page()
    pdf.add_font("Resume", fname=font)
    for heading, lines in resume_sections(tailored):
        if not lines:
            continue
        pdf.set_font("Resume", size=14)
        pdf.multi_cell(0, 8, heading, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("Resume", size=10)
        for line in lines:
            line = line.replace("\t", "    ")
            if any(ord(character) not in supported for character in line):
                raise ValueError("The PDF font cannot render some characters. Download DOCX instead.")
            pdf.multi_cell(0, 5, line or " ", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(4)
    return bytes(pdf.output())
