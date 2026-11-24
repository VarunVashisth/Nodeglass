"""Regression source is parsed, never imported (no environment or network access)."""

from pathlib import Path
from types import SimpleNamespace as N

import pytest

from backend.app.services.extractor import extract
from backend.app.services.parser import parse
from backend.app.services.resolver import resolve
from backend.app.services.graph_builder import build_graph


def analyze(source=None, language="python"):
    source = source or Path("fixtures/chat_example/chat.py").read_text()
    data = source.encode()
    rows, errors = extract("repo", "file", data, parse(data, language), language)
    assert not errors
    entities = [N(target_id=None, target_file_id=None, **row) for row in rows]
    files = [
        N(
            id="file",
            path="chat.py" if language == "python" else "sample.ts",
            language=language,
            status="parsed",
        )
    ]
    resolve(files, entities)
    return files, entities


def test_all_four_functions_owned_and_unused_function_not_called():
    files, entities = analyze()
    graph = build_graph(files, entities, "calls", include_ownership=True)
    functions = {e.name: e.id for e in entities if e.kind == "function"}
    assert set(functions) == {
        "build_quantum_computing_prompt",
        "call_groq",
        "_safe_json_loads_llm",
        "run_qc_pipeline",
    }
    assert {
        e["target"]
        for e in graph["edges"]
        if e["source"] == "file" and e["type"] == "DEFINES"
    } == set(functions.values())
    safe = functions["_safe_json_loads_llm"]
    assert not any(e["type"] == "CALLS" and e["target"] == safe for e in graph["edges"])
    assert all(e.file_id == "file" for e in entities)
    pipeline = functions["run_qc_pipeline"]
    assert {
        e["target"]
        for e in graph["edges"]
        if e["source"] == pipeline and e["type"] == "CALLS"
    } == {functions["build_quantum_computing_prompt"], functions["call_groq"]}
    module = next(n["id"] for n in graph["nodes"] if n["type"] == "module_execution")
    assert module != "file"
    assert any(
        e["source"] == module
        and e["target"] == pipeline
        and e["type"] == "CALLS"
        and not e["metadata"]["conditional"]
        for e in graph["edges"]
    )
    assert not any(
        e["source"] == "file" and e["type"] == "CALLS" for e in graph["edges"]
    )


def test_call_classifications_conditional_tests_and_no_local_target_fabrication():
    _, entities = analyze()
    calls = [e for e in entities if e.kind == "call"]
    expected = {
        "print": "builtin",
        "ValueError": "builtin_exception",
        "len": "builtin",
        "os.getenv": "standard_library",
        "time.time": "standard_library",
        "json.loads": "standard_library",
        "Groq": "external",
        "load_dotenv": "external",
        "client.chat.completions.create": "external",
        "content.strip": "dynamic_call",
        "text.startswith": "dynamic_call",
        "text.split": "dynamic_call",
        '"\\n".join': "value_expression",
        "json_repair": "external",
    }
    for name, category in expected.items():
        matching = [e for e in calls if e.name == name]
        assert matching, name
        assert all(
            e.details["classification"] == category and e.target_id is None
            for e in matching
        ), name
    assert (
        next(e for e in calls if e.name == "client.chat.completions.create").details[
            "origin"
        ]
        == "groq"
    )
    assert not next(e for e in calls if e.name == "run_qc_pipeline").details[
        "conditional"
    ]  # iterable is evaluated before loop
    assert not next(e for e in calls if e.name == "text.startswith").details[
        "conditional"
    ]  # test is not its own guarded body
    assert next(e for e in calls if e.name == "text.split").details["conditional"]
    strict, repair = [e for e in calls if e.name == "json.loads"]
    assert not strict.details["conditional"] and repair.details["conditional"]
    assert next(e for e in calls if e.name == "time.time").details["conditional"]


