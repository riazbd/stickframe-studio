from ..base_style import StyleInfo, StyleTraits

VERSION = "2.0.0"

INFO = StyleInfo(
    id="CARTOON",
    version=VERSION,
    name="Cartoon",
    tagline="One cartoon engine: the story decides the look",
    description=("Cartoon people with clothes, hair and expressive faces in painted places that change with the story. "
                 "There is no fixed style: each scene's mood, time of day and weather choose its colours, light, weather, "
                 "place sounds and music, so a sunny explainer comes out bright and warm, a scary night comes out dark "
                 "and tense, and one video can move between the two."),
    suitable_for=["Explainers", "Stories", "Psychology", "Science", "Money", "What-if scenarios", "Survival stories",
                  "Mystery", "Everyday moments", "Suspense", "Funny hypotheticals"],
    sound_direction=("Place sounds matched to where and when each scene is (birds by day, crickets at night, rain on "
                     "the window), story-driven effects with visible causes, and music that follows the story's tone "
                     "and always sits under the voice."),
    animation_summary=("Characters act the narration: they walk, turn, gesture, react and touch props; faces follow the "
                       "words. A shot changes or something visibly moves at least every 3 s; never a still with a slow zoom."),
    example_topics=["Why your brain loves unfinished tasks", "If you hear knocking from inside the closet, don't answer",
                    "How a small saving snowballs", "The elevator stopped at a floor that doesn't exist"],
    narration_direction="Natural and engaging; warm for explainers, controlled and intimate for suspense.",
)

VISUAL_RULES = {
    "drawing": "Confident dark contours, broad painted colour fields, restrained cel shade patches; no photoreal/3D.",
    "look": "Chosen per scene from mood, time of day and weather: bright warm colours by day, muted cool colours with "
            "motivated lights at night or in tense moments; weather (sun, rain, storm, snow, fog, wind) drawn over it.",
    "characters": "One cast of cartoon people about six and a half heads tall, dressed fresh for every video.",
    "lighting": "Practical motivated lights (lamps, flashlights, screens, street lights); shadows never crushed to black.",
    "composition": "One clear idea per shot, strong silhouettes, faces and text kept out of the caption band.",
    "portrait": "Title in the upper area, story picture below, captions in the reserved lower band.",
}

TRAITS = StyleTraits(
    engine="code",
    look={"paper": "#fdfdfc", "ink": "#1f2330", "accent": "#e2574c"},
    char_height=(660.0, 480.0),  # = character_system.BASE_HEIGHT
    lit=True,
    default_time_of_day="day",
    preview_background="room",
    preview_lights=({"ref": "key", "kind": "point", "x": 0.32, "y": 0.22, "radius": 0.72, "intensity": 1.0, "color": "#ffe2b0"},),
    prop_reveal="fade",
    opening_scrim=True,
    rule_profile="auto",
    drop_spoken_text=True,
    depth_25d=True,
    content_keywords=("habit", "brain", "money", "learn", "why", "how", "tip", "simple", "everyday", "phone", "sleep", "focus",
                      "idea", "friend", "work", "school", "time", "mistake", "secret", "small", "night", "alone", "dark",
                      "lost", "survive", "storm", "stranger", "door", "noise", "follow", "trapped", "forest", "escape",
                      "shadow", "silence"),
    publish_category="Film & Animation",
)
