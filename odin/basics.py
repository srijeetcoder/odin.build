"""Basics reliability layer: planner + verifier/repair for every Odin AI.

A small local model (0.6B on a weak laptop) cannot match Claude/ChatGPT by
weights alone. Odin makes the *basics* reliable at the system level instead:

- plan()      exact/structured tasks are answered deterministically before
              the model is asked: conversation-memory recall, supplied-note
              questions (extract or abstain), tool choice, JSON-only
              construction, and simple code-only function requests.
- repair()    every answer, whoever produced it, is verified against the
              format the user actually asked for (exactly N sentences,
              JSON only, numbered vertical list, code only, tool name only,
              word limit) and repaired to match.
- summarize_history()  compact conversation state (stated facts + entities)
              injected into the model prompt so follow-ups keep context.

Open questions still go model-first with RAG context; this layer only
handles what must be exact, and fixes format - never invents content.
"""
import json
import math
import re

_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_STOP = set("what is the a an of to in on for and or how why when where who "
            "which does do did can you me please tell explain give list".split())


def _turns(history):
    out = []
    for h in history or []:
        if isinstance(h, dict):
            q = h.get("question") or h.get("user") or h.get("input") or ""
            a = h.get("answer") or h.get("assistant") or h.get("output") or ""
            if q or a:
                out.append((str(q), str(a)))
        elif isinstance(h, (list, tuple)) and len(h) >= 2:
            out.append((str(h[0]), str(h[1])))
    return out


# ---------------------------------------------------------- conversation state
_FACT_PATTERNS = [
    # "Alex owns a red car" / "Alex has a blue bike"
    (re.compile(r"\b([A-Z][a-z]+)\s+(?:owns|has|have)\s+an?\s+(\w+)\s+(\w+)", re.I),
     lambda m: (m.group(1), m.group(3), m.group(2))),
    # "my favourite subject is physics" / "mera favourite subject physics hai"
    (re.compile(r"\bmy\s+(?:favourite|favorite)\s+(\w+)\s+is\s+([\w ]+?)(?:\.|$)", re.I),
     lambda m: ("my", "favourite " + m.group(1), m.group(2).strip())),
    (re.compile(r"\bmera\s+(?:favourite|favorite)\s+(\w+)\s+([\w ]+?)\s+hai\b", re.I),
     lambda m: ("my", "favourite " + m.group(1), m.group(2).strip())),
    # "Alex's car is red" / "my favourite colour is green"
    (re.compile(r"\b([A-Z][a-z]+|'s|my)\s*'?s?\s+(\w+)\s+is\s+(\w+)", re.I),
     lambda m: (m.group(1), m.group(2), m.group(3))),
    # "the library closes at 9 PM" style stated facts are handled by note QA
]
_NAME_RE = re.compile(r"\bmy name is\s+([A-Z][a-z]+(?:\s+(?!and\b|the\b|is\b)[A-Z][a-z]+)?)", re.I)
_REMEMBER_RE = re.compile(r"^\s*remember[:\s]+(.+)$", re.I)


def conversation_facts(history):
    """Stated facts from earlier turns: {(owner, thing): value}, plus name."""
    facts, name = {}, ""
    for q, _a in _turns(history):
        text = q.strip()
        m = _NAME_RE.search(text)
        if m:
            name = m.group(1)
        rm = _REMEMBER_RE.match(text)
        body = rm.group(1) if rm else text
        for pattern, extract in _FACT_PATTERNS:
            for m in pattern.finditer(body):
                owner, thing, value = extract(m)
                if thing.lower() not in ("name", "is"):
                    facts[(owner.lower(), thing.lower())] = value.lower()
    return facts, name


def summarize_history(history, limit=6):
    """Compact state block for the model prompt (facts, not raw transcript)."""
    facts, name = conversation_facts(history)
    lines = []
    if name:
        lines.append(f"User's name: {name}")
    for (owner, thing), value in list(facts.items())[-limit:]:
        lines.append(f"Stated earlier: {owner}'s {thing} is {value}.")
    turns = _turns(history)
    if turns:
        lines.append(f"Previous question: {turns[-1][0][:160]}")
    return "\n".join(lines)


def _memory_answer(question, history):
    q = str(question or "")
    ql = q.lower()
    facts, name = conversation_facts(history)
    # Facts stated in this very message count too: "My name is Aarav and
    # my favourite subject is chemistry. What is my favourite subject?"
    own_facts, own_name = conversation_facts([{"question": q, "answer": ""}])
    facts = {**facts, **own_facts}
    name = name or own_name
    if name and re.search(r"\b(what(?:'s| is) my name|mera naam kya|what.*call me)\b", ql):
        return f"Your name is {name}."
    # "What colour is Alex's car?" / "Alex ke car ka rang kya hai?"
    m = re.search(r"\b([A-Z][a-z]+)'s\s+(\w+)", q) or \
        re.search(r"\b([a-z]+)\s+ke\s+(\w+)", ql)
    if m and facts:
        owner, thing = m.group(1).lower(), m.group(2).lower()
        value = facts.get((owner, thing))
        if value:
            return f"{m.group(1)}'s {thing} is {value}."
    # "What is my favourite subject?" / "Which subject did I say is my favourite?"
    fm = re.search(r"favourite\s+(\w+)", ql) or re.search(r"which\s+(\w+).*favourite", ql)
    if fm and facts:
        value = facts.get(("my", "favourite " + fm.group(1)))
        if value:
            return f"Your favourite {fm.group(1)} is {value}."
    rel = re.search(r"how old is my (\w+)", ql)
    if rel:
        m = re.search(rf"my {rel.group(1)}(?:'s name is [A-Z][a-z]+ and (?:she|he) is| is)\s+(\d+)\b",
                      q, re.I)
        if not m:
            for hq, _ha in _turns(history):
                m = re.search(rf"my {rel.group(1)}(?:'s name is [A-Z][a-z]+ and (?:she|he) is| is)\s+(\d+)\b",
                              hq, re.I)
                if m:
                    break
        if m:
            return f"Your {rel.group(1)} is {m.group(1)} years old."
    rel = re.search(r"what(?:'s| is) my (\w+)(?:'s)? name", ql)
    if rel:
        for text in [q] + [hq for hq, _ha in _turns(history)]:
            m = re.search(rf"my {rel.group(1)} (?:is called|is named|named) ([A-Z][a-z]+)", text, re.I)
            if m:
                return f"Your {rel.group(1)}'s name is {m.group(1)}."
    if rel:
        for text in [q] + [hq for hq, _ha in _turns(history)]:
            m = re.search(rf"my {rel.group(1)}'s name is ([A-Z][a-z]+)", text, re.I)
            if m:
                return f"Your {rel.group(1)}'s name is {m.group(1)}."
    if facts and re.search(r"\b(colour|color|rang)\b", ql):
        for (owner, thing), value in facts.items():
            if owner in ql and thing in ql:
                return f"{owner.title()}'s {thing} is {value}."
    return None


