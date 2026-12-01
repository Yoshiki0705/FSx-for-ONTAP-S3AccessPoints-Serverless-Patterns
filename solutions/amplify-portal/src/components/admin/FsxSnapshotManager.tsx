import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "../../i18n";
import { fsxReadQuery, fsxSnapshotMutate } from "../../lib/dispatch";
import { asSnapshotId } from "../../lib/dispatchActions";
import { errorMessage } from "../../lib/portalQuery";
import { FsxCloneManager } from "./FsxCloneManager";

interface FsxSnapshot {
  id: string;
  name: string;
  volumeId: string;
  lifecycle: string;
  creationTime: string;
  /** Null when the listing did not read tags (no volume given). */
  managedByPortal: boolean | null;
  locked: boolean;
}

interface FsxSnapshotList {
  configured?: boolean;
  snapshots?: FsxSnapshot[];
}

interface WriteResult {
  success?: boolean;
  snapshotId?: string;
}

/** The shape FSx and the handler accept: fsvol- and 17 hex digits. */
const VOLUME_ID = /^fsvol-[0-9a-f]{17}$/;
/** FSx's own rule for a snapshot name. */
const SNAPSHOT_NAME = /^[a-zA-Z0-9_:.-]{1,203}$/;
/** States that change on their own, so the list is re-read until they settle. */
const TRANSIENT = new Set(["PENDING", "CREATING", "DELETING"]);

/**
 * Snapshots listed, created and deleted through the Amazon FSx API.
 *
 * Shown on the snapshot screen beside the ONTAP listing. Only snapshots the portal created
 * (tag `ManagedBy=portal`) can be deleted here, and a locked one never can: locking
 * (Tamperproof) stays on the ONTAP REST screen above, because how the FSx API treats a
 * locked snapshot is not measured. The reason a row has no delete button is written on the
 * row instead of leaving the button disabled without explanation.
 */
