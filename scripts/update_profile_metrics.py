#!/usr/bin/env python3
"""Generate the profile's glass analytics dashboard from GitHub's API."""

from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

OWNER = "maheshpalwai"
API = "https://api.github.com"
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "profile-metrics.svg"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
LANGUAGE_COLORS = ("#15b8ef", "#0c8af2", "#796bff", "#35d9cb", "#ffbd67", "#fa7f9d")


def request_json(url, payload=None, token=None):
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "maheshpalwai-profile-metrics",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response), response.headers.get("Link", "")
    except (HTTPError, URLError) as error:
        raise RuntimeError(f"GitHub API request failed for {url}: {error}") from error


def collect_metrics(token):
    profile, _ = request_json(f"{API}/users/{OWNER}", token=token)
    repositories = []
    url = f"{API}/users/{OWNER}/repos?{urlencode({'per_page': 100, 'type': 'owner', 'sort': 'updated'})}"
    while url:
        page, link = request_json(url, token=token)
        repositories.extend(page)
        next_page = re.search(r'<([^>]+)>;\\s*rel="next"', link)
        url = next_page.group(1) if next_page else None

    now = datetime.now(timezone.utc)
    start = datetime(now.year, 1, 1, tzinfo=timezone.utc)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalIssueContributions
          totalPullRequestContributions
          totalPullRequestReviewContributions
          contributionCalendar {
            totalContributions
            weeks { contributionDays { contributionCount date } }
          }
        }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
          nodes { languages(first: 10, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } } }
        }
      }
    }
    """
    result, _ = request_json(
        f"{API}/graphql",
        {
            "query": query,
            "variables": {
                "login": OWNER,
                "from": start.isoformat().replace("+00:00", "Z"),
                "to": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            },
        },
        token,
    )
    if result.get("errors"):
        raise RuntimeError(f"GitHub GraphQL query failed: {result['errors']}")
    user = result.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub returned no user data for {OWNER}")

    contributions = user["contributionsCollection"]
    monthly = [0] * 12
    for week in contributions["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            date = datetime.strptime(day["date"], "%Y-%m-%d")
            if date.year == now.year:
                monthly[date.month - 1] += day["contributionCount"]

    language_totals = {}
    for repository in user["repositories"]["nodes"]:
        for edge in repository["languages"]["edges"]:
            name = edge["node"]["name"]
            language_totals[name] = language_totals.get(name, 0) + edge["size"]
    languages = sorted(language_totals.items(), key=lambda item: item[1], reverse=True)[:5]

    return {
        "year": now.year,
        "updated": now.date().isoformat(),
        "contributions": contributions["contributionCalendar"]["totalContributions"],
        "commits": contributions["totalCommitContributions"],
        "pull_requests": contributions["totalPullRequestContributions"],
        "reviews": contributions["totalPullRequestReviewContributions"],
        "issues": contributions["totalIssueContributions"],
        "repositories": profile["public_repos"],
        "stars": sum(repo["stargazers_count"] for repo in repositories),
        "forks": sum(repo["forks_count"] for repo in repositories),
        "followers": profile["followers"],
        "monthly": monthly,
        "languages": languages,
    }


def render_chart(metrics):
    bars = []
    values = metrics["monthly"]
    maximum = max(values, default=0)
    for index, value in enumerate(values):
        x = 164 + index * 47
        height = max(3, round(value / maximum * 150)) if maximum else 3
        y = 488 - height
        bars.append(f'''      <rect x="{x}" y="{y}" width="28" height="{height}" rx="7" fill="url(#bar)" opacity="{0.48 + 0.52 * value / maximum if maximum else 0.35:.2f}"/>
      <text x="{x + 14}" y="510" text-anchor="middle" fill="#8795a7" font-family="Arial,sans-serif" font-size="10">{MONTHS[index]}</text>''')
        if value:
            bars.append(f'      <text x="{x + 14}" y="{y - 8}" text-anchor="middle" fill="#eaf6ff" font-family="Arial,sans-serif" font-size="10" font-weight="700">{value}</text>')

    languages = metrics["languages"]
    total_bytes = sum(size for _, size in languages)
    if total_bytes:
        shown_languages = languages[:4]
        if len(languages) > 4:
            shown_languages.append(("Other", sum(size for _, size in languages[4:])))
    else:
        shown_languages = [("No language data", 1)]
        total_bytes = 1
    circumference = 2 * 3.141592653589793 * 67
    offset = 0.0
    ring = []
    legend = []
    for index, (name, size) in enumerate(shown_languages):
        portion = size / total_bytes
        length = circumference * portion
        color = LANGUAGE_COLORS[index % len(LANGUAGE_COLORS)]
        ring.append(f'      <circle cx="978" cy="392" r="67" fill="none" stroke="{color}" stroke-width="15" stroke-dasharray="{length:.2f} {circumference - length:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 978 392)"/>')
        offset += length
        y = 501 + index * 22
        label = html.escape(name)
        legend.append(f'''      <circle cx="834" cy="{y - 4}" r="4" fill="{color}"/>
      <text x="847" y="{y}" fill="#c9d4df" font-family="Arial,sans-serif" font-size="11">{label}</text>
      <text x="1127" y="{y}" text-anchor="end" fill="#8fa0b1" font-family="Arial,sans-serif" font-size="10">{portion:.0%}</text>''')

    bottom_stats = [
        ("COMMITS", metrics["commits"], "#16b8ef"),
        ("PULL REQUESTS", metrics["pull_requests"], "#1a8cf3"),
        ("CODE REVIEWS", metrics["reviews"], "#796bff"),
        ("ISSUES", metrics["issues"], "#35d9cb"),
        ("STARS", metrics["stars"], "#ffbd67"),
        ("FORKS", metrics["forks"], "#fa7f9d"),
    ]
    stats_svg = []
    for index, (label, value, color) in enumerate(bottom_stats):
        x = 112 + index * 180
        stats_svg.append(f'''    <g font-family="Arial,sans-serif">
      <rect x="{x}" y="590" width="168" height="54" rx="13" fill="url(#glass)" stroke="#fff" stroke-opacity=".14"/>
      <circle cx="{x + 16}" cy="608" r="3" fill="{color}"/>
      <text x="{x + 27}" y="611" fill="#9cabb9" font-size="9" font-weight="700" letter-spacing="1">{label}</text>
      <text x="{x + 16}" y="632" fill="#f4f8fc" font-size="17" font-weight="700">{value:,}</text>
    </g>''')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="670" viewBox="0 0 1200 670" role="img" aria-labelledby="title desc">
  <title id="title">GitHub metrics for Mahesh Palwai</title>
  <desc id="desc">A dark glassmorphism analytics dashboard with monthly contributions, language composition, commits, pull requests, reviews, issues, repositories, stars, forks, and followers. Updated {metrics['updated']}.</desc>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#181b22"/><stop offset=".58" stop-color="#202832"/><stop offset="1" stop-color="#102a39"/></linearGradient>
    <linearGradient id="glass" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fff" stop-opacity=".14"/><stop offset="1" stop-color="#fff" stop-opacity=".035"/></linearGradient>
    <linearGradient id="bar" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#65f5ff"/><stop offset=".35" stop-color="#18c8ed"/><stop offset="1" stop-color="#0871f5"/></linearGradient>
    <linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#0877f9"/><stop offset="1" stop-color="#27dedc"/></linearGradient>
    <radialGradient id="glow"><stop stop-color="#168dff" stop-opacity=".3"/><stop offset="1" stop-color="#168dff" stop-opacity="0"/></radialGradient>
    <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#d7eaff" stroke-opacity=".04"/></pattern>
    <filter id="blur"><feGaussianBlur stdDeviation="35"/></filter>
    <clipPath id="round"><rect width="1200" height="670" rx="24"/></clipPath>
  </defs>
  <g clip-path="url(#round)">
    <rect width="1200" height="670" fill="url(#bg)"/><rect width="1200" height="670" fill="url(#grid)"/>
    <ellipse cx="1040" cy="110" rx="260" ry="190" fill="url(#glow)" filter="url(#blur)"/>
    <ellipse cx="110" cy="600" rx="230" ry="150" fill="#17c8d8" fill-opacity=".08" filter="url(#blur)"/>

    <rect x="18" y="20" width="72" height="630" rx="22" fill="#080c13" fill-opacity=".38" stroke="#fff" stroke-opacity=".1"/>
    <rect x="34" y="38" width="40" height="40" rx="13" fill="url(#shine)"/>
    <text x="54" y="65" text-anchor="middle" fill="#fff" font-family="Arial,sans-serif" font-size="20" font-weight="700">M</text>
    <g fill="none" stroke="#8795a8" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
      <path d="M45 115h18v16H45zM45 121h18M51 115v16M57 115v16"/>
      <path d="M46 164h16M46 164l5-6M46 164l5 6M62 164l-5-6M62 164l-5 6"/>
      <circle cx="54" cy="210" r="9"/><path d="M54 204v12M48 210h12"/>
      <path d="M45 253h18v15H45zM49 249h10v4M49 259h10"/>
    </g>
    <rect x="28" y="286" width="52" height="49" rx="15" fill="url(#shine)" fill-opacity=".22" stroke="#55d9ff" stroke-opacity=".55"/>
    <g fill="#89efff"><rect x="43" y="300" width="7" height="7" rx="2"/><rect x="54" y="300" width="7" height="7" rx="2"/><rect x="43" y="311" width="7" height="7" rx="2"/><rect x="54" y="311" width="7" height="7" rx="2"/></g>
    <circle cx="54" cy="608" r="17" fill="url(#shine)"/><text x="54" y="612" text-anchor="middle" fill="#fff" font-family="Arial,sans-serif" font-size="10" font-weight="700">MP</text>

    <text x="112" y="47" fill="#f5f8fc" font-family="Arial,sans-serif" font-size="23" font-weight="700">GitHub overview</text>
    <text x="113" y="69" fill="#91a0b0" font-family="Arial,sans-serif" font-size="11">Your open-source activity at a glance</text>
    <rect x="1012" y="30" width="150" height="34" rx="17" fill="url(#glass)" stroke="#fff" stroke-opacity=".16"/>
    <circle cx="1031" cy="47" r="4" fill="#42dfb2"/>
    <text x="1043" y="51" fill="#d7e2eb" font-family="Arial,sans-serif" font-size="10" font-weight="700" letter-spacing=".7">UPDATED {metrics['updated']}</text>

    <g font-family="Arial,sans-serif">
      <rect x="112" y="91" width="332" height="100" rx="17" fill="url(#glass)" stroke="#fff" stroke-opacity=".19"/>
      <rect x="112" y="91" width="332" height="2" rx="1" fill="url(#shine)"/>
      <rect x="130" y="110" width="30" height="30" rx="9" fill="#168dff" fill-opacity=".22"/><path d="M138 130v-8l7-6 7 6v8h-5v-6h-4v6z" fill="#71deff"/>
      <text x="172" y="121" fill="#abb9c8" font-size="10" font-weight="700" letter-spacing="1.2">CONTRIBUTIONS · {metrics['year']} YTD</text>
      <text x="130" y="166" fill="#f6f9fc" font-size="30" font-weight="700">{metrics['contributions']:,}</text>
      <text x="234" y="165" fill="#62dfca" font-size="10" font-weight="700">ACTIVITY</text>

      <rect x="464" y="91" width="332" height="100" rx="17" fill="url(#glass)" stroke="#fff" stroke-opacity=".19"/>
      <rect x="464" y="91" width="332" height="2" rx="1" fill="#17c5e8"/>
      <rect x="482" y="110" width="30" height="30" rx="9" fill="#17c5e8" fill-opacity=".18"/><path d="M490 119h14v12h-14zM493 116h8" fill="none" stroke="#71e7f2" stroke-width="1.5"/>
      <text x="524" y="121" fill="#abb9c8" font-size="10" font-weight="700" letter-spacing="1.2">PUBLIC REPOSITORIES</text>
      <text x="482" y="166" fill="#f6f9fc" font-size="30" font-weight="700">{metrics['repositories']:,}</text>
      <text x="557" y="165" fill="#62dfca" font-size="10" font-weight="700">PROJECTS</text>

      <rect x="816" y="91" width="346" height="100" rx="17" fill="url(#glass)" stroke="#fff" stroke-opacity=".19"/>
      <rect x="816" y="91" width="346" height="2" rx="1" fill="#846fff"/>
      <rect x="834" y="110" width="30" height="30" rx="9" fill="#846fff" fill-opacity=".2"/><path d="M849 134s-9-5-9-11a5 5 0 0 1 9-3 5 5 0 0 1 9 3c0 6-9 11-9 11z" fill="#b9adff"/>
      <text x="876" y="121" fill="#abb9c8" font-size="10" font-weight="700" letter-spacing="1.2">FOLLOWERS</text>
      <text x="834" y="166" fill="#f6f9fc" font-size="30" font-weight="700">{metrics['followers']:,}</text>
      <text x="909" y="165" fill="#62dfca" font-size="10" font-weight="700">COMMUNITY</text>
    </g>

    <rect x="112" y="210" width="672" height="360" rx="19" fill="url(#glass)" stroke="#fff" stroke-opacity=".17"/>
    <text x="136" y="246" fill="#f1f5fa" font-family="Arial,sans-serif" font-size="15" font-weight="700">Contribution activity</text>
    <text x="136" y="267" fill="#94a2b1" font-family="Arial,sans-serif" font-size="10">Monthly contributions · {metrics['year']}</text>
    <rect x="685" y="228" width="76" height="25" rx="12" fill="#18c9e8" fill-opacity=".15" stroke="#18c9e8" stroke-opacity=".27"/>
    <text x="723" y="245" text-anchor="middle" fill="#83e8f4" font-family="Arial,sans-serif" font-size="10" font-weight="700">{metrics['contributions']:,} TOTAL</text>
    <path d="M151 325H756M151 380H756M151 435H756M151 490H756" stroke="#c6d9eb" stroke-opacity=".09" stroke-dasharray="3 6"/>
    <text x="145" y="329" text-anchor="end" fill="#778899" font-family="Arial,sans-serif" font-size="9">{maximum:,}</text>
{chr(10).join(bars)}

    <rect x="800" y="210" width="362" height="360" rx="19" fill="url(#glass)" stroke="#fff" stroke-opacity=".17"/>
    <text x="824" y="246" fill="#f1f5fa" font-family="Arial,sans-serif" font-size="15" font-weight="700">Language mix</text>
    <text x="824" y="267" fill="#94a2b1" font-family="Arial,sans-serif" font-size="10">By code volume in public repositories</text>
    <circle cx="978" cy="392" r="67" fill="none" stroke="#fff" stroke-opacity=".08" stroke-width="15"/>
{chr(10).join(ring)}
    <text x="978" y="389" text-anchor="middle" fill="#f5f8fc" font-family="Arial,sans-serif" font-size="24" font-weight="700">{len(languages)}</text>
    <text x="978" y="407" text-anchor="middle" fill="#9aabbb" font-family="Arial,sans-serif" font-size="9" font-weight="700" letter-spacing="1">LANGUAGES</text>
{chr(10).join(legend)}

{chr(10).join(stats_svg)}
    <text x="112" y="660" fill="#8b9aaa" font-family="Arial,sans-serif" font-size="9" letter-spacing=".6">YEAR-TO-DATE CONTRIBUTIONS  ·  ALL-TIME PUBLIC REPOSITORY TOTALS</text>
    <text x="1162" y="660" text-anchor="end" fill="#8b9aaa" font-family="Arial,sans-serif" font-size="9">MAHESHPALWAI</text>
  </g>
</svg>
'''


def main():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("Set GH_TOKEN or GITHUB_TOKEN to read GitHub GraphQL metrics")
    metrics = collect_metrics(token)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render_chart(metrics), encoding="utf-8")
    print(f"Updated {OUTPUT} with GitHub metrics for {metrics['updated']}")


if __name__ == "__main__":
    main()
