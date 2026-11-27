import { RefreshCw } from "lucide-react";
import type { Status } from "../../types";

export default function ScanProgress({ status }: { status?: Status }) {
  return <div className="welcome">
    <RefreshCw size={30} className="spin" />
    <h2>Analyzing repository</h2>
    <p>{status?.phase || "Starting"}</p>
    <p>{status?.parsed || 0} parsed · {status?.skipped || 0} skipped · {status?.discovered || 0} discovered</p>
    <small>The previous scan stays intact until this scan completes.</small>
  </div>;
}

