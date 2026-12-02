import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";

// The panels call the backend on mount; only whether they are rendered matters here.
vi.mock("../../src/components/admin/PeeringManager", () => ({
  PeeringManager: () => <div data-testid="peering-manager" />,
}));
vi.mock("../../src/components/admin/StorageDashboard", () => ({
  StorageDashboard: () => <div data-testid="storage-dashboard" />,
}));
vi.mock("../../src/components/admin/PlatformSelector", () => ({
  PlatformSelector: () => <div data-testid="platform-selector" />,
}));
vi.mock("../../src/components/admin/SvmSelector", () => ({
  SvmSelector: () => <div data-testid="svm-selector" />,
}));

import { ResourceManagement } from "../../src/components/ResourceManagement";
import { I18nProvider } from "../../src/i18n";

const renderRm = (ui: React.ReactElement) => render(<I18nProvider>{ui}</I18nProvider>);

describe("ResourceManagement for an account in peering-admin only", () => {
  it("shows the peering panel and none of the storage-admin cards", () => {
    renderRm(<ResourceManagement peeringOnly />);
    expect(screen.getByTestId("peering-manager")).toBeTruthy();
    expect(screen.queryByTestId("storage-dashboard")).toBeNull();
    expect(screen.queryByTestId("platform-selector")).toBeNull();
    // No overview grid: there is no card to open and no way back to one.
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("keeps the full overview for storage-admin", () => {
    renderRm(<ResourceManagement />);
    expect(screen.getByTestId("storage-dashboard")).toBeTruthy();
    expect(screen.queryByTestId("peering-manager")).toBeNull();
    // The peering card sits in the grid alongside the other areas.
    expect(screen.getAllByRole("button").length).toBeGreaterThan(10);
  });
});
