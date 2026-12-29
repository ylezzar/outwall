import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { JobDetailResponse } from "../../api/types";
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

function createFeedFetchMock(
  options: {
    failPatch?: boolean;
    failBulkDismiss?: boolean;
    details?: Record<string, JobDetailResponse>;
  } = {},
) {
  const details = structuredClone(options.details ?? mockJobDetails);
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
      const requiresLeetcode = url.searchParams.get("requires_leetcode");
      const territoryId = url.searchParams.get("territory_id");
      const companyId = url.searchParams.get("company_id");
      const search = url.searchParams.get("search")?.toLowerCase();

      const sort = url.searchParams.get("sort");
      const filtered = Object.values(details)
        .filter((j) => (!flare ? true : j.flare === flare))
        .filter((j) => (!triage ? true : j.triage_status === triage))
        .filter((j) => (!salaryStatus ? true : j.salary_status === salaryStatus))
        .filter((j) => (!workplaceType ? true : j.workplace_type === workplaceType))
        .filter((j) =>
          requiresLeetcode === null
            ? true
            : Boolean(j.requires_leetcode) === (requiresLeetcode === "true"),
        )
        .filter((j) => (!territoryId ? true : j.matched_territory_id === territoryId))
        .filter((j) => (!companyId ? true : j.company_id === companyId))
        .filter((j) =>
          !search
            ? true
            : j.title.toLowerCase().includes(search) ||
              (j.description_text ?? "").toLowerCase().includes(search),
        );
      if (sort === "posted_desc") {
        filtered.sort((a, b) => {
          const aTime = a.posted_at ? new Date(a.posted_at).getTime() : null;
          const bTime = b.posted_at ? new Date(b.posted_at).getTime() : null;
          if (aTime === null && bTime !== null) return -1;
          if (aTime !== null && bTime === null) return 1;
          if (aTime !== null && bTime !== null && aTime !== bTime) {
            return bTime - aTime;
          }
          const seenDiff =
            new Date(b.first_seen_at).getTime() -
            new Date(a.first_seen_at).getTime();
          if (seenDiff !== 0) return seenDiff;
          return a.id.localeCompare(b.id);
        });
      }
      const items = filtered.map(toJobSummary);

      return jsonResp({
        total: items.length,
        limit: 50,
        offset: 0,
        items,
      });
    }

    if (url.pathname === "/api/v1/jobs/dismiss-bulk" && method === "POST") {
      if (options.failBulkDismiss) {
        return jsonResp({ detail: "Database unavailable" }, 500);
      }
      const flare = url.searchParams.get("flare");
      const triage = url.searchParams.get("triage_status");
      const salaryStatus = url.searchParams.get("salary_status");
      const workplaceType = url.searchParams.get("workplace_type");
      const requiresLeetcode = url.searchParams.get("requires_leetcode");
      const territoryId = url.searchParams.get("territory_id");
      const companyId = url.searchParams.get("company_id");
      const search = url.searchParams.get("search")?.toLowerCase();
      let dismissed = 0;
      for (const job of Object.values(details)) {
        if (job.triage_status !== "scored") continue;
        if (flare && job.flare !== flare) continue;
        if (triage && job.triage_status !== triage) continue;
        if (salaryStatus && job.salary_status !== salaryStatus) continue;
        if (workplaceType && job.workplace_type !== workplaceType) continue;
        if (
          requiresLeetcode !== null &&
          Boolean(job.requires_leetcode) !== (requiresLeetcode === "true")
        ) {
          continue;
        }
        if (territoryId && job.matched_territory_id !== territoryId) continue;
        if (companyId && job.company_id !== companyId) continue;
        if (
          search &&
          !job.title.toLowerCase().includes(search) &&
          !(job.description_text ?? "").toLowerCase().includes(search)
        ) {
          continue;
        }
        job.triage_status = "dismissed";
        dismissed += 1;
      }
      return jsonResp({ dismissed });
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
          c.url.includes("triage_status=scored") &&
          c.url.includes("sort=posted_desc"),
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
        calls.some(
          (c) =>
            c.url.includes("flare=amber") &&
            c.url.includes("triage_status=scored") &&
            c.url.includes("sort=posted_desc"),
        ),
      ).toBe(true),
    );

    await user.click(screen.getByRole("tab", { name: /Saved/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.url.includes("triage_status=saved") &&
            c.url.includes("sort=posted_desc"),
        ),
      ).toBe(true),
    );

    await user.click(screen.getByRole("tab", { name: /Applied/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.url.includes("triage_status=applied") &&
            c.url.includes("sort=posted_desc"),
        ),
      ).toBe(true),
    );

    await user.click(screen.getByRole("tab", { name: /Red Flares/i }));
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.url.includes("flare=red") &&
            c.url.includes("triage_status=scored") &&
            c.url.includes("sort=posted_desc"),
        ),
      ).toBe(true),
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

  it("shows formatted listed dates and undated labels in server order", async () => {
    const user = userEvent.setup();
    const details = structuredClone(mockJobDetails);
    details["job-green-2"].posted_at = null;
    const { calls } = createFeedFetchMock({ details });

    renderWithProviders(<FlareFeedPage />);

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Senior Network Telemetry Engineer",
      }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.url.includes("/api/v1/jobs?") &&
            c.url.includes("sort=posted_desc"),
        ),
      ).toBe(true),
    );
    const rowIds = Array.from(document.querySelectorAll("[data-job-id]")).map(
      (element) => element.getAttribute("data-job-id"),
    );
    expect(rowIds).toEqual(["job-green-2", "job-green-1"]);
    expect(
      screen.getAllByText("Date not listed").length,
    ).toBeGreaterThanOrEqual(1);

    await user.keyboard("j");
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText("Dec 14, 2026").length,
    ).toBeGreaterThanOrEqual(1);
  });

  it("shows Dismiss all only on triage tabs and disables it for empty results", async () => {
    const user = userEvent.setup();
    const details = structuredClone(mockJobDetails);
    delete details["job-red-1"];
    createFeedFetchMock({ details });

    renderWithProviders(<FlareFeedPage />);

    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Dismiss all/i }),
      ).toBeEnabled(),
    );

    await user.click(screen.getByRole("tab", { name: /Saved/i }));
    expect(
      screen.queryByRole("button", { name: /Dismiss all/i }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Applied/i }));
    expect(
      screen.queryByRole("button", { name: /Dismiss all/i }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Amber Flares/i }));
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Dismiss all/i }),
      ).toBeEnabled(),
    );

    await user.click(screen.getByRole("tab", { name: /Red Flares/i }));
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Dismiss all/i }),
      ).toBeDisabled(),
    );
  });

  it("opens a scoped dialog with Cancel focus and makes zero API calls on cancel or x", async () => {
    const user = userEvent.setup();
    const { calls } = createFeedFetchMock();

    renderWithProviders(<FlareFeedPage />);

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Dismiss all/i }));
    let dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText(
        /Dismiss 2 roles from Green Flares across all pages\./i,
      ),
    ).toBeInTheDocument();
    const cancelButton = within(dialog).getByRole("button", { name: "Cancel" });
    expect(cancelButton).toHaveFocus();

    const callsBefore = calls.length;
    await user.keyboard("x");
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(calls.slice(callsBefore).some((c) => c.method !== "GET")).toBe(
      false,
    );

    await user.click(screen.getByRole("button", { name: /Dismiss all/i }));
    dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(calls.slice(callsBefore).some((c) => c.method !== "GET")).toBe(
      false,
    );
  });

  it("confirms dismiss with active filters and shows the server dismissed count", async () => {
    const user = userEvent.setup();
    const { calls } = createFeedFetchMock();

    renderWithProviders(<FlareFeedPage />);
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by Company"), "apple");
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Senior Network Telemetry Engineer",
      }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(calls.some((c) => c.url.includes("company_id=apple"))).toBe(true),
    );

    await user.click(screen.getByRole("button", { name: /Dismiss all/i }));
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText(
        /Dismiss 1 role from Green Flares with these active filters:/i,
      ),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("Company: Apple")).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Cancel" }),
    ).toHaveFocus();

    await user.click(
      within(dialog).getByRole("button", { name: "Dismiss 1 role" }),
    );

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url.includes("/api/v1/jobs/dismiss-bulk") &&
            c.url.includes("flare=green") &&
            c.url.includes("triage_status=scored") &&
            c.url.includes("company_id=apple"),
        ),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Dismissed 1 role from Green Flares.",
    );
    expect(
      await screen.findByText(/No roles match this view/i),
    ).toBeInTheDocument();
  });

  it("keeps the dialog open with an alert when bulk dismiss fails", async () => {
    const user = userEvent.setup();
    createFeedFetchMock({ failBulkDismiss: true });

    renderWithProviders(<FlareFeedPage />);
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Dismiss all/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Dismiss 2 roles" }),
    );
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent("Database unavailable");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
  });

  it("renders LeetCode badges, filters with Hide LeetCode, and propagates to Dismiss all", async () => {
    const user = userEvent.setup();
    const { calls } = createFeedFetchMock();

    renderWithProviders(<FlareFeedPage />);

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();

    const nonLcRow = document.querySelector("[data-job-id='job-green-1']")!;
    const lcRow = document.querySelector("[data-job-id='job-green-2']")!;
    expect(within(nonLcRow as HTMLElement).queryByText("LeetCode")).not.toBeInTheDocument();
    expect(within(lcRow as HTMLElement).getByText("LeetCode")).toBeInTheDocument();

    // Selecting the LeetCode job renders the badge in the inspector header too.
    await user.click(lcRow as HTMLElement);
    const headings = await screen.findAllByRole("heading", {
      level: 2,
      name: "Senior Network Telemetry Engineer",
    });
    expect(headings.length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("LeetCode").length).toBeGreaterThanOrEqual(2);

    // Toggling Hide LeetCode sends requires_leetcode=false and updates the list.
    const hideBtn = screen.getByRole("button", { name: "Hide LeetCode" });
    expect(hideBtn).toHaveAttribute("aria-pressed", "false");
    await user.click(hideBtn);
    expect(hideBtn).toHaveAttribute("aria-pressed", "true");

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "GET" &&
            c.url.includes("/api/v1/jobs?") &&
            c.url.includes("requires_leetcode=false") &&
            c.url.includes("offset=0"),
        ),
      ).toBe(true),
    );
    expect(document.querySelector("[data-job-id='job-green-2']")).not.toBeInTheDocument();
    expect(document.querySelector("[data-job-id='job-green-1']")).toBeInTheDocument();

    // Dismiss all dialog shows the scope label and forwards requires_leetcode=false.
    await user.click(screen.getByRole("button", { name: /Dismiss all/i }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("LeetCode: Hidden")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Dismiss 1 role" }));

    await waitFor(() =>
      expect(
        calls.some(
          (c) =>
            c.method === "POST" &&
            c.url.includes("/api/v1/jobs/dismiss-bulk") &&
            c.url.includes("requires_leetcode=false"),
        ),
      ).toBe(true),
    );

    // Clear resets Hide LeetCode.
    await user.click(screen.getByRole("button", { name: /Clear/i }));
    expect(hideBtn).toHaveAttribute("aria-pressed", "false");
  });
});
