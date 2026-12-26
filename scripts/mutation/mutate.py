"""Mutation test one module: do its tests notice when the code is broken?

Each mutant is one small change to the module (a flipped comparison, ``+`` for
``-``, ``and`` for ``or``, a dropped ``not``, a negated ``if``, a number off by
one, ``True`` for ``False``, ``return None``, ``break`` for ``continue``). The
module's tests run against each one. A mutant the tests fail on is *killed*; one
they pass is a *survivor*, a change no test would notice.

usage::

    python scripts/mutation/mutate.py src/utils/strings_csv.py --base origin/release/5.0.0
    python scripts/mutation/mutate.py src/parser/ini_parser.py --lines 60-90,120
    python scripts/mutation/mutate.py src/utils/version.py --tests tests/test_version.py

``python scripts/mutation/mutate.py --write-stubs DIR`` writes the winreg and
WindowsError stand-ins the tests need off Windows; put DIR on PYTHONPATH.

``--base REF`` mutates only the lines the working tree changed against REF (what
a PR review wants); ``--lines`` names them by hand; neither mutates the whole
module. ``--tests`` defaults to every test file that names the module. Each
worker runs in its own copy of the repo, so the checkout is never changed.

mutmut is not used because it refuses packages named ``src``.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

CMP_SWAP = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
BIN_SWAP = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.Mult,
    ast.FloorDiv: ast.Mult,
    ast.Mod: ast.FloorDiv,
    ast.BitOr: ast.BitAnd,
    ast.BitAnd: ast.BitOr,
}
LOG_NAMES = {"logger", "log", "logging", "_log", "LOG", "_logger"}

# Copied into each worker; the rest of the repo (builds, caches) is left out.
COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    "venv",
    "build",
    "dist",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    "htmlcov",
    "portable_data",
)

# On Linux and macOS the settings code imports winreg and names WindowsError.
WINREG_STUB = (
    "HKEY_CURRENT_USER = 1\nHKEY_LOCAL_MACHINE = 2\nKEY_READ = 1\nKEY_WRITE = 2\n"
    "KEY_ALL_ACCESS = 3\nREG_SZ = 1\nREG_DWORD = 4\n\n\n"
    "class error(OSError):\n    pass\n\n\n"
    "def _not_found(*args, **kwargs):\n    raise FileNotFoundError('winreg stub')\n\n\n"
    "OpenKey = OpenKeyEx = QueryValueEx = CreateKey = CreateKeyEx = SetValueEx = "
    "_not_found\nDeleteValue = DeleteKey = EnumKey = EnumValue = QueryInfoKey = "
    "CloseKey = _not_found\n"
)
SITECUSTOMIZE_STUB = (
    "import builtins\n\nif not hasattr(builtins, 'WindowsError'):\n"
    "    builtins.WindowsError = OSError\n"
)


def skip_lines(tree: ast.AST) -> set[int]:
    """Lines in docstrings and logger calls: mutants there change no behaviour."""
    out: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (
            isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            )
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            out.update(range(body[0].lineno, body[0].end_lineno + 1))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in LOG_NAMES
        ):
            out.update(range(node.lineno, node.end_lineno + 1))
    return out


def candidates(tree: ast.AST) -> list[tuple[int, tuple, str]]:
    """Every mutation point as (node index in ast.walk order, kind, description)."""
    skip = skip_lines(tree)
    muts = []
    for i, node in enumerate(ast.walk(tree)):
        line = getattr(node, "lineno", None)
        if line is None or line in skip:
            continue
        if isinstance(node, ast.Compare):
            for j, op in enumerate(node.ops):
                if type(op) in CMP_SWAP:
                    new = CMP_SWAP[type(op)].__name__
                    muts.append((i, ("cmp", j), f"{type(op).__name__}->{new}"))
        elif isinstance(node, (ast.BinOp, ast.AugAssign)) and type(node.op) in BIN_SWAP:
            new = BIN_SWAP[type(node.op)].__name__
            muts.append((i, ("op",), f"{type(node.op).__name__}->{new}"))
        elif isinstance(node, ast.BoolOp):
            muts.append((i, ("bool",), "and<->or"))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            muts.append((i, ("unnot",), "drop not"))
        elif isinstance(node, (ast.If, ast.While, ast.IfExp)):
            muts.append((i, ("negif",), "negate condition"))
        elif isinstance(node, ast.Constant) and type(node.value) in (bool, int, float):
            if isinstance(node.value, bool):
                muts.append((i, ("const",), f"{node.value}->{not node.value}"))
            else:
                muts.append((i, ("const",), f"{node.value}->{node.value + 1}"))
        elif (
            isinstance(node, ast.Return)
            and node.value is not None
            and not (isinstance(node.value, ast.Constant) and node.value.value is None)
        ):
            muts.append((i, ("retnone",), "return None"))
        elif isinstance(node, ast.Break):
            muts.append((i, ("brk",), "break->continue"))
        elif isinstance(node, ast.Continue):
            muts.append((i, ("cont",), "continue->break"))
    return muts


def apply(tree: ast.AST, index: int, kind: tuple) -> str:
    """Source of the module with one mutation made."""
    new_tree = copy.deepcopy(tree)
    node = list(ast.walk(new_tree))[index]
    what = kind[0]
    if what == "cmp":
        node.ops[kind[1]] = CMP_SWAP[type(node.ops[kind[1]])]()
    elif what == "op":
        node.op = BIN_SWAP[type(node.op)]()
    elif what == "bool":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif what == "unnot":
        node.operand = ast.UnaryOp(op=ast.Not(), operand=node.operand)
    elif what == "negif":
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
    elif what == "const":
        node.value = (
            (not node.value) if isinstance(node.value, bool) else node.value + 1
        )
    elif what == "retnone":
        node.value = ast.Constant(None)
    elif what == "brk":
        node.__class__ = ast.Continue
    elif what == "cont":
        node.__class__ = ast.Break
    ast.fix_missing_locations(new_tree)
    return ast.unparse(new_tree)


def parse_lines(spec: str) -> set[int]:
    """'10-20,33' -> {10, ..., 20, 33}."""
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        lo, _, hi = part.partition("-")
        out.update(range(int(lo), int(hi or lo) + 1))
    return out


def changed_lines(module: str, base: str) -> set[int]:
    """Lines of the working tree's module that are new or changed against base."""
    diff = subprocess.run(
        ["git", "diff", "-U0", base, "--", module],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    out: set[int] = set()
    for match in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff, re.M):
        start, count = int(match.group(1)), int(match.group(2) or 1)
        out.update(range(start, start + count))
    return out


