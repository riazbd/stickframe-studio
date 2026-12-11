"""B9 expressions: readable with dot eyes, two short brows and a one-line mouth (no tears, sweat or effects)."""
from ...animation.state import FaceState

EXPRESSIONS: dict[str, FaceState] = {
    "neutral": FaceState(mouth_curve=0.25, mouth_width=0.8),
    "happy": FaceState(eye_open=0.9, brow_y=0.2, mouth_curve=1.0, mouth_open=0.3, mouth_width=1.15, happy_eyes=0.8),
    "sad": FaceState(eye_open=0.8, pupil_dy=0.3, brow_l=-22, brow_r=-22, brow_y=0.15, mouth_curve=-0.85, mouth_width=0.85),
    "angry": FaceState(eye_open=0.85, brow_l=28, brow_r=28, brow_y=-0.3, mouth_curve=-0.6, mouth_width=1.0),
    "afraid": FaceState(eye_open=1.3, brow_l=-26, brow_r=-26, brow_y=0.5, mouth_curve=-0.5, mouth_open=0.55, mouth_width=0.75),
    "surprised": FaceState(eye_open=1.4, brow_y=0.8, mouth_curve=0.0, mouth_open=0.9, mouth_width=0.55),
    "confused": FaceState(pupil_dx=0.3, brow_l=-18, brow_r=16, brow_y=0.25, mouth_curve=-0.15, mouth_width=0.75, mouth_skew=0.6),
    "determined": FaceState(eye_open=0.85, brow_l=20, brow_r=20, brow_y=-0.15, mouth_curve=0.2, mouth_width=1.0, mouth_skew=-0.2),
    "curious": FaceState(eye_open=1.15, pupil_dx=0.4, brow_l=-6, brow_r=14, brow_y=0.4, mouth_curve=0.35, mouth_width=0.6),
    "exhausted": FaceState(eye_open=0.3, brow_l=-14, brow_r=-14, brow_y=-0.1, mouth_curve=-0.3, mouth_width=0.85),
    "embarrassed": FaceState(eye_open=0.8, pupil_dx=-0.4, brow_l=-16, brow_r=-16, brow_y=0.25, mouth_curve=0.25, mouth_width=0.65, mouth_skew=0.4),
    "worried": FaceState(eye_open=1.05, brow_l=-24, brow_r=-24, brow_y=0.3, mouth_curve=-0.4, mouth_width=0.7, mouth_skew=0.2),
    "relieved": FaceState(eye_open=0.55, happy_eyes=0.4, brow_l=-10, brow_r=-10, brow_y=0.2, mouth_curve=0.7, mouth_width=0.95),
    "smug": FaceState(eye_open=0.6, pupil_dx=0.3, brow_l=8, brow_r=-12, brow_y=0.1, mouth_curve=0.6, mouth_width=0.85, mouth_skew=0.7),
    "shocked": FaceState(eye_open=1.5, brow_y=0.95, mouth_curve=-0.3, mouth_open=1.0, mouth_width=0.8),
}
