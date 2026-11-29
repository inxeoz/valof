import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { ErrorNotice, ErrorState } from "./ui";

function renderNotice(error: unknown) {
  return render(<ErrorNotice error={error} fallback="The offer could not be saved." id="offer-error" />);
}

describe("ErrorNotice", () => {
  it("shows safe cause, action, code and correlation, with validation details collapsed", () => {
    const error = new ApiError(400, "VALIDATION_FAILED", "Offer could not be saved.", {
      errors: [{ loc: ["body", "job_title"], msg: "Job title is required." }, { loc: ["body", "job_title"], msg: "Job title is required." }],
      input: { password: "hunter2" },
      ctx: { stack: "internal-trace-secret" },
    }, "req-12");

    const { container } = renderNotice(error);
    const alert = screen.getByRole("alert");

    expect(alert).toHaveAttribute("id", "offer-error");
    expect(alert).toHaveTextContent("Offer could not be saved.");
    expect(alert).toHaveTextContent("Check the reported fields and try again.");
    expect(alert).toHaveTextContent("HTTP 400");
    expect(alert).toHaveTextContent("Code: VALIDATION_FAILED");
    expect(alert).toHaveTextContent("Request ID: req-12");
    expect(screen.getByText("body.job_title: Job title is required.")).toBeInTheDocument();
    expect(alert.textContent?.match(/Job title is required\./g)).toHaveLength(1);
    expect(container.querySelector("details")?.open).toBe(false);
    expect(alert).not.toHaveTextContent("hunter2");
    expect(alert).not.toHaveTextContent("internal-trace-secret");
  });

  it("labels worker source and job ID without treating the job ID as a request ID", () => {
    const error = new ApiError(0, "PROCESSING_FAILED", "Document extraction failed.", {
      source: "WORKER",
      job_id: "job-77",
      request_id: "req-worker-77",
      trace: "worker stack trace secret",
    });

    renderNotice(error);
    const alert = screen.getByRole("alert");

    expect(alert).toHaveTextContent("Source: WORKER");
    expect(alert).toHaveTextContent("Code: PROCESSING_FAILED");
    expect(alert).toHaveTextContent("Job ID: job-77");
    expect(alert).toHaveTextContent("Request ID: req-worker-77");
    expect(alert).not.toHaveTextContent("worker stack trace secret");
  });

  it("stays generic for a login failure even when the response carries details", () => {
    const error = new ApiError(401, "AUTH_INVALID_CREDENTIALS", "Email or password is incorrect.", {
      errors: [{ loc: ["password"], msg: "No account for alice@example.com" }],
      email: "alice@example.com",
      password: "hunter2",
    }, "req-auth-1");

    const { container } = renderNotice(error);
    const alert = screen.getByRole("alert");

    expect(alert).toHaveTextContent("Email or password is incorrect.");
    expect(alert).toHaveTextContent("Check your email and password, then try again.");
    expect(alert).not.toHaveTextContent("alice@example.com");
    expect(alert).not.toHaveTextContent("No account");
    expect(alert).not.toHaveTextContent("hunter2");
    expect(container.querySelector("details")).toBeNull();
  });

  it("stays generic when a record is not visible to the tenant", () => {
    const error = new ApiError(404, "NOT_FOUND", "This record is not available.", {
      errors: [{ msg: "Offer belongs to another company" }],
      exists: true,
      alternative_id: "offer-2",
    }, "req-404-1");

    const { container } = renderNotice(error);
    const alert = screen.getByRole("alert");

    expect(alert).toHaveTextContent("This record is not available.");
    expect(alert).toHaveTextContent("Check the ID or return to the list and select an available record.");
    expect(alert).not.toHaveTextContent("another company");
    expect(alert).not.toHaveTextContent("offer-2");
    expect(container.querySelector("details")).toBeNull();
  });

  it("uses the fallback for an unknown Error and local copy for a recognized local code", () => {
    const { unmount } = renderNotice(new Error("internal path /srv/app failed"));
    expect(screen.getByRole("alert")).toHaveTextContent("The offer could not be saved.");
    expect(screen.getByRole("alert")).not.toHaveTextContent("/srv/app");
    unmount();

    renderNotice(new Error("UPLOAD_TOO_LARGE"));
    expect(screen.getByRole("alert")).toHaveTextContent("The file is too large.");
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a smaller document.");
  });
});

describe("ErrorState", () => {
  it("uses a section title and offers an explicit retry", () => {
    const retry = vi.fn();
    render(<ErrorState error={new ApiError(500, "PROCESSING_FAILED", "Evidence is unavailable.", {}, "req-evidence-1")} title="Evidence could not be loaded" retry={retry} />);

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Evidence could not be loaded");
    expect(alert).toHaveTextContent("Evidence is unavailable.");
    expect(alert).toHaveTextContent("Request ID: req-evidence-1");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });
});
