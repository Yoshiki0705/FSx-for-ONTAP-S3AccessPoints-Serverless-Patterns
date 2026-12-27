import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const adminQuery = vi.fn().mockResolvedValue({ peers: [] });
vi.mock("../../src/lib/dispatch", () => ({
  adminQuery: (...args: unknown[]) => adminQuery(...args),
  adminMutate: vi.fn(),
}));
vi.mock("../../src/components/admin/FsxPeerManager", () => ({
  FsxPeerManager: () => <div data-testid="fsx-peer-manager" />,
}));

import { PeeringManager } from "../../src/components/admin/PeeringManager";
import { I18nProvider } from "../../src/i18n";

const renderPm = (ui: React.ReactElement) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>,
  );

describe("PeeringManager for an account in peering-admin only", () => {
  beforeEach(() => adminQuery.mockClear());

  it("shows the FSx API panel and not the ONTAP REST tabs, and does not call ONTAP REST", async () => {
    renderPm(<PeeringManager fsxOnly />);
    expect(screen.getByTestId("fsx-peer-manager")).toBeTruthy();
    // The ONTAP REST view answers an empty list to this account; showing it reads as "no peers".
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    await Promise.resolve();
    expect(adminQuery).not.toHaveBeenCalled();
  });

  it("keeps the ONTAP REST tabs and the FSx API panel for storage-admin", async () => {
    renderPm(<PeeringManager />);
    expect(screen.getByTestId("fsx-peer-manager")).toBeTruthy();
    expect(screen.getAllByRole("button").length).toBeGreaterThanOrEqual(3);
    await vi.waitFor(() => expect(adminQuery).toHaveBeenCalled());
  });
});
