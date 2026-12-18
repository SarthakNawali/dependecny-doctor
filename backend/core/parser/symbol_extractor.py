from tree_sitter import Node

from backend.core.parser.base_parser import location, text
from backend.models.dependency import ParsedFile, Reference


def extract_reference(node: Node, result: ParsedFile) -> None:
    if node.type == "call_expression":
        target = node.child_by_field_name("function")
        kind = "call"
    elif node.type == "new_expression":
        target = node.child_by_field_name("constructor")
        kind = "constructor"
    elif node.type in ("member_expression", "subscript_expression"):
        target = node
        kind = "property"
    else:
        return
    if target and target.type != "import":
        result.references.append(
            Reference(**location(target), kind=kind, expression=text(target))
        )
