import { type ClientSchema, a, defineData } from "@aws-amplify/backend";

import { config } from "../portal-config";
import {
  PORTAL_ROLES,
  ROLE_AUDITOR,
  ROLE_CONTRIBUTOR,
  ROLE_STORAGE_ADMIN,
} from "../portal-groups";

/**
 * Authorization for the endpoints whose rule depends on `config.enforceRoles`.
 *
 * Two requirements pull against each other here. Writes should be limited to
 * `contributor` and above, and an existing deployment should keep working after this
 * change. AppSync group rules are a static list baked into the resolver at synth
 * time, and every user in a deployed pool holds no groups, so a rule naming groups
 * would refuse all of them -- there is no rule that satisfies both requirements at
 * once.
 *
 * So the choice moves to synth time. `enforceRoles` picks which rule is emitted,
 * which keeps the decision in AppSync (rather than scattering it across handlers,
 * where an endpoint added later would silently miss it) and makes it fixed and
 * inspectable in the deployed API. The cost, stated plainly because it is easy to
 * leave in place: **while `enforceRoles` is false, any signed-in user can write.**
 *
 * Importing `portal-config` from here adds no new failure mode; `backend.ts` already
 * imports it, so a deployment without the file has never synthesised.
 *
 * Takes the two alternatives as thunks rather than as an `allow` builder, because
 * Amplify does not export the builder's type, and because only the selected rule
 * should be constructed. `T` is then inferred from the thunks with no `any` and no
 * assertion.
 */
function rolesOrAuthenticated<A, R>(
  authenticated: () => A,
  restricted: () => R
): Array<A | R> {
  return config.enforceRoles ? [restricted()] : [authenticated()];
}

/** Writes: upload, rename, move, trash, folder creation, ZIP assembly. */
const WRITE_ROLES = [ROLE_CONTRIBUTOR, ROLE_STORAGE_ADMIN];

/**
 * The audit trail.
 *
 * `viewer` is deliberately absent. `auditor` is orthogonal to the read/write ladder
 * rather than a rung above `viewer`: it exists so somebody can see who did what
 * without being able to change it, and a viewer having read access to files does not
 * imply read access to everybody else's activity.
 */
const AUDIT_ROLES = [ROLE_AUDITOR, ROLE_STORAGE_ADMIN];

/**
 * Saved use cases (functions/file-tools): every portal role, `viewer` included.
 *
 * A use case is the caller's own prompt template, stored under their user ID in a
 * table of its own. Saving one writes nothing to the file system and reads no file,
 * so it is not a write in the sense of `WRITE_ROLES`. It stays a guarded rule rather
 * than `allow.authenticated()` so that, with roles enforced, an account placed in no
 * group yet cannot store data either.
 */
const USE_CASE_ROLES = [...PORTAL_ROLES];

/**
 * AppSync GraphQL schema for the File Portal.
 *
 * Architecture: Generic dispatch pattern to reduce CloudFormation resource count.
 * Each data source has a single query + mutation endpoint that dispatches by "action" param.
 * This reduces ~57 individual operations (each generating Resolver + FunctionConfiguration)
 * to 8 generic endpoints, saving ~100 CloudFormation resources and ~400KB template size.
 *
 * Operations kept as individual endpoints:
 *   - startProcessing / getJobStatus: Step Functions HTTP data source
 *   - getPresignedUrl: Single-purpose, unique data source
 *   - searchFiles: Separate search data source
 *   - queryAuditLog: Separate audit data source
 *   - getFileMetadata: Separate metadata data source
 *   - generateQrCode: Separate QR data source
 *   - askAboutFile: Bedrock AI data source
 *   - detectLabels: Rekognition data source
 *   - runAthenaQuery: Athena data source
 *   - extractText: Textract data source
 *   - analyzeText: Comprehend data source
 *   - browseCatalog: Glue data source
 */
