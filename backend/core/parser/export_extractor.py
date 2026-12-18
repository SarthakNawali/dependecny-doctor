"""Extract public names and retain the declaration span for local aliases."""

from tree_sitter import Node

from backend.core.parser.base_parser import arguments, child, location, text
from backend.models.dependency import Diagnostic, Export, ParsedFile


def classify(node: Node | None) -> str:
    if node is None:
        return "variable"
    if node.type in ("class", "class_declaration", "abstract_class_declaration"):
        return "class"
    if node.type in (
        "function_declaration",
        "function_expression",
        "arrow_function",
        "generator_function",
        "generator_function_declaration",
        "function_signature",
    ):
        return "function"
    if node.type in ("interface_declaration", "type_alias_declaration"):
        return "type"
    return "variable"


def declarations(node: Node):
    if node.type == "ambient_declaration" and node.named_child_count:
        yield from declarations(node.named_children[-1])
    elif node.type in ("lexical_declaration", "variable_declaration"):
        for item in arguments(node):
            name = item.child_by_field_name("name")
            if name and name.type == "identifier":
                yield text(name), classify(item.child_by_field_name("value")), item
    elif node.type.endswith(("_declaration", "_signature")):
        name = node.child_by_field_name("name")
        if name:
            yield text(name), classify(node), node


def extract_exports(root: Node, result: ParsedFile) -> None:
    symbols = {}
    for statement in root.named_children:
        decl = statement.child_by_field_name("declaration") or statement
        for name, kind, definition in declarations(decl):
            symbols[name] = (kind, definition)

    def emit(name, local, node, source=None):
        kind, definition = symbols.get(local, ("unknown", node))
        if source is not None:
            kind, definition = "reexport", node
        elif local is None:
            kind = classify(node)
        result.exports.append(
            Export(
                **location(definition), name=name, local=local, kind=kind, source=source
            )
        )

    for statement in root.named_children:
        if statement.type == "expression_statement" and statement.named_child_count:
            expr = statement.named_children[0]
            if expr.type != "assignment_expression":
                continue
            lhs = text(expr.child_by_field_name("left"))
            rhs = expr.child_by_field_name("right")
            if not rhs:
                continue
            if lhs == "module.exports" and rhs.type == "object":
                for prop in arguments(rhs):
                    value = prop.child_by_field_name("value") or prop
                    key = (
                        prop.child_by_field_name("key")
                        or prop.child_by_field_name("name")
                        or prop
                    )
                    if prop.type == "method_definition":
                        result.exports.append(
                            Export(**location(prop), name=text(key), kind="function")
                        )
                    elif prop.type in ("pair", "shorthand_property_identifier"):
                        emit(
                            text(key),
                            text(value)
                            if value.type
                            in ("identifier", "shorthand_property_identifier")
                            else None,
                            value,
                        )
                    else:
                        unsupported(prop, result)
            elif lhs == "module.exports" or lhs.startswith(
                ("exports.", "module.exports.")
            ):
                emit(
                    "default" if lhs == "module.exports" else lhs.split(".")[-1],
                    text(rhs) if rhs.type == "identifier" else None,
                    rhs,
                )
            continue
        if statement.type != "export_statement":
            continue
        default = child(statement, "default") is not None
        decl = statement.child_by_field_name("declaration")
        value = statement.child_by_field_name("value")
        clause = child(statement, "export_clause")
        literal = statement.child_by_field_name("source")
        source = text(literal)[1:-1] if literal else None
        if decl:
            items = list(declarations(decl))
            if not items:
                unsupported(decl, result)
            for name, kind, definition in items:
                result.exports.append(
                    Export(
                        **location(definition),
                        name="default" if default else name,
                        local=name,
                        kind=kind,
                    )
                )
        elif value and default:
            emit("default", text(value) if value.type == "identifier" else None, value)
        elif clause:
            for spec in arguments(clause):
                name = text(spec.child_by_field_name("name"))
                alias = text(spec.child_by_field_name("alias"))
                emit(alias or name, name, spec, source)
        elif source is not None:
            ns = child(statement, "namespace_export")
            emit(text(child(ns, "identifier")) if ns else "*", "*", statement, source)
        else:
            unsupported(statement, result)


def unsupported(node: Node, result: ParsedFile):
    result.diagnostics.append(
        Diagnostic(
            **location(node),
            code="unsupported_export",
            message=f"Unsupported export pattern: {node.type}",
        )
    )
