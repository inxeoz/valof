import { Children, cloneElement, forwardRef, isValidElement, useId, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../lib/cn";
import { errorInfo, validationMessages } from "../lib/errors";

const button = cva("btn", { variants: { variant: { default: "", primary: "primary", danger: "danger" } }, defaultVariants: { variant: "default" } });
export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof button>>(function Button({ className, variant, type = "button", ...props }, ref) {
  return <button ref={ref} type={type} className={cn(button({ variant }), className)} {...props} />;
});

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...props }, ref) {
  return <input ref={ref} className={cn(className)} {...props} />;
});
export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function Select({ className, ...props }, ref) {
  return <select ref={ref} className={cn(className)} {...props} />;
});
export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...props }, ref) {
  return <textarea ref={ref} className={cn(className)} {...props} />;
});

export function Field({ label, required, error, hint, children, full }: { label: string; required?: boolean; error?: string; hint?: string; children: ReactNode; full?: boolean }) {
  const id = useId();
  const descriptionId = `${id}-description`;
  const child = Children.only(children);
  const control = isValidElement<{ id?: string; "aria-describedby"?: string; "aria-invalid"?: boolean; "aria-required"?: boolean }>(child)
    ? cloneElement(child, { id, "aria-describedby": error || hint ? descriptionId : undefined, "aria-invalid": error ? true : undefined, "aria-required": required ? true : undefined })
    : child;
  return <div className={cn("field", full && "full")}><label htmlFor={id}>{label}{required && <span className="required" aria-hidden="true" />}</label>{control}{error ? <span id={descriptionId} className="field-error" role="alert">{error}</span> : hint ? <span id={descriptionId} className="muted small">{hint}</span> : null}</div>;
}

export function PageHead({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <div className="page-head"><div><h1>{title}</h1>{description && <p className="muted">{description}</p>}</div>{actions && <div className="actions">{actions}</div>}</div>;
}

export function Notice({ children, tone = "info", id }: { children: ReactNode; tone?: "info" | "error" | "success"; id?: string }) {
  return <div id={id} className={cn("notice", tone === "error" && "notice-error", tone === "success" && "notice-success")} role={tone === "error" ? "alert" : "status"}>{children}</div>;
}

export function EmptyState({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <div className="empty"><h2>{title}</h2><p>{children}</p>{action}</div>;
}

export function Loading({ label = "Loading records" }: { label?: string }) {
  return <div className="loading" role="status"><span className="spinner" aria-hidden="true" />{label}</div>;
}

function ErrorContent({ error, fallback }: { error: unknown; fallback: string }) {
  const info = errorInfo(error, fallback);
  const sensitive = info.code === "AUTH_INVALID_CREDENTIALS" || info.code === "NOT_FOUND";
  const validation = sensitive ? [] : validationMessages(info.details);
  const metadata = [
    info.status ? `HTTP ${info.status}` : null,
    info.code ? `Code: ${info.code}` : null,
    info.details.source === "WORKER" || info.details.source === "ADAPI" ? `Source: ${info.details.source}` : null,
    info.requestId ? `Request ID: ${info.requestId}` : null,
    info.jobId ? `Job ID: ${info.jobId}` : null,
  ].filter((value): value is string => !!value);
  return <>
    <p>{info.message}</p>
    <p>{info.action}</p>
    {metadata.length > 0 && <p className="row-meta error-meta">{metadata.map((value) => <span key={value}>{value}</span>)}</p>}
    {validation.length > 0 && <details className="error-details"><summary>Validation details</summary><ul>{validation.map((message) => <li key={message}>{message}</li>)}</ul></details>}
  </>;
}

export function ErrorNotice({ error, fallback, id }: { error: unknown; fallback: string; id?: string }) {
  return <Notice id={id} tone="error"><ErrorContent error={error} fallback={fallback} /></Notice>;
}

export function ErrorState({ error, retry, title = "Unable to load this page" }: { error: unknown; retry?: () => void; title?: string }) {
  return <div className="empty error-state" role="alert"><h2>{title}</h2><ErrorContent error={error} fallback="The records could not be loaded." />{retry && <Button onClick={retry}>Try again</Button>}</div>;
}

export function StatusBadge({ value }: { value?: string | null }) {
  const normalized = value ?? "NOT_AVAILABLE";
  const tone = normalized.includes("VERIFIED") || normalized.includes("APPROVED") || normalized.includes("COMPLETED") || normalized.includes("CONFIRMED") || normalized.includes("CLEARED") ? "verified"
    : normalized.includes("REJECT") || normalized.includes("DENIED") || normalized.includes("REVOKED") || normalized.includes("SUBSTANTIATED") ? "rejected"
      : normalized.includes("PENDING") || normalized.includes("AWAITING") || normalized.includes("REQUESTED") || normalized.includes("QUEUED") || normalized.includes("PROCESSING") || normalized.includes("PARTIAL") ? "pending" : "unavailable";
  return <span className={cn("badge", tone)}>{normalized.replaceAll("_", " ")}</span>;
}

export function KeyValues({ rows }: { rows: [string, ReactNode][] }) {
  return <dl className="kv">{rows.map(([key, value]) => <div className="kv-row" key={key}><dt>{key}</dt><dd>{value ?? "Not available"}</dd></div>)}</dl>;
}

export function FieldValue({ name, value, currency }: { name: string; value?: string | number | null; currency?: string }) {
  const moneyFields = ["ctc_paise", "fixed_paise", "variable_paise", "joining_bonus_paise", "other_components_paise"];
  let display: ReactNode = value as ReactNode;
  if (value === undefined || value === null || value === "") display = "Not available";
  else if (moneyFields.includes(name) && typeof value === "number") display = new Intl.NumberFormat("en-IN", { style: "currency", currency: currency ?? "INR", maximumFractionDigits: 0 }).format(value / 100);
  return <>{display}</>;
}
