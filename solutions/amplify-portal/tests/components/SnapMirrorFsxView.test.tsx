import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";

const dispatch = vi.fn();
vi.mock("../../src/lib/dispatch", () => ({
  dispatch: (endpoint: string, call: unknown) => dispatch(endpoint, call),
  fsxReadQuery: (call: unknown) => dispatch("fsxReadQuery", call),
}));

import { SnapMirrorFsxView } from "../../src/components/admin/SnapMirrorFsxView";
import { I18nProvider } from "../../src/i18n";

const REL = {
  id: "snapmirror-0123456789abcdef0",
  state: "SNAPMIRRORED",
  healthy: true,
  unhealthyReason: "",
  lagTimeInMinutes: 2,
  sourcePath: "svm1:src",
  destinationPath: "svm2:dst",
  policyName: "MirrorAllSnapshots",
  transferState: "success",
};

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
});

describe("SnapMirrorFsxView", () => {
  it("asks the read-only endpoint for the relationship list and shows the rows", async () => {
    dispatch.mockResolvedValue({ configured: true, relationships: [REL] });
    renderUi(<SnapMirrorFsxView restCount={1} />);
    await waitFor(() => expect(screen.getByText("svm1:src")).toBeTruthy());
    expect(dispatch).toHaveBeenCalledWith("fsxReadQuery", { action: "listSnapmirrorRelationships" });
    expect(screen.getByText("svm2:dst")).toBeTruthy();
    expect(screen.getByText("SNAPMIRRORED")).toBeTruthy();
  });

  it("says the file system ID is missing instead of showing an empty list", async () => {
    dispatch.mockResolvedValue({ configured: false, relationships: [] });
    renderUi(<SnapMirrorFsxView restCount={0} />);
    await waitFor(() => expect(screen.getByText(/fsxFileSystemId/)).toBeTruthy());
  });

  it("points out a count that differs from the ONTAP listing", async () => {
    dispatch.mockResolvedValue({ configured: true, relationships: [REL] });
    renderUi(<SnapMirrorFsxView restCount={3} />);
    // Not the row's own numbers: the message carries both counts, 3 from ONTAP and 1 here.
    await waitFor(() => expect(screen.getByText(/3\D+1/)).toBeTruthy());
  });

  it("shows the AWS error code when the call fails", async () => {
    dispatch.mockResolvedValue({ configured: true, error: "AccessDeniedException", relationships: [] });
    renderUi(<SnapMirrorFsxView restCount={0} />);
    await waitFor(() => expect(screen.getByText(/AccessDeniedException/)).toBeTruthy());
  });
});
