import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AppShell } from "../../components/AppShell";
import {
  mockCompanies,
  mockHealth,
  mockJobDetails,
  mockTerritories,
  toJobSummary,
} from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { FlareFeedPage } from "./FlareFeedPage";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function createFeedFetchMock(options: { failPatch?: boolean } = {}) {
  const details = structuredClone(mockJobDetails);
  details["job-green-1"].tailored_resume_count = 2;
  const calls: Array<{ method: string; url: string; body?: unknown }> = [];

  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const urlStr = typeof input === "string" ? input : input.toString();
    const url = new URL(urlStr, "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, url: `${url.pathname}${url.search}`, body });

    if (url.pathname === "/health") return jsonResp(mockHealth);
    if (url.pathname === "/api/v1/companies") return jsonResp(mockCompanies);
    if (url.pathname === "/api/v1/territories") return jsonResp(mockTerritories);

    if (url.pathname === "/api/v1/jobs" && method === "GET") {
      const flare = url.searchParams.get("flare");
      const triage = url.searchParams.get("triage_status");
      const salaryStatus = url.searchParams.get("salary_status");
      const workplaceType = url.searchParams.get("workplace_type");
      const territoryId = url.searchParams.get("territory_id");
      const companyId = url.searchParams.get("company_id");
      const search = url.searchParams.get("search")?.toLowerCase();

      const filtered = Object.values(details)
        .filter((j) => (!flare ? true : j.flare === flare))
        .filter((j) => (!triage ? true : j.triage_status === triage))
        .filter((j) => (!salaryStatus ? true : j.salary_status === salaryStatus))
        .filter((j) => (!workplaceType ? true : j.workplace_type === workplaceType))
        .filter((j) => (!territoryId ? true : j.matched_territory_id === territoryId))
        .filter((j) => (!companyId ? true : j.company_id === companyId))
        .filter((j) =>
          !search
            ? true
            : j.title.toLowerCase().includes(search) ||
              (j.description_text ?? "").toLowerCase().includes(search),
        )
        .map(toJobSummary);

      return jsonResp({
        total: filtered.length,
        limit: 50,
        offset: 0,
        items: filtered,
      });
    }

    const detailMatch = url.pathname.match(/^\/api\/v1\/jobs\/([^/]+)$/);
    if (detailMatch && method === "GET") {
      const job = details[detailMatch[1]];
      return job ? jsonResp(job) : jsonResp({ detail: "Not found" }, 404);
    }

    const statusMatch = url.pathname.match(/^\/api\/v1\/jobs\/([^/]+)\/status$/);
    if (statusMatch && method === "PATCH") {
      if (options.failPatch) {
        return jsonResp({ detail: "Database unavailable" }, 500);
      }
      const target = details[statusMatch[1]];
      if (!target) return jsonResp({ detail: "Not found" }, 404);
      if (body?.triage_status) target.triage_status = body.triage_status;
      if (body?.notes !== undefined) target.notes = body.notes;
      return jsonResp(target);
    }

    return jsonResp({ detail: `Unhandled ${method} ${url.pathname}` }, 404);
  });

  vi.stubGlobal("fetch", mock);
  return { mock, calls };
}

