import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { usePortalRole } from "../../hooks/usePortalRole";
import { useTranslation } from "../../i18n";
import { fsxPeerMutate, fsxReadQuery } from "../../lib/dispatch";
import { errorMessage } from "../../lib/portalQuery";

interface Reason {
  message: string;
  ontapCode: string;
  ontapMessage: string;
}

interface ClusterPeerRow {
  id: string;
  lifecycle: string;
  reason: Reason;
  peerClusterName: string;
  peerAddresses: string[];
  allowedSvmMode: string;
  allowedSvmIds: string[];
  status: string;
  passphraseSecretArn: string;
  /** Null when the tags could not be read. */
  managedByPortal: boolean | null;
}

interface SvmPeerRow {
  id: string;
  svmId: string;
  lifecycle: string;
  reason: Reason;
  state: string;
  peerSvmName: string;
  peerClusterName: string;
  applications: string[];
  managedByPortal: boolean | null;
}

interface PeerList {
  configured?: boolean;
  error?: string;
  clusterPeers?: ClusterPeerRow[];
  svmPeers?: SvmPeerRow[];
}

interface WriteResult {
  success?: boolean;
  error?: string;
  detail?: string;
  stage?: string;
  clusterPeerId?: string;
  svmPeerId?: string;
  passphraseSecretArn?: string;
  secretDeleted?: boolean;
  secretKept?: string;
}

/** The shapes the handler accepts (the FSx service model's patterns). */
const SVM_ID = /^svm-[0-9a-f]{17,}$/;
/** States that change on their own, so the lists are re-read until they settle. */
const TRANSIENT = new Set(["CREATING", "DELETING"]);
/** Only what can work for a peer in another cluster; FILE_COPY and LUN_COPY were refused by ONTAP (9895996). */
const APPLICATIONS = ["SNAPMIRROR", "FLEXCACHE"] as const;

/** An idempotency key for one click. Not a secret, so Math.random is enough. */
function newRequestId(): string {
  return Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join("");
}

/** One entry per non-empty line (or comma), trimmed. */
function entries(text: string): string[] {
  return text
    .split(/[\n,]/)
    .map((line) => line.trim())
    .filter((line) => line !== "");
}

/**
 * Cluster peers and SVM peers through the Amazon FSx API, beside the ONTAP REST panel.
 *
 * Everyone who can open this screen sees the lists. Only `peering-admin` sees the forms, and
 * the server enforces that: `fsxPeerMutation` names no other group. Creating a cluster peer
 * connects the file system to an ONTAP cluster outside this AWS account. The passphrase is
 * generated and stored by the function and is never shown here; the operator reads it from
 * Secrets Manager with their own permissions, using the ARN this screen shows.
 *
 * ONTAP's own error code and message are shown as returned, because that is what the
 * operator searches for.
 */
