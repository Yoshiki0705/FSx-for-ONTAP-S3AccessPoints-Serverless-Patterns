/**
 * Copy between the portal's Access Point and the buckets the deployment configured.
 *
 * The data moves inside S3 and does not pass through the browser. The backend answers a start
 * at once, so a started copy is a line in `BucketCopyJobs` that is followed until it finishes
 * or fails (`useBucketCopyJobs`).
 *
 * Two controls start a copy: one in a file's row menu (the file goes to a bucket) and one in the
 * toolbar (an object comes in from a bucket). The bucket side is typed as a key relative to the
 * configured prefix: nothing lists a bucket, and the person who asks for a bucket's object
 * already knows its name. A bucket is picked by its label; the bucket name is never sent or shown.
 */
import { useState } from "react";
import { bucketCopyMutate } from "../lib/dispatch";
import { useTranslation } from "../i18n";
import { Icon } from "./Icon";
import type { BucketCopyTarget, CopyJob, NewCopyJob } from "../hooks/useBucketCopy";

interface StartResponse {
  success?: boolean;
  accepted?: boolean;
  code?: string;
  error?: string;
  destinationKey?: string;
  size?: number;
  startedAt?: number;
  copyId?: string;
}

/** The last segment of a key. */
function baseName(key: string): string {
  return key.replace(/\/+$/, "").split("/").pop() ?? key;
}

/** How a target reads in a list: its label, and the folder inside the bucket when there is one. */
function targetText(target: BucketCopyTarget): string {
  return target.prefix ? `${target.label} (${target.prefix})` : target.label;
}

interface PanelProps {
  targets: BucketCopyTarget[];
  onStarted: (job: NewCopyJob) => void;
}

/**
 * The part both controls share: choose a bucket, name the object, start, and offer the
 * deliberate second click when the destination is already taken.
 */
