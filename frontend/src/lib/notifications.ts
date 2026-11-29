import type { Role } from "../api/types";

const workspacePrefixes: Record<Role, string[]> = {
  CANDIDATE: ["/candidate/"],
  HR: ["/hr/"],
  REVIEWER: ["/reviewer/"],
  ADMIN: ["/reviewer/", "/admin/"],
};

export const notificationKeys = {
  list: (userId?: string) => ["notifications", userId] as const,
};

export function allowedNotificationLink(link: string | null | undefined, role: Role | undefined): string | null {
  if (!role || !link || !link.startsWith("/") || link.startsWith("//")) return null;
  if (link.includes("\\") || [...link].some((char) => char.charCodeAt(0) < 32)) return null;
  let path: string;
  try {
    path = decodeURIComponent(link.split(/[?#]/, 1)[0]);
  } catch {
    return null;
  }
  if (path.includes("..")) return null;
  return workspacePrefixes[role].some((prefix) => path === prefix.slice(0, -1) || path.startsWith(prefix)) ? link : null;
}
