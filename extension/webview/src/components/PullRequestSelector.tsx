import { ExternalLink, GitPullRequest, RefreshCw } from "lucide-react";
import { PullRequestInfo } from "../types";

interface PullRequestSelectorProps {
  pullRequests: PullRequestInfo[];
  selected?: PullRequestInfo;
  stateFilter: "open" | "closed" | "all";
  loading: boolean;
  error?: string;
  onFilterChange: (state: "open" | "closed" | "all") => void;
  onRefresh: () => void;
  onSelect: (prNumber: number) => void;
  onOpenExternal: (url: string) => void;
}

export function PullRequestSelector({
  pullRequests,
  selected,
  stateFilter,
  loading,
  error,
  onFilterChange,
  onRefresh,
  onSelect,
  onOpenExternal,
}: PullRequestSelectorProps) {
  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-2.5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold">Pull Request</span>
        <div className="flex items-center gap-1">
          <select
            aria-label="Pull request state filter"
            value={stateFilter}
            onChange={(e) => onFilterChange(e.target.value as "open" | "closed" | "all")}
            className="dd-input rounded px-1.5 py-0.5 text-[11px]"
          >
            <option value="open">Open</option>
            <option value="closed">Closed</option>
            <option value="all">All</option>
          </select>
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            title="Refresh pull requests"
            className="dd-btn-secondary rounded p-1 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {error && <div className="text-[11px] text-red-400">{error}</div>}

      <select
        aria-label="Select pull request"
        value={selected ? String(selected.number) : ""}
        onChange={(e) => {
          const num = Number(e.target.value);
          if (Number.isInteger(num) && num > 0) {
            onSelect(num);
          }
        }}
        disabled={loading}
        className="dd-input w-full rounded px-2 py-1.5 text-xs"
      >
        <option value="">
          {loading
            ? "Loading pull requests..."
            : pullRequests.length === 0
              ? `No ${stateFilter} pull requests found`
              : "Select a pull request..."}
        </option>
        {pullRequests.map((pr) => (
          <option key={pr.number} value={pr.number}>
            #{pr.number} — {pr.title}
          </option>
        ))}
      </select>

      {selected && (
        <div className="rounded border border-current/15 p-2 text-[11px]">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-1 font-medium">
              <GitPullRequest className="h-3.5 w-3.5 shrink-0 text-sky-400" />
              <span>
                #{selected.number} {selected.draft ? "(Draft)" : ""}
              </span>
            </div>
            {selected.html_url && (
              <button
                type="button"
                onClick={() => onOpenExternal(selected.html_url!)}
                className="inline-flex items-center gap-1 text-[10px] text-sky-400 hover:underline"
              >
                <span>Open on GitHub</span>
                <ExternalLink className="h-2.5 w-2.5" />
              </button>
            )}
          </div>
          <div className="mt-1 truncate opacity-85" title={selected.title}>
            {selected.title}
          </div>
          <div className="mt-1 text-[10px] opacity-70">
            {selected.head_ref} → {selected.base_ref}
            {selected.author_login ? ` • @${selected.author_login}` : ""}
          </div>
          {typeof selected.changed_files_count === "number" && (
            <div className="mt-1 flex gap-2 text-[10px] opacity-80">
              <span>{selected.changed_files_count} files</span>
              {typeof selected.additions === "number" && (
                <span className="text-emerald-400">+{selected.additions}</span>
              )}
              {typeof selected.deletions === "number" && (
                <span className="text-red-400">-{selected.deletions}</span>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
