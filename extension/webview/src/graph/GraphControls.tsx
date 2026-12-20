import { Map, RotateCcw, Search } from "lucide-react";
import { GraphLayoutMode } from "../types";
import { Scope } from "./graphScope";

interface GraphControlsProps {
  search: string;
  onSearchChange: (val: string) => void;
  filter: Scope;
  onFilterChange: (val: Scope) => void;
  layout: GraphLayoutMode;
  onLayoutChange: (val: GraphLayoutMode) => void;
  hasSelection: boolean;
  map: boolean;
  onToggleMap: () => void;
  onReset: () => void;
}

export function GraphControls(props: GraphControlsProps) {
  return (
    <div className="graph-controls">
      <label className="search">
        <Search size={15} />
        <input
          type="search"
          value={props.search}
          onChange={(e) => props.onSearchChange(e.target.value)}
          placeholder="Find a file…"
          aria-label="Filter graph nodes"
          className="dd-input"
        />
      </label>
      <select
        value={props.filter}
        onChange={(e) => props.onFilterChange(e.target.value as Scope)}
        aria-label="Filter by impact"
        className="dd-input scope"
      >
        <option value="near" disabled={!props.hasSelection}>
          Connections
        </option>
        <option value="all">All files</option>
        <option value="paths">Impact paths</option>
        <option value="affected">Changes &amp; impact</option>
        <option value="changed">Changed files</option>
        <option value="direct">Direct impact</option>
        <option value="indirect">Indirect impact</option>
      </select>
      <select
        value={props.layout}
        onChange={(e) => props.onLayoutChange(e.target.value as GraphLayoutMode)}
        aria-label="Graph layout mode"
        className="dd-input"
      >
        <option value="hierarchical">Tree</option>
        <option value="radial">Radial</option>
      </select>
      <button
        className="icon-action"
        onClick={props.onToggleMap}
        aria-pressed={props.map}
        aria-label="Show minimap"
        title="Toggle minimap"
      >
        <Map size={16} />
      </button>
      <button
        className="icon-action"
        onClick={props.onReset}
        aria-label="Reset graph"
        title="Reset graph"
      >
        <RotateCcw size={16} />
      </button>
    </div>
  );
}
