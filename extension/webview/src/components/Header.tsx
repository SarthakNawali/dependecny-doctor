import { Network } from "lucide-react";
import { ReactNode } from "react";
import { AnalysisViewModel, BackendHealthSnapshot } from "../types";
import { BackendStatus } from "./BackendStatus";
import { ReportTitle } from "./ImpactSummary";

interface HeaderProps {
  analysis?: AnalysisViewModel;
  health: BackendHealthSnapshot;
  onCheckBackend: () => void;
  children?: ReactNode;
}

export function Header({ analysis, health, onCheckBackend, children }: HeaderProps) {
  return (
    <header className="report-header">
      {analysis ? (
        <ReportTitle analysis={analysis} />
      ) : (
        <h1 className="app-title">
          <Network size={18} /> Dependency Doctor
        </h1>
      )}
      <BackendStatus health={health} onRefresh={onCheckBackend} />
      {children}
    </header>
  );
}
