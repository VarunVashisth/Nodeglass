import { BaseEdge, type EdgeProps } from "@xyflow/react";

// The vertical bus stays in the gap between a caller's two leaf columns. Branches
// turn in the row gutters instead of cutting through intervening summary nodes.
export default function SummaryEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  markerEnd,
  style,
  label,
}: EdgeProps) {
  const turnY = targetY - 14;
  const path = `M ${sourceX} ${sourceY} V ${turnY} H ${targetX} V ${targetY}`;
  return (
    <BaseEdge
      id={id}
      path={path}
      markerEnd={markerEnd}
      style={style}
      label={label}
      labelX={(sourceX + targetX) / 2}
      labelY={turnY}
      labelStyle={{ fill: "#c5d2e1", fontSize: 10 }}
      labelBgStyle={{ fill: "#15191f" }}
      labelBgPadding={[6, 4]}
    />
  );
}
