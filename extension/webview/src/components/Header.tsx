import { ShieldCheck } from "lucide-react";
import { AnalysisMode, BackendHealthSnapshot } from "../types";
import { BackendStatus } from "./BackendStatus";

interface HeaderProps {
  mode: AnalysisMode;
  health: BackendHealthSnapshot;
  onCheckBackend: () => void;
  compact?: boolean;
}

export function Header({ mode, health, onCheckBackend, compact = false }: HeaderProps) {
  return (
    <header className="dd-card flex flex-wrap items-center justify-between gap-2 rounded-md px-3 py-2">
      <div className="flex items-center gap-2">
        <ShieldCheck className="h-4 w-4 text-sky-400" />
        <div>
          <h1 className="text-xs font-semibold tracking-tight">Dependency Doctor</h1>
          {!compact && (
            <p className="text-[11px] opacity-70">
              Mode: {mode === "local" ? "Local Repository" : "GitHub Pull Request"}
            </p>
          )}
        </div>
      </div>

      <BackendStatus health={health} onRefresh={onCheckBackend} />
    </header>
  );
}