const schema = a.schema({
  // --- Enums ---
  JobStatus: a.enum(["RUNNING", "SUCCEEDED", "FAILED", "TIMED_OUT", "ABORTED"]),

  // UC1-UC28 follow the numbering of solutions/industry/. src/lib/industryUseCases.ts lists
  // the same keys; src/lib/industryUseCases.test.ts fails when the two differ.
  // UC3_HEALTHCARE_IMAGING, UC10_MEDIA_PRODUCTION and UC15_MANUFACTURING_QC were removed: their
  // names did not match the pattern that carries that number.
  ProcessingPattern: a.enum([
    "UC1_LEGAL_COMPLIANCE",
    "UC2_FINANCIAL_IDP",
    "UC3_MANUFACTURING_ANALYTICS",
    "UC4_MEDIA_VFX",
    "UC5_HEALTHCARE_DICOM",
    "UC6_SEMICONDUCTOR_EDA",
    "UC7_GENOMICS_PIPELINE",
    "UC8_ENERGY_SEISMIC",
    "UC9_AUTONOMOUS_DRIVING",
    "UC10_CONSTRUCTION_BIM",
    "UC11_RETAIL_CATALOG",
    "UC12_LOGISTICS_OCR",
    "UC13_EDUCATION_RESEARCH",
    "UC14_INSURANCE_CLAIMS",
    "UC15_DEFENSE_SATELLITE",
    "UC16_GOVERNMENT_ARCHIVES",
    "UC17_SMART_CITY_GEOSPATIAL",
    "UC18_TELECOM_NETWORK_ANALYTICS",
    "UC19_ADTECH_CREATIVE_MANAGEMENT",
    "UC20_TRAVEL_DOCUMENT_PROCESSING",
    "UC21_AGRI_FOOD_TRACEABILITY",
    "UC22_TRANSPORTATION_MAINTENANCE",
    "UC23_SUSTAINABILITY_ESG_REPORTING",
    "UC24_NONPROFIT_GRANT_MANAGEMENT",
    "UC25_UTILITIES_ASSET_INSPECTION",
    "UC26_REAL_ESTATE_PORTFOLIO",
    "UC27_HR_DOCUMENT_SCREENING",
    "UC28_CHEMICAL_SDS_MANAGEMENT",
    "OPS1_CAPACITY_RIGHTSIZING",
    "FC7_FLEXCLONE_RESTORE",
  ]),

  // --- DynamoDB Model ---
  JobExecution: a
    .model({
      executionArn: a.string().required(),
      pattern: a.string().required(),
      inputPrefix: a.string().required(),
      status: a.string(),
      startDate: a.string(),
      stopDate: a.string(),
      output: a.json(),
    })
    .authorization((allow) => [allow.owner()]),

  // --- Custom Types ---
  FileItem: a.customType({
    key: a.string().required(),
    size: a.integer(),
    lastModified: a.string(),
    storageClass: a.string(),
  }),

  JobResult: a.customType({
    executionArn: a.string().required(),
    status: a.ref("JobStatus").required(),
    startDate: a.string(),
    stopDate: a.string(),
    output: a.json(),
  }),

  // --- Step Functions (keep as-is: HTTP data source) ---
  startProcessing: a
    .mutation()
    .arguments({
      pattern: a.ref("ProcessingPattern").required(),
      inputPrefix: a.string().required(),
      parameters: a.json(),
    })
    .returns(
      a.customType({
        executionArn: a.string().required(),
        startDate: a.string().required(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "StepFunctionsHttpDataSource",
        entry: "./resolvers/start-processing.js",
      })
    ),

  getJobStatus: a
    .query()
    .arguments({
      executionArn: a.string().required(),
    })
    .returns(a.ref("JobResult"))
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "StepFunctionsHttpDataSource",
        entry: "./resolvers/get-job-status.js",
      })
    ),

  // =========================================================================
  // Generic Dispatch: Admin / Resource Management
  // Replaces 35+ individual rm-* operations (listVolumes, createVolume, etc.)
  // Actions: listVolumes, getVolume, createVolume, resizeVolume, deleteVolume,
  //   listExportPolicies, getExportPolicyRules, createExportPolicyRule,
  //   deleteExportPolicyRule, listQosPolicies, createQosPolicy, deleteQosPolicy,
  //   assignQosToVolume, getSnaplockConfig, updateSnaplockRetention,
  //   listQuotaRules, getQuotaReport, createQuotaRule, deleteQuotaRule,
  //   listCifsShares, createCifsShare, deleteCifsShare,
  //   listQtrees, createQtree, deleteQtree, getEfficiencyStats,
  //   listArpVolumes, updateArpStateAdmin, getArpSuspectsAdmin,
  //   clearArpSuspects, updateArpSurgeParams, enableArpBulk,
  //   listSnapshotPolicies, createSnapshotPolicy, enableSnapshotLocking,
  //   lockSnapshot, assignSnapshotPolicy, getSnapshotLockingStatus
  // =========================================================================
  adminQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(a.handler.custom({ dataSource: "ResourceMgmtLambdaDataSource", entry: "./resolvers/rm-dispatch.js" })),

  adminMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(a.handler.custom({ dataSource: "ResourceMgmtLambdaDataSource", entry: "./resolvers/rm-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: ARP/AI Response Actions
  // Replaces 7 individual arp-* operations
  // Actions: blockSmbUser, unblockSmbUser, blockNfsIp, unblockNfsIp,
  //   containThreat, listActiveBlocks, disconnectSessions
  // =========================================================================
  // The inventory above the SVM layer. Read-only and available to every signed-in
  // user, because one of the panels that needs the scope selector is not
  // admin-only -- gating it to `storage-admin` would leave that panel unable to
  // render a control it depends on. The response carries no management address,
  // so what it discloses is the names of the platforms and their SVMs, which the
  // SVM selector already showed under the same authorization.
  platformQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "PlatformDiscoveryLambdaDataSource",
        entry: "./resolvers/platform-dispatch.js",
      })
    ),

  // =========================================================================
  // Read-only views through the Amazon FSx API (docs/ja/portal-fsx-api-authz-design.md).
  // Its own endpoint and function rather than another action on `adminQuery`: that one
  // reaches the ONTAP credential, and this one must stay unable to. Same group as the
  // SnapMirror panel it sits beside.
  // Actions: listSnapmirrorRelationships, listSnapshots
  // =========================================================================
  fsxReadQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin", "peering-admin"])])
    .handler(
      a.handler.custom({
        dataSource: "FsxReadLambdaDataSource",
        entry: "./resolvers/fsx-read-dispatch.js",
      })
    ),
  // Snapshot writes through the FSx API (screen 2). Its own endpoint, function and role,
  // apart from fsxReadQuery: reading must not be able to change state. Only storage-admin.
  // Actions: createSnapshot, deleteSnapshot
  fsxSnapshotMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(
      a.handler.custom({
        dataSource: "FsxSnapshotWriteLambdaDataSource",
        entry: "./resolvers/fsx-snapshot-dispatch.js",
      })
    ),
  // Clones with S3 Access Points (screen 3): the portal starts the template's Provision state
  // machine and reads its executions. Own endpoints, function and role. Only storage-admin.
  // Actions: listClones, getCloneStatus
  fsxCloneQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(
      a.handler.custom({
        dataSource: "FsxCloneLambdaDataSource",
        entry: "./resolvers/fsx-clone-read-dispatch.js",
      })
    ),
  // Actions: startClone
  fsxCloneMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(
      a.handler.custom({
        dataSource: "FsxCloneLambdaDataSource",
        entry: "./resolvers/fsx-clone-dispatch.js",
      })
    ),
  // Cluster peers and SVM peers (screen 4). A cluster peer is an entry to an ONTAP cluster
  // outside this AWS account, so creating, changing and deleting peers is `peering-admin` only
  // and `storage-admin` is NOT named here. Listing is fsxReadQuery, which names both groups.
  // Actions: createClusterPeer, createSvmPeer, updateSvmPeer, deleteClusterPeer, deleteSvmPeer
  fsxPeerMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["peering-admin"])])
    .handler(
      a.handler.custom({
        dataSource: "FsxPeerWriteLambdaDataSource",
        entry: "./resolvers/fsx-peer-dispatch.js",
      })
    ),
  // Copy between the file portal's Access Points and the configured S3 buckets (screen 5). The
  // same rule as the other file writes: with `enforceRoles` the WRITE_ROLES, otherwise any
  // signed-in user. An external caller is refused by the function itself, which is also where
  // the path boundary is applied.
  // Actions: listTargets, copyToBucket, copyFromBucket, copyStatus
  bucketCopyMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) =>
      rolesOrAuthenticated(
        () => allow.authenticated(),
        () => allow.groups(WRITE_ROLES)
      )
    )
    .handler(
      a.handler.custom({
        dataSource: "BucketCopyLambdaDataSource",
        entry: "./resolvers/bucket-copy-dispatch.js",
      })
    ),
  arpQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "ArpResponseLambdaDataSource", entry: "./resolvers/arp-dispatch.js" })),

  arpMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(a.handler.custom({ dataSource: "ArpResponseLambdaDataSource", entry: "./resolvers/arp-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: Data Protection (Snapshots, ARP status, SnapLock)
  // Replaces 9 individual snapshot/protection operations
  // Actions: listSnapshots, getArpStatus, getSnaplockStatus,
  //   createSnapshot, deleteSnapshot, updateArpState, lockSnapshot,
  //   updateRetention, getProtectionSummary
  // =========================================================================
  protectionQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "ListSnapshotsLambdaDataSource", entry: "./resolvers/snapshots-dispatch.js" })),

  protectionMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(a.handler.custom({ dataSource: "ListSnapshotsLambdaDataSource", entry: "./resolvers/snapshots-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: AWS Backup recovery points (read-only, #459, #461)
  // Lists AWS Backup recovery points for FSx for ONTAP volumes, labelled so they
  // are not confused with ONTAP snapshots. Query only: starting a restore is the
  // separate recoveryPointsMutation below (#460). The query can read another Region
  // of this account and a logically air-gapped vault another account shared through
  // AWS RAM (#461); job-failure and share-revocation alerting stays in the
  // Observability integrations repository, not in the portal.
  // Actions: listRecoveryPoints, listBackupVaults, listSharedBackupVaults,
  //   describeRecoveryPoint
  // =========================================================================
  recoveryPointsQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "RecoveryPointsLambdaDataSource", entry: "./resolvers/recovery-points-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: AWS Backup restore (approval-gated write, #460)
  // Starts an AWS Backup restore job that creates a NEW FSx for ONTAP volume in an
  // existing file system from a selected recovery point. The portal's first write /
  // irreversible AWS Backup path: storage-admin only (like every other write
  // mutation), and the handler refuses unless acknowledgeIrreversible is true. There
  // is no overwrite / restore-in-place path — the API forbids it, so the mutation
  // only ever creates a new volume. Its own write handler (functions/restore) and
  // data source, so its role carries StartRestoreJob/PassRole the read role must not.
  // Actions: startRestore, describeRestore
  // =========================================================================
  recoveryPointsMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(a.handler.custom({ dataSource: "RestoreLambdaDataSource", entry: "./resolvers/restore-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: File Operations
  // Replaces 6 individual file operations
  // Actions: listFiles, listFilesFromAp, trashFile, restoreFromTrash,
  //   createUploadLink, renameFile
  // =========================================================================
  fileQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "ListFilesLambdaDataSource", entry: "./resolvers/files-dispatch.js" })),

  fileMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) =>
      rolesOrAuthenticated(
        () => allow.authenticated(),
        () => allow.groups(WRITE_ROLES)
      )
    )
    .handler(a.handler.custom({ dataSource: "ListFilesLambdaDataSource", entry: "./resolvers/files-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: Folder Download
  // ZIP assembly runs on its own Lambda because it needs more memory and a
  // longer timeout than the file listing path.
  // Actions: downloadFolderAsZip
  // =========================================================================
  folderMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) =>
      rolesOrAuthenticated(
        () => allow.authenticated(),
        () => allow.groups(WRITE_ROLES)
      )
    )
    .handler(a.handler.custom({ dataSource: "FolderDownloadLambdaDataSource", entry: "./resolvers/files-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: AI Agent Chat
  // Multi-tool conversational agent using Bedrock Converse with tool_use.
  // Actions: chat (multi-turn conversation with list_files/read_file/search_files tools)
  // =========================================================================
  agentQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "AgentChatLambdaDataSource", entry: "./resolvers/agent-dispatch.js" })),

  // =========================================================================
  // Generic Dispatch: Thumbnails
  // Its own Lambda for the same reason folderMutation has one: generation needs
  // more memory and a longer timeout than a listing, and it carries a Pillow
  // layer the listing has no use for.
  //
  // One call renders a whole page. A URL per file would cost one invocation per
  // row, and the browser would then fetch each full-size original to draw a
  // thumbnail of it.
  // Actions: getThumbnails
  // =========================================================================
  thumbnailQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "ThumbnailsLambdaDataSource", entry: "./resolvers/thumbnails-dispatch.js" })),

  // =========================================================================
  // Individual operations (unique data sources — keep as-is)
  // =========================================================================
  getPresignedUrl: a
    .query()
    .arguments({
      key: a.string().required(),
      expiresIn: a.integer(),
    })
    .returns(
      a.customType({
        url: a.string(),
        expiresIn: a.integer(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "GetPresignedUrlLambdaDataSource",
        entry: "./resolvers/get-presigned-url.js",
      })
    ),

  searchFiles: a
    .query()
    .arguments({
      query: a.string().required(),
      maxResults: a.integer(),
    })
    .returns(
      a.customType({
        results: a.json(),
        query: a.string(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "SearchFilesLambdaDataSource",
        entry: "./resolvers/search-files.js",
      })
    ),

  queryAuditLog: a
    .query()
    .arguments({
      fileKeyPrefix: a.string(),
      startDate: a.string(),
      endDate: a.string(),
      eventType: a.string(),
      maxResults: a.integer(),
      // "CLOUDTRAIL" (default) reads S3 data events through Athena. "PORTAL" reads the
      // per-user activity ledger this portal writes. Two sources rather than one table,
      // because CloudTrail attributes every portal read to the access point's IAM role
      // and so cannot say who asked, while the ledger cannot see an access that did not
      // go through the portal.
      source: a.string(),
    })
    .returns(
      a.customType({
        events: a.json(),
        queryExecutionId: a.string(),
        error: a.string(),
      })
    )
    .authorization((allow) =>
      rolesOrAuthenticated(
        () => allow.authenticated(),
        () => allow.groups(AUDIT_ROLES)
      )
    )
    .handler(
      a.handler.custom({
        dataSource: "QueryAuditLogLambdaDataSource",
        entry: "./resolvers/query-audit-log.js",
      })
    ),

  getFileMetadata: a
    .query()
    .arguments({
      fileKeys: a.string().array().required(),
    })
    .returns(
      a.customType({
        metadata: a.json(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "GetFileMetadataLambdaDataSource",
        entry: "./resolvers/get-file-metadata.js",
      })
    ),

  generateQrCode: a
    .mutation()
    .arguments({
      key: a.string().required(),
      expiresIn: a.integer(),
    })
    .returns(
      a.customType({
        qrCodeBase64: a.string(),
        presignedUrl: a.string(),
        expiresIn: a.integer(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "GenerateQrCodeLambdaDataSource",
        entry: "./resolvers/generate-qr-code.js",
      })
    ),

  // --- DynamoDB Models (keep as-is) ---
  FileNotification: a
    .model({
      source: a.string().required(),
      eventType: a.string().required(),
      fileKey: a.string().required(),
      fileName: a.string(),
      fileSize: a.integer(),
      clientIp: a.string(),
      userName: a.string(),
      timestamp: a.string().required(),
    })
    .authorization((allow) => [allow.authenticated()]),

  Favorite: a
    .model({
      fileKey: a.string().required(),
      fileName: a.string(),
      pinnedAt: a.string().required(),
    })
    .authorization((allow) => [allow.owner()]),

  FileTag: a
    .model({
      fileKey: a.string().required(),
      tag: a.string().required(),
      color: a.string(),
      taggedAt: a.string().required(),
    })
    .authorization((allow) => [allow.owner()]),

  FolderWatch: a
    .model({
      folderPrefix: a.string().required(),
      notifyOnCreate: a.boolean(),
      notifyOnModify: a.boolean(),
      notifyOnDelete: a.boolean(),
      createdAt: a.string(),
    })
    .authorization((allow) => [allow.owner()]),

  RecentFile: a
    .model({
      fileKey: a.string().required(),
      fileName: a.string(),
      accessedAt: a.string().required(),
      action: a.string(),
    })
    .authorization((allow) => [allow.owner()]),

  // =========================================================================
  // Generic Dispatch: GenU-style tools (functions/file-tools)
  // toolsQuery: config, translate, proofread, diagram, webExtract, listUseCases,
  //   runUseCase. Nothing persistent is written; any signed-in user. The handler applies
  //   the file boundary to `key`.
  // toolsMutation: generateImage, saveResult. Writes into a folder, so the write roles
  //   only. Its resolver sets writeOperation=true; the other two set it to false, and
  //   the handler refuses these actions without it.
  // toolsUseCaseMutation: saveUseCase, deleteUseCase. The caller's own templates, so
  //   every portal role (USE_CASE_ROLES). Its resolver sets useCaseOperation=true; the
  //   other two set it to false, and the handler refuses these actions without it.
  // =========================================================================
  toolsQuery: a
    .query()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(a.handler.custom({ dataSource: "FileToolsLambdaDataSource", entry: "./resolvers/tools-dispatch.js" })),
  toolsMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) =>
      rolesOrAuthenticated(
        () => allow.authenticated(),
        () => allow.groups(WRITE_ROLES)
      )
    )
    .handler(a.handler.custom({ dataSource: "FileToolsLambdaDataSource", entry: "./resolvers/tools-write-dispatch.js" })),
  toolsUseCaseMutation: a
    .mutation()
    .arguments({ action: a.string().required(), params: a.json() })
    .returns(a.json())
    .authorization((allow) =>
      rolesOrAuthenticated(
        () => allow.authenticated(),
        () => allow.groups(USE_CASE_ROLES)
      )
    )
    .handler(a.handler.custom({ dataSource: "FileToolsLambdaDataSource", entry: "./resolvers/tools-use-case-dispatch.js" })),
  // --- AI/Analytics (unique data sources — keep as-is) ---
  askAboutFile: a
    .mutation()
    .arguments({
      key: a.string().required(),
      question: a.string().required(),
    })
    .returns(
      a.customType({
        answer: a.string(),
        model: a.string(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "AskAboutFileLambdaDataSource",
        entry: "./resolvers/ask-about-file.js",
      })
    ),

  detectLabels: a
    .mutation()
    .arguments({
      key: a.string().required(),
      maxLabels: a.integer(),
      minConfidence: a.float(),
    })
    .returns(
      a.customType({
        labels: a.json(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "DetectLabelsLambdaDataSource",
        entry: "./resolvers/detect-labels.js",
      })
    ),

  runAthenaQuery: a
    .mutation()
    .arguments({
      sql: a.string().required(),
      database: a.string(),
    })
    .returns(
      a.customType({
        columns: a.string().array(),
        rows: a.json(),
        status: a.string(),
        error: a.string(),
        executionId: a.string(),
      })
    )
    // This endpoint executes the `sql` argument as given — it is an ad-hoc query
    // console, not a parameterised query, so the authorization boundary is the only
    // control there is. It was `allow.authenticated()`, which let any signed-in user
    // run arbitrary SQL: the Lambda role carries `glue:Get*` on `*`, so the whole
    // Data Catalog was enumerable, and its S3 read includes `*athena-results*`,
    // which matches any bucket in the account whose name contains that string —
    // typically other workloads' past query output.
    //
    // Four other operations in this schema already require this group. Arbitrary SQL
    // is at least as privileged as any of them, so it requires it too. The Analytics
    // section in App.tsx is hidden for non-admins to match, because a visible menu
    // that only returns authorization errors is worse than an absent one.
    .authorization((allow) => [allow.groups(["storage-admin"])])
    .handler(
      a.handler.custom({
        dataSource: "AthenaQueryLambdaDataSource",
        entry: "./resolvers/run-athena-query.js",
      })
    ),

  extractText: a
    .mutation()
    .arguments({
      key: a.string().required(),
      mode: a.string(),
    })
    .returns(
      a.customType({
        text: a.string(),
        blockCount: a.integer(),
        pageCount: a.integer(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "TextractLambdaDataSource",
        entry: "./resolvers/extract-text.js",
      })
    ),

  analyzeText: a
    .mutation()
    .arguments({
      key: a.string().required(),
      analysisType: a.string(),
    })
    .returns(
      a.customType({
        results: a.json(),
        error: a.string(),
      })
    )
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "ComprehendLambdaDataSource",
        entry: "./resolvers/analyze-text.js",
      })
    ),

  browseCatalog: a
    .query()
    .arguments({
      action: a.string().required(),
      database: a.string(),
      table: a.string(),
    })
    .returns(a.json())
    .authorization((allow) => [allow.authenticated()])
    .handler(
      a.handler.custom({
        dataSource: "GlueCatalogLambdaDataSource",
        entry: "./resolvers/browse-catalog.js",
      })
    ),
});

export type Schema = ClientSchema<typeof schema>;

export const data = defineData({
  schema,
  authorizationModes: {
    defaultAuthorizationMode: "userPool",
  },
});
