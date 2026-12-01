import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";

const dispatch = vi.fn();
vi.mock("../../src/lib/dispatch", () => ({
  dispatch: (endpoint: string, call: unknown) => dispatch(endpoint, call),
  fsxCloneQuery: (call: unknown) => dispatch("fsxCloneQuery", call),
  fsxCloneMutate: (call: unknown) => dispatch("fsxCloneMutation", call),
}));

import { FsxCloneManager } from "../../src/components/admin/FsxCloneManager";
import { I18nProvider } from "../../src/i18n";

const VOL = "fsvol-0123456789abcdef0";
const SNAP = "fsvolsnap-0123456789abcdef0";
const EXEC = "arn:aws:states:ap-northeast-1:123456789012:execution:clones-provision:dev_a-0123456789ab";

const renderUi = (ui: ReactElement) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>,
  );
};

const statusCalls = () => dispatch.mock.calls.filter(([, call]) => (call as { action: string }).action === "getCloneStatus");

/** Route each endpoint and action to a canned answer; `statuses` is consumed one per poll. */
function route(opts: { configured?: boolean; statuses?: unknown[]; start?: unknown }) {
  const statuses = [...(opts.statuses ?? [])];
  dispatch.mockImplementation(async (endpoint: string, call: { action: string }) => {
    if (call.action === "listClones") return { configured: opts.configured ?? true, clones: [] };
    if (call.action === "getCloneStatus") return statuses.length > 1 ? statuses.shift() : statuses[0];
    if (endpoint === "fsxCloneMutation") return opts.start ?? { success: true, executionArn: EXEC };
    return {};
  });
}