def test_grouped_sites_are_lossless_and_mixed_conditions_stay_visible():
    files, entities = analyze()
    graph = build_graph(files, entities, "calls", include_ownership=True)
    expanded = build_graph(
        files, entities, "calls", include_ownership=True, group_calls=False
    )
    grouped_sites = [
        s["id"] for n in graph["nodes"] for s in n["metadata"].get("call_sites", [])
    ]
    expanded_sites = [
        s["id"] for n in expanded["nodes"] for s in n["metadata"].get("call_sites", [])
    ]
    assert sorted(grouped_sites) == sorted(expanded_sites)
    assert len(grouped_sites) == len(set(grouped_sites))
    assert len(expanded["nodes"]) > len(graph["nodes"])
    json_node = next(n for n in graph["nodes"] if n["metadata"].get("origin") == "json")
    assert json_node["metadata"]["site_count"] == 2
    edge = next(e for e in graph["edges"] if e["target"] == json_node["id"])
    assert edge["metadata"]["mixed_conditions"] is True
    assert {s["conditional"] for s in edge["metadata"]["call_sites"]} == {False, True}


def test_ownership_cannot_turn_unused_functions_into_callees_or_callers():
    files, entities = analyze()
    safe = next(
        e for e in entities if e.name == "_safe_json_loads_llm" and e.kind == "function"
    )
    up = build_graph(
        files,
        entities,
        "calls",
        safe.id,
        direction="upstream",
        depth=10,
        include_ownership=True,
    )
    assert {n["id"] for n in up["nodes"]} == {"file", safe.id}
    without = build_graph(
        files, entities, "calls", safe.id, direction="upstream", depth=10
    )
    assert len(without["nodes"]) == 1
    pipeline = next(
        e for e in entities if e.name == "run_qc_pipeline" and e.kind == "function"
    )
    down = build_graph(
        files, entities, "calls", pipeline.id, depth=1, include_ownership=True
    )
    assert safe.id not in {n["id"] for n in down["nodes"]}
    assert all(e["type"] not in {"DEFINES", "CONTAINS"} for e in without["edges"])


@pytest.mark.parametrize(
    ("language", "source"),
    [
        (
            "python",
            "def unused(): pass\nclass Service:\n def method(self):\n  def nested(): pass\n  return 1\n",
        ),
        (
            "javascript",
            "function unused() {} class Service {method(){function nested(){} return 1;}}",
        ),
        (
            "typescript",
            "function unused(): void {} class Service {method():number{function nested():void{} return 1;}}",
        ),
    ],
)
def test_ownership_across_languages_and_scopes(language, source):
    files, entities = analyze(source, language)
    graph = build_graph(files, entities, "calls", include_ownership=True)
    ids = {e.name: e.id for e in entities if e.kind in {"function", "method", "class"}}
    assert {
        ("file", ids["unused"], "DEFINES"),
        ("file", ids["Service"], "DEFINES"),
        (ids["Service"], ids["method"], "CONTAINS"),
        (ids["method"], ids["nested"], "DEFINES"),
    } <= {(e["source"], e["target"], e["type"]) for e in graph["edges"]}


def test_shadowed_builtins_missing_local_names_and_aliases():
    files, entities = analyze(
        'import os as system\nfrom time import time as now\nfrom missing_package import api as remote\ndef run(print, receiver):\n print()\n system.getenv("X")\n now()\n remote()\n receiver.method()\n unknown.method()\n missing()\n'
    )
    calls = {e.name: e for e in entities if e.kind == "call"}
    assert calls["print"].details["classification"] == "dynamic_call"
    assert calls["receiver.method"].details["classification"] == "dynamic_call"
    assert calls["system.getenv"].details["classification"] == "standard_library"
    assert calls["now"].details["classification"] == "standard_library"
    assert calls["remote"].details["classification"] == "external"
    assert calls["unknown.method"].details["classification"] == "unresolved"
    assert calls["missing"].details["classification"] == "unresolved"
    assert all(c.target_id is None for c in calls.values())


