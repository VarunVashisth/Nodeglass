import { FolderOpen, GitBranch } from "lucide-react";

export default function WelcomeScreen({ onOpen }: { onOpen: () => void }) {
  return <div className="welcome">
    <GitBranch size={40} />
    <h1>Understand the connections.</h1>
    <p>Explore how your code fits together.<br />Files, symbols, and possible execution paths — locally.</p>
    <button className="primary" onClick={onOpen}><FolderOpen size={16} />Open repository</button>
    <small>Python · JavaScript · TypeScript · TSX</small>
  </div>;
}

