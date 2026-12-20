import { AlertOctagon, AlertTriangle, CheckCircle2 } from "lucide-react";
import { RiskLevel } from "../types";

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  const Icon = { high: AlertOctagon, medium: AlertTriangle, low: CheckCircle2 }[risk];
  return (
    <span className={`risk risk-${risk}`}>
      <Icon size={15} />
      {{ high: "High Risk", medium: "Medium Risk", low: "Low Risk" }[risk]}
    </span>
  );
}
