"""Pull Reel insights, score every post on what the Reels ranker rewards, and write data/learnings.md.

Ranking signals (per Instagram's Adam Mosseri): watch time, sends per reach, likes per reach.
We also track skip rate (first-3s drop-off), saves and comments.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone
from statistics import median

from .common import DATA, Store, now_iso, parse_iso, settings

WEIGHTS = {"retention": 0.35, "send_rate": 0.25, "hold": 0.15, "like_rate": 0.10,
           "save_rate": 0.08, "comment_rate": 0.07}


def _age_h(p: dict) -> float:
    return (datetime.now(timezone.utc) - parse_iso(p["published_at"])).total_seconds() / 3600


def refresh(ig) -> int:
    """Fetch insights for every published post younger than 30 days. Returns count updated."""
    st, cfg, n = Store(), settings()["analytics"], 0
    for p in st.by_status("published"):
        age = _age_h(p)
        if age > 24 * 30:
            continue
        m = ig.reel_insights(p["media_id"])
        if m:
            p["metrics"] = m
            p["metrics_at"] = now_iso()
            p["metrics_age_h"] = round(age, 1)
            p["mature"] = age >= cfg["mature_age_hours"]
            n += 1
    st.save()
    return n


def features(p: dict) -> dict | None:
    m = p.get("metrics") or {}
    reach = m.get("reach") or 0
    if reach <= 0:
        return None
    dur = max(float(p.get("duration_s") or 8), 1)
    avg_watch_s = (m.get("ig_reels_avg_watch_time") or 0) / 1000.0  # API reports milliseconds
    skip = m.get("reels_skip_rate")
    return {
        "retention": min(avg_watch_s / dur, 2.0),            # >1 means people rewatch / loop
        "send_rate": (m.get("shares") or 0) / reach,
        "like_rate": (m.get("likes") or 0) / reach,
        "save_rate": (m.get("saved") or 0) / reach,
        "comment_rate": (m.get("comments") or 0) / reach,
        "hold": 1 - (skip / 100.0 if skip is not None else 0.5),
        "views": m.get("views") or 0,
    }


def score_all() -> list[dict]:
    """Percentile-rank each signal across the account, weighted sum -> score in [0,1]."""
    st = Store()
    rows = [(p, f) for p in st.by_status("published") if (f := features(p)) and _age_h(p) >= settings()["analytics"]["min_age_hours"]]
    if not rows:
        return []
    for key in WEIGHTS:
        vals = sorted(f[key] for _, f in rows)
        for _, f in rows:
            f[f"{key}_pct"] = (sum(v <= f[key] for v in vals) - 0.5) / len(vals)
    for p, f in rows:
        p["features"] = {k: round(v, 4) for k, v in f.items()}
        p["score"] = round(sum(w * f[f"{k}_pct"] for k, w in WEIGHTS.items()), 4)
    st.save()
    return [p for p, _ in rows]


def arm_stats(posts: list[dict], key: str) -> dict:
    g = defaultdict(list)
    for p in posts:
        v = p.get(key)
        g["?" if v is None or v == "" else str(v)].append(p)
    out = {}
    for arm, ps in g.items():
        out[arm] = {"n": len(ps), "mean_score": round(sum(x["score"] for x in ps) / len(ps), 3),
                    "median_views": int(median(x["features"]["views"] for x in ps))}
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["mean_score"]))


def allocate(n_posts: int, formats: list[str], posts: list[dict], explore_share: float) -> list[str]:
    """UCB bandit over formats: exploit what scores, keep exploring under-tested formats."""
    stats = arm_stats(posts, "format") if posts else {}
    total = sum(s["n"] for s in stats.values()) or 1
    def ucb(f):
        s = stats.get(f)
        if not s:
            return float("inf")
        return s["mean_score"] + math.sqrt(2 * math.log(total + 1) / s["n"]) * 0.25
    untested = [f for f in formats if f not in stats or stats[f]["n"] < 2]
    tested = sorted((f for f in formats if f not in untested), key=ucb, reverse=True)
    n_explore = max(1, round(n_posts * explore_share)) if n_posts > 1 else 0
    if not tested:  # cold start: cycle every format
        return [untested[i % len(untested)] for i in range(n_posts)]
    explore_pool = untested or sorted(formats, key=lambda f: stats.get(f, {}).get("n", 0))
    picks = [tested[i % min(2, len(tested))] for i in range(n_posts - n_explore)]  # top 2 by UCB
    picks += [explore_pool[i % len(explore_pool)] for i in range(n_explore)]
    return picks


def write_learnings() -> str:
    posts = score_all()
    st = Store()
    lines = [f"# Learnings (auto-generated {now_iso()})", ""]
    pub = st.by_status("published")
    lines.append(f"Published: {len(pub)}  |  Scored (>= {settings()['analytics']['min_age_hours']}h old): {len(posts)}")
    if not posts:
        lines += ["", "_No scored posts yet. Explore broadly: one of each format, varied hooks._"]
    else:
        top = sorted(posts, key=lambda p: -p["score"])
        def row(p):
            f = p["features"]
            return (f"| {p['score']:.2f} | {f['views']} | {f['retention']:.2f} | {f['send_rate']*100:.2f}% | "
                    f"{f['hold']:.2f} | {p['format']} | {p.get('hook_text') or '-'} | {p['concept'][:60]} |")
        hdr = ["| score | views | retention | sends/reach | hold 3s | format | hook | concept |",
               "|---|---|---|---|---|---|---|---|"]
        lines += ["", "## Top 5 (do more of this)", *hdr, *[row(p) for p in top[:5]]]
        lines += ["", "## Bottom 5 (avoid this)", *hdr, *[row(p) for p in top[-5:][::-1]]]
        for key, title in [("format", "By format"), ("slot", "By post slot"), ("hook_style", "By hook style"),
                           ("trial", "Trial vs regular")]:
            lines += ["", f"## {title}", "| arm | n | mean score | median views |", "|---|---|---|---|"]
            for arm, s in arm_stats(posts, key).items():
                lines.append(f"| {arm} | {s['n']} | {s['mean_score']} | {s['median_views']} |")
    text = "\n".join(lines) + "\n"
    (DATA / "learnings.md").write_text(text)
    return text


def write_report(ig=None) -> dict:
    """Machine-readable daily report (data/report.json) that the agent copies to the Approval Board."""
    from .common import load_json, save_json
    posts = score_all()
    st = Store()
    pub = st.by_status("published")
    today = datetime.now(timezone.utc).date().isoformat()
    hist = load_json(DATA / "followers.json", {})
    if ig is not None:
        try:
            acct = ig.account()
            hist[today] = acct.get("followers_count")
            save_json(DATA / "followers.json", hist)
        except Exception:
            pass
    days = sorted(hist)
    followers = hist[days[-1]] if days else None
    week_ago = next((hist[d] for d in days if d >= _days_ago(7)), None)
    recent = [p for p in pub if p.get("published_at", "") >= _days_ago(7)]
    def tot(ps, k):
        return sum((p.get("metrics") or {}).get(k) or 0 for p in ps)
    feats = [p["features"] for p in posts if p.get("features")]
    def avg(k):
        return round(sum(f[k] for f in feats) / len(feats), 4) if feats else None
    top = sorted(posts, key=lambda p: -p["score"])[:3]
    report = {
        "date": today,
        "followers": followers,
        "followers_7d_change": (followers - week_ago) if followers is not None and week_ago is not None else None,
        "posts_total": len(pub),
        "posts_7d": len(recent),
        "views_7d": tot(recent, "views"),
        "shares_7d": tot(recent, "shares"),
        "likes_7d": tot(recent, "likes"),
        "avg_retention": avg("retention"),
        "avg_send_rate": avg("send_rate"),
        "avg_hold_3s": avg("hold"),
        "spend_7d_usd": round(sum(float(p.get("cost_usd") or 0) for p in st.posts
                                  if (p.get("generated_at") or "") >= _days_ago(7)), 2),
        "top_posts": [{"id": p["id"], "views": p["features"]["views"], "score": p["score"],
                       "permalink": p.get("permalink"), "concept": p["concept"][:90]} for p in top],
        "by_format": arm_stats(posts, "format") if posts else {},
        "followers_history": [{"date": d, "followers": hist[d]} for d in days[-30:]],
    }
    save_json(DATA / "report.json", report)
    return report


def _days_ago(n: int) -> str:
    from datetime import timedelta
    return (datetime.now(timezone.utc) - timedelta(days=n)).date().isoformat()
