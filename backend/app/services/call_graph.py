"""Call relationships and optional structural ownership; never interchangeable."""

from collections import defaultdict

from .extractor import stable

CATEGORY_LABELS = {
    "builtin": "Built-ins",
    "builtin_exception": "Built-in exceptions",
    "standard_library": "Standard library",
    "external": "External library",
    "dynamic_call": "Dynamic methods / callables",
    "value_expression": "Computed expressions",
    "unresolved": "Unresolved references",
}


def populate_calls(files, entities, node, edge, nodes, include_ownership, group_calls):
    by_id = {e.id: e for e in entities}
    file_map = {f.id: f for f in files}
    leaves = defaultdict(list)
    execution_owners = set()

    def file_node(file_id):
        file = file_map[file_id]
        nodes[file_id] = {
            "id": file_id,
            "type": "file",
            "label": file.path,
            "file": file.path,
            "metadata": {
                "language": file.language,
                "status": file.status,
                "purpose": "Defines symbols; ownership is not execution.",
            },
        }
        return file_id

    def owner(entity):
        parent = by_id.get(entity.scope_id)
        while parent and parent.kind not in {"function", "method", "class"}:
            parent = by_id.get(parent.scope_id)
        return parent

    for e in entities:
        if e.kind in {"function", "method", "class"}:
            node(e)
            if include_ownership:
                parent = owner(e)
                source = node(parent) if parent else file_node(e.file_id)
                edge(
                    source,
                    e.id,
                    "CONTAINS" if parent and parent.kind == "class" else "DEFINES",
                    e,
                    "resolved",
                    {
                        "structural": True,
                        "meaning": "Lexical ownership only; does not execute the definition.",
                    },
                )
        if e.kind == "call":
            caller = by_id.get(e.scope_id)
            while caller and caller.kind not in {"function", "method"}:
                caller = by_id.get(caller.scope_id)
            if caller:
                source = node(caller)
            else:
                source = stable(e.file_id, "module-execution")
                nodes.setdefault(
                    source,
                    {
                        "id": source,
                        "type": "module_execution",
                        "label": "Module execution",
                        "file": file_map[e.file_id].path,
                        "metadata": {
                            "purpose": "Top-level calls, including loop-body calls. Separate from file ownership.",
                            "file_id": e.file_id,
                        },
                    },
                )
                if include_ownership and source not in execution_owners:
                    edge(
                        file_node(e.file_id),
                        source,
                        "CONTAINS",
                        e,
                        "resolved",
                        {"structural": True},
                    )
                    execution_owners.add(source)
            target = by_id.get(e.target_id)
            if target:
                edge(source, node(target), "CALLS", e)
            else:
                category = e.details.get("classification", "unresolved")
                origin = e.details.get("origin")
                bucket = stable(
                    source, category, origin or "", "summary" if group_calls else e.id
                )
                leaves[bucket].append((source, e))
        elif e.kind == "hook" and e.details.get("verified"):
            source = node(e)
            if e.target_id in by_id:
                edge(source, node(by_id[e.target_id]), "TRIGGERS", e)
            elif e.name == "SCRIPT":
                for call in entities:
                    if (
                        call.kind == "call"
                        and e.details["control_id"] in call.details.get("controls", [])
                        and call.target_id
                    ):
                        edge(
                            source,
                            node(by_id[call.target_id]),
                            "TRIGGERS",
                            call,
                            "resolved",
                        )
        elif e.kind == "class" and include_ownership:
            for base in e.details.get("resolved_bases", []):
                if base["target_id"] in by_id:
                    edge(
                        node(e),
                        node(by_id[base["target_id"]]),
                        "INHERITS",
                        e,
                        "resolved",
                        {"structural": True},
                    )

    for key, items in leaves.items():
        source, first = items[0]
        category = first.details.get("classification", "unresolved")
        origin = first.details.get("origin")
        sites = [
            {
                "id": e.id,
                "name": e.name,
                "file": file_map[e.file_id].path,
                "line": e.line,
                "column": e.column,
                "resolution": e.resolution,
                **{k: v for k, v in e.details.items() if k != "analysis_version"},
            }
            for _, e in items
        ]
        conditional = [bool(e.details.get("conditional")) for _, e in items]
        label = (
            first.name
            if len(items) == 1
            else f"{origin or CATEGORY_LABELS.get(category, category)} · {len(items)} calls"
        )
        nodes[key] = {
            "id": key,
            "type": category,
            "label": label,
            "file": file_map[first.file_id].path,
            "metadata": {
                "classification": category,
                "category_label": CATEGORY_LABELS.get(category, category),
                "origin": origin,
                "call_sites": sites,
                "site_count": len(items),
                "summary_leaf": True,
                "owner_id": source,
                "line": first.line,
                "resolution": first.resolution,
            },
        }
        edge(
            source,
            key,
            "CALLS",
            first,
            first.resolution,
            {
                "call_sites": sites,
                "site_count": len(items),
                "conditional": all(conditional),
                "some_conditional": any(conditional),
                "mixed_conditions": any(conditional) and not all(conditional),
            },
        )
