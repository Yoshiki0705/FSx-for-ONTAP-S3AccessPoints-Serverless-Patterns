# UC22: 運輸與鐵路 — 設備巡檢影像分析 / 維護報告管理架構

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | 繁體中文 | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["鐵路基礎設施資料<br/>JPEG/PNG/TIFF（巡檢影像：軌道、橋梁、號誌設備）<br/>PDF/Excel（維護報告）<br/>依巡檢路線和日期整理"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 內執行<br/>• 偵測巡檢影像（依路線和日期）<br/>• 偵測維護報告（PDF/Excel）<br/>• 產生 Manifest（金鑰、大小、最後更新）"]
        DD["2⃣ Deterioration Detector Lambda<br/>• Rekognition DetectLabels<br/>  - 標準閾值：80%<br/>  - ⚠ 安全關鍵閾值：60%<br/>（橋梁、號誌、鋼軌接頭）<br/>• 偵測劣化指標（裂縫、鏽蝕、位移）<br/>• Bedrock 嚴重程度分類<br/>（critical/major/minor/observation）<br/>• < 90% → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Maintenance Extractor Lambda<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• 擷取維修歷程<br/>（安裝日期、最後維修日期、零件使用年限、更換計畫）<br/>• Comprehend 實體擷取"]
        RL["4⃣ Report Lambda<br/>• 12 個月劣化趨勢分析<br/>• 維護優先順序排序<br/>（依嚴重程度等級 × 零件使用年限）<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>12 個月劣化趨勢"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>維護優先順序排序"]
        REVIEW["reports/{date}/human-review-queue.json<br/>等待人工複核的佇列"]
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

### 雙閾值架構

```mermaid
graph TD
    IMG[巡檢影像] --> CAT{判定基礎設施類別}
    CAT -->|標準| STD[Rekognition ≥ 80%]
    CAT -->|安全關鍵<br/>橋梁/號誌/鋼軌接頭| SAFE[Rekognition ≥ 60%]
    STD --> CLASS[Bedrock 嚴重程度分類]
    SAFE --> CLASS
    CLASS --> CONF{信賴度 < 90%?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[自動記錄]
```

### 低解析度影像處理

- 解析度 < 1024×768 像素：標記 `requires-reinspection`
- 記錄品質指標：實際解析度、檔案大小、分析所需的最低解析度

---

## Key Design Decisions

1. **雙閾值** — 以安全關鍵基礎設施（60%）與標準基礎設施（80%）區分偵測靈敏度
2. **強制人工複核** — 低於 90% 的偵測全部由工程師複核。把偽陰性風險降到最低
3. **12 個月趨勢分析** — 透過視覺化隨時間變化的劣化模式，支援預防性維護計畫
4. **嚴重程度 × 零件使用年限** — 優先順序排序的雙軸評估
5. **Cross-Region Textract** — 為準確解析維護報告而使用 us-east-1
6. **錯誤隔離** — 單張影像處理失敗不會使整個批次停止

---

## AWS Services Used

| 服務 | 職責 |
|---------|------|
| FSx for ONTAP | 巡檢影像和維護報告的儲存 |
| S3 Access Points | 對 ONTAP 磁碟區的無伺服器存取 |
| Amazon Rekognition | 劣化指標偵測（雙閾值） |
| Amazon Bedrock | 嚴重程度分類（4 級） |
| Amazon Textract | 維護報告解析（Cross-Region us-east-1） |
| Amazon Comprehend | 實體擷取 |
| Step Functions | 工作流程編排 |
| EventBridge Scheduler | 每日觸發 |
| SNS | Critical 警示通知 |
| CloudWatch + X-Ray | 可觀測性 |
