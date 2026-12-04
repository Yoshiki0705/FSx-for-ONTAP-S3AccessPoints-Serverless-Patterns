import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

const bucketCopyMutate = vi.fn();
vi.mock("../../src/lib/dispatch", () => ({
  bucketCopyMutate: (call: unknown) => bucketCopyMutate(call),
}));

import {
  POLL_DELAYS_MS,
  POLL_GIVE_UP_MS,
  useBucketCopyJobs,
  useBucketCopyTargets,
  type NewCopyJob,
} from "../../src/hooks/useBucketCopy";

const JOB: NewCopyJob = {
  copyId: "a".repeat(32),
  direction: "fromBucket",
  targetIndex: 0,
  targetLabel: "Archive",
  name: "in.txt",
  destinationKey: "reports/in.txt",
  startedAt: 1_800_000_000,
  expectedSize: 40,
};

describe("useBucketCopyTargets", () => {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>
  );
  beforeEach(() => bucketCopyMutate.mockReset());

  it("returns the configured targets and asks nothing of an account that cannot write", async () => {
    bucketCopyMutate.mockResolvedValue({ configured: true, targets: [{ index: 0, label: "Archive", prefix: "x/" }] });
    const off = renderHook(() => useBucketCopyTargets(false), { wrapper });
    expect(off.result.current).toEqual([]);
    expect(bucketCopyMutate).not.toHaveBeenCalled();
    const on = renderHook(() => useBucketCopyTargets(true), { wrapper });
    await waitFor(() => expect(on.result.current).toHaveLength(1));
  });

  it.each([
    ["nothing configured", { configured: false, targets: [] }],
    ["a refusal", { error: "not allowed" }],
  ])("is empty for %s", async (_name, response) => {
    bucketCopyMutate.mockResolvedValue(response);
    const { result } = renderHook(() => useBucketCopyTargets(true), { wrapper });
    await waitFor(() => expect(bucketCopyMutate).toHaveBeenCalled());
    expect(result.current).toEqual([]);
  });
});

describe("useBucketCopyJobs", () => {
  beforeEach(() => {
    bucketCopyMutate.mockReset();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

  it("asks with the copyId and the destination, and settles on done, reloading for a copy into the Access Point", async () => {
    bucketCopyMutate.mockResolvedValueOnce({ success: true, state: "pending" });
    bucketCopyMutate.mockResolvedValueOnce({ success: true, state: "done", size: 40 });
    const onDone = vi.fn();
    const { result } = renderHook(() => useBucketCopyJobs(onDone));
    act(() => result.current.add(JOB));
    expect(result.current.jobs[0].state).toBe("running");
    await advance(POLL_DELAYS_MS[0]);
    expect(bucketCopyMutate).toHaveBeenCalledWith({
      action: "copyStatus",
      params: {
        targetIndex: 0,
        direction: "fromBucket",
        destinationKey: "reports/in.txt",
        startedAt: JOB.startedAt,
        expectedSize: 40,
        copyId: JOB.copyId,
      },
    });
    expect(result.current.jobs[0].state).toBe("running");
    await advance(POLL_DELAYS_MS[1]);
    expect(result.current.jobs[0].state).toBe("done");
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("does not reload for a copy that went to a bucket", async () => {
    bucketCopyMutate.mockResolvedValue({ success: true, state: "done" });
    const onDone = vi.fn();
    const { result } = renderHook(() => useBucketCopyJobs(onDone));
    act(() => result.current.add({ ...JOB, direction: "toBucket" }));
    await advance(POLL_DELAYS_MS[0]);
    expect(result.current.jobs[0].state).toBe("done");
    expect(onDone).not.toHaveBeenCalled();
  });

  it("shows the server's message for a copy that failed", async () => {
    bucketCopyMutate.mockResolvedValue({ success: true, state: "failed", error: "AccessDenied on the volume" });
    const { result } = renderHook(() => useBucketCopyJobs());
    act(() => result.current.add(JOB));
    await advance(POLL_DELAYS_MS[0]);
    expect(result.current.jobs[0]).toMatchObject({ state: "failed", error: "AccessDenied on the volume" });
  });

  it("stops at a refusal, because asking again will not change it", async () => {
    bucketCopyMutate.mockResolvedValue({ success: false, code: "INVALID_KEY", error: "outside your folders" });
    const { result } = renderHook(() => useBucketCopyJobs());
    act(() => result.current.add(JOB));
    await advance(POLL_DELAYS_MS[0]);
    expect(result.current.jobs[0].state).toBe("failed");
    await advance(60_000);
    expect(bucketCopyMutate).toHaveBeenCalledTimes(1);
  });

  it("gives up after repeated failed questions", async () => {
    bucketCopyMutate.mockRejectedValue(new Error("network"));
    const { result } = renderHook(() => useBucketCopyJobs());
    act(() => result.current.add(JOB));
    for (let i = 0; i < 4; i++) await advance(POLL_DELAYS_MS[Math.min(i, POLL_DELAYS_MS.length - 1)]);
    expect(result.current.jobs[0].state).toBe("timeout");
    expect(bucketCopyMutate).toHaveBeenCalledTimes(4);
  });

  it("stops waiting after the give-up time while the answer stays pending", async () => {
    bucketCopyMutate.mockResolvedValue({ success: true, state: "pending" });
    const { result } = renderHook(() => useBucketCopyJobs());
    act(() => result.current.add(JOB));
    await advance(POLL_GIVE_UP_MS + 60_000);
    expect(result.current.jobs[0].state).toBe("timeout");
  });

  it("forgets a dismissed copy and asks no more about it", async () => {
    bucketCopyMutate.mockResolvedValue({ success: true, state: "pending" });
    const { result } = renderHook(() => useBucketCopyJobs());
    act(() => result.current.add(JOB));
    act(() => result.current.dismiss(JOB.copyId));
    await advance(60_000);
    expect(result.current.jobs).toEqual([]);
    expect(bucketCopyMutate).not.toHaveBeenCalled();
  });
});
