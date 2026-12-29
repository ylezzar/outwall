import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import {
  mockCompanies,
  mockCompanyCheckResponse,
  mockDossier,
  mockDossierYamlExport,
  mockExpeditionScoreResponse,
  mockExpeditions,
  mockHealth,
  mockJobDetails,
  mockMinimalPdfText,
  mockSchedule,
  mockScoringQueueIdle,
  mockScoringQueueRunning,
  mockTailorSessionAwaiting,
  mockTailorSessionCompleted,
  mockTerritories,
  mockTestNotificationResponse,
  sampleValidYaml,
  toJobSummary,
} from "../src/test/fixtures";

async function installMockApi(
  page: Page,
  options: { details?: typeof mockJobDetails } = {},
) {
  const details = structuredClone(options.details ?? mockJobDetails);
  const companies = structuredClone(mockCompanies);
  const expeditions = structuredClone(mockExpeditions);
  let territories = structuredClone(mockTerritories);
  let dossier = structuredClone(mockDossier);
  let scoringQueue = structuredClone(mockScoringQueueIdle);
  let schedule = structuredClone(mockSchedule);
  const tailorSessionsByJob: Record<string, Array<typeof mockTailorSessionCompleted>> = {};

  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());

    // Hard guardrail: block any non-localhost external network requests
    if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") {
      await route.abort();
      return;
    }

    const method = route.request().method().toUpperCase();
    const pathname = url.pathname;

    if (pathname === "/health") {
      await route.fulfill({ json: mockHealth });
      return;
    }

    if (pathname === "/api/v1/companies" && method === "GET") {
      await route.fulfill({ json: companies });
      return;
    }

    if (pathname === "/api/v1/companies" && method === "POST") {
      const body = route.request().postDataJSON() as (typeof mockCompanies)[number];
      const created = {
        ...body,
        last_checked_at: null,
        last_error: null,
      };
      companies.push(created);
      await route.fulfill({ status: 201, json: created });
      return;
    }

    if (pathname === "/api/v1/companies/parse-url" && method === "POST") {
      const body = route.request().postDataJSON() as { url?: string };
      if (String(body.url ?? "").includes("boards.greenhouse.io/stripe")) {
        await route.fulfill({
          json: {
            id: "stripe",
            name: "Stripe",
            connector_type: "greenhouse",
            connector_config_json: { board_token: "stripe" },
            broad_portal: false,
          },
        });
        return;
      }
      await route.fulfill({
        status: 422,
        json: { detail: "Unsupported career URL host." },
      });
      return;
    }

    if (pathname === "/api/v1/companies/test" && method === "POST") {
      await route.fulfill({
        json: {
          ok: true,
          sample_count: 12,
          note: "Greenhouse board returned 12 postings",
          error: null,
        },
      });
      return;
    }

    if (pathname === "/api/v1/companies/check" && method === "POST") {
      await route.fulfill({ json: mockCompanyCheckResponse });
      return;
    }

    if (pathname.startsWith("/api/v1/companies/") && method === "PATCH") {
      const cid = pathname.split("/").pop()!;
      const body = route.request().postDataJSON() as Record<string, unknown>;
      const target = companies.find((c) => c.id === cid);
      if (target) {
        Object.assign(target, body);
      }
      await route.fulfill({ json: target });
      return;
    }

    if (pathname.startsWith("/api/v1/companies/") && method === "DELETE") {
      const cid = pathname.split("/").pop()!;
      const idx = companies.findIndex((c) => c.id === cid);
      if (idx !== -1) {
        companies.splice(idx, 1);
      }
      await route.fulfill({ status: 204, body: "" });
      return;
    }

    if (pathname === "/api/v1/territories" && method === "GET") {
      await route.fulfill({ json: territories });
      return;
    }

    if (pathname === "/api/v1/territories" && method === "PUT") {
      const body = route.request().postDataJSON() as {
        territories: Array<Record<string, unknown>>;
      };
      territories = body.territories.map((t, idx) => ({
        id: `terr-${idx}`,
        user_id: "local-default",
        slug: String(t.slug),
        label: String(t.label),
        country: String(t.country),
        currency: String(t.currency),
        min_base_salary: Number(t.min_base_salary),
        priority: Number(t.priority),
        patterns_json: (t.patterns_json as string[]) ?? [],
        exclude_patterns_json: (t.exclude_patterns_json as string[]) ?? [],
        ambiguous_city_json: {},
        state_abbrev: (t.state_abbrev as string | null) ?? null,
        remote_only: Boolean(t.remote_only),
      }));
      await route.fulfill({ json: territories });
      return;
    }

    if (pathname === "/api/v1/expeditions" && method === "GET") {
      await route.fulfill({ json: expeditions });
      return;
    }

    if (pathname === "/api/v1/expeditions" && method === "POST") {
      const body = route.request().postDataJSON() as {
        company_ids?: string[] | null;
      };
      const created = {
        ...expeditions[0],
        id: "exp-200",
        company_ids: body.company_ids ?? ["apple", "cloudflare"],
        raw_fetched: 95,
        new_unseen: 33,
        territory_matched: 16,
        passed_pre_filter: 10,
        salary_rejected: 2,
        ready_for_flare: 8,
        queued_for_scoring: 8,
        scoring: null,
      };
      details["job-pending-200"] = {
        ...structuredClone(mockJobDetails["job-green-1"]),
        id: "job-pending-200",
        external_id: "APPL-999",
        title: "Pending Kernel Role",
        triage_status: "pending_flare",
        flare: null,
        ai_score: null,
        landing_odds: null,
        scored_at: null,
      };
      expeditions.unshift(created);
      await route.fulfill({ status: 201, json: created });
      return;
    }

    if (pathname.endsWith("/score") && method === "POST") {
      await route.fulfill({ json: mockExpeditionScoreResponse });
      return;
    }

    if (pathname === "/api/v1/jobs" && method === "GET") {
      const flare = url.searchParams.get("flare");
      const triage = url.searchParams.get("triage_status");
      const salaryStatus = url.searchParams.get("salary_status");
      const workplaceType = url.searchParams.get("workplace_type");
      const requiresLeetcode = url.searchParams.get("requires_leetcode");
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

      await route.fulfill({
        json: { total: items.length, limit: 50, offset: 0, items },
      });
      return;
    }

    if (pathname === "/api/v1/jobs/dismiss-bulk" && method === "POST") {
      const flare = url.searchParams.get("flare");
      const triage = url.searchParams.get("triage_status");
      const salaryStatus = url.searchParams.get("salary_status");
      const workplaceType = url.searchParams.get("workplace_type");
      const requiresLeetcode = url.searchParams.get("requires_leetcode");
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
      await route.fulfill({ json: { dismissed } });
      return;
    }

    const detailMatch = pathname.match(/^\/api\/v1\/jobs\/([^/]+)$/);
    if (detailMatch && method === "GET") {
      const job = details[detailMatch[1]];
      await route.fulfill(
        job ? { json: job } : { status: 404, json: { detail: "Not found" } },
      );
      return;
    }

    const statusMatch = pathname.match(/^\/api\/v1\/jobs\/([^/]+)\/status$/);
    if (statusMatch && method === "PATCH") {
      const target = details[statusMatch[1]];
      if (!target) {
        await route.fulfill({ status: 404, json: { detail: "Not found" } });
        return;
      }
      const body = route.request().postDataJSON() as {
        triage_status?: string;
        notes?: string;
        applied_tailor_session_id?: string | null;
      };
      if (body.triage_status) target.triage_status = body.triage_status;
      if (body.notes !== undefined) target.notes = body.notes;
      if (body.applied_tailor_session_id !== undefined) {
        target.applied_tailor_session_id = body.applied_tailor_session_id;
      }
      await route.fulfill({ json: target });
      return;
    }

    const tailorListMatch = pathname.match(/^\/api\/v1\/jobs\/([^/]+)\/tailor\/sessions$/);
    if (tailorListMatch && method === "GET") {
      await route.fulfill({ json: tailorSessionsByJob[tailorListMatch[1]] ?? [] });
      return;
    }
    if (tailorListMatch && method === "POST") {
      const jobId = tailorListMatch[1];
      const created = { ...structuredClone(mockTailorSessionAwaiting), job_id: jobId };
      tailorSessionsByJob[jobId] = [created as typeof mockTailorSessionCompleted];
      await route.fulfill({ status: 201, json: created });
      return;
    }

    const tailorConfirmMatch = pathname.match(/^\/api\/v1\/tailor\/sessions\/([^/]+)\/confirm$/);
    if (tailorConfirmMatch && method === "POST") {
      const sessionId = tailorConfirmMatch[1];
      const completed = { ...structuredClone(mockTailorSessionCompleted), id: sessionId };
      const targetJob = details[completed.job_id];
      if (targetJob) {
        targetJob.tailored_resume_count = (targetJob.tailored_resume_count ?? 0) + 1;
      }
      tailorSessionsByJob[completed.job_id] = [completed];
      await route.fulfill({ json: completed });
      return;
    }

    const tailorDetailMatch = pathname.match(/^\/api\/v1\/tailor\/sessions\/([^/]+)$/);
    if (tailorDetailMatch && method === "GET") {
      await route.fulfill({ json: mockTailorSessionCompleted });
      return;
    }

    const tailorPdfMatch = pathname.match(/^\/api\/v1\/tailor\/sessions\/([^/]+)\/pdf$/);
    if (tailorPdfMatch && method === "GET") {
      const isDownload = url.searchParams.get("download") === "true";
      await route.fulfill({
        status: 200,
        headers: {
          "Content-Type": "application/pdf",
          "Content-Disposition": `${isDownload ? "attachment" : "inline"}; filename="Jane_Doe_Resume.pdf"`,
        },
        body: Buffer.from(mockMinimalPdfText, "utf-8"),
      });
      return;
    }

    if (pathname === "/api/v1/dossier" && method === "GET") {
      await route.fulfill({ json: dossier });
      return;
    }

    if (pathname === "/api/v1/dossier" && method === "PUT") {
      const body = route.request().postDataJSON() as typeof mockDossier;
      const effYoe =
        body.years_of_experience != null
          ? Math.floor(Number(body.years_of_experience) + 0.5)
          : dossier.effective_years_of_experience;
      dossier = {
        ...dossier,
        ...body,
        effective_years_of_experience: effYoe,
        updated_at: "2026-12-15T22:30:00Z",
      };
      await route.fulfill({ json: dossier });
      return;
    }

    if (pathname === "/api/v1/dossier" && method === "PATCH") {
      const body = route.request().postDataJSON() as {
        non_experience_guardrails?: typeof mockDossier.non_experience_guardrails;
      };
      if (body.non_experience_guardrails) {
        dossier = {
          ...dossier,
          non_experience_guardrails: [
            ...dossier.non_experience_guardrails,
            ...body.non_experience_guardrails,
          ],
        };
      }
      await route.fulfill({ json: dossier });
      return;
    }

    if (pathname === "/api/v1/dossier/export-yaml" && method === "GET") {
      await route.fulfill({ json: mockDossierYamlExport });
      return;
    }

    if (pathname === "/api/v1/dossier/import-yaml" && method === "POST") {
      const body = route.request().postDataJSON() as { yaml_content: string };
      if (body.yaml_content.includes("invalid: [")) {
        await route.fulfill({
          status: 422,
          json: { detail: "Malformed YAML syntax" },
        });
        return;
      }
      dossier = {
        ...dossier,
        headline: "Principal Platform Architect",
        updated_at: "2026-12-15T22:31:00Z",
      };
      await route.fulfill({ json: dossier });
      return;
    }

    if (pathname === "/api/v1/scoring/queue" && method === "GET") {
      await route.fulfill({ json: scoringQueue });
      return;
    }

    if (pathname === "/api/v1/scoring/score-all" && method === "POST") {
      scoringQueue = structuredClone(mockScoringQueueRunning);
      await route.fulfill({
        status: 202,
        json: {
          status: "accepted",
          enqueued_count: 12,
          total_pending_backlog: 12,
          queue: scoringQueue,
        },
      });
      return;
    }

    if (pathname === "/api/v1/scoring/queue/pause" && method === "POST") {
      scoringQueue = { ...scoringQueue, paused: true, status: "paused" };
      await route.fulfill({ json: scoringQueue });
      return;
    }

    if (pathname === "/api/v1/scoring/queue/resume" && method === "POST") {
      scoringQueue = structuredClone(mockScoringQueueRunning);
      await route.fulfill({ json: scoringQueue });
      return;
    }

    if (pathname === "/api/v1/schedule" && method === "GET") {
      await route.fulfill({ json: schedule });
      return;
    }

    if (pathname === "/api/v1/schedule" && method === "PUT") {
      const body = route.request().postDataJSON() as typeof mockSchedule;
      schedule = {
        ...schedule,
        ...body,
        next_run_at: "2026-12-18T13:30:00Z",
      };
      await route.fulfill({ json: schedule });
      return;
    }

    if (pathname === "/api/v1/notifications/test" && method === "POST") {
      await route.fulfill({ json: mockTestNotificationResponse });
      return;
    }

    await route.continue();
  });
}

