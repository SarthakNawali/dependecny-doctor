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
  return isAnalyzing ? (
    <button className="action dd-btn-secondary" onClick={onCancel}>
      <Square size={14} />
      Cancel analysis
    </button>
  ) : (
    <button className="action dd-btn-primary" disabled={disabled} onClick={onAnalyze}>
      <Play size={15} />
      {label}
    </button>
  );
}
