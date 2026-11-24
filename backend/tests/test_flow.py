"""Source-to-CFG semantic checks: ordering, abrupt paths, handlers and finalizers."""

from types import SimpleNamespace

import pytest

from backend.app.services.extractor import extract
from backend.app.services.parser import parse
from backend.app.services.resolver import resolve
from backend.app.services.flow_builder import build_flow


def flow(source, language="python", **options):
    data = source.encode()
    rows, errors = extract("r", "f", data, parse(data, language), language)
    assert not errors
    entities = [
        SimpleNamespace(target_id=None, target_file_id=None, **row) for row in rows
    ]
    files = [
        SimpleNamespace(
            id="f",
            path="test.py" if language == "python" else "test.ts",
            language=language,
        )
    ]
    resolve(files, entities)
    function = next(e for e in entities if e.kind == "function" and e.name == "run")
    return build_flow(function, files, entities, **options)


def named(graph, label):
    return [n for n in graph["nodes"] if n["label"] == label]


def outgoing(graph, node, role=None):
    return [
        e
        for e in graph["edges"]
        if e["source"] == node["id"] and (not role or e["metadata"].get("role") == role)
    ]


def paths(graph, start=None):
    by_id = {n["id"]: n for n in graph["nodes"]}
    start = start or next(n["id"] for n in graph["nodes"] if n["type"] == "flow_entry")

    def visit(key, seen):
        if key in seen:
            return []
        targets = [e["target"] for e in outgoing(graph, by_id[key])]
        if not targets:
            return [[by_id[key]["label"]]]
        return [
            [by_id[key]["label"], *tail]
            for t in targets
            for tail in visit(t, seen | {key})
        ]

    return visit(start, set())


@pytest.mark.parametrize(
    ("lang", "source"),
    [
        (
            "python",
            "def run(x):\n a = 1\n b = 2\n if x:\n  return yes(x)\n else:\n  no(x)\n return end()\n unreachable()\n",
        ),
        (
            "typescript",
            "function run(x: boolean) {const a=1; const b=2; if(x) {return yes(x);} else {no(x);} return end(); unreachable();}",
        ),
        (
            "javascript",
            "function run(x) {const a=1; const b=2; if(x) {return yes(x);} else {no(x);} return end(); unreachable();}",
        ),
    ],
)
def test_branches_order_and_terminating_returns(lang, source):
    graph = flow(source, lang)
    assert (
        len([n for n in graph["nodes"] if n["type"] == "flow_operation"]) == 1
    )  # adjacent assignments grouped
    assert all(e["type"] == "CONTROL_FLOW" for e in graph["edges"])
    assert not any("unreachable" in n["label"] for n in graph["nodes"])
    branch = next(n for n in graph["nodes"] if n["type"] == "flow_condition")
    assert {e["metadata"]["label"] for e in outgoing(graph, branch)} == {
        "True",
        "False",
    }
    for path in paths(graph):
        if any("yes(x)" in label for label in path):
            assert not any("no(x)" in label or "end()" in label for label in path)


def test_nested_elif_and_branch_calls_are_not_attached_to_condition():
    graph = flow(
        "def run(x):\n if x > 1:\n  a()\n elif x < 0:\n  b()\n else:\n  c()\n done()\n"
    )
    assert len([n for n in graph["nodes"] if n["type"] == "flow_condition"]) == 2
    assert all(
        not n["metadata"]["calls"]
        for n in graph["nodes"]
        if n["type"] == "flow_condition"
    )
    for path in paths(graph):
        assert sum(label in {"a()", "b()", "c()"} for label in path) == 1
        assert path.index("done()") > next(
            i for i, label in enumerate(path) if label in {"a()", "b()", "c()"}
        )


def test_loops_break_continue_and_else():
    graph = flow(
        "def run(xs):\n for x in xs:\n  if skip(x):\n   continue\n  if stop(x):\n   break\n  process(x)\n else:\n  exhausted()\n done()\n"
    )
    loop = next(n for n in graph["nodes"] if n["type"] == "flow_loop")
    assert outgoing(graph, named(graph, "continue")[0])[0]["target"] == loop["id"]
    done = named(graph, "done()")[0]
    assert outgoing(graph, named(graph, "break")[0])[0]["target"] == done["id"]
    false_edge = outgoing(graph, loop, "false")[0]
    assert false_edge["target"] == named(graph, "exhausted()")[0]["id"]
    assert any(e["metadata"].get("back_edge") for e in graph["edges"])


def test_classic_for_and_do_while():
    graph = flow(
        "function run(xs) {for(let i=0;i<xs.length;i++){if(xs[i])continue; process(i);} do {tick();} while(ready()); done();}",
        "javascript",
    )
    increment = named(graph, "i++")[0]
    cont = named(graph, "continue;")[0]
    assert outgoing(graph, cont)[0]["target"] == increment["id"]
    do_test = named(graph, "(ready())")[0]
    tick = named(graph, "tick();")[0]
    assert outgoing(graph, tick)[0]["target"] == do_test["id"]
    assert outgoing(graph, do_test, "true")[0]["target"] == tick["id"]


