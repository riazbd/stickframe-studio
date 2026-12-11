# Autonomous content agency: design

Date: 2026-12-11. Owner request, in chat: a fully automated agency that runs the owner's YouTube and social media and earns them passive income. The agent decides, acts and improves without asking. The owner cannot make or edit videos, is camera-shy, and does not know virality strategy.

## Why

- The owner wants passive income from YouTube and social media; it has been their dream for a long time.
- The previous attempt, `c:\projects\studio`, was retired because it did not succeed. That project ran the channel "ADHD RIOT", created on 2026-09-30.
- Measured via the YouTube API on 2026-12-11, the channel has **0 public videos** and **3 subscribers**.

### What went wrong in studio

1. **Polish before distribution.** All the effort went into one long, perfect episode at a time: a physics engine, picture judging and loudness mastering. Uploads were `unlisted`, so the audience never saw anything.
2. **One format, one bet.** The channel had no Shorts cadence and no A/B tests of niche, title or thumbnail, so there was nothing to learn from.
3. **Fragile pipeline.** The many Kaggle stages meant one failure stalled an episode. Rejected pictures and robotic writing and voice ate weeks.
4. **No feedback loop in practice.** Analytics were wired in, but with no public videos there was no data to feed them.

## Goals

- **Publish publicly, on a schedule, every day.**
  - Shorts are the volume and discovery engine.
  - Long-form videos are the income engine, because ad RPM is higher.
- **Run the build-measure-learn loop automatically.**
  - Every video is an experiment, with a hypothesis, variables and a result.
  - The strategist reads the analytics:
    - CTR, average view percentage and swipe-away;
    - subscribers per video and RPM.
  - From those results it changes the next batch:
    - niche weights;
    - hooks;
    - titles and thumbnails;
    - length;
    - style;
    - posting time.
- **Pick the niche from data, not taste.**
  - Start with several candidate niches on Shorts.
  - Kill the losers after a fixed number of posts.
  - Double down on winners and spin up long-form for them.
- **Faceless, voice plus animation.** StickFrame is the video factory, and every style it has is usable.
- **Cross-post.**
  - The same vertical cut goes to YouTube Shorts, TikTok, Instagram Reels and Facebook Reels, once the accounts are linked.
  - Each platform gets its own caption and hashtags.
- **Self-healing.**
  - Every external step has a fallback and a retry.
  - A stuck job never blocks the calendar; the next queued video ships.
- **Report, don't ask.** Send a short daily and weekly report (Telegram) with what shipped, what worked, what failed and what changes.

## Non-goals

- A guaranteed income figure. The system's job is to maximise the odds and keep improving, not to promise a number.
- Face or camera content, or impersonating real people.
- Paid models or paid ads. Free tiers only, as everywhere in StickFrame.

## Anti-goals (failure even if it "works")

- **Mass-produced, near-identical videos.** YouTube's inauthentic/repetitious-content policy demonetises channels that do this. Every video must carry a distinct idea and real value, and the originality check stays on.
- **Misleading content.** That covers fake facts, fake news and clickbait the video does not deliver. It kills retention and gets channels struck.
- **Missing AI disclosure.** The "altered or synthetic content" flag is set whenever the rules require it.
- **A pipeline so perfect that it ships nothing.** Shipping beats polish.

## Approaches considered

1. **Extend the old studio pipeline.** Rejected. It is long-form only, fragile, and its stack is what failed.
2. **Separate agency service that drives StickFrame through its local API. Chosen.**
   - StickFrame stays the factory: script, voice, render and QC.
   - A new `agency/` package is the brain and the hands:
     - the strategist;
     - the calendar;
     - the publishers;
     - analytics;
     - the reports.
3. **One giant LLM agent with tools, deciding everything per run.** Rejected as the core. It is unpredictable and burns free quotas. LLMs are used inside fixed, testable steps:
   - ideation;
   - scripts;
   - titles;
   - the post-mortem.

## Design (builder's view)

- `agency/strategist.py`
  - **Niche portfolio.** Each niche has a hypothesis, a weight, a status (`testing`, `winner` or `killed`) and its own style mapping.
  - **Weekly post-mortem.** It reads the analytics, compares the result against the hypothesis, rewrites the weights and the "playbook" (proven hooks, title patterns, lengths, posting times) and logs the reasoning.
- `agency/research.py`
  - Pulls demand signals with the YouTube Data API: top recent videos per niche and keyword, and outlier detection (views far above a channel's subscriber count).
  - Turns the outliers into idea seeds. It never copies a script.
- `agency/calendar.py`
  - Keeps the daily slots: N Shorts per day plus long-form per week, each mapped to a niche and an experiment.
  - Keeps a backlog buffer of at least 3 days of finished videos, so a failed render never leaves a gap.
- `agency/produce.py`
  - Turns an idea into a StickFrame project through its API (create, script, voice, render).
  - Runs the QC gate and makes the vertical cut, thumbnail, title, description and chapters.
- `agency/publish/`
  - Implemented: YouTube (OAuth upload, public or scheduled, captions, playlists, AI disclosure, pinned comment).
  - Planned, to be added once the accounts are linked: TikTok, Instagram and Facebook.
- `agency/analytics.py`
  - Collects a per-video snapshot at 1 h, 24 h, 72 h and 7 d into SQLite. It also fetches the comments and their sentiment.
- `agency/report.py`
  - Sends the Telegram daily and weekly report. The bot token is already present.
- **Runtime**
  - A scheduler loop with an idempotent job table, so a resumed run continues where it stopped.
  - All secrets stay in keyring, under the existing StickFrame rules.

## One-time things only the owner can do

- Sign in to the YouTube channel once (OAuth). An existing token may already work.
- Link the TikTok, Instagram (Business or Creator) and Facebook Page accounts once, when they are added.
- Monetization: apply for YPP when the thresholds are met (1,000 subscribers plus 4,000 watch hours, or 10M Shorts views in 90 days). It needs AdSense with the owner's real identity and a bank account.

## Left to the builder

- Posting times, cadence tuning, and the exact kill/keep thresholds per niche. Start with defaults and let the strategist tune them.
- The initial niche candidates, picked from the research step's demand data.
