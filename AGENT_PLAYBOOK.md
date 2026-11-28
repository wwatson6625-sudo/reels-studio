# Agent playbook: one run = one Reel

A scheduled Claude session runs this at each post slot (3x/day by default). Follow it top to bottom.
Never skip the commit at the end: the repo is the only memory between runs.

## 0. Setup (every run)
```bash
pip install -q requests
python -m studio status
```
If Instagram or Higgsfield is unreachable or unauthorized, stop. Write the error to `data/alerts.md`,
commit, push, and end the run. Don't try to work around credentials.

## 1. Learn (first run of the day only, when `data/learnings.md` is older than 20h)
```bash
python -m studio analyze
```
This pulls insights, scores every post, rewrites `data/learnings.md`, and prints the next format mix.
Read `learnings.md`. Then add 3 to 6 dated bullets to `data/insights_log.md`: what won, what lost,
and why you think so (hook, first-second motion, material, sound, caption CTA, slot). Be concrete and
falsifiable, for example: "glass > metal materials: 0.71 vs 0.42 mean score, n=4 each".

## 2. Research trends (first run of the day only)
Use WebSearch (standard mode, several queries in one turn) for:
- AI video trends this week on TikTok and Instagram Reels
- satisfying / ASMR / impossible-physics videos going viral this week
- trending Reels audio and seasonal moments for the next 7 days
Write a short brief to `data/trend_brief.md`: date, 5 to 10 trends, each with *why it spreads*
(the hook mechanic) and an on-brand twist. Replicate the **mechanic**, never the exact content: no real
people, no copyrighted characters, no other creators' footage.

## 3. Plan (whenever `plans/queue.json` has fewer than 3 items)
Use the format mix from `python -m studio mix 6`. For each slot write a queue item that follows
`config/brand.json` (visual bible, caption and hook rules). Required fields:
`id, format, hook_style, concept, prompt, hook_text, caption, duration, trial, rationale`.

Prompt craft, which makes or breaks retention:
- The impossible thing must be visible **in the first second**. No slow intros.
- One clear action with a payoff/reveal at 50–70% of the clip (gives a reason to watch to the end).
- Name the material, the light, the lens ("extreme macro"), the camera move, and the exact ASMR sounds.
- End on a frame that can cut back to the start (loops raise watch time above 100%).
- Always "vertical framing, subject centered, no faces, no text".

Mark about 25% of items `"trial": true` (new formats and risky ideas). Trial reels go to non-followers
first and graduate automatically if they perform.
Every rationale must cite a learning or a trend from the brief. Run `python -m studio validate`.

## 4. Produce and post
```bash
python -m studio post
```
Generates with Higgsfield (Seedance 2.5, Kling 3.0 fallback), finishes with ffmpeg (1080x1920, hook text),
hosts the file, and publishes it as a Reel labeled AI-generated. It enforces the daily budget and caps.
If it fails, read the error. Fix the plan item if the cause is a moderation flag or a bad parameter, and
retry once. Otherwise log the error to `data/alerts.md`.

## 5. Weekly (Sundays, first run)
- Rewrite the "what works" section at the top of `data/insights_log.md` from the full history.
- If a format has scored in the bottom third for 2 weeks with n >= 6, propose retiring it, and propose
  one new format in `config/brand.json` based on the trend briefs. Keep the brand coherent.
- If `data/token_set_at` is more than 50 days old, add an alert: the Instagram token expires at 60 days.

## 6. Commit
```bash
git add -A && git commit -m "run: <post id> + learnings" && git push
```

## Guardrails
- Max 3 to 4 posts/day unless the settings change. Quality beats volume, and spammy cadence hurts reach.
- Always disclose AI (`is_ai_generated` is on). Never imitate real people, brands, or other creators.
- Don't buy followers or engagement. Don't use engagement pods. Don't comment-spam.
- Stay under `daily_budget_usd`. Never raise budgets or posting caps on your own.
