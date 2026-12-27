# FSx for ONTAP S3 Access Points — Serverless-Muster

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | Deutsch | [Español](README.es.md)

---

> **Referenzmuster** für die serverlose Verarbeitung von Enterprise-NAS-Daten auf FSx for ONTAP über S3 Access Points — **keine Datenkopie erforderlich**.
>
> 28 Branchen-UCs + 7 Operations (OPS) + 10 FlexCache/FlexClone/SnapMirror + GenAI + SAP + HA-Überwachung + Event-Driven + Edge-Bereitstellung + File Portal UI

| | |
|---|---|
| ![Amplify Gen2 Portal](solutions/amplify-portal/docs/screenshots/portal-de-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2: Dateibrowsing, KI-Verarbeitung, Speicherverwaltung, Datenschutz* | *Nextcloud: NAS-Dateien über S3 AP browsen* |

---

## Erste Schritte

| Ich möchte... | Anleitung | Dauer |
|---|---|---|
| Eine Demo ohne FSx ausprobieren | [Demo Mode Guide](docs/demo-mode-guide.md) | 5 Min. |
| Dateien über ein Webportal durchsuchen | [File Portal UI (Amplify / Nextcloud)](docs/file-portal-amplify-gen2.en.md) | 10 Min. |
| Das Portal **nutzen** (Anmeldung bis Smartphone) | [Benutzerhandbuch](docs/de/portal-user-guide.md) | 10 Min. |
| Ein Muster auf AWS bereitstellen | [Deployment Guide](docs/guides/deployment-guide.md) | 30 Min. |
| Das richtige Muster für meine Workload finden | [Pattern Selection Guide](docs/pattern-selection-guide.md) | 15 Min. |
| Kosten schätzen | [Cost Calculator](docs/cost-calculator.md) | 5 Min. |
| Eine Hands-on-Lab-Umgebung aufbauen | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60 Min. |
| Das Portal von einem anderen Rechner vorführen (URL und Konto) | [Handover- und Support-Leitfaden](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15 Min. |

---

<details>
<summary><strong>📂 Alle Muster (klicken zum Aufklappen)</strong></summary>

### Branchen-Anwendungsfälle (UC1-UC28 + SAP)

| # | Verzeichnis | Branche | Zusammenfassung |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | Recht | NTFS-ACL-Audit und Compliance-Berichte |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | Finanzen | Rechnungs-OCR und Entitätsextraktion |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | Fertigung | IoT-Sensoren und Qualitätsprüfung |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | Medien | VFX-Rendering-Qualitätsprüfung |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | Gesundheit | DICOM-Anonymisierung |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | Halbleiter | GDS/OASIS-Validierung |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | Genomik | FASTQ/VCF-Qualitätsprüfung |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | Energie | SEG-Y-Seismikdatenanalyse |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | Automobil | Video/LiDAR-Vorverarbeitung |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | Bau | BIM-Modellverwaltung |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | Einzelhandel | Produktbild-Tagging |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | Logistik | Versanddokument-OCR |
| UC13 | [`education-research/`](solutions/industry/education-research/) | Bildung | Artikelklassifizierung |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | Versicherung | Schadensbewertung |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | Verteidigung | Satellitenbildanalyse |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | Regierung | Öffentliche Archive und Informationsfreiheit |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | Smart City | Geodatenanalyse |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | Telekommunikation | CDR/Netzwerkprotokollanalyse |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | Werbung | Creative-Asset-Verwaltung |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | Reise | Buchungsdokumentverarbeitung |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | Landwirtschaft | Rückverfolgbarkeit |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | Transport | Geräteinspektionen |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | Metrikextraktion |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | Gemeinnützig | Fördermittelverwaltung |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | Versorgung | Drohnen/SCADA-Analyse |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | Immobilien | Objektbilder und Verträge |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | HR | Lebenslauf-Screening |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | Chemie | SDB und Labornotizen |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | IDoc- und EDI-Verarbeitung |

### FlexCache / FlexClone (FC1-FC7)

| # | Verzeichnis | Muster |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / DR-Failover |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | Dynamischer FlexCache pro Auftrag |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | Berechtigungsbewusstes RAG |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | CAE-Simulationsanalyse |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | Forschungsdatenklassifizierung |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | Game-Asset-Qualitätsprüfung |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test und CI/CD |

### GenAI / HA / Event-Driven / Edge / File Portal

| Verzeichnis | Zusammenfassung |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Bedrock KB Self-Service-Betrieb |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | Agentischer Arbeitsbereich |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | HA LifeKeeper KI-Überwachung |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | FPolicy-ereignisgesteuerte Pipeline |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | CDN/Edge-Bereitstellung (anbieterneutral) |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### Datenlebenszyklus
| Verzeichnis | Zusammenfassung |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | Kopiert selten genutzte Dateien in einen Bucket mit S3-Glacier-Speicherklasse und entfernt sie nach Abgleich und Freigabe aus dem Volume. In umgekehrter Richtung übernimmt dieselbe AWS-SAM-Vorlage auch Objekte aus einem S3-Bucket in das FSx-for-ONTAP-Volume |

### Infrastruktur und gemeinsame Module

| Verzeichnis | Zusammenfassung |
|---|---|
| [`shared/`](shared/) | Gemeinsame Python-Module (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 Betriebsoptimierungsmuster |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | Hands-on Lab IaC (VPC/AD/FSx/EC2/S3AP) |
| [`docs/`](docs/) | Designleitfäden und Benchmarks (40+ Dokumente) |
| [`scripts/`](scripts/) | Bereitstellung, Benchmarks, Hilfsprogramme |
| [`.github/workflows/`](.github/workflows/) | CI/CD (lint → test → security → deploy) |

</details>

---

## Architektur

```
EventBridge Scheduler (periodischer Auslöser)
  └→ Step Functions State Machine
      ├→ Discovery Lambda: Dateien über S3 AP auflisten
      ├→ Map State (parallel): Jede Datei mit AI/ML verarbeiten
      └→ Report Lambda: Ergebnisse generieren → SNS-Benachrichtigung
```

Dies ist der gemeinsame Ablauf aller Muster. Die AI/ML-Dienste (Bedrock, Textract, Comprehend, Rekognition) variieren je nach Anwendungsfall.

<details>
<summary><strong>Mermaid-Diagramm (klicken zum Aufklappen)</strong></summary>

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
<summary><strong>Kategoriespezifische Architekturen (FlexCache, GenAI, HA, Event-Driven, Edge)</strong></summary>

Detaillierte Architekturdiagramme je Kategorie:
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

## Wichtige S3 Access Point-Einschränkungen

> Diese Tabelle listet die Einschränkungen auf. **Wie sich jede in eine Entwurfsentscheidung übersetzt**, steht im [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook).

| Einschränkung | Workaround |
|---|---|
| Keine S3 Event Notifications | EventBridge Scheduler-Polling (FPolicy erkennt Schreibvorgänge über den Access Point nicht; gemessen 2026-08-26, ONTAP 9.18.1P3D1) |
| Max. Objektgröße 50 GB (einzelnes PutObject 5 GB) | Multipart Upload oberhalb von 5 GB |
| Athena-Ergebnisse können nicht auf S3AP geschrieben werden | Ausgabe in Standard-S3-Bucket |
| Nur SSE-FSX | Volume-Level-KMS-Verschlüsselung verwenden |

Details: [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix (von AWS bestätigt)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 Verwandte Artikel und Repositories</strong></summary>

### Artikelserie

#### Serie 1: FSx for ONTAP S3 Access Points (Serverless-Pattern-Sammlung)

| Thema | Japanisch | Englisch |
|---|---|---|
| Vorstellung der 42 Muster | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| Produktionsarchitektur | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| Betriebsbaseline | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy Event-Driven | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 Branchenmuster | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| GenAI-Integration | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### Serie 2: FSx for ONTAP File Portal (Datei-Portal)

Sieben Teile. Die Zuordnung von Artikel zu Quelldokument steht in [Datei-Portal-Artikelserie (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md).

| Thema | Japanisch | Englisch |
|---|---|---|
| Zugriff über den Browser | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| Ransomware-Reaktion und WORM-Aufbewahrung | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| KI-Agenten-Integration | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| Delegation von Speicheroperationen | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| Was der Cluster verweigert hat | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| Reichweite der ONTAP-Funktionen | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| Vergleich der Projektgeneratoren | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### Verwandte Repositories

| Repository | Zusammenfassung |
|---|---|
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | Agentic RAG mit Zugriffskontrolle (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Lakehouse-Integration (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | Über die S3-API erfasste Daten werden auf FSx for ONTAP als Referenz gehalten und über FlexCache an NFS-/SMB-Standorte ausgeliefert (Quelle der Durchsatzmessungen) |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | VMware → EC2 + FSx for ONTAP-Migration |

</details>

<details>
<summary><strong>🔧 Entwicklerhandbuch (Tests und Beiträge)</strong></summary>

### Tests

```bash
pytest shared/tests/ -v                    # Unit tests
ruff check . && ruff format --check .      # Python linter
cfn-lint solutions/industry/*/template.yaml # CloudFormation validation
```

### Technologie-Stack

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue

### Beitragen

Issues und Pull Requests sind willkommen. Siehe [CONTRIBUTING.md](CONTRIBUTING.md).

</details>

---

## Lizenz

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
