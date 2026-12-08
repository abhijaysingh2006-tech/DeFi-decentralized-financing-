import { MessageSquare, Maximize2, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { CopilotChat } from "./CopilotChat";

export function CopilotDrawer({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT");

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        onOpenChange(true);
        setTimeout(() => inputRef.current?.focus(), 50);
      } else if (e.key === "/" && !inInput) {
        e.preventDefault();
        onOpenChange(true);
        setTimeout(() => inputRef.current?.focus(), 50);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onOpenChange]);

  return (
    <>
      {!open && (
        <button
          type="button"
          onClick={() => {
            onOpenChange(true);
            setTimeout(() => inputRef.current?.focus(), 50);
          }}
          className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full bg-indigo-600 px-4 py-3 text-sm font-semibold text-white shadow-lg transition hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-400"
          aria-label="Ask Copilot"
        >
          <MessageSquare className="h-4 w-4" />
          <span>Ask Copilot</span>
          <kbd className="hidden rounded bg-indigo-700 px-1.5 py-0.5 text-[10px] sm:inline">/</kbd>
        </button>
      )}

      {open && (
        <div
          className="fixed inset-x-0 bottom-0 z-50 flex max-h-[85vh] flex-col rounded-t-2xl border border-slate-200 bg-white shadow-2xl sm:inset-x-auto sm:bottom-5 sm:right-5 sm:h-[600px] sm:w-[420px] sm:rounded-2xl dark:border-slate-800 dark:bg-slate-900"
          role="dialog"
          aria-label="Risk Copilot Chat"
        >
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
            <div className="flex items-center gap-2 font-bold">
              <MessageSquare className="h-4 w-4 text-indigo-600" />
              <span>Risk Copilot</span>
            </div>
            <div className="flex items-center gap-1">
              <Link
                to="/copilot"
                onClick={() => onOpenChange(false)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
                title="Open full-page Copilot"
                aria-label="Open full-page Copilot"
              >
                <Maximize2 className="h-4 w-4" />
              </Link>
              <button
                type="button"
                onClick={() => onOpenChange(false)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
                aria-label="Close Copilot"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
          <div className="flex-1 overflow-hidden">
            <CopilotChat inputRef={inputRef} compact />
          </div>
        </div>
      )}
    </>
  );
}
