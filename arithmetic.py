"""Small, bounded calculator for standalone numeric questions."""

import ast
import decimal
import operator
import re


_QUERY = re.compile(
    r"^\s*(?:(?:please\s+)?(?:what(?:\s+is|'s)|calculate|compute|solve|evaluate)\s*:?[ \t]*)?"
    r"(?P<expr>[+\-\d().*/\s×÷−^]+?)"
    r"(?:\s*[=?.,!:]*)"
    r"(?:\s*(?:answer|reply|respond|return|give)(?:\s+with)?\s+(?:only|just)"
    r"\s+(?:the\s+)?(?:number|answer|result)[.!]?)?\s*$",
    re.I | re.ASCII,
)
_WORDS = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/", "x": "*"}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_SYMBOLS = str.maketrans({"×": "*", "÷": "/", "−": "-", "^": "**"})


def _calculate(node, source):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        raw = ast.get_source_segment(source, node)
        if len(raw) <= 40:
            return decimal.Decimal(raw)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _calculate(node.operand, source)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _calculate(node.left, source), _calculate(node.right, source)
        if type(node.op) in _OPS:
            return _OPS[type(node.op)](left, right)
        if isinstance(node.op, ast.Pow) and right == int(right) and abs(right) <= 20:
            return left ** int(right)
    raise ValueError("Unsupported expression")


def numeric_answer(question):
    if not question or len(question) > 200 or "\n" in question:
        return None
    text = re.sub(r"\b(?:plus|minus|times|multiplied by|divided by|x)\b", lambda m: _WORDS[m[0]], question.lower())
    match = _QUERY.fullmatch(text)
    if not match:
        return None
    expression = match["expr"].translate(_SYMBOLS).strip()
    if not re.search(r"\d\s*[+*/-]|\)\s*[+*/-]", expression) or re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", expression):
        return None
    try:
        tree = ast.parse(expression, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 48:
            return None
        with decimal.localcontext() as context:
            context.prec = 90
            context.Emax = 100
            context.Emin = -100
            context.traps[decimal.Underflow] = True
            result = _calculate(tree.body, expression)
            if context.flags[decimal.Inexact]:
                return "≈ " + format(result, ".15g")
            return format(result.normalize(), "f") if result else "0"
    except decimal.DivisionByZero:
        return "Division by zero is undefined."
    except (SyntaxError, ValueError, decimal.DecimalException):
        return None
