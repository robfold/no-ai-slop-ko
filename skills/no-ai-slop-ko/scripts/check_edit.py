#!/usr/bin/env python3
"""원문과 편집문을 비교해 주장 강도, 사실, 목소리, 서식이 바뀐 신호를 보고한다.

판정 도구가 아니다. 점수를 매기지 않고 AI 작성 여부를 추측하지 않는다.
신호마다 의도한 편집인지 사람이 확인한다. Python 표준 라이브러리만 쓴다.
입력은 UTF-8 텍스트 파일이다.

사용법:
  python3 check_edit.py 원문.txt 편집문.txt
  python3 check_edit.py 원문.txt 편집문.txt --json

종료 코드: 신호가 없으면 0, 있으면 1, 입력 오류는 2.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

# 문장 단위로 보는 표지. 원문 문장마다 편집문에서 가장 닮은 문장을 찾고,
# 원문 문장에 있던 표지가 짝 문장에서 사라지면 신호를 낸다.
# 짝이 없는 문장(통째로 지운 문장)은 신호를 내지 않는다. 그래서 완곡 중첩을 줄이거나
# `~할 수 있다` 연쇄를 한 문장으로 묶는 편집은 신호가 나지 않는다.
HEDGE = [
    r"수\s*(?:도\s*)?있(?!도록|게)",
    r"것\s*(?:으로|로)\s*(?:보|예상|추정|판단|전망|생각)",
    r"보인다|보입니다|보여요|보여진|보이는\s*것",
    r"듯(?:하|싶|이|\s+하)",
    r"것\s*같",
    r"지도\s*모르",
    r"(?:다|라)고\s*(?:본다|봅니다|봐요|생각)",
    r"(?<![가-힣])(?:아마도?|어쩌면|혹시|다소)(?![가-힣])",
    r"가능성|추정|짐작|추측",
]
PLAN = [
    r"예정",
    r"계획",
    r"기대",
    r"전망",
    r"검토\s*(?:중|하고\s*있)",
    r"논의\s*중",
    r"협의\s*중",
    r"준비\s*중",
    r"목표로",
    r"(?:하|되)려고",
]
ATTRIBUTION = [
    r"에\s*따르면",
    r"(?:다|라)고\s*(?:말|밝|전하|전했|주장|설명|강조|지적|보도|발표|언급|평가|분석|예상)",
    r"(?:다|라)고\s*(?:한다|합니다|해요|했다)",
    r"(?:다|라)는\s*(?:분석|평가|지적|전망|주장|의견|목소리|관측)",
    r"전문가|연구진|연구팀|관계자",
    r"조사\s*결과|보고서에",
]
NEGATION = [
    r"않",
    r"(?<![가-힣])안(?=\s)",
    r"(?<!잘)못",
    # `~할 수밖에 없다`는 필연을 뜻하는 관용 표현이라 부정으로 세지 않는다.
    r"(?<!수밖에 )(?<!수밖에)없",
    r"아니|아닌|아닙|아님|아냐",
    r"금지|불가(?!피)|미확인|미완료|실패",
]

# 개수로 보는 표지. 편집문에서 늘면 신호를 낸다.
BOOSTER = [
    r"(?<![가-힣])(?:이미|반드시|무조건|확실히|분명히|당연히)(?![가-힣])",
    r"필수|명백|틀림없",
]
CAUSAL = [
    r"때문",
    r"따라서",
    r"그래서",
    r"그러므로",
    r"덕분",
    r"탓",
    r"(?:으)?로\s*인(?:해|한)",
    r"결과적으로",
    r"그\s*결과",
    r"이어(?:지|졌|진)",
    r"초래",
    r"야기",
]
# 문장 안의 줄표만 센다. 줄 맨 앞의 목록 기호 `- `는 세지 않는다.
DASH = r"[—–―]|(?<=\S )--?(?= )"

CONJUNCTIVE_ADVERBS = {
    "그리고", "그러나", "그런데", "그러므로", "따라서", "또한", "하지만",
    "그래서", "게다가", "더욱이", "즉", "결국", "반면", "한편",
}
CONNECTIVE_ENDINGS = (
    "고", "며", "지만", "는데", "은데", "인데", "던데", "면서", "어서", "아서",
    "해서", "여서", "니까", "으니", "므로", "으나", "거나", "든지", "도록",
    "려고", "더니", "자마자",
)
NOUNS_ENDING_GO = {"광고", "최고", "참고", "창고", "사고", "재고", "보고", "신고", "경고", "원고", "공고"}

NUMBER = re.compile(
    r"\d+(?:[.,]\d+)*\s*"
    r"(?:%|퍼센트|배|명|건|개월|개|원|만|억|조|분|초|시간|일|주|년|월|위|점|회|차|포인트)?"
)

HAPSYO = ("십시오", "시오", "십시다", "읍시다", "합시다")
HAEYO = ("요", "죠")
NOUNS_ENDING_YO = ("필요", "중요", "주요", "수요", "소요", "강요")
PLAIN = ("다", "냐", "니", "자", "라", "어", "아", "지", "야", "네", "군", "걸", "까", "게", "래", "대")

REGISTER_NAMES = {"hapsyo": "합니다체", "haeyo": "해요체", "plain": "해라체·반말", "mixed": "섞임"}

# 원문 문장과 편집문 문장을 짝짓는 기준. 짧은 쪽 글자 중 겹치는 비율이다.
MATCH_THRESHOLD = 0.6


def _compile(patterns: list[str]) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{p})" for p in patterns))


HEDGE_RE = _compile(HEDGE)
PLAN_RE = _compile(PLAN)
ATTRIBUTION_RE = _compile(ATTRIBUTION)
NEGATION_RE = _compile(NEGATION)
BOOSTER_RE = _compile(BOOSTER)
CAUSAL_RE = _compile(CAUSAL)
DASH_RE = re.compile(DASH)


def split_sentences(text: str) -> list[str]:
    """문장 끝 부호와 줄바꿈으로 나눈다. 목록 기호와 제목 기호는 떼어 낸다."""
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text)
    sentences = []
    for part in parts:
        part = re.sub(r"^\s*(?:#+|[-*+]|\d+[.)])\s+", "", part).strip()
        if re.search(r"[가-힣]", part):
            sentences.append(part)
    return sentences


def similarity(a: str, b: str) -> float:
    """짧은 쪽 문장의 글자 중 다른 문장과 겹치는 비율. 문장을 합친 편집도 짝으로 잡는다."""
    if not a or not b:
        return 0.0
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks) / min(len(a), len(b))


def best_match(sentence: str, candidates: list[str]) -> str | None:
    best, score = None, 0.0
    for candidate in candidates:
        current = similarity(sentence, candidate)
        if current > score:
            best, score = candidate, current
    return best if score >= MATCH_THRESHOLD else None


def lost_marker(source: list[str], target: list[str], pattern: re.Pattern[str]) -> list[str]:
    """source 문장에 있던 표지가 짝 target 문장에서 사라진 경우를 모은다."""
    found = []
    for sentence in source:
        if not pattern.search(sentence):
            continue
        partner = best_match(sentence, target)
        if partner is not None and not pattern.search(partner):
            found.append(f"{sentence} → {partner}")
    return found


def _snippets(text: str, pattern: re.Pattern[str], limit: int = 5) -> list[str]:
    out = []
    for m in pattern.finditer(text):
        start, end = max(0, m.start() - 8), min(len(text), m.end() + 8)
        out.append(text[start:end].replace("\n", " ").strip())
        if len(out) == limit:
            break
    return out


def _numbers(text: str) -> Counter[str]:
    return Counter(re.sub(r"[\s,]", "", m.group(0)) for m in NUMBER.finditer(text))


def _commas(text: str) -> tuple[list[str], list[str]]:
    adverb, connective = [], []
    for m in re.finditer(r"([가-힣]+),", text):
        word = m.group(1)
        if word in CONJUNCTIVE_ADVERBS:
            adverb.append(word + ",")
        elif word.endswith(CONNECTIVE_ENDINGS) and word not in NOUNS_ENDING_GO:
            connective.append(word + ",")
    return adverb, connective


def _has_bieup_batchim(syllable: str) -> bool:
    code = ord(syllable) - 0xAC00
    return 0 <= code < 11172 and code % 28 == 17


def _register(sentence: str) -> str | None:
    m = re.search(r"([가-힣]+)[^가-힣]*$", sentence)
    if not m:
        return None
    word = m.group(1)
    if word.endswith("니까"):
        # `합니까`·`습니까`는 합니다체, `하니까`는 반말이다.
        return "hapsyo" if len(word) >= 3 and _has_bieup_batchim(word[-3]) else "plain"
    if word.endswith("니다"):
        # `합니다`·`입니다`·`습니다`·`아닙니다`는 앞 글자에 ㅂ 받침이 있다.
        # `아니다`·`지니다`·`다니다`는 해라체라서 합니다체로 보지 않는다.
        if len(word) >= 3 and _has_bieup_batchim(word[-3]):
            return "hapsyo"
    elif word.endswith(HAPSYO):
        return "hapsyo"
    if word.endswith(NOUNS_ENDING_YO):
        return None
    if word.endswith(HAEYO):
        return "haeyo"
    if word.endswith(PLAIN):
        return "plain"
    return None


def dominant_register(sentences: list[str]) -> tuple[str | None, dict[str, int]]:
    counts = Counter(r for r in (_register(s) for s in sentences) if r)
    total = sum(counts.values())
    if not total:
        return None, {}
    name, top = counts.most_common(1)[0]
    return (name if top * 2 > total else "mixed"), dict(counts)


def _signal(kind: str, group: str, label: str, detail: list[str], count: int | None = None) -> dict:
    return {
        "kind": kind,
        "group": group,
        "label": label,
        "count": len(detail) if count is None else count,
        "detail": detail,
    }


def analyze(before: str, after: str) -> list[dict]:
    """원문과 편집문을 비교해 신호 목록을 돌려준다. 신호가 없으면 빈 목록이다."""
    signals: list[dict] = []
    b_sent, a_sent = split_sentences(before), split_sentences(after)

    for kind, group, label, pattern in [
        ("hedge_drop", "주장 강도", "완곡·추정이 짝 문장에서 사라졌다", HEDGE_RE),
        ("plan_drop", "주장 강도", "계획·기대·검토가 짝 문장에서 사라졌다", PLAN_RE),
        ("attribution_drop", "출처", "출처·인용이 짝 문장에서 사라졌다", ATTRIBUTION_RE),
        ("negation_drop", "사실", "부정·실패가 짝 문장에서 사라졌다", NEGATION_RE),
    ]:
        detail = lost_marker(b_sent, a_sent, pattern)
        if detail:
            signals.append(_signal(kind, group, label, detail[:5], len(detail)))

    added_negation = lost_marker(a_sent, b_sent, NEGATION_RE)
    if added_negation:
        # a_sent 쪽에서 셌으므로 화살표 방향을 원문 → 편집문으로 되돌린다.
        flipped = [" → ".join(reversed(d.split(" → ", 1))) for d in added_negation]
        signals.append(_signal("negation_added", "사실", "원문에 없던 부정·실패가 생겼다", flipped[:5], len(flipped)))

    for kind, group, label, pattern in [
        ("booster_added", "주장 강도", "단정 부사가 늘었다", BOOSTER_RE),
        ("causal_added", "사실", "인과 표현이 늘었다", CAUSAL_RE),
        ("dash_added", "서식", "줄표가 늘었다", DASH_RE),
    ]:
        b_n, a_n = len(pattern.findall(before)), len(pattern.findall(after))
        if a_n > b_n:
            signals.append(_signal(kind, group, label, _snippets(after, pattern), a_n - b_n))

    b_num, a_num = _numbers(before), _numbers(after)
    removed, added = b_num - a_num, a_num - b_num
    if removed:
        signals.append(_signal("number_removed", "사실", "원문의 숫자가 사라지거나 바뀌었다", sorted(removed.elements())))
    if added:
        signals.append(_signal("number_added", "사실", "원문에 없던 숫자가 생겼다", sorted(added.elements())))

    (b_adv, b_con), (a_adv, a_con) = _commas(before), _commas(after)
    for kind, label, b_list, a_list in [
        ("connective_comma_added", "연결어미 뒤 쉼표가 늘었다", b_con, a_con),
        ("adverb_comma_added", "접속부사 뒤 쉼표가 늘었다", b_adv, a_adv),
    ]:
        if len(a_list) > len(b_list):
            extra = list((Counter(a_list) - Counter(b_list)).elements())
            signals.append(_signal(kind, "서식", label, extra[:5], len(a_list) - len(b_list)))

    b_reg, b_counts = dominant_register(b_sent)
    a_reg, a_counts = dominant_register(a_sent)
    if b_reg and a_reg and b_reg != a_reg:
        detail = [
            f"원문 {REGISTER_NAMES[b_reg]} {b_counts}",
            f"편집문 {REGISTER_NAMES[a_reg]} {a_counts}",
        ]
        signals.append(_signal("register_changed", "목소리", "주된 높임 단계가 바뀌었다", detail, 1))

    return signals


def format_text(signals: list[dict]) -> str:
    if not signals:
        return "신호 없음."
    lines = [f"신호 {len(signals)}개. 판정이 아니다. 의도한 편집인지 확인하라."]
    for s in signals:
        lines.append(f"- [{s['group']}] {s['label']} ({s['count']}건)")
        for d in s["detail"]:
            lines.append(f"  · {d}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="원문과 편집문의 주장 강도·사실·목소리·서식 변화를 보고한다.")
    parser.add_argument("before", help="원문 파일 (UTF-8)")
    parser.add_argument("after", help="편집문 파일 (UTF-8)")
    parser.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = parser.parse_args(argv)
    try:
        before = Path(args.before).read_text(encoding="utf-8")
        after = Path(args.after).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"입력을 읽지 못했다: {exc}", file=sys.stderr)
        return 2
    signals = analyze(before, after)
    if args.json:
        print(json.dumps({"signals": signals}, ensure_ascii=False, indent=2))
    else:
        print(format_text(signals))
    return 1 if signals else 0


if __name__ == "__main__":
    sys.exit(main())
