# UC26: Immobilien — Analyse von Objektbildern / Vertragsextraktion — Architektur

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | Deutsch | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Geschäftsdaten<br/>Dateien auf dem FSx-for-ONTAP-Volume"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — täglich um 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery-Lambda<br/>• Läuft im VPC<br/>• Dateierkennung und -klassifizierung<br/>• Manifest-Erzeugung"]
        PROC["2⃣ Processing-Lambda(s)<br/>• Aufruf von KI/ML-Diensten<br/>• Datenextraktion und -analyse<br/>• Rekognition, Textract, Comprehend, Bedrock"]
        RL["3⃣ Report-Lambda<br/>• Berichtserstellung<br/>• Senden von CloudWatch EMF Metrics<br/>• SNS-Benachrichtigung"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>Bericht mit den Analyseergebnissen"]
        ERROUT["errors/{date}/{filename}.json<br/>Fehlerprotokoll"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(Warnbenachrichtigung)"]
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

1. **Fehlerisolierung** — der Verarbeitungsfehler einer Datei behindert die Verarbeitung anderer Dateien nicht
2. **Exponential Backoff** — Wiederholungen gegenüber KI/ML-Diensten werden einheitlich in shared/retry_handler.py verwaltet
3. **Polling-basiert** — ein S3 AP bietet keine Ereignisbenachrichtigungen, daher läuft die Verarbeitung täglich über EventBridge Scheduler
4. **Cross-Region-Unterstützung** — Textract wird in us-east-1 aufgerufen
5. **Idempotency** — so entworfen, dass die erneute Verarbeitung derselben Datei keine doppelten Datensätze erzeugt

---

## AWS Services Used

| Dienst | Rolle |
|---------|------|
| FSx for ONTAP | Dateispeicher |
| S3 Access Points | Serverloser Zugriff auf ONTAP-Volumes |
| EventBridge Scheduler | Täglicher Auslöser |
| Step Functions | Workflow-Orchestrierung |
| Lambda | Compute (Discovery, Property Analyzer, Contract Extractor, Report) |
| Amazon Rekognition | KI/ML-Verarbeitung |
| Amazon Textract | KI/ML-Verarbeitung |
| Amazon Comprehend | KI/ML-Verarbeitung |
| Amazon Bedrock | KI/ML-Verarbeitung |
| SNS | Warnbenachrichtigung |
| Secrets Manager | Verwaltung der Zugangsdaten für die ONTAP-REST-API |
| CloudWatch + X-Ray | Observability |
