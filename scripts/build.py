#!/usr/bin/env python3
"""Fetch GitHub star counts and build README.md + docs/index.html.

用法:
    python scripts/build.py                 # 联网抓取星标并生成
    python scripts/build.py --offline       # 只用 data/stars.json 缓存
    python scripts/build.py --validate-only # 只校验 data/projects.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "projects.json"
CACHE_FILE = ROOT / "data" / "stars.json"
README_TEMPLATE = ROOT / "scripts" / "README.template.md"
SITE_TEMPLATE = ROOT / "scripts" / "site.template.html"
README_FILE = ROOT / "README.md"
SITE_DIR = ROOT / "docs"
SITE_FILE = SITE_DIR / "index.html"
TZ = timezone(timedelta(hours=8))
REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class RepoNotFound(RuntimeError):
    """仓库不存在（404）。"""


def load_data() -> tuple[dict, int]:
    with DATA_FILE.open(encoding="utf-8") as fh:
        data = json.load(fh)

    categories = data.get("categories")
    if not isinstance(categories, list) or not categories:
        raise SystemExit("data/projects.json: categories 必须是非空数组")

    seen_ids: set[str] = set()
    seen_repos: set[str] = set()
    count = 0

    for cat in categories:
        for key in ("id", "emoji", "name", "tagline", "projects"):
            if key not in cat:
                raise SystemExit(f"data/projects.json: 分类缺少字段 {key!r}: {cat!r}")
        if not re.match(r"^[a-z0-9-]+$", str(cat["id"])):
            raise SystemExit(f"data/projects.json: 分类 id 只能包含小写字母、数字和短横线: {cat['id']!r}")
        if cat["id"] in seen_ids:
            raise SystemExit(f"data/projects.json: 分类 id 重复: {cat['id']}")
        seen_ids.add(cat["id"])

        projects = cat["projects"]
        if not isinstance(projects, list) or not projects:
            raise SystemExit(f"data/projects.json: 分类 {cat['id']} 的 projects 不能为空")

        for proj in projects:
            repo = str(proj.get("repo", "")).strip()
            desc = str(proj.get("desc", "")).strip()
            if not REPO_SLUG_RE.match(repo):
                raise SystemExit(f"data/projects.json: 仓库格式应为 owner/repo: {repo!r}")
            if repo.lower() in seen_repos:
                raise SystemExit(f"data/projects.json: 仓库重复: {repo}")
            if not desc:
                raise SystemExit(f"data/projects.json: 仓库 {repo} 缺少描述")
            seen_repos.add(repo.lower())
            count += 1

    return data, count


def load_cache() -> dict[str, int]:
    if not CACHE_FILE.exists():
        return {}
    try:
        raw = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"data/stars.json 不是合法 JSON: {exc}") from exc
    return {str(k): int(v) for k, v in raw.items()}


def fetch_stars(repo: str, token: str | None) -> int:
    url = f"https://api.github.com/repos/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "open-source-gems-builder",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    last_error: Exception | None = None
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.load(response)
            return int(payload["stargazers_count"])
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code == 404:
                raise RepoNotFound(repo) from exc
            if exc.code in (403, 429):
                if attempt == 3:
                    raise RuntimeError(f"API 限流（HTTP {exc.code}）") from exc
                reset = exc.headers.get("X-RateLimit-Reset", "")
                wait = 30
                if reset.isdigit():
                    wait = max(5, min(60, int(reset) - int(time.time()) + 1))
                time.sleep(wait)
                continue
            if 500 <= exc.code < 600 and attempt < 3:
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == 3:
                raise RuntimeError(f"网络错误: {exc.reason}") from exc
            time.sleep(3 * (attempt + 1))

    raise RuntimeError(f"获取失败: {last_error}")


def fmt_stars(stars: int) -> str:
    if stars >= 10000:
        return f"{stars / 10000:.1f} 万"
    if stars >= 1000:
        return f"{stars / 1000:.1f} k"
    return str(stars)


def fmt_total(stars: int) -> str:
    if stars >= 10000:
        return f"{stars / 10000:,.0f} 万"
    return f"{stars:,}"


def resolve_owner(args: argparse.Namespace) -> str:
    if args.owner:
        return args.owner.strip()
    repo_env = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo_env:
        return repo_env.split("/", 1)[0]
    if README_FILE.exists():
        match = re.search(
            r"github\.com/([A-Za-z0-9_.-]+)/open-source-gems",
            README_FILE.read_text(encoding="utf-8"),
        )
        if match:
            return match.group(1)
    return "YOUR_GITHUB_USERNAME"


def build_markdown(data: dict, stars: dict[str, int], owner: str, updated: str) -> str:
    toc_lines: list[str] = []
    content_lines: list[str] = []

    for cat in data["categories"]:
        projects = sorted(
            cat["projects"],
            key=lambda item: (-stars[item["repo"]], item["repo"].lower()),
        )
        toc_lines.append(
            f'- [{cat["emoji"]} {cat["name"]}](#{cat["id"]}) · {len(projects)} 个'
        )

        content_lines.extend(
            [
                f'<a id="{cat["id"]}"></a>',
                "",
                f'## {cat["emoji"]} {cat["name"]}',
                "",
            ]
        )
        if cat.get("tagline"):
            content_lines.extend([f'> {cat["tagline"]}', ""])

        content_lines.extend(
            [
                "| 项目 | 星标 | 一句话介绍 |",
                "| --- | ---: | --- |",
            ]
        )
        for project in projects:
            repo = project["repo"]
            desc = project["desc"].replace("|", "\\|")
            content_lines.append(
                f'| [{repo}](https://github.com/{repo}) | ⭐ {fmt_stars(stars[repo])} | {desc} |'
            )

        content_lines.extend(["", "[↑ 返回目录](#toc)", "", "---", ""])

    total_projects = sum(len(cat["projects"]) for cat in data["categories"])
    total_stars = sum(stars.values())

    replacements = {
        "OWNER": owner,
        "TOTAL_PROJECTS": str(total_projects),
        "TOTAL_STARS": fmt_total(total_stars),
        "TOTAL_CATEGORIES": str(len(data["categories"])),
        "UPDATED_AT": updated,
        "TOC": "\n".join(toc_lines),
        "CONTENT": "\n".join(content_lines).rstrip(),
    }

    template = README_TEMPLATE.read_text(encoding="utf-8")
    for key, value in replacements.items():
        template = template.replace("{{" + key + "}}", value)

    leftovers = re.findall(r"\{\{[A-Z_]+\}\}", template)
    if leftovers:
        raise SystemExit(f"README 模板存在未替换的占位符: {', '.join(sorted(set(leftovers)))}")

    return template


def build_site(data: dict, stars: dict[str, int], owner: str, updated: str) -> str:
    total_projects = sum(len(cat["projects"]) for cat in data["categories"])
    total_stars = sum(stars.values())

    payload = {
        "owner": owner,
        "repo": "open-source-gems",
        "updated": updated,
        "totals": {
            "projects": total_projects,
            "stars": total_stars,
            "categories": len(data["categories"]),
        },
        "categories": [
            {
                "id": cat["id"],
                "emoji": cat["emoji"],
                "name": cat["name"],
                "tagline": cat["tagline"],
                "projects": [
                    {
                        "repo": project["repo"],
                        "desc": project["desc"],
                        "stars": stars[project["repo"]],
                    }
                    for project in sorted(
                        cat["projects"],
                        key=lambda item: (-stars[item["repo"]], item["repo"].lower()),
                    )
                ],
            }
            for cat in data["categories"]
        ],
    }

    template = SITE_TEMPLATE.read_text(encoding="utf-8")
    template = template.replace("{{OWNER}}", owner)
    template = template.replace(
        "__GEMS_DATA__",
        json.dumps(payload, ensure_ascii=False, indent=2),
    )
    return template


def main() -> None:
    parser = argparse.ArgumentParser(description="生成开源宝藏清单 README 与网页")
    parser.add_argument("--offline", action="store_true", help="只使用 data/stars.json 缓存，不访问网络")
    parser.add_argument("--validate-only", action="store_true", help="仅校验数据文件")
    parser.add_argument("--owner", help="GitHub 用户名，用于徽章与链接")
    parser.add_argument("--token", help="GitHub Token（默认读取 GITHUB_TOKEN / GH_TOKEN）")
    parser.add_argument("--sleep", type=float, default=0.15, help="每次 API 请求的间隔秒数")
    parser.add_argument("--date", help="覆盖更新日期，格式 YYYY-MM-DD")
    args = parser.parse_args()

    data, project_count = load_data()

    if args.validate_only:
        print(f"OK: {len(data['categories'])} 个分类，{project_count} 个项目")
        return

    owner = resolve_owner(args)
    token = args.token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    cache = load_cache()
    stars: dict[str, int] = {}
    errors: list[str] = []
    fetched = 0

    for cat in data["categories"]:
        for project in cat["projects"]:
            repo = project["repo"]
            if args.offline:
                if repo not in cache:
                    errors.append(f"{repo}: 离线模式下缺少缓存，请先联网运行一次")
                else:
                    stars[repo] = int(cache[repo])
                continue

            try:
                stars[repo] = fetch_stars(repo, token)
                cache[repo] = stars[repo]
                fetched += 1
                time.sleep(max(0.0, args.sleep))
            except RepoNotFound:
                errors.append(f"{repo}: 仓库不存在或已无法访问")
            except Exception as exc:  # noqa: BLE001 - 需要汇总所有失败
                if repo in cache:
                    stars[repo] = int(cache[repo])
                    print(f"警告: {repo} 获取失败，使用缓存值 ({exc})", file=sys.stderr)
                else:
                    errors.append(f"{repo}: {exc}")

    if errors:
        print("以下项目处理失败：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        raise SystemExit(1)

    updated = args.date or datetime.now(TZ).strftime("%Y-%m-%d")

    current_cache = {
        project["repo"]: stars[project["repo"]]
        for cat in data["categories"]
        for project in cat["projects"]
    }
    CACHE_FILE.write_text(
        json.dumps(current_cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    README_FILE.write_text(
        build_markdown(data, stars, owner, updated),
        encoding="utf-8",
    )

    SITE_DIR.mkdir(parents=True, exist_ok=True)
    SITE_FILE.write_text(
        build_site(data, stars, owner, updated),
        encoding="utf-8",
    )
    (SITE_DIR / ".nojekyll").touch()

    total_stars = sum(stars.values())
    print(
        f"完成: {len(data['categories'])} 个分类，{project_count} 个项目，"
        f"合计 {total_stars:,} 星（本次抓取 {fetched} 个）"
    )
    print(f"输出: {README_FILE}")
    print(f"输出: {SITE_FILE}")


if __name__ == "__main__":
    main()
