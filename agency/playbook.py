"""What the agency knows about short-form growth, and the niches it starts testing.

The playbook is the agency's starting belief. The weekly review (strategist.review) adds measured lessons on top
of it; when the numbers disagree with the playbook, the numbers win.
"""
from __future__ import annotations

# Rules every script must follow. Injected into StickFrame's script prompt as creative instructions.
SHORTS_RULES = """\
VIRAL SHORT RULES (follow all):
1. Hook in the first 1.5 seconds. Open mid-action or on the most surprising claim; never introduce yourself or the topic.
   Good openers: a bold counter-intuitive statement, a "you" situation, a stakes line, or a question the viewer must answer.
2. One idea only. A viewer must be able to repeat the point in one sentence.
3. Open a curiosity loop in line 1 and close it only in the last 20% of the video. Tease the payoff mid-way.
4. Every segment gets a NEW picture (new scene, prop or action every 2-3 seconds), written ONLY in its "visual" field.
5. "text" is exactly what the narrator SAYS out loud to the viewer, like a friend telling a story: punchy, concrete,
   short sentences, uses "you". It NEVER describes the screen or camera: no "appears", "shows", "flashes", "fades",
   "glows", "zooms", "on screen", "in bold", no quoted UI labels. Bad: "A counter '1' appears on the heart icon."
   Good: "Your brain just logged it. One play." Concrete details beat vague words: what you see, hear and feel.
   Plain words, never poetry: no personified objects (a wallet does not breathe, hiss or eat), no image the viewer
   has to decode ("a glittering globe of coins"), and the place's weather or scenery only when the story uses it.
   Every sum you say must add up (60 days x $2 is $120, not $200): check each number before you write it.
   A number only when it is true. In a story, never stop for invented science, lore, statistics or a "most people
   assume" aside: the story check rejects scripts that break their own spell that way. Keep ONE point of view all
   the way through (all "you", or all about one named person), never both.
6. LENGTH: {{words}} spoken words in total ({{seconds}}). Fewer than {{floor}} words is a failure. Cut filler, not substance.
7. End so the last line flows naturally back into the first line (loop), OR end on a sharp twist. Never a long goodbye.
8. CTA: at most 5 words, tied to the topic (e.g. "Follow for part two." / "Comment your answer."). Never "like and subscribe".
9. Write {{segments}} segments of 6-14 words each. Every segment is a new shot, so short segments = a faster, more visual video.
10. Must be TRUE or clearly framed as a story/rule-game. No fake statistics, no medical/financial advice, no real private people.
"""

# Owner (2026-12-12): "video and shorts are too short ... Minutes". A Short can run up to 3 minutes on YouTube, so
# Shorts come in three lengths; the weights are the starting belief and the review moves them by measured retention.
SHORT_LENGTHS = [
    {"id": "quick", "min_s": 52, "max_s": 62, "words": "120-145", "seconds": "50-60 seconds", "floor": 105,
     "segments": "11-16", "weight": 0.45},
    {"id": "extended", "min_s": 78, "max_s": 95, "words": "185-225", "seconds": "75-95 seconds", "floor": 165,
     "segments": "15-22", "weight": 0.35},
    {"id": "story", "min_s": 110, "max_s": 140, "words": "265-330", "seconds": "about 2 minutes", "floor": 235,
     "segments": "20-28", "weight": 0.20},
]
SHORT_MAX_S = 175   # YouTube counts a vertical video up to 3 minutes as a Short; stay clear of the line


def shorts_rules(length: dict | None = None) -> str:
    L = length or SHORT_LENGTHS[0]
    out = SHORTS_RULES
    for k in ("words", "seconds", "floor", "segments"):
        out = out.replace("{{" + k + "}}", str(L[k]))
    return out


