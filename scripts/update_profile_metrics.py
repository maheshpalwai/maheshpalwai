#!/usr/bin/env python3
"""Generate the profile's glassmorphism metrics SVG from GitHub's API."""

from datetime import datetime, timezone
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
        next_page = re.search(r'<([^>]+)>;\s*rel="next"', link)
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
          contributionCalendar { totalContributions }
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
    }


def render_svg(metrics):
    cards = [
        (f"CONTRIBUTIONS · {metrics['year']} YTD", metrics["contributions"], "#9d70ff"),
        (f"COMMITS · {metrics['year']} YTD", metrics["commits"], "#6c9cff"),
        (f"PULL REQUESTS · {metrics['year']} YTD", metrics["pull_requests"], "#40e0d0"),
        (f"CODE REVIEWS · {metrics['year']} YTD", metrics["reviews"], "#f078a8"),
        (f"ISSUES · {metrics['year']} YTD", metrics["issues"], "#ffc46b"),
        ("PUBLIC REPOSITORIES", metrics["repositories"], "#9d70ff"),
        ("STARS", metrics["stars"], "#6c9cff"),
        ("FORKS", metrics["forks"], "#40e0d0"),
        ("FOLLOWERS", metrics["followers"], "#f078a8"),
    ]
    parts = []
    for index, (label, value, accent) in enumerate(cards):
        column, row = index % 3, index // 3
        x, y = 44 + column * 378, 112 + row * 112
        parts.append(f'''      <g font-family="Arial,sans-serif">
        <rect x="{x}" y="{y}" width="356" height="96" rx="17" fill="url(#glass)" stroke="#fff" stroke-opacity=".18"/>
        <rect x="{x + 18}" y="{y + 18}" width="28" height="3" rx="1.5" fill="{accent}"/>
        <text x="{x + 18}" y="{y + 43}" fill="#b9bbd5" font-size="11" font-weight="700" letter-spacing="1.4">{label}</text>
        <text x="{x + 18}" y="{y + 78}" fill="#f7f6ff" font-size="31" font-weight="700">{value:,}</text>
        <circle cx="{x + 324}" cy="{y + 72}" r="11" fill="{accent}" fill-opacity=".17"/>
        <path d="M{x + 320} {y + 72}h8m-4-4 4 4-4 4" fill="none" stroke="{accent}" stroke-width="1.5"/>
      </g>''')
    cards_svg = "\n".join(parts)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="480" viewBox="0 0 1200 480" role="img" aria-labelledby="title desc">
  <title id="title">GitHub metrics for Mahesh Palwai</title>
  <desc id="desc">A glassmorphism dashboard of GitHub contributions, repository, and community metrics. Updated {metrics['updated']}.</desc>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#0a0b1c"/><stop offset=".55" stop-color="#171338"/><stop offset="1" stop-color="#082a39"/></linearGradient>
    <linearGradient id="glass" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fff" stop-opacity=".14"/><stop offset="1" stop-color="#fff" stop-opacity=".045"/></linearGradient>
    <linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#9d70ff"/><stop offset=".55" stop-color="#6c9cff"/><stop offset="1" stop-color="#40e0d0"/></linearGradient>
    <radialGradient id="glow"><stop stop-color="#795cff" stop-opacity=".32"/><stop offset="1" stop-color="#795cff" stop-opacity="0"/></radialGradient>
    <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#d7d6ff" stroke-opacity=".045"/></pattern>
    <filter id="blur"><feGaussianBlur stdDeviation="34"/></filter>
    <clipPath id="round"><rect width="1200" height="480" rx="24"/></clipPath>
  </defs>
  <g clip-path="url(#round)">
    <rect width="1200" height="480" fill="url(#bg)"/><rect width="1200" height="480" fill="url(#grid)"/>
    <ellipse cx="1090" cy="80" rx="230" ry="130" fill="url(#glow)" filter="url(#blur)"/>
    <ellipse cx="130" cy="430" rx="220" ry="120" fill="#11c5bd" fill-opacity=".13" filter="url(#blur)"/>
    <text x="44" y="52" fill="#f4f3ff" font-family="Arial,sans-serif" font-size="25" font-weight="700">GitHub activity snapshot</text>
    <text x="46" y="77" fill="#aeb0d0" font-family="Arial,sans-serif" font-size="11" font-weight="700" letter-spacing="1.7">LIVE PROFILE METRICS · UPDATED {metrics['updated']}</text>
    <rect x="44" y="94" width="1112" height="2" rx="1" fill="url(#shine)" fill-opacity=".75"/>
{cards_svg}
    <text x="44" y="462" fill="#9295b6" font-family="Arial,sans-serif" font-size="10" letter-spacing="1.1">CONTRIBUTION COUNTS RESET EACH YEAR · PUBLIC REPOSITORY METRICS ARE ALL-TIME</text>
    <text x="1156" y="462" fill="#9295b6" font-family="Arial,sans-serif" font-size="10" text-anchor="end">MAHESHPALWAI</text>
  </g>
</svg>
'''


def main():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("Set GH_TOKEN or GITHUB_TOKEN to read GitHub GraphQL metrics")
    metrics = collect_metrics(token)
    svg = render_svg(metrics)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"Updated {OUTPUT} with GitHub metrics for {metrics['updated']}")


if __name__ == "__main__":
    main()
