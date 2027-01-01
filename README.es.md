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
Si es su primera vez, empiece por **[Start here — desde la comprobación de requisitos hasta la limpieza](docs/en/start-here.md)**. Muestra cinco pasos (comprobar requisitos → parámetros → desplegar → verificar el funcionamiento → limpiar), indicando en cada uno solo lo que hay que leer y los comandos que se ejecutan. Si ya tiene claro su objetivo, vaya directamente desde la tabla siguiente.

| Lo que quiere hacer | Guía | Duración |
|---|---|---|
| Probar la demo sin FSx | [Demo Mode Guide](docs/demo-mode-guide.en.md) | 5 min |
| Ver los diagramas de arquitectura (claro / oscuro) | [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 5 min |
| Entender el diseño de directorios y las características de rendimiento de S3 AP | [Design Considerations](docs/design-considerations-en.md) | 15 min |
| Comparar enfoques de almacenamiento (S3 AP / EFS / NFS / DataSync) | [Alternative Architecture Comparison](docs/comparison-alternatives.md) | 15 min |
| Desplegar un patrón en AWS | [Deployment Guide](docs/guides/deployment-guide.md) | 30 min |
| Encontrar el patrón adecuado para su carga de trabajo | [Pattern Selection Guide](docs/pattern-selection-guide.en.md) | 15 min |
| Estimar costos | [Cost Calculator](docs/cost-calculator.md) | 5 min |
| Montar el entorno del laboratorio práctico | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60 min |
| Hacer la demo del portal en otro equipo (entrega de URL y cuentas) | [Portal Handover Guide](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15 min |

### Portal de archivos — puntos de entrada por rol
Es el recorrido para examinar y procesar archivos desde una interfaz web. Primero decida el enfoque en las [opciones de interfaz (Amplify Gen2 / Nextcloud / a medida)](docs/file-portal-amplify-gen2.en.md); si ya está decidido, pase a la guía de su rol más abajo.

| Rol | Leer primero | Después | Duración |
|---|---|---|---|
| **Usuario (invitado)** | [Guía del usuario](docs/es/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md) | [Smartphone](docs/en/portal-mobile-guide.md) / [Referencia rápida](docs/es/portal-quick-reference.md) / [Estructura de secciones](solutions/amplify-portal/docs/portal-tabs-guide.en.md) / [Accesibilidad](docs/en/portal-accessibility.md) | 10 min |
| **Responsable de infraestructura (despliegue y operación)** | [Getting Started](solutions/amplify-portal/docs/GETTING-STARTED.en.md) | [Deployment Runbook](docs/en/portal-deployment-runbook.md) / [Conexión con ONTAP](solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.en.md) / [Diseño de autorización](docs/en/portal-authorization-design.md) / [Entrega](solutions/amplify-portal/docs/portal-handover-guide.en.md) / [Limpieza](solutions/amplify-portal/docs/cleanup-guide.en.md) | 15 min |
| **Desarrollador de Amplify (ampliación)** | [Ampliar la interfaz del portal](solutions/amplify-portal/docs/CONTRIBUTING-UI.en.md) | [Decisiones de diseño de Gen2 + CDK](solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.en.md) / [Guía de implementación](solutions/amplify-portal/docs/IMPLEMENTATION.en.md) / [Controles de calidad de CDK](docs/agent/portal-cdk-quality-gates.md) / [Interfaz en 8 idiomas](docs/agent/portal-i18n.md) | 20 min |
| **Evaluador (quiere ver primero cómo funciona)** | [Portal Demo Guide](docs/en/portal-demo-guide.md) | [Resultados de verificación (hasta dónde está confirmado en entorno real)](solutions/amplify-portal/docs/verification-results.en.md) / [Del PoC a producción](docs/en/portal-poc-to-production.md) | 5 min |

> La lista de todas las guías está en [File Portal UI Options](docs/file-portal-amplify-gen2.en.md#already-decided-on-amplify-gen2-guides-by-audience).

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

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | Directorio | Patrón |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / conmutación por error DR |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | FlexCache dinámico por trabajo |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | RAG con reconocimiento de permisos |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | Análisis de simulación CAE |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | Clasificación de datos de investigación |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | Control de calidad de assets de juegos |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test y CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache: aceleración de lectura en la misma región |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache: distribución entre regiones (<3 s) |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror: DR entre regiones (RTO de unos 3 min) |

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
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | Implementación de «archive-less» (la idea de que el usuario no tenga que preocuparse por dónde están ni con qué recursos se guardan los datos archivados). Copia los archivos de baja frecuencia de acceso a un bucket de la familia S3 Glacier y los retira del volumen tras la comprobación de integridad y la aprobación. Como proceso aparte, la misma plantilla de AWS SAM incluye también una importación que trae datos de S3 como archivos a un volumen de FSx for ONTAP, bajo permisos de acceso y registro de auditoría. Un archivo retirado no puede abrirse por su ruta original; restaurarlo exige esperar de unos minutos a 48 horas |

### Infraestructura y módulos compartidos

| Directorio | Resumen |
|---|---|
| [`shared/`](shared/) | Módulos Python comunes (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 7 patrones de optimización operativa (capacidad/eficiencia/niveles/snapshots/costos/QoS/catálogo de ONTAP) |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | IaC de laboratorio práctico (VPC/AD/FSx/EC2/S3AP) |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | Infraestructura de recopilación de datos de S3 AP (plantilla con consejos de diseño incorporados) |
| [`docs/`](docs/) | Guías de diseño y benchmarks (40+ documentos) |
| [`scripts/`](scripts/) | Despliegue, benchmarks, utilidades |
| [`.github/workflows/`](.github/workflows/) | CI (lint → test → security → report) y comprobaciones de barreras de protección. No despliega |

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

<details>
<summary><strong>📖 Guía de documentación (seguridad, operación, diseño)</strong></summary>

### Portal de archivos
| Documento | Contenido |
|---|---|
| **[User Guide](docs/es/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md)** | Para usuarios invitados. Inicio de sesión, exploración, vista previa, descarga, **uso en smartphone**. También disponible en ja / en / ko / zh-CN / zh-TW / fr / de |
| [Portal Demo Guide](docs/en/portal-demo-guide.md) | Flujo de demo con capturas de pantalla (15 min) |
| [Deployment Runbook](docs/en/portal-deployment-runbook.md) | Procedimientos de despliegue y eliminación + resolución de problemas |
| [Portal Authorization Design](docs/en/portal-authorization-design.md) | Diseño de RBAC (Viewer/Contributor/Storage Admin/Auditor) |
| [File Portal UI Options](docs/file-portal-amplify-gen2.en.md) | Cómo elegir entre Amplify / Nextcloud / desarrollo a medida |
| [Architecture Diagram Index](docs/architecture-diagrams.en.md) | Lista de los 13 diagramas (tema claro = predeterminado / tema oscuro) |
| [Portal README](solutions/amplify-portal/README.md) | Procedimiento de configuración completo + Known Pitfalls |

### Seguridad y protección de datos
| Documento | Contenido |
|---|---|
| [S3 AP Authorization Model](docs/s3ap-authorization-model.en.md) | Modelo de doble autorización de IAM + File System Identity |
| [SaaS Gap Analysis](docs/aws-feature-requests/file-portal-service-gap.en.md) | Comparación de funciones con 15 SaaS + accesibilidad de protocolos |
| [AD-Joined SVM Prerequisites](docs/en/ad-joined-svm-s3ap-prerequisites.md) | Requisitos previos y restricciones de un S3 AP unido a AD |
| [Incident Response Playbook](docs/incident-response-playbook.md) | Procedimientos de respuesta a incidentes de seguridad |

### Detalles técnicos de S3 AP
| Documento | Contenido |
|---|---|
| [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | Compatibilidad de API, Presigned URL, restricciones |
| [S3AP Performance Considerations](docs/s3ap-performance-considerations.en.md) | Diseño del caudal, uso de FlexCache |
| [ONTAP Integration Notes](docs/ontap-integration-notes.en.md) | Coexistencia multiprotocolo, asignación de identidades |

### Operación
| Documento | Contenido |
|---|---|
| [Demo Mode Guide](docs/demo-mode-guide.en.md) | Cómo validar sin FSx for ONTAP |
| [Cost Calculator](docs/cost-calculator.md) | Estimación mensual por patrón |
| [Local Testing Quick Start](docs/local-testing-quick-start.md) | pytest local + sam local |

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

En dev.to **la serie se divide en dos**, porque los lectores son distintos (S3 AP, para quien diseña canalizaciones de procesamiento de datos; portal de archivos, para quien ofrece una interfaz web a los usuarios). Las convenciones de nombres de series y etiquetas están en [Estructura de las series de dev.to y convenciones de etiquetado](docs/devto-series-cleanup-guide.en.md).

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
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **El lugar de la decisión.** Árboles de decisión para el método de almacenamiento, el método de migración y la ruta de monitorización. Este repositorio trata lo que viene «después de decidir FSx for ONTAP»; si aún no está decidido, empiece aquí |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/ja/stage-3-s3-access-points.md) | En la etapa 3, traslada parte del procesamiento de la aplicación a AWS Lambda a través de FSx for ONTAP S3 Access Points (fase de planificación, sin medir). Los patrones de procesamiento posteriores están en este repositorio |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | Integraciones de observabilidad (respuesta automática de ARP/AI, métricas, alertas) |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | RAG agéntico con control de acceso (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | Integración Lakehouse (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | Datos recogidos mediante la API de S3 mantenidos como referencia en FSx for ONTAP y servidos a sitios NFS / SMB mediante FlexCache (fuente de las mediciones de rendimiento) |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | Migración VMware → EC2 + FSx for ONTAP |

### Recursos oficiales de AWS
| Recurso | Resumen |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Laboratorio práctico de integración de Quick Suite y S3 AP |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | Procedimiento de integración de un S3 AP configurado con AD y Amazon Quick |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | Escalado en la nube de flujos de trabajo EDA de semiconductores |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | Arquitectura de referencia de flujos de trabajo de diseño de semiconductores |

</details>

<details>
<summary><strong>🔧 Guía para desarrolladores (pruebas y contribución)</strong></summary>

### Configuración
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Pruebas
```bash
# Pruebas unitarias + pruebas basadas en propiedades (1223 tests)
pytest shared/tests/ -v
# Arnés CDK del portal de Amplify + componentes (177 tests)
cd solutions/amplify-portal && npx vitest run
# Pruebas de integración de S3 (floci, 9 tests / 0.26s)
docker run -d -p 4566:4566 floci/floci:latest
pytest shared/tests/integration/ -v
docker stop floci-test
# Linter de Python
ruff check . && ruff format --check .
# Validación de CloudFormation
cfn-lint solutions/industry/*/template.yaml
# Validación de políticas de IAM (requiere credenciales de AWS)
python scripts/validate-iam-policies.py solutions/industry/*/template.yaml
```

### Controles de calidad de CDK / IaC (defensa en 6 capas)
| Capa | Herramienta | Objeto de la comprobación |
|:---:|------|---------|
| 1 | cfn-lint | Sintaxis de plantillas |
| 2 | cdk-nag (AwsSolutionsChecks) | Cumplimiento de AWS |
| 3 | gitleaks + zizmor | Secretos + seguridad de Actions |
| 4 | IAM Access Analyzer | Detección de permisos excesivos |
| 5 | Pruebas del arnés CDK | Regresión estructural |
| 6 | Pruebas de integración con floci | Verificación del comportamiento de la API de S3 |

Detalles: [IaC Governance Patterns](solutions/amplify-portal/docs/iac-governance-patterns.en.md)

### Stack tecnológico

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue | Amplify Gen2 (React + AppSync + Cognito) | cdk-nag | floci

### Contribuir

Issues y Pull Requests son bienvenidos. Consulte [CONTRIBUTING.md](CONTRIBUTING.md).

</details>

---

## Licencia

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
