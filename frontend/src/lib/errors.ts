import { ApiError } from "../api/client";

const actions: Record<string, string> = {
  VALIDATION_FAILED: "Check the reported fields and try again.",
  STATE_CONFLICT: "Refresh this page, then try the action again.",
  AUTH_UNAUTHORIZED: "Sign in again to continue.",
  AUTH_INVALID_CREDENTIALS: "Check your email and password, then try again.",
  CSRF_FAILED: "Refresh the page, then try again.",
  AUTH_FORBIDDEN: "Ask an administrator for the required access.",
  TENANT_MISMATCH: "Choose a resource from your Company or account.",
  CONSENT_REQUIRED: "Request an active Consent grant before trying again.",
  CONSENT_DENIED: "The Candidate denied this request. Choose another way to verify the offer.",
  CONSENT_EXPIRED: "Request a new Consent grant before trying again.",
  REGISTRY_RESTRICTED: "Ask an administrator to assign this case to you.",
  NOT_FOUND: "Check the ID or return to the list and select an available record.",
  CONFLICT: "Refresh the list and check for an existing or changed record.",
  UPLOAD_TOO_LARGE: "Choose a smaller document.",
  UPLOAD_INVALID_TYPE: "Choose a PDF, PNG or JPEG document.",
  REVIEW_REASON_REQUIRED: "Add a reason of at least 20 characters.",
  RATE_LIMITED: "Wait a minute, then try again.",
  EXTERNAL_UNAVAILABLE: "Try again later or use structured entry.",
  EXTERNAL_QUOTE_REQUIRED: "Request a new quote before uploading the document.",
  PROCESSING_FAILED: "Try again. If this continues, contact support with the request ID.",
  NETWORK_ERROR: "Check your connection, then try again.",
  REQUEST_FAILED: "Refresh the page and try again.",
  INVALID_RESPONSE: "Refresh the page and try again.",
};

const UI_CODES = new Set(["NETWORK_ERROR", "REQUEST_FAILED", "INVALID_RESPONSE", "DRAFT_INVALID", "UPLOAD_FAILED", "SUBMIT_FAILED", "DECISION_FAILED", "CREATE_FAILED"]);

const localMessages: Record<string, string> = {
  UPLOAD_TOO_LARGE: "The file is too large. Choose a file under 10 MB.",
  UPLOAD_INVALID_TYPE: "Choose a PDF, PNG or JPEG file.",
  CONSENT_REQUIRED: "Document analysis Consent could not be created.",
};

function correlationId(value: unknown): string | undefined {
  return typeof value === "string" && /^[A-Za-z0-9-]{1,128}$/.test(value) ? value : undefined;
}

export interface ErrorInfo {
  message: string;
  status?: number;
  code?: string;
  requestId?: string;
  jobId?: string;
  details: Record<string, unknown>;
  action: string;
}

export function errorInfo(error: unknown, fallback: string): ErrorInfo {
  if (error instanceof ApiError) {
    return {
      message: error.message.slice(0, 500),
      status: error.status || undefined,
      code: Object.hasOwn(actions, error.code) || UI_CODES.has(error.code) ? error.code : undefined,
      requestId: correlationId(error.requestId ?? error.details.request_id),
      jobId: correlationId(error.details.job_id),
      details: error.details,
      action: error.status === 0 && error.details.source === "ADAPI"
        ? "Use structured entry instead."
        : error.status === 0 && error.details.source === "WORKER"
          ? "Retry the job. If it fails again, contact support with the job ID."
          : actions[error.code] ?? "Try again. If this continues, contact support with the request ID.",
    };
  }
  if (error instanceof Error && Object.hasOwn(actions, error.message)) {
    return { message: localMessages[error.message] ?? error.message, code: error.message, details: {}, action: actions[error.message] };
  }
  return { message: fallback.slice(0, 500), details: {}, action: "Try again." };
}

export function errorCode(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.code;
  if (error instanceof Error && Object.hasOwn(actions, error.message)) return error.message;
  return fallback;
}

export function validationMessages(details: Record<string, unknown>): string[] {
  if (!Array.isArray(details.errors)) return [];
  return [...new Set(details.errors.flatMap((item) => {
    if (!item || typeof item !== "object") return [];
    const value = item as { loc?: unknown; msg?: unknown };
    if (typeof value.msg !== "string") return [];
    const location = Array.isArray(value.loc) ? value.loc.filter((part) => typeof part === "string" || typeof part === "number").join(".") : "";
    return [location ? `${location}: ${value.msg}` : value.msg];
  }))].slice(0, 20);
}
