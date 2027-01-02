# UC20: Viajes y hostelería — Procesamiento de documentos de reserva / Análisis de imágenes de inspección de instalaciones — Arquitectura

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | Español

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Datos de viajes y hostelería<br/>.pdf/.jpg/.png/.tiff (documentos de reserva / imágenes de inspección de instalaciones)<br/>Confirmaciones de reserva, avisos de cancelación, correspondencia con huéspedes<br/>Fotos de inspección de instalaciones (habitaciones, zonas comunes, exterior)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — todos los días a las 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Se ejecuta dentro de la VPC<br/>• Detección de documentos de reserva / imágenes de inspección de instalaciones<br/>• Aplicación de filtros por patrón de ruta<br/>• Generación del Manifest"]
        RE["2⃣ Lambda Reservation Extractor<br/>• Obtención de documentos a través del S3 AP<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Detección de idioma → configuración de la sugerencia de Textract<br/>• Extracción de entidades con Comprehend<br/>(nombre del huésped, fechas, tipo de habitación, importe)"]
        FI["3⃣ Lambda Facility Inspector<br/>• Obtención de imágenes a través del S3 AP<br/>• Rekognition DetectLabels<br/>(detección de daños, puntuación de limpieza 0–100)<br/>• Bedrock InvokeModel<br/>(generación de recomendaciones de mantenimiento)"]
        RL["4⃣ Lambda Report<br/>• Generación del informe de tendencia del estado de las instalaciones<br/>• Generación del resumen de procesamiento de reservas<br/>• Salida en JSON + formato legible por personas<br/>• Envío de CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>Resumen del procesamiento de reservas"]
        FACOUT["reports/{date}/facility-condition.json<br/>Resultado del análisis del estado de las instalaciones"]
        TRDOUT["reports/{date}/facility-trend.json<br/>Informe de tendencia del estado de las instalaciones"]
        ERROUT["errors/{date}/{filename}.json<br/>Registro de errores de extracción"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(alerta de daños graves en las instalaciones)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> RE
    DISC --> FI
    RE --> RL
    FI --> RL
    RL --> RESOUT
    RL --> FACOUT
    RL --> TRDOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Elemento | Descripción |
|------|------|
| **Origen** | Volumen de FSx for ONTAP |
| **Tipos de archivo** | PDF, imágenes escaneadas (documentos de reserva), JPEG/PNG/TIFF (imágenes de inspección de instalaciones) |
| **Método de acceso** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Estrategia de lectura** | Patrón de ruta + filtro de extensión |

### Processing
| Paso | Servicio | Procesamiento |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Detección de documentos de reserva e imágenes de inspección de instalaciones, generación del Manifest |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | Extracción estructurada de datos de reserva (multilingüe) |
| Facility Inspector | Lambda + Rekognition + Bedrock | Análisis del estado de las instalaciones + recomendaciones de mantenimiento |
| Report | Lambda | Informe de tendencia + generación del resumen |

### Output
| Artefacto | Formato | Descripción |
|--------------|---------|------|
| Resumen del procesamiento de reservas | `reports/{date}/reservation-summary.json` | Nombre del huésped, fechas, tipo de habitación, importe |
| Análisis del estado de las instalaciones | `reports/{date}/facility-condition.json` | Resultados de detección de daños, puntuación de limpieza (0–100) |
| Tendencia del estado de las instalaciones | `reports/{date}/facility-trend.json` | Análisis de la evolución en el tiempo, recomendaciones de mantenimiento |
| Errores de extracción | `errors/{date}/{filename}.json` | Ruta del archivo, categoría del error, detalles |

---

## Key Design Decisions

1. **Procesamiento en paralelo de documentos de reserva e imágenes de instalaciones** — el Reservation Extractor y el Facility Inspector se ejecutan de forma independiente, paralelizados con un Map State
2. **Textract Cross-Region** — algunas funciones de Textract están limitadas en ap-northeast-1, por lo que se usa us-east-1
3. **Detección automática multilingüe** — Comprehend detecta el idioma del documento, y se seleccionan automáticamente la sugerencia de Textract y el modelo de Comprehend adecuado
4. **Puntuación de limpieza** — Bedrock interpreta las etiquetas de Rekognition y las convierte en una puntuación numérica de 0 a 100
5. **Aislamiento de errores** — el fallo de extracción de un documento se registra individualmente y no detiene todo el lote
6. **Basado en polling** — un S3 AP no ofrece notificaciones de eventos, por lo que se ejecuta a diario con EventBridge Scheduler

---

## AWS Services Used

| Servicio | Función |
|---------|------|
| FSx for ONTAP | Almacenamiento de documentos de reserva e imágenes de inspección |
| S3 Access Points | Acceso sin servidor a los volúmenes de ONTAP |
| EventBridge Scheduler | Desencadenador diario |
| Step Functions | Orquestación del flujo de trabajo |
| Lambda | Cómputo (Discovery, Reservation Extractor, Facility Inspector, Report) |
| Amazon Textract | Análisis de documentos y extracción de texto (Cross-Region us-east-1) |
| Amazon Comprehend | Extracción de entidades y detección de idioma |
| Amazon Rekognition | Análisis de imágenes del estado de las instalaciones |
| Amazon Bedrock | Generación de recomendaciones de mantenimiento |
| SNS | Notificación de alertas de daños graves |
| Secrets Manager | Gestión de las credenciales de la API REST de ONTAP |
| CloudWatch + X-Ray | Observabilidad |
