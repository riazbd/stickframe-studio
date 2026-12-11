"""Drawing tools shared by more than one style. A style may import from here; a style never imports another style.

* pen.py          - strokes as hand-drawn paths and how they are inked (partial strokes, pen ends, pressure)
* pen_schedule.py - one pen across a whole canvas: serial stroke timing with pen lifts, pauses and blocked windows
* lettering.py    - single-stroke handwriting from the pen alphabet (data/pen_alphabet.json, Hershey-derived)
"""
