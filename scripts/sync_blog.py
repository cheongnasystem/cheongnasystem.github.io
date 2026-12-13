#!/usr/bin/env python3
"""네이버 블로그 두 곳의 새 글을 홈페이지 시공사례(scripts/cases.json)에 반영한다.

- 청라시스템 열쇠전문(this9163), 인천열쇠전문(this9162)의 RSS 를 읽어 아직 없는 글만 처리한다.
- 새 글은 모바일 본문을 한 번 읽어 실제 사실만으로 제목·지역·작업 유형·제품·요약을 만든다.
  · 제목: 글 제목에서 대괄호 머리표, 연락처, 블로그 닉네임을 걷어낸다.
  · 요약: 본문에서 현장 상황과 시공 내용을 말하는 문장을 그대로 가져와 다듬는다(없는 내용은 쓰지 않는다).
  · 연락처·외부 블로그 주소는 넣지 않는다. 금지어가 들어가면 그 글은 건너뛴다.
- 대표 사진은 휴대폰으로 찍은 현장 사진을 먼저 고르고, 내려받아 assets/cases/ 에 webp 로 저장한다.
- 마지막에 scripts/build_cases.py 를 불러 index.html 의 최근 시공사례 카드와 cases.html 을 다시 쓴다.

사용법:
    python3 scripts/sync_blog.py            # 갱신
    python3 scripts/sync_blog.py --check    # 새 글만 확인, 파일은 건드리지 않음
    python3 scripts/sync_blog.py --limit 3  # 한 번에 처리할 최대 글 수
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
DATA = SCRIPTS / "cases.json"
CASES_DIR = ROOT / "assets" / "cases"
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
FORBIDDEN = ("010-6783-3224", "010-4231-6141", "010-4231-6411", "나현민", "198-18-00087", "blog.naver.com")

BLOGS = [
    {"id": "this9163", "rss": "https://rss.blog.naver.com/this9163.xml"},
    {"id": "this9162", "rss": "https://rss.blog.naver.com/this9162.xml"},
]

# 동 이름 → 권역. 새 글이 처음 나온 동은 "그 외 인천" 으로 들어간다.
ZONES = [
    ("청라·루원", ["청라", "루원", "경서", "검암", "원당", "가정"]),
    ("연희·가좌·석남", ["연희", "가좌", "석남", "공촌", "심곡", "동양"]),
    ("부평·계양", ["부평", "산곡", "청천", "부개", "계산", "작전", "효성", "계양", "삼산", "갈산"]),
    ("검단·김포·강화", ["검단", "마전", "당하", "불로", "오류", "김포", "운양", "장기", "학운", "양촌", "통진", "강화", "길상"]),
    ("영종·중구", ["영종", "운서", "운북", "중산", "용유", "영종도"]),
    ("동구·미추홀·연수·남동", ["송현", "송림", "만석", "도화", "도원", "동인천", "신흥", "북성", "월미도",
                                "용동", "경동", "주안", "남촌", "장수", "송도", "연수", "구월", "논현", "서창"]),
]

MODELS = [
    "르그랑 L50", "르그랑L50", "밀레 M5900S", "밀레 M5900", "밀레 M-5900S", "M5900S", "M5900",
    "M460S", "M-460S", "M650S", "M-650S", "M151S", "SR-05N", "SR05N", "SR-10H", "SM510", "SM-510",
    "SM-700B", "SM700B", "H5000SFH", "H5000SFW", "H5000", "H500S", "H3000S", "H500", "400M", "200L",
    "300m", "806MP", "800MP", "CDL-30LRC", "30LR", "CDL-200L", "CDL-240P", "CDL-806MP", "CDL-700MP",
    "DRC-707LC", "DRC-701LC", "2AR", "3ARC", "W110", "INNO-95T", "이노95T", "AT300", "GT111", "AB110",
    "AI-8700FP", "SHP-DP960PLUS", "SHP-DP960", "SHS-H31", "ZD-P61", "직방 P52", "GP-700D", "K5B",
    "LP-S700M", "KLP-610", "K6B-VP70C", "HNS-R1103", "EK-DP931FS", "M3000-B", "43M", "KCV-R431",
]

WORK_RULES = [
    ("비디오폰·로비폰", ["비디오폰", "로비폰", "인터폰"]),
    ("번호키·출입통제", ["자동문", "출입통제", "유리문", "샤시", "리더기", "가마찌"]),
    ("열쇠·문고리", ["문고리", "모티스", "터닝도어", "레바", "키박스"]),
    ("개문 후 교체", ["개문", "먹통", "잠김", "분실", "파손", "방전"]),
]

BANNER = ("블로그", "banner", "배너", "하단", "로고", "logo", "명함", "프로필", "카톡")


def fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://m.blog.naver.com/",
                                               "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read()


def rss_posts() -> list[dict]:
    out = []
    for blog in BLOGS:
        channel = ET.fromstring(fetch(blog["rss"])).find("channel")
        if channel is None:
            raise ValueError(f"{blog['id']}: RSS channel 없음")
        for item in channel.findall("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").split("?")[0].strip()
            pub = (item.findtext("pubDate") or "").strip()
            if not title or not link:
                continue
            log_no = link.rstrip("/").split("/")[-1]
            try:
                when = parsedate_to_datetime(pub)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=KST)
                when = when.astimezone(KST)
                day = when.strftime("%Y-%m-%d")
            except (TypeError, ValueError):
                day = datetime.now(KST).strftime("%Y-%m-%d")
            out.append({"blog": blog["id"], "id": log_no, "title": title, "date": day})
    out.sort(key=lambda p: p["date"], reverse=True)
    return out


def strip_tags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def read_post(blog: str, log_no: str) -> tuple[list[str], list[dict]]:
    page = fetch(f"https://m.blog.naver.com/{blog}/{log_no}").decode("utf-8", "replace")
    body = re.search(r'<div class="se-main-container".*?>(.*)', page, re.S)
    seg = body.group(1) if body else page
    paras = []
    for m in re.finditer(r'<p[^>]*class="se-text-paragraph[^"]*"[^>]*>(.*?)</p>', seg, re.S):
        t = strip_tags(m.group(1))
        if t:
            paras.append(t)
    images = []
    for m in re.finditer(r"<img[^>]+>", seg):
        tag = m.group(0)
        src = re.search(r'data-lazy-src="([^"]+)"', tag) or re.search(r'src="([^"]+)"', tag)
        if not src:
            continue
        url = src.group(1)
        if any(k in url for k in ("staticmap", "profileImage", "blogpfthumb", "dthumb-phinf")):
            continue
        name = urllib.parse.unquote(url.split("/")[-1].split("?")[0])
        if any(b in name for b in BANNER):
            continue
        images.append({"url": url.split("?")[0], "name": name})
    return paras, images


def clean_title(title: str) -> str:
    t = html.unescape(title).replace("\u200b", "").replace("\ufeff", "")
    t = re.sub(r"^\[[^\]]{1,30}\]\s*", "", t)          # [청라열쇠/청라도어락] 머리표
    t = re.sub(r"0\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}", "", t)  # 연락처
    t = re.sub(r"^\S*열쇠집\s*", "", t)          # "○○열쇠집" 같은 블로그 닉네임
    t = re.sub(r"\s*(후기|시공기|작업기|이야기)$", "", t.strip())
    t = re.sub(r"\s+", " ", t).strip(" -·|")
    return t[:80]


def guess_zone(text: str) -> tuple[str, str]:
    """동/읍/면 이름과 권역을 고른다."""
    for zone, keys in ZONES:
        if not any(k in text for k in keys):
            continue
        for token in re.findall(r"([가-힣]{2,5}(?:동|읍|면|리))", text):
            if any(k in token for k in keys):
                return token, zone
        for k in keys:
            if k in text:
                return k, zone
    return "인천", "그 외 인천"


def guess_work(text: str) -> str:
    for work, keys in WORK_RULES:
        if any(k in text for k in keys):
            return work
    return "도어락 교체"


def guess_product(text: str) -> str:
    for m in MODELS:
        if m in text:
            base = {"H5000SFH": "락프로 H5000SFH", "H5000": "락프로 H5000", "H500S": "락프로 H500S",
                    "H3000S": "락프로 H3000S", "H500": "락프로 H500", "M151S": "락프로 M151S",
                    "AT300": "솔리티 탱크 AT300", "GT111": "솔리티 탱크 GT111", "AB110": "솔리티 탱크 AB110",
                    "M3000-B": "솔리티 탱크 M3000-B", "SR-05N": "솔리티 SR-05N", "SR05N": "솔리티 SR05N",
                    "SM510": "솔리티 SM510", "SM-510": "솔리티 SM-510", "SM-700B": "솔리티 SM-700B",
                    "806MP": "코맥스 806MP", "800MP": "코맥스 800MP", "400M": "코맥스 400M",
                    "200L": "코맥스 200L", "K5B": "코콤 K5B", "LP-S700M": "코콤 LP-S700M",
                    "KLP-610": "코콤 KLP-610", "K6B-VP70C": "코콤 K6B-VP70C", "43M": "코맥스 43M"}
            return base.get(m, m)
    return ""


def guess_place(text: str) -> str:
    m = re.search(r"([가-힣A-Za-z0-9]{2,12})\s*(?:아파트|오피스텔|빌라|타워|지식산업센터|모델하우스|상가주택)", text)
    if m:
        return (m.group(1) + m.group(0)[len(m.group(1)):].strip()).strip()
    return ""


BOILER = re.compile(
    r"(안녕하세요|출장 ?시공이 가능|출장 ?가능합니다|지정점|경력|연락 주시|전화로 먼저|상담하실 때|"
    r"사진 한 장|사진을 보내|문의는|감사합니다|블로그|이웃|구독|#\w+|아래 안내 이미지)"
)


def clean_summary(paras: list[str], title: str) -> str:
    pick = []
    for p in paras:
        if len(p) < 30 or (BOILER.search(p) and len(p) < 120):
            continue
        if p.startswith("#") or p.startswith("​"):
            continue
        pick.append(p)
        if len(" ".join(pick)) > 150:
            break
    text = " ".join(pick) if pick else (paras[0] if paras else "")
    text = re.sub(r"0\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    # 두 문장 정도로 자른다
    sents = re.split(r"(?<=[.!?])\s+", text)
    out = ""
    for s in sents:
        if len(out) + len(s) > 170:
            break
        out = (out + " " + s).strip()
    return out or title


def save_image(log_no: str, images: list[dict]) -> tuple[str, int, int] | None:
    camera = re.compile(r"(?:900_)?20\d{6}[_＿]\d{6}")
    # 글 끝에 붙는 홍보 배너(휴대폰 사진이 아닌 이미지)는 대표 사진 후보에서 뺀다
    cutoff = len(images) * 0.85
    images = [im for i, im in enumerate(images) if i < cutoff or camera.search(im["name"])]
    images = sorted(images, key=lambda im: (0 if camera.search(im["name"]) else 1))
    if not images:
        return None
    try:
        from PIL import Image
        import io
    except ImportError:
        Image = None
    for im in images[:3]:
        try:
            data = fetch(im["url"] + "?type=w800")
            dest = CASES_DIR / f"{log_no}.webp"
            if Image is None:
                dest = CASES_DIR / f"{log_no}.jpg"
                dest.write_bytes(data)
                return f"assets/cases/{dest.name}", 800, 0
            pic = Image.open(io.BytesIO(data)).convert("RGB")
            w, h = pic.size
            if w > 760:
                pic = pic.resize((760, round(h * 760 / w)), Image.LANCZOS)
            pic.save(dest, "WEBP", quality=72, method=6)
            out = Image.open(dest)
            return f"assets/cases/{dest.name}", out.size[0], out.size[1]
        except Exception as exc:  # 사진 한 장 실패는 다음 후보로
            print(f"    사진 실패 {im['name'][:30]}: {exc}", file=sys.stderr)
            time.sleep(0.4)
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--limit", type=int, default=6)
    args = ap.parse_args()

    if not DATA.exists():
        print("scripts/cases.json 이 없습니다. 먼저 build_cases.py 를 실행하세요.", file=sys.stderr)
        return 1
    data = json.loads(DATA.read_text(encoding="utf-8"))
    known = {c["id"] for c in data["cases"]}

    try:
        posts = rss_posts()
    except Exception as exc:
        print(f"[실패] RSS: {exc}", file=sys.stderr)
        return 1

    new = [p for p in posts if p["id"] not in known]
    new.sort(key=lambda p: p["date"])          # 오래된 것부터 차례로
    if not new:
        print("[결과] 새 글 없음")
        return 0
    print(f"[수집] 새 글 {len(new)}건")
    for p in new:
        print(f"  - {p['date']} {p['blog']} {p['title'][:50]}")
    if args.check:
        return 0

    added = []
    for p in new[: args.limit]:
        try:
            paras, images = read_post(p["blog"], p["id"])
        except Exception as exc:
            print(f"[실패] 본문 {p['id']}: {exc}", file=sys.stderr)
            continue
        body = " ".join(paras)
        if any(bad in body or bad in p["title"] for bad in FORBIDDEN):
            print(f"[건너뜀] 금지어 포함: {p['id']}", file=sys.stderr)
            continue
        title = clean_title(p["title"])
        region, zone = guess_zone(p["title"])
        if region == "인천":
            region, zone = guess_zone(body)
        saved = save_image(p["id"], images)
        if not saved:
            print(f"[건너뜀] 대표 사진 없음: {p['id']}", file=sys.stderr)
            continue
        image, w, h = saved
        data["cases"].append({
            "id": p["id"],
            "date": p["date"],
            "blog": p["blog"],
            "title": title,
            "region": region,
            "zone": zone,
            "place": guess_place(p["title"] + " " + " ".join(paras[:4])),
            "work": guess_work(p["title"] + " " + ("" if guess_work(p["title"]) != "도어락 교체" else body[:1200])),
            "product": guess_product(p["title"] + " " + body[:2500]),
            "summary": clean_summary(paras, title),
            "image": image,
            "img_w": w,
            "img_h": h,
        })
        added.append(p)
        time.sleep(0.8)

    if not added:
        print("[결과] 반영된 새 글 없음")
        return 1

    data["cases"].sort(key=lambda c: (c["date"], c["id"]), reverse=True)
    data["count"] = len(data["cases"])
    data["generated"] = datetime.now(KST).strftime("%Y-%m-%d")
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # 페이지 다시 쓰기
    import subprocess
    build = subprocess.run([sys.executable, str(SCRIPTS / "build_cases.py")])
    if build.returncode != 0:
        print("[실패] build_cases.py", file=sys.stderr)
        return 1

    # sitemap lastmod
    sm = ROOT / "sitemap.xml"
    if sm.exists():
        today = datetime.now(KST).strftime("%Y-%m-%d")
        sm.write_text(re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{today}</lastmod>",
                             sm.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"[결과] 새 글 {len(added)}건 반영: " + ", ".join(f"{p['date']} {p['title'][:30]}" for p in added))
    return 0


if __name__ == "__main__":
    sys.exit(main())
