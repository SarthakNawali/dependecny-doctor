"""Find concrete consumer sites still using a changed contract."""

from tree_sitter import Node

from backend.core.parser.base_parser import arguments, text, walk
from backend.models.analysis_report import Evidence, FileChange, Issue, SymbolChange
from backend.models.dependency import Binding, Import, ParsedFile


def property_name(node: Node) -> str | None:
    if node.type == "member_expression":
        return text(node.child_by_field_name("property"))
    if node.type == "subscript_expression":
        index = node.child_by_field_name("index")
        if index and index.type == "string":
            return text(index)[1:-1]
    return None


def visible(node: Node, name: str, scope: Node) -> bool:
    """Reject uses shadowed by a nearer parameter or block declaration."""
    parent = node.parent
    while parent and parent != scope:
        params = parent.child_by_field_name("parameters") or parent.child_by_field_name(
            "parameter"
        )
        if params and any(
            n.type == "identifier" and text(n) == name for n in walk(params)
        ):
            return False
        if parent.type == "statement_block":
            for stmt in parent.named_children:
                if stmt.type in ("lexical_declaration", "variable_declaration") and any(
                    text(v.child_by_field_name("name")) == name
                    for v in stmt.named_children
                ):
                    return False
                if (
                    stmt.type == "function_declaration"
                    and text(stmt.child_by_field_name("name")) == name
                ):
                    return False
        parent = parent.parent
    return parent == scope


def result_reads(call: Node, issues, path):
    """Follow an immediate access, destructuring, or a local immutable result."""
    value = call
    while value.parent and value.parent.type in (
        "await_expression",
        "parenthesized_expression",
        "non_null_expression",
        "as_expression",
    ):
        value = value.parent
    parent = value.parent
    if not parent:
        return
    if parent.child_by_field_name("object") == value:
        yield property_name(parent), parent
    elif (
        parent.type == "variable_declarator"
        and parent.child_by_field_name("value") == value
    ):
        name = parent.child_by_field_name("name")
        if not name:
            return
        if name.type == "object_pattern":
            for item in arguments(name):
                key = (
                    item.child_by_field_name("key")
                    or item.child_by_field_name("left")
                    or item
                )
                yield text(key).strip("'\""), key
        elif name.type == "identifier" and parent.parent.children[0].type == "const":
            scope = parent.parent.parent
            for use in walk(scope):
                if use.start_byte < parent.end_byte or use.type not in (
                    "member_expression",
                    "subscript_expression",
                ):
                    continue
                obj = use.child_by_field_name("object")
                if (
                    obj
                    and obj.type == "identifier"
                    and text(obj) == text(name)
                    and visible(obj, text(name), scope)
                ):
                    yield property_name(use), use
        else:
            issues.append(
                Issue(
                    code="unsupported_binding",
                    path=path,
                    line=name.start_point.row + 1,
                    revision="head",
                    message="Cannot track a mutable or complex call result",
                )
            )


def missing_export(path: str, name: str, line: int) -> Evidence:
    return Evidence(
        code="missing_export",
        line=line,
        symbol=name,
        message=f"{path} no longer exports {name}",
    )


def binding_uses(root: Node, binding: Binding, name: str):
    """Yield references to a named binding or an imported namespace member."""
    for node in walk(root):
        if binding.imported == "*":
            if property_name(node) != name:
                continue
            ref = node.child_by_field_name("object")
        elif node.type == "identifier":
            ref = node
        else:
            continue
        if ref and text(ref) == binding.local and visible(ref, binding.local, root):
            yield node


def call_evidence(node: Node, symbol: SymbolChange, path: str, issues: list[Issue]):
    call = node.parent
    if (
        not call
        or call.type != "call_expression"
        or call.child_by_field_name("function") != node
    ):
        return
    if symbol.previous_kind == "function" and symbol.kind == "class":
        yield Evidence(
            code="not_callable",
            line=node.start_point.row + 1,
            symbol=symbol.name,
            message=f"{symbol.name} is now a class but is called without new",
        )
    if not symbol.removed_fields:
        return
    for field, use in result_reads(call, issues, path):
        if field is None:
            issues.append(
                Issue(
                    code="computed_access",
                    path=path,
                    line=use.start_point.row + 1,
                    revision="head",
                    message=f"Cannot resolve computed property of {symbol.name}",
                )
            )
        elif field in symbol.removed_fields:
            yield Evidence(
                code="removed_field",
                symbol=symbol.name,
                field=field,
                line=use.start_point.row + 1,
                message=f"{symbol.name} no longer returns {field}",
            )


def consumer_evidence(
    change: FileChange,
    sites: list[Import],
    facts: ParsedFile,
    root: Node,
    issues: list[Issue],
) -> list[Evidence]:
    evidence = []
    if root.has_error:
        # The pipeline already reported this syntax error. Do not rely on recovered nodes.
        return []
    for symbol in change.symbols:
        if not symbol.exported or symbol.status == "added":
            continue
        original = symbol.previous_name or symbol.name
        missing = symbol.status in ("removed", "renamed")
        if not (missing or symbol.removed_fields or symbol.previous_kind == "function"):
            continue
        for site in sites:
            if site.kind == "reexport":
                for item in facts.exports:
                    if (
                        item.source != site.source
                        or not site.start_byte <= item.start_byte < site.end_byte
                    ):
                        continue
                    if item.local == original and missing:
                        evidence.append(
                            missing_export(change.path, original, item.line)
                        )
                    elif item.local in ("*", original):
                        issues.append(
                            Issue(
                                code="indirect_export",
                                path=facts.path,
                                line=site.line,
                                revision="head",
                                message=f"Cannot trace {original} through re-exported bindings",
                            )
                        )
                continue
            for binding in site.bindings:
                if binding.imported not in ("*", original):
                    continue
                if missing and binding.imported != "*":
                    evidence.append(missing_export(change.path, original, site.line))
                    continue
                if binding.type_only:
                    continue
                for node in binding_uses(root, binding, original):
                    if missing:
                        evidence.append(
                            missing_export(
                                change.path, original, node.start_point.row + 1
                            )
                        )
                    else:
                        evidence.extend(call_evidence(node, symbol, facts.path, issues))
    return sorted(evidence, key=lambda e: e.line)
