import { AlertCircle, Loader2, RotateCcw } from "lucide-react";

export function LoadingState({ message }: { message?: string }) {
  return (
    <div className="notice" role="status">
      <Loader2 size={16} className="animate-spin" />
      {message || "Analyzing dependencies…"}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="notice negative">
      <AlertCircle size={16} />
      <div>
        <p>{message}</p>
        {onRetry && (
          <button onClick={onRetry} className="text-action">
            <RotateCcw size={14} />
            Retry
          </button>
        )}
      </div>
    </div>
  );
}
