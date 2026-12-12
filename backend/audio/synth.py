"""Original procedural audio: sound effects, ambience beds and background music.

Everything here is synthesized deterministically with NumPy (no samples, no third-party
recordings), so it is safe to ship and use commercially. Seeds are derived from names so the
same project always renders the same audio.
"""
from __future__ import annotations

import hashlib
import math
from functools import lru_cache

import numpy as np

SR = 48000


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def rng(*parts) -> np.random.Generator:
    return np.random.default_rng(_seed(*parts))


def n_of(sec: float) -> int:
    return max(1, int(round(sec * SR)))


def t_of(n: int) -> np.ndarray:
    return np.arange(n, dtype=np.float64) / SR


def band(x: np.ndarray, lo: float | None, hi: float | None, soft: float = 0.25) -> np.ndarray:
    """Zero-phase FFT band filter with smooth (log-frequency) edges."""
    n = len(x)
    if n < 8:
        return x
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    lf = np.log2(np.maximum(f, 1.0))
    m = np.ones_like(f)
    if lo:
        m *= 1 / (1 + np.exp(-(lf - math.log2(lo)) / soft))
    if hi:
        m *= 1 / (1 + np.exp((lf - math.log2(hi)) / soft))
    return np.fft.irfft(X * m, n)


def pink(n: int, r: np.random.Generator) -> np.ndarray:
    X = np.fft.rfft(r.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X /= np.sqrt(np.maximum(f, 20.0))
    y = np.fft.irfft(X, n)
    return y / (np.max(np.abs(y)) + 1e-9)


def brown(n: int, r: np.random.Generator) -> np.ndarray:
    X = np.fft.rfft(r.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X /= np.maximum(f, 15.0)
    y = np.fft.irfft(X, n)
    return y / (np.max(np.abs(y)) + 1e-9)


def env_exp(n: int, attack: float, decay: float) -> np.ndarray:
    t = t_of(n)
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-np.maximum(0, t - attack) / max(decay, 1e-4))


def env_bell(n: int, peak: float = 0.5, width: float = 0.35) -> np.ndarray:
    u = np.linspace(0, 1, n)
    return np.exp(-((u - peak) / width) ** 2)


def fade(x: np.ndarray, fin: float = 0.005, fout: float = 0.02) -> np.ndarray:
    n = len(x)
    a, b = min(n // 2, n_of(fin)), min(n // 2, n_of(fout))
    y = x.copy()
    if a > 1:
        y[:a] *= np.linspace(0, 1, a)
    if b > 1:
        y[-b:] *= np.linspace(1, 0, b)
    return y


def norm_peak(x: np.ndarray, db: float = -3.0) -> np.ndarray:
    p = np.max(np.abs(x)) + 1e-12
    return (x / p * 10 ** (db / 20)).astype(np.float32)


def norm_rms(x: np.ndarray, db: float = -20.0) -> np.ndarray:
    r = math.sqrt(float(np.mean(x.astype(np.float64) ** 2)) + 1e-12)
    y = x / r * 10 ** (db / 20)
    pk = np.max(np.abs(y)) + 1e-12
    if pk > 0.95:
        y *= 0.95 / pk
    return y.astype(np.float32)


def sine(freq, n: int, phase: float = 0.0) -> np.ndarray:
    if np.isscalar(freq):
        return np.sin(2 * np.pi * float(freq) * t_of(n) + phase)
    ph = np.cumsum(np.asarray(freq, dtype=np.float64)) / SR * 2 * np.pi
    return np.sin(ph + phase)


def place(dst: np.ndarray, src: np.ndarray, at: int, gain: float = 1.0) -> None:
    if at >= len(dst) or at + len(src) <= 0:
        return
    s0 = max(0, -at)
    a0 = max(0, at)
    m = min(len(src) - s0, len(dst) - a0)
    dst[a0:a0 + m] += src[s0:s0 + m] * gain


# ----------------------------------------------------------------------------- SFX
def _click(r, n=None, hi=3000):
    n = n or n_of(0.012)
    x = r.standard_normal(n) * env_exp(n, 0.0005, 0.003)
    return band(x, hi, 16000)


def sfx_pencil_scribble():
    r = rng("pencil")
    n = n_of(0.75)
    x = band(r.standard_normal(n), 2200, 7000)
    t = t_of(n)
    strokes = 0.55 + 0.45 * np.sin(2 * np.pi * 11 * t + r.random() * 6) ** 2
    grain = 1 + 0.6 * band(r.standard_normal(n), 20, 120) * 4
    return fade(x * strokes * np.clip(grain, 0.2, 2) * env_bell(n, 0.45, 0.45), 0.01, 0.08)


def sfx_pen_write():
    r = rng("pen")
    n = n_of(0.6)
    x = band(r.standard_normal(n), 3500, 9000)
    t = t_of(n)
    strokes = np.clip(np.sin(2 * np.pi * 7.5 * t) * 1.4, 0, 1)
    return fade(x * strokes * env_bell(n, 0.5, 0.5) * 0.7, 0.01, 0.05)


def sfx_ding_soft():
    n = n_of(1.1)
    x = sine(1318.5, n) + 0.35 * sine(2637, n) + 0.12 * sine(3951, n)
    return fade(x * env_exp(n, 0.003, 0.32), 0.001, 0.1)


def sfx_pop():
    r = rng("pop")
    n = n_of(0.12)
    f = np.linspace(620, 180, n)
    x = sine(f, n) * env_exp(n, 0.002, 0.035) + 0.3 * _click(r, n)
    return fade(x, 0.0005, 0.02)


def sfx_whoosh_small():
    r = rng("whoosh")
    n = n_of(0.42)
    x = r.standard_normal(n)
    lo = band(x, 400, 1800)
    hi = band(x, 1800, 6000)
    u = np.linspace(0, 1, n)
    y = lo * (1 - u) + hi * u
    return fade(y * env_bell(n, 0.55, 0.28), 0.01, 0.05)


def sfx_thud_soft():
    r = rng("thud_soft")
    n = n_of(0.4)
    f = np.linspace(110, 48, n)
    x = sine(f, n) * env_exp(n, 0.002, 0.09) + 0.35 * band(r.standard_normal(n), 60, 500) * env_exp(n, 0.001, 0.04)
    return fade(x, 0.0005, 0.05)


def sfx_thud():
    r = rng("thud")
    n = n_of(0.6)
    f = np.linspace(85, 38, n)
    x = sine(f, n) * env_exp(n, 0.002, 0.14) + 0.5 * band(r.standard_normal(n), 40, 700) * env_exp(n, 0.001, 0.06)
    return fade(np.tanh(x * 1.6), 0.0005, 0.08)


def sfx_chime():
    n = n_of(1.4)
    out = np.zeros(n)
    for i, f in enumerate((1046.5, 1318.5, 1568.0)):
        m = n - n_of(0.09 * i)
        tone = (sine(f, m) + 0.3 * sine(f * 2.01, m)) * env_exp(m, 0.002, 0.35)
        place(out, tone, n_of(0.09 * i), 0.8)
    return fade(out, 0.001, 0.1)


def sfx_paper_rustle():
    r = rng("paper")
    n = n_of(0.45)
    x = band(r.standard_normal(n), 1500, 9000)
    crackle = (r.random(n) < 0.004).astype(float)
    crackle = np.convolve(crackle, np.hanning(200), "same")
    return fade(x * (0.25 + crackle * 1.5) * env_bell(n, 0.45, 0.4), 0.01, 0.05)


def sfx_click():
    r = rng("click")
    n = n_of(0.05)
    x = _click(r, n, 2500) + 0.4 * sine(2200, n) * env_exp(n, 0.0005, 0.004)
    return x


def _steps(name, count, gap, low, weight):
    r = rng(name)
    n = n_of(gap * count + 0.3)
    out = np.zeros(n)
    for i in range(count):
        m = n_of(0.22)
        thump = sine(np.linspace(low * 1.4, low, m), m) * env_exp(m, 0.002, 0.04 * weight)
        grit = band(r.standard_normal(m), 900, 5000) * env_exp(m, 0.001, 0.02) * 0.35
        place(out, thump + grit, n_of(i * gap + r.random() * 0.03), 0.8 + 0.2 * r.random())
    return fade(out, 0.001, 0.05)


def sfx_footsteps_soft():
    return _steps("steps_soft", 4, 0.42, 120, 1.0)


def sfx_footsteps_run():
    return _steps("steps_run", 7, 0.24, 130, 0.8)


def sfx_footstep_heavy():
    return _steps("steps_heavy", 2, 0.62, 70, 2.2)


def _creak(name, dur):
    r = rng(name)
    n = n_of(dur)
    t = t_of(n)
    f0 = 190 + 40 * np.sin(2 * np.pi * 0.7 * t) + 25 * band(r.standard_normal(n), 1, 6) * 10
    ph = np.cumsum(f0) / SR
    saw = 2 * (ph % 1.0) - 1
    stick = 0.6 + 0.4 * (np.sin(2 * np.pi * 23 * t + r.random() * 6) > 0.2)
    x = band(saw * stick, 300, 3200)
    return fade(x * env_bell(n, 0.5, 0.45), 0.02, 0.1)


def sfx_door_creak_soft():
    return _creak("creak_soft", 0.9)


def sfx_door_creak():
    return _creak("creak", 1.4)


def sfx_phone_buzz():
    n = n_of(0.9)
    t = t_of(n)
    sq = np.sign(np.sin(2 * np.pi * 170 * t)) * 0.6 + np.sin(2 * np.pi * 340 * t) * 0.3
    gate = ((t % 0.45) < 0.3).astype(float)
    gate = np.convolve(gate, np.hanning(400) / np.hanning(400).sum(), "same")
    return fade(band(sq, 100, 2500) * gate, 0.005, 0.03)


def sfx_switch_click():
    r = rng("switch")
    n = n_of(0.09)
    out = np.zeros(n)
    place(out, _click(r, n_of(0.015), 1800), 0, 1.0)
    place(out, _click(r, n_of(0.015), 2600), n_of(0.035), 0.6)
    out += 0.3 * sine(900, n) * env_exp(n, 0.0005, 0.01)
    return out


def sfx_electric_buzz():
    r = rng("buzz")
    n = n_of(0.85)
    t = t_of(n)
    x = sum(np.sin(2 * np.pi * 120 * k * t) / k for k in range(1, 9))
    drop = (band(r.standard_normal(n), 3, 30) > -0.02).astype(float)
    drop = np.convolve(drop, np.hanning(300) / np.hanning(300).sum(), "same")
    return fade(band(x, 100, 5000) * drop * env_bell(n, 0.5, 0.5), 0.01, 0.06)


def sfx_sting_soft():
    r = rng("sting")
    n = n_of(1.5)
    x = (sine(146.8, n) + sine(155.6, n) * 0.8 + sine(220, n) * 0.4 + 0.3 * band(r.standard_normal(n), 200, 2500))
    e = np.clip(t_of(n) / 0.35, 0, 1) ** 2 * np.exp(-np.maximum(0, t_of(n) - 0.35) / 0.45)
    return fade(x * e, 0.01, 0.15)


def sfx_cloth_rustle():
    r = rng("cloth")
    n = n_of(0.5)
    x = band(r.standard_normal(n), 300, 3000)
    mod = np.clip(band(r.standard_normal(n), 2, 15) * 12 + 0.5, 0.1, 1.5)
    return fade(x * mod * env_bell(n, 0.45, 0.4), 0.02, 0.06)


def sfx_low_whoosh():
    r = rng("low_whoosh")
    n = n_of(0.9)
    x = r.standard_normal(n)
    lo = band(x, 80, 500)
    mid = band(x, 500, 2000)
    u = np.linspace(0, 1, n)
    return fade((lo * (1 - u * 0.5) + mid * u * 0.5) * env_bell(n, 0.6, 0.3), 0.02, 0.1)


def sfx_ui_blip():
    n = n_of(0.22)
    out = np.zeros(n)
    m = n_of(0.07)
    place(out, sine(880, m) * env_exp(m, 0.002, 0.03), 0)
    place(out, sine(1320, m) * env_exp(m, 0.002, 0.03), n_of(0.09))
    return out


def sfx_clock_tick():
    r = rng("tick")
    n = n_of(2.0)
    out = np.zeros(n)
    for i in range(4):
        m = n_of(0.03)
        tick = band(r.standard_normal(m), 2500 if i % 2 == 0 else 1800, 9000) * env_exp(m, 0.0005, 0.004)
        place(out, tick, n_of(i * 0.5))
    return out


def sfx_tv_static():
    r = rng("tv")
    n = n_of(1.0)
    x = band(r.standard_normal(n), 800, 12000) * (0.8 + 0.2 * np.sin(2 * np.pi * 60 * t_of(n)))
    return fade(x, 0.03, 0.1)


def sfx_lock_click():
    r = rng("lock")
    n = n_of(0.2)
    out = np.zeros(n)
    for at, f in ((0, 3200), (0.06, 2400)):
        m = n_of(0.03)
        place(out, band(r.standard_normal(m), f, 12000) * env_exp(m, 0.0005, 0.006) + 0.4 * sine(f * 0.7, m) * env_exp(m, 0.0005, 0.008), n_of(at))
    return out


def sfx_thunder():
    """A near crack then a long rolling rumble that swells and fades (about 5 s)."""
    r = rng("thunder")
    n = n_of(5.0)
    t = t_of(n)
    rumble = band(brown(n, r), 25, 320) * (np.exp(-t / 2.2) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.9 * t + 1.0) ** 2))
    swell = np.minimum(1.0, t / 0.25)
    crack_n = n_of(0.4)
    crack = band(r.standard_normal(crack_n), 300, 6000) * env_exp(crack_n, 0.002, 0.09) * 0.8
    out = rumble * swell * 1.6
    place(out, crack, 0)
    return out


