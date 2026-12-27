import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "../../i18n";
import { fsxCloneMutate, fsxCloneQuery } from "../../lib/dispatch";
import { asSnapshotId } from "../../lib/dispatchActions";
import { errorMessage } from "../../lib/portalQuery";

interface CloneRow {
  name: string;
  alias: string;
  lifecycle: string;
  volumeId: string;
  creationTime: string;
}

interface CloneList {
  configured?: boolean;
  clones?: CloneRow[];
  error?: string;
}

interface StartResult {
  success?: boolean;
  executionArn?: string;
  error?: string;
}

interface CloneStatus {
  success?: boolean;
  status?: string;
  alias?: string;
  ttlSeconds?: number;
  failure?: string;
  cause?: string;
  error?: string;
}

/** Same rule as the handler: a letter first, then letters, digits and `_`, 60 characters at most. */
const CLONE_NAME = /^[A-Za-z][A-Za-z0-9_]{0,59}$/;
const MIN_TTL_HOURS = 1;
const MAX_TTL_HOURS = 720;
const POLL_MS = 10_000;

/** An idempotency key for one click. Not a secret, so Math.random is enough. */
function newRequestId(): string {
  return Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join("");
}

interface Props {
  /** The parent volume, once the ID typed above is well formed; otherwise the empty string. */
  parentVolumeId: string;
  /** The snapshot the clone is taken from, or null for a clone of the volume's current data. */
  snapshotId: string | null;
  onClearSnapshot: () => void;
}

/**
 * Create a clone with S3 Access Points, follow it until it is ready, and list the clones.
 *
 * The portal starts the Provision state machine of `clone-with-s3ap.yaml`; it does not create
 * volumes or access points itself. The SVM, the access point's file system user and its name
 * prefix come from the deployment, not from this form. The clone and its access point are
 * deleted by the template when the TTL ends, and the screen says so.
 *
 * Status polling is a query with a refetch interval, so it stops on its own when the status
 * is no longer RUNNING and when the component unmounts.
 */
