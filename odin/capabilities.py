"""Capability system: a topic AI is not just a chatbot.

When Odin makes an AI for a topic, the topic itself decides which real
tools and workflows that AI gets: a tutor AI gets an answer-key maker,
an answer-script checker (scan/OCR), a doubt queue and a progress
report; a shop AI gets bill reading, stock reports and reminders; and
so on. This module is the general system behind that - no single topic
is hardcoded as a special case in the runners.

How planning works (no weak fallback):
- `plan_capabilities` is a deterministic, offline planner. It matches
  the topic/description against general domain patterns (education,
  business, health, legal/documents, coding, farming, support) plus
  cross-cutting signals (scan/photo -> OCR, schedule -> reminders,
  check/score -> rubric matching, ...). It needs no API key and never
  pretends a teacher was involved.
- A strong teacher may *enrich* the plan afterwards
  (`enrich_capabilities_with_teacher`), but only when a strong teacher
  is actually available. With no teacher it raises instead of silently
  downgrading to a weaker invented plan. The offline plan stays the
  core either way.
- Every capability says honestly whether it is `ready` (a local runner
  in this module does the work now) or `planned` (needs teacher input
  or a later integration step). Nothing is marked ready that is not.

Runtime rules: everything here runs locally and deterministically, no
API calls, no secrets. OCR uses a local tesseract binary / pytesseract
when present and otherwise fails honestly with install guidance - it
never fakes text from an image. Answer keys never invent answers: a
question with no teacher-provided answer is marked as missing.
"""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

CAPABILITIES_FILE = "capabilities.json"
DOUBTS_FILE = "doubts.json"
REGISTRY_VERSION = 1

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff",
                    ".webp", ".gif"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".text", ".csv"}

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "of",
    "to", "in", "on", "at", "for", "and", "or", "but", "with", "by",
    "from", "as", "it", "its", "this", "that", "these", "those", "i",
    "you", "he", "she", "we", "they", "do", "does", "did", "will",
    "would", "can", "could", "should", "into", "than", "then", "so",
    "such", "if", "when", "what", "which", "who", "how", "why",
}


class OCRUnavailableError(RuntimeError):
    """Image text could not be read locally; carries install guidance."""


class TeacherRequiredError(RuntimeError):
    """Teacher enrichment was asked for without a strong teacher."""


# --- Capability shape -------------------------------------------------------
def _cap(cap_id, name, what, inputs, outputs, steps, kind, runner="",
         domain="generic", status=None):
    return {
        "id": cap_id,
        "name": name,
        "what_it_does": what,
        "inputs": list(inputs),
        "outputs": list(outputs),
        "steps": list(steps),
        "kind": kind,
        "runner": runner,
        "domain": domain,
        "source": "offline-planner",
        # Honest status: ready only when a local runner exists.
        "status": status or ("ready" if runner else "planned"),
    }


def normalize_capability(cap):
    """Validate/clean one capability dict; raises ValueError if unusable."""
    if not isinstance(cap, dict):
        raise ValueError("A capability must be a dictionary.")
    cap_id = re.sub(r"[^a-z0-9]+", "-", str(cap.get("id") or "")
                    .strip().lower()).strip("-")
    name = str(cap.get("name") or "").strip()
    if not cap_id or not name:
        raise ValueError("A capability needs an id and a name.")
    def _list(value):
        if isinstance(value, (list, tuple)):
            return [str(v).strip() for v in value if str(v).strip()]
        return [str(value).strip()] if str(value or "").strip() else []
    runner = str(cap.get("runner") or "").strip()
    status = str(cap.get("status") or "").strip().lower()
    if status not in ("ready", "planned", "disabled"):
        status = "ready" if runner else "planned"
    return {
        "id": cap_id,
        "name": name,
        "what_it_does": str(cap.get("what_it_does") or "").strip(),
        "inputs": _list(cap.get("inputs")),
        "outputs": _list(cap.get("outputs")),
        "steps": _list(cap.get("steps")),
        "kind": str(cap.get("kind") or "tool").strip() or "tool",
        "runner": runner,
        "domain": str(cap.get("domain") or "generic").strip() or "generic",
        "source": str(cap.get("source") or "offline-planner").strip(),
        "status": status,
    }