def tests_naming(module: str) -> list[str]:
    """Test files that import the module, by its dotted name or from its package."""
    dotted = module[:-3].replace("/", ".")
    package, _, stem = dotted.rpartition(".")
    pattern = re.compile(
        rf"\b{re.escape(dotted)}\b|from {re.escape(package)} import [^\n]*\b{stem}\b"
    )
    return sorted(
        str(path.relative_to(REPO)).replace(os.sep, "/")
        for path in (REPO / "tests").glob("test_*.py")
        if pattern.search(path.read_text(encoding="utf-8", errors="replace"))
    )


def write_stubs(folder: Path) -> Path:
    """winreg and WindowsError stand-ins, so the tests import off Windows.

    Put the folder on PYTHONPATH (``--write-stubs DIR`` does this for a plain
    pytest run, as the review workflow's runner needs).
    """
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "winreg.py").write_text(WINREG_STUB, encoding="utf-8")
    (folder / "sitecustomize.py").write_text(SITECUSTOMIZE_STUB, encoding="utf-8")
    return folder


def make_workers(count: int, scratch: Path) -> tuple[list[Path], str]:
    """Repo copies to mutate in, and a PYTHONPATH with stubs where needed."""
    roots = []
    for n in range(count):
        root = scratch / f"w{n}"
        shutil.copytree(REPO, root, ignore=COPY_IGNORE)
        roots.append(root)
    paths = [os.environ.get("PYTHONPATH", "")]
    if os.name != "nt":
        paths.insert(0, str(write_stubs(scratch / "stubs")))
    return roots, os.pathsep.join(p for p in paths if p)


