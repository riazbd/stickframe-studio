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
   Clock times: say as few as you can ("that evening", "an hour later"). Every time, gap and wait you name must
   agree with the ones before it (2:40 PM to a 7 PM meetup is over four hours, not three), with AM or PM clear.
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
# twice in a row. `niches` limits a form to the niches it suits (None = any): every form suits the ADHD series.
STORY_FORMS = [
    {"id": "pov", "niches": None, "text": "Second-person POV: the viewer ('you') lives the moment step by step, in one real place."},
    {"id": "mystery", "niches": None, "text": "A small everyday mystery: something is missing or strange, two real clues, and the "
     "cause turns out to be an ordinary moment at home or work (the keys were in the fridge)."},
    {"id": "two_people", "niches": None, "text": "Two people talk it out: one of them gets it wrong, the other "
     "shows why, and the narrator carries the story around them."},
    {"id": "myth_truth", "niches": None, "text": "Myth vs truth: start with what most people believe, show it "
     "happening, then flip it with what is really going on."},
    {"id": "countdown", "niches": None, "text": "A countdown of three examples, each its own mini scene in its "
     "own place, the strongest last."},
    {"id": "what_if", "niches": None, "text": "A 'what if' experiment: change one thing and follow it to its "
     "surprising end."},
    {"id": "day", "niches": None, "text": "One ordinary day from morning to night, where the idea turns up "
     "at three moments in three places."},
    {"id": "before_after", "niches": None, "text": "Before and after: the same person in the same situation, "
     "once without knowing the idea and once with it."},
    {"id": "outside_view", "niches": None, "text": "Told from outside: what a neighbour, a delivery driver or a pet "
     "sees happening to someone else."},
]

