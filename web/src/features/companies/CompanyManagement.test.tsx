import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CompanyResponse } from "../../api/types";
import {
  mockCompanies,
  mockExpeditions,
  mockScoringQueueIdle,
} from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { ExpeditionsPage } from "../expeditions/ExpeditionsPage";
import {
  COMPANY_ID_PATTERN,
  mergeConnectorConfig,
  parseCommaSeparatedQueries,
  slugifyCompanyId,
  validateConnectorJsonText,
} from "./connectorSchemas";

function jsonResp(body: unknown, status = 200): Response {
  if (status === 204) {
    return new Response(null, { status: 204 });
  }
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("connectorSchemas helpers", () => {
  it("derives valid ID slugs, parses queries, preserves extra keys, and validates JSON", () => {
    expect(slugifyCompanyId("AristaNetworks")).toBe("arista-networks");
    expect(slugifyCompanyId("  Stripe, Inc.! ")).toBe("stripe-inc");
    expect(COMPANY_ID_PATTERN.test(slugifyCompanyId("Anthropic AI"))).toBe(true);

    expect(parseCommaSeparatedQueries("systems, networking\n kernel ")).toEqual([
      "systems",
      "networking",
      "kernel",
    ]);

    expect(
      mergeConnectorConfig(
        { tenant: "nvidia", applied_facets: { workerSubType: ["1"] } },
        { search_text: "dpdk" },
      ),
    ).toEqual({
      tenant: "nvidia",
      applied_facets: { workerSubType: ["1"] },
      search_text: "dpdk",
    });

    expect(validateConnectorJsonText('{"board_token": "stripe"}').ok).toBe(true);
    expect(validateConnectorJsonText("[1, 2]").ok).toBe(false);
    expect(validateConnectorJsonText("{broken").ok).toBe(false);
  });
});

describe("Company Management UI on ExpeditionsPage", () => {
  function setupMockServer(initialCompanies?: CompanyResponse[]) {
    const companies: CompanyResponse[] = structuredClone(
      initialCompanies ?? [
        ...mockCompanies,
        {
          id: "anthropic",
          name: "Anthropic",
          connector_type: "ashby",
          connector_config_json: { job_board_name: "anthropic" },
          broad_portal: false,
          requires_leetcode: false,
          enabled: true,
          last_checked_at: null,
          last_error: null,
        },
      ],
    );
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
          return jsonResp(mockExpeditions);
        }
        if (url.pathname === "/api/v1/jobs" && method === "GET") {
          return jsonResp({ total: 0, limit: 1, offset: 0, items: [] });
        }
        if (url.pathname === "/api/v1/scoring/queue" && method === "GET") {
          return jsonResp(mockScoringQueueIdle);
        }
        if (url.pathname === "/api/v1/companies/parse-url" && method === "POST") {
          const targetUrl = String((body as { url?: string })?.url ?? "");
          if (targetUrl.includes("boards.greenhouse.io/stripe")) {
            return jsonResp({
              id: "stripe",
              name: "Stripe",
              connector_type: "greenhouse",
              connector_config_json: { board_token: "stripe" },
              broad_portal: false,
            });
          }
          if (targetUrl.includes("nvidia.wd5.myworkdayjobs.com")) {
            return jsonResp({
              id: "nvidia",
              name: "Nvidia",
              connector_type: "workday",
              connector_config_json: {
                tenant: "nvidia",
                wd_instance: "wd5",
                site: "NVIDIAExternalCareerSite",
                search_text: "",
                limit: 20,
                max_pages: 2,
              },
              broad_portal: false,
            });
          }
          return jsonResp(
            {
              detail:
                "Unsupported career URL host. Supported formats: Greenhouse, Lever, Ashby, SmartRecruiters, Workday, Apple, Amazon.",
            },
            422,
          );
        }
        if (url.pathname === "/api/v1/companies/test" && method === "POST") {
          const payload = body as {
            connector_type?: string;
            connector_config_json?: Record<string, unknown>;
          };
          if (
            payload.connector_type === "greenhouse" &&
            payload.connector_config_json?.board_token === "bad-token"
          ) {
            return jsonResp({
              ok: false,
              sample_count: 0,
              note: "Health check failed",
              error: "HTTP 404 Not Found",
            });
          }
          return jsonResp({
            ok: true,
            sample_count: 18,
            note: `${payload.connector_type} board returned 18 postings`,
            error: null,
          });
        }
        if (url.pathname === "/api/v1/companies" && method === "POST") {
          const payload = body as CompanyResponse;
          if (companies.some((c) => c.id === payload.id)) {
            return jsonResp(
              { detail: `Company '${payload.id}' already exists.` },
              409,
            );
          }
          const created: CompanyResponse = {
            ...payload,
            last_checked_at: null,
            last_error: null,
          };
          companies.push(created);
          return jsonResp(created, 201);
        }
        if (url.pathname === "/api/v1/companies/check" && method === "POST") {
          const ids = (body as { company_ids?: string[] })?.company_ids ?? [];
          return jsonResp({
            results: ids.map((id) => ({
              company_id: id,
              ok: true,
              sample_count: 7,
              note: `Checked ${id}`,
              error: null,
            })),
          });
        }
        if (url.pathname.startsWith("/api/v1/companies/") && method === "PATCH") {
          const cid = url.pathname.split("/").pop()!;
          const target = companies.find((c) => c.id === cid);
          if (!target) return jsonResp({ detail: "Not found" }, 404);
          Object.assign(target, body);
          return jsonResp(target);
        }
        if (url.pathname.startsWith("/api/v1/companies/") && method === "DELETE") {
          const cid = url.pathname.split("/").pop()!;
          const idx = companies.findIndex((c) => c.id === cid);
          if (idx === -1) return jsonResp({ detail: "Not found" }, 404);
          companies.splice(idx, 1);
          return jsonResp(null, 204);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    return { companies, calls };
  }

  it("renders portal metadata, badges, timestamps, health pills, and single-company check", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);

    const sourcesSection = await screen.findByRole("region", {
      name: "Company ATS Sources",
    });
    expect(await within(sourcesSection).findByText("Broad Portal")).toBeInTheDocument();
    expect(within(sourcesSection).getByText(/Never checked/i)).toBeInTheDocument();
    expect(within(sourcesSection).getByText("Unchecked")).toBeInTheDocument();
    expect(within(sourcesSection).getAllByText("OK").length).toBeGreaterThanOrEqual(1);
    expect(
      within(sourcesSection).getByTitle("429 Too Many Requests"),
    ).toHaveTextContent("Error");

    // Single-company Check on Cloudflare sends company_ids: ["cloudflare"]
    const checkButtons = within(sourcesSection).getAllByRole("button", {
      name: /^Check$/i,
    });
    await user.click(checkButtons[1]);

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/companies/check" &&
            JSON.stringify((c.body as { company_ids?: string[] }).company_ids) ===
              JSON.stringify(["cloudflare"]),
        ),
      ).toBe(true),
    );
    expect(
      await within(sourcesSection).findByText(/OK \(7 samples\)/i),
    ).toBeInTheDocument();
  });

  it("supports URL Auto-Fill (valid and 422), pre-save Test Connection, and creating a company", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);
    await screen.findByRole("button", { name: "Edit Ciena" });

    await user.click(screen.getByRole("button", { name: /Add Company/i }));
    const dialog = screen.getByRole("dialog");

    // 422 invalid URL keeps user draft intact and shows inline error
    await user.type(
      within(dialog).getByLabelText("Career portal URL"),
      "https://example.com/careers",
    );
    await user.click(within(dialog).getByRole("button", { name: /Auto-Fill/i }));
    expect(
      await within(dialog).findByText(/Unsupported career URL host/i),
    ).toBeInTheDocument();

    // Valid Greenhouse URL auto-fills form fields
    const urlInput = within(dialog).getByLabelText("Career portal URL");
    await user.clear(urlInput);
    await user.type(urlInput, "https://boards.greenhouse.io/stripe");
    await user.click(within(dialog).getByRole("button", { name: /Auto-Fill/i }));

    expect(
      await within(dialog).findByText(/Auto-filled greenhouse settings for Stripe/i),
    ).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Company Name")).toHaveValue("Stripe");
    expect(within(dialog).getByLabelText("Company ID Slug")).toHaveValue("stripe");
    expect(within(dialog).getByLabelText("Board Token")).toHaveValue("stripe");

    // Failing Test Connection shows inline red error without saving
    const tokenInput = within(dialog).getByLabelText("Board Token");
    await user.clear(tokenInput);
    await user.type(tokenInput, "bad-token");
    await user.click(
      within(dialog).getByRole("button", { name: /Test Connection/i }),
    );
    expect(await within(dialog).findByText(/HTTP 404 Not Found/i)).toBeInTheDocument();
    expect(
      calls.some(
        (c) => c.method === "POST" && c.url === "/api/v1/companies",
      ),
    ).toBe(false);

    // Fix token, re-test green, then Save Company
    await user.clear(tokenInput);
    await user.type(tokenInput, "stripe");
    await user.click(
      within(dialog).getByRole("button", { name: /Test Connection/i }),
    );
    expect(
      await within(dialog).findByText(/Connection OK \(18 sample postings\)/i),
    ).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/companies" &&
            (c.body as { id?: string }).id === "stripe",
        ),
      ).toBe(true),
    );
    expect(await screen.findByText("Stripe")).toBeInTheDocument();
  });

  it("renders dynamic guided fields per connector type, syncs Advanced JSON, and preserves extra keys", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);
    await screen.findByRole("button", { name: "Edit Ciena" });

    await user.click(screen.getByRole("button", { name: /Add Company/i }));
    const dialog = screen.getByRole("dialog");

    const typeSelect = within(dialog).getByLabelText("Connector Type");

    await user.selectOptions(typeSelect, "lever");
    expect(within(dialog).getByLabelText("Site")).toBeInTheDocument();

    await user.selectOptions(typeSelect, "ashby");
    expect(within(dialog).getByLabelText("Job Board Name")).toBeInTheDocument();

    await user.selectOptions(typeSelect, "smartrecruiters");
    expect(
      within(dialog).getByLabelText("Company Identifier"),
    ).toBeInTheDocument();

    await user.selectOptions(typeSelect, "workday");
    expect(within(dialog).getByLabelText("Tenant")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Workday Instance")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Search Text")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Portal Host (optional)")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Limit")).toHaveValue(20);
    expect(within(dialog).getByLabelText("Max Pages")).toHaveValue(5);

    await user.selectOptions(typeSelect, "apple");
    expect(within(dialog).getByLabelText("Locale")).toBeInTheDocument();
    expect(
      within(dialog).getByLabelText(/Queries \(comma-separated\)/i),
    ).toBeInTheDocument();

    await user.selectOptions(typeSelect, "amazon");
    expect(within(dialog).getByLabelText("Query")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Result Limit")).toBeInTheDocument();

    await user.selectOptions(typeSelect, "oracle_recruiting");
    expect(within(dialog).getByLabelText("Portal Host")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Site Number")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Search Text")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Limit")).toHaveValue(100);
    expect(within(dialog).getByLabelText("Max Pages")).toHaveValue(5);

    await user.selectOptions(typeSelect, "eightfold");
    expect(within(dialog).getByLabelText("Portal Host")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Domain")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("API Mode (optional)")).toHaveValue("pcsx");
    expect(within(dialog).getByLabelText("Location")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Search Text")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Max Pages")).toHaveValue(5);

    await user.selectOptions(typeSelect, "rippling");
    expect(within(dialog).getByLabelText("Board Slug")).toBeInTheDocument();

    await user.selectOptions(typeSelect, "comeet");
    expect(within(dialog).getByLabelText("Company UID")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Public Board Token")).toBeInTheDocument();

    await user.selectOptions(typeSelect, "ukg_pro");
    expect(within(dialog).getByLabelText("Portal Host")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Tenant")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Board ID")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Limit")).toHaveValue(50);

    await user.selectOptions(typeSelect, "google_careers");
    expect(within(dialog).getByLabelText("Query (optional)")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Employer (optional)")).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Max Jobs")).toHaveValue(500);
    expect(within(dialog).getByLabelText("Feed URL (optional)")).toBeInTheDocument();

    // Switch back to Greenhouse, toggle Advanced JSON, test invalid JSON blocking & extra key preservation
    await user.selectOptions(typeSelect, "greenhouse");
    await user.type(within(dialog).getByLabelText("Company Name"), "Datadog");
    expect(within(dialog).getByLabelText("Company ID Slug")).toHaveValue(
      "datadog",
    );

    await user.click(
      within(dialog).getByRole("button", { name: /Advanced JSON/i }),
    );
    const jsonBox = within(dialog).getByLabelText("Connector config JSON");
    await user.clear(jsonBox);
    await user.click(jsonBox);
    await user.paste("{invalid");
    expect(await within(dialog).findByText(/Invalid JSON/i)).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: /Save Company/i }),
    ).toBeDisabled();

    // Provide valid JSON with an extra key and switch back to guided mode
    await user.clear(jsonBox);
    await user.click(jsonBox);
    await user.paste('{"board_token":"datadog","custom_flag":true}');
    await user.click(
      within(dialog).getByRole("button", { name: /Advanced JSON/i }),
    );
    expect(within(dialog).getByLabelText("Board Token")).toHaveValue("datadog");

    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/companies" &&
            (c.body as { connector_config_json?: { custom_flag?: boolean } })
              .connector_config_json?.custom_flag === true,
        ),
      ).toBe(true),
    );
  });

  it("validates oracle_recruiting and eightfold identifiers before saving", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);
    await screen.findByRole("button", { name: "Edit Ciena" });

    await user.click(screen.getByRole("button", { name: /Add Company/i }));
    let dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company Name"), "Oracle Demo");
    await user.selectOptions(
      within(dialog).getByLabelText("Connector Type"),
      "oracle_recruiting",
    );
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(
      await within(dialog).findByText(/Oracle Recruiting Cloud host is required/i),
    ).toBeInTheDocument();
    expect(
      calls.some((c) => c.method === "POST" && c.url === "/api/v1/companies"),
    ).toBe(false);

    await user.type(
      within(dialog).getByLabelText("Portal Host"),
      "fa-extu-saasfaprod1.fa.ocs.oraclecloud.com",
    );
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(
      await within(dialog).findByText(
        /Oracle Recruiting Cloud site_number is required/i,
      ),
    ).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Site Number"), "CX_1");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/companies" &&
            (c.body as { id?: string; connector_type?: string }).id ===
              "oracle-demo" &&
            (c.body as { connector_type?: string }).connector_type ===
              "oracle_recruiting",
        ),
      ),
    );

    await user.click(await screen.findByRole("button", { name: /Add Company/i }));
    dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company Name"), "Eightfold Demo");
    await user.selectOptions(
      within(dialog).getByLabelText("Connector Type"),
      "eightfold",
    );
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(
      await within(dialog).findByText(/Eightfold host is required/i),
    ).toBeInTheDocument();

    await user.type(
      within(dialog).getByLabelText("Portal Host"),
      "apply.careers.microsoft.com",
    );
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(
      await within(dialog).findByText(/Eightfold domain is required/i),
    ).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Domain"), "microsoft.com");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/companies" &&
            (c.body as { id?: string }).id === "eightfold-demo" &&
            (c.body as { connector_type?: string }).connector_type ===
              "eightfold",
        ),
      ),
    );
  });

  it("validates rippling, comeet, ukg_pro required fields and allows optional google_careers", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);
    await screen.findByRole("button", { name: "Edit Ciena" });

    // Rippling
    await user.click(screen.getByRole("button", { name: /Add Company/i }));
    let dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company Name"), "Todyl");
    await user.selectOptions(within(dialog).getByLabelText("Connector Type"), "rippling");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(await within(dialog).findByText(/Rippling slug is required/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Board Slug"), "todyl-inc");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            (c.body as { connector_type?: string }).connector_type === "rippling",
        ),
      ).toBe(true),
    );

    // Comeet
    await user.click(await screen.findByRole("button", { name: /Add Company/i }));
    dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company Name"), "DriveNets");
    await user.selectOptions(within(dialog).getByLabelText("Connector Type"), "comeet");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(await within(dialog).findByText(/Comeet company_uid is required/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Company UID"), "72.006");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(await within(dialog).findByText(/Comeet token is required/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Public Board Token"), "PUBLIC_TOK");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            (c.body as { connector_type?: string }).connector_type === "comeet",
        ),
      ).toBe(true),
    );

    // UKG Pro
    await user.click(await screen.findByRole("button", { name: /Add Company/i }));
    dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company Name"), "AppLogic");
    await user.selectOptions(within(dialog).getByLabelText("Connector Type"), "ukg_pro");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(await within(dialog).findByText(/UKG Pro host is required/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Portal Host"), "recruiting2.ultipro.com");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(await within(dialog).findByText(/UKG Pro tenant is required/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Tenant"), "PRO1053PROC");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(await within(dialog).findByText(/UKG Pro board_id is required/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Board ID"), "board-123");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            (c.body as { connector_type?: string }).connector_type === "ukg_pro",
        ),
      ).toBe(true),
    );

    // Google Careers (optional filters)
    await user.click(await screen.findByRole("button", { name: /Add Company/i }));
    dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company Name"), "Google");
    await user.selectOptions(within(dialog).getByLabelText("Connector Type"), "google_careers");
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            (c.body as { connector_type?: string }).connector_type === "google_careers",
        ),
      ).toBe(true),
    );
  });

  it("validates serpapi_google_jobs fields, rejects api_key in JSON, and shows .env guidance", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);
    await user.click(await screen.findByRole("button", { name: /Add Company/i }));
    const dialog = screen.getByRole("dialog");

    await user.type(within(dialog).getByLabelText("Company Name"), "AMD");
    await user.selectOptions(
      within(dialog).getByLabelText("Connector Type"),
      "serpapi_google_jobs",
    );

    expect(within(dialog).getByText(/OUTWALL_SERPAPI_API_KEY/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText(/api.?key/i)).not.toBeInTheDocument();
    expect(
      within(dialog).getByRole("switch", { name: "Broad Portal" }),
    ).toHaveAttribute("aria-checked", "true");
    expect(within(dialog).getByLabelText("Max Pages")).toHaveValue(1);
    expect(within(dialog).getByLabelText("Min Refresh Hours")).toHaveValue(24);
    expect(within(dialog).getByLabelText("Location")).toHaveValue("United States");

    // Empty query is rejected
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(
      await within(dialog).findByText(/SerpApi Google Jobs query is required/i),
    ).toBeInTheDocument();

    // api_key injected via Advanced JSON is blocked client-side
    await user.click(
      within(dialog).getByRole("button", { name: /Advanced JSON/i }),
    );
    const jsonBox = within(dialog).getByLabelText("Connector config JSON");
    await user.clear(jsonBox);
    await user.click(jsonBox);
    await user.paste('{"query":"AMD software engineer","api_key":"secret"}');
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    expect(
      await within(dialog).findByText(/OUTWALL_SERPAPI_API_KEY in \.env instead/i),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    // Valid JSON without api_key submits cleanly
    await user.clear(jsonBox);
    await user.click(jsonBox);
    await user.paste(
      '{"query":"AMD software engineer","company_match":"AMD","location":"United States","gl":"us","hl":"en","chips":"date_posted:week","max_pages":1,"min_refresh_hours":24}',
    );
    await user.click(within(dialog).getByRole("button", { name: /Save Company/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            (c.body as { connector_type?: string }).connector_type ===
              "serpapi_google_jobs",
        ),
      ).toBe(true),
    );
  });

  it("edits an existing company with locked ID and handles cascade Delete confirmation", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);
    await screen.findByRole("button", { name: "Edit Ciena" });

    // Edit Ciena: ID must be disabled
    await user.click(screen.getByRole("button", { name: "Edit Ciena" }));
    const editDialog = screen.getByRole("dialog");
    expect(within(editDialog).getByLabelText("Company ID Slug")).toBeDisabled();
    const nameInput = within(editDialog).getByLabelText("Company Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Ciena Corp");
    await user.click(
      within(editDialog).getByRole("button", { name: /Save Changes/i }),
    );

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/companies/ciena" &&
            (c.body as { name?: string }).name === "Ciena Corp",
        ),
      ).toBe(true),
    );
    expect(await screen.findByText("Ciena Corp")).toBeInTheDocument();

    // Cancel Delete makes zero DELETE calls
    await user.click(screen.getByRole("button", { name: "Delete Ciena Corp" }));
    const delDialog = screen.getByRole("dialog");
    expect(
      within(delDialog).getByText(/cascades to delete all of its ingested jobs/i),
    ).toBeInTheDocument();
    await user.click(within(delDialog).getByRole("button", { name: /Cancel/i }));
    expect(
      calls.some((c) => c.method === "DELETE"),
    ).toBe(false);

    // Confirm Delete sends DELETE /api/v1/companies/ciena and removes row
    await user.click(screen.getByRole("button", { name: "Delete Ciena Corp" }));
    const confirmDialog = screen.getByRole("dialog");
    await user.click(
      within(confirmDialog).getByRole("button", { name: /Delete Company/i }),
    );

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "DELETE" && c.url === "/api/v1/companies/ciena",
        ),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(screen.queryByText("Ciena Corp")).not.toBeInTheDocument(),
    );
  });

  it("renders LeetCode badge and persists LeetCode Interviews switch on create and edit", async () => {
    const user = userEvent.setup();
    const { calls } = setupMockServer();

    renderWithProviders(<ExpeditionsPage />);

    const sourcesSection = await screen.findByRole("region", {
      name: "Company ATS Sources",
    });
    expect(await within(sourcesSection).findByText("LeetCode")).toBeInTheDocument();

    // Create a new company with LeetCode Interviews enabled.
    await user.click(within(sourcesSection).getByRole("button", { name: /Add Company/i }));
    const createDialog = screen.getByRole("dialog");
    await user.type(within(createDialog).getByLabelText("Company Name"), "Stripe");
    await user.type(within(createDialog).getByLabelText("Board Token"), "stripe");
    const lcSwitch = within(createDialog).getByRole("switch", {
      name: "LeetCode Interviews",
    });
    expect(lcSwitch).toHaveAttribute("aria-checked", "false");
    await user.click(lcSwitch);
    expect(lcSwitch).toHaveAttribute("aria-checked", "true");
    await user.click(within(createDialog).getByRole("button", { name: /Save Company/i }));

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url === "/api/v1/companies" &&
            (c.body as { id?: string; requires_leetcode?: boolean }).id === "stripe" &&
            (c.body as { requires_leetcode?: boolean }).requires_leetcode === true,
        ),
      ).toBe(true),
    );

    // Edit Apple to toggle LeetCode Interviews off.
    await user.click(within(sourcesSection).getByRole("button", { name: "Edit Apple" }));
    const editDialog = screen.getByRole("dialog");
    const editSwitch = within(editDialog).getByRole("switch", {
      name: "LeetCode Interviews",
    });
    expect(editSwitch).toHaveAttribute("aria-checked", "true");
    await user.click(editSwitch);
    await user.click(within(editDialog).getByRole("button", { name: /Save Changes/i }));

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/companies/apple" &&
            (c.body as { requires_leetcode?: boolean }).requires_leetcode === false,
        ),
      ).toBe(true),
    );
  });
});
