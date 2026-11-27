# AI 초안, 검토: 최다정 (2026-11-27)
# 규칙 매칭 엔진 (LLM 없음). 기준선 단계를 하나씩 켜고 끌 수 있다.
#   exact → normalize → alias → date → member
# project_ids: frozenset (비어 있으면 "프로젝트 없음"), None이면 "규칙으로 못 정함" → LLM/사람
import re
from dataclasses import dataclass
from datetime import date, timedelta

STAGES = ["exact", "normalize", "alias", "date", "member"]
WRAPUP_DAYS = 21
COMMON_WORDS = ["주간보고서", "월말 보고", "직원 미팅", "팀 회의", "스터디", "법정 교육",
                "세미나", "결재 상신", "메일 정리", "PC 점검", "자리 이동", "출장"]  # 명세 9장 공통 업무
# 과별 상시 업무 (ADR 006, R-03): 프로젝트가 아니라 공통 업무. 명세 7장 표현 그대로
COMMON_WORDS += ["문의 응대", "협력 단체 연락", "행사 자료 정리", "무대 장비 점검", "공연장 안전 점검",
                 "소장품 점검", "전시 해설", "소장품 목록", "강사 섭외", "강사료 정산", "SNS 게시물",
                 "보도자료 작성", "뉴스레터", "홈페이지 공지", "디자인 지원 요청", "인쇄물 시안",
                 "영상 편집 지원", "물품 재고", "차량 배차", "물품 구매", "성과 실적", "감사 자료",
                 "예산 집행 점검", "대외 협력 기관", "전표 처리", "지출 결의", "계약 서류", "월말 결산",
                 "시설 정기 점검", "보수 요청", "장비 대여", "민원 답변", "개인정보 점검", "인사 서류",
                 "해외 기관 메일", "번역 검토", "협약 서류"]


@dataclass(frozen=True)
class Result:
    project_ids: frozenset | None
    method: str          # exact / alias / date / member / no_match / unresolved
    confidence: float
    reason: str = ""
    candidates: tuple = ()   # 못 정했을 때 LLM에 넘길 후보


def norm(text):
    """띄어쓰기·괄호·기호를 지우고 소문자로: '[수료식] 리허설' → '수료식리허설'"""
    return re.sub(r"[\s\[\]()「」『』·.,]", "", text).lower()


def auto_aliases(official):
    """프로젝트 등록 때 자동으로 만드는 별칭: 연도 뺀 이름 + (세 단어 이상이면) 뒤 두 단어"""
    base = official.split(" ", 1)[1]
    words = base.split()
    return {base} | ({" ".join(words[-2:])} if len(words) >= 3 else set())


class Matcher:
    def __init__(self, projects, members, stages=STAGES, learned_aliases=None):
        self.projects = {p["id"]: p for p in projects}
        self.stages = set(stages)
        self.by_person = {}
        for pid, person, s, e, _ in members:
            self.by_person.setdefault(person, []).append((pid, s, e))
        self.alias = {}  # 정규화한 별칭 → {프로젝트 ID}. 연례 프로젝트는 한 별칭에 여러 해가 붙는다
        for p in projects:
            for a in auto_aliases(p["name"]) | (learned_aliases or {}).get(p["id"], set()):
                self.alias.setdefault(norm(a), set()).add(p["id"])

    def active(self, person_id, day):
        """그날 참여 중이거나 종료 뒤 21일 안(마무리)인 프로젝트"""
        return {pid for pid, s, e in self.by_person.get(person_id, [])
                if s <= day <= e + timedelta(days=WRAPUP_DAYS)}

    def match(self, line, day: date, person_id) -> Result:
        named = self._by_name(line, day)
        if named is not None:
            return named
        if any(w in line for w in COMMON_WORDS):
            return Result(frozenset(), "no_match", 0.9, "공통 업무 표현")
        if "member" not in self.stages:
            return Result(None, "unresolved", 0, "이름 없음")
        act = self.active(person_id, day)
        if len(act) == 1:
            return Result(frozenset(act), "member", 0.8, "그날 참여 프로젝트 하나")
        return Result(None, "unresolved", 0, f"이름 없음, 참여 {len(act)}개", tuple(sorted(act)))

    def _by_name(self, line, day):
        """이름으로 찾기. 한 줄에 이름이 둘일 수 있어서, 찾은 이름은 지우고 남은 글자에서 계속 찾는다"""
        hit, method, conf = set(), None, 1.0
        rest = line
        for p in sorted(self.projects.values(), key=lambda p: -len(p["name"])):
            if "exact" in self.stages and p["name"] in rest:
                hit.add(p["id"]); rest = rest.replace(p["name"], " ")
                method, conf = "exact", min(conf, 0.99)
        n = norm(rest)
        if "normalize" in self.stages:
            for p in sorted(self.projects.values(), key=lambda p: -len(norm(p["name"]))):
                if norm(p["name"]) in n:
                    hit.add(p["id"]); n = n.replace(norm(p["name"]), "|")
                    method, conf = "exact", min(conf, 0.97)
        groups = []
        if "alias" in self.stages:
            for a in sorted(self.alias, key=len, reverse=True):   # 긴 별칭부터 (하반기워크숍 > 워크숍)
                if a in n:
                    groups.append(self.alias[a]); n = n.replace(a, "|")
        if not groups:
            return self._check_multi(line, Result(frozenset(hit), method, conf)) if hit else None
        if "date" in self.stages:
            dated = self._by_date(groups, line, day)
        elif all(len(g) == 1 for g in groups):
            dated = Result(frozenset().union(*groups), "alias", 0.9)
        else:
            dated = Result(None, "unresolved", 0, "별칭 후보 여러 해", tuple(sorted(set().union(*groups))))
        if dated.project_ids is None:
            return dated
        return self._check_multi(line, Result(frozenset(hit) | dated.project_ids, dated.method,
                                              min(conf, dated.confidence)))

    def _by_date(self, groups, line, day):
        """R-02: 별칭마다 날짜로 하나를 고른다. 둘 이상 남으면 못 정함(사람/LLM)"""
        picked, conf = set(), 0.95
        for ids in groups:
            ps = [self.projects[i] for i in ids]
            if "작년" in line:                                       # 상대 표현
                ps = [p for p in ps if p["year"] == day.year - 1]
                conf = min(conf, 0.85)
            else:
                live = [p for p in ps if p["start"] <= day <= p["end"]]
                if not live:                                         # 종료 뒤 마무리
                    live = [p for p in ps if p["end"] < day <= p["end"] + timedelta(days=WRAPUP_DAYS)]
                    conf = min(conf, 0.8)
                ps = live
            if len(ps) != 1:
                return Result(None, "unresolved", 0, f"날짜로 후보 {len(ps)}개",
                              tuple(sorted(p["id"] for p in ps) or sorted(ids)))
            picked.add(ps[0]["id"])
        return Result(frozenset(picked), "date", conf)

    def _check_multi(self, line, res):
        """'A·B 공통 견적'인데 하나만 찾았으면 나머지를 모르는 것 → 정하지 않고 넘긴다"""
        names = line.split(" 공통 ")[0].count("·") + 1 if "·" in line else 1
        if len(res.project_ids) < names:
            return Result(None, "unresolved", 0, f"이름 {names}개 중 {len(res.project_ids)}개만 찾음",
                          tuple(sorted(res.project_ids)))
        return res
