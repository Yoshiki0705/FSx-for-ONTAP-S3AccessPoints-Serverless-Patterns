# FSx for ONTAP S3 Access Points — Serverless Patterns

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | English | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

---

> **reference patterns** for serverless processing of enterprise NAS data on FSx for ONTAP via S3 Access Points — **no data copying required**.
>
> 28 industry UCs + 7 Operations (OPS) + 10 FlexCache/FlexClone/SnapMirror + GenAI + SAP + HA monitoring + Event-Driven + Edge delivery + File Portal UI

| | |
|---|---|
| ![Amplify Gen2 Portal](solutions/amplify-portal/docs/screenshots/portal-en-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2: File browse, AI processing, storage management, data protection* | *Nextcloud: Browse NAS files via S3 AP* |

---

## Get Started

New here? Start with **[Start here — from checking prerequisites to tearing it down](docs/en/start-here.md)** ([日本語](docs/ja/start-here.md)). It gives the five steps — prerequisites, parameters, deploy, verify, tear down — as nothing but what to read and what to run at each one. If you already know what you are after, go straight to the table.

| I want to... | Guide | Time |
|---|---|---|
| Try a demo without FSx | [Demo Mode Guide](docs/demo-mode-guide.md) | 5 min |
| Browse files via a web portal | [File Portal UI (Amplify / Nextcloud)](docs/file-portal-amplify-gen2.en.md) | 10 min |
| **Use** the portal (sign-in to browsing to phone) | [User Guide](docs/en/portal-user-guide.md) | 10 min |
| See the architecture figures (light / dark) | [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 5 min |
| Understand S3 AP directory design & performance | [Design Considerations](docs/design-considerations-en.md) | 15 min |
| Deploy a pattern to AWS | [Deployment Guide](docs/guides/deployment-guide.md) | 30 min |
| Find the right pattern for my workload | [Pattern Selection Guide](docs/pattern-selection-guide.md) | 15 min |
| Estimate costs | [Cost Calculator](docs/cost-calculator.md) | 5 min |
| Build a hands-on lab environment | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60 min |
| Demo the portal from another machine (provision a URL and an account) | [Handover & Support Guide](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15 min |

---

<details>
<summary><strong>📂 All Patterns (click to expand)</strong></summary>

### Industry Use Cases (UC1-UC28 + SAP)

| # | Directory | Industry | Summary |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | Legal | NTFS ACL audit & compliance reporting |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | Finance | Invoice OCR & entity extraction |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | Manufacturing | IoT sensor & quality inspection |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | Media | VFX rendering quality check |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | Healthcare | DICOM anonymization |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | Semiconductor | GDS/OASIS validation |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | Genomics | FASTQ/VCF quality check |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | Energy | SEG-Y seismic data analysis |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | Automotive | Video/LiDAR preprocessing |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | Construction | BIM model management |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | Retail | Product image tagging |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | Logistics | Shipping document OCR |
| UC13 | [`education-research/`](solutions/industry/education-research/) | Education | Paper classification |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | Insurance | Damage assessment |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | Defense | Satellite image analysis |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | Government | Public records & FOIA |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | Smart City | Geospatial analytics |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | Telecom | CDR/network log analysis |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | Advertising | Creative asset management |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | Travel | Booking document processing |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | Agriculture | Traceability |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | Transport | Equipment inspection |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | Metrics extraction |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | Nonprofit | Grant management |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | Utilities | Drone/SCADA analysis |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | Real Estate | Property image & contracts |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | HR | Resume screening |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | Chemical | SDS & lab notes |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | IDoc & EDI processing |

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | Directory | Pattern |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / DR failover |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | Per-job dynamic FlexCache |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | Permission-aware RAG |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | CAE simulation analysis |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | Research data classification |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | Game asset quality check |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test & CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache same-region read acceleration |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache cross-region delivery (<3s) |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror cross-region DR (RTO ~3 min) |

### GenAI / HA / Event-Driven / Edge / File Portal

| Directory | Summary |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Bedrock KB self-service ops |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | Agentic workspace |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | HA LifeKeeper AI monitoring |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | FPolicy event-driven pipeline |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | CDN/edge delivery (vendor-neutral) |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### Data Lifecycle
| Directory | Summary |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | An implementation of archiveless (users need not think about where archived data is kept or which resources hold it). Copies rarely accessed files to an S3 Glacier storage class bucket, then removes them from the volume after verification and approval. In the reverse direction, the same AWS SAM template also ingests S3 data into the FSx for ONTAP volume as files, under file access permissions and audit logs. Removed files no longer open at their original path; getting one back means a restore wait of minutes to 48 hours |

### Infrastructure & Shared

| Directory | Summary |
|---|---|
| [`shared/`](shared/) | Common Python modules (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 operational optimization patterns |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | Hands-on Lab IaC (VPC/AD/FSx/EC2/S3AP) |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | S3 AP data collection infra (design tips embedded template) |
| [`docs/`](docs/) | Design guides & benchmarks (40+ docs) |
| [`scripts/`](scripts/) | Deploy, benchmark, utilities |
| [`.github/workflows/`](.github/workflows/) | CI/CD (lint → test → security → deploy) |

</details>

---

## Architecture

```
EventBridge Scheduler (periodic trigger)
  └→ Step Functions State Machine
      ├→ Discovery Lambda: list files via S3 AP
      ├→ Map State (parallel): process each file with AI/ML
      └→ Report Lambda: generate results → SNS notification
```

This is the common flow shared by all patterns. AI/ML services (Bedrock, Textract, Comprehend, Rekognition) vary by UC.

<details>
<summary><strong>Mermaid diagram (click to expand)</strong></summary>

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
<summary><strong>Category-specific architectures (FlexCache, GenAI, HA, Event-Driven, Edge)</strong></summary>

Detailed architecture diagrams for each category:
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

## Key S3 Access Point Constraints

> This table lists the constraints. **How each one translates into a design decision** is in the [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook).

| Constraint | Workaround |
|---|---|
| No S3 Event Notifications | EventBridge Scheduler polling (FPolicy does not see writes through the access point; measured 2026-08-26, ONTAP 9.18.1P3D1) |
| 50 GB max object size (single PutObject 5 GB) | Multipart Upload above 5 GB |
| Cannot write Athena results to S3AP | Output to standard S3 bucket |
| SSE-FSX only | Use volume-level KMS encryption |

Details: [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 Related Articles & Repositories</strong></summary>

### Article Series

#### Series 1: FSx for ONTAP S3 Access Points (serverless pattern library)

| Topic | Japanese | English |
|---|---|---|
| 42 patterns introduction | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| Production architecture | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| Operational baseline | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy Event-Driven | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 industry patterns | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| GenAI integration | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### Series 2: FSx for ONTAP File Portal

Seven parts. The mapping from article to source document is in [File Portal article series (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md).

| Topic | Japanese | English |
|---|---|---|
| Browser access | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| Ransomware response and WORM retention | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| AI agent integration | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| Delegating storage operations | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| What the cluster refused | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| How far ONTAP features reach | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| Comparing the scaffolding tools | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### Related Repositories

| Repository | Summary |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **Where the decisions live.** Decision trees for the storage approach, the migration method and the observability route. This repository covers what comes after FSx for ONTAP is chosen, so start there if it is not |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/en/stage-3-s3-access-points.md) | Stage 3 moves part of an application's processing to AWS Lambda through FSx for ONTAP S3 Access Points (planned, not yet measured). The processing patterns beyond that live in this repository |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | Access-aware agentic RAG (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Lakehouse integration (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | Data collected over the S3 API kept as the record of truth on FSx for ONTAP and served to NFS / SMB sites through FlexCache (source of the throughput measurements) |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | VMware → EC2 + FSx for ONTAP migration |

### AWS Official Resources

| Resource | Summary |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Hands-on lab for Quick Suite + S3 AP integration |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | AD-configured S3 AP + Amazon Quick setup guide |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | Cloud scaling for semiconductor EDA workflows |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | Reference architecture for semiconductor design workflows |

</details>

<details>
<summary><strong>🔧 For Developers (testing & contributing)</strong></summary>

### Testing

```bash
pytest shared/tests/ -v                    # Unit tests
ruff check . && ruff format --check .      # Python linter
cfn-lint solutions/industry/*/template.yaml # CloudFormation validation
```

### Tech Stack

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue

### Contributing

Issues and Pull Requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

</details>

---

## License

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
