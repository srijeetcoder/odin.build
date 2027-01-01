"""Odin Teacher Exam Loop.

After an AI is built (and inside self-learn / auto passes) a teacher -
the saved teacher API when available, otherwise web/schema-derived
fallbacks - examines the local AI the way a strict human teacher would:

1. Extract ALL major pillars of the topic - the teacher decides how
   many the topic needs (10, 100, 200+; no artificial cap). Pillars
   are examined in batches with checkpoint/resume across auto passes,
   so a huge topic never has to finish in one run.
2. Generate hardcore, varied questions per pillar: concept, scenario,
   comparison, trap / false-premise, calculation, Hinglish, follow-up.
3. Ask the local AI and grade accuracy, structure and hallucination.
4. Where it is weak or wrong, TEACH conceptually - why it works, the
   mechanism, a fresh example, the common mistake, and the answer
   format - never mere memorisation of one Q/A pair.
5. Turn the lesson into paraphrase/variation SFT examples + DPO
   preference pairs (good answer vs the AI's own wrong answer) and
   schema nodes/edges, so the concept generalises.
6. Retest with NEW unseen variations (never the taught wording) until
   the pass threshold is met or the round cap is hit. A separate
   held-out set is only measured, never trained on.
7. Report per pillar (weak/strong) and the hallucination rate
   before/after.

Everything is injectable (teacher_fn / ask_fn) so tests run offline
with a fake teacher and a fake local model. Teacher rate limits never
break the loop: any teacher failure falls back to schema/web-derived
pillars, questions and lessons.
"""
import hashlib
import json
import re
import time
from pathlib import Path

QUESTION_KINDS = ("concept", "scenario", "comparison", "trap",
                  "calculation", "hinglish", "followup")
PASS_THRESHOLD = 0.75
MAX_ROUNDS = 3
REPORT_NAME = "teacher-exam.json"
REPORT_MD = "teacher-exam.md"

# Generic pillar scaffold used when neither teacher nor schema yields
# enough topic pillars. Each entry is specialised with the topic name.
_GENERIC_PILLARS = (
    "Core concepts and definitions", "How it works (mechanism)",
    "Inputs, outputs and conditions", "Step-by-step process",
    "Formulas, quantities and units", "Common mistakes and traps",
    "Comparisons with close alternatives", "Real-world scenarios",
    "Cause and effect", "Limits, exceptions and edge cases",
    "Tools, methods and best practice", "Troubleshooting problems",
    "Safety, cost and trade-offs", "Recent developments",
    "Exam-style problem solving",
)

_HALLUCINATION_MARKERS = (
    "as an ai", "i cannot", "i can't", "i don't know", "not in my",
    "no information", "[citation needed]", "lorem", "placeholder",
    "example.com", "undefined", "nan", "todo",
)


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


def _words(text):
    return [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower())
            if len(w) > 2]


