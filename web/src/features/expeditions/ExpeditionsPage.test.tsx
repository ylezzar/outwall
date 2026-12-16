import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  mockCompanies,
  mockCompanyCheckResponse,
  mockExpeditionScoreResponse,
  mockExpeditions,
} from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { ExpeditionsPage } from "./ExpeditionsPage";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ExpeditionsPage", () => {
  it("launches expeditions, renders funnel telemetry, scores pending flares, and runs source checks", async () => {
    const user = userEvent.setup();
    const companies = structuredClone(mockCompanies);
    const expeditions = structuredClone(mockExpeditions);
    const calls: Array<{ method: string; url: string; body?: unknown }> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();
        const body = init?.body ? JSON.parse(String(init.body)) : undefined;
        calls.push({ method, url: url.pathname, body });

        if (url.pathname === "/api/v1/companies" && method === "GET") {
          return jsonResp(companies);
        }
        if (url.pathname === "/api/v1/expeditions" && method === "GET") {
          return jsonResp(expeditions);
        }
        if (url.pathname === "/api/v1/expeditions" && method === "POST") {
          const created = {
            ...expeditions[0],
            id: "exp-102",
            company_ids: body?.company_ids ?? ["apple", "cloudflare"],
            raw_fetched: 88,
            new_unseen: 30,
            territory_matched: 14,
            passed_pre_filter: 9,
            salary_rejected: 1,
            ready_for_flare: 8,
            scoring: null,
          };
          expeditions.unshift(created);
          return jsonResp(created, 201);
        }
        if (url.pathname.endsWith("/score") && method === "POST") {
          return jsonResp(mockExpeditionScoreResponse);
        }
        if (url.pathname === "/api/v1/companies/check" && method === "POST") {
          return jsonResp(mockCompanyCheckResponse);
        }
        if (url.pathname.startsWith("/api/v1/companies/") && method === "PATCH") {
          const cid = url.pathname.split("/").pop()!;
          const target = companies.find((c) => c.id === cid);
          if (target && typeof body?.enabled === "boolean") {
            target.enabled = body.enabled;
          }
          return jsonResp(target);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<ExpeditionsPage />);

    // Existing telemetry card renders
    expect(await screen.findByText("120")).toBeInTheDocument();
    expect(screen.getByText("exp-100")).toBeInTheDocument();

    // Launch selected expedition
    await user.click(screen.getByRole("button", { name: /Selected/i }));
    await user.click(screen.getByRole("button", { name: "Apple" }));
    await user.click(screen.getByRole("button", { name: /Launch Expedition/i }));

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/expeditions" &&
            Array.isArray((c.body as { company_ids?: string[] }).company_ids) &&
            (c.body as { company_ids?: string[] }).company_ids?.[0] === "apple",
        ),
      ).toBe(true),
    );
    expect(await screen.findByText("88")).toBeInTheDocument();

    // Score Pending Flares
    await user.click(screen.getByRole("button", { name: /Score Pending Flares/i }));
    expect(await screen.findByText(/Scored 4: 2G \/ 1A \/ 1R/i)).toBeInTheDocument();

    // Check Sources & toggle Apple
    await user.click(screen.getByRole("button", { name: /Check Sources/i }));
    expect(await screen.findByText(/OK \(20 samples\)/i)).toBeInTheDocument();

    await user.click(screen.getByRole("switch", { name: "Toggle Apple" }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/companies/apple" &&
            (c.body as { enabled?: boolean }).enabled === false,
        ),
      ).toBe(true),
    );
  });
});
