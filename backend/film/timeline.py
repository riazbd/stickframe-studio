"""The film timeline: the one authoritative record of what happens when in a film (Phase C, owner 2026-12-16).

Every time in it is a whole number of ticks. One tick is one audio sample at 48 kHz, so a frame at 30 fps is exactly
1,600 ticks and no time is ever summed in floating point. Times reach the drawers and the mixer as `ticks / 48000`,
which gives the same float the old code used for every time it stored in whole milliseconds (all of cut 8's do).

Tracks (each a list of events with an id, a start and usually an end):

  narration    placed narration clips, their voice and performance setting
  words        every spoken word, with where its time came from (measured or estimate)
  beats        stretches of narration that one shot carries
  picture      shots: what is drawn, the camera, the effect, and the exact frames they cover
  captions     caption phrases, the words they hold and the exact frames they show on
  transitions  fades from and to black (cuts are the picture boundaries)
  actions      events inside a shot that picture and sound share: typed keys, phone pulses, clock changes, pose
               changes, character cues
  music        the music bed and its automation (level, ducking, fades)
  ambience     room tone
  foley        character sounds (cut 8 has none: its hum, exhale and blink cues are silent)
  sfx          sound effects, each anchored to the shot or action that makes it

The renderer and the mixer read only this (editor.render_timeline). editor.Timeline is now a working view rebuilt
from it, and editor.sound_plan is the mixer's plan derived from it, so there is one timing system, not three.

Saved files carry a SHA-256 of their content; load() refuses a damaged or partial file instead of rendering it.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = "stickframe.film-timeline"
VERSION = 1
TICKS_PER_SECOND = 48000            # = the mixer's sample rate (audio_io.SR)
FPS = 30
TICKS_PER_FRAME = TICKS_PER_SECOND // FPS
TRACKS = ("narration", "words", "beats", "picture", "captions", "transitions", "actions", "music", "ambience",
          "foley", "sfx")

# the edit's fixed numbers, in ticks (editor.FADE_IN, FADE_OUT; captions show 40 ms early and stay 100 ms)
FADE_IN_T = 14400
FADE_OUT_T = 43200
CAPTION_LEAD_T = 1920
CAPTION_HOLD_T = 4800

class TimelineError(ValueError):
    pass


def ticks(seconds: float) -> int:
    return int(round(float(seconds) * TICKS_PER_SECOND))


def seconds(t: int) -> float:
    return t / TICKS_PER_SECOND


def first_frame_at_or_after(t: int) -> int:
    return -(-t // TICKS_PER_FRAME)


def frame_start(i: int) -> int:
    return i * TICKS_PER_FRAME


@dataclass
class Event:
    id: str
    start: int
    end: int | None = None
    data: dict = field(default_factory=dict)
    anchor: dict | None = None          # {"track", "id", ...}: what this event's time is derived from

    def to_dict(self) -> dict:
        d = {"id": self.id, "start": self.start}
        if self.end is not None:
            d["end"] = self.end
        if self.anchor:
            d["anchor"] = self.anchor
        d["data"] = self.data
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Event":
        if not isinstance(d.get("start"), int) or (d.get("end") is not None and not isinstance(d["end"], int)):
            raise TimelineError(f"event {d.get('id')!r} has a time that is not a whole number of ticks")
        return cls(str(d["id"]), d["start"], d.get("end"), dict(d.get("data") or {}), d.get("anchor"))


@dataclass
class FilmTimeline:
    film: dict
    tracks: dict[str, list[Event]]
    mix: dict
    provenance: dict = field(default_factory=dict)

    @property
    def duration(self) -> int:
        return int(self.film["duration"])

    @property
    def frames(self) -> int:
        return int(self.film["frames"])

    def track(self, name: str) -> list[Event]:
        return self.tracks.get(name, [])

    def get(self, track: str, eid: str) -> Event:
        for e in self.track(track):
            if e.id == eid:
                return e
        raise KeyError(f"{track}:{eid}")

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "version": VERSION,
                "time_base": {"ticks_per_second": TICKS_PER_SECOND, "fps": FPS, "ticks_per_frame": TICKS_PER_FRAME,
                              "audio_sample_rate": TICKS_PER_SECOND},
                "film": self.film, "mix": self.mix, "provenance": self.provenance,
                "tracks": {k: [e.to_dict() for e in self.tracks.get(k, [])] for k in TRACKS}}


# ------------------------------------------------------------------ serialization
def canonical(d: dict) -> bytes:
    body = {k: v for k, v in d.items() if k != "checksum"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def dumps(tl: FilmTimeline) -> str:
    d = tl.to_dict()
    d["checksum"] = "sha256:" + hashlib.sha256(canonical(d)).hexdigest()
    return json.dumps(d, indent=1, sort_keys=True, ensure_ascii=False, allow_nan=False)


def loads(text: str) -> FilmTimeline:
    try:
        d = json.loads(text)
    except ValueError as e:
        raise TimelineError(f"the timeline file is not valid JSON ({e})") from e
    if d.get("schema") != SCHEMA or d.get("version") != VERSION:
        raise TimelineError(f"unknown timeline schema {d.get('schema')!r} version {d.get('version')!r}")
    tb = d.get("time_base") or {}
    if (tb.get("ticks_per_second"), tb.get("fps"), tb.get("ticks_per_frame")) != (TICKS_PER_SECOND, FPS, TICKS_PER_FRAME):
        raise TimelineError(f"unexpected time base {tb}")
    want = "sha256:" + hashlib.sha256(canonical(d)).hexdigest()
    if d.get("checksum") != want:
        raise TimelineError("the timeline file's checksum does not match its content (damaged or edited by hand)")
    tracks = {k: [Event.from_dict(e) for e in (d.get("tracks") or {}).get(k, [])] for k in TRACKS}
    return FilmTimeline(d["film"], tracks, d["mix"], d.get("provenance") or {})


def save(tl: FilmTimeline, path: Path) -> str:
    """Write atomically (a crash leaves the old file or the new one, never half of one). Returns the checksum."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = dumps(tl)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return json.loads(text)["checksum"]


