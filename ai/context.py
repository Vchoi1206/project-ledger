# AI 초안, 검토: 최다정 (2026-11-27)
# LLM에 넘길 후보와 참여 정보를 만든다 (생성기 결과를 읽어 "운영 DB에 있는 정보"만 쓴다)
from datetime import date

from core.rules import Matcher


class World:
    def __init__(self, data):
        self.data = data
        self.projects = data["projects"]
        self.by_id = {p["id"]: p for p in self.projects}
        self.matcher = Matcher(self.projects, data["members"])
        self.persons = {pid: name for pid, name, _ in data["persons"]}

    def all_candidates(self):
        return [dict(id=p["id"], name=p["name"], start=p["start"].isoformat(),
                     end=p["end"].isoformat()) for p in self.projects]

    def member_of(self, person_id, day: date):
        return self.matcher.active(person_id, day)
