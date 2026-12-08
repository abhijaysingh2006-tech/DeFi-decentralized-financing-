import { ArrowLeft, BookOpen } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { GLOSSARY_LIST } from "../content/glossary";

export function LearnPage() {
  const [filter, setFilter] = useState("");
  const items = GLOSSARY_LIST.filter(
    (g) =>
      g.term.toLowerCase().includes(filter.toLowerCase()) ||
      g.short.toLowerCase().includes(filter.toLowerCase()),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Overview
          </Link>
          <h1 className="mt-1 flex items-center gap-2 text-2xl font-bold">
            <BookOpen className="h-6 w-6 text-indigo-600" /> DeFi Risk Glossary
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
            Plain-English explanations for every risk metric used in the dashboard.
          </p>
        </div>

        <input
          type="search"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Filter terms..."
          aria-label="Filter glossary terms"
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {items.map((item) => (
          <article
            key={item.id}
            id={item.id}
            className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm target:ring-2 target:ring-indigo-500 dark:border-slate-800 dark:bg-slate-900"
          >
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">{item.term}</h2>
            <p className="mt-1.5 text-sm font-medium text-slate-800 dark:text-slate-200">{item.short}</p>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">{item.detail}</p>
            <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-800/70 dark:text-slate-300">
              <strong>Example:</strong> {item.example}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
