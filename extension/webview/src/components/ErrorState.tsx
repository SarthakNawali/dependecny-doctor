import { AlertCircle, Loader2, RotateCcw } from "lucide-react";

export function LoadingState({ message }: { message?: string }) {
  return (
    <div className="dd-card flex items-center gap-2 rounded-md p-3 text-xs">
      <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
      <span>{message || "Running static dependency analysis..."}</span>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-md border border-red-500/50 bg-red-500/10 p-3 text-xs text-red-300">
      <div className="flex items-start gap-2">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
        <span className="flex-1">{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="dd-btn-secondary mt-2 inline-flex items-center gap-1 rounded px-2 py-1 text-[11px]"
        >
          <RotateCcw className="h-3 w-3" />
          <span>Retry</span>
        </button>
      )}
    </div>
  );
}
