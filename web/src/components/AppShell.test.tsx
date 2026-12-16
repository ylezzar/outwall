import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockHealth } from "../test/fixtures";
import { renderWithProviders } from "../test/renderWithProviders";
import { AppShell } from "./AppShell";
import { FlareBadge } from "./FlareBadge";
import { OfflineBanner } from "./OfflineBanner";
import { SalaryBadge } from "./SalaryBadge";

describe("Slate Scout Regiment shell & badges", () => {
  it("renders navigation links for all four views", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(mockHealth), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    renderWithProviders(
      <AppShell>
        <div>Body Content</div>
      </AppShell>,
    );

    expect(screen.getAllByRole("link", { name: /Flare Feed/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole("link", { name: /Expeditions/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole("link", { name: /Territories/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole("link", { name: /Dossier/i }).length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText("API Connected")).toBeInTheDocument();
  });

  it("renders distinct semantic FlareBadge variants and neutral unlisted SalaryBadge", () => {
    const { container } = renderWithProviders(
      <div>
        <FlareBadge flare="green" score={91} />
        <FlareBadge flare="amber" score={72} />
        <FlareBadge flare="red" score={28} />
        <FlareBadge flare={null} />
        <SalaryBadge salaryStatus="unlisted" />
      </div>,
    );

    expect(screen.getByText("Green Flare")).toBeInTheDocument();
    expect(screen.getByText("Amber Flare")).toBeInTheDocument();
    expect(screen.getByText("Red Flare")).toBeInTheDocument();
    expect(screen.getByText("Pending")).toBeInTheDocument();
    expect(screen.getByText(/Salary Unlisted/i)).toBeInTheDocument();
    expect(container.innerHTML).toContain("bg-emerald-500");
    expect(container.innerHTML).toContain("bg-amber-500");
    expect(container.innerHTML).toContain("bg-rose-500");
  });

  it("renders OfflineBanner when API is unreachable and invokes Retry", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    renderWithProviders(<OfflineBanner apiError onRetry={onRetry} />);

    expect(screen.getByText(/Backend API unreachable/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Retry/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
