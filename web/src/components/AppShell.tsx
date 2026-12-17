import { useQueryClient } from "@tanstack/react-query";
import { Compass, FileUser, Flame, Keyboard, Loader2, MapPin, Settings } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { queryKeys, useHealth, useScoringQueue } from "../api/queries";
import { OfflineBanner } from "./OfflineBanner";
import { ScoutWingMark } from "./ScoutWingMark";
import { ShortcutsModal } from "./ShortcutsModal";

interface AppShellProps {
  children: ReactNode;
}

const NAV_ITEMS = [
  { to: "/", label: "Flare Feed", icon: Flame },
  { to: "/expeditions", label: "Expeditions", icon: Compass },
  { to: "/territories", label: "Territories", icon: MapPin },
  { to: "/dossier", label: "Dossier", icon: FileUser },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: AppShellProps) {
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const health = useHealth();
  const scoringQueue = useScoringQueue();
  const qc = useQueryClient();
  const prevCompletedRef = useRef<number | null>(null);

  useEffect(() => {
    const completed = scoringQueue.data?.completed_in_run;
    if (typeof completed !== "number") return;
    if (prevCompletedRef.current !== null && completed > prevCompletedRef.current) {
      void qc.invalidateQueries({ queryKey: queryKeys.jobsRoot });
      void qc.invalidateQueries({ queryKey: ["jobDetail"] });
      void qc.invalidateQueries({ queryKey: ["expeditions"] });
    }
    prevCompletedRef.current = completed;
  }, [scoringQueue.data?.completed_in_run, qc]);

  const queueData = scoringQueue.data;
  const showQueuePill =
    queueData !== undefined &&
    (queueData.status === "running" ||
      queueData.status === "cooling_down" ||
      queueData.queued_count > 0 ||
      queueData.in_flight_count > 0 ||
      queueData.paused);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.key === "?") {
        event.preventDefault();
        setShortcutsOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <div className="flex min-h-screen flex-col bg-[#090d16] text-slate-100 lg:flex-row">
      {/* Desktop Left Navigation Rail */}
      <aside className="hidden w-56 shrink-0 flex-col border-r border-slate-800/90 bg-[#0c1220] lg:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-800/80 px-4 py-4">
          <ScoutWingMark className="h-7 w-7 shrink-0" />
          <div>
            <div className="text-sm font-semibold tracking-tight text-slate-100">
              Outwall
            </div>
            <div className="text-[11px] font-medium tracking-wide text-slate-400">
              Scout HQ
            </div>
          </div>
        </div>

        <nav
          aria-label="Primary navigation"
          className="flex flex-1 flex-col gap-1 p-3"
        >
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "bg-slate-800/90 text-slate-50 ring-1 ring-inset ring-slate-700/80"
                    : "text-slate-400 hover:bg-slate-800/50 hover:text-slate-200"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="space-y-2 border-t border-slate-800/80 p-3">
          {showQueuePill && queueData && (
            <NavLink
              to="/expeditions"
              className="flex items-center justify-between rounded-lg border border-emerald-500/30 bg-emerald-950/30 px-3 py-2 text-[11px] font-medium text-emerald-200 transition hover:border-emerald-500/50"
            >
              <span className="flex items-center gap-1.5">
                {queueData.status === "running" && (
                  <Loader2 className="h-3 w-3 animate-spin text-emerald-400" />
                )}
                <span>
                  {queueData.paused
                    ? "Queue Paused"
                    : queueData.status === "cooling_down"
                      ? "Cooling Down"
                      : "Scoring Active"}
                </span>
              </span>
              <span className="font-mono-tabular text-emerald-300">
                {queueData.queued_count + queueData.in_flight_count} left
              </span>
            </NavLink>
          )}

          <button
            type="button"
            onClick={() => setShortcutsOpen(true)}
            className="flex w-full items-center justify-between rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-300 transition hover:border-slate-700 hover:text-slate-100"
          >
            <span className="flex items-center gap-2">
              <Keyboard className="h-3.5 w-3.5 text-slate-400" />
              Shortcuts
            </span>
            <kbd className="font-mono-tabular rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-[10px]">
              ?
            </kbd>
          </button>

          <div className="flex items-center justify-between px-1 text-[11px] text-slate-400">
            <span className="flex items-center gap-1.5">
              <span
                className={`h-2 w-2 rounded-full ${
                  health.isError
                    ? "bg-amber-400"
                    : health.isSuccess
                      ? "bg-emerald-400"
                      : "bg-slate-500"
                }`}
              />
              {health.isError
                ? "API Offline"
                : health.isSuccess
                  ? "API Connected"
                  : "Connecting..."}
            </span>
            {health.data?.default_user_id && (
              <span className="font-mono-tabular truncate text-slate-500">
                {health.data.default_user_id}
              </span>
            )}
          </div>
        </div>
      </aside>

      {/* Mobile Header */}
      <header className="flex items-center justify-between border-b border-slate-800/90 bg-[#0c1220] px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2">
          <ScoutWingMark className="h-6 w-6" />
          <span className="text-sm font-semibold tracking-tight text-slate-100">
            Outwall
          </span>
          <span className="text-xs text-slate-400">Scout HQ</span>
        </div>
        <button
          type="button"
          onClick={() => setShortcutsOpen(true)}
          aria-label="Open keyboard shortcuts"
          className="rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-xs text-slate-300"
        >
          ?
        </button>
      </header>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col pb-16 lg:pb-0">
        <OfflineBanner
          apiError={health.isError}
          onRetry={() => void health.refetch()}
        />
        <main className="flex-1 min-h-0">{children}</main>
      </div>

      {/* Mobile Bottom Navigation Bar */}
      <nav
        aria-label="Mobile navigation"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-slate-800 bg-[#0c1220]/95 backdrop-blur-md pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            className={({ isActive }) =>
              `flex flex-col items-center justify-center gap-1 py-2.5 text-[11px] font-medium transition ${
                isActive ? "text-emerald-400" : "text-slate-400 hover:text-slate-200"
              }`
            }
          >
            <Icon className="h-4 w-4" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <ShortcutsModal
        open={shortcutsOpen}
        onClose={() => setShortcutsOpen(false)}
      />
    </div>
  );
}
