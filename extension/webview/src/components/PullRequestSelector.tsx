import { ExternalLink, RefreshCw } from "lucide-react";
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
    <div className="field">
      <div className="field-label">
        <label htmlFor="pull-request" className="flex-1">
          Pull request
        </label>
        <select
          aria-label="Pull request state filter"
          value={stateFilter}
          onChange={(e) => onFilterChange(e.target.value as PullRequestSelectorProps["stateFilter"])}
          className="dd-input compact-select"
        >
          <option value="open">Open</option>
          <option value="closed">Closed</option>
          <option value="all">All</option>
        </select>
        <button
          onClick={onRefresh}
          disabled={loading}
          className="icon-action"
          title="Refresh pull requests"
          aria-label="Refresh pull requests"
        >
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
        </button>
      </div>
      {error && (
        <p role="alert" className="negative">
          {error}
        </p>
      )}
      <select
        id="pull-request"
        aria-label="Select pull request"
        value={selected?.number ?? ""}
        onChange={(e) => onSelect(Number(e.target.value))}
        disabled={loading || !pullRequests.length}
        className="dd-input"
      >
        <option disabled value="">
          {loading
            ? "Loading pull requests…"
            : !pullRequests.length
              ? "No matching pull requests"
              : "Choose a pull request"}
        </option>
        {pullRequests.map((pr) => (
          <option key={pr.number} value={pr.number}>
            #{pr.number} {pr.title}
          </option>
        ))}
      </select>
      {selected && (
        <>
          <p>
            {selected.draft && "Draft · "}
            {selected.title}
          </p>
          <p className="muted">
            {selected.head_ref} → {selected.base_ref}
            {selected.author_login && ` · @${selected.author_login}`}
          </p>
          <div className="repo-info">
            {typeof selected.changed_files_count === "number" && (
              <span>{selected.changed_files_count} files</span>
            )}
            {typeof selected.additions === "number" && (
              <span className="positive">+{selected.additions}</span>
            )}
            {typeof selected.deletions === "number" && (
              <span className="negative">−{selected.deletions}</span>
            )}
            {selected.html_url && (
              <button className="text-action" onClick={() => onOpenExternal(selected.html_url!)}>
                Open on GitHub <ExternalLink size={14} />
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