def test_user_safe_json_flow_matches_source_paths():
    files, entities = analyze()
    function = next(
        e for e in entities if e.kind == "function" and e.name == "_safe_json_loads_llm"
    )
    graph = build_graph(files, entities, "flow", function.id)
    by_id = {n["id"]: n for n in graph["nodes"]}

    def find(label):
        return next(n for n in graph["nodes"] if n["label"] == label)

    def targets(node, role=None):
        return [
            e["target"]
            for e in graph["edges"]
            if e["source"] == node["id"]
            and (role is None or e["metadata"].get("role") == role)
        ]

    def reachable(start):
        seen, queue = set(), [start]
        while queue:
            current = queue.pop()
            if current not in seen:
                seen.add(current)
                queue.extend(targets(by_id[current]))
        return seen

    assert targets(find("_safe_json_loads_llm")) == [find("not content")["id"]]
    assert not any(
        "no-Pydantic" in n["label"] for n in graph["nodes"]
    )  # docstrings are not runtime operations
    raised = find('raise ValueError("Empty response received from model.")')
    assert find("text = content.strip()")["id"] not in reachable(raised["id"])
    split = find('lines = text.split("\\n")')
    assert targets(find('text.startswith("```")'), "true") == [split["id"]]
    assert targets(find("len(lines) >= 3"), "false") == [find("Try")["id"]]
    strict = find("return json.loads(text)")
    handler = find("Except json.JSONDecodeError")
    assert targets(strict, "exception") == [handler["id"]]
    assert handler["id"] not in set(targets(strict, "return"))
    repair = find("return json.loads(json_repair(text))")
    assert targets(handler, "caught") == [repair["id"]]
    assert strict["id"] not in reachable(repair["id"])


def test_chat_persistence_and_rescan(tmp_path):
    from sqlalchemy import select
    from backend.app.db.database import make_database
    from backend.app.db.models import Repository, Entity, SourceFile
    from backend.app.services.scanner import scan

    root = tmp_path / "repo"
    root.mkdir()
    (root / "chat.py").write_text(Path("fixtures/chat_example/chat.py").read_text())
    sessions = make_database(tmp_path / "analysis.db")
    with sessions() as session:
        repo = Repository(id="repo", name="chat", path=str(root))
        session.add(repo)
        session.commit()
        scan(session, repo, {})
        original = set(session.scalars(select(Entity.id)))
    with sessions() as session:
        repo = session.get(Repository, "repo")
        files, entities = list(session.scalars(select(SourceFile))), list(
            session.scalars(select(Entity))
        )
        graph = build_graph(files, entities, "calls", include_ownership=True)
        assert len([e for e in graph["edges"] if e["type"] == "DEFINES"]) == 4
        progress = {}
        scan(session, repo, progress)
        assert progress["unchanged"] == 1
        assert set(session.scalars(select(Entity.id))) == original
        assert (
            next(
                e for e in entities if e.kind == "call" and e.name == "os.getenv"
            ).details["classification"]
            == "standard_library"
        )


def test_docstrings_are_not_calls_but_fstrings_remain_operations():
    source = 'def run():\n """Documentation"""\n return 1\n'
    files, es = analyze(source)
    graph = build_graph(
        files, es, "flow", next(e.id for e in es if e.kind == "function")
    )
    assert not any("Documentation" in n["label"] for n in graph["nodes"])
    files, es = analyze('def run():\n f"{work()}"\n return 1\n')
    graph = build_graph(
        files, es, "flow", next(e.id for e in es if e.kind == "function")
    )
    assert any("work()" in n["label"] for n in graph["nodes"])


def test_generator_creation_and_module_callable_diagnostic():
    _, entities = analyze()
    generator = next(
        e for e in entities if e.kind == "function" and e.name == "call_groq"
    )
    assert generator.details["generator"] is True
    creation = next(e for e in entities if e.kind == "call" and e.name == "call_groq")
    assert creation.details["target_generator"] is True
    assert "when iterated" in creation.details["execution_note"]
    repair = next(e for e in entities if e.kind == "call" and e.name == "json_repair")
    assert repair.details["diagnostic"] and repair.target_id is None
    _, nested = analyze("def run():\n def inner():\n  yield 1\n return inner()\n")
    assert (
        next(e for e in nested if e.kind == "function" and e.name == "run").details[
            "generator"
        ]
        is False
    )


@pytest.mark.parametrize("language", ["javascript", "typescript"])
def test_js_import_origins_and_shadowed_runtime_globals(language):
    _, entities = analyze(
        'import {readFile as read} from "node:fs"; import api from "remote-package"; function run(console, obj) {console.log("x");read("f");api();obj.method();JSON.parse("{}");missing();}',
        language,
    )
    calls = {e.name: e for e in entities if e.kind == "call"}
    assert calls["console.log"].details["classification"] == "dynamic_call"
    assert calls["read"].details["classification"] == "standard_library"
    assert calls["api"].details["classification"] == "external"
    assert calls["obj.method"].details["classification"] == "dynamic_call"
    assert calls["JSON.parse"].details["classification"] == "builtin"
    assert calls["missing"].details["classification"] == "unresolved"
