import { RefreshCw } from "lucide-react";
import { BackendHealthSnapshot, BackendServiceHealth } from "../types";

interface BackendStatusProps {
  health: BackendHealthSnapshot;
  onRefresh: () => void;
}

function describeHealthState(serviceHealth: BackendServiceHealth): {
  label: string;
  dotClass: string;
  title: string;
} {
  switch (serviceHealth.state) {
    case "connected":
      return {
        label: "Online",
        dotClass: "bg-emerald-400",
        title: `${serviceHealth.service ?? "Backend"} v${serviceHealth.version ?? "?"} (${serviceHealth.url})`,
      };
    case "connecting":
    case "disconnected":
      return {
        label: "Checking",
        dotClass: "bg-amber-400 animate-pulse",
        title: `Checking ${serviceHealth.url}/health...`,
      };
    case "error":
      return {
        label: "Error",
        dotClass: "bg-red-400",
        title: `${serviceHealth.url}: ${serviceHealth.detail ?? "Health check error"}`,
      };
    case "unavailable":
    default:
      return {
        label: "Offline",
        dotClass: "bg-red-400",
        title: `${serviceHealth.url}: ${serviceHealth.detail ?? "Service unreachable"}`,
      };
  }
}

function BackendPill({
  name,
  health,
}: {
  name: string;
  health: BackendServiceHealth;
}) {
  const info = describeHealthState(health);
  return (
    <span
      className="inline-flex items-center gap-1 rounded border border-current/15 px-1.5 py-0.5 text-[10px]"
      title={info.title}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${info.dotClass}`} />
      <span>{name}:</span>
      <span className="font-medium">{info.label}</span>
    </span>
  );
}

export function BackendStatus({ health, onRefresh }: BackendStatusProps) {
  const isChecking =
    health.local.state === "connecting" || health.cloud.state === "connecting";

  return (
    <div className="flex items-center gap-1.5" aria-label="Backend connection status">
      <BackendPill name="Local" health={health.local} />
      <BackendPill name="Cloud" health={health.cloud} />
      <button
        type="button"
        onClick={onRefresh}
        disabled={isChecking}
        title="Recheck backend health"
        aria-label="Recheck backend health"
        className="dd-btn-secondary rounded p-1 disabled:opacity-50"
      >
        <RefreshCw className={`h-3 w-3 ${isChecking ? "animate-spin" : ""}`} />
      </button>
    </div>
  );
}
