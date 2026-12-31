"""Conservatively locate native Mutmut variants against the candidate source."""

from __future__ import annotations

import ast
import io
import os
import re
from collections import defaultdict

_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def _functions(tree: ast.Module):
    for node in tree.body:
        if isinstance(node, _FUNCTION):
            yield f"x_{node.name}", node
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, _FUNCTION):
                    yield f"xǁ{node.name}ǁ{method.name}", method


def _span(
    original: str, variant: str, name: str, function: str
) -> tuple[int, int] | None:
    """Compare exact source text after undoing only the trampoline rename.

    Include every candidate line for insertions and repeated text. A replacement
    of a multiline expression touches the entire original expression.
    """
    header = re.match(r"(?:async\s+)?def\s+" + re.escape(name) + r"\b", variant)
    if not header:
        return None
    end = header.end()
    restored = variant[: end - len(name)] + function + variant[end:]
    if restored == original:
        return None
    left = len(os.path.commonprefix((original, restored)))
    right = len(original) - len(os.path.commonprefix((original[::-1], restored[::-1])))
    # For insertion or repeated runs, both possible boundaries matter.
    first, last = sorted((left, right))
    start = original.count("\n", 0, first)
    end = original.count("\n", 0, last)
    if left > right and start != end:
        return None
    return start, end


def excluded_variants(
    code: str,
    variants: dict[str, str],
    names: list[str],
    changed: set[int],
    deletions: set[int],
) -> set[str]:
    """Exclude only proven off-line variants of an otherwise measured function."""
    groups = defaultdict(list)
    for name in names:
        groups[name.rpartition("__mutmut_")[0]].append(name)
    definitions = defaultdict(list)
    for key, node in _functions(ast.parse(code)):
        definitions[key].append(node)
    lines = list(io.StringIO(code, newline=""))
    excluded = set()
    for key, group in groups.items():
        if len(definitions[key]) != 1:
            continue
        node = definitions[key][0]
        start, end = node.lineno, node.end_lineno
        if any(start <= line <= end for line in deletions):
            continue
        # Positions in the AST use UTF-8 bytes, not character offsets.
        segment = [line.encode() for line in lines[start - 1 : end]]
        segment[-1] = segment[-1][: node.end_col_offset]
        segment[0] = segment[0][node.col_offset :]
        original = b"".join(segment).decode()
        outside = set()
        for name in group:
            span = _span(original, variants[name], name, node.name)
            if span is None:
                break
            first, last = span
            if changed.isdisjoint(range(start + first, start + last + 1)):
                outside.add(name)
        else:
            # The independent verifier requires evidence for each target.
            # No localized site is not proof of an empty mutable scope.
            if len(outside) < len(group):
                excluded.update(outside)
    return excluded
