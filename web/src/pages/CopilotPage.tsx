import { MessageSquare } from "lucide-react";
import { CopilotChat } from "../components/CopilotChat";

export function CopilotPage() {
  return (
    <div className="mx-auto flex h-[calc(100vh-12rem)] max-w-4xl flex-col rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
        <div className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
          <MessageSquare className="h-5 w-5 text-indigo-600" />
          <h1>Risk Copilot</h1>
        </div>
        <span className="text-xs text-slate-500">Grounded in live risk engine tools</span>
      </div>
      <div className="flex-1 overflow-hidden">
        <CopilotChat />
      </div>
    </div>
  );
}
