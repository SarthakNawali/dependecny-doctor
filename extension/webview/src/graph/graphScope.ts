import { AnalysisViewModel, NormalizedGraphEdge } from "../types";
import { computeNeighborhoodIds } from "./graphLayout";

export type Scope = "all" | "paths" | "affected" | "changed" | "direct" | "indirect" | "near";
export const MAX_RENDERED_NODES = 250;

// A removed import has no edge in the head revision. Only restore the relationship
// for display when the analyzer has evidence of a broken import at that exact site.
export function graphContext(analysis: AnalysisViewModel) {
  const paths = new Set<string>();
  const edges: NormalizedGraphEdge[] = [...analysis.edges];
  const seen = new Set(edges.map((edge) => JSON.stringify([edge.source, edge.target])));
  for (const impact of analysis.impactedFiles) {
    for (const id of impact.chain) paths.add(id);
    if (impact.relation !== "direct" || !impact.evidence.some((ev) => ev.code === "missing_module"))
      continue;
    const key = JSON.stringify([impact.path, impact.source]);
    if (seen.has(key)) continue;
    seen.add(key);
    edges.push({
      id: `broken:${key}`,
      source: impact.path,
      target: impact.source,
      symbols: [],
      importCount: 0,
      isCycleEdge: false,
      broken: true,
    });
  }

  const defaultScope: Scope =
    paths.size > 0 ? "paths" : analysis.changedFiles.length ? "affected" : "all";
  return { edges, paths, defaultScope };
}

export function visibleGraph(
  analysis: AnalysisViewModel,
  context: ReturnType<typeof graphContext>,
  scope: Scope,
  anchor: string | undefined,
  query: string,
) {
  const search = query.trim().toLowerCase();
  const near = computeNeighborhoodIds(context.edges, anchor);
  const matching = analysis.nodes.filter((node) => {
    if (search && !node.id.toLowerCase().includes(search)) return false;
    switch (scope) {
      case "near":
        return node.id === anchor || near.has(node.id);
      case "paths":
        return context.paths.has(node.id);
      case "affected":
        return node.changeStatus !== "unchanged" || node.impactRole !== "unaffected";
      case "changed":
        return node.changeStatus !== "unchanged";
      case "direct":
      case "indirect":
        return node.impactRole === scope;
      case "all":
        return true;
    }
  });
  const nodes = matching.slice(0, MAX_RENDERED_NODES);
  const anchorNode = matching.find((node) => node.id === anchor);
  if (anchorNode && !nodes.includes(anchorNode)) nodes[nodes.length - 1] = anchorNode;
  const ids = new Set(nodes.map((n) => n.id));
  const edges = context.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  return { nodes, ids, edges, count: matching.length };
}