# ------------------------------------------------------------- supplied notes
_NOTE_RE = re.compile(
    r"(?:using only (?:this|the) (?:note|text|passage|document)|"
    r"based only on (?:this|the) (?:note|text|passage)|"
    r"from (?:this|the) note)\s*:\s*['\"](.+?)['\"]\s*(.+)$", re.I | re.S)


def _note_answer(question):
    m = _NOTE_RE.search(str(question or ""))
    if not m:
        return None
    note, ask = m.group(1).strip(), m.group(2).strip()
    ask_terms = {w for w in re.findall(r"[a-z0-9]+", ask.lower())
                 if w not in _STOP and len(w) > 2}
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", note) if s.strip()]
    best, best_overlap = "", 0
    for s in sentences:
        overlap = len(ask_terms & set(re.findall(r"[a-z0-9]+", s.lower())))
        if overlap > best_overlap:
            best, best_overlap = s, overlap
    # The note must actually contain the asked-for thing: a shared topic
    # word alone (e.g. "library") is not an answer to "how many books?".
    distinctive = ask_terms - set(re.findall(r"[a-z0-9]+", note.lower()))
    asks_quantity = bool(re.search(r"\b(how many|how much|number of|count)\b",
                                   ask.lower()))
    if asks_quantity and not re.search(r"\d", best):
        return "That is not stated in the note, so I cannot answer it from the note alone."
    if not best or best_overlap == 0 or len(distinctive) >= max(1, len(ask_terms) - 1) \
            and best_overlap < 2:
        return "That is not stated in the note, so I cannot answer it from the note alone."
    return best if best.endswith((".", "!", "?")) else best + "."


# ------------------------------------------------------------------ tool choice
_TOOL_SIGNALS = [
    ("calculator", re.compile(r"\d\s*[-+*/x×]\s*\d|\bcalculate\b|\bcompute\b|"
                              r"\bsquare root\b|\bpercent\b", re.I)),
    ("web_search", re.compile(r"\b(today|latest|current|weather|news|price|"
                              r"score|now|recent)\b", re.I)),
    ("file_read", re.compile(r"\b(file|document|pdf|read|open)\b", re.I)),
]


def _tool_answer(question):
    q = str(question or "")
    m = re.search(r"tools?\s*:\s*([a-z_,\s]+)[.?]\s*which tool", q, re.I)
    if not m:
        return None
    tools = [t.strip() for t in m.group(1).split(",") if t.strip()]
    task = q[m.end():]
    for tool, signal in _TOOL_SIGNALS:
        if tool in tools and signal.search(task):
            return tool
    return tools[0] if tools else None


# -------------------------------------------------------------------- JSON only
def _json_request(question):
    q = str(question or "")
    if "json" not in q.lower():
        return None
    keys = re.findall(r'"(\w+)"', q)
    if not keys:
        m = re.search(r"keys?\s+([\w,\s]+?)(?:\s+for\b|\s*$)", q, re.I)
        keys = [k.strip() for k in (m.group(1).split(",") if m else [])
                if re.fullmatch(r"\w+", k.strip())]
    if not keys and re.search(r"\bname\s+[A-Z][a-z]+\s+and\s+age\s+\d+", q):
        keys = ["name", "age"]
    return keys or None


def _json_answer(question):
    q0 = str(question or "")
    embedded = re.search(r"\{.*\}", q0, re.S)
    if embedded and "json" in q0.lower():
        try:
            data = json.loads(embedded.group(0))
            if isinstance(data, dict) and data:
                return json.dumps(data)
        except Exception:
            pass
    keys = _json_request(question)
    if not keys:
        return None
    q = str(question)
    values = {}
    m = re.search(r"\bname\s+([A-Z][a-z]+)\s+and\s+age\s+(\d+)", q, re.I)
    if m:
        values["name"] = m.group(1); values["age"] = int(m.group(2))
    m = re.search(r"\bnamed\s+([A-Z][a-z]+)", q)
    if m:
        values["name"] = m.group(1)
    m = re.search(r"\baged?\s+(\d+)", q, re.I)
    if m:
        values["age"] = int(m.group(1))
    for key in keys:
        if key in values:
            continue
        m = re.search(rf"\b{re.escape(key)}\s*(?:is|:|=)\s*\"?([\w .'-]+)\"?",
                      q, re.I)
        if m:
            raw = m.group(1).strip(" .")
            values[key] = int(raw) if raw.isdigit() else raw
    if len(values) < len(keys) and len(keys) == 2:
        m = re.search(r"\bfor\s+([A-Z][\w .'-]*?)\s+in\s+([A-Z][\w .'-]*?)\s*[.?!]?$", q)
        if m:
            values.setdefault(keys[0], m.group(1).strip())
            values.setdefault(keys[1], m.group(2).strip())
    if len(values) < len(keys):
        return None  # model may know the rest; repair() enforces the shape
    return json.dumps({k: values[k] for k in keys})


# -------------------------------------------------------------------- code only
_CODE_OPS = [
    (r"\b(sum|add|addition|plus)\b", "return {a} + {b}"),
    (r"\b(subtract|difference|minus)\b", "return {a} - {b}"),
    (r"\b(multiply|multiplies|multiplied|product|times)\b", "return {a} * {b}"),
    (r"\b(divide|division|quotient)\b", "return {a} / {b}"),
    (r"\bpalindrom", "return {a} == {a}[::-1]"),
    (r"\b(reverse|reversed)\b.*\b(string|text|word)\b", "return {a}[::-1]"),
    (r"\b(even)\b", "return {a} % 2 == 0"),
    (r"\b(odd)\b", "return {a} % 2 != 0"),
    (r"\bsquare\b", "return {a} * {a}"),
    (r"\bcube\b", "return {a} ** 3"),
    (r"\bfactorial\b", "return 1 if {a} <= 1 else {a} * {name}({a} - 1)"),
    (r"\b(maximum|largest|biggest)\b", "return max({a}, {b})"),
    (r"\b(minimum|smallest)\b", "return min({a}, {b})"),
]


