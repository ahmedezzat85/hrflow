"""Raw SQL check for the Support service. Run: python -m tools.check_raw_sql

The audit sees every change made through the session. Raw SQL text goes around it, so application code (app/) may
not write with raw SQL: no INSERT, UPDATE, DELETE, MERGE, TRUNCATE or COPY in text(), exec_driver_sql() or a string
passed straight to execute(). Read-only raw SQL is allowed. Schema changes belong in migrations/, which this check
does not scan.
"""
import ast
import os
import re
import sys

BE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCANNED = ("app",)
WRITE = re.compile(r"(?i)\b(insert|update|delete|merge|truncate|copy)\b")
RAW_SQL_CALLS = {"text", "exec_driver_sql", "execute", "executemany"}


def _called_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _string_parts(node: ast.AST) -> list[str]:
    """The literal text of a string argument, including the fixed parts of f-strings and + joins."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return _string_parts(node.left) + _string_parts(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return _string_parts(node.func.value)
    return []


def check_source(source: str, path: str) -> list[str]:
    problems = []
    for node in ast.walk(ast.parse(source, filename=path)):
        if not isinstance(node, ast.Call) or _called_name(node) not in RAW_SQL_CALLS or not node.args:
            continue
        sql = " ".join(_string_parts(node.args[0]))
        if WRITE.search(sql):
            problems.append(f"{path}:{node.lineno}: raw SQL writes are not allowed in application code; "
                            "change rows through the session so the audit sees them")
    return problems


def check(root: str = BE_ROOT) -> list[str]:
    problems = []
    for top in SCANNED:
        for folder, _, files in os.walk(os.path.join(root, top)):
            for name in sorted(files):
                if name.endswith(".py"):
                    path = os.path.join(folder, name)
                    with open(path, encoding="utf-8") as f:
                        problems += check_source(f.read(), os.path.relpath(path, root))
    return problems


def main() -> int:
    problems = check()
    for p in problems:
        print(p)
    print("raw SQL check:", "failed" if problems else "passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