test("Scout HQ E2E smoke test across all 4 views, shortcuts, and PWA metadata", async ({
  page,
  context,
}) => {
  await installMockApi(page);

  await page.goto("/");

  // 1. Flare Feed & Inspector + Keyboard Shortcuts
  await expect(
    page.getByRole("heading", { level: 2, name: "Staff Kernel & eBPF Systems Engineer" }),
  ).toBeVisible();
  await expect(page.getByText(/Direct overlap with production eBPF\/XDP/i)).toBeVisible();
  await expect(page.locator("span", { hasText: /^Hybrid$/ }).first()).toBeVisible();

  // Workplace pill + Workplace dropdown wired to workplace_type
  await page.getByLabel("Filter by Workplace").selectOption("remote");
  await expect(
    page.getByRole("heading", { level: 2, name: "Senior Network Telemetry Engineer" }),
  ).toBeVisible();
  await expect(page.locator("span", { hasText: /^Remote$/ }).first()).toBeVisible();
  await page.getByLabel("Filter by Workplace").selectOption("onsite");
  await expect(page.getByText(/No roles match this view/i)).toBeVisible();
  await page.getByLabel("Filter by Workplace").selectOption("");
  await expect(
    page.getByRole("heading", { level: 2, name: "Staff Kernel & eBPF Systems Engineer" }),
  ).toBeVisible();

  await page.keyboard.press("j");
  await expect(
    page.getByRole("heading", { level: 2, name: "Senior Network Telemetry Engineer" }),
  ).toBeVisible();

  await page.keyboard.press("s");
  await page.getByRole("tab", { name: /Saved/i }).click();
  await expect(page.getByText("Senior Network Telemetry Engineer").first()).toBeVisible();

  // 1b. Resume Tailoring Studio 3-step flow on remaining Green Flare
  await page.getByRole("tab", { name: /Green Flares/i }).click();
  await expect(
    page.getByRole("heading", { level: 2, name: "Staff Kernel & eBPF Systems Engineer" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Tailor Resume/i }).click();
  const tailorDialog = page.getByRole("dialog");
  await expect(tailorDialog.getByRole("heading", { name: "Wireshark" })).toBeVisible();

  await tailorDialog
    .getByRole("region", { name: "Skill check: Wireshark" })
    .getByRole("button", { name: "Yes, I have this" })
    .click();
  await tailorDialog
    .getByRole("region", { name: "Skill check: BGP" })
    .getByRole("button", { name: "Adjacent (Prep only)" })
    .click();
  await tailorDialog
    .getByRole("region", { name: "Skill check: Kubernetes" })
    .getByRole("button", { name: "No" })
    .click();

  await tailorDialog.getByRole("button", { name: /Generate 1-Page Resume/i }).click();
  await expect(tailorDialog.getByTitle("Tailored 1-Page Resume Preview")).toBeVisible();
  await expect(
    tailorDialog.getByRole("link", { name: /Download Jane_Doe_Resume\.pdf/i }),
  ).toBeVisible();

  await tailorDialog.getByRole("tab", { name: /Interview Talking Points/i }).click();
  await expect(tailorDialog.getByText("Matched Keywords")).toBeVisible();

  await tailorDialog.getByRole("button", { name: /Mark Applied/i }).click();
  await tailorDialog.getByRole("button", { name: /Close Tailoring Studio/i }).click();

  await page.getByRole("tab", { name: /Applied/i }).click();
  await expect(page.getByText("Applied w/ Tailored")).toBeVisible();

  // 2. Expeditions + Score All Pending + Live Queue Pause/Resume
  await page.getByRole("link", { name: /Expeditions/i }).first().click();
  await expect(page.getByRole("heading", { name: "Expeditions & Sources" })).toBeVisible();
  await page.getByRole("button", { name: /Launch Expedition/i }).click();
  await expect(page.getByText("95", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Score All Pending/i }).click();
  await expect(page.getByText(/Background Scoring Active/i)).toBeVisible();
  await page.getByRole("button", { name: /Pause Queue/i }).click();
  await expect(page.getByText(/Scoring Queue Paused/i)).toBeVisible();
  await page.getByRole("button", { name: /Resume Queue/i }).click();
  await expect(page.getByText(/Background Scoring Active/i)).toBeVisible();
  await page.getByRole("button", { name: /Check Sources/i }).click();
  await expect(page.getByText(/OK \(20 samples\)/i)).toBeVisible();

  // 2b. Add, Test, Edit, and Delete Company Portal
  await page.getByRole("button", { name: /Add Company/i }).click();
  const addDialog = page.getByRole("dialog");
  await addDialog
    .getByLabel("Career portal URL")
    .fill("https://boards.greenhouse.io/stripe");
  await addDialog.getByRole("button", { name: /Auto-Fill/i }).click();
  await expect(addDialog.getByLabel("Company Name")).toHaveValue("Stripe");
  await addDialog.getByRole("button", { name: /Test Connection/i }).click();
  await expect(addDialog.getByText(/Connection OK \(12 sample postings\)/i)).toBeVisible();
  await addDialog.getByRole("button", { name: /Save Company/i }).click();
  await expect(page.getByText("Stripe", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Edit Stripe" }).click();
  const editDialog = page.getByRole("dialog");
  await expect(editDialog.getByLabel("Company ID Slug")).toBeDisabled();
  await editDialog.getByLabel("Company Name").fill("Stripe Inc");
  await editDialog.getByRole("button", { name: /Save Changes/i }).click();
  await expect(page.getByText("Stripe Inc", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Delete Stripe Inc" }).click();
  const deleteDialog = page.getByRole("dialog");
  await expect(deleteDialog.getByText(/cascades to delete all of its ingested jobs/i)).toBeVisible();
  await deleteDialog.getByRole("button", { name: /Delete Company/i }).click();
  await expect(page.getByText("Stripe Inc", { exact: true })).toHaveCount(0);

  // 3. Territories & Comp Floors
  await page.getByRole("link", { name: /Territories/i }).first().click();
  await expect(
    page.getByRole("heading", { name: "Territories & Comp Floors" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /Add Remote - Canada/i })).toBeVisible();
  await page.getByRole("button", { name: /Add Remote - Canada/i }).click();
  await expect(page.getByRole("button", { name: /Add Remote - Canada/i })).toHaveCount(0);
  const remoteCanadaCard = page.getByRole("region", { name: "Territory Remote - Canada" });
  await expect(remoteCanadaCard.getByLabel("Remote Only")).toBeChecked();
  await expect(remoteCanadaCard.getByText("Remote Only").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /Add Remote - US/i })).toBeVisible();
  await page.getByRole("button", { name: /Add Remote - US/i }).click();
  await expect(page.getByRole("button", { name: /Add Remote - US/i })).toHaveCount(0);
  const remoteUsCard = page.getByRole("region", { name: "Territory Remote - US" });
  await expect(remoteUsCard.getByLabel("Remote Only")).toBeChecked();
  await expect(remoteUsCard.getByText("Remote Only").first()).toBeVisible();
  await expect(remoteUsCard.getByLabel(/Match Patterns/i)).toHaveValue(/united states/);
  const torontoCard = page.getByRole("region", { name: "Territory Toronto / GTA (ON)" });
  await torontoCard.getByLabel("Remote Only").check();
  await expect(torontoCard.getByText("Remote Only").first()).toBeVisible();
  const floorInput = page.locator("#terr-floor-0");
  await floorInput.fill("210000");
  await page.getByRole("button", { name: /Save Territories/i }).click();
  await expect(page.getByText(/Saved 4 territories/i)).toBeVisible();
  await expect(torontoCard.getByText("Remote Only").first()).toBeVisible();

  // 4. Dossier & YAML import + Experience & Seniority Guardrails
  await page.getByRole("link", { name: /Dossier/i }).first().click();
  await expect(page.getByRole("heading", { name: "Candidate Dossier" })).toBeVisible();
  await page.getByLabel("YAML content").fill(sampleValidYaml);
  await page.getByRole("button", { name: /Import YAML/i }).click();
  await expect(page.locator("#dossier-headline")).toHaveValue("Principal Platform Architect");
  await expect(
    page.getByRole("heading", { name: "Experience & Seniority Guardrails" }),
  ).toBeVisible();
  await expect(page.getByText("Green: 0–8 yrs")).toBeVisible();
  await expect(page.getByText("Amber: 9–10 yrs")).toBeVisible();
  await expect(page.getByText("Red: 11+ yrs")).toBeVisible();
  await page.locator("#dossier-yoe-amber-overage").fill("1");
  await page.getByRole("button", { name: /Save Dossier/i }).click();
  await expect(
    page.getByRole("alert").filter({
      hasText: /Max Amber stretch must be greater than or equal to Max Green stretch/i,
    }),
  ).toBeVisible();
  await page.locator("#dossier-yoe-override").fill("5.75");
  await page.locator("#dossier-yoe-amber-overage").fill("4");
  await page.getByRole("button", { name: /Save Dossier/i }).click();
  await expect(page.getByText("Dossier saved.")).toBeVisible();
  await expect(page.getByText("Green: 0–8 yrs")).toBeVisible();
  await expect(page.getByText("Amber: 9–10 yrs")).toBeVisible();
  await expect(page.getByText("Red: 11+ yrs")).toBeVisible();

  // Export Master YAML downloads the returned YAML file.
  const [exportDownload] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /Export Master YAML/i }).click(),
  ]);
  expect(exportDownload.suggestedFilename()).toBe("master_experience.yaml");
  const exportPath = await exportDownload.path();
  expect(exportPath).toBeTruthy();
  expect(readFileSync(exportPath!, "utf-8")).toBe(mockDossierYamlExport.yaml_content);
  await expect(page.getByText("Downloaded master_experience.yaml.")).toBeVisible();

  // 4b. Settings, Schedule Save & Test Notification
  await page.getByRole("link", { name: /Settings/i }).first().click();
  await expect(page.getByRole("heading", { name: "Automation & Settings" })).toBeVisible();
  await page.getByRole("button", { name: /Weekdays 8:30 AM/i }).click();
  await page.getByRole("button", { name: /Save Schedule/i }).click();
  await expect(page.getByText(/Schedule saved\./i)).toBeVisible();
  await page.getByRole("button", { name: /Send Test Notification/i }).click();
  await expect(page.getByText(/Sent 2\/2 configured channel/i)).toBeVisible();

  // 5. PWA Manifest, Icons, Apple Meta Tags, and Offline Banner
  const manifestRes = await page.request.get("/manifest.webmanifest");
  expect(manifestRes.status()).toBe(200);
  const manifest = await manifestRes.json();
  expect(manifest.name).toBe("Outwall");
  expect(manifest.display).toBe("standalone");
  for (const icon of manifest.icons as Array<{ src: string }>) {
    const iconRes = await page.request.get(icon.src);
    expect(iconRes.status()).toBe(200);
  }
  const appleIconRes = await page.request.get("/icons/apple-touch-icon-180.png");
  expect(appleIconRes.status()).toBe(200);
  await expect(page.locator('meta[name="apple-mobile-web-app-capable"]')).toHaveAttribute(
    "content",
    "yes",
  );

  await context.setOffline(true);
  await expect(page.getByText(/You are offline/i)).toBeVisible();
  await context.setOffline(false);
});