def test_finally_return_override_and_no_sibling_handler_capture():
    graph = flow(
        "def run():\n try:\n  return work()\n except ValueError:\n  raise TypeError()\n except TypeError:\n  wrong()\n finally:\n  cleanup()\n after()\n"
    )
    by_id = {n["id"]: n for n in graph["nodes"]}
    ret = named(graph, "return work()")[0]
    normal = outgoing(graph, ret, "return")[0]
    assert by_id[normal["target"]]["label"] == "cleanup()"
    for path in paths(graph, ret["id"]):
        assert "cleanup()" in path
        if "raise TypeError()" in path:
            assert "wrong()" not in path
    assert all("after()" not in p for p in paths(graph, by_id[normal["target"]]["id"]))
    override = flow("def run():\n try:\n  return 1\n finally:\n  return 2\n after()\n")
    assert not named(override, "after()")
    assert all("return 2" in p for p in paths(override))


def test_try_else_exceptions_bypass_handlers_and_still_run_finally():
    graph = flow(
        "def run():\n try:\n  work()\n except ValueError:\n  recover()\n else:\n  success()\n finally:\n  cleanup()\n done()\n"
    )
    success = named(graph, "success()")[0]
    for path in paths(graph, success["id"]):
        assert "recover()" not in path
        assert "cleanup()" in path


def test_break_finally_and_nested_finally():
    graph = flow(
        "def run(xs):\n for x in xs:\n  try:\n   break\n  finally:\n   cleanup()\n done()\n"
    )
    for path in paths(graph, named(graph, "break")[0]["id"]):
        assert "cleanup()" in path
        if "done()" in path:
            assert path.index("cleanup()") < path.index("done()")
    nested = flow(
        "def run():\n try:\n  try:\n   return 1\n  finally:\n   inner()\n finally:\n  outer()\n"
    )
    for path in paths(nested, named(nested, "return 1")[0]["id"]):
        assert path.index("inner()") < path.index("outer()")


def test_optional_relationships_no_duplicate_variables_and_unsupported_honesty():
    source = "def run(x):\n y = x + 1\n return helper(y)\n"
    default = flow(source)
    overlays = flow(source, include_data=True, include_calls=True)
    assert all(n["type"] not in {"variable", "parameter"} for n in overlays["nodes"])
    assert {"DATA_DEPENDS_ON", "CALLS"} <= {e["type"] for e in overlays["edges"]}
    assert [e for e in default["edges"] if e["type"] == "CONTROL_FLOW"] == [
        e for e in overlays["edges"] if e["type"] == "CONTROL_FLOW"
    ]
    opaque = flow("def run(x):\n match x:\n  case 1: return 1\n unreachable_maybe()\n")
    assert opaque["warning"]
    assert not named(opaque, "unreachable_maybe()")


@pytest.mark.parametrize("language", ["javascript", "typescript", "tsx"])
def test_js_catch_finally_return_and_throw(language):
    graph = flow(
        "function run(x) { try { if(x) return work(); throw problem; } catch(e) { recover(e); return 0; } finally { cleanup(); } after(); }",
        language,
    )
    assert not named(graph, "after();")
    for path in paths(graph):
        assert "cleanup();" in path
    raising = named(graph, "throw problem;")[0]
    assert outgoing(graph, raising, "exception")


def test_constant_return_does_not_invent_exception_or_false_branch():
    graph = flow(
        "def run():\n try:\n  if True:\n   return 1\n except Exception:\n  impossible()\n"
    )
    assert not named(graph, "impossible()")
    branch = named(graph, "True")[0]
    assert {e["metadata"]["role"] for e in outgoing(graph, branch)} == {"true"}


def test_while_false_infinite_loop_and_returning_break():
    graph = flow(
        "def run():\n while False:\n  impossible()\n while True:\n  if stop():\n   break\n  work()\n done()\n"
    )
    assert not named(graph, "impossible()")
    forever = named(graph, "True")[0]
    assert not outgoing(graph, forever, "false")
    assert (
        outgoing(graph, named(graph, "break")[0])[0]["target"]
        == named(graph, "done()")[0]["id"]
    )


def test_grouped_source_preserves_real_line_numbers_and_comments():
    graph = flow("def run():\n a = 1\n # explain b\n\n b = 2\n return b\n")
    block = next(n for n in graph["nodes"] if n["type"] == "flow_operation")
    assert block["metadata"]["line"] == 2
    assert block["metadata"]["end_line"] == 5
    assert block["metadata"]["code"].splitlines() == [
        "a = 1",
        " # explain b",
        "",
        " b = 2",
    ]


def test_exception_groups_are_explicitly_opaque():
    graph = flow(
        "def run():\n try:\n  work()\n except* ValueError:\n  recover()\n after()\n"
    )
    assert graph["warning"]
    assert any(n["type"] == "flow_opaque" for n in graph["nodes"])


def test_constant_assert_and_zero_condition():
    graph = flow("def run():\n assert True\n if 0:\n  impossible()\n return 1\n")
    assert not named(graph, "impossible()")
    assert not named(graph, "Raise AssertionError")
