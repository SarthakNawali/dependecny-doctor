"""Resolve modules only against paths present in the selected snapshot."""

import posixpath
from collections.abc import Collection

from tree_sitter import Node

from backend.core.parser.base_parser import arguments, child, location, text
from backend.models.dependency import Binding, Diagnostic, Import, ParsedFile

EXTENSIONS = (
    ".ts",
    ".tsx",
    ".d.ts",
    ".js",
    ".jsx",
    ".mts",
    ".cts",
    ".mjs",
    ".cjs",
    ".json",
)
SUBSTITUTIONS = {
    ".js": (".ts", ".tsx", ".d.ts"),
    ".jsx": (".tsx", ".d.ts"),
    ".mjs": (".mts", ".d.mts"),
    ".cjs": (".cts", ".d.cts"),
}


def resolve_relative(path: str, source: str, files: Collection[str]) -> str | None:
    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), source))
    if target == ".." or target.startswith(("../", "/")):
        return None
    stem, suffix = posixpath.splitext(target)
    candidates = [stem + ext for ext in SUBSTITUTIONS.get(suffix, ())]
    if not source.endswith("/") and source not in (".", ".."):
        candidates.append(target)
        candidates.extend(target + ext for ext in EXTENSIONS)
    index = posixpath.normpath(posixpath.join(target, "index"))
    candidates.extend(index + ext for ext in EXTENSIONS)
    return next((name for name in candidates if name in files), None)


def bindings(node: Node) -> list[Binding]:
    type_only = child(node, "type") is not None
    result = []
    clause = child(node, "import_clause") or child(node, "import_require_clause")
    for part in arguments(clause) if clause else []:
        if part.type == "identifier":
            result.append(
                Binding(
                    imported="*"
                    if clause.type == "import_require_clause"
                    else "default",
                    local=text(part),
                    type_only=type_only,
                )
            )
        if part.type == "namespace_import":
            result.append(
                Binding(
                    imported="*",
                    local=text(child(part, "identifier")),
                    type_only=type_only,
                )
            )
        if part.type == "named_imports":
            for spec in arguments(part):
                name = text(spec.child_by_field_name("name"))
                alias = text(spec.child_by_field_name("alias"))
                result.append(
                    Binding(
                        imported=name,
                        local=alias or name,
                        type_only=type_only or child(spec, "type") is not None,
                    )
                )
    return result


def call_bindings(node: Node, kind: str) -> list[Binding]:
    parent = node.parent
    if kind == "dynamic":
        # import() returns a promise until awaited.
        if parent.type != "await_expression":
            return []
        parent = parent.parent
    if parent.type != "variable_declarator":
        return []
    local = parent.child_by_field_name("name")
    if not local:
        return []
    if local.type == "identifier":
        return [Binding(imported="*", local=text(local))]
    names = []
    if local.type == "object_pattern":
        for item in arguments(local):
            if item.type == "shorthand_property_identifier_pattern":
                names.append(Binding(imported=text(item), local=text(item)))
            elif item.type == "pair_pattern":
                value = item.child_by_field_name("value")
                if value and value.type == "identifier":
                    names.append(
                        Binding(
                            imported=text(item.child_by_field_name("key")),
                            local=text(value),
                        )
                    )
    return names


def extract_import(node: Node, result: ParsedFile, files: Collection[str]) -> None:
    if node.type == "call_expression":
        callee = text(node.child_by_field_name("function"))
        if callee not in ("require", "import"):
            return
        kind = "require" if callee == "require" else "dynamic"
        args = node.child_by_field_name("arguments")
        values = arguments(args) if args else []
        literal = values[0] if values else None
        names = call_bindings(node, kind)
    else:
        kind = "reexport" if node.type == "export_statement" else "import"
        clause = child(node, "import_require_clause")
        literal = (clause or node).child_by_field_name("source")
        if kind == "reexport" and literal is None:
            return
        names = bindings(node)

    source = None
    if (
        literal
        and literal.type in ("string", "template_string")
        and not child(literal, "template_substitution")
    ):
        source = text(literal)[1:-1]
    resolved = None
    if source is None:
        resolution = "dynamic"
        result.diagnostics.append(
            Diagnostic(
                **location(node),
                code="dynamic_import",
                message="Module specifier is not a static string",
            )
        )
    elif source.startswith(("./", "../", "/")) or source in (".", "..", ""):
        resolved = resolve_relative(result.path, source, files) if source else None
        resolution = "resolved" if resolved else "unresolved"
        if not resolved:
            result.diagnostics.append(
                Diagnostic(
                    **location(node),
                    code="unresolved_import",
                    message=f"Cannot resolve {source!r} in snapshot",
                )
            )
    else:
        resolution = "external"
    result.imports.append(
        Import(
            **location(node),
            source=source,
            kind=kind,
            bindings=names,
            resolved_path=resolved,
            resolution=resolution,
        )
    )