test("Dossier export shows an API error and preserves the Dossier and import draft", async ({
  page,
}) => {
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") {
      await route.abort();
      return;
    }
    const method = route.request().method().toUpperCase();
    if (url.pathname === "/health" && method === "GET") {
      await route.fulfill({ json: mockHealth });
      return;
    }
    if (url.pathname === "/api/v1/dossier" && method === "GET") {
      await route.fulfill({ json: mockDossier });
      return;
    }
    if (url.pathname === "/api/v1/dossier/export-yaml" && method === "GET") {
      await route.fulfill({
        status: 404,
        json: { detail: "Dossier not configured for current user." },
      });
      return;
    }
    if (url.pathname.startsWith("/api/")) {
      await route.fulfill({ status: 404, json: { detail: "Not mocked" } });
      return;
    }
    await route.continue();
  });

  await page.goto("/");
  await page.getByRole("link", { name: /Dossier/i }).first().click();
  await expect(page.getByRole("heading", { name: "Candidate Dossier" })).toBeVisible();
  await expect(page.locator("#dossier-headline")).toHaveValue(mockDossier.headline ?? "");
  await page.getByLabel("YAML content").fill(sampleValidYaml);
  await page.getByRole("button", { name: /Export Master YAML/i }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Dossier not configured for current user.",
  );
  await expect(page.locator("#dossier-headline")).toHaveValue(mockDossier.headline ?? "");
  await expect(page.getByLabel("YAML content")).toHaveValue(sampleValidYaml);
});

