import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";

const dispatch = vi.fn();
vi.mock("../../src/lib/dispatch", () => ({
  dispatch: (endpoint: string, call: unknown) => dispatch(endpoint, call),
  fsxReadQuery: (call: unknown) => dispatch("fsxReadQuery", call),
  fsxPeerMutate: (call: unknown) => dispatch("fsxPeerMutation", call),
}));

let capabilities: { canManagePeers: boolean } | null;
vi.mock("../../src/hooks/usePortalRole", () => ({
  usePortalRole: () => capabilities,
}));

import { FsxPeerManager } from "../../src/components/admin/FsxPeerManager";
import { I18nProvider } from "../../src/i18n";

const SVM = "svm-0123456789abcdef0";
const CLUSTER_PEER = "clusterpeer-0123456789abcdef0";
const SVM_PEER = "svmpeer-0123456789abcdef0";
const SECRET = "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:fsx-peer-passphrase/fs-0123456789abcdef0/ab12-AbCdEf";
const NO_REASON = { message: "", ontapCode: "", ontapMessage: "" };

const clusterRow = (extra: Record<string, unknown> = {}) => ({
  id: CLUSTER_PEER,
  lifecycle: "CREATED",
  reason: NO_REASON,
  peerClusterName: "onprem",
  peerAddresses: ["198.51.100.10"],
  allowedSvmMode: "SPECIFIED",
  allowedSvmIds: [SVM],
  status: "pending",
  passphraseSecretArn: SECRET,
  managedByPortal: true,
  ...extra,
});
const svmRow = (extra: Record<string, unknown> = {}) => ({
  id: SVM_PEER,
  svmId: SVM,
  lifecycle: "FAILED",
  reason: { message: "", ontapCode: "9895996", ontapMessage: "application refused" },
  state: "PENDING",
  peerSvmName: "svm_remote",
  peerClusterName: "onprem",
  applications: ["FILE_COPY"],
  managedByPortal: true,
  ...extra,
});

const renderUi = (ui: ReactElement) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <I18nProvider>{ui}</I18nProvider>
    </QueryClientProvider>,
  );
};

function route(opts: { clusters?: unknown[]; svms?: unknown[]; mutation?: unknown } = {}) {
  dispatch.mockImplementation(async (endpoint: string, call: { action: string }) => {
    if (call.action === "listClusterPeers") return { configured: true, clusterPeers: opts.clusters ?? [clusterRow()] };
    if (call.action === "listSvmPeers") return { configured: true, svmPeers: opts.svms ?? [svmRow()] };
    if (endpoint === "fsxPeerMutation") return opts.mutation ?? { success: true, clusterPeerId: CLUSTER_PEER, svmPeerId: SVM_PEER, passphraseSecretArn: SECRET };
    return {};
  });
}

const mutationCalls = () =>
  dispatch.mock.calls.filter(([endpoint]) => endpoint === "fsxPeerMutation").map(([, call]) => call as { action: string; params: Record<string, unknown> });

beforeEach(() => {
  dispatch.mockReset();
  capabilities = { canManagePeers: true };
  vi.spyOn(window, "confirm").mockReturnValue(true);
});
afterEach(() => {
  vi.restoreAllMocks();
});

