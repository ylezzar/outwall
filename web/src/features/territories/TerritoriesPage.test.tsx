import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockTerritories } from "../../test/fixtures";
import { renderWithProviders } from "../../test/renderWithProviders";
import { TerritoriesPage } from "./TerritoriesPage";

function jsonResp(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("TerritoriesPage", () => {
  it("validates invalid min_base_salary inline and saves updated territories via PUT", async () => {
    const user = userEvent.setup();
    let territories = structuredClone(mockTerritories);
    const putBodies: unknown[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(
          typeof input === "string" ? input : input.toString(),
          "http://localhost",
        );
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.pathname === "/api/v1/territories" && method === "GET") {
          return jsonResp(territories);
        }
        if (url.pathname === "/api/v1/territories" && method === "PUT") {
          const parsed = JSON.parse(String(init?.body)) as {
            territories: Array<Record<string, unknown>>;
          };
          putBodies.push(parsed);
          territories = parsed.territories.map((t, idx) => ({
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
          }));
          return jsonResp(territories);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<TerritoriesPage />);

    const floorInput = (await screen.findByDisplayValue("185000")) as HTMLInputElement;
    fireEvent.change(floorInput, { target: { value: "-500" } });
    await user.click(screen.getByRole("button", { name: /Save Territories/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /non-negative integer/i,
    );
    expect(putBodies).toHaveLength(0);

    fireEvent.change(floorInput, { target: { value: "205000" } });
    await user.click(screen.getByRole("button", { name: /Save Territories/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/Saved 2 territories/i);
    await waitFor(() => expect(putBodies).toHaveLength(1));

    const firstPut = putBodies[0] as {
      territories: Array<{ exclude_patterns_json: string[] }>;
    };
    expect(firstPut.territories[0].exclude_patterns_json).toEqual(["Toronto, OH"]);
  });
});
