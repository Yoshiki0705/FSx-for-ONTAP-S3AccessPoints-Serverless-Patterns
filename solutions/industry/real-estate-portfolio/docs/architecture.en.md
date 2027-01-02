# UC26: Real Estate — Property Image Analysis / Contract Extraction Architecture

🌐 **Language / 言語**: [日本語](architecture.md) | English | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Business data<br/>Files on the FSx for ONTAP volume"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — every day at 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• Runs inside the VPC<br/>• File detection and classification<br/>• Manifest generation"]
        PROC["2⃣ Processing Lambda(s)<br/>• Calls AI/ML services<br/>• Data extraction and analysis<br/>• Rekognition, Textract, Comprehend, Bedrock"]
        RL["3⃣ Report Lambda<br/>• Report generation<br/>• Sends CloudWatch EMF Metrics<br/>• SNS notification"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>Analysis result report"]
        ERROUT["errors/{date}/{filename}.json<br/>Error record"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(alert notification)"]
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

1. **Error isolation** — a processing failure of one file does not block the processing of other files
2. **Exponential Backoff** — retries to AI/ML services are managed in one place in shared/retry_handler.py
3. **Polling-based** — an S3 AP has no event notifications, so it runs daily with EventBridge Scheduler
4. **Cross-Region support** — Textract is called in us-east-1
5. **Idempotency** — designed so that reprocessing the same file does not create duplicate records

---

## AWS Services Used

| Service | Role |
|---------|------|
| FSx for ONTAP | File storage |
| S3 Access Points | Serverless access to ONTAP volumes |
| EventBridge Scheduler | Daily trigger |
| Step Functions | Workflow orchestration |
| Lambda | Compute (Discovery, Property Analyzer, Contract Extractor, Report) |
| Amazon Rekognition | AI/ML processing |
| Amazon Textract | AI/ML processing |
| Amazon Comprehend | AI/ML processing |
| Amazon Bedrock | AI/ML processing |
| SNS | Alert notification |
| Secrets Manager | Managing the ONTAP REST API credentials |
| CloudWatch + X-Ray | Observability |
