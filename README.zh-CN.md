# FSx for ONTAP S3 Access Points — 无服务器模式

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | 简体中文 | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

---

> **参考模式** — 通过 S3 Access Points 对 FSx for ONTAP 上的企业 NAS 数据进行无服务器处理。**无需复制数据**。
>
> 28 个行业用例 + 7 个运维 (OPS) + 10 个 FlexCache/FlexClone/SnapMirror + GenAI + SAP + HA 监控 + 事件驱动 + 边缘分发 + File Portal UI

| | |
|---|---|
| ![Amplify Gen2 门户](solutions/amplify-portal/docs/screenshots/portal-zhcn-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2：文件浏览、AI 处理、存储管理、数据保护* | *Nextcloud：通过 S3 AP 浏览 NAS 文件* |

---

## 快速入门
初次使用请先阅读 **[Start here — 从确认前提到清理的顺序](docs/en/start-here.md)**。它将确认前提 → 参数 → 部署 → 验证 → 清理这五个步骤，分别只列出每一步要读的内容和要执行的命令。如果目标已经明确，请直接从下表进入。

| 想做的事 | 指南 | 所需时间 |
|---|---|---|
| 无需 FSx 即可体验演示 | [Demo Mode Guide](docs/demo-mode-guide.en.md) | 5分钟 |
| 查看架构图（浅色 / 深色） | [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 5分钟 |
| 了解 S3 AP 的目录设计与性能特征 | [Design Considerations](docs/design-considerations-en.md) | 15分钟 |
| 比较存储方式（S3 AP / EFS / NFS / DataSync） | [Alternative Architecture Comparison](docs/comparison-alternatives.md) | 15分钟 |
| 将模式部署到 AWS | [Deployment Guide](docs/guides/deployment-guide.md) | 30分钟 |
| 寻找适合自身工作负载的模式 | [Pattern Selection Guide](docs/pattern-selection-guide.en.md) | 15分钟 |
| 估算成本 | [Cost Calculator](docs/cost-calculator.md) | 5分钟 |
| 搭建动手实验环境 | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60分钟 |
| 在其他终端上演示门户（发放 URL 和账户） | [Portal Handover Guide](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15分钟 |

### 文件门户 — 按角色划分的入口
这是通过 Web UI 浏览和处理文件时的路线。请先在 [UI 选项（Amplify Gen2 / Nextcloud / 自建）](docs/file-portal-amplify-gen2.en.md)中确定方式；已经确定的话，请从下方进入与自己角色对应的指南。

| 角色 | 首先阅读 | 后续阅读 | 所需时间 |
|---|---|---|---|
| **用户（受邀使用）** | [用户指南](docs/zh-CN/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md) | [智能手机](docs/en/portal-mobile-guide.md) / [速查表](docs/zh-CN/portal-quick-reference.md) / [页面区块结构](solutions/amplify-portal/docs/portal-tabs-guide.en.md) / [无障碍](docs/en/portal-accessibility.md) | 10分钟 |
| **基础设施负责人（部署与运维）** | [Getting Started](solutions/amplify-portal/docs/GETTING-STARTED.en.md) | [Deployment Runbook](docs/en/portal-deployment-runbook.md) / [ONTAP 连接](solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.en.md) / [授权设计](docs/en/portal-authorization-design.md) / [交接](solutions/amplify-portal/docs/portal-handover-guide.en.md) / [清理](solutions/amplify-portal/docs/cleanup-guide.en.md) | 15分钟 |
| **Amplify 开发者（扩展）** | [扩展门户 UI](solutions/amplify-portal/docs/CONTRIBUTING-UI.en.md) | [Gen2 + CDK 设计决策](solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.en.md) / [实现指南](solutions/amplify-portal/docs/IMPLEMENTATION.en.md) / [CDK 质量门](docs/agent/portal-cdk-quality-gates.md) / [8 种语言 UI](docs/agent/portal-i18n.md) | 20分钟 |
| **评估者（想先看实际运行）** | [Portal Demo Guide](docs/en/portal-demo-guide.md) | [验证结果（已在实机确认到哪一步）](solutions/amplify-portal/docs/verification-results.en.md) / [从 PoC 到生产](docs/en/portal-poc-to-production.md) | 5分钟 |

> 全部指南的列表见 [File Portal UI Options](docs/file-portal-amplify-gen2.en.md#already-decided-on-amplify-gen2-guides-by-audience)。

---

<details>
<summary><strong>📂 所有模式（点击展开）</strong></summary>

### 行业用例 (UC1-UC28 + SAP)

| # | 目录 | 行业 | 摘要 |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | 法务 | NTFS ACL 审计与合规报告 |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | 金融 | 发票 OCR 与实体提取 |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | 制造 | IoT 传感器与质量检验 |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | 媒体 | VFX 渲染质量检查 |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | 医疗 | DICOM 匿名化 |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | 半导体 | GDS/OASIS 验证 |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | 基因组学 | FASTQ/VCF 质量检查 |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | 能源 | SEG-Y 地震数据分析 |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | 汽车 | 视频/LiDAR 预处理 |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | 建筑 | BIM 模型管理 |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | 零售 | 商品图片标签 |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | 物流 | 运输单据 OCR |
| UC13 | [`education-research/`](solutions/industry/education-research/) | 教育 | 论文分类 |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | 保险 | 损害评估 |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | 国防 | 卫星图像分析 |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | 政府 | 公共档案与信息公开 |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | 智慧城市 | 地理空间分析 |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | 电信 | CDR/网络日志分析 |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | 广告 | 创意资产管理 |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | 旅游 | 预订文档处理 |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | 农业 | 可追溯性 |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | 交通 | 设备检查 |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | 指标提取 |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | 非营利 | 拨款管理 |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | 公用事业 | 无人机/SCADA 分析 |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | 房地产 | 物业图像与合同 |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | HR | 简历筛选 |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | 化学 | SDS 与实验笔记 |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | IDoc 与 EDI 处理 |

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | 目录 | 模式 |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / DR 故障转移 |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | 按作业动态 FlexCache |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | 权限感知 RAG |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | CAE 仿真分析 |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | 研究数据分类 |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | 游戏资产质量检查 |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test 与 CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache 同区域读取加速 |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache 跨区域分发（<3 秒） |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror 跨区域 DR（RTO 约 3 分钟） |

### GenAI / HA / 事件驱动 / 边缘 / File Portal

| 目录 | 摘要 |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Bedrock KB 自助运维 |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | Agent 工作空间 |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | HA LifeKeeper AI 监控 |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | FPolicy 事件驱动管道 |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | CDN/边缘分发（厂商中立） |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### 数据生命周期
| 目录 | 概述 |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | “无归档”（让用户无需关心已归档数据所在位置和资源的理念）的实现。将访问频率低的文件复制到 S3 Glacier 系列存储桶，经过一致性检查和审批后从卷中移除。另有一套独立处理，把 S3 中的数据作为文件导入 FSx for ONTAP 卷，置于访问权限和审计日志之下，同样包含在同一个 AWS SAM 模板中。已移除的文件无法用原路径打开，恢复需要等待数分钟到 48 小时 |

### 基础设施与共享模块

| 目录 | 摘要 |
|---|---|
| [`shared/`](shared/) | 通用 Python 模块 (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 个运维优化模式（容量/效率/分层/快照/成本/QoS/ONTAP 目录） |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | 动手实验室 IaC (VPC/AD/FSx/EC2/S3AP) |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | S3 AP 数据收集基础设施（内置设计技巧的模板） |
| [`docs/`](docs/) | 设计指南与基准测试 (40+ 文档) |
| [`scripts/`](scripts/) | 部署、基准测试、工具 |
| [`.github/workflows/`](.github/workflows/) | CI（lint → test → security → report）和护栏检查。不执行部署 |

</details>

---

## 架构

```
EventBridge Scheduler（定时触发）
  └→ Step Functions State Machine
      ├→ Discovery Lambda：通过 S3 AP 列出文件
      ├→ Map State（并行）：使用 AI/ML 处理每个文件
      └→ Report Lambda：生成结果 → SNS 通知
```

这是所有模式共享的通用流程。AI/ML 服务（Bedrock、Textract、Comprehend、Rekognition）因用例而异。

<details>
<summary><strong>Mermaid 图（点击展开）</strong></summary>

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
<summary><strong>分类架构（FlexCache、GenAI、HA、事件驱动、边缘）</strong></summary>

各类别的详细架构图：
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

<details>
<summary><strong>📖 文档指南（安全、运维、设计）</strong></summary>

### 文件门户
| 文档 | 内容 |
|---|---|
| **[User Guide](docs/zh-CN/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md)** | 面向受邀用户。登录、浏览、预览、下载、**智能手机使用**。另有 ja / en / ko / zh-TW / fr / de / es |
| [Portal Demo Guide](docs/en/portal-demo-guide.md) | 带截图的演示流程（15 分钟） |
| [Deployment Runbook](docs/en/portal-deployment-runbook.md) | 部署与删除的运维步骤 + 故障排查 |
| [Portal Authorization Design](docs/en/portal-authorization-design.md) | RBAC 设计（Viewer/Contributor/Storage Admin/Auditor） |
| [File Portal UI Options](docs/file-portal-amplify-gen2.en.md) | Amplify / Nextcloud / 自建的选择方法 |
| [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 全部 13 张图的列表（浅色主题 = 默认 / 深色主题） |
| [Portal README](solutions/amplify-portal/README.md) | 完整设置步骤 + Known Pitfalls |

### 安全与数据保护
| 文档 | 内容 |
|---|---|
| [S3 AP Authorization Model](docs/s3ap-authorization-model.en.md) | IAM + File System Identity 的双重授权模型 |
| [SaaS Gap Analysis](docs/aws-feature-requests/file-portal-service-gap.en.md) | 与 15 种 SaaS 的功能比较 + 协议可访问性 |
| [AD-Joined SVM Prerequisites](docs/en/ad-joined-svm-s3ap-prerequisites.md) | AD 集成 S3 AP 的前提条件与限制 |
| [Incident Response Playbook](docs/incident-response-playbook.md) | 安全事件响应步骤 |

### S3 AP 技术详情
| 文档 | 内容 |
|---|---|
| [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | API 兼容性、Presigned URL、限制 |
| [S3AP Performance Considerations](docs/s3ap-performance-considerations.en.md) | 吞吐量设计、FlexCache 的使用 |
| [ONTAP Integration Notes](docs/ontap-integration-notes.en.md) | 多协议共存、ID 映射 |

### 运维
| 文档 | 内容 |
|---|---|
| [Demo Mode Guide](docs/demo-mode-guide.en.md) | 无需 FSx for ONTAP 即可验证的方法 |
| [Cost Calculator](docs/cost-calculator.md) | 按模式估算的月度费用 |
| [Local Testing Quick Start](docs/local-testing-quick-start.md) | 本地 pytest + sam local |

</details>

---

## 关键 S3 Access Point 约束

> 本表列出约束。**如何将每项约束转化为设计决策**见 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。

| 约束 | 解决方案 |
|---|---|
| 不支持 S3 Event Notifications | EventBridge Scheduler 轮询（FPolicy 无法检测通过访问点的写入。实测 2026-08-26，ONTAP 9.18.1P3D1） |
| 对象大小上限 50 GB（单次 PutObject 5 GB） | 超过 5 GB 使用 Multipart Upload |
| 无法将 Athena 结果写入 S3AP | 输出到标准 S3 存储桶 |
| 仅支持 SSE-FSX | 使用卷级 KMS 加密 |

详情：[S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix（AWS 确认）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 相关文章与仓库</strong></summary>

### 文章系列

dev.to 上**把系列分成了两个**，因为读者不同（S3 AP 面向设计数据处理流水线的人，文件门户面向为用户提供 Web UI 的人）。系列名称与标签的规范见 [dev.to 系列结构与标签规范](docs/devto-series-cleanup-guide.en.md)。

#### 系列 1: FSx for ONTAP S3 Access Points（无服务器模式集）

| 主题 | 日语 | 英语 |
|---|---|---|
| 42 模式介绍 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| 生产架构 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| 运维基线 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy 事件驱动 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 个行业模式 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| GenAI 集成 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### 系列 2: FSx for ONTAP File Portal（文件门户）

共 7 篇。文章与出处的对应关系见 [文件门户文章系列 (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md)。

| 主题 | 日语 | 英语 |
|---|---|---|
| 从浏览器访问 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| 勒索软件应对与 WORM 保留 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| AI 代理集成 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| 运维操作的委派与记录 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| 实机上被拒绝的操作 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| ONTAP 功能的覆盖范围 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| 构建工具比较 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### 相关仓库

| 仓库 | 摘要 |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **做判断的地方。** 存储方式、迁移方式、监控路径的决策树。本仓库处理的是“已经确定采用 FSx for ONTAP 之后”的内容，尚未确定时请从这里开始 |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/ja/stage-3-s3-access-points.md) | 在第 3 阶段，把应用程序的一部分处理通过 FSx for ONTAP S3 Access Points 迁移到 AWS Lambda（规划阶段，未测量）。此后的处理模式在本仓库中 |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | 可观测性集成（ARP/AI 自动响应、指标、告警） |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | 支持访问控制的 Agentic RAG (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | 湖仓集成 (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | 通过 S3 API 收集的数据在 FSx for ONTAP 上作为正本管理，并经 FlexCache 提供给 NFS / SMB 站点（吞吐量实测数据的来源） |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | VMware → EC2 + FSx for ONTAP 迁移 |

### AWS 官方资源
| 资源 | 概要 |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Quick Suite 与 S3 AP 集成的动手实验 |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | AD 配置 S3 AP + Amazon Quick 集成步骤 |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | 半导体 EDA 工作流的云端扩展 |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | 半导体设计工作流的参考架构 |

</details>

<details>
<summary><strong>🔧 开发者指南（测试与贡献）</strong></summary>

### 设置
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### 测试
```bash
# 单元测试 + 基于属性的测试 (1223 tests)
pytest shared/tests/ -v
# Amplify 门户 CDK 测试框架 + 组件 (177 tests)
cd solutions/amplify-portal && npx vitest run
# S3 集成测试 (floci, 9 tests / 0.26s)
docker run -d -p 4566:4566 floci/floci:latest
pytest shared/tests/integration/ -v
docker stop floci-test
# Python Linter
ruff check . && ruff format --check .
# CloudFormation 验证
cfn-lint solutions/industry/*/template.yaml
# IAM 策略验证（需要 AWS 凭证）
python scripts/validate-iam-policies.py solutions/industry/*/template.yaml
```

### CDK / IaC 质量门（6 层防御）
| 层 | 工具 | 检查对象 |
|:---:|------|---------|
| 1 | cfn-lint | 模板语法 |
| 2 | cdk-nag (AwsSolutionsChecks) | AWS 合规性 |
| 3 | gitleaks + zizmor | 密钥 + Actions 安全 |
| 4 | IAM Access Analyzer | 过度权限检测 |
| 5 | CDK 测试框架测试 | 结构回归 |
| 6 | floci 集成测试 | S3 API 行为验证 |

详情： [IaC Governance Patterns](solutions/amplify-portal/docs/iac-governance-patterns.en.md)

### 技术栈

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue | Amplify Gen2 (React + AppSync + Cognito) | cdk-nag | floci

### 贡献

欢迎提交 Issue 和 Pull Request。请参阅 [CONTRIBUTING.md](CONTRIBUTING.md)。

</details>

---

## 许可证

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
