import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "../../i18n";
import { fsxReadQuery } from "../../lib/dispatch";
import { errorMessage } from "../../lib/portalQuery";

interface FsxRelationship {
  id: string;
  state: string;
  healthy: boolean;
  unhealthyReason: string;
  lagTimeInMinutes: number | null;
  sourcePath: string;
  destinationPath: string;
  policyName: string;
  transferState: string;
}

interface FsxRelationshipList {
  configured?: boolean;
  relationships?: FsxRelationship[];
}

/**
 * SnapMirror relationships as the Amazon FSx API reports them. Read-only.
 *
 * Shown beside the ONTAP listing rather than in place of it: the two come from different
 * sources and need different credentials, so a count that differs is information. The FSx
 * API view works without the ONTAP management path, which is when it is most useful.
 */
export function SnapMirrorFsxView({ restCount }: { restCount: number }) {
  const { t } = useTranslation();
  const { data, isPending, error } = useQuery({
    queryKey: ["fsx", "listSnapmirrorRelationships"],
    queryFn: async () => {
      const out = await fsxReadQuery<FsxRelationshipList>({ action: "listSnapmirrorRelationships" });
      if (out?.error) {
        throw new Error(t("smFsxError").replace("{code}", out.error));
      }
      return out;
    },
    staleTime: 30_000,
  });

  const relationships = data?.relationships ?? [];
  const differs = !isPending && !error && data?.configured !== false && relationships.length !== restCount;

  return (
    <section className="snapmirror-fsx-view">
      <h4>{t("smFsxTitle")}</h4>
      <p className="rm-hint">{t("smFsxDescription")}</p>
      {error && <p className="rm-error">{errorMessage(error, t("smFsxError").replace("{code}", ""))}</p>}
      {data?.configured === false && <p className="rm-empty">{t("smFsxNotConfigured")}</p>}
      {differs && (
        <p className="rm-hint">
          {t("smFsxCountDiffers")
            .replace("{rest}", String(restCount))
            .replace("{fsx}", String(relationships.length))}
        </p>
      )}
      {!isPending && !error && data?.configured !== false && relationships.length === 0 && (
        <p className="rm-empty">{t("smFsxEmpty")}</p>
      )}
      {relationships.length > 0 && (
        <table className="rm-table" style={{ fontSize: "0.85rem" }}>
          <thead>
            <tr>
              <th>{t("smFsxColSource")}</th>
              <th>{t("smFsxColDestination")}</th>
              <th>{t("smFsxColState")}</th>
              <th>{t("smFsxColHealth")}</th>
              <th>{t("smFsxColLag")}</th>
              <th>{t("smPolicy")}</th>
              <th>{t("smFsxColTransfer")}</th>
            </tr>
          </thead>
          <tbody>
            {relationships.map((r) => (
              <tr key={r.id}>
                <td>{r.sourcePath}</td>
                <td>{r.destinationPath}</td>
                <td>{r.state}</td>
                <td title={r.unhealthyReason || undefined}>{r.healthy ? t("smHealthy") : t("smUnhealthy")}</td>
                <td>{r.lagTimeInMinutes ?? "—"}</td>
                <td>{r.policyName}</td>
                <td>{r.transferState || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