def run_tests(
    root: Path,
    module: str,
    code: str,
    tests: list[str],
    timeout: float,
    pythonpath: str,
) -> str:
    """killed, survived, timeout or crashedN (a signal, e.g. out of memory)."""
    path = root / module
    original = path.read_text(encoding="utf-8")
    path.write_text(code, encoding="utf-8")
    env = dict(
        os.environ,
        PYTHONPATH=pythonpath,
        QT_QPA_PLATFORM="offscreen",
        PYTHONDONTWRITEBYTECODE="1",
    )
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-x",
                "-q",
                "-p",
                "no:cacheprovider",
                "--tb=no",
                "-o",
                "addopts=",
                *tests,
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return "timeout"
    finally:
        path.write_text(original, encoding="utf-8")
    if proc.returncode < 0:
        return f"crashed{proc.returncode}"
    return "killed" if proc.returncode else "survived"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "module", help="path from the repo root, e.g. src/utils/version.py"
    )
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--base", help="mutate only lines changed against this git ref")
    where.add_argument("--lines", help="mutate only these lines, e.g. 10-20,33")
    parser.add_argument(
        "--tests", nargs="+", help="test files (default: those naming the module)"
    )
    parser.add_argument(
        "--max", type=int, default=60, help="most mutants to run (default 60)"
    )
    parser.add_argument(
        "--budget",
        type=float,
        default=900,
        help="stop starting mutants after this many seconds (default 900)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=2,
        help="parallel repo copies (default 2; more can run out of memory)",
    )
    parser.add_argument("--out", help="write every mutant's result to this JSON file")
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["--write-stubs"] and len(argv) == 2:
        print(write_stubs(Path(argv[1])))
        return 0
    args = parser.parse_args(argv)

    module = args.module.replace(os.sep, "/")
    source = (REPO / module).read_text(encoding="utf-8")
    tree = ast.parse(source)
    nodes = list(ast.walk(tree))
    wanted = (
        changed_lines(module, args.base)
        if args.base
        else parse_lines(args.lines) if args.lines else None
    )
    tests = args.tests or tests_naming(module)
    if not tests:
        print(f"{module}: no test file names this module, so every mutant survives.")
        return 1

    jobs = []
    for index, kind, desc in candidates(tree):
        line = nodes[index].lineno
        if wanted is not None and line not in wanted:
            continue
        try:
            code = apply(tree, index, kind)
            compile(code, module, "exec")
        except (SyntaxError, ValueError, TypeError):
            continue
        jobs.append((line, desc, code))
    skipped = max(0, len(jobs) - args.max)
    jobs = jobs[: args.max]
    if not jobs:
        print(f"{module}: nothing to mutate on those lines.")
        return 0

    with tempfile.TemporaryDirectory(prefix="mutate-") as scratch:
        roots, pythonpath = make_workers(max(1, args.workers), Path(scratch))
        started = time.monotonic()
        baseline = run_tests(roots[0], module, source, tests, 1800, pythonpath)
        took = time.monotonic() - started
        if baseline != "survived":
            print(
                f"{module}: the tests fail before any mutation ({baseline}); "
                f"fix that first: {' '.join(tests)}"
            )
            return 2
        timeout = max(30.0, took * 4)
        print(
            f"{module}: {len(jobs)} mutants, {len(tests)} test files, "
            f"baseline {took:.1f}s",
            flush=True,
        )

        free: queue.Queue[Path] = queue.Queue()
        for root in roots:
            free.put(root)
        results: list[str | None] = [None] * len(jobs)

        def run(ix: int) -> None:
            if time.monotonic() - started > args.budget:
                results[ix] = "not run"
                return
            root = free.get()
            try:
                results[ix] = run_tests(
                    root, module, jobs[ix][2], tests, timeout, pythonpath
                )
            finally:
                free.put(root)

        with ThreadPoolExecutor(len(roots)) as pool:
            list(pool.map(run, range(len(jobs))))

    lines = source.splitlines()
    records = [
        {
            "line": line,
            "mutation": desc,
            "result": result,
            "source": lines[line - 1].strip(),
        }
        for (line, desc, _), result in zip(jobs, results)
    ]
    counts = Counter(r["result"] for r in records)
    ran = len(records) - counts["not run"]
    caught = counts["killed"] + counts["timeout"]
    crashed = sum(v for k, v in counts.items() if k.startswith("crashed"))
    print(
        f"{module}: caught {caught}/{ran} ({100 * caught / max(1, ran):.0f}%)"
        + (f", {counts['not run']} not run (time budget)" if counts["not run"] else "")
        + (f", {skipped} over --max not run" if skipped else "")
        + (
            f", {crashed} crashed (out of memory? not counted as caught)"
            if crashed
            else ""
        )
    )
    for r in records:
        if r["result"] == "survived":
            print(f"  survived {module}:{r['line']} {r['mutation']}: {r['source']}")
    if args.out:
        Path(args.out).write_text(
            json.dumps(
                {"module": module, "tests": tests, "mutants": records}, indent=1
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