export function FsxPeerManager() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const role = usePortalRole();
  const canManage = role?.canManagePeers === true;

  const [addresses, setAddresses] = useState("");
  const [clusterName, setClusterName] = useState("");
  const [mode, setMode] = useState<"SPECIFIED" | "NONE">("SPECIFIED");
  const [allowedSvms, setAllowedSvms] = useState("");
  const [svmId, setSvmId] = useState("");
  const [peerSvmName, setPeerSvmName] = useState("");
  const [peerSvmCluster, setPeerSvmCluster] = useState("");
  const [applications, setApplications] = useState<string[]>(["SNAPMIRROR"]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  /** A refusal this function makes gets its own sentence; an AWS error code is shown as is. */
  function failureText(out: WriteResult | null | undefined, code: string): string {
    const known: Record<string, string> = {
      NotConfigured: t("fsxPeerErrNotConfigured"),
      PeerAddressNotAllowed: t("fsxPeerErrAddressNotAllowed"),
      InvalidPeerAddresses: t("fsxPeerErrAddressInvalid"),
      AllowedSvmModeNotAllowed: t("fsxPeerErrModeAll"),
      InvalidAllowedSvmIds: t("fsxPeerErrSvmIds"),
      SvmNotInFileSystem: t("fsxPeerErrSvmNotInFileSystem"),
      NotCreatedByPortal: t("fsxPeerNotCreatedByPortal"),
      PeerNotFound: t("fsxPeerErrNotFound"),
    };
    let text = known[code] ?? t("fsxPeerError").replace("{code}", code);
    if (out?.detail) text += ` (${out.detail})`;
    if (out?.stage === "peer" && out.secretDeleted) text += ` ${t("fsxPeerSecretDiscarded")}`;
    if (out?.secretKept) text += ` ${t("fsxPeerSecretKept").replace("{arn}", out.secretKept)}`;
    return text;
  }

  const clusters = useQuery({
    queryKey: ["fsx", "listClusterPeers"],
    queryFn: async () => {
      const out = await fsxReadQuery<PeerList>({ action: "listClusterPeers" });
      if (out?.error) throw new Error(t("fsxPeerError").replace("{code}", out.error));
      return out;
    },
    refetchInterval: (query) =>
      query.state.data?.clusterPeers?.some((p) => TRANSIENT.has(p.lifecycle)) ? 5000 : false,
    staleTime: 30_000,
  });
  const svmPeers = useQuery({
    queryKey: ["fsx", "listSvmPeers"],
    queryFn: async () => {
      const out = await fsxReadQuery<PeerList>({ action: "listSvmPeers" });
      if (out?.error) throw new Error(t("fsxPeerError").replace("{code}", out.error));
      return out;
    },
    refetchInterval: (query) =>
      query.state.data?.svmPeers?.some((p) => TRANSIENT.has(p.lifecycle)) ? 5000 : false,
    staleTime: 30_000,
  });

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["fsx", "listClusterPeers"] });
    await queryClient.invalidateQueries({ queryKey: ["fsx", "listSvmPeers"] });
  }

  async function run(work: () => Promise<WriteResult | null | undefined>, okText: (out: WriteResult) => string) {
    setBusy(true);
    setMessage(null);
    try {
      const out = await work();
      if (!out || out.error || !out.success) {
        setMessage({ kind: "error", text: failureText(out, out?.error ?? "UnknownError") });
        return;
      }
      setMessage({ kind: "ok", text: okText(out) });
      await refresh();
    } catch (e) {
      setMessage({ kind: "error", text: errorMessage(e, t("fsxPeerError").replace("{code}", "")) ?? "" });
    } finally {
      setBusy(false);
    }
  }

  const addressList = entries(addresses);
  const svmList = entries(allowedSvms);
  const clusterFormValid =
    // With mode NONE the SVM field is hidden and its text is ignored (it is not sent).
    addressList.length > 0 && (mode === "NONE" || (svmList.length > 0 && svmList.every((s) => SVM_ID.test(s))));
  const svmFormValid = SVM_ID.test(svmId.trim()) && peerSvmName.trim() !== "" && applications.length > 0;

  async function createClusterPeer() {
    if (!window.confirm(t("fsxPeerCreateClusterConfirm").replace("{addresses}", addressList.join(", ")))) return;
    await run(
      () =>
        fsxPeerMutate<WriteResult>({
          action: "createClusterPeer",
          params: {
            peerAddresses: addressList,
            allowedSvmMode: mode,
            ...(mode === "SPECIFIED" ? { allowedSvmIds: svmList } : {}),
            ...(clusterName.trim() ? { peerClusterName: clusterName.trim() } : {}),
            requestId: newRequestId(),
          },
        }),
      (out) =>
        t("fsxPeerClusterCreated")
          .replace("{id}", out.clusterPeerId ?? "")
          .replace("{arn}", out.passphraseSecretArn ?? ""),
    );
    setAddresses("");
  }

  async function createSvmPeer() {
    if (!window.confirm(t("fsxPeerCreateSvmConfirm").replace("{svm}", svmId.trim()).replace("{peer}", peerSvmName.trim()))) return;
    await run(
      () =>
        fsxPeerMutate<WriteResult>({
          action: "createSvmPeer",
          params: {
            svmId: svmId.trim(),
            peerSvmName: peerSvmName.trim(),
            applications,
            ...(peerSvmCluster.trim() ? { peerClusterName: peerSvmCluster.trim() } : {}),
            requestId: newRequestId(),
          },
        }),
      (out) => t("fsxPeerSvmCreated").replace("{id}", out.svmPeerId ?? ""),
    );
  }

  async function removeClusterPeer(peer: ClusterPeerRow) {
    if (!window.confirm(t("fsxPeerDeleteClusterConfirm").replace("{id}", peer.id))) return;
    await run(
      () => fsxPeerMutate<WriteResult>({ action: "deleteClusterPeer", params: { clusterPeerId: peer.id, confirm: true } }),
      () => t("fsxPeerDeleted").replace("{id}", peer.id),
    );
  }

  async function removeSvmPeer(peer: SvmPeerRow) {
    if (!window.confirm(t("fsxPeerDeleteSvmConfirm").replace("{id}", peer.id))) return;
    await run(
      () => fsxPeerMutate<WriteResult>({ action: "deleteSvmPeer", params: { svmPeerId: peer.id, confirm: true } }),
      () => t("fsxPeerDeleted").replace("{id}", peer.id),
    );
  }

  function toggleApplication(app: string) {
    setApplications((current) => (current.includes(app) ? current.filter((a) => a !== app) : [...current, app]));
  }

  function reasonText(reason: Reason): string {
    const code = reason.ontapCode ? `${reason.ontapCode}: ${reason.ontapMessage}` : "";
    return [code, reason.message].filter(Boolean).join(" / ");
  }

  function origin(managed: boolean | null): string {
    if (managed === null) return "—";
    return managed ? t("fsxPeerOriginPortal") : t("fsxPeerOriginOutside");
  }

  function deleteCell(managed: boolean | null, lifecycle: string, onDelete: () => void) {
    if (!canManage) return null;
    if (managed === false) return <span>{t("fsxPeerNotCreatedByPortal")}</span>;
    if (managed === null) return <span>—</span>;
    return (
      <button className="action-btn" onClick={onDelete} disabled={busy || lifecycle === "DELETING"}>
        {t("fsxPeerDeleteBtn")}
      </button>
    );
  }

  const notConfigured = clusters.data?.configured === false || svmPeers.data?.configured === false;
  const clusterRows = clusters.data?.clusterPeers ?? [];
  const svmRows = svmPeers.data?.svmPeers ?? [];

  return (
    <section className="fsx-peer-manager">
      <h4>{t("fsxPeerTitle")}</h4>
      <p className="rm-hint">{t("fsxPeerDescription")}</p>
      {notConfigured && <p className="rm-empty">{t("fsxPeerNotConfigured")}</p>}
      {message && (
        <p className={message.kind === "ok" ? "success-message" : "error-message"} role={message.kind === "ok" ? "status" : "alert"}>
          {message.text}
        </p>
      )}

      <h5>{t("fsxPeerClusterListTitle")}</h5>
      {clusters.error && <p className="rm-error">{errorMessage(clusters.error, "")}</p>}
      {!clusters.isPending && !clusters.error && !notConfigured && clusterRows.length === 0 && (
        <p className="rm-empty">{t("fsxPeerClusterEmpty")}</p>
      )}
      {clusterRows.length > 0 && (
        <table className="rm-table" style={{ fontSize: "0.85rem" }}>
          <thead>
            <tr>
              <th>{t("fsxPeerColPeerCluster")}</th>
              <th>{t("fsxPeerColAddresses")}</th>
              <th>{t("fsxPeerColAllowedSvms")}</th>
              <th>{t("fsxPeerColState")}</th>
              <th>{t("fsxPeerColSecret")}</th>
              <th>{t("fsxPeerColOrigin")}</th>
              {canManage && <th>{t("fsxPeerColActions")}</th>}
            </tr>
          </thead>
          <tbody>
            {clusterRows.map((p) => (
              <tr key={p.id}>
                <td title={p.id}>{p.peerClusterName || p.id}</td>
                <td>{p.peerAddresses.join(", ")}</td>
                <td>{p.allowedSvmMode === "SPECIFIED" ? p.allowedSvmIds.join(", ") : p.allowedSvmMode}</td>
                <td>
                  {p.lifecycle}
                  {p.status ? ` (${p.status})` : ""}
                  {reasonText(p.reason) && <div className="rm-error">{reasonText(p.reason)}</div>}
                </td>
                <td>
                  <code>{p.passphraseSecretArn}</code>
                </td>
                <td>{origin(p.managedByPortal)}</td>
                {canManage && <td>{deleteCell(p.managedByPortal, p.lifecycle, () => void removeClusterPeer(p))}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h5>{t("fsxPeerSvmListTitle")}</h5>
      {svmPeers.error && <p className="rm-error">{errorMessage(svmPeers.error, "")}</p>}
      {!svmPeers.isPending && !svmPeers.error && !notConfigured && svmRows.length === 0 && (
        <p className="rm-empty">{t("fsxPeerSvmEmpty")}</p>
      )}
      {svmRows.length > 0 && (
        <table className="rm-table" style={{ fontSize: "0.85rem" }}>
          <thead>
            <tr>
              <th>{t("fsxPeerColLocalSvm")}</th>
              <th>{t("fsxPeerColPeerSvm")}</th>
              <th>{t("fsxPeerColApplications")}</th>
              <th>{t("fsxPeerColState")}</th>
              <th>{t("fsxPeerColOrigin")}</th>
              {canManage && <th>{t("fsxPeerColActions")}</th>}
            </tr>
          </thead>
          <tbody>
            {svmRows.map((p) => (
              <tr key={p.id}>
                <td title={p.id}>{p.svmId}</td>
                <td>{[p.peerSvmName, p.peerClusterName].filter(Boolean).join(" @ ")}</td>
                <td>{p.applications.join(", ")}</td>
                <td>
                  {p.lifecycle}
                  {p.state ? ` (${p.state})` : ""}
                  {reasonText(p.reason) && <div className="rm-error">{reasonText(p.reason)}</div>}
                </td>
                <td>{origin(p.managedByPortal)}</td>
                {canManage && <td>{deleteCell(p.managedByPortal, p.lifecycle, () => void removeSvmPeer(p))}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {!canManage && role !== null && <p className="rm-hint">{t("fsxPeerReadOnlyNote")}</p>}

      {canManage && (
        <div>
          <h5>{t("fsxPeerCreateClusterTitle")}</h5>
          <p className="rm-hint">{t("fsxPeerClusterWarning")}</p>
          <div className="dialog-field">
            <label htmlFor="fsx-peer-addresses">{t("fsxPeerAddressesLabel")}</label>
            <textarea
              id="fsx-peer-addresses"
              rows={3}
              value={addresses}
              onChange={(e) => setAddresses(e.target.value)}
              disabled={busy}
            />
            <small>{t("fsxPeerAddressesHint")}</small>
          </div>
          <div className="dialog-field">
            <label htmlFor="fsx-peer-cluster-name">{t("fsxPeerClusterNameLabel")}</label>
            <input
              id="fsx-peer-cluster-name"
              type="text"
              value={clusterName}
              onChange={(e) => setClusterName(e.target.value)}
              disabled={busy}
            />
          </div>
          <div className="dialog-field">
            <label htmlFor="fsx-peer-mode">{t("fsxPeerModeLabel")}</label>
            <select id="fsx-peer-mode" value={mode} onChange={(e) => setMode(e.target.value as "SPECIFIED" | "NONE")} disabled={busy}>
              <option value="SPECIFIED">{t("fsxPeerModeSpecified")}</option>
              <option value="NONE">{t("fsxPeerModeNone")}</option>
            </select>
            <small>{t("fsxPeerModeHint")}</small>
          </div>
          {mode === "SPECIFIED" && (
            <div className="dialog-field">
              <label htmlFor="fsx-peer-allowed-svms">{t("fsxPeerAllowedSvmsLabel")}</label>
              <textarea
                id="fsx-peer-allowed-svms"
                rows={2}
                value={allowedSvms}
                onChange={(e) => setAllowedSvms(e.target.value)}
                disabled={busy}
              />
              {svmList.some((s) => !SVM_ID.test(s)) && <small className="rm-error">{t("fsxPeerErrSvmIds")}</small>}
            </div>
          )}
          <button className="action-btn" onClick={() => void createClusterPeer()} disabled={!clusterFormValid || busy}>
            {busy ? t("fsxPeerWorking") : t("fsxPeerCreateClusterBtn")}
          </button>

          <h5>{t("fsxPeerCreateSvmTitle")}</h5>
          <p className="rm-hint">{t("fsxPeerSvmNote")}</p>
          <div className="dialog-field">
            <label htmlFor="fsx-peer-svm-id">{t("fsxPeerLocalSvmLabel")}</label>
            <input id="fsx-peer-svm-id" type="text" value={svmId} onChange={(e) => setSvmId(e.target.value)} disabled={busy} />
            {svmId.trim() !== "" && !SVM_ID.test(svmId.trim()) && <small className="rm-error">{t("fsxPeerErrSvmIds")}</small>}
          </div>
          <div className="dialog-field">
            <label htmlFor="fsx-peer-svm-name">{t("fsxPeerPeerSvmLabel")}</label>
            <input
              id="fsx-peer-svm-name"
              type="text"
              value={peerSvmName}
              onChange={(e) => setPeerSvmName(e.target.value)}
              disabled={busy}
            />
          </div>
          <div className="dialog-field">
            <label htmlFor="fsx-peer-svm-cluster">{t("fsxPeerClusterNameLabel")}</label>
            <input
              id="fsx-peer-svm-cluster"
              type="text"
              value={peerSvmCluster}
              onChange={(e) => setPeerSvmCluster(e.target.value)}
              disabled={busy}
            />
          </div>
          <fieldset className="dialog-field">
            <legend>{t("fsxPeerApplicationsLabel")}</legend>
            {APPLICATIONS.map((app) => (
              <label key={app} style={{ marginRight: "1rem" }}>
                <input
                  type="checkbox"
                  checked={applications.includes(app)}
                  onChange={() => toggleApplication(app)}
                  disabled={busy}
                />{" "}
                {app}
              </label>
            ))}
            <small>{t("fsxPeerApplicationsHint")}</small>
          </fieldset>
          <button className="action-btn" onClick={() => void createSvmPeer()} disabled={!svmFormValid || busy}>
            {busy ? t("fsxPeerWorking") : t("fsxPeerCreateSvmBtn")}
          </button>
        </div>
      )}
    </section>
  );
}