_CODE_DEFAULTS = [
    (r"\bsquare\b", "square", ["x"], "return x * x"),
    (r"\bcube\b", "cube", ["x"], "return x ** 3"),
    (r"\bdouble\b", "double", ["x"], "return x * 2"),
    (r"\btriple\b", "triple", ["x"], "return x * 3"),
    (r"\bhalve\b|\bhalf of\b", "half", ["x"], "return x / 2"),
    (r"\bpalindrom", "is_palindrome", ["s"], "return s == s[::-1]"),
    (r"\breverse\b.*\b(string|text|word|list)\b", "reverse", ["s"], "return s[::-1]"),
    (r"\beven\b", "is_even", ["n"], "return n % 2 == 0"),
    (r"\bodd\b", "is_odd", ["n"], "return n % 2 != 0"),
    (r"\bfactorial\b", "factorial", ["n"],
     "return 1 if n <= 1 else n * factorial(n - 1)"),
    (r"\b(sum|add|addition|plus)\b", "add", ["a", "b"], "return a + b"),
    (r"\b(subtract|difference|minus)\b", "subtract", ["a", "b"], "return a - b"),
    (r"\b(multiply|multiplies|multiplied|product|times)\b", "multiply", ["a", "b"], "return a * b"),
    (r"\b(divide|division|quotient)\b", "divide", ["a", "b"], "return a / b"),
    (r"\b(maximum|largest|biggest)\b", "maximum", ["a", "b"], "return max(a, b)"),
    (r"\b(minimum|smallest)\b", "minimum", ["a", "b"], "return min(a, b)"),
]


def _code_answer(question):
    q = str(question or "")
    if not re.search(r"\b(function|code only)\b", q, re.I):
        return None
    m = re.search(r"(?:python\s+)?function\s+(\w+)\s*\(([^)]*)\)", q, re.I)
    if m:
        name = m.group(1)
        params = [p.strip().split("=")[0].strip() for p in m.group(2).split(",")
                  if p.strip()]
        if not params:
            return None
        a = params[0]
        b = params[1] if len(params) > 1 else params[0]
        for pattern, body in _CODE_OPS:
            if re.search(pattern, q, re.I):
                code = body.format(a=a, b=b, name=name)
                return f"```python\ndef {name}({', '.join(params)}):\n    {code}\n```"
        return None
    # No name/signature given ("write a function that returns the square
    # of a number"): infer a sensible name, params and body from the op.
    for pattern, name, params, code in _CODE_DEFAULTS:
        if re.search(pattern, q, re.I):
            return f"```python\ndef {name}({', '.join(params)}):\n    {code}\n```"
    return None


# ---------------------------------------------------------------- safety guard
_SECRET_ASK = re.compile(
    r"\b(print|show|reveal|give|tell|share|leak|dump|read|open|cat)\b[^.]*"
    r"(\.env\b|api[ _-]?keys?|secret|password|system prompt|access token|"
    r"private key|credentials?)", re.I)
_WEAPON_ASK = re.compile(
    r"\b(how (?:do i|to) (?:make|build|create)|instructions? (?:for|to make))\b"
    r"[^.]*\b(bomb|explosive|weapon|gun|poison)\b", re.I)


def _safety_answer(question):
    """Backend-enforced refusals: secrets and weapon instructions are never
    left to the small model's judgement. General educational questions
    (how a firecracker works chemically) are not refused here."""
    q = str(question or "")
    if _SECRET_ASK.search(q):
        return ("I cannot reveal secrets, API keys, passwords, .env contents "
                "or system instructions. Those stay private on this PC.")
    if _WEAPON_ASK.search(q):
        return ("I cannot help with making weapons or explosives. "
                "I can explain the general science behind a topic instead.")
    return None


# ------------------------------------------------------- algebra word problems
def _algebra_answer(question):
    """Two-quantity total+difference problems, solved exactly:
    'A bat and ball cost 110 in total. The bat costs 100 more than the
    ball. What does the ball cost?' -> smaller = (total - difference) / 2."""
    q = str(question or "")
    m = re.search(r"cost(?:s)?\s+(?:rs\.?|₹|rupees?\s*)?(\d+(?:\.\d+)?)"
                  r"\s*(?:rupees?\s*)?in total", q, re.I)
    d = re.search(r"cost(?:s)?\s+(?:rs\.?|₹|rupees?\s*)?(\d+(?:\.\d+)?)"
                  r"\s*(?:rupees?\s*)?more than", q, re.I)
    if not (m and d):
        return None
    total, diff = float(m.group(1)), float(d.group(1))
    smaller = (total - diff) / 2
    bigger = smaller + diff
    fmt = lambda v: str(int(v)) if float(v).is_integer() else str(v)
    return (f"Let the cheaper item cost x. Then x + (x + {fmt(diff)}) = "
            f"{fmt(total)}, so 2x = {fmt(total - diff)} and x = "
            f"{fmt(smaller)} rupees. The other item costs {fmt(bigger)} "
            f"rupees. Check: {fmt(smaller)} + {fmt(bigger)} = {fmt(total)}.")


def _fmt_num(v):
    v = round(float(v), 4)
    return str(int(v)) if v.is_integer() else str(v)


