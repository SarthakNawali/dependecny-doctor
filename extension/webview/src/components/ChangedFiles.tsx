import { useMemo, useState } from "react";
import { AlertCircle, ChevronDown, ChevronRight, ExternalLink, FileCode2, Search } from "lucide-react";
import { AnalysisViewModel } from "../types";
import { FileDetails } from "./FileDetails";

interface ChangedFilesProps {
  analysis: AnalysisViewModel;
  selectedNodeId?: string;
  onSelectNode: (nodeId: string) => void;
  onOpenFile: (nodeId: string, line?: number) => void;
  inline?: boolean;
}

function groupFiles(analysis: AnalysisViewModel) {
  const changes = new Map(analysis.changedFiles.map((file) => [file.path, file]));
  const direct = new Set(analysis.directFiles);
  const lines = new Map<string, number>();
  for (const impact of analysis.impactedFiles) {
    if (impact.evidence.length && !lines.has(impact.path))
      lines.set(impact.path, impact.evidence[0].line);
  }
  // An affected file can be reached through several changes. Keep every chain in its details.
  const all = new Set([
    ...changes.keys(),
    ...direct,
    ...analysis.indirectFiles,
    ...analysis.impactedFiles.map((i) => i.path),
  ]);
  const filenames = new Map<string, number>();
  for (const path of all) {
    const name = path.split("/").pop()!;
    filenames.set(name, (filenames.get(name) ?? 0) + 1);
  }
  const files = Array.from(all, (path) => {
    const change = changes.get(path);
    const line = lines.get(path);
    const group =
      line !== undefined ? "Needs attention" : change ? "Changed files" : "Other affected files";
    const status = change?.status ?? (direct.has(path) ? "direct" : "indirect");
    const name = path.split("/").pop()!;
    return {
      path,
      group,
      status,
      line,
      label: filenames.get(name) === 1 ? name : path,
      openLine: line ?? change?.symbols[0]?.head_line ?? undefined,
    };
  });
  return ["Needs attention", "Changed files", "Other affected files"].map((label) => ({
    label,
    files: files.filter((file) => file.group === label),
  }));
}

export function ChangedFiles({
  analysis,
  selectedNodeId,
  onSelectNode,
  onOpenFile,
  inline,
}: ChangedFilesProps) {
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<string>();
  const groups = useMemo(() => groupFiles(analysis), [analysis]);
  const q = query.trim().toLowerCase();
  const visible = groups
    .map(({ label, files }) => ({
      label,
      files: files.filter(({ path }) => path.toLowerCase().includes(q)),
    }))
    .filter((group) => group.files.length);

  if (!groups.some((group) => group.files.length)) {
    return <p className="muted">No changed or affected files in this analysis.</p>;
  }

  return (
    <div className="file-list">
      <label className="search">
        <Search size={15} />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Find a file…"
          aria-label="Search changed and affected files"
          className="dd-input"
        />
      </label>
      {!visible.length && (
        <p className="muted">
          No matching files.{" "}
          <button className="text-action" onClick={() => setQuery("")}>
            Clear search
          </button>
        </p>
      )}
      {visible.map(({ label, files }) => (
        <details className="disclosure" key={label} open>
          <summary>
            <ChevronDown size={16} />
            {label} <span className="count">{files.length}</span>
          </summary>
          <ul>
            {files.map(({ path, status, line, openLine, label: filename }) => {
              const open = inline && expanded === path && selectedNodeId === path;
              const Icon = line ? AlertCircle : FileCode2;
              const action = analysis.source === "github" ? "Open on GitHub" : "Open file";
              return (
                <li key={path}>
                  <div className="file-row" data-current={selectedNodeId === path}>
                    <button
                      className="file-pick"
                      title={path}
                      aria-expanded={inline ? !!open : undefined}
                      onClick={() => {
                        if (inline) setExpanded(open ? undefined : path);
                        onSelectNode(path);
                      }}
                    >
                      <Icon size={15} className={line ? "negative" : "muted"} />
                      <span className="filename">{filename}</span>
                      <span className="file-tag">{line ? `Line ${line}` : status}</span>
                      {inline && <ChevronRight className={open ? "rotate-90" : ""} size={14} />}
                    </button>
                    {(analysis.source === "github" || status !== "removed") && (
                      <button
                        className="icon-action"
                        aria-label={`${action} ${path}`}
                        title={`${action} · ${path}`}
                        onClick={() => onOpenFile(path, openLine)}
                      >
                        <ExternalLink size={14} />
                      </button>
                    )}
                  </div>
                  {open && (
                    <FileDetails analysis={analysis} nodeId={path} onOpenFile={onOpenFile} inline />
                  )}
                </li>
              );
            })}
          </ul>
        </details>
      ))}
    </div>
  );
}
