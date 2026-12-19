import { Play, Square } from "lucide-react";

interface AnalyzeButtonProps {
  label: string;
  disabled?: boolean;
  isAnalyzing: boolean;
  onAnalyze: () => void;
  onCancel: () => void;
}

export function AnalyzeButton({
  label,
  disabled,
  isAnalyzing,
  onAnalyze,
  onCancel,
}: AnalyzeButtonProps) {
  if (isAnalyzing) {
    return (
      <button
        type="button"
        onClick={onCancel}
        className="flex w-full items-center justify-center gap-1.5 rounded border border-red-500/60 bg-red-500/20 px-3 py-2 text-xs font-semibold text-red-300 hover:bg-red-500/30"
      >
        <Square className="h-3.5 w-3.5" />
        <span>Cancel Analysis</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onAnalyze}
      className="dd-btn-primary flex w-full items-center justify-center gap-1.5 rounded px-3 py-2 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50"
    >
      <Play className="h-3.5 w-3.5" />
      <span>{label}</span>
    </button>
  );
}