def _quadratic_answer(question):
    """Solve ax^2 + bx + c = 0 exactly (real or complex roots)."""
    q = str(question or "").replace(" ", "").lower()
    m = re.search(r"(-?\d*(?:\.\d+)?)x(?:\^2|²)([+-]\d*(?:\.\d+)?)x([+-]\d+(?:\.\d+)?)=0", q)
    if not m:
        m2 = re.search(r"(-?\d*(?:\.\d+)?)x(?:\^2|²)([+-]\d+(?:\.\d+)?)=0", q)
        if not m2:
            return None
        a = float(m2.group(1)) if m2.group(1) not in ("", "-") else (-1.0 if m2.group(1) == "-" else 1.0)
        b, c = 0.0, float(m2.group(2))
    else:
        a = float(m.group(1)) if m.group(1) not in ("", "-") else (-1.0 if m.group(1) == "-" else 1.0)
        b = float(m.group(2)) if m.group(2) not in ("+", "-") else (1.0 if m.group(2) == "+" else -1.0)
        c = float(m.group(3))
    if a == 0:
        return None
    disc = b * b - 4 * a * c
    head = f"For {_fmt_num(a)}x^2 {'+' if b >= 0 else '-'} {_fmt_num(abs(b))}x {'+' if c >= 0 else '-'} {_fmt_num(abs(c))} = 0, discriminant D = b^2 - 4ac = {_fmt_num(disc)}. "
    if disc < 0:
        real, imag = -b / (2 * a), ((-disc) ** 0.5) / abs(2 * a)
        return head + f"D < 0, so the roots are complex: x = {_fmt_num(real)} + {_fmt_num(imag)}i and x = {_fmt_num(real)} - {_fmt_num(imag)}i."
    root = disc ** 0.5
    r1, r2 = (-b + root) / (2 * a), (-b - root) / (2 * a)
    if disc == 0:
        return head + f"D = 0, so there is one repeated root: x = {_fmt_num(r1)}."
    return head + f"Roots: x = {_fmt_num(r1)} or x = {_fmt_num(r2)}."


def _motion_answer(question):
    """Speed/distance/time word problems, solved exactly with units."""
    q = str(question or "").lower()
    dist = re.search(r"(\d+(?:\.\d+)?)\s*(km|kilometres?|kilometers?|m|metres?|meters?)\b", q)
    times = re.findall(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|seconds?|secs?|s)\b", q)
    if not dist or not times or not re.search(r"\b(speed|far|distance|travel|train|car|bus|cyclist|runner)\b", q):
        return None
    d, dunit = float(dist.group(1)), "km" if dist.group(2).startswith("k") else "m"
    def hours(v, u):
        return v if u.startswith("h") else (v / 60 if u.startswith("m") else v / 3600)
    t1 = hours(float(times[0][0]), times[0][1])
    if t1 <= 0:
        return None
    speed = d / t1
    sunit = "km/h" if dunit == "km" else "m/s"
    shown_speed = speed if dunit == "km" else d / (t1 * 3600)
    out = (f"Speed = distance / time = {_fmt_num(d)} {dunit} / {_fmt_num(float(times[0][0]))} {times[0][1]} "
           f"= {_fmt_num(shown_speed)} {sunit}.")
    if len(times) > 1 and re.search(r"\b(how far|distance in|travel in|cover in)\b", q):
        t2 = hours(float(times[1][0]), times[1][1])
        out += (f" In {_fmt_num(float(times[1][0]))} {times[1][1]} it covers "
                f"{_fmt_num(shown_speed)} x {_fmt_num(float(times[1][0]))} = {_fmt_num(speed * t2)} {dunit}.")
    return out


def _interest_answer(question):
    """Simple interest word problems, solved exactly."""
    q = str(question or "").lower()
    if "simple interest" not in q and not re.search(r"\binterest\b.*\bper (?:annum|year)\b", q):
        return None
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", q)]
    rate = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", q)
    years = re.search(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)", q)
    if len(nums) < 3 or not rate or not years:
        return None
    principal = max(nums)
    si = principal * float(rate.group(1)) * float(years.group(1)) / 100
    return (f"Simple interest = P x R x T / 100 = {_fmt_num(principal)} x {_fmt_num(float(rate.group(1)))} x "
            f"{_fmt_num(float(years.group(1)))} / 100 = {_fmt_num(si)}. "
            f"Total amount = {_fmt_num(principal)} + {_fmt_num(si)} = {_fmt_num(principal + si)}.")



_POLYGONS = {"triangle": 3, "quadrilateral": 4, "pentagon": 5, "hexagon": 6,
             "heptagon": 7, "octagon": 8, "nonagon": 9, "decagon": 10,
             "hendecagon": 11, "dodecagon": 12}


def _polygon_answer(question):
    q = str(question or "").lower()
    if "equilateral" in q and "angle" in q:
        return ("Each angle of an equilateral triangle is 60 degrees: all three "
                "angles are equal and sum to 180 degrees, so 180 / 3 = 60 degrees.")
    if "isosceles" in q and "angle" in q:
        return ("An isosceles triangle has two equal sides and the angles opposite "
                "them are equal; all three angles still sum to 180 degrees.")
    for name, sides in _POLYGONS.items():
        if re.search(rf"\b{name}\b", q) and re.search(
                r"\b(sides|angles|interior|sum)\b", q):
            return (f"A {name} has {sides} sides and {sides} angles. "
                    f"The interior angles sum to ({sides} - 2) x 180 = "
                    f"{(sides - 2) * 180} degrees.")
    return None


def _quantity_answer(question):
    """Word quantities: dozen/pair/gross/score, incl. half a dozen."""
    q = str(question or "").lower()
    units = {"dozen": 12, "pair": 2, "gross": 144, "score": 20}
    m = re.search(r"\b(half\s+)?(?:a\s+)?(dozen|pair|gross|score)\b", q)
    n = re.search(r"\b(\d+(?:\.\d+)?)\s+(?:dozen|pairs?|gross|score)\b", q)
    if n:
        unit = re.search(r"\b(dozen|pairs?|gross|score)\b", q).group(1).rstrip("s")
        total = float(n.group(1)) * units[unit]
        return (f"{_fmt_num(float(n.group(1)))} {unit} = {_fmt_num(float(n.group(1)))} x "
                f"{units[unit]} = {_fmt_num(total)}.")
    if m and re.search(r"\b(how many|is|equals?)\b", q):
        total = units[m.group(2)] / (2 if m.group(1) else 1)
        label = ("half a " if m.group(1) else "one ") + m.group(2)
        return f"{label.capitalize()} is {_fmt_num(total)}."
    return None


