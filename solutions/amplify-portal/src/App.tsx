import { useState, useEffect } from "react";
import { useAuthenticator } from "@aws-amplify/ui-react";
import { FileExplorer } from "./components/FileExplorer";
import { JobSubmitForm } from "./components/JobSubmitForm";
import { ResultsViewer } from "./components/ResultsViewer";
import { JobHistory } from "./components/JobHistory";
import { LoadingSkeleton } from "./components/LoadingSkeleton";
import { AiPanel } from "./components/AiPanel";
import { FileTools, type ToolTab } from "./components/FileTools";
import { AthenaQueryPanel } from "./components/AthenaQueryPanel";
import { StorageBrowserTab } from "./components/StorageBrowserTab";
import { FavoritesView, isFolderKey } from "./components/Favorites";
import { RecentFiles } from "./components/RecentFiles";
import { FolderWatch } from "./components/FolderWatch";
import { VersionHistory } from "./components/VersionHistory";
import { AuditLog } from "./components/AuditLog";
import { ArpStatus } from "./components/ArpStatus";
import { SnaplockStatus } from "./components/SnaplockStatus";
import { RecoveryPoints } from "./components/RecoveryPoints";
import { ResourceManagement } from "./components/ResourceManagement";
import { AgentChat } from "./components/AgentChat";
import { AgentDirectory } from "./components/AgentDirectory";
import { AgentCreator } from "./components/AgentCreator";
import { AgentTeams } from "./components/AgentTeams";
import { SemanticSearch } from "./components/SemanticSearch";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { ThemeToggle } from "./components/ThemeToggle";
import { Icon, type IconName } from "./components/Icon";
import { WelcomeModal } from "./components/WelcomeModal";
import { useTranslation } from "./i18n";
import { useStorageAdmin } from "./hooks/useStorageAdmin";
import { usePortalRole } from "./hooks/usePortalRole";
import {
  AuditDenied,
  DirectUploadDenied,
  ExternalAiDenied,
  RoleBadge,
} from "./components/RoleNotice";
import { dispatch } from "./lib/dispatch";
import { portalSettings } from "./portal-settings";

import type { TranslationKeys } from "./i18n";
import { currentLocation, hashFor, type Section } from "./lib/portalLocation";

/** The width at which the sidebar stops being a column and becomes a drawer.
 *  Kept in step with the `max-width: 768px` block in index.css. */
const NARROW_VIEWPORT = 768;

/** Whether the sidebar overlays the content rather than sitting beside it. */
function isNarrowViewport(): boolean {
  // Guarded for the test environment, which has no window during module init.
  return typeof window !== "undefined" && window.innerWidth <= NARROW_VIEWPORT;
}

const NAV_ITEMS: { id: Section; icon: IconName; labelKey: TranslationKeys; group: "browse" | "actions" | "protection" | "admin" }[] = [
  // Browse group
  { id: "files", icon: "folder", labelKey: "navAllFiles", group: "browse" },
  { id: "favorites", icon: "star", labelKey: "navFavorites", group: "browse" },
  { id: "recent", icon: "clock", labelKey: "navRecent", group: "browse" },
  { id: "watch", icon: "bell", labelKey: "navFolderWatch", group: "browse" },
  { id: "upload", icon: "upload", labelKey: "navUpload", group: "browse" },
  // AI & Processing group
  { id: "process", icon: "zap", labelKey: "navAiProcessing", group: "actions" },
  { id: "agent", icon: "bot", labelKey: "navAgent", group: "actions" },
  { id: "search", icon: "search", labelKey: "navSearch", group: "actions" },
  { id: "history", icon: "clipboard-list", labelKey: "navJobHistory", group: "actions" },
  { id: "analytics", icon: "bar-chart", labelKey: "navAnalytics", group: "actions" },
  { id: "agentDir", icon: "folders", labelKey: "navAgentDir", group: "actions" },
  { id: "tools", icon: "sparkles", labelKey: "navTools", group: "actions" },
  // Data Protection group
  { id: "snapshots", icon: "camera", labelKey: "navSnapshots", group: "protection" },
  { id: "lock", icon: "lock", labelKey: "navLock", group: "protection" },
  { id: "arp", icon: "shield", labelKey: "navArp", group: "protection" },
  { id: "recovery", icon: "cloud", labelKey: "navRecovery", group: "protection" },
  // Admin group
  { id: "resources", icon: "wrench", labelKey: "navResources", group: "admin" },
  { id: "versions", icon: "refresh", labelKey: "navVersionDiff", group: "admin" },
  { id: "audit", icon: "search", labelKey: "navAuditTrail", group: "admin" },
];

