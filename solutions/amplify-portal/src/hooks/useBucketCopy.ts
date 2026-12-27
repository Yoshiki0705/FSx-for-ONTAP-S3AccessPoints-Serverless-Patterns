/**
 * State behind the bucket copy controls: which buckets are configured, and the copies this
 * session has started.
 *
 * The backend answers a start at once and runs the copy in a separate invocation, so a copy is
 * followed by asking `copyStatus` until it reports `done` or `failed`. The `copyId` the start
 * returns is what lets a failure reach the screen; without it a failed copy reads as `pending`.
 *
 * The copies are held in memory only. A reload forgets them, and the copy keeps running.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { bucketCopyMutate } from "../lib/dispatch";

/** A configured bucket as the function shows it: label and key prefix, never the bucket name. */
export interface BucketCopyTarget {
  index: number;
  label: string;
  prefix: string;
}

export type CopyDirection = "toBucket" | "fromBucket";
export type CopyJobState = "running" | "done" | "failed" | "timeout";

/** One copy this session started. */
export interface CopyJob {
  copyId: string;
  direction: CopyDirection;
  targetIndex: number;
  /** The label of the bucket, for the line that names the copy. */
  targetLabel: string;
  /** The file's name, for the line that names the copy. */
  name: string;
  /** The destination key as `copyStatus` expects it. */
  destinationKey: string;
  /** The server's time for the start, in epoch seconds; `copyStatus` compares the object's time with it. */
  startedAt: number;
  /** This browser's clock when the start returned, for how long to keep asking. */
  startedLocalMs: number;
  expectedSize: number;
  state: CopyJobState;
  /** The server's message when `state` is `failed`. */
  error?: string;
}

/** What a start returned, plus what the caller knows about the copy. */
export type NewCopyJob = Omit<CopyJob, "state" | "error" | "startedLocalMs">;

/** Milliseconds between asking, growing from two seconds to thirty. */
export const POLL_DELAYS_MS = [2000, 3000, 5000, 8000, 13000, 21000, 30000];
/** Stop asking after this long. The function's own limit is 15 minutes. */
export const POLL_GIVE_UP_MS = 15 * 60 * 1000;
/** Failed questions in a row that end the wait, so a broken network does not poll for ever. */
const MAX_CONSECUTIVE_FAILURES = 4;

interface ListTargetsResponse {
  configured?: boolean;
  targets?: BucketCopyTarget[];
}

/**
 * The buckets this account may copy to and from.
 *
 * @param enabled False for an account that cannot write; the question is not asked then.
 * @returns The targets, empty while loading, when nothing is configured, or when refused.
 */
export function useBucketCopyTargets(enabled: boolean): BucketCopyTarget[] {
  const { data } = useQuery({
    queryKey: ["bucketCopy", "targets"],
    enabled,
    // The list changes with a deployment, not during a session.
    staleTime: 10 * 60 * 1000,
    retry: false,
    queryFn: async () => {
      const response = await bucketCopyMutate<ListTargetsResponse>({ action: "listTargets" });
      if (!response || response.error || response.configured !== true) return [];
      return response.targets ?? [];
    },
  });
  return enabled ? (data ?? []) : [];
}

interface StatusResponse {
  success?: boolean;
  state?: "pending" | "done" | "failed";
  error?: string;
}

/**
 * Follow the copies this session starts.
 *
 * @param onDone Called once for each copy that finished into the Access Point, so the listing
 *     can be reloaded.
 * @returns The copies, newest first, a way to add one and a way to forget one.
 */
