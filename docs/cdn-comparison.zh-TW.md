# CDN / 邊緣傳遞整合比較 — 從 FSx for ONTAP S3 Access Points 傳遞

🌐 **Language / 言語**: [日本語](cdn-comparison.md) | [English](cdn-comparison.en.md) | [한국어](cdn-comparison.ko.md) | [简体中文](cdn-comparison.zh-CN.md) | 繁體中文 | [Français](cdn-comparison.fr.md) | [Deutsch](cdn-comparison.de.md) | [Español](cdn-comparison.es.md)

## 0. 範圍

整理從 FSx for ONTAP S3 Access Points（S3 AP）上的資料透過 CDN/邊緣網路傳遞時的**技術可行性**之參考資料。
本文件**不**進行供應商優劣比較、價格/效能比較或行銷主張。僅討論針對 FSx for ONTAP S3 AP 的限制，**哪些可實現、
哪些不可實現、哪些需驗證**。傳遞供應商選型由客戶結合本文件範圍之外的因素（合約·SLA·維運體系·區域需求等）判斷。

## 1. 決定傳遞設計的 S3 AP 限制

| 限制 | 內容 | 對傳遞的影響 |
|------|------|------------|
| 強制 Block Public Access（不可停用） | 預設啟用·不可變更 | 無驗證的公開來源不可用；需來源驗證 |
| 來源驗證為 SigV4（IAM） | 由 IAM / AP 政策評估 | CDN 回源請求須以 AWS SigV4 簽章 |
| 雙層授權（AWS + ONTAP） | 先 IAM 再 ONTAP 檔案身分（UNIX UID / Windows AD） | 傳遞對象限於 ONTAP 身分可讀範圍 |
| 支援 Presigned URL（2026-09 已更正） | 公開文件已支援 | 面向觀眾仍用 CDN 原生權杖：Presigned URL 直接指向存取點端點，會繞過 CDN |
| NetworkOrigin（Internet/VPC，不可變更） | CDN 從受管/外部網路存取 | CDN 整合需 **Internet origin** |
| 物件大小上限 50 GB | 單次 PUT 限制為 5 GB | 超過 5 GB 的寫回需多部分上傳 |

## 2. 整合機制（供應商中立）
將 S3 AP 連接到傳遞網路的方式，在技術上分為以下四類。

### M1：原生 SigV4 回源拉取（CDN 直接取得 S3 AP）
```
觀看者 → CDN Edge ──(SigV4 簽章)──> S3 AP (Internet origin) → FSx for ONTAP
```

- 適用於 CDN **內建**在快取未命中時以 AWS SigV4 對回源請求簽章之功能的情況。
- **可實現**：不需搬移資料，直接傳遞 FSx for ONTAP 上的成果物。
- **無法實現 / 需驗證**：S3 AP 與標準 S3 儲存貯體的**定址方式（`accesspoint alias` 主機名稱）不同**。
  各 CDN 的 SigV4 實作能否針對 AP alias 主機 + 區域 + `s3` 服務名稱的組合正確簽章，
  **需要實機驗證**（標準儲存貯體上的實績不能自動適用於 AP）。

### M2：透過邊緣運算進行 SigV4 簽章
```
觀看者 → CDN Edge（在 Worker/Compute 中進行 SigV4 簽章）→ S3 AP → FSx for ONTAP
```

- 當 CDN 沒有內建回源簽章時，在邊緣執行環境中自行實作 SigV4。
- **可實現**：即使 CDN 沒有原生回源簽章，也能實現等同於 M1 的效果，並完全掌控簽章邏輯。
- **無法實現 / 需驗證**：需要自行維護簽章實作、金鑰管理與快取鍵設計。
  如何將 AWS 憑證提供給邊緣（避免長期金鑰、使用短期憑證）是設計課題。

### M3：發佈到 CDN 原生的 S3 相容儲存（Push）
```
FSx for ONTAP ─(S3 AP 讀取)→ 處理 ─push→ CDN 端 S3 相容儲存 → CDN Edge → 觀看者
```

- 將 FSx for ONTAP 保留為主資料，**僅把已核准、已轉碼的成果物**寫出到 CDN 的物件儲存。
- **可實現**：**避開** S3 AP 的回源驗證問題。與 CDN 無關。主資料與傳遞層可以實體隔離。
- **無法實現 / 需驗證**：傳遞儲存是 FSx for ONTAP 的副本，需要設計同步延遲、一致性與雙重保管。
  不適合有即時性需求的傳遞。

