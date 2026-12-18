import json
from pathlib import Path

import pytest

from backend.core.parser import parse_ast, parse_file, parse_files
from backend.core.parser.import_resolver import resolve_relative


def test_demo_snapshot():
    root = Path(__file__).resolve().parents[2] / "demo-repository"
    files = {
        p.relative_to(root).as_posix(): p.read_text()
        for p in (root / "src").glob("*.ts")
    }
    files["package.json"] = "{}"
    results = parse_files(files)
    assert len(results) == 6
    assert not any(r.diagnostics for r in results.values())
    assert results["src/orders.ts"].exports[0].kind == "class"
    checkout = results["src/checkout.ts"]
    assert json.loads(checkout.model_dump_json())["dependencies"] == [
        "src/auth.ts",
        "src/email.ts",
        "src/orders.ts",
    ]
    assert [(r.kind, r.expression) for r in checkout.references] == [
        ("call", "requireUser"),
        ("constructor", "Order"),
        ("call", "receipt"),
        ("property", "user.email"),
        ("call", "order.total"),
        ("property", "order.total"),
    ]


@pytest.mark.parametrize("path", ["a.tsx", "a.jsx"])
def test_jsx(path):
    source = "export default function View() { return <p>{user?.name}</p> }"
    tree = parse_ast(path, source)
    assert tree.root_node.type == "program" and not tree.root_node.has_error
    facts = parse_file(path, source)
    assert facts.exports[0].name == "default"
    assert facts.exports[0].local == "View"
    assert facts.references[0].expression == "user?.name"


def test_imports():
    result = parse_file(
        "src/app.ts",
        """
    import Main, {foo as f, type User} from "./lib.js";
    import type * as Models from '../types';
    import 'package';
    import './setup';
    import Legacy = require('./legacy');
    const mod = require('./lib');
    const lazy = import(`./lib`);
    """,
        {"src/lib.ts", "types/index.ts", "src/setup.js", "src/legacy.cts"},
    )
    assert result.dependencies == [
        "src/legacy.cts",
        "src/lib.ts",
        "src/setup.js",
        "types/index.ts",
    ]
    assert [
        (b.imported, b.local, b.type_only) for i in result.imports for b in i.bindings
    ] == [
        ("default", "Main", False),
        ("foo", "f", False),
        ("User", "User", True),
        ("*", "Models", True),
        ("*", "Legacy", False),
        ("*", "mod", False),
    ]
    assert result.imports[2].resolution == "external"
    assert [i.kind for i in result.imports[-2:]] == ["require", "dynamic"]
    assert not result.diagnostics


def test_exported_declarations_and_aliases():
    result = parse_file(
        "a.ts",
        """
    function hidden() {}
    class Internal {}
    export {Internal as Public};
    export const fn = () => 1, n = 1;
    export abstract class Base {}
    export default async function run() {}
    export type ID = number;
    export {fn as other} from "./b";
    export * as lib from "./b";
    export * from "./b";
    """,
        {"b.ts"},
    )
    assert [(e.name, e.kind) for e in result.exports] == [
        ("Public", "class"),
        ("fn", "function"),
        ("n", "variable"),
        ("Base", "class"),
        ("default", "function"),
        ("ID", "type"),
        ("other", "reexport"),
        ("lib", "reexport"),
        ("*", "reexport"),
    ]
    assert result.exports[0].line == 3
    assert result.exports[-3].source == "./b"
    assert result.dependencies == ["b.ts"]


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("export default () => 1", "function"),
        ("export default class {}", "class"),
        ("export default function() {}", "function"),
        ("const fn = () => 1; export default fn", "function"),
    ],
)
def test_default(source, kind):
    export = parse_file("file.mts", source).exports[0]
    assert (export.name, export.kind) == ("default", kind)


def test_commonjs():
    result = parse_file(
        "app.cjs",
        """
    const lib = require("./lib");
    class Api {}
    module.exports = {Api, run: () => lib.run(), get() {}};
    exports.load = function() {};
    """,
        {"lib.js"},
    )
    assert [(e.name, e.kind) for e in result.exports] == [
        ("Api", "class"),
        ("run", "function"),
        ("get", "function"),
        ("load", "function"),
    ]
    assert result.dependencies == ["lib.js"]


def test_syntax_recovery_and_unresolved_imports():
    results = parse_files(
        {
            "broken.ts": "import './missing';\nexport function ok() {}\ncall(1;",
            "error.ts": "const bad = ;",
            "fine.js": "import(name); require('./' + name); import 'node:fs';",
        }
    )
    broken = results["broken.ts"]
    assert broken.exports[0].name == "ok"
    assert [(d.code, d.line) for d in broken.diagnostics] == [
        ("unresolved_import", 1),
        ("syntax_error", 3),
    ]
    assert results["error.ts"].diagnostics[0].code == "syntax_error"
    assert [d.code for d in results["fine.js"].diagnostics] == [
        "dynamic_import",
        "dynamic_import",
    ]
    assert not results["fine.js"].dependencies


def test_references_ignore_comments_and_strings():
    source = """// fake(); import './fake'
    const msg = "σ.fake()"; account?.profile["name"]; foo.bar?.();"""
    facts = parse_file("a.ts", source)
    assert not facts.imports
    assert [(r.kind, r.expression) for r in facts.references] == [
        ("property", 'account?.profile["name"]'),
        ("property", "account?.profile"),
        ("call", "foo.bar"),
        ("property", "foo.bar"),
    ]
    for ref in facts.references:
        assert source.encode()[ref.start_byte : ref.end_byte].decode() == ref.expression


@pytest.mark.parametrize(
    ("specifier", "expected"),
    [
        ("./mod", "src/mod.ts"),
        ("./mod.js", "src/mod.ts"),
        ("./x.json", "src/x.json"),
        ("../lib", "lib/index.tsx"),
        ("../lib/", "lib/index.tsx"),
        ("../..", None),
        ("../../escape", None),
        ("../dir.mjs", "dir.mts"),
        ("./missing", None),
    ],
)
def test_relative_resolution(specifier, expected):
    files = {
        "src/mod.ts",
        "src/mod.js",
        "src/x.json",
        "lib/index.tsx",
        "dir.mts",
        "../escape.ts",
    }
    assert resolve_relative("src/a.ts", specifier, files) == expected


def test_revision_isolation_and_cycles():
    files = {"a.ts": "import './b'", "b.ts": "import './a'"}
    assert parse_files(files)["a.ts"].dependencies == ["b.ts"]
    del files["b.ts"]
    assert parse_files(files)["a.ts"].diagnostics[0].code == "unresolved_import"


def test_destructured_imports():
    result = parse_file(
        "app.ts",
        """
        const {foo: f, bar} = require("./lib");
        const {run} = await import("./lib");
    """,
        {"lib.ts"},
    )
    assert [(b.imported, b.local) for i in result.imports for b in i.bindings] == [
        ("foo", "f"),
        ("bar", "bar"),
        ("run", "run"),
    ]
