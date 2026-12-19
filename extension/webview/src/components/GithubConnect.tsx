import { Github, LogOut, Settings2 } from "lucide-react";
import { AuthState, BackendConnectionState } from "../types";

interface GithubConnectProps {
  auth: AuthState;
  cloudState: BackendConnectionState;
  cloudUrl: string;
  cloudDetail?: string;
  onConnect: () => void;
  onDisconnect: () => void;
  onOpenSetup: () => void;
}

export function GithubConnect({
  auth,
  cloudState,
  cloudUrl,
  cloudDetail,
  onConnect,
  onDisconnect,
  onOpenSetup,
}: GithubConnectProps) {
  const cloudConnected = cloudState === "connected";
  const cloudChecking = cloudState === "connecting" || cloudState === "disconnected";

  if (auth.status === "authenticated" && auth.user) {
    return (
      <div className="dd-card flex items-center justify-between gap-2 rounded-md p-2.5 text-xs">
        <div className="flex min-w-0 items-center gap-2">
          <Github className="h-4 w-4 shrink-0 text-emerald-400" />
          <div className="min-w-0">
            <div className="truncate font-semibold">@{auth.user.login}</div>
            <div className="text-[10px] opacity-70">Connected via GitHub OAuth</div>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={onOpenSetup}
            title="Manage GitHub App repository installations"
            className="dd-btn-secondary rounded p-1.5"
          >
            <Settings2 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onDisconnect}
            title="Disconnect GitHub"
            className="dd-btn-secondary rounded p-1.5"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-3 text-xs">
      <div className="flex items-center gap-2 font-medium">
        <Github className="h-4 w-4" />
        <span>GitHub Account</span>
      </div>
      <p className="text-[11px] opacity-75">
        Connect your GitHub account in the browser to browse authorized public and private repositories.
      </p>
      <button
        type="button"
        disabled={!cloudConnected || auth.status === "signing_in"}
        onClick={onConnect}
        className="dd-btn-primary rounded px-3 py-1.5 text-xs font-medium disabled:opacity-50"
      >
        {auth.status === "signing_in" ? "Waiting for Browser..." : "Connect GitHub"}
      </button>
      {cloudChecking && (
        <span className="text-[10px] text-amber-300">
          Checking cloud backend ({cloudUrl})...
        </span>
      )}
      {!cloudConnected && !cloudChecking && (
        <span className="text-[10px] text-amber-400">
          Start the cloud backend on port 8001 to connect GitHub.
          {cloudDetail ? ` (${cloudDetail})` : ""}
        </span>
      )}
    </div>
  );
}
