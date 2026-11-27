# AI 초안, 검토: 최다정 (2026-11-27)
# 진행 단계 추정 (R-08, ADR 008). %가 아니라 유형별 단계 + 일지에 나온 표현으로 추정한다
# 단계와 키워드는 최다정이 확정한 목록. DB(stages, stage_keywords)와 생성기가 모두 여기서 읽는다

STAGES = {   # 유형 → [(단계 이름, [키워드])]  순서 = step_order
    "event": [("기획", ["기획안", "섭외"]), ("준비", ["준비", "제작물", "초청"]), ("리허설", ["리허설"]),
              ("본행사", ["행사 당일", "본행사"]), ("결과 정리", ["결과 보고", "정산"])],
    "regular": [("기획", ["대본", "섭외", "기획"]), ("제작", ["촬영", "편집", "연습"]),
                ("공개", ["업로드", "공연", "개막"]), ("정리", ["정산", "결과"])],
    "special": [("기획", ["구성안"]), ("자료 수집", ["인터뷰", "자료 수집", "아카이브"]),
                ("제작", ["편집", "집필", "촬영"]), ("검수", ["검수", "교정"]),
                ("발간·공개", ["발간", "공개", "상영"])],
    "urgent": [("착수", ["긴급 회의", "착수"]), ("실행", ["배포", "운영", "대응"]), ("종료", ["종료 보고"])],
}


def detect(line, type_code):
    """한 줄 → 단계 번호(1부터) 또는 None.
    '2024 정기 공연 6월 촬영' → 2(제작). 줄 앞은 프로젝트 이름, 끝은 업무라서
    가장 뒤에서 끝나는 키워드를 쓴다 (이름 속 '공연'에 끌려가지 않게). 끝 위치가 같으면 더 긴 키워드"""
    best = None   # (끝 위치, 키워드 길이, 단계)
    for step, (_name, words) in enumerate(STAGES.get(type_code, []), 1):
        for w in words:
            pos = line.rfind(w)
            if pos >= 0:
                cand = (pos + len(w), len(w), step)
                best = max(best, cand) if best else cand
    return best[2] if best else None


def estimate(lines, type_code):
    """lines: [(날짜, 줄)] → (가장 늦은 단계 번호, 단계 이름, 그 단계 근거 줄 [(날짜, 줄)]) 또는 None
    R-08: 연결된 줄 중 가장 늦은 단계의 키워드가 나온 단계를 '추정 단계'로"""
    hits = [(detect(t, type_code), d, t) for d, t in lines]
    hits = [h for h in hits if h[0]]
    if not hits:
        return None
    top = max(s for s, _, _ in hits)
    return top, STAGES[type_code][top - 1][0], sorted((d, t) for s, d, t in hits if s == top)


def seed(conn):
    """stages, stage_keywords 테이블 채우기"""
    sid = 0
    for type_code, steps in STAGES.items():
        for order, (name, words) in enumerate(steps, 1):
            sid += 1
            conn.execute("INSERT INTO stages VALUES (?,?,?,?)", (sid, type_code, order, name))
            conn.executemany("INSERT INTO stage_keywords (stage_id, keyword) VALUES (?,?)",
                             [(sid, w) for w in words])
