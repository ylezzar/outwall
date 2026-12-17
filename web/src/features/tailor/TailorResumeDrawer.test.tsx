import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { TailorSessionResponse } from "../../api/types";
import {
  mockCompanies,
  mockHealth,
  mockJobDetails,
  mockTailorSessionAwaiting,
  mockTailorSessionCompleted,
  mockTailorSessionZeroGapCompleted,
  mockTerritories,
  toJobSummary,
} from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { FlareFeedPage } from "../flare-feed/FlareFeedPage";
import { TailorResumeDrawer } from "./TailorResumeDrawer";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("TailorResumeDrawer", () => {
  it("runs 3-step Skill Check -> Generating -> Review & Apply and marks job applied", async () => {
    const user = userEvent.setup();
    const calls: Array<{ method: string; url: string; body?: unknown }> = [];
    const job = structuredClone(mockJobDetails["job-green-1"]);
    const sessions: TailorSessionResponse[] = [];
    let currentSession = structuredClone(mockTailorSessionAwaiting);

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const urlStr = typeof input === "string" ? input : input.toString();
        const url = new URL(urlStr, "http://localhost");
        const method = (init?.method ?? "GET").toUpperCase();
        const body = init?.body ? JSON.parse(String(init.body)) : undefined;
        calls.push({ method, url: url.pathname, body });

        if (url.pathname === `/api/v1/jobs/${job.id}/tailor/sessions` && method === "GET") {
          return jsonResp(sessions);
        }
        if (url.pathname === `/api/v1/jobs/${job.id}/tailor/sessions` && method === "POST") {
          sessions.push(currentSession);
          return jsonResp(currentSession, 201);
        }
        if (
          url.pathname === `/api/v1/tailor/sessions/${currentSession.id}/confirm` &&
          method === "POST"
        ) {
          currentSession = structuredClone(mockTailorSessionCompleted);
          sessions.splice(0, sessions.length, currentSession);
          return jsonResp(currentSession);
        }
        if (url.pathname === `/api/v1/jobs/${job.id}/status` && method === "PATCH") {
          job.triage_status = body.triage_status;
          job.applied_tailor_session_id = body.applied_tailor_session_id;
          return jsonResp(job);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<TailorResumeDrawer job={job} onClose={vi.fn()} />);

    // Step 1: Skill Check cards appear
    expect(await screen.findByText("Wireshark")).toBeInTheDocument();
    expect(screen.getByText("BGP")).toBeInTheDocument();
    expect(screen.getByText("Kubernetes")).toBeInTheDocument();

    const wsCard = screen.getByRole("region", { name: "Skill check: Wireshark" });
    await user.click(within(wsCard).getByRole("button", { name: "Yes, I have this" }));
    await user.type(
      within(wsCard).getByLabelText("Wireshark 1-line detail"),
      "Used Wireshark to inspect NIC driver packet drops",
    );

    const bgpCard = screen.getByRole("region", { name: "Skill check: BGP" });
    await user.click(within(bgpCard).getByRole("button", { name: "Adjacent (Prep only)" }));
    await user.type(
      within(bgpCard).getByLabelText("BGP interview prep note"),
      "Built Anycast health checks alongside BGP teams",
    );

    const k8sCard = screen.getByRole("region", { name: "Skill check: Kubernetes" });
    await user.click(within(k8sCard).getByRole("button", { name: "No" }));

    await user.click(screen.getByRole("button", { name: /Generate 1-Page Resume/i }));

    // Confirm payload sent properly
    await waitFor(() => {
      const confirmCall = calls.find((c) => c.url.endsWith("/confirm"));
      expect(confirmCall).toBeDefined();
      expect(confirmCall?.body).toEqual({
        answers: [
          {
            question_id: "gap-1",
            status: "confirmed",
            user_context: "Used Wireshark to inspect NIC driver packet drops",
            save_to_dossier: true,
            remember_non_experience: false,
          },
          {
            question_id: "gap-2",
            status: "adjacent",
            user_context: "Built Anycast health checks alongside BGP teams",
            save_to_dossier: false,
            remember_non_experience: false,
          },
          {
            question_id: "gap-3",
            status: "none",
            user_context: null,
            save_to_dossier: false,
            remember_non_experience: true,
          },
        ],
      });
    });

    // Step 3: Review & Apply -> PDF preview, Download, Talking Points, Mark Applied
    const iframe = await screen.findByTitle("Tailored 1-Page Resume Preview");
    expect(iframe).toHaveAttribute(
      "src",
      `/api/v1/tailor/sessions/${mockTailorSessionCompleted.id}/pdf`,
    );

    const downloadLink = screen.getByRole("link", {
      name: /Download Jane_Doe_Resume\.pdf/i,
    });
    expect(downloadLink).toHaveAttribute(
      "href",
      `/api/v1/tailor/sessions/${mockTailorSessionCompleted.id}/pdf?download=true`,
    );
    expect(downloadLink).toHaveAttribute("download", "Jane_Doe_Resume.pdf");

    await user.click(screen.getByRole("tab", { name: /Interview Talking Points/i }));
    expect(await screen.findByText("Matched Keywords")).toBeInTheDocument();
    expect(screen.getByText("Wireshark")).toBeInTheDocument();
    expect(screen.getByText(/Anycast edge health-check automation/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Mark Applied/i }));
    await waitFor(() => {
      const patchCall = calls.find((c) => c.method === "PATCH");
      expect(patchCall?.body).toEqual({
        triage_status: "applied",
        applied_tailor_session_id: mockTailorSessionCompleted.id,
      });
    });
  });

  it("skips Skill Check straight to Review & Apply when 0 gaps are returned", async () => {
    const job = structuredClone(mockJobDetails["job-green-2"]);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.pathname === `/api/v1/jobs/${job.id}/tailor/sessions` && method === "GET") {
          return jsonResp([]);
        }
        if (url.pathname === `/api/v1/jobs/${job.id}/tailor/sessions` && method === "POST") {
          return jsonResp(mockTailorSessionZeroGapCompleted, 201);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<TailorResumeDrawer job={job} onClose={vi.fn()} />);

    expect(await screen.findByTitle("Tailored 1-Page Resume Preview")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Generate 1-Page Resume/i })).not.toBeInTheDocument();
  });

  it("suppresses Flare Feed single-key triage shortcuts while dialog is open", async () => {
    const user = userEvent.setup();
    const details = structuredClone(mockJobDetails);
    const patchCalls: Array<unknown> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.pathname === "/health") return jsonResp(mockHealth);
        if (url.pathname === "/api/v1/companies") return jsonResp(mockCompanies);
        if (url.pathname === "/api/v1/territories") return jsonResp(mockTerritories);
        if (url.pathname === "/api/v1/jobs" && method === "GET") {
          const items = Object.values(details)
            .filter((j) => j.flare === "green" && j.triage_status === "scored")
            .map(toJobSummary);
          return jsonResp({ total: items.length, limit: 50, offset: 0, items });
        }
        if (url.pathname === "/api/v1/jobs/job-green-1" && method === "GET") {
          return jsonResp(details["job-green-1"]);
        }
        if (url.pathname === "/api/v1/jobs/job-green-1/tailor/sessions" && method === "GET") {
          return jsonResp([]);
        }
        if (url.pathname === "/api/v1/jobs/job-green-1/tailor/sessions" && method === "POST") {
          return jsonResp(mockTailorSessionAwaiting, 201);
        }
        if (url.pathname.endsWith("/status") && method === "PATCH") {
          patchCalls.push(init?.body);
          return jsonResp(details["job-green-1"]);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<FlareFeedPage />);

    const tailorBtn = await screen.findByRole("button", { name: /Tailor Resume/i });
    await user.click(tailorBtn);

    const dialog = await screen.findByRole("dialog");
    const wsCard = await within(dialog).findByRole("region", {
      name: "Skill check: Wireshark",
    });
    await user.click(within(wsCard).getByRole("button", { name: "Yes, I have this" }));
    const input = within(wsCard).getByLabelText("Wireshark 1-line detail");
    await user.type(input, "jksaxo");

    expect(input).toHaveValue("jksaxo");
    expect(patchCalls).toHaveLength(0);
    expect(
      within(dialog).getByRole("heading", {
        level: 2,
        name: "Staff Kernel & eBPF Systems Engineer",
      }),
    ).toBeInTheDocument();
  });
});
