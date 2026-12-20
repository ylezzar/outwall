import { fireEvent, screen, waitFor, within } from "@testing-library/react";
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
            remote_only: Boolean(t.remote_only),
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

  it("adds the Add Remote - Canada preset and persists Remote Only toggles and badges", async () => {
    const user = userEvent.setup();
    let territories = structuredClone(mockTerritories);
    const putBodies: Array<{ territories: Array<Record<string, unknown>> }> = [];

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
            remote_only: Boolean(t.remote_only),
          }));
          return jsonResp(territories);
        }
        return jsonResp({ detail: "Not found" }, 404);
      }),
    );

    renderWithProviders(<TerritoriesPage />);

    const presetButton = await screen.findByRole("button", {
      name: /Add Remote - Canada/i,
    });
    await user.click(presetButton);

    expect(
      screen.queryByRole("button", { name: /Add Remote - Canada/i }),
    ).not.toBeInTheDocument();

    const remoteSection = screen.getByRole("region", {
      name: "Territory Remote - Canada",
    });
    expect(within(remoteSection).getByLabelText("Remote Only")).toBeChecked();
    expect(
      within(remoteSection).getByText("Remote Only", { selector: "span" }),
    ).toBeInTheDocument();
    const patternsBox = within(remoteSection).getByLabelText(
      /Match Patterns/i,
    ) as HTMLTextAreaElement;
    expect(patternsBox.value).toContain("canada");
    expect(patternsBox.value).toContain("british columbia");

    const torontoSection = screen.getByRole("region", {
      name: "Territory Toronto / GTA (ON)",
    });
    const torontoToggle = within(torontoSection).getByLabelText("Remote Only");
    expect(torontoToggle).not.toBeChecked();
    expect(
      within(torontoSection).queryByText("Remote Only", { selector: "span" }),
    ).not.toBeInTheDocument();

    await user.click(torontoToggle);
    expect(torontoToggle).toBeChecked();
    expect(
      within(torontoSection).getByText("Remote Only", { selector: "span" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Save Territories/i }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Saved 3 territories/i);
    await waitFor(() => expect(putBodies).toHaveLength(1));

    const sent = putBodies[0].territories;
    expect(sent).toHaveLength(3);
    expect(sent.find((t) => t.slug === "toronto-on")?.remote_only).toBe(true);
    expect(sent.find((t) => t.slug === "seattle-wa")?.remote_only).toBe(false);
    const remoteCanada = sent.find((t) => t.slug === "remote_canada");
    expect(remoteCanada).toMatchObject({
      label: "Remote - Canada",
      country: "CA",
      currency: "CAD",
      min_base_salary: 155000,
      priority: 7,
      state_abbrev: null,
      remote_only: true,
    });
    expect(remoteCanada?.patterns_json).toEqual(
      expect.arrayContaining(["canada", "ontario", "quebec", "british columbia"]),
    );
  });
});
