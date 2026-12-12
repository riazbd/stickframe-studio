from ..base_style import StyleInfo, StyleTraits

VERSION = "1.0.0"

INFO = StyleInfo(
    id="B1",
    version=VERSION,
    name="Bright Cartoon Explainer",
    tagline="Friendly cartoon people explaining ideas in bright painted places",
    description=("Bright, friendly cartoon people with clothes, hair and expressive faces, in painted daytime places "
                 "that change scene by scene, with marker-coloured props and large hand-lettered scene text. Idea "
                 "scenes stay on clean warm paper. Ideas are built step by step through reveals and purposeful acting."),
    suitable_for=["What-if scenarios", "Explainers", "Science", "Psychology", "Personal growth",
                  "Workplace stories", "Everyday observations", "Funny hypotheticals", "Visual metaphors"],
    sound_direction="Light, gentle background music; clear friendly narration; restrained story-related taps, paper and reveal sounds always below the voice.",
    animation_summary="Draw-on reveals, expression changes on the narration, character-prop interaction and purposeful movement. Picture progresses at least every 2.5 s; never a still with a slow zoom.",
    example_topics=["What if you could hear other people's thoughts?", "Why your brain loves unfinished tasks",
                    "What if sleep was optional?"],
    narration_direction="Clear, friendly, conversational, engaging, natural pacing, warm explanatory delivery.",
)

VISUAL_RULES = {
    "background": "Painted bright daytime places for story scenes; warm paper #FDFDFC with a faint grid for idea scenes (blank).",
    "line": "Dark outline (~0.72% of figure height) round each body part; props in thin lively ink.",
    "characters": "Cartoon people about six heads tall: clothes, hair, almond eyes with irises, soft cel shading; dressed fresh per video.",
    "props": "Recognizable hand-drawn objects with off-register marker fills; limited warm accents.",
    "composition": "One dominant idea per shot, generous negative space, text and faces kept out of the caption band.",
    "portrait": "Native 9:16: headline in the upper third, action in the middle, captions in the reserved lower band.",
}

TRAITS = StyleTraits(
    engine="code",
    look={"paper": "#fdfdfc", "ink": "#1f2330", "accent": "#e2574c"},
    char_height=(600.0, 540.0),  # long: a 16:9 room dwarfed the figure
    depth_25d=True,
    lit=False,
    default_time_of_day="day",
    preview_background="blank",
    prop_reveal="pop",
    rule_profile="explainer",
    content_keywords=("habit", "brain", "money", "learn", "why", "how", "tip", "simple", "everyday", "phone", "sleep", "focus",
                      "idea", "friend", "work", "school", "time", "mistake", "secret", "small"),
    publish_category="Education",
)
