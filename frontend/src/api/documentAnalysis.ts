import { apiRequest } from "./client";

export interface DocumentAnalysisConsent {
  consent_id: string;
  id?: string;
  state: "APPROVED";
  expires_at: string;
}

export function createDocumentAnalysisConsent(expiresAt: string): Promise<DocumentAnalysisConsent> {
  return apiRequest<DocumentAnalysisConsent>("/consents/document-analysis", { method: "POST", body: { expires_at: expiresAt } });
}
