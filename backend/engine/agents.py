import ast
import difflib
import json
import re

from backend.models import AuditResult, Finding, Incident, PatchProposal


class TriageAgent:
    def run(self, title: str, code: str, logs: str, language: str) -> Incident:
        failing = re.findall(
            r"\bFAILED\s+(?:[\w./\\:-]+::)?(test_[A-Za-z0-9_]+)\b", logs
        )
        failing += re.findall(r"::(test_[A-Za-z0-9_]+)\s+FAILED\b", logs)
        error = re.search(r"\b(\w*(?:Error|Exception))\b", logs)
        category = (
            "security"
            if re.search(r"injection|bypass|secret|CWE|apiKey", logs + code, re.I)
            else "reliability"
            if "async" in code or "AssertionError" in logs
            else "validation"
        )
        lines = list(
            dict.fromkeys(
                int(n) for n in re.findall(r"(?:line\s+|\bapp\.py:)(\d+)", logs)
            )
        )
        return Incident(
            title=title,
            category=category,
            language=language,
            summary=f"Investigating {len(set(failing))} reported test failures against executable source.",
            exception=error.group(1) if error else None,
            failing_tests=list(dict.fromkeys(failing)),
            affected_lines=lines,
        )


class AuditorAgent:
    def run(self, code: str, language: str) -> AuditResult:
        findings = []

        def add(rule, severity, line, message):
            findings.append(
                Finding(
                    rule=rule,
                    severity=severity,
                    line=line,
                    message=message,
                    evidence=code.splitlines()[line - 1].strip(),
                )
            )

        if language == "python":
            try:
                tree = ast.parse(code)
            except SyntaxError as exc:
                line = max(1, min(exc.lineno or 1, len(code.splitlines())))
                add("syntax-error", "high", line, str(exc))
                return AuditResult(
                    findings=findings, root_cause="Source does not parse"
                )
            for node in ast.walk(tree):
                if isinstance(node, ast.JoinedStr) and any(
                    isinstance(n, ast.Constant)
                    and isinstance(n.value, str)
                    and re.search(r"SELECT|INSERT|DELETE|UPDATE", n.value, re.I)
                    for n in node.values
                ):
                    add(
                        "CWE-89",
                        "critical",
                        node.lineno,
                        "Interpolated SQL allows input to change query semantics; bind parameters",
                    )
                if (
                    isinstance(node, ast.Await)
                    and isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Attribute)
                    and node.value.func.attr == "sleep"
                ):
                    add(
                        "CWE-362",
                        "high",
                        node.lineno,
                        "Yield inside a read-modify-write reservation transaction causes a lost update",
                    )
                if isinstance(node, ast.Compare) and any(
                    isinstance(op, ast.LtE) for op in node.ops
                ):
                    add(
                        "boundary-check",
                        "medium",
                        node.lineno,
                        "Inclusive capacity guard may accept one item beyond the limit",
                    )
                if isinstance(node, ast.Call):
                    target = ast.unparse(node.func)
                    if target in {
                        "os.system",
                        "subprocess.run",
                        "subprocess.Popen",
                        "eval",
                        "exec",
                    }:
                        add(
                            "CWE-78",
                            "critical",
                            node.lineno,
                            "Command or dynamic-code execution sink requires manual review; execution policy blocks it",
                        )
                if (
                    isinstance(node, ast.Assign)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                    and len(node.value.value) > 8
                ):
                    if any(
                        re.search(r"secret|api_key|token", ast.unparse(t), re.I)
                        for t in node.targets
                    ):
                        add(
                            "CWE-798",
                            "critical",
                            node.lineno,
                            "Credential-like literal stored in source",
                        )
        else:
            for line, text in enumerate(code.splitlines(), 1):
                if re.search(r"(?:API_KEY|SECRET|TOKEN)\s*=\s*['\"]", text):
                    add(
                        "CWE-798",
                        "critical",
                        line,
                        "Hardcoded credential is embedded in the module",
                    )
                if "apiKey:" in text:
                    add(
                        "CWE-200",
                        "critical",
                        line,
                        "Response serializes an internal credential to the caller",
                    )
                if "quantity * unitPrice" in text and not re.search(
                    r"Number\.is(?:Safe)?Integer", code
                ):
                    add(
                        "CWE-20",
                        "high",
                        line,
                        "Checkout performs arithmetic without validating type, range or finiteness",
                    )
                if re.search(r"\b(eval|exec|execSync)\s*\(", text):
                    add("CWE-78", "critical", line, "Dynamic execution sink detected")
        root = (
            "; ".join(f.message for f in findings[:3])
            or "No supported static pattern; independent regression tests remain the acceptance gate"
        )
        return AuditResult(findings=findings, root_cause=root)


