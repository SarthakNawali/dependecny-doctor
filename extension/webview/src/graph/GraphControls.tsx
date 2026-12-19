import { RotateCcw, Search } from "lucide-react";
import { GraphLayoutMode } from "../types";

export type ImpactFilter = "all" | "affected" | "changed" | "direct" | "indirect";

interface GraphControlsProps {
  search: string;
  onSearchChange: (val: string) => void;
  filter: ImpactFilter;
  onFilterChange: (val: ImpactFilter) => void;
  showUnaffected: boolean;
  onToggleUnaffected: (val: boolean) => void;
  layout: GraphLayoutMode;
  onLayoutChange: (val: GraphLayoutMode) => void;
  visibleCount: number;
  totalCount: number;
  visibleEdgeCount: number;
  totalEdgeCount: number;
  onReset: () => void;
}

export function GraphControls({
  search,
  onSearchChange,
  filter,
  onFilterChange,
  showUnaffected,
  onToggleUnaffected,
  layout,
  onLayoutChange,
  visibleCount,
  totalCount,
  visibleEdgeCount,
  totalEdgeCount,
  onReset,
}: GraphControlsProps) {
  return (
    <div className="dd-card flex flex-wrap items-center gap-2 rounded-md p-2 text-xs">
      <div className="relative min-w-[180px] flex-1">
        <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 opacity-60" />
        <input
          type="text"
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Filter nodes by path..."
          aria-label="Filter graph nodes"
          className="dd-input w-full rounded py-1 pl-7 pr-2 text-xs"
        />
      </div>

      <select
        value={filter}
        onChange={(e) => onFilterChange(e.target.value as ImpactFilter)}
        aria-label="Filter by impact"
        className="dd-input rounded px-2 py-1 text-xs"
      >
        <option value="all">All Roles</option>
        <option value="affected">Changed + Impacted</option>
        <option value="changed">Changed Only</option>
        <option value="direct">Direct Impact</option>
        <option value="indirect">Indirect Impact</option>
      </select>

      <label className="flex cursor-pointer items-center gap-1.5 px-1">
        <input
          type="checkbox"
          checked={showUnaffected}
          onChange={(e) => onToggleUnaffected(e.target.checked)}
        />
        <span>Show unaffected</span>
      </label>

      <select
        value={layout}
        onChange={(e) => onLayoutChange(e.target.value as GraphLayoutMode)}
        aria-label="Graph layout mode"
        className="dd-input rounded px-2 py-1 text-xs"
      >
        <option value="hierarchical">Hierarchical (Dagre)</option>
        <option value="radial">Radial Rings</option>
      </select>

      <button
        type="button"
        onClick={onReset}
        className="dd-btn-secondary flex items-center gap-1 rounded px-2 py-1 text-xs"
      >
        <RotateCcw className="h-3 w-3" />
        Reset
      </button>

      <span className="ml-auto text-[11px] opacity-75">
        Showing {visibleCount} of {totalCount} files • {visibleEdgeCount} of {totalEdgeCount} edges
      </span>
    </div>
  );
}
