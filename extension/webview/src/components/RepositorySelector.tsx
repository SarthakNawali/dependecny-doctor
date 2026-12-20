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
    <div className="field">
      <div className="field-label">
        <label htmlFor="repository">Repository</label>
        <button
          onClick={onRefresh}
          disabled={loading}
          title="Refresh repositories"
          aria-label="Refresh repositories"
          className="icon-action"
        >
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
        </button>
      </div>
      {(repositories.length > 6 || query) && (
        <label className="search">
          <Search size={15} />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Find a repository…"
            aria-label="Search repositories"
            className="dd-input"
          />
        </label>
      )}
      {error && (
        <p role="alert" className="negative">
          {error}
        </p>
      )}
      <select
        id="repository"
        aria-label="Select GitHub repository"
        value={filtered.some((repo) => repo.id === selected?.id) ? selected?.full_name : ""}
        onChange={(e) => {
          if (e.target.value) {
            onSelect(e.target.value);
            setQuery("");
          }
        }}
        disabled={loading || !filtered.length}
        className="dd-input"
      >
        <option value="" disabled>
          {loading
            ? "Loading repositories…"
            : !filtered.length
              ? "No matching repositories"
              : "Choose a repository"}
        </option>
        {filtered.map((repo) => (
          <option key={repo.id} value={repo.full_name}>
            {repo.full_name}
            {repo.private && " (private)"}
          </option>
        ))}
      </select>
      {selected && !query && (
        <p className="repo-info muted">
          {selected.private && <Lock size={13} />}Default branch · {selected.default_branch}
        </p>
      )}
    </div>
  );
}
