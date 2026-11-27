import { X } from "lucide-react";

export default function ErrorBanner({ message, onDismiss }: { message?: string; onDismiss: () => void }) {
  if (!message) return null;
  return <div className="error-banner">{message}
    <button onClick={onDismiss} aria-label="Dismiss error"><X size={14} /></button>
  </div>;
}
