"""Compare syntax rather than line offsets, comments or formatting."""

from dataclasses import dataclass

from tree_sitter import Node

from backend.core.parser.base_parser import arguments, text, walk
from backend.core.parser.export_extractor import declarations
from backend.models.analysis_report import Issue
from backend.models.dependency import ParsedFile


@dataclass
class Symbol:
    kind: str
    node: Node
    source: str | None = None

    def signature(self, *, ignore_name=False):
        name = self.node.child_by_field_name("name") if ignore_name else None
        tokens = tuple(
            (part.type, part.text)
            for part in walk(self.node)
            if not part.child_count and part.type != "comment" and part != name
        )
        return self.kind, self.source, tokens


def symbols(root: Node, facts: ParsedFile, issues: list[Issue], revision: str):
    """Index public names separately from unexported top-level declarations."""
    result = {}
    exported = {item.local for item in facts.exports if item.source is None}
    for statement in root.named_children:
        decl = statement.child_by_field_name("declaration") or statement
        for name, kind, node in declarations(decl):
            if name not in exported:
                result[False, name] = Symbol(kind, node)
            if kind == "class":
                body = node.child_by_field_name("body")
                for member in body.named_children if body else ():
                    if member.type == "method_definition":
                        method = text(member.child_by_field_name("name"))
                        result[False, f"{name}.{method}"] = Symbol("method", member)
    for item in facts.exports:
        if item.name == "*" or (True, item.name) in result:
            issues.append(
                Issue(
                    code="ambiguous_export",
                    path=facts.path,
                    revision=revision,
                    line=item.line,
                    message=f"Cannot expand wildcard or duplicate export {item.name!r}",
                )
            )
            result.pop((True, item.name), None)
            continue
        node = root.named_descendant_for_byte_range(item.start_byte, item.end_byte)
        result[True, item.name] = Symbol(item.kind, node, item.source)
    return result


def unwrap(node: Node) -> Node:
    while node.type in (
        "parenthesized_expression",
        "as_expression",
        "satisfies_expression",
        "non_null_expression",
    ):
        children = arguments(node)
        if not children:
            break
        node = children[0]
    return node


def literal_shape(node: Node):
    node = unwrap(node)
    if node.type == "object":
        keys = set()
        for prop in arguments(node):
            key = (
                prop.child_by_field_name("key")
                or prop.child_by_field_name("name")
                or prop
            )
            if key.type not in (
                "property_identifier",
                "shorthand_property_identifier",
                "string",
                "number",
            ):
                return None
            keys.add(text(key).strip("'\""))
        return "object", frozenset(keys)
    if node.type in ("true", "false"):
        return "boolean", frozenset()
    if node.type in ("string", "number", "null", "array"):
        return node.type, frozenset()
    return None


def return_shape(node: Node):
    """Only report a shape when all explicit returns have the same known shape."""
    if node.type == "variable_declarator":
        node = node.child_by_field_name("value")
    if node and node.type in ("generator_function", "generator_function_declaration"):
        return None
    body = node.child_by_field_name("body") if node else None
    if body is None:
        return None
    if body.type != "statement_block":
        return literal_shape(body)
    shapes = set()
    stack = [body]
    while stack:
        current = stack.pop()
        if current.type == "return_statement":
            values = arguments(current)
            shapes.add(literal_shape(values[0]) if values else ("void", frozenset()))
        elif current.type not in (
            "arrow_function",
            "function_expression",
            "function_declaration",
            "generator_function",
            "generator_function_declaration",
            "method_definition",
            "class",
            "class_declaration",
        ):
            stack.extend(current.named_children)
    if not shapes:
        return "void", frozenset()
    return shapes.pop() if len(shapes) == 1 else None
