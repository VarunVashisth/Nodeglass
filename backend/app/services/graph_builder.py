from collections import deque

from .extractor import stable
from .call_graph import populate_calls
from .flow_builder import build_flow


def build_graph(
    files,
    entities,
    view="dependency",
    start=None,
    direction="downstream",
    depth=2,
    limit=200,
    file_id=None,
    edge_types=None,
    include_data=False,
    include_calls=False,
    include_ownership=False,
    group_calls=True,
):
    file_map = {f.id: f for f in files}
    by_id = {e.id: e for e in entities}
    nodes, edges = {}, []

    def node(e):
        if e.id not in nodes:
            nodes[e.id] = {
                "id": e.id,
                "type": (
                    e.kind
                    if e.kind
                    in {
                        "function",
                        "class",
                        "method",
                        "parameter",
                        "variable",
                        "control",
                    }
                    else "entry_point" if e.kind == "hook" else "unresolved"
                ),
                "label": e.name,
                "file": file_map[e.file_id].path,
                "metadata": {
                    "entity_id": e.id,
                    "qualified_name": e.qualified_name,
                    "line": e.line,
                    "column": e.column,
                    "scope_id": e.scope_id,
                    "resolution": e.resolution,
                    **{
                        k: v
                        for k, v in e.details.items()
                        if k not in {"flow", "flow_version", "analysis_version"}
                    },
                },
            }
        return e.id

    def edge(source, target, kind, entity, resolution=None, extra=None):
        edges.append(
            {
                "id": stable(entity.id, kind, source, target),
                "source": source,
                "target": target,
                "type": kind,
                "resolution": resolution or entity.resolution,
                "metadata": {
                    "line": entity.line,
                    "file": file_map[entity.file_id].path,
                    **{
                        k: v
                        for k, v in entity.details.items()
                        if k not in {"flow", "flow_version", "analysis_version"}
                    },
                    **(extra or {}),
                },
            }
        )

    if view == "dependency":
        for f in files:
            nodes[f.id] = {
                "id": f.id,
                "type": "file",
                "label": f.path,
                "file": f.path,
                "metadata": {
                    "language": f.language,
                    "status": f.status,
                    "errors": f.errors,
                },
            }
        for e in entities:
            if e.kind == "import" and e.target_file_id:
                edge(e.file_id, e.target_file_id, "IMPORTS", e, "resolved")
        if file_id and not start:
            start = file_id
    elif view == "calls":
        populate_calls(
            files, entities, node, edge, nodes, include_ownership, group_calls
        )
        # Module ownership is emitted once even if several top-level calls occur.
        edges = list({e["id"]: e for e in edges}.values())
    else:
        result = build_flow(
            by_id.get(start), files, entities, limit, include_data, include_calls
        )
        if edge_types:
            result["edges"] = [e for e in result["edges"] if e["type"] in edge_types]
        return result
    if edge_types:
        edges = [e for e in edges if e["type"] in edge_types]
    if view != "flow" and start:
        adjacency = {}
        for e in edges:
            if view == "calls" and e["type"] not in {"CALLS", "TRIGGERS"}:
                continue
            source, target = (
                (e["source"], e["target"])
                if direction == "downstream"
                else (e["target"], e["source"])
            )
            adjacency.setdefault(source, set()).add(target)
        reached = {start} if start in nodes else set()
        traversal_order = [start] if start in nodes else []
        queue = deque([(start, 0)])
        while queue:
            current, distance = queue.popleft()
            if distance >= depth:
                continue
            for target in sorted(adjacency.get(current, [])):
                if target not in reached:
                    reached.add(target)
                    traversal_order.append(target)
                    queue.append((target, distance + 1))
        if view == "calls" and include_ownership:
            # Add only ancestor context, never traverse definitions as if they were calls.
            pending = list(traversal_order)
            while pending:
                child = pending.pop()
                for e in edges:
                    if (
                        e["type"] in {"DEFINES", "CONTAINS"}
                        and e["target"] == child
                        and e["source"] not in reached
                    ):
                        reached.add(e["source"])
                        traversal_order.append(e["source"])
                        pending.append(e["source"])
        nodes = {key: nodes[key] for key in traversal_order if key in nodes}
    elif file_id and view == "calls" and file_id in file_map:
        matching = {e.id for e in entities if e.file_id == file_id}
        matching.add(file_id)
        matching.update(
            n["id"] for n in nodes.values() if n["file"] == file_map[file_id].path
        )
        matching.update(e["target"] for e in edges if e["source"] in matching)
        nodes = {k: v for k, v in nodes.items() if k in matching}
    truncated = len(nodes) > limit
    nodes = dict(list(nodes.items())[:limit])
    edges = [e for e in edges if e["source"] in nodes and e["target"] in nodes]
    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "truncated": truncated,
        "warning": (
            f"Graph limited to {limit} nodes. Focus a symbol or file."
            if truncated
            else None
        ),
    }
