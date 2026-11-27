import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { request, isMissingEntity, retryDetail } from "../../lib/api/client";
import type { GraphNode, SymbolDetail } from "../../types";
import SourceLine from "../../components/source/SourceLine";
interface Site {
  id: string;
  name: string;
  line: number;
  file: string;
  resolution: string;
  conditional: boolean;
  classification_confidence: string;
  arguments: string[];
  diagnostic?: string;
}
export default function CallInspector({
  node,
  base,
  revision,
  onMissing,
  requestedSite,
  onSelectSite,
}: {
  node: GraphNode;
  base: string;
  revision: string;
  onMissing: (id: string) => void;
  requestedSite?: string;
  onSelectSite: (id: string | undefined) => void;
}) {
  const sites = node.metadata.call_sites as Site[];
  // A summary keeps its ID when declarations stay put but call sites move.
  // Validate against this snapshot before issuing a request, not in a later effect.
  const selected = sites.some((site) => site.id === requestedSite)
    ? requestedSite
    : sites[0]?.id;
  useEffect(() => onSelectSite(selected), [selected, onSelectSite]);
  const detail = useQuery({
    queryKey: ["call-site", base, revision, selected],
    queryFn: ({ signal }) =>
      request<SymbolDetail>(`${base}/symbols/${selected}`, { signal }),
    enabled: !!selected,
    retry: retryDetail,
  });
  useEffect(() => {
    if (isMissingEntity(detail.error)) onMissing(node.id);
  }, [detail.error, node.id, onMissing]);
  const site = sites.find((s) => s.id === selected);
  return (
    <div className="inspection">
      <span className="type-tag">{String(node.metadata.category_label)}</span>
      <h2>{node.label}</h2>
      <p className="muted">
        {String(
          node.metadata.origin || "No statically resolved implementation",
        )}
      </p>
      <p className="muted">
        Call-site summary only. It is not a local function definition.
      </p>
      <h4>
        CALL SITES <span>{sites.length}</span>
      </h4>
      {sites.map((s) => (
        <button
          key={s.id}
          className={`relation-row ${selected === s.id ? "active-row" : ""}`}
          onClick={() => onSelectSite(s.id)}
        >
          <span>
            {s.name}
            <small>
              {s.file}:{s.line} ·{" "}
              {s.conditional ? "conditional" : "no enclosing branch"}
            </small>
          </span>
        </button>
      ))}
      {site && (
        <dl>
          <dt>Resolution</dt>
          <dd>{site.resolution}</dd>
          <dt>Classification evidence</dt>
          <dd>{site.classification_confidence}</dd>
          <dt>Arguments</dt>
          <dd>{site.arguments.join(", ") || "none"}</dd>
        </dl>
      )}
      {site?.diagnostic && <p className="warning">{site.diagnostic}</p>}
      {detail.error && !isMissingEntity(detail.error) && (
        <p className="warning">{detail.error.message}</p>
      )}
      {detail.data && (
        <>
          <h4>SOURCE PREVIEW</h4>
          {detail.data.warning && (
            <p className="warning">{detail.data.warning}</p>
          )}
          <div className="source-preview">
            {detail.data.snippet.split("\n").map((line, index) => (
              <div key={index}>
                <span>{detail.data!.snippet_line + index}</span>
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
