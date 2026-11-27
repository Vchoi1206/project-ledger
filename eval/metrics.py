# AI 초안, 검토: 최다정 (2026-11-27)
# 줄 단위 채점. 정답과 예측은 프로젝트 ID 묶음(frozenset). 빈 묶음 = 프로젝트 없음, None = 정하지 못함


def exact(pred, gold):
    """완전 일치 (기본 지표): 묶음이 정확히 같아야 1"""
    return pred is not None and pred == gold


def overlap(pred, gold):
    """부분 일치 (보조 지표): 겹친 수 / 합친 수. {9} vs {9,10} → 0.5"""
    if pred is None:
        return 0.0
    if not pred and not gold:
        return 1.0
    return len(pred & gold) / len(pred | gold)


def summary(pairs):
    """[(예측, 정답)] → 전체·단일 정답·다중 정답 줄별 완전/부분 일치"""
    def part(sel):
        n = len(sel)
        return dict(n=n,
                    exact=round(sum(exact(p, g) for p, g in sel) / n, 4) if n else None,
                    overlap=round(sum(overlap(p, g) for p, g in sel) / n, 4) if n else None)
    return {"all": part(pairs),
            "single": part([(p, g) for p, g in pairs if len(g) <= 1]),
            "multi": part([(p, g) for p, g in pairs if len(g) >= 2])}
