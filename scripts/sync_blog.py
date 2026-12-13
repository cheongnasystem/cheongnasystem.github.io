#!/usr/bin/env python3
"""네이버 블로그 RSS 두 곳을 읽어 index.html 의 '최근 시공사례 블로그' 블록을 다시 쓴다.

- 청라시스템 열쇠전문(this9163), 인천열쇠전문(this9162) 각각 최신 글 3건(총 6건)
- RSS에 실제로 있는 글만 사용한다(제목·링크·작성일 그대로). 지어내는 값은 없다.
- 갱신 대상: <!-- BLOG_POSTS_START --> ~ <!-- BLOG_POSTS_END --> 사이 카드 HTML,
  <script type="application/ld+json" id="blog-jsonld"> 안의 ItemList 구조화 데이터.
- 표준 라이브러리만 쓴다. GitHub Actions 에서 pip 설치 없이 바로 실행된다.

사용법:
    python3 scripts/sync_blog.py            # 갱신 (변경 없으면 파일 그대로)
    python3 scripts/sync_blog.py --check    # 바뀔 내용만 확인, 파일은 건드리지 않음
    python3 scripts/sync_blog.py --index path/to/index.html
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
KST = timezone(timedelta(hours=9))
PER_BLOG = 3
UA = (
    "Mozilla/5.0 (compatible; CheongnaSystemSiteSync/1.0; "
    "+https://cheongnasystem.github.io/)"
)

BLOGS = [
    {
        "id": "this9163",
        "name": "청라시스템 열쇠전문",
        "rss": "https://rss.blog.naver.com/this9163.xml",
    },
    {
        "id": "this9162",
        "name": "인천열쇠전문",
        "rss": "https://rss.blog.naver.com/this9162.xml",
    },
]

START = "<!-- BLOG_POSTS_START -->"
END = "<!-- BLOG_POSTS_END -->"
BLOCK_RE = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
JSONLD_RE = re.compile(
    r'(<script type="application/ld\+json" id="blog-jsonld">)(.*?)(</script>)', re.S
)


def fetch(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read()


def parse_feed(raw: bytes, blog: dict) -> list[dict]:
    channel = ET.fromstring(raw).find("channel")
    if channel is None:
        raise ValueError(f"{blog['id']}: RSS channel 을 찾지 못했습니다.")
    posts: list[dict] = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if not title or not link:
            continue
        # RSS 링크의 추적 파라미터(?fromRss=true&trackingCode=rss)를 떼고 원문 주소만 남긴다.
        link = link.split("?")[0]
        try:
            when = parsedate_to_datetime(pub)
            if when.tzinfo is None:
                when = when.replace(tzinfo=KST)
            when = when.astimezone(KST)
        except (TypeError, ValueError):
            when = None
        posts.append({"title": title, "url": link, "date": when})
    posts.sort(
        key=lambda p: p["date"] or datetime(1970, 1, 1, tzinfo=KST), reverse=True
    )
    if not posts:
        raise ValueError(f"{blog['id']}: RSS 에 글이 없습니다.")
    return posts[:PER_BLOG]


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def render_column(blog: dict, posts: list[dict]) -> str:
    lines = [
        '        <div class="blog-col">',
        '          <div class="blog-col-head">',
        f'            <b>{esc(blog["name"])}</b>',
        f'            <span>{esc(blog["id"])}</span>',
        "          </div>",
        '          <ul class="post-list">',
    ]
    for post in posts:
        day = post["date"].strftime("%Y.%m.%d") if post["date"] else "날짜 미상"
        lines += [
            "            <li>",
            f'              <a class="post" href="{esc(post["url"])}" target="_blank" rel="noopener">',
            f'                <span class="post-date">{day}</span>',
            f'                <span class="post-title">{esc(post["title"])}</span>',
            "              </a>",
            "            </li>",
        ]
    lines += [
        "          </ul>",
        f'          <a class="blog-more" href="https://blog.naver.com/{esc(blog["id"])}" target="_blank" rel="noopener">',
        "            블로그 전체 보기",
        '            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "          </a>",
        "        </div>",
    ]
    return "\n".join(lines)


def render_block(feeds: list[tuple[dict, list[dict]]]) -> str:
    body = "\n".join(render_column(blog, posts) for blog, posts in feeds)
    return f"{START}\n{body}\n        {END}"


def render_jsonld(feeds: list[tuple[dict, list[dict]]]) -> str:
    items = []
    for blog, posts in feeds:
        for post in posts:
            entry = {
                "@type": "ListItem",
                "position": len(items) + 1,
                "item": {
                    "@type": "BlogPosting",
                    "headline": post["title"],
                    "url": post["url"],
                    "author": {"@type": "Organization", "name": blog["name"]},
                    "publisher": {"@type": "Organization", "name": "청라시스템"},
                },
            }
            if post["date"]:
                entry["item"]["datePublished"] = post["date"].strftime("%Y-%m-%d")
            items.append(entry)
    data = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "@id": "https://cheongnasystem.github.io/#recent-blog-posts",
        "name": "청라시스템 최근 시공사례 블로그 글",
        "itemListElement": items,
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=str(ROOT / "index.html"))
    ap.add_argument("--check", action="store_true", help="바뀔 내용만 확인하고 파일은 쓰지 않는다")
    args = ap.parse_args()

    index_path = Path(args.index)
    if not index_path.exists():
        print(f"index.html 을 찾지 못했습니다: {index_path}", file=sys.stderr)
        return 1
    page = index_path.read_text(encoding="utf-8")

    feeds: list[tuple[dict, list[dict]]] = []
    for blog in BLOGS:
        try:
            posts = parse_feed(fetch(blog["rss"]), blog)
        except Exception as exc:  # 네트워크·파싱 실패 시 파일을 건드리지 않는다.
            print(f"[실패] {blog['id']} RSS: {exc}", file=sys.stderr)
            return 1
        latest = posts[0]["date"]
        print(
            f"[수집] {blog['id']} {blog['name']} — {len(posts)}건, "
            f"최신 {latest.strftime('%Y-%m-%d') if latest else '날짜 미상'}"
        )
        for post in posts:
            day = post["date"].strftime("%Y-%m-%d") if post["date"] else "날짜 미상"
            print(f"        - {day} {post['title']}")
        feeds.append((blog, posts))

    block = render_block(feeds)
    jsonld = render_jsonld(feeds)

    if not BLOCK_RE.search(page):
        print(f"{START} … {END} 마커를 index.html 에서 찾지 못했습니다.", file=sys.stderr)
        return 1
    if not JSONLD_RE.search(page):
        print('id="blog-jsonld" 구조화 데이터 블록을 찾지 못했습니다.', file=sys.stderr)
        return 1

    new_page = BLOCK_RE.sub(lambda _m: block, page, count=1)
    new_page = JSONLD_RE.sub(
        lambda m: m.group(1) + "\n" + jsonld + "\n" + m.group(3), new_page, count=1
    )

    if new_page == page:
        print("[결과] 변경 없음 — index.html 그대로 둡니다.")
        return 0

    changed_lines = sum(
        1 for a, b in zip(page.splitlines(), new_page.splitlines()) if a != b
    )
    if args.check:
        print(f"[확인] 갱신이 필요한 상태입니다(달라진 줄 {changed_lines}줄). 파일은 쓰지 않았습니다.")
        return 0

    index_path.write_text(new_page, encoding="utf-8")
    print(f"[결과] index.html 갱신 완료 (달라진 줄 {changed_lines}줄).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
