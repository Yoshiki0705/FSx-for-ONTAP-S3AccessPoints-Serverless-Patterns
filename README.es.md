# FSx for ONTAP S3 Access Points — Patrones Serverless

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | Español

---

> **patrones de referencia** para el procesamiento serverless de datos NAS empresariales en FSx for ONTAP mediante S3 Access Points — **sin necesidad de copiar datos**.
>
> 28 casos de uso por industria + 7 Operations (OPS) + 10 FlexCache/FlexClone/SnapMirror + GenAI + SAP + monitoreo HA + Event-Driven + distribución Edge + File Portal UI

| | |
|---|---|
| ![Portal Amplify Gen2](solutions/amplify-portal/docs/screenshots/portal-es-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2: navegación de archivos, procesamiento IA, gestión de almacenamiento, protección de datos* | *Nextcloud: explorar archivos NAS vía S3 AP* |

---

## Primeros pasos

| Quiero... | Guía | Tiempo |
|---|---|---|
| Probar una demo sin FSx | [Demo Mode Guide](docs/demo-mode-guide.md) | 5 min |
| Navegar archivos mediante un portal web | [File Portal UI (Amplify / Nextcloud)](docs/file-portal-amplify-gen2.en.md) | 10 min |
| **Usar** el portal (inicio de sesión, navegación, teléfono) | [Guía del usuario](docs/es/portal-user-guide.md) | 10 min |
| Desplegar un patrón en AWS | [Deployment Guide](docs/guides/deployment-guide.md) | 30 min |
| Encontrar el patrón adecuado para mi carga | [Pattern Selection Guide](docs/pattern-selection-guide.md) | 15 min |
| Estimar costos | [Cost Calculator](docs/cost-calculator.md) | 5 min |
| Construir un entorno de laboratorio | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60 min |
| Demostrar el portal desde otra máquina (URL y cuenta) | [Guía de entrega y soporte](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15 min |

---

<details>
<summary><strong>📂 Todos los patrones (clic para expandir)</strong></summary>

### Casos de uso por industria (UC1-UC28 + SAP)

| # | Directorio | Industria | Resumen |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | Legal | Auditoría NTFS ACL e informes de cumplimiento |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | Finanzas | OCR de facturas y extracción de entidades |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | Manufactura | Sensores IoT e inspección de calidad |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | Medios | Control de calidad de renderizado VFX |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | Salud | Anonimización DICOM |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | Semiconductores | Validación GDS/OASIS |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | Genómica | Control de calidad FASTQ/VCF |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | Energía | Análisis de datos sísmicos SEG-Y |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | Automotriz | Preprocesamiento de video/LiDAR |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | Construcción | Gestión de modelos BIM |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | Retail | Etiquetado de imágenes de productos |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | Logística | OCR de documentos de envío |
| UC13 | [`education-research/`](solutions/industry/education-research/) | Educación | Clasificación de artículos |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | Seguros | Evaluación de daños |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | Defensa | Análisis de imágenes satelitales |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | Gobierno | Archivos públicos y acceso a información |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | Ciudad inteligente | Análisis geoespacial |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | Telecomunicaciones | Análisis de CDR/registros de red |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | Publicidad | Gestión de activos creativos |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | Viajes | Procesamiento de documentos de reserva |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | Agricultura | Trazabilidad |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | Transporte | Inspección de equipos |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | Extracción de métricas |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | Sin fines de lucro | Gestión de subvenciones |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | Servicios públicos | Análisis de drones/SCADA |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | Bienes raíces | Imágenes de propiedades y contratos |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | RRHH | Selección de currículos |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | Química | HDS y notas de laboratorio |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | Procesamiento IDoc y EDI |

### FlexCache / FlexClone (FC1-FC7)

| # | Directorio | Patrón |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / conmutación por error DR |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | FlexCache dinámico por trabajo |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | RAG con reconocimiento de permisos |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | Análisis de simulación CAE |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | Clasificación de datos de investigación |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | Control de calidad de assets de juegos |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test y CI/CD |

### GenAI / HA / Event-Driven / Edge / File Portal

| Directorio | Resumen |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Operaciones autoservicio Bedrock KB |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | Espacio de trabajo agéntico |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | Monitoreo HA LifeKeeper con IA |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | Pipeline event-driven FPolicy |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | Distribución CDN/edge (neutral en proveedor) |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### Ciclo de vida de los datos
| Directorio | Resumen |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | Copia los archivos de acceso poco frecuente a un bucket con clase de almacenamiento S3 Glacier y los retira del volumen tras la verificación y la aprobación. En sentido inverso, la misma plantilla de AWS SAM también ingiere objetos de un bucket de S3 en el volumen de FSx for ONTAP |

### Infraestructura y módulos compartidos

| Directorio | Resumen |
|---|---|
| [`shared/`](shared/) | Módulos Python comunes (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 patrones de optimización operativa |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | IaC de laboratorio práctico (VPC/AD/FSx/EC2/S3AP) |
| [`docs/`](docs/) | Guías de diseño y benchmarks (40+ documentos) |
| [`scripts/`](scripts/) | Despliegue, benchmarks, utilidades |
| [`.github/workflows/`](.github/workflows/) | CI/CD (lint → test → security → deploy) |

</details>

---

## Arquitectura

```
EventBridge Scheduler (disparador periódico)
  └→ Step Functions State Machine
      ├→ Discovery Lambda: listar archivos vía S3 AP
      ├→ Map State (paralelo): procesar cada archivo con AI/ML
      └→ Report Lambda: generar resultados → notificación SNS
```

Este es el flujo común compartido por todos los patrones. Los servicios AI/ML (Bedrock, Textract, Comprehend, Rekognition) varían según el caso de uso.

<details>
<summary><strong>Diagrama Mermaid (clic para expandir)</strong></summary>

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
<summary><strong>Arquitecturas por categoría (FlexCache, GenAI, HA, Event-Driven, Edge)</strong></summary>

Diagramas de arquitectura detallados por categoría:
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

## Restricciones clave de S3 Access Points

> Esta tabla enumera las restricciones. **Cómo se traduce cada una en una decisión de diseño** está en el [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook).

| Restricción | Solución alternativa |
|---|---|
| Sin S3 Event Notifications | Polling con EventBridge Scheduler (FPolicy no detecta las escrituras a través del access point; medido 2026-08-26, ONTAP 9.18.1P3D1) |
| URLs prefirmadas no oficiales | Funcionan en la práctica pero no se recomiendan para producción |
| Tamaño máximo de objeto de 50 GB (PutObject único 5 GB) | Multipart Upload por encima de 5 GB |
| No se pueden escribir resultados de Athena en S3AP | Salida a bucket S3 estándar |
| Solo SSE-FSX | Usar cifrado KMS a nivel de volumen |

Detalles: [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix (confirmada por AWS)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 Artículos y repositorios relacionados</strong></summary>

### Serie de artículos

#### Serie 1: FSx for ONTAP S3 Access Points (colección de patrones serverless)

| Tema | Japonés | Inglés |
|---|---|---|
| Introducción a los 42 patrones | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| Arquitectura de producción | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| Línea base operativa | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy Event-Driven | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28 patrones por industria | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| Integración GenAI | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### Serie 2: FSx for ONTAP File Portal (portal de archivos)

Siete partes. La correspondencia entre artículo y documento fuente está en [Serie de artículos del portal de archivos (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md).

| Tema | Japonés | Inglés |
|---|---|---|
| Acceso desde el navegador | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| Respuesta a ransomware y retención WORM | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| Integración de agentes de IA | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| Delegación de operaciones de almacenamiento | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| Lo que el clúster rechazó | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| Alcance de las funciones de ONTAP | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| Comparación de generadores de proyecto | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### Repositorios relacionados

| Repositorio | Resumen |
|---|---|
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | RAG agéntico con control de acceso (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Integración Lakehouse (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | Datos recogidos mediante la API de S3 mantenidos como referencia en FSx for ONTAP y servidos a sitios NFS / SMB mediante FlexCache (fuente de las mediciones de rendimiento) |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | Migración VMware → EC2 + FSx for ONTAP |

</details>

<details>
<summary><strong>🔧 Guía para desarrolladores (pruebas y contribución)</strong></summary>

### Pruebas

```bash
pytest shared/tests/ -v                    # Unit tests
ruff check . && ruff format --check .      # Python linter
cfn-lint solutions/industry/*/template.yaml # CloudFormation validation
```

### Stack tecnológico

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue

### Contribuir

Issues y Pull Requests son bienvenidos. Consulte [CONTRIBUTING.md](CONTRIBUTING.md).

</details>

---

## Licencia

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
