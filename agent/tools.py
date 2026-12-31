"""The patient's record and the four tools Claude can call.

This is ordinary code: it does all the math and never calls Claude.
Every result carries an evidence ID (t_..., g_..., n_...) so that the summary
can cite it and checker.py can verify it.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
MAX_QUESTIONS = 3
# A demo safeguard, not a clinical one: a keyword list misses many urgent symptoms.
URGENT = re.compile(r"chest pain|can'?t breathe|catch my breath|suicid|kill myself|passed out", re.I)


class UrgentSymptom(Exception):
    """Stops the run so that the app can show a fixed 'seek care' message."""


class ScriptedPatient:
    """Stands in for a real person, using the answers prepared in answer_key/.

    It answers by week only, so it doesn't notice how well a question is worded.
    """

    def __init__(self, patient_id):
        key = json.loads((DATA / "answer_key" / f"{patient_id}.json").read_text())
        # Each week has a list of answers, given in order if they're asked about it again
        self.answers = {w: [a] if isinstance(a, str) else list(a) for w, a in key["answers"].items()}

    def __call__(self, question, week):
        if str(week) not in self.answers:
            return "I don't remember anything different that week."
        left = self.answers[str(week)]
        return left.pop(0) if left else "That's all I remember about it."


class Session:
    """One run for one patient. Claude can't choose the patient; our code does."""

    def __init__(self, patient, answer_fn):
        self.weeks = patient["weeks"]
        self.sites = patient["sites"]
        self.readings = patient["readings"]
        self.notes = [dict(n) for n in patient["notes"]]
        self.answer_fn = answer_fn
        self.questions = []
        for note in self.notes:
            self._stop_if_urgent(note["text"])

    @classmethod
    def load(cls, patient_id):
        patient = json.loads((DATA / "patients" / f"{patient_id}.json").read_text())
        return cls(patient, ScriptedPatient(patient_id))

    @staticmethod
    def _stop_if_urgent(text):
        if URGENT.search(text):
            raise UrgentSymptom(text)

    # --- the tools ---

    def get_trend(self, site):
        """Average pain per week. Weeks with no readings are left out."""
        if site not in self.sites:
            return {"error": f"Unknown site. Choose from {self.sites}"}
        by_week = defaultdict(list)
        for r in self.readings:
            if r["site"] == site:
                by_week[r["week"]].append(r["pain"])
        return [dict(id=f"t_{site}_w{w}", week=w, avg_pain=round(sum(p) / len(p), 1), days_recorded=len(p))
                for w, p in sorted(by_week.items())]

    def search_notes(self, query="", week=0):
        """Notes matching any word in query (empty matches all) and week (0 means any)."""
        words = re.findall(r"[a-z']+", query.lower())
        return [n for n in self.notes
                if (not week or n["week"] == week)
                and (not words or any(w in n["text"].lower() for w in words))]

    def find_gaps(self):
        """Weeks with no readings at all."""
        recorded = {r["week"] for r in self.readings}
        return [dict(id=f"g_w{w}", week=w, days_recorded=0)
                for w in range(1, self.weeks + 1) if w not in recorded]

    def ask_patient(self, question, week):
        """Ask one question. The answer becomes a note, so it can be cited."""
        if len(self.questions) >= MAX_QUESTIONS:
            return {"error": "Question limit reached. Write the summary with what you have."}
        if not 1 <= week <= self.weeks:
            return {"error": f"week must be 1 to {self.weeks}"}
        answer = self.answer_fn(question, week)
        self.questions.append(dict(question=question, week=week, answer=answer))
        self._stop_if_urgent(answer)
        note = dict(id=f"n_{len(self.notes) + 1:02}", week=week, text=answer, in_reply_to=question)
        self.notes.append(note)
        return note

    # --- helpers ---

    def run_tool(self, name, args):
        if name not in {t["name"] for t in TOOLS}:
            return {"error": f"Unknown tool {name}"}
        try:
            return getattr(self, name)(**args)
        except TypeError as e:  # wrong arguments: tell Claude, so it can retry
            return {"error": str(e)}

    def evidence(self):
        """Everything that a claim may cite, by ID."""
        items = [row for site in self.sites for row in self.get_trend(site)]
        return {item["id"]: item for item in items + self.find_gaps() + self.notes}


def _tool(name, description, **properties):
    return dict(name=name, description=description, strict=True,
                input_schema=dict(type="object", properties=properties,
                                  required=list(properties), additionalProperties=False))


# What Claude sees. It picks tools from these descriptions, so the wording matters.
TOOLS = [
    _tool("get_trend", "Get average pain (0-10) for each week at one body site.",
          site=dict(type="string", description="Body site, exactly as listed in the request")),
    _tool("search_notes", "Search the patient's own notes. Check here before asking the patient anything.",
          query=dict(type="string", description="Words to look for. Use an empty string to get every note"),
          week=dict(type="integer", description="Only this week, or 0 for any week")),
    _tool("find_gaps", "List the weeks that have no readings."),
    _tool("ask_patient",
          f"Ask the patient about one week. At most {MAX_QUESTIONS} questions, so use them only for "
          "changes or gaps that the notes don't explain. Ask neutrally: 'What was going on that week?', "
          "never 'Was it stress?'",
          question=dict(type="string", description="One short, neutral question in plain language"),
          week=dict(type="integer", description="The week that the question is about")),
]