test("Flare Feed shows listed dates and confirms Dismiss all", async ({ page }) => {
  const details = structuredClone(mockJobDetails);
  details["job-green-2"].posted_at = null;
  await installMockApi(page, { details });

  await page.goto("/");

  // Undated job sorts first and shows Date not listed in row and inspector header.
  await expect(
    page.getByRole("heading", { level: 2, name: "Senior Network Telemetry Engineer" }),
  ).toBeVisible();
  await expect(
    page.locator("[data-job-id='job-green-2']").getByText("Date not listed"),
  ).toBeVisible();

  // Dated job shows its formatted UTC listed date.
  await page.locator("[data-job-id='job-green-1']").click();
  await expect(
    page.getByRole("heading", { level: 2, name: "Staff Kernel & eBPF Systems Engineer" }),
  ).toBeVisible();
  await expect(page.getByText("Dec 14, 2026").first()).toBeVisible();

  // Dismiss all sends active filters to the bulk endpoint after confirmation.
  await page.getByLabel("Filter by Company").selectOption("apple");
  await expect(
    page.getByRole("heading", { level: 2, name: "Senior Network Telemetry Engineer" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Dismiss all/i }).click();
  const dialog = page.getByRole("dialog");
  await expect(
    dialog.getByText("Dismiss 1 role from Green Flares with these active filters:"),
  ).toBeVisible();
  await expect(dialog.getByText("Company: Apple")).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await dialog.getByRole("button", { name: "Dismiss 1 role" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("status")).toContainText(
    "Dismissed 1 role from Green Flares.",
  );
  await expect(page.getByText(/No roles match this view/i)).toBeVisible();

  // Clearing filters shows the remaining Green Flare; Cancel leaves it intact.
  await page.getByRole("button", { name: /Clear/i }).click();
  await expect(
    page.getByRole("heading", { level: 2, name: "Staff Kernel & eBPF Systems Engineer" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Dismiss all/i }).click();
  const confirmDialog = page.getByRole("dialog");
  await expect(
    confirmDialog.getByText("Dismiss 1 role from Green Flares across all pages."),
  ).toBeVisible();
  await confirmDialog.getByRole("button", { name: "Cancel" }).click();
  await expect(confirmDialog).toBeHidden();
  await expect(
    page.getByRole("heading", { level: 2, name: "Staff Kernel & eBPF Systems Engineer" }),
  ).toBeVisible();

  await page.getByRole("button", { name: /Dismiss all/i }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Dismiss 1 role" })
    .click();
  await expect(page.getByRole("status")).toContainText(
    "Dismissed 1 role from Green Flares.",
  );
  await expect(page.getByText(/No roles match this view/i)).toBeVisible();
});

test("Flare Feed shows LeetCode badge and hides LeetCode jobs on toggle", async ({ page }) => {
  await installMockApi(page);
  await page.goto("/");

  await expect(
    page.locator("[data-job-id='job-green-2']").getByText("LeetCode"),
  ).toBeVisible();
  await expect(
    page.locator("[data-job-id='job-green-1']").getByText("LeetCode"),
  ).toHaveCount(0);

  const hideBtn = page.getByRole("button", { name: "Hide LeetCode" });
  await hideBtn.click();
  await expect(hideBtn).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("[data-job-id='job-green-2']")).toHaveCount(0);
  await expect(page.locator("[data-job-id='job-green-1']")).toBeVisible();

  await page.getByRole("button", { name: /Clear/i }).click();
  await expect(hideBtn).toHaveAttribute("aria-pressed", "false");
  await expect(page.locator("[data-job-id='job-green-2']")).toBeVisible();
});
