# UC18: Telecom / Network Analytics — CDR / Network Log Anomaly Detection and Compliance Report

🌐 **Language / 言語**: [日本語](architecture.md) | English | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Telecom data<br/>.csv/.asn1/.parquet (CDR files)<br/>syslog / SNMP traps (network device logs)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — every day at 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• Runs inside the VPC<br/>• Detects CDR/syslog files<br/>• Applies suffix filters<br/>• Manifest generation"]
        CA["2⃣ CDR Analyzer Lambda<br/>• Fetches CDRs through the S3 AP<br/>• Extracts call metadata<br/>(caller ID, callee ID, call duration, timestamp, cell tower ID)<br/>• Athena traffic statistics queries<br/>(call volume by time of day, average call duration, peak concurrent connections)"]
        LA["3⃣ Log Analyzer Lambda<br/>• Syslog RFC 5424 parsing<br/>• SNMP trap analysis<br/>• Equipment failure detection<br/>(link-down, hardware errors, process crashes)<br/>• Capacity threshold exceedance detection (default 80%)"]
        AD["4⃣ Anomaly Detector Lambda<br/>• Bedrock InvokeModel<br/>• Comparison with a 7-day rolling baseline<br/>• Flags anomalies beyond 3σ<br/>• Anomaly scoring"]
        RL["5⃣ Report Lambda<br/>• Generates the daily network health summary<br/>• Generates the anomaly alert report<br/>• S3 output (reports/daily/{YYYY-MM-DD}/)<br/>• SNS notification<br/>• Sends CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>CDR traffic statistics"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>Equipment failure analysis result"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>Anomaly detection result"]
        ERROUT["errors/cdr/{filename}.json<br/>CDR parse error record"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>(critical anomaly and equipment failure alert)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> CA
    DISC --> LA
    CA --> AD
    LA --> AD
    AD --> RL
    CA --> CDROUT
    LA --> LOGOUT
    AD --> ANOMOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Item | Description |
|------|------|
| **Source** | FSx for ONTAP volume |
| **File types** | .csv / .asn1 / .parquet (CDR), syslog text (network device logs) |
| **Access method** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Read strategy** | Suffix filter (up to 20 patterns, default: `.csv,.asn1,.parquet`) |

### Processing
| Step | Service | Processing |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Detects CDR/syslog files, Manifest generation |
| CDR Analyzer | Lambda + Athena | CDR parsing, call metadata extraction, traffic statistics aggregation |
| Log Analyzer | Lambda | Syslog RFC 5424 parsing, SNMP analysis, equipment failure detection |
| Anomaly Detector | Lambda + Bedrock | 7-day baseline comparison, 3σ anomaly detection |
| Report | Lambda | Daily report generation, SNS alert |

### Output
| Artifact | Format | Description |
|--------------|---------|------|
| CDR traffic statistics | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | Call volume by time of day, average call duration, peak concurrent connections |
| Equipment failure analysis | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | List of failure events (type, device ID, timestamp) |
| Anomaly detection result | `reports/daily/{YYYY-MM-DD}/anomalies.json` | List of anomalous metrics (score, threshold, recommended action) |
| Network health report | `reports/daily/{YYYY-MM-DD}/network-health.json` | Daily summary (success count, error count, severity distribution) |
| CDR parse errors | `errors/cdr/{filename}.json` | File path, error category, error details |
| SNS notification | Email | Critical anomaly and equipment failure alert |

---

## Key Design Decisions

1. **Parallel processing of CDR and syslog** — CDR analysis and log analysis can run independently. They are parallelized with a Step Functions Map State to raise throughput
2. **Large-scale CDR aggregation with Athena** — aggregates a large number of CDR records efficiently with serverless SQL, so in-memory processing inside Lambda is not needed
3. **7-day rolling baseline** — statistical anomaly detection that takes day-of-week characteristics into account. Distinguishes short-term spikes from true anomalies
4. **Anomaly flag with a 3σ threshold** — detects only statistically significant anomalies. Minimizes false detections and reduces the load on operators
5. **Error isolation** — CDR parse failures are recorded in `errors/cdr/` and do not stop the whole batch
6. **Polling-based** — an S3 AP has no event notifications, so it runs daily with EventBridge Scheduler

---

## AWS Services Used

| Service | Role |
|---------|------|
| FSx for ONTAP | Storage for CDRs and network logs |
| S3 Access Points | Serverless access to ONTAP volumes |
| EventBridge Scheduler | Daily trigger (00:00 UTC) |
| Step Functions | Workflow orchestration (parallel Map State) |
| Lambda | Compute (Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report) |
| Amazon Athena | SQL queries for CDR traffic statistics |
| Amazon Bedrock | Anomaly detection inference (Claude / Nova) |
| SNS | Critical anomaly and equipment failure alert notification |
| Secrets Manager | Managing the ONTAP REST API credentials |
| CloudWatch + X-Ray | Observability (EMF Metrics, tracing) |
