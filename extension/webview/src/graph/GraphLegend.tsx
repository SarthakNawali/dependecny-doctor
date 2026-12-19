export function GraphLegend() {
  const items = [
    { label: "Modified", dot: "bg-red-500" },
    { label: "Added", dot: "bg-sky-500" },
    { label: "Deleted", dot: "bg-red-400 border border-dashed border-red-200" },
    { label: "Renamed", dot: "bg-purple-500" },
    { label: "Direct Impact", dot: "bg-orange-500" },
    { label: "Indirect Impact", dot: "bg-amber-400" },
    { label: "Unaffected", dot: "bg-slate-500" },
  ];

  return (
    <div className="flex flex-wrap items-center gap-3 text-[11px] opacity-85">
      {items.map((item) => (
        <span key={item.label} className="flex items-center gap-1.5">
          <span className={`inline-block h-2.5 w-2.5 rounded-full ${item.dot}`} />
          <span>{item.label}</span>
        </span>
      ))}
      <span className="ml-auto opacity-70">Edges: importer → dependency</span>
    </div>
  );
}
