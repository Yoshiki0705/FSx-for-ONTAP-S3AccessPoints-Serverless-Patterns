# UC18: 通訊 / 網路分析 — CDR/網路日誌異常偵測與合規報告

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | 繁體中文 | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["通訊資料<br/>.csv/.asn1/.parquet（CDR 檔案）<br/>syslog / SNMP trap（網路設備日誌）"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 內執行<br/>• 偵測 CDR/syslog 檔案<br/>• 套用後綴篩選<br/>• 產生 Manifest"]
        CA["2⃣ CDR Analyzer Lambda<br/>• 透過 S3 AP 取得 CDR<br/>• 擷取通話中繼資料<br/>（主叫 ID、被叫 ID、通話時長、時間戳記、基地台 ID）<br/>• Athena 流量統計查詢<br/>（各時段通話量、平均通話時長、尖峰同時連線數）"]
        LA["3⃣ Log Analyzer Lambda<br/>• Syslog RFC 5424 剖析<br/>• SNMP trap 分析<br/>• 設備故障偵測<br/>（link-down、硬體錯誤、程序當機）<br/>• 容量閾值超限偵測（預設 80%）"]
        AD["4⃣ Anomaly Detector Lambda<br/>• Bedrock InvokeModel<br/>• 與 7 天滾動基準線比較<br/>• 標記超過 3σ 的異常<br/>• 異常評分"]
        RL["5⃣ Report Lambda<br/>• 產生每日網路健康摘要<br/>• 產生異常警示報告<br/>• S3 輸出（reports/daily/{YYYY-MM-DD}/）<br/>• SNS 通知<br/>• 傳送 CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>CDR 流量統計"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>設備故障分析結果"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>異常偵測結果"]
        ERROUT["errors/cdr/{filename}.json<br/>CDR 剖析錯誤記錄"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>（嚴重異常與設備故障警示）"]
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
| 項目 | 說明 |
|------|------|
| **來源** | FSx for ONTAP 磁碟區 |
| **檔案類型** | .csv / .asn1 / .parquet（CDR）、syslog 文字（網路設備日誌） |
| **存取方式** | S3 Access Point（ListObjectsV2 + GetObject） |
| **讀取策略** | 後綴篩選（最多 20 個模式，預設：`.csv,.asn1,.parquet`） |

### Processing
| 步驟 | 服務 | 處理內容 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 偵測 CDR/syslog 檔案、產生 Manifest |
| CDR Analyzer | Lambda + Athena | CDR 剖析、通話中繼資料擷取、流量統計彙總 |
| Log Analyzer | Lambda | Syslog RFC 5424 剖析、SNMP 分析、設備故障偵測 |
| Anomaly Detector | Lambda + Bedrock | 7 天基準線比較、3σ 異常偵測 |
| Report | Lambda | 產生每日報告、SNS 警示 |

### Output
| 產出物 | 格式 | 說明 |
|--------------|---------|------|
| CDR 流量統計 | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | 各時段通話量、平均通話時長、尖峰同時連線數 |
| 設備故障分析 | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | 故障事件清單（類型、設備 ID、時間戳記） |
| 異常偵測結果 | `reports/daily/{YYYY-MM-DD}/anomalies.json` | 異常指標清單（評分、閾值、建議處理） |
| 網路健康報告 | `reports/daily/{YYYY-MM-DD}/network-health.json` | 每日摘要（成功數、錯誤數、嚴重程度分布） |
| CDR 剖析錯誤 | `errors/cdr/{filename}.json` | 檔案路徑、錯誤類別、錯誤詳情 |
| SNS 通知 | Email | 嚴重異常與設備故障警示 |

---

## Key Design Decisions

1. **CDR 與 syslog 的平行處理** — CDR 分析和日誌分析可以獨立執行。以 Step Functions 的 Map State 平行化以提升輸送量
2. **以 Athena 做大規模 CDR 彙總** — 以無伺服器 SQL 有效率地彙總大量 CDR 記錄，無需在 Lambda 內做記憶體內處理
3. **7 天滾動基準線** — 考量星期特性的統計異常偵測。區分短期尖峰和真正的異常
4. **以 3σ 閾值標記異常** — 只偵測統計上顯著的異常。把誤判降到最低，減輕維運人員負擔
5. **錯誤隔離** — CDR 剖析失敗記錄到 `errors/cdr/`，不會使整個批次停止
6. **以輪詢為基礎** — S3 AP 沒有事件通知，因此透過 EventBridge Scheduler 每日執行

---

## AWS Services Used

| 服務 | 職責 |
|---------|------|
| FSx for ONTAP | CDR/網路日誌的儲存 |
| S3 Access Points | 對 ONTAP 磁碟區的無伺服器存取 |
| EventBridge Scheduler | 每日觸發（00:00 UTC） |
| Step Functions | 工作流程編排（平行 Map State） |
| Lambda | 運算（Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report） |
| Amazon Athena | CDR 流量統計 SQL 查詢 |
| Amazon Bedrock | 異常偵測推論（Claude / Nova） |
| SNS | 嚴重異常與設備故障警示通知 |
| Secrets Manager | ONTAP REST API 憑證管理 |
| CloudWatch + X-Ray | 可觀測性（EMF Metrics、追蹤） |
