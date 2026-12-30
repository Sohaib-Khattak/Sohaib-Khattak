#!/usr/bin/env python3
"""Auto-update Sohaib Khattak's GitHub profile README and dashboard SVG.

Pure Python 3 stdlib — zero external dependencies.
Reads live public repositories, releases, and events via the GitHub REST API
and updates:
  - assets/dashboard.svg
  - README.md marker sections:
      <!-- START_STATS --> ... <!-- END_STATS -->
      <!-- START_ACTIVITY --> ... <!-- END_ACTIVITY -->
      <!-- START_REPOS --> ... <!-- END_REPOS -->
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

USERNAME = os.environ.get("PROFILE_USERNAME", "Sohaib-Khattak")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
ROOT = Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
SVG_PATH = ROOT / "assets" / "dashboard.svg"

LANG_COLORS = {
    "Python": "#3572A5",
    "TypeScript": "#3178C6",
    "JavaScript": "#F1E05A",
    "Jupyter Notebook": "#DA5B0B",
    "HTML": "#E34C26",
    "CSS": "#563D7C",
    "R": "#198CE7",
    "Shell": "#89E051",
    "PowerShell": "#012456",
}


def api_get(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-dashboard",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_all_repos() -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        batch = api_get(
            f"https://api.github.com/users/{USERNAME}/repos?type=owner&sort=pushed&per_page=100&page={page}"
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return [r for r in repos if not r.get("private") and not r.get("archived")]


def fetch_user() -> dict:
    return api_get(f"https://api.github.com/users/{USERNAME}")


def fetch_events() -> list[dict]:
    try:
        return api_get(f"https://api.github.com/users/{USERNAME}/events/public?per_page=50")
    except urllib.error.HTTPError:
        return []


def categorize_repo(repo: dict) -> str:
    name = repo["name"].lower()
    desc = (repo.get("description") or "").lower()
    topics = set(t.lower() for t in (repo.get("topics") or []))
    text = f"{name} {desc} {' '.join(topics)}"

    if name == USERNAME.lower():
        return "profile"

    # Explicit portfolio / web app check before broad keyword matches
    if "portfolio" in name or "dashboard" in name or "call-designer" in name:
        return "web"

    # Social media & AI automation skills / agent systems
    if any(
        k in text
        for k in (
            "automation-skills",
            "social-media-automation",
            "claude-skills",
            "agent-skills",
            "mcp",
            "n8n",
            "openclaw",
            "agentic-ai",
            "bellezone",
            "scholarship-ai",
            "automation-hub",
        )
    ):
        return "agents"

    # AI/ML, research, internships, certifications & learning
    if any(
        k in text
        for k in (
            "fyp",
            "forgery",
            "huawei",
            "hccda",
            "internship",
            "robotics",
            "learn-log",
            "jupyter",
            "machine-learning",
            "computer-vision",
            "generative-ai",
        )
    ):
        return "ml_research"

    # Web apps & portfolio
    if any(
        k in text
        for k in (
            "portfolio",
            "dashboard",
            "web-app",
            "call-design",
            "react",
            "nextjs",
            "vite",
        )
    ):
        return "web"

    return "other"


def short_date(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        d = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return d.strftime("%b %d, %Y")
    except ValueError:
        return iso_str[:10]


def truncate(text: str, limit: int = 92) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def build_activity_md(events: list[dict]) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for ev in events:
        etype = ev.get("type", "")
        repo_name = (ev.get("repo") or {}).get("name", "")
        if not repo_name:
            continue
        repo_url = f"https://github.com/{repo_name}"
        short_repo = repo_name.split("/")[-1]
        when = short_date(ev.get("created_at"))
        payload = ev.get("payload") or {}
        entry = None
        key = ""

        if etype == "ReleaseEvent" and payload.get("action") == "published":
            rel = payload.get("release") or {}
            tag = rel.get("tag_name", "release")
            rel_url = rel.get("html_url") or f"{repo_url}/releases"
            entry = f"🏷️ Released [`{tag}`]({rel_url}) in [**{short_repo}**]({repo_url}) — *{when}*"
            key = f"rel:{repo_name}:{tag}"
        elif etype == "CreateEvent":
            ref_type = payload.get("ref_type", "repository")
            ref = payload.get("ref")
            if ref_type == "repository":
                entry = f"🚀 Created repository [**{short_repo}**]({repo_url}) — *{when}*"
                key = f"create_repo:{repo_name}"
            elif ref_type == "tag" and ref:
                entry = f"🔖 Tagged `{ref}` in [**{short_repo}**]({repo_url}) — *{when}*"
                key = f"create_tag:{repo_name}:{ref}"
        elif etype == "PushEvent":
            commits = payload.get("commits") or []
            n = payload.get("size") or len(commits) or 1
            word = "commit" if n == 1 else "commits"
            msg = ""
            if commits:
                first_msg = (commits[-1].get("message") or "").splitlines()[0].strip()
                if first_msg:
                    msg = f" — `{truncate(first_msg, 58)}`"
            entry = f"⚡ Pushed **{n} {word}** to [**{short_repo}**]({repo_url}){msg} *({when})*"
            key = f"push:{repo_name}:{when}"
        elif etype == "PullRequestEvent":
            action = payload.get("action", "updated")
            pr = payload.get("pull_request") or {}
            pr_num = pr.get("number")
            pr_url = pr.get("html_url") or repo_url
            entry = f"🔀 {action.capitalize()} PR [#{pr_num}]({pr_url}) in [**{short_repo}**]({repo_url}) — *{when}*"
            key = f"pr:{repo_name}:{pr_num}:{action}"
        elif etype == "IssuesEvent":
            action = payload.get("action", "updated")
            issue = payload.get("issue") or {}
            inum = issue.get("number")
            iurl = issue.get("html_url") or repo_url
            entry = f"💬 {action.capitalize()} issue [#{inum}]({iurl}) in [**{short_repo}**]({repo_url}) — *{when}*"
            key = f"issue:{repo_name}:{inum}:{action}"

        if entry and key not in seen:
            seen.add(key)
            lines.append(f"- {entry}")
        if len(lines) >= 8:
            break

    if not lines:
        return "_No recent public events found — check back soon!_"
    return "\n".join(lines)


def build_repo_table(repos: list[dict]) -> str:
    header = "| Repository | Focus | Live | Lang | ⭐ | License | Updated |\n| --- | --- | :---: | --- | ---: | :---: | :---: |"
    rows = [header]
    for r in repos:
        name = r["name"]
        url = r["html_url"]
        desc = escape_cell(truncate(r.get("description") or "No description provided.", 82))
        homepage = (r.get("homepage") or "").strip()
        if homepage and not homepage.startswith("http"):
            homepage = f"https://{homepage}"
        if homepage and "github.com/Sohaib-Khattak/" not in homepage:
            live = f"[🚀 Live]({homepage})"
        else:
            live = "—"
        lang = r.get("language") or "Docs"
        stars = r.get("stargazers_count", 0)
        lic = (r.get("license") or {}).get("spdx_id") or "—"
        updated = short_date(r.get("pushed_at") or r.get("updated_at"))
        rows.append(f"| [**{name}**]({url}) | {desc} | {live} | `{lang}` | {stars} | `{lic}` | {updated} |")
    return "\n".join(rows)


def build_repos_md(repos: list[dict]) -> str:
    groups = {
        "agents": ("🤖 AI Agents, Automation & Skills", []),
        "ml_research": ("🧠 AI / ML, Research & Internships", []),
        "web": ("🌐 Web Apps & Portfolio", []),
        "other": ("📦 More Projects", []),
    }
    for r in repos:
        cat = categorize_repo(r)
        if cat == "profile":
            continue
        groups.setdefault(cat, ("📦 More Projects", []))[1].append(r)

    sections: list[str] = []
    for key in ("agents", "ml_research", "web", "other"):
        title, items = groups[key]
        if not items:
            continue
        items.sort(key=lambda x: x.get("pushed_at") or "", reverse=True)
        sections.append(f"#### {title} ({len(items)})\n\n{build_repo_table(items)}")

    return "\n\n".join(sections)


def build_dashboard_svg(user: dict, repos: list[dict], now_utc: dt.datetime) -> str:
    project_repos = [r for r in repos if r["name"].lower() != USERNAME.lower()]
    total_repos = len(repos)
    total_stars = sum(r.get("stargazers_count", 0) for r in repos)
    total_forks = sum(r.get("forks_count", 0) for r in repos)
    followers = user.get("followers", 0)
    mit_count = sum(1 for r in project_repos if (r.get("license") or {}).get("spdx_id"))

    lang_counts = Counter(r.get("language") for r in project_repos if r.get("language"))
    total_lang = sum(lang_counts.values()) or 1
    top_langs = lang_counts.most_common(6)

    latest_repos = sorted(
        project_repos, key=lambda x: x.get("pushed_at") or "", reverse=True
    )[:4]

    pkt = now_utc + dt.timedelta(hours=5)
    updated_label = pkt.strftime("%b %d, %Y · %I:%M %p PKT")

    # Build proportional language bar segments (width 792px)
    bar_x = 34
    bar_w = 792
    bar_segments = []
    cur_x = float(bar_x)
    for idx, (lang, count) in enumerate(top_langs):
        seg_w = (count / total_lang) * bar_w
        if idx == len(top_langs) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        color = LANG_COLORS.get(lang, "#64748B")
        bar_segments.append(
            f'<rect x="{cur_x:.1f}" y="206" width="{max(seg_w, 2):.1f}" height="12" fill="{color}" />'
        )
        cur_x += seg_w

    # Language legend (two rows of 3)
    legend_items = []
    for i, (lang, count) in enumerate(top_langs):
        col = i % 3
        row = i // 3
        lx = 34 + col * 268
        ly = 240 + row * 22
        pct = round((count / total_lang) * 100)
        color = LANG_COLORS.get(lang, "#64748B")
        safe_lang = html.escape(lang)
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}" />'
            f'<text x="{lx + 18}" y="{ly}" fill="#E2E8F0" font-size="12" font-family="Segoe UI, Ubuntu, Arial, sans-serif">{safe_lang}</text>'
            f'<text x="{lx + 220}" y="{ly}" fill="#94A3B8" font-size="12" text-anchor="end" font-family="Segoe UI, Ubuntu, Arial, sans-serif">{count} repos · {pct}%</text>'
        )

    # Latest updated repos pills (2x2 grid)
    recent_cards = []
    for i, r in enumerate(latest_repos):
        col = i % 2
        row = i // 2
        rx = 34 + col * 404
        ry = 310 + row * 48
        rname = html.escape(truncate(r["name"], 34))
        rlang = html.escape(r.get("language") or "Docs")
        rdate = html.escape(short_date(r.get("pushed_at")))
        lcolor = LANG_COLORS.get(r.get("language") or "", "#06B6D4")
        recent_cards.append(
            f'<rect x="{rx}" y="{ry}" width="388" height="38" rx="8" fill="#131D31" stroke="#1E293B" stroke-width="1" />'
            f'<circle cx="{rx + 16}" cy="{ry + 19}" r="4.5" fill="{lcolor}" />'
            f'<text x="{rx + 28}" y="{ry + 23}" fill="#F1F5F9" font-size="12.5" font-weight="600" font-family="Segoe UI, Ubuntu, Arial, sans-serif">{rname}</text>'
            f'<text x="{rx + 374}" y="{ry + 23}" fill="#67E8F9" font-size="11" text-anchor="end" font-family="Segoe UI, Ubuntu, Arial, sans-serif">{rlang} · {rdate}</text>'
        )

    kpis = [
        ("PUBLIC REPOS", str(total_repos), "#06B6D4"),
        ("TOTAL STARS", str(total_stars), "#FBBF24"),
        ("FOLLOWERS", str(followers), "#A78BFA"),
        ("LICENSED (MIT)", f"{mit_count}/{len(project_repos)}", "#34D399"),
    ]
    kpi_cards = []
    for i, (label, val, accent) in enumerate(kpis):
        kx = 34 + i * 202
        kpi_cards.append(
            f'<rect x="{kx}" y="82" width="186" height="84" rx="12" fill="#0F172A" stroke="#1E293B" stroke-width="1.2" />'
            f'<rect x="{kx}" y="82" width="186" height="4" rx="2" fill="{accent}" />'
            f'<text x="{kx + 18}" y="114" fill="#94A3B8" font-size="10.5" font-weight="600" letter-spacing="1.2" font-family="Segoe UI, Ubuntu, Arial, sans-serif">{label}</text>'
            f'<text x="{kx + 18}" y="148" fill="#F8FAFC" font-size="28" font-weight="700" font-family="Segoe UI, Ubuntu, Arial, sans-serif">{val}</text>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="422" viewBox="0 0 860 422" role="img" aria-label="Sohaib Khattak Live GitHub Dashboard">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0B1120" />
      <stop offset="100%" stop-color="#111827" />
    </linearGradient>
    <linearGradient id="accentLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#06B6D4" />
      <stop offset="50%" stop-color="#8B5CF6" />
      <stop offset="100%" stop-color="#10B981" />
    </linearGradient>
    <clipPath id="barClip">
      <rect x="{bar_x}" y="206" width="{bar_w}" height="12" rx="6" />
    </clipPath>
  </defs>

  <rect x="0" y="0" width="860" height="422" rx="16" fill="url(#bg)" stroke="#1E293B" stroke-width="1.5" />
  <rect x="0" y="0" width="860" height="4" rx="2" fill="url(#accentLine)" />

  <!-- Header -->
  <circle cx="44" cy="40" r="6" fill="#10B981">
    <animate attributeName="opacity" values="1;0.35;1" dur="2.2s" repeatCount="indefinite" />
  </circle>
  <text x="60" y="45" fill="#F8FAFC" font-size="18" font-weight="700" font-family="Segoe UI, Ubuntu, Arial, sans-serif">LIVE GITHUB DASHBOARD</text>
  <text x="292" y="44" fill="#64748B" font-size="13" font-family="Segoe UI, Ubuntu, Arial, sans-serif">@{html.escape(USERNAME)}</text>
  <text x="826" y="44" fill="#67E8F9" font-size="11.5" text-anchor="end" font-family="Segoe UI, Ubuntu, Arial, sans-serif">Synced: {html.escape(updated_label)}  ·  Forks: {total_forks}</text>

  <!-- KPI Cards -->
  {''.join(kpi_cards)}

  <!-- Top Languages Bar -->
  <text x="34" y="194" fill="#CBD5E1" font-size="12" font-weight="600" letter-spacing="0.8" font-family="Segoe UI, Ubuntu, Arial, sans-serif">REPOSITORY LANGUAGES</text>
  <rect x="{bar_x}" y="206" width="{bar_w}" height="12" rx="6" fill="#1E293B" />
  <g clip-path="url(#barClip)">
    {''.join(bar_segments)}
  </g>
  {''.join(legend_items)}

  <!-- Recently Updated Repos -->
  <text x="34" y="296" fill="#CBD5E1" font-size="12" font-weight="600" letter-spacing="0.8" font-family="Segoe UI, Ubuntu, Arial, sans-serif">MOST RECENTLY UPDATED WORK</text>
  {''.join(recent_cards)}
</svg>
"""
    return svg


