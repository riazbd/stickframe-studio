from ..base_style import StyleInfo, StyleTraits

VERSION = "1.0.0"

INFO = StyleInfo(
    id="B1",
    version=VERSION,
    name="Minimal Line Art",
    tagline="Hand-drawn visual explanations on warm paper",
    description=("Near-white warm paper with an extremely faint grid, thin lively black ink, expressive original "
                 "stick figures, carefully chosen marker-colored props and large hand-lettered scene text. "
                 "Ideas are built step by step through semantic reveals and purposeful local acting."),
    suitable_for=["What-if scenarios", "Explainers", "Science", "Psychology", "Personal growth",
                  "Workplace stories", "Everyday observations", "Funny hypotheticals", "Visual metaphors"],
    sound_direction="Light, gentle background music; clear friendly narration; restrained story-related taps, paper and reveal sounds always below the voice.",
    animation_summary="Draw-on reveals, expression changes on the narration, character-prop interaction and purposeful movement. Picture progresses at least every 2.5 s; never a still with a slow zoom.",
    example_topics=["What if you could hear other people's thoughts?", "Why your brain loves unfinished tasks",
                    "What if sleep was optional?"],
    narration_direction="Clear, friendly, conversational, engaging, natural pacing, warm explanatory delivery.",
)

VISUAL_RULES = {
    "background": "Warm paper #FDFDFC, faint 0.05-width grid at 3.6% opacity; bottom caption band solid paper; no visible grain.",
    "line": "Thin black ink (~0.58% of figure height) with gentle pressure taper and line boil every 1/8 s.",
    "characters": "Slender, ~4.3 heads tall, paper-filled round head, single-line torso/limbs, small oval hands/feet.",
    "props": "Recognizable hand-drawn objects with off-register marker fills; limited warm accents.",
    "composition": "One dominant idea per shot, generous negative space, text and faces kept out of the caption band.",
    "portrait": "Native 9:16: headline in the upper third, action in the middle, captions in the reserved lower band.",
}

TRAITS = StyleTraits(
    engine="code",
    look={"paper": "#fdfdfc", "ink": "#1f2330", "accent": "#e2574c"},
    char_height=(600.0, 540.0),  # long: a 16:9 room dwarfed the figure
    lit=False,
    default_time_of_day="day",
    preview_background="blank",
    prop_reveal="pop",
    rule_profile="explainer",
    content_keywords=("habit", "brain", "money", "learn", "why", "how", "tip", "simple", "everyday", "phone", "sleep", "focus",
                      "idea", "friend", "work", "school", "time", "mistake", "secret", "small"),
    publish_category="Education",
)
