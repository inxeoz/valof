export function formatDate(value?: string | null): string {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not available" : new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(date);
}

export function formatDateTime(value?: string | null): string {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not available" : new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function money(paise?: number | null, currency = "INR"): string {
  if (paise === undefined || paise === null) return "Not available";
  return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 0 }).format(paise / 100);
}

export function rupeesToPaise(value: string): number | undefined {
  const cleaned = value.replaceAll(",", "").trim();
  if (!cleaned) return undefined;
  const amount = Number(cleaned);
  return Number.isFinite(amount) && amount >= 0 ? Math.round(amount * 100) : undefined;
}

export function label(value?: string | null): string {
  return value?.replaceAll("_", " ").replaceAll("PAISE", "").trim() || "Not available";
}

export function fieldLabel(value: string): string {
  const labels: Record<string, string> = {
    candidate_full_name: "Candidate name",
    company_legal_name: "Company name",
    ctc_paise: "CTC",
    fixed_paise: "Fixed pay",
    variable_paise: "Variable pay",
    joining_bonus_paise: "Joining bonus",
    other_components_paise: "Other components",
    issue_date: "Issue date",
    joining_date: "Joining date",
    acceptance_deadline: "Acceptance deadline",
  };
  return labels[value] ?? label(value);
}