# More kinds of story (plan phase 6). One form per video, rotated so a niche never tells its stories the same way
# twice in a row. `niches` limits a form to the niches it suits (None = any).
STORY_FORMS = [
    {"id": "pov", "niches": None, "text": "Second-person POV: the viewer ('you') lives the moment step by step, in one real place."},
    {"id": "mystery", "niches": None, "text": "A small mystery: open on a strange event, drop two clues, reveal the cause at the end."},
    {"id": "two_people", "niches": ["psych", "money"], "text": "Two people talk it out: one of them gets it wrong, the other "
     "shows why, and the narrator carries the story around them."},
    {"id": "myth_truth", "niches": ["psych", "money"], "text": "Myth vs truth: start with what most people believe, show it "
     "happening, then flip it with what is really going on."},
    {"id": "countdown", "niches": ["psych", "money"], "text": "A countdown of three examples, each its own mini scene in its "
     "own place, the strongest last."},
    {"id": "what_if", "niches": ["psych", "money"], "text": "A 'what if' experiment: change one thing and follow it to its "
     "surprising end."},
    {"id": "day", "niches": ["psych", "money"], "text": "One ordinary day from morning to night, where the idea turns up "
     "at three moments in three places."},
    {"id": "before_after", "niches": ["psych", "money"], "text": "Before and after: the same person in the same situation, "
     "once without knowing the idea and once with it."},
    {"id": "rule_game", "niches": ["rules"], "text": "A rule-game: one strange rule, a character who tests it, escalation, "
     "and a twist that re-frames the rule."},
    {"id": "three_warnings", "niches": ["rules"], "text": "A night that escalates: three warnings, each stranger than the "
     "last, then the final twist."},
    {"id": "found_note", "niches": ["rules"], "text": "Built around something found: a note, a voicemail or a sign the "
     "character finds and has to obey."},
    {"id": "outside_view", "niches": ["rules"], "text": "Told from outside: what a neighbour, a delivery driver or a pet "
     "sees happening to someone else."},
]

# More places (plan phase 6): a suggested main setting per video, rotated, so the channel doesn't live in one living
# room. The idea can overrule it when the story needs another place.
SETTINGS = [
    "a city street in the rain at night", "a snowy cabin in the woods", "a beach at sunset", "a forest trail in autumn",
    "a busy diner", "a school hallway", "a supermarket aisle", "a subway train", "a park on a sunny afternoon",
    "a quiet desert road", "a farm at dawn", "a small apartment kitchen", "an office late in the evening",
    "a gas station at night", "a mountain lake", "a library", "a backyard in summer", "a bus stop in the snow",
    "a hospital waiting room", "a camping site by a campfire", "a rooftop at night", "a coffee shop", "a laundromat",
    "a train station platform",
]


# Direction for StickFrame's AI storyboard (what the viewer SEES). Built from the visual judge's findings.
STORYBOARD_RULES = """\
VERTICAL SHORT VISUAL RULES (viewers watch on a phone):
1. Show literally what each line says: if the narration names an object or action, that prop/action is on screen, big.
2. A new shot every line: change background, camera (zoom_in / push_in for close-ups), prop or character action.
   Never keep the same room and pose for more than one segment.
3. Scene 1 is the hook: the person reacting to the first line, framed close with a camera zoom.
4. Every place is a painted picture that already holds its doors, furniture, trees and cars: never add those as props.
   Props are real size (scale 1.0-1.4): a hand-sized thing goes in a hand, a bigger one on the floor beside the
   person, never two on one spot. If no prop in the list really is the thing the line names, use none and show the
   person's reaction instead: a box is not a napkin dispenser and a paper plane is not a napkin.
5. On-screen text only for a number or an amount ("3 AM", "$40"), at most 3 words. Captions already carry the words, so no keyword labels.
6. Only use characters and props that the narration mentions. No unexplained figures, shadows or objects.
   The story's person is in nearly every scene; a scene with nobody in it is rare.
8. Every place belongs to the story's world: name it with its setting ("the snowy cabin's kitchen", "the hallway of
   the log cabin", "the woods behind the cabin"), never a bare "the kitchen" or "the street" that could be anywhere.
9. A Short happens in two or three places, reusing the exact same location name; move only when the narration
   clearly goes somewhere else, never to a place for one scene and back.
7. Every scene has at least two visible actions (gesture, reaction, prop reveal/move, camera move).
"""

TITLE_RULES = """\
Title rules: under 50 characters, curiosity gap plus one searchable keyword, no ALL CAPS, no emojis spam,
the video must deliver what the title promises."""

PINNED_COMMENTS = {
    "default": "What would you have done? Tell me below.",
}

