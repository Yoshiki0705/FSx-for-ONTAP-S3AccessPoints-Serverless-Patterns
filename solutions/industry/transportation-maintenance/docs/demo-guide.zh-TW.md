# 運輸與鐵路 — 設備巡檢影像分析 / 維護報告管理 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | 繁體中文 | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

本示範展示如何從鐵路設備的巡檢影像中自動偵測劣化指標，以及針對安全關鍵基礎設施的低閾值偵測和人工複核標記機制。還介紹依據 12 個月劣化趨勢的維護優先順序自動排序。

**示範的核心訊息**：AI 從巡檢影像中偵測劣化並分類嚴重程度。對安全關鍵基礎設施，採用低閾值 + 必須人工複核，把漏檢風險降到最低。

**預計時間**：3～5 分鐘

---

## Target Audience & Persona

| 項目 | 詳情 |
|------|------|
| **職位** | 鐵路公司線路維護部門長 / 運輸業者設備管理負責人 |
| **日常工作** | 車輛和線路的定期巡檢、維護報告管理、故障處理 |
| **挑戰** | 目視檢查巡檢影像耗時，維護報告的彙整靠人工 |
| **期望成果** | 巡檢影像的自動異常偵測和維護報告的結構化 |

---

## 逐步部署與驗證步驟

### Step 1: 確認前提條件

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: 複製儲存庫並切換目錄

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3: 放置測試用範例資料

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # 一般軌道（標準閾值 80%）
    bridge-span-01.jpg           # 橋梁（安全關鍵閾值 60%）
    signal-unit-01.png           # 號誌設備（安全關鍵閾值 60%）
    rail-joint-01.tiff           # 鋼軌接頭（安全關鍵閾值 60%）
/maintenance-reports/
  2026/06/report-route-A.pdf     # 維護報告（PDF）
  2026/06/lifecycle-data.xlsx    # 生命週期資料（Excel）
```


**NFS 掛載和檔案放置範例：**

```bash
# FSx for ONTAP NFS 掛載
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# 放置範例資料
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM 建置與部署

```bash
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build
sam deploy \
  --stack-name fsxn-transport-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 執行工作流程並確認結果

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## 驗證檢查清單

| 檢查項目 | 預期結果 |
|------------|--------------|
| 影像偵測 | 依路線和日期偵測到影像 |
| 標準閾值偵測 | 一般軌道影像以 80% 閾值偵測 |
| 安全關鍵閾值偵測 | 橋梁/號誌/鋼軌接頭以 60% 閾值偵測 |
| 人工複核標記 | < 90% 的偵測帶有 `human_review_required: true` |
| 嚴重程度分類 | critical/major/minor/observation 四級 |
| 低解析度標記 | < 1024×768 的影像帶有 `requires-reinspection` |
| 維護報告擷取 | 維修歷程和生命週期資料被結構化 |
| 優先順序排序 | 依嚴重程度 × 零件使用年限排序的排名 |

---

## 疑難排解

| 症狀 | 原因 | 解決方法 |
|------|------|--------|
| Discovery 逾時 | S3 AP 存取失敗 | 確認 NetworkOrigin 設定 |
| 沒有 Rekognition 結果 | 影像品質不佳 | 確認解析度和對比度 |
| Textract 失敗 | Cross-Region 設定不完整 | 確認 us-east-1 連線設定 |
| `AccessDenied` | IAM ARN 格式錯誤 | 確認 accesspoint ARN 格式 |

> 部署或執行遇到問題時，請參閱通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常見的部署錯誤，還依症狀整理了「執行成功但結果為空」一類的症狀。

---

## 清理

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
```

---

*本文件是用於技術簡報示範影片製作的指南。*
## 已驗證的 UI/UX 截圖

### 驗證狀態

- ⏳ **E2E 驗證**：尚未進行（計畫部署並執行）
- 📸 **UI/UX 截圖**：尚未進行（驗證後拍攝）

### 建議截圖清單

計畫在驗證時拍攝以下畫面：

- Step Functions 工作流程執行成功畫面
- S3 輸出儲存貯體的目錄結構
- AI/ML 處理結果的 JSON 預覽
- SNS 通知郵件
- CloudWatch 指標儀表板

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## 截圖指南

### 事前準備

```bash
# 建立 Lambda 套件
cd solutions/industry/transportation-maintenance
# 前提：需要 AWS SAM CLI。sam build 會自動封裝程式碼和共用層。
sam build

# 部署
sam deploy --guided
```

### 截圖步驟

1. **放置範例資料**：透過 S3 AP 上傳測試檔案
2. **執行工作流程**：手動執行 Step Functions
3. **截圖**：
   - Step Functions 執行圖（SUCCEEDED 狀態）
   - S3 輸出儲存貯體總覽
   - AI 處理結果 JSON 預覽
   - SNS 通知郵件（確認收到）
4. **遮蔽處理**：用 `python3 scripts/mask_uc_demos.py <stack-name>` 自動遮蔽

### 遮蔽對象

- AWS 帳戶 ID（12 位數）
- 資源 ID（vpc-xxx、subnet-xxx 等）
- IP 位址
- 電子郵件地址
- 瀏覽器中顯示的使用者名稱

> 詳情請參閱 [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md)。

