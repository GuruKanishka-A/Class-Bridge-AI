import type { ReactNode } from "react";

export function Alert({
  children,
  variant = "error",
}: {
  children: ReactNode;
  variant?: "error" | "info";
}) {
  const styles =
    variant === "error"
      ? "border-red-800 bg-red-50 text-red-950"
      : "border-sky-800 bg-sky-50 text-sky-950";
  return (
    <div className={`rounded-md border p-3 ${styles}`} role="alert">
      {children}
    </div>
  );
}
