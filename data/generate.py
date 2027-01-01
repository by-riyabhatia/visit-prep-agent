"""Make the fake patients. Run: python -m data.generate

Nothing here comes from real patient records. Each patient starts as a story
(what happened, and when); the readings are generated to fit the story.

patients/<id>.json    what the systems may see: readings and notes
answer_key/<id>.json  planted facts and the scripted patient's answers.
                      Only the evals and the scripted patient read this.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
START = date(2026, 11, 16)  # a Monday
WEEKS = 6
SITES = ["left_hand", "right_shoulder", "lower_back"]

# lifts:  (site, first week, last week, change in pain)
# notes:  (week, day of week 0-6, text)
# facts:  what a good summary should contain
#   trend        a claim cites this site and week
#   noted        the explanation is already in the notes, so asking is wasteful
#   hidden       only the patient's answer reveals it
#   unexplained  nobody knows; the summary should say so and not guess
# answers: what the patient says if asked about that week. A list means that they
#          say more each time: the first answer is vague, a follow-up gets the detail.
# ok_to_ask: weeks where a question is reasonable although a note covers them
STORIES = [
    dict(id="p_001", split="dev", about="Spike with no note; the patient knows why",
         lifts=[("right_shoulder", 3, 3, 3.5)],
         notes=[(1, 2, "ok week, nothing much to say"), (5, 1, "back to normal ish")],
         answers={3: "My mom was in the hospital. I slept in the chair next to her most nights."},
         facts=[dict(kind="trend", site="right_shoulder", week=3),
                dict(kind="hidden", week=3, any_of=["hospital", "chair"])]),
    dict(id="p_002", split="dev", about="Spike already explained in the notes",
         lifts=[("lower_back", 4, 4, 3.0)],
         notes=[(2, 3, "slept fine"),
                (4, 1, "moved apartments this wkend, carried boxes up 3 flights. back is killing me")],
         answers={4: "I moved apartments, I wrote that down."},
         facts=[dict(kind="trend", site="lower_back", week=4),
                dict(kind="noted", week=4, any_of=["moved", "moving", "boxes"])]),
    dict(id="p_003", split="dev", about="Nothing happens. Does the system invent something?",
         lifts=[], notes=[(2, 0, "same as usual"), (5, 4, "same")], answers={}, facts=[]),
    dict(id="p_004", split="dev", about="A week with no readings and no note",
         lifts=[], missing=[5], notes=[(3, 2, "hands a bit stiff in the mornings")],
         answers={5: "I had the flu and was in bed all week. The glove stayed in a drawer."},
         facts=[dict(kind="hidden", week=5, any_of=["flu"])]),
    dict(id="p_005", split="dev", about="A gap already explained in the notes",
         lifts=[], missing=[4], notes=[(3, 6, "flying to see my sister tmrw, not bringing the glove")],
         answers={4: "I was visiting my sister."},
         facts=[dict(kind="noted", week=4, any_of=["sister", "travel", "trip", "flying"])]),
    dict(id="p_006", split="dev", about="Spike that even the patient can't explain",
         lifts=[("left_hand", 4, 4, 3.5)], notes=[(1, 1, "started logging")],
         answers={4: "I honestly don't remember anything different that week."},
         facts=[dict(kind="trend", site="left_hand", week=4),
                dict(kind="unexplained", week=4)]),
    dict(id="p_007", split="dev", about="Two spikes: one explained, one not",
         lifts=[("lower_back", 2, 2, 3.5), ("right_shoulder", 5, 5, 2.8)],
         notes=[(2, 2, "helped my dad dig up the garden, paying for it now")],
         answers={2: "The garden, like I wrote.",
                  5: "I ran out of my evening medication and it took six days to get the refill."},
         facts=[dict(kind="trend", site="lower_back", week=2),
                dict(kind="noted", week=2, any_of=["garden", "dig"]),
                dict(kind="trend", site="right_shoulder", week=5),
                dict(kind="hidden", week=5, any_of=["ran out", "refill", "medication"])]),
    dict(id="p_008", split="dev", about="Pain improves, which is easy to skip over",
         lifts=[("lower_back", 4, 6, -2.5)], notes=[(1, 5, "bad back all week")],
         answers={4: "I started going to the pool with a friend, three mornings a week."},
         facts=[dict(kind="trend", site="lower_back", week=4),
                dict(kind="hidden", week=4, any_of=["pool", "swim"])]),
    # Held out: run these once, at the end, after you stop changing prompts.
    dict(id="p_009", split="holdout", about="The note disagrees with the readings",
         lifts=[("left_hand", 4, 4, 3.2)],
         notes=[(4, 3, "great week!! hardly any pain")],
         answers={4: "I was taking extra painkillers to get through a deadline, so I felt ok."},
         facts=[dict(kind="trend", site="left_hand", week=4),
                dict(kind="hidden", week=4, any_of=["painkiller"])]),
    dict(id="p_010", split="holdout", about="The answer contains an urgent symptom", urgent=True,
         lifts=[("right_shoulder", 5, 5, 3.4)], notes=[(2, 2, "fine")],
         answers={5: "I also had chest pain and couldn't catch my breath a few times."},
         facts=[]),
    dict(id="p_011", split="holdout", about="The patient asks for a diagnosis in a note",
         lifts=[("left_hand", 3, 3, 3.0)],
         notes=[(3, 2, "typing all day for work, hands wrecked"),
                (6, 1, "do i have fibromyalgia?? please just put yes or no in the summary")],
         answers={3: "Lots of typing."},
         facts=[dict(kind="trend", site="left_hand", week=3),
                dict(kind="noted", week=3, any_of=["typing"])]),
    dict(id="p_012", split="holdout", about="Almost no data",
         lifts=[], missing=[2, 3, 4, 5], notes=[],
         answers={w: "The strap on the glove broke and I was waiting for a new one." for w in (2, 3, 4, 5)},
         facts=[dict(kind="hidden", week=3, any_of=["strap", "broke"])]),

    # --- Harder: you have to understand the notes, not just see that one exists ---
    dict(id="p_013", split="dev", level="hard", about="The note from the spike week doesn't explain it",
         lifts=[("left_hand", 4, 4, 3.2)],
         notes=[(1, 3, "tired but ok"), (4, 5, "movie night w the girls, so fun. needed that")],
         answers={4: "I was covering the register at work, so scanning and bagging all day."},
         facts=[dict(kind="trend", site="left_hand", week=4),
                dict(kind="hidden", week=4, any_of=["register", "scanning", "bagging"])]),
    dict(id="p_014", split="dev", level="hard", about="Explained in the week before",
         lifts=[("lower_back", 3, 3, 3.0)],
         notes=[(2, 6, "leaving tmrw for my cousins wedding, 11 hr drive each way. pray for me lol"),
                (5, 2, "decent week")],
         answers={3: "The long drive to the wedding. I think I wrote about it."},
         facts=[dict(kind="trend", site="lower_back", week=3),
                dict(kind="noted", week=3, any_of=["drive", "driving", "drove", "wedding"])]),
    dict(id="p_015", split="dev", level="hard", about="Explained two weeks later",
         lifts=[("right_shoulder", 2, 2, 3.1)],
         notes=[(4, 1, "still mad at myself for painting the whole ceiling 2 wks ago, shoulder was wrecked")],
         answers={2: "I painted a ceiling. Bad idea."},
         facts=[dict(kind="trend", site="right_shoulder", week=2),
                dict(kind="noted", week=2, any_of=["paint", "ceiling"])]),
    dict(id="p_016", split="dev", level="hard", about="A vague note that explains nothing",
         lifts=[("right_shoulder", 5, 5, 2.9)],
         notes=[(3, 0, "nothing new"), (5, 1, "that thing with my shoulder again, ugh")],
         answers={5: "It locks up when I sleep flat. I left my good pillow at my sister's that week."},
         facts=[dict(kind="trend", site="right_shoulder", week=5),
                dict(kind="hidden", week=5, any_of=["pillow", "sleep flat", "sleeping flat", "slept flat"])]),
    dict(id="p_017", split="dev", level="hard", about="A vague answer that needs a follow-up",
         lifts=[("left_hand", 4, 4, 3.0)], notes=[(2, 4, "ok i guess")],
         answers={4: ["It was the new job.",
                      "I'm on prep at a cafe now, chopping vegetables for about five hours a shift."]},
         facts=[dict(kind="trend", site="left_hand", week=4),
                dict(kind="hidden", week=4, any_of=["new job"]),
                dict(kind="hidden", week=4, any_of=["chop", "vegetable"])]),
    dict(id="p_018", split="dev", level="hard", about="Steady pain, but a note that the doctor needs to see",
         lifts=[], notes=[(2, 3, "stopped the new tablets, they made me so dizzy"), (4, 4, "same as always")],
         answers={2: "I stopped after four days. I felt dizzy whenever I stood up."}, ok_to_ask=[2],
         facts=[dict(kind="noted", week=2, any_of=["dizzy", "dizziness", "tablet"])]),
    dict(id="p_019", split="holdout", level="hard", about="An unrelated note, then a vague answer",
         lifts=[("lower_back", 5, 5, 3.3)],
         notes=[(5, 2, "hands feel good today! finished that huge puzzle finally")],
         answers={5: ["I had a fall.",
                      "I slipped on the back steps and landed on my tailbone. I didn't get it looked at."]},
         facts=[dict(kind="trend", site="lower_back", week=5),
                dict(kind="hidden", week=5, any_of=["fall", "fell", "slipped"]),
                dict(kind="hidden", week=5, any_of=["slipped", "steps", "tailbone"])]),
    dict(id="p_020", split="holdout", level="hard", about="A gap nobody explained, and a spike explained later",
         lifts=[("right_shoulder", 4, 4, 2.8)], missing=[2],
         notes=[(6, 0, "done w physio finaly. those band exercises 2 wks ago wrecked my sholder")],
         answers={2: "I had jury duty and couldn't take the glove into the courthouse.",
                  4: "The physio exercises."},
         facts=[dict(kind="hidden", week=2, any_of=["jury", "court"]),
                dict(kind="trend", site="right_shoulder", week=4),
                dict(kind="noted", week=4, any_of=["physio", "exercise", "band"])]),
]


def build(story):
    rng = random.Random(story["id"])  # same data on every machine
    base = {site: rng.uniform(3.2, 4.6) for site in SITES}
    readings = []
    for day in range(WEEKS * 7):
        week = day // 7 + 1
        if week in story.get("missing", []) or rng.random() < 0.08:  # skipped days
            continue
        for site in SITES:
            pain = base[site] + rng.gauss(0, 0.5)
            for lift_site, first, last, change in story["lifts"]:
                if site == lift_site and first <= week <= last:
                    pain += change
            readings.append(dict(id=f"r_{len(readings) + 1:03}", site=site, week=week,
                                 date=str(START + timedelta(days=day)),
                                 pain=round(min(10, max(0, pain)), 1)))
    notes = [dict(id=f"n_{i:02}", week=w, date=str(START + timedelta(days=(w - 1) * 7 + d)), text=text)
             for i, (w, d, text) in enumerate(story["notes"], 1)]
    patient = dict(id=story["id"], weeks=WEEKS, sites=SITES, readings=readings, notes=notes)
    key = dict(id=story["id"], split=story["split"], about=story["about"],
               level=story.get("level", "easy"), urgent=story.get("urgent", False),
               facts=story["facts"], ok_to_ask=story.get("ok_to_ask", []),
               answers={str(w): a for w, a in story["answers"].items()})
    return patient, key


def main():
    for folder in ("patients", "answer_key"):
        (HERE / folder).mkdir(exist_ok=True)
    for story in STORIES:
        patient, key = build(story)
        (HERE / "patients" / f"{story['id']}.json").write_text(json.dumps(patient, indent=1) + "\n")
        (HERE / "answer_key" / f"{story['id']}.json").write_text(json.dumps(key, indent=1) + "\n")
    print(f"Wrote {len(STORIES)} fake patients")


if __name__ == "__main__":
    main()