# Owner (2026-12-12): "We should not have any built style." Every video is made by the one cartoon engine, whose look
# follows the story (mood, time of day, weather). A niche chooses topics only; its old "style" field is kept for the
# database and history but no longer decides anything.
ENGINE = "CARTOON"
DEFAULT_STYLE = ENGINE

# Starting niche portfolio. The review kills losers and boosts winners. `queries` drive the trend research (YouTube search for what is getting views right now).
NICHES = [
    {"id": "psych", "name": "Psychology quirks", "style": ENGINE, "pillar": "Psychology",
     "audience": "curious adults 18-35", "topic": "surprising everyday psychology: why your brain does weird things",
     "direction": "Explain one real, well-known psychology effect through a relatable everyday moment. "
                  "Name the effect at the payoff. Make the viewer recognise themselves.",
     "keywords": ["psychology", "psychological", "brain", "mind", "effect", "bias", "habit", "memory", "think", "why you", "why we", "people who", "trick", "behavior", "behaviour", "personality", "mental", "fact"],
     "queries": ["psychology facts shorts", "why your brain does this", "psychology trick shorts"]},
    {"id": "rules", "name": "Survival rule stories", "style": ENGINE, "pillar": "Survival rules",
     "audience": "suspense and creepy-story fans 16-30", "topic": "eerie rule-based mini horror stories at night",
     "direction": "A second-person mini horror story built around one strange rule ('If X happens, never do Y'). "
                  "Escalate fast, end on a twist that re-frames the rule. Spooky, not gory.",
     "keywords": ["rule", "rules", "horror", "scary", "creepy", "night", "ghost", "haunted", "knock", "monster", "story", "stories", "never", "don't", "midnight", "survive", "survival", "dark", "spooky"],
     "queries": ["scary rules story shorts", "horror rules animation", "creepy story shorts animated"]},
    {"id": "money", "name": "Money explained simply", "style": ENGINE, "pillar": "Money basics",
     "audience": "young adults starting out", "topic": "money and economics ideas explained with drawings",
     "direction": "Explain one money/economics idea (inflation, compound growth, opportunity cost, scarcity, "
                  "how banks create money...) with a tiny story and a drawing. No investment advice, no products.",
     "keywords": ["money", "dollar", "bank", "inflation", "economy", "economics", "economic", "rich", "debt", "save", "saving", "invest", "price", "prices", "cost", "cash", "budget", "coin", "tax", "salary", "credit", "finance", "financial", "pay"],
     "queries": ["money explained shorts", "economics explained simply", "how money works shorts"]},
]

# Each niche is one named, numbered series, so a viewer who likes one video finds the next ("Rules of the Night #4").
# The CTA is the series' own follow line (at most 5 words, rule 8). `host` is the series' recurring lead: the same
# original figure (a character id of the cast) stars in every episode, so the channel has a face.
SERIES = {
    "psych": {"name": "Brain Glitches", "cta": "Follow for more brain glitches.", "host": "juno"},
    "rules": {"name": "Rules of the Night", "cta": "Follow for tomorrow night's rule.", "host": "rowan"},
    "money": {"name": "Money Made Simple", "cta": "Follow for more money basics.", "host": "ada"},
}

# Owner's decision (2026-12-11): English only; audience mainly the US, then UK and worldwide.
AUDIENCE_RULES = ("AUDIENCE: English only. Viewers are mainly in the United States (then the UK and worldwide). "
                  "Use American English spelling, US everyday settings, dollars, miles, US school/work/holiday references. "
                  "No Hindi or other languages, no region-specific slang from outside the US/UK.")
