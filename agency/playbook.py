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
   Good: "Your brain just logged it. One play." Numbers and specific details beat vague words.
6. LENGTH: 120-145 spoken words in total (50-60 seconds). Fewer than 105 words is a failure. Cut filler, not substance.
7. End so the last line flows naturally back into the first line (loop), OR end on a sharp twist. Never a long goodbye.
8. CTA: at most 5 words, tied to the topic (e.g. "Follow for part two." / "Comment your answer."). Never "like and subscribe".
9. Write 11-16 segments of 6-14 words each. Every segment is a new shot, so short segments = a faster, more visual video.
10. Must be TRUE or clearly framed as a story/rule-game. No fake statistics, no medical/financial advice, no real private people.
"""

# Direction for StickFrame's AI storyboard (what the viewer SEES). Built from the visual judge's findings.
STORYBOARD_RULES = """\
VERTICAL SHORT VISUAL RULES (viewers watch on a phone):
1. Show literally what each line says: if the narration names an object or action, that prop/action is on screen, big.
2. A new shot every line: change background, camera (zoom_in / push_in for close-ups), prop or character action.
   Never keep the same room and pose for more than one segment.
3. Scene 1 is the hook: one large, clear subject (prop scaled up 2-3x or a camera zoom on it) that matches the first line.
4. Props that matter are scaled up (scale 1.8-3.0) and placed near the frame centre; tiny props on the floor are invisible.
5. On-screen text: at most 4 words per scene, a keyword or number, never the full narration sentence (captions already show it).
6. Only use characters and props that the narration mentions. No unexplained figures, shadows or objects.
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
RETIRED_STYLES = {"B9"}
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
    # Owner (2026-12-12): "why always whiteboard and a single canvas paper... is this video?" The whiteboard style
    # showed a nearly empty page most of the time (a long video rejected 3.82 for it). Money now uses the drawn
    # style with places, props and colour.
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
RESEARCH_REGION = "US"
BACKLOG_TARGET = 6          # finished videos waiting to go out
MAX_PRODUCE_PER_TICK = 1    # one render per hourly tick keeps the server light
MAX_PRODUCE_PER_DAY = 6     # good videos per day
MAX_ATTEMPTS_PER_DAY = 48   # owner (2026-12-12): no limit of our own. Only a runaway guard: the free-model router already
                            # moves to the next free model or stops when a free quota is spent
CAP_COUNTS_FROM = 1796992000  # VPS go-live (2026-12-11 12:26 UTC): earlier rows were PC test runs
LIMITS_RESET_AT = 1797020216  # owner asked to reset the daily limits (2026-12-11 20:17 UTC): earlier attempts don't count
MIN_SAMPLE_PER_NICHE = 12   # published videos before a niche can be judged

# ---------------------------------------------------------------- long videos
# Plan item 4: long-form builds watch time and gives a Shorts viewer somewhere to go next. Two a week, made on the
# listed UTC weekdays, published at their own slot (17:00 UTC = 12:00 ET) so they never take a Short's slot.
LONG = {
    "weekdays_utc": [2, 5],      # Wednesday and Saturday
    "slot_utc": "17:00",
    "ask_min_s": 600, "ask_max_s": 760,   # with the grow passes this lands at about 8-10 minutes (8+ allows mid-roll ads)
    "min_words": 1000,           # under ~7 minutes it is too short for a long video; the best draft is still used
    "attempts_per_day": 3,
    "gap_days": 2.5,             # a good long video in this window means the next one isn't due yet
}

LONG_RULES = """\
LONG VIDEO RULES (an 8-10 minute horizontal YouTube video; follow all):
1. Hook in the first 10 seconds: the most surprising claim or a "you" situation, then promise what the viewer will
   know by the end. Never introduce yourself or the channel.
2. Structure: 6-8 chapters. Each chapter makes one sub-point with its own mini story or concrete example, and they
   build to one payoff. End each chapter on a question the next chapter answers, so the viewer stays.
3. "text" is exactly what the narrator SAYS out loud, like a friend explaining over coffee: concrete, uses "you".
   It NEVER describes the screen or camera ("appears", "shows", "on screen", "zooms"). Visuals go ONLY in "visual".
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
5. On-screen text: at most 6 words per scene, a keyword or number, never the narration sentence.
6. Only characters and props the narration mentions. No unexplained figures or objects.
7. Every scene has at least two visible actions (gesture, reaction, prop reveal/move, camera move).
"""
