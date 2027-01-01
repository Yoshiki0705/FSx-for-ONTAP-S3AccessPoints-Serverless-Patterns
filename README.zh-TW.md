# FSx for ONTAP S3 Access Points — 無伺服器模式

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | 繁體中文 | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

---

> **參考模式** — 透過 S3 Access Points 對 FSx for ONTAP 上的企業 NAS 資料進行無伺服器處理。**無需複製資料**。
>
> 28 個產業用例 + 7 個維運 (OPS) + 10 個 FlexCache/FlexClone/SnapMirror + GenAI + SAP + HA 監控 + 事件驅動 + 邊緣配送 + File Portal UI

| | |
|---|---|
| ![Amplify Gen2 入口網站](solutions/amplify-portal/docs/screenshots/portal-zhtw-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2：檔案瀏覽、AI 處理、儲存管理、資料保護* | *Nextcloud：透過 S3 AP 瀏覽 NAS 檔案* |

---

## 快速入門
初次使用請先閱讀 **[Start here — 從確認前提到清理的順序](docs/en/start-here.md)**。它將確認前提 → 參數 → 部署 → 驗證 → 清理這五個步驟，分別只列出每一步要讀的內容與要執行的指令。如果目標已經明確，請直接從下表進入。

| 想做的事 | 指南 | 所需時間 |
|---|---|---|
| 不需 FSx 即可體驗示範 | [Demo Mode Guide](docs/demo-mode-guide.en.md) | 5分鐘 |
| 檢視架構圖（淺色 / 深色） | [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 5分鐘 |
| 瞭解 S3 AP 的目錄設計與效能特性 | [Design Considerations](docs/design-considerations-en.md) | 15分鐘 |
| 比較儲存方式（S3 AP / EFS / NFS / DataSync） | [Alternative Architecture Comparison](docs/comparison-alternatives.md) | 15分鐘 |
| 將模式部署到 AWS | [Deployment Guide](docs/guides/deployment-guide.md) | 30分鐘 |
| 尋找適合自身工作負載的模式 | [Pattern Selection Guide](docs/pattern-selection-guide.en.md) | 15分鐘 |
| 估算成本 | [Cost Calculator](docs/cost-calculator.md) | 5分鐘 |
| 建置動手實作環境 | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60分鐘 |
| 在其他裝置上示範入口網站（發放 URL 與帳號） | [Portal Handover Guide](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15分鐘 |

### 檔案入口網站 — 依角色劃分的入口
這是透過 Web UI 瀏覽與處理檔案時的動線。請先在 [UI 選項（Amplify Gen2 / Nextcloud / 自建）](docs/file-portal-amplify-gen2.en.md)中決定方式；已經決定的話，請從下方進入與自己角色對應的指南。

| 角色 | 首先閱讀 | 後續閱讀 | 所需時間 |
|---|---|---|---|
| **使用者（受邀使用）** | [使用者指南](docs/zh-TW/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md) | [智慧型手機](docs/en/portal-mobile-guide.md) / [速查表](docs/zh-TW/portal-quick-reference.md) / [頁面區塊結構](solutions/amplify-portal/docs/portal-tabs-guide.en.md) / [無障礙](docs/en/portal-accessibility.md) | 10分鐘 |
| **基礎設施負責人（部署與維運）** | [Getting Started](solutions/amplify-portal/docs/GETTING-STARTED.en.md) | [Deployment Runbook](docs/en/portal-deployment-runbook.md) / [ONTAP 連線](solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.en.md) / [授權設計](docs/en/portal-authorization-design.md) / [交接](solutions/amplify-portal/docs/portal-handover-guide.en.md) / [清理](solutions/amplify-portal/docs/cleanup-guide.en.md) | 15分鐘 |
| **Amplify 開發者（擴充）** | [擴充入口網站 UI](solutions/amplify-portal/docs/CONTRIBUTING-UI.en.md) | [Gen2 + CDK 設計決策](solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.en.md) / [實作指南](solutions/amplify-portal/docs/IMPLEMENTATION.en.md) / [CDK 品質關卡](docs/agent/portal-cdk-quality-gates.md) / [8 種語言 UI](docs/agent/portal-i18n.md) | 20分鐘 |
| **評估者（想先看實際運作）** | [Portal Demo Guide](docs/en/portal-demo-guide.md) | [驗證結果（已在實機確認到哪一步）](solutions/amplify-portal/docs/verification-results.en.md) / [從 PoC 到正式環境](docs/en/portal-poc-to-production.md) | 5分鐘 |

> 全部指南的列表見 [File Portal UI Options](docs/file-portal-amplify-gen2.en.md#already-decided-on-amplify-gen2-guides-by-audience)。

---

<details>
<summary><strong>📂 所有模式（點擊展開）</strong></summary>

### 產業用例 (UC1-UC28 + SAP)

| # | 目錄 | 產業 | 摘要 |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | 法務 | NTFS ACL 稽核與合規報告 |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | 金融 | 發票 OCR 與實體擷取 |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | 製造 | IoT 感測器與品質檢驗 |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | 媒體 | VFX 算圖品質檢查 |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | 醫療 | DICOM 匿名化 |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | 半導體 | GDS/OASIS 驗證 |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | 基因組學 | FASTQ/VCF 品質檢查 |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | 能源 | SEG-Y 地震資料分析 |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | 汽車 | 影片/LiDAR 前處理 |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | 建築 | BIM 模型管理 |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | 零售 | 商品圖片標籤 |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | 物流 | 運輸文件 OCR |
| UC13 | [`education-research/`](solutions/industry/education-research/) | 教育 | 論文分類 |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | 保險 | 損害評估 |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | 國防 | 衛星影像分析 |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | 政府 | 公共檔案與資訊公開 |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | 智慧城市 | 地理空間分析 |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | 電信 | CDR/網路日誌分析 |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | 廣告 | 創意素材管理 |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | 旅遊 | 訂票文件處理 |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | 農業 | 可追溯性 |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | 交通 | 設備檢查 |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | 指標擷取 |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | 非營利 | 補助金管理 |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | 公用事業 | 無人機/SCADA 分析 |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | 不動產 | 物件圖片與合約 |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | HR | 履歷篩選 |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | 化學 | SDS 與實驗筆記 |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | IDoc 與 EDI 處理 |

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | 目錄 | 模式 |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / DR 容錯移轉 |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | 依作業動態 FlexCache |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | 權限感知 RAG |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | CAE 模擬分析 |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | 研究資料分類 |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | 遊戲素材品質檢查 |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test 與 CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache 同區域讀取加速 |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache 跨區域傳遞（<3 秒） |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror 跨區域 DR（RTO 約 3 分鐘） |

### GenAI / HA / 事件驅動 / 邊緣 / File Portal

| 目錄 | 摘要 |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Bedrock KB 自助維運 |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | Agent 工作空間 |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | HA LifeKeeper AI 監控 |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | FPolicy 事件驅動管線 |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | CDN/邊緣配送（廠商中立） |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### 資料生命週期
| 目錄 | 概要 |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | 「無封存」（讓使用者無須在意已封存資料所在位置與資源的理念）的實作。將存取頻率低的檔案複製到 S3 Glacier 系列儲存貯體，經過一致性檢查與核准後從磁碟區移除。另有一套獨立處理，把 S3 中的資料以檔案形式匯入 FSx for ONTAP 磁碟區，置於存取權限與稽核日誌之下，同樣包含在同一個 AWS SAM 範本中。已移除的檔案無法以原路徑開啟，還原需要等待數分鐘到 48 小時 |

### 基礎設施與共用模組

| 目錄 | 摘要 |
|---|---|
| [`shared/`](shared/) | 通用 Python 模組 (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 個維運最佳化模式（容量/效率/分層/快照/成本/QoS/ONTAP 目錄） |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | 動手實驗室 IaC (VPC/AD/FSx/EC2/S3AP) |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | S3 AP 資料收集基礎設施（內建設計技巧的範本） |
| [`docs/`](docs/) | 設計指南與效能基準 (40+ 文件) |
| [`scripts/`](scripts/) | 部署、基準測試、工具 |
| [`.github/workflows/`](.github/workflows/) | CI（lint → test → security → report）與護欄檢查。不執行部署 |

</details>

---

## 架構

```
EventBridge Scheduler（定時觸發）
  └→ Step Functions State Machine
      ├→ Discovery Lambda：透過 S3 AP 列出檔案
      ├→ Map State（平行）：使用 AI/ML 處理每個檔案
      └→ Report Lambda：產生結果 → SNS 通知
```

這是所有模式共用的通用流程。AI/ML 服務（Bedrock、Textract、Comprehend、Rekognition）依用例而異。

<details>
<summary><strong>Mermaid 圖（點擊展開）</strong></summary>

```mermaid
graph TB
    EBS[EventBridge Scheduler] --> SFN[Step Functions]
    SFN --> DL[Discovery Lambda<br/>S3 AP ListObjectsV2]
    SFN --> PL[Processing Lambda<br/>AI/ML processing]
    SFN --> RL[Report Lambda<br/>notification]
    DL --> S3AP[S3 Access Point]
    PL --> S3AP
    S3AP --> FSXN[FSx for ONTAP Volume]
    PL --> AI[Bedrock / Textract /<br/>Comprehend / Rekognition]
```

</details>

<details>
<summary><strong>分類架構（FlexCache、GenAI、HA、事件驅動、邊緣）</strong></summary>

各類別的詳細架構圖：
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

<details>
<summary><strong>📖 文件指南（安全、維運、設計）</strong></summary>

### 檔案入口網站
| 文件 | 內容 |
|---|---|
| **[User Guide](docs/zh-TW/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md)** | 給受邀使用者。登入、瀏覽、預覽、下載、**智慧型手機使用**。另有 ja / en / ko / zh-CN / fr / de / es |
| [Portal Demo Guide](docs/en/portal-demo-guide.md) | 附截圖的示範流程（15 分鐘） |
| [Deployment Runbook](docs/en/portal-deployment-runbook.md) | 部署與刪除的維運步驟 + 疑難排解 |
| [Portal Authorization Design](docs/en/portal-authorization-design.md) | RBAC 設計（Viewer/Contributor/Storage Admin/Auditor） |
| [File Portal UI Options](docs/file-portal-amplify-gen2.en.md) | Amplify / Nextcloud / 自建的選擇方式 |
| [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 全部 13 張圖的列表（淺色主題 = 預設 / 深色主題） |
| [Portal README](solutions/amplify-portal/README.md) | 完整設定步驟 + Known Pitfalls |

### 安全與資料保護
| 文件 | 內容 |
|---|---|
| [S3 AP Authorization Model](docs/s3ap-authorization-model.en.md) | IAM + File System Identity 的雙重授權模型 |
| [SaaS Gap Analysis](docs/aws-feature-requests/file-portal-service-gap.en.md) | 與 15 種 SaaS 的功能比較 + 協定可存取性 |
| [AD-Joined SVM Prerequisites](docs/en/ad-joined-svm-s3ap-prerequisites.md) | AD 整合 S3 AP 的前提條件與限制 |
| [Incident Response Playbook](docs/incident-response-playbook.md) | 資安事件應變步驟 |

### S3 AP 技術詳情
| 文件 | 內容 |
|---|---|
| [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | API 相容性、Presigned URL、限制 |
| [S3AP Performance Considerations](docs/s3ap-performance-considerations.en.md) | 輸送量設計、FlexCache 的運用 |
| [ONTAP Integration Notes](docs/ontap-integration-notes.en.md) | 多協定共存、ID 對應 |

### 維運
| 文件 | 內容 |
|---|---|
| [Demo Mode Guide](docs/demo-mode-guide.en.md) | 不需 FSx for ONTAP 即可驗證的方法 |
| [Cost Calculator](docs/cost-calculator.md) | 依模式估算的月費用 |
| [Local Testing Quick Start](docs/local-testing-quick-start.md) | 本機 pytest + sam local |

</details>

---

## 關鍵 S3 Access Point 限制

> 本表列出限制。**如何將每項限制轉化為設計決策**見 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。

| 限制 | 解決方案 |
|---|---|
| 不支援 S3 Event Notifications | EventBridge Scheduler 輪詢（FPolicy 無法偵測透過存取點的寫入。實測 2026-08-26，ONTAP 9.18.1P3D1） |
| 物件大小上限 50 GB（單次 PutObject 5 GB） | 超過 5 GB 使用 Multipart Upload |
| 無法將 Athena 結果寫入 S3AP | 輸出到標準 S3 儲存桶 |
| 僅支援 SSE-FSX | 使用磁碟區層級 KMS 加密 |

詳情：[S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 相關文章與儲存庫</strong></summary>

### 文章系列

dev.to 上**把系列分成了兩個**，因為讀者不同（S3 AP 面向設計資料處理管線的人，檔案入口網站面向為使用者提供 Web UI 的人）。系列名稱與標籤的規範見 [dev.to 系列結構與標籤規範](docs/devto-series-cleanup-guide.en.md)。

#### 系列 1: FSx for ONTAP S3 Access Points（無伺服器模式集）

| 主題 | 日語 | 英語 |
|---|---|---|
| 42 模式介紹 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| 生產架構 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| 維運基線 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy 事件驅動 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 個產業模式 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| GenAI 整合 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### 系列 2: FSx for ONTAP File Portal（檔案門戶）

共 7 篇。文章與出處的對應關係見 [檔案門戶文章系列 (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md)。

| 主題 | 日語 | 英語 |
|---|---|---|
| 從瀏覽器存取 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| 勒索軟體應對與 WORM 保留 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| AI 代理整合 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| 運維操作的委派與記錄 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| 實機上被拒絕的操作 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| ONTAP 功能的涵蓋範圍 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| 建置工具比較 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### 相關儲存庫

| 儲存庫 | 摘要 |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **做判斷的地方。** 儲存方式、遷移方式、監控路徑的決策樹。本儲存庫處理的是「已經決定採用 FSx for ONTAP 之後」的內容，尚未決定時請從這裡開始 |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/ja/stage-3-s3-access-points.md) | 在第 3 階段，把應用程式的一部分處理透過 FSx for ONTAP S3 Access Points 遷移到 AWS Lambda（規劃階段，未量測）。此後的處理模式在本儲存庫中 |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | 可觀測性整合（ARP/AI 自動回應、指標、警示） |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | 支援存取控制的 Agentic RAG (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | 湖倉整合 (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | 透過 S3 API 收集的資料在 FSx for ONTAP 上作為正本管理，並經 FlexCache 提供給 NFS / SMB 站點（吞吐量實測數據的來源） |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | VMware → EC2 + FSx for ONTAP 遷移 |

### AWS 官方資源
| 資源 | 概要 |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Quick Suite 與 S3 AP 整合的動手實作 |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | AD 組態 S3 AP + Amazon Quick 整合步驟 |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | 半導體 EDA 工作流程的雲端擴展 |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | 半導體設計工作流程的參考架構 |

</details>

<details>
<summary><strong>🔧 開發者指南（測試與貢獻）</strong></summary>

### 設定
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### 測試
```bash
# 單元測試 + 基於屬性的測試 (1223 tests)
pytest shared/tests/ -v
# Amplify 入口網站 CDK 測試框架 + 元件 (177 tests)
cd solutions/amplify-portal && npx vitest run
# S3 整合測試 (floci, 9 tests / 0.26s)
docker run -d -p 4566:4566 floci/floci:latest
pytest shared/tests/integration/ -v
docker stop floci-test
# Python Linter
ruff check . && ruff format --check .
# CloudFormation 驗證
cfn-lint solutions/industry/*/template.yaml
# IAM 政策驗證（需要 AWS 憑證）
python scripts/validate-iam-policies.py solutions/industry/*/template.yaml
```

### CDK / IaC 品質關卡（6 層防禦）
| 層 | 工具 | 檢查對象 |
|:---:|------|---------|
| 1 | cfn-lint | 範本語法 |
| 2 | cdk-nag (AwsSolutionsChecks) | AWS 合規性 |
| 3 | gitleaks + zizmor | 密鑰 + Actions 安全 |
| 4 | IAM Access Analyzer | 過度權限偵測 |
| 5 | CDK 測試框架測試 | 結構回歸 |
| 6 | floci 整合測試 | S3 API 行為驗證 |

詳情： [IaC Governance Patterns](solutions/amplify-portal/docs/iac-governance-patterns.en.md)

### 技術堆疊

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue | Amplify Gen2 (React + AppSync + Cognito) | cdk-nag | floci

### 貢獻

歡迎提交 Issue 和 Pull Request。請參閱 [CONTRIBUTING.md](CONTRIBUTING.md)。

</details>

---

## 授權條款

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
