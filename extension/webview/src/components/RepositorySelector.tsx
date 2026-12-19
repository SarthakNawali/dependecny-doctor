import { useMemo, useState } from "react";
import { Lock, RefreshCw, Search } from "lucide-react";
import { RepositoryInfo } from "../types";

interface RepositorySelectorProps {
  repositories: RepositoryInfo[];
  selected?: RepositoryInfo;
  loading: boolean;
  error?: string;
  onRefresh: () => void;
  onSelect: (fullName: string) => void;
}

export function RepositorySelector({
  repositories,
  selected,
  loading,
  error,
  onRefresh,
  onSelect,
}: RepositorySelectorProps) {
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) {
      return repositories;
    }
    return repositories.filter((repo) => repo.full_name.toLowerCase().includes(q));
  }, [repositories, query]);

  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-2.5 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold">Repository</span>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          title="Refresh authorized repositories"
          className="dd-btn-secondary rounded p-1 disabled:opacity-50"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute left-2 top-2 h-3 w-3 opacity-60" />
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search repositories..."
          aria-label="Search repositories"
          className="dd-input w-full rounded py-1 pl-6 pr-2 text-xs"
        />
      </div>

      {error && <div className="text-[11px] text-red-400">{error}</div>}

      <select
        aria-label="Select GitHub repository"
        value={selected?.full_name ?? ""}
        onChange={(e) => {
          if (e.target.value) {
            onSelect(e.target.value);
          }
        }}
        disabled={loading}
        className="dd-input w-full rounded px-2 py-1.5 text-xs"
      >
        <option value="">
          {loading
            ? "Loading repositories..."
            : filtered.length === 0
              ? "No authorized repositories found"
              : "Select a repository..."}
        </option>
        {filtered.map((repo) => (
          <option key={repo.id} value={repo.full_name}>
            {repo.full_name} {repo.private ? "(Private)" : "(Public)"}
          </option>
        ))}
      </select>

      {selected && (
        <div className="flex items-center gap-1.5 text-[11px] opacity-75">
          {selected.private && <Lock className="h-3 w-3 shrink-0" />}
          <span className="truncate">Default branch: {selected.default_branch}</span>
        </div>
      )}
    </div>
  );
}
