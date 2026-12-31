import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  mockCompanies,
  mockCompanyCheckResponse,
  mockExpeditionScoreResponse,
  mockExpeditions,
  mockScoringQueueCoolingDown,
  mockScoringQueueIdle,
  mockScoringQueueRunning,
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
    let pendingCount = 27;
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
        if (url.pathname === "/api/v1/jobs" && method === "GET") {
          return jsonResp({ total: pendingCount, limit: 1, offset: 0, items: [] });
        }
        if (url.pathname === "/api/v1/scoring/queue" && method === "GET") {
          return jsonResp(mockScoringQueueIdle);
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
          pendingCount = Math.max(0, pendingCount - 4);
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

    // Score Pending Flares decrements live pending count
    expect(await screen.findByText("27")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Score Pending Flares/i }));
    expect(await screen.findByText(/Scored 4: 2G \/ 1A \/ 1R/i)).toBeInTheDocument();
    expect(await screen.findByText("23")).toBeInTheDocument();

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

  it("surfaces partial scoring failures such as Gemini HTTP 429 in alerts", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.pathname === "/api/v1/companies") return jsonResp(mockCompanies);
        if (url.pathname === "/api/v1/expeditions") return jsonResp(mockExpeditions);
        if (url.pathname === "/api/v1/jobs") {
          return jsonResp({ total: 4, limit: 1, offset: 0, items: [] });
        }
        if (url.pathname === "/api/v1/scoring/queue") {
          return jsonResp(mockScoringQueueIdle);
        }
        if (url.pathname.endsWith("/score") && method === "POST") {
          return jsonResp({
            ...mockExpeditionScoreResponse,
            status: "partial",
            attempted: 4,
            scored: 0,
            failed: 4,
            green: 0,
            amber: 0,
            red: 0,
            hard_rule_overrides: 0,
            errors: {
              chunk_1: "gemini transient HTTP 429 error (Resource exhausted).",
            },
          });
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<ExpeditionsPage />);
    expect(await screen.findByText("120")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Score Pending Flares/i }));

    const alerts = await screen.findAllByRole("alert");
    expect(
      alerts.some((el) =>
        /429.*Resource exhausted/i.test(el.textContent ?? ""),
      ),
    ).toBe(true);
    expect(screen.getByText(/4\/4 failed/i)).toBeInTheDocument();
  });

  it("enqueues Score All Pending, pauses/resumes live queue, and displays cooldown status", async () => {
    const user = userEvent.setup();
    let queueState = structuredClone(mockScoringQueueIdle);
    const calls: Array<{ method: string; url: string }> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();
        calls.push({ method, url: url.pathname });

        if (url.pathname === "/api/v1/companies") return jsonResp(mockCompanies);
        if (url.pathname === "/api/v1/expeditions") return jsonResp(mockExpeditions);
        if (url.pathname === "/api/v1/jobs") {
          return jsonResp({ total: 27, limit: 1, offset: 0, items: [] });
        }
        if (url.pathname === "/api/v1/scoring/queue" && method === "GET") {
          return jsonResp(queueState);
        }
        if (url.pathname === "/api/v1/scoring/score-all" && method === "POST") {
          queueState = structuredClone(mockScoringQueueRunning);
          return jsonResp(
            {
              status: "accepted",
              enqueued_count: 27,
              total_pending_backlog: 27,
              queue: queueState,
            },
            202,
          );
        }
        if (url.pathname === "/api/v1/scoring/queue/pause" && method === "POST") {
          queueState = { ...structuredClone(mockScoringQueueCoolingDown), paused: true, status: "paused" };
          return jsonResp(queueState);
        }
        if (url.pathname === "/api/v1/scoring/queue/resume" && method === "POST") {
          queueState = structuredClone(mockScoringQueueRunning);
          return jsonResp(queueState);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<ExpeditionsPage />);
    expect(await screen.findByText("27")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Score All Pending/i }));
    expect(await screen.findByText(/Queued 27 newly added/i)).toBeInTheDocument();
    expect(await screen.findByText(/Background Scoring Active/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Pause Queue/i }));
    expect(await screen.findByText(/Scoring Queue Paused/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Resume Queue/i }));
    expect(await screen.findByText(/Background Scoring Active/i)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/scoring/score-all")).toBe(true);
  });

  it("refetches scoring queue immediately after launching an expedition", async () => {
    const user = userEvent.setup();
    let queueState = structuredClone(mockScoringQueueIdle);
    let queueFetches = 0;
    let queueFetchesAfterLaunch = 0;
    let launched = false;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();

        if (url.pathname === "/api/v1/companies" && method === "GET") {
          return jsonResp(mockCompanies);
        }
        if (url.pathname === "/api/v1/expeditions" && method === "GET") {
          return jsonResp(mockExpeditions);
        }
        if (url.pathname === "/api/v1/jobs" && method === "GET") {
          return jsonResp({ total: launched ? 5 : 0, limit: 1, offset: 0, items: [] });
        }
        if (url.pathname === "/api/v1/scoring/queue" && method === "GET") {
          queueFetches += 1;
          if (launched) {
            queueFetchesAfterLaunch += 1;
          }
          return jsonResp(queueState);
        }
        if (url.pathname === "/api/v1/expeditions" && method === "POST") {
          launched = true;
          queueState = structuredClone(mockScoringQueueRunning);
          return jsonResp(
            {
              ...mockExpeditions[0],
              id: "exp-auto-queue",
              queued_for_scoring: 5,
            },
            201,
          );
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<ExpeditionsPage />);
    expect(await screen.findByText("120")).toBeInTheDocument();
    expect(queueFetches).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/Background Scoring Active/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Launch Expedition/i }));

    await waitFor(() => expect(queueFetchesAfterLaunch).toBeGreaterThanOrEqual(1));
    expect(await screen.findByText(/Background Scoring Active/i)).toBeInTheDocument();
  });
});