export function useBucketCopyJobs(onDone?: (job: CopyJob) => void) {
  const [jobs, setJobs] = useState<CopyJob[]>([]);
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const onDoneRef = useRef(onDone);
  useEffect(() => {
    onDoneRef.current = onDone;
  }, [onDone]);

  const settle = useCallback((job: CopyJob, state: CopyJobState, error?: string) => {
    setJobs((all) => all.map((j) => (j.copyId === job.copyId ? { ...j, state, error } : j)));
    if (state === "done" && job.direction === "fromBucket") onDoneRef.current?.(job);
  }, []);

  // The next question is scheduled from inside the previous one, so `follow` reaches itself
  // through a ref rather than by name.
  const followRef = useRef<(job: CopyJob, attempt: number, failures: number) => void>(() => {});
  const follow = useCallback(
    (job: CopyJob, attempt: number, failures: number) => {
      const delay = POLL_DELAYS_MS[Math.min(attempt, POLL_DELAYS_MS.length - 1)];
      const timer = setTimeout(async () => {
        timers.current.delete(job.copyId);
        let status: StatusResponse | null;
        try {
          status = await bucketCopyMutate<StatusResponse>({
            action: "copyStatus",
            params: {
              targetIndex: job.targetIndex,
              direction: job.direction,
              destinationKey: job.destinationKey,
              startedAt: job.startedAt,
              expectedSize: job.expectedSize,
              copyId: job.copyId,
            },
          });
        } catch {
          status = null;
        }
        if (status?.success && status.state === "done") return settle(job, "done");
        if (status?.success && status.state === "failed") return settle(job, "failed", status.error);
        // A refusal ("not found", a boundary) will not change by asking again.
        if (status && status.success === false) return settle(job, "failed", status.error);
        const nextFailures = status?.success ? 0 : failures + 1;
        const overdue = Date.now() - job.startedLocalMs > POLL_GIVE_UP_MS;
        if (overdue || nextFailures >= MAX_CONSECUTIVE_FAILURES) return settle(job, "timeout");
        followRef.current(job, attempt + 1, nextFailures);
      }, delay);
      timers.current.set(job.copyId, timer);
    },
    [settle]
  );

  useEffect(() => {
    followRef.current = follow;
  }, [follow]);

  /** Add a copy the backend accepted and start following it. */
  const add = useCallback(
    (fresh: NewCopyJob) => {
      const job: CopyJob = { ...fresh, state: "running", startedLocalMs: Date.now() };
      setJobs((all) => [job, ...all.filter((j) => j.copyId !== job.copyId)]);
      follow(job, 0, 0);
    },
    [follow]
  );

  /** Forget a copy. One still running is not stopped: the backend has no way to cancel it. */
  const dismiss = useCallback((copyId: string) => {
    const timer = timers.current.get(copyId);
    if (timer) clearTimeout(timer);
    timers.current.delete(copyId);
    setJobs((all) => all.filter((j) => j.copyId !== copyId));
  }, []);

  useEffect(() => {
    const pending = timers.current;
    return () => {
      for (const timer of pending.values()) clearTimeout(timer);
      pending.clear();
    };
  }, []);

  return { jobs, add, dismiss };
}

/** An object in a configured bucket, with its key relative to the target's prefix. */
export interface BucketObject {
  key: string;
  size: number;
  lastModified: string | null;
  storageClass: string;
}

interface ListObjectsResponse {
  success?: boolean;
  error?: string;
  folders?: string[];
  files?: BucketObject[];
  nextToken?: string | null;
}

/**
 * A folder of a configured bucket, a page at a time.
 *
 * @param targetIndex Which configured bucket.
 * @param prefix The folder, relative to the target's prefix: empty for its top, otherwise ending in `/`.
 * @param enabled False until the picker is open, so a closed panel asks nothing.
 */
export function useBucketListing(targetIndex: number, prefix: string, enabled: boolean) {
  return useInfiniteQuery({
    queryKey: ["bucketCopy", "list", targetIndex, prefix],
    enabled,
    retry: false,
    staleTime: 15_000,
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) => {
      const response = await bucketCopyMutate<ListObjectsResponse>({
        action: "listBucketObjects",
        params: { targetIndex, prefix, ...(pageParam ? { continuationToken: pageParam } : {}) },
      });
      if (!response || response.error || response.success === false) {
        throw new Error(response?.error || "The bucket could not be listed");
      }
      return response;
    },
    getNextPageParam: (last) => last.nextToken ?? undefined,
  });
}