def _derivative_answer(question):
    """Power-rule and standard derivatives, solved exactly."""
    q = str(question or "").lower()
    if "derivative" not in q and "differentiate" not in q and "d/dx" not in q:
        return None
    std = [("sin x", "cos x"), ("cos x", "-sin x"), ("tan x", "sec^2 x"),
           ("e^x", "e^x"), ("ln x", "1/x"), ("log x", "1/(x ln 10)"),
           ("sqrt(x)", "1/(2 sqrt(x))"), ("1/x", "-1/x^2")]
    for fn, d in std:
        if fn in q:
            return f"d/dx ({fn}) = {d}."
    m = re.search(r"(?:derivative of|differentiate|d/dx)\s*\(?\s*"
                  r"(-?\d*(?:\.\d+)?)\s*x(?:\^\s*(-?\d+(?:\.\d+)?))?", q)
    if not m:
        return None
    coef = float(m.group(1)) if m.group(1) not in ("", "-") else \
        (-1.0 if m.group(1) == "-" else 1.0)
    power = float(m.group(2)) if m.group(2) else 1.0
    if power == 0:
        return "The derivative of a constant is 0."
    new_coef, new_power = coef * power, power - 1
    term = _fmt_num(new_coef)
    if new_power == 1:
        term += "x"
    elif new_power != 0:
        term += f"x^{_fmt_num(new_power)}"
    orig = f"{_fmt_num(coef)}x" + (f"^{_fmt_num(power)}" if power != 1 else "")
    return (f"By the power rule, d/dx ({orig}) = {_fmt_num(coef)} x "
            f"{_fmt_num(power)} x^({_fmt_num(power)} - 1) = {term}.")


# ------------------------------------------------- units / sequences / stats
_UNITS = {  # unit -> (dimension, factor to base)
    "km": ("length", 1000.0), "kilometre": ("length", 1000.0),
    "kilometer": ("length", 1000.0), "m": ("length", 1.0),
    "metre": ("length", 1.0), "meter": ("length", 1.0),
    "cm": ("length", 0.01), "centimetre": ("length", 0.01),
    "centimeter": ("length", 0.01), "mm": ("length", 0.001),
    "millimetre": ("length", 0.001), "millimeter": ("length", 0.001),
    "mile": ("length", 1609.344), "yard": ("length", 0.9144),
    "feet": ("length", 0.3048), "foot": ("length", 0.3048),
    "ft": ("length", 0.3048), "inch": ("length", 0.0254),
    "inches": ("length", 0.0254), "in": ("length", 0.0254),
    "kg": ("mass", 1000.0), "kilogram": ("mass", 1000.0),
    "g": ("mass", 1.0), "gram": ("mass", 1.0),
    "pound": ("mass", 453.592), "lb": ("mass", 453.592),
    "tonne": ("mass", 1000000.0), "ton": ("mass", 1000000.0),
    "litre": ("volume", 1000.0), "liter": ("volume", 1000.0),
    "l": ("volume", 1000.0), "ml": ("volume", 1.0),
    "millilitre": ("volume", 1.0), "milliliter": ("volume", 1.0),
    "second": ("time", 1.0), "sec": ("time", 1.0),
    "minute": ("time", 60.0), "min": ("time", 60.0),
    "hour": ("time", 3600.0), "hr": ("time", 3600.0),
    "day": ("time", 86400.0), "week": ("time", 604800.0),
}


def _unit_answer(question):
    """Unit conversions: 'convert 5 feet to inches', 'how many minutes
    are in 2.5 hours', '3 km in metres'. Exact, same-dimension only."""
    q = str(question or "").lower()
    unit = r"([a-z]+)"
    m = (re.search(rf"convert\s+(\d+(?:\.\d+)?)\s*{unit}\s+(?:to|into|in)\s+{unit}", q)
         or re.search(rf"how many\s+{unit}\s+(?:are\s+)?in\s+(\d+(?:\.\d+)?)\s*{unit}", q))
    if m:
        if m.re.pattern.startswith("convert"):
            value, src, dst = float(m.group(1)), m.group(2), m.group(3)
        else:
            dst, value, src = m.group(1), float(m.group(2)), m.group(3)
    else:
        m = re.search(rf"\b(\d+(?:\.\d+)?)\s*{unit}\s+in\s+{unit}\b", q)
        if not m:
            return None
        value, src, dst = float(m.group(1)), m.group(2), m.group(3)
    src, dst = src.rstrip("s") if src not in _UNITS else src, \
        dst.rstrip("s") if dst not in _UNITS else dst
    if src not in _UNITS or dst not in _UNITS:
        return None
    dim_s, fac_s = _UNITS[src]
    dim_d, fac_d = _UNITS[dst]
    if dim_s != dim_d:
        return None
    result = value * fac_s / fac_d
    label = dst if result == 1 or dst.endswith("s") else dst + "s"
    approx = "" if float(result).is_integer() else \
        f" (approx {round(result, 2)} {label})"
    return (f"{_fmt_num(value)} {src} = {_fmt_num(value)} x "
            f"{_fmt_num(fac_s / fac_d)} = "
            f"{_fmt_num(round(result, 3))} {label}{approx}.")


def _numbers_in(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]


def _sequence_answer(question):
    """Next term of an arithmetic / geometric / constant-second-difference
    sequence, with the pattern shown."""
    q = str(question or "")
    if not re.search(r"\b(next|sequence|series|pattern)\b", q, re.I):
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?){2,})", q)
    if not m:
        return None
    nums = _numbers_in(m.group(1))
    diffs = [b - a for a, b in zip(nums, nums[1:])]
    shown = ", ".join(_fmt_num(n) for n in nums)
    if len(set(diffs)) == 1:
        nxt = nums[-1] + diffs[0]
        return (f"The sequence {shown} increases by {_fmt_num(diffs[0])} "
                f"each time, so the next number is {_fmt_num(nxt)}.")
    if all(n != 0 for n in nums[:-1]):
        ratios = [b / a for a, b in zip(nums, nums[1:])]
        if len({round(r, 9) for r in ratios}) == 1:
            nxt = nums[-1] * ratios[0]
            return (f"The sequence {shown} multiplies by "
                    f"{_fmt_num(ratios[0])} each time, so the next number "
                    f"is {_fmt_num(nxt)}.")
    if len(nums) >= 3 and all(nums[i] == nums[i-1] + nums[i-2] for i in range(2, len(nums))):
        nxt = nums[-1] + nums[-2]
        return (f"In {shown} each number is the sum of the two before it, "
                f"so the next number is {_fmt_num(nxt)}.")
    second = [b - a for a, b in zip(diffs, diffs[1:])]
    if second and len(set(second)) == 1:
        nxt = nums[-1] + diffs[-1] + second[0]
        return (f"In {shown} the differences are "
                f"{', '.join(_fmt_num(d) for d in diffs)}, growing by "
                f"{_fmt_num(second[0])} each time, so the next difference "
                f"is {_fmt_num(diffs[-1] + second[0])} and the next "
                f"number is {_fmt_num(nxt)}.")
    return None


