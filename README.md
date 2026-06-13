# huckleberry-care-guide

A Python tool that turns 60 days of [Huckleberry](https://huckleberrycare.com/) baby-tracking history into a **one-page caregiver care guide** — the document you wish you could hand a new nanny or grandparent so they know your baby's rhythm on day one.

It reads the data you've already logged, computes the patterns that actually matter (typical wake/bed times, nap cadence, bottle volumes, poo intervals, top foods), and renders them into a clean, human-readable brief.

> **Companion project:** [`huckleberry-handoff-email`](https://github.com/dmuller26/huckleberry-handoff-email) — a daily morning summary of the same tracking data, emailed to whoever is on duty.

## Why I built this

I'm a daily Huckleberry user, and onboarding a new caregiver is one of the most stressful parts of parenting. When a nanny or grandparent starts, they ask the same questions — *when does he nap? how much does he eat? what's normal for him?* — and the honest answer is "it's all in the app, somewhere." You end up reciting it from memory, or it gets lost.

But the answers already exist: months of logged data describe the baby's rhythm precisely. The gap is that the data is a stream of events, not a **brief**. So I built the thing that closes it — a generator that reads the history and produces the care guide directly.

This is a product opportunity I think is genuinely Huckleberry-shaped: the app already holds everything needed to onboard a caregiver in one tap. Tracking is solved; *turning tracking into a handoff artifact* isn't — yet.

It's built on an unofficial community API client (see [Disclaimer](#disclaimer)) because there's no public API — but the point isn't the access, it's the artifact. I'd love to see Huckleberry build the real version.

## What it produces

A markdown care guide with:

- **Daily Rhythm** — median wake-up, first nap, and bedtime, each with the typical range (middle 50%)
- **Feeding** — bottles per day, oz per day and per bottle, solid-meal cadence, and the foods introduced most often
- **Diapers** — average changes per day, the pee/poo breakdown, and typical poo intervals
- **Logging guidance + a "what to flag immediately" checklist** for the caregiver

See [`examples/sample_care_guide.md`](examples/sample_care_guide.md) for a concrete, synthetic-data sample of the finished output. (Fabricated data for a hypothetical child; real runs read live history.)

## How it's built

| Piece | Responsibility |
|---|---|
| `care_guide.py` | Fetches 60 days of history, computes the statistics, and renders the guide |
| `templates/care_guide.md.tmpl` | The guide's **layout and wording** — a plain markdown file with `{placeholder}` tokens |
| `config.py` | Settings, loaded from environment |

Two things worth noting:

- **The content is decoupled from the code.** The guide's structure lives in `templates/care_guide.md.tmpl`, not buried in Python — edit the wording, headings, or rules-of-thumb without touching the analysis logic. `render_markdown()` simply fills the template's tokens from the computed stats.
- **Robust statistics over averages.** It reports medians and interquartile ranges (the middle-50% band), not just means, so a few unusual days don't distort the picture a caregiver relies on. Overnight sleep vs. naps are separated by a duration/time-of-day heuristic.

## Setup

### Prerequisites

- **Python 3.10+** (or 3.14+ if you install the Huckleberry client via `pip` — see step 2)
- A **Huckleberry account** with at least one child profile and ~60 days of logged data

### Steps

1. **Clone and install dependencies**
   ```bash
   git clone https://github.com/dmuller26/huckleberry-care-guide.git
   cd huckleberry-care-guide
   pip install -r requirements.txt
   ```

2. **Install the Huckleberry client.** This project reads data through [`huckleberry-api`](https://github.com/Woyken/py-huckleberry-api), an unofficial community client (see [Disclaimer](#disclaimer)). Pick one:
   - **Simplest** — `pip install huckleberry-api` *(requires Python 3.14+)*. The code finds it automatically; leave `HUCKLEBERRY_API_PATH` unset.
   - **Any Python / pinned version** — clone the client, then set `HUCKLEBERRY_API_PATH` in your `.env` to the absolute path of its `src/` directory:
     ```bash
     git clone https://github.com/Woyken/py-huckleberry-api.git
     # then in .env:  HUCKLEBERRY_API_PATH=/abs/path/to/py-huckleberry-api/src
     ```

3. **Configure** — `cp .env.example .env`, then fill in your Huckleberry login, the child's name, and your timezone (each is documented inline). `HUCKLEBERRY_CHILD_UID` is optional — it's auto-detected if your account has a single child. No email setup is needed for this tool.

4. **Generate the guide** — `python care_guide.py`. It pulls 60 days of history and writes to `data/` (git-ignored):
   - `child_care_guide.md` — the care guide (from the template)
   - `child_60day.json` — the raw events, for re-cutting
   - `child_patterns.json` — the computed statistics

5. **Customize (optional)** — edit `templates/care_guide.md.tmpl` to change the guide's wording or sections, then re-run.

## Notes

- Times render in the timezone set by `TIMEZONE` (default `America/Denver`).
- `.env` and `data/` are git-ignored — no credentials or tracked-child data live in this repo.

## Disclaimer

This is a **personal, non-commercial tool** for accessing my own family's data in my own Huckleberry account. It relies on [`huckleberry-api`](https://github.com/Woyken/py-huckleberry-api), an unofficial, reverse-engineered client that is **not affiliated with, endorsed by, or connected to Huckleberry Labs Inc.** Use it at your own risk and in accordance with Huckleberry's Terms of Service.
