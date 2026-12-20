<<<<<<< HEAD
import { Diagnosis, DiagnosisFinding } from "../types";
=======
import { AlertTriangle, Loader2 } from "lucide-react";
import {
  AIStateSnapshot,
  AnalysisViewModel,
  NormalizedAIFinding,
} from "../types";
import { AIFinding } from "./AIFinding";
import { AIStatus } from "./AIStatus";
import { RecommendedTests } from "./RecommendedTests";
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
import { SuggestedFixes } from "./SuggestedFixes";

interface AIDiagnosisProps {
  analysis: AnalysisViewModel;
  aiState: AIStateSnapshot;
  enableAIDiagnosis: boolean;
  selectedNodeId?: string;
  onDiagnose: () => void;
  onCancel: () => void;
  onOpenSettings: () => void;
  onHighlightNode: (nodeId: string) => void;
  onOpenFile: (nodeId: string, line?: number) => void;
  onPreviewFix: (finding: NormalizedAIFinding) => void;
  onApplyFix: (finding: NormalizedAIFinding) => void;
  onCopyTest: (text: string) => void;
}

export function AIDiagnosis({
  analysis,
  aiState,
  enableAIDiagnosis,
  selectedNodeId,
  onDiagnose,
  onCancel,
  onOpenSettings,
  onHighlightNode,
  onOpenFile,
  onPreviewFix,
  onApplyFix,
  onCopyTest,
}: AIDiagnosisProps) {
<<<<<<< HEAD
  if (diagnosis?.status === "ok" && diagnosis.findings.length) {
    return (
      <SuggestedFixes
        findings={diagnosis.findings}
        canReviewInWorkspace={canReviewInWorkspace}
        onReviewFix={onReviewFix}
      />
    );
  }
  if (diagnosis?.status === "no_changes" || diagnosis?.status === "ok") {
    return <p className="muted">No findings need an AI diagnosis.</p>;
  }
  return (
    <div className="ai-note">
      <h2>{enableAIDiagnosis ? "AI diagnosis is unavailable right now." : "AI diagnosis is off"}</h2>
      <p>
        Static dependency analysis is ready.{" "}
        {enableAIDiagnosis ? (
          "Refresh the analysis to try again."
        ) : (
          <>
            To use Bedrock, configure it and enable <code>dependencyDoctor.enableAIDiagnosis</code> in
            Settings.
          </>
        )}
      </p>
=======
  const result = aiState.result;
  const nodeIds = new Set(analysis.nodes.map((n) => n.id));

  return (
    <div className="flex flex-col gap-2.5">
      <AIStatus
        status={aiState.status}
        stage={aiState.stage}
        analysis={analysis}
        enableAIDiagnosis={enableAIDiagnosis}
        onDiagnose={onDiagnose}
        onCancel={onCancel}
        onOpenSettings={onOpenSettings}
      />

      {!analysis.complete && (
        <div className="flex items-start gap-2 rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-[11px] text-amber-300">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Static analysis coverage was marked incomplete. AI findings explain only observed snapshot evidence and should be reviewed as potential impacts.
          </span>
        </div>
      )}

      {aiState.status === "loading" && (
        <div className="dd-card flex items-center gap-2 rounded-md p-3 text-xs">
          <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
          <span>{aiState.stage || "Running Strands + Gemini AI diagnosis..."}</span>
        </div>
      )}

      {aiState.error && (
        <div className="rounded border border-red-500/50 bg-red-500/10 p-2.5 text-xs text-red-300">
          {aiState.error}
        </div>
      )}

      {aiState.status === "disabled" && !aiState.error && (
        <div className="dd-card rounded-md p-3 text-[11px] opacity-80">
          AI diagnosis is not enabled. Static dependency analysis is ready (enable{" "}
          <code>dependencyDoctor.enableAIDiagnosis</code> in Settings when Gemini is configured).
        </div>
      )}

      {aiState.status === "idle" && !result && (
        <div className="dd-card rounded-md p-3 text-[11px] opacity-85">
          Static analysis is ready ({analysis.changedFiles.length} changed file(s), blast radius{" "}
          {analysis.blastRadius}). Click <strong>Generate Diagnosis</strong> to request evidence-based AI reasoning via Google Gemini.
        </div>
      )}

      {aiState.status === "stale" && (
        <div className="rounded border border-amber-500/50 bg-amber-500/10 p-2.5 text-[11px] text-amber-300">
          The underlying files or pull request commits changed since this AI diagnosis was generated. Re-run static analysis before regenerating AI findings.
        </div>
      )}

      {result && result.backendStatus === "no_changes" && (
        <div className="dd-card rounded-md p-3 text-xs opacity-80">
          No breaking source changes were detected requiring AI diagnosis.
        </div>
      )}

      {result && result.findings.length > 0 && (
        <>
          <div className="dd-card flex flex-col gap-2 rounded-md p-3 text-xs">
            <div className="font-semibold">
              AI Findings ({result.findings.length}) — Potential Impacts
            </div>
            {result.findings.map((finding) => (
              <AIFinding
                key={finding.id}
                finding={finding}
                isSelectedNode={selectedNodeId === finding.path}
                canHighlightInGraph={nodeIds.has(finding.path)}
                onHighlightNode={onHighlightNode}
                onOpenFile={onOpenFile}
              />
            ))}
          </div>

          <SuggestedFixes
            fixes={result.suggestedFixes}
            findings={result.findings}
            onPreviewFix={onPreviewFix}
            onApplyFix={onApplyFix}
          />

          <RecommendedTests
            tests={result.recommendedTests}
            onCopyTest={onCopyTest}
          />
        </>
      )}
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
    </div>
  );
}
