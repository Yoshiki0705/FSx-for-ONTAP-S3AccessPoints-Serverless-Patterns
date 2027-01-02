# UC19: 廣告與行銷 / 創意素材管理 — 素材編目與品牌合規檢查

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | 繁體中文 | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["創意素材<br/>.jpeg/.png/.tiff（影像）<br/>.mp4/.mov（影片）<br/>.psd（設計檔案）"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 內執行<br/>• 偵測媒體檔案<br/>• 格式 + 大小篩選（上限 5 GB）<br/>• 產生 Manifest"]
        VA["2⃣ Visual Analyzer Lambda<br/>• 透過 S3 AP 取得素材<br/>• Rekognition DetectLabels（80% 信賴度閾值）<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• 每個素材最多產生 50 個標籤"]
        TC["3⃣ Text Compliance Lambda<br/>• Textract 文字擷取（us-east-1 跨區域）<br/>• 載入品牌術語指南 JSON<br/>• Bedrock InvokeModel — 品牌合規檢查<br/>• 結果：compliant / non-compliant + 相符術語清單"]
        RL["4⃣ Report Lambda<br/>• 產生素材目錄（JSON + CSV）<br/>• 標記審核違規（requires-review）<br/>• 傳送 CloudWatch EMF Metrics<br/>• SNS 通知"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>素材目錄（每個素材一筆記錄）"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>CSV 格式目錄"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>審核違規素材清單"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>處理錯誤記錄"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>（偵測到審核違規的警示）"]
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
| 項目 | 說明 |
|------|------|
| **來源** | FSx for ONTAP 磁碟區 |
| **檔案類型** | .jpeg / .png / .tiff（影像）、.mp4 / .mov（影片）、.psd（設計檔案） |
| **存取方式** | S3 Access Point（ListObjectsV2 + GetObject） |
| **篩選策略** | 媒體格式篩選 + 5 GB 大小上限 |

### Processing
| 步驟 | 服務 | 處理內容 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 偵測媒體檔案、格式和大小篩選、產生 Manifest |
| Visual Analyzer | Lambda + Rekognition | DetectLabels（80% 閾值）、DetectModerationLabels、DetectText、產生標籤（最多 50） |
| Text Compliance | Lambda + Textract + Bedrock | 擷取文字疊加內容、對照品牌術語指南、判定合規/不合規 |
| Report | Lambda | 產生素材目錄（JSON + CSV）、標記審核違規、SNS 通知 |

### Output
| 產出物 | 格式 | 說明 |
|--------------|---------|------|
| 素材目錄（JSON） | `reports/{execution-id}/asset-catalog.json` | 所有已處理素材的標籤、合規狀態、標籤 |
| 素材目錄（CSV） | `reports/{execution-id}/asset-catalog.csv` | CSV 格式目錄（用於 BI 工具整合） |
| 被標記的素材 | `reports/{execution-id}/flagged-assets.json` | 審核違規素材清單（violation_category, confidence, path） |
| 處理錯誤 | `errors/{execution-id}/{filename}.json` | 檔案路徑、錯誤類型、時間戳記 |
| SNS 通知 | Email | 偵測到審核違規的警示 |

---

## Key Design Decisions

1. **Visual Analyzer 與 Text Compliance 的平行處理** — 影像分析和文字合規檢查相互獨立。以 Step Functions 的 Map State 平行化以縮短處理時間
2. **Rekognition + Bedrock 的混合分析** — Rekognition 負責定量的標籤/審核判定，Bedrock 負責品牌指南合規的脈絡判斷
3. **Cross-Region Textract** — Textract 的部分功能僅在 us-east-1 可用，因此透過 shared/cross_region_client.py 讓跨區域呼叫透明化
4. **審核 80% 閾值** — 在減少誤判的同時，把漏掉問題內容的風險降到最低的平衡點
5. **JSON + CSV 雙格式輸出** — JSON 用於 API 整合，CSV 用於在 BI 工具 / Excel 中審閱
6. **5 GB 檔案大小上限** — 考量 S3 AP 的 PutObject 限制和 Lambda 記憶體的實用上限
7. **以輪詢為基礎** — S3 AP 沒有事件通知，因此透過 EventBridge Scheduler 每日執行

---

## AWS Services Used

| 服務 | 職責 |
|---------|------|
| FSx for ONTAP | 創意素材的儲存 |
| S3 Access Points | 對 ONTAP 磁碟區的無伺服器存取 |
| EventBridge Scheduler | 每日觸發（00:00 UTC） |
| Step Functions | 工作流程編排（平行 Map State） |
| Lambda | 運算（Discovery, Visual Analyzer, Text Compliance, Report） |
| Amazon Rekognition | 視覺分析（標籤、審核、文字偵測） |
| Amazon Textract | 文字疊加內容擷取（us-east-1 跨區域） |
| Amazon Bedrock | 品牌指南合規檢查推論（Claude / Nova） |
| SNS | 審核違規警示通知 |
| Secrets Manager | ONTAP REST API 憑證管理 |
| CloudWatch + X-Ray | 可觀測性（EMF Metrics、追蹤） |
