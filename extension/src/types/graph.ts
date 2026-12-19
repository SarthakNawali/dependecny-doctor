export interface SourceLocation {
  line: number;
  column: number;
  start_byte: number;
  end_byte: number;
}

export interface Binding {
  imported: string;
  local: string;
  type_only?: boolean;
}

export interface GraphImport extends SourceLocation {
  source: string | null;
  kind: "import" | "reexport" | "require" | "dynamic";
  bindings: Binding[];
  resolution: "resolved" | "external" | "unresolved" | "dynamic";
  resolved_path?: string | null;
}

export interface GraphDiagnostic extends SourceLocation {
  code: "syntax_error" | "unresolved_import" | "dynamic_import" | "unsupported_export";
  message: string;
}

export interface FileNode {
  id: string;
  diagnostics: GraphDiagnostic[];
  other_imports: GraphImport[];
}

export interface DependencyEdge {
  source: string;
  target: string;
  imports: GraphImport[];
}

export interface Reachability {
  direct: string[];
  indirect: string[];
}

export interface FileNeighborhood {
  path: string;
  dependencies: Reachability;
  dependents: Reachability;
}

export interface DependencyGraph {
  version: number;
  directed: boolean;
  nodes: FileNode[];
  edges: DependencyEdge[];
  circular_groups: string[][];
  focus?: FileNeighborhood | null;
  warnings: string[];
}

export type NodeChangeStatus = "added" | "removed" | "modified" | "renamed" | "unchanged";
export type NodeImpactRole = "direct" | "indirect" | "unaffected";

export interface NormalizedGraphNode {
  id: string;
  fileName: string;
  directory: string;
  changeStatus: NodeChangeStatus;
  impactRole: NodeImpactRole;
  risk?: "low" | "medium" | "high";
  reason?: string;
  diagnosticsCount: number;
  otherImportsCount: number;
  evidenceCount: number;
  inCycle: boolean;
}

export interface NormalizedGraphEdge {
  id: string;
  source: string;
  target: string;
  symbols: string[];
  importCount: number;
  isCycleEdge: boolean;
}
