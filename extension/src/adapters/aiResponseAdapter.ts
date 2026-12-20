import {
  AIDiagnosisViewModel,
  NormalizedAIFinding,
  RecommendedTestModel,
  SuggestedFixModel,
} from "../types/ai";
import { BackendAnalysisResponse, DiagnosisFinding, RiskLevel } from "../types/analysis";

function formatFindingTitle(item: DiagnosisFinding): string {
  switch (item.code) {
    case "removed_field":
      return item.field ? `Removed field "${item.field}"` : "Removed return field";
    case "missing_export":
      return item.symbol ? `Missing export "${item.symbol}"` : "Missing export";
    case "missing_module":
      return "Missing imported module";
    case "not_callable":
      return item.symbol ? `Non-callable "${item.symbol}"` : "Incompatible call";
    default:
      return item.symbol ? `Review change to "${item.symbol}"` : "Review changed file";
  }
}

export function isStructuredSingleLineMigration(codeExample?: string | null): boolean {
  if (!codeExample) {
    return false;
  }
  const trimmed = codeExample.trim();
  if (/^result\.[A-Za-z_$][\w$]*\s+→\s+result\.[A-Za-z_$][\w$]*/.test(trimmed)) {
    return true;
  }
  if (/^[A-Za-z_$][\w$]*\(\.\.\.args\)\s+→\s+new\s+[A-Za-z_$][\w$]*\(\.\.\.args\)$/.test(trimmed)) {
    return true;
  }
  return false;
}

export function adaptAIDiagnosisResponse(
  response: BackendAnalysisResponse,
  analysisId: string,
): AIDiagnosisViewModel {
  const ai = response.ai ?? { status: "unavailable", findings: [] };
  const warnings = [...(response.graph?.warnings ?? [])];
  for (const issue of response.analysis?.issues ?? []) {
    if (!warnings.includes(issue.message)) {
      warnings.push(issue.message);
    }
  }

  const impactByKey = new Map<string, { risk: RiskLevel; chain: string[] }>();
  for (const imp of response.analysis?.impacts ?? []) {
    impactByKey.set(`${imp.path}::${imp.source}`, { risk: imp.risk, chain: imp.chain });
  }
  const changeRiskByPath = new Map<string, RiskLevel>();
  for (const change of response.analysis?.changes ?? []) {
    changeRiskByPath.set(change.path, change.risk);
  }

  const findings: NormalizedAIFinding[] = [];
  const suggestedFixes: SuggestedFixModel[] = [];
  const recommendedTests: RecommendedTestModel[] = [];

  for (const item of ai.findings ?? []) {
    const findingId = `case-${item.case_id}`;
    const impactMeta = impactByKey.get(`${item.path}::${item.source}`);
    const severity: RiskLevel =
      impactMeta?.risk ?? changeRiskByPath.get(item.path) ?? response.analysis.risk;
    const chain = impactMeta?.chain ?? (item.path === item.source ? [item.path] : [item.path, item.source]);
    const title = formatFindingTitle(item);

    findings.push({
      id: findingId,
      caseId: item.case_id,
      code: item.code,
      severity,
      title,
      rootCause: item.root_cause,
      suggestedFix: item.suggested_fix,
      regressionTest: item.regression_test,
      path: item.path,
      source: item.source,
      line: item.line,
      symbol: item.symbol,
      field: item.field,
      evidence: item.evidence,
      codeExample: item.code_example,
      chain,
    });

    const canAutoApply =
      response.source === "local" &&
      typeof item.line === "number" &&
      item.line > 0 &&
      isStructuredSingleLineMigration(item.code_example);

    suggestedFixes.push({
      id: `fix-${item.case_id}`,
      findingId,
      caseId: item.case_id,
      title: `Fix for ${title}`,
      description: item.suggested_fix,
      filePath: item.path,
      line: item.line,
      codeExample: item.code_example,
      canAutoApply,
      readOnlyReason:
        response.source === "github"
          ? "Remote GitHub PR suggestions are read-only."
          : canAutoApply
            ? undefined
            : "Guidance-only recommendation — inspect file manually before editing.",
    });

    recommendedTests.push({
      id: `test-${item.case_id}`,
      findingId,
      caseId: item.case_id,
      targetFile: item.path,
      sourceFile: item.source,
      description: item.regression_test,
    });
  }

  return {
    analysisId,
    source: response.source,
    repository: response.repository,
    pullRequestNumber: response.pull_request_number ?? null,
    baseRef: response.base_ref,
    headRef: response.head_ref,
    backendStatus: ai.status,
    findings,
    suggestedFixes,
    recommendedTests,
    analysisComplete: response.analysis.complete,
    warnings,
    diagnosedAt: new Date().toISOString(),
    stale: false,
  };
}
