import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const bucketCopyMutate = vi.fn();
vi.mock("../../src/lib/dispatch", () => ({
  bucketCopyMutate: (call: unknown) => bucketCopyMutate(call),
}));

import { BucketCopyFromButton, BucketCopyJobs, BucketCopyToButton } from "../../src/components/BucketCopy";
import { I18nProvider } from "../../src/i18n";
import { en as t } from "../../src/i18n/locales";
import type { CopyJob } from "../../src/hooks/useBucketCopy";

const TARGETS = [
  { index: 0, label: "Archive", prefix: "exports/" },
  { index: 1, label: "Second", prefix: "" },
];
const COPY_ID = "b".repeat(32);
const ACCEPTED = {
  success: true,
  accepted: true,
  destinationKey: "out/f.txt",
  size: 10,
  startedAt: 1_800_000_000,
  copyId: COPY_ID,
};

const ui = (node: React.ReactElement) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <I18nProvider>{node}</I18nProvider>
    </QueryClientProvider>
  );
const button = (name: string) => screen.getByRole("button", { name });
const field = (label: string) => screen.getByLabelText(label);

describe("BucketCopyToButton", () => {
  beforeEach(() => bucketCopyMutate.mockReset());

  it("is not drawn when no bucket is configured", () => {
    ui(<BucketCopyToButton fileKey="a/f.txt" fileName="f.txt" targets={[]} onStarted={vi.fn()} />);
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("sends the target by index and a key relative to its prefix, and reports the copy it started", async () => {
    bucketCopyMutate.mockResolvedValue(ACCEPTED);
    const onStarted = vi.fn();
    ui(<BucketCopyToButton fileKey="a/f.txt" fileName="f.txt" targets={TARGETS} onStarted={onStarted} />);
    fireEvent.click(button(t.bcToBucket));
    fireEvent.change(field(t.bcTargetTo), { target: { value: "1" } });
    fireEvent.change(field(t.bcKeyTo), { target: { value: "out/f.txt" } });
    fireEvent.click(button(t.bcStart));
    await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
    expect(bucketCopyMutate).toHaveBeenCalledWith({
      action: "copyToBucket",
      params: { targetIndex: 1, sourceKey: "a/f.txt", destinationKey: "out/f.txt" },
    });
    // No bucket name in the request: the function takes the bucket from its own configuration.
    expect(Object.keys(bucketCopyMutate.mock.calls[0][0].params)).not.toContain("bucket");
    expect(onStarted).toHaveBeenCalledWith(
      expect.objectContaining({ copyId: COPY_ID, direction: "toBucket", targetLabel: "Second", name: "f.txt" })
    );
  });

  it("does not start with an empty key or a key that names a folder", () => {
    ui(<BucketCopyToButton fileKey="a/f.txt" fileName="f.txt" targets={TARGETS} onStarted={vi.fn()} />);
    fireEvent.click(button(t.bcToBucket));
    fireEvent.change(field(t.bcKeyTo), { target: { value: "" } });
    expect((button(t.bcStart) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(field(t.bcKeyTo), { target: { value: "dir/" } });
    expect((button(t.bcStart) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers the overwrite as a second, deliberate click when the destination is taken", async () => {
    bucketCopyMutate.mockResolvedValueOnce({ success: false, code: "EXISTS", error: "already exists" });
    bucketCopyMutate.mockResolvedValueOnce(ACCEPTED);
    const onStarted = vi.fn();
    ui(<BucketCopyToButton fileKey="a/f.txt" fileName="f.txt" targets={TARGETS} onStarted={onStarted} />);
    fireEvent.click(button(t.bcToBucket));
    fireEvent.click(button(t.bcStart));
    const replace = await screen.findByRole("button", { name: t.bcReplace });
    expect(onStarted).not.toHaveBeenCalled();
    expect(bucketCopyMutate.mock.calls[0][0].params).not.toHaveProperty("overwrite");
    fireEvent.click(replace);
    await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
    expect(bucketCopyMutate.mock.calls[1][0].params).toMatchObject({ overwrite: true });
  });

  it("shows the server's message for any other refusal", async () => {
    bucketCopyMutate.mockResolvedValue({ success: false, code: "INVALID_KEY", error: "sourceKey is outside your folders" });
    ui(<BucketCopyToButton fileKey="a/f.txt" fileName="f.txt" targets={TARGETS} onStarted={vi.fn()} />);
    fireEvent.click(button(t.bcToBucket));
    fireEvent.click(button(t.bcStart));
    expect(await screen.findByText("sourceKey is outside your folders")).toBeTruthy();
  });

  it("does not report a copy the function accepted without a copyId", async () => {
    bucketCopyMutate.mockResolvedValue({ ...ACCEPTED, copyId: undefined });
    const onStarted = vi.fn();
    ui(<BucketCopyToButton fileKey="a/f.txt" fileName="f.txt" targets={TARGETS} onStarted={onStarted} />);
    fireEvent.click(button(t.bcToBucket));
    fireEvent.click(button(t.bcStart));
    expect(await screen.findByText(t.bcStartFailed)).toBeTruthy();
    expect(onStarted).not.toHaveBeenCalled();
  });
});

describe("BucketCopyFromButton", () => {
  beforeEach(() => bucketCopyMutate.mockReset());

  it("lands the object in the folder being viewed under its own name", async () => {
    bucketCopyMutate.mockResolvedValue({ ...ACCEPTED, destinationKey: "reports/2026/in.txt" });
    const onStarted = vi.fn();
    ui(<BucketCopyFromButton currentPrefix="reports/2026/" targets={TARGETS} onStarted={onStarted} />);
    fireEvent.click(button(t.bcFromBucket));
    fireEvent.change(field(t.bcKeyFrom), { target: { value: "inbox/in.txt" } });
    fireEvent.click(button(t.bcStart));
    await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
    expect(bucketCopyMutate).toHaveBeenCalledWith({
      action: "copyFromBucket",
      params: { targetIndex: 0, sourceKey: "inbox/in.txt", destinationKey: "reports/2026/in.txt" },
    });
    expect(onStarted).toHaveBeenCalledWith(
      expect.objectContaining({ direction: "fromBucket", name: "in.txt", destinationKey: "reports/2026/in.txt" })
    );
  });

  it("starts with nothing typed disabled", () => {
    ui(<BucketCopyFromButton currentPrefix="" targets={TARGETS} onStarted={vi.fn()} />);
    fireEvent.click(button(t.bcFromBucket));
    expect((button(t.bcStart) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("BucketCopyJobs", () => {
  const job = (over: Partial<CopyJob>): CopyJob => ({
    copyId: COPY_ID,
    direction: "toBucket",
    targetIndex: 0,
    targetLabel: "Archive",
    name: "f.txt",
    destinationKey: "f.txt",
    startedAt: 1,
    startedLocalMs: 1,
    expectedSize: 1,
    state: "running",
    ...over,
  });

  it("draws nothing without copies", () => {
    const { container } = ui(<BucketCopyJobs jobs={[]} onDismiss={vi.fn()} />);
    expect(container.querySelector("ul")).toBeNull();
  });

  it("names each copy by direction and says where it stands", () => {
    ui(
      <BucketCopyJobs
        jobs={[
          job({ copyId: "1".repeat(32) }),
          job({ copyId: "2".repeat(32), direction: "fromBucket", name: "in.txt", state: "done" }),
          job({ copyId: "3".repeat(32), state: "failed", error: "AccessDenied" }),
          job({ copyId: "4".repeat(32), state: "timeout" }),
        ]}
        onDismiss={vi.fn()}
      />
    );
    expect(screen.getByText("f.txt → Archive", { selector: ".bucket-copy-job.running .bucket-copy-job-line" })).toBeTruthy();
    expect(screen.getByText("Archive → in.txt")).toBeTruthy();
    expect(screen.getByText(t.bcRunning)).toBeTruthy();
    expect(screen.getByText(t.bcDone)).toBeTruthy();
    expect(screen.getByText(t.bcFailed)).toBeTruthy();
    expect(screen.getByText("AccessDenied")).toBeTruthy();
    expect(screen.getByText(t.bcTimeout)).toBeTruthy();
  });

  it("dismisses one copy by its id", () => {
    const onDismiss = vi.fn();
    ui(<BucketCopyJobs jobs={[job({})]} onDismiss={onDismiss} />);
    fireEvent.click(button(t.bcDismiss));
    expect(onDismiss).toHaveBeenCalledWith(COPY_ID);
  });
});


describe("choosing the object to bring in", () => {
  beforeEach(() => bucketCopyMutate.mockReset());

  const listing = (over: Record<string, unknown>) => ({
    success: true,
    folders: [],
    files: [],
    nextToken: null,
    ...over,
  });
  const openPicker = () => {
    ui(<BucketCopyFromButton currentPrefix="reports/" targets={TARGETS} onStarted={vi.fn()} />);
    fireEvent.click(button(t.bcFromBucket));
    fireEvent.click(button(t.bcBrowse));
  };

  it("lists the top of the chosen bucket by index and puts a picked file's key in the field", async () => {
    bucketCopyMutate.mockResolvedValue(
      listing({
        folders: ["inbox/"],
        files: [{ key: "a.txt", size: 2048, lastModified: null, storageClass: "STANDARD" }],
      })
    );
    openPicker();
    expect(await screen.findByText("inbox/")).toBeTruthy();
    expect(bucketCopyMutate).toHaveBeenCalledWith({
      action: "listBucketObjects",
      params: { targetIndex: 0, prefix: "" },
    });
    fireEvent.click(screen.getByText("a.txt"));
    expect((field(t.bcKeyFrom) as HTMLInputElement).value).toBe("a.txt");
    // The chooser closes once something is picked.
    expect(screen.queryByText("2.0 KB")).toBeNull();
  });

  it("opens a folder, shows names without the folder and goes back up", async () => {
    bucketCopyMutate.mockResolvedValueOnce(listing({ folders: ["inbox/"] }));
    bucketCopyMutate.mockResolvedValueOnce(
      listing({ files: [{ key: "inbox/in.txt", size: 5, lastModified: null, storageClass: "STANDARD" }] })
    );
    bucketCopyMutate.mockResolvedValue(listing({ folders: ["inbox/"] }));
    openPicker();
    fireEvent.click(await screen.findByText("inbox/"));
    expect(await screen.findByText("in.txt")).toBeTruthy();
    expect(bucketCopyMutate).toHaveBeenLastCalledWith({
      action: "listBucketObjects",
      params: { targetIndex: 0, prefix: "inbox/" },
    });
    fireEvent.click(button(t.bcUp));
    expect(await screen.findByText("inbox/")).toBeTruthy();
  });

  it("shows an archived file but does not let it be picked", async () => {
    bucketCopyMutate.mockResolvedValue(
      listing({ files: [{ key: "old.txt", size: 1, lastModified: null, storageClass: "GLACIER" }] })
    );
    openPicker();
    const item = (await screen.findByText("old.txt")).closest("button") as HTMLButtonElement;
    expect(item.disabled).toBe(true);
    expect(screen.getAllByText(t.bcArchived).length).toBeGreaterThan(0);
  });

  it("asks for the next page with the token", async () => {
    bucketCopyMutate.mockResolvedValueOnce(
      listing({ files: [{ key: "a.txt", size: 1, lastModified: null, storageClass: "STANDARD" }], nextToken: "tok" })
    );
    bucketCopyMutate.mockResolvedValueOnce(
      listing({ files: [{ key: "b.txt", size: 1, lastModified: null, storageClass: "STANDARD" }] })
    );
    openPicker();
    fireEvent.click(await screen.findByRole("button", { name: t.bcLoadMore }));
    expect(await screen.findByText("b.txt")).toBeTruthy();
    expect(bucketCopyMutate).toHaveBeenLastCalledWith({
      action: "listBucketObjects",
      params: { targetIndex: 0, prefix: "", continuationToken: "tok" },
    });
    expect(screen.queryByRole("button", { name: t.bcLoadMore })).toBeNull();
  });

  it("says so when the list cannot be loaded, and when the folder is empty", async () => {
    bucketCopyMutate.mockResolvedValueOnce({ success: false, code: "LIST_FAILED", error: "AccessDenied" });
    openPicker();
    expect(await screen.findByText(new RegExp(`${t.bcListFailed}: AccessDenied`))).toBeTruthy();
  });

  it("says when the folder is empty", async () => {
    bucketCopyMutate.mockResolvedValue(listing({}));
    openPicker();
    expect(await screen.findByText(t.bcListEmpty)).toBeTruthy();
  });
});
