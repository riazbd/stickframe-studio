"""Illustrated film engine (redesign 2026-12-15, docs/VIDEO_PRODUCTION_STRATEGY_REDESIGN.md).

A video is a sequence of shots cut on the narration's beats. Each shot is either painted by the free painters (places,
objects, point-of-view, metaphors; never people) or drawn in code (screens, phones, clocks, kinetic text, comparisons),
moved by a camera and laid under captions, narration, music and sound effects.

Modules: shots (the menu and validation), beats (narration -> beats), planner (beats -> shots), look (palette),
paint (painted shots and their fallbacks), graphics (code-drawn shots), vision (semantic checks), editor (timeline and
render), qc (hard, temporal and semantic checks), pipeline (one call that makes a film).
"""