export function FsxSnapshotManager() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [volumeId, setVolumeId] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  /** The snapshot a clone would be taken from, chosen with a row button. */
  const [cloneFrom, setCloneFrom] = useState<{ id: string; volumeId: string } | null>(null);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const volumeValid = VOLUME_ID.test(volumeId.trim());
  const volumeFilter = volumeValid ? volumeId.trim() : "";
  const queryKey = ["fsx", "listSnapshots", volumeFilter || null];

  const { data, isPending, error } = useQuery({
    queryKey,
    queryFn: async () => {
      const out = await fsxReadQuery<FsxSnapshotList>({
        action: "listSnapshots",
        ...(volumeFilter ? { params: { volumeId: volumeFilter } } : {}),
      });
      if (out?.error) {
        throw new Error(failureText(out.error));
      }
      return out;
    },
    refetchInterval: (query) =>
      query.state.data?.snapshots?.some((s) => TRANSIENT.has(s.lifecycle)) ? 5000 : false,
    staleTime: 30_000,
  });

  /** A refusal this function makes gets its own sentence; an AWS error code is shown as is. */
  function failureText(code: string): string {
    if (code === "NotCreatedByPortal") return t("fsxSnapNotCreatedByPortal");
    if (code === "SnapshotLocked") return t("fsxSnapLockedRefused");
    return t("fsxSnapError").replace("{code}", code);
  }

  async function create() {
    setBusy(true);
    setMessage(null);
    try {
      const out = await fsxSnapshotMutate<WriteResult>({
        action: "createSnapshot",
        params: { volumeId: volumeId.trim(), name: name.trim() },
      });
      if (!out || out.error || !out.success) {
        setMessage({ kind: "error", text: failureText(out?.error ?? "UnknownError") });
        return;
      }
      setMessage({ kind: "ok", text: t("fsxSnapCreated").replace("{id}", out.snapshotId ?? "") });
      setName("");
      await queryClient.invalidateQueries({ queryKey: ["fsx", "listSnapshots"] });
    } catch (e) {
      setMessage({ kind: "error", text: errorMessage(e, t("fsxSnapError").replace("{code}", "")) ?? "" });
    } finally {
      setBusy(false);
    }
  }

  async function remove(snapshot: FsxSnapshot) {
    if (!window.confirm(t("fsxSnapDeleteConfirm").replace("{id}", snapshot.id))) return;
    setBusy(true);
    setMessage(null);
    try {
      const out = await fsxSnapshotMutate<WriteResult>({
        action: "deleteSnapshot",
        params: { snapshotId: asSnapshotId(snapshot.id), confirm: true },
      });
      if (!out || out.error || !out.success) {
        setMessage({ kind: "error", text: failureText(out?.error ?? "UnknownError") });
        return;
      }
      setMessage({ kind: "ok", text: t("fsxSnapDeleted").replace("{id}", snapshot.id) });
      await queryClient.invalidateQueries({ queryKey: ["fsx", "listSnapshots"] });
    } catch (e) {
      setMessage({ kind: "error", text: errorMessage(e, t("fsxSnapError").replace("{code}", "")) ?? "" });
    } finally {
      setBusy(false);
    }
  }

  const snapshots = data?.snapshots ?? [];
  const configured = data?.configured !== false;
  const canCreate = configured && volumeValid && SNAPSHOT_NAME.test(name.trim()) && !busy;

  return (
    <section className="fsx-snapshot-manager">
      <h4>{t("fsxSnapTitle")}</h4>
      <p className="rm-hint">{t("fsxSnapDescription")}</p>
      {error && <p className="rm-error">{errorMessage(error, t("fsxSnapError").replace("{code}", ""))}</p>}
      {!configured && <p className="rm-empty">{t("fsxSnapNotConfigured")}</p>}

      <div className="dialog-field">
        <label htmlFor="fsx-snap-volume">{t("fsxSnapVolumeLabel")}</label>
        <input
          id="fsx-snap-volume"
          type="text"
          value={volumeId}
          placeholder={t("fsxSnapVolumePlaceholder")}
          onChange={(e) => {
            setVolumeId(e.target.value);
            // A snapshot belongs to one volume; typing another volume drops the choice.
            if (cloneFrom && cloneFrom.volumeId !== e.target.value.trim()) setCloneFrom(null);
          }}
          disabled={busy}
        />
        {volumeId.trim() !== "" && !volumeValid && <small className="rm-error">{t("fsxSnapInvalidVolume")}</small>}
      </div>
      <div className="dialog-field">
        <label htmlFor="fsx-snap-name">{t("fsxSnapNameLabel")}</label>
        <input
          id="fsx-snap-name"
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          disabled={busy}
        />
        <small>{t("fsxSnapNameHint")}</small>
      </div>
      <button className="action-btn" onClick={() => void create()} disabled={!canCreate}>
        {busy ? t("fsxSnapWorking") : t("fsxSnapCreateBtn")}
      </button>

      {message && (
        <p className={message.kind === "ok" ? "success-message" : "error-message"} role={message.kind === "ok" ? "status" : "alert"}>
          {message.text}
        </p>
      )}

      {configured && !isPending && !error && snapshots.length === 0 && <p className="rm-empty">{t("fsxSnapEmpty")}</p>}
      {snapshots.length > 0 && (
        <table className="rm-table" style={{ fontSize: "0.85rem" }}>
          <thead>
            <tr>
              <th>{t("fsxSnapColName")}</th>
              <th>{t("fsxSnapColVolume")}</th>
              <th>{t("fsxSnapColCreated")}</th>
              <th>{t("fsxSnapColState")}</th>
              <th>{t("fsxSnapColOrigin")}</th>
              <th>{t("fsxSnapColActions")}</th>
            </tr>
          </thead>
          <tbody>
            {snapshots.map((s) => (
              <tr key={s.id}>
                <td title={s.id}>{s.name}</td>
                <td>{s.volumeId}</td>
                <td>{s.creationTime}</td>
                <td>{s.lifecycle}</td>
                <td>
                  {s.managedByPortal === null
                    ? "—"
                    : s.managedByPortal
                      ? t("fsxSnapOriginPortal")
                      : t("fsxSnapOriginOutside")}
                </td>
                <td>
                  {s.lifecycle === "AVAILABLE" && (
                    <button
                      className="action-btn"
                      onClick={() => {
                        setVolumeId(s.volumeId);
                        setCloneFrom({ id: s.id, volumeId: s.volumeId });
                      }}
                      disabled={busy}
                    >
                      {t("fsxCloneFromSnapshotBtn")}
                    </button>
                  )}{" "}
                  {s.locked ? (
                    <span>{t("fsxSnapLockedRefused")}</span>
                  ) : s.managedByPortal ? (
                    <button className="action-btn" onClick={() => void remove(s)} disabled={busy || s.lifecycle !== "AVAILABLE"}>
                      {t("fsxSnapDeleteBtn")}
                    </button>
                  ) : s.managedByPortal === null ? (
                    <span>{t("fsxSnapOriginNeedsVolume")}</span>
                  ) : (
                    <span>{t("fsxSnapNotCreatedByPortal")}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <FsxCloneManager
        parentVolumeId={volumeFilter}
        snapshotId={cloneFrom?.id ?? null}
        onClearSnapshot={() => setCloneFrom(null)}
      />
    </section>
  );
}