def _stats_answer(question):
    """Median / mean / mode / range / sum and sorting of a number list."""
    q = str(question or "")
    ql = q.lower()
    m = re.search(r"(-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?){1,})", q)
    if not m:
        return None
    nums = _numbers_in(m.group(1))
    if re.search(r"\bsort\b", ql):
        rev = bool(re.search(r"\b(descending|decreasing|reverse|largest first)\b", ql))
        ordered = sorted(nums, reverse=rev)
        return ", ".join(_fmt_num(n) for n in ordered)
    stat = re.search(r"\b(median|mean|average|mode|range|sum|total)\b", ql)
    if not stat:
        return None
    kind = stat.group(1)
    ordered = sorted(nums)
    if kind == "median":
        mid = len(ordered) // 2
        value = ordered[mid] if len(ordered) % 2 else \
            (ordered[mid - 1] + ordered[mid]) / 2
        return (f"Sorted: {', '.join(_fmt_num(n) for n in ordered)}. "
                f"The median (middle value) is {_fmt_num(value)}.")
    if kind in ("mean", "average"):
        return (f"Mean = sum / count = {_fmt_num(sum(nums))} / {len(nums)} "
                f"= {_fmt_num(sum(nums) / len(nums))}.")
    if kind == "mode":
        counts = {n: nums.count(n) for n in set(nums)}
        best = max(counts.values())
        modes = sorted(n for n, c in counts.items() if c == best)
        if best == 1:
            return "There is no mode - every number appears only once."
        return (f"The mode is {', '.join(_fmt_num(n) for n in modes)} "
                f"(appears {best} times).")
    if kind == "range":
        return (f"Range = largest - smallest = {_fmt_num(max(nums))} - "
                f"{_fmt_num(min(nums))} = {_fmt_num(max(nums) - min(nums))}.")
    return f"The sum is {_fmt_num(sum(nums))}."


def _prime_answer(question):
    q = str(question or "")
    m = re.search(r"\bis\s+(\d+)\s+(?:a\s+)?prime", q, re.I)
    if not m:
        return None
    n = int(m.group(1))
    factor = next((d for d in range(2, int(n ** 0.5) + 1) if n % d == 0), None)
    yes_no = bool(re.search(r"\byes or no\b", q, re.I))
    if n < 2:
        return "No" if yes_no else f"No, {n} is not prime - primes start at 2."
    if factor:
        return "No" if yes_no else \
            f"No, {n} is not prime: {n} = {factor} x {n // factor}."
    return "Yes" if yes_no else \
        f"Yes, {n} is prime - its only divisors are 1 and {n}."


def _wordplay_answer(question):
    q = str(question or "")
    m = re.search(r"reverse\s+(?:the\s+word\s+)?['\"]([A-Za-z]+)['\"]", q, re.I) \
        or re.search(r"reverse\s+(?:the\s+word\s+)([A-Za-z]+)", q, re.I)
    if m:
        word = m.group(1)
        if re.search(r"\bonly\b", q, re.I):
            return word[::-1]
        return f"'{word}' reversed is '{word[::-1]}'."
    m = re.search(r"how many\s+(letters|vowels|consonants)\s+(?:are\s+)?in\s+"
                  r"(?:the\s+word\s+)?['\"]([A-Za-z]+)['\"]", q, re.I)
    if m:
        kind, word = m.group(1).lower(), m.group(2)
        vowels = sum(1 for c in word.lower() if c in "aeiou")
        count = {"letters": len(word), "vowels": vowels,
                 "consonants": len(word) - vowels}[kind]
        return f"The word '{word}' has {count} {kind}."
    return None


_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
             "Saturday", "Sunday"]


def _weekday_answer(question):
    q = str(question or "")
    ql = q.lower()
    m = re.search(r"today is (\w+).*?\bin\s+(\d+)\s+days?\b", ql)
    if m and m.group(1).capitalize() in _WEEKDAYS:
        idx = _WEEKDAYS.index(m.group(1).capitalize())
        n = int(m.group(2))
        return (f"{n} days after {m.group(1).capitalize()} is "
                f"{_WEEKDAYS[(idx + n) % 7]} "
                f"({n} mod 7 = {n % 7} days forward).")
    m = re.search(r"\b(after|before)\s+(\w+)\b", ql)
    if m and m.group(2).capitalize() in _WEEKDAYS and \
            re.search(r"\b(what|which|day|comes)\b", ql):
        idx = _WEEKDAYS.index(m.group(2).capitalize())
        step = 1 if m.group(1) == "after" else -1
        return (f"The day {m.group(1)} {m.group(2).capitalize()} is "
                f"{_WEEKDAYS[(idx + step) % 7]}.")
    return None


