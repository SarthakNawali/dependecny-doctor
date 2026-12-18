"""Small Tree-sitter helpers shared by the extractors."""

from collections.abc import Iterator

from tree_sitter import Node


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def location(node: Node) -> dict[str, int]:
    return {
        "line": node.start_point.row + 1,
        "column": node.start_point.column + 1,
        "start_byte": node.start_byte,
        "end_byte": node.end_byte,
    }


def text(node: Node | None) -> str:
    return node.text.decode("utf-8") if node is not None else ""


def child(node: Node, kind: str) -> Node | None:
    return next((c for c in node.children if c.type == kind), None)


def arguments(node: Node) -> list[Node]:
    return [c for c in node.named_children if c.type != "comment"]