# Slots in UTC (December = EST, UTC-5): 8:00 ET, 11:00 ET, 15:00 ET (= 20:00 UK), 17:30 ET, 19:30 ET / 16:30 PT.
# Owner (2026-12-12): no limit of our own. YouTube's free API allowance is about 6 uploads a day per channel
# (1,600 of 10,000 units each), so 5 Short slots + the long-video slot fill it.
PUBLISH_SLOTS_UTC = ["13:00", "16:00", "20:00", "22:30", "00:30"]
# Plan phase 7: upload times chosen from the numbers. The weekly review drops a slot that scores clearly worse than
# the best once each has a fair sample, and tries an untested time from this list in its place.
SLOT_CANDIDATES_UTC = ["11:30", "12:00", "14:00", "15:00", "17:30", "18:30", "19:00", "21:00", "23:30", "01:30", "02:30"]
SLOT_SAMPLE = 4             # published Shorts at a time before it can be judged
SLOT_DROP_GAP = 1.5         # a slot this many score points behind the best is replaced
RESEARCH_REGION = "US"
BACKLOG_TARGET = 6          # finished videos waiting to go out
MAX_PRODUCE_PER_TICK = 1    # one render per hourly tick keeps the server light
MAX_PRODUCE_PER_DAY = 6     # good videos per day
MAX_ATTEMPTS_PER_DAY = 48   # owner (2026-12-12): no limit of our own. Only a runaway guard: the free-model router already
                            # moves to the next free model or stops when a free quota is spent
CAP_COUNTS_FROM = 1796992000  # VPS go-live (2026-12-11 12:26 UTC): earlier rows were PC test runs
LIMITS_RESET_AT = 1797149132  # owner: no limits, reset them (2026-12-11); window restarted 2026-12-13 08:05 UTC after 1.0.92-1.0.99 so the fixes get tried today
MIN_SAMPLE_PER_NICHE = 12   # published videos before a niche can be judged

# ---------------------------------------------------------------- long videos
# Long-form builds watch time and gives a Shorts viewer somewhere to go next. Made on the listed UTC weekdays,
# published at their own slot (17:00 UTC = 12:00 ET) so they never take a Short's slot.
LONG = {
    # Owner (2026-12-12): no limit of our own. One long video a day: with 5 Short slots it fills YouTube's allowance.
    "weekdays_utc": [0, 1, 2, 3, 4, 5, 6],
    "slot_utc": "17:00",
    "ask_min_s": 600, "ask_max_s": 760,   # written chapter by chapter, this lands at about 9-11 minutes (8+ allows mid-roll ads)
    "min_words": 1000,           # under ~7 minutes it is too short for a long video; the best draft is still used
    "attempts_per_day": 2,       # a long render takes the server for an hour or more
    "gap_days": 0.8,             # a good long video in this window means the next one isn't due yet
}

LONG_RULES = """\
LONG VIDEO RULES (an 8-10 minute horizontal YouTube video; follow all):
1. Hook in the first 10 seconds: the most surprising claim or a "you" situation, then promise what the viewer will
   know by the end. Never introduce yourself or the channel.
2. Structure: 6-8 chapters. Each chapter makes one sub-point with its own mini story or concrete example, and they
   build to one payoff. End each chapter on a question the next chapter answers, so the viewer stays.
3. "text" is exactly what the narrator SAYS out loud, like a friend explaining over coffee: concrete, uses "you".
   It NEVER describes the screen or camera ("appears", "shows", "on screen", "zooms"). Visuals go ONLY in "visual".
   Plain words, never poetry: no personified objects, no images the viewer has to decode, and every sum adds up.
4. LENGTH: 1300-1600 spoken words in total. Fewer than 1150 words is a failure.
5. Write 80-120 segments of 10-20 words each. Every segment is a new shot.
6. Close with a one-line recap and a CTA of at most 5 words tied to the series. Never "like and subscribe".
7. Must be TRUE or clearly framed as a story/rule-game. No fake statistics, no medical/financial advice, no real
   private people.
"""

LONG_STORYBOARD_RULES = """\
HORIZONTAL LONG VIDEO VISUAL RULES (16:9, watched on laptops and TVs as well as phones):
1. Show literally what each line says: an object or action the narration names is on screen, large and clear.
2. A new shot every line: change place, camera (push_in for close-ups), prop or action. Never the same room and pose
   for more than two segments.
3. Scene 1 is the hook: one large, clear subject that matches the first line.
4. Each chapter opens somewhere new (a new place or a fresh board), so the viewer feels the video move on.
5. On-screen text only for a number or an amount, at most 4 words. Captions carry the words, so no keyword labels.
6. Only characters and props the narration mentions. No unexplained figures or objects.
7. Every scene has at least two visible actions (gesture, reaction, prop reveal/move, camera move).
"""
