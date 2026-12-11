"""B4 expressions: restrained, readable at phone size; minimal black face on a white head."""
from ...animation.state import FaceState

EXPRESSIONS: dict[str, FaceState] = {
    "neutral": FaceState(mouth_curve=0.0, mouth_width=0.7),
    "happy": FaceState(eye_open=0.9, mouth_curve=0.6, mouth_width=0.9, happy_eyes=0.5),
    "sad": FaceState(eye_open=0.8, pupil_dy=0.3, brow_l=-14, brow_r=-14, brow_y=0.1, mouth_curve=-0.5, mouth_width=0.7),
    "angry": FaceState(eye_open=0.85, brow_l=20, brow_r=20, brow_y=-0.15, mouth_curve=-0.4, mouth_width=0.8),
    "afraid": FaceState(eye_open=1.25, eye_scale=1.05, brow_l=-18, brow_r=-18, brow_y=0.35, mouth_curve=-0.3, mouth_open=0.35, mouth_width=0.55),
    "surprised": FaceState(eye_open=1.3, eye_scale=1.08, brow_y=0.5, mouth_curve=0.0, mouth_open=0.5, mouth_width=0.45),
    "confused": FaceState(eye_open=1.0, pupil_dx=0.3, brow_l=-12, brow_r=10, brow_y=0.15, mouth_curve=-0.1, mouth_width=0.6, mouth_skew=0.4),
    "determined": FaceState(eye_open=0.85, brow_l=14, brow_r=14, brow_y=-0.1, mouth_curve=0.05, mouth_width=0.8),
    "curious": FaceState(eye_open=1.1, pupil_dx=0.4, brow_l=-4, brow_r=8, brow_y=0.25, mouth_curve=0.1, mouth_width=0.5),
    "exhausted": FaceState(eye_open=0.4, pupil_dy=0.3, brow_l=-10, brow_r=-10, mouth_curve=-0.2, mouth_open=0.15, mouth_width=0.7),
    "embarrassed": FaceState(eye_open=0.8, pupil_dx=-0.4, pupil_dy=0.3, brow_l=-10, brow_r=-10, mouth_curve=0.15, mouth_width=0.55, mouth_skew=0.3),
    "worried": FaceState(eye_open=1.05, brow_l=-16, brow_r=-16, brow_y=0.2, mouth_curve=-0.25, mouth_width=0.6),
    "relieved": FaceState(eye_open=0.6, happy_eyes=0.25, brow_l=-8, brow_r=-8, brow_y=0.1, mouth_curve=0.4, mouth_width=0.7),
    "smug": FaceState(eye_open=0.65, pupil_dx=0.3, brow_l=6, brow_r=-8, mouth_curve=0.35, mouth_width=0.7, mouth_skew=0.5),
    "shocked": FaceState(eye_open=1.35, eye_scale=1.1, brow_y=0.6, mouth_curve=-0.2, mouth_open=0.7, mouth_width=0.6),
}
