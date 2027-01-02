# UC22: Transportation & Rail — Equipment Inspection Image Analysis / Maintenance Report Management Architecture

🌐 **Language / 言語**: [日本語](architecture.md) | English | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Railway infrastructure data<br/>JPEG/PNG/TIFF (inspection images: track, bridges, signaling equipment)<br/>PDF/Excel (maintenance reports)<br/>Organized by inspection route and date"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• Runs inside the VPC<br/>• Detects inspection images (by route and date)<br/>• Detects maintenance reports (PDF/Excel)<br/>• Manifest generation (key, size, last modified)"]
        DD["2⃣ Deterioration Detector Lambda<br/>• Rekognition DetectLabels<br/>  - Standard threshold: 80%<br/>  - ⚠ Safety-critical threshold: 60%<br/>(bridges, signals, rail joints)<br/>• Detects deterioration indicators (cracks, rust, displacement)<br/>• Bedrock severity classification<br/>(critical/major/minor/observation)<br/>• < 90% → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Maintenance Extractor Lambda<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Extracts repair history<br/>(installation date, last repair date, component age, replacement schedule)<br/>• Comprehend entity extraction"]
        RL["4⃣ Report Lambda<br/>• 12-month deterioration trend analysis<br/>• Maintenance priority ranking<br/>(in order of severity level × component age)<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>12-month deterioration trend"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>Maintenance priority ranking"]
        REVIEW["reports/{date}/human-review-queue.json<br/>Queue awaiting human review"]
        ERR["errors/{date}/"]
    end

    DATA --> ALIAS --> DISC
    DISC --> DD
    DISC --> ME
    DD --> RL
    ME --> RL
    RL --> TREND
    RL --> PRIOR
    RL --> REVIEW
    RL --> ERR
```

---

## Safety-Critical Design

### Dual-Threshold Architecture

```mermaid
graph TD
    IMG[Inspection image] --> CAT{Determine infrastructure category}
    CAT -->|Standard| STD[Rekognition ≥ 80%]
    CAT -->|Safety-critical<br/>bridges/signals/rail joints| SAFE[Rekognition ≥ 60%]
    STD --> CLASS[Bedrock severity classification]
    SAFE --> CLASS
    CLASS --> CONF{Confidence < 90%?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[Automatic record]
```

### Handling Low-Resolution Images

- Resolution < 1024×768 pixels: marked `requires-reinspection`
- Quality metrics recorded: actual resolution, file size, minimum resolution required for analysis

---

## Key Design Decisions

1. **Dual threshold** — separates detection sensitivity for safety-critical infrastructure (60%) and standard infrastructure (80%)
2. **Mandatory human review** — every detection below 90% is reviewed by an engineer. Minimizes the risk of false negatives
3. **12-month trend analysis** — visualizes deterioration patterns over time to support preventive maintenance planning
4. **Severity × component age** — two-axis evaluation for the priority ranking
5. **Cross-Region Textract** — us-east-1 is used for accurate analysis of maintenance reports
6. **Error isolation** — a processing failure of an individual image does not stop the whole batch

---

## AWS Services Used

| Service | Role |
|---------|------|
| FSx for ONTAP | Storage for inspection images and maintenance reports |
| S3 Access Points | Serverless access to ONTAP volumes |
| Amazon Rekognition | Deterioration indicator detection (dual threshold) |
| Amazon Bedrock | Severity classification (4 levels) |
| Amazon Textract | Maintenance report analysis (Cross-Region us-east-1) |
| Amazon Comprehend | Entity extraction |
| Step Functions | Workflow orchestration |
| EventBridge Scheduler | Daily trigger |
| SNS | Critical alert notification |
| CloudWatch + X-Ray | Observability |
