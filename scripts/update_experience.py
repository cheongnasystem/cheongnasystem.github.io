#!/usr/bin/env python3
"""홈페이지의 '경력 N년' 표기를 한 번에 바꾼다.

청라시스템 홈페이지(index.html, cases.html)에는 대표 경력이 "11년 경력"으로
여러 곳에 적혀 있다(설명 메타태그, 히어로, 업체 정보 표, JSON-LD, 바닥글).
해가 바뀌면 이 숫자를 한꺼번에 올려야 하므로, 손으로 고치다 빠뜨리지 않도록
이 스크립트로 바꾼다.

기준: 2026년 = 11년 경력 (BASE_YEAR = 2015).

사용법:
    python3 scripts/update_experience.py            # 올해 기준으로 자동 계산
    python3 scripts/update_experience.py --to 12     # 숫자를 직접 지정
    python3 scripts/update_experience.py --check     # 바꿀 내용만 확인 (파일 유지)
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "index.html", ROOT / "cases.html"]
BASE_YEAR = 2015  # 2026년 = 11년 경력

PH_TEXT = re.compile(r"(\d{1,2})년 경력")
PH_DT = re.compile(r"(<dt>경력</dt><dd>)(\d{1,2})(년</dd>)")


def numbers_in(text: str) -> set[int]:
    found = {int(m.group(1)) for m in PH_TEXT.finditer(text)}
    found |= {int(m.group(2)) for m in PH_DT.finditer(text)}
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", type=int, help="새 경력 연수 (생략하면 올해 기준 자동)")
    ap.add_argument("--check", action="store_true", help="파일을 쓰지 않고 결과만 보기")
    args = ap.parse_args()

    new = args.to if args.to else date.today().year - BASE_YEAR
    changed, ok = [], True

    for page in PAGES:
        if not page.exists():
            print(f"[건너뜀] {page.name} 파일 없음")
            ok = False
            continue
        text = page.read_text(encoding="utf-8")
        before = numbers_in(text)
        after_text = PH_TEXT.sub(f"{new}년 경력", text)
        after_text = PH_DT.sub(lambda m: f"{m.group(1)}{new}{m.group(3)}", after_text)
        after = numbers_in(after_text)
        if after_text != text:
            if not args.check:
                page.write_text(after_text, encoding="utf-8")
            changed.append(page.name)
        if after and after != {new}:
            ok = False
        print(f"{page.name}: 이전 {sorted(before) or '-'} → 이후 {sorted(after) or '-'}"
              f" · 'N년 경력' {len(PH_TEXT.findall(after_text))}곳")

    print(f"[결과] 목표 {new}년 경력 · 바뀐 파일 {', '.join(changed) if changed else '없음'}"
          + (" (--check: 저장하지 않음)" if args.check else ""))
    if not changed and not args.check and any(numbers_in(p.read_text(encoding='utf-8')) == {new} for p in PAGES if p.exists()):
        print("[안내] 이미 목표 연수로 맞춰져 있습니다")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
