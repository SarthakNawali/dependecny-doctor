import { Loader2, RefreshCw, Settings, Sparkles, Square } from "lucide-react";
import { AIDiagnosisUIStatus, AnalysisViewModel } from "../types";

interface AIStatusProps {
  status: AIDiagnosisUIStatus;
  stage?: string;
  analysis: AnalysisViewModel;
  enableAIDiagnosis: boolean;
  onDiagnose: () => void;
  onCancel: () => void;
  onOpenSettings: () => void;
}

const STATUS_BADGES: Record<AIDiagnosisUIStatus, { label: string; classes: string }> = {
  disabled: { label: "Disabled", classes: "border-slate-500/40 bg-slate-500/15 text-slate-300" },
  unavailable: { label: "Unavailable", classes: "border-amber-500/50 bg-amber-500/15 text-amber-300" },
  idle: { label: "Ready", classes: "border-sky-500/40 bg-sky-500/15 text-sky-300" },
  loading: { label: "Analyzing", classes: "border-sky-500/50 bg-sky-500/20 text-sky-300" },
  success: { label: "Completed", classes: "border-emerald-500/50 bg-emerald-500/15 text-emerald-300" },
  error: { label: "Error", classes: "border-red-500/50 bg-red-500/15 text-red-300" },
  stale: { label: "Stale", classes: "border-amber-500/50 bg-amber-500/15 text-amber-300" },
  cancelled: { label: "Cancelled", classes: "border-slate-500/40 bg-slate-500/15 text-slate-300" },
};

export function AIStatus({
  status,
  stage,
  analysis,
  enableAIDiagnosis,
  onDiagnose,
  onCancel,
  onOpenSettings,
}: AIStatusProps) {
  const badge = STATUS_BADGES[status];
  const isLoading = status === "loading";

  return (
    <div className="dd-card flex flex-wrap items-center justify-between gap-2 rounded-md p-3 text-xs">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 shrink-0 text-sky-400" />
          <span className="font-semibold">Agentic AI Diagnosis</span>
          <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${badge.classes}`}>
            {badge.label}
          </span>
        </div>
        <div className="mt-0.5 truncate text-[11px] opacity-75">
          {analysis.repository}
          {analysis.pullRequestNumber ? ` #${analysis.pullRequestNumber}` : ""}
          {` • ${analysis.headRef.slice(0, 7)}`}
          {isLoading && stage ? ` — ${stage}` : ""}
        </div>
      </div>

      <div className="flex items-center gap-1.5">
        {!enableAIDiagnosis ? (
          <button
            type="button"
            onClick={onOpenSettings}
            className="dd-btn-secondary inline-flex items-center gap-1.5 rounded px-2.5 py-1.5 text-xs"
          >
            <Settings className="h-3.5 w-3.5" />
            <span>Enable in Settings</span>
          </button>
        ) : isLoading ? (
          <button
            type="button"
            onClick={onCancel}
            className="inline-flex items-center gap-1.5 rounded border border-red-500/60 bg-red-500/20 px-2.5 py-1.5 text-xs font-medium text-red-300"
          >
            <Square className="h-3 w-3" />
            <span>Cancel</span>
          </button>
        ) : (
          <button
            type="button"
            disabled={analysis.stale}
            onClick={onDiagnose}
            className="dd-btn-primary inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
          >
            {status === "error" || status === "unavailable" || status === "success" || status === "stale" ? (
              <RefreshCw className="h-3.5 w-3.5" />
            ) : (
              <Loader2 className="hidden" />
            )}
            <span>
              {status === "error" || status === "unavailable"
                ? "Retry AI Diagnosis"
                : status === "success"
                  ? "Re-run Diagnosis"
                  : "Generate Diagnosis"}
            </span>
          </button>
        )}
      </div>
    </div>
  );
}
