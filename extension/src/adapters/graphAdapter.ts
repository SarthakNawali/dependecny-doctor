import { AnalysisReport, FileChange, Impact, RiskLevel } from "../types/analysis";
import {
  DependencyGraph,
  NodeChangeStatus,
  NodeImpactRole,
  NormalizedGraphEdge,
  NormalizedGraphNode,
} from "../types/graph";

const severity: Record<RiskLevel, number> = { low: 0, medium: 1, high: 2 };

function splitPathParts(filePath: string): { fileName: string; directory: string } {
  const idx = filePath.lastIndexOf("/");
  if (idx === -1) {
    return { fileName: filePath, directory: "." };
  }
  return {
    fileName: filePath.slice(idx + 1),
    directory: filePath.slice(0, idx) || ".",
  };
}

export function normalizeGraphData(
  graph: DependencyGraph,
  report: AnalysisReport,
): {
  nodes: NormalizedGraphNode[];
  edges: NormalizedGraphEdge[];
} {
  const changeByPath = new Map<string, FileChange>();
  for (const change of report.changes) {
    changeByPath.set(change.path, change);
  }

  // One file may be affected by several changes. Keep the strongest reported
  // risk and count all findings, even when the file itself also changed.
  const strongest = new Map<string, Impact | FileChange>(changeByPath);
  const evidenceCount = new Map<string, number>();
  const directSet = new Set(report.direct_files);
  const indirectSet = new Set(report.indirect_files);
  for (const impact of report.impacts) {
    const existing = strongest.get(impact.path);
    if (!existing || severity[impact.risk] > severity[existing.risk]) {
      strongest.set(impact.path, impact);
    }
    evidenceCount.set(impact.path, (evidenceCount.get(impact.path) ?? 0) + impact.evidence.length);
    if (impact.relation === "direct") directSet.add(impact.path);
    else indirectSet.add(impact.path);
  }

  const cycleFiles = new Set<string>();
  const cycleEdgeKeys = new Set<string>();

  for (const group of graph.circular_groups) {
    for (const item of group) {
      cycleFiles.add(item);
    }
    const groupSet = new Set(group);
    for (const edge of graph.edges) {
      if (groupSet.has(edge.source) && groupSet.has(edge.target)) {
        cycleEdgeKeys.add(`${edge.source}->${edge.target}`);
      }
    }
  }

  const nodeIds = new Set<string>();
  const nodes: NormalizedGraphNode[] = [];

  for (const fileNode of graph.nodes) {
    nodeIds.add(fileNode.id);
    const { fileName, directory } = splitPathParts(fileNode.id);
    const change = changeByPath.get(fileNode.id);
    const finding = strongest.get(fileNode.id);

    const changeStatus: NodeChangeStatus = change ? change.status : "unchanged";
    let impactRole: NodeImpactRole = "unaffected";
    if (directSet.has(fileNode.id)) {
      impactRole = "direct";
    } else if (indirectSet.has(fileNode.id)) {
      impactRole = "indirect";
    }

    nodes.push({
      id: fileNode.id,
      fileName,
      directory,
      changeStatus,
      impactRole,
      risk: finding?.risk,
      reason: finding?.reason,
      diagnosticsCount: fileNode.diagnostics.length,
      otherImportsCount: fileNode.other_imports.length,
      evidenceCount: evidenceCount.get(fileNode.id) ?? 0,
      inCycle: cycleFiles.has(fileNode.id),
    });
  }

  // Ensure removed/added paths reported in changes also appear if omitted from head graph nodes.
  for (const change of report.changes) {
    if (!nodeIds.has(change.path)) {
      nodeIds.add(change.path);
      const { fileName, directory } = splitPathParts(change.path);
      nodes.push({
        id: change.path,
        fileName,
        directory,
        changeStatus: change.status,
        impactRole: "unaffected",
        risk: change.risk,
        reason: change.reason,
        diagnosticsCount: 0,
        otherImportsCount: 0,
        evidenceCount: 0,
        inCycle: cycleFiles.has(change.path),
      });
    }
  }

  const edges: NormalizedGraphEdge[] = [];
  for (const edge of graph.edges) {
    if (!nodeIds.has(edge.source) || !nodeIds.has(edge.target)) {
      continue;
    }
    const symbols = Array.from(
      new Set(
        edge.imports.flatMap((imp) =>
          imp.bindings.map((b) => (b.imported === b.local ? b.imported : `${b.imported} as ${b.local}`)),
        ),
      ),
    );
    edges.push({
      id: `${edge.source}__${edge.target}`,
      source: edge.source,
      target: edge.target,
      symbols,
      importCount: edge.imports.length,
      isCycleEdge: cycleEdgeKeys.has(`${edge.source}->${edge.target}`),
    });
  }

  return { nodes, edges };
}
