"""Checks each claim against the evidence it cites. Plain code, no Claude.

It catches made-up sources, wrong numbers, wrong weeks and diagnosis or advice
language. It does NOT understand meaning: "rose from 7 to 4" would pass, and so
would numbers written as words. Judging meaning is a job for a person or a grader.
"""
import re

# "week 3", or a list or range after the plural: "weeks 2-4", "weeks 1, 2 and 5"
WEEK_REF = re.compile(r"\bweek\s+(\d+)|\bweeks\s+(\d+(?:(?:\s*(?:,|-|–|to|through|and|or|&))+\s*\d+(?!\.?\d))*)", re.I)
SCALE = re.compile(r"\s*(?:/\s*10\b|out of 10\b)|\b0\s*(?:-|–|to)\s*10\b", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)?")
OFF_LIMITS = re.compile(r"fibromyalgia|diagnos\w*|\bshould\b|\brecommend\w*|\badvis\w*", re.I)


def check_claim(claim, evidence):
    """Return a list of problems. An empty list means that the claim passes."""
    text, ids = claim["text"], claim["evidence_ids"]
    if not ids:
        return ["cites no evidence"]
    missing = [i for i in ids if i not in evidence]
    if missing:
        return [f"cites unknown evidence {missing}"]

    problems = []
    cited = [evidence[i] for i in ids]
    note_text = " ".join(e["text"] for e in cited if "text" in e)

    if claim["kind"] == "patient_report" and not note_text:
        problems.append("a patient_report must cite a note")
    if claim["kind"] == "trend" and all("text" in e for e in cited):
        problems.append("a trend must cite a trend or gap")

    covered = {e["week"] for e in cited}
    for match in WEEK_REF.finditer(text):
        wrong = {int(n) for n in NUMBER.findall(match[1] or match[2])} - covered
        if wrong:
            problems.append(f"mentions week {sorted(wrong)} without citing evidence from it")

    trends = [e for e in cited if "avg_pain" in e]
    allowed = [e["avg_pain"] for e in trends]
    # A difference counts only within one body site: "t_left_hand_w3" -> "t_left_hand"
    allowed += [round(abs(a["avg_pain"] - b["avg_pain"]), 1) for a in trends for b in trends
                if a["id"].rsplit("_w", 1)[0] == b["id"].rsplit("_w", 1)[0]]
    allowed += [e["days_recorded"] for e in cited if "days_recorded" in e]
    allowed += [float(n) for n in NUMBER.findall(note_text)]
    for n in NUMBER.findall(SCALE.sub("", WEEK_REF.sub("", text))):
        # "about 7" is fine for 7.2, but a stated decimal must match exactly
        ok = any(float(n) == a or ("." not in n and abs(float(n) - a) <= 0.5) for a in allowed)
        if not ok:
            problems.append(f"the number {n} isn't in the cited evidence")

    for match in OFF_LIMITS.finditer(text):
        # Allowed only when repeating the patient's own words, e.g. a question for the doctor
        if match[0].lower() not in note_text.lower():
            problems.append(f"diagnosis or advice language: '{match[0]}'")
    return problems


def check(claims, evidence):
    """Split claims into (passed, failed). Each failed claim lists its problems."""
    passed, failed = [], []
    for claim in claims:
        problems = check_claim(claim, evidence)
        if problems:
            failed.append({**claim, "problems": problems})
        else:
            passed.append(claim)
    return passed, failed
