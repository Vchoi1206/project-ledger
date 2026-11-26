# AI 초안, 검토: 최다정 (2026-11-26)
# 정식 명칭을 기록에 쓰일 이름으로 바꾼다. 명세 3장 패턴 1~10.
# 모든 함수는 (정식 명칭) → 바뀐 이름, 패턴이 안 맞으면 None을 돌려준다.
import random

SPELLING = {"워크숍": "워크샵", "컨퍼런스": "콘퍼런스", "포럼": "포롬"}
SYNONYM = {"수료식": "수료 행사", "워크숍": "연수", "기념식": "기념 행사", "공연": "음악회",
           "운영": "관리", "대응": "처리"}
SHORT = {"AI 컨퍼런스": "AI컨", "전직원 하반기 워크숍": "하반기워크", "전직원 상반기 워크숍": "상반기워크",
         "40주년 기념식": "40주년", "국제 교류 포럼": "국교포럼", "시민 교육 과정": "시민교육"}
ENG = {"AI": "에이아이", "SNS": "에스엔에스", "컨퍼런스": "conference", "워크숍": "workshop", "포럼": "forum"}
COHORT = {"수료식": ("{n}기 수료식", 2022), "정기 공연": ("제{n}회 정기 공연", 2016),
          "시민 교육 과정": ("{n}기 시민 교육 과정", 2022)}  # 이름: (모양, 1회차 연도)


def split_year(official):
    """'2026 AI 컨퍼런스' → (2026, 'AI 컨퍼런스')"""
    year, rest = official.split(" ", 1)
    return int(year), rest


def _replace_first(text, table):
    for old, new in table.items():
        if old in text:
            return text.replace(old, new, 1)
    return None


def drop_year(o):          # 1
    return split_year(o)[1]


def spelling(o):           # 2
    return _replace_first(o, SPELLING)


def spacing(o):            # 3: 띄어쓰기 하나 지우기
    return o.replace(" ", "", 1)


def synonym(o):            # 4
    return _replace_first(o, SYNONYM)


def core_words(o):         # 5: 연도 빼고 뒤의 두 단어만 (세 단어 이상일 때)
    words = split_year(o)[1].split()
    return " ".join(words[-2:]) if len(words) >= 3 else None


def short_name(o):         # 6
    return SHORT.get(split_year(o)[1])


def swap_order(o):         # 7: 연도 뒤 앞의 두 단어 순서 바꾸기
    year, rest = split_year(o)
    words = rest.split()
    if len(words) < 3:
        return None
    words[0], words[1] = words[1], words[0]
    return f"{year} " + " ".join(words)


def eng_kor(o):            # 8
    return _replace_first(o, ENG)


def bracket(o):            # 9
    return f"[{drop_year(o)}]"


def cohort(o):             # 10: 2026 수료식 → 5기 수료식
    year, rest = split_year(o)
    if rest not in COHORT:
        return None
    shape, first_year = COHORT[rest]
    return shape.format(n=year - first_year + 1)


PATTERNS = {1: drop_year, 2: spelling, 3: spacing, 4: synonym, 5: core_words,
            6: short_name, 7: swap_order, 8: eng_kor, 9: bracket, 10: cohort}


def make_alias(official, rng: random.Random):
    """맞는 패턴 중 하나를 골라 (바뀐 이름, 패턴 번호)를 돌려준다."""
    candidates = [(n, f(official)) for n, f in PATTERNS.items()]
    usable = [(n, a) for n, a in candidates if a and a != official]
    n, alias = rng.choice(usable)  # 1번(연도 생략)은 항상 맞아서 비지 않는다
    return alias, n


def typo(text, rng: random.Random):
    """오타 하나: 글자 하나 빼기 / 두 번 쓰기 / 마지막 글자를 초성만 (컨퍼런스 → 컨퍼런ㅅ)"""
    i = rng.randrange(len(text))
    kind = rng.choice(["drop", "double", "jamo"])
    if kind == "drop" and len(text) > 2 and text[i] != " ":
        return text[:i] + text[i + 1:]
    if kind == "double" and text[i] != " ":
        return text[:i] + text[i] + text[i:]
    last = text[-1]
    if "가" <= last <= "힣":
        cho = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"[(ord(last) - 0xAC00) // 588]
        return text[:-1] + cho
    return text[:-1]
