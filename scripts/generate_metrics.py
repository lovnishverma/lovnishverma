#!/usr/bin/env python3
"""
Generate local GitHub profile metric SVGs (light + dark themes) for lovnishverma.

Outputs to assets/metrics/:
  - github-stats-dark.svg / github-stats-light.svg
  - top-languages-dark.svg / top-languages-light.svg
  - contribution-streak-dark.svg / contribution-streak-light.svg

Uses GitHub GraphQL API when GITHUB_TOKEN / METRICS_TOKEN is provided (recommended
in GitHub Actions), and falls back gracefully to public GitHub REST API + public
contributions page parsing if run locally without a token.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

USERNAME = os.environ.get("GITHUB_USERNAME", "lovnishverma")
TOKEN = os.environ.get("METRICS_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
OUT_DIR = Path(os.environ.get("METRICS_OUT_DIR", "assets/metrics"))

EXCLUDE_LANGS = {"Jupyter Notebook"}  # Optional: keep or include; we keep all real code langs

FALLBACK_COLORS = {
    "Python": "#3572A5",
    "HTML": "#e34c26",
    "CSS": "#563d7c",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "C++": "#f34b7d",
    "C": "#555555",
    "PHP": "#4F5D95",
    "Jupyter Notebook": "#DA5B0B",
    "Dart": "#00B4AB",
    "Solidity": "#AA6746",
    "Shell": "#89e051",
    "Java": "#b07219",
    "Scala": "#c22d40",
    "R": "#198CE7",
}

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "card_bg": "#161b22",
        "border": "#30363d",
        "title": "#58a6ff",
        "accent": "#00d9ff",
        "accent2": "#ff6b35",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "bar_bg": "#21262d",
        "heat_0": "#161b22",
        "heat_1": "#0e4429",
        "heat_2": "#006d32",
        "heat_3": "#26a641",
        "heat_4": "#39d353",
    },
    "light": {
        "bg": "#ffffff",
        "card_bg": "#f6f8fa",
        "border": "#d0d7de",
        "title": "#0969da",
        "accent": "#0969da",
        "accent2": "#cf222e",
        "text": "#1f2328",
        "muted": "#656d76",
        "bar_bg": "#eaeef2",
        "heat_0": "#ebedf0",
        "heat_1": "#9be9a8",
        "heat_2": "#40c463",
        "heat_3": "#30a14e",
        "heat_4": "#216e39",
    },
}


def http_json(url: str, payload: dict[str, Any] | None = None, token: str = "") -> Any:
    headers = {
        "User-Agent": f"{USERNAME}-metrics-generator",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": f"{USERNAME}-metrics-generator"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_via_graphql(username: str, token: str) -> dict[str, Any]:
    query = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        followers { totalCount }
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalPullRequestReviewContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
        repositoriesContributedTo(contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {
          totalCount
        }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, after: $cursor) {
          totalCount
          pageInfo { hasNextPage endCursor }
          nodes {
            name
            stargazerCount
            forkCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
      }
    }
    """
    all_repos = []
    cursor = None
    user_meta: dict[str, Any] = {}

    while True:
        res = http_json("https://api.github.com/graphql", {"query": query, "variables": {"login": username, "cursor": cursor}}, token)
        if "errors" in res:
            raise RuntimeError(f"GraphQL error: {res['errors']}")
        user = res["data"]["user"]
        if not user_meta:
            user_meta = user
        repos = user["repositories"]
        all_repos.extend(repos["nodes"])
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]

    total_stars = sum(r["stargazerCount"] for r in all_repos)
    total_forks = sum(r["forkCount"] for r in all_repos)

    lang_sizes: dict[str, dict[str, Any]] = {}
    for repo in all_repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"]["color"] or FALLBACK_COLORS.get(name, "#8b949e")
            size = edge["size"]
            if name not in lang_sizes:
                lang_sizes[name] = {"size": 0, "color": color}
            lang_sizes[name]["size"] += size

    cc = user_meta["contributionsCollection"]
    days = []
    for week in cc["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            days.append(day)

    return {
        "source": "graphql",
        "public_repos": user_meta["repositories"]["totalCount"],
        "followers": user_meta["followers"]["totalCount"],
        "stars": total_stars,
        "forks": total_forks,
        "commits_year": cc["totalCommitContributions"] + cc["restrictedContributionsCount"],
        "prs_year": cc["totalPullRequestContributions"],
        "issues_year": cc["totalIssueContributions"],
        "contributed_to": user_meta["repositoriesContributedTo"]["totalCount"],
        "total_contributions_year": cc["contributionCalendar"]["totalContributions"],
        "days": days,
        "languages": lang_sizes,
    }


def fetch_public_contributions_fallback(username: str) -> tuple[int, list[dict[str, Any]]]:
    """Parse GitHub's public contribution calendar HTML when no GraphQL token is available."""
    try:
        page = http_text(f"https://github.com/users/{username}/contributions")
    except Exception:
        return 0, []

    days_map: dict[str, int] = {}
    # Match td elements with data-date and data-level, plus tooltip text if present
    cell_pattern = re.compile(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"',
        re.IGNORECASE,
    )
    for date_str, level_str in cell_pattern.findall(page):
        level = int(level_str)
        # Estimate count if tooltip not matched; we'll refine with tooltips below
        days_map[date_str] = level

    # Extract exact counts from tool-tip elements: "12 contributions on January 5th." or "No contributions on ..."
    tip_pattern = re.compile(
        r'for="contribution-day-component-[^"]+"[^>]*>(\d+|No) contributions? on ([^<]+)<',
        re.IGNORECASE,
    )
    id_to_date: dict[str, tuple[str, int]] = {}
    for td_tag in re.findall(r'<td[^>]*class="ContributionCalendar-day"[^>]*>', page, re.IGNORECASE):
        d_m = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', td_tag)
        id_m = re.search(r'id="(contribution-day-component-[^"]+)"', td_tag)
        lvl_m = re.search(r'data-level="(\d)"', td_tag)
        if d_m and id_m and lvl_m:
            id_to_date[id_m.group(1)] = (d_m.group(1), int(lvl_m.group(1)))

    exact_counts: dict[str, tuple[int, int]] = {}
    tip_by_id = re.compile(
        r'for="(contribution-day-component-[^"]+)"[^>]*>\s*(\d+|No)\s+contribution',
        re.IGNORECASE,
    )
    for cid, cnt_str in tip_by_id.findall(page):
        if cid in id_to_date:
            dstr, lvl = id_to_date[cid]
            cnt = 0 if cnt_str.lower() == "no" else int(cnt_str)
            exact_counts[dstr] = (cnt, lvl)

    level_names = {
        0: "NONE",
        1: "FIRST_QUARTILE",
        2: "SECOND_QUARTILE",
        3: "THIRD_QUARTILE",
        4: "FOURTH_QUARTILE",
    }

    days: list[dict[str, Any]] = []
    if exact_counts:
        for dstr in sorted(exact_counts.keys()):
            cnt, lvl = exact_counts[dstr]
            days.append(
                {
                    "date": dstr,
                    "contributionCount": cnt,
                    "contributionLevel": level_names.get(lvl, "NONE"),
                }
            )
    else:
        for dstr in sorted(days_map.keys()):
            lvl = days_map[dstr]
            days.append(
                {
                    "date": dstr,
                    "contributionCount": lvl,
                    "contributionLevel": level_names.get(lvl, "NONE"),
                }
            )

    total_match = re.search(r'([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year', page, re.IGNORECASE)
    total = int(total_match.group(1).replace(",", "")) if total_match else sum(d["contributionCount"] for d in days)
    return total, days


def fetch_via_rest(username: str, token: str = "") -> dict[str, Any]:
    user = http_json(f"https://api.github.com/users/{username}", token=token)
    all_repos = []
    page = 1
    while True:
        batch = http_json(
            f"https://api.github.com/users/{username}/repos?per_page=100&page={page}&type=owner",
            token=token,
        )
        if not batch:
            break
        all_repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    non_fork = [r for r in all_repos if not r.get("fork")]
    stars = sum(r.get("stargazers_count", 0) for r in all_repos)
    forks = sum(r.get("forks_count", 0) for r in all_repos)

    lang_sizes: dict[str, dict[str, Any]] = {}
    for repo in non_fork:
        lang = repo.get("language")
        if not lang:
            continue
        size = max(int(repo.get("size", 1)), 1)
        if lang not in lang_sizes:
            lang_sizes[lang] = {"size": 0, "color": FALLBACK_COLORS.get(lang, "#8b949e")}
        lang_sizes[lang]["size"] += size

    total_contribs, days = fetch_public_contributions_fallback(username)

    return {
        "source": "rest+public",
        "public_repos": user.get("public_repos", len(all_repos)),
        "followers": user.get("followers", 0),
        "stars": stars,
        "forks": forks,
        "commits_year": None,
        "prs_year": None,
        "issues_year": None,
        "contributed_to": None,
        "total_contributions_year": total_contribs,
        "days": days,
        "languages": lang_sizes,
    }


def compute_streaks(days: list[dict[str, Any]]) -> dict[str, Any]:
    if not days:
        return {
            "current_streak": 0,
            "current_start": "-",
            "current_end": "-",
            "longest_streak": 0,
            "longest_start": "-",
            "longest_end": "-",
            "active_days": 0,
        }

    sorted_days = sorted(days, key=lambda d: d["date"])
    longest = 0
    longest_start = "-"
    longest_end = "-"
    run = 0
    run_start = ""

    active_days = 0
    for d in sorted_days:
        cnt = int(d.get("contributionCount", 0))
        if cnt > 0:
            active_days += 1
            if run == 0:
                run_start = d["date"]
            run += 1
            if run > longest:
                longest = run
                longest_start = run_start
                longest_end = d["date"]
        else:
            run = 0

    # Current streak: walk backwards from latest day; allow today (last entry) to be 0 if yesterday > 0
    idx = len(sorted_days) - 1
    if idx >= 0 and int(sorted_days[idx].get("contributionCount", 0)) == 0:
        idx -= 1

    current = 0
    current_end = "-"
    current_start = "-"
    if idx >= 0 and int(sorted_days[idx].get("contributionCount", 0)) > 0:
        current_end = sorted_days[idx]["date"]
        while idx >= 0 and int(sorted_days[idx].get("contributionCount", 0)) > 0:
            current_start = sorted_days[idx]["date"]
            current += 1
            idx -= 1

    return {
        "current_streak": current,
        "current_start": current_start,
        "current_end": current_end,
        "longest_streak": longest,
        "longest_start": longest_start,
        "longest_end": longest_end,
        "active_days": active_days,
    }


def fmt_num(val: int | None) -> str:
    if val is None:
        return "N/A"
    return f"{val:,}"


def fmt_date_short(d: str) -> str:
    if not d or d == "-":
        return "-"
    try:
        parsed = dt.date.fromisoformat(d)
        return parsed.strftime("%b %d, %Y")
    except ValueError:
        return d


def render_stats_svg(data: dict[str, Any], theme_name: str, updated: str) -> str:
    t = THEMES[theme_name]
    w, h = 460, 210

    langs = sorted(data["languages"].items(), key=lambda x: x[1]["size"], reverse=True)
    top_lang = langs[0][0] if langs else "Python"

    icons = {
        "star": "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z",
        "repo": "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z",
        "fork": "M5 5.372v.878c0 .414.336.75.75.75h4.5a.75.75 0 0 0 .75-.75v-.878a2.25 2.25 0 1 1 1.5 0v.878a2.25 2.25 0 0 1-2.25 2.25h-1.5v2.128a2.251 2.251 0 1 1-1.5 0V8.5h-1.5A2.25 2.25 0 0 1 3.5 6.25v-.878a2.25 2.25 0 1 1 1.5 0ZM5 3.25a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Zm6.75.75a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm-3 8.75a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Z",
        "people": "M2 5.5a3.5 3.5 0 1 1 5.898 2.549 5.508 5.508 0 0 1 3.034 4.084.75.75 0 1 1-1.482.235 4 4 0 0 0-7.9 0 .75.75 0 0 1-1.482-.236A5.507 5.507 0 0 1 3.102 8.05 3.493 3.493 0 0 1 2 5.5ZM11 4a3.001 3.001 0 0 1 2.22 5.018 5.01 5.01 0 0 1 2.56 3.012.749.749 0 0 1-.885.954.752.752 0 0 1-.549-.514 3.507 3.507 0 0 0-2.522-2.372.75.75 0 0 1-.574-.73v-.352a.75.75 0 0 1 .416-.672A1.5 1.5 0 0 0 11 5.5.75.75 0 0 1 11 4Zm-5.5-.5a2 2 0 1 0-.001 3.999A2 2 0 0 0 5.5 3.5Z",
        "commit": "M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z",
        "pr": "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354ZM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Z",
        "code": "m11.28 3.22 4.25 4.25a.75.75 0 0 1 0 1.06l-4.25 4.25a.749.749 0 0 1-1.275-.326.749.749 0 0 1 .215-.734L13.94 8l-3.72-3.72a.749.749 0 0 1 .326-1.275.749.749 0 0 1 .734.215Zm-6.56 0a.751.751 0 0 1 1.042.018.751.751 0 0 1 .018 1.042L2.06 8l3.72 3.72a.749.749 0 0 1-.326 1.275.749.749 0 0 1-.734-.215L.47 8.53a.75.75 0 0 1 0-1.06Z",
    }

    rows = [
        ("Total Stars Earned", fmt_num(data["stars"]), "star"),
        ("Public Repositories", fmt_num(data["public_repos"]), "repo"),
        ("Total Forks", fmt_num(data["forks"]), "fork"),
        ("Followers", fmt_num(data["followers"]), "people"),
    ]
    if data["commits_year"] is not None:
        rows.append(("Commits (Past 365d)", fmt_num(data["commits_year"]), "commit"))
        rows.append(("PRs & Issues (365d)", f"{data['prs_year'] or 0} / {data['issues_year'] or 0}", "pr"))
    else:
        rows.append(("Contributions (365d)", fmt_num(data["total_contributions_year"]), "commit"))
        rows.append(("Primary Language", top_lang, "code"))

    row_svg = []
    for i, (label, val, icon_key) in enumerate(rows):
        y = 66 + i * 22
        row_svg.append(
            f'<g transform="translate(22, {y - 11}) scale(0.85)"><path fill="{t["accent2"]}" d="{icons[icon_key]}"/></g>'
            f'<text x="44" y="{y}" fill="{t["muted"]}" font-size="13" font-family="\'Segoe UI\', Arial, sans-serif">{html.escape(label)}</text>'
            f'<text x="434" y="{y}" text-anchor="end" fill="{t["text"]}" font-size="13" font-weight="700" font-family="\'SFMono-Regular\', Consolas, monospace">{html.escape(val)}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub statistics for {html.escape(USERNAME)}">
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="10" fill="{t["bg"]}" stroke="{t["border"]}"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="40" rx="10" fill="{t["card_bg"]}"/>
  <rect x="0.5" y="30" width="{w - 1}" height="10" fill="{t["card_bg"]}"/>
  <line x1="1" y1="40.5" x2="{w - 1}" y2="40.5" stroke="{t["border"]}"/>
  <text x="20" y="25" fill="{t["title"]}" font-size="14.5" font-weight="700" font-family="'Segoe UI', Arial, sans-serif">GitHub Overview · @{html.escape(USERNAME)}</text>
  <text x="{w - 20}" y="25" text-anchor="end" fill="{t["muted"]}" font-size="11" font-family="'SFMono-Regular', Consolas, monospace">{html.escape(updated)}</text>
  {"".join(row_svg)}
</svg>'''


def render_languages_svg(data: dict[str, Any], theme_name: str, updated: str) -> str:
    t = THEMES[theme_name]
    w, h = 460, 210

    items = sorted(data["languages"].items(), key=lambda x: x[1]["size"], reverse=True)
    top = items[:6]
    total_size = sum(v["size"] for _, v in top) or 1

    # Stacked progress bar
    bar_x, bar_y, bar_w, bar_h = 20, 58, w - 40, 10
    segs = []
    cur_x = float(bar_x)
    for idx, (name, info) in enumerate(top):
        frac = info["size"] / total_size
        seg_w = bar_w * frac if idx < len(top) - 1 else (bar_x + bar_w - cur_x)
        if seg_w > 0.5:
            segs.append(
                f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{info["color"]}"/>'
            )
        cur_x += seg_w

    legend = []
    for idx, (name, info) in enumerate(top):
        col = idx % 2
        row = idx // 2
        lx = 24 + col * 215
        ly = 95 + row * 32
        pct = (info["size"] / total_size) * 100.0
        legend.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{info["color"]}"/>'
            f'<text x="{lx + 18}" y="{ly}" fill="{t["text"]}" font-size="12.5" font-weight="600" font-family="\'Segoe UI\', Arial, sans-serif">{html.escape(name)}</text>'
            f'<text x="{lx + 195}" y="{ly}" text-anchor="end" fill="{t["muted"]}" font-size="12" font-family="\'SFMono-Regular\', Consolas, monospace">{pct:.1f}%</text>'
        )

    note = "by repo bytes" if data["source"] == "graphql" else "by repo count/size"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Most used programming languages for {html.escape(USERNAME)}">
  <defs>
    <clipPath id="lang-bar-clip-{theme_name}">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="10" fill="{t["bg"]}" stroke="{t["border"]}"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="40" rx="10" fill="{t["card_bg"]}"/>
  <rect x="0.5" y="30" width="{w - 1}" height="10" fill="{t["card_bg"]}"/>
  <line x1="1" y1="40.5" x2="{w - 1}" y2="40.5" stroke="{t["border"]}"/>
  <text x="20" y="25" fill="{t["title"]}" font-size="14.5" font-weight="700" font-family="'Segoe UI', Arial, sans-serif">Most Used Languages</text>
  <text x="{w - 20}" y="25" text-anchor="end" fill="{t["muted"]}" font-size="11" font-family="'SFMono-Regular', Consolas, monospace">{note}</text>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="{t["bar_bg"]}"/>
  <g clip-path="url(#lang-bar-clip-{theme_name})">
    {"".join(segs)}
  </g>
  {"".join(legend)}
  <text x="20" y="{h - 14}" fill="{t["muted"]}" font-size="10.5" font-family="'SFMono-Regular', Consolas, monospace">Top 6 across {data["public_repos"]} owned non-fork repos · {html.escape(updated)}</text>
</svg>'''


def render_streak_svg(data: dict[str, Any], theme_name: str, updated: str) -> str:
    t = THEMES[theme_name]
    w, h = 932, 185
    streaks = compute_streaks(data["days"])
    total_contribs = data["total_contributions_year"]

    # 3 metric columns across top
    cols = [
        ("Total Contributions (365d)", fmt_num(total_contribs), f"{streaks['active_days']} active days", t["title"]),
        ("Current Streak", f"{streaks['current_streak']} days", f"{fmt_date_short(streaks['current_start'])} – {fmt_date_short(streaks['current_end'])}", t["accent2"]),
        ("Longest Streak (365d)", f"{streaks['longest_streak']} days", f"{fmt_date_short(streaks['longest_start'])} – {fmt_date_short(streaks['longest_end'])}", t["accent"]),
    ]

    col_svg = []
    col_w = w / 3
    for i, (label, big, sub, color) in enumerate(cols):
        cx = col_w * i + col_w / 2
        if i > 0:
            col_svg.append(f'<line x1="{col_w * i:.1f}" y1="48" x2="{col_w * i:.1f}" y2="120" stroke="{t["border"]}"/>')
        col_svg.append(
            f'<text x="{cx:.1f}" y="62" text-anchor="middle" fill="{t["muted"]}" font-size="12" font-family="\'Segoe UI\', Arial, sans-serif">{html.escape(label)}</text>'
            f'<text x="{cx:.1f}" y="92" text-anchor="middle" fill="{color}" font-size="24" font-weight="700" font-family="\'SFMono-Regular\', Consolas, monospace">{html.escape(big)}</text>'
            f'<text x="{cx:.1f}" y="112" text-anchor="middle" fill="{t["muted"]}" font-size="11" font-family="\'Segoe UI\', Arial, sans-serif">{html.escape(sub)}</text>'
        )

    # Mini heatmap of last 52 weeks (or available days) at bottom
    sorted_days = sorted(data["days"], key=lambda d: d["date"])[-364:]
    heat_rects = []
    if sorted_days:
        level_map = {
            "NONE": t["heat_0"],
            "FIRST_QUARTILE": t["heat_1"],
            "SECOND_QUARTILE": t["heat_2"],
            "THIRD_QUARTILE": t["heat_3"],
            "FOURTH_QUARTILE": t["heat_4"],
        }
        # 52 columns x 7 rows compact strip? Better: 180-day bar sparkline or 52-week single-row summary bars!
        # Let's draw weekly activity bars (52 weeks) for clean visual clarity!
        weeks: list[int] = []
        for idx in range(0, len(sorted_days), 7):
            chunk = sorted_days[idx : idx + 7]
            weeks.append(sum(int(d.get("contributionCount", 0)) for d in chunk))
        max_wk = max(weeks) if weeks and max(weeks) > 0 else 1
        bar_area_x = 24
        bar_area_w = w - 48
        step = bar_area_w / max(len(weeks), 1)
        bw = max(step - 2.5, 3.0)
        for wi, wval in enumerate(weeks):
            bx = bar_area_x + wi * step
            bh = max(3.0, math.sqrt(wval / max_wk) * 28.0) if wval > 0 else 2.0
            by = 162 - bh
            if wval == 0:
                fill = t["heat_0"]
            elif wval < max_wk * 0.25:
                fill = t["heat_1"]
            elif wval < max_wk * 0.5:
                fill = t["heat_2"]
            elif wval < max_wk * 0.75:
                fill = t["heat_3"]
            else:
                fill = t["heat_4"]
            heat_rects.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{fill}"/>'
            )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Contribution streak and weekly activity for {html.escape(USERNAME)}">
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="10" fill="{t["bg"]}" stroke="{t["border"]}"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="38" rx="10" fill="{t["card_bg"]}"/>
  <rect x="0.5" y="28" width="{w - 1}" height="10" fill="{t["card_bg"]}"/>
  <line x1="1" y1="38.5" x2="{w - 1}" y2="38.5" stroke="{t["border"]}"/>
  <text x="20" y="24" fill="{t["title"]}" font-size="14" font-weight="700" font-family="'Segoe UI', Arial, sans-serif">Contribution Streak &amp; 52-Week Activity</text>
  <text x="{w - 20}" y="24" text-anchor="end" fill="{t["muted"]}" font-size="11" font-family="'SFMono-Regular', Consolas, monospace">Updated {html.escape(updated)}</text>
  {"".join(col_svg)}
  {"".join(heat_rects)}
  <text x="24" y="176" fill="{t["muted"]}" font-size="10" font-family="'SFMono-Regular', Consolas, monospace">52 weeks ago</text>
  <text x="{w - 24}" y="176" text-anchor="end" fill="{t["muted"]}" font-size="10" font-family="'SFMono-Regular', Consolas, monospace">This week</text>
</svg>'''


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    updated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d UTC")

    data = None
    if TOKEN:
        try:
            data = fetch_via_graphql(USERNAME, TOKEN)
        except Exception as exc:
            print(f"[warn] GraphQL fetch failed ({exc}); falling back to REST API.", file=sys.stderr)

    if data is None:
        try:
            data = fetch_via_rest(USERNAME, TOKEN)
        except Exception as exc:
            print(f"[error] Failed to fetch GitHub metrics: {exc}", file=sys.stderr)
            return 1

    for theme in ("dark", "light"):
        (OUT_DIR / f"github-stats-{theme}.svg").write_text(
            render_stats_svg(data, theme, updated), encoding="utf-8"
        )
        (OUT_DIR / f"top-languages-{theme}.svg").write_text(
            render_languages_svg(data, theme, updated), encoding="utf-8"
        )
        (OUT_DIR / f"contribution-streak-{theme}.svg").write_text(
            render_streak_svg(data, theme, updated), encoding="utf-8"
        )

    print(f"Generated 6 metric SVGs in {OUT_DIR} (source={data['source']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
