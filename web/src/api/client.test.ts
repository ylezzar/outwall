import { describe, expect, it, vi } from "vitest";
import { ApiError, apiClient, extractErrorDetail } from "./client";
import {
  mockDossier,
  mockDossierYamlExport,
  mockJobDetails,
  toJobSummary,
} from "../test/fixtures";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("apiClient", () => {
  it("serializes listJobs query filters including salary_status", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        total: 1,
        limit: 50,
        offset: 0,
        items: [toJobSummary(mockJobDetails["job-green-1"])],
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const res = await apiClient.listJobs({
      flare: "green",
      triage_status: "scored",
      sort: "posted_desc",
      salary_status: "meets_floor",
      territory_id: "terr-toronto",
      company_id: "cloudflare",
      search: "eBPF",
      limit: 50,
      offset: 0,
    });

    expect(res.total).toBe(1);
    const [calledUrl] = fetchMock.mock.calls[0] as [string, RequestInit];
    const url = new URL(calledUrl, "http://localhost");
    expect(url.pathname).toBe("/api/v1/jobs");
    expect(url.searchParams.get("flare")).toBe("green");
    expect(url.searchParams.get("triage_status")).toBe("scored");
    expect(url.searchParams.get("sort")).toBe("posted_desc");
    expect(url.searchParams.get("salary_status")).toBe("meets_floor");
    expect(url.searchParams.get("territory_id")).toBe("terr-toronto");
    expect(url.searchParams.get("company_id")).toBe("cloudflare");
    expect(url.searchParams.get("search")).toBe("eBPF");
  });

  it("calls POST /api/v1/jobs/dismiss-bulk with filter query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ dismissed: 3 }));
    vi.stubGlobal("fetch", fetchMock);

    const res = await apiClient.dismissBulkJobs({
      flare: "amber",
      triage_status: "scored",
      company_id: "apple",
    });

    expect(res).toEqual({ dismissed: 3 });
    const [calledUrl, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const url = new URL(calledUrl, "http://localhost");
    expect(url.pathname).toBe("/api/v1/jobs/dismiss-bulk");
    expect(init?.method).toBe("POST");
    expect(url.searchParams.get("flare")).toBe("amber");
    expect(url.searchParams.get("triage_status")).toBe("scored");
    expect(url.searchParams.get("company_id")).toBe("apple");
  });

  it("raises structured ApiError on 404 detail string", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ detail: "Dossier not configured." }, 404)),
    );

    await expect(apiClient.getDossier()).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      detail: "Dossier not configured.",
    });
  });

  it("parses FastAPI 422 validation error arrays into readable detail", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            detail: [
              {
                type: "value_error",
                loc: ["body", "yaml_content"],
                msg: "Malformed YAML syntax",
              },
            ],
          },
          422,
        ),
      ),
    );

    try {
      await apiClient.importDossierYaml({ yaml_content: "bad: [" });
      throw new Error("Expected ApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(422);
      expect(apiErr.detail).toContain("yaml_content: Malformed YAML syntax");
    }
  });

  it("calls GET /api/v1/dossier/export-yaml and returns filename and YAML content", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(mockDossierYamlExport));
    vi.stubGlobal("fetch", fetchMock);

    const res = await apiClient.exportDossierYaml();

    expect(res).toEqual(mockDossierYamlExport);
    const [calledUrl, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new URL(calledUrl, "http://localhost").pathname).toBe(
      "/api/v1/dossier/export-yaml",
    );
    expect(init?.method ?? "GET").toBe("GET");
  });

  it("extracts fallback detail when response payload has no detail field", () => {
    expect(extractErrorDetail({}, "500 Internal Server Error")).toBe("500 Internal Server Error");
    expect(mockDossier.user_id).toBe("local-default");
  });
});
