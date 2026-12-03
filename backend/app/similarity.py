"""Similar solutions within a task: a hint for the teacher, not a verdict.

Code is normalised through the AST — identifiers, constants and docstrings are replaced by placeholders —
so renaming variables or rewording comments does not hide a copy. Pairs are compared with difflib on the
normalised token sequence.
"""
from __future__ import annotations

import ast
import io
import tokenize
from difflib import SequenceMatcher
from itertools import combinations


class _Normalize(ast.NodeTransformer):
    def visit_Name(self, node: ast.Name):
        return ast.copy_location(ast.Name(id="_v", ctx=node.ctx), node)

    def visit_arg(self, node: ast.arg):
        node.arg = "_a"
        node.annotation = None
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef):
        node.name = "_f"
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant) \
                and isinstance(node.body[0].value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
        self.generic_visit(node)
        return node

    def visit_Constant(self, node: ast.Constant):
        return ast.copy_location(ast.Constant(value=type(node.value).__name__), node)


def fingerprint(code: str) -> list[str]:
    """Token sequence of the normalised program; falls back to raw tokens when the code does not parse."""
    try:
        tree = _Normalize().visit(ast.parse(code))
        ast.fix_missing_locations(tree)
        code = ast.unparse(tree)
    except (SyntaxError, ValueError):
        pass
    tokens = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(code).readline):
            if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
                continue
            tokens.append(tok.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        tokens = code.split()
    return tokens


def similar_pairs(subs: list[dict], starter: str = "", threshold: float = 0.85, min_tokens: int = 15) -> list[dict]:
    """subs: [{student_id, student_name, code, ...}] — one (latest) solution per student."""
    base = fingerprint(starter) if starter else []
    prints = [(s, fingerprint(s["code"])) for s in subs]
    # Tiny answers and untouched starter code are alike by design, not copied.
    prints = [(s, fp) for s, fp in prints
              if len(fp) >= min_tokens and not (base and SequenceMatcher(None, fp, base, autojunk=False).ratio() >= 0.9)]
    pairs = []
    for (a, fa), (b, fb) in combinations(prints, 2):
        m = SequenceMatcher(None, fa, fb, autojunk=False)
        if m.real_quick_ratio() < threshold or m.quick_ratio() < threshold:
            continue
        ratio = m.ratio()
        if ratio >= threshold:
            pairs.append({"a": a, "b": b, "similarity": round(ratio * 100, 1)})
    return sorted(pairs, key=lambda p: -p["similarity"])
