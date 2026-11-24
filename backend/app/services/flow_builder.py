"""Continuation-based, intraprocedural CFG from persisted normalized statements.

Finally bodies are specialized by pending completion (normal/return/throw/break/
continue), so unrelated continuations cannot be joined into nonexistent paths.
Expression internals are atomic; call overlays are relationships, not execution.
"""

from dataclasses import dataclass, replace

from .extractor import stable


@dataclass(frozen=True)
class Context:
    returns: str
    throws: str
    breaks: str | None = None
    continues: str | None = None
    guarded: bool = False


def build_flow(
    function, files, entities, limit=200, include_data=False, include_calls=False
):
    if function is None or function.kind not in {"function", "method"}:
        return {
            "nodes": [],
            "edges": [],
            "truncated": False,
            "warning": "Select a function to inspect its flow.",
        }
    if "flow" not in function.details:
        return {
            "nodes": [],
            "edges": [],
            "truncated": False,
            "warning": "Rescan this repository to build the updated function flow.",
        }
    nodes, edges, warnings = {}, {}, set()
    by_id = {e.id: e for e in entities}
    file = next(f for f in files if f.id == function.file_id)

    def belongs(e):
        scope = e.scope_id
        while scope and scope != function.id:
            parent = by_id.get(scope)
            if not parent or parent.kind in {"function", "method", "class"}:
                return False
            scope = parent.scope_id
        return scope == function.id

    local = [e for e in entities if belongs(e)]

    def add(kind, label, stmt=None, tag="", purpose="", **extra):
        if len(nodes) > 2000:
            raise ValueError(
                "Function flow is too complex; the 2,000-block construction limit was reached."
            )
        stmt = stmt or {}
        key = stable(
            function.id, "flow", kind, stmt.get("start_byte", "synthetic"), tag, label
        )
        calls = []
        ranges = stmt.get(
            "effect_ranges", [[stmt.get("start_byte", -1), stmt.get("end_byte", -1)]]
        )
        contained = [
            e
            for e in local
            if any(a <= e.start_byte and e.end_byte <= b for a, b in ranges)
        ]
        for e in contained:
            if e.kind != "call":
                continue
            target = by_id.get(e.target_id)
            calls.append(
                {
                    "id": e.id,
                    "name": e.name,
                    "arguments": e.details.get("arguments", []),
                    "resolution": e.resolution,
                    "line": e.line,
                    "target_id": (
                        target.id
                        if target and target.kind in {"function", "method"}
                        else None
                    ),
                    "target_name": target.qualified_name if target else None,
                    "conditional": e.details.get("conditional", False),
                }
            )
        if kind == "operation" and calls:
            kind = "call"
        metadata = {
            **{
                k: v
                for k, v in stmt.items()
                if k
                not in {
                    "yes",
                    "no",
                    "body",
                    "otherwise",
                    "final",
                    "handlers",
                    "initialize",
                    "update",
                }
            },
            "flow_node": True,
            "flow_kind": kind,
            "function_id": function.id,
            "line": stmt.get("line", function.line),
            "end_line": stmt.get("end_line", function.line),
            "purpose": purpose,
            "synthetic": not bool(stmt),
            "calls": calls,
            "entity_ids": [e.id for e in contained],
            "variables": sorted({e.name for e in contained if e.kind == "variable"}),
            **extra,
        }
        nodes[key] = {
            "id": key,
            "type": "flow_" + kind,
            "label": label,
            "file": file.path,
            "metadata": metadata,
        }
        return key

    def connect(source, target, label="", role="next", inferred=False, **metadata):
        if source is None or target is None:
            return
        key = stable(source, target, role, label)
        edges[key] = {
            "id": key,
            "source": source,
            "target": target,
            "type": "CONTROL_FLOW",
            "resolution": "inferred" if inferred else "resolved",
            "metadata": {
                "label": label,
                "role": role,
                "file": file.path,
                "line": nodes[source]["metadata"]["line"],
                **metadata,
            },
        }

    exit_id = add(
        "return",
        "Function exit",
        purpose="Normal completion or a completed return. No following statement executes.",
    )
    error_id = add(
        "exception",
        "Exception leaves function",
        purpose="An exception is not handled in this function.",
    )
    root_context = Context(exit_id, error_id)
    final_cache = {}

    def sequence(statements, after, ctx, tag="", region=None):
        grouped = []
        for stmt in statements:
            # Adjacent simple operations form a small basic block. Calls remain visible.
            has_calls = any(
                e.kind == "call"
                and stmt["start_byte"] <= e.start_byte < stmt["end_byte"]
                for e in local
            )
            current = dict(stmt)
            current["has_calls"] = has_calls
            if (
                grouped
                and stmt["kind"] == "operation"
                and not has_calls
                and grouped[-1]["kind"] == "operation"
                and not grouped[-1]["has_calls"]
                and grouped[-1].get("count", 1) < 3
            ):
                previous = grouped[-1]
                previous.update(
                    end_byte=stmt["end_byte"],
                    end_line=stmt["end_line"],
                    code=previous["code"]
                    + stmt.get(
                        "gap_before", "\n" * max(0, stmt["line"] - previous["end_line"])
                    )
                    + stmt["code"],
                    end_column=stmt["end_column"],
                    may_raise=previous.get("may_raise") or stmt.get("may_raise"),
                    label=previous["label"] + "\n" + stmt["label"],
                    count=previous.get("count", 1) + 1,
                )
            else:
                grouped.append(current)
        head = after
        for stmt in reversed(grouped):
            head = compile_statement(stmt, head, ctx, tag, region)
        return head

    def compile_statement(stmt, after, ctx, tag, region):
        kind = stmt["kind"]
        if kind == "condition":
            key = add(
                kind,
                stmt["label"],
                stmt,
                tag,
                "Evaluate the condition and follow exactly one branch.",
                region=region,
            )
            literal = stmt["label"].strip("() ")
            if stmt.get("truth") is not False and literal not in {"False", "false"}:
                connect(
                    key, sequence(stmt["yes"], after, ctx, tag, region), "True", "true"
                )
            if stmt.get("truth") is not True and literal not in {"True", "true"}:
                connect(
                    key, sequence(stmt["no"], after, ctx, tag, region), "False", "false"
                )
        elif kind == "loop":
            key = add(
                kind,
                stmt["label"],
                stmt,
                tag,
                "Repeat the body while the condition holds; break skips loop-else.",
                region=region,
            )
            update = sequence(stmt.get("update", []), key, ctx, tag, region)
            loop_ctx = replace(ctx, breaks=after, continues=update)
            body = sequence(stmt["body"], update, loop_ctx, tag, region)
            otherwise = sequence(stmt.get("otherwise", []), after, ctx, tag, region)
            literal = stmt["label"].strip("() ")
            if stmt.get("truth") is not False and literal not in {"False", "false"}:
                connect(
                    key,
                    body,
                    "True · body",
                    "true",
                    back_edge=bool(stmt.get("first_body")),
                )
            if stmt.get("truth") is not True and literal not in {"True", "true"}:
                connect(key, otherwise, "False · done", "false")
            if ctx.guarded and stmt.get("may_raise"):
                connect(key, ctx.throws, "Exception", "exception", True)
            head = body if stmt.get("first_body") else key
            return sequence(stmt.get("initialize", []), head, ctx, tag, region)
        elif kind == "try":
            key = add(
                "try",
                "Try",
                stmt,
                tag,
                "Execute the protected body; only its exceptions enter these handlers.",
                region="Try",
                calls=[],
            )
            final = stmt["final"]

            def cleanup(destination, reason):
                if not final or destination is None:
                    return destination
                cache_key = (stmt["start_byte"], destination, ctx, tag, reason)
                if cache_key not in final_cache:
                    final_cache[cache_key] = sequence(
                        final,
                        destination,
                        replace(ctx, guarded=True),
                        stable(tag, stmt["start_byte"], destination, reason),
                        "Finally · " + reason,
                    )
                return final_cache[cache_key]

            protected = replace(
                ctx,
                guarded=ctx.guarded or bool(final),
                returns=cleanup(ctx.returns, "pending return"),
                throws=cleanup(ctx.throws, "pending exception"),
                breaks=cleanup(ctx.breaks, "pending break"),
                continues=cleanup(ctx.continues, "pending continue"),
            )
            normal = cleanup(after, "normal completion")
            # Python try-else is outside this try's handler protection, but inside finally.
            normal = sequence(stmt["otherwise"], normal, protected, tag, "Try · else")
            dispatch = protected.throws
            for handler in reversed(stmt["handlers"]):
                handler_id = add(
                    "exception",
                    handler["label"],
                    handler,
                    tag,
                    "Test the pending exception against this handler in source order.",
                    region="Except / catch",
                    calls=[],
                )
                matched = sequence(
                    handler["body"],
                    cleanup(after, "handled exception"),
                    protected,
                    tag,
                    handler["label"],
                )
                connect(
                    handler_id,
                    matched,
                    "Caught" if handler["catch_all"] else "Matches",
                    "caught",
                    not handler["catch_all"],
                )
                if not handler["catch_all"]:
                    connect(handler_id, dispatch, "No match", "no_match", True)
                dispatch = handler_id
            body_ctx = replace(protected, throws=dispatch, guarded=True)
            connect(key, sequence(stmt["body"], normal, body_ctx, tag, "Try"))
            return key
        else:
            key = add(
                kind,
                stmt["label"],
                stmt,
                tag,
                {
                    "return": "Evaluate the return value, run pending finally blocks, then leave the function.",
                    "exception": "Raise or rethrow an exception; do not continue normally.",
                    "break": "Leave the nearest loop after pending finally blocks.",
                    "continue": "Continue the nearest loop after pending finally blocks.",
                    "opaque": "This construct is not expanded; no speculative continuation is drawn.",
                }.get(
                    kind,
                    "Execute these operations in source order. Calls inside an expression follow that expression's evaluation rules.",
                ),
                region=region,
            )
            destination = {
                "return": ctx.returns,
                "exception": ctx.throws,
                "break": ctx.breaks,
                "continue": ctx.continues,
            }.get(kind, after)
            if kind == "opaque":
                warnings.add(
                    "Some control constructs are collapsed as opaque terminal blocks; inspect their source."
                )
            else:
                connect(
                    key,
                    destination,
                    {
                        "return": "Return",
                        "exception": "Raise",
                        "break": "Break",
                        "continue": "Continue",
                    }.get(kind, ""),
                    (
                        kind
                        if kind in {"return", "exception", "break", "continue"}
                        else "next"
                    ),
                )
        if (
            ctx.guarded
            and stmt.get("may_raise")
            and kind in {"condition", "operation", "return"}
        ):
            connect(key, ctx.throws, "Exception", "exception", True)
        return key

    entry = function.id
    nodes[entry] = {
        "id": entry,
        "type": "flow_entry",
        "label": function.qualified_name,
        "file": file.path,
        "metadata": {
            "flow_node": True,
            "flow_kind": "entry",
            "function_id": entry,
            "purpose": (
                "Generator body: starts/resumes on iteration, not when the generator object is created."
                if function.details.get("generator")
                else "Start of this function. Parameters are inputs, not separate execution steps."
            ),
            "parameters": function.details.get("parameters", []),
            "line": function.line,
            "end_line": function.line,
            "code": function.details.get(
                "signature",
                function.name
                + "("
                + ", ".join(function.details.get("parameters", []))
                + ")",
            ),
        },
    }
    try:
        head = sequence(function.details["flow"], exit_id, root_context)
    except (ValueError, RecursionError) as exc:
        return {"nodes": [], "edges": [], "truncated": True, "warning": str(exc)}
    connect(entry, head)
    # Compilation may create unreachable continuations after a return or throw. Remove them.
    adjacency = {}
    for e in edges.values():
        adjacency.setdefault(e["source"], []).append(e["target"])
    visited, ordered, queue = set(), [], [entry]
    while queue:
        key = queue.pop(0)
        if key in visited:
            continue
        visited.add(key)
        ordered.append(key)
        queue.extend(adjacency.get(key, []))
    nodes = {key: nodes[key] for key in ordered}
    edges = {
        key: e
        for key, e in edges.items()
        if e["source"] in nodes and e["target"] in nodes
    }
    # Back edges use separate handles/layout routing and never influence Dagre ranks.
    for e in edges.values():
        if (
            nodes[e["target"]]["type"] == "flow_loop"
            and nodes[e["target"]]["metadata"]["line"]
            <= nodes[e["source"]]["metadata"]["line"]
            and nodes[e["source"]]["type"] != "flow_entry"
        ):
            e["metadata"].update(
                back_edge=True, label=e["metadata"]["label"] or "Repeat"
            )
    if include_data:
        for consumer in list(nodes.values()):
            for ref in local:
                if (
                    ref.kind != "reference"
                    or not ref.target_id
                    or ref.id not in consumer["metadata"].get("entity_ids", [])
                ):
                    continue
                definition = by_id[ref.target_id]
                producer = (
                    entry
                    if definition.kind == "parameter"
                    else next(
                        (
                            n["id"]
                            for n in nodes.values()
                            if definition.id in n["metadata"].get("entity_ids", [])
                        ),
                        None,
                    )
                )
                if producer and producer != consumer["id"]:
                    key = stable(producer, consumer["id"], ref.name, "data")
                    edges[key] = {
                        "id": key,
                        "source": producer,
                        "target": consumer["id"],
                        "type": "DATA_DEPENDS_ON",
                        "resolution": "inferred",
                        "metadata": {
                            "label": ref.name,
                            "overlay": True,
                            "meaning": "Lexical value dependency, not path-sensitive reaching definitions.",
                        },
                    }
    if include_calls:
        for n in list(nodes.values()):
            for call in n["metadata"].get("calls", []):
                key = stable(call["id"], "call_overlay")
                nodes[key] = {
                    "id": key,
                    "type": "flow_call",
                    "label": call["name"],
                    "file": file.path,
                    "metadata": {
                        "flow_node": True,
                        "flow_kind": "call",
                        "calls": [call],
                        "purpose": "Call relationship only; not an extra execution step.",
                        "line": call["line"],
                        "overlay": True,
                    },
                }
                edge_id = stable(n["id"], key, "calls")
                edges[edge_id] = {
                    "id": edge_id,
                    "source": n["id"],
                    "target": key,
                    "type": "CALLS",
                    "resolution": call["resolution"],
                    "metadata": {"label": "may call", "overlay": True},
                }
    truncated = len(nodes) > limit
    nodes = dict(list(nodes.items())[:limit])
    if truncated:
        warnings.add(f"Flow limited to {limit} blocks; some paths are omitted.")
    return {
        "nodes": list(nodes.values()),
        "edges": [
            e for e in edges.values() if e["source"] in nodes and e["target"] in nodes
        ],
        "truncated": truncated,
        "warning": " ".join(sorted(warnings)) or None,
    }
