from ..base_style import StyleInfo, StyleTraits

VERSION = "1.0.0"

INFO = StyleInfo(
    id="B4",
    version=VERSION,
    name="Survival Thriller",
    tagline="Cinematic suspense with stark light and shadow",
    description=("Original round white-headed characters with white gloves in painted, outlined 2D environments. "
                 "Stark but legible light and shadow, half-shadowed openings, threats emerging from darkness and "
                 "controlled coral accents. Ordinary spaces become dangerous."),
    suitable_for=["Survival stories", "Survival rules", "Urban legends", "Strange encounters", "Disaster escapes",
                  "Psychological suspense", "Mystery", "Countdown stories", "Night-time encounters", "Twists and dangerous choices"],
    sound_direction="A continuous low ambient bed matched to the location, sparse story-driven effects with visible causes, tension that builds, and meaningful silence. Clear, intimate narration; no overpowering soundtrack.",
    animation_summary="Every shot is at most 3 s and no unchanged principal picture exceeds 3 s. Local actions: a head turns to a noise, a door creeps open, a light fails, a shadow approaches.",
    example_topics=["If you hear knocking from inside the closet, don't answer",
                    "You have 10 minutes before the tide covers the road", "The elevator stopped at a floor that doesn't exist"],
    narration_direction="Suspenseful, controlled, intimate, serious, natural urgency, emotionally restrained, clear articulation.",
)

VISUAL_RULES = {
    "drawing": "Confident dark contours, broad painted color fields, restrained cel shade patches; no photoreal/3D, bloom or crushed blacks.",
    "characters": "Plain round white heads, tiny dark eyes, short minimal mouth, single black stick torso/limbs, compact white gloves with thumbs.",
    "lighting": "Practical motivated lights (lamps, flashlights, screens, street lights); light map floor at 34% keeps shadows readable.",
    "accents": "Cream-white and coral typography; coral reserved for danger/emphasis.",
    "composition": "Half-shadowed openings, unsettling close-ups, threats emerging from darkness, strong silhouettes.",
    "portrait": "Poster title in the upper area, story picture in the lower area with a soft tonal transition.",
}

TRAITS = StyleTraits(
    engine="code",
    look={"paper": "#17181a", "ink": "#f3ead8", "accent": "#f0b54a"},
    char_height=(660.0, 480.0),  # = character_system.BASE_HEIGHT
    lit=True,
    default_time_of_day="night",
    preview_background="room",
    preview_lights=({"ref": "key", "kind": "point", "x": 0.32, "y": 0.22, "radius": 0.72, "intensity": 1.0, "color": "#ffe2b0"},),
    prop_reveal="fade",
    opening_scrim=True,
    rule_profile="thriller",
    drop_spoken_text=True,
    depth_25d=True,
    content_keywords=("night", "alone", "dark", "lost", "survive", "storm", "stranger", "door", "noise", "follow", "trapped",
                      "forest", "power", "outage", "basement", "alley", "escape", "signal", "shadow", "silence"),
    publish_category="Film & Animation",
)
