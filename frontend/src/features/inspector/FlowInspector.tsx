import type { GraphNode } from "../../types";
import SourceLine from "../../components/source/SourceLine";
interface Call {
  id: string;
  name: string;
  arguments: string[];
  resolution: string;
  target_id?: string;
  target_name?: string;
}
export default function FlowInspector({
  node,
  onNavigate,
}: {
  node: GraphNode;
  onNavigate: (id: string) => void;
}) {
  const m = node.metadata;
  const calls = (m.calls || []) as Call[];
  const parameters = (m.parameters || []) as string[];
  return (
    <div className="inspection flow-inspection">
      <span className={`type-tag flow-tag-${m.flow_kind}`}>
        {String(m.flow_kind)}
      </span>
      <h2>{node.label}</h2>
      <p className="muted">{String(m.purpose || "")}</p>
      <dl>
        <dt>Source</dt>
        <dd>
          {node.file}:{String(m.line)}
          {m.end_line && m.end_line !== m.line ? `–${m.end_line}` : ""}
        </dd>
        {m.region ? (
          <>
            <dt>Region</dt>
            <dd>{String(m.region)}</dd>
          </>
        ) : null}
        {parameters.length > 0 && (
          <>
            <dt>Parameters</dt>
            <dd>{parameters.join(", ")}</dd>
          </>
        )}
        {Array.isArray(m.variables) && m.variables.length > 0 && (
          <>
            <dt>Bindings</dt>
            <dd>{m.variables.join(", ")}</dd>
          </>
        )}
      </dl>
      {calls.length > 0 && (
        <>
          <h4>FUNCTION CALLS</h4>
          {calls.map((c) => (
            <div className="flow-call-detail" key={c.id}>
              <code>
                {c.name}({c.arguments.join(", ")})
              </code>
              <small>
                {c.resolution} · expression evaluation may be conditional
              </small>
              {node.type === "flow_call" && c.target_id && (
                <button onClick={() => onNavigate(c.target_id!)}>
                  Open {c.target_name || c.name} flow
                </button>
              )}
            </div>
          ))}
        </>
      )}
      {m.synthetic ? (
        <p className="muted">
          Generated exit marker · no separate source statement.
        </p>
      ) : (
        <>
          <h4>SOURCE PREVIEW</h4>
          <div className="source-preview">
            {String(m.code || node.label)
              .split("\n")
              .map((line, i) => (
                <div key={i}>
                  <span>{Number(m.line || 1) + i}</span>
                  <code>
                    <SourceLine line={line} />
                  </code>
                </div>
              ))}
          </div>
        </>
      )}
    </div>
  );
}
