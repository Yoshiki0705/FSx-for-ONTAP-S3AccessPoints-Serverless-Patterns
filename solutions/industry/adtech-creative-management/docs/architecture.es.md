# UC19: Publicidad y marketing / Gestión de activos creativos — Catalogación de activos y verificación de cumplimiento de marca

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | Español

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Activos creativos<br/>.jpeg/.png/.tiff (imágenes)<br/>.mp4/.mov (vídeos)<br/>.psd (archivos de diseño)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — todos los días a las 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Se ejecuta dentro de la VPC<br/>• Detección de archivos multimedia<br/>• Filtro de formato + tamaño (límite de 5 GB)<br/>• Generación del Manifest"]
        VA["2⃣ Lambda Visual Analyzer<br/>• Obtención de activos a través del S3 AP<br/>• Rekognition DetectLabels (umbral de confianza del 80 %)<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• Generación de hasta 50 etiquetas por activo"]
        TC["3⃣ Lambda Text Compliance<br/>• Extracción de texto con Textract (entre regiones us-east-1)<br/>• Carga del JSON de directrices de terminología de marca<br/>• Bedrock InvokeModel — verificación de cumplimiento de marca<br/>• Resultado: compliant / non-compliant + lista de términos coincidentes"]
        RL["4⃣ Lambda Report<br/>• Generación del catálogo de activos (JSON + CSV)<br/>• Marcado de infracciones de moderación (requires-review)<br/>• Envío de CloudWatch EMF Metrics<br/>• Notificación de SNS"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>Catálogo de activos (un registro por activo)"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>Catálogo en formato CSV"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>Lista de activos con infracciones de moderación"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>Registro de errores de procesamiento"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(alerta de detección de infracciones de moderación)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> VA
    DISC --> TC
    VA --> RL
    TC --> RL
    VA --> CATALOG
    TC --> CATALOG
    RL --> CSV
    RL --> FLAGGED
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Elemento | Descripción |
|------|------|
| **Origen** | Volumen de FSx for ONTAP |
| **Tipos de archivo** | .jpeg / .png / .tiff (imágenes), .mp4 / .mov (vídeos), .psd (archivos de diseño) |
| **Método de acceso** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Estrategia de filtrado** | Filtro de formato multimedia + límite de tamaño de 5 GB |

### Processing
| Paso | Servicio | Procesamiento |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Detección de archivos multimedia, filtros de formato y tamaño, generación del Manifest |
| Visual Analyzer | Lambda + Rekognition | DetectLabels (umbral del 80 %), DetectModerationLabels, DetectText, generación de etiquetas (hasta 50) |
| Text Compliance | Lambda + Textract + Bedrock | Extracción de superposiciones de texto, contraste con las directrices de terminología de marca, veredicto conforme / no conforme |
| Report | Lambda | Generación del catálogo de activos (JSON + CSV), marcado de infracciones de moderación, notificación de SNS |

### Output
| Artefacto | Formato | Descripción |
|--------------|---------|------|
| Catálogo de activos (JSON) | `reports/{execution-id}/asset-catalog.json` | Etiquetas, estado de cumplimiento y etiquetas de todos los activos procesados |
| Catálogo de activos (CSV) | `reports/{execution-id}/asset-catalog.csv` | Catálogo en formato CSV (para la integración con herramientas de BI) |
| Activos marcados | `reports/{execution-id}/flagged-assets.json` | Lista de activos con infracciones de moderación (violation_category, confidence, path) |
| Errores de procesamiento | `errors/{execution-id}/{filename}.json` | Ruta del archivo, tipo de error, marca de tiempo |
| Notificación de SNS | Email | Alerta de detección de infracciones de moderación |

---

## Key Design Decisions

1. **Procesamiento en paralelo de Visual Analyzer y Text Compliance** — el análisis de imágenes y la verificación de cumplimiento del texto son independientes. Se paralelizan con un Map State de Step Functions para acortar el tiempo de procesamiento
2. **Análisis híbrido con Rekognition + Bedrock** — Rekognition se encarga de los juicios cuantitativos sobre etiquetas y moderación, y Bedrock del juicio contextual sobre el cumplimiento de las directrices de marca
3. **Textract Cross-Region** — algunas funciones de Textract solo están disponibles en us-east-1, por lo que shared/cross_region_client.py hace transparente la llamada entre regiones
4. **Umbral de moderación del 80 %** — un punto de equilibrio que reduce los falsos positivos y minimiza el riesgo de pasar por alto contenido problemático
5. **Salida en doble formato JSON + CSV** — JSON para la integración con API, CSV para la revisión en herramientas de BI / Excel
6. **Límite de tamaño de archivo de 5 GB** — un límite práctico que tiene en cuenta el límite de PutObject del S3 AP y la memoria de Lambda
7. **Basado en polling** — un S3 AP no ofrece notificaciones de eventos, por lo que se ejecuta a diario con EventBridge Scheduler

---

## AWS Services Used

| Servicio | Función |
|---------|------|
| FSx for ONTAP | Almacenamiento de activos creativos |
| S3 Access Points | Acceso sin servidor a los volúmenes de ONTAP |
| EventBridge Scheduler | Desencadenador diario (00:00 UTC) |
| Step Functions | Orquestación del flujo de trabajo (Map State en paralelo) |
| Lambda | Cómputo (Discovery, Visual Analyzer, Text Compliance, Report) |
| Amazon Rekognition | Análisis visual (etiquetas, moderación, detección de texto) |
| Amazon Textract | Extracción de superposiciones de texto (entre regiones us-east-1) |
| Amazon Bedrock | Inferencia de la verificación de cumplimiento de las directrices de marca (Claude / Nova) |
| SNS | Notificación de alertas de infracciones de moderación |
| Secrets Manager | Gestión de las credenciales de la API REST de ONTAP |
| CloudWatch + X-Ray | Observabilidad (EMF Metrics, trazado) |
