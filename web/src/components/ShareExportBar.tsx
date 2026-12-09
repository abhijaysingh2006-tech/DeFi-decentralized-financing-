import { Check, Download, Link2, Printer } from "lucide-react";
import { useState, type RefObject } from "react";
import { useDataMode } from "../hooks/useDataMode";

interface ShareExportBarProps {
  chartRef?: RefObject<HTMLDivElement>;
  filename?: string;
}

export function ShareExportBar({ chartRef, filename = "defi-risk-chart.png" }: ShareExportBarProps) {
  const { dataMode } = useDataMode();
  const [copied, setCopied] = useState(false);

  const copyLink = async () => {
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("mode", dataMode);
      await navigator.clipboard.writeText(url.toString());
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors in headless environments
    }
  };

  const downloadPng = () => {
    const container = chartRef?.current ?? document.body;
    const svg = container.querySelector("svg");
    if (!svg) {
      window.print();
      return;
    }
    const xml = new XMLSerializer().serializeToString(svg);
    const svgBlob = new Blob([xml], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(svgBlob);
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = svg.clientWidth || 800;
      canvas.height = svg.clientHeight || 400;
      const ctx = canvas.getContext("2d");
      if (ctx) {
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0);
        const pngUrl = canvas.toDataURL("image/png");
        const a = document.createElement("a");
        a.href = pngUrl;
        a.download = `${dataMode}-${filename}`;
        a.click();
      }
      URL.revokeObjectURL(url);
    };
    img.src = url;
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={() => void copyLink()}
        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
      >
        {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Link2 className="h-3.5 w-3.5" />}
        {copied ? "Copied!" : "Copy link"}
      </button>
      <button
        type="button"
        onClick={downloadPng}
        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
      >
        <Download className="h-3.5 w-3.5" /> Download PNG
      </button>
      <button
        type="button"
        onClick={() => window.print()}
        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
      >
        <Printer className="h-3.5 w-3.5" /> PDF
      </button>
    </div>
  );
}
