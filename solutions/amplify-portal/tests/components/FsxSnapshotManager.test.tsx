import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";

const dispatch = vi.fn();
vi.mock("../../src/lib/dispatch", () => ({
  dispatch: (endpoint: string, call: unknown) => dispatch(endpoint, call),
  fsxReadQuery: (call: unknown) => dispatch("fsxReadQuery", call),
  fsxSnapshotMutate: (call: unknown) => dispatch("fsxSnapshotMutation", call),
  // The clone section below the snapshots has its own tests; here it only has to stay quiet.
  fsxCloneQuery: () => Promise.resolve({ configured: true, clones: [] }),
  fsxCloneMutate: () => Promise.resolve({}),
}));

import { FsxSnapshotManager } from "../../src/components/admin/FsxSnapshotManager";
import { I18nProvider } from "../../src/i18n";

const VOL = "fsvol-0123456789abcdef0";
const SNAP = "fsvolsnap-0123456789abcdef0";
const OTHER = "fsvolsnap-0123456789abcdef1";
const LOCKED = "fsvolsnap-0123456789abcdef2";

const row = (over: Record<string, unknown>) => ({
  id: SNAP,
  name: "before-upgrade",
  volumeId: VOL,
  lifecycle: "AVAILABLE",
  creationTime: "2026-12-01T00:00:00+00:00",
  managedByPortal: true,
  locked: false,
  ...over,
});

const renderUi = (ui: ReactElement) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>,
  );
};

beforeEach(() => {
  dispatch.mockReset();
  vi.restoreAllMocks();
});

describe("FsxSnapshotManager", () => {
  it("lists through the read endpoint and says why a row has no delete button", async () => {
    dispatch.mockResolvedValue({
      configured: true,
      snapshots: [
        row({}),
        row({ id: OTHER, name: "hourly", managedByPortal: false }),
        row({ id: LOCKED, name: "locked-one", locked: true }),
      ],
    });
    renderUi(<FsxSnapshotManager />);
    await waitFor(() => expect(screen.getByText("before-upgrade")).toBeTruthy());
    expect(dispatch).toHaveBeenCalledWith("fsxReadQuery", { action: "listSnapshots" });
    // Only the portal-created, unlocked row can be deleted.
    expect(screen.getAllByRole("button", { name: /削除|Delete/ })).toHaveLength(1);
    expect(screen.getByText(/ポータル外で作成されたスナップショットのため|created outside the portal, so/)).toBeTruthy();
  });

  it("creates with the volume ID and the name, and refuses a malformed volume ID", async () => {
    dispatch.mockImplementation(async (endpoint: string) =>
      endpoint === "fsxReadQuery"
        ? { configured: true, snapshots: [] }
        : { success: true, snapshotId: SNAP },
    );
    renderUi(<FsxSnapshotManager />);
    const create = await screen.findByRole("button", { name: /^作成$|^Create$/ });
    const volume = screen.getByLabelText(/ボリューム ID|Volume ID/);
    const name = screen.getByLabelText(/スナップショット名|Snapshot name/);
    fireEvent.change(volume, { target: { value: "vol-1" } });
    fireEvent.change(name, { target: { value: "before-upgrade" } });
    expect((create as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(volume, { target: { value: VOL } });
    expect((create as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(create);
    await waitFor(() =>
      expect(dispatch).toHaveBeenCalledWith("fsxSnapshotMutation", {
        action: "createSnapshot",
        params: { volumeId: VOL, name: "before-upgrade" },
      }),
    );
    await waitFor(() => expect(screen.getByRole("status")).toBeTruthy());
  });

  it("asks before deleting, and sends confirm: true only after the user agrees", async () => {
    dispatch.mockImplementation(async (endpoint: string) =>
      endpoint === "fsxReadQuery" ? { configured: true, snapshots: [row({})] } : { success: true, snapshotId: SNAP },
    );
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    renderUi(<FsxSnapshotManager />);
    const button = await screen.findByRole("button", { name: /削除|Delete/ });
    fireEvent.click(button);
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(dispatch).not.toHaveBeenCalledWith("fsxSnapshotMutation", expect.anything());

    confirm.mockReturnValue(true);
    fireEvent.click(button);
    await waitFor(() =>
      expect(dispatch).toHaveBeenCalledWith("fsxSnapshotMutation", {
        action: "deleteSnapshot",
        params: { snapshotId: SNAP, confirm: true },
      }),
    );
  });

  it("shows the AWS error code when the delete fails", async () => {
    dispatch.mockImplementation(async (endpoint: string) =>
      endpoint === "fsxReadQuery"
        ? { configured: true, snapshots: [row({})] }
        : { success: false, error: "AccessDeniedException" },
    );
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderUi(<FsxSnapshotManager />);
    fireEvent.click(await screen.findByRole("button", { name: /削除|Delete/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("AccessDeniedException");
  });

  it("explains a refusal made by the function instead of showing its code", async () => {
    dispatch.mockImplementation(async (endpoint: string) =>
      endpoint === "fsxReadQuery"
        ? { configured: true, snapshots: [row({})] }
        : { success: false, error: "NotCreatedByPortal" },
    );
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderUi(<FsxSnapshotManager />);
    fireEvent.click(await screen.findByRole("button", { name: /削除|Delete/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toContain("NotCreatedByPortal");
  });

  it("says the file system ID is missing instead of showing an empty list", async () => {
    dispatch.mockResolvedValue({ configured: false, snapshots: [] });
    renderUi(<FsxSnapshotManager />);
    await waitFor(() => expect(screen.getByText(/fsxFileSystemId/)).toBeTruthy());
  });
});