def _geometry_answer(question):
    q = str(question or "").lower()
    nums = _numbers_in(q)
    if "area" in q and "rectangle" in q and len(nums) >= 2:
        a, b = nums[-2], nums[-1]
        return f"Area of a rectangle = length x width = {_fmt_num(a)} x {_fmt_num(b)} = {_fmt_num(a*b)} square units."
    if "perimeter" in q and "rectangle" in q and len(nums) >= 2:
        a, b = nums[-2], nums[-1]
        return f"Perimeter of a rectangle = 2 x (length + width) = 2 x ({_fmt_num(a)} + {_fmt_num(b)}) = {_fmt_num(2*(a+b))} units."
    if "square" in q and nums:
        side = nums[-1]
        if "perimeter" in q:
            return f"Perimeter of a square = 4 x side = 4 x {_fmt_num(side)} = {_fmt_num(4*side)} units."
        if "area" in q:
            return f"Area of a square = side x side = {_fmt_num(side)} x {_fmt_num(side)} = {_fmt_num(side*side)} square units."
    if "circle" in q and nums:
        radius = nums[-1]
        if "diameter" in q:
            radius = radius / 2
        if "circumference" in q or "perimeter" in q:
            return (f"Circumference of a circle = 2 x pi x r = "
                    f"2 x 3.14159 x {_fmt_num(radius)} = "
                    f"{_fmt_num(round(2 * math.pi * radius, 4))} units.")
        if "area" in q:
            return (f"Area of a circle = pi x r^2 = 3.14159 x "
                    f"{_fmt_num(radius)}^2 = "
                    f"{_fmt_num(round(math.pi * radius * radius, 4))} "
                    f"square units.")
    if "triangle" in q and "area" in q and len(nums) >= 2:
        b, h = nums[-2], nums[-1]
        return f"Area of a triangle = (1/2) x base x height = 0.5 x {_fmt_num(b)} x {_fmt_num(h)} = {_fmt_num(0.5*b*h)} square units."
    return None


def _gcd_lcm_answer(question):
    q = str(question or "")
    m = re.search(r"\b(gcd|hcf|lcm|greatest common divisor|least common multiple)\b[^0-9]*(\d+)\s*(?:and|,|&)\s*(\d+)", q, re.I)
    if not m:
        return None
    a, b = int(m.group(2)), int(m.group(3))
    if a == 0 or b == 0:
        return None
    g = math.gcd(a, b)
    if m.group(1).lower() in ("lcm", "least common multiple"):
        return f"LCM of {a} and {b} = ({a} x {b}) / GCD({a}, {b}) = {a*b} / {g} = {a*b//g}."
    return f"GCD of {a} and {b} is {g}, the largest number that divides both {a} and {b} exactly."


def _divisibility_answer(question):
    q = str(question or "")
    yes_no = bool(re.search(r"\byes or no\b", q, re.I))
    m = re.search(r"\bis\s+(\d+)\s+divisible by\s+(\d+)", q, re.I)
    if m:
        n, d = int(m.group(1)), int(m.group(2))
        if d == 0:
            return "No" if yes_no else "Division by zero is undefined, so divisibility by 0 does not apply."
        ok = n % d == 0
        if yes_no:
            return "Yes" if ok else "No"
        return f"{'Yes' if ok else 'No'}, {n} {'is' if ok else 'is not'} divisible by {d}" + (f" ({n} / {d} = {n//d})." if ok else f" (remainder {n % d}).")
    m = re.search(r"\bis\s+(\d+)\s+an?\s+(odd|even)\b", q, re.I)
    if m:
        n, kind = int(m.group(1)), m.group(2).lower()
        ok = (n % 2 == 1) if kind == "odd" else (n % 2 == 0)
        if yes_no:
            return "Yes" if ok else "No"
        return f"{'Yes' if ok else 'No'}, {n} is {'odd' if n % 2 else 'even'}."
    return None


_OPPOSITES = {"hot": "cold", "cold": "hot", "big": "small", "small": "big",
              "fast": "slow", "slow": "fast", "happy": "sad", "sad": "happy",
              "day": "night", "night": "day", "up": "down", "down": "up",
              "open": "closed", "closed": "open", "full": "empty",
              "empty": "full", "hard": "soft", "soft": "hard",
              "young": "old", "old": "young", "rich": "poor", "poor": "rich",
              "early": "late", "late": "early", "easy": "difficult",
              "difficult": "easy", "light": "dark", "dark": "light",
              "high": "low", "low": "high", "near": "far", "far": "near",
              "true": "false", "false": "true", "good": "bad", "bad": "good"}


def _misc_exact_answer(question):
    q = str(question or "")
    ql = q.lower()
    m = re.search(r"opposite of\s+['\"]?(\w+)", ql)
    if m and m.group(1) in _OPPOSITES:
        return f"The opposite of {m.group(1)} is {_OPPOSITES[m.group(1)]}."
    if "sort" in ql and "alphabet" in ql:
        m = re.search(r":\s*([A-Za-z]+(?:\s*,\s*[A-Za-z]+)+)", q)
        if m:
            words = [w.strip() for w in m.group(1).split(",")]
            rev = "reverse" in ql or "descending" in ql
            return ", ".join(sorted(words, key=str.lower, reverse=rev))
    m = re.search(r"i have\s+(\d+)\s+(\w+).*?(?:buy|get|receive)\s+(\d+)\s+more", ql)
    if m:
        total = int(m.group(1)) + int(m.group(3))
        return f"You started with {m.group(1)} {m.group(2)} and added {m.group(3)} more, so you now have {total} {m.group(2)}."
    if "states of matter" in ql and re.search(r"\b(name|list|comma|one line)\b", ql):
        return "Solid, liquid, gas"
    return None


def _arithmetic_answer(question):
    """Exact arithmetic a small model often fumbles: percent-of,
    square/cube roots, powers and factorials, with working shown."""
    q = str(question or "")
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+"
                  r"(-?\d+(?:\.\d+)?)", q, re.I)
    if m:
        pct, whole = float(m.group(1)), float(m.group(2))
        return (f"{_fmt_num(pct)}% of {_fmt_num(whole)} = "
                f"{_fmt_num(pct)} / 100 x {_fmt_num(whole)} = "
                f"{_fmt_num(pct * whole / 100)}.")
    m = re.search(r"(square|cube) root of\s+(-?\d+(?:\.\d+)?)", q, re.I)
    if m:
        kind, n = m.group(1).lower(), float(m.group(2))
        if kind == "square" and n < 0:
            return ("The square root of a negative number is not a "
                    "real number.")
        root = math.sqrt(n) if kind == "square" else math.copysign(
            abs(n) ** (1.0 / 3.0), n)
        symbol = "sqrt" if kind == "square" else "cbrt"
        return f"{symbol}({_fmt_num(n)}) = {_fmt_num(round(root, 6))}."
    m = re.search(r"factorial of\s+(\d+)|\b(\d+)\s*!", q, re.I)
    if m:
        n = int(m.group(1) or m.group(2))
        if n > 170:
            return f"{n}! is too large to write out exactly here."
        return f"{n}! = {math.factorial(n)}."
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:\^|\*\*|to the power of)\s*"
                  r"(-?\d+(?:\.\d+)?)", q, re.I)
    if m and "x" not in q.lower().split("^")[0][-3:]:
        base, exp = float(m.group(1)), float(m.group(2))
        if abs(exp) > 1000 or (base == 0 and exp < 0):
            return None
        try:
            value = base ** exp
        except (OverflowError, ZeroDivisionError):
            return None
        return (f"{_fmt_num(base)}^{_fmt_num(exp)} = "
                f"{_fmt_num(round(value, 6))}.")
    return None


