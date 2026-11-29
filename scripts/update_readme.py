#!/usr/bin/env python3
"""Regenerate dynamic public sections in README.md from the GitHub REST API.

Uses only the Python standard library and public repository metadata for a
single GitHub account. Does not inject timestamps so scheduled workflow runs
only produce a git diff when repository data or public metrics actually change.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "EEMEEMMEEx").strip() or "EEMEEMMEEx"
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
README_PATH = Path(__file__).resolve().parent.parent / "README.md"
MAX_RECENT_REPOS = 6
MIN_DESCRIPTION_LENGTH = 15

RECENT_START = "<!-- RECENT_REPOS:START -->"
RECENT_END = "<!-- RECENT_REPOS:END -->"
STATS_START = "<!-- PROFILE_STATS:START -->"
STATS_END = "<!-- PROFILE_STATS:END -->"


def github_get(url: str) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"GitHub API {exc.code} for {url}: {body}") from exc


def fetch_public_repos(username: str) -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        query = urllib.parse.urlencode(
            {
                "type": "owner",
                "sort": "pushed",
                "direction": "desc",
                "per_page": 100,
                "page": page,
            }
        )
        batch = github_get(f"https://api.github.com/users/{username}/repos?{query}")
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def sanitize_cell(text: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip().replace("|", "\\|")
    if len(cleaned) > max_len:
        cut = cleaned[: max_len - 3].rsplit(" ", 1)[0].rstrip(" ,;:-.")
        cleaned = (cut or cleaned[: max_len - 3].rstrip()) + "..."
    return cleaned


def build_recent_repos_table(repos: list[dict], username: str) -> str:
    eligible: list[dict] = []
    for repo in repos:
        if repo.get("private") or repo.get("fork") or repo.get("archived"):
            continue
        name = (repo.get("name") or "").strip()
        if not name or name.lower() == username.lower():
            continue
        desc = (repo.get("description") or "").strip()
        if len(desc) < MIN_DESCRIPTION_LENGTH or desc.lower() == name.lower():
            continue
        eligible.append(repo)

    eligible.sort(key=lambda r: r.get("pushed_at") or "", reverse=True)
    selected = eligible[:MAX_RECENT_REPOS]

    lines = [
        "| Repository | Language | Stars | Last Push | Description |",
        "| :--- | :--- | :---: | :---: | :--- |",
    ]
    for repo in selected:
        name = repo["name"]
        url = repo["html_url"]
        language = repo.get("language") or "—"
        stars = int(repo.get("stargazers_count") or 0)
        pushed = (repo.get("pushed_at") or "")[:10] or "—"
        desc = sanitize_cell(repo.get("description") or "")
        lines.append(
            f"| **[{name}]({url})** | `{language}` | {stars} | `{pushed}` | {desc} |"
        )
    return "\n".join(lines)


def build_profile_stats_badges(user: dict, repos: list[dict], username: str) -> str:
    own_public = [
        r
        for r in repos
        if not r.get("private") and not r.get("fork")
    ]
    own_projects = [
        r for r in own_public if (r.get("name") or "").lower() != username.lower()
    ]
    total_stars = sum(int(r.get("stargazers_count") or 0) for r in own_public)
    public_repos = int(user.get("public_repos") or len(repos))
    followers = int(user.get("followers") or 0)

    badges = [
        f'  <img src="https://img.shields.io/badge/Public_Repos-{public_repos}-0ea5e9?style=flat-square" alt="Public Repos: {public_repos}" />',
        f'  <img src="https://img.shields.io/badge/Original_Projects-{len(own_projects)}-6366f1?style=flat-square" alt="Original Projects: {len(own_projects)}" />',
        f'  <img src="https://img.shields.io/badge/Public_Stars-{total_stars}-f59e0b?style=flat-square" alt="Public Stars: {total_stars}" />',
        f'  <img src="https://img.shields.io/badge/Followers-{followers}-10b981?style=flat-square" alt="Followers: {followers}" />',
    ]
    return "\n".join(['<p align="center">', *badges, "</p>"])


def replace_section(content: str, start_marker: str, end_marker: str, body: str) -> str:
    pattern = re.compile(
        rf"({re.escape(start_marker)}\n).*?(\n{re.escape(end_marker)})",
        re.DOTALL,
    )
    if not pattern.search(content):
        raise RuntimeError(f"Missing required markers: {start_marker} .. {end_marker}")
    return pattern.sub(rf"\g<1>{body}\g<2>", content, count=1)


def main() -> int:
    user = github_get(f"https://api.github.com/users/{USERNAME}")
    if not isinstance(user, dict):
        raise RuntimeError("Unexpected GitHub user payload")
    repos = fetch_public_repos(USERNAME)

    recent_table = build_recent_repos_table(repos, USERNAME)
    stats_badges = build_profile_stats_badges(user, repos, USERNAME)

    original = README_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    updated = replace_section(original, RECENT_START, RECENT_END, recent_table)
    updated = replace_section(updated, STATS_START, STATS_END, stats_badges)

    if updated != original:
        README_PATH.write_text(updated, encoding="utf-8", newline="\n")
        print("README.md updated.")
    else:
        print("README.md already up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