def replace_block(content: str, marker: str, body: str) -> str:
    start = f"<!-- START_{marker} -->"
    end = f"<!-- END_{marker} -->"
    pattern = re.compile(rf"{re.escape(start)}.*?{re.escape(end)}", re.DOTALL)
    replacement = f"{start}\n{body.strip()}\n{end}"
    if not pattern.search(content):
        raise RuntimeError(f"Marker block {start} ... {end} not found in README.md")
    return pattern.sub(lambda _: replacement, content)


def main() -> None:
    now_utc = dt.datetime.now(dt.timezone.utc)
    user = fetch_user()
    repos = fetch_all_repos()
    events = fetch_events()

    SVG_PATH.parent.mkdir(parents=True, exist_ok=True)
    svg = build_dashboard_svg(user, repos, now_utc)
    SVG_PATH.write_text(svg, encoding="utf-8")

    project_count = sum(1 for r in repos if r["name"].lower() != USERNAME.lower())
    total_stars = sum(r.get("stargazers_count", 0) for r in repos)
    pkt = now_utc + dt.timedelta(hours=5)
    ts_str = pkt.strftime("%b %d, %Y %I:%M %p PKT")

    stats_md = (
        '<p align="center">\n'
        f'  <img src="./assets/dashboard.svg" alt="Live GitHub Dashboard for {USERNAME}" width="100%">\n'
        "</p>\n\n"
        '<p align="center">\n'
        f'  <img src="https://img.shields.io/badge/Public%20Projects-{project_count}-06B6D4?style=for-the-badge&logo=github" alt="Public Projects">\n'
        f'  <img src="https://img.shields.io/badge/Total%20Stars-{total_stars}-FBBF24?style=for-the-badge&logo=github" alt="Total Stars">\n'
        f'  <img src="https://img.shields.io/github/followers/{USERNAME}?style=for-the-badge&color=8B5CF6&label=Followers" alt="Followers">\n'
        f'  <img src="https://komarev.com/ghpvc/?username={USERNAME}&style=for-the-badge&color=10B981&label=Profile+Views" alt="Profile Views">\n'
        "</p>\n\n"
        f'<p align="center"><sub>Auto-synced hourly via GitHub Actions · Last updated: <strong>{ts_str}</strong></sub></p>'
    )

    activity_md = build_activity_md(events)
    repos_md = build_repos_md(repos)

    readme = README_PATH.read_text(encoding="utf-8")
    readme = replace_block(readme, "STATS", stats_md)
    readme = replace_block(readme, "ACTIVITY", activity_md)
    readme = replace_block(readme, "REPOS", repos_md)
    README_PATH.write_text(readme, encoding="utf-8")

    print(f"Updated dashboard for {USERNAME}: {len(repos)} repos, {total_stars} stars, {len(events)} events")


if __name__ == "__main__":
    main()
