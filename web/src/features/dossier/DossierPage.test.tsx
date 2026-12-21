import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockDossier, mockDossierYamlExport, sampleValidYaml } from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { DossierPage } from "./DossierPage";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("DossierPage", () => {
  it("renders onboarding on 404, preserves draft on 422 YAML error, and imports valid YAML", async () => {
    const user = userEvent.setup();
    let currentDossier: typeof mockDossier | null = null;
    const putBodies: Array<Record<string, unknown>> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();

        if (url.pathname === "/api/v1/dossier" && method === "GET") {
          return currentDossier
            ? jsonResp(currentDossier)
            : jsonResp({ detail: "Dossier not configured" }, 404);
        }

        if (url.pathname === "/api/v1/dossier/import-yaml" && method === "POST") {
          const body = JSON.parse(String(init?.body)) as { yaml_content: string };
          if (body.yaml_content.includes("invalid: [")) {
            return jsonResp({ detail: "Malformed YAML syntax" }, 422);
          }
          currentDossier = {
            ...mockDossier,
            headline: "Principal Platform Architect",
            updated_at: "2026-12-15T22:10:00Z",
          };
          return jsonResp(currentDossier);
        }

        if (url.pathname === "/api/v1/dossier" && method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as {
            non_experience_guardrails?: typeof mockDossier.non_experience_guardrails;
          };
          if (currentDossier && body.non_experience_guardrails) {
            currentDossier = {
              ...currentDossier,
              non_experience_guardrails: [
                ...currentDossier.non_experience_guardrails,
                ...body.non_experience_guardrails,
              ],
            };
          }
          return jsonResp(currentDossier);
        }

        if (url.pathname === "/api/v1/dossier" && method === "PUT") {
          const body = JSON.parse(String(init?.body)) as typeof mockDossier;
          putBodies.push(body as unknown as Record<string, unknown>);
          currentDossier = {
            ...(currentDossier ?? mockDossier),
            ...body,
            updated_at: "2026-12-15T22:12:00Z",
          };
          return jsonResp(currentDossier);
        }

        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<DossierPage />);

    // 404 onboarding state
    expect(await screen.findByText(/No Dossier Configured Yet/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Export Master YAML/i }),
    ).not.toBeInTheDocument();

    // Invalid YAML keeps textarea draft and shows 422 error
    const yamlInput = screen.getByLabelText("YAML content");
    fireEvent.change(yamlInput, { target: { value: "invalid: [" } });
    await user.click(screen.getByRole("button", { name: /Import YAML/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Malformed YAML syntax",
    );
    expect(yamlInput).toHaveValue("invalid: [");

    // Valid YAML imports dossier
    fireEvent.change(yamlInput, { target: { value: sampleValidYaml } });
    await user.click(screen.getByRole("button", { name: /Import YAML/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/YAML imported/i);
    expect(
      screen.getByRole("button", { name: /Export Master YAML/i }),
    ).toBeInTheDocument();
    expect(await screen.findByDisplayValue("Principal Platform Architect")).toBeInTheDocument();
    expect(
      screen.getByText("M.A.Sc. Electrical and Computer Engineering"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Zero-Copy Packet Pacing/i),
    ).toBeInTheDocument();

    // Quick-add guardrail via PATCH
    await user.type(screen.getByLabelText("Guardrail skill"), "CUDA");
    await user.click(screen.getByRole("button", { name: /Quick Add Guardrail/i }));
    await waitFor(() => expect(screen.getByText("CUDA")).toBeInTheDocument());

    // Live Experience & Seniority Guardrails preview pills
    expect(screen.getByText("Experience & Seniority Guardrails")).toBeInTheDocument();
    expect(screen.getByText("Green: 0–8 yrs")).toBeInTheDocument();
    expect(screen.getByText("Amber: 9–10 yrs")).toBeInTheDocument();
    expect(screen.getByText("Red: 11+ yrs")).toBeInTheDocument();

    // Invalid overage (amber < green) shows inline error and blocks PUT
    const yoeInput = screen.getByLabelText("Years of Experience Override");
    const amberInput = screen.getByLabelText("Max Amber Stretch (+yrs)");
    fireEvent.change(amberInput, { target: { value: "1" } });
    await user.click(screen.getByRole("button", { name: /Save Dossier/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Max Amber stretch must be greater than or equal to Max Green stretch/i,
    );
    expect(putBodies).toHaveLength(0);

    // Valid decimal override (5.75 -> 6) and overages persist via PUT
    fireEvent.change(yoeInput, { target: { value: "5.75" } });
    fireEvent.change(amberInput, { target: { value: "4" } });
    expect(screen.getByText("Green: 0–8 yrs")).toBeInTheDocument();
    expect(screen.getByText("Amber: 9–10 yrs")).toBeInTheDocument();
    expect(screen.getByText("Red: 11+ yrs")).toBeInTheDocument();

    // Save full dossier via PUT and verify education, publications & YoE guardrails are preserved
    await user.click(screen.getByRole("button", { name: /Save Dossier/i }));
    expect(await screen.findByRole("status")).toHaveTextContent("Dossier saved.");
    expect(putBodies.at(-1)?.education).toEqual(mockDossier.education);
    expect(putBodies.at(-1)?.publications).toEqual(mockDossier.publications);
    expect(putBodies.at(-1)?.publication_records).toEqual(mockDossier.publication_records);
    expect(putBodies.at(-1)?.optional_academic_experience).toEqual(
      mockDossier.optional_academic_experience,
    );
    expect(putBodies.at(-1)?.years_of_experience).toBe(5.75);
    expect(putBodies.at(-1)?.yoe_green_max_overage).toBe(2);
    expect(putBodies.at(-1)?.yoe_amber_max_overage).toBe(4);
  });

  it("exports master YAML with loading, download, success, and error feedback", async () => {
    const user = userEvent.setup();
    let exportCallCount = 0;
    let resolveFirstExport!: (value: Response) => void;
    const firstExportPromise = new Promise<Response>((resolve) => {
      resolveFirstExport = resolve;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.pathname === "/api/v1/dossier" && method === "GET") {
          return jsonResp(mockDossier);
        }
        if (url.pathname === "/api/v1/dossier/export-yaml" && method === "GET") {
          exportCallCount += 1;
          if (exportCallCount === 1) {
            return firstExportPromise;
          }
          return jsonResp({ detail: "Dossier not configured for current user." }, 404);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    let capturedBlob: Blob | null = null;
    const createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob;
      return "blob:http://localhost/export";
    });
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      writable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      writable: true,
      value: revokeObjectURL,
    });
    const clickedAnchors: HTMLAnchorElement[] = [];
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        clickedAnchors.push(this);
      });

    renderWithProviders(<DossierPage />);
    await screen.findByDisplayValue("Staff Systems & Network Platform Engineer");

    await user.click(screen.getByRole("button", { name: /Export Master YAML/i }));

    // Loading state disables duplicate clicks.
    expect(
      await screen.findByRole("button", { name: /Exporting\.\.\./i }),
    ).toBeDisabled();
    expect(
      screen.queryByRole("button", { name: /Export Master YAML/i }),
    ).not.toBeInTheDocument();
    expect(exportCallCount).toBe(1);

    resolveFirstExport(jsonResp(mockDossierYamlExport));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Downloaded master_experience.yaml.",
    );
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(capturedBlob).not.toBeNull();
    expect(capturedBlob!.type).toBe("application/x-yaml");
    const blobText = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(capturedBlob!);
    });
    expect(blobText).toBe(mockDossierYamlExport.yaml_content);
    expect(clickedAnchors).toHaveLength(1);
    expect(clickedAnchors[0].download).toBe("master_experience.yaml");
    expect(clickedAnchors[0].href).toBe("blob:http://localhost/export");
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:http://localhost/export");

    // Error state surfaces the API detail and keeps the form and import draft unchanged.
    const yamlInput = screen.getByLabelText("YAML content");
    fireEvent.change(yamlInput, { target: { value: sampleValidYaml } });
    await user.click(screen.getByRole("button", { name: /Export Master YAML/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Dossier not configured for current user.",
    );
    expect(yamlInput).toHaveValue(sampleValidYaml);
    expect(
      screen.getByDisplayValue("Staff Systems & Network Platform Engineer"),
    ).toBeInTheDocument();
    expect(exportCallCount).toBe(2);

    clickSpy.mockRestore();
  });
});
