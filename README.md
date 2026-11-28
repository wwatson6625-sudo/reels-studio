# Physics Off: autonomous AI Reels studio

Faceless Instagram account of impossible, hyper-real satisfying videos with ASMR sound, made with Higgsfield.

```
trend research ─┐
learnings ──────┼─> plan (plans/queue.json) ─> Higgsfield video ─> ffmpeg finish ─> Instagram Reel
bandit mix ─────┘                                                                      │
      ^                                                                                │
      └───────── score (watch time, sends, likes, skips) <── Reel insights <───────────┘
```

| Piece | File |
|---|---|
| Brand, formats, style rules | `config/brand.json` |
| Cadence, budget, models | `config/settings.json` |
| What the autonomous agent does each run | `AGENT_PLAYBOOK.md` |
| Higgsfield client (submit/poll/estimate/upload) | `studio/higgsfield.py` |
| Finishing (9:16, hook text, cover) | `studio/edit.py` |
| Instagram publish + insights | `studio/instagram.py` |
| Scoring + UCB format bandit + learnings | `studio/analytics.py` |
| Queue -> generate -> post | `studio/pipeline.py` |
| State (memory between runs) | `data/posts.json`, `data/learnings.md`, `data/insights_log.md` |

Commands: `python -m studio status | analyze | mix | validate | post | dry-run | avatar "<prompt>"`
