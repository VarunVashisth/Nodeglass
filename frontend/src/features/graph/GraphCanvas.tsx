import { useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  MarkerType,
  useEdgesState,
  useNodesState,
  useReactFlow,
  ReactFlowProvider,
  type NodeProps,
  type Node,
  type Edge,
} from "@xyflow/react";
import SummaryEdge from "./SummaryEdge";
import { layoutGraph } from "./graph-layout";
import { edgeAppearance, edgeDescription } from "./graph-styles";
import { FileCode2, Braces, Box, Zap, CircleHelp } from "lucide-react";
import type { Graph, GraphEdge, GraphNode } from "../../types";
import "@xyflow/react/dist/style.css";

type Data = { entity: GraphNode; vertical: boolean };
function CodeNode({ data, selected }: NodeProps<Node<Data>>) {
  const n = data.entity;
  const Icon =
    n.type === "file" || n.type === "module"
      ? FileCode2
      : ["class", "standard_library", "external"].includes(n.type)
        ? Box
        : ["entry_point", "module_execution"].includes(n.type)
          ? Zap
          : ["unresolved", "dynamic_call", "value_expression"].includes(n.type)
            ? CircleHelp
            : Braces;
  const flowKind = n.metadata.flow_kind;
  return (
    <div
      className={`code-node ${n.type} ${["error", "syntax_error"].includes(String(n.metadata.status)) ? "error" : ""} ${selected ? "selected" : ""}`}
    >
      <Handle
        type="target"
        id="main-target"
        position={
          n.metadata.summary_leaf || data.vertical
            ? Position.Top
            : Position.Left
        }
      />
      {!flowKind && !n.metadata.summary_leaf && (
        <Handle id="summary-source" type="source" position={Position.Bottom} />
      )}
      <div className="node-kind">
        <Icon size={13} />
        {String(
          n.metadata.category_label ||
            n.type.replace("flow_", "").replaceAll("_", " "),
        )}
        {!!n.metadata.generator && (
          <span className="flow-region">generator</span>
        )}
        {n.metadata.region ? (
          <span className="flow-region">{String(n.metadata.region)}</span>
        ) : null}
      </div>
      <strong title={n.label}>{n.label}</strong>
      {flowKind === "entry" && Array.isArray(n.metadata.parameters) && (
        <div className="flow-inputs">
          {n.metadata.parameters.join(", ") || "No parameters"}
        </div>
      )}
      <small>
        {n.type === "file"
          ? String(n.metadata.language)
          : n.file + (n.metadata.line ? ":" + n.metadata.line : "")}
      </small>
      {!!flowKind && (
        <>
          <Handle
            id="loop-target"
            type="target"
            position={Position.Left}
            style={{ top: "25%" }}
          />
          <Handle
            id="loop-source"
            type="source"
            position={Position.Left}
            style={{ top: "75%" }}
          />
        </>
      )}
      <Handle
        type="source"
        id="main-source"
        position={data.vertical ? Position.Bottom : Position.Right}
      />
    </div>
  );
}
const nodeTypes = { code: CodeNode };
const edgeTypes = { summary: SummaryEdge };
function Canvas({
  graph,
  selected,
  onSelect,
  onEdge,
  isFlow = false,
}: {
  graph: Graph;
  isFlow?: boolean;
  selected: string | null;
  onSelect: (id: string) => void;
  onEdge: (edge: GraphEdge) => void;
}) {
  const [vertical, setVertical] = useState(isFlow);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const flow = useReactFlow();
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  useEffect(
    () => setHidden((previous) => (previous.size ? new Set() : previous)),
    [graph],
  );
  const layout = useMemo(() => {
    const visible = graph.nodes.filter(
      (n) =>
        !hidden.has(n.id) &&
        (!n.metadata.summary_leaf || !hidden.has(String(n.metadata.owner_id))),
    );
    const ids = new Set(visible.map((n) => n.id));
    const visibleGraph = {
      ...graph,
      nodes: visible,
      edges: graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)),
    };
    const positions = layoutGraph(visibleGraph, vertical, isFlow);
    const nodes: Node<Data>[] = visible.map((n) => ({
      id: n.id,
      type: "code",
      data: { entity: n, vertical },
      position: positions.get(n.id) || { x: 0, y: 0 },
      selected: false,
    }));
    const edges: Edge[] = graph.edges
      .filter((e) => ids.has(e.source) && ids.has(e.target))
      .map((e) => ({
        ...e,
        type:
          !isFlow &&
          graph.nodes.find((n) => n.id === e.target)?.metadata.summary_leaf
            ? "summary"
            : "smoothstep",
        sourceHandle: e.metadata.back_edge
          ? "loop-source"
          : !isFlow &&
              graph.nodes.find((n) => n.id === e.target)?.metadata.summary_leaf
            ? "summary-source"
            : "main-source",
        targetHandle: e.metadata.back_edge ? "loop-target" : "main-target",
        label: isFlow ? String(e.metadata.label || "") : undefined,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: edgeAppearance(e, isFlow).stroke,
        },
        style: edgeAppearance(e, isFlow),
        labelStyle: { fill: "#c5d2e1", fontSize: 10 },
        labelBgStyle: { fill: "#15191f" },
        labelBgPadding: [6, 4] as [number, number],
        data: { relationship: e },
      }));
    return { nodes, edges };
  }, [graph, vertical, hidden, isFlow]);
  const [nodes, setNodes, onNodesChange] = useNodesState(layout.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(layout.edges);
  useEffect(() => {
    setNodes((previous) =>
      layout.nodes.map((node) => ({
        ...node,
        measured: previous.find((item) => item.id === node.id)?.measured,
      })),
    );
    setEdges(layout.edges);
  }, [layout, setNodes, setEdges, flow]);
  useEffect(() => {
    const connected = new Set([selected]);
    graph.edges.forEach((e) => {
      if (e.source === selected || e.target === selected) {
        connected.add(e.source);
        connected.add(e.target);
      }
    });
    setNodes((previous) =>
      previous.map((n) => ({
        ...n,
        selected: n.id === selected,
        style: {
          ...n.style,
          opacity: !isFlow && selected && !connected.has(n.id) ? 0.65 : 1,
        },
      })),
    );
    setEdges((previous) =>
      previous.map((e) => {
        const relation = graph.edges.find((item) => item.id === e.id)!;
        const active = e.id === hoveredEdge || e.id === selectedEdge;
        return {
          ...e,
          label:
            active && !isFlow
              ? edgeDescription(relation)
              : isFlow
                ? String(relation.metadata.label || "")
                : undefined,
          style: {
            ...edgeAppearance(relation, isFlow),
            strokeWidth: active
              ? 2.5
              : edgeAppearance(relation, isFlow).strokeWidth,
          },
        };
      }),
    );
  }, [
    selected,
    hoveredEdge,
    selectedEdge,
    layout,
    graph,
    isFlow,
    setNodes,
    setEdges,
  ]);
  useEffect(() => {
    const core = graph.nodes.filter((n) => !n.metadata.overlay);
    // Start large functions at a readable scale; Fit graph still offers the full overview.
    const timer = setTimeout(
      () =>
        flow.fitView({
          nodes:
            isFlow && core.length > 12
              ? core.slice(0, 7).map((n) => ({ id: n.id }))
              : undefined,
          padding: isFlow ? 0.08 : 0.2,
          duration: 150,
          maxZoom: 1,
        }),
      100,
    );
    return () => clearTimeout(timer);
  }, [graph, vertical, hidden, flow, isFlow]);
  function collapse() {
    if (!selected) return;
    setHidden(
      new Set(
        graph.edges
          .filter((e) => e.source === selected && e.target !== selected)
          .map((e) => e.target),
      ),
    );
  }
  return (
    <div className={`graph-area ${isFlow ? "function-flow" : ""}`}>
      <div className="canvas-tools">
        <button onClick={() => setVertical(!vertical)}>
          {vertical ? "Top → bottom" : "Left → right"}
        </button>
        {isFlow && (
          <button
            onClick={() =>
              flow.fitView({
                nodes: graph.nodes
                  .filter((n) => n.type === "flow_entry")
                  .map((n) => ({ id: n.id })),
                maxZoom: 1,
                duration: 150,
              })
            }
          >
            Start
          </button>
        )}
        <button onClick={() => flow.fitView({ padding: 0.08 })}>
          Fit graph
        </button>
        <button disabled={!selected} onClick={collapse}>
          Collapse children
        </button>
        {hidden.size > 0 && (
          <button onClick={() => setHidden(new Set())}>Expand all</button>
        )}
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={(_, node) => {
          setSelectedEdge(null);
          onSelect(node.id);
        }}
        onEdgeMouseEnter={(_, edge) => setHoveredEdge(edge.id)}
        onEdgeMouseLeave={() => setHoveredEdge(null)}
        onEdgeClick={(_, edge) => {
          const e = graph.edges.find((e) => e.id === edge.id);
          if (e) {
            setSelectedEdge(e.id);
            onEdge(e);
          }
        }}
        fitView
        minZoom={0.1}
        maxZoom={2}
        colorMode="dark"
      >
        <Background gap={22} size={1} color="#293039" />
        <Controls showInteractive={false} />
      </ReactFlow>
      {!graph.nodes.length && (
        <div className="canvas-empty">
          <Braces size={30} />
          <h3>No relationships in this view</h3>
          <p>
            {graph.warning ||
              "Scan a repository, select a file, or focus a function."}
          </p>
        </div>
      )}
      <div className="legend">
        {isFlow ? (
          <>
            <span className="legend-blue">Entry / calls</span>
            <span className="legend-amber">Decisions / loops</span>
            <span className="legend-purple">Operations</span>
            <span className="legend-green">Returns</span>
            <span className="legend-red">Exceptions</span>
          </>
        ) : (
          <>
            <span>── calls</span>
            <span>╌╌ conditional / imports</span>
            <span>··· ownership / unknown</span>
            <span>Hover or select an edge for details</span>
          </>
        )}
        <span>
          {graph.nodes.length} nodes · {graph.edges.length} edges
        </span>
      </div>
    </div>
  );
}
export default function GraphCanvas(props: Parameters<typeof Canvas>[0]) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}
