# UC26: Inmobiliario — Análisis de imágenes de inmuebles / Extracción de contratos — Arquitectura

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | Español

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Datos de negocio<br/>Archivos en el volumen de FSx for ONTAP"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — todos los días a las 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Se ejecuta dentro de la VPC<br/>• Detección y clasificación de archivos<br/>• Generación del Manifest"]
        PROC["2⃣ Lambda(s) Processing<br/>• Llamada a servicios de IA/ML<br/>• Extracción y análisis de datos<br/>• Rekognition, Textract, Comprehend, Bedrock"]
        RL["3⃣ Lambda Report<br/>• Generación del informe<br/>• Envío de CloudWatch EMF Metrics<br/>• Notificación de SNS"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>Informe de resultados del análisis"]
        ERROUT["errors/{date}/{filename}.json<br/>Registro de errores"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(notificación de alerta)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> PROC
    PROC --> RL
    RL --> REPORTS
    RL --> ERROUT
    RL --> SNS
```

---

## Key Design Decisions

1. **Aislamiento de errores** — el fallo de procesamiento de un archivo no impide el procesamiento de los demás
2. **Exponential Backoff** — los reintentos hacia los servicios de IA/ML se gestionan de forma unificada en shared/retry_handler.py
3. **Basado en polling** — un S3 AP no ofrece notificaciones de eventos, por lo que se ejecuta a diario con EventBridge Scheduler
4. **Compatibilidad con Cross-Region** — Textract se llama en us-east-1
5. **Idempotency** — diseñado para que reprocesar el mismo archivo no genere registros duplicados

---

## AWS Services Used

| Servicio | Función |
|---------|------|
| FSx for ONTAP | Almacenamiento de archivos |
| S3 Access Points | Acceso sin servidor a los volúmenes de ONTAP |
| EventBridge Scheduler | Desencadenador diario |
| Step Functions | Orquestación del flujo de trabajo |
| Lambda | Cómputo (Discovery, Property Analyzer, Contract Extractor, Report) |
| Amazon Rekognition | Procesamiento de IA/ML |
| Amazon Textract | Procesamiento de IA/ML |
| Amazon Comprehend | Procesamiento de IA/ML |
| Amazon Bedrock | Procesamiento de IA/ML |
| SNS | Notificación de alertas |
| Secrets Manager | Gestión de las credenciales de la API REST de ONTAP |
| CloudWatch + X-Ray | Observabilidad |
