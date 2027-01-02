# UC19: Advertising & Marketing / Creative Asset Management — Asset Cataloging and Brand Compliance Check

🌐 **Language / 言語**: [日本語](architecture.md) | English | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Creative assets<br/>.jpeg/.png/.tiff (images)<br/>.mp4/.mov (videos)<br/>.psd (design files)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — every day at 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• Runs inside the VPC<br/>• Detects media files<br/>• Format + size filter (5 GB limit)<br/>• Manifest generation"]
        VA["2⃣ Visual Analyzer Lambda<br/>• Fetches assets through the S3 AP<br/>• Rekognition DetectLabels (80% confidence threshold)<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• Generates up to 50 tags per asset"]
        TC["3⃣ Text Compliance Lambda<br/>• Textract text extraction (us-east-1 cross-region)<br/>• Loads the brand terminology guideline JSON<br/>• Bedrock InvokeModel — brand compliance check<br/>• Result: compliant / non-compliant + list of matched terms"]
        RL["4⃣ Report Lambda<br/>• Generates the asset catalog (JSON + CSV)<br/>• Flags moderation violations (requires-review)<br/>• Sends CloudWatch EMF Metrics<br/>• SNS notification"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>Asset catalog (one record per asset)"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>Catalog in CSV format"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>List of assets with moderation violations"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>Processing error record"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(moderation violation alert)"]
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
| Item | Description |
|------|------|
| **Source** | FSx for ONTAP volume |
| **File types** | .jpeg / .png / .tiff (images), .mp4 / .mov (videos), .psd (design files) |
| **Access method** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Filter strategy** | Media format filter + 5 GB size limit |

### Processing
| Step | Service | Processing |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Detects media files, format and size filters, Manifest generation |
| Visual Analyzer | Lambda + Rekognition | DetectLabels (80% threshold), DetectModerationLabels, DetectText, tag generation (up to 50) |
| Text Compliance | Lambda + Textract + Bedrock | Extracts text overlays, matches against the brand terminology guidelines, judges compliant / non-compliant |
| Report | Lambda | Generates the asset catalog (JSON + CSV), flags moderation violations, SNS notification |

### Output
| Artifact | Format | Description |
|--------------|---------|------|
| Asset catalog (JSON) | `reports/{execution-id}/asset-catalog.json` | Labels, compliance status and tags of all processed assets |
| Asset catalog (CSV) | `reports/{execution-id}/asset-catalog.csv` | Catalog in CSV format (for BI tool integration) |
| Flagged assets | `reports/{execution-id}/flagged-assets.json` | List of assets with moderation violations (violation_category, confidence, path) |
| Processing errors | `errors/{execution-id}/{filename}.json` | File path, error type, timestamp |
| SNS notification | Email | Moderation violation alert |

---

## Key Design Decisions

1. **Parallel processing of Visual Analyzer and Text Compliance** — image analysis and the text compliance check are independent. They are parallelized with a Step Functions Map State to shorten processing time
2. **Hybrid analysis with Rekognition + Bedrock** — Rekognition handles quantitative label and moderation judgments, and Bedrock handles the contextual judgment of brand guideline compliance
3. **Cross-Region Textract** — some Textract features are available only in us-east-1, so shared/cross_region_client.py makes the cross-region call transparent
4. **Moderation 80% threshold** — a balance point that reduces false positives while minimizing the risk of missing problem content
5. **JSON + CSV dual-format output** — JSON is for API integration, CSV is for review in BI tools / Excel
6. **5 GB file size limit** — a practical limit that takes into account the PutObject limit of the S3 AP and Lambda memory
7. **Polling-based** — an S3 AP has no event notifications, so it runs daily with EventBridge Scheduler

---

## AWS Services Used

| Service | Role |
|---------|------|
| FSx for ONTAP | Storage for creative assets |
| S3 Access Points | Serverless access to ONTAP volumes |
| EventBridge Scheduler | Daily trigger (00:00 UTC) |
| Step Functions | Workflow orchestration (parallel Map State) |
| Lambda | Compute (Discovery, Visual Analyzer, Text Compliance, Report) |
| Amazon Rekognition | Visual analysis (labels, moderation, text detection) |
| Amazon Textract | Text overlay extraction (us-east-1 cross-region) |
| Amazon Bedrock | Brand guideline compliance check inference (Claude / Nova) |
| SNS | Moderation violation alert notification |
| Secrets Manager | Managing the ONTAP REST API credentials |
| CloudWatch + X-Ray | Observability (EMF Metrics, tracing) |
