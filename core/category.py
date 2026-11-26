# AI 초안, 검토: 최다정 (2026-11-27)
# 업무 분류 규칙 (ADR 003). 위에서부터 먼저 맞는 것을 쓴다 → 순서가 곧 우선순위
RULES = [
    ("other", ["메일 정리", "자리 이동", "PC 점검"]),
    ("report", ["보고"]),
    ("study", ["스터디", "교육 수강", "세미나", "사례 조사"]),
    ("meeting", ["회의", "미팅", "협의", "킥오프"]),
    ("promotion", ["SNS", "게시물", "보도자료", "홍보", "공지"]),
    ("planning", ["기획안", "일정표", "계획", "예산안", "식순 확정"]),
    ("production", ["시안", "디자인", "편집", "출력", "제작"]),
    ("event_ops", ["리허설", "답사", "세팅", "안내", "철수"]),
    ("admin", ["결재", "집행", "계약", "명단", "정산", "결산", "서류", "처리", "점검", "견적", "취합"]),
]


def classify(line):
    """'준비 회의' → 'meeting', 'SNS 운영 콘텐츠 제작' → 'production'
    업무 동사는 줄 끝에 오고 앞에는 프로젝트 이름이 온다 → 가장 뒤에서 끝나는 표현을 쓴다.
    끝나는 위치가 같으면 RULES 순서가 앞인 것 ('PC 점검' → other)"""
    best = None  # (끝 위치, -순서, 코드)
    for order, (code, words) in enumerate(RULES):
        for w in words:
            pos = line.rfind(w)
            if pos >= 0:
                cand = (pos + len(w), -order, code)
                best = max(best, cand) if best else cand
    return best[2] if best else "other"
