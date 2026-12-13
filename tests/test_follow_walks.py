from backend.storyboard.builder import follow_walks, lead_x_at


def _screen(x, fx, z):
    half = 0.5 / z
    cx = min(max(fx, half), 1 - half)
    return 0.5 + (x - cx) * z


def test_a_close_shot_after_a_walk_frames_where_the_lead_now_stands():
    sc = {"duration": 7.0, "camera": {"move": "push_in", "intensity": 0.25},
          "characters": [{"ref": "a", "x": 0.3, "facing": "right", "visible": True}], "props": [],
          "animation_events": [{"action": "walk_to", "target": "a", "start": 0.2, "duration": 1.5, "params": {"x": 0.6}}],
          "shots": [{"start": 0.0, "focus_x": 0.5, "zoom": 1.0, "label": "wide"},
                    {"start": 5.0, "focus_x": 0.3, "zoom": 1.6, "label": "close"}]}
    assert lead_x_at(sc, "a", 5.0) == 0.6
    follow_walks(sc)
    sh = sc["shots"][1]
    sx = _screen(0.6, sh["focus_x"], sh["zoom"])
    assert 0.5 + (sx - 0.5) * 1.25 <= 0.87
