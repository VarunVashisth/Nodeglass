import type { Status } from "../../types";

export default function StatusBar({ running, status, files, symbols }: {
  running: boolean; status?: Status; files: number; symbols: number;
}) {
  const label = status?.status === "complete" ? "Analysis complete"
    : status?.status === "cancelled" ? "Analysis cancelled" : running ? "Analyzing" : "Ready";
  return <footer>
    <span><span className={`live-dot ${running ? "busy" : ""}`} />{label}</span>
    <span>Files {files || status?.discovered || 0}</span>
    <span>Symbols {status?.symbols ?? symbols}</span>
    <span>Errors {status?.errors || 0}</span>
    <span className="footer-right">Possible paths, not a runtime trace</span>
  </footer>;
}