### M4：透過自行管理的 SigV4 簽章代理形成通用 HTTP 來源
```
觀看者 → CDN Edge → 簽章代理（附加 SigV4）→ S3 AP → FSx for ONTAP
```

- 即使 CDN 既沒有 SigV4 回源簽章也沒有邊緣運算，只要把執行簽章的中間層（Lambda + Function URL / ALB 等）
  作為來源，也可以整合。
- **可實現**：幾乎所有 CDN 都能實現等同於 M1 的效果。
- **無法實現 / 需驗證**：中間層會成為單點故障與擴縮對象。代理需要自己的可用性設計。

> **適用於所有機制**：請勿將 S3 預先簽署 URL 交給觀看者。自 2026-09 的文件更正起它已受支援，
> 但該 URL 直接指向存取點，觀看者使用它會繞過 CDN、快取與邊緣授權。
> 觀看者驗證請使用各 CDN 原生的權杖 / 簽章 URL 機制實作。
> 此外，公開傳遞不經過 ONTAP NFS/SMB ACL，因此**傳遞對象僅限於已核准的成果物**（見第 4 節）。

---

## 2.5 效能與輸送量考量（儲存設計）
CDN 整合會影響 FSx for ONTAP 的共用輸送量設計。需要瞭解各傳遞機制的讀取負載特性。

| 考量點 | ORIGIN_PULL (M1/M2/M4) | PUBLISH_PUSH (M3) |
|--------|------------------------|-------------------|
| FSx for ONTAP 讀取負載 | 每次快取未命中時發生（持續） | 僅在首次複寫時發生（穩態為零） |
| 快取擊穿（cache stampede） | 同時的回源取得可能集中到 FSx for ONTAP | 由傳遞儲存吸收（與 FSx for ONTAP 無關） |
| 與業務 NFS/SMB 的頻寬競爭 | 有（S3 AP/NFS/SMB 共用輸送量） | 僅在首次複寫時 |
| 大型媒體的部分取得 | Range GET 有效（取決於 CDN→S3 AP 的 Range 支援） | 取決於傳遞儲存的 Range 傳遞 |

### 可實現內容 / 設計注意事項（基於事實）
- FSx for ONTAP 的佈建輸送量由 NFS/SMB/S3 AP 共用。ORIGIN_PULL 的回源取得與業務工作負載分享頻寬，
  因此需要**估算快取未命中率與同時連線數**。
- CDN 端的 **Origin Shield / 較高 TTL / 分層快取** 可以減少回源取得次數（各 CDN 的功能）。
- 可以選擇使用 **FlexCache**，將傳遞讀取用的快取磁碟區與業務磁碟區分離
  （ONTAP 原生，詳見 FlexCache 模式集）。這是依需求與成本所做的設計判斷。
- PUBLISH_PUSH 在首次複寫之後的穩態傳遞中不產生 FSx for ONTAP 讀取，因此對業務工作負載的影響較小。

> 所有定量數值都取決於 FSx for ONTAP 組態（輸送量容量）、檔案大小與快取命中率，
> 因此**正式環境估算必須以實測為基礎**（不要把一般性說明當作特定環境的數值提出）。

## 2.6 成本考量（定性）
| 機制 | 主要成本要素 |
|------|--------------|
| ORIGIN_PULL | FSx 讀取（快取未命中部分）+ AWS 資料傳出（S3 AP → CDN）+ CDN 傳遞費用 |
| PUBLISH_PUSH | 傳遞儲存的儲存費（僅已核准成果物）+ 首次複寫的傳輸 + CDN 傳遞費用 |

> 以上是**成本要素的定性整理**，並非金額。實際成本取決於流量、物件大小、快取命中率與各供應商的最新價格。
> 請以實際流量預測與最新價格計算，不要把範例執行的成本外推到正式環境。

## 3. 各傳遞網路的機制支援（基於事實）

○ = 有官方功能 / △ = 有條件·自實作 / − = 無該功能 / TBV = 需 S3 AP 專屬驗證。

