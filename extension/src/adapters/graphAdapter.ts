import {
  AnalysisReport,
  FileChange,
  Impact,
} from "../types/analysis";
import {
  DependencyGraph,
  NodeChangeStatus,
  NodeImpactRole,
  NormalizedGraphEdge,
  NormalizedGraphNode,
} from "../types/graph";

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

  const impactByPath = new Map<string, Impact>();
  for (const impact of report.impacts) {
    const existing = impactByPath.get(impact.path);
    if (!existing || (existing.relation === "indirect" && impact.relation === "direct")) {
      impactByPath.set(impact.path, impact);
    }
  }

  const directSet = new Set(report.direct_files);
  const indirectSet = new Set(report.indirect_files);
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
    const impact = impactByPath.get(fileNode.id);

    const changeStatus: NodeChangeStatus = change ? change.status : "unchanged";
    let impactRole: NodeImpactRole = "unaffected";
    if (impact?.relation === "direct" || directSet.has(fileNode.id)) {
      impactRole = "direct";
    } else if (impact?.relation === "indirect" || indirectSet.has(fileNode.id)) {
      impactRole = "indirect";
    }

    nodes.push({
      id: fileNode.id,
      fileName,
      directory,
      changeStatus,
      impactRole,
      risk: change?.risk ?? impact?.risk,
      reason: change?.reason ?? impact?.reason,
      diagnosticsCount: fileNode.diagnostics.length,
      otherImportsCount: fileNode.other_imports.length,
      evidenceCount: impact?.evidence.length ?? 0,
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