def load(path: Path) -> FilmTimeline:
    return loads(Path(path).read_text(encoding="utf-8"))


def checksum(tl: FilmTimeline) -> str:
    return json.loads(dumps(tl))["checksum"]


# ------------------------------------------------------------------ building
def _legacy_frames(end_s: float) -> int:
    return int(round(end_s * FPS))       # editor.render_video's frame count, kept exactly


def _file_sha(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def build(view, fmt: str = "short", voices: dict | None = None, title: str = "", seed: int | None = None,
          music_profile: str = "tiptoe", music_seed: str = "film") -> FilmTimeline:
    """The timeline of an edit. `view` is an editor.Timeline after editor.prepare (shots with times, beats, words,
    placed clips, document tracks, caption cues). `voices`: segment id -> voice record (engine, model, style...)."""
    from . import figure, graphics as g
    from .editor import FADE_IN, FADE_OUT, SFX_NAME, shot_words

    end_s = float(view.end)
    end = ticks(end_s)
    n_frames = _legacy_frames(end_s)
    tracks: dict[str, list[Event]] = {k: [] for k in TRACKS}

    # narration and words
    word_ids: dict[int, str] = {}
    for c in view.clips:
        st = ticks(c["start"])
        tracks["narration"].append(Event(
            f"narr_{c['segment_id']}", st, st + ticks(c["duration"]),
            {"segment_id": c["segment_id"], "text": c.get("text", ""), "asset": str(c["path"]),
             "asset_sha256": _file_sha(c["path"]), "gain_db": 0.0, "voice": (voices or {}).get(c["segment_id"])}))
    for k, w in enumerate(view.words):
        wid = f"w{k + 1:04d}"
        word_ids[id(w)] = wid
        tracks["words"].append(Event(wid, ticks(w.start), ticks(w.end),
                                     {"text": w.text, "segment_id": getattr(w, "segment_id", None),
                                      "timing": getattr(w, "timing", None) or "estimate"},
                                     {"track": "narration", "id": f"narr_{getattr(w, 'segment_id', None)}"}))

    def wid_of(w) -> str:
        if id(w) in word_ids:
            return word_ids[id(w)]
        for e in tracks["words"]:          # a copy of the word (e.g. a beat built from a saved report)
            if e.data["text"] == w.text and e.start == ticks(w.start) and e.end == ticks(w.end):
                return e.id
        raise TimelineError(f"word {w.text!r} at {w.start} is not on the words track")

    for b in view.beats:
        tracks["beats"].append(Event(b.id, ticks(b.start), ticks(b.end),
                                     {"segment_id": b.segment_id, "text": b.text, "words": [wid_of(w) for w in b.words]}))

    # picture: the frames each shot covers, found exactly as the old frame loop chose them
    owner = []
    for i in range(n_frames):
        t = i / FPS
        s = next((s for s in view.shots if s.start <= t < s.end), view.shots[-1])
        owner.append(s.id)
    for k, s in enumerate(view.shots):
        frames = [i for i, o in enumerate(owner) if o == s.id]
        d = s.to_dict()
        d.pop("start")
        d.pop("end")
        hidden = s.type == "kinetic_text" or (s.kind == "paint" and not s.picture)
        tracks["picture"].append(Event(s.id, ticks(s.start), ticks(s.end), {
            "shot": d, "kind": s.kind, "first_frame": frames[0] if frames else None,
            "last_frame": frames[-1] if frames else None, "captions": "hidden" if hidden else "shown",
            "transition_in": "fade_from_black" if k == 0 else "cut", "camera": s.camera, "effect": s.effect}))
        # within-shot actions the picture and the sound share
        dur = s.end - s.start
        if s.type == "screen_doc":
            for j, (t, text, sel) in enumerate(view.tracks[s.id].keys):
                tracks["actions"].append(Event(f"{s.id}_doc{j:03d}", ticks(s.start + t), None,
                                               {"kind": "document", "text": text, "selected": sel},
                                               {"track": "picture", "id": s.id}))
            if s.effect == "lid_close":
                tracks["actions"].append(Event(f"{s.id}_lid", ticks(s.start + 0.38 * dur + max(0.4, 0.34 * dur) * 0.92),
                                               None, {"kind": "lid_shut"}, {"track": "picture", "id": s.id}))
        elif s.type == "phone_notify":
            for j, p in enumerate(g.phone_pulses(s, dur)):
                tracks["actions"].append(Event(f"{s.id}_pulse{j}", ticks(s.start + p), None, {"kind": "phone_pulse"},
                                               {"track": "picture", "id": s.id}))
        elif s.type == "clock":
            for j, t in enumerate(g.clock_ticks(s, dur)):
                tracks["actions"].append(Event(f"{s.id}_clock{j:02d}", ticks(s.start + t), None, {"kind": "clock_change"},
                                               {"track": "picture", "id": s.id}))
        elif s.type == "figure":
            ws = shot_words(view, s)
            tracks["actions"].append(Event(f"{s.id}_pose", ticks(s.start), None,
                                           {"kind": "pose", "pose": s.pose, "framing": s.frame},
                                           {"track": "picture", "id": s.id}))
            t_sw = figure._word_time(ws, s.switch) if s.pose2 else None
            if t_sw is not None:
                tracks["actions"].append(Event(f"{s.id}_pose2", ticks(s.start + t_sw), None,
                                               {"kind": "pose", "pose": s.pose2, "on_word": s.switch},
                                               {"track": "picture", "id": s.id}))
            if s.cue in ("hum", "exhale", "blink"):
                t_cue = figure._word_time(ws, "sigh") if s.cue == "exhale" else 0.0
                at = ticks(s.start + (t_cue or 0.0))
                tracks["actions"].append(Event(f"{s.id}_cue", at, None, {"kind": "character_cue", "cue": s.cue},
                                               {"track": "picture", "id": s.id}))
                tracks["foley"].append(Event(f"foley_{s.id}", at, None, {"cue": s.cue, "asset": None,
                                             "note": "silent: the film engine has no character Foley yet"},
                                             {"track": "actions", "id": f"{s.id}_cue"}))

    # captions: the frames each cue shows on, exactly as the old caption loop chose them (the first cue in range wins)
    shown_by: dict[int, list[int]] = {}
    for i in range(n_frames):
        t = i / FPS
        for k, c in enumerate(view.cues):
            if c.start - 0.04 <= t < c.end + 0.10:
                shown_by.setdefault(k, []).append(i)
                break
    for k, c in enumerate(view.cues):
        fr = shown_by.get(k, [])
        tracks["captions"].append(Event(f"cap_{k + 1:03d}", ticks(c.start), ticks(c.end), {
            "text": c.text, "words": [wid_of(w) for w in c.words], "first_frame": fr[0] if fr else None,
            "last_frame": fr[-1] if fr else None, "frames": len(fr), "style": "phrase_plate_v1"}))

    # fades, frame ranges as the old loop chose them
    fin = [i for i in range(n_frames) if i / FPS < FADE_IN]
    fout = [i for i in range(n_frames) if not (i / FPS < FADE_IN) and i / FPS > end_s - FADE_OUT]
    tracks["transitions"] = [
        Event("fade_in", 0, FADE_IN_T, {"kind": "fade_from_black", "curve": "smoothstep",
                                        "first_frame": fin[0] if fin else None, "last_frame": fin[-1] if fin else None}),
        Event("fade_out", end - FADE_OUT_T, end, {"kind": "fade_to_black", "curve": "smoothstep",
                                                  "first_frame": fout[0] if fout else None,
                                                  "last_frame": fout[-1] if fout else None})]

    # sound: the rules of the old sound plan, each effect anchored to what makes it
    sfx = tracks["sfx"]

    def add(name, at_s, db, dur=None, anchor=None):
        at = round(max(0.0, at_s), 3)
        sfx.append(Event(f"sfx_{len(sfx) + 1:03d}", ticks(at), None,
                         {"asset": name, "volume_db": db, **({"duration": ticks(dur)} if dur else {})}, anchor))

    for i, s in enumerate(view.shots):
        d = s.end - s.start
        if s.type == "screen_doc":
            last = -1.0
            for t, name in view.tracks[s.id].sounds:
                if t - last < 0.055:
                    continue
                last = t
                add(SFX_NAME.get(name, name) if name != "click" else "click", s.start + t, -27 if name == "click" else -22,
                    0.12, {"track": "picture", "id": s.id, "kind": "document_key"})
            if s.effect == "lid_close":
                add("thud_soft", s.start + 0.38 * d + max(0.4, 0.34 * d) * 0.92, -16, None,
                    {"track": "actions", "id": f"{s.id}_lid"})
        elif s.type == "phone_notify":
            for k, p in enumerate(g.phone_pulses(s, d)):
                add("phone_buzz", s.start + p, -20, 0.55, {"track": "actions", "id": f"{s.id}_pulse{k}"})
                if k == 0 and s.sfx == "chime":
                    add("chime", s.start + p + 0.05, -22, None, {"track": "actions", "id": f"{s.id}_pulse{k}"})
        elif s.type == "clock":
            for k, t in enumerate(g.clock_ticks(s, d)):
                add("clock_tick", s.start + t, -21, 0.2, {"track": "actions", "id": f"{s.id}_clock{k:02d}"})
        elif s.sfx in SFX_NAME and s.sfx not in ("buzz", "tick", "click", "blip", "chime", "thud"):
            add(SFX_NAME[s.sfx], s.start + 0.05, -22, None, {"track": "picture", "id": s.id, "kind": "shot_sfx"})
        if i > 0 and s.kind == "paint" and view.shots[i - 1].kind == "code":
            add("whoosh_small", s.start - 0.12, -30, None, {"track": "picture", "id": s.id, "kind": "cut_into"})

    tracks["music"] = [Event("music_bed", 0, end, {
        "profile": music_profile, "seed": music_seed, "volume_db": -19, "duck_db": -9, "fade_in": 72000, "fade_out": 120000,
        "automation": [{"param": "gain_db", "at": 0, "value": None, "note": "fades in from silence"},
                       {"param": "gain_db", "at": 72000, "value": -19},
                       {"param": "duck", "source": "narration", "depth_db": -9, "note": "sidechain under the voice"},
                       {"param": "gain_db", "at": end - 120000, "value": -19},
                       {"param": "gain_db", "at": end, "value": None, "note": "faded out"}]})]
    tracks["ambience"] = [Event("amb_room", 0, end, {
        "asset": "amb_room_night" if view.time_of_day != "day" else "amb_room_soft", "volume_db": -33,
        "fade_in": 28800, "fade_out": 28800, "duck": "half of the music's duck"})]

    film = {"title": title, "format": fmt, "width": view.W, "height": view.H, "time_of_day": view.time_of_day,
            "duration": end, "frames": n_frames, "seed": seed,
            "time_source": _time_source(tracks["words"])}
    mix = {"target_lufs": -14.0, "true_peak_db": -1.0, "buses": ["narration", "music", "ambience", "sfx"],
           "music_duck": "sidechain from narration", "limiter": "5 ms look-ahead"}
    return FilmTimeline(film, tracks, mix, {"builder": "film.timeline.build", "schema_version": VERSION})


def _time_source(words: list[Event]) -> str:
    kinds = {e.data.get("timing") for e in words}
    if kinds == {"measured"}:
        return "forced_alignment"
    return "estimate" if "measured" not in kinds else "mixed"


# ------------------------------------------------------------------ views for the drawers and the mixer
def shots(tl: FilmTimeline):
    from .shots import DocOp, Shot
    out = []
    for e in tl.track("picture"):
        d = copy.deepcopy(e.data["shot"])
        d["ops"] = [DocOp(**o) for o in d.get("ops") or []]
        out.append(Shot(**d, start=seconds(e.start), end=seconds(e.end)))
    return out


def view(tl: FilmTimeline):
    """An editor.Timeline rebuilt from the timeline, for the drawers and the checks. Its times are the timeline's."""
    from ..captions.engine import Cue, Word
    from . import editor
    from .beats import Beat
    words = []
    by_id = {}
    for e in tl.track("words"):
        w = Word(e.data["text"], seconds(e.start), seconds(e.end))
        w.segment_id = e.data.get("segment_id")    # type: ignore[attr-defined]
        w.timing = e.data.get("timing")            # type: ignore[attr-defined]
        words.append(w)
        by_id[e.id] = w
    beats = [Beat(e.id, e.data["segment_id"], e.data["text"], seconds(e.start), seconds(e.end),
                  [by_id[i] for i in e.data["words"]]) for e in tl.track("beats")]
    clips = [{"segment_id": e.data["segment_id"], "path": e.data["asset"], "start": seconds(e.start),
              "duration": seconds(e.end - e.start), "text": e.data.get("text", "")} for e in tl.track("narration")]
    v = editor.Timeline(shots=shots(tl), beats=beats, words=words, clips=clips, end=seconds(tl.duration),
                        W=tl.film["width"], H=tl.film["height"], time_of_day=tl.film["time_of_day"])
    editor.prepare(v, tl.film["format"])
    v.cues = [Cue(seconds(e.start), seconds(e.end), e.data["text"], [by_id[i] for i in e.data["words"]])
              for e in tl.track("captions")]
    return v


def frame_owner(tl: FilmTimeline) -> list[int]:
    """The picture event index for every frame."""
    out = [-1] * tl.frames
    for k, e in enumerate(tl.track("picture")):
        if e.data.get("first_frame") is None:
            continue
        for i in range(e.data["first_frame"], e.data["last_frame"] + 1):
            out[i] = k
    return out


def frame_caption(tl: FilmTimeline) -> list[int | None]:
    out: list[int | None] = [None] * tl.frames
    for k, e in enumerate(tl.track("captions")):
        if e.data.get("first_frame") is None:
            continue
        for i in range(e.data["first_frame"], e.data["last_frame"] + 1):
            out[i] = k
    return out


def mix_plan(tl: FilmTimeline) -> dict:
    """The mixer's plan, read only from the timeline (the same shape audio.mixer.render_mix has always taken)."""
    sfx = []
    for e in tl.track("sfx"):
        item = {"sfx": e.data["asset"], "at": seconds(e.start), "volume_db": e.data["volume_db"]}
        if e.data.get("duration"):
            item["duration"] = seconds(e.data["duration"])
        sfx.append(item)
    m = tl.track("music")[0].data if tl.track("music") else None
    a = tl.track("ambience")
    return {"duration": seconds(tl.duration),
            "narration": [{"path": e.data["asset"], "start": seconds(e.start), "volume_db": e.data.get("gain_db", 0.0)}
                          for e in tl.track("narration")],
            "music": ({"profile": m["profile"], "seed": m["seed"], "volume_db": m["volume_db"], "duck_db": m["duck_db"],
                       "fade_in": seconds(m["fade_in"]), "fade_out": seconds(m["fade_out"])} if m else {"enabled": False}),
            "ambience": [{"name": e.data["asset"], "start": seconds(e.start), "duration": seconds(e.end - e.start),
                          "volume_db": e.data["volume_db"]} for e in a],
            "sfx": sfx, "target_lufs": tl.mix["target_lufs"], "true_peak_db": tl.mix["true_peak_db"]}


# ------------------------------------------------------------------ checks
def validate(tl: FilmTimeline) -> list[str]:
    """Problems that must stop a render. An empty list means the timeline is consistent."""
    bad: list[str] = []
    end, n = tl.duration, tl.frames
    for name in TRACKS:
        for e in tl.track(name):
            if not isinstance(e.start, int) or e.start < 0 or e.start > end:
                bad.append(f"{name}:{e.id} starts outside the film")
            if e.end is not None and (e.end < e.start or e.end > end):
                bad.append(f"{name}:{e.id} ends before it starts or after the film")
    pic = tl.track("picture")
    if not pic:
        bad.append("no picture")
    else:
        if pic[0].start != 0 or pic[-1].end != end:
            bad.append("the picture does not cover the whole film")
        for a, b in zip(pic, pic[1:]):
            if a.end != b.start:
                bad.append(f"{'gap' if a.end < b.start else 'overlap'} between {a.id} and {b.id}")
        owner = frame_owner(tl)
        if -1 in owner:
            bad.append(f"frame {owner.index(-1)} has no shot")
        for e in pic:
            ff, lf = e.data.get("first_frame"), e.data.get("last_frame")
            if ff is None:
                bad.append(f"{e.id} covers no frame")
                continue
            if frame_start(ff) < e.start or frame_start(lf) >= e.end:
                bad.append(f"{e.id} frames {ff}-{lf} fall outside its time")
    words = {e.id: e for e in tl.track("words")}
    in_caps = [w for c in tl.track("captions") for w in c.data["words"]]
    missing = sorted(set(words) - set(in_caps))
    if missing:
        bad.append(f"{len(missing)} spoken words are in no caption (first {words[missing[0]].data['text']!r})")
    if len(in_caps) != len(set(in_caps)):
        bad.append("a word is in two captions")
    for c in tl.track("captions"):
        ws = [words[i] for i in c.data["words"] if i in words]
        if ws and (c.start > ws[0].start or c.end < ws[-1].end):
            bad.append(f"{c.id} does not cover its words")
    last = -1
    for c in tl.track("captions"):
        ff, lf = c.data.get("first_frame"), c.data.get("last_frame")
        if ff is None:
            continue
        if ff <= last:
            bad.append(f"{c.id} shows on a frame an earlier caption already holds")
        if lf - ff + 1 != c.data.get("frames") or lf >= n:
            bad.append(f"{c.id} frame range is inconsistent")
        last = lf
    narr = tl.track("narration")
    for a, b in zip(narr, narr[1:]):
        if a.end > b.start:
            bad.append(f"narration {a.id} overlaps {b.id}")
    narr_by = {e.id: e for e in narr}
    for w in words.values():
        c = narr_by.get((w.anchor or {}).get("id"))
        if c is None or w.start < c.start or w.end > c.end:
            bad.append(f"word {w.id} {w.data['text']!r} lies outside its narration clip")
    pic_by = {e.id: e for e in pic}
    acts = {e.id: e for e in tl.track("actions")}
    for e in tl.track("sfx"):
        a = e.anchor or {}
        if a.get("track") == "actions":
            if a.get("id") not in acts:
                bad.append(f"{e.id} is anchored to a missing action")
        elif a.get("track") == "picture":
            s = pic_by.get(a.get("id"))
            if s is None:
                bad.append(f"{e.id} is anchored to a missing shot")
            elif a.get("kind") != "cut_into" and not (s.start <= e.start < s.end):
                bad.append(f"{e.id} sounds outside its shot {s.id}")
    for e in tl.track("actions"):
        s = pic_by.get((e.anchor or {}).get("id"))
        if s is None or not (s.start <= e.start <= s.end):
            bad.append(f"action {e.id} lies outside its shot")
    if tl.frames != n or n <= 0:
        bad.append("no frames")
    return bad


def summary(tl: FilmTimeline) -> dict:
    return {"duration_s": seconds(tl.duration), "frames": tl.frames, "time_source": tl.film.get("time_source"),
            **{f"{k}_events": len(tl.track(k)) for k in TRACKS}}


def rebuild_differences(tl: FilmTimeline) -> list[str]:
    """Rebuild the working view from the timeline, build a timeline from that view again and compare. Any difference
    means the drawers or the sound rules would not do what the timeline says (for example a document track or a
    caption split that changed since the timeline was written). Empty when the two agree event for event."""
    again = build(view(tl), tl.film["format"], title=tl.film.get("title", ""), seed=tl.film.get("seed"),
                  music_profile=tl.track("music")[0].data["profile"] if tl.track("music") else "tiptoe",
                  music_seed=tl.track("music")[0].data["seed"] if tl.track("music") else "film")
    out = []
    for k in TRACKS:
        a = [e.to_dict() for e in tl.track(k)]
        b = [e.to_dict() for e in again.track(k)]
        if k == "narration":
            for x in a + b:
                x["data"].pop("voice", None)
        if a != b:
            n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            out.append(f"{k}: differs at event {n} ({len(a)} stored, {len(b)} rebuilt)")
    for key in ("duration", "frames", "width", "height", "time_of_day"):
        if tl.film.get(key) != again.film.get(key):
            out.append(f"film {key} differs")
    return out
