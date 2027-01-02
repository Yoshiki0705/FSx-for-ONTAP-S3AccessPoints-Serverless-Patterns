# UC20: 旅遊與飯店 — 訂房文件處理 / 設施巡檢影像分析架構

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | 繁體中文 | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["旅遊與飯店資料<br/>.pdf/.jpg/.png/.tiff（訂房文件 / 設施巡檢影像）<br/>訂房確認書、取消通知、旅客往來文件<br/>設施巡檢照片（客房、公共區域、外觀）"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 內執行<br/>• 偵測訂房文件 / 設施巡檢影像<br/>• 套用路徑模式篩選<br/>• 產生 Manifest"]
        RE["2⃣ Reservation Extractor Lambda<br/>• 透過 S3 AP 取得文件<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• 語言偵測 → 設定 Textract 提示<br/>• Comprehend 實體擷取<br/>（旅客姓名、日期、房型、金額）"]
        FI["3⃣ Facility Inspector Lambda<br/>• 透過 S3 AP 取得影像<br/>• Rekognition DetectLabels<br/>（損壞偵測、清潔度評分 0–100）<br/>• Bedrock InvokeModel<br/>（產生維護建議）"]
        RL["4⃣ Report Lambda<br/>• 產生設施狀態趨勢報告<br/>• 產生訂房處理摘要<br/>• 輸出 JSON + 人類可讀格式<br/>• 傳送 CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>訂房處理摘要"]
        FACOUT["reports/{date}/facility-condition.json<br/>設施狀態分析結果"]
        TRDOUT["reports/{date}/facility-trend.json<br/>設施狀態趨勢報告"]
        ERROUT["errors/{date}/{filename}.json<br/>擷取錯誤記錄"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>（嚴重設施損壞警示）"]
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
| 項目 | 說明 |
|------|------|
| **來源** | FSx for ONTAP 磁碟區 |
| **檔案類型** | PDF、掃描影像（訂房文件）、JPEG/PNG/TIFF（設施巡檢影像） |
| **存取方式** | S3 Access Point（ListObjectsV2 + GetObject） |
| **讀取策略** | 路徑模式 + 副檔名篩選 |

### Processing
| 步驟 | 服務 | 處理內容 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 偵測訂房文件和設施巡檢影像，產生 Manifest |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | 訂房資料結構化擷取（支援多語言） |
| Facility Inspector | Lambda + Rekognition + Bedrock | 設施狀態分析 + 維護建議 |
| Report | Lambda | 趨勢報告 + 摘要產生 |

### Output
| 產出物 | 格式 | 說明 |
|--------------|---------|------|
| 訂房處理摘要 | `reports/{date}/reservation-summary.json` | 旅客姓名、日期、房型、金額 |
| 設施狀態分析 | `reports/{date}/facility-condition.json` | 損壞偵測結果、清潔度評分（0–100） |
| 設施狀態趨勢 | `reports/{date}/facility-trend.json` | 隨時間變化的分析、維護建議 |
| 擷取錯誤 | `errors/{date}/{filename}.json` | 檔案路徑、錯誤類別、詳情 |

---

## Key Design Decisions

1. **訂房文件與設施影像的平行處理** — Reservation Extractor 和 Facility Inspector 獨立執行。以 Map State 平行化
2. **Cross-Region Textract** — 在 ap-northeast-1 中 Textract 的部分功能受限，因此使用 us-east-1
3. **多語言自動偵測** — 以 Comprehend 偵測文件語言，自動選擇 Textract 提示 + 合適的 Comprehend 模型
4. **清潔度評分** — 以 Bedrock 解讀 Rekognition 標籤，轉換為 0–100 的數值評分
5. **錯誤隔離** — 文件擷取失敗單獨記錄，不會使整個批次停止
6. **以輪詢為基礎** — S3 AP 沒有事件通知，因此透過 EventBridge Scheduler 每日執行

---

## AWS Services Used

| 服務 | 職責 |
|---------|------|
| FSx for ONTAP | 訂房文件和巡檢影像的儲存 |
| S3 Access Points | 對 ONTAP 磁碟區的無伺服器存取 |
| EventBridge Scheduler | 每日觸發 |
| Step Functions | 工作流程編排 |
| Lambda | 運算（Discovery, Reservation Extractor, Facility Inspector, Report） |
| Amazon Textract | 文件解析與文字擷取（Cross-Region us-east-1） |
| Amazon Comprehend | 實體擷取與語言偵測 |
| Amazon Rekognition | 設施狀態影像分析 |
| Amazon Bedrock | 產生維護建議 |
| SNS | 嚴重損壞警示通知 |
| Secrets Manager | ONTAP REST API 憑證管理 |
| CloudWatch + X-Ray | 可觀測性 |