function useStart(
  direction: "toBucket" | "fromBucket",
  targets: BucketCopyTarget[],
  onStarted: (job: NewCopyJob) => void,
  onAccepted: () => void
) {
  const { t } = useTranslation();
  const [targetIndex, setTargetIndex] = useState(targets[0]?.index ?? 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [occupied, setOccupied] = useState(false);
  const target = targets.find((x) => x.index === targetIndex) ?? targets[0];

  const start = async (params: { sourceKey: string; destinationKey: string }, name: string, overwrite?: true) => {
    if (!target) return;
    setBusy(true);
    setError(null);
    setOccupied(false);
    try {
      const res = await bucketCopyMutate<StartResponse>({
        action: direction === "toBucket" ? "copyToBucket" : "copyFromBucket",
        params: { targetIndex: target.index, ...params, ...(overwrite ? { overwrite } : {}) },
      });
      if (res?.success && res.accepted && res.copyId) {
        onStarted({
          copyId: res.copyId,
          direction,
          targetIndex: target.index,
          targetLabel: target.label,
          name,
          destinationKey: res.destinationKey ?? params.destinationKey,
          startedAt: res.startedAt ?? Date.now() / 1000,
          expectedSize: res.size ?? 0,
        });
        onAccepted();
      } else if (res?.code === "EXISTS") {
        setOccupied(true);
      } else {
        setError(res?.error || t("bcStartFailed"));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t("bcStartFailed"));
    } finally {
      setBusy(false);
    }
  };

  return { target, targetIndex, setTargetIndex, busy, error, occupied, start };
}

function TargetSelect({
  id,
  label,
  targets,
  value,
  onChange,
}: {
  id: string;
  label: string;
  targets: BucketCopyTarget[];
  value: number;
  onChange: (index: number) => void;
}) {
  return (
    <>
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {targets.map((x) => (
          <option key={x.index} value={x.index}>
            {targetText(x)}
          </option>
        ))}
      </select>
    </>
  );
}

interface ToBucketProps extends PanelProps {
  fileKey: string;
  fileName: string;
}

/** In a file's row menu: copy this file into a configured bucket. */
export function BucketCopyToButton({ fileKey, fileName, targets, onStarted }: ToBucketProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState(fileName);
  const { target, targetIndex, setTargetIndex, busy, error, occupied, start } = useStart(
    "toBucket",
    targets,
    onStarted,
    () => setOpen(false)
  );
  if (targets.length === 0 || !target) return null;
  const lands = `${target.prefix}${key}`;
  const run = (overwrite?: true) => start({ sourceKey: fileKey, destinationKey: key }, fileName, overwrite);
  const unusable = key.trim() === "" || key.endsWith("/");
  return (
    <span className="fl-copy-move">
      <button
        className="fl-btn"
        onClick={() => setOpen((v) => !v)}
        title={t("bcToBucket")}
        aria-label={t("bcToBucket")}
        aria-expanded={open}
      >
        <Icon name="cloud" />
      </button>
      {open && (
        <div className="fl-copy-move-panel" role="dialog" aria-label={t("bcToBucket")}>
          <TargetSelect
            id={`bc-to-target-${fileKey}`}
            label={t("bcTargetTo")}
            targets={targets}
            value={targetIndex}
            onChange={setTargetIndex}
          />
          <label htmlFor={`bc-to-key-${fileKey}`}>{t("bcKeyTo")}</label>
          <input id={`bc-to-key-${fileKey}`} type="text" value={key} onChange={(e) => setKey(e.target.value)} />
          <p className="rm-hint">
            {t("bcLandsAt")}: <code>{`${target.label} / ${lands}`}</code>
          </p>
          <p className="rm-hint">{t("bcMetadataNote")}</p>
          <div className="fl-copy-move-actions">
            <button className="rm-btn-primary" onClick={() => void run()} disabled={busy || unusable}>
              {t("bcStart")}
            </button>
          </div>
          {occupied ? (
            <>
              <div className="error-message">{t("bcOccupied").replace("{key}", lands)}</div>
              <button className="rm-btn-sm fl-replace" onClick={() => void run(true)} disabled={busy}>
                {t("bcReplace")}
              </button>
            </>
          ) : (
            error && <div className="error-message">{error}</div>
          )}
        </div>
      )}
    </span>
  );
}

interface FromBucketProps extends PanelProps {
  currentPrefix: string;
}

/** In the toolbar: bring an object from a configured bucket into the folder being viewed. */
export function BucketCopyFromButton({ currentPrefix, targets, onStarted }: FromBucketProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [sourceKey, setSourceKey] = useState("");
  const [folder, setFolder] = useState(currentPrefix);
  const { target, targetIndex, setTargetIndex, busy, error, occupied, start } = useStart(
    "fromBucket",
    targets,
    onStarted,
    () => setOpen(false)
  );
  if (targets.length === 0 || !target) return null;
  const name = baseName(sourceKey);
  const destinationKey = `${folder.replace(/\/*$/, "")}/${name}`.replace(/^\//, "");
  const unusable = sourceKey.trim() === "" || sourceKey.endsWith("/");
  const run = (overwrite?: true) => start({ sourceKey, destinationKey }, name, overwrite);
  return (
    <span className="fl-copy-move">
      <button
        className="rm-btn-sm"
        onClick={() => {
          // The folder being viewed may have changed since the panel was last open.
          if (!open) setFolder(currentPrefix);
          setOpen((v) => !v);
        }}
        aria-expanded={open}
      >
        <Icon name="cloud" className="icon-lead" />
        {t("bcFromBucket")}
      </button>
      {open && (
        <div className="fl-copy-move-panel" role="dialog" aria-label={t("bcFromBucket")}>
          <TargetSelect
            id="bc-from-target"
            label={t("bcTargetFrom")}
            targets={targets}
            value={targetIndex}
            onChange={setTargetIndex}
          />
          <label htmlFor="bc-from-key">{t("bcKeyFrom")}</label>
          <input id="bc-from-key" type="text" value={sourceKey} onChange={(e) => setSourceKey(e.target.value)} />
          <label htmlFor="bc-from-folder">{t("bcSaveFolder")}</label>
          <input id="bc-from-folder" type="text" value={folder} onChange={(e) => setFolder(e.target.value)} />
          {!unusable && (
            <p className="rm-hint">
              {t("bcLandsAt")}: <code>{destinationKey}</code>
            </p>
          )}
          <p className="rm-hint">{t("bcMetadataNote")}</p>
          <div className="fl-copy-move-actions">
            <button className="rm-btn-primary" onClick={() => void run()} disabled={busy || unusable}>
              {t("bcStart")}
            </button>
          </div>
          {occupied ? (
            <>
              <div className="error-message">{t("bcOccupied").replace("{key}", destinationKey)}</div>
              <button className="rm-btn-sm fl-replace" onClick={() => void run(true)} disabled={busy}>
                {t("bcReplace")}
              </button>
            </>
          ) : (
            error && <div className="error-message">{error}</div>
          )}
        </div>
      )}
    </span>
  );
}

/** The copies this session started, with where each one stands. */
export function BucketCopyJobs({ jobs, onDismiss }: { jobs: CopyJob[]; onDismiss: (copyId: string) => void }) {
  const { t } = useTranslation();
  if (jobs.length === 0) return null;
  return (
    <ul className="bucket-copy-jobs" aria-label={t("bcJobsTitle")} aria-live="polite">
      {jobs.map((job) => {
        const line =
          job.direction === "toBucket"
            ? `${job.name} → ${job.targetLabel}`
            : `${job.targetLabel} → ${job.name}`;
        return (
          <li key={job.copyId} className={`bucket-copy-job ${job.state}`}>
            <Icon
              name={job.state === "done" ? "check-circle" : job.state === "running" ? "hourglass" : "x-circle"}
              className="icon-lead"
            />
            <span className="bucket-copy-job-line">{line}</span>
            <span className="bucket-copy-job-state">
              {job.state === "running" && t("bcRunning")}
              {job.state === "done" && t("bcDone")}
              {job.state === "failed" && t("bcFailed")}
              {job.state === "timeout" && t("bcTimeout")}
            </span>
            {job.state === "failed" && job.error && <span className="bucket-copy-job-error">{job.error}</span>}
            <button className="rm-btn-sm" onClick={() => onDismiss(job.copyId)} aria-label={t("bcDismiss")}>
              <Icon name="close" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
