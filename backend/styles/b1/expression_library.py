"""B1 expressions: deliberately exaggerated so they read at phone size, and clearly distinct."""
from ...animation.state import FaceState

EXPRESSIONS: dict[str, FaceState] = {
    "neutral": FaceState(mouth_curve=0.15, mouth_width=0.8),
    "happy": FaceState(eye_open=0.9, brow_y=0.25, mouth_curve=1.0, mouth_open=0.45, mouth_width=1.25, happy_eyes=0.85),
    "sad": FaceState(eye_open=0.75, pupil_dy=0.35, brow_l=-24, brow_r=-24, brow_y=0.15, mouth_curve=-0.9, mouth_width=0.9, extras=("tears",)),
    "angry": FaceState(eye_open=0.8, brow_l=30, brow_r=30, brow_y=-0.3, mouth_curve=-0.7, mouth_open=0.45, mouth_width=1.15, extras=("anger",)),
    "afraid": FaceState(eye_open=1.4, eye_scale=1.1, brow_l=-28, brow_r=-28, brow_y=0.55, mouth_curve=-0.6, mouth_open=0.7, mouth_width=0.85, mouth_skew=0.25, extras=("sweat",)),
    "surprised": FaceState(eye_open=1.5, eye_scale=1.15, brow_y=0.85, mouth_curve=0.0, mouth_open=1.0, mouth_width=0.6, extras=("shock_lines",)),
    "confused": FaceState(eye_open=1.0, pupil_dx=0.3, brow_l=-20, brow_r=18, brow_y=0.25, mouth_curve=-0.2, mouth_width=0.8, mouth_skew=0.6, extras=("question",)),
    "determined": FaceState(eye_open=0.85, brow_l=22, brow_r=22, brow_y=-0.15, mouth_curve=0.25, mouth_width=1.1, mouth_skew=-0.2),
    "curious": FaceState(eye_open=1.2, pupil_dx=0.45, pupil_dy=-0.2, brow_l=-6, brow_r=14, brow_y=0.45, mouth_curve=0.35, mouth_open=0.2, mouth_width=0.6),
    "exhausted": FaceState(eye_open=0.35, pupil_dy=0.4, brow_l=-16, brow_r=-16, brow_y=-0.1, mouth_curve=-0.35, mouth_open=0.25, mouth_width=0.9, extras=("sweat",)),
    "embarrassed": FaceState(eye_open=0.8, pupil_dx=-0.45, pupil_dy=0.3, brow_l=-18, brow_r=-18, brow_y=0.25, mouth_curve=0.3, mouth_width=0.7, mouth_skew=0.4, extras=("blush", "sweat")),
    "worried": FaceState(eye_open=1.1, brow_l=-26, brow_r=-26, brow_y=0.35, mouth_curve=-0.45, mouth_width=0.75, mouth_skew=0.2),
    "relieved": FaceState(eye_open=0.55, happy_eyes=0.35, brow_l=-12, brow_r=-12, brow_y=0.2, mouth_curve=0.75, mouth_open=0.15, mouth_width=1.0),
    "smug": FaceState(eye_open=0.6, pupil_dx=0.3, brow_l=8, brow_r=-14, brow_y=0.1, mouth_curve=0.6, mouth_width=0.9, mouth_skew=0.7),
    "shocked": FaceState(eye_open=1.55, eye_scale=1.2, brow_y=1.0, mouth_curve=-0.3, mouth_open=1.0, mouth_width=0.9, extras=("shock_lines", "sweat")),
}
