import type { GraphEdge } from "../../types";
export function edgeAppearance(edge: GraphEdge, flow: boolean) {
  const structural = !!edge.metadata.structural;
  const unresolved = ["unresolved", "ambiguous"].includes(edge.resolution);
  const conditional =
    !!edge.metadata.conditional || !!edge.metadata.mixed_conditions;
  const exception =
    flow && ["exception", "no_match"].includes(String(edge.metadata.role));
  return {
    stroke: exception
      ? "#d78c88"
      : structural
        ? "#687c94"
        : unresolved
          ? "#83909f"
          : conditional
            ? "#c6aa71"
            : edge.type === "IMPORTS"
              ? "#8c9bd0"
              : "#93b9af",
    strokeDasharray: structural
      ? "3 6"
      : unresolved
        ? "2 5"
        : conditional
          ? edge.metadata.mixed_conditions
            ? "7 3 2 3"
            : "7 4"
          : edge.type === "IMPORTS" || edge.metadata.overlay
            ? "8 5"
            : undefined,
    strokeWidth: structural ? 1 : 1.5,
  };
}
export function edgeDescription(e: GraphEdge) {
  const kind =
    e.type === "DEFINES"
      ? "Defines · ownership only"
      : e.type === "CONTAINS"
        ? "Contains · ownership only"
        : e.type.replaceAll("_", " ").toLowerCase();
  const condition = e.metadata.mixed_conditions
    ? " · some call sites conditional"
    : e.metadata.conditional
      ? " · conditional"
      : "";
  return `${kind}${e.metadata.target_generator ? " · creates generator" : ""}${condition}${e.metadata.site_count ? ` · ${e.metadata.site_count} site(s)` : ""} · ${e.resolution}`;
}