describe("FlareFeedPage", () => {
  it("queries deterministic tab parameters, renders inspector sections, and filters results", async () => {
    const user = userEvent.setup();
    const { calls } = createFeedFetchMock();

    renderWithProviders(<FlareFeedPage />);

    // Initial Green Flares tab + inspector detail
    expect(
      await screen.findByText(/Direct overlap with production eBPF\/XDP/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Minimal formal BGP route-reflector/i)).toBeInTheDocument();
    expect(screen.getByText(/Lead with kernel eBPF ring-buffer/i)).toBeInTheDocument();
    expect(screen.getByText(/Lead packet-plane performance/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tailor Resume/i })).toBeInTheDocument();
    expect(screen.getByText("2 Tailored")).toBeInTheDocument();

    expect(
      calls.some(
        (c) =>
          c.url.includes("/api/v1/jobs?") &&
          c.url.includes("flare=green") &&
          c.url.includes("triage_status=scored"),
      ),
    ).toBe(true);

    // Filter by salary_status=unlisted
    await user.selectOptions(screen.getByLabelText("Filter by Salary Status"), "unlisted");
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("salary_status=unlisted"))).toBe(true);
    });
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Senior Network Telemetry Engineer",
      }),
    ).toBeInTheDocument();

    // Clear filters
    await user.click(screen.getByRole("button", { name: /Clear/i }));

    // Switch through remaining 4 tabs
    await user.click(screen.getByRole("tab", { name: /Amber Flares/i }));
    await waitFor(() =>
      expect(
        calls.some((c) => c.url.includes("flare=amber") && c.url.includes("triage_status=scored")),
      ).toBe(true),
    );

    await user.click(screen.getByRole("tab", { name: /Saved/i }));
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("triage_status=saved"))).toBe(true),
    );

    await user.click(screen.getByRole("tab", { name: /Applied/i }));
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("triage_status=applied"))).toBe(true),
    );

    await user.click(screen.getByRole("tab", { name: /Red Flares/i }));
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("flare=red"))).toBe(true),
    );
    expect(
      await screen.findByText(/Requires U\.S\. Citizenship \/ Active TS\/SCI/i),
    ).toBeInTheDocument();
  });

  it("supports j/k/s/a/x/o///? shortcuts and suppresses shortcuts inside inputs", async () => {
    const user = userEvent.setup();
    const { calls } = createFeedFetchMock();
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    renderWithProviders(
      <AppShell>
        <FlareFeedPage />
      </AppShell>,
    );

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    // j moves to second job
    await user.keyboard("j");
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Senior Network Telemetry Engineer",
      }),
    ).toBeInTheDocument();

    // k moves back to first job
    await user.keyboard("k");
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    // o opens posting URL
    await user.keyboard("o");
    expect(openSpy).toHaveBeenCalledWith(
      "https://boards.greenhouse.io/cloudflare/jobs/901",
      "_blank",
      "noopener,noreferrer",
    );

    // / focuses search and typing inside search does NOT trigger shortcuts
    await user.keyboard("/");
    const searchInput = screen.getByLabelText("Search roles");
    expect(searchInput).toHaveFocus();
    await user.type(searchInput, "eBPF");
    expect(searchInput).toHaveValue("eBPF");
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);

    // Clear search and blur
    await user.clear(searchInput);
    searchInput.blur();

    // Wait for search debounce to settle back to 2 roles
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    // Notes textarea suppresses shortcuts
    const notesBox = screen.getByLabelText("Notes");
    await user.click(notesBox);
    await user.type(notesBox, "jsax");
    expect(notesBox).toHaveValue("Ask recruiter about Toronto hybrid cadence.jsax");
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Save Notes" }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/jobs/job-green-1/status" &&
            (c.body as { notes?: string }).notes?.endsWith("jsax"),
        ),
      ).toBe(true),
    );

    // Blur notes before keyboard triage
    notesBox.blur();

    // ? toggles shortcuts modal, Esc closes it
    await user.keyboard("?");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Keyboard Shortcuts")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    // s saves selected job
    await user.keyboard("s");
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/jobs/job-green-1/status" &&
            (c.body as { triage_status?: string }).triage_status === "saved",
        ),
      ).toBe(true),
    );

    // After job-green-1 transitions out of Green Flares, job-green-2 becomes active; test 'a'
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Senior Network Telemetry Engineer",
      }),
    ).toBeInTheDocument();
    await user.keyboard("a");
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/jobs/job-green-2/status" &&
            (c.body as { triage_status?: string }).triage_status === "applied",
        ),
      ).toBe(true),
    );

    // Switch to Saved tab and test 'x' dismiss
    await user.click(screen.getByRole("tab", { name: /Saved/i }));
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
    await user.keyboard("x");
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "PATCH" &&
            c.url === "/api/v1/jobs/job-green-1/status" &&
            (c.body as { triage_status?: string }).triage_status === "dismissed",
        ),
      ).toBe(true),
    );
  });

  it("rolls back optimistic status update and surfaces alert when PATCH fails", async () => {
    const user = userEvent.setup();
    createFeedFetchMock({ failPatch: true });

    renderWithProviders(<FlareFeedPage />);

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    await user.keyboard("s");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Database unavailable");
    expect(
      screen.getByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
  });

  it("renders Remote and Hybrid workplace pills and filters via workplace_type", async () => {
    const user = userEvent.setup();
    const { calls } = createFeedFetchMock();

    renderWithProviders(<FlareFeedPage />);

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Hybrid").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Remote").length).toBeGreaterThan(0);

    await user.selectOptions(screen.getByLabelText("Filter by Workplace"), "remote");
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("workplace_type=remote"))).toBe(true),
    );
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Senior Network Telemetry Engineer",
      }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Remote").length).toBeGreaterThan(0);

    await user.selectOptions(screen.getByLabelText("Filter by Workplace"), "hybrid");
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("workplace_type=hybrid"))).toBe(true),
    );
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by Workplace"), "onsite");
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("workplace_type=onsite"))).toBe(true),
    );
    expect(await screen.findByText(/No roles match this view/i)).toBeInTheDocument();
    expect(
      screen.queryByText("On-site", { selector: "span" }),
    ).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by Workplace"), "");
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
    await waitFor(() => {
      const last = calls[calls.length - 1];
      expect(last.url).not.toContain("workplace_type=");
    });
  });
});
