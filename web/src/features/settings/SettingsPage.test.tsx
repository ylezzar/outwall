import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  mockCompanies,
  mockSchedule,
  mockScoringQueueIdle,
  mockTestNotificationResponse,
} from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { SettingsPage } from "./SettingsPage";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("SettingsPage", () => {
  it("loads schedule, saves updates, surfaces 422 errors, and sends test notification", async () => {
    const user = userEvent.setup();
    let currentSchedule = structuredClone(mockSchedule);

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();
        const body = init?.body ? JSON.parse(String(init.body)) : undefined;

        if (url.pathname === "/api/v1/companies" && method === "GET") {
          return jsonResp(mockCompanies);
        }
        if (url.pathname === "/api/v1/scoring/queue" && method === "GET") {
          return jsonResp(mockScoringQueueIdle);
        }
        if (url.pathname === "/api/v1/schedule" && method === "GET") {
          return jsonResp(currentSchedule);
        }
        if (url.pathname === "/api/v1/schedule" && method === "PUT") {
          if (body?.cron_expression === "bad-cron") {
            return jsonResp({ detail: "Invalid 5-field cron expression 'bad-cron'." }, 422);
          }
          currentSchedule = {
            ...currentSchedule,
            ...body,
            next_run_at: "2026-12-18T13:30:00Z",
          };
          return jsonResp(currentSchedule);
        }
        if (url.pathname === "/api/v1/notifications/test" && method === "POST") {
          return jsonResp(mockTestNotificationResponse);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText(/gemini:gemini-2.5-flash/i)).toBeInTheDocument();
    expect(await screen.findAllByText("Configured")).toHaveLength(2);
    expect(screen.getByDisplayValue("0 8 * * *")).toBeInTheDocument();

    // Invalid cron surfaces 422 inline alert
    const cronInput = screen.getByLabelText(/Cron Expression/i);
    await user.clear(cronInput);
    await user.type(cronInput, "bad-cron");
    await user.click(screen.getByRole("button", { name: /Save Schedule/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Invalid 5-field cron/i);

    // Valid cron preset saves cleanly
    await user.click(screen.getByRole("button", { name: /Weekdays 8:30 AM/i }));
    await user.click(screen.getByRole("button", { name: /Save Schedule/i }));
    expect(await screen.findByText(/Schedule saved\./i)).toBeInTheDocument();

    // Send Test Notification renders per-channel feedback
    await user.click(screen.getByRole("button", { name: /Send Test Notification/i }));
    expect(await screen.findByText(/Sent 2\/2 configured channel\(s\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Delivered via webhook/i)).toBeInTheDocument();
  });
});