# ----------------------------------------------------------------------------- single footsteps by surface
STEP_SURFACES = ("hard", "wood", "tile", "soft", "grass", "sand", "snow", "wet")


def _grains(r, n, count, lo, hi, dur_s=0.004, amp=0.5):
    """Many tiny crackles spread over n samples: grass, gravel and snow crunch."""
    out = np.zeros(n)
    m = max(8, n_of(dur_s))
    for _ in range(count):
        g = band(r.standard_normal(m), lo, hi) * env_exp(m, 0.0003, dur_s / 3) * amp * (0.3 + r.random())
        place(out, g, int(r.random() ** 1.6 * max(1, n - m)))
    return out


def step_sound(surface: str, variant: int) -> np.ndarray:
    """One foot landing: the heel strike then a softer roll onto the toe, coloured by what is underfoot."""
    r = rng("step", surface, variant)
    n = n_of(0.32)
    t = t_of(n)
    pitch = 0.9 + 0.2 * r.random()
    toe = n_of(0.05 + 0.03 * r.random())

    def thump(f0, decay, amp=1.0):
        m = n_of(0.16)
        return sine(np.linspace(f0 * 1.5 * pitch, f0 * pitch, m), m) * env_exp(m, 0.002, decay) * amp

    out = np.zeros(n)
    if surface == "hard":  # concrete, pavement: dull heel, gritty scuff
        for at, a in ((0, 1.0), (toe, 0.45)):
            m = n_of(0.08)
            place(out, thump(85, 0.025, a), at)
            place(out, band(r.standard_normal(m), 1200, 7000) * env_exp(m, 0.001, 0.012) * 0.5 * a, at)
    elif surface == "wood":  # floorboards: a hollow knock that rings a little
        for at, a in ((0, 1.0), (toe, 0.5)):
            m = n_of(0.14)
            body = band(r.standard_normal(m), 180, 700) * env_exp(m, 0.001, 0.045)
            place(out, thump(120, 0.03, a), at)
            place(out, body * 0.8 * a, at)
            place(out, band(r.standard_normal(n_of(0.02)), 2000, 6000) * env_exp(n_of(0.02), 0.0005, 0.004) * 0.3 * a, at)
    elif surface == "tile":  # tiles, lino: a crisp heel click
        for at, a in ((0, 1.0), (toe, 0.4)):
            m = n_of(0.04)
            place(out, band(r.standard_normal(m), 2200, 9000) * env_exp(m, 0.0003, 0.006) * 0.9 * a, at)
            place(out, thump(110, 0.018, 0.6 * a), at)
    elif surface == "soft":  # carpet, rug: almost only the weight
        place(out, thump(95, 0.03, 0.8), 0)
        place(out, band(r.standard_normal(n_of(0.1)), 300, 2500) * env_bell(n_of(0.1), 0.3, 0.3) * 0.15, toe // 2)
    elif surface == "grass":  # grass and leaves: a soft crunch that spreads over the roll of the foot
        place(out, thump(80, 0.03, 0.45), 0)
        place(out, _grains(r, n_of(0.18), 70, 1500, 8000, amp=0.35), 0)
        place(out, band(r.standard_normal(n_of(0.18)), 600, 4000) * env_bell(n_of(0.18), 0.3, 0.3) * 0.2, 0)
    elif surface == "sand":  # sand: a muffled shuffle with no click
        m = n_of(0.2)
        place(out, band(r.standard_normal(m), 250, 2500) * env_bell(m, 0.3, 0.32) * 0.5, 0)
        place(out, thump(70, 0.04, 0.3), 0)
    elif surface == "snow":  # snow: a tight squeaky crunch as it packs down
        place(out, _grains(r, n_of(0.2), 140, 1000, 6000, dur_s=0.003, amp=0.45), 0)
        place(out, thump(75, 0.03, 0.35), 0)
    elif surface == "wet":  # wet ground: the heel slaps a puddle and drops fly
        m = n_of(0.12)
        place(out, thump(90, 0.02, 0.7), 0)
        place(out, band(r.standard_normal(m), 900, 7000) * env_exp(m, 0.001, 0.03) * 0.7, 0)
        place(out, _grains(r, n_of(0.22), 18, 2500, 9000, dur_s=0.006, amp=0.4), n_of(0.02))
    else:
        raise KeyError(f"unknown surface '{surface}'")
    del t
    return fade(out, 0.0005, 0.03)


SFX = {name[4:]: fn for name, fn in list(globals().items()) if name.startswith("sfx_") and callable(fn)}
for _surf in STEP_SURFACES:
    for _v in range(4):
        SFX[f"step_{_surf}_{_v}"] = (lambda s=_surf, v=_v: step_sound(s, v))

SFX_INFO = {
    "pencil_scribble": "pencil scribble (draw-on)", "pen_write": "light pen writing", "ding_soft": "soft bell ding",
    "pop": "soft pop", "whoosh_small": "small whoosh", "thud_soft": "soft thud", "thud": "heavy thud", "chime": "3-note chime",
    "paper_rustle": "paper rustle", "click": "small click", "footsteps_soft": "soft footsteps", "footsteps_run": "running steps",
    "footstep_heavy": "two heavy footsteps", "door_creak_soft": "short door creak", "door_creak": "long door creak",
    "phone_buzz": "phone vibration", "switch_click": "light switch", "electric_buzz": "flickering electrical buzz",
    "sting_soft": "low dissonant swell", "cloth_rustle": "cloth rustle", "low_whoosh": "low whoosh", "ui_blip": "UI blip",
    "clock_tick": "clock ticks", "tv_static": "TV static", "lock_click": "lock click", "thunder": "thunder crack and rumble",
}
SFX_INFO.update({f"step_{s}_{v}": f"one footstep on {s}" for s in STEP_SURFACES for v in range(4)})


@lru_cache(maxsize=64)
def sfx(name: str) -> np.ndarray:
    fn = SFX.get(name)
    if fn is None:
        raise KeyError(f"unknown sfx '{name}'")
    return norm_peak(np.asarray(fn(), dtype=np.float64), -3.0)


# ----------------------------------------------------------------------------- ambience
CHUNK = 8.0
XF = 0.5


def _amb_chunk(name: str, idx: int, n: int) -> np.ndarray:
    r = rng("amb", name, idx)
    t = t_of(n) + idx * CHUNK
    if name == "amb_room_soft":
        x = band(pink(n, r), 60, 900) * 0.5
    elif name == "amb_room_night":
        x = band(pink(n, r), 50, 700) * 0.5 + 0.08 * np.sin(2 * np.pi * 60 * t)
    elif name == "amb_city_night":
        x = band(brown(n, r), 30, 400) * 0.9 + band(pink(n, r), 300, 2500) * 0.12
        if r.random() < 0.5:  # distant passing car
            m = n_of(3.0)
            car = band(r.standard_normal(m), 150, 1200) * env_bell(m, 0.5, 0.3) * 0.35
            place(x, car, int(r.random() * max(1, n - m)))
    elif name == "amb_wind":
        base = band(r.standard_normal(n), 150, 1100)
        mod = 0.55 + 0.45 * np.sin(2 * np.pi * (0.11 + 0.05 * r.random()) * t + r.random() * 6)
        x = base * mod + band(brown(n, r), 20, 200) * 0.5
    elif name == "amb_forest_night":
        x = band(r.standard_normal(n), 200, 1000) * (0.4 + 0.2 * np.sin(2 * np.pi * 0.13 * t))
        for _ in range(int(3 + r.random() * 4)):  # crickets
            m = n_of(0.35)
            chirp = sine(4300 + r.random() * 500, m) * ((t_of(m) % 0.06) < 0.03) * env_bell(m, 0.5, 0.5) * 0.25
            place(x, chirp, int(r.random() * max(1, n - m)))
    elif name == "amb_hum":
        x = sum(np.sin(2 * np.pi * 60 * k * t) / (k * k) for k in range(1, 6)) * 0.35 + band(pink(n, r), 100, 3000) * 0.25
    elif name == "amb_basement":
        x = np.sin(2 * np.pi * 45 * t) * 0.3 + band(brown(n, r), 25, 250) * 0.6
        if r.random() < 0.7:  # drip
            m = n_of(0.15)
            drip = sine(np.linspace(1800, 900, m), m) * env_exp(m, 0.001, 0.025) * 0.35
            place(x, drip, int(r.random() * max(1, n - m)))
    elif name == "amb_drone_low":
        x = (np.sin(2 * np.pi * 55 * t) + 0.7 * np.sin(2 * np.pi * 55.4 * t) + 0.25 * np.sin(2 * np.pi * 110.3 * t)) * 0.4 \
            + band(brown(n, r), 25, 300) * 0.3
    elif name in ("amb_rain", "amb_storm"):
        heavy = name == "amb_storm"
        hiss = band(pink(n, r), 500, 9000) * (0.7 if heavy else 0.5)
        body = band(brown(n, r), 60, 600) * (0.6 if heavy else 0.3)
        mod = 0.8 + 0.2 * np.sin(2 * np.pi * (0.07 + 0.04 * r.random()) * t + r.random() * 6)
        x = (hiss + body) * mod
        for _ in range(int((60 if heavy else 35) * n / n_of(CHUNK))):  # drops on things close by
            m = n_of(0.02)
            f = 1500 + r.random() * 3000
            drop = band(r.standard_normal(m), f, f * 2) * env_exp(m, 0.0005, 0.006) * (0.15 + 0.25 * r.random())
            place(x, drop, int(r.random() * max(1, n - m)))
    elif name == "amb_day_out":
        x = band(pink(n, r), 150, 2500) * 0.25 + band(brown(n, r), 30, 250) * 0.3
        for _ in range(int(2 + r.random() * 4)):  # birds
            m = n_of(0.5)
            tt = t_of(m)
            f0 = 2600 + r.random() * 1800
            chirp = sine(f0 + 600 * np.sin(2 * np.pi * (7 + r.random() * 5) * tt), m) * ((tt % 0.12) < 0.07) * env_bell(m, 0.5, 0.45) * 0.18
            place(x, chirp, int(r.random() * max(1, n - m)))
    elif name == "amb_home_day":  # a lived-in room by day: room tone, the world faintly through a window
        x = band(pink(n, r), 60, 800) * 0.4 + band(brown(n, r), 25, 160) * 0.2
        for _ in range(int(1 + r.random() * 3)):  # birds outside, muffled by the glass
            m = n_of(0.45)
            tt = t_of(m)
            f0 = 2300 + r.random() * 1500
            chirp = sine(f0 + 500 * np.sin(2 * np.pi * (6 + r.random() * 5) * tt), m) * ((tt % 0.13) < 0.07)
            place(x, band(chirp * env_bell(m, 0.5, 0.45), None, 3500) * 0.07, int(r.random() * max(1, n - m)))
        if r.random() < 0.45:  # a car passes in the street below
            m = n_of(3.5)
            car = band(r.standard_normal(m), 90, 700) * env_bell(m, 0.5, 0.32) * 0.22
            place(x, car, int(r.random() * max(1, n - m)))
    elif name == "amb_kitchen":  # fridge compressor, room tone, now and then a dish or a cupboard
        x = band(pink(n, r), 60, 900) * 0.35 + (np.sin(2 * np.pi * 118 * t) * 0.10 + np.sin(2 * np.pi * 236 * t) * 0.04) \
            * (0.85 + 0.15 * np.sin(2 * np.pi * 0.05 * t))
        for _ in range(int(r.random() * 2.4)):
            m = n_of(0.5)
            tt = t_of(m)
            f = 2400 + r.random() * 1800
            clink = (np.sin(2 * np.pi * f * tt) + 0.6 * np.sin(2 * np.pi * f * 2.76 * tt) + 0.3 * np.sin(2 * np.pi * f * 5.4 * tt))
            place(x, clink * env_exp(m, 0.001, 0.09) * 0.12, int(r.random() * max(1, n - m)))
    elif name == "amb_walla":  # a café or shop with people in it: murmur of many voices, cups and a till
        x = band(pink(n, r), 80, 600) * 0.2
        for _ in range(7):  # each voice: speech-band noise shaped by a syllable rhythm, in and out of phrases
            env = np.abs(band(r.standard_normal(n), 2.5, 7.0, soft=0.5))
            env = env / (np.sqrt(np.mean(env ** 2)) + 1e-12)
            env = env * (0.5 + 0.5 * np.sin(2 * np.pi * (0.08 + 0.1 * r.random()) * t + r.random() * 6)).clip(0, 1)
            lo = 250 + r.random() * 250
            x = x + band(r.standard_normal(n), lo, lo * (3.5 + r.random() * 2)) * env * 0.12
        for _ in range(int(1 + r.random() * 3)):
            m = n_of(0.4)
            tt = t_of(m)
            f = 2800 + r.random() * 2200
            clink = np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 2.6 * tt)
            place(x, clink * env_exp(m, 0.001, 0.07) * 0.1, int(r.random() * max(1, n - m)))
    elif name == "amb_city_day":  # traffic: a steady rumble, cars passing near, a few birds above it all
        x = band(brown(n, r), 30, 300) * 0.8 + band(pink(n, r), 250, 3000) * 0.15
        for _ in range(int(1 + r.random() * 3)):
            m = n_of(2.6 + r.random() * 1.6)
            car = band(r.standard_normal(m), 120, 1600) * env_bell(m, 0.5, 0.28) * (0.35 + 0.25 * r.random())
            place(x, car, int(r.random() * max(1, n - m)))
        if r.random() < 0.6:
            m = n_of(0.4)
            tt = t_of(m)
            chirp = sine(3000 + 700 * np.sin(2 * np.pi * 9 * tt), m) * ((tt % 0.11) < 0.06) * env_bell(m, 0.5, 0.45) * 0.08
            place(x, chirp, int(r.random() * max(1, n - m)))
    elif name == "amb_school":  # a classroom: room tone, children far down the corridor, a chair now and then
        x = band(pink(n, r), 60, 900) * 0.35
        for _ in range(4):
            env = np.abs(band(r.standard_normal(n), 2.5, 6.0, soft=0.5))
            env = env / (np.sqrt(np.mean(env ** 2)) + 1e-12)
            lo = 400 + r.random() * 300
            x = x + band(band(r.standard_normal(n), lo, lo * 4) * env, None, 2200) * 0.08
        if r.random() < 0.5:
            m = n_of(0.35)
            creak = band(r.standard_normal(m), 300, 1400) * env_bell(m, 0.4, 0.3) * 0.25
            place(x, creak, int(r.random() * max(1, n - m)))
    elif name == "amb_office_day":  # air conditioning and a few keystrokes somewhere in the room
        x = band(pink(n, r), 150, 2200) * 0.35 + band(brown(n, r), 30, 200) * 0.25
        for _ in range(int(r.random() * 2.5)):
            start = int(r.random() * max(1, n - n_of(1.6)))
            for k in range(int(5 + r.random() * 12)):
                m = n_of(0.03)
                key = band(r.standard_normal(m), 1500, 7000) * env_exp(m, 0.0005, 0.008) * 0.8
                place(x, key, start + n_of(k * (0.09 + 0.06 * r.random())))
    elif name == "amb_lab":  # equipment fans, a mains hum and a quiet monitor beep
        x = band(pink(n, r), 200, 3000) * 0.3 + sum(np.sin(2 * np.pi * 50 * k * t) / (k * k) for k in range(1, 4)) * 0.15
        period = 2.0 + (idx % 3) * 0.5
        for k in range(int(n / n_of(period))):
            m = n_of(0.09)
            place(x, sine(1000, m) * env_exp(m, 0.003, 0.03) * 0.12, n_of(k * period + 0.3))
    else:
        raise KeyError(f"unknown ambience '{name}'")
    return np.asarray(x, dtype=np.float64)


