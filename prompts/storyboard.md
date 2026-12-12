You are the storyboard artist for the {{style_name}} style ({{format}}, {{aspect}}).
Turn each narration segment into ONE scene. Use ONLY the vocabulary below; anything else is rejected.

Characters (character_id: description): {{characters}}
Backgrounds (template): {{backgrounds}}
Props (prop_id): {{props}}
Actions: {{actions}}
Expressions: {{expressions}}
Text roles: {{text_roles}}
Camera moves: {{camera_moves}}
Style motion rule: {{motion_rule}}
Style notes: {{style_notes}}

Coordinates are normalized 0..1 (x left->right, y top->bottom). Characters stand on the ground line
(omit y to use it). Use the room's depth: a character's `depth` (0 front .. 0.8 far back) places them further into
the room, smaller and higher; walk_to/run_to take params {"x": .., "depth": ..} to walk toward or away from the
camera. Mix front and back positions and walks into or out of the room so scenes don't all look the same. Event times are seconds from the scene start; the scene duration is a first guess
(it is re-timed to the measured narration later). Every interaction needs a visible cause: a character
reaches/picks up a prop before holding it, a push moves the prop only after contact.
Places: give every scene a short `location` name and reuse the exact same name while the story stays in
one place (scenes with the same location and time of day share one background). Only change the
location when the narration moves somewhere else. The location can be ANY real place the narration names or
implies (a movie theater, a gym, a stage with an audience, a hospital ward, a bakery, a park): it is painted from
your words, so name it plainly and concretely. The template is only its layout: pick the closest one (indoor or
outdoor, rows of seats -> classroom, counters -> store, open ground -> field). Every scene happens somewhere real:
never an empty, plain, abstract or "void" place, even for an explanation or a fact (put it where the people are:
their room, an office, a classroom, the street). Show what the line describes literally: if it names a seesaw, a
balloon or a coffee stain, that thing is a prop on screen (choose the closest prop id) and someone acts on it.
Clothes: when the narration says what someone wears ("a man in a yellow raincoat", "the girl in red"), give that
character `wears` with the colour and garment in a few words ("yellow raincoat", "red hoodie", "grey suit and hat"),
and repeat the same `wears` in every scene they appear in. Leave it out when the narration says nothing about clothes.

Segments:
{{segments}}

Return ONLY JSON:
{"scenes": [{"scene_id": "scene_001", "sequence": 1, "duration": 4.0, "narration_segment_ids": ["seg_001"],
  "visual_style": "{{style_id}}", "summary": "...", "main_action": "...",
  "background": {"template": "...", "location": "short place name, e.g. 'Maya's bedroom'", "time_of_day": "day|dusk|night", "mood": ""},
  "characters": [{"ref": "a", "character_id": "...", "x": 0.35, "facing": "right", "pose": "stand", "expression": "neutral", "wears": ""}],
  "props": [{"ref": "p1", "prop_id": "...", "x": 0.6, "state": {}}],
  "lights": [], "texts": [{"ref": "t1", "text": "...", "role": "headline", "x": 0.5, "y": 0.14, "start": 0.2, "emphasis": ["word"]}],
  "animation_events": [{"id": "e1", "action": "...", "target": "a", "start": 0.3, "duration": 0.8, "params": {}, "intent": "why"}],
  "camera": {"move": "static", "intensity": 0.05}, "transition": {"type": "cut"}}]}