| 傳遞網 | M1 原生 SigV4 回源 | M2 邊緣簽章 | M3 自有 S3 相容儲存 | 觀眾權杖 | S3 AP 專屬 TBV |
|--------|:---:|:---:|:---:|---|---|
| Amazon CloudFront | ○ OAC (SigV4) | △ Lambda@Edge / Functions | （至標準 S3） | CloudFront 簽章 URL/Cookie | **有實績**（AWS 官方教學展示 S3 AP + OAC） |
| Akamai | ○ Cloud Access Manager（AWS 簽章） | △ EdgeWorkers | ○ NetStorage / Object Storage | Akamai Token Auth | AP alias 主機上的簽章 TBV |
| Fastly | ○ 對 S3 相容私有來源用 SigV4 | △ Compute | ○ Fastly Object Storage | Fastly 簽章 URL | AP alias 上的 SigV4 TBV |
| Cloudflare | −（代理本身未內建 SigV4） | ○ 以 Workers 做 SigV4 簽章 | ○ R2（S3 相容） | Cloudflare 簽章 URL | Workers 簽章 + AP alias TBV |
| Bunny.net | △ S3 回源（AWS S3 來源類型） | − | ○ Bunny Storage（S3 相容 API，beta） | Pull Zone 權杖驗證 | AP alias 上的簽章 TBV |
| Google Cloud CDN / Media CDN | ○ private S3 相容來源 SigV4 驗證 | △ Media CDN 路由 | （GCS / 任意 S3 相容） | Media CDN 簽章 URL/Cookie | 跨雲 egress + AP alias TBV |

### 不列入表格/作註解
- **Azure Front Door / Azure CDN**：同一機制（M1/M4）可能適用·TBV。非主要範圍。
- **Gcore**：S3 相容物件儲存 + 儲存作來源（M3）。非主要範圍。
- **Edgio（原 Limelight / Edgecast）**：**2025-01-15 停止 CDN 業務**，資產大部分由 Akamai 取得。
  **非在運選項** — 排除。

> 出處為各家公開文件（CloudFront OAC、Akamai Cloud Access Manager、Fastly S3 相容私有來源、Cloudflare
> Workers/R2、Bunny Storage、Google Media CDN）。均為針對**標準 S3 相容儲存桶**的描述；於 FSx for ONTAP S3 AP
> accesspoint alias 上的行為為 TBV。

## 4. 安全固定要求（機制通用）

1. 公開傳遞繞過 NFS/SMB ACL — **僅傳遞已核准成品**。不將受 ACL 控管的主資料直接送入傳遞層。
2. 分離主資料（受 ACL 控管·機密）與傳遞成品（公開/準公開）。M3 使該分離結構上自然。
3. 觀眾驗證用 CDN 原生權杖機制（不要把 S3 Presigned URL 交給觀眾：會繞過 CDN）。
4. 最小權限來源憑證；不在邊緣放置長期金鑰，優先短期憑證。
5. 傳遞日誌：將日誌寫回 FSx 時，將觀眾 PII 處理納入設計。
6. **傳遞核准軌跡**：記錄哪個物件由誰於何時核准為公開傳遞。核准者未記錄的物件不阻斷，而以 `unrecorded` **可視化**。
7. **資料落地 / 地區限制**：CDN 全球傳遞。不可跨區的資料應從核准對象排除，或以 geo-blocking 控管；
   核准流程納入落地判定。

### 4.1 證據分類
- **公開證據**：第 3 節各傳遞網功能 — 基於公開文件、**時點相關**，採用前以最新資訊再確認。
- **需驗證（本專案）**：針對 FSx for ONTAP S3 AP accesspoint alias 的各 CDN SigV4 來源簽章實際行為。

## 5. 可行性小結

| 問題 | 回答 |
|------|------|
| 能否將 S3 AP 作為無驗證的 CDN 來源公開 | **否**（強制 BPA） |
| 能否從 S3 AP 經 CDN 直接傳遞 | **有條件可以** — 支援/實作 SigV4 時 M1/M2。AP alias 簽章為 TBV |
| 沒有 SigV4 的 CDN 能否傳遞 | **可以** — M3（推送）或 M4（簽章代理） |
| 觀眾能否用 S3 Presigned URL | **不建議** — 會繞過 CDN。用 CDN 原生權杖 |
| 傳遞時能否強制 ONTAP ACL | **否** — 以「僅傳遞已核准成品」+ 軌跡保障 |
| 驗證風險最低的首選 | **M3（推送）** — 規避來源驗證，供應商中立，便於 DemoMode |

> **Governance Caveat**：本資料為技術參考資訊。各家功能會更新，採用前請以最新官方文件再確認。針對 S3 AP
> accesspoint alias 的 SigV4 來源簽章是本專案的驗證項（TBV）。傳遞供應商選型由客戶判斷。
