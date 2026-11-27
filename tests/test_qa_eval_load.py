# AI 초안, 검토: 최다정 (2026-11-27)
from eval.qa_eval import load_questions


def test_paraphrase_copies_original_settings():
    qs = {q["id"]: q for q in load_questions()}
    x, q = qs["X09b"], qs["Q09b"]
    assert x["q"] != q["q"] and x["role"] == "member" and x["person"] == 265
    assert x["expect_tools"] == q["expect_tools"] and x["of"] == "Q09b"
    assert not any(q["kind"] == "paraphrase" for q in qs.values())
