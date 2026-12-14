#!/usr/bin/env python3
"""scripts/cases.json 을 읽어 index.html 의 최근 시공사례 블록과 cases.html 아카이브를 다시 쓴다.

- 표준 라이브러리만 쓴다 (GitHub Pages 배포용 저장소, 별도 설치 없이 실행).
- index.html:  <!-- RECENT_CASES_START --> ~ <!-- RECENT_CASES_END --> 카드 8건,
               <script id="cases-jsonld"> 안의 ItemList.
- cases.html:  <!-- CASES_STATS_START --> 통계, <!-- CASES_FILTER_START --> 필터 칩,
               <!-- CASES_LIST_START --> 월별 목록, <script id="cases-jsonld"> 전체 목록.

사용법:
    python3 scripts/build_cases.py            # 갱신
    python3 scripts/build_cases.py --check    # 바뀔 내용만 확인
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections import Counter, OrderedDict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "scripts" / "cases.json"
INDEX = ROOT / "index.html"
CASES = ROOT / "cases.html"
FORBIDDEN = ("010-6783-3224", "010-4231-6141", "010-4231-6411", "나현민", "198-18-00087", "blog.naver.com")
RECENT = 8

ZONE_ORDER = ["청라·루원", "연희·가좌·석남", "부평·계양", "검단·김포·강화", "영종",
              "제물포·미추홀·연수·남동", "그 외 인천"]
WORK_ORDER = ["개문 후 교체", "도어락 교체", "번호키·출입통제", "열쇠·문고리", "비디오폰·로비폰"]


def esc(t: str) -> str:
    return html.escape(t or "", quote=True)


def load() -> list[dict]:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    cases = data["cases"]
    cases.sort(key=lambda c: (c["date"], c["id"]), reverse=True)
    return cases


def ym(d: str) -> str:
    return d[:7]


def month_label(d: str) -> str:
    y, m = d[:4], int(d[5:7])
    return f"{y}년 {m}월"


def alt_of(c: dict) -> str:
    bits = []
    if c["region"] not in c["title"]:
        bits.append(c["region"])
    if c["place"] and c["place"] not in c["title"]:
        bits.append(c["place"])
    bits.append(c["title"])
    return " ".join(bits)


def card_html(c: dict) -> str:
    prod = f'<p class="product">{esc(c["product"])}</p>' if c["product"] else ""
    return (
        f'<article class="case" id="case-{esc(c["id"])}" data-zone="{esc(c["zone"])}" '
        f'data-work="{esc(c["work"])}" data-log-no="{esc(c["id"])}">\n'
        f'          <div class="case-ph"><img src="{esc(c["image"])}" alt="{esc(alt_of(c))}" '
        f'width="{c["img_w"]}" height="{c["img_h"]}" loading="lazy"><span class="badge">{esc(c["region"])}</span></div>\n'
        f'          <div class="case-body">\n'
        f'            <div class="case-meta"><time datetime="{esc(c["date"])}">{esc(c["date"].replace("-", "."))}</time>'
        f'<span class="tag work">{esc(c["work"])}</span></div>\n'
        f'            <h3>{esc(c["title"])}</h3>\n'
        f'            <p>{esc(c["summary"])}</p>\n'
        f'            {prod}\n'
        f'          </div>\n'
        f'        </article>'
    )


def render_list(cases: list[dict]) -> str:
    groups: "OrderedDict[str, list[dict]]" = OrderedDict()
    for c in cases:
        groups.setdefault(month_label(c["date"]), []).append(c)
    out = []
    for label, items in groups.items():
        out.append(f'      <section class="month">\n        <div class="month-head"><h2>{label}</h2>'
                   f'<span>{len(items)}건</span></div>\n        <div class="grid">')
        out.extend("        " + card_html(c) for c in items)
        out.append("        </div>\n      </section>")
    return "\n".join(out)


def render_stats(cases: list[dict]) -> str:
    zones = len({c["zone"] for c in cases})
    first, last = cases[-1]["date"], cases[0]["date"]
    span = f"{first[:4]}.{first[5:7]} ~ {last[:4]}.{last[5:7]}"
    return (
        f'      <div class="stats">\n'
        f'        <div class="stat"><b>{len(cases)}건</b><span>최근 1년 시공사례</span></div>\n'
        f'        <div class="stat"><b>{zones}개 권역</b><span>인천 전 지역 · 김포 · 강화</span></div>\n'
        f'        <div class="stat"><b>1년</b><span>{esc(span)} 시공 기록</span></div>\n'
        f'        <div class="stat"><b>24시간</b><span>출장 · 당일 시공</span></div>\n'
        f'      </div>'
    )


def render_filters(cases: list[dict]) -> str:
    zc = Counter(c["zone"] for c in cases)
    wc = Counter(c["work"] for c in cases)
    rows = []
    for row, counts, order, label in (("zone", zc, ZONE_ORDER, "지역"), ("work", wc, WORK_ORDER, "작업")):
        chips = [f'<button class="fchip" type="button" data-row="{row}" data-value="전체" aria-pressed="true">전체<small>{len(cases)}</small></button>']
        for key in order:
            if not counts.get(key):
                continue
            chips.append(f'<button class="fchip" type="button" data-row="{row}" data-value="{esc(key)}" '
                         f'aria-pressed="false">{esc(key)}<small>{counts[key]}</small></button>')
        rows.append(f'    <div class="wrap"><div class="filter-row" role="group" aria-label="{label} 필터">'
                    f'<span class="filter-label">{label}</span>{"".join(chips)}</div></div>')
    return "\n".join(rows)


def render_jsonld(cases: list[dict], full: bool) -> str:
    items = []
    for c in cases:
        item = {
            "@type": "Article",
            "headline": c["title"],
            "description": c["summary"],
            "datePublished": c["date"],
            "url": f"https://cheongnasystem.github.io/cases.html#case-{c['id']}",
            "image": f"https://cheongnasystem.github.io/{c['image']}",
        }
        if full:
            item["about"] = c["work"]
            item["contentLocation"] = {"@type": "Place", "name": f"인천 {c['region']}" if c["region"].startswith("인천") is False and not c["region"].startswith(("김포", "강화")) else c["region"]}
        items.append({"@type": "ListItem", "position": len(items) + 1, "item": item})
    data = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "@id": "https://cheongnasystem.github.io/#recent-cases" if not full else "https://cheongnasystem.github.io/cases.html#cases",
        "name": "청라시스템 최근 시공사례" if not full else "청라시스템 시공사례 전체",
        "numberOfItems": len(items),
        "itemListElement": items,
    }
    return json.dumps(data, ensure_ascii=False, indent=1)


def render_recent(cases: list[dict]) -> str:
    out = []
    for c in cases[:RECENT]:
        prod = f'<p class="product">{esc(c["product"])}</p>' if c["product"] else ""
        out.append(
            f'        <article class="case-card" data-log-no="{esc(c["id"])}">\n'
            f'          <div class="ph"><a href="cases.html#case-{esc(c["id"])}">'
            f'<img src="{esc(c["image"])}" alt="{esc(alt_of(c))}" width="{c["img_w"]}" height="{c["img_h"]}" loading="lazy"></a>'
            f'<span class="badge">{esc(c["region"])}</span></div>\n'
            f'          <div class="body">\n'
            f'            <div class="meta"><time datetime="{esc(c["date"])}">{esc(c["date"].replace("-", "."))}</time>'
            f'<span class="tag work">{esc(c["work"])}</span></div>\n'
            f'            <h3><a href="cases.html#case-{esc(c["id"])}">{esc(c["title"])}</a></h3>\n'
            f'            <p>{esc(c["summary"])}</p>\n'
            f'            {prod}\n'
            f'          </div>\n'
            f'        </article>'
        )
    return "\n".join(out)


def replace_block(text: str, start: str, end: str, body: str) -> str:
    pattern = re.escape(start) + r".*?" + re.escape(end)
    new, n = re.subn(pattern, lambda _m: f"{start}\n{body}\n{end}", text, count=1, flags=re.S)
    if n != 1:
        raise SystemExit(f"마커를 찾지 못했습니다: {start}")
    return new


def replace_jsonld(text: str, body: str) -> str:
    pattern = r'(<script type="application/ld\+json" id="cases-jsonld">).*?(</script>)'
    new, n = re.subn(pattern, lambda m: m.group(1) + "\n" + body + "\n" + m.group(2), text, count=1, flags=re.S)
    if n != 1:
        raise SystemExit('id="cases-jsonld" 블록을 찾지 못했습니다.')
    return new


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    cases = load()
    for c in cases:
        if not (ROOT / c["image"]).exists():
            print(f"[경고] 이미지 없음: {c['image']}", file=sys.stderr)
    blob = json.dumps(cases, ensure_ascii=False)
    for bad in FORBIDDEN:
        if bad in blob:
            print(f"[금지어] {bad} 가 데이터에 있습니다.", file=sys.stderr)
            return 1

    index = INDEX.read_text(encoding="utf-8")
    cases_page = CASES.read_text(encoding="utf-8")

    new_index = replace_block(index, "<!-- RECENT_CASES_START -->", "<!-- RECENT_CASES_END -->", render_recent(cases))
    new_index = replace_jsonld(new_index, render_jsonld(cases[:RECENT], full=False))
    new_index = re.sub(r'<b id="cases-total">\d+</b>', f'<b id="cases-total">{len(cases)}</b>', new_index)

    new_cases = replace_block(cases_page, "<!-- CASES_STATS_START -->", "<!-- CASES_STATS_END -->", render_stats(cases))
    new_cases = replace_block(new_cases, "<!-- CASES_FILTER_START -->", "<!-- CASES_FILTER_END -->", render_filters(cases))
    new_cases = replace_block(new_cases, "<!-- CASES_LIST_START -->", "<!-- CASES_LIST_END -->", render_list(cases))
    new_cases = replace_jsonld(new_cases, render_jsonld(cases, full=True))
    new_cases = re.sub(r"시공 기록 \d+건", f"시공 기록 {len(cases)}건", new_cases, count=1)
    new_cases = re.sub(r"시공사례 \d+건", f"시공사례 {len(cases)}건", new_cases)

    changed = []
    if new_index != index:
        changed.append("index.html")
    if new_cases != cases_page:
        changed.append("cases.html")
    if not changed:
        print("[결과] 변경 없음")
        return 0
    if args.check:
        print("[확인] 갱신 필요: " + ", ".join(changed))
        return 0
    if new_index != index:
        INDEX.write_text(new_index, encoding="utf-8")
    if new_cases != cases_page:
        CASES.write_text(new_cases, encoding="utf-8")
    print(f"[결과] {len(cases)}건 반영 — " + ", ".join(changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