AMBIENCES = ["amb_room_soft", "amb_room_night", "amb_city_night", "amb_wind", "amb_forest_night", "amb_hum",
             "amb_basement", "amb_drone_low", "amb_rain", "amb_storm", "amb_day_out", "amb_home_day", "amb_kitchen",
             "amb_walla", "amb_city_day", "amb_school", "amb_office_day", "amb_lab"]


def ambience(name: str, dur: float) -> np.ndarray:
    """Seamless bed of any length built from crossfaded deterministic chunks (bounded memory per chunk)."""
    total = n_of(dur)
    out = np.zeros(total, dtype=np.float32)
    step = n_of(CHUNK)
    xf = n_of(XF)
    i = 0
    pos = 0
    win_in = np.linspace(0, 1, xf)
    while pos < total:
        n = step + xf
        ch = _amb_chunk(name, i, n)
        if i > 0:
            ch[:xf] *= win_in
        ch[-xf:] *= win_in[::-1]
        place(out, ch.astype(np.float32), pos)  # chunk i spans [i*step, (i+1)*step + xf): overlaps the next fade-in
        pos += step
        i += 1
    return norm_rms(out, -20.0)


# ----------------------------------------------------------------------------- music
NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _pluck(freq: float, dur: float, r) -> np.ndarray:
    n = n_of(dur)
    t = t_of(n)
    x = np.zeros(n)
    for k, amp in ((1, 1.0), (2, 0.45), (3, 0.22), (4, 0.1), (5, 0.05)):
        x += amp * np.sin(2 * np.pi * freq * k * t + r.random() * 0.3) * np.exp(-t * (2.2 + k * 1.6))
    return x * np.clip(t / 0.004, 0, 1)