export function FsxCloneManager({ parentVolumeId, snapshotId, onClearSnapshot }: Props) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [ttlHours, setTtlHours] = useState("24");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [execution, setExecution] = useState<{ arn: string; name: string } | null>(null);
  const [copied, setCopied] = useState(false);

  /** A refusal this function makes gets its own sentence; an AWS error code is shown as is. */
  function failureText(code: string): string {
    if (code === "VolumeNotInFileSystem") return t("fsxCloneErrVolume");
    if (code === "SnapshotNotOnVolume") return t("fsxCloneErrSnapshot");
    if (code === "FileSystemUserNotAllowed") return t("fsxCloneErrFileSystemUser");
    return t("fsxCloneError").replace("{code}", code);
  }

  const list = useQuery({
    queryKey: ["fsx", "listClones"],
    queryFn: async () => {
      const out = await fsxCloneQuery<CloneList>({ action: "listClones" });
      if (out?.error) throw new Error(failureText(out.error));
      return out;
    },
    staleTime: 30_000,
  });

  const status = useQuery({
    queryKey: ["fsx", "cloneStatus", execution?.arn ?? null],
    enabled: execution !== null,
    retry: false,
    staleTime: 0,
    queryFn: async () => {
      const out = await fsxCloneQuery<CloneStatus>({
        action: "getCloneStatus",
        params: { executionArn: execution?.arn ?? "" },
      });
      if (!out || out.error) throw new Error(failureText(out?.error ?? "UnknownError"));
      return out;
    },
    refetchInterval: (query) => (query.state.data?.status === "RUNNING" ? POLL_MS : false),
  });

  const finished = status.data?.status !== undefined && status.data.status !== "RUNNING";
  useEffect(() => {
    // A finished clone appears in (or leaves) the list.
    if (finished) void queryClient.invalidateQueries({ queryKey: ["fsx", "listClones"] });
  }, [finished, queryClient]);

  const ttl = Number(ttlHours);
  const ttlValid = Number.isInteger(ttl) && ttl >= MIN_TTL_HOURS && ttl <= MAX_TTL_HOURS;
  const configured = list.data?.configured !== false;
  const running = execution !== null && !finished && !status.error;
  const canCreate = configured && parentVolumeId !== "" && CLONE_NAME.test(name.trim()) && ttlValid && !busy && !running;

  async function start() {
    setBusy(true);
    setMessage(null);
    setCopied(false);
    try {
      const out = await fsxCloneMutate<StartResult>({
        action: "startClone",
        params: {
          parentVolumeId,
          cloneName: name.trim(),
          ttlHours: ttl,
          requestId: newRequestId(),
          ...(snapshotId ? { snapshotId: asSnapshotId(snapshotId) } : {}),
        },
      });
      if (!out || out.error || !out.success || !out.executionArn) {
        setMessage(failureText(out?.error ?? "UnknownError"));
        return;
      }
      setExecution({ arn: out.executionArn, name: name.trim() });
    } catch (e) {
      setMessage(errorMessage(e, t("fsxCloneError").replace("{code}", "")) ?? "");
    } finally {
      setBusy(false);
    }
  }

  async function copyAlias(alias: string) {
    try {
      await navigator.clipboard.writeText(alias);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  const result = status.data;
  const clones = list.data?.clones ?? [];
  return (
    <section className="fsx-clone-manager">
      <h4>{t("fsxCloneTitle")}</h4>
      <p className="rm-hint">{t("fsxCloneDescription")}</p>
      {list.error && <p className="rm-error">{errorMessage(list.error, "")}</p>}
      {!configured && <p className="rm-empty">{t("fsxCloneNotConfigured")}</p>}

      {configured && (
        <div>
          <h5>{t("fsxCloneFormTitle")}</h5>
          {parentVolumeId === "" && <p className="rm-hint">{t("fsxCloneNeedsVolume")}</p>}
          {snapshotId && (
            <p>
              {t("fsxCloneFromSnapshot").replace("{id}", snapshotId)}{" "}
              <button className="action-btn" onClick={onClearSnapshot} disabled={busy || running}>
                {t("fsxCloneFromSnapshotClear")}
              </button>
            </p>
          )}
          <div className="dialog-field">
            <label htmlFor="fsx-clone-name">{t("fsxCloneNameLabel")}</label>
            <input
              id="fsx-clone-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={busy || running}
            />
            <small>{t("fsxCloneNameHint")}</small>
          </div>
          <div className="dialog-field">
            <label htmlFor="fsx-clone-ttl">{t("fsxCloneTtlLabel")}</label>
            <input
              id="fsx-clone-ttl"
              type="number"
              min={MIN_TTL_HOURS}
              max={MAX_TTL_HOURS}
              value={ttlHours}
              onChange={(e) => setTtlHours(e.target.value)}
              disabled={busy || running}
            />
            <small>{t("fsxCloneTtlHint")}</small>
          </div>
          <button className="action-btn" onClick={() => void start()} disabled={!canCreate}>
            {busy ? t("fsxCloneStarting") : t("fsxCloneCreateBtn")}
          </button>
        </div>
      )}

      {message && (
        <p className="error-message" role="alert">
          {message}
        </p>
      )}
      {status.error && (
        <p className="error-message" role="alert">
          {errorMessage(status.error, "")}
        </p>
      )}
      {execution && running && (
        <p role="status">{t("fsxCloneRunning").replace("{name}", execution.name)}</p>
      )}
      {result?.status === "SUCCEEDED" && (
        <div role="status">
          <p>{t("fsxCloneDone").replace("{hours}", String(Math.round((result.ttlSeconds ?? 0) / 3600)))}</p>
          <p>
            <strong>{t("fsxCloneAliasLabel")}</strong> <code>{result.alias}</code>{" "}
            <button className="action-btn" onClick={() => void copyAlias(result.alias ?? "")}>
              {copied ? t("fsxCloneCopied") : t("fsxCloneCopyBtn")}
            </button>
          </p>
        </div>
      )}
      {finished && result?.status !== "SUCCEEDED" && (
        <p className="error-message" role="alert">
          {t("fsxCloneFailed").replace(
            "{code}",
            [result?.failure || result?.status, result?.cause].filter(Boolean).join(": "),
          )}
        </p>
      )}

      {configured && (
        <div>
          <h5>{t("fsxCloneListTitle")}</h5>
          {!list.isPending && !list.error && clones.length === 0 && <p className="rm-empty">{t("fsxCloneListEmpty")}</p>}
          {clones.length > 0 && (
            <table className="rm-table" style={{ fontSize: "0.85rem" }}>
              <thead>
                <tr>
                  <th>{t("fsxCloneColName")}</th>
                  <th>{t("fsxCloneColAlias")}</th>
                  <th>{t("fsxCloneColState")}</th>
                  <th>{t("fsxCloneColVolume")}</th>
                  <th>{t("fsxCloneColCreated")}</th>
                </tr>
              </thead>
              <tbody>
                {clones.map((c) => (
                  <tr key={c.name}>
                    <td>{c.name}</td>
                    <td>
                      <code>{c.alias}</code>
                    </td>
                    <td>{c.lifecycle}</td>
                    <td>{c.volumeId}</td>
                    <td>{c.creationTime}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