def _hash(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- pillars
MAX_PILLARS = 500  # safety bound only; teacher decides the real count


def extract_pillars(topic, teacher_fn=None, graph=None, chapters=None,
                    rag_chunks=None, count=None):
    """ALL major pillars - teacher decides how many (100-200+ ok),
    asked in continuation batches until DONE / no new pillars.
    Fallbacks only when teacher yields <10. Never raises."""
    count = int(count) if count else None
    pillars, source = [], "fallback"
    if teacher_fn:
        for _batch in range(12):
            try:
                out = teacher_fn(
                    "List ALL major pillars of '%s' - every core point "
                    "real questions/problems in this topic hang off. "
                    "YOU decide how many the topic needs; big topics "
                    "may need 100-200+. Already listed: %s. Continue "
                    "with NEW pillars only, one per line, short title, "
                    "no numbering. When complete, end with DONE."
                    % (topic.replace("-", " "),
                       ", ".join(pillars[-40:]) or "none yet"))
            except Exception:
                break  # rate-limit: keep what was gathered
            added, done = 0, False
            for line in str(out or "").splitlines():
                name = re.sub(r"^[0-9\-*\.\)\s]+", "", line).strip(" :")
                if name.upper() == "DONE":
                    done = True
                    continue
                if 3 <= len(name) <= 80 and name.lower() not in (
                        x.lower() for x in pillars):
                    pillars.append(name); added += 1
            if pillars:
                source = "teacher"
            if done or not added or len(pillars) >= MAX_PILLARS:
                break
            if count and len(pillars) >= count:
                break
    if len(pillars) < 10 and graph:
        try:
            for community in (graph.get("communities") or []):
                label = str(community.get("summary") or "").strip()
                if label and label.lower() not in (x.lower() for x in pillars):
                    pillars.append(label[:80])
            nodes = sorted((graph.get("nodes") or {}).values(),
                           key=lambda n: -float(n.get("confidence") or 0))
            for node in nodes:
                label = str(node.get("label") or "").strip()
                if (label and node.get("type") in ("concept", "process")
                        and label.lower() not in (x.lower() for x in pillars)
                        and not label.startswith("Universal")):
                    pillars.append(label[:80])
            if pillars and source == "fallback":
                source = "schema"
        except Exception:
            pass
    if len(pillars) < 10:
        for chapter in chapters or []:
            name = str(chapter).strip()
            if name and name.lower() not in (x.lower() for x in pillars):
                pillars.append(name[:80])
        for chunk in (rag_chunks or [])[:40]:
            head = str(chunk).strip().split("\n")[0].strip(" #:")
            if 8 <= len(head) <= 70 and head.lower() not in (
                    x.lower() for x in pillars):
                pillars.append(head)
    for generic in _GENERIC_PILLARS:
        if len(pillars) >= (count or 12):
            break
        name = "%s in %s" % (generic, topic.replace("-", " "))
        if name.lower() not in (x.lower() for x in pillars):
            pillars.append(name)
    return pillars[:(count or MAX_PILLARS)], source


# Per-model upper bound for pillar questions (capacity-based, all 8
# catalogue models). Teacher may find more pillars than the bound;
# they are compacted/merged into dense pillars covering every concept.
MODEL_PILLAR_CAPS = {
    "qwen3 0.6b": 50,
    "llama 3.2 1b instruct": 75,
    "gemma 3 1b": 75,
    "qwen3 1.7b": 100,
    "llama 3.2 3b instruct": 150,
    "phi-4 mini 3.8b": 200,
    "qwen3 4b": 200,
    "qwen3 8b": 300,
}


def cap_for_model(model=""):
    """Pillar-question upper bound for a model name (params fallback)."""
    name = str(model or "").strip().lower()
    if not name:
        return 100
    if name in MODEL_PILLAR_CAPS:
        return MODEL_PILLAR_CAPS[name]
    for key, cap in MODEL_PILLAR_CAPS.items():
        if key in name or name in key:
            return cap
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*b\b", name)
    params = float(m.group(1)) if m else 1.7
    if params <= 0.8:
        return 50
    if params <= 1.2:
        return 75
    if params <= 2.0:
        return 100
    if params <= 3.2:
        return 150
    if params <= 4.5:
        return 200
    return 300


def compact_pillars(pillars, cap, teacher_fn=None):
    """Merge pillars into at most `cap` dense pillars covering ALL
    original concepts. Returns (dense_pillars, coverage_map) where
    coverage_map[dense] = originals it covers. Teacher merges when
    available; deterministic grouping otherwise. No concept dropped."""
    pillars = list(pillars or [])
    cap = max(1, int(cap or len(pillars) or 1))
    if len(pillars) <= cap:
        return pillars, {p: [p] for p in pillars}
    if teacher_fn:
        try:
            out = teacher_fn(
                "Merge these %d topic pillars into at most %d dense "
                "pillars. Every original concept must be covered by "
                "exactly one dense pillar. Format one per line: "
                "Dense title :: original A | original B | ...\n%s"
                % (len(pillars), cap, "\n".join(pillars)))
            dense, coverage, covered = [], {}, set()
            for line in str(out or "").splitlines():
                if "::" not in line:
                    continue
                title, rest = line.split("::", 1)
                title = title.strip(" -*0123456789.")[:90]
                originals = [o.strip() for o in rest.split("|")
                             if o.strip() in pillars]
                if title and originals and title not in coverage:
                    dense.append(title)
                    coverage[title] = originals
                    covered.update(originals)
            leftover = [p for p in pillars if p not in covered]
            if dense and len(dense) <= cap and not leftover:
                return dense, coverage
        except Exception:
            pass
    # Deterministic dense grouping: neighbouring pillars merge, each
    # dense title names every concept it covers (coverage proof).
    groups = [[] for _ in range(cap)]
    for i, pillar in enumerate(pillars):
        groups[min(cap - 1, i * cap // len(pillars))].append(pillar)
    dense, coverage = [], {}
    for group in groups:
        if not group:
            continue
        title = group[0] if len(group) == 1 else " + ".join(group)
        title = title[:160]
        dense.append(title)
        coverage[title] = group
    return dense, coverage


# -------------------------------------------------------------- questions
_TEMPLATES = {
    "concept": "Explain {pillar} in {topic}: what it is, why it matters, "
               "and the mechanism behind it, with one example.",
    "scenario": "A practical situation in {topic} goes wrong because of "
                "{pillar}. Describe a realistic scenario, what the "
                "person should check first, and the correct fix step "
                "by step.",
    "comparison": "Compare the two most commonly confused approaches "
                  "inside {pillar} ({topic}): when is each right, and "
                  "what decides between them?",
    "trap": "True or false, and why: in {topic}, {pillar} always works "
            "the same way in every condition, so checking conditions "
            "is a waste of time. Correct the statement if it is wrong.",
    "calculation": "Give a small numerical example inside {pillar} "
                   "({topic}): state the quantities and units, show "
                   "the calculation, and interpret the result.",
    "hinglish": "{pillar} ko {topic} me simple Hinglish me samjhao, "
                "ek real example ke saath, aur ek common galti bhi batao.",
    "followup": "Following up on {pillar} in {topic}: what changes if "
                "the main condition doubles or is removed entirely? "
                "Explain the effect and why.",
}
# Retest wording is deliberately different from the taught wording.
_RETEST_TEMPLATES = {
    "concept": "In your own words, teach a beginner {pillar} ({topic}) "
               "from zero: definition, reason, mechanism, example.",
    "scenario": "Someone working on {topic} hits a new problem linked "
                "to {pillar} that they have never seen. How should "
                "they diagnose it and solve it?",
    "comparison": "A student mixes up two ideas within {pillar} "
                  "({topic}). Untangle them clearly with a deciding rule.",
    "trap": "Spot the mistake in this claim about {topic}: '{pillar} "
            "needs no conditions and never fails.' Explain the truth.",
    "calculation": "Invent fresh numbers for {pillar} in {topic}, "
                   "compute the answer with units, and say what it means.",
    "hinglish": "Bhai, {topic} me {pillar} asal me hota kya hai? "
                "Example deke samjha, galti kahan hoti hai ye bhi bata.",
    "followup": "Continuing with {pillar} ({topic}): if the opposite "
                "condition applied, what would happen and why?",
}


def generate_questions(topic, pillars, teacher_fn=None, per_pillar=2,
                       round_no=0, heldout=False):
    """Hardcore varied questions per pillar. Teacher-generated when a
    teacher answers; template fallback otherwise (rate-limit safe).
    Round > 0 / heldout uses unseen retest wording."""
    templates = _RETEST_TEMPLATES if (round_no or heldout) else _TEMPLATES
    questions = []
    for idx, pillar in enumerate(pillars):
        made = []
        if teacher_fn and not heldout:
            try:
                out = teacher_fn(
                    "Write %d hard exam questions testing '%s' inside "
                    "'%s'. Mix: concept, real scenario, comparison, "
                    "trap/false-premise, calculation, Hinglish, "
                    "follow-up. One question per line, no answers."
                    % (per_pillar, pillar, topic.replace("-", " ")))
                for line in str(out or "").splitlines():
                    q = re.sub(r"^[\d\-\*\.\)\s]+", "", line).strip()
                    if len(q) > 25:
                        made.append(q)
            except Exception:
                made = []
        kinds = [QUESTION_KINDS[(idx + j) % len(QUESTION_KINDS)]
                 for j in range(per_pillar)]
        for j, kind in enumerate(kinds):
            text = made[j] if j < len(made) else templates[kind].format(
                pillar=pillar, topic=topic.replace("-", " "))
            questions.append({
                "id": _hash("%s|%s|%s|%d|%s" % (topic, pillar, kind,
                                                 round_no, text)),
                "pillar": pillar, "kind": kind, "question": text,
                "round": round_no,
                "split": "heldout" if heldout else "exam"})
    return questions


# ---------------------------------------------------------------- grading
def grade_answer(question, answer, pillar=""):
    """Grade accuracy / structure / hallucination without a teacher.
    Returns 0-1 scores; hallucination is a rate (lower is better)."""
    text = str(answer or "").strip()
    low = text.lower()
    q_words = set(_words(question)) - set(_words(pillar))
    a_words = set(_words(text))
    coverage = (len(q_words & a_words) / len(q_words)) if q_words else 0.5
    pillar_hit = 1.0 if pillar and set(_words(pillar)) & a_words else 0.0
    length = len(text.split())
    substance = min(1.0, length / 60.0)
    accuracy = round(min(1.0, 0.45 * coverage + 0.25 * pillar_hit
                         + 0.30 * substance), 3)
    structure_signals = sum(1 for marker in (
        "because", "example", "step", "first", "then", "so ", "means",
        "galti", "mistake", ":", "\n") if marker in low)
    structure = round(min(1.0, structure_signals / 5.0), 3)
    hallucination = 0.0
    if length < 8:
        hallucination += 0.6
    for marker in _HALLUCINATION_MARKERS:
        if marker in low:
            hallucination += 0.35
    if coverage < 0.08 and length >= 8:
        hallucination += 0.4  # fluent but off-topic: classic hallucination
    hallucination = round(min(1.0, hallucination), 3)
    score = round(max(0.0, 0.55 * accuracy + 0.25 * structure
                      + 0.20 * (1.0 - hallucination)), 3)
    return {"accuracy": accuracy, "structure": structure,
            "hallucination": hallucination, "score": score,
            "passed": score >= PASS_THRESHOLD}


def teach_concept(topic, pillar, question, bad_answer, teacher_fn=None):
    """Conceptual lesson: why, mechanism, example, common mistake,
    answer format. Teacher-written when possible, structured fallback
    otherwise. Teaches the concept, never one memorised Q/A."""
    if teacher_fn:
        try:
            out = teacher_fn(
                "A student AI answered this %s question about '%s' "
                "weakly or wrongly.\nQuestion: %s\nIts answer: %s\n"
                "Teach the concept properly in under 220 words: why it "
                "works, the mechanism, one fresh example, the common "
                "mistake, and the answer format to use. Teach the "
                "idea so any variation can be answered, do not just "
                "give a memorised answer."
                % (topic.replace("-", " "), pillar, question,
                   str(bad_answer)[:400]))
            if out and len(str(out).split()) >= 40:
                return str(out).strip(), "teacher"
        except Exception:
            pass
    lesson = (
        "Concept: {pillar} in {topic}.\n"
        "Why it matters: most real {topic} problems around {pillar} are "
        "decided by the underlying condition, not by memorised wording - "
        "change the condition and the correct answer changes with it.\n"
        "Mechanism: identify the condition first, state how {pillar} "
        "acts on it step by step, then conclude. Cause -> mechanism -> "
        "effect, in that order.\n"
        "Example: take one concrete {topic} case, name its condition, "
        "apply {pillar}, and show the result with units where relevant.\n"
        "Common mistake: answering from a memorised line while ignoring "
        "the condition in the question, or claiming {pillar} works "
        "identically in every situation.\n"
        "Answer format: direct answer first, then why, then the "
        "mechanism, then one example, then the common mistake to avoid."
    ).format(pillar=pillar, topic=topic.replace("-", " "))
    return lesson, "fallback"


def lesson_examples(topic, pillar, lesson):
    """Paraphrase/variation SFT rows from one lesson (different
    wordings, same concept) so the AI generalises instead of ratta."""
    prompts = (
        "Explain %s in %s with an example." % (pillar, topic.replace("-", " ")),
        "%s me %s kya hota hai, simple shabdon me samjhao."
        % (topic.replace("-", " "), pillar),
        "What is the common mistake students make in %s (%s), and how "
        "should the answer be structured?" % (pillar, topic.replace("-", " ")),
    )
    return [{"prompt": p, "response": lesson, "category": "teacher-exam",
             "source": "teacher-exam", "pillar": pillar} for p in prompts]


# ------------------------------------------------------------------- loop
STATE_NAME = "teacher-exam-state.json"


def _load_state(topic, home):
    if home is None:
        return {}
    path = Path(home) / "topics" / topic / STATE_NAME
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(topic, home, state):
    if home is None:
        return
    folder = Path(home) / "topics" / topic
    folder.mkdir(parents=True, exist_ok=True)
    (folder / STATE_NAME).write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def run_exam(topic, ask_fn, teacher_fn=None, graph=None, chapters=None,
             rag_chunks=None, home=None, rounds=MAX_ROUNDS,
             per_pillar=2, threshold=PASS_THRESHOLD, progress=None,
             save=True, batch_pillars=15, fresh=False, model="",
             require_teacher=False):
    """Full teacher exam loop for one AI. ask_fn(question)->answer is
    the local AI; teacher_fn(prompt)->text or None. Returns report.
    require_teacher (strong-teacher rule): if the teacher cannot
    supply pillars/lessons, the exam PAUSES (paused-teacher) instead
    of falling back to schema/web/template teaching."""
    topic = _slug(topic) or "general"
    state = {} if fresh else _load_state(topic, home)
    if state.get("pillars") and not state.get("complete"):
        all_pillars = state["pillars"]  # resume: teacher list kept
        pillar_source = state.get("pillar_source", "checkpoint")
    else:
        all_pillars, pillar_source = extract_pillars(
            topic, teacher_fn=teacher_fn, graph=graph, chapters=chapters,
            rag_chunks=rag_chunks)
        state = {"pillars": all_pillars, "pillar_source": pillar_source,
                 "done_pillars": [], "complete": False, "passes": 0}
    if require_teacher and pillar_source not in ("teacher", "checkpoint"):
        state = {"pillars": [], "pillar_source": pillar_source,
                 "done_pillars": [], "complete": False, "passes": 0,
                 "paused_teacher": True}
        _save_state(topic, home, state)
        return {"topic": topic, "at": _now(), "paused_teacher": True,
                "state": "paused-teacher", "complete": False,
                "pillar_source": pillar_source,
                "message": ("Teacher exam PAUSED (paused-teacher): no "
                            "strong teacher API available, so pillars "
                            "were not invented from fallback data. Add "
                            "another teacher API key or wait for quota "
                            "reset; the exam resumes then. This AI is "
                            "not finished yet."),
                "pillars": [], "pillars_total": 0, "pillars_done": 0,
                "pillars_remaining": 0, "lessons": [], "sft_rows": [],
                "dpo_rows": [], "weak_pillars": [], "strong_pillars": []}
    cap = cap_for_model(model)
    raw_pillars = list(all_pillars)
    all_pillars, coverage_map = compact_pillars(
        all_pillars, cap, teacher_fn=teacher_fn)
    state["pillars"] = all_pillars
    state["model"] = model
    state["pillar_cap"] = cap
    state["pillars_before_compaction"] = len(raw_pillars)
    state["compaction_coverage"] = coverage_map
    done_before = [p for p in state.get("done_pillars", [])
                   if p in all_pillars]
    remaining = [p for p in all_pillars if p not in done_before]
    pillars = remaining[:max(1, int(batch_pillars or 15))] or remaining
    state["passes"] = int(state.get("passes") or 0) + 1
    if progress:
        progress("Teacher exam: %d pillars total (%s), batch %d-%d of %d"
                 % (len(all_pillars), pillar_source,
                    len(done_before) + 1, len(done_before) + len(pillars),
                    len(all_pillars)))
    from .progress import ProgressBar
    bar = ProgressBar(max(1, len(pillars) * max(1, per_pillar) * 2),
                      stage="Teacher exam")
    heldout_qs = generate_questions(topic, pillars, per_pillar=1,
                                    heldout=True)

    def _sit(questions):
        results = []
        for q in questions:
            try:
                answer = str(ask_fn(q["question"]) or "")
            except Exception as exc:
                answer = ""
                q = dict(q, error=str(exc)[:200])
            grade = grade_answer(q["question"], answer, q["pillar"])
            results.append(dict(q, answer=answer, grade=grade))
            bar.update(advance=1, stage="Teacher exam: %s" % q["pillar"][:34])
        return results

    def _rates(results):
        if not results:
            return 0.0, 0.0
        return (round(sum(r["grade"]["score"] for r in results)
                      / len(results), 3),
                round(sum(r["grade"]["hallucination"] for r in results)
                      / len(results), 3))

    heldout_before = _sit(heldout_qs)
    score_before, hall_before = _rates(heldout_before)
    sft_rows, dpo_rows, lessons = [], [], []
    pillar_state = {p: {"pillar": p, "attempts": 0, "passed": 0,
                        "scores": [], "status": "untested"}
                    for p in pillars}
    final_results, rounds_done = [], 0
    for round_no in range(max(1, int(rounds or 1))):
        rounds_done = round_no + 1
        questions = generate_questions(topic, pillars,
                                       teacher_fn=teacher_fn,
                                       per_pillar=per_pillar,
                                       round_no=round_no)
        results = _sit(questions)
        final_results = results
        for r in results:
            st = pillar_state[r["pillar"]]
            st["attempts"] += 1
            st["passed"] += 1 if r["grade"]["passed"] else 0
            st["scores"].append(r["grade"]["score"])
        score, hall = _rates(results)
        if progress:
            progress("Round %d: score %.2f hallucination %.2f"
                     % (rounds_done, score, hall))
        if score >= threshold:
            break
        # Teach every weak pillar conceptually, then retest unseen.
        weak = sorted({r["pillar"] for r in results
                       if not r["grade"]["passed"]})
        for pillar in weak:
            worst = min((r for r in results if r["pillar"] == pillar),
                        key=lambda r: r["grade"]["score"])
            lesson, lesson_source = teach_concept(
                topic, pillar, worst["question"], worst["answer"],
                teacher_fn=teacher_fn)
            if require_teacher and lesson_source != "teacher":
                # Quota hit mid-exam: checkpoint and pause. No
                # template lesson is written as training data.
                state["paused_teacher"] = True
                state["done_pillars"] = done_before
                _save_state(topic, home, state)
                return {"topic": topic, "at": _now(),
                        "paused_teacher": True,
                        "state": "paused-teacher", "complete": False,
                        "pillar_source": pillar_source,
                        "message": ("Teacher exam PAUSED (paused-teacher) "
                                    "mid-teaching: teacher quota reached. "
                                    "Progress is checkpointed; add another "
                                    "teacher API key or wait for reset and "
                                    "the exam resumes. No fallback lesson "
                                    "was written."),
                        "pillars": pillars,
                        "pillars_total": len(all_pillars),
                        "pillars_done": len(done_before),
                        "pillars_remaining": len(all_pillars) - len(done_before),
                        "lessons": lessons, "sft_rows": sft_rows,
                        "dpo_rows": dpo_rows,
                        "weak_pillars": weak, "strong_pillars": []}
            lessons.append({"pillar": pillar, "lesson": lesson,
                            "source": lesson_source, "round": round_no})
            sft_rows.extend(lesson_examples(topic, pillar, lesson))
            if worst["answer"].strip():
                dpo_rows.append({
                    "prompt": worst["question"], "chosen": lesson,
                    "rejected": worst["answer"], "pillar": pillar,
                    "source": "teacher-exam"})
            if graph is not None:
                try:
                    from . import schema as _schema
                    _schema.ingest(graph, lesson,
                                   source="teacher-exam",
                                   concepts=[pillar])
                    _schema.upsert_edge(graph, pillar, "requires",
                                        "Answer format: direct, why, "
                                        "mechanism, example, mistake")
                except Exception:
                    pass
    heldout_after = _sit(heldout_qs)
    score_after, hall_after = _rates(heldout_after)
    for st in pillar_state.values():
        avg = (sum(st["scores"]) / len(st["scores"])) if st["scores"] else 0
        st["avg_score"] = round(avg, 3)
        st["status"] = ("strong" if avg >= threshold else
                        "weak" if st["attempts"] else "untested")
    done_now = done_before + [p for p in pillars if p not in done_before]
    state["done_pillars"] = done_now
    state["complete"] = len(done_now) >= len(all_pillars)
    state["last_pass_at"] = _now()
    _save_state(topic, home, state)
    bar.finish(stage="Teacher exam batch done")
    report = {
        "topic": topic, "at": _now(), "pillars": pillars,
        "pillars_total": len(all_pillars),
        "pillars_done": len(done_now),
        "pillars_remaining": len(all_pillars) - len(done_now),
        "complete": state["complete"], "passes": state["passes"],
        "model": model, "pillar_cap": cap,
        "pillars_before_compaction": len(raw_pillars),
        "concepts_covered": sum(len(v) for v in coverage_map.values()),
        "compaction_coverage": coverage_map,
        "pillar_source": pillar_source, "rounds": rounds_done,
        "threshold": threshold,
        "score_before": score_before, "score_after": score_after,
        "hallucination_before": hall_before,
        "hallucination_after": hall_after,
        "passed": score_after >= threshold,
        "per_pillar": sorted(pillar_state.values(),
                             key=lambda s: s["avg_score"]),
        "lessons": lessons, "sft_examples": len(sft_rows),
        "dpo_pairs": len(dpo_rows),
        "heldout_questions": [q["question"] for q in heldout_qs],
        "final_exam": [{"pillar": r["pillar"], "kind": r["kind"],
                        "question": r["question"],
                        "score": r["grade"]["score"],
                        "hallucination": r["grade"]["hallucination"]}
                       for r in final_results],
    }
    if save and home is not None:
        _save(topic, home, report, sft_rows, dpo_rows, graph)
    report["_sft_rows"] = sft_rows
    report["_dpo_rows"] = dpo_rows
    return report


def _save(topic, home, report, sft_rows, dpo_rows, graph):
    folder = Path(home) / "topics" / topic
    folder.mkdir(parents=True, exist_ok=True)
    public = {k: v for k, v in report.items() if not k.startswith("_")}
    (folder / REPORT_NAME).write_text(
        json.dumps(public, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Teacher exam - %s" % topic, "",
             "- Pillars: %d (%s)" % (len(report["pillars"]),
                                     report["pillar_source"]),
             "- Rounds: %d  Threshold: %s  Passed: %s"
             % (report["rounds"], report["threshold"], report["passed"]),
             "- Held-out score: %s -> %s" % (report["score_before"],
                                             report["score_after"]),
             "- Hallucination rate: %s -> %s"
             % (report["hallucination_before"],
                report["hallucination_after"]),
             "- New SFT examples: %d  DPO pairs: %d"
             % (report["sft_examples"], report["dpo_pairs"]), "",
             "## Pillars (weakest first)"]
    for st in report["per_pillar"]:
        lines.append("- %s: %s (avg %s, %d/%d passed)"
                     % (st["pillar"], st["status"], st["avg_score"],
                        st["passed"], st["attempts"]))
    (folder / REPORT_MD).write_text("\n".join(lines) + "\n",
                                    encoding="utf-8")
    # Append training rows, deduped by prompt; held-out questions are
    # never written to training files.
    heldout = set(report["heldout_questions"])
    for name, rows, key in (("train.jsonl", sft_rows, "prompt"),
                            ("preference.jsonl", dpo_rows, "prompt")):
        path = folder / name
        seen = set()
        if path.is_file():
            for line in path.read_text(encoding="utf-8",
                                       errors="ignore").splitlines():
                try:
                    seen.add(json.loads(line).get(key, ""))
                except Exception:
                    pass
        with path.open("a", encoding="utf-8") as fh:
            for row in rows:
                if row[key] in seen or row[key] in heldout:
                    continue
                seen.add(row[key])
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    if graph is not None:
        (folder / "knowledge-graph.json").write_text(
            json.dumps({"topic": topic, **graph}, ensure_ascii=False),
            encoding="utf-8")


def status(topic, home):
    path = Path(home) / "topics" / _slug(topic) / REPORT_NAME
    if not path.is_file():
        return {"topic": _slug(topic), "ran": False}
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"topic": _slug(topic), "ran": False}
    return {"topic": _slug(topic), "ran": True, "at": report.get("at"),
            "pillars": len(report.get("pillars") or []),
            "passed": report.get("passed"),
            "score_before": report.get("score_before"),
            "score_after": report.get("score_after"),
            "hallucination_before": report.get("hallucination_before"),
            "hallucination_after": report.get("hallucination_after"),
            "weak": [p["pillar"] for p in report.get("per_pillar") or []
                     if p.get("status") == "weak"],
            "strong": [p["pillar"] for p in report.get("per_pillar") or []
                       if p.get("status") == "strong"]}