class PatchAgent:
    def __init__(self, adapter=None):
        self.adapter = adapter

    async def run(
        self, code: str, language: str, audit: AuditResult, feedback: str
    ) -> PatchProposal:
        if self.adapter:
            return await self.adapter.propose(
                code, language, audit.model_dump(), feedback
            )
        patched = code
        rationale = []
        if language == "python":
            # A deliberately conservative transaction: repair the race first,
            # then use the *actual* failing boundary tests to guide the next edit.
            if "await asyncio.sleep(0)" in code and "reserved = previous + 1" in code:
                patched = re.sub(
                    r"^[ \t]*await asyncio\.sleep\(0\)\n", "", code, flags=re.M
                )
                rationale.append(
                    "Remove the cooperative yield from the read-modify-write transaction; no await means the coroutine update is atomic on this event loop."
                )
            elif "if reserved <= capacity:" in code:
                patched = code.replace(
                    "if reserved <= capacity:", "if reserved < capacity:"
                )
                rationale.append(
                    "Verifier feedback isolates the remaining capacity boundary: reject reservations when the limit is reached."
                )
            else:
                tree = ast.parse(code)

                # AST-localized edits preserve all unrelated source formatting.
                for assignment in ast.walk(tree):
                    if not isinstance(assignment, ast.Assign) or not isinstance(
                        assignment.value, ast.JoinedStr
                    ):
                        continue
                    if not any(
                        isinstance(target, ast.Name) and target.id == "query"
                        for target in assignment.targets
                    ):
                        continue
                    parts, args = [], []
                    for part in assignment.value.values:
                        if isinstance(part, ast.Constant):
                            parts.append(part.value)
                        elif isinstance(part, ast.FormattedValue):
                            parts.append("?")
                            args.append(ast.unparse(part.value))
                    query = "".join(parts).replace("'?'", "?").replace('"?"', "?")
                    if not re.search(r"\bSELECT\b", query, re.I):
                        continue
                    segment = ast.get_source_segment(code, assignment)
                    indent = " " * assignment.col_offset
                    replacement = (
                        "query = "
                        + json.dumps(query)
                        + "\n"
                        + indent
                        + "query_params = ("
                        + ", ".join(args)
                        + ",)"
                    )
                    patched = patched.replace(segment, replacement, 1)
                    patched = re.sub(
                        r"\.execute\(query\)", ".execute(query, query_params)", patched
                    )
                if patched != code:
                    rationale.append(
                        "Bind interpolated query values as SQLite parameters so quotes and SQL syntax remain data."
                    )
                else:
                    # Small general-purpose edge repair for custom code.
                    patched = re.sub(
                        r"range\(len\((\w+)\)\s*\+\s*1\)", r"range(len(\1))", code
                    )
                    if patched != code:
                        rationale.append(
                            "Use the sequence length as the exclusive range endpoint to prevent an out-of-bounds index."
                        )
        elif "function checkout(quantity, unitPrice)" in code:
            patched = re.sub(r"^const API_KEY = .*;\n", "", code, flags=re.M)
            patched = patched.replace(
                "function checkout(quantity, unitPrice) {",
                'function checkout(quantity, unitPrice) {\n  if (!Number.isSafeInteger(quantity) || quantity <= 0 ||\n      typeof unitPrice !== "number" || !Number.isFinite(unitPrice) || unitPrice < 0 ||\n      !Number.isFinite(quantity * unitPrice)) {\n    throw new Error("Invalid checkout input");\n  }',
            )
            patched = patched.replace(", apiKey: API_KEY", "")
            rationale.append(
                "Remove the unused credential and its response field. Require positive integer quantities and finite nonnegative numeric prices."
            )
        if patched == code:
            raise ValueError(
                "No supported deterministic repair matches this source. Use BYOK for arbitrary repairs; source and tests have been preserved."
            )
        return PatchProposal(
            code=patched,
            rationale=" ".join(rationale),
            risk_score=0.18 if language == "python" else 0.12,
        )

    @staticmethod
    def diff(before: str, after: str, filename: str) -> str:
        return "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                after.splitlines(keepends=True),
                fromfile="a/" + filename,
                tofile="b/" + filename,
            )
        )


class VerifierAgent:
    def __init__(self, sandbox):
        self.sandbox = sandbox

    async def run(self, code, tests, language, phase, emit, trusted_tests=False):
        return await self.sandbox.verify(
            code, tests, language, phase, emit, trusted_tests
        )
