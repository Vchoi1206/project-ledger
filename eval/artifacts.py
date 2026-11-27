# AI 초안, 검토: 최다정 (2026-11-27)
# 생성기가 만든 비현실적인 줄 (데이터 명세 10장 "알려진 문제") → 평가에서 뺀다


def same_series_pair(project_ids, projects):
    """알려진 문제 3: 같은 상시 업무의 작년·올해를 한 줄에 묶은 줄 ('민원 응대·[민원 응대] 공통 명단 정리')"""
    ids = list(project_ids)
    return len(ids) >= 2 and len({projects[i]["base"] for i in ids}) == 1