beforeEach(() => {
  dispatch.mockReset();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("FsxCloneManager", () => {
  it("says the clone settings are missing and offers no form", async () => {
    route({ configured: false });
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    await waitFor(() => expect(screen.getByText(/fsxCloneProvisionStateMachineArn/)).toBeTruthy());
    expect(screen.queryByRole("button", { name: /クローンを作成|Create clone/ })).toBeNull();
  });

  it("keeps the create button off until the volume, name and TTL are valid, and shows the TTL rule", async () => {
    route({});
    renderUi(<FsxCloneManager parentVolumeId="" snapshotId={null} onClearSnapshot={() => {}} />);
    const button = (await screen.findByRole("button", { name: /^クローンを作成$|^Create clone$/ })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/自動で削除されます|deleted automatically/, { selector: "small" })).toBeTruthy();
  });

  it("sends the parent, the name, the TTL in hours and the snapshot, and nothing that picks an SVM or a user", async () => {
    route({ statuses: [{ success: true, status: "RUNNING" }] });
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={SNAP} onClearSnapshot={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/クローン名|Clone name/), { target: { value: "dev_a" } });
    fireEvent.change(screen.getByLabelText(/保持時間|Keep for/), { target: { value: "48" } });
    const button = screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith("fsxCloneMutation", expect.anything()));
    const call = dispatch.mock.calls.find(([endpoint]) => endpoint === "fsxCloneMutation")?.[1] as {
      action: string;
      params: Record<string, unknown>;
    };
    expect(call.action).toBe("startClone");
    expect(call.params).toMatchObject({ parentVolumeId: VOL, cloneName: "dev_a", ttlHours: 48, snapshotId: SNAP });
    expect(String(call.params.requestId)).toMatch(/^[0-9a-f]{32}$/);
    expect(Object.keys(call.params).sort()).toEqual(
      ["cloneName", "parentVolumeId", "requestId", "snapshotId", "ttlHours"].sort(),
    );
  });

  it("refuses a TTL outside 1 to 720 hours and a name the handler would refuse", async () => {
    route({});
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    const name = await screen.findByLabelText(/クローン名|Clone name/);
    const ttl = screen.getByLabelText(/保持時間|Keep for/);
    const button = screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }) as HTMLButtonElement;
    fireEvent.change(name, { target: { value: "dev_a" } });
    expect(button.disabled).toBe(false);
    for (const bad of ["0", "721", "1.5", ""]) {
      fireEvent.change(ttl, { target: { value: bad } });
      expect(button.disabled).toBe(true);
    }
    fireEvent.change(ttl, { target: { value: "720" } });
    expect(button.disabled).toBe(false);
    fireEvent.change(name, { target: { value: "1abc" } });
    expect(button.disabled).toBe(true);
  });

  it("polls every 10 seconds while RUNNING, then shows the alias and stops", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    route({
      statuses: [
        { success: true, status: "RUNNING" },
        { success: true, status: "RUNNING" },
        { success: true, status: "SUCCEEDED", alias: "devclone-dev-a-xyz-ext-s3alias", ttlSeconds: 7200 },
      ],
    });
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/クローン名|Clone name/), { target: { value: "dev_a" } });
    fireEvent.click(screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }));
    await waitFor(() => expect(statusCalls()).toHaveLength(1));
    expect(statusCalls()[0][1]).toEqual({ action: "getCloneStatus", params: { executionArn: EXEC } });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(9_000);
    });
    expect(statusCalls()).toHaveLength(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_500);
    });
    await waitFor(() => expect(statusCalls()).toHaveLength(2));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    await waitFor(() => expect(screen.getByText("devclone-dev-a-xyz-ext-s3alias")).toBeTruthy());
    expect(screen.getByText(/2 時間後に|after 2 hours/)).toBeTruthy();

    // Settled: no more polls.
    const settled = statusCalls().length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(statusCalls()).toHaveLength(settled);
  });

  it("copies the alias", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    route({ statuses: [{ success: true, status: "SUCCEEDED", alias: "the-alias-ext-s3alias", ttlSeconds: 3600 }] });
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/クローン名|Clone name/), { target: { value: "dev_a" } });
    fireEvent.click(screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }));
    fireEvent.click(await screen.findByRole("button", { name: /^コピー$|^Copy$/ }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("the-alias-ext-s3alias"));
  });

  it("stops polling when it unmounts", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    route({ statuses: [{ success: true, status: "RUNNING" }] });
    const view = renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/クローン名|Clone name/), { target: { value: "dev_a" } });
    fireEvent.click(screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }));
    await waitFor(() => expect(statusCalls()).toHaveLength(1));
    view.unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(statusCalls()).toHaveLength(1);
  });

  it("shows why a run failed", async () => {
    route({ statuses: [{ success: true, status: "FAILED", failure: "CloneNotCreated", cause: "The clone left CREATING" }] });
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/クローン名|Clone name/), { target: { value: "dev_a" } });
    fireEvent.click(screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("CloneNotCreated");
    expect(alert.textContent).toContain("The clone left CREATING");
  });

  it("explains a refusal made by the function instead of showing its code", async () => {
    route({ start: { success: false, error: "FileSystemUserNotAllowed" } });
    renderUi(<FsxCloneManager parentVolumeId={VOL} snapshotId={null} onClearSnapshot={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/クローン名|Clone name/), { target: { value: "dev_a" } });
    fireEvent.click(screen.getByRole("button", { name: /^クローンを作成$|^Create clone$/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toContain("FileSystemUserNotAllowed");
    expect(alert.textContent).toContain("fsxCloneFileSystemUser");
  });

  it("lists the current clones with their alias", async () => {
    dispatch.mockResolvedValue({
      configured: true,
      clones: [
        { name: "devclone-a", alias: "devclone-a-ext-s3alias", lifecycle: "AVAILABLE", volumeId: VOL, creationTime: "2026-12-02T00:00:00+00:00" },
      ],
    });
    renderUi(<FsxCloneManager parentVolumeId="" snapshotId={null} onClearSnapshot={() => {}} />);
    await waitFor(() => expect(screen.getByText("devclone-a-ext-s3alias")).toBeTruthy());
    expect(screen.getByText("devclone-a")).toBeTruthy();
  });
});