# More places (plan phase 6): a suggested main setting per video, rotated, so the channel doesn't live in one living
# room. The idea can overrule it when the story needs another place.
SETTINGS = [
    # ADHD Riot 2026-12-13: "The Doom-Pile Detour" was sent to "a supermarket aisle" and invented a hidden room behind
    # a shelf; "The Open Tab Trail" to a campsite. ADHD moments happen where people live, work and study, so the
    # suggested places are those, each one a place the painter and the scene plan know.
    "a messy bedroom late at night", "a home desk covered in sticky notes", "a small apartment kitchen",
    "a living room on a lazy Sunday", "an open-plan office", "an office meeting room", "a school classroom",
    "a school hallway between classes", "a supermarket aisle", "a city street in the morning rush",
    "a bus stop in the morning", "an apartment hallway by the front door", "a parking garage",
    "a bedroom at 3 AM", "a kitchen on a busy weekday morning", "an office late in the evening",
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

# Owner (2026-12-13): "our channel is ADHD Riot. So, why not everything on adhd? This make consistency, right?"
# Every video is about life with ADHD. Three series cover it; the review re-weights them and may open another ADHD angle.
CHANNEL = "ADHD Riot"
CHANNEL_TOPIC = "life with ADHD"
# Every ADHD brief carries this: the channel is relatable and kind, and never a doctor.
ADHD_CARE = ("Respectful and on the viewer's side: laugh with ADHD, never at it. Speak to everyone who recognises "
             "the moment ('anyone else do this?') and never tell a viewer they have ADHD: no diagnosis or self-test, "
             "no medication, dose or treatment advice, no cure claims, no invented statistics. A brain fact only when "
             "it is well established, said simply and without overclaiming. Owner: the channel also comforts real "
             "people with ADHD, so every video leaves them feeling understood, not broken or lazy. Real everyday moments "
             "people recognise, told plainly: no fantasy worlds, hidden rooms, magic or mystery quests. "
             # the channel's brand bible (2026-12-15): recognition, respect, usefulness
             "Show the moment before explaining it, so the viewer recognises their own day within 10 seconds. "
             "No pity and no 'ADHD is a superpower' cliché; hard parts are shown honestly. Every video leaves the "
             "viewer with something: a name for what they feel, an explanation, or one thing to try.")

NICHES = [
    {"id": "adhd_life", "name": "ADHD moments", "style": ENGINE, "pillar": "ADHD everyday life",
     "audience": "adults 18-35 with ADHD, and everyone who wonders whether they have it",
     "topic": "relatable everyday ADHD moments: time blindness, hyperfocus, forgotten things, open tabs, the doom pile",
     "direction": "Tell one relatable ADHD moment as a tiny story with one person in one real place, so the viewer "
                  "thinks 'that is literally me'. End on a funny or warm twist. " + ADHD_CARE,
     "keywords": ["adhd", "add", "time blindness", "hyperfocus", "procrastination", "forgot", "forgetful", "focus",
                  "distracted", "doom pile", "late", "chaos", "neurodivergent", "executive", "dopamine"],
     "queries": ["adhd shorts relatable", "adhd moments animation", "life with adhd shorts"]},
    {"id": "adhd_brain", "name": "ADHD brain explained", "style": ENGINE, "pillar": "Why the ADHD brain does that",
     "audience": "adults 18-35 with ADHD, the people around them, and everyone who wonders whether they have it",
     "topic": "why the ADHD brain does what it does (dopamine, interest-based focus, working memory, time blindness), "
              "explained simply",
     "direction": "Explain one well-known ADHD trait through an everyday moment, then the simple why behind it, so "
                  "the viewer understands themselves or someone they love. " + ADHD_CARE,
     "keywords": ["adhd", "brain", "dopamine", "why", "explained", "executive function", "working memory", "focus",
                  "neurodivergent", "attention", "motivation", "rejection sensitive"],
     "queries": ["adhd brain explained shorts", "why adhd shorts", "adhd explained animation"]},
    {"id": "adhd_hacks", "name": "ADHD tricks that help", "style": ENGINE, "pillar": "ADHD-friendly tricks",
     "audience": "adults 18-35 with ADHD, and everyone whose brain works a bit like that",
     "topic": "small practical tricks that help an ADHD brain with time, money, chores, focus and remembering things",
     "direction": "Show one small practical trick (body doubling, a visible timer, the two-minute start, a launch pad "
                  "by the door...) working in a tiny before-and-after story. Ideas, never rules or treatment. " + ADHD_CARE,
     "keywords": ["adhd", "tips", "hack", "hacks", "trick", "tricks", "help", "routine", "timer", "body doubling",
                  "money", "chores", "focus", "productivity", "organize"],
     "queries": ["adhd tips shorts", "adhd hacks that work", "adhd life hacks animation"]},
    {"id": "adhd_kind", "name": "You're not broken", "style": ENGINE, "pillar": "Comfort for people with ADHD",
     "audience": "adults 18-35 with ADHD who feel behind, lazy or misunderstood",
     "topic": "warm, encouraging ADHD stories: the guilt, the 'just try harder', and the strengths that come with it",
     "direction": "A warm story where someone with ADHD struggles with something everyone else finds easy, feels "
                  "the shame, then is understood or finds what they are good at. Comfort, never pity; real feelings, "
                  "no therapy or self-help promises. " + ADHD_CARE,
     "keywords": ["adhd", "not lazy", "not broken", "shame", "guilt", "struggle", "understood", "you are not alone",
                  "strength", "kind", "comfort", "neurodivergent", "feel"],
     "queries": ["adhd you are not lazy", "adhd encouragement shorts", "adhd feelings animation"]},
]

# Each niche is one named, numbered series, so a viewer who likes one video finds the next ("ADHD Moments #4").
# The CTA is the series' own follow line (at most 5 words, rule 8). `host` is the series' recurring lead: the same
# original figure (a character id of the cast) stars in every episode, so the channel has a face.
SERIES = {
    "adhd_life": {"name": "ADHD Moments", "cta": "Follow if this is you.", "host": "juno"},
    "adhd_brain": {"name": "ADHD Brain Explained", "cta": "Follow for more ADHD brain.", "host": "ada"},
    "adhd_hacks": {"name": "ADHD Tricks That Help", "cta": "Follow for tomorrow's trick.", "host": "rowan"},
    "adhd_kind": {"name": "You're Not Broken", "cta": "Follow, you're not alone.", "host": "mara"},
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
   Clock times: say as few as you can ("that evening", "an hour later"). Every time, gap and wait you name must
   agree with the ones before it, with AM or PM clear: check them all before you write the next chapter.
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