# --- Domain patterns ----------------------------------------------------------
# Each domain: trigger words (matched on word boundaries in topic +
# description) and the capability templates that topic automatically
# gets. Templates reuse the same generic runners, so a new domain is
# data, not new code.
def _education_caps():
    d = "education"
    return [
        _cap("answer-key-maker", "Answer-key maker",
             "Turns the teacher's questions (with the teacher's answers) "
             "into a clean, ready-to-use answer key. It never invents an "
             "answer: a question with no answer is marked for the teacher.",
             ["question paper text (typed, pasted, or scanned)",
              "the teacher's correct answers"],
             ["answer key with marks per question",
              "list of questions still missing an answer"],
             ["Read the questions and number them",
              "Attach the teacher's answer and marks to each question",
              "Mark any question that has no answer yet",
              "Save the answer key so scripts can be checked against it"],
             "workflow", runner="make_answer_key", domain=d),
        _cap("answer-script-checker", "Answer-script checker (scan / OCR)",
             "Reads a student's answer script (typed text, or a scanned "
             "photo read with local OCR) and matches each answer against "
             "the answer key, question by question, with marks and a "
             "plain report the teacher can verify.",
             ["a saved answer key",
              "student answer script as text or scanned image"],
             ["marks per question with what matched and what was missing",
              "total score and a report in simple words"],
             ["Read the script (OCR if it is a scanned image)",
              "Split it into answers by question number",
              "Match each answer's key points against the answer key",
              "Give marks per question and write the report"],
             "workflow", runner="check_answer_script", domain=d),
        _cap("scan-and-read", "Scan and read (OCR / image processing)",
             "Reads text out of photos and scans of question papers, "
             "answer scripts and notes using local OCR, so paper work "
             "becomes text the other tools can use.",
             ["photo or scan of a paper (.png, .jpg, ...)"],
             ["the text found in the image"],
             ["Open the image on this computer",
              "Run local OCR (tesseract) - no internet, no API",
              "Return the text, or say honestly if OCR is not installed"],
             "tool", runner="extract_text", domain=d),
        _cap("doubt-queue", "Doubt queue",
             "Collects student doubts in one list so no question is lost. "
             "The teacher (or the AI, when it can) answers them one by "
             "one and each doubt is marked resolved.",
             ["a student doubt, with the student's name and subject"],
             ["numbered list of open and resolved doubts"],
             ["Add the doubt to the queue with a number",
              "Show open doubts first",
              "Save the answer and mark the doubt resolved"],
             "queue", runner="add_doubt", domain=d),
        _cap("progress-report", "Progress report",
             "Makes a simple progress report from test scores and doubt "
             "counts: average score, strong topics, weak topics and the "
             "next things to practise.",
             ["test scores", "strong and weak topics", "doubt counts"],
             ["progress report in simple words (markdown)"],
             ["Collect the scores and topic lists",
              "Work out the average and completion",
              "Write the report with clear next steps"],
             "report", runner="progress_report", domain=d),
        _cap("lesson-summary", "Lesson summary maker",
             "Turns long notes or a chapter into a short summary with the "
             "key points, for quick revision before a test.",
             ["notes or chapter text"],
             ["short summary with key points"],
             ["Read the text", "Pick the sentences that carry the main "
              "points", "Return them in the original order"],
             "tool", runner="summarize_text", domain=d),
        _cap("class-reminders", "Class and test reminders",
             "Keeps a simple reminder list for classes, tests and "
             "homework dates so nothing is missed.",
             ["class, test or homework dates"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what is coming up"],
             "workflow", runner="make_reminder_plan", domain=d),
    ]


def _business_caps():
    d = "business"
    return [
        _cap("bill-reader", "Bill and invoice reader",
             "Reads a bill or invoice (text or scanned photo) and pulls "
             "out the useful fields: amounts, dates, phone, email.",
             ["bill text or scanned bill image"],
             ["extracted fields (amounts, dates, contacts)"],
             ["Read the bill (OCR if it is an image)",
              "Find amounts, dates and contact details",
              "Return them as clean fields"],
             "tool", runner="extract_fields", domain=d),
        _cap("daily-summary", "Daily business summary",
             "Turns the day's notes, orders or messages into a short "
             "summary of what happened and what is pending.",
             ["day notes, orders or messages as text"],
             ["short daily summary"],
             ["Read the text", "Pick the key points",
              "Return a short summary"],
             "report", runner="summarize_text", domain=d),
        _cap("business-report", "Business progress report",
             "Makes a simple report from sales/stock numbers: totals, "
             "averages, what is doing well and what needs attention.",
             ["sales or stock numbers", "strong and weak areas"],
             ["progress report in simple words (markdown)"],
             ["Collect the numbers", "Work out totals and averages",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
        _cap("customer-reminders", "Customer and payment reminders",
             "Keeps a reminder list for payments due, deliveries and "
             "follow-ups, soonest first.",
             ["payment, delivery or follow-up dates"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what needs attention"],
             "workflow", runner="make_reminder_plan", domain=d),
        _cap("order-queue", "Order and task queue",
             "Collects orders and tasks in one numbered list; each one "
             "is marked done when finished, so nothing is lost.",
             ["an order or task, with who asked"],
             ["numbered list of open and done items"],
             ["Add the item with a number", "Show open items first",
              "Mark items done with a note"],
             "queue", runner="add_doubt", domain=d),
        _cap("document-checker", "Document checker",
             "Checks a document (quotation, order, form) against a "
             "checklist and reports what is present and what is missing.",
             ["document text", "checklist of required points"],
             ["score with present/missing points"],
             ["Read the document", "Match each checklist point",
              "Report the score and the gaps"],
             "tool", runner="score_against_rubric", domain=d),
    ]


def _health_caps():
    d = "health"
    return [
        _cap("visit-summary", "Visit and report summary",
             "Turns visit notes or a health report into a short, clear "
             "summary. It only organises information - it does not "
             "diagnose or replace a doctor.",
             ["visit notes or report text"],
             ["short summary with key points"],
             ["Read the text", "Pick the key points",
              "Return a short summary"],
             "tool", runner="summarize_text", domain=d),
        _cap("report-field-reader", "Health report field reader",
             "Reads a report (text or scanned photo) and pulls out dates, "
             "values and contact details as clean fields.",
             ["report text or scanned report image"],
             ["extracted fields (dates, values, contacts)"],
             ["Read the report (OCR if it is an image)",
              "Find dates, numbers and contacts",
              "Return them as clean fields"],
             "tool", runner="extract_fields", domain=d),
        _cap("medicine-reminders", "Medicine and checkup reminders",
             "Keeps a reminder list for medicine times, checkups and "
             "follow-up visits, soonest first.",
             ["medicine, checkup or follow-up dates"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what is coming up"],
             "workflow", runner="make_reminder_plan", domain=d),
        _cap("health-progress-report", "Health progress report",
             "Makes a simple progress report from recorded readings or "
             "completed checkups: averages, what improved, what to watch. "
             "For records only, not medical advice.",
             ["recorded readings or completed items"],
             ["progress report in simple words (markdown)"],
             ["Collect the numbers", "Work out averages and completion",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
        _cap("question-queue", "Question queue for the doctor",
             "Collects questions to ask at the next visit in one list, "
             "and stores the answers when they come.",
             ["a question, with who asked"],
             ["numbered list of open and answered questions"],
             ["Add the question with a number",
              "Show open questions first",
              "Save the answer and mark it resolved"],
             "queue", runner="add_doubt", domain=d),
    ]


def _legal_caps():
    d = "legal"
    return [
        _cap("document-summary", "Document summary maker",
             "Turns a long agreement or document into a short summary "
             "with the key points. It organises text; it is not legal "
             "advice.",
             ["document text"],
             ["short summary with key points"],
             ["Read the document", "Pick the key sentences",
              "Return them in the original order"],
             "tool", runner="summarize_text", domain=d),
        _cap("document-field-reader", "Document field reader",
             "Reads a document (text or scanned photo) and pulls out "
             "names, dates, amounts and contacts as clean fields.",
             ["document text or scanned document image"],
             ["extracted fields (dates, amounts, contacts)"],
             ["Read the document (OCR if it is an image)",
              "Find dates, amounts and contacts",
              "Return them as clean fields"],
             "tool", runner="extract_fields", domain=d),
        _cap("document-checklist-checker", "Document checklist checker",
             "Checks a document against a checklist of required clauses "
             "or points and reports what is present and what is missing.",
             ["document text", "checklist of required points"],
             ["score with present/missing points"],
             ["Read the document", "Match each checklist point",
              "Report the score and the gaps"],
             "tool", runner="score_against_rubric", domain=d),
        _cap("deadline-reminders", "Deadline reminders",
             "Keeps a reminder list for filing dates, hearings and "
             "renewals, soonest first.",
             ["deadline dates"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what is coming up"],
             "workflow", runner="make_reminder_plan", domain=d),
        _cap("case-progress-report", "Case progress report",
             "Makes a simple progress report: what is done, what is "
             "pending and the next steps.",
             ["completed and pending items"],
             ["progress report in simple words (markdown)"],
             ["Collect the items", "Work out completion",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
    ]


def _coding_caps():
    d = "coding"
    return [
        _cap("bug-report-reader", "Bug report reader",
             "Reads a bug report or error log and pulls out the useful "
             "fields: error names, dates, versions, contacts.",
             ["bug report or log text"],
             ["extracted fields"],
             ["Read the text", "Find errors, dates and versions",
              "Return them as clean fields"],
             "tool", runner="extract_fields", domain=d),
        _cap("task-queue", "Task and bug queue",
             "Collects tasks and bugs in one numbered list; each is "
             "marked resolved with a note when fixed.",
             ["a task or bug, with who reported it"],
             ["numbered list of open and resolved items"],
             ["Add the item with a number", "Show open items first",
              "Mark items resolved with the fix note"],
             "queue", runner="add_doubt", domain=d),
        _cap("review-checklist-checker", "Review checklist checker",
             "Checks a change description or document against a review "
             "checklist (tests, docs, error handling) and reports gaps.",
             ["change description text", "review checklist"],
             ["score with present/missing points"],
             ["Read the text", "Match each checklist point",
              "Report the score and the gaps"],
             "tool", runner="score_against_rubric", domain=d),
        _cap("release-summary", "Release summary maker",
             "Turns commit notes or a changelog into a short release "
             "summary users can read.",
             ["changelog or notes text"],
             ["short release summary"],
             ["Read the text", "Pick the key points",
              "Return a short summary"],
             "report", runner="summarize_text", domain=d),
        _cap("project-progress-report", "Project progress report",
             "Makes a simple progress report from finished/pending work "
             "and test scores.",
             ["completed and pending items", "test scores"],
             ["progress report in simple words (markdown)"],
             ["Collect the numbers", "Work out completion and averages",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
    ]


def _farming_caps():
    d = "farming"
    return [
        _cap("field-diary-summary", "Field diary summary",
             "Turns field notes into a short summary of what was done "
             "and what the crop needs next.",
             ["field notes text"],
             ["short summary with key points"],
             ["Read the notes", "Pick the key points",
              "Return a short summary"],
             "tool", runner="summarize_text", domain=d),
        _cap("farm-reminders", "Sowing, spray and harvest reminders",
             "Keeps a reminder list for sowing, spraying, watering and "
             "harvest dates, soonest first.",
             ["farm task dates"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what is coming up"],
             "workflow", runner="make_reminder_plan", domain=d),
        _cap("expense-reader", "Bill and expense reader",
             "Reads a seed/fertiliser bill (text or scanned photo) and "
             "pulls out amounts, dates and contacts.",
             ["bill text or scanned bill image"],
             ["extracted fields (amounts, dates, contacts)"],
             ["Read the bill (OCR if it is an image)",
              "Find amounts, dates and contacts",
              "Return them as clean fields"],
             "tool", runner="extract_fields", domain=d),
        _cap("crop-progress-report", "Crop progress report",
             "Makes a simple report from recorded growth/yield numbers: "
             "averages, what is doing well, what needs attention.",
             ["recorded numbers", "strong and weak areas"],
             ["progress report in simple words (markdown)"],
             ["Collect the numbers", "Work out averages",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
        _cap("farm-question-queue", "Farm question queue",
             "Collects farming questions in one list and stores answers "
             "when they come, so nothing is forgotten.",
             ["a question, with who asked"],
             ["numbered list of open and answered questions"],
             ["Add the question with a number",
              "Show open questions first",
              "Save the answer and mark it resolved"],
             "queue", runner="add_doubt", domain=d),
    ]


def _support_caps():
    d = "support"
    return [
        _cap("ticket-queue", "Ticket queue",
             "Collects support tickets and complaints in one numbered "
             "list; each is marked resolved with the reply that fixed it.",
             ["a ticket or complaint, with who raised it"],
             ["numbered list of open and resolved tickets"],
             ["Add the ticket with a number", "Show open tickets first",
              "Mark tickets resolved with the solution note"],
             "queue", runner="add_doubt", domain=d),
        _cap("complaint-summary", "Complaint summary maker",
             "Turns a long complaint or chat thread into a short summary "
             "of the problem and what the customer wants.",
             ["complaint or chat text"],
             ["short summary with key points"],
             ["Read the text", "Pick the key points",
              "Return a short summary"],
             "tool", runner="summarize_text", domain=d),
        _cap("reply-checker", "Reply quality checker",
             "Checks a draft reply against a quality checklist (greeting, "
             "clear answer, next step) and reports what is missing.",
             ["draft reply text", "quality checklist"],
             ["score with present/missing points"],
             ["Read the reply", "Match each checklist point",
              "Report the score and the gaps"],
             "tool", runner="score_against_rubric", domain=d),
        _cap("followup-reminders", "Follow-up reminders",
             "Keeps a reminder list for promised callbacks and follow-ups, "
             "soonest first.",
             ["follow-up dates"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what is coming up"],
             "workflow", runner="make_reminder_plan", domain=d),
        _cap("support-progress-report", "Support progress report",
             "Makes a simple report from ticket counts and scores: how "
             "many solved, average score, what needs attention.",
             ["ticket counts", "scores"],
             ["progress report in simple words (markdown)"],
             ["Collect the numbers", "Work out completion and averages",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
    ]


def _generic_caps():
    d = "generic"
    return [
        _cap("document-reader", "Document and image reader (OCR)",
             "Reads text from documents and from photos/scans using local "
             "OCR, so paper and files become text the other tools can use.",
             ["text file (.txt, .md) or image (.png, .jpg, ...)"],
             ["the text found in the file"],
             ["Open the file on this computer",
              "Read it directly, or run local OCR for an image",
              "Return the text, or say honestly if OCR is not installed"],
             "tool", runner="extract_text", domain=d),
        _cap("field-extractor", "Field extractor",
             "Pulls useful fields out of any text: labelled values, "
             "amounts, dates, phone numbers and emails.",
             ["any text", "optional list of fields to find"],
             ["extracted fields"],
             ["Read the text", "Find labels, amounts, dates and contacts",
              "Return them as clean fields"],
             "tool", runner="extract_fields", domain=d),
        _cap("summary-maker", "Summary maker",
             "Turns long text into a short summary with the key points, "
             "in the original order.",
             ["long text"],
             ["short summary with key points"],
             ["Read the text", "Pick the key sentences",
              "Return them in the original order"],
             "tool", runner="summarize_text", domain=d),
        _cap("rubric-checker", "Checklist / rubric checker",
             "Checks any text against a checklist or rubric and reports "
             "a score with what is present and what is missing.",
             ["text to check", "checklist of required points"],
             ["score with present/missing points"],
             ["Read the text", "Match each checklist point",
              "Report the score and the gaps"],
             "tool", runner="score_against_rubric", domain=d),
        _cap("question-queue", "Question and task queue",
             "Collects questions and tasks in one numbered list; each is "
             "marked resolved with its answer, so nothing is lost.",
             ["a question or task, with who asked"],
             ["numbered list of open and resolved items"],
             ["Add the item with a number", "Show open items first",
              "Save the answer and mark it resolved"],
             "queue", runner="add_doubt", domain=d),
        _cap("progress-report", "Progress report",
             "Makes a simple progress report from numbers you give it: "
             "averages, completion, strong/weak areas and next steps.",
             ["scores or counts", "strong and weak areas"],
             ["progress report in simple words (markdown)"],
             ["Collect the numbers", "Work out averages and completion",
              "Write the report with next steps"],
             "report", runner="progress_report", domain=d),
        _cap("reminder-planner", "Reminder planner",
             "Keeps a reminder list for dates and deadlines, soonest "
             "first, so nothing is missed.",
             ["dates and what they are for"],
             ["sorted reminder list"],
             ["Collect the dates", "Sort them, soonest first",
              "Show what is coming up"],
             "workflow", runner="make_reminder_plan", domain=d),
    ]


# Order matters: support before business (a helpdesk is not a shop),
# education before generic "document" words, etc. First domain with a
# trigger hit wins; cross-cutting signals then add generic tools.
_DOMAINS = [
    ("education",
     ("tutor", "tutoring", "tuition", "teacher", "student", "school",
      "exam", "exams", "coaching", "homework", "classroom", "erudito",
      "tutor-assist", "study", "studies", "learning", "lesson",
      "answer script", "question paper", "doubt"),
     _education_caps),
    ("support",
     ("helpdesk", "help desk", "support ticket", "customer support",
      "customer care", "complaint", "service desk"),
     _support_caps),
    ("health",
     ("health", "clinic", "patient", "doctor", "medical", "medicine",
      "pharmacy", "fitness", "diet", "hospital", "wellness"),
     _health_caps),
    ("legal",
     ("legal", "lawyer", "advocate", "contract", "agreement", "court",
      "law firm", "deed", "affidavit"),
     _legal_caps),
    ("coding",
     ("coding", "code", "software", "developer", "programming",
      "python", "javascript", "bug fix", "devops", "website builder",
      "app builder"),
     _coding_caps),
    ("farming",
     ("farming", "farmer", "crop", "agriculture", "soil", "irrigation",
      "livestock", "harvest", "seed", "fertiliser", "fertilizer"),
     _farming_caps),
    ("business",
     ("shop", "store", "business", "sales", "inventory", "billing",
      "invoice", "restaurant", "salon", "retail", "customer", "order",
      "stock", "garment", "tailor"),
     _business_caps),
]

# Cross-cutting signals: whatever the domain, these words in the topic
# or description add the matching generic tool (if not already there).
_SIGNALS = [
    (("scan", "scanning", "photo", "image", "ocr", "picture",
      "handwriting", "handwritten"), "document-reader"),
    (("schedule", "appointment", "reminder", "remind", "deadline",
      "calendar", "booking"), "reminder-planner"),
    (("report", "progress", "dashboard", "analytics"), "progress-report"),
    (("summary", "summarise", "summarize", "notes"), "summary-maker"),
    (("check", "score", "grade", "grading", "match", "verify",
      "rubric", "checklist"), "rubric-checker"),
    (("form", "document", "pdf", "extract", "fields", "invoice",
      "bill"), "field-extractor"),
    (("queue", "ticket", "doubt", "question list", "task list"),
     "question-queue"),
]


def _matches(text, triggers):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(t) +
                         r"(?![a-z0-9])", text) for t in triggers)


def detect_domain(topic, description=""):
    """Which domain pattern a topic matches ('generic' if none)."""
    text = f"{topic or ''} {description or ''}".lower()
    for domain, triggers, _factory in _DOMAINS:
        if _matches(text, triggers):
            return domain
    return "generic"


def plan_capabilities(topic, description=""):
    """Plan the real tools/workflows for a topic AI. Offline, no API.

    Returns a list of capability dicts with keys: id, name,
    what_it_does, inputs, outputs, steps, kind (plus runner, domain,
    source, status). The domain set comes first; cross-cutting signals
    in the topic/description add generic tools on top. A topic that
    matches no domain still gets the full generic set - never an empty
    plan, and never a fake teacher-made one.
    """
    text = f"{topic or ''} {description or ''}".lower()
    domain = detect_domain(topic, description)
    factory = next((f for name, _t, f in _DOMAINS if name == domain),
                   _generic_caps)
    caps = factory()
    have = {c["id"] for c in caps}
    generic_by_id = {c["id"]: c for c in _generic_caps()}
    # A domain's own reader/checker already covers that signal.
    covered_runners = {c["runner"] for c in caps if c["runner"]}
    for triggers, cap_id in _SIGNALS:
        if cap_id in have or not _matches(text, triggers):
            continue
        extra = generic_by_id[cap_id]
        if extra["runner"] and extra["runner"] in covered_runners:
            continue
        caps.append(extra)
        have.add(cap_id)
        if extra["runner"]:
            covered_runners.add(extra["runner"])
    return [normalize_capability(c) for c in caps]


def enrich_capabilities_with_teacher(capabilities, topic, teacher_fn=None,
                                     description=""):
    """Let a strong teacher add capabilities to the offline plan.

    teacher_fn(prompt) -> text containing a JSON list of capability
    dicts. With no teacher this raises TeacherRequiredError: Odin does
    not silently fall back to a weaker invented plan, and the offline
    plan is never presented as teacher-made. Teacher additions are
    validated, de-duplicated by id, marked source='teacher', and are
    'planned' unless they name a runner that exists in this module.
    """
    if teacher_fn is None:
        raise TeacherRequiredError(
            "No strong teacher is available, so the capability plan "
            "cannot be enriched right now. The offline plan is still "
            "valid and ready to use. Add a teacher API key and run "
            "this step again to enrich it - Odin will not invent a "
            "weaker plan and call it teacher-made.")
    existing = [normalize_capability(c) for c in capabilities or []]
    prompt = (
        "You are planning real tools and workflows for a local AI.\n"
        f"Topic: {topic}\nDescription: {description or '(none)'}\n"
        "It already has these capabilities: "
        + ", ".join(c["id"] for c in existing) + ".\n"
        "Suggest up to 5 MORE capabilities this topic truly needs. "
        "Reply with ONLY a JSON list. Each item: "
        '{"id": "kebab-case", "name": "...", "what_it_does": "...", '
        '"inputs": ["..."], "outputs": ["..."], "steps": ["..."], '
        '"kind": "tool|workflow|report|queue"}. '
        "Local and offline only. No chat-only features.")
    reply = teacher_fn(prompt)
    match = re.search(r"\[.*\]", str(reply or ""), re.S)
    if not match:
        raise ValueError("The teacher reply did not contain a JSON list "
                         "of capabilities, so nothing was added. The "
                         "offline plan is unchanged.")
    try:
        suggested = json.loads(match.group(0))
    except Exception as exc:
        raise ValueError("The teacher reply was not valid JSON, so "
                         "nothing was added. The offline plan is "
                         "unchanged.") from exc
    have = {c["id"] for c in existing}
    added = []
    for item in suggested if isinstance(suggested, list) else []:
        try:
            cap = normalize_capability(item)
        except ValueError:
            continue
        if cap["id"] in have:
            continue
        cap["source"] = "teacher"
        if cap["runner"] not in RUNNERS:
            cap["runner"] = ""
            cap["status"] = "planned"
        have.add(cap["id"])
        added.append(cap)
    return existing + added


# --- Registry: capabilities.json in the AI folder ---------------------------
def _atomic_write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    tmp.replace(path)
    return path


def load_registry(folder):
    """Full registry dict for an AI folder (empty skeleton if none)."""
    path = Path(folder) / CAPABILITIES_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = None
    if not isinstance(data, dict):
        return {"version": REGISTRY_VERSION, "topic": "", "ai_name": "",
                "capabilities": []}
    caps = []
    for cap in data.get("capabilities") or []:
        try:
            caps.append(normalize_capability(cap))
        except ValueError:
            continue
    return {"version": int(data.get("version") or REGISTRY_VERSION),
            "topic": str(data.get("topic") or ""),
            "ai_name": str(data.get("ai_name") or ""),
            "capabilities": caps}


def save_capabilities(folder, capabilities, topic="", ai_name=""):
    """Save the capability list for an AI. Returns the file path."""
    caps, seen = [], set()
    for cap in capabilities or []:
        clean = normalize_capability(cap)
        if clean["id"] not in seen:
            seen.add(clean["id"])
            caps.append(clean)
    registry = {"version": REGISTRY_VERSION, "topic": str(topic or ""),
                "ai_name": str(ai_name or ""), "capabilities": caps,
                "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    return _atomic_write_json(Path(folder) / CAPABILITIES_FILE, registry)


def load_capabilities(folder):
    return load_registry(folder)["capabilities"]


def list_capabilities(folder):
    return load_capabilities(folder)


def add_capability(folder, capability):
    """Add (or replace by id) one capability. Returns the full list."""
    registry = load_registry(folder)
    clean = normalize_capability(capability)
    caps = [c for c in registry["capabilities"]
            if c["id"] != clean["id"]] + [clean]
    save_capabilities(folder, caps, topic=registry["topic"],
                      ai_name=registry["ai_name"])
    return caps


def remove_capability(folder, capability_id):
    """Remove one capability by id. Returns True if it was there."""
    registry = load_registry(folder)
    caps = [c for c in registry["capabilities"]
            if c["id"] != capability_id]
    if len(caps) == len(registry["capabilities"]):
        return False
    save_capabilities(folder, caps, topic=registry["topic"],
                      ai_name=registry["ai_name"])
    return True


def set_capability_status(folder, capability_id, status):
    """Set one capability's status (ready/planned/disabled)."""
    if status not in ("ready", "planned", "disabled"):
        raise ValueError("Status must be ready, planned or disabled.")
    registry = load_registry(folder)
    found = False
    for cap in registry["capabilities"]:
        if cap["id"] == capability_id:
            cap["status"] = status
            found = True
    if found:
        save_capabilities(folder, registry["capabilities"],
                          topic=registry["topic"],
                          ai_name=registry["ai_name"])
    return found


def capability_status(folder):
    caps = load_capabilities(folder)
    by_kind, by_status = {}, {}
    for cap in caps:
        by_kind[cap["kind"]] = by_kind.get(cap["kind"], 0) + 1
        by_status[cap["status"]] = by_status.get(cap["status"], 0) + 1
    return {"total": len(caps), "ready": by_status.get("ready", 0),
            "planned": by_status.get("planned", 0),
            "disabled": by_status.get("disabled", 0),
            "by_kind": by_kind, "by_status": by_status,
            "ids": [c["id"] for c in caps]}


def capability_status_text(folder, ai_name=""):
    status = capability_status(folder)
    if not status["total"]:
        return ("No capabilities saved yet for this AI. Plan them from "
                "the topic first, then save the plan.")
    name = ai_name or load_registry(folder)["ai_name"] or "This AI"
    return (f"{name} has {status['total']} capabilities: "
            f"{status['ready']} ready to use now, "
            f"{status['planned']} planned"
            + (f", {status['disabled']} disabled" if status["disabled"]
               else "")
            + ". Tools: " + ", ".join(status["ids"]) + ".")


def format_capabilities(capabilities, ai_name=""):
    """Plain, simple-language listing for the CLI."""
    caps = [normalize_capability(c) for c in capabilities or []]
    if not caps:
        return "No capabilities yet."
    lines = [f"{ai_name or 'This AI'} can do real work, not just chat. "
             f"It has {len(caps)} capabilities:"]
    for i, cap in enumerate(caps, 1):
        state = ("ready to use" if cap["status"] == "ready"
                 else cap["status"])
        lines.append(f"{i}. {cap['name']} ({state})")
        if cap["what_it_does"]:
            lines.append(f"   {cap['what_it_does']}")
        if cap["inputs"]:
            lines.append("   You give: " + "; ".join(cap["inputs"]))
        if cap["outputs"]:
            lines.append("   You get: " + "; ".join(cap["outputs"]))
    return "\n".join(lines)


def plan_summary_text(topic, capabilities):
    caps = list(capabilities or [])
    ready = sum(1 for c in caps if c.get("status") == "ready")
    return (f"For the topic '{topic}', Odin planned {len(caps)} "
            f"capabilities ({ready} ready to use now): "
            + ", ".join(c["name"] for c in caps) + ".")


# --- Text helpers (deterministic NLP, no API) --------------------------------
def _stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("es") and \
            not word.endswith(("ss", "us", "is")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and \
            not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _tokens(text):
    """Content words: lowercase, numbers normalised, stopwords removed,
    light plural stemming. Order kept, duplicates removed by caller."""
    out = []
    for raw in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?",
                          str(text or "").lower()):
        if re.fullmatch(r"[0-9]+\.0+", raw):
            raw = raw.split(".")[0]
        if raw in _STOPWORDS:
            continue
        out.append(_stem(raw) if raw.isalpha() else raw)
    return out


def key_points(answer):
    """The content words an answer must contain, in order, unique."""
    seen, out = set(), []
    for token in _tokens(answer):
        if token not in seen:
            seen.add(token)
            out.append(token)
    return out


def _as_text(value):
    if isinstance(value, dict):
        return str(value.get("text") or "")
    return str(value or "")


# --- Answer key + answer-script checking -------------------------------------
_Q_LINE = re.compile(r"^\s*(?:q(?:uestion)?\s*)?(\d{1,3})\s*[.)\]:-]\s*(.*)$",
                     re.I)
_A_LINE = re.compile(r"^\s*(?:a(?:ns(?:wer)?)?\s*)(\d{1,3})?\s*[.)\]:-]\s*(.*)$",
                     re.I)
_MARKS = re.compile(r"[\[(]\s*(\d+(?:\.\d+)?)\s*(?:marks?)?\s*[\])]\s*$", re.I)


def _split_numbered(text, answer_lines=False):
    """Split text into {number: text} by Q1./1. (or A1./Ans 1:) lines.

    Lines before the first numbered item are ignored (titles, names).
    Unnumbered text becomes a single item 1, so a one-answer script
    still works. Continuation lines join the current item.
    """
    items, current = {}, None
    pattern = _A_LINE if answer_lines else _Q_LINE
    for line in str(text or "").splitlines():
        match = pattern.match(line)
        # An answer line must actually say a/ans, else "1. ..." in a
        # script is handled by the question pattern below.
        if answer_lines and match and not re.match(
                r"^\s*a", line, re.I):
            match = None
        if not match and answer_lines:
            match = _Q_LINE.match(line)
        if match:
            number = int(match.group(1)) if match.group(1) else \
                (max(items) + 1 if items else 1)
            current = number
            items[current] = match.group(2).strip()
        elif current is not None and line.strip():
            items[current] = (items[current] + " " + line.strip()).strip()
    if not items and str(text or "").strip():
        items = {1: re.sub(r"\s+", " ", str(text)).strip()}
    return items


def _parse_qa_text(text):
    """Structured Q/A text -> ({number: question}, {number: answer})."""
    questions, answers, current_q, current_a = {}, {}, None, None
    for line in str(text or "").splitlines():
        q_match = re.match(r"^\s*q(?:uestion)?\s*(\d{1,3})?\s*[.)\]:-]\s*(.*)$",
                           line, re.I)
        a_match = re.match(r"^\s*a(?:ns(?:wer)?)?\s*(\d{1,3})?\s*[.)\]:-]\s*(.*)$",
                           line, re.I)
        if q_match and not a_match:
            current_q = int(q_match.group(1)) if q_match.group(1) else \
                (max(questions) + 1 if questions else 1)
            current_a = None
            questions[current_q] = q_match.group(2).strip()
        elif a_match:
            current_a = int(a_match.group(1)) if a_match.group(1) else \
                (current_q or (max(answers) + 1 if answers else 1))
            answers[current_a] = a_match.group(2).strip()
        elif line.strip() and current_a is not None:
            answers[current_a] = (answers[current_a] + " " +
                                  line.strip()).strip()
        elif line.strip() and current_q is not None:
            questions[current_q] = (questions[current_q] + " " +
                                    line.strip()).strip()
    return questions, answers


def _answers_to_dict(answers):
    if answers is None:
        return {}
    if isinstance(answers, dict):
        out = {}
        for key, value in answers.items():
            try:
                out[int(key)] = str(value).strip()
            except (TypeError, ValueError):
                continue
        return out
    if isinstance(answers, (list, tuple)):
        return {i + 1: str(v).strip() for i, v in enumerate(answers)
                if str(v).strip()}
    # Plain text: structured A-lines, else numbered lines.
    _q, parsed = _parse_qa_text(answers)
    if parsed:
        return parsed
    return _split_numbered(answers)


def make_answer_key(questions_text, answers=None, title="Answer Key",
                    default_marks=1):
    """Build an answer key from questions + the teacher's answers.

    questions_text may be numbered questions ("1. ... 2. ...", marks
    like "[5 marks]" at the end) or structured Q/A text ("Q1. ... /
    A1. ..."). answers may be a list, a {number: answer} dict, or
    numbered/A-line text, and overrides answers found in the text.
    A question with no answer is marked missing - never invented.
    Returns {title, questions, total_marks, missing_answers, complete,
    markdown}.
    """
    questions, embedded = _parse_qa_text(questions_text)
    if not questions:
        # Numbered questions, possibly with A-lines mixed in: drop the
        # answer lines first so they do not pollute the question text.
        kept = [line for line in _as_text(questions_text).splitlines()
                if not re.match(r"^\s*a(?:ns(?:wer)?)?\s*\d{0,3}\s*"
                                r"[.)\]:-]", line, re.I)]
        questions = _split_numbered("\n".join(kept))
    provided = _answers_to_dict(answers)
    rows, missing = [], []
    for number in sorted(questions):
        question = questions[number]
        marks = float(default_marks)
        marks_match = _MARKS.search(question)
        if marks_match:
            marks = float(marks_match.group(1))
            question = question[:marks_match.start()].strip()
        answer = (provided.get(number) or embedded.get(number) or "").strip()
        if not answer:
            missing.append(number)
        rows.append({
            "number": number,
            "question": question,
            "answer": answer,
            "marks": int(marks) if marks == int(marks) else marks,
            "key_points": key_points(answer),
            "missing_answer": not answer,
        })
    key = {
        "title": str(title or "Answer Key"),
        "questions": rows,
        "total_marks": sum(r["marks"] for r in rows),
        "missing_answers": missing,
        "complete": bool(rows) and not missing,
    }
    key["markdown"] = format_answer_key(key)
    return key


def format_answer_key(answer_key):
    lines = [f"# {answer_key.get('title') or 'Answer Key'}", ""]
    for row in answer_key.get("questions") or []:
        lines.append(f"## Q{row['number']}. {row['question']} "
                     f"[{row['marks']} marks]")
        if row.get("answer"):
            lines.append(f"Answer: {row['answer']}")
        else:
            lines.append("Answer: TEACHER TO PROVIDE (not invented by "
                         "Odin - add the correct answer before checking "
                         "scripts).")
        lines.append("")
    lines.append(f"Total marks: {answer_key.get('total_marks', 0)}")
    if answer_key.get("missing_answers"):
        lines.append("Questions still missing an answer: "
                     + ", ".join(f"Q{n}" for n in
                                 answer_key["missing_answers"]))
    return "\n".join(lines).strip() + "\n"


def _match_fraction(expected_answer, student_answer):
    """Fraction of the expected answer's key points the student hit.

    Deterministic word matching (case/plural-insensitive). A short
    expected answer (a number, a name, one word) must appear as-is.
    Returns (fraction, matched_points, missing_points).
    """
    points = key_points(expected_answer)
    if not points:
        return 0.0, [], []
    student_tokens = set(_tokens(student_answer))
    if len(points) <= 2:
        matched = [p for p in points if p in student_tokens]
        fraction = 1.0 if len(matched) == len(points) else 0.0
        return fraction, matched, [p for p in points if p not in matched]
    matched = [p for p in points if p in student_tokens]
    missing = [p for p in points if p not in matched]
    return len(matched) / len(points), matched, missing


def check_answer_script(answer_key, script_text, student_name=""):
    """Match a student's script against an answer key, per question.

    script_text is numbered answers ("1. ... 2. ...") or A-lines, as
    typed text or OCR output. Returns {student, results, total_score,
    total_marks, percent, unscored, report} where report is markdown
    in simple words. Questions whose key has no teacher answer are
    reported as unscored, never guessed.
    """
    if isinstance(answer_key, str):
        answer_key = make_answer_key(answer_key)
    script = _split_numbered(_as_text(script_text), answer_lines=True)
    results, unscored = [], []
    total_score = 0.0
    total_marks = 0.0
    for row in answer_key.get("questions") or []:
        number = row["number"]
        marks = float(row["marks"])
        student_answer = script.get(number, "")
        if row.get("missing_answer") or not row.get("answer"):
            unscored.append(number)
            results.append({
                "number": number, "question": row["question"],
                "expected_answer": "", "student_answer": student_answer,
                "marks": row["marks"], "score": None, "fraction": None,
                "matched_points": [], "missing_points": [],
                "verdict": "not scored - the answer key has no teacher "
                           "answer for this question yet",
            })
            continue
        fraction, matched, missing = _match_fraction(row["answer"],
                                                     student_answer)
        score = round(marks * fraction, 2)
        if score == int(score):
            score = int(score)
        total_score += score
        total_marks += marks
        if not student_answer:
            verdict = "no answer written"
        elif fraction >= 0.999:
            verdict = "full match"
        elif fraction >= 0.5:
            verdict = "partly correct - some key points missing"
        elif fraction > 0:
            verdict = "weak match - most key points missing"
        else:
            verdict = "does not match the answer key"
        results.append({
            "number": number, "question": row["question"],
            "expected_answer": row["answer"],
            "student_answer": student_answer,
            "marks": row["marks"], "score": score,
            "fraction": round(fraction, 4),
            "matched_points": matched, "missing_points": missing,
            "verdict": verdict,
        })
    if total_score == int(total_score):
        total_score = int(total_score)
    if total_marks == int(total_marks):
        total_marks = int(total_marks)
    result = {
        "student": str(student_name or ""),
        "results": results,
        "total_score": total_score,
        "total_marks": total_marks,
        "percent": round(100 * total_score / total_marks, 1)
                   if total_marks else 0.0,
        "unscored": unscored,
    }
    result["report"] = format_script_report(result)
    return result


def format_script_report(result):
    title = "Answer script check"
    if result.get("student"):
        title += f" - {result['student']}"
    lines = [f"# {title}", "",
             f"Score: {result['total_score']} / {result['total_marks']} "
             f"({result['percent']}%)", "",
             "| Q | Score | Result | Key points missing |",
             "|---|---|---|---|"]
    for row in result.get("results") or []:
        score = ("not scored" if row["score"] is None
                 else f"{row['score']} / {row['marks']}")
        missing = ", ".join(row["missing_points"]) or "-"
        lines.append(f"| Q{row['number']} | {score} | {row['verdict']} "
                     f"| {missing} |")
    lines.append("")
    for row in result.get("results") or []:
        lines.append(f"## Q{row['number']}. {row['question']}")
        lines.append(f"Student answer: {row['student_answer'] or '(blank)'}")
        if row["expected_answer"]:
            lines.append(f"Correct answer: {row['expected_answer']}")
        if row["matched_points"]:
            lines.append("Matched key points: "
                         + ", ".join(row["matched_points"]))
        if row["missing_points"]:
            lines.append("Missing key points: "
                         + ", ".join(row["missing_points"]))
        lines.append("")
    lines.append("How this was checked: each student answer was matched "
                 "word by word against the key points of the teacher's "
                 "answer, on this computer. The teacher should verify "
                 "borderline answers before final marks.")
    if result.get("unscored"):
        lines.append("Not scored (answer key incomplete): "
                     + ", ".join(f"Q{n}" for n in result["unscored"]))
    return "\n".join(lines).strip() + "\n"


# --- Reading files / OCR -------------------------------------------------------
_OCR_GUIDANCE = (
    "Odin will not fake text from an image. To read scans locally, "
    "install tesseract once: Windows - install from "
    "https://github.com/UB-Mannheim/tesseract/wiki and keep 'Add to "
    "PATH' ticked; macOS - brew install tesseract; Linux - "
    "sudo apt install tesseract-ocr. Then restart Odin and try again. "
    "Until then, type or paste the text instead - text files (.txt, "
    ".md) work without OCR.")


def _ocr_with_tesseract(path, which, runner):
    binary = which("tesseract")
    if not binary:
        return None
    runner = runner or (lambda cmd: subprocess.run(
        cmd, capture_output=True, text=True, timeout=120).stdout)
    return str(runner([binary, str(path), "stdout"]) or "")


def _ocr_with_pytesseract(path, which):
    try:
        import pytesseract  # optional, user-installed
        from PIL import Image
    except Exception:
        return None
    binary = which("tesseract")
    if not binary:
        return None
    pytesseract.pytesseract.tesseract_cmd = binary
    return str(pytesseract.image_to_string(Image.open(path)) or "")


def extract_text(path, which=None, ocr_runner=None):
    """Read text from a file, locally.

    .txt/.md/.csv are read directly. Images (.png/.jpg/...) go through
    local OCR: pytesseract if installed, else the tesseract binary.
    If neither is present, raises OCRUnavailableError with install
    guidance - the text is never faked. Returns {text, source, method,
    chars}. `which`/`ocr_runner` are injectable for tests.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"No such file: {path}")
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return {"text": text, "source": str(path), "method": "text file",
                "chars": len(text)}
    if suffix in IMAGE_EXTENSIONS:
        which = which or shutil.which
        text = None
        method = ""
        if ocr_runner is not None:
            text = _ocr_with_tesseract(path, which, ocr_runner)
            method = "tesseract OCR"
        else:
            text = _ocr_with_pytesseract(path, which)
            method = "pytesseract OCR"
            if text is None:
                text = _ocr_with_tesseract(path, which, None)
                method = "tesseract OCR"
        if text is None:
            raise OCRUnavailableError(
                f"Cannot read {path.name} yet: local OCR (tesseract) "
                f"is not installed on this computer. {_OCR_GUIDANCE}")
        if not text.strip():
            raise OCRUnavailableError(
                f"OCR ran on {path.name} but found no readable text. "
                "Try a clearer, straight, well-lit scan. Odin will not "
                "invent the missing text.")
        return {"text": text, "source": str(path), "method": method,
                "chars": len(text)}
    raise ValueError(
        f"Odin cannot read '{suffix or path.name}' files yet. Give it a "
        "text file (.txt, .md) or an image scan (.png, .jpg) - for a "
        "PDF, export the page as an image or copy the text into a "
        ".txt file first.")


def ocr_status(which=None):
    """Is local OCR ready on this computer? Honest, checkable answer."""
    which = which or shutil.which
    binary = which("tesseract")
    if binary:
        return {"available": True, "tesseract": binary,
                "message": "Local OCR is ready (tesseract found). "
                           "Scanned papers and photos can be read on "
                           "this computer, with no internet."}
    return {"available": False, "tesseract": "",
            "message": "Local OCR is not installed yet, so scanned "
                       "images cannot be read. " + _OCR_GUIDANCE}


# --- Doubt / question / ticket queue -------------------------------------------
def _load_doubts(folder):
    try:
        data = json.loads((Path(folder) / DOUBTS_FILE)
                          .read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = data.get("doubts") if isinstance(data, dict) else data
    return [r for r in rows or [] if isinstance(r, dict)]


def _save_doubts(folder, doubts):
    return _atomic_write_json(Path(folder) / DOUBTS_FILE,
                              {"version": 1, "doubts": doubts})


def add_doubt(folder, question, asked_by="", subject=""):
    """Add one doubt/question/ticket to the queue. Returns the entry."""
    question = str(question or "").strip()
    if not question:
        raise ValueError("The doubt/question cannot be empty.")
    doubts = _load_doubts(folder)
    numbers = [int(re.sub(r"\D", "", str(d.get("id") or "")) or 0)
               for d in doubts]
    entry = {"id": f"D{max(numbers, default=0) + 1}",
             "question": question,
             "asked_by": str(asked_by or "").strip(),
             "subject": str(subject or "").strip(),
             "status": "open", "answer": "",
             "asked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
             "resolved_at": ""}
    doubts.append(entry)
    _save_doubts(folder, doubts)
    return entry


def list_doubts(folder, status=None):
    doubts = _load_doubts(folder)
    if status:
        doubts = [d for d in doubts if d.get("status") == status]
    # Open first, then by number - the working order for a teacher.
    return sorted(doubts, key=lambda d: (d.get("status") != "open",
                                         int(re.sub(r"\D", "",
                                                    str(d.get("id")))
                                             or 0)))


def resolve_doubt(folder, doubt_id, answer):
    """Mark one doubt resolved with its answer. Returns the entry."""
    answer = str(answer or "").strip()
    if not answer:
        raise ValueError("Give the answer when resolving a doubt.")
    doubts = _load_doubts(folder)
    for entry in doubts:
        if entry.get("id") == doubt_id:
            entry["status"] = "resolved"
            entry["answer"] = answer
            entry["resolved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            _save_doubts(folder, doubts)
            return entry
    raise ValueError(f"No doubt with id {doubt_id} in this queue. "
                     "List the queue to see the ids.")


def doubt_queue_status(folder):
    doubts = _load_doubts(folder)
    open_count = sum(1 for d in doubts if d.get("status") == "open")
    return {"total": len(doubts), "open": open_count,
            "resolved": len(doubts) - open_count}


def format_doubts(doubts):
    doubts = list(doubts or [])
    if not doubts:
        return "The queue is empty. No doubts waiting."
    lines = []
    for entry in doubts:
        who = f" (by {entry['asked_by']})" if entry.get("asked_by") else ""
        subject = f" [{entry['subject']}]" if entry.get("subject") else ""
        lines.append(f"{entry['id']}. [{entry.get('status', 'open')}]"
                     f"{subject} {entry['question']}{who}")
        if entry.get("answer"):
            lines.append(f"   Answer: {entry['answer']}")
    open_count = sum(1 for d in doubts if d.get("status") == "open")
    lines.append(f"{open_count} open, {len(doubts) - open_count} resolved.")
    return "\n".join(lines)


# --- Generic helpers: fields, summary, rubric, report, reminders ---------------
def extract_fields(text, fields=None):
    """Pull structured fields out of text, deterministically.

    Always finds emails, phone-like numbers, dates and money amounts.
    Labelled lines ("Name: Ravi", "Total - 500") become fields too.
    If `fields` names are given, each is looked up by its label
    (case-insensitive) and reported, with "" when not found - never
    guessed. Returns a dict.
    """
    text = _as_text(text)
    out = {}
    labelled = {}
    for line in text.splitlines():
        match = re.match(r"^\s*([A-Za-z][A-Za-z /_-]{1,40}?)\s*[:=-]\s*"
                         r"(\S.*?)\s*$", line)
        if match:
            labelled.setdefault(match.group(1).strip().lower(),
                                match.group(2).strip())
    if fields:
        for field in fields:
            key = str(field).strip()
            out[key] = labelled.get(key.lower(), "")
    else:
        out.update({k.title(): v for k, v in labelled.items()})
    out["emails"] = sorted(set(re.findall(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)))
    out["phones"] = sorted(set(re.findall(
        r"(?<!\d)(?:\+?\d[\d -]{8,}\d)(?!\d)", text)))
    out["dates"] = sorted(set(re.findall(
        r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|"
        r"\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|"
        r"Dec)[a-z]*\s+\d{4}\b", text)))
    out["amounts"] = sorted(set(re.findall(
        r"(?:₹|Rs\.?|INR|\$)\s?\d[\d,]*(?:\.\d+)?", text)))
    return out


def summarize_text(text, max_sentences=3):
    """Extractive summary: the sentences carrying the most key words,
    returned in their original order. Nothing is rewritten or invented."""
    text = re.sub(r"\s+", " ", _as_text(text)).strip()
    if not text:
        return ""
    sentences = [s.strip() for s in
                 re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 15]
    if len(sentences) <= max(1, int(max_sentences)):
        return " ".join(sentences) if sentences else text
    frequency = {}
    for token in _tokens(text):
        frequency[token] = frequency.get(token, 0) + 1
    scored = []
    for index, sentence in enumerate(sentences):
        tokens = _tokens(sentence)
        score = sum(frequency.get(t, 0) for t in set(tokens)) / \
            max(1, len(tokens))
        scored.append((score, index, sentence))
    best = sorted(scored, reverse=True)[:max(1, int(max_sentences))]
    return " ".join(s for _score, _i, s in sorted(best, key=lambda x: x[1]))


def score_against_rubric(text, rubric):
    """Score text against a rubric/checklist.

    rubric: list of {"criterion": ..., "keywords": [...], "marks": n}
    (a plain string item means: that phrase/words must appear, 1 mark),
    or {criterion: keywords}. A criterion earns its marks in proportion
    to its keywords found. Returns {results, total_score, total_marks,
    percent, report}.
    """
    text_tokens = set(_tokens(text))
    items = []
    if isinstance(rubric, dict):
        rubric = [{"criterion": k, "keywords": v} for k, v in rubric.items()]
    for item in rubric or []:
        if isinstance(item, str):
            item = {"criterion": item, "keywords": key_points(item)}
        criterion = str(item.get("criterion") or item.get("name") or "")
        keywords = item.get("keywords") or key_points(criterion)
        if isinstance(keywords, str):
            keywords = key_points(keywords)
        keywords = [p for word in keywords for p in key_points(word)]
        marks = float(item.get("marks") or 1)
        matched = [k for k in dict.fromkeys(keywords) if k in text_tokens]
        missing = [k for k in dict.fromkeys(keywords) if k not in matched]
        fraction = len(matched) / len(set(keywords)) if keywords else 0.0
        score = round(marks * fraction, 2)
        items.append({"criterion": criterion, "marks": marks,
                      "score": int(score) if score == int(score) else score,
                      "fraction": round(fraction, 4),
                      "matched": matched, "missing": missing})
    total_score = sum(i["score"] for i in items)
    total_marks = sum(i["marks"] for i in items)
    result = {"results": items, "total_score": total_score,
              "total_marks": int(total_marks)
              if total_marks == int(total_marks) else total_marks,
              "percent": round(100 * total_score / total_marks, 1)
              if total_marks else 0.0}
    lines = [f"Checklist score: {total_score} / {result['total_marks']} "
             f"({result['percent']}%)"]
    for item in items:
        lines.append(f"- {item['criterion']}: {item['score']} / "
                     f"{int(item['marks']) if item['marks'] == int(item['marks']) else item['marks']}"
                     + (f" (missing: {', '.join(item['missing'])})"
                        if item["missing"] else " (complete)"))
    result["report"] = "\n".join(lines)
    return result


def progress_report(stats, title="Progress Report"):
    """Simple markdown progress report from plain numbers.

    stats keys (all optional): name, period, scores (list of numbers),
    total, completed, strong_topics, weak_topics, open_items,
    resolved_items, notes. Averages/completion are computed, never
    invented; missing numbers are simply left out.
    """
    stats = dict(stats or {})
    lines = [f"# {title}", ""]
    if stats.get("name"):
        lines.append(f"For: {stats['name']}")
    if stats.get("period"):
        lines.append(f"Period: {stats['period']}")
    if stats.get("name") or stats.get("period"):
        lines.append("")
    scores = [float(s) for s in stats.get("scores") or []
              if isinstance(s, (int, float))]
    if scores:
        average = round(sum(scores) / len(scores), 1)
        lines.append(f"- Tests/items scored: {len(scores)}")
        lines.append(f"- Average score: {average}")
        lines.append(f"- Best score: {max(scores):g}, "
                     f"lowest: {min(scores):g}")
        if len(scores) >= 2:
            trend = ("improving" if scores[-1] > scores[0] else
                     "steady" if scores[-1] == scores[0] else
                     "needs attention (latest is below the first)")
            lines.append(f"- Trend: {trend} "
                         f"({scores[0]:g} -> {scores[-1]:g})")
    total = stats.get("total")
    completed = stats.get("completed")
    if isinstance(total, (int, float)) and total:
        done = float(completed or 0)
        lines.append(f"- Completed: {done:g} of {float(total):g} "
                     f"({round(100 * done / float(total), 1)}%)")
    if stats.get("open_items") is not None or \
            stats.get("resolved_items") is not None:
        lines.append(f"- Queue: {int(stats.get('open_items') or 0)} open, "
                     f"{int(stats.get('resolved_items') or 0)} resolved")
    for label, key in (("Strong areas", "strong_topics"),
                       ("Weak areas - practise these next", "weak_topics")):
        values = [str(v) for v in stats.get(key) or [] if str(v).strip()]
        if values:
            lines.append(f"- {label}: " + ", ".join(values))
    if stats.get("notes"):
        lines.append(f"- Notes: {stats['notes']}")
    lines.append("")
    weak = [str(v) for v in stats.get("weak_topics") or [] if str(v).strip()]
    if weak:
        lines.append("Next steps: practise " + ", ".join(weak[:3]) +
                     " first, then take a short test on them.")
    elif scores:
        lines.append("Next steps: keep the same routine and take the "
                     "next test on schedule.")
    else:
        lines.append("Next steps: add scores or completed items and "
                     "this report will show averages and trends.")
    return "\n".join(lines).strip() + "\n"


def make_reminder_plan(items, today=None):
    """Sorted reminder list from [{title, date, note?}] or text lines.

    Dates are ISO (YYYY-MM-DD) or DD/MM/YYYY. Items without a readable
    date are kept at the end and marked 'date not set' - never dropped
    or given an invented date. Returns {reminders, text}.
    """
    parsed = []
    if isinstance(items, str):
        items = [{"title": line.strip()} for line in items.splitlines()
                 if line.strip()]
    for item in items or []:
        if isinstance(item, str):
            item = {"title": item}
        title = str(item.get("title") or item.get("what") or "").strip()
        raw_date = str(item.get("date") or item.get("when") or "").strip()
        if not raw_date:
            found = re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}"
                              r"[/-]\d{4}", title)
            raw_date = found.group(0) if found else ""
        iso = ""
        match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw_date)
        if match:
            iso = raw_date
        else:
            match = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})",
                                 raw_date)
            if match:
                iso = (f"{match.group(3)}-{int(match.group(2)):02d}-"
                       f"{int(match.group(1)):02d}")
        parsed.append({"title": title, "date": iso,
                       "note": str(item.get("note") or "").strip()})
    parsed.sort(key=lambda r: (not r["date"], r["date"], r["title"]))
    lines = ["Reminders, soonest first:"]
    for reminder in parsed:
        when = reminder["date"] or "date not set"
        note = f" - {reminder['note']}" if reminder["note"] else ""
        lines.append(f"- {when}: {reminder['title']}{note}")
    if not parsed:
        lines = ["No reminders yet. Add a date and what it is for."]
    return {"reminders": parsed, "text": "\n".join(lines)}


# --- Training examples: teach the AI its own tools ------------------------------
def training_examples(capabilities, ai_name=""):
    """{question, answer} rows that teach the AI its capabilities.

    Goes into train.jsonl (parent maps question/answer to the file's
    prompt/response fields) so the finished AI can explain and offer
    its real tools instead of acting like a plain chatbot. Answers are
    built only from the capability definitions - no invented features,
    and planned tools are described as planned.
    """
    caps = [normalize_capability(c) for c in capabilities or []]
    name = str(ai_name or "this AI").strip() or "this AI"
    rows = []
    if caps:
        listing = "; ".join(
            f"{c['name']} - {c['what_it_does']}" for c in caps)
        rows.append({
            "question": f"What can {name} do? What tools or features "
                        "do you have?",
            "answer": f"I am not just a chatbot. I have real tools: "
                      f"{listing} Ask me to use any of them and I will "
                      "tell you exactly what to give me.",
            "category": "capabilities",
        })
        rows.append({
            "question": "Are you only a chatbot?",
            "answer": "No. Chatting is one part. I also have built-in "
                      "tools for real work: "
                      + ", ".join(c["name"] for c in caps)
                      + ". They run locally on this computer.",
            "category": "capabilities",
        })
    for cap in caps:
        state = ("It is ready to use now." if cap["status"] == "ready"
                 else "It is planned and not ready yet; I will say so "
                      "honestly instead of pretending.")
        give = "; ".join(cap["inputs"]) or "the needed input"
        get = "; ".join(cap["outputs"]) or "the result"
        steps = " ".join(f"Step {i}: {s}." for i, s in
                         enumerate(cap["steps"], 1))
        rows.append({
            "question": f"How do I use your {cap['name']}?",
            "answer": f"{cap['what_it_does']} You give me: {give}. "
                      f"You get: {get}. {steps} {state}",
            "category": "capabilities",
        })
        rows.append({
            "question": f"Can you do this for me: {cap['name'].lower()}?",
            "answer": f"Yes. {cap['what_it_does']} To start, give me: "
                      f"{give}. I will do it locally, step by step, "
                      f"and give you: {get}. {state}",
            "category": "capabilities",
        })
    return rows


# --- Runner dispatch (CLI-ready) -------------------------------------------------
RUNNERS = {
    "make_answer_key": make_answer_key,
    "check_answer_script": check_answer_script,
    "extract_text": extract_text,
    "add_doubt": add_doubt,
    "progress_report": progress_report,
    "extract_fields": extract_fields,
    "summarize_text": summarize_text,
    "score_against_rubric": score_against_rubric,
    "make_reminder_plan": make_reminder_plan,
}


def run_capability(capability, **kwargs):
    """Run one capability by its dict (or id from the generic set).

    Planned capabilities raise with a plain explanation instead of
    pretending to work.
    """
    if isinstance(capability, str):
        known = {c["id"]: c for c in _generic_caps()}
        for _domain, _t, factory in _DOMAINS:
            known.update({c["id"]: c for c in factory()})
        if capability not in known:
            raise ValueError(f"Unknown capability: {capability}")
        capability = known[capability]
    cap = normalize_capability(capability)
    if cap["status"] == "disabled":
        raise ValueError(f"'{cap['name']}' is disabled for this AI. "
                         "Enable it first, then run it.")
    runner = RUNNERS.get(cap["runner"])
    if runner is None:
        raise ValueError(
            f"'{cap['name']}' is planned, not ready yet. It needs: "
            + ("; ".join(cap["inputs"]) or "a later setup step")
            + ". Odin will not pretend it already works.")
    return runner(**kwargs)
