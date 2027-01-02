# UC26: 不動產 — 物件影像分析 / 合約擷取架構

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | 繁體中文 | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["業務資料<br/>FSx for ONTAP 磁碟區上的檔案"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 內執行<br/>• 檔案偵測與分類<br/>• 產生 Manifest"]
        PROC["2⃣ Processing Lambda(s)<br/>• 呼叫 AI/ML 服務<br/>• 資料擷取與分析<br/>• Rekognition, Textract, Comprehend, Bedrock"]
        RL["3⃣ Report Lambda<br/>• 產生報告<br/>• 傳送 CloudWatch EMF Metrics<br/>• SNS 通知"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>分析結果報告"]
        ERROUT["errors/{date}/{filename}.json<br/>錯誤記錄"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>（警示通知）"]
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

1. **錯誤隔離** — 單一檔案處理失敗不會阻礙其他檔案的處理
2. **Exponential Backoff** — 對 AI/ML 服務的重試統一由 shared/retry_handler.py 管理
3. **以輪詢為基礎** — S3 AP 沒有事件通知，因此透過 EventBridge Scheduler 每日執行
4. **Cross-Region 支援** — Textract 在 us-east-1 呼叫
5. **Idempotency** — 設計為重複處理同一檔案時不會產生重複記錄

---

## AWS Services Used

| 服務 | 職責 |
|---------|------|
| FSx for ONTAP | 檔案儲存 |
| S3 Access Points | 對 ONTAP 磁碟區的無伺服器存取 |
| EventBridge Scheduler | 每日觸發 |
| Step Functions | 工作流程編排 |
| Lambda | 運算（Discovery, Property Analyzer, Contract Extractor, Report） |
| Amazon Rekognition | AI/ML 處理 |
| Amazon Textract | AI/ML 處理 |
| Amazon Comprehend | AI/ML 處理 |
| Amazon Bedrock | AI/ML 處理 |
| SNS | 警示通知 |
| Secrets Manager | ONTAP REST API 憑證管理 |
| CloudWatch + X-Ray | 可觀測性 |
