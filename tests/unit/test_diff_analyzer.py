import pytest

from backend.core.pipeline import analyze_files


def compare(before, after):
    return analyze_files({"lib.ts": before}, {"lib.ts": after})


def test_public_and_private_changes_ignore_line_shifts():
    base = """
    function helper(){return 1}
    export const stable = 1;
    export class Service { get() {return 1} }
    """
    report = compare(base, "// unrelated\n" + base.replace("return 1", "return 2"))
    symbols = {s.name: s for s in report.changes[0].symbols}
    assert set(symbols) == {"Service", "Service.get", "helper"}
    assert symbols["Service"].exported
    assert not symbols["helper"].exported
    assert symbols["Service.get"].kind == "method"
    assert symbols["helper"].head_line == symbols["helper"].base_line + 1


def test_format_and_comment_change_only():
    result = compare(
        "export function f(){return 1}", "export function f() { /* hi */ return 1 }"
    )
    assert not result.changes[0].symbols
    assert result.risk == "low"


@pytest.mark.parametrize(
    "definition",
    [
        "export function NAME() { return 1; }",
        "export const NAME = () => 1",
        "export class NAME {}",
        "function f() {} export {f as NAME}",
    ],
)
def test_conservative_export_rename(definition):
    result = compare(
        definition.replace("NAME", "old"), definition.replace("NAME", "newName")
    )
    (change,) = result.changes[0].symbols
    assert (change.status, change.previous_name, change.name) == (
        "renamed",
        "old",
        "newName",
    )


def test_unrelated_and_ambiguous_exports_are_not_paired():
    result = compare("export const a=1,b=1,c=2;", "export const d=1,e=3;")
    assert [s.status for s in result.changes[0].symbols] == ["removed"] * 3 + [
        "added"
    ] * 2


def test_arrow_literal_keys_and_nested_function():
    base = """export const f=()=>({a, 'b': 1, c: []} as const);
    export function g(){ const inner = () => {return {notOuter:1}}; return {ok:1} }"""
    report = compare(base, base.replace("'b'", "d").replace("notOuter", "other"))
    f, g = report.changes[0].symbols
    assert f.removed_fields == ["b"] and f.added_fields == ["d"]
    assert g.before_return == g.after_return == "object"
    assert not g.removed_fields
    assert report.complete


def test_consistent_return_branches_and_literal_kinds():
    result = compare(
        "export default function f(x){ if(x) return {id:x};return {id:0}; }",
        "export default function f(x){ return null; }",
    )
    (change,) = result.changes[0].symbols
    assert (change.before_return, change.after_return) == ("object", "null")
    assert change.removed_fields == ["id"]


@pytest.mark.parametrize(
    "body",
    [
        "return data",
        "return { ...data, email: 1 }",
        "return {[key]: 1}",
        "if (cond) return {id: 1}; return {name: 2};",
        "return load();",
    ],
)
def test_unknown_shapes_do_not_invent_removed_keys(body):
    result = compare(
        "export function f(){return {id:1}}", "export function f(){" + body + "}"
    )
    assert not result.complete
    assert result.issues[0].code == "unsupported_return"
    assert result.issues[0].revision == "head"
    assert not result.changes[0].symbols[0].removed_fields


def test_broken_syntax_does_not_become_a_removed_export():
    result = compare("export function ok(){}", "export function ok(")
    assert not result.complete
    assert result.issues[0].code == "syntax_error"
    assert not result.changes[0].symbols


def test_wildcard_does_not_prove_an_export_was_removed():
    result = compare("export const a=1", "export * from 'pkg'")
    assert not result.changes[0].symbols
    assert result.issues[0].code == "ambiguous_export"
