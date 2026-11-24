# AI 작성, 검토: 최다정 (2026-11-20)
# 연기 테스트(smoke test): 테스트 도구와 CI가 제대로 도는지만 확인한다.
# 진짜 기능 테스트(경계값 등)는 core/를 만들 때 직접 짠다 (C 모드).

import sys


def test_python_version_is_supported():
    # 3.10 미만이면 실패 → CI와 내 컴퓨터의 Python이 너무 다르면 알려 준다
    assert sys.version_info >= (3, 10)


def test_pytest_finds_this_file():
    # 이 함수가 결과에 보이면 pytest가 tests/ 폴더를 찾은 것
    assert 1 + 1 == 2
