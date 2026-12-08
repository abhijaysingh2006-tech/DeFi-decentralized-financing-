import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { GLOSSARY } from "../content/glossary";

interface TermProps {
  id: keyof typeof GLOSSARY | string;
  children?: ReactNode;
}

export function Term({ id, children }: TermProps) {
  const entry = GLOSSARY[id];
  const [open, setOpen] = useState(false);

  if (!entry) {
    return <>{children ?? id}</>;
  }

  return (
    <span
      className="relative inline-block"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        className="inline border-b border-dotted border-indigo-500 text-inherit hover:text-indigo-600 focus:outline-none dark:border-indigo-400 dark:hover:text-indigo-300"
        aria-label={`Definition of ${entry.term}`}
      >
        {children ?? entry.term}
      </button>

      {open && (
        <span
          role="tooltip"
          className="absolute left-0 top-full z-50 mt-1.5 block w-72 rounded-xl border border-slate-200 bg-white p-3 text-left text-xs font-normal normal-case leading-relaxed text-slate-700 shadow-xl dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
        >
          <span className="block font-bold text-slate-900 dark:text-white">{entry.term}</span>
          <span className="mt-1 block">{entry.short}</span>
          <Link
            to={`/learn#${entry.id}`}
            onClick={(e) => e.stopPropagation()}
            className="mt-1.5 inline-block font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
          >
            Learn more →
          </Link>
        </span>
      )}
    </span>
  );
}
