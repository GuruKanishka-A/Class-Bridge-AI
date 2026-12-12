import type { HTMLAttributes, ReactNode } from "react";

export function Card({
  children,
  className = "",
  ...props
}: HTMLAttributes<HTMLElement> & { children: ReactNode }) {
  return (
    <section
      className={`w-full max-w-xl rounded-xl border border-slate-300 bg-white p-6 shadow-sm ${className}`}
      {...props}
    >
      {children}
    </section>
  );
}
