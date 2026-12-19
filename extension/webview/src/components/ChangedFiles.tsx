import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, ExternalLink, FileCode2, Search } from "lucide-react";
import { AnalysisViewModel } from "../types";

interface ChangedFilesProps {
  analysis: AnalysisViewModel;
  selectedNodeId?: string;
  onSelectNode: (nodeId: string) => void;
  onOpenFile: (nodeId: string, line?: number) => void;
}

export function ChangedFiles({
  analysis,
  selectedNodeId,
  onSelectNode,
  onOpenFile,
}: ChangedFilesProps) {
  const [query, setQuery] = useState("");
  const [openGroups, setOpenGroups] = useState({
    changed: true,
    direct: true,
    indirect: true,
  });

  const q = query.trim().toLowerCase();

  const filteredChanged = useMemo(
    () => analysis.changedFiles.filter((f) => !q || f.path.toLowerCase().includes(q)),
    [analysis.changedFiles, q],
  );
  const directImpacts = useMemo(
    () =>
      analysis.impactedFiles.filter(
        (f) => f.relation === "direct" && (!q || f.path.toLowerCase().includes(q)),
      ),
    [analysis.impactedFiles, q],
  );
  const indirectImpacts = useMemo(
    () =>
      analysis.impactedFiles.filter(
        (f) => f.relation === "indirect" && (!q || f.path.toLowerCase().includes(q)),
      ),
    [analysis.impactedFiles, q],
  );

  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-2.5 text-xs">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2 top-2 h-3 w-3 opacity-60" />
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search changed & impacted files..."
          className="dd-input w-full rounded py-1 pl-6 pr-2 text-xs"
        />
      </div>

      {/* Changed files */}
      <button
        type="button"
        onClick={() => setOpenGroups((g) => ({ ...g, changed: !g.changed }))}
        className="flex items-center gap-1 font-semibold"
      >
        {openGroups.changed ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        <span>Changed Files ({filteredChanged.length})</span>
      </button>
      {openGroups.changed && (
        <ul className="flex flex-col gap-1">
          {filteredChanged.map((file) => (
            <li
              key={file.path}
              className={`flex items-center justify-between gap-1 rounded border px-2 py-1 ${
                selectedNodeId === file.path ? "border-sky-400 bg-sky-500/10" : "border-current/15"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectNode(file.path)}
                className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
              >
                <FileCode2 className="h-3 w-3 shrink-0 text-red-400" />
                <span className="truncate" title={file.path}>
                  {file.path}
                </span>
                <span className="ml-auto shrink-0 text-[10px] uppercase opacity-70">{file.status}</span>
              </button>
              <button
                type="button"
                onClick={() => onOpenFile(file.path, file.symbols[0]?.head_line ?? undefined)}
                title={analysis.source === "github" ? "Open on GitHub" : "Open file"}
                className="rounded p-0.5 opacity-75 hover:opacity-100"
              >
                <ExternalLink className="h-3 w-3" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {/* Direct impacts */}
      <button
        type="button"
        onClick={() => setOpenGroups((g) => ({ ...g, direct: !g.direct }))}
        className="flex items-center gap-1 font-semibold"
      >
        {openGroups.direct ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        <span>Direct Impacts ({directImpacts.length})</span>
      </button>
      {openGroups.direct && (
        <ul className="flex flex-col gap-1">
          {directImpacts.map((impact) => (
            <li
              key={`${impact.path}:${impact.source}`}
              className={`flex items-center justify-between gap-1 rounded border px-2 py-1 ${
                selectedNodeId === impact.path ? "border-sky-400 bg-sky-500/10" : "border-current/15"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectNode(impact.path)}
                className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
              >
                <FileCode2 className="h-3 w-3 shrink-0 text-orange-400" />
                <span className="truncate" title={impact.path}>
                  {impact.path}
                </span>
              </button>
              <button
                type="button"
                onClick={() => onOpenFile(impact.path, impact.evidence[0]?.line)}
                title={analysis.source === "github" ? "Open on GitHub" : "Open file"}
                className="rounded p-0.5 opacity-75 hover:opacity-100"
              >
                <ExternalLink className="h-3 w-3" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {/* Indirect impacts */}
      <button
        type="button"
        onClick={() => setOpenGroups((g) => ({ ...g, indirect: !g.indirect }))}
        className="flex items-center gap-1 font-semibold"
      >
        {openGroups.indirect ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        <span>Indirect Impacts ({indirectImpacts.length})</span>
      </button>
      {openGroups.indirect && (
        <ul className="flex flex-col gap-1">
          {indirectImpacts.map((impact) => (
            <li
              key={`${impact.path}:${impact.source}`}
              className={`flex items-center justify-between gap-1 rounded border px-2 py-1 ${
                selectedNodeId === impact.path ? "border-sky-400 bg-sky-500/10" : "border-current/15"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelectNode(impact.path)}
                className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
              >
                <FileCode2 className="h-3 w-3 shrink-0 text-amber-300" />
                <span className="truncate" title={impact.path}>
                  {impact.path}
                </span>
              </button>
              <button
                type="button"
                onClick={() => onOpenFile(impact.path)}
                title={analysis.source === "github" ? "Open on GitHub" : "Open file"}
                className="rounded p-0.5 opacity-75 hover:opacity-100"
              >
                <ExternalLink className="h-3 w-3" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
