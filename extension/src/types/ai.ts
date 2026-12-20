import { DiagnosisStatus, RiskLevel } from "./analysis";

export type AIDiagnosisUIStatus =
  | "disabled"
  | "unavailable"
  | "idle"
  | "loading"
  | "success"
  | "error"
  | "stale"
  | "cancelled";

export interface SuggestedFixModel {
  id: string;
  findingId: string;
  caseId: number;
  title: string;
  description: string;
  filePath: string;
  line?: number | null;
  codeExample?: string | null;
  canAutoApply: boolean;
  readOnlyReason?: string;
}

export interface RecommendedTestModel {
  id: string;
  findingId: string;
  caseId: number;
  targetFile: string;
  description: string;
  sourceFile: string;
}

export interface NormalizedAIFinding {
  id: string;
  caseId: number;
  code: string;
  severity: RiskLevel;
  title: string;
  rootCause: string;
  suggestedFix: string;
  regressionTest: string;
  path: string;
  source: string;
  line?: number | null;
  symbol?: string | null;
  field?: string | null;
  evidence: string;
  codeExample?: string | null;
  chain: string[];
}

export interface AIDiagnosisViewModel {
  analysisId: string;
  source: "local" | "github";
  repository: string;
  pullRequestNumber?: number | null;
  baseRef: string;
  headRef: string;
  backendStatus: DiagnosisStatus;
  findings: NormalizedAIFinding[];
  suggestedFixes: SuggestedFixModel[];
  recommendedTests: RecommendedTestModel[];
  analysisComplete: boolean;
  warnings: string[];
  diagnosedAt: string;
  stale: boolean;
}

export interface AIStateSnapshot {
  status: AIDiagnosisUIStatus;
  stage?: string;
  error?: string;
  result?: AIDiagnosisViewModel;
}
