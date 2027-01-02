# UC20: Travel & Hospitality — Reservation Document Processing / Facility Inspection Image Analysis Architecture

🌐 **Language / 言語**: [日本語](architecture.md) | English | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Travel and hospitality data<br/>.pdf/.jpg/.png/.tiff (reservation documents / facility inspection images)<br/>Booking confirmations, cancellation notices, guest correspondence<br/>Facility inspection photos (guest rooms, common areas, exterior)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — every day at 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• Runs inside the VPC<br/>• Detects reservation documents / facility inspection images<br/>• Applies path pattern filters<br/>• Manifest generation"]
        RE["2⃣ Reservation Extractor Lambda<br/>• Fetches documents through the S3 AP<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Language detection → Textract hint setting<br/>• Comprehend entity extraction<br/>(guest name, dates, room type, amount)"]
        FI["3⃣ Facility Inspector Lambda<br/>• Fetches images through the S3 AP<br/>• Rekognition DetectLabels<br/>(damage detection, cleanliness scoring 0–100)<br/>• Bedrock InvokeModel<br/>(maintenance recommendation generation)"]
        RL["4⃣ Report Lambda<br/>• Generates the facility condition trend report<br/>• Generates the reservation processing summary<br/>• JSON + human-readable output<br/>• Sends CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>Reservation processing summary"]
        FACOUT["reports/{date}/facility-condition.json<br/>Facility condition analysis result"]
        TRDOUT["reports/{date}/facility-trend.json<br/>Facility condition trend report"]
        ERROUT["errors/{date}/{filename}.json<br/>Extraction error record"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(critical facility damage alert)"]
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
| Item | Description |
|------|------|
| **Source** | FSx for ONTAP volume |
| **File types** | PDF, scanned images (reservation documents), JPEG/PNG/TIFF (facility inspection images) |
| **Access method** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Read strategy** | Path pattern + extension filter |

### Processing
| Step | Service | Processing |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Detects reservation documents and facility inspection images, generates the Manifest |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | Structured extraction of reservation data (multilingual) |
| Facility Inspector | Lambda + Rekognition + Bedrock | Facility condition analysis + maintenance recommendations |
| Report | Lambda | Trend report + summary generation |

### Output
| Artifact | Format | Description |
|--------------|---------|------|
| Reservation processing summary | `reports/{date}/reservation-summary.json` | Guest name, dates, room type, amount |
| Facility condition analysis | `reports/{date}/facility-condition.json` | Damage detection results, cleanliness score (0–100) |
| Facility condition trend | `reports/{date}/facility-trend.json` | Change over time, maintenance recommendations |
| Extraction errors | `errors/{date}/{filename}.json` | File path, error category, details |

---

## Key Design Decisions

1. **Parallel processing of reservation documents and facility images** — the Reservation Extractor and the Facility Inspector run independently, parallelized with a Map State
2. **Cross-Region Textract** — some Textract features are limited in ap-northeast-1, so us-east-1 is used
3. **Automatic multilingual detection** — Comprehend detects the document language, and the Textract hint and the appropriate Comprehend model are selected automatically
4. **Cleanliness scoring** — Bedrock interprets the Rekognition labels and converts them into a numeric score from 0 to 100
5. **Error isolation** — a document extraction failure is recorded individually and does not stop the whole batch
6. **Polling-based** — an S3 AP has no event notifications, so it runs daily with EventBridge Scheduler

---

## AWS Services Used

| Service | Role |
|---------|------|
| FSx for ONTAP | Storage for reservation documents and inspection images |
| S3 Access Points | Serverless access to ONTAP volumes |
| EventBridge Scheduler | Daily trigger |
| Step Functions | Workflow orchestration |
| Lambda | Compute (Discovery, Reservation Extractor, Facility Inspector, Report) |
| Amazon Textract | Document analysis and text extraction (Cross-Region us-east-1) |
| Amazon Comprehend | Entity extraction and language detection |
| Amazon Rekognition | Facility condition image analysis |
| Amazon Bedrock | Maintenance recommendation generation |
| SNS | Critical damage alert notification |
| Secrets Manager | Managing the ONTAP REST API credentials |
| CloudWatch + X-Ray | Observability |
