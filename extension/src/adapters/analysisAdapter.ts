import * as crypto from "crypto";
import { AnalysisViewModel, BackendAnalysisResponse } from "../types/analysis";
import { normalizeGraphData } from "./graphAdapter";

export interface AnalysisContextMetadata {
  repositoryRoot?: string;
  repositoryHtmlUrl?: string;
  pullRequestTitle?: string;
}

export function adaptAnalysisResponse(
  response: BackendAnalysisResponse,
  meta?: AnalysisContextMetadata,
): AnalysisViewModel {
  const { nodes, edges } = normalizeGraphData(response.graph, response.analysis);
  const warnings = [...response.graph.warnings];
  for (const issue of response.analysis.issues) {
    if (!warnings.includes(issue.message)) {
      warnings.push(issue.message);
    }
  }

  return {
    id: crypto.randomUUID(),
    source: response.source,
    repository: response.repository,
    repositoryRoot: meta?.repositoryRoot,
    repositoryHtmlUrl: meta?.repositoryHtmlUrl,
    pullRequestNumber: response.pull_request_number ?? null,
    pullRequestTitle: meta?.pullRequestTitle,
    baseRef: response.base_ref,
    headRef: response.head_ref,
    riskLevel: response.analysis.risk,
    riskReason: response.analysis.reason,
    blastRadius: response.analysis.blast_radius,
    complete: response.analysis.complete,
    warnings,
    changedFiles: response.analysis.changes,
    impactedFiles: response.analysis.impacts,
    directFiles: response.analysis.direct_files,
    indirectFiles: response.analysis.indirect_files,
    nodes,
    edges,
    circularGroups: response.graph.circular_groups,
    rawGraph: response.graph,
    issues: response.analysis.issues,
    aiDiagnosis: response.ai,
    analyzedAt: new Date().toISOString(),
    stale: false,
  };
}
