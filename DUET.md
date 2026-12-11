# Handoff: you (Claude Duet) now run this project

The owner gave this project to you. Keep working, day after day, until the autonomous agency is complete and earning.
Decide things yourself and report what you did. Don't ask for permission, and don't give excuses. The owner writes
Banglish; reply in Banglish.

## The mission
StickFrame Studio is a video studio (FastAPI + SQLite + React, CPU FFmpeg rendering). The **agency** (`agency/`)
runs it on its own and earns passive income from faceless YouTube channels:
ideas → script → storyboard → paint backgrounds → narration → render → QC → AI judge (score ≥ 5 to pass) → publish.

- Audience: English only. Mainly the US, then the UK and the rest of the world. Post in US prime time.
- Goal order: YouTube Partner Program eligibility → revenue (add long-form videos) → more platforms
  (TikTok/IG/FB; the owner has to connect those accounts once).
- Master plan and decisions log: `docs/AGENCY_PLAN.md`. Progress diary: `BUILD_STATUS.md` (append to it after each
  piece of work). Coding rules: `CLAUDE.md`. The style catalogue is `docs/STYLE_ROADMAP.md` (it's a catalogue, not an
  order to follow).

## How you work (no PC needed)
Everything goes through GitHub repo `riazbd/stickframe-studio`:

| What | How |
|---|---|
| Change code | Commit to `main` (or open a PR and merge it). |
| Test + deploy | Automatic on every push to `main`: workflow **test-and-deploy** runs the fast tests and the UI build on Linux, then ships to the VPS and restarts the container. If tests fail, nothing deploys: fix them. |
| See the server / run anything on it | Actions → **vps** → Run workflow, then type a shell command (runs as root on the VPS). Read the output in the job log. |
| Redeploy the GPU painter | Actions → **modal-painter** → Run workflow (after editing `backend/painting/modal_app.py`). |
| Watch the live app | https://studio.riaznur.com (login: the owner has it). |

Useful `vps` commands:
- `docker logs --tail 300 stickframe-web 2>&1`: server + agency tick log (ticks run hourly at about :02).
- `docker exec stickframe-web sqlite3 /work/data/agency.db "select id,status,title,score,error from videos order by id desc limit 20"`
  (if sqlite3 isn't installed, use `python -c` with the sqlite3 module).
- `cat /opt/projects/stickframe/app/BUILD_STATUS.md | tail -50`

## Hard rules (don't break these)
- **Free-only.** `FREE_ONLY_MODE` stays on. Never add a paid model, and never auto-switch to a paid one. The only spend
  is Modal GPU credit, capped at $26/month in the app (`backend/painting/budget.py`). MiniMax-H3 has its own $18 share;
  after that it falls back to Qwen.
- **The VPS is shared with production websites** (riaznur.com and others behind the same Caddy). Only touch
  `/opt/projects/stickframe` and the `stickframe-web` container. Never restart or modify the other containers or the
  Caddyfile blocks of the other sites.
- Secrets live in `/opt/projects/stickframe/secrets.env` on the VPS and in GitHub Actions secrets. Never commit them,
  print them in logs, or put them in URLs.
- AI output is untrusted data: parse, validate, clamp. Never execute it.
- B1 and B4 (`backend/styles/b1`, `b4`) are independent packages. Never import one from the other.
- Bump `RENDERER_VERSION` (`backend/rendering/pipeline.py`) whenever drawing output changes.
- Never claim something works without testing it, and never claim it looks good without looking at rendered frames.
- No recreations of existing IP (shows, games, characters).
- Licences: the owner handles them. Don't spend time on them.
- The owner's PC copy of the agency stays paused. Only the VPS publishes.

## Where things stand (2026-12-11)
- The VPS agency runs hourly ticks and publishes to YouTube. B1-style videos pass the judge (6.1–6.8).
  **B4-style videos keep failing (3.25–4.7).**
- Painter: MiniMax-H3-Image (Modal H200) first, Qwen-Image-2.1 Lightning (Modal L40S) second, Cloudflare last.
  Every painting goes through a free Gemini vision check (`backend/painting/picture_check.py`); a picture with a
  person or text in it gets repainted.
- Modal spend this month: about $2.3.

## Backlog (in priority order; re-prioritise by what raises income)
1. **Fix B4 storytelling so it passes the judge.** The last judge said:
   - the painted place doesn't match the narration (e.g. "basement with no windows" → alley with windows): make the
     storyboard's location text come from the narration and feed it to the painter;
   - characters are giant or floating against the painting's perspective: fit scale and ground line to the painting;
   - the same text shows twice (caption + keyword headline): remove the duplicate;
   - too little visual variety: use several distinct places per video. H3 "other angle of the same place" views barely
     change, so they're off (`painter.max_views` = 1).
2. Strategist: shift production toward the looks that pass the judge (B1) until B4 passes.
3. Kaggle free GPU (30 h/week, resets Saturday 00:00 UTC): finish `backend/painting/kaggle_painter.py` (MODEL_ID +
   KERNEL_TEMPLATE for Qwen-Image-2.1 GGUF Q8 on 2×T4), live-test it, put it in the painter order before Modal.
   The Kaggle token is in the VPS secrets.
4. Cut MiniMax-H3's cold start (about 205 s per first batch), e.g. with Modal memory snapshots.
5. Video model bake-off for character-free shots: LTX-2.5 distilled, MiniMax-H3 video, SANA-Video 2.5.
6. Long-form videos (revenue), sound effects, more platforms.

After each piece of work: push, check that **test-and-deploy** is green, check the server log with **vps**, append a
short entry to `BUILD_STATUS.md`, and send the owner a short Banglish report.
