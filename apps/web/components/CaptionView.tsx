"use client";

import { useEffect, useRef, useState } from "react";
import type { components } from "@classbridge/shared-types";

type CaptionFinal = components["schemas"]["CaptionFinalEvent"];

export function CaptionView({
  finals,
  partial,
}: {
  finals: CaptionFinal[];
  partial: string;
}) {
  const [paused, setPaused] = useState(false);
  const [size, setSize] = useState("text-2xl");
  const [theme, setTheme] = useState<"light" | "dark" | "contrast">("contrast");
  const [lineLimit, setLineLimit] = useState(3);
  const liveRegion = useRef<HTMLParagraphElement>(null);
  const liveEnd = useRef<HTMLDivElement>(null);
  const [announcement, setAnnouncement] = useState("");
  const themeClass = {
    light: "bg-white text-slate-950",
    dark: "bg-slate-950 text-white",
    contrast: "bg-black text-white",
  }[theme];

  useEffect(() => {
    const latest = finals.at(-1);
    if (!latest) return;
    setAnnouncement(latest.text);
    if (!paused) liveEnd.current?.scrollIntoView({ block: "end" });
  }, [finals, paused]);

  return (
    <section aria-label="Live captions" className="grid gap-3">
      <div className="flex flex-wrap gap-3">
        <label className="grid gap-1 text-sm font-medium">
          Caption size
          <select
            aria-label="Caption size"
            className="min-h-11 rounded border border-slate-600 bg-white px-2 text-slate-950"
            value={size}
            onChange={(event) => setSize(event.target.value)}
          >
            <option value="text-xl">Small</option>
            <option value="text-2xl">Medium</option>
            <option value="text-3xl">Large</option>
            <option value="text-4xl">Extra large</option>
          </select>
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Caption theme
          <select
            aria-label="Caption theme"
            className="min-h-11 rounded border border-slate-600 bg-white px-2 text-slate-950"
            value={theme}
            onChange={(event) =>
              setTheme(event.target.value as "light" | "dark" | "contrast")
            }
          >
            <option value="contrast">High contrast</option>
            <option value="dark">Dark</option>
            <option value="light">Light</option>
          </select>
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Visible lines
          <select
            aria-label="Visible caption lines"
            className="min-h-11 rounded border border-slate-600 bg-white px-2 text-slate-950"
            value={lineLimit}
            onChange={(event) => setLineLimit(Number(event.target.value))}
          >
            <option value={2}>2 lines</option>
            <option value={3}>3 lines</option>
            <option value={5}>5 lines</option>
            <option value={10}>10 lines</option>
          </select>
        </label>
      </div>
      <div
        className={`rounded-lg border-2 border-slate-700 p-5 ${themeClass} ${size}`}
        aria-label="Caption transcript"
      >
        <div
          className="overflow-y-auto"
          style={{ maxHeight: `${lineLimit * 3.2}em` }}
          aria-live="off"
        >
          {finals.map((final) => (
            <p className="mb-3 leading-snug" key={final.seq}>
              {final.text}
            </p>
          ))}
          {partial && (
            <p className="leading-snug opacity-70" aria-label="Interim caption">
              {partial}
            </p>
          )}
          <div ref={liveEnd} />
        </div>
      </div>
      <p
        className="sr-only"
        aria-live="polite"
        aria-atomic="true"
        ref={liveRegion}
      >
        {announcement}
      </p>
      <div className="flex gap-3">
        <button
          className="min-h-11 rounded-md border border-slate-700 px-4 py-2 font-semibold text-slate-950 hover:bg-slate-100"
          type="button"
          onClick={() => setPaused((value) => !value)}
          aria-pressed={paused}
        >
          {paused ? "Resume auto-scroll" : "Pause and scroll back"}
        </button>
        {paused && (
          <button
            className="min-h-11 rounded-md bg-sky-800 px-4 py-2 font-semibold text-white hover:bg-sky-900"
            type="button"
            onClick={() => {
              setPaused(false);
              liveEnd.current?.scrollIntoView({ block: "end" });
            }}
          >
            Jump to live
          </button>
        )}
      </div>
    </section>
  );
}