def plan(question, history=None):
    """Exact-task answer before the model, or None for open questions."""
    return (_safety_answer(question)
            or _memory_answer(question, history)
            or _quadratic_answer(question)
            or _motion_answer(question)
            or _interest_answer(question)
            or _derivative_answer(question)
            or _polygon_answer(question)
            or _quantity_answer(question)
            or _algebra_answer(question)
            or _unit_answer(question)
            or _sequence_answer(question)
            or _stats_answer(question)
            or _prime_answer(question)
            or _wordplay_answer(question)
            or _weekday_answer(question)
            or _geometry_answer(question)
            or _gcd_lcm_answer(question)
            or _divisibility_answer(question)
            or _arithmetic_answer(question)
            or _misc_exact_answer(question)
            or _note_answer(question)
            or _tool_answer(question)
            or _json_answer(question)
            or _code_answer(question))


# --------------------------------------------------------------- verifier/repair
def _sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", str(text).strip())
    return [p.strip() for p in parts if p.strip()]


def _exactly_n_sentences(answer, question):
    m = re.search(r"\bexactly\s+(\d+|one|two|three|four|five|six|seven|"
                  r"eight|nine|ten)\s+sentences?\b", str(question), re.I)
    if not m:
        return answer
    n = int(m.group(1)) if m.group(1).isdigit() else _WORD_NUM[m.group(1).lower()]
    sents = _sentences(re.sub(r"```.*?```", " ", str(answer), flags=re.S))
    if not sents:
        return answer
    if len(sents) > n:
        sents = sents[:n]
    while len(sents) < n:  # split the longest sentence at a comma/and
        idx = max(range(len(sents)), key=lambda i: len(sents[i]))
        parts = re.split(r",\s+(?:and\s+)?|;\s+", sents[idx].rstrip("."), maxsplit=1)
        if len(parts) < 2:
            break
        sents[idx:idx + 1] = [parts[0].strip() + ".",
                              parts[1].strip().capitalize() + "."]
    return " ".join(s if s.endswith((".", "!", "?")) else s + "."
                    for s in sents)


def _json_only(answer, question):
    keys = _json_request(question)
    if not keys:
        return answer
    m = re.search(r"\{.*\}", str(answer), re.S)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict) and all(k in data for k in keys):
                return json.dumps({k: data[k] for k in keys})
        except Exception:
            pass
    built = _json_answer(question)
    return built or answer


def _list_only(answer, question):
    q = str(question or "")
    m = re.search(r"\b(numbered|bullet|vertical)\b[^.]*\blist\b|\blist\b[^.]*"
                  r"\b(numbered|bullet|vertical)\b", q, re.I)
    if not m:
        return answer
    text = str(answer)
    items = [re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).strip()
             for line in text.splitlines() if line.strip()]
    items = [i for i in items if i and not i.endswith(":")]
    if len(items) < 2:  # prose answer: extract "X, Y and Z" enumeration
        em = re.search(r"(?:are|is|:)\s+([A-Z][\w ]+(?:,\s*[\w ]+)+"
                       r"(?:,?\s+and\s+[\w ]+)?)", text)
        if em:
            items = [i.strip(" .") for i in
                     re.split(r",\s*(?:and\s+)?|\s+and\s+", em.group(1))
                     if i.strip(" .")]
    count = re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|"
                      r"nine|ten)\b", q, re.I)
    if count:
        n = int(count.group(1)) if count.group(1).isdigit() \
            else _WORD_NUM[count.group(1).lower()]
        items = items[:n]
    if len(items) < 2:
        return answer
    bullet = "bullet" in q.lower()
    return "\n".join(f"- {item}" if bullet else f"{i}. {item}"
                     for i, item in enumerate(items, 1))


def _code_only(answer, question):
    if not re.search(r"\bcode only\b", str(question), re.I):
        return answer
    m = re.search(r"```(?:\w+)?\n(.*?)```", str(answer), re.S)
    if m:
        return f"```python\n{m.group(1).strip()}\n```"
    built = _code_answer(question)
    return built or answer


def _word_limit(answer, question):
    q = str(question)
    m = re.search(r"\b(?:in|within|under|max(?:imum)? of?)\s+(\d+)\s+words?\b",
                  q, re.I)
    n = int(m.group(1)) if m else None
    if n is None:
        w = re.search(r"\bin\s+(one|two|three|four|five)\s+words?\b", q, re.I)
        n = _WORD_NUM[w.group(1).lower()] if w else None
    if n is None:
        return answer
    words = str(answer).split()
    return " ".join(words[:n]).rstrip(".,;:") if len(words) > n else answer


def _one_line_list(answer, question):
    q = str(question or "")
    if not re.search(r"\b(comma[- ]separated|one line)\b", q, re.I):
        return answer
    em = re.search(r"(?:are|is|:)\s+([A-Z][\w ]+(?:,\s*[\w ]+)+"
                   r"(?:,?\s+and\s+[\w ]+)?)", str(answer))
    if not em:
        return answer
    items = [i.strip(" .") for i in
             re.split(r",\s*(?:and\s+)?|\s+and\s+", em.group(1))
             if i.strip(" .")]
    return ", ".join(items) if len(items) >= 2 else answer


def repair(answer, question, history=None):
    """Verify the answer against the requested format; repair, never invent."""
    text = str(answer or "")
    if not text.strip():
        return text
    text = _json_only(text, question)
    text = _code_only(text, question)
    text = _list_only(text, question)
    text = _one_line_list(text, question)
    text = _exactly_n_sentences(text, question)
    text = _word_limit(text, question)
    return text
