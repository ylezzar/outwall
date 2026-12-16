import { useEffect, useState } from "react";
import { RefreshCw, WifiOff } from "lucide-react";

interface OfflineBannerProps {
  apiError?: boolean;
  onRetry?: () => void;
}

export function OfflineBanner({ apiError = false, onRetry }: OfflineBannerProps) {
  const [browserOffline, setBrowserOffline] = useState(
    typeof navigator !== "undefined" ? !navigator.onLine : false,
  );

  useEffect(() => {
    const goOffline = () => setBrowserOffline(true);
    const goOnline = () => setBrowserOffline(false);
    window.addEventListener("offline", goOffline);
    window.addEventListener("online", goOnline);
    return () => {
      window.removeEventListener("offline", goOffline);
      window.removeEventListener("online", goOnline);
    };
  }, []);

  if (!browserOffline && !apiError) {
    return null;
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center justify-between gap-3 border-b border-amber-500/30 bg-amber-950/50 px-4 py-2 text-xs text-amber-200"
    >
      <div className="flex items-center gap-2">
        <WifiOff className="h-4 w-4 shrink-0 text-amber-400" />
        <span>
          {browserOffline
            ? "You are offline. The Scout HQ shell is loaded, but live API queries and triage actions require connectivity."
            : "Backend API unreachable. Verify the Outwall API server is running and retry."}
        </span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 font-medium text-amber-100 transition hover:bg-amber-500/25"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      )}
    </div>
  );
}
