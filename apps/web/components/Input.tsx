import type { InputHTMLAttributes } from "react";

type InputProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  error?: string;
};

export function Input({
  label,
  error,
  id,
  className = "",
  ...props
}: InputProps) {
  const inputId = id ?? props.name;
  const errorId = error && inputId ? `${inputId}-error` : undefined;
  return (
    <div className="grid gap-1.5">
      <label className="font-medium text-slate-900" htmlFor={inputId}>
        {label}
      </label>
      <input
        id={inputId}
        aria-invalid={Boolean(error)}
        aria-describedby={errorId}
        className={`min-h-11 rounded-md border border-slate-600 bg-white px-3 text-slate-950 placeholder:text-slate-600 ${className}`}
        {...props}
      />
      {error && (
        <p
          id={errorId}
          className="text-sm font-medium text-red-800"
          role="alert"
        >
          {error}
        </p>
      )}
    </div>
  );
}
