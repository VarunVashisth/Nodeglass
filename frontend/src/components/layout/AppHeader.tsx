import { FolderOpen, GitBranch, RefreshCw, Search } from "lucide-react";

interface AppHeaderProps {
  projectName?: string;
  search: string;
  running: boolean;
  scanPending: boolean;
  cancelPending: boolean;
  scanStarting: boolean;
  onSearch: (value: string) => void;
  onOpen: () => void;
  onScan: () => void;
  onCancel: () => void;
}

export default function AppHeader(props: AppHeaderProps) {
  return (
    <header>
      <div className="brand">
        <GitBranch size={22} />
        <strong>nodeglass</strong>
        <span className="divider" />
        <span className="project-name">{props.projectName || "No repository"}</span>
      </div>
      <label className="search">
        <Search size={15} />
        <input aria-label="Search symbols" placeholder="Find a symbol…"
          value={props.search} onChange={(event) => props.onSearch(event.target.value)} />
        <kbd>⌕</kbd>
      </label>
      <button onClick={props.onOpen}><FolderOpen size={15} />Open folder</button>
      <button className="primary" disabled={!props.projectName || props.running || props.scanPending}
        onClick={props.onScan}>
        <RefreshCw size={14} className={props.running ? "spin" : ""} />
        {props.running ? "Analyzing…" : "Scan"}
      </button>
      {props.running && (
        <button disabled={props.cancelPending || props.scanStarting} onClick={props.onCancel}>
          Cancel analysis
        </button>
      )}
    </header>
  );
}

