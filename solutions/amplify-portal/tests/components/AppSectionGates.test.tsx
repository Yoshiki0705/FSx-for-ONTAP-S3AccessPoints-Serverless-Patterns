import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

// Which sections App shows for storage-admin and peering-admin. Resource Management opens
// to peering-admin alone and then shows the peering panel only; Analytics stays behind
// storage-admin (#606). The role answer is built with the real capabilitiesFromGroups, so
// a change to the group-to-capability mapping shows up here too.
const session = vi.hoisted(() => ({
  isStorageAdmin: false as boolean | null,
  groups: [] as string[],
}));

vi.mock("aws-amplify/data", () => ({
  generateClient: () => ({
    queries: { listFiles: vi.fn(), getJobStatus: vi.fn() },
    mutations: { startProcessing: vi.fn() },
    models: {
      Favorite: { list: vi.fn().mockResolvedValue({ data: [] }) },
      FileTag: { list: vi.fn().mockResolvedValue({ data: [] }) },
    },
  }),
}));
vi.mock("@aws-amplify/ui-react", () => ({
  useAuthenticator: () => ({
    user: { signInDetails: { loginId: "test@example.com" } },
    signOut: vi.fn(),
    authStatus: "authenticated",
  }),
  Authenticator: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
vi.mock("@aws-amplify/ui-react-storage/browser", () => ({
  createStorageBrowser: () => ({ StorageBrowser: () => null }),
  defaultActionConfigs: { createFolder: {}, upload: {} },
}));
vi.mock("aws-amplify/auth", () => ({
  fetchAuthSession: vi.fn().mockResolvedValue({ credentials: {} }),
}));
vi.mock("../../amplify/data/resource", () => ({}));
vi.mock("../../src/hooks/useStorageAdmin", () => ({
  useStorageAdmin: () => session.isStorageAdmin,
}));
vi.mock("../../src/hooks/usePortalRole", async (importOriginal) => {
  const real = await importOriginal<typeof import("../../src/hooks/usePortalRole")>();
  return { ...real, usePortalRole: () => real.capabilitiesFromGroups(session.groups) };
});
// Stands in for the twenty panels; only the prop that decides which of them render matters.
vi.mock("../../src/components/ResourceManagement", () => ({
  ResourceManagement: ({ peeringOnly }: { peeringOnly: boolean }) => (
    <div data-testid="resource-management" data-peering-only={String(peeringOnly)} />
  ),
}));

import { QueryClientProvider } from "@tanstack/react-query";
import App from "../../src/App";
import { ROLE_PEERING_ADMIN, ROLE_STORAGE_ADMIN } from "../../amplify/portal-groups";
import { createPortalQueryClient } from "../../src/lib/queryClient";
import { I18nProvider } from "../../src/i18n";
import { ToastProvider } from "../../src/lib/toast";

function renderApp() {
  return render(
    <QueryClientProvider client={createPortalQueryClient()}>
      <I18nProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

function navButton(label: string) {
  const nav = screen.getByRole("navigation", { name: /Main navigation/i });
  return within(nav).queryByRole("button", { name: new RegExp(`^${label}$`, "i") });
}

describe("App section gates for storage-admin and peering-admin", () => {
  beforeEach(() => {
    window.location.hash = "";
  });

  it("opens Resources to a peering-admin-only account with the peering panel only, and keeps Analytics hidden", () => {
    session.isStorageAdmin = false;
    session.groups = [ROLE_PEERING_ADMIN];
    renderApp();
    expect(navButton("Analytics")).toBeNull();
    const resources = navButton("Resources");
    expect(resources).not.toBeNull();
    fireEvent.click(resources!);
    expect(screen.getByTestId("resource-management")).toHaveAttribute("data-peering-only", "true");
  });

  it("shows Resources with every panel and Analytics to a storage-admin", () => {
    session.isStorageAdmin = true;
    session.groups = [ROLE_STORAGE_ADMIN];
    renderApp();
    expect(navButton("Analytics")).not.toBeNull();
    fireEvent.click(navButton("Resources")!);
    expect(screen.getByTestId("resource-management")).toHaveAttribute("data-peering-only", "false");
  });

  it("hides Resources and Analytics from an account with neither group", () => {
    session.isStorageAdmin = false;
    session.groups = [];
    renderApp();
    expect(navButton("Resources")).toBeNull();
    expect(navButton("Analytics")).toBeNull();
  });

  it("hides Resources while the storage-admin answer is still loading, even for a peering-admin", () => {
    session.isStorageAdmin = null;
    session.groups = [ROLE_PEERING_ADMIN];
    renderApp();
    expect(navButton("Resources")).toBeNull();
  });
});
