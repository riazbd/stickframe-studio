from ..base_style import StyleInfo, StyleTraits

VERSION = "1.0.0"

INFO = StyleInfo(
    id="B9",
    version=VERSION,
    name="Whiteboard Animation",
    tagline="One pen draws the explanation live on a white canvas",
    description=("A white canvas where a single pen draws everything one stroke after another: round-headed stick "
                 "figures, simple objects, handwritten labels and arrows. Finished pieces are selected and dragged "
                 "into place like a live editor, and the drawing builds one coherent explanation per canvas."),
    suitable_for=["Explainers", "How things work", "Cause and effect", "Step-by-step processes", "Comparisons",
                  "Habits and psychology", "Money and work", "Study and science basics"],
    sound_direction=("Light, playful tiptoeing background music (original, procedural); clear narration; only "
                     "restrained short taps and clicks for meaningful edits. No scratchy pencil bed."),
    animation_summary=("A single pen grows every path along its real direction with pen lifts and pauses; nothing "
                       "is drawn at the same time. Editor drags (select, move, land, release) place finished parts. "
                       "Clean cuts between canvases; the film ends on its completed white canvas."),
    example_topics=["Why compound interest snowballs", "How a habit loop works", "What actually happens when you sleep"],
    narration_direction="Calm, clear, friendly teacher; short sentences that match what the pen is drawing.",
)

VISUAL_RULES = {
    "background": "Plain white canvas. No grid, texture, vignette or colour wash.",
    "line": "Fine black pen (about 0.7% of figure height), organic irregular paths with visible tapered pen ends; ink never boils.",
    "characters": "Round-headed stick figures with dot eyes, small brows and a one-line mouth; single-line body and limbs.",
    "props": "Outline-only objects drawn path by path; red only for the one thing that matters, gray for secondary notes.",
    "lettering": "Single-stroke hand printing from the pen alphabet, written letter by letter in reading order.",
    "drawing": "One global pen per canvas: finish a path, lift, travel, start the next. No two paths grow together.",
    "editing": "Select -> drag -> land -> release on a finished owner; selection box, handles and cursor only during the operation.",
    "captions": "Gray handwritten single static line, no panel, outline, shadow or word pop.",
    "cuts": "Clean cuts between canvases; no camera moves; the ending is the finished canvas (no fade to black).",
}

TRAITS = StyleTraits(
    engine="code",
    weather=False,  # a whiteboard has no sky
    look={"paper": "#ffffff", "ink": "#1b1b1b", "accent": "#d23a2e"},
    char_height=(600.0, 580.0),  # long: the figure filled under half the board, leaving its top bare
    lit=False,
    default_time_of_day="day",
    preview_background="board",
    prop_reveal="pop",
    rule_profile="whiteboard",
    content_keywords=("how", "why", "works", "explain", "process", "step", "system", "money", "habit", "brain",
                      "science", "learn", "compare", "cause", "simple", "plan", "work", "study"),
    publish_category="Education",
    extra_actions=("drag",),
    fixed_camera=True,  # whiteboard: one canvas, clean cuts; a close-up used to cut every second label off half way
    shorts_text_top=0.12,  # the canvas never zooms, so labels may sit above an object near the top of the board
    canvas_continuation=True,
)