describe("FsxPeerManager", () => {
  it("shows both lists, with ONTAP's error code as returned", async () => {
    route();
    renderUi(<FsxPeerManager />);
    expect(await screen.findByText("onprem")).toBeTruthy();
    expect(screen.getByText(/9895996: application refused/)).toBeTruthy();
    expect(screen.getByText(SECRET)).toBeTruthy();
    const lists = dispatch.mock.calls.map(([, call]) => (call as { action: string }).action);
    expect(lists).toContain("listClusterPeers");
    expect(lists).toContain("listSvmPeers");
  });

  it("gives a storage-admin without peering-admin the lists and no forms or delete buttons", async () => {
    capabilities = { canManagePeers: false };
    route();
    renderUi(<FsxPeerManager />);
    await screen.findByText("onprem");
    expect(screen.queryByRole("button", { name: /クラスターピアを作成|Create cluster peer/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /SVM ピアを作成|Create SVM peer/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^削除$|^Delete$/ })).toBeNull();
    expect(screen.queryByLabelText(/intercluster LIF/i)).toBeNull();
    expect(mutationCalls()).toEqual([]);
  });

  it("gives a peering-admin the forms and says the passphrase is not shown", async () => {
    route();
    renderUi(<FsxPeerManager />);
    expect(await screen.findByLabelText(/intercluster LIF/i)).toBeTruthy();
    expect(screen.getByText(/画面には表示しません|does not show it/)).toBeTruthy();
    // ALL is not an option.
    const options = Array.from(document.querySelectorAll("#fsx-peer-mode option")).map((o) => (o as HTMLOptionElement).value);
    expect(options).toEqual(["SPECIFIED", "NONE"]);
  });

  it("sends the addresses, the mode and the SVM list, behind a confirm dialog, and shows the secret ARN only", async () => {
    route();
    renderUi(<FsxPeerManager />);
    fireEvent.change(await screen.findByLabelText(/intercluster LIF/i), { target: { value: "198.51.100.10\n198.51.100.11" } });
    fireEvent.change(screen.getByLabelText(/^SVM の ID|IDs of the SVMs/), { target: { value: SVM } });
    const button = screen.getByRole("button", { name: /^クラスターピアを作成$|^Create cluster peer$/ }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(mutationCalls()).toHaveLength(1));
    expect(window.confirm).toHaveBeenCalledTimes(1);
    const call = mutationCalls()[0];
    expect(call.action).toBe("createClusterPeer");
    expect(call.params).toMatchObject({
      peerAddresses: ["198.51.100.10", "198.51.100.11"],
      allowedSvmMode: "SPECIFIED",
      allowedSvmIds: [SVM],
    });
    expect(String(call.params.requestId)).toMatch(/^[0-9a-f]{32}$/);
    // Nothing that looks like a passphrase goes out, and none comes back to be shown.
    expect(Object.keys(call.params).some((k) => /pass|secret/i.test(k))).toBe(false);
    expect((await screen.findAllByText(new RegExp(SECRET.replace(/[/.]/g, "\\$&")))).length).toBeGreaterThan(0);
  });

  it("does not send when the confirm dialog is refused", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    route();
    renderUi(<FsxPeerManager />);
    fireEvent.change(await screen.findByLabelText(/intercluster LIF/i), { target: { value: "198.51.100.10" } });
    fireEvent.change(screen.getByLabelText(/^SVM の ID|IDs of the SVMs/), { target: { value: SVM } });
    fireEvent.click(screen.getByRole("button", { name: /^クラスターピアを作成$|^Create cluster peer$/ }));
    await waitFor(() => expect(window.confirm).toHaveBeenCalled());
    expect(mutationCalls()).toEqual([]);
  });

  it("keeps the create button off for a malformed SVM ID, and drops the list for mode NONE", async () => {
    route();
    renderUi(<FsxPeerManager />);
    fireEvent.change(await screen.findByLabelText(/intercluster LIF/i), { target: { value: "198.51.100.10" } });
    fireEvent.change(screen.getByLabelText(/^SVM の ID|IDs of the SVMs/), { target: { value: "svm-1" } });
    const button = screen.getByRole("button", { name: /^クラスターピアを作成$|^Create cluster peer$/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(document.querySelector("#fsx-peer-mode") as HTMLSelectElement, { target: { value: "NONE" } });
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(mutationCalls()).toHaveLength(1));
    expect(mutationCalls()[0].params).toMatchObject({ allowedSvmMode: "NONE" });
    expect(mutationCalls()[0].params).not.toHaveProperty("allowedSvmIds");
  });

  it("shows a refusal as its own sentence and says the unused secret was deleted", async () => {
    route({ mutation: { success: false, error: "BadRequest", stage: "peer", detail: "PassphraseSecretArn is not accessible", secretDeleted: true } });
    renderUi(<FsxPeerManager />);
    fireEvent.change(await screen.findByLabelText(/intercluster LIF/i), { target: { value: "198.51.100.10" } });
    fireEvent.change(screen.getByLabelText(/^SVM の ID|IDs of the SVMs/), { target: { value: SVM } });
    fireEvent.click(screen.getByRole("button", { name: /^クラスターピアを作成$|^Create cluster peer$/ }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/BadRequest/);
    expect(alert.textContent).toMatch(/PassphraseSecretArn is not accessible/);
    expect(alert.textContent).toMatch(/削除しました|was deleted/);
  });

  it("explains an address outside the allow list", async () => {
    route({ mutation: { success: false, error: "PeerAddressNotAllowed" } });
    renderUi(<FsxPeerManager />);
    fireEvent.change(await screen.findByLabelText(/intercluster LIF/i), { target: { value: "203.0.113.9" } });
    fireEvent.change(screen.getByLabelText(/^SVM の ID|IDs of the SVMs/), { target: { value: SVM } });
    fireEvent.click(screen.getByRole("button", { name: /^クラスターピアを作成$|^Create cluster peer$/ }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/fsxPeerAllowedCidrs/);
  });

  it("creates an SVM peer with only the applications that can work across clusters", async () => {
    route();
    renderUi(<FsxPeerManager />);
    fireEvent.change(await screen.findByLabelText(/ローカル SVM の ID|Local SVM ID/), { target: { value: SVM } });
    fireEvent.change(screen.getByLabelText(/^相手の SVM 名|^Peer SVM name/), { target: { value: "svm_remote" } });
    expect(screen.queryByLabelText(/FILE_COPY|LUN_COPY/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^SVM ピアを作成$|^Create SVM peer$/ }));
    await waitFor(() => expect(mutationCalls()).toHaveLength(1));
    expect(mutationCalls()[0]).toMatchObject({
      action: "createSvmPeer",
      params: { svmId: SVM, peerSvmName: "svm_remote", applications: ["SNAPMIRROR"] },
    });
    expect(screen.getByText(/9895996/, { selector: "p" })).toBeTruthy();
  });

  it("deletes a portal-created peer with confirm: true, and offers nothing for one made elsewhere", async () => {
    route({ clusters: [clusterRow(), clusterRow({ id: "clusterpeer-0aaaaaaaaaaaaaaaa", peerClusterName: "other", managedByPortal: false })], svms: [] });
    renderUi(<FsxPeerManager />);
    await screen.findByText("other");
    const deletes = screen.getAllByRole("button", { name: /^削除$|^Delete$/ });
    expect(deletes).toHaveLength(1);
    fireEvent.click(deletes[0]);
    await waitFor(() => expect(mutationCalls()).toHaveLength(1));
    expect(mutationCalls()[0]).toEqual({ action: "deleteClusterPeer", params: { clusterPeerId: CLUSTER_PEER, confirm: true } });
    expect(screen.getByText(/ポータル外で作成された|Created outside the portal/)).toBeTruthy();
  });

  it("deletes an SVM peer with confirm: true", async () => {
    route({ clusters: [] });
    renderUi(<FsxPeerManager />);
    await screen.findByText(/svm_remote @ onprem/);
    fireEvent.click(screen.getByRole("button", { name: /^削除$|^Delete$/ }));
    await waitFor(() => expect(mutationCalls()).toHaveLength(1));
    expect(mutationCalls()[0]).toEqual({ action: "deleteSvmPeer", params: { svmPeerId: SVM_PEER, confirm: true } });
  });

  it("says the file system is not configured", async () => {
    dispatch.mockImplementation(async (_e: string, call: { action: string }) =>
      call.action === "listClusterPeers" ? { configured: false, clusterPeers: [] } : { configured: false, svmPeers: [] },
    );
    renderUi(<FsxPeerManager />);
    await waitFor(() => expect(screen.getByText(/fsxFileSystemId/)).toBeTruthy());
  });
});
