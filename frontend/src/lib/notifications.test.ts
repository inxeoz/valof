import { describe, expect, it } from "vitest";
import { allowedNotificationLink } from "./notifications";

describe("allowedNotificationLink", () => {
  it("keeps app-relative links inside the recipient workspace", () => {
    expect(allowedNotificationLink("/candidate/offers/O-1", "CANDIDATE")).toBe("/candidate/offers/O-1");
    expect(allowedNotificationLink("/hr/verification-requests/V-1", "HR")).toBe("/hr/verification-requests/V-1");
    expect(allowedNotificationLink("/reviewer/cases/C-1", "REVIEWER")).toBe("/reviewer/cases/C-1");
    expect(allowedNotificationLink("/admin/audit", "ADMIN")).toBe("/admin/audit");
  });

  it("drops links outside the signed-in workspace or off-site", () => {
    expect(allowedNotificationLink("/hr/consents", "CANDIDATE")).toBeNull();
    expect(allowedNotificationLink("https://example.test/steal", "HR")).toBeNull();
    expect(allowedNotificationLink("//example.test/steal", "HR")).toBeNull();
    expect(allowedNotificationLink("javascript:alert(1)", "HR")).toBeNull();
    expect(allowedNotificationLink("/candidate/%2e%2e/admin/audit", "CANDIDATE")).toBeNull();
    expect(allowedNotificationLink(null, "ADMIN")).toBeNull();
  });
});
