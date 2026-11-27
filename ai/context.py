# AI 초안, 검토: 최다정 (2026-11-27)
# LLM에 넘길 후보와 참여 정보를 만든다 (생성기 결과를 읽어 "운영 DB에 있는 정보"만 쓴다)
from collections import defaultdict
from datetime import date, timedelta

from core.rules import Matcher


class World:
    def __init__(self, data):
        self.data = data
        self.projects = data["projects"]
        self.by_id = {p["id"]: p for p in self.projects}
        self.matcher = Matcher(self.projects, data["members"])
        self.persons = {pid: name for pid, name, _ in data["persons"]}
        self.team = defaultdict(set)              # 프로젝트 → 참여자 (명단)
        for pid, person, *_ in data["members"]:
            self.team[pid].add(person)

    def all_candidates(self):
        return [dict(id=p["id"], name=p["name"], start=p["start"].isoformat(),
                     end=p["end"].isoformat()) for p in self.projects]

    def member_of(self, person_id, day: date):
        return self.matcher.active(person_id, day)

    def candidates(self, day: date, person_id, wrapup_days=21):
        """ADR 011: 그날 진행 중(종료 후 3주 포함)이고 작성자가 명단에 있는 프로젝트만. 검색(RAG) 없이 SQL 조건과 같다
        2024-05-20, 정기 공연 6월·다큐 4화 팀원 → 그 둘만 (78개 중)"""
        return [dict(id=p["id"], name=p["name"], start=p["start"].isoformat(), end=p["end"].isoformat())
                for p in self.projects
                if p["start"] <= day <= p["end"] + timedelta(days=wrapup_days) and person_id in self.team[p["id"]]]
