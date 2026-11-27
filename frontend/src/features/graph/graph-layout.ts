import dagre from "@dagrejs/dagre";
import type { Graph } from "../../types";

// Each caller owns a small leaf grid. Dagre places non-overlapping neighborhood
// footprints, so external calls don't turn into one repository-wide vertical rank.
export function layoutGraph(graph: Graph, vertical: boolean, isFlow: boolean) {
  const width = isFlow ? 250 : 230,
    height = isFlow ? 108 : 100;
  const core = graph.nodes.filter((n) =>
    isFlow ? !n.metadata.overlay : !n.metadata.summary_leaf,
  );
  const coreIds = new Set(core.map((n) => n.id));
  const children = new Map<string, typeof graph.nodes>();
  if (!isFlow)
    for (const n of graph.nodes.filter((n) => n.metadata.summary_leaf)) {
      const owner = String(n.metadata.owner_id);
      children.set(owner, [...(children.get(owner) || []), n]);
    }
  const sizes = new Map<string, { width: number; height: number }>();
  const g = new dagre.graphlib.Graph({ multigraph: true })
    .setGraph({
      rankdir: vertical ? "TB" : "LR",
      nodesep: isFlow ? 32 : 65,
      ranksep: isFlow ? 44 : 110,
      marginx: 20,
      marginy: 20,
    })
    .setDefaultEdgeLabel(() => ({}));
  for (const n of core) {
    const count = children.get(n.id)?.length || 0;
    const columns = Math.min(2, count);
    const size = {
      width: Math.max(width, columns * (width + 24) - 24),
      height:
        height +
        (count ? 46 + Math.ceil(count / columns) * (height + 24) - 24 : 0),
    };
    sizes.set(n.id, size);
    g.setNode(n.id, size);
  }
  for (const e of graph.edges)
    if (
      coreIds.has(e.source) &&
      coreIds.has(e.target) &&
      !e.metadata.back_edge &&
      !e.metadata.overlay
    )
      g.setEdge(
        e.source,
        e.target,
        {
          weight: isFlow
            ? e.metadata.role === "return" || e.metadata.role === "exception"
              ? 0.2
              : ["true", "false"].includes(String(e.metadata.role))
                ? 8
                : 3
            : 1,
        },
        e.id,
      );
  dagre.layout(g);
  const positions = new Map<string, { x: number; y: number }>();
  for (const n of core) {
    const p = g.node(n.id),
      size = sizes.get(n.id)!;
    positions.set(n.id, { x: p.x - width / 2, y: p.y - size.height / 2 });
    const leaves = children.get(n.id) || [];
    const columns = Math.min(2, leaves.length);
    leaves.forEach((leaf, index) =>
      positions.set(leaf.id, {
        x: p.x - size.width / 2 + (index % columns) * (width + 24),
        y:
          p.y -
          size.height / 2 +
          height +
          46 +
          Math.floor(index / columns) * (height + 24),
      }),
    );
  }
  // Overlays don't change execution ranks; they occupy their own collision-free lane.
  const overlayX =
    Math.max(0, ...core.map((n) => positions.get(n.id)!.x)) + width + 95;
  let overlayY = -Infinity;
  graph.nodes
    .filter((n) => n.metadata.overlay)
    .forEach((n) => {
      const edge = graph.edges.find(
        (e) => e.target === n.id && e.metadata.overlay,
      );
      const anchor = edge ? positions.get(edge.source) : undefined;
      overlayY = Math.max(overlayY + height + 32, anchor?.y || 0);
      positions.set(n.id, { x: overlayX, y: overlayY });
    });
  return positions;
}
