# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.plots  → docs/images/*.png (README 그래프 4장)
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RES = Path(__file__).parent / "results"
IMG = Path(__file__).resolve().parents[1] / "docs/images"
plt.rcParams["font.family"] = ["AppleGothic", "Noto Sans CJK KR", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
BLUE, ORANGE, GRAY = "#2f5bd3", "#d9822b", "#9a9a92"


def load(name):
    return json.loads((RES / name).read_text())


def stages():
    b = load("baseline.json")["stages"]
    labels = ["정확 일치", "+정규화", "+별칭", "+날짜", "+참여자"]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.bar(labels, [s["accuracy"] * 100 for s in b], color=BLUE, label="정답률 (전체)")
    ax.plot(labels, [s["precision_decided"] * 100 for s in b], "o-", color=ORANGE, label="결정한 것 중 정답")
    for i, s in enumerate(b):
        ax.text(i, s["accuracy"] * 100 + 1.5, f"{s['accuracy']:.1%}", ha="center", fontsize=9)
    ax.set_ylim(0, 105); ax.set_ylabel("%"); ax.set_title("규칙 기준선: 단계별 정답률 (20,000줄)")
    ax.legend(loc="lower right", fontsize=9)
    fig.tight_layout(); fig.savefig(IMG / "1_stages.png", dpi=150)


def bands():
    b = load("bands.json")
    t = [r[0] for r in b["curve"]]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.plot(t, [r[1] * 100 for r in b["curve"]], color=BLUE, label="자동 처리율")
    ax2 = ax.twinx()
    ax2.plot(t, [r[2] * 100 for r in b["curve"]], color=ORANGE, label="자동 확정 오답률")
    hi = b["recommend"]["high"]
    ax.axvline(hi, color=GRAY, ls="--"); ax.text(hi, 5, f" 추천 {hi}", color=GRAY)
    ax.set_xlabel("높음 구간 경계값"); ax.set_ylabel("자동 처리율 %"); ax2.set_ylabel("오답률 %")
    ax.set_title("경계값에 따른 자동 처리율과 오답률 (규칙 + LLM)")
    fig.legend(loc="lower left", bbox_to_anchor=(0.1, 0.15), fontsize=9)
    fig.tight_layout(); fig.savefig(IMG / "2_bands.png", dpi=150)


def models():
    m = load("llm_compare.json")["models"]
    names = list(m)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    x = range(len(names))
    ax.bar([i - 0.2 for i in x], [m[n]["accuracy"] * 100 for n in names], 0.4, color=BLUE, label="정답률 %")
    ax2 = ax.twinx()
    ax2.bar([i + 0.2 for i in x], [m[n]["cost_krw"] for n in names], 0.4, color=ORANGE, label="비용 (원)")
    for i, n in enumerate(names):
        ax.text(i - 0.2, m[n]["accuracy"] * 100 + 1, f"{m[n]['accuracy']:.0%}", ha="center", fontsize=9)
        ax2.text(i + 0.2, m[n]["cost_krw"], f"{m[n]['cost_krw']:,}원", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(list(x)); ax.set_xticklabels(names); ax.set_ylim(0, 105)
    ax.set_title("LLM 모델 비교 (규칙이 못 정한 300줄)")
    fig.legend(loc="upper left", bbox_to_anchor=(0.1, 0.88), fontsize=9)
    fig.tight_layout(); fig.savefig(IMG / "3_models.png", dpi=150)


def errors():
    e = load("baseline.json")["errors"]
    items = sorted(e.items(), key=lambda kv: kv[1])[-7:]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.barh([k for k, _ in items], [v for _, v in items], color=BLUE)
    ax.set_title("규칙 기준선 오류 유형 (20,000줄 중)"); ax.set_xlabel("줄 수")
    ax.tick_params(axis="y", labelsize=8)
    fig.tight_layout(); fig.savefig(IMG / "4_errors.png", dpi=150)


def main():
    IMG.mkdir(parents=True, exist_ok=True)
    for f in (stages, errors, models, bands):
        try:
            f()
        except FileNotFoundError as err:
            print("건너뜀", f.__name__, err)


if __name__ == "__main__":
    main()