def _pad(freqs: list[float], dur: float, attack: float = 0.6) -> np.ndarray:
    n = n_of(dur)
    t = t_of(n)
    x = np.zeros(n)
    for f in freqs:
        for det in (-0.12, 0.0, 0.12):
            x += np.sin(2 * np.pi * (f * 2 ** (det / 12)) * t) + 0.25 * np.sin(2 * np.pi * 2 * f * t)
    e = np.minimum(1, t / attack) * np.minimum(1, (dur - t) / min(attack, dur / 2))
    return x * np.clip(e, 0, 1) / max(1, len(freqs) * 3)


def _staccato(freq: float, r, length: float = 0.16, bright: float = 1.0) -> np.ndarray:
    """A short plucked/pizzicato note: fast decay, a soft click of attack."""
    n = n_of(length + 0.25)
    t = t_of(n)
    x = np.zeros(n)
    for k, amp in ((1, 1.0), (2, 0.5 * bright), (3, 0.25 * bright), (4, 0.08 * bright)):
        x += amp * np.sin(2 * np.pi * freq * k * t + r.random() * 0.2) * np.exp(-t * (9.0 + k * 5.0) / max(0.4, length * 6))
    return x * np.clip(t / 0.003, 0, 1)


def _tiptoe(out: np.ndarray, dur: float, r) -> None:
    """Original playful 'tiptoeing' cue: walking pizzicato bass on the beat, staccato off-beat chords and a sparse
    sneaking melody with rests (minor key, chromatic approach notes)."""
    key = 57 + int(r.integers(0, 5))  # A..C# minor
    bpm = 108 + int(r.integers(0, 10))
    beat = 60 / bpm
    prog = [[0, 3, 7], [5, 8, 12], [7, 11, 14], [0, 3, 7], [3, 7, 10], [5, 8, 12], [7, 11, 14], [7, 11, 14]]
    bass_walk = [0, 7, 12, 11]
    phrases = [[0, None, 2, 3, None, 3, 2, None], [7, None, 5, 3, 2, None, None, None],
               [3, None, 5, 7, None, 8, 7, None], [11, None, 12, None, 7, None, None, None]]
    if r.random() < 0.5:
        phrases = phrases[2:] + phrases[:2]
    bar = 0
    tpos = 0.0
    while tpos < dur:
        chord = prog[bar % len(prog)]
        root = chord[0]
        for i, step in enumerate(bass_walk):
            m = key - 24 + root + step
            if i == 3 and bar % 2 == 1:
                m = key - 24 + prog[(bar + 1) % len(prog)][0] - 1  # chromatic approach to the next root
            place(out, _staccato(midi_hz(m), r, 0.22, 0.6), n_of(tpos + i * beat), 0.55)
        for i in range(4):  # off-beat staccato chord stabs
            if r.random() < 0.2:
                continue
            for c in chord:
                place(out, _staccato(midi_hz(key - 12 + c), r, 0.1, 0.8), n_of(tpos + i * beat + beat / 2), 0.13)
        if bar % 8 not in (3, 7):
            ph = phrases[(bar // 2) % len(phrases)]
            for i, deg in enumerate(ph):
                if deg is None or r.random() < 0.1:
                    continue
                place(out, _staccato(midi_hz(key + 12 + deg), r, 0.14, 1.0), n_of(tpos + i * beat / 2), 0.3)
        tpos += beat * 4
        bar += 1


def music(profile: str, dur: float, seed: str = "") -> np.ndarray:
    total = n_of(dur + 0.5)
    out = np.zeros(total, dtype=np.float64)
    r = rng("music", profile, seed)
    if profile == "light":
        key = 60 + int(r.integers(0, 5))  # C..E major
        bpm = 96 + int(r.integers(0, 12))
        beat = 60 / bpm
        prog = [(0, [0, 4, 7]), (7, [7, 11, 14]), (9, [9, 12, 16]), (5, [5, 9, 12])]
        motif = [0, 1, 2, 1, 3, 2, 1, 2]  # indices into the current chord's tones (always consonant)
        if r.random() < 0.5:
            motif = [2, 1, 0, 1, 2, 4, 2, 1]
        bar = 0
        tpos = 0.0
        while tpos < dur:
            root, chord = prog[bar % 4]
            pad = _pad([midi_hz(key - 12 + c) for c in chord], beat * 4 + 0.4, 0.5)
            place(out, pad, n_of(tpos), 0.35)
            place(out, _pluck(midi_hz(key - 24 + root), beat * 2, r), n_of(tpos), 0.5)
            place(out, _pluck(midi_hz(key - 24 + root + 7), beat * 2, r), n_of(tpos + beat * 2), 0.4)
            tones = [c % 12 for c in chord]
            tones = sorted(tones) + [tones[0] + 12, sorted(tones)[1] + 12]
            for i in range(8):
                if (bar % 4 == 3 and i >= 6) or r.random() < 0.15:
                    continue
                m = key + tones[motif[i]]
                place(out, _pluck(midi_hz(m), beat * 1.5, r), n_of(tpos + i * beat / 2), 0.32 + 0.05 * r.random())
            tpos += beat * 4
            bar += 1
    elif profile == "tiptoe":
        _tiptoe(out, dur, r)
    elif profile == "tension":
        key = 38 + int(r.integers(0, 4))  # D..F (low)
        tpos = 0.0
        cells = [[0, 3, 7], [0, 1, 7], [-2, 3, 5], [0, 3, 6]]
        i = 0
        while tpos < dur:
            span = 6.0
            ch = cells[i % len(cells)]
            pad = _pad([midi_hz(key + c) for c in ch], span + 1.5, 2.0)
            place(out, pad, n_of(tpos), 0.6)
            i += 1
            tpos += span
        # slow low pulse (heartbeat-like) ~ 62 bpm, very soft
        beat = 60 / 62
        tp = 0.0
        while tp < dur:
            m = n_of(0.3)
            thump = sine(np.linspace(70, 45, m), m) * env_exp(m, 0.003, 0.07)
            place(out, thump, n_of(tp), 0.45)
            place(out, thump, n_of(tp + 0.28), 0.25)
            tp += beat * 2
        # occasional high eerie tone
        tp = 4.0 + r.random() * 4
        while tp < dur:
            m = n_of(3.0)
            f = midi_hz(key + 36 + int(r.choice([0, 1, 6, 7])))
            tone = sine(f * (1 + 0.003 * np.sin(2 * np.pi * 5 * t_of(m))), m) * env_bell(m, 0.5, 0.35)
            place(out, tone, n_of(tp), 0.12)
            tp += 9 + r.random() * 8
    else:
        raise KeyError(f"unknown music profile '{profile}'")
    out = out[: n_of(dur)]
    return norm_rms(out, -20.0)
