# AI 초안, 검토: 최다정 (2026-11-27)
# 계산기 (2층, ADR 014). eval을 쓰지 않고 ast 나무를 직접 걸어서 허용한 것만 계산한다.
# "(120 + 95) / 2" → 107.5,  "avg(120, 95, 80)" → 98.333,  "__import__('os')" → 거부
import ast
import operator

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
FUNCS = {"avg": lambda *x: sum(x) / len(x), "sum": lambda *x: sum(x), "min": min, "max": max}


class CalcError(ValueError):
    pass


def _ev(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):   # bool은 막는다
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        right = _ev(node.right)
        if isinstance(node.op, ast.Div) and right == 0:
            raise CalcError("0으로 나눌 수 없음")
        return OPS[type(node.op)](_ev(node.left), right)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _ev(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS
            and not node.keywords and node.args):
        return FUNCS[node.func.id](*[_ev(a) for a in node.args])
    raise CalcError(f"허용하지 않는 식: {type(node).__name__}")


def calculate(expr):
    if len(expr) > 500:
        raise CalcError("식이 너무 김")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise CalcError(f"식 오류: {e.msg}") from None
    return round(_ev(tree.body), 3)


def numbers_in(expr):
    """식에 들어간 숫자들 (평가에서 '지어낸 숫자' 검사용)"""
    return [n.value for n in ast.walk(ast.parse(expr, mode="eval"))
            if isinstance(n, ast.Constant) and type(n.value) in (int, float)]
