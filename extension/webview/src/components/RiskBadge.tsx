import { AlertOctagon, AlertTriangle, CheckCircle2 } from "lucide-react";
import { RiskLevel } from "../types";

interface RiskBadgeProps {
  risk: RiskLevel;
}

export function RiskBadge({ risk }: RiskBadgeProps) {
  const styles: Record<RiskLevel, { classes: string; label: string }> = {
    high: {
      classes: "border-red-500/50 bg-red-500/15 text-red-400",
      label: "High Risk",
    },
    medium: {
      classes: "border-amber-500/50 bg-amber-500/15 text-amber-300",
      label: "Medium Risk",
    },
    low: {
      classes: "border-emerald-500/50 bg-emerald-500/15 text-emerald-400",
      label: "Low Risk",
    },
  };

  const current = styles[risk];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold ${current.classes}`}
      title="Predicted potential impact based on static dependency analysis"
    >
      {risk === "high" ? (
        <AlertOctagon className="h-3.5 w-3.5" />
      ) : risk === "medium" ? (
        <AlertTriangle className="h-3.5 w-3.5" />
      ) : (
        <CheckCircle2 className="h-3.5 w-3.5" />
      )}
      {current.label}
    </span>
  );
}
