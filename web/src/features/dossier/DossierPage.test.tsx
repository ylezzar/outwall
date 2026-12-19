import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockDossier, sampleValidYaml } from "../../test/fixtures";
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
    expect(putBodies.at(-1)?.years_of_experience).toBe(5.75);
    expect(putBodies.at(-1)?.yoe_green_max_overage).toBe(2);
    expect(putBodies.at(-1)?.yoe_amber_max_overage).toBe(4);
  });
});