const GROUP_LABELS: Record<string, TranslationKeys> = {
  browse: "groupBrowse",
  actions: "groupAiProcessing",
  protection: "groupDataProtection",
  admin: "groupAdmin",
};

/**
 * FSx for ONTAP File Portal — Main Application Shell
 *
 * Layout follows modern file management UX patterns (Google Drive, Box, SharePoint):
 * - Left sidebar: Section navigation grouped by purpose
 * - Main content: Active section (file browser, upload, processing, etc.)
 * - Right panel: Contextual AI assistant (appears when file is selected)
 *
 * Design principles:
 * - Sidebar navigation (not tabs) — scalable to many sections
 * - Progressive disclosure — AI panel only appears when relevant
 * - Contextual actions — file operations appear on hover/selection
 * - Responsive — sidebar collapses on mobile
 */

/** Folder holding the given object key, as a prefix with a trailing slash. */
function parentPrefixOf(fileKey: string): string {
  const parts = fileKey.split("/");
  parts.pop();
  return parts.length > 0 ? parts.join("/") + "/" : "";
}

function App() {
  // Navigation state is persisted in the URL hash so a refresh restores the section.
  const [activeSection, setActiveSection] = useState<Section>(
    () => currentLocation()?.section ?? "files"
  );
  const [selectedPrefix, setSelectedPrefix] = useState(() => currentLocation()?.prefix ?? "");

  // State is the source of truth; the hash mirrors it. Writing the hash from the
  // click handler instead would mutate a value outside the component during the
  // render pass React attributes it to.
  //
  // Assigning to `location.hash` adds a history entry, which is what makes the back
  // button walk up the folders it walked down.
  const addressedHash = hashFor(activeSection, selectedPrefix);
  useEffect(() => {
    if (window.location.hash.replace(/^#/, "") !== addressedHash) {
      window.location.hash = addressedHash;
    }
  }, [addressedHash]);

  // Listen for hash changes from other components (Lock panel navigation) and from
  // the browser's back/forward buttons. No activeSection dependency: setting state
  // to its current value is a no-op, so the guard the comparison used to provide is
  // not needed, and the listener no longer detaches on every navigation.
  useEffect(() => {
    const onHashChange = () => {
      const location = currentLocation();
      if (!location) return;
      setActiveSection(location.section);
      // Only the explorer's address carries a folder, so a hash naming another
      // section must not reset the prefix that section was handed.
      if (location.section === "files") setSelectedPrefix(location.prefix);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const [prefixNonce, setPrefixNonce] = useState(0);
  const [activeJobArn, setActiveJobArn] = useState<string | null>(null);
  const [selectedFileKey, setSelectedFileKey] = useState<string | null>(null);
  const [toolTab, setToolTab] = useState<ToolTab | undefined>(undefined);

  /** Show the file explorer at the given folder, even if it is already there. */
  const openInFiles = (prefix: string) => {
    setSelectedPrefix(prefix);
    setPrefixNonce((n) => n + 1);
    setActiveSection("files");
  };
  const [selectedFileName, setSelectedFileName] = useState<string | null>(null);
  // Collapsed to start on a narrow screen, because there the sidebar is not a column
  // beside the content but a drawer on top of it. Defaulting it open meant a phone
  // opened the portal to a full-height navigation panel covering the file list, with
  // no indication that anything was behind it.
  const [sidebarCollapsed, setSidebarCollapsed] = useState(isNarrowViewport);
  // Tracked rather than read once, because turning a phone sideways crosses the
  // breakpoint: 390x844 is a drawer and 844x390 is a column. Read once at mount, a
  // rotated phone kept whichever arrangement it started in.
  const [narrowLayout, setNarrowLayout] = useState(isNarrowViewport);

  useEffect(() => {
    const query = window.matchMedia?.(`(max-width: ${NARROW_VIEWPORT}px)`);
    if (!query) return;
    const onChange = (event: MediaQueryListEvent) => {
      setNarrowLayout(event.matches);
      // Follow the arrangement rather than the previous state: crossing into a drawer
      // should not leave it covering the content, and crossing out of one should not
      // leave the column hidden with no visible way back to it.
      setSidebarCollapsed(event.matches);
    };
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  // Escape closes the drawer. Without it the only way out is the toggle, and while the
  // drawer is open the toggle is the one control the scrim does not cover -- which is
  // easy to get wrong and leaves a keyboard user stuck in a panel over the content.
  useEffect(() => {
    if (!narrowLayout || sidebarCollapsed) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSidebarCollapsed(true);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [narrowLayout, sidebarCollapsed]);

  const { user, signOut, authStatus } = useAuthenticator();
  const { t } = useTranslation();

  // --- Admin-controlled AI feature gate ---
  // Query DynamoDB portal settings on mount. Falls back to compile-time portalSettings.
  const [aiAgentEnabled, setAiAgentEnabled] = useState(portalSettings.aiAgentEnabled);
  const [aiSearchEnabled, setAiSearchEnabled] = useState(portalSettings.aiAgentEnabled);
  // Carried down to AgentChat. These two used to be written by the admin panel and
  // read by nothing, so both switches were decoration: turning image input off left
  // the paperclip in place, and turning history off kept saving sessions.
  const [aiMultimodalEnabled, setAiMultimodalEnabled] = useState(false);
  const [chatHistoryEnabled, setChatHistoryEnabled] = useState(false);
  // Folder watch depends on a publisher outside the portal (FPolicy or Transfer
  // Family emitting to EventBridge), so it is off until an admin says that
  // publisher exists. Defaulting it on would show an inbox that can never fill.
  const [folderWatchEnabled, setFolderWatchEnabled] = useState(false);
  const isStorageAdmin = useStorageAdmin();
  // A member of peering-admin alone needs access to the Resource Management section to
  // reach the peer management panels. It is otherwise hidden because nothing else there is
  // available to them (the panels each gate on storage-admin or peering-admin themselves),
  // but hiding the section turns access into a support case.
  // Read after `capabilities` so it is initialized; `isAdminOrPeer` and `isStorageAdmin`
  // are null while the session is loading and that null propagates correctly.
  // What the server will allow this account. Read here so the sections it decides can
  // be hidden in one place; the controls inside the file explorer read it themselves.
  const capabilities = usePortalRole();
  // Set when the directory or the team list hands one over, and carried into the
  // chat section. Lives here rather than in AgentChat because the two sections are
  // siblings and the handover crosses between them.
  const [runTarget, setRunTarget] = useState<RunTarget | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function loadAiSettings() {
      try {
        const response = await dispatch("adminQuery", { action: "getPortalSettings" });
        if (cancelled) return;
        const parsed = response.data
          ? (typeof response.data === "string" ? JSON.parse(response.data) : response.data)
          : null;
        if (parsed?.settings) {
          setAiAgentEnabled(parsed.settings.aiAgentEnabled === true);
          setAiSearchEnabled(parsed.settings.aiSearchEnabled === true);
          setAiMultimodalEnabled(parsed.settings.aiMultimodalEnabled === true);
          setChatHistoryEnabled(parsed.settings.chatHistoryEnabled === true);
          setFolderWatchEnabled(parsed.settings.folderWatchEnabled === true);
        }
      } catch {
        // Non-admin users may get auth error — fall back to compile-time default
      }
    }
    loadAiSettings();
    return () => { cancelled = true; };
  }, []);

  // Sections hidden when AI is disabled
  const hiddenSections: Set<Section> = new Set();
  if (!aiAgentEnabled) hiddenSections.add("agent");
  if (!aiSearchEnabled) hiddenSections.add("search");
  if (!aiAgentEnabled) hiddenSections.add("agentDir");
  if (!folderWatchEnabled) hiddenSections.add("watch");
  // Resource Management is the only section whose every panel needs the
  // storage-admin group. It was shown to everyone, so a non-admin got the card
  // grid and an authorization error from each of the twenty panels behind it.
  // `null` means the session has not resolved yet; hide it until it has rather
  // than show the section and take it away.
  const isAdminOrPeer = isStorageAdmin === null ? null : isStorageAdmin || (capabilities?.canManagePeers ?? false);
  if (isAdminOrPeer !== true) hiddenSections.add("resources");
  // Analytics runs whatever SQL is typed into it, so runAthenaQuery now requires the
  // same group. Hidden here for the same reason as above: without this the section
  // stays in the sidebar and every query comes back as an authorization error.
  if (isStorageAdmin !== true) hiddenSections.add("analytics"); // analytics needs storage-admin only
  // `queryAuditLog` names `auditor` and `storage-admin` once `enforceRoles` is on, and
  // the section was in the sidebar for everyone, so a viewer opened it and got an
  // authorization error. Left in place while the session is unresolved for the same
  // reason as above: appearing and then vanishing is worse than appearing late.
  if (capabilities !== null && !capabilities.canAudit) hiddenSections.add("audit");
  // The Upload tab writes to S3 from the browser, so what governs it is the IAM role
  // Cognito selects for the account, not the AppSync rules. `backend.ts` grants the write
  // to `contributor` and `storage-admin` only, and gives the `external` scope no direct
  // access at all -- so for anybody else this tab cannot even list, let alone upload.
  if (capabilities !== null && !capabilities.canUploadDirect) hiddenSections.add("upload");
  // The AI endpoints refuse an external caller in the handler rather than in AppSync,
  // so nothing in the schema hid these. An external member saw the agent, the semantic
  // search and the agent directory, and each refused with the same message.
  if (capabilities?.canUseAi === false) {
    hiddenSections.add("agent");
    hiddenSections.add("search");
    hiddenSections.add("agentDir");
    hiddenSections.add("tools");
  }

  if (authStatus !== "authenticated") {
    return <LoadingSkeleton />;
  }

  const showAiPanel = selectedFileKey && activeSection === "files";

  return (
    <div className={`portal-layout ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <WelcomeModal />
      {/* Top bar: Search + Notifications + User */}
      <header className="portal-topbar">
        <button
          className="sidebar-toggle"
          onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
          aria-label={sidebarCollapsed ? t("expandNav") : t("collapseNav")}
        >
          <Icon name={sidebarCollapsed ? "menu" : "close"} />
        </button>
        <h1 className="portal-title">{t("appTitle")}</h1>
        <div className="topbar-spacer" />
        <ThemeToggle />
        <LanguageSwitcher />
        <div className="topbar-user">
          <span className="user-email">{user?.signInDetails?.loginId}</span>
          {/* Shown only when something limits the account -- no role, or the external
              scope. For an ordinary internal member with a role it renders nothing,
              because a badge that is always there stops being read. */}
          <RoleBadge />
          {/* The label is a span so the narrowest breakpoint can drop it and leave the
              icon. aria-label carries the name either way -- at 390px the topbar has
              room for the nav toggle, the theme control, the language control and one
              more button, and squeezing the text instead set this to 44x120px with
              "サインアウト" running vertically. */}
          <button onClick={signOut} className="sign-out-btn" aria-label={t("signOut")}>
            <span aria-hidden="true" className="sign-out-icon">
              ⏻
            </span>
            <span className="sign-out-label">{t("signOut")}</span>
          </button>
        </div>
      </header>

      {/* Dims the content the drawer covers, and closes it when tapped. Rendered only
          while the drawer is actually over something: on a wide screen the sidebar is a
          column and there is nothing to dismiss. Hidden from the accessibility tree
          because it duplicates the toggle button and the Escape key, which are the
          paths a keyboard user already has. */}
      {!sidebarCollapsed && narrowLayout && (
        <div className="sidebar-scrim" aria-hidden="true" onClick={() => setSidebarCollapsed(true)} />
      )}

      {/* Left sidebar: Navigation */}
      <nav className="portal-sidebar" aria-label="Main navigation">
        {(["browse", "actions", "protection", "admin"] as const).map((group) => (
          <div className="sidebar-section" key={group}>
            <span className="sidebar-group-label">{t(GROUP_LABELS[group])}</span>
            {NAV_ITEMS.filter((n) => n.group === group && !hiddenSections.has(n.id)).map((item) => (
              <button
                key={item.id}
                className={`sidebar-item ${activeSection === item.id ? "active" : ""}`}
                onClick={() => {
                  setActiveSection(item.id);
                  // On a phone the drawer is on top of the content, so leaving it
                  // open means the section just chosen is the one thing not visible.
                  if (narrowLayout) setSidebarCollapsed(true);
                }}
                aria-current={activeSection === item.id ? "page" : undefined}
              >
                <span className="sidebar-icon"><Icon name={item.icon} /></span>
                <span className="sidebar-label">{t(item.labelKey)}</span>
              </button>
            ))}
          </div>
        ))}
      </nav>

      {/* Main content area */}
      <main className={`portal-main ${showAiPanel ? "with-panel" : ""}`}>
        {activeSection === "files" && (
          <FileExplorer
            initialPrefix={selectedPrefix}
            prefixNonce={prefixNonce}
            onNavigate={setSelectedPrefix}
            onSelectPrefix={(prefix) => {
              setSelectedPrefix(prefix);
              setActiveSection("process");
            }}
            onFileSelect={(key, name) => {
              setSelectedFileKey(key);
              setSelectedFileName(name);
            }}
          />
        )}
        {activeSection === "favorites" && (
          <FavoritesView
            onNavigate={(favoriteKey) => {
              // A folder favorite opens that folder; a file favorite opens the
              // folder containing it.
              openInFiles(
                isFolderKey(favoriteKey)
                  ? favoriteKey
                  : parentPrefixOf(favoriteKey)
              );
            }}
          />
        )}
        {activeSection === "recent" && (
          <RecentFiles
            onFileSelect={(fileKey) => {
              setSelectedFileKey(fileKey);
              setSelectedFileName(fileKey.split("/").pop() || fileKey);
              openInFiles(parentPrefixOf(fileKey));
            }}
          />
        )}
        {activeSection === "watch" && <FolderWatch />}
        {/* Guarded again here, not only in the nav: the section is reachable by URL hash,
            and the Storage Browser's own error for a missing IAM grant is an S3
            AccessDenied with no indication of which group would fix it. */}
        {activeSection === "upload" && (capabilities === null ? (
          <LoadingSkeleton />
        ) : capabilities.canUploadDirect ? <StorageBrowserTab /> : <DirectUploadDenied external={capabilities.isExternal} />)}
        {activeSection === "process" && (
          <JobSubmitForm
            initialPrefix={selectedPrefix}
            onJobStarted={(arn) => {
              setActiveJobArn(arn);
              setActiveSection("history");
            }}
          />
        )}
        {/* Two different refusals, and they are not interchangeable. `AgentDisabled`
            means an administrator turned the feature off for everyone and can turn it
            back on from the admin panel; `ExternalAiDenied` means this account is
            external and the switch is a deploy-time setting. Showing the first to an
            external member would send them to a panel they cannot open. */}
        {activeSection === "tools" && (capabilities?.canUseAi === false ? (
          <ExternalAiDenied />
        ) : (
          <FileTools
            selectedFileKey={selectedFileKey}
            selectedFolder={selectedPrefix}
            canWrite={capabilities?.canWrite ?? false}
            canSaveUseCases={capabilities?.canSaveUseCases ?? false}
            initialTab={toolTab}
          />
        ))}
        {activeSection === "agent" && (capabilities?.canUseAi === false ? (
          <ExternalAiDenied />
        ) : aiAgentEnabled ? (
          <AgentChat
            multimodalEnabled={aiMultimodalEnabled}
            chatHistoryEnabled={chatHistoryEnabled}
            runTarget={runTarget}
            onClearRunTarget={() => setRunTarget(null)}
          />
        ) : <AgentDisabled />)}
        {activeSection === "search" && (capabilities?.canUseAi === false ? (
          <ExternalAiDenied />
        ) : aiSearchEnabled ? (
          <SemanticSearch
            onNavigateToFile={(fileKey) => openInFiles(parentPrefixOf(fileKey))}
          />
        ) : <AgentDisabled />)}
        {activeSection === "history" && (
          <>
            {activeJobArn && (
              <ResultsViewer
                executionArn={activeJobArn}
                inputPrefix={selectedPrefix}
                onNavigateToFolder={(prefix) => openInFiles(prefix)}
              />
            )}
            <JobHistory
              onSelectExecution={(arn) => setActiveJobArn(arn)}
            />
          </>
        )}
        {activeSection === "versions" && <VersionHistory mode="diff" />}
        {/* Guarded again here, not only in the nav: sections are reachable by URL
            hash, and hiding the button alone left a non-auditor on a page whose only
            content was the query's authorization error. */}
        {activeSection === "audit" && (capabilities === null ? (
          <LoadingSkeleton />
        ) : capabilities.canAudit ? <AuditLog /> : <AuditDenied />)}
        {/* Guarded again here, not only in the nav: sections are reachable by URL
            hash, and hiding the button alone left a non-admin on a blank page. */}
        {activeSection === "analytics" && (isStorageAdmin === true ? (
          <AthenaQueryPanel />
        ) : isAdminOrPeer === false ? <AdminOnly /> : <LoadingSkeleton />)}

        {/* Data Protection sections */}
        {activeSection === "snapshots" && <VersionHistory mode="browse" />}
        {activeSection === "lock" && <SnaplockStatus />}
        {activeSection === "arp" && <ArpStatus />}
        {activeSection === "recovery" && <RecoveryPoints />}
        {/* Guarded again here, not only in the nav: the section is reachable by
            URL hash, and hiding the button alone left a non-admin on a blank page. */}
        {activeSection === "resources" && (isAdminOrPeer === true ? (
          <ResourceManagement
            aiSettings={{ aiAgentEnabled, aiSearchEnabled }}
            onAiSettingsChange={(s) => { setAiAgentEnabled(s.aiAgentEnabled); setAiSearchEnabled(s.aiSearchEnabled); }}
          />
        ) : isStorageAdmin === false ? <AdminOnly /> : <LoadingSkeleton />)}
        {activeSection === "agentDir" && (
          <AgentDirectoryPage
            onRun={(target) => {
              setRunTarget(target);
              setActiveSection("agent");
            }}
          />
        )}
        {/* End of Data Protection sections */}
      </main>

      {/* Right panel: AI Assistant (contextual — shows when file is selected) */}
      {showAiPanel && (
        <aside className="portal-panel">
          <AiPanel
            selectedFileKey={selectedFileKey}
            selectedFileName={selectedFileName}
            onOpenTool={capabilities?.canUseAi === false ? undefined : (tool) => {
              setToolTab(tool);
              setActiveSection("tools");
            }}
          />
        </aside>
      )}
    </div>
  );
}

/** A stored agent or team the chat should run instead of a built-in mode. */
type RunTarget = { kind: "agent" | "team"; id: string; name: string };

/** Agent Directory Page — combines Directory, Creator, and Teams */
function AgentDirectoryPage({ onRun }: { onRun: (target: RunTarget) => void }) {
  const { t } = useTranslation();
  const [view, setView] = useState<"directory" | "creator" | "teams">("directory");

  return (
    <div>
      {/* Tab bar */}
      <div className="agent-dir-tabs">
        <button className={`agent-dir-tab ${view === "directory" ? "active" : ""}`} onClick={() => setView("directory")}>
          <Icon name="folders" className="icon-lead" />{t("agentDirTitle")}
        </button>
        <button className={`agent-dir-tab ${view === "teams" ? "active" : ""}`} onClick={() => setView("teams")}>
          <Icon name="puzzle" className="icon-lead" />{t("teamsTitle")}
        </button>
      </div>

      {view === "directory" && (
        <AgentDirectory
          onCreateAgent={() => setView("creator")}
          onRunAgent={(id, name) => onRun({ kind: "agent", id, name })}
        />
      )}
      {view === "creator" && (
        <AgentCreator
          onCreated={() => setView("directory")}
          onCancel={() => setView("directory")}
        />
      )}
      {view === "teams" && (
        <AgentTeams onSelectTeam={(id, name) => onRun({ kind: "team", id, name })} />
      )}
    </div>
  );
}

/**
 * Shown when a section is reached by URL but the account is not a storage admin.
 *
 * The same styling as the AI-disabled panel: from the user's point of view both are
 * "this section is not available to you", and the reason differs only in who can
 * change it.
 */
function AdminOnly() {
  const { t } = useTranslation();
  return (
    <div className="agent-disabled">
      <div className="agent-disabled-icon"><Icon name="lock" /></div>
      <h3>{t("adminOnlyTitle")}</h3>
      <p>{t("adminOnlyDesc")}</p>
    </div>
  );
}

/** Shown when AI features are disabled by admin */
function AgentDisabled() {
  const { t } = useTranslation();
  return (
    <div className="agent-disabled">
      <div className="agent-disabled-icon"><Icon name="lock" /></div>
      <h3>{t("aiDisabledTitle")}</h3>
      <p>{t("aiDisabledDesc")}</p>
    </div>
  );
}

export default App;
