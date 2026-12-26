"""Explainable resume-to-drive match. Advisory only: it never changes eligibility.

score = 75% share of the drive's listed skills found + 25% TF-IDF cosine similarity on distinctive role terms.
"""

import io, math, re
from collections import Counter
from pypdf import PdfReader

aliases = [
    {"javascript", "js"},
    {"typescript", "ts"},
    {"postgresql", "postgres"},
    {"machine learning", "ml"},
    {"artificial intelligence", "ai"},
    {"node.js", "nodejs", "node"},
    {"react", "react.js", "reactjs"},
    {"scikit-learn", "sklearn"},
    {"data structures and algorithms", "dsa"},
    {"rest api", "rest apis", "restful apis"},
]
stop = set(
    "a an and are as at be build by for from has have in is it of on or our that the their this to "
    "we will with work you your team role using use used ship test tools product example synthetic "
    "candidate skills experience looking join good strong ability knowledge".split()
)


def resumeText(content):
    try:
        reader = PdfReader(io.BytesIO(content))
        text = ""
        for page in reader.pages[:12]:
            text += (page.extract_text() or "") + "\n"
            if len(text) > 30000:
                break
        return text[:30000].replace("\x00", "")
    except Exception:
        return ""


def words(text):
    return [w.rstrip(".-") for w in re.findall(r"[a-z][a-z0-9+#.\-]{2,}", text.lower())]


def has(skill, text):
    for group in aliases:
        if skill in group:
            options = group
            break
    else:
        options = {skill}
    return any(re.search(r"(?<![\w+#.])" + re.escape(o) + r"(?![\w+#])", text) for o in options)


def weights(descriptions):
    seen = Counter(w for d in descriptions for w in set(words(d)))
    total = len(descriptions)
    return lambda w: math.log((total + 1) / (seen[w] + 1)) + 1


def score(wanted, description, listed, resume, weigh):
    """Return {"score": 0-100, "reasons": [...]} or None when there is nothing to compare."""
    listed, resume = listed.lower(), resume.lower()
    if not (listed.strip() or resume.strip()):
        return None
    skills = []
    for item in re.split(r"[,;|\n]+", wanted or ""):
        item = " ".join(item.split())
        if item and item.lower() not in [s.lower() for s in skills]:
            skills.append(item)
    found, absent = [], []
    for skill in skills:
        low = skill.lower()
        places = []
        if has(low, listed):
            places.append("profile")
        # One-letter skills (C, R) are too ambiguous to trust in free resume text.
        if len(low) > 1 and has(low, resume):
            places.append("résumé")
        if places:
            found.append(f"{skill} ({' and '.join(places)})")
        else:
            absent.append(skill)
    terms = {w for w in words(description) if w not in stop}
    top = sorted(terms, key=lambda w: (-weigh(w), w))[:15]
    mine = set(words(listed + " " + resume))
    shared = [w for w in top if w in mine]
    source = Counter(w for w in words(description) if w in top)
    profile = Counter(w for w in words(listed + " " + resume) if w in top)

    def vector(counts):
        return [(1 + math.log(counts[w])) * weigh(w) if counts[w] else 0 for w in top]

    left, right = vector(source), vector(profile)
    norm = math.hypot(*left) * math.hypot(*right)
    textShare = sum(x * y for x, y in zip(left, right)) / norm if norm else 0
    if skills:
        value = 75 * len(found) / len(skills) + 25 * textShare
    elif shared:
        value = 100 * textShare
    else:
        return None
    reasons = []
    if skills:
        reasons.append(
            f"{len(found)} of {len(skills)} listed skills found"
            + (": " + ", ".join(found) if found else "")
        )
        if absent:
            reasons.append("Not found: " + ", ".join(absent))
    else:
        reasons.append("This drive lists no skills, so only the description is compared")
    if shared:
        reasons.append("Words shared with the role description: " + ", ".join(shared[:6]))
    if not resume.strip():
        reasons.append("No readable résumé text, so only your profile was used")
    return {"score": round(value), "reasons": reasons}
