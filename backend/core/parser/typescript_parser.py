"""Parse one snapshot revision at a time, with no filesystem lookups."""

from collections.abc import Collection, Mapping
from pathlib import PurePosixPath

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Parser, Tree

from backend.core.parser.base_parser import location, walk
from backend.core.parser.export_extractor import extract_exports
from backend.core.parser.import_resolver import extract_import
from backend.core.parser.symbol_extractor import extract_reference
from backend.models.dependency import Diagnostic, ParsedFile

TS = Language(tree_sitter_typescript.language_typescript())
TSX = Language(tree_sitter_typescript.language_tsx())
JS = Language(tree_sitter_javascript.language())
LANGUAGES = {
    ".ts": TS,
    ".mts": TS,
    ".cts": TS,
    ".tsx": TSX,
    ".js": JS,
    ".jsx": JS,
    ".mjs": JS,
    ".cjs": JS,
}


def parse_ast(path: str, source: str) -> Tree:
    language = LANGUAGES.get(PurePosixPath(path).suffix.lower())
    if language is None:
        raise ValueError(f"Unsupported source language: {path}")
    return Parser(language).parse(source.encode("utf-8"))


def parse_file(path: str, source: str, files: Collection[str] = ()) -> ParsedFile:
    root = parse_ast(path, source).root_node
    result = ParsedFile(path=path)
    extract_exports(root, result)
    for node in walk(root):
        if node.is_error or node.is_missing:
            message = f"Missing {node.type}" if node.is_missing else "Invalid syntax"
            result.diagnostics.append(
                Diagnostic(**location(node), code="syntax_error", message=message)
            )
        if node.type in ("import_statement", "export_statement", "call_expression"):
            extract_import(node, result, files)
        extract_reference(node, result)
    return result


def parse_files(files: Mapping[str, str]) -> dict[str, ParsedFile]:
    return {
        path: parse_file(path, files[path], files)
        for path in sorted(files)
        if PurePosixPath(path).suffix.lower() in LANGUAGES
    }
