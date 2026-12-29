# archive-verify-delete：實作「封存無感化」（archiveless）、附核對與核准的封存與匯入工作流程

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | 繁體中文 | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **文件**: [架構](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## 概述

![兩層結構圖。封存處理：Amazon FSx for NetApp ONTAP 磁碟區上的檔案經 S3 Access Points 複製到 S3 儲存貯體，完成完整性檢查和核准後刪除原檔案。匯入處理：S3 儲存貯體中的物件經 S3 Access Points 複製到磁碟區，不刪除任何內容](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview@2x.png)

[深色背景版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-dark@2x.png)

Amazon FSx for NetApp ONTAP（以下簡稱 FSx for ONTAP，AWS 的受管檔案儲存）的磁碟區（存放檔案的地方）裡，例如已結束專案的檔案會保留多年卻幾乎沒人開啟，持續佔用容量。反過來，也有人想在檔案存取權限和 ONTAP 稽核日誌的管控下使用放在 S3 裡的資料。

Archiveless（封存無感化）的想法是：正如無伺服器讓使用者不必在意伺服器在哪裡、由哪些資源執行，它讓使用者（使用檔案的人）不必在意已封存資料存放在哪裡、由哪些資源保存。名稱中的「less」與 serverless 的「less」意思相同：伺服器並沒有消失，而是使用者不必再在意它在哪裡；封存同樣仍然存在，只是使用者不必再管理它存放在哪裡。

archive-verify-delete（本程式碼）在 FSx for ONTAP 與 Amazon S3 之間實作這個想法。有兩個處理，即封存處理（從磁碟區到 S3 Glacier）和匯入處理（從 S3 到磁碟區）。Archiveless 這個名稱同時指這兩個處理。

- **封存**: 把磁碟區上存取頻率低的檔案複製到 S3 Glacier 系列儲存類別（適合長期保存的低價類別）的儲存貯體。以完整性檢查確認副本與原檔案一致，並經人核准後，從磁碟區移除原檔案，騰出容量。
- **匯入**: 把 S3 中的資料以檔案形式複製到 FSx for ONTAP 磁碟區。檔案處於檔案存取權限（Windows ACL、UNIX 擁有者）和 ONTAP 稽核日誌的管控之下。不移除任何內容。

名稱 archive-verify-delete 中的 `delete` 指封存處理中移除原檔案的步驟。匯入處理不移除任何內容。

兩個處理都是以 AWS Step Functions（工作流程服務）和 AWS Lambda（函式執行服務）建構、附檢查與核准的無伺服器工作流程。磁碟區中的檔案透過 S3 Access Points（以 S3 API 操作磁碟區的入口）讀寫。

**Archiveless 的範圍。** 這不等於透明存取。已封存並移除的檔案無法在原路徑開啟。

**取回時的等待。** 取回需要送出恢復請求，並等待 S3 Glacier 物件的還原。等待為數分鐘到 48 小時，取決於儲存類別和 `tier`（S3 Glacier 還原速度的指定）。使用者必須接受這個等待。

**不必追蹤位置的分工。** 台帳（DynamoDB 表）記錄每個檔案的去向。狀態機器（Step Functions 工作流程）負責複製、完整性檢查、移除、恢復和匯入。運作期間，人負責啟動執行和核准。此外，初始設定（Access Point 政策，以及匯入之前的上層資料夾 ACL）和恢復之後的屬性重設（在以 NFS 掛載了磁碟區的主機上設定擁有者、模式、修改時間）也由人完成。啟動並核准執行的人，在本文件中稱為「維運人員」（[本文使用的術語](#本文使用的術語)）。

**能得到什麼。** 可重複使用的程式碼。AWS SAM 範本建立 2 個狀態機器（`archive`、`restore`），只有設定了 `IngestSourceBucketName` 時才再建立 `ingest`。Lambda 函式最多 10 個，匯入函式和 ONTAP REST 函式只在設定相應參數時建立。程式碼位於儲存庫 FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns（以下稱模式儲存庫）的 `solutions/data-lifecycle/archive-verify-delete/`。

**適用對象。**

- 判斷是否與自己的組織相關的人（IT 管理員、規劃人員、管理者）：本概述可以讓你判斷是否存在「想騰出磁碟區的容量」或「想在檔案權限和稽核下使用 S3 資料」的課題。移除檔案之前一定有人的核准。
- 部署的工程師：能使用 AWS CLI 和 AWS SAM CLI，並能為 FSx for ONTAP 磁碟區掛接 S3 Access Points。

**如何開始。** 從下面兩項中選一項開始。前提（工具、權限、Access Point 的條件）見[準備事項](#準備事項)。

- 封存：從 5 個以內檔案的 dry run 開始。不移除原檔案，要決定的值只有 4 個。[首次 dry run](#首次-dry-run)
- 匯入：匯入幾個物件，先等待維運人員核准。核准之前不複製任何內容。[匯入的首次執行](#匯入的首次執行)

### 已確認的範圍與影響判斷的限制

**已確認的範圍。** 透過單元測試，以及在東京區域（ap-northeast-1）的實際環境中確認。已確認和未確認的內容見[測量記錄](#測量記錄)和[限制與未確認事項](#限制與未確認事項)。

**影響判斷的限制。**

- 已封存並移除的檔案無法在原路徑開啟。取回時等待還原的時間為數分鐘到 48 小時。48 小時是 AWS 記載的 S3 Glacier Deep Archive `Bulk` 的通常耗時，不是上限的保證（見[參數的選擇](#參數的選擇)中的 `ApprovalValidityHours` 和 `RestorePollMinutes`）。等待時間是每個檔案的值。`restore` 的 `tier` 預設值是 `Bulk`，`MapConcurrency` 的預設值是 1，所以恢復多個檔案時的等待會依檔案數累加。估算用的公式在[上線前確認專案](#上線前確認專案)的「匯入中還原的等待與核准有效期」列。
- 這不是備份。副本只有 1 份（設定第二個儲存貯體時為 2 份），沒有特定時間點的復原點（[與備份的分工](#與備份的分工)）。
- 封存用儲存貯體不設定不可變性機制（[保留期限與不可變性的處理](#保留期限與不可變性的處理)）。
- 適合與不適合的條件見[適用與不適用的條件](#適用與不適用的條件)中的表。

### 閱讀順序

部署時依下列順序閱讀。

| 階段 | 閱讀位置 | 能得到什麼 |
|---|---|---|
| 1. 確認前提 | [準備事項](#準備事項) | 所需的工具、權限和 Access Point 的條件 |
| 2a. 首次執行（封存） | [首次 dry run](#首次-dry-run) | 複製並檢查不超過 5 個檔案（不移除原檔案）。要決定的值只有 4 個 |
| 2b. 首次移除（封存） | [首次移除（測試用）](#首次移除測試用) | 核准之後，實際移除 1 到 3 個測試檔案，並確認結果 |
| 2c. 首次還原（封存） | [首次還原](#首次還原) | 還原 1 個已移除的測試檔案，確認等待時間和結果 |
| 2d. 首次執行（匯入） | [匯入的首次執行](#匯入的首次執行) | 加上 `IngestSourceBucketName` 部署，核准後匯入幾個物件。不移除任何內容 |
| 3. 自己環境的值 | [參數的選擇](#參數的選擇) | 決定 37 個參數的順序和依據 |
| 4. 理解運作原理 | [處理流程](#處理流程)、[核准操作](#核准操作) | 狀態的轉換，核准與拒絕的操作 |
| 5. 上線之前 | [上線前確認專案](#上線前確認專案)、[正式執行](#正式執行) | 在正式環境磁碟區上允許移除之前的確認。每一列標明適用對象（封存、匯入、共通）。確認之後進行封存的正式執行 |
| 6. 參考 | [測量記錄](#測量記錄)、[限制與未確認事項](#限制與未確認事項) | 已確認的內容和未確認的內容 |
| 遇到問題時 | [首次執行中的問題與對策](#首次執行中的問題與對策) | Python、SSO、既有的 `samconfig.toml` 等因環境而起的失敗 |

### 運作要點

**檔案的讀寫路徑。** 複製、完整性檢查、移除、恢復這些工作使用 S3 Access Points 的 S3 API。這些工作既不需要掛載 NFS，也不需要 SMB 共享。例外有兩個：按最後存取時間選擇的 `selection=ATIME` 和屬性的獲取，要使用 ONTAP REST API（VPC 內的 Lambda 函式、ONTAP 憑證、管理端點）；恢復之後重新設定所有者、模式和修改時間，要在透過 NFS 掛載了該磁碟區的主機上進行。

1. 在台帳（DynamoDB 表）中記錄原檔案的大小、ETag、SHA-256 和 CRC64NVME
2. 指定儲存類別，用 `CopyObject` 複製到封存用儲存貯體（鍵為 `<ArchivePrefix><runId>/<原來的鍵>`）
3. 把儲存貯體返回的檢查總和與台帳中的值進行比較
4. 由人核准一致檔案的清單。核准會在台帳中記錄為 `APPROVED`。如果啟動者與核准者相同，則拒絕該核准（預設。比較的是申報的值，不是對主體的證明）
5. 只對台帳中為 `APPROVED` 的檔案，在確認 Access Point 上原檔案的 ETag 和大小與台帳相同之後，刪除原檔案

恢復時，先從台帳中查詢對象檔案，請求還原儲存貯體中的物件，等待完成，再用 `CopyObject` 把檔案放回 Access Point。恢復的檔案會被重新讀取，並與台帳中的 SHA-256 和 CRC64NVME 核對。

### 保留期限與不可變性的處理
本模式不使用 S3 Object Lock、S3 Glacier Vault Lock、AWS Backup Vault Lock、SnapLock 和快照鎖定，範本中也沒有寫入。因為不設定保留期限，所以對封存用儲存貯體中的物件，只要有權限就可以刪除。本模式的前提，以及與其他方式的比較，見[轉移到封存類別的 9 種機制的比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）。
### 適用與不適用的條件

| 適用的條件 | 不適用的條件（請選擇其他手段） |
|---|---|
| 存取頻率低的檔案佔用著 SSD 容量，並且檔案系統的 SSD 容量可以縮小 | 第 1 代檔案系統的 SSD 預置容量只能增加，不能減少（AWS 文件的記載）。因此我認為轉移檔案後 SSD 的費用不會下降（這是根據該記載得出的判斷，費用沒有測量）。第 2 代和第 3 代可以縮小，但需要數小時到數週，並且 SSD 使用率超過 80 % 時會暫停（[File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html)，2026-12-08 確認）。請先確認容量池分層是否已經足夠 |
| 單個檔案的大小在 128 KiB 以上（預設下限），且每個檔案都可以獨立讀取 | 小檔案佔大多數的磁碟區。S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 會在每個物件上增加 40 KB 的中繼資料，S3 Glacier Instant Retrieval 則把每個物件至少按 128 KB 計費（[Amazon S3 儲存類別的比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)，2026-11-26 確認）。對於小檔案，增加的部分會比實際資料還大 |
| 轉移之前人可以確認清單，並且可以接受等待核准的時間 | 希望不經核准就自動刪除的維運方式。本模式的刪除在沒有核准時不會執行 |
| 恢復可以花數分鐘到數十小時（取決於儲存類別和 `tier`） | 開啟後持續寫入的檔案（資料庫、VM 的磁碟映像），以及只轉移表格式資料中一部分的用途 |
| 沒有保留期限或不可變性的要求，或者由其他機制滿足 | 只靠本模式來滿足保留期限和不可變性（WORM）的用途。本模式不使用 Object Lock 等 |
| 不需要由分析類服務直接讀取封存目標儲存貯體中的物件 | 希望用 Amazon Athena 直接查詢已封存檔案的用途。Athena 如果不對每個表把 `read_restored_glacier_objects` 設為 `true`，就會跳過 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的物件。即使設為 `true`，能讀取的也只是已還原的物件，Athena 不會執行還原。該設定只適用於 Apache Hive 表（[Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html)，2026-12-08 確認）。這一行只針對 Athena，沒有涉及其他分析類服務 |

### 與備份的分工

本模式的封存不是備份。複本只有封存用儲存貯體中的 1 份（設定了第 2 個儲存貯體時為 2 份），沒有特定時間點的恢復點，也不能用來恢復整個磁碟區。請根據想要保護的物件選擇手段。

| 想要保護的物件 | 適用的手段 | 手段一側的條件（文件的記載，2026-12-08 確認） |
|---|---|---|
| 因誤刪或損壞，需要恢復到某個時間點的磁碟區 | FSx for ONTAP 磁碟區的備份（自動每日備份、AWS Backup） | 恢復目標是同一區域 FSx for ONTAP 檔案系統上的新磁碟區。為備份建立快照時，如果磁碟區的 SSD 使用率超過 98 %，備份會失敗（[Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)） |
| 以檔案為單位恢復最近的誤刪 | 磁碟區的快照 | 佔用同一個磁碟區的容量。快照保留著已移除的檔案時，檔案的全部大小不會空出來。測量中，在寫入後做了快照的 1 GiB 檔案被移除後，使用量減少了約 800 MiB（有儲存效率功能的磁碟區，1 次。快照的使用量超過了快照預留的部分，侵占了磁碟區的使用量）。沒有快照時，10 秒內就空出來了 |
| 複製到另一個檔案系統 | SnapMirror | 目標端也需要容量 |
| 長期保管存取頻率低的檔案，並按檔案取出 | 本模式 | 不滿足保留期限和不可變性。恢復的等待時間為數分鐘到數十小時 |

FSx for ONTAP 磁碟區的自動每日備份在建立檔案系統時預設啟用，保留期限預設為 30 天（最長 90 天）（同一頁面）。已封存並刪除的檔案，在此期間仍會保留在備份中。保留期限可以用 `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"` 讀取。核准刪除之前，請確認備份的有無和保留期限是否符合組織的方針。

已封存並移除的檔案會在快照、SnapMirror 目的地和備份中的哪些副本裡保留多久，以及如何關閉從 S3 Access Points 讀取快照的路徑，請見 FSx-for-ONTAP-Cyber-Resilience-Patterns 儲存庫中的[刪除請求與刪除後仍保留的副本](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md)。若要讓復原點在到期前無法刪除，其步驟與限制請見同一儲存庫的 [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md)。本模式本身不會設定這兩種鎖定。

### 本文使用的術語

| 術語 | 含義 |
|---|---|
| 使用者 | 使用檔案的人。想取回檔案時，必須接受還原的等待 |
| 維運人員 | 啟動執行並核准的人。運作期間人的日常工作是這兩件事；初始設定和恢復之後的屬性重設也由人完成 |
| 主體 | IAM 使用者或角色等呼叫 API 的一方。「啟動的人和核准的人相同」指的是這個主體相同 |
| Access Point | 附加到磁碟區上的 S3 Access Points 的一個入口。與 S3 儲存貯體一樣，可以用別名（代替儲存貯體名稱使用的名稱）來呼叫。功能的名稱是「S3 Access Points」 |
| 台帳 | 儲存每個檔案的狀態（`SELECTED`、`VERIFIED`、`APPROVED`、`DELETED` 等）、檢查總和、屬性和核准記錄的 DynamoDB 表。鍵為 `(runId, key)` |
| `runId` | 一次執行的識別符號。會出現在封存用儲存貯體的鍵和台帳的鍵中。如果輸入中沒有指定，則使用 Step Functions 執行的名稱 |
| 複本 | 在封存用儲存貯體中建立的物件。第 2 份複本是在同一區域的另一個儲存貯體中建立的另一個複本 |
| dry run | `dryRun=true` 的執行。進行到建立複本和核對為止，不刪除原檔案。也有等待核准的步驟 |
| 恢復 | 從複本把檔案放回磁碟區的 Access Point 的處理（`restore` 狀態機器）。使 S3 Glacier 的物件變為可讀的操作寫作「還原」，是恢復的一部分 |
| ETag | S3 為每個物件傳回的值。在 FSx for ONTAP 的 S3 Access Points 上，它不是內容的雜湊。在本環境的測量中（各 1 次），用 `touch` 只改修改時間時它會變化；大小和 mtime 相同但內容不同的 3 個檔案傳回了相同的值；`chown` 和 `chmod` 不會使它變化。本程式碼把 ETag 當作大小或修改時間變化的訊號，與台帳的值比較，內容是否一致則用 SHA-256 和 CRC64NVME 確認 |
| SHA-256、CRC64NVME | 整個檔案內容的檢查總和 |
| 任務權杖 | Step Functions 的 `waitForTaskToken` 發出的、用於接收核准響應的字串。核准者用它返回核准或拒絕 |
| `claim` | 呼叫 `delete` 函式時傳入的、呼叫方執行的 ARN。只刪除與台帳中的 `approvalExecutionArn` 一致的條目 |
| `reconcile` | `delete` 函式的一種動作，根據 Access Point 的狀態整理中斷的刪除所殘留的 `DELETING` 和 `APPROVED` 條目。它不是獨立的 Lambda 函式。對同一個 `runId` 附加 `"resume": true` 啟動時執行 |
| EMF | CloudWatch 的 Embedded Metric Format。從函式的日誌生成指標的格式 |

## 首次 dry run

dry run（`dryRun=true`）會把選中的檔案複製到封存用儲存貯體並核對，然後等待核准。不會刪除原檔案。但是，複本放在封存用的儲存類別中，因此會產生該類別的保管費用和最短保管期限（`GLACIER` 為 90 天，`DEEP_ARCHIVE` 為 180 天）。試用時請把檔案控制在 5 個以內。包含 5.5 GiB 的 7 個檔案的 dry run 用了 244 秒（包含約 70 秒的核准等待。2026-11-26，1 次）。

### 準備事項

- 工具：AWS CLI、AWS SAM CLI、Python 3（用於 `tools/render_access_point_policy.py` 和 `tools/verify_approval_chain.py`）。`tools/verify_approval_chain.py` 會 import `boto3`，所以要用 `python3 -m pip install boto3` 安裝到執行它的 Python 中。Homebrew 的 Python 因 PEP 668 會拒絕 `pip install`，所以建立虛擬環境（`python3 -m venv .venv && .venv/bin/python -m pip install boto3`），用 `.venv/bin/python tools/verify_approval_chain.py ...` 執行（2026-12-08，在 Homebrew 的 Python 3.15 上，確認沒有 `boto3` 時會出現 `ModuleNotFoundError: No module named 'boto3'`）。`tools/render_access_point_policy.py` import 的只有標準庫的 `argparse`、`json`、`sys`。Lambda 函式的執行時是 `python3.13`（`template.yaml` 的 `Globals`）。本地的 Python 版本是否適合 `sam build`，沒有確認。本地沒有 Python 3.13 時，可以用 `sam build --use-container` 在容器中構建（需要 Docker。[Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html)，2026-12-08 確認）。用 Fargate 處理超過 5 GiB 的檔案時也需要 Docker
- 部署所用賬戶的權限：可以建立 CloudFormation 堆疊，以及堆疊所建立的 IAM 角色、KMS 金鑰、Lambda 函式、Step Functions 狀態機器、DynamoDB 表、SNS 主題、S3 儲存貯體、CloudWatch 警示和 EventBridge 規則。SAM 的首次部署還會建立存放構建產物的 S3 儲存貯體（`samconfig.toml` 的 `resolve_s3 = true`）。`capabilities = "CAPABILITY_IAM"` 是堆疊建立 IAM 角色所必需的
- 附加在 FSx for ONTAP 磁碟區上的 Access Point。請滿足下面 3 點
  - 狀態為 `AVAILABLE`
  - 網路源為 `Internet`。因為大部分 Lambda 函式和 Step Functions 是從 VPC 之外呼叫 Access Point 的。VPC 源的 Access Point 不能直接使用。網路源在建立之後不能更改，因此不能使用時，請重新建立 Internet 源的 Access Point（確認方法，以及 VPC 源時失敗的形式，見上線前確認專案。在 VPC 源上執行本模式，沒有測量）
  - Access Point 的檔案系統使用者可以讀取對象檔案。執行刪除的執行中，該使用者還需要能寫入父目錄
- 還沒有 Access Point 時：對已有的磁碟區，用 `aws fsx create-and-attach-s3-access-point` 或 FSx 控制檯附加。條件是磁碟區已掛載（有 junction path）（[Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html)，2026-12-08 確認）。如果想連同試用的檔案系統一起準備，可以使用本模式的驗證環境所在的 FSx for ONTAP Adoption Playbook 倉庫（以下簡稱 Playbook）中的 [S3 Access Points 複製驗證環境](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy)（英文），它用 1 個範本和指令碼建立並刪除一次性的環境。日文的步驟在[重建步驟的筆記](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md)中。該 README 的「Using this environment with archive-verify-delete」的表中，寫明瞭本模式的 `AccessPointAlias`、`AccessPointArn`、`VolumeUuid`、`OntapManagementIp`、`OntapSecretArn`、`VpcId`、`SubnetIds` 分別取自該環境的哪個值。費用和清理，請先閱讀同一 README 的「Cost」和「Teardown」。這不是正式環境的設計
- 試用的檔案：不超過 5 個、128 KiB 以上的檔案。比這更小的檔案預設不會被選中（`MinFileSizeBytes`）
- 封存用儲存貯體的名稱（由堆疊新建），以及接收核准請求的電子郵件地址

Access Point 的別名、ARN、狀態、所附加的磁碟區、檔案系統使用者和網路源，用下面的命令獲取。`Identity` 的 `Type` 為 `UNIX` 或 `WINDOWS`，使用者名稱在 `UnixUser` 或 `WindowsUser` 的 `Name` 中（依據 AWS CLI 模型的 `FileSystemIdentity`。實際環境的輸出，本 README 中沒有確認）。

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <12 位的賬戶 ID> --name <Access Point 的名稱> --query NetworkOrigin
```

### 步驟

1. 在倉庫的根目錄進入本模式的目錄，建立 `samconfig.toml`。

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. 只把 `samconfig.toml` 中的下面 4 項替換為自己的值。其餘保持預設即可執行。`AccessPointArn` 中範例的賬戶 ID 和區域也要一併替換。

   | 參數 | 值 |
   |---|---|
   | `AccessPointAlias` | 查詢 Access Point 的命令中的 `Alias`。包含末尾的 `-ext-s3alias`，全部照寫 |
   | `AccessPointArn` | 查詢 Access Point 的命令中的 `Arn` |
   | `ArchiveBucketName` | 由堆疊建立的新儲存貯體的名稱。在 S3 的所有賬戶中必須唯一 |
   | `NotificationEmail` | 接收核准請求的地址。只是試用的話，收不到郵件也能透過（步驟 4 的補充） |

   `<stack>` 是 `samconfig.toml` 的 `stack_name`（範例的值為 `fsxn-s3ap-archive-verify-delete`）。後面命令中的 `<stack>`，請替換為這個值。在東京區域（`ap-northeast-1`）之外試用時，請把 `samconfig.toml` 的 `region` 和 `AccessPointArn` 的區域設為相同的值。

3. 構建並部署。對變更集的確認（`confirm_changeset = true`）回答 `y`。

   ```bash
   sam build && sam deploy
   ```

   堆疊狀態變為 `CREATE_COMPLETE` 即為成功。以 `ROLLBACK_COMPLETE` 結束時，用 `aws cloudformation describe-stack-events --stack-name <stack>` 讀取失敗的原因，刪除堆疊，修正後重新執行。Access Point 的策略在 dry run 中不需要（在同一賬戶中確認過沒有策略也能透過。參見「在實際環境的執行中確認的行為」）。在正式執行之前附加（[部署後附加的 Access Point 策略](#部署後附加的-access-point-策略)）。

   使用 IAM Identity Center（SSO）的組態檔案執行 `sam deploy` 時，有時會以 `Error when retrieving token from sso: Token has expired and refresh failed` 結束（SAM CLI 1.169.0，1 次。同一時刻 `aws sts get-caller-identity` 是成功的）。把短期憑證導出到環境變量後重新執行，就透過了。

   ```bash
   eval "$(aws configure export-credentials --format env)"
   sam deploy
   ```

   步驟 1 的 `cp` 會覆蓋已有的 `samconfig.toml`。不想直接使用已經帶有上一次驗證的值的 `samconfig.toml` 和 `.aws-sam/` 的模式目錄時，用 `sam build --build-dir <目錄> --cache-dir <目錄>` 和 `sam deploy --config-file <檔案>` 指定其他位置（2026-12-09，沒有編輯倉庫中的檔案就透過了，1 次。更改 `sam build` 的輸出位置時，傳給 `sam deploy` 的範本的指定方式，沒有確認）。

4. 確認 SNS 訂閱。點選傳送到 `NotificationEmail` 的郵件中的確認連結。如果不點選，核准請求的郵件就不會送達，會停在等待核准的狀態。

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # 不應殘留 PendingConfirmation
   ```

   `NotificationEmail` 收不到郵件時，試執行也能執行到最後。核准的任務權杖在 Parameter Store 的 `/<stack>/approvals/<runId>` 中，`runId` 在步驟 5 由自己決定，所以步驟 6 不需要郵件。這種情況下，核准請求和結果的郵件不會送達。訂閱會保持 `PendingConfirmation`。2026-12-08，用收不到郵件的 `example.com` 地址部署，確認從核准到刪除都能走通（1 次）。`NotificationEmail` 請填入符合參數 `AllowedPattern` 的值。

5. 開始 dry run。`<ArchiveStateMachineArn>` 在 `outputs.json` 中。`runId` 由自己決定（省略時使用 Step Functions 執行的名稱）。恢復和中斷後的整理會使用同一個 `runId`，請記下來。

   `prefix` 是從 Access Point 看到的鍵的字首。它是相對於磁碟區根目錄的路徑，以 `/` 結尾。用下面的命令檢視最上層的資料夾，以及其下 128 KiB 以上的檔案，選出符合條件的檔案不超過 5 個的資料夾（這 2 個命令沒有為本 README 執行過）。

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <資料夾>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<存放試用檔案的資料夾>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   省略 `storageClass` 時會複製到 `DEEP_ARCHIVE`（最短保管期限 180 天）。範例中為了降低試用的費用，明確指定了 `GLACIER`（90 天）。因為 `olderThanDays` 為 0，所以 `prefix` 之下 128 KiB 以上的所有檔案都是對象。正式執行時，填入想要選擇的天數。

6. 等待核准請求的郵件（主題為 `Approval needed: archive run trial-001`）送達，然後核准。收不到郵件時，可以不等請求，用下面的命令核准（步驟 4 的補充）。dry run 也會等待核准。如果不核准，會在 `ApprovalTimeoutHours`（預設 72 小時）後結束，結果為 `REJECTED_OR_TIMED_OUT`。dry run 中不會執行區分啟動者和核准者的檢查（步驟 7 只在 `dryRun=false` 時執行），因此試用時可以用自己的主體核准。所需權限是讀取權杖的 `ssm:GetParameter` 和 KMS 解密，以及 `states:SendTaskSuccess`。

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   正式執行的核准方式、核准者的角色和拒絕的操作，見[核准操作](#核准操作)。

7. 確認結果。如果執行為 `SUCCEEDED`，並且結果檔案的 `outcome` 為 `DRY_RUN_COMPLETED`，即為成功。原檔案仍留在磁碟區上。

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | 含義 |
   |---|---|
   | `DRY_RUN_COMPLETED` | 已複製並核對，收到核准後結束。沒有刪除 |
   | `NO_FILES` | 符合條件的檔案為 0 個。請重新檢查 `prefix`、`olderThanDays`、`MinFileSizeBytes` 和排除設定 |
   | `NO_VERIFIED_FILES` | 已選出檔案，但透過複本核對的為 0 個。請檢視台帳中 `MISMATCH` 和 `FAILED` 的條目 |
   | `REJECTED_OR_TIMED_OUT` | 核准被拒絕，或超過了 `ApprovalTimeoutHours`。沒有刪除任何內容 |
   | `COMPLETED_WITH_ERRORS` | 殘留了刪除的滯留、失敗或不一致（dry run 中為 `FAILED` 和 `MISMATCH`）。請參見[故障時的處理](#故障時的處理) |

   執行失敗時，在 Step Functions 控制檯開啟執行歷史，讀取失敗狀態的 `error` 和 `cause`。日誌在 `/aws/vendedlogs/states/<stack>-archive` 中。檔案的鍵不會出現在日誌中。

### dry run 之後的清理

dry run 的複本留在封存用儲存貯體的 `<ArchivePrefix>trial-001/` 之下。每次 dry run 都會用不同的 `runId` 增加複本，每個複本都會產生最短保管期限的費用。本堆疊的函式沒有刪除不再需要的複本的權限，因此由有權限的主體來刪除。在最短保管期限之前刪除，會按剩餘天數計費。

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

`EnableArchiveVersioning=true` 時，會殘留刪除標記和舊版本。撤除試用堆疊的步驟，見[更新、撤除、重建](#更新撤除重建)。

接下來是[首次移除（測試用）](#首次移除測試用)。

### 首次移除（測試用）
dry run 之後，實際移除幾個測試檔案，確認核准、移除條件和帳本（ledger）的記錄。這次執行移除的檔案，是[首次還原](#首次還原)的對象。移除後的檔案無法在原路徑開啟，所以只使用 1 到 3 個可以移除的測試檔案。
本節的步驟，來自本 README 的[啟動輸入](#封存archive-狀態機器)表、程式碼（`functions/delete/handler.py`、`functions/approval/handler.py`、`shared/archive_verify/plan.py`）和 `template.yaml`。這組輸入，沒有為本 README 執行過。從核准到刪除的執行，用其他輸入確認過 1 次（2026-12-08，見[首次 dry run](#首次-dry-run)步驟 4 的補充）。
開始之前，先滿足下面幾點。

- 在非正式環境的資料夾中，放 1 到 3 個可以移除的測試檔案（128 KiB 以上）。小於 128 KiB 的檔案，預設不會被選中（`MinFileSizeBytes`）。
- 讓 Access Point 的使用者可以寫入這些檔案的上層目錄。不能寫入時，複製能完成，但 `DeleteObject` 會因 `AccessDenied` 失敗，項目停在 `DELETING`，檔案保留（[Access Point 的檔案系統使用者](#access-point-的檔案系統使用者)）。
- 移除之後，封存用儲存貯體中的副本，就是該檔案唯一的實體（未設定第二個副本時）。這個副本，在首次還原完成之前不要刪除。與 dry run 一樣，會產生儲存費用和最短儲存期限（`GLACIER` 為 90 天，`DEEP_ARCHIVE` 為 180 天）。

步驟：
1. 決定由誰核准。
   - 兩個人試用：啟動的人和核准的人使用不同的 IAM 角色。`RequireSeparateApprover` 保持 `true`（預設值）（[核准者角色與啟動者角色的範例](#核准者角色與啟動者角色的範例)）。
   - 一個人試用：只在試用的堆疊上，把 `samconfig.toml` 中的 `"RequireSeparateApprover=true"` 改為 `"RequireSeparateApprover=false"`，用 `sam build && sam deploy` 更新。在沒有等待核准的執行時進行（[更新、撤除、重建](#更新撤除重建)）。代價是，啟動執行的人可以核准自己的執行，所以把啟動和核准分開的檢查不起作用。這是用於驗證的設定，正式環境保持 `true`（[自己核准會得到 `APPROVAL_REFUSED`](#自己核准會得到-approval_refused)）。
2. 啟動移除執行。`runId` 使用與 dry run 不同的值（用過的 `runId` 會成為輸入錯誤）。`prefix` 是開始前準備好的測試檔案所在的資料夾，以 `/` 結尾。`dryRun` 是 JSON 的布林值 `false`，字串 `"false"` 會成為輸入錯誤。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   `RequireSeparateApprover=true` 時，在輸入中加上 `requestedBy`，值為啟動者的主體 ARN（`aws sts get-caller-identity --query Arn --output text` 的輸出）。為 `false` 時可以省略。
3. 核准。收到核准請求的郵件（主旨 `Approval needed: archive run trial-002`）後，先在核准之前閱讀移除清單，確認其中只有可以移除的檔案（[核准的決定方式](#核准的決定方式)）。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   核准和拒絕的命令在[核准命令](#核准命令)中。權杖位於 `/<stack>/approvals/trial-002`。如果無人核准，執行會在 `ApprovalTimeoutHours`（預設 72 小時）後結束，不會移除任何檔案。
4. 確認結果。下面 3 點全部成立，就說明檔案已被移除。
   - 執行是 `SUCCEEDED`，結果檔案的 `outcome` 是 `COMPLETED`。
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - 帳本項目的 `status` 是 `DELETED`。
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - Access Point 中已沒有該鍵。
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   `outcome` 為 `COMPLETED_WITH_ERRORS` 時，前往[故障時的處理](#故障時的處理)。其他 `outcome` 的含義，見[首次 dry run](#首次-dry-run)步驟 7 的表。
5. 下一步是[首次還原](#首次還原)。`runId` 用 `trial-002`，`keys` 用被移除檔案的鍵。
6. 為了一個人試用而設為 `RequireSeparateApprover=false` 的堆疊，要改回 `true` 並更新，或者重新建立。

### 首次還原
把封存執行移除的測試檔案還原 1 個，並確認等待時間和結果。在移除原檔案的執行（`dryRun=false`。[首次移除（測試用）](#首次移除測試用)）之後進行。dry run 不移除任何檔案，所以沒有可還原的對象。移除後的檔案無法在原路徑開啟，要取回就需要提出還原請求並等待。等待時間由儲存類別和 `tier` 決定，從幾分鐘到 48 小時。
1. 決定要還原的檔案。`runId` 是移除該檔案的封存執行的 ID（範例中為 `trial-002`），`keys` 是封存輸入選中該檔案時的鍵。台帳中為 `DELETED` 的檔案是對象。
2. 啟動 `restore` 狀態機器（堆疊輸出 `RestoreStateMachineArn`）。`restoreRunId` 由您自己決定，它會成為結果檔名的一部分。`tier` 是 `Expedited`、`Standard`、`Bulk` 之一，省略時為 `Bulk`。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. 等待。執行每隔 `RestorePollMinutes`（預設 30 分鐘）確認一次還原是否完成。在 S3 Glacier Flexible Retrieval 的 `Standard` 下，第 1 個 256 KiB 檔案在請求 3 小時 10 分鐘後回來了（1 次觀測。[恢復](#恢復)）。還原多個檔案時，如果 `MapConcurrency` 為 1，等待時間會按檔案數累加。
4. 確認結果。執行為 `SUCCEEDED`，且執行輸出中的 `reapply.outcome` 為 `COMPLETED` 時，檔案已回到 Access Point，並與台帳的 SHA-256、CRC64NVME 和大小一致（台帳項目為 `RESTORE_VERIFIED`）。為 `COMPLETED_WITH_ERRORS` 時，請看 [恢復](#恢復) 中的 4 個條件。結果檔案可用下面的指令讀取。在 2026-12-08 的 2 次真實還原中，結果檔案沒有寫出，結果只出現在執行輸出中；讀不到時，請讀執行輸出。這 2 個指令沒有為本 README 執行過。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. 還原後檔案的所有者、模式和修改時間與原檔案不同。重新設定的步驟在 [屬性的重新設定](#屬性的重新設定) 中。

全部輸入項見 [恢復（`restore` 狀態機器）](#恢復restore-狀態機器)。

接下來，先看一遍[上線前確認專案](#上線前確認專案)中「對象」為「封存」和「共通」的列，然後進行[正式執行](#正式執行)。

### 正式執行

先做[首次移除（測試用）](#首次移除測試用)和[首次還原](#首次還原)。在允許對正式的磁碟區執行刪除之前，先看一遍[上線前確認專案](#上線前確認專案)中「對象」為「封存」和「共通」的列。執行到刪除為止的執行，用 JSON 的布林值傳入 `"dryRun": false`，並把啟動者的主體 ARN 填入 `requestedBy`。字串 `"false"` 會成為輸入錯誤，不會執行刪除。

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

核准由與啟動執行的主體不同的主體進行（[核准操作](#核准操作)）。執行為 `SUCCEEDED`，且結果檔案的 `outcome` 為 `COMPLETED` 時，帳本項目是 `DELETED`，原檔案已從 Access Point 消失。確認用的命令與[首次移除（測試用）](#首次移除測試用)的步驟 4 相同（替換 `runId`）。為 `COMPLETED_WITH_ERRORS` 時，前往[故障時的處理](#故障時的處理)。

## 匯入的首次執行

匯入把 S3 儲存貯體中的物件，透過 Access Point 以檔案形式複製到 FSx for ONTAP 磁碟區。不移除任何內容。與封存不同，匯入的輸入沒有 `dryRun`。取而代之，`requireApproval` 的預設值 `true` 是首次執行的安全措施。執行會把要匯入的清單寫入 `manifests/<runId>.json` 並等待核准，核准之前不複製任何內容。拒絕核准，則執行結束且不複製任何內容。整體處理見[處理流程](#處理流程)中的[匯入](#匯入)。

### 匯入的前提

- 工具、部署權限和 Access Point 的條件與封存相同（[準備事項](#準備事項)）。
- 1 個匯入來源儲存貯體。它是與 Access Point 同一區域的一般用途儲存貯體，與封存用儲存貯體不同。堆疊不會建立它。以 SSE-KMS 加密的儲存貯體，要在部署之後，為 `IngestFunctionRole` 和 `IngestStateMachineRole` 兩者都加上該金鑰的 `kms:Decrypt`。不加的話，所有檔案都會失敗。
- 匯入位置。Access Point 的檔案系統使用者能寫入匯入位置的目錄。在 NTFS 風格的磁碟區上，要先把這個使用者（或其群組）加入匯入位置父目錄的 ACL（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)）。
- 要試的物件。選幾個不需要還原的儲存類別（如 S3 Standard）的物件。只有 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的物件才會送出還原請求，並增加等待和還原費用（[匯入](#匯入)）。
- 啟動的人和核准的人。`RequireSeparateApprover` 的預設值是 `true`，與啟動者相同的主體做出的核准會成為 `APPROVAL_REFUSED`。一個人試用時，只在試用的堆疊上設為 `RequireSeparateApprover=false`（用於驗證。正式環境保持 `true`）。

### 匯入的步驟

1. 填入匯入來源儲存貯體名稱並部署。必須決定的值是與封存相同的 4 個（`AccessPointAlias`、`AccessPointArn`、`ArchiveBucketName`、`NotificationEmail`）和匯入專用的 `IngestSourceBucketName`。匯入也使用 `ArchiveBucketName` 的儲存貯體，並把要匯入的清單和結果檔案寫入 `manifests/`。把 `samconfig.toml` 中的 `"IngestSourceBucketName=\"\""` 一行改為 `"IngestSourceBucketName=<匯入來源儲存貯體名稱>"`。
   - 尚未建立堆疊時：執行[首次 dry run](#首次-dry-run)的步驟 1～4。
   - 已為封存部署過時：確認沒有正在執行的匯入，然後執行 `sam build && sam deploy`。在變更集中確認儲存貯體、台帳表和 KMS 金鑰沒有被取代（[部署後不更改的參數](#部署後不更改的參數)）。
   部署之後，記下堆疊輸出中的 `IngestStateMachineArn`。
   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. 如果為 Access Point 附加了政策，要重新產生政策並附加，使匯入的角色包含在內（[部署後附加的 Access Point 策略](#部署後附加的-access-point-策略)）。不附加政策時匯入能否通過，無法從本 README 的記錄中讀出。
3. 開始匯入。`runId` 自己決定，已用過的值會成為輸入錯誤。`maxFiles` 設為 5（預設為 100）。`prefix` 是匯入來源儲存貯體中鍵的前綴，`targetPrefix` 是 Access Point 上的匯入位置。匯入後的鍵為 `<targetPrefix><原來的鍵>`。`RequireSeparateApprover=true` 時必須提供 `requestedBy`（`false` 時可省略）。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder with the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. 核准。核准請求郵件的主旨是 `Approval needed: ingest run ingest-trial-001`。核准之前，可以從封存用儲存貯體讀取要匯入的清單（`manifests/ingest-trial-001.json`）。核准與拒絕的操作與封存相同（[核准命令](#核准命令)。權杖在 `/<stack>/approvals/ingest-trial-001`）。只想看清單而不複製任何內容時，就拒絕。
5. 確認結果。執行為 `SUCCEEDED` 且結果檔案的 `outcome` 為 `COMPLETED` 時，所有項目都是 `INGEST_VERIFIED`（重新讀取複製目標，完整性檢查通過）或 `EXISTS`（Access Point 上已有同一個鍵，未覆寫）。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```
   | `outcome` | 意義 |
   |---|---|
   | `COMPLETED` | 所有項目都是 `INGEST_VERIFIED` 或 `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | 因 `INGEST_MISMATCH`、`FAILED`、核准過期等，仍有未複製或不一致的項目。`INGEST_MISMATCH` 的檔案留在 Access Point 上。請閱讀台帳項目的狀態和原因 |
   | `REJECTED_OR_TIMED_OUT` | 核准被拒絕或逾時。沒有複製任何內容 |
   第二個指令（`list-objects-v2`）沒有為本 README 執行過。

### 匯入之後的清理

匯入的檔案留在磁碟區上。本程式碼在匯入中不移除任何內容。不需要時，用平常的檔案操作移除。匯入的清單、結果和台帳項目（`direction: INGEST`）留在封存用儲存貯體和台帳中。保留期限在[上線前確認專案](#上線前確認專案)的「保留期限的決定」中決定。

### 匯入的正式執行

首次執行通過之後，向正式環境磁碟區匯入之前，先看一遍[上線前確認專案](#上線前確認專案)中「對象」為「匯入」和「共通」的列。輸入與首次執行（步驟 3）形式相同，`runId` 用新值。與首次執行不同的地方如下。

- 把啟動的人和核准的人分開。`RequireSeparateApprover` 保持 `true`（預設值）。
- 先為匯入位置的父目錄設定權限（NTFS 風格為 ACL，UNIX 風格為所有者）和稽核（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)）。父目錄的 ACL 中沒有 Access Point 使用者時，匯入會以 `AccessDenied` 結束，且不建立任何內容。
- 匯入 S3 Glacier Flexible Retrieval 或 S3 Glacier Deep Archive 的物件時，把 `ApprovalValidityHours`（預設 24）設得比還原等待更長。等待太長會使核准過期，該檔案不會被複製（`NOT_APPROVED`，原因 `APPROVAL_EXPIRED`）。決定方法見[選擇依據與警告](#選擇依據與警告)。
- 把 `maxFiles` 從首次執行的 5 改為想匯入的件數（預設為 100）。

## 首次執行中的問題與對策

這是首次 dry run 和匯入的首次執行中出現過的問題。有因環境而起的（下面前 5 項）、匯入特有的（2 項），以及封存的移除與匯入共通的（最後 1 項）。這裡沒有的失敗見[故障時的處理](#故障時的處理)。

### 安裝 Python 與 `boto3`

`tools/verify_approval_chain.py` 會 import `boto3`，所以要用 `python3 -m pip install boto3` 安裝到執行它的 Python 中。在 macOS 上使用 Homebrew 的 Python 時，由於 PEP 668（把系統 Python 視為外部管理的規則），`pip install` 會被拒絕。請建立虛擬環境（`python3 -m venv .venv && .venv/bin/python -m pip install boto3`），再用 `.venv/bin/python tools/verify_approval_chain.py ...` 執行（2026-12-08，在 Homebrew 的 Python 3.15 上確認：沒有 `boto3` 時會出現 `ModuleNotFoundError: No module named 'boto3'`）。`tools/render_access_point_policy.py` import 的只有標準函式庫的 `argparse`、`json`、`sys`。

### Python 版本與 `sam build`

Lambda 函式的執行環境是 `python3.13`（`template.yaml` 的 `Globals`）。本機的 Python 版本是否適合 `sam build`，沒有確認過。本機沒有 Python 3.13 時，可以用 `sam build --use-container` 在容器中建置（需要 Docker。[Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html)，2026-12-08 確認）。

### 以 `ROLLBACK_COMPLETE` 結束的堆疊

用 `aws cloudformation describe-stack-events --stack-name <stack>` 讀取失敗原因，刪除堆疊，修正後重新執行。

### `sam deploy` 中 SSO 權杖過期

用 IAM Identity Center（SSO）的設定檔執行 `sam deploy` 時，有時會以 `Error when retrieving token from sso: Token has expired and refresh failed` 結束（SAM CLI 1.169.0，1 次。同一時刻 `aws sts get-caller-identity` 是成功的）。把短期憑證匯出到環境變數後重新執行，就通過了。

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### 保留著上次驗證的設定重新執行

步驟 1 的 `cp` 會覆寫既有的 `samconfig.toml`。如果不想原樣使用含有上次驗證值的 `samconfig.toml` 和 `.aws-sam/` 所在的程式碼目錄，可用 `sam build --build-dir <目錄> --cache-dir <目錄>` 和 `sam deploy --config-file <檔案>` 指定其他位置（2026-12-09，在不編輯儲存庫檔案的情況下通過，1 次。改變 `sam build` 的輸出位置時傳給 `sam deploy` 的範本指定，沒有確認過）。

### 匯入以 `AccessDenied` 結束，且沒有建立任何內容

在 NTFS 風格的磁碟區上，如果匯入位置父目錄的 ACL 中沒有 Access Point 使用者（或其群組），`CopyObject` 會被 `AccessDenied` 拒絕，檔案和目錄都不會建立（工作群組為 6/6，加入 AD 的為 7/7 被拒絕）。用 `icacls` 或 ONTAP REST 讀取父目錄的 ACL，加上具有修改權限的 ACE，再重新匯入（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)、[故障時的處理](#故障時的處理)）。

### 從 SSE-KMS 儲存貯體匯入時所有檔案都失敗

為 `IngestFunctionRole` 和 `IngestStateMachineRole` 兩者都加上該金鑰的 `kms:Decrypt`（[匯入的前提](#匯入的前提)）。

### 自己核准會得到 `APPROVAL_REFUSED`

因為 `RequireSeparateApprover` 的預設值是 `true`，與啟動者相同的主體做出的核准會被拒絕。封存中移除原檔案的執行（`dryRun=false`）也一樣（dry run 不做這項檢查）。一個人試用時，只在試用的堆疊上設為 `RequireSeparateApprover=false`（用於驗證。正式環境保持 `true`）。
## 參數的選擇

`template.yaml` 的參數有 37 個。按下面的順序決定。

1. 必須決定的 4 個（類別「必須」。組 1）。範本中沒有預設值
2. 選擇要使用的功能（下一節「按功能決定的參數」）。不使用的功能的參數，保持預設（空）
3. 確認是否可以保持預設（類別「可預設」的 17 個。「不應保持預設值的條件」）

| 類別 | 個數 | 含義 |
|---|---|---|
| 必須 | 4 | 沒有預設值。必須填入自己環境的值 |
| 可預設 | 17 | 保持預設值也可以部署並執行。需要重新審視的條件在「選擇方法」一列 |
| 有條件 | 16 | 只在使用該功能時才決定。不使用時，保持為空（或預設值） |

值寫在 `samconfig.toml` 的 `parameter_overrides` 中（[`samconfig.toml` 的寫法](#samconfigtoml-的寫法)）。參數的型別、預設值和約束，以 `template.yaml` 的 `Parameters` 為準。本 README 的表，是把這些內容按決定的順序排列而成。

各參數的查詢方法和選擇方法，在「各組的表」的組 1〜10 的表中。在 CloudFormation 控制檯部署時，會按相同的編號和順序以組的形式顯示（組名為英文）。AWS CLI 和 `sam deploy` 不顯示組，因此本 README 中各組的表就是它們的替代（`AWS::CloudFormation::Interface` 是隻有控制檯使用的鍵。[AWS 文件](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html)，2026-12-08 確認）。

### 按功能決定的參數

| 想做的事 | 需要決定的參數 | 不使用時 |
|---|---|---|
| 按最後存取時間（`selection=ATIME`）選擇。把所有者、組、模式和修改時間記錄到台帳 | 組 8 的 `VpcId`、`SubnetIds`，以及組 9 的 `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid`（這 3 項一起設定）。需要時再加 `OntapVerifySsl`、`OntapPathPrefix` | 全部保持為空。按修改時間（`MTIME`）選擇，不記錄屬性 |
| 處理超過 `LargeFileThresholdBytes`（預設 5 GiB）的檔案 | 組 10 的 `FargateImageUri`，以及組 8 的 `VpcId`、`SubnetIds`。需要時再加 `FargateAssignPublicIp`、`FargateCpu`、`FargateMemory`、`FargateTimeoutSeconds` | `FargateImageUri` 保持為空。超過閾值的檔案被排除在對象之外，計入結果的 `skipped` |
| 從 S3 儲存貯體匯入到磁碟區 | 組 7 的 `IngestSourceBucketName` | 保持為空。不建立匯入的狀態機器 |
| 儲存 2 份複本 | 組 2 的 `SecondCopyBucketName` | 保持為空。刪除之後，封存用儲存貯體中的物件是唯一的複本 |
| 用 KMS 加密封存用儲存貯體 | 組 2 的 `ArchiveBucketKmsKeyArn` | 保持為空。使用 SSE-S3 |
| 讓 `delete` 函式以外的主體驗證已簽名的核准記錄 | 組 4 的 `AuditPrincipalArn`（`ApprovalSigning=true` 時） | 保持為空 |

### 各組的表

表中的「查詢方法」是控制檯的路徑，或者 `aws` 和 ONTAP 的命令。「決定者」是角色，在不同的組織中可能由同一個人兼任。

#### 組 1：必須決定的 4 個（Access Point 與通知目標）

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | 必須 | String，無 | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | 控制檯：在 FSx for ONTAP 的頁面中，從「磁碟區」開啟對象 ONTAP 磁碟區，選擇「S3」後開啟 Access Point（[Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html)，2026-12-08 查閱）。CLI：`aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | 這不是需要選擇的值，而是把附加在封存源磁碟區上的 Access Point 的別名（`<名稱>-<隨機字元>-ext-s3alias`）完整貼上到末尾。條件有 3 個。`State` 為 `AVAILABLE`。網路源為 `Internet`。檔案系統使用者可以讀取並刪除對象檔案（建立之後不能更改）。匯入到 WINDOWS 使用者的 Access Point 時，要把這個使用者（或其所屬的組）放入存放位置的父目錄的 ACL（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)）。確認的命令和依據，在「選擇依據與警告」的 `AccessPointAlias` 中 | 儲存管理員。`AccessPointArn`（同一個 Access Point 的另一種寫法）、`ArchiveBucketName`（同一區域） |
| `AccessPointArn` | 必須 | String，無 | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | `AccessPointAlias` 一行的命令中的 `Arn`（`S3AccessPoint.ResourceARN`） | 同一個 Access Point 的 ARN（`arn:aws:s3:<區域>:<12 位>:accesspoint/<名稱>`）。IAM 需要兩種形式，如果只傳別名，部署能透過，但執行時會被拒絕 | 儲存管理員。`AccessPointAlias` |
| `ArchiveBucketName` | 必須 | String，無 | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | 這不是需要查詢的值，而是新取的名稱。是否未被使用，用 `aws s3api head-bucket --bucket <名稱>` 確認（返回 404，說明該名稱未被使用。403 表示存在該名稱的儲存貯體，而自己沒有權限）。命名規則：[General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)（2026-12-08 查閱） | 這是由堆疊建立的新儲存貯體的名稱（使用已有的名稱，部署會失敗）。名稱在同一分割槽的所有賬戶、所有區域中唯一。由 3〜63 個小寫字母、數字、句點和連字元構成，以 `-s3alias` 結尾的名稱保留給 Access Point 的別名，不能使用。儲存貯體建立在與 Access Point 相同的區域。即使刪除堆疊，儲存貯體也會保留（`DeletionPolicy: Retain`），因此請在確定組織的命名規則和保留期限之後再取名 | 基礎設施管理員。`AccessPointArn`、`ArchivePrefix`、`SecondCopyBucketName`、`IngestSourceBucketName` |
| `NotificationEmail` | 必須 | String，無 | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`；MaxLength 254 | 這不是需要查詢的值。使用所有核准者都能收到的目標（郵件分發列表） | 這是接收核准請求和執行結果的目標。SNS 的郵件訂閱在收件人點選確認連結之前不會生效，未經確認的訂閱會在 48 小時後刪除（[Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html)，2026-12-08 查閱）。堆疊建立的訂閱只有 1 個。要傳送給多個人時，在部署之後再新增訂閱。如果用個人的地址，該人不在時，沒有人會注意到核准請求 | 核准者所在的組織。`ApprovalTimeoutHours`、`ApprovalAlarmHours` |

#### 組 2：封存用儲存貯體與第 2 份複本

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | 可預設 | String，`data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | 這不是需要查詢的值 | 這是儲存貯體內的存放位置。使用以 `/` 結尾的 1 層以上的路徑（例如 `data/`、`archive/2026/`）。不要留空。IAM 允許讀取 `<ArchivePrefix>*`，因此留空會擴大到包含清單的整個儲存貯體，沒有 `/` 時 `data` 也會匹配 `database/`。儲存的鍵為 `<ArchivePrefix><runId>/<原來的鍵>` | 基礎設施管理員。`ArchiveBucketName` |
| `EnableArchiveVersioning` | 可預設 | String，`false` | AllowedValues: true, false | 這不是需要查詢的值 | 為 `false` 時，對同一個鍵的覆蓋寫入會變成對之前物件的刪除，在有最短保管期限的類別中，可能產生提前刪除的費用。鍵中包含 `runId`，因此通常的執行不會覆蓋同一個鍵。希望保留版本，以便從誤覆蓋中恢復時，設為 `true`。保管量會增加，並且版本在有權限時也可以刪除，因此不能代替 Object Lock。`false` 時，範本不是把版本控制設為「從未啟用」，而是設為 `Suspended`（暫停）（`aws s3api get-bucket-versioning` 返回 `Suspended`）。在這種狀態下呼叫 `DeleteObject`，會加上版本 ID 為 `null` 的刪除標記，該鍵就讀取不到了。與 `true` 時的刪除標記不同，之前的版本不會保留（2026-12-08，1 次。確認了 `Suspended` 的返回，以及刪除之後的列表中只能看到 `null` 的刪除標記。沒有用覆蓋寫入試過）。要保留版本，請設為 `true` | 安全負責人和基礎設施管理員。`ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | 有條件 | String，空（SSE-S3） | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<別名> --query KeyMetadata.Arn --output text`（[KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html)，2026-12-08 查閱）。使用與儲存貯體相同區域的金鑰 | 為空是 SSE-S3，有值是 SSE-KMS。需要審計金鑰的使用、希望透過禁用金鑰使資料不可讀，或者組織的規程要求 KMS 時，才指定。傳入的不是別名，而是金鑰的 ARN（`key/<ID>`）（因為 IAM 的語句用 ARN 指向金鑰）。會產生金鑰的月費和 KMS 請求的費用。單價請在 [AWS KMS 的定價](https://aws.amazon.com/kms/pricing/)中，按區域和日期確認 | 安全負責人。`EnableArchiveVersioning`、`IngestSourceBucketName`（與匯入源儲存貯體的 KMS 不同） |
| `SecondCopyBucketName` | 有條件 | String，空（不建立） | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`，區域用 `aws s3api get-bucket-location --bucket <名稱>` | 為空時，刪除之後的複本只有封存用儲存貯體中的 1 份（核准通知中會這樣寫明）。有值時，也會複製到同一區域的另一個已有儲存貯體，並進行同樣的核對。不能使用其他區域（從 Access Point 直接複製到其他區域的儲存貯體時是 `AccessDenied`。「限制與未確認事項」）。只有在因故障或誤刪的需要而要求儲存 2 份複本時才指定。儲存貯體需要事先建立（堆疊不會建立） | 資料所有者和安全負責人。`ArchiveBucketName`（使用不同的儲存貯體） |

#### 組 3：選擇檔案的條件

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | 可預設 | Number，`131072`（128 KiB） | 0 以上 | 這不是需要查詢的值。磁碟區中小檔案的數量，在已掛載的主機上用 `find <掛載點> -type f -size -128k -print -quit` 等命令檢視有無 | 小於該值的檔案不會被選中。S3 Standard-IA、S3 One Zone-IA 和 S3 Glacier Instant Retrieval 對每個物件最低按 128 KB 計費，S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 則對每個物件增加 40 KB 的中繼資料（[S3 儲存類別的比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)）。在小檔案很多的磁碟區上，數量 × 40 KB 可能比實際資料還大。每次執行時，可以用啟動時輸入的 `minSizeBytes` 降低 | 資料所有者。`storageClass`（啟動時的輸入） |
| `ExcludePatterns` | 可預設 | CommaDelimitedList，VM 磁碟映像、DB 的資料和日誌、表格式中繼資料共 16 個模式（全文見 `template.yaml`） | 無 | 在已掛載的主機上，按副檔名檢視磁碟區中有哪些種類的檔案（例如 `find <掛載點> -type f -name '*.parquet' -print -quit`）。哪個應用會讓哪個目錄保持開啟狀態，請詢問應用的負責人 | 預設值是起點，不是完整的清單。請根據自己的環境，補充持續寫入的檔案，以及與其他檔案一體才有意義的檔案（例如 `*.parquet`）的型別。**如果在堆疊的參數中寫入值，預設的清單會被替換**（不會追加）。只有磁碟區中完全沒有這類檔案時，才可以設為空。新增的方法，見「選擇依據與警告」的 `ExcludePatterns` | 資料所有者和應用負責人。`ExcludePrefixes` |
| `ExcludePrefixes` | 可預設 | CommaDelimitedList，空 | 無 | 因保全（法律保留）、審計、爭議中等原因不能觸碰的資料夾，向資料所有者和法務詢問後列成清單 | 用逗號列出不能觸碰的資料夾的字首（例如 `legal-hold/`）。堆疊中的值始終有效，啟動時的輸入只能追加，不能去除。是否屬於保全對象，由使用者的法務判斷，本模式不能代替。如果存在保全對象，就不要保持為空 | 資料所有者。`ExcludePatterns` |
| `LargeFileThresholdBytes` | 可預設 | Number，`5368709120`（5 GiB） | 1048576〜5368709120 | 這不是需要查詢的值。Lambda 的讀取速度，用較小的 `maxFiles` 執行 1 次 `dryRun=true`，根據 `record` 函式的耗時估算 | 超過該值的檔案由 Fargate 處理。`FargateImageUri` 為空時，這些檔案被排除在對象之外，計入 `skipped`。預設值是一次 `CopyObject` 的上限。Lambda 在 15 分鐘時被中止，因此如果 1 個讀取的速度 × 900 秒小於該值，就調低（一次測量中，5.3 GB 用了 69.8 秒，約 76 MB/s）。範圍是 1 MiB〜5 GiB | 基礎設施管理員。`FargateImageUri`、`FargateCpu`、`FargateMemory` |

#### 組 4：核准與職責分離

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | 可預設 | String，`true` | AllowedValues: true, false | 這不是需要查詢的值 | 為 `true` 時，執行刪除的執行需要啟動者的 ARN（`requestedBy`），核准者是同一主體時會被拒絕。正式環境保持 `true`。`false` 用於驗證，允許啟動者自己核准。該值是呼叫方的申報，實際的主體要用 CloudTrail 確認。只有把啟動和核准的 IAM 角色分開，才算實現了職責分離 | 安全負責人。`ApprovalSigning`、`requestedBy`（啟動時的輸入） |
| `ApprovalSigning` | 可預設 | String，`true` | AllowedValues: true, false | 這不是需要查詢的值 | 為 `true` 時，每次核准都用 KMS 的非對稱金鑰簽名，並在刪除之前驗證。可以在刪除之前檢測到對台帳和清單的改寫。費用是 1 個金鑰，以及 `Sign` 和 `Verify` 的請求（單價請在 [AWS KMS 的定價](https://aws.amazon.com/kms/pricing/)中確認）。`false` 不建立金鑰，也檢測不到核准記錄的篡改。正式環境是否設為 `false`，由組織決定。簽名金鑰即使刪除堆疊也會保留，月費會持續產生（[簽名金鑰的儲存](#簽名金鑰的儲存)）。`true` → `false` → `true` 切換後，會新建簽名金鑰，切換之前核准的匯入全部被 `APPROVAL_SIGNATURE_INVALID` 拒絕（2026-12-08，2 次執行的全部 10 個檔案）。請在沒有等待核准的執行時切換，已核准但尚未執行的匯入和刪除，要從核准重新開始（[簽名金鑰的儲存](#簽名金鑰的儲存)） | 安全負責人。`AuditPrincipalArn`、`RequireSeparateApprover` |
| `AuditPrincipalArn` | 有條件 | String，空（可以驗證的只有 delete 函式的角色） | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <名稱> --query Role.Arn --output text` | 這是執行 `tools/verify_approval_chain.py` 的審計用 IAM 角色（或使用者）的 ARN。只允許 `kms:Verify` 和 `kms:GetPublicKey`，不附加 `kms:Sign`。不要傳入 assumed-role 的會話 ARN。金鑰策略會點名這個 ARN，所以要在部署之前建立角色（[核准者角色與啟動者角色的範例](#核准者角色與啟動者角色的範例)）。`ApprovalSigning=false` 時會被忽略 | 審計負責人。`ApprovalSigning` |
| `ApprovalTimeoutHours` | 可預設 | Number，`72` | 1〜720 | 詢問核准者，最晚什麼時候可以響應 | 範圍為 1〜720。核准的等待超過該時間時，執行會以 `States.Timeout` 結束，不會刪除任何內容（用 1 小時確認過）。跨越連休的維運要設長，當天就要決定的維運要設短 | 核准者所在的組織。`ApprovalAlarmHours`（要比它小）、`NotificationEmail` |
| `ApprovalValidityHours` | 可預設 | Number，`24` | 1〜720 | 根據數量和 `MapConcurrency`，估算核准之後的刪除所需時間（256 KiB 的檔案 1,000 個的執行，`MapConcurrency=1` 時整體為 69 分 10 秒，10 時為 7 分 7 秒。包含核准的等待，各 1 次的值） | 範圍為 1〜720。這是從核准到刪除完成的允許時間。太短時，核准會在刪除完成之前失效，剩下的會回到 `VERIFIED`，需要重新核准。太長時，核准之後停止執行的情況下，已核准的條目保持有效的時間會變長。匯入時，S3 Glacier 的還原等待也包含在這個時間中。預設的 24 對 S3 Glacier Deep Archive 的 `Bulk` 不夠。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5` 匯入 5 個檔案時，還原在 3 小時 1 分〜3 小時 11 分完成，執行的整體為 3 小時 30 分 26 秒。此時 `ApprovalValidityHours=1` 為 5/5 `APPROVAL_EXPIRED`，24 為 5/5 `INGEST_VERIFIED`（2026-12-09，各 1 次）。S3 Glacier Deep Archive 的 `Bulk`、`ApprovalValidityHours=72`、`MapConcurrency=5` 時，執行耗時 36 小時 31 分 36 秒，結果為 5/5 `INGEST_VERIFIED`。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=1`、24 序列執行 5 個檔案，耗時 17 小時 31 分 14 秒（2026-12-10，各 1 次。[追加確認的結果](#追加確認的結果)）。以 `Standard` 以下的取回方式匯入時，請設為比還原所需時間加上 `RestorePollMinutes` 的延遲更長的時間。依據是 1 個環境的各 1 次觀測，不是一般規律（[匯入](#匯入)）。依據見「選擇依據與警告」的 `ApprovalValidityHours` | 安全負責人和維運負責人。`MapConcurrency`、`ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | 可預設 | Number，`24` | 1〜720 | 這不是需要查詢的值 | 範圍為 1〜720。核准請求等待回答超過該時間時，`ApprovalPendingAlarm` 會觸發。要比 `ApprovalTimeoutHours` 小（如果更大，會在警示之前因逾時而結束）。測量每 15 分鐘一次，因此即使設為不到 1 小時，也只會以 15 分鐘為單位響應 | 維運負責人。`ApprovalTimeoutHours`、`NotificationEmail` |

#### 組 5：並行度與恢復的等待

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `MapConcurrency` | 可預設 | Number，`1` | 1〜1000 | 在執行期間檢視 CloudWatch 的檔案系統指標 `DataReadBytes` 和 `NetworkThroughputUtilization`，以及業務客戶端的延遲 | 這是同時處理的檔案數，封存和恢復都會使用。每個檔案會被讀取 2 次，並且同一個磁碟區還要承接業務的讀寫，所以預設為 1。提高之前，請先測量對業務的影響。實測值，以及達到 Lambda 併發執行數上限時的行為，見「選擇依據與警告」的 `MapConcurrency` 和[並行度的決定方法](#並行度的決定方法)。匯入時使用 S3 Glacier 的 `Standard` 以下的還原時，保持 1 的話會逐個檔案等待還原（5 個檔案的序列執行耗時 17 小時 31 分 14 秒，見[匯入](#匯入)）。提高之後，還原請求會同時發出（`MapConcurrency=5` 時 5 個請求在 2 秒之內發出，3 小時 1 分〜3 小時 11 分完成。2026-12-09，2 個堆疊各 1 次）。與核准有效期的關係，見 `ApprovalValidityHours` 的行 | 維運負責人和儲存管理員。`ApprovalValidityHours`、`RestorePollMinutes` |
| `RestorePollMinutes` | 可預設 | Number，`30` | 1〜720 | AWS 的記載：S3 Glacier Flexible Retrieval 的 `Expedited` 為 1〜5 分鐘，`Standard` 為 3〜5 小時，`Bulk` 為 5〜12 小時。S3 Glacier Deep Archive 的 `Standard` 在 12 小時以內，`Bulk` 在 48 小時以內（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查閱） | 範圍為 1〜720。這是確認還原是否完成的間隔。太短會增加狀態轉換，太長會延遲發現完成。還原數分鐘即可完成的 `Expedited` 設短一些，需要數小時的 `Standard`、`Bulk` 和 S3 Glacier Deep Archive 則設為預設值以上。相對於 `RestoreMaxWaitHours` 過短的值，會在建立和更新堆疊的時點被拒絕（範本的 `Rules` 的 `RestorePollMinutes1FitsRestoreMaxWaitHours` 到 `RestorePollMinutes7FitsRestoreMaxWaitHours`。在 CloudFormation 本體中的評估，還沒有確認）。被拒絕的組合是：`1` 分鐘時 `RestoreMaxWaitHours` 為 24 以上，`2` 分鐘時為 48 以上，`3` 分鐘時為 72 以上，`4` 分鐘時為 96 以上，`5` 分鐘時為 120 以上，`6` 分鐘時為 143 以上，`7` 分鐘時為 167 以上。`8` 分鐘以上可以接受到 168 小時。以 `Expedited` 設短間隔時，也要降低 `RestoreMaxWaitHours`（例：`RestorePollMinutes=1` 和 `RestoreMaxWaitHours=6`）。在沒有 `Rules` 的版本的堆疊中，更新可以透過，最初的恢復（`restore` 的 `select`）會以 `InvalidConfiguration` 失敗。2026-12-08，用 `RestorePollMinutes=1` 和 `RestoreMaxWaitHours=72` 確認了 1 次，執行在開始 1 秒後失敗（`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`）。執行時的拒絕（`restore` 和 `ingest` 的 `select`），與 `Rules` 分開保留（[能放入歷史上限的最小值](#還原等待的間隔)）。實測的等待時間見「選擇依據與警告」的 `RestorePollMinutes` | 維運負責人。`RestoreMaxWaitHours`、`tier`（恢復的輸入） |
| `RestoreMaxWaitHours` | 可預設 | Number，`72` | 1〜168 | 在 [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)（2026-12-08 查閱）中，確認所用儲存類別和 `tier` 的還原時間 | 範圍為 1〜168。這是等待的上限，超過的條目會報告為 `RESTORE_TIMEOUT`。AWS 的記載是 S3 Glacier Deep Archive 的 `Standard` 在 12 小時以內，`Bulk` 在 48 小時以內，72 相當於在這 48 小時上加了餘量。不使用 Deep Archive 的 `Bulk` 時可以調低 | 維運負責人。`RestorePollMinutes`、`storageClass`（啟動時的輸入） |

#### 組 6：日誌與資料分類

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `DataClassification` | 可預設 | String，`RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | 在組織的資料分類表中確認原始資料的分類 | 這是寫入清單、結果和核准記錄中的分類標籤。台帳和清單中包含檔案路徑，而路徑中可能包含個人姓名或專案的識別符號，所以預設為 `RESTRICTED`。原始資料的分類不同時，與之保持一致。可選的值有 `INTERNAL`、`RESTRICTED`、`HIGHLY_RESTRICTED`（面向企業），以及 `CUI`、`CONFIDENTIAL`（面向公共部門）（定義在 `shared/data_classification.py`）。決定分類的是使用者 | 資料所有者。`ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | 可預設 | Number，`90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | 確認組織的日誌保留規程 | 這是堆疊建立的所有日誌組的保留天數。只能指定 CloudWatch Logs 接受的值（1、3、5、7、14、30、60、90、120、150、180、365、400、545、731、1096、1827、2192、2557、2922、3288、3653。[PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html)，2026-12-08 查閱） | 維運負責人。`StateMachineLogLevel` |
| `StateMachineLogLevel` | 可預設 | String，`ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | 這不是需要查詢的值 | 從 `ERROR`（僅失敗）、`ALL`（全部）、`FATAL`、`OFF` 中選擇。執行的資料（檔案的鍵），在任何級別下都不會進入日誌。僅在調查期間設為 `ALL`，並考慮日誌量與 `LogRetentionInDays` 的平衡 | 維運負責人。`LogRetentionInDays` |

#### 組 7：匯入處理（可選）

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | 有條件 | String，空（不建立匯入） | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`，區域用 `aws s3api get-bucket-location --bucket <名稱>`，加密用 `aws s3api get-bucket-encryption --bucket <名稱>` | 為空時，不建立匯入的狀態機器。有值時，只允許對該 1 個儲存貯體進行讀取和還原請求。對 Access Point 的 `CopyObject` 只限同一區域，因此源儲存貯體也在同一區域（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-12-08 查閱）。不能指定封存用儲存貯體（狀態機器會拒絕）。SSE-KMS 的儲存貯體，在部署之後要把該金鑰的 `kms:Decrypt` 同時新增給 `IngestFunctionRole` 和 `IngestStateMachineRole`。只修正其中一個，失敗只會移到下一個階段（2026-12-10，[追加確認的結果](#追加確認的結果)）。部署之後，要重新生成 Access Point 的策略，使其包含匯入的角色。匯入到 NTFS 樣式的磁碟區時，檔案的所有者是 Access Point 的 WINDOWS 使用者，ACL 繼承自存放位置的父目錄。源物件的 `file-owner` 等中繼資料不會反映到所有者和 ACL，`reapply.sh` 用於 NFS（在 NTFS 的磁碟區上執行時的行為沒有測量）。步驟和測量的結果，在[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)中 | 資料所有者和儲存管理員。`ArchiveBucketName`（使用不同的儲存貯體）、Access Point 的策略（重新生成） |

#### 組 8：ONTAP REST 與 Fargate 共用的網路（可選）

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `VpcId` | 有條件 | String，空（不建立 ONTAP REST 和 Fargate） | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | 使用 ONTAP REST 或 Fargate 時指定。值只有 1 個，兩者共用。到 ONTAP 管理端點的路徑，來自檔案系統所在的 VPC，因此指定該 VPC | 基礎設施管理員。`SubnetIds`、`OntapSecretArn`、`FargateImageUri` |
| `SubnetIds` | 有條件 | CommaDelimitedList，空 | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | 用 `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"` 檢視檔案系統的子網，用 `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` 檢視路由目標 | 用逗號分隔，寫入 `VpcId` 中的 1 個以上的子網。ONTAP REST 的函式和 Fargate 的任務使用相同的子網。ONTAP REST 的函式除了管理端點之外，還需要通往 Secrets Manager 和 S3 的路徑（NAT 閘道器或 VPC 端點）。Fargate 的路徑見 `FargateAssignPublicIp` 一行。兩者都使用時，選擇有 NAT 的私有子網。理由見「選擇依據與警告」的 `SubnetIds` 和[網路的前提](#網路的前提) | 基礎設施管理員。`VpcId`、`FargateAssignPublicIp` |

#### 組 9：ONTAP REST API（可選。3 項一起決定）

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | 有條件 | String，空 | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <名稱> --query ARN --output text`。使用包含末尾 `-XXXXXX` 的完整 ARN（[describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html)，2026-12-08 查閱） | 值是 JSON 的 `{"username": "...", "password": "..."}`。確認是用 ONTAP 檔案系統整體的管理員 `fsxadmin` 進行的。只讀的 REST 角色是否足夠，沒有測量。放入管理員使用者時，請向核准者說明理由和範圍。每個檔案系統建立 1 個，並在標籤（`FileSystemId`）中寫明它屬於哪個檔案系統。不要重複傳送認證失敗的值。理由和傳遞密碼的方法，見「選擇依據與警告」的 `OntapSecretArn` | 儲存管理員。`OntapManagementIp`、`VolumeUuid`、`VpcId` |
| `OntapManagementIp` | 有條件 | String，空 | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | 控制檯：檔案系統詳情的「Administration」選項卡中有管理端點的 DNS 名稱和 IP 地址（[Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html)，2026-12-08 查閱）。CLI：`aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | 這是檔案系統的管理端點（不是 SVM 的）的 IPv4 地址或 DNS 名稱。在附加到檔案系統 ENI 的安全組中，允許來自 ONTAP REST 函式的安全組的 TCP 443（ONTAP REST API 使用 TCP 443。[Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html)，2026-12-08 查閱）。堆疊建立的安全組的 ID，在輸出 `OntapRestSecurityGroupId` 中。在 WINDOWS 使用者的 Access Point 上，進行 ONTAP 的審計和 ACL 的回讀的工作，也使用同一個管理端點，但與堆疊的函式是不同的工作（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)） | 儲存管理員。`OntapSecretArn`、`VolumeUuid`、`OntapVerifySsl` |
| `VolumeUuid` | 有條件 | String，空 | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`。`fsvol-ID` 是 `AccessPointAlias` 一行的命令中的 `Volume`。在 VPC 內的主機上，也可以透過 ONTAP REST 獲取：`GET /api/storage/volumes?name=<磁碟區名>&fields=uuid`（參考：[NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)） | 這是附加了 Access Point 的磁碟區的 UUID。不是以 `fsvol-` 開頭的 ID，而是 8-4-4-4-12 的十六進位制。如果填入其他磁碟區的 UUID，選擇的結果會為空，原因很難看出來 | 儲存管理員。`AccessPointAlias`、`OntapManagementIp` |
| `OntapPathPrefix` | 有條件 | String，空 | 無 | 這不是需要查詢的值 | 這是 Access Point 的根所對應的磁碟區內路徑。空表示磁碟區的根，已確認的組態全部為空。非空的情況沒有測量 | 儲存管理員。`VolumeUuid` |
| `OntapVerifySsl` | 有條件 | String，`false` | AllowedValues: true, false | AWS 的記載：ONTAP REST API 要麼禁用 TLS 驗證，要麼信任 AWS 的 CA 證書包（`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<區域>.pem`）（[Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api)，2026-12-08 查閱） | 為 `false` 時，會透過不認證對端的連線傳送 ONTAP 的憑證（路徑在 VPC 內）。`true` 在當前的部署中不能使用（因為範本不會把證書傳給函式）。保持 `false`，並收窄 `OntapRestSecurityGroup` 的出站目標和金鑰的權限。正式環境選擇哪一種，由組織的安全判斷決定。`true` 不能使用的依據，見「選擇依據與警告」的 `OntapVerifySsl` | 安全負責人。`OntapManagementIp` |

#### 組 10：Fargate（可選）

| 名稱 | 類別 | 型別與預設值 | 約束 | 查詢方法 | 選擇方法 | 決定者，以及需要一起決定的專案 |
|---|---|---|---|---|---|---|
| `FargateImageUri` | 有條件 | String，空（不建立 Fargate） | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | 已 push 的映象：`aws ecr describe-images --repository-name <倉庫名> --query "imageDetails[].[imageTags,imageDigest]"`。URI 為 `<賬戶>.dkr.ecr.<區域>.amazonaws.com/<倉庫>:<標籤>` 或 `...@sha256:<摘要>` | 為空時不建立 Fargate，超過 `LargeFileThresholdBytes` 的檔案被排除在對象之外。有值時，這些檔案由 Fargate 處理。比起標籤，推薦 `<倉庫的 URI>@sha256:<摘要>` 的形式。映象按 arm64 構建（[Fargate 的映象](#fargate-的映象)）。推薦的理由和摘要的獲取方法，見「選擇依據與警告」的 `FargateImageUri` | 基礎設施管理員。`VpcId`、`SubnetIds`、`LargeFileThresholdBytes`、`FargateCpu`、`FargateMemory` |
| `FargateAssignPublicIp` | 有條件 | String，`DISABLED` | AllowedValues: ENABLED, DISABLED | 子網的路由目標：`aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`（`0.0.0.0/0` 的目標是 `igw-` 則為公有子網，`nat-` 則為經由 NAT） | 任務需要有可以獲取映象、並能呼叫 S3 和 DynamoDB 的路徑（AWS 的記載：獲取映象需要通往網際網路的路徑，或 ECR 的 VPC 端點。[task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)，2026-12-08 查閱）。`ENABLED` 在公有子網中分配公有 IP。`DISABLED` 在私有子網中經由 NAT 閘道器。只用 VPC 端點封閉的組態，本模式沒有確認 | 基礎設施管理員和安全負責人。`SubnetIds`、`FargateImageUri` |
| `FargateCpu` | 有條件 | String，`2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | 這不是需要查詢的值 | 從 `1024`、`2048`、`4096`、`8192`、`16384` 中選擇。測量過的組態是 2048（2 vCPU）和 `FargateMemory=8192`（arm64），檔案為 5.5 GiB 和 51 GiB。沒有可作為更改依據的測量 | 基礎設施管理員。`FargateMemory` |
| `FargateMemory` | 有條件 | String，`8192` | AllowedPattern: `^[0-9]{4,6}$` | 這不是需要查詢的值 | 這是以 MiB 為單位的整數。與 `FargateCpu` 的組合由 ECS 的表決定：1024 為 2048〜8192（以 1024 為步長），2048 為 4096〜16384（以 1024 為步長），4096 為 8192〜30720（以 1024 為步長），8192 為 16384〜61440（以 4096 為步長），16384 為 32768〜122880（以 8192 為步長）。組合不匹配時，TaskDefinition 的建立會被拒絕（[Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html)，2026-12-08 查閱） | 基礎設施管理員。`FargateCpu` |
| `FargateTimeoutSeconds` | 有條件 | Number，`7200` | 300〜86400 | 實測最大檔案的耗時（51 GiB 的雜湊計算和複製，在 2 vCPU、8 GiB 的 Fargate 上，從開始到核准請求為 13 分鐘） | 範圍為 300〜86400。這是 Fargate 的 1 個任務（1 個檔案的雜湊計算和複製，或恢復和核對）的上限。設為最大檔案耗時的數倍。逾時屬於重試的對象 | 維運負責人。`LargeFileThresholdBytes`、`FargateCpu` |

### 選擇依據與警告

這是「各組的表」中「選擇方法」一列放不下的依據與警告。按與表中的行相同的名稱分項書寫。

- `AccessPointAlias`：網路源用 `aws s3control get-access-point --account-id <12 位> --name <名稱> --query NetworkOrigin` 確認。VPC 源的 Access Point 會拒絕不經過該 VPC 的 VPC 端點的請求，所以在 VPC 之外執行的函式無法透過（[Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html)，2026-12-08 查閱）。檔案系統使用者在建立之後不能更改。選擇方法見 [Access Point 的檔案系統使用者](#access-point-的檔案系統使用者)
- `ExcludePatterns`：只寫 1 個，會使 VM 磁碟映像和資料庫檔案的保護失效。新增時，要接在 `template.yaml` 中預設清單的全部內容之後書寫，或者使用啟動時的輸入 `excludePatterns`（只能追加）。分隔符是逗號，不能寫含有逗號的名稱
- `ApprovalValidityHours`：匯入會在還原完成時再次確認核准。還原的等待很長時，核准會過期，該檔案不會被複制（`NOT_APPROVED`，理由 `APPROVAL_EXPIRED`）。AWS 的記載是 S3 Glacier Deep Archive 的 `Bulk` 在 48 小時以內，`Standard` 在 12 小時以內（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查閱）。匯入的 `tier` 預設為 `Bulk`，因此要把 `ApprovalValidityHours` 設為比 48 更長的值（例如 72），或者把匯入的 `tier` 設為 `Standard`。AWS 的記載是通常的耗時（`Bulk` 通常在 48 小時以內，`Standard` 通常在 12 小時以內），並不是上限的保證。該值是同時用於封存刪除有效期的共用參數，所以調高之後，核准之後停止執行的情況下，已核准的條目保持有效的時間也會變長。被拒絕的條目會保留在結果 JSON 的 `approvalExpired` 和台帳的 `notCopiedReason=APPROVAL_EXPIRED` 中。還原的費用已經付出，所以要調高 `ApprovalValidityHours`，重新進行匯入。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5`、`RestorePollMinutes=30` 匯入 5 個 256 KiB 的物件時，從還原請求到完成為 3 小時 1 分〜3 小時 11 分（2026-12-09，ap-northeast-1，2 個堆疊各 1 次。AWS 的記載是 3〜5 小時。[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查閱）。執行發現完成的是每 30 分鐘的確認，最長在還原完成之後 28 分 34 秒。從核准到執行結束為 3 小時 30 分 26 秒，`ApprovalValidityHours=1` 時 5/5 為 `APPROVAL_EXPIRED`，24 時 5/5 為 `INGEST_VERIFIED`。還原的費用，在過期時也已經付出。以 `Standard` 以下的取回方式匯入時，請把 `ApprovalValidityHours` 設為比還原所需時間加上 `RestorePollMinutes` 的延遲更長的時間。以 `MapConcurrency=1` 序列執行 5 個檔案，整體耗時 17 小時 31 分 14 秒，在 `ApprovalValidityHours=24` 之內，結果為 5/5 `INGEST_VERIFIED`。S3 Glacier Deep Archive、`MapConcurrency=5`、`ApprovalValidityHours=72` 時，`Standard` 耗時 8 小時 30 分 35 秒，`Bulk` 耗時 36 小時 31 分 36 秒，都是 5/5 `INGEST_VERIFIED`（2026-12-10，各 1 次。[追加確認的結果](#追加確認的結果)）。該值的依據是 1 個環境的觀測，不是一般規律
- `MapConcurrency`：在 128 MBps 的檔案系統上處理 4 個 2 GiB 的檔案，同時從另一個 NFS 客戶端對同一個磁碟區讀取 4 KiB，其延遲在 `MapConcurrency=4` 時為 p99 554 ms，在 1 時為 p99 2.7 ms（各 1 次）。256 KiB 的檔案很多時，設為 10 使整體耗時從 69 分鐘縮短到 7 分鐘。達到賬戶的 Lambda 併發執行數上限時，會對 `Lambda.TooManyRequestsException` 最多重試 3 次，用盡重試的條目變為 `FAILED`。匯入時等待 S3 Glacier 的還原的話，`MapConcurrency=1` 會逐個檔案依次等待，所以整體耗時約為還原時間乘以檔案數。`MapConcurrency=4` 時，4 個還原請求在 0.2 秒內發出，第 5 個檔案等待空出的名額（2026-12-08，S3 Glacier Flexible Retrieval 的 `Standard`，1 次）
- `RestorePollMinutes`：實測的等待時間（均為 1 次）是，S3 Glacier Flexible Retrieval 的 `Standard` 第 1 個為 3 小時 10 分鐘，`Bulk` 為 5 小時 28 分鐘，S3 Glacier Deep Archive 的 `Standard` 約為 8 小時 21 分鐘。AWS 的記載是，S3 Glacier Flexible Retrieval 的 `Expedited` 為 1〜5 分鐘，`Standard` 為 3〜5 小時，`Bulk` 為 5〜12 小時，S3 Glacier Deep Archive 的 `Standard` 在 12 小時以內，`Bulk` 在 48 小時以內（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查閱）
- `SubnetIds`：即使把 Lambda 連線到公有子網，也無法存取網際網路（[Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html)，2026-12-08 查閱）。如果為了 Fargate 而選擇公有子網（`FargateAssignPublicIp=ENABLED`），同一子網中的 ONTAP REST 函式就無法到達 Secrets Manager 和 S3。這是因為連線到公有子網的 Lambda 的 ENI 不會分配公有 IP
- `OntapSecretArn`：本模式使用的 ONTAP REST API，只有讀取磁碟區中檔案的列表和屬性（`/api/storage/volumes/{uuid}/files`）。ONTAP 的管理使用者可能因認證失敗的反覆發生而被鎖定。次數請在 ONTAP 的文件中確認。為了不讓密碼留在命令歷史中，從檔案（權限 600）傳入（[部署前收集值的命令](#部署前收集值的命令)的 5）
- `OntapVerifySsl`：設為 `true` 時，管理端點的證書不是由公共 CA 簽名，所以驗證失敗，會在選擇階段停止（在實際環境中確認）。函式中有讀取環境變數 `ONTAP_CA_CERT_PATH` 所指證書的實現，但該範本中沒有把證書傳給函式的設定
- `FargateImageUri`：該映象的任務會把超過 5 GiB 的檔案的檢查總和寫入台帳，而這個值是刪除的依據。標籤可以被改指到另一個映象。摘要用 `aws ecr describe-images --repository-name <倉庫> --image-ids imageTag=<標籤> --query 'imageDetails[0].imageDigest' --output text` 獲取。用標籤指定時，要把 ECR 倉庫的標籤設為不可變（immutable）。範本只接受帶標籤或 digest 的引用

### 需要一起決定的組合

下面的組合，在範本的 `Rules` 中設定了規則，使 CloudFormation 在部署之前就拒絕。`Rules` 的評估，在 cfn-lint 和 SAM 的轉換中確認過，但在 CloudFormation 本身中是否被評估，沒有確認。

| 組合 | 檢查 | 失敗時 CloudFormation 的顯示（英文） |
|---|---|---|
| 使用 ONTAP REST 或 Fargate | 只要設定了 `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid`、`FargateImageUri` 中的任何一個，`VpcId` 就不能為空 | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| ONTAP REST 的 3 項 | 只要設定了 `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid` 中的任何一個，3 個都要設定 | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| 第 2 份複本 | `SecondCopyBucketName` 與 `ArchiveBucketName` 不同 | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| 匯入源 | `IngestSourceBucketName` 與 `ArchiveBucketName` 不同 | `IngestSourceBucketName must not be the archive bucket.` |
| 字首 | `ArchivePrefix` 不是 `manifests/` | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| 還原等待的間隔 | `RestorePollMinutes` 為 1〜7 時，`RestoreMaxWaitHours` 在該間隔下能放入歷史上限的範圍內（1 分鐘為 23 以下，2 分鐘為 47 以下，3 分鐘為 71 以下，4 分鐘為 95 以下，5 分鐘為 119 以下，6 分鐘為 142 以下，7 分鐘為 166 以下。8 分鐘以上到 168） | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |
| Fargate 的 CPU 與記憶體 | 各 `FargateCpu` 對應的 `FargateMemory`（MiB）。1024 為 2048〜8192，2048 為 4096〜16384（到這裡以 1024 為步長），4096 為 8192〜30720（以 1024 為步長），8192 為 16384〜61440（以 4096 為步長），16384 為 32768〜122880（以 8192 為步長）（[Amazon ECS 的 Task CPU and memory](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html)，2026-12-08 確認） | `For FargateCpu <n>, FargateMemory must be one of: …（MiB）.` |

`Rules` 無法檢查的組合，用表中的「選擇方法」來確認。

| 組合 | 需要確認的事項 |
|---|---|
| `ApprovalAlarmHours` 與 `ApprovalTimeoutHours` | 讓 `ApprovalAlarmHours` 小於 `ApprovalTimeoutHours`（設為相等或更大時，會在警示之前因逾時而結束） |
| `SubnetIds` 與 `VpcId` | `SubnetIds` 要使用 `VpcId` 中的子網。設定了 `VpcId` 之後，也要設定 1 個以上的 `SubnetIds`。保持為空時，沒有可以放置 ONTAP REST 函式和 Fargate 任務的子網（`cfn-lint` 會對空值給出警告。部署中的結果，沒有確認） |
| `ApprovalValidityHours` 與刪除的耗時 | 設得比核准之後刪除完成所需的時間更長 |
| `FargateAssignPublicIp` 與子網 | 與子網的種類（公有，還是經由 NAT）保持一致 |
| `AccessPointAlias` 與 `AccessPointArn` | 使用同一個 Access Point 的 2 種寫法。IAM 兩者都需要，只有一個時，部署能透過，但執行時會被拒絕 |

### 不應保持預設值的條件

- `ExcludePatterns`：磁碟區中有預設的 16 個模式之外的「持續寫入的檔案」或「與其他檔案一體的檔案」時（例如 `*.parquet`）
- `ExcludePrefixes`：存在保全（法律保留）對象的資料夾時
- `DataClassification`：原始資料的分類與 `RESTRICTED` 不同時
- `MapConcurrency`：磁碟區還在承接業務讀寫期間，保持為 1
- `RequireSeparateApprover` 與 `ApprovalSigning`：正式環境保持 `true`
- `ApprovalTimeoutHours`：向核准者確認，是否與核准者可以響應的時間一致
- `EnableArchiveVersioning`：希望能從覆蓋或誤刪中恢復核准記錄和複本時，設為 `true`

### 部署前收集值的命令

```bash
# 1. Access Point: 別名、ARN、狀態、所附加的磁碟區、檔案系統使用者
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. 網路源（必須是 Internet）
aws s3control get-access-point --account-id <12 位的賬戶 ID> --name <Access Point 的名稱> --query NetworkOrigin
# 3. 磁碟區: UUID、安全樣式、快照與分層的設定、junction path、檔案系統
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. 檔案系統: VPC、子網、管理端點
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. ONTAP REST 的憑證（密碼從檔案傳入。creds.json 為 {"username":"<使用者名稱>","password":"<密碼>"}，權限 600）
aws secretsmanager create-secret --name <名稱> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <名稱> --query ARN --output text
```

### `samconfig.toml` 的寫法

- 空值寫作 `"Name=\"\""`。只有 `"Name="` 的行，會被 SAM CLI（在 1.169.0 中確認）以 `is not a valid format` 拒絕，部署不會開始。預設值為空的參數，也可以刪除該行
- 列表把逗號分隔的內容作為 1 個元素，不要加空格（`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`）
- `ExcludePatterns` 的行不在範例中。寫入值之後，預設的清單會被替換。設為空時，預設的保護會全部失效
- 範例中參數的排列，與 CloudFormation 控制檯的組相同

### Access Point 的檔案系統使用者

Access Point 的檔案系統使用者在建立之後不能更改。需要重新選擇時，重新建立 Access Point，並替換 `AccessPointAlias` 和 `AccessPointArn`。

| 使用者 | 在本模式中的行為（環境見「測量記錄」） | 限制 |
|---|---|---|
| UNIX root | 可以讀取、複製、刪除所有者為 1234:5678、模式為 640 的檔案 | 不會發生基於所有者和模式的拒絕。權限的邊界只剩 AWS 一側（IAM 和 Access Point 的策略） |
| 非 root 的 UNIX 使用者（`pcuser`、uid 65534，測量 1 次） | 自己所擁有的目錄中的檔案被刪除了。在 root 所有的 755 目錄中，複本建立成功，但 `DeleteObject` 為 `AccessDenied`，條目停留在 `DELETING`，結果為 `COMPLETED_WITH_ERRORS`，檔案保留了下來 | 請選擇可以寫入對象目錄的使用者。無法刪除的檔案會保留 |
| LDAP 的 UNIX 使用者（UNIX 樣式。用 LDAP 和 ns-switch 解析名稱） | 用 `ldapuser1` 和 `ldapuser2`，建立分別為 3/3 和 1/1 `AVAILABLE`。匯入的檔案的所有者，是 LDAP 的 `uidNumber` 和主組的 `gidNumber`（NFSv3 中為 20001:20100 和 20002:20200） | 需要 SVM 的 LDAP 組態，以及 ns-switch 的 `passwd` 和 `group`。無法解析時，約 40 秒之後為 `FAILED`。即使停止 LDAP，已解析的使用者的資料操作也持續了 32 分 25 秒。步驟見 [LDAP 的 UNIX 使用者作為 Access Point 檔案系統使用者的步驟](#ldap-的-unix-使用者作為-access-point-檔案系統使用者的步驟) |
| 把 AD 域使用者的名稱作為 `UnixUser`（UNIX 樣式） | SVM 沒有同名的 UNIX 使用者時，建立會以 `FAILED` 結束（`Failed to lookup the provided user in ONTAP.`），`AVDGOVK\authorized` 形式和只有使用者名稱的形式都一樣。在 SVM 的 files 中新增 UNIX 使用者之後變為 `AVAILABLE`。沒有參照 `win_unix` 的名稱對映（2026-12-10，`FAILED` 7 次，`AVAILABLE` 2 次） | 先在 SVM 的 files 或 LDAP 中建立 UNIX 使用者，並決定 uid 和 gid。需要與 AD 的 SID 對應時，請使用 NTFS 樣式的磁碟區和 WINDOWS 的 Access Point。判斷見[在已加入 AD 的 SVM 上匯入的判斷](#在已加入-ad-的-svm-上匯入的判斷) |
| Windows 使用者（NTFS 樣式。未加入 AD 的 CIFS 伺服器的本地使用者，以及加入 AD 的 SVM 的域使用者） | 3 個檔案的封存、刪除和 `Expedited` 的恢復都透過了 | 加入 AD 的 SVM 需要能夠到達域控制器（[部署與維運的前提條件](#部署與維運的前提條件)的 8）。NTFS 的所有者和 ACL 不會恢復（[屬性的重新設定](#屬性的重新設定)）。匯入時，事先在存放位置的父目錄上設定 ACL，並包含 Access Point 的使用者（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)） |

### 網路的前提

Access Point 使用網路源為 `Internet` 的。因為 `ontap_rest` 之外的 9 個 Lambda 函式在 VPC 之外執行，Step Functions 的 SDK 整合也從 VPC 之外呼叫 Access Point。網路源在建立之後不能更改。

| 組成部分 | 執行的位置 | 存取的目標 | 路徑的選擇 |
|---|---|---|---|
| `select`、`record`、`ledger`、`approval`、`delete`、`summarize`、`restore`、`ingest`、`watchdog` 各函式 | VPC 之外 | Access Point、封存用儲存貯體、DynamoDB 等 | AWS 的公共端點（不需要設定） |
| `ontap_rest` 函式 | `SubnetIds` 的 VPC 之中 | ONTAP 管理端點的 TCP 443、Secrets Manager、S3 | NAT 閘道器，或者 Secrets Manager 的介面端點加 S3 的閘道器端點。即使放在公有子網中，Lambda 的 ENI 也沒有公有 IP，無法存取外部（[AWS 文件](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html)，2026-12-08 確認） |
| Fargate 的任務（超過 5 GiB 的檔案） | `SubnetIds` 的 VPC 之中 | Access Point、封存用儲存貯體、DynamoDB、ECR、CloudWatch Logs | NAT 閘道器，或者公有子網加 `FargateAssignPublicIp=ENABLED`。只用 VPC 端點封閉的組態，本模式沒有測量 |

ONTAP REST 函式要到達管理端點，需要在檔案系統網路介面的安全組中，允許來自 `OntapRestSecurityGroup` 的 TCP 443。該安全組的 ID 在堆疊的輸出 `OntapRestSecurityGroupId` 中。

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### 並行度的決定方法

`MapConcurrency` 是同時處理的檔案數。在 128 MBps 的第 1 代 `SINGLE_AZ_1` 上，`MapConcurrency=1` 時，檔案系統的 `NetworkThroughputUtilization` 最大為 58 %，對同一個磁碟區的 NFS 探針讀取為 p99 2.7 ms。為 4 時，使用率最大為 113 %，p99 為 554 ms（4 個 2 GiB 的檔案，各 1 次。「Performance Considerations」）。對沒有測量過的組態，從下面的起點開始每次增加 1，並在每個階段檢視這兩個值。

| 吞吐量容量 | 起點的 `MapConcurrency` | 依據 |
|---|---|---|
| 128 MBps（第 1 代 `SINGLE_AZ_1`） | 1 | 已測量 |
| 384 MBps | 3 | `0.58 × 384 ÷ 72` 的計算（把 1 個讀取約設為 72 MB/s 得到的值）。沒有測量 |

需要調回的條件是：執行期間 `NetworkThroughputUtilization` 的最大值超過 58 %，或者業務客戶端的 p99 超過執行前的 2 倍。把 `MapConcurrency` 調低 1。（從新的執行開始生效。）還要確認賬戶的 Lambda 併發執行數（`aws lambda get-account-settings --query 'AccountLimit'` 中的 `UnreservedConcurrentExecutions`）是 `MapConcurrency` 的數倍。

### 還原等待的間隔

恢復和匯入的還原等待，在每個檔案的執行中，每隔 `RestorePollMinutes` 重複一次。一次執行的歷史最多 25,000 個事件。一次重複按 14 個事件計算（Wait 2、Task 5、Task 5、Choice 2。這是根據事件的種類算出的值，沒有在執行歷史中測量）。放不進上限 80 % 的 `RestorePollMinutes`，在建立和更新堆疊時會被範本的 `Rules` 拒絕（在 CloudFormation 本體中的評估，還沒有確認）。透過了 `Rules` 的值，也會被 `restore` 和 `ingest` 的 `select` 以 `InvalidConfiguration` 拒絕。在 2026-12-08 的實際環境中，沒有 `Rules` 的版本的堆疊接受了 `RestorePollMinutes=1`、`RestoreMaxWaitHours=72` 的更新，最初的恢復在 1 秒後變為 `InvalidConfiguration`。`RestorePollMinutes=1` 時可以接受的 `RestoreMaxWaitHours` 為 23 以下（因為 `floor(24 × 60 ÷ 1) × 14` 為 20,160，超過上限 80 % 的 20,000）。

| `RestoreMaxWaitHours` | 最大重複次數（`RestorePollMinutes=1` 時） | 可接受的 `RestorePollMinutes` 的最小值 |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1,440 | 2 |
| 48 | 2,880 | 3 |
| 72（預設） | 4,320 | 4 |
| 168（最大） | 10,080 | 8 |

### 啟動時的輸入

這是開始執行時的輸入（JSON）。它不是範本的參數。實現在 `shared/archive_verify/plan.py` 中。布林值用 JSON 的 `true` / `false` 傳入。字串 `"false"` 是輸入錯誤（CloudFormation 的參數是 `"true"` / `"false"` 的字串）。

#### 封存（`archive` 狀態機器）

| 名稱 | 型別 | 是否必須 | 預設值 | 範圍與內容 |
|---|---|---|---|---|
| `olderThanDays` | 整數 | 必須 | 無 | 0 以上。`selection=MTIME` 選擇自最後修改起，`ATIME` 選擇自最後存取起，超過這個天數的檔案 |
| `runId` | 字串 | 可選 | Step Functions 執行的名稱 | `[A-Za-z0-9._-]` 的 1〜64 個字元。以 `-items`、`-selection`、`-candidates`、`-approval`、`-approval-signed`、`-result`、`-reapply`、`-map-results`、`-delete-results`、`-ingest-results` 結尾的值，以及包含 `-restore-` 的值，是輸入錯誤（因為 `manifests/` 之下的鍵會與其他執行的相同） |
| `dryRun` | 布林值 | 可選 | `true` | 設為 `false` 時執行到刪除。即使是 `true`，也會建立複本 |
| `storageClass` | 字串 | 可選 | `DEEP_ARCHIVE` | `GLACIER_IR`、`GLACIER`、`DEEP_ARCHIVE`。最短保管期限為：`GLACIER_IR` 和 `GLACIER` 90 天，`DEEP_ARCHIVE` 180 天。`dryRun=true` 也會寫入該類別，所以試用的執行要明確指定類別 |
| `selection` | 字串 | 可選 | `MTIME` | `MTIME`、`ATIME`。`ATIME` 需要 ONTAP REST 的參數 |
| `maxFiles` | 整數 | 可選 | `1000` | 1〜100,000。這是一次執行的上限。試用的執行設為 5〜20 |
| `prefix` | 字串 | 可選 | 空 | 作為對象的鍵的字首。以 `/` 開頭的，以及包含 `..` 的段，是輸入錯誤 |
| `requestedBy` | 字串 | `dryRun=false` 且 `RequireSeparateApprover=true` 時必須 | 無 | 啟動者的主體 ARN（`aws sts get-caller-identity --query Arn --output text`）。2,048 個字元以下 |
| `captureAttributes` | 字串 | 可選 | `selection=ATIME` 時為 `ONTAP_REST`，其他情況為 `NONE` | `NONE`、`ONTAP_REST`。`ONTAP_REST` 需要 ONTAP REST 的參數 |
| `minSizeBytes` | 整數 | 可選 | `MinFileSizeBytes`（131,072） | 0 以上。不選擇小於該大小的檔案 |
| `excludePatterns`、`excludePrefixes` | 字串陣列 | 可選 | 空 | 50 項以下，每項 512 個字元以下。會追加到堆疊的值上（不能去除） |
| `allowOversize` | 布林值 | 可選 | `false` | 設為 `true` 時，也會選擇超過 50 GiB 的檔案。恢復時不會複製到 Access Point（`RESTORED_IN_BUCKET`） |
| `resume` | 布林值 | 可選 | `false` | 設為 `true` 時，對中斷執行的 `runId` 進行刪除的整理（`reconcile`）和重新核准 |

#### 恢復（`restore` 狀態機器）

| 名稱 | 型別 | 是否必須 | 預設值 | 範圍與內容 |
|---|---|---|---|---|
| `runId` | 字串 | 必須 | 無 | 要恢復的對象的台帳中的 `runId`（封存執行的 `runId`） |
| `keys` 或 `prefix` | 字串陣列，或字串 | 二選一 | 無 | 要恢復的鍵的清單，或者字首。兩者都有，或者兩者都沒有的輸入，是輸入錯誤 |
| `tier` | 字串 | 可選 | `Bulk` | `Expedited`、`Standard`、`Bulk`。這是 S3 Glacier 還原的層級 |
| `days` | 整數 | 可選 | `7` | 1〜365。保留還原出的臨時複本的天數 |
| `retryMismatched` | 布林值 | 可選 | `false` | 設為 `true` 時，只對 `RESTORE_MISMATCH` 的條目，用儲存貯體中的複本覆蓋並重新恢復 |
| `restoreRunId` | 字串 | 可選 | Step Functions 執行的名稱 | 恢復執行的識別符號。規則與 `runId` 相同 |

#### 匯入（`ingest` 狀態機器）

見「處理流程」的「匯入」一節中的表（只有設定了 `IngestSourceBucketName` 時才能使用）。

## 處理流程

### 封存

![結構圖。AWS Step Functions 呼叫 AWS Lambda、AWS Fargate 和 Amazon DynamoDB，並請求核准。檔案從磁碟區經 S3 Access Points 複製到 S3 Glacier 儲存貯體，第 2 個儲存貯體為可選](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[深色背景版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

啟動時的輸入，見「參數的選擇」中的[啟動時的輸入](#封存archive-狀態機器)。`olderThanDays` 必須指定，`dryRun` 的預設值是 `true`。`dryRun=false` 的執行，在 `RequireSeparateApprover=true`（預設）時，必須把啟動者的主體 ARN 填入 `requestedBy`。

| 步驟 | 處理 | 實現 |
|---|---|---|
| 1. 選擇 | `MTIME`：Access Point 的 `ListObjectsV2` 的 `LastModified`。`ATIME`：ONTAP REST API 的 `accessed_time`（VPC 內的 Lambda）。應用排除設定（「從選擇中排除的專案」的表） | `select`、`ontap_rest` |
| 2. 記錄 | 把大小、ETag、SHA-256、CRC64NVME，以及能取得時的 uid、gid、mode、mtime、atime 記入台帳。5 GiB 以下由 Lambda 處理，超過的部分由 Fargate 處理 | `record`、Fargate 的任務 |
| 3. 複製 | 5 GiB 以下用 SDK 整合的 `copyObject`（`SHA256`，把台帳的 ETag 作為 `CopySourceIfMatch`）。超過的部分用 Fargate 的分段複製（`CRC64NVME`） | Step Functions、Fargate |
| 4. 核對 | 把儲存貯體的 `HeadObject`（`ChecksumMode=ENABLED`）的大小和檢查總和與台帳比較。不一致時以 `MISMATCH` 保留，並排除在刪除對象之外 | `ledger` |
| 5. 第 2 份複本（可選） | 從 Access Point 複製到同一區域的另一個儲存貯體，並進行同樣的核對。不一致時排除在刪除對象之外 | Step Functions、`ledger` |
| 6. 請求核准 | 把一致的清單寫入 `manifests/<runId>.json`，透過 SNS 通知，並用 `waitForTaskToken` 等待。清單和通知中包含的內容，列在這張表之後 | `approval` |
| 7. 記錄核准 | 只在 `dryRun=false` 時執行。核准者與啟動者相同時拒絕。不同時，把清單中各檔案在台帳中從 `VERIFIED` 變為 `APPROVED`，並寫入 `manifests/<runId>-approval.json` | `approval` |
| 8. 刪除 | 只處理台帳為 `APPROVED` 的檔案。對每個檔案，確認 Access Point 和複本，只有所有確認都透過時才呼叫 `DeleteObject`。確認的內容和結果的處理，列在這張表之後 | `delete` |
| 9. 記錄 | `manifests/<runId>-result.json` 和 EMF 的指標（數量、位元組數、排除的數量）。如果殘留 `DELETING` 或 `APPROVED`，則為 `COMPLETED_WITH_ERRORS` | `summarize` |

步驟 6 的清單和通知中包含下面的內容。

- 清單中包含選擇的條件（`selectionRule`）和各檔案的修改時間（ONTAP 返回時，為最後存取時間）。
- 通知中包含選擇的條件、儲存類別和最短保管期限、大小，以及清單的 SHA-256。
- 存在只有 1 份複本的檔案時，通知中也包含相應的警告。
- 存在超過 50 GiB 而無法恢復到 Access Point 的檔案時，通知中也包含相應的警告（透過複製保留在封存用儲存貯體中）。
- 對刪除的核准，通知中也包含 1 句確認備份保留期限的話。

步驟 8 對每個檔案按下面的順序執行。

1. 把 Access Point 的 ETag 和大小與台帳比較。
2. 對封存用儲存貯體中的複本（設定了 `SecondCopyBucketName` 時，也包括第 2 份複本）執行 `HeadObject`（帶檢查總和），並與台帳的檢查總和比較。
3. 全部相同時，呼叫 `DeleteObject`。
4. ETag 或大小不同時，以 `CHANGED` 保留。
5. 複本不存在、檢查總和不同、沒有檢查總和或無法讀取時，變為 `NOT_VERIFIED`（status 為 `archive copy missing or changed: …`），檔案不會被刪除。
6. 暫時性的失敗（節流、5xx）會重試。

`selection=ATIME` 依賴於磁碟區的 atime（最後存取時間）的更新設定。使用之前，要在 ONTAP 中讀取下面 2 個設定。用 ONTAP REST API 的非公開 CLI 讀取 `GET /api/private/cli/volume?volume=<磁碟區名>&fields=atime_update,atime_update_period` 即可讀取（不需要 ssh）。用 ONTAP 的命令讀取時，用 `ssh fsxadmin@<檔案系統管理端點的 DNS 名稱>` 連線，在 `set -privilege advanced` 之後執行 `volume show -vserver <SVM 名稱> -volume <磁碟區名> -fields atime-update,atime-update-period`（這條 ssh 的路徑，沒有為本 README 執行過）。ONTAP 的命令參考，把 `-atime-update` 說明為「讀取檔案時是否更新 inode 的最後存取時間」的設定，並寫明預設值為 `true`。`-atime-update-period` 是兩次更新之間至少要間隔的秒數，只在 `-atime-update` 啟用時使用。該頁面沒有寫預設值（[volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html)，2026-12-08 查閱）。2026-12-08，在第 1 代 `SINGLE_AZ_1`（128 MBps）的 1 個磁碟區上用 REST 讀取，`atime_update` 為 `true`，`atime_update_period` 為 `0`（1 次。其他設定沒有測量）。

本模式的讀取會更新所讀檔案的 atime。dry run（雜湊計算和複製的讀取）、經由 Access Point 的其他讀取、NFS 的讀取、`touch -a`，全都會把 atime 變成當前時間。因此，在 `selection=ATIME` 的 dry run 之後，用相同的輸入執行 `olderThanDays` 為 1 以上的 `selection=ATIME`，結果為 0 個。實測（2026-12-08，各 3 個檔案）如下。把 atime 恢復到 10 天前的 3 個檔案，用 `olderThanDays=5` 的 dry run 選擇，3 次中有 3 次，讀取之後 atime 立即變成當前時間，用相同的輸入接著執行的執行選中了 0 個。NFS 的讀取和 `touch -a` 也使 atime 變成當前時間（各 3 個檔案，3 次中 3 次）。更新出現在 ONTAP 的檔案列表中，有一定的延遲，在經由 Access Point 的讀取之後，晚於 7 秒、在 28 秒以內（3 次。讀取後 7、20、21 秒時看不到，14、27、28 秒時能看到）。恢復的讀取也讀取同一個磁碟區，但恢復的讀取對 atime 的影響，沒有測量。想用 `selection=ATIME` 選擇的檔案，請不要在另一次執行之前讀取。dry run 之後想在正式執行中選中相同的候選時，使用 `selection=MTIME`。

有無法解釋的 0 個。6 次確認中有 2 次，恢復 atime 之後立即的選擇為 0 個，8 秒之後和 80 秒之後選中了相同的檔案。當時沒有取得 ONTAP 的響應，所以上面的延遲是否能解釋，沒有確認。更改 `atime_update` 和 `atime_update_period` 的情況，沒有測量。

即使是 `dryRun=true`，也會進行到步驟 6。也就是說，會執行複製，併產生封存用類別的保管費用（有最短保管期限）。試用時請把 `maxFiles` 設小。不會執行刪除。結果的 `outcome` 的含義，見「首次 dry run」的表。刪除之前的確認，用來防止這樣的情形：在複製之後的核對（`VERIFIED`）到刪除之間（包含核准的等待），複本被刪除或被替換，只有磁碟區上的檔案被刪除了。

台帳的狀態按 `SELECTED`、`RECORDED`、`COPIED`、`VERIFIED`、`APPROVED`、`DELETING`、`DELETED`、`RESTORED`、`RESTORE_VERIFIED` 的順序推進，中途的出口是 `CHANGED`、`MISMATCH`、`FAILED`、`SKIPPED_TOO_LARGE`、`RESTORE_MISMATCH`、`RESTORED_IN_BUCKET`。可以刪除的只有 `APPROVED`（設定了 `SecondCopyBucketName` 時，是已完成第 2 份複本核對的）。

已使用的 `runId` 是輸入錯誤。其他執行剛以同一個 `runId` 開始，台帳中還沒有條目的期間，也是一樣（`already used by another execution`）。在清單結束之前失敗的執行的 `runId` 也不能使用，所以要使用新的 `runId`。只有繼續中斷的執行時，才對同一個 `runId` 附加 `"resume": true`（[中斷的刪除的修復](#中斷的刪除的修復)）。結尾與 `manifests/` 之下的鍵重疊的 `runId` 也是輸入錯誤（結尾的清單見[啟動時的輸入](#封存archive-狀態機器)的 `runId` 一行）。

封存用儲存貯體的鍵中包含 `runId`，所以 dry run 和正式執行，以及改寫之後的重新封存，不會互相覆蓋物件。沒有版本控制時，覆蓋會變成對之前物件的刪除，在有最短保管期限的類別中，可能產生提前刪除的費用。複製中途停止的執行（停留在 `SELECTED`、`RECORDED`、`COPIED` 的條目），不能用 `resume` 繼續。用新的 `runId` 重新選擇時，舊 `runId` 的複本會以台帳不是 `VERIFIED` 的狀態殘留在封存用儲存貯體中。在有最短保管期限的類別中，它們是提前刪除費用的物件，所以舊的複本要與台帳的條目核對之後，由有權限的主體刪除。

從選擇中排除的專案：

| 條件 | 預設 | 理由 |
|---|---|---|
| 超過 50 GiB | 排除，並在台帳中記錄 `SKIPPED_TOO_LARGE`。可以用 `allowOversize: true` 包含 | 官方頁面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 查閱）寫明瞭 "Maximum object size is 50 GiB for uploads, but you can download objects larger than that"。恢復是對 Access Point 的寫入，所以超過的檔案不會複製到 Access Point。會請求 S3 Glacier 的還原，在台帳中記錄 `RESTORED_IN_BUCKET`，由使用者從儲存貯體的鍵直接下載 |
| 小於 `MinFileSizeBytes` | 131,072 位元組（128 KiB）。可以用輸入的 `minSizeBytes` 更改 | 根據 [Amazon S3 儲存類別的比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)（2026-11-26 查閱），Standard-IA 和 Glacier Instant Retrieval 對每個物件最低按 128 KB 計費，Glacier Flexible Retrieval 和 Deep Archive 則對每個物件增加 40 KB（32 KB 按該類別的單價，8 KB 按 Standard 的單價）的中繼資料。對於小檔案，這部分會比實際資料還大 |
| `ExcludePatterns`（glob）、`ExcludePrefixes` | `ExcludePatterns` 是「參數的選擇」的表中的預設值，`ExcludePrefixes` 為空 | 堆疊的值始終應用，輸入的 `excludePatterns`、`excludePrefixes` 只能追加。屬於保全（法律保留）對象的字首要放在這裡 |

Iceberg、Delta、Hive 格式的表的資料檔案、使用中的資料庫檔案、VM 的磁碟映像（`*.vmdk`、`*.vhd`、`*.qcow2` 等）必須排除。本模式是逐個移動檔案，不瞭解表的中繼資料，也不瞭解哪些處理程序正在開啟檔案。表要先用表自身的功能（分割槽的分離、快照的過期）整理，然後只把分離之後的路徑作為對象。是否屬於保全對象，是使用者的法務判斷，本模式不能代替。

`ExcludePatterns` 的預設值，是列出了容易引發實際事故的檔案型別的起點，不是完整的清單。VM 的磁碟映像（`*.vmdk`、`*.vhd`、`*.vhdx`、`*.vdi`、`*.qcow2`）由 VM 開啟並持續寫入，所以逐個檔案移動會產生損壞的複本。資料庫的資料和日誌檔案（SQL Server 的 `*.mdf`、`*.ndf`、`*.ldf`，MySQL InnoDB 的 `*.ibd`，Oracle 的 `*.dbf`）由資料庫開啟並寫入。表格式中繼資料的目錄（Delta 的 `_delta_log/`、Hudi 的 `.hoodie/`、Iceberg 的 `metadata/`）持有資料檔案的清單，所以只移動資料檔案會損壞表。核對區分大小寫（`*.VMDK` 不匹配）。名為 `metadata/` 但不是 Iceberg 的目錄也會被排除。`*.parquet` 這樣的表的資料檔案沒有放入預設值。請補充自己環境的排除模式。只有磁碟區中完全沒有這類檔案時，才可以設為空。

### 恢復

輸入是 `runId`，以及 `keys` 或 `prefix` 二選一。可以指定 `tier`（預設 `Bulk`）和 `days`（預設 7）。
1. 在台帳中選擇 `DELETED` 的檔案。`DELETING` 和 `CHANGED` 的檔案，只要封存用儲存貯體中有複本，也會選擇（以便恢復刪除中斷時殘留的條目）
2. Access Point 中已經有相同鍵時，以 `EXISTS` 保留，不覆蓋。台帳的條目保持 `DELETED`，並附加 `restoreRunId`、`restoreOutcome=EXISTS`、`restoreNote`（說明 Access Point 上已有檔案，沒有寫入任何內容）。這個把記錄寫入台帳的變更，只用單元測試確認過，沒有在實際環境中確認（在 2026-12-08 的實際環境確認中，`EXISTS` 的結果只在執行輸出中，台帳保持 `DELETED`）。即使看台帳的 `status`，磁碟區上已有的檔案也不一定與原檔案相同。需要時，把該檔案的 SHA-256 與封存用儲存貯體中的複本比較。這個確認進行 2 次。第 1 次在還原請求之前，第 2 次在 S3 Glacier 的還原等待剛結束之後，即複製之前。超過 5 GiB 的檔案，在 Fargate 的任務開始寫入之前還會再確認一次，存在時不寫入，作為失敗保留（記入結果的 `failed`）。確認與寫入之間的空窗，見「限制與未確認事項」
3. 對 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的物件請求 `RestoreObject`（S3 Glacier Instant Retrieval 不需要）
4. 完成的等待採用輪詢（每隔 `RestorePollMinutes` 讀取 `HeadObject` 的 `Restore` 頭，到 `RestoreMaxWaitHours` 時中止）。沒有使用 EventBridge 的 `Object Restore Completed`。儲存貯體的 EventBridge 通知已啟用，所以以後可以切換
5. 從儲存貯體用 `CopyObject` 複製到 Access Point（超過 5 GiB 的用 Fargate）。台帳為 `RESTORED`
6. 把恢復的檔案從 Access Point 重新讀取並計算雜湊，與台帳的 SHA-256、CRC64NVME 和大小比較（超過 5 GiB 的用 Fargate）。一致則為 `RESTORE_VERIFIED`，不同則為 `RESTORE_MISMATCH`
7. 寫入用於重新設定屬性的指令碼 `manifests/<runId>-reapply.sh`，以及這次恢復的結果 `manifests/<runId>-restore-<restoreRunId>-result.json`。指令碼的物件只限 `RESTORE_VERIFIED` 的檔案。結果檔案的內容與執行輸出的 `reapply` 相同（`outcome`、`files`、`restoreMismatch`、`restoredNotVerified`、`restoredInBucketOnly`、`failed`），再加上 `runId`、`restoreRunId`、`resultKey` 等。寫入結果檔案的這一變更，只用單元測試確認過，沒有在實際環境中確認。2026-12-08 實際環境的恢復（2 次）沒有寫入，結果只在執行輸出（`reapply.outcome`、`reapply.failed`）中

超過 50 GiB（Access Point 的上傳上限）的檔案，會請求 S3 Glacier 的還原，在還原結束之後不會複製到 Access Point。台帳變為 `RESTORED_IN_BUCKET`，理由保留在台帳的 `restoreNote` 中。恢復的檔案在封存用儲存貯體的 `archiveKey` 中，用 `aws s3 cp s3://<封存用儲存貯體>/<archiveKey> <儲存位置>` 下載（臨時複本在 `days` 指定的天數之後消失）。

恢復的結果（`manifests/<runId>-restore-<restoreRunId>-result.json` 等，恢復執行所寫入的結果）的 `outcome`，如果有下面 4 項中的任何一項，則為 `COMPLETED_WITH_ERRORS`，一項也沒有則為 `COMPLETED`。

- `RESTORE_MISMATCH` 的條目
- 停留在 `RESTORED` 而未核對的條目
- 失敗的條目，或者還原的等待超過 `RestoreMaxWaitHours` 的條目（結果的 `failed`）
- 只恢復到封存用儲存貯體中的條目（結果的 `restoredInBucketOnly`。包含儲存貯體、`archiveKey` 和 `s3Uri`）

封存用儲存貯體中的複本已經消失時，條目的結果為 `FAILED`，台帳會附加 `restoreOutcome=FAILED` 和 `restoreError`（`status` 保持 `DELETED`，磁碟區上不會寫入任何內容）。`restoreError` 是把 AWS SDK 的錯誤（`S3.NoSuchKeyException`）原樣轉成 JSON 的字串，不是易讀的說明文字。它會出現在結果的 `failed` 中，`outcome` 為 `COMPLETED_WITH_ERRORS`（2026-12-08，1 次。在 `EnableArchiveVersioning=false` 的儲存貯體中，對複本執行 `DeleteObject` 之後用 `Expedited` 恢復）。

超過 50 GiB 的檔案的恢復，在 AWS 上確認過 1 次（2026-12-06，ap-northeast-1，51 GiB 的檔案，`Standard`）。對已還原的物件的恢復，在 1 分鐘內以 `RESTORED_IN_BUCKET` 結束，結果為 `COMPLETED_WITH_ERRORS` 和 `restoredInBucketOnly` 的 S3 URI。用 `aws s3 cp` 從該 URI 複製到 NFS 的磁碟區，用了 420 秒，SHA-256 與原檔案一致。

恢復的檔案，所有者為 0:1，模式為 644，修改時間為恢復的時刻（「測量記錄」的環境的確認）。原來的值不會透過 `CopyObject` 恢復。

`RESTORE_MISMATCH` 是指恢復到 Access Point 的檔案與台帳的值不一致的條目。預設不作為恢復的對象選擇。直接選擇的話，Access Point 中已有相同鍵的檔案，所以會以 `EXISTS` 保留。重新執行時，在恢復的輸入中附加 `"retryMismatched": true`（JSON 的布林值）。有這個指定時，只有該 `runId` 的台帳現在為 `RESTORE_MISMATCH` 的條目才是對象，並用封存用儲存貯體中的複本覆蓋 Access Point 中不一致的檔案。其他狀態的條目，即使有這個指定，也不會覆蓋已有的檔案。覆蓋之後，與此前一樣重新讀取，變為 `RESTORE_VERIFIED` 或 `RESTORE_MISMATCH`。

各層級的恢復等待（S3 Glacier Flexible Retrieval，1 次 2 個 256 KiB 的檔案，`MapConcurrency=1`）：`Standard` 的第 1 個檔案在請求 3 小時 10 分鐘之後恢復，第 2 個在 6 小時 17 分鐘之後恢復。`Bulk` 的第 1 個檔案在請求 5 小時 28 分鐘之後恢復，第 2 個在 10 小時 54 分鐘之後恢復。恢復的狀態機器在 Map 中以 `MaxConcurrency` = `MapConcurrency` 對每個檔案進行還原請求和完成的等待。預設的 1 時，第 2 個檔案的還原請求要在第 1 個恢復之後才傳送，所以 N 個檔案的執行大約需要還原時間的 N 倍。在等待很長的層級恢復時，請調高 `MapConcurrency`。這個值也決定封存時複製的並行度（[並行度的決定方法](#並行度的決定方法)）。等待間隔的限制，見[還原等待的間隔](#還原等待的間隔)。51 GiB（54,760,833,024 B）的 1 個檔案的 `Standard` 恢復（`GLACIER`），在請求約 3 小時 5 分鐘之後完成（1 次）。在 S3 Glacier Deep Archive 的 `Standard` 上，用 `MapConcurrency=4` 恢復 2 個 256 KiB 的檔案時（1 次），第 1 個在請求約 8 小時 21 分鐘之後，第 2 個在其 5 分鐘之後（`RestorePollMinutes=5` 的輪詢間隔）恢復，兩者都是 `RESTORE_VERIFIED`。因為 `MapConcurrency` 為 4，所以 2 個還原請求在開始時一併傳送，檔案之間沒有互相等待。

### 匯入

![結構圖。AWS Step Functions 請求核准，對匯入源 S3 儲存貯體的物件，如果是 S3 Glacier 則先還原，然後經 S3 Access Points 複製到磁碟區並讀回。已有的鍵不會被覆蓋](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[深色背景版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

這是把儲存貯體中的物件，經 Access Point 複製到 FSx for ONTAP 磁碟區的方向。它與封存方向相反，不刪除源儲存貯體的物件，也不刪除 Access Point 的檔案。與封存不同，沒有排除模式。如果把表格式資料（Iceberg、Delta、Hudi）的目錄指定為 `prefix`，資料檔案和中繼資料檔案會被逐個檔案（一次執行最多 1,000 個）複製，所以可能出現只複製了表的一部分的狀態。請不要把表的目錄作為匯入的對象。要複製的物件，不是從台帳，而是從源儲存貯體的清單（`prefix`）或指定的鍵（`keys`）中選擇。這是與封存、恢復分開的狀態機器（堆疊的輸出 `IngestStateMachineArn`），只有在部署時把源儲存貯體名稱填入參數 `IngestSourceBucketName` 時才會建立。輸入的 `sourceBucket` 必須與這個儲存貯體相同，IAM 也只限於這個儲存貯體的讀取。如果把封存用儲存貯體指定為源，狀態機器會拒絕。

| 輸入 | 是否必須 | 預設 | 內容 |
|---|---|---|---|
| `runId` | 必須 | | 台帳的分類鍵。已使用的 `runId` 是輸入錯誤 |
| `sourceBucket` | 必須 | | 與 `IngestSourceBucketName` 相同的儲存貯體 |
| `prefix` 或 `keys` | 二選一 | | 用於源儲存貯體清單的字首，或者鍵的陣列。以 `/` 結尾的鍵（資料夾標記）會被去除 |
| `targetPrefix` | 可選 | 空 | Access Point 上的存放位置。鍵為 `<targetPrefix><原來的鍵>`（不削減 `prefix`）。在 NTFS 樣式的磁碟區中，事先在這個存放位置的目錄上設定 ACL，並包含 Access Point 的使用者（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)） |
| `tier`、`days` | 可選 | `Bulk`、7 | S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的還原。與恢復相同 |
| `requireApproval` | 可選 | `true` | JSON 的布林值。字串 `"false"` 是輸入錯誤 |
| `requestedBy` | 需要核准且 `RequireSeparateApprover=true` 時必須 | | 啟動者的主體 ARN（申報） |
| `maxFiles` | 可選 | 100 | 一次執行的上限。最大 1,000。與封存的 `maxFiles`（預設 1,000，最大 100,000）是不同的值 |

`requireApproval` 的預設值是 `true`。省略時，會把清單寫入 `manifests/<runId>.json` 並等待人的核准，核准之前不會複製任何內容。要省略核准，用 JSON 的布林值傳入 `"requireApproval": false`。

1. 列出源儲存貯體（`keys` 用 `HeadObject`），對每個檔案，把大小、ETag、儲存類別、整體檢查總和，以及 `file-owner`、`file-group`、`file-permissions`、`file-mtime` 的中繼資料，以 `INGEST_LISTED` 記入台帳。條目帶有 `direction: INGEST`
2. `requireApproval: true` 時，用與封存相同的 `approval` 函式、任務權杖和 SNS 通知來請求核准。核准的有效期是 `ApprovalValidityHours`，簽名是 `ApprovalSigning`，兩者都使用與封存相同的堆疊參數（沒有匯入專用的值）。`ApprovalSigning=true` 時，匯入的每個檔案在複製之前，都要透過與 `delete` 函式相同的驗證（簽名記錄覆蓋台帳的條目）。不符合的檔案不會被複制，該條目的結果為 `outcome: NOT_APPROVED`、`reason: APPROVAL_SIGNATURE_INVALID`（`status` 為 `approval signature invalid`）。這個理由會保留在 Step Functions 的條目輸出和結果檔案的 `notCopied` 中。台帳的條目保持 `INGEST_APPROVED`，不會附加理由的屬性（只有核准過期，才會在台帳中寫入 `notCopiedReason`）。2026-12-08，在核准之後改寫台帳的 `size`，確認了 1 次。與啟動者相同的主體的核准為 `APPROVAL_REFUSED`。被核准的條目變為 `INGEST_APPROVED`。核准被拒絕和逾時的情況，以 `REJECTED_OR_TIMED_OUT` 結束，不複製任何內容。為 `false` 時，不等待而直接進入步驟 3
3. 對每個檔案，如果有核准，要確認該條目是當前執行設為 `INGEST_APPROVED` 的，並且核准在有效期之內。Access Point 中已有相同鍵時，記錄 `EXISTS`，不覆蓋。有 S3 Glacier 還原等待的檔案，在等待之後再次確認這兩點，然後複製。還原的等待超過 `ApprovalValidityHours` 時，核准過期，該檔案不會被複制（`NOT_APPROVED`）。超過 5 GiB 的檔案，在 Fargate 的任務開始寫入之前再次確認是否存在相同的鍵，存在時不寫入，把條目設為 `FAILED`
4. 對 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的物件請求 `RestoreObject`，每隔 `RestorePollMinutes` 確認是否完成（與恢復相同）
5. 超過 50 GiB 的物件不複製到 Access Point，記錄 `RESTORED_IN_BUCKET`（保留 `restoreNote` 和 `s3Uri`）。使用者用 `aws s3 cp s3://<源儲存貯體>/<鍵> <NFS 的掛載點>` 從儲存貯體複製
6. 源物件帶有整體檢查總和（CRC64NVME，或單個分段的 SHA-256）時，把該值作為期望值。沒有時（多個分段的 SHA-256 是各部分的值的組合，不能與整體的值比較），`ingest` 函式在複製之前讀取源物件，計算 SHA-256 和 CRC64NVME
7. 用 `CopyObject` 複製到 Access Point。把清單時的 ETag 作為 `CopySourceIfMatch`，所以清單之後源發生變化時會失敗。超過 5 GiB 的部分用 Fargate 的分段複製。台帳為 `INGESTED`
8. 從 Access Point 重新讀取並計算 SHA-256 和 CRC64NVME，與期望值和大小比較。一致則為 `INGEST_VERIFIED`，不同則為 `INGEST_MISMATCH`。超過 5 GiB 的部分用 Fargate 重新讀取

在執行的最後，寫入 `manifests/<runId>-result.json`，輸出 EMF 的指標（`IngestVerified`、`IngestMismatch`、`IngestExists`、`IngestFailed`、`IngestNotCopied`、`IngestBytesCopied`），傳送通知，並刪除殘留的任務權杖。`outcome` 在全部為 `INGEST_VERIFIED` 或 `EXISTS` 時是 `COMPLETED`，殘留其他狀態時是 `COMPLETED_WITH_ERRORS`。`INGEST_MISMATCH` 的檔案會留在 Access Point 中。這個方向不刪除任何內容，所以是否清除，請看結果之後再決定。

匯入的條目不會與封存的條目混在一起。條目帶有 `direction: INGEST`，狀態名（`INGEST_LISTED`、`INGEST_APPROVED`、`INGESTED`、`INGEST_VERIFIED`、`INGEST_MISMATCH`、`EXISTS`）不重疊，也不會變為 `APPROVED`，所以 `delete` 函式不會選擇它們。為慎重起見，`delete` 函式會以 `NOT_APPROVED` 拒絕 `direction` 為 `INGEST` 的條目，恢復的選擇也會把它們排除。

匯入中使用 S3 Glacier 的 `Standard` 以下的取回方式時，要決定還原的等待與核准有效期的關係。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5`、`RestorePollMinutes=30` 匯入 5 個 256 KiB 的物件時，5 個還原請求在 2 秒之內發出，從請求到還原完成為 3 小時 1 分〜3 小時 11 分（2026-12-09，ap-northeast-1，2 個堆疊各 1 次。AWS 的記載是 3〜5 小時）。執行發現完成的是每 30 分鐘的確認，因此是在還原結束之後最長 28 分 34 秒。從核准到執行結束，為 3 小時 30 分 26 秒。以 `ApprovalValidityHours=1` 匯入同樣的 5 個檔案，5/5 為 `APPROVAL_EXPIRED` 而沒有複製（`COMPLETED_WITH_ERRORS`），24 時 5/5 為 `INGEST_VERIFIED`（`COMPLETED`）。為 1 時，即使還原已經完成，再次確認是在核准的 3 小時 30 分之後，超過了有效期。還原的費用，在過期時也已經付出。`ApprovalValidityHours` 要設為比還原所需時間加上 `RestorePollMinutes` 的延遲（發現完成之前的最長時間）更長的時間。`MapConcurrency=1` 時，下一個檔案的還原請求，在前一個檔案的執行結束之後才發出，因此等待會按檔案數累積。以 S3 Glacier Flexible Retrieval 的 `Standard`、`MapConcurrency=1`、`ApprovalValidityHours=24` 序列執行 5 個檔案，整體耗時 17 小時 31 分 14 秒（2026-12-10，1 次）。子執行逐個執行，每個約 3 小時 30 分，與 5 × 3.5 小時 = 17 小時 30 分一致。S3 Glacier Deep Archive、`MapConcurrency=5`、`ApprovalValidityHours=72` 時，`Standard` 耗時 8 小時 30 分 35 秒，`Bulk` 耗時 36 小時 31 分 36 秒，都是 5/5 `INGEST_VERIFIED`（各 1 次。從請求到還原完成，`Standard` 為 8 小時 10 分〜8 小時 25 分，`Bulk` 為 36 小時 1 分〜36 小時 31 分，都在 AWS 記載的 12 小時和 48 小時以內）。估算公式是（檔案數 ÷ `MapConcurrency`，向上取整）×（還原所需時間 + `RestorePollMinutes`）。這些值是 1 個環境、每個設定 1 次的觀測，不是一般規律。`Expedited` 的還原之後的複製走通了（2026-12-08，1 次）。

源物件帶有 POSIX 中繼資料（`file-owner`、`file-group`、`file-permissions`、`file-mtime`。[Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) 和 [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) 的指南中的格式）時，會對 `INGEST_VERIFIED` 的檔案寫入與恢復相同形式的 `manifests/<runId>-reapply.sh`。用法與「屬性的重新設定」相同。模式只使用低 9 位，不繼承 setuid 等。沒有中繼資料時，所有者是 Access Point 的檔案系統使用者（在這個環境中為 0:1，模式 644，修改時間為複製的時刻）。

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### 匯入的使用區分

| 情形 | 適用的手段 | 手段一側的條件 |
|---|---|---|
| 僅此一次，1,000 個以下，希望留下核准和核對 | 本模式的匯入 | 一個堆疊只能有一個源儲存貯體。鍵已存在時以 `EXISTS` 保留，不覆蓋。即使源物件更新，第 2 次以後的執行也不會反映（不用於持續同步）。1,000 個檔案的執行耗時，對於 1 KiB 的物件 1,000 個（S3 Standard，`ApprovalSigning=true`，包含核准的等待 13 秒），`MapConcurrency=1` 為 37 分 46 秒，4 為 10 分 7 秒（2026-12-08，各 1 次。向 NTFS 樣式的磁碟區（工作組的 CIFS 伺服器、WINDOWS 的 Access Point、父目錄上有明確的 ACL），以 `MapConcurrency=4` 匯入同樣的 1 KiB 的物件 1,000 個，用了 10 分 2 秒（2026-12-09，1 次）。因為與 UNIX 的測量是不同的檔案系統，所以不解讀為速度的差異。其他物件大小和包含還原的情況沒有測量。封存一側，256 KiB 的檔案 1,000 個，`MapConcurrency=1` 為 69 分 10 秒） |
| 想對匯入的檔案應用 NTFS 的 ACL 和 ONTAP 的審計（NTFS 樣式的磁碟區） | 本模式的匯入。事先在存放位置的父目錄上設定 ACL | 不會繼承源物件的權限和中繼資料。步驟和測量的結果，在[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)中 |
| 想讓匯入的檔案的所有者成為 LDAP 的 UNIX 使用者，並用 NFSv4 的審計 ACE 進行審計（UNIX 樣式的磁碟區）。想讓呼叫方成為 OIDC 的身份 | 本模式的匯入。把 Access Point 的檔案系統使用者設為 LDAP 的名稱，呼叫方用 IAM 的角色收窄 | 需要 LDAP 和 ns-switch 的設定。呼叫方的身份，不會出現在檔案的所有者中，也不會出現在 ONTAP 的審計中。步驟和測量的結果，在[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)的 LDAP、OIDC、NFSv4 的小節中 |
| 想從 S3 Glacier 匯入並等待還原（S3 Glacier Deep Archive、S3 Glacier Flexible Retrieval） | 本模式的匯入。把核准有效期設為比還原等待的估算值更長 | 還原的等待會計入核准有效期。`MapConcurrency=1` 時，等待會按檔案數累積。實測值和估算公式見[匯入](#匯入)和[追加確認的結果](#追加確認的結果) |
| 源儲存貯體以 SSE-KMS 加密 | 本模式的匯入。部署之後，把該金鑰的 `kms:Decrypt` 同時新增給 `IngestFunctionRole` 和 `IngestStateMachineRole` | 範本不會新增 `kms:Decrypt`。沒有它時，所有檔案都在 `HashSource` 階段失敗，只新增給 `IngestFunctionRole` 的話，失敗只會移到 `IngestCopy` 階段（2026-12-10，各 3 個檔案。[追加確認的結果](#追加確認的結果)） |
| 需要持續同步、超過 1,000 個的遷移，或者完整繼承中繼資料（包括 ACL） | 用於遷移和複製的 AWS 服務，或者 ONTAP 的功能 | 請在各自的文件中，確認對 FSx for ONTAP 的 S3 Access Points 的支援情況和可繼承的中繼資料後再選擇 |
| 手工操作即可的少量檔案 | 用 `aws s3 cp` 等直接複製 | 核對和核准的記錄要自己保留 |

### 對匯入的檔案應用權限與審計

把儲存貯體的物件匯入後，它們會成為磁碟區中的檔案，成為 NTFS 的 ACL（UNIX 樣式為模式和 NFSv4 的 ACL）和 ONTAP 審計的物件。本節寫明配合匯入設定權限和審計的步驟、期望的結果、失敗時的判斷方法，以及設計的指引。物件有 2 種。NTFS 安全樣式的磁碟區和檔案系統使用者為 WINDOWS 的 Access Point，在「ACL 與審計的設定步驟」之後的小節中。UNIX 安全樣式的磁碟區和檔案系統使用者為 UNIX 的 Access Point，在 LDAP、OIDC、NFSv4 的審計 ACE 的小節中。本節是技術上的設計指引，不是對法律和法規符合性的判斷。

#### 匯入要解決的需求與適合的手段

確認日期是 2026-12-09。右列是針對同一需求的其他選項的條件，不表示手段的優劣。

| 需求 | 本模式的匯入所滿足的部分 | 適合其他手段的條件 |
|---|---|---|
| 按部門劃分可以檢視匯入檔案的範圍 | 匯入的檔案繼承事先設定在存放位置的父目錄上的 NTFS 的 ACL | 想只用 S3 API 為每個物件設定不同的權限。FSx for ONTAP 的 S3 Access Points 的相容性表把 `PutObjectAcl` 列為不支援（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)）。適合使用 S3 的儲存貯體策略或標籤進行控制 |
| 以 AD 的組為單位，把儲存貯體的資料提供給 SMB（Windows）的使用者 | 在加入 AD 的 SVM 中，把 AD 的組放入父目錄的 ACL | 需要超過 1,000 個的遷移或持續同步。AWS DataSync 從 S3 複製到 SMB 的位置時，會把所有者設為指定的使用者，權限從存放位置的父目錄繼承（[Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)） |
| 在檔案一側的審計日誌中留下誰在什麼時候打開了檔案 | 在設定了 SACL 的父目錄之下，匯入的檔案的建立和讀取會留在 ONTAP 的審計中 | 想按呼叫方的 IAM 主體或 IP 地址篩選。這些不會出現在 ONTAP 的審計中，因此適合使用 CloudTrail 的資料事件 |
| 用快照、SnapMirror、備份、Autonomous Ransomware Protection（ARP）保護匯入的資料 | 屬於磁碟區的功能，匯入不會改變設定。本節的測量中沒有設定 | 儲存貯體一側的保護（版本控制、複製、生命週期）就足夠。這些是儲存貯體的功能 |
| 把儲存貯體的過往資料只一次性放入磁碟區中 | 帶有列表、核準和核對的記錄，從 1 個儲存貯體匯入 | 持續同步、超過 1,000 個的遷移、完整繼承中繼資料。「匯入的使用區分」的表的「持續同步」的行 |
| 保持儲存貯體為正本，以 NFS 或 SMB 的檔案讀取 | 不適用。匯入會建立複本，因此資料會同時留在儲存貯體和磁碟區這 2 處 | Amazon S3 Files 把 POSIX 的所有者和權限儲存在物件的使用者定義中繼資料中（[POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)）。AWS Storage Gateway 的 S3 File Gateway 最多儲存 10 個 SMB 的 ACL 條目，不處理 SACL（[Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)） |

#### 前提

- NTFS 的步驟，以磁碟區是 NTFS 安全樣式、Access Point 的檔案系統使用者是 WINDOWS 為前提。UNIX 樣式的磁碟區和 UNIX 使用者的權限，由模式位或 NFSv4 的 ACL 判定（[Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)）。UNIX 樣式的步驟和測量，在 LDAP、OIDC、NFSv4 的審計 ACE 的小節中
- SVM 的 CIFS 伺服器是工作組或加入 AD 中的某一種。有下表的區別
- 有 1 台 Windows 客戶端，用於透過 SMB 設定 ACL，並確認允許和拒絕。測量中透過 SSM 會話操作了 Windows Server 2022（t3.large）
- 有可以透過 HTTPS 到達 ONTAP 管理端點的位置（檔案系統的 VPC 內），並有檔案系統管理員的憑證。用於審計的設定和 ACL 的回讀。這項工作與堆疊的 `OntapSecretArn` 不同，不能成為把管理員的憑證放入堆疊的金鑰中的理由

| 專案 | 工作組的 CIFS 伺服器（本地使用者） | 加入 AD 的 SVM（域使用者） |
|---|---|---|
| Access Point 的 WINDOWS 使用者的寫法 | `<CIFS 伺服器名>\<使用者名>` | `<域>\<使用者名>` |
| 匯入的檔案的所有者的顯示 | `<CIFS 伺服器名>\<使用者名>`，組為 `<CIFS 伺服器名>\None` | `<域>\<使用者名>`，組為 `Domain Users` |
| 向 ACL 添加使用者或組 | Windows 客戶端的 `icacls /grant` 和 `Set-Acl`，5 種方式都因轉換錯誤而失敗。把 SID 直接傳給 .NET 的 `SetAccessControl` 就透過了 | 向 `icacls` 傳入域的組名就透過了 |
| 以部門為單位的權限 | 只測量了把本地使用者逐個放入 ACL 的情況。沒有測量本地組 | 把 AD 的組（測量中為 GrpA、GrpB）放入了 ACL |
| ONTAP 審計的 `SubjectUserName`（S3 的路徑） | `Not Present`（只有 SID） | `Not Present`（只有 SID） |
| ONTAP 審計的 `SubjectUserName`（SMB 的路徑） | 可以解析 | 可以解析 |
| 域控制器的可達性 | 不需要 | 需要。不能到達時為 `InvalidBucketState`（[部署與維運的前提條件](#部署與維運的前提條件)的 8） |

#### ACL 與審計的設定步驟

這是測量中使用的命令。`<...>` 請替換為自己環境的值，範例的域 `EXAMPLE` 和 SVM 的名稱也請替換。

1. 建立 WINDOWS 使用者的 Access Point（如果已有用於匯入的則不需要）。檔案系統使用者在建立之後不能更改。在同一個磁碟區上可以建立第 2 個 Access Point。

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<使用者名>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point 的名稱> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point 的名稱> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   `Lifecycle` 變為 `AVAILABLE` 之後，把別名用於 `AccessPointAlias`。

2. 透過 SMB 建立存放位置的父目錄，並事先設定 ACL。**把 Access Point 的使用者（或包含該使用者的組）放入這個 ACL。** 不放入的話，匯入會以 `AccessDenied` 結束，什麼都不會建立。

   在加入 AD 的 SVM 中，向 `icacls` 傳入組名。用於管理的使用者也要放入 ACL。不放入的話，該使用者將無法列出父目錄之下的內容。

   ```powershell
   net use \\<SVM 的 DNS 名稱>\<共享名> * /user:EXAMPLE\<管理使用者>
   mkdir \\<SVM 的 DNS 名稱>\<共享名>\<父目錄>
   icacls \\<SVM 的 DNS 名稱>\<共享名>\<父目錄> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   在工作組中，`icacls` 和 `Set-Acl` 因本地使用者的轉換錯誤而失敗，因此在 Windows PowerShell 5.1 中，只根據 SID 寫入 DACL。本地使用者的 SID，用 ONTAP REST 的 `/api/protocols/cifs/local-users` 讀取。用 `SetAccessRuleProtection` 停止繼承之後，立即添加 ACE。

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<SVM 的 DNS 名稱>\<共享名>\<父目錄>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<Access Point 的使用者的 SID>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. 執行匯入。無論是直接呼叫 `CopyObject`，還是向 `ingest` 狀態機器傳入 `targetPrefix`，存放位置的鍵都設為 `<父目錄>/...`。

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <父目錄>/<鍵> --copy-source <源儲存貯體>/<鍵>
   ```

   在狀態機器中，在輸入裡放入 `"targetPrefix": "<父目錄>/"`。存放位置是 `<targetPrefix><原來的鍵>`。

4. 透過 SMB，確認被允許的使用者和未被允許的使用者能否打開同一個檔案。**2 個使用者的連線，要用不同的伺服器名稱來建立。** 用同一個伺服器名稱更換憑證，會沿用之前的連線。每次連線都要確認退出程式碼。

   ```powershell
   net use * /delete /y
   net use \\<SVM 的 DNS 名稱>\<共享名> * /user:EXAMPLE\<允許的使用者>
   net use \\<SVM 的 IP 地址>\<共享名> * /user:EXAMPLE\<不允許的使用者>
   Get-Content \\<SVM 的 DNS 名稱>\<共享名>\<父目錄>\<鍵>
   Get-Content \\<SVM 的 IP 地址>\<共享名>\<父目錄>\<鍵>
   ```

5. 啟用 ONTAP 的審計，並在父目錄上設定 SACL。日誌的存放位置，是用 FSx 的 API 建立的另一個磁碟區（測量中為 5 GiB，junction path 為 `/audit_logs`）。下面的請求體是根據回讀的設定組裝的，實際測量中傳送的請求體的全文沒有保留。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端點>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名稱>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<管理端點>/api/protocols/audit?svm.name=<SVM 名稱>&fields=*"
   ```

   回讀時確認 `enabled`、`events.file_operations`、`log_path`。在 `events` 中放入 `authorization_policy_change` 時，被以 `Unexpected argument` 拒絕。

   在父目錄上設定的 SACL，是以 `ContainerInherit` 和 `ObjectInherit` 設定針對 Everyone 的成功審計（讀取和寫入）。測量中，工作組透過 SMB 寫入 SACL，加入 AD 的則透過 ONTAP REST 設定。透過 SMB 寫入的使用者，要事先授予 `SeSecurityPrivilege`。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端點>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名稱>"}, "name": "<CIFS 伺服器名>\\<使用者名>", "privileges": ["sesecurityprivilege"]}'
   ```

   SACL 的回讀，用 `/api/protocols/file-security/permissions/<SVM 的 UUID>/<對以 junction path 開頭的路徑做 URL 編碼後的值>`。用 ONTAP 的 CLI（`vserver security file-directory ntfs sacl`）設定的方法，沒有測量。

6. 在 CloudTrail 中，啟用 Access Point 的資料事件。下面的命令是根據 CloudTrail 文檔中 `resources.type` 的值（`AWS::S3::AccessPoint`）組裝的，本次測量中沒有執行。測量中使用了以全部 Access Point 為物件的現有 trail，以及以名稱以固定字首開頭的 Access Point 為物件的 trail。

   ```bash
   aws cloudtrail put-event-selectors --trail-name <trail 的名稱> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. 讀取 ONTAP 的審計檔案和 CloudTrail 的日誌，按鍵和時間進行比對。ONTAP 的日誌，在關閉檔案的操作（相當於 ONTAP 的 `rotate-log` 的操作）之後才能讀取。CloudTrail 的資料事件，從投遞目標的 S3 的日誌檔案中讀取。

#### 期望的結果

條件：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），NTFS 樣式的磁碟區。工作組的 SVM 和加入 AD 的 SVM 是不同的檔案系統。每個專案 3 次以上（狀態機器的完整執行，以及域控制器的不可達，為 1 次）。次數和各環境的結果，在[權限與審計的確認結果](#權限與審計的確認結果)中。

| 確認的專案 | 期望的結果 |
|---|---|
| 匯入的檔案的所有者和 ACL | 所有者是 Access Point 的 WINDOWS 使用者。ACL 繼承自父目錄。與 `PutObject` 相同。隱式建立的目錄也相同 |
| 父目錄的 ACL 中沒有 Access Point 的使用者 | `CopyObject` 以 `AccessDenied` 結束，檔案和目錄都不會建立 |
| SMB 的允許和拒絕 | 被允許的使用者可以讀取和追加，未被允許的使用者的讀取、追加、列出被拒絕 |
| ONTAP 的審計（S3 的路徑） | 在有 SACL 的父目錄之下，`CopyObject` 為 4656（Create Object），`Source=HTTP`，使用者只有 SID（名稱為 `Not Present`）。`GetObject` 為 4663（Read Object）。沒有區分 `CopyObject` 和 `PutObject` 的欄位。沒有 SACL 的父目錄之下為 0 條 |
| ONTAP 的審計（SMB 的路徑） | `Source=CIFS`，使用者名可以解析 |
| CloudTrail 的資料事件 | 可以讀到 `CopyObject` 的呼叫方（`userIdentity`）、存放位置的鍵、複製源的儲存貯體和鍵（`x-amz-copy-source`）。不會出現檔案系統一側的使用者 |
| 帶有 POSIX 中繼資料（`file-owner` 等）的物件 | 不會出錯，也不會反映到所有者、ACL、更新時間。`HeadObject` 返回傳入的值 |

#### 失敗時的判斷方法

| 症狀 | 確認的內容 | 判斷方法與處理 |
|---|---|---|
| `CopyObject` 為 `AccessDenied`，存放位置什麼都沒有建立 | 在父目錄的 ACL 不包含 Access Point 的使用者的組態下，工作組 6/6、加入 AD 7/7 被拒絕 | 用 `icacls` 或 ONTAP REST 讀取父目錄的 DACL，確認 Access Point 的使用者或其組的 ACE。添加之後重新匯入 |
| 對 Access Point 的操作為 `InvalidBucketState`（加入 AD） | 在刪除了域控制器的安全組的全部入站規則的 1 次測量中，從 65 秒之後起 `CopyObject` 和 `PutObject` 失敗 | 恢復通往域控制器的路徑（安全組）。`HeadBucket` 成功不能作為可達的證據。恢復規則之後，失敗仍間歇性地持續到約 18 分鐘（觀測到 1 次） |
| `icacls /grant` 或 `Set-Acl` 報 「No mapping between account names and security IDs」「Some or all identity references could not be translated」（工作組） | 認為是客戶端無法轉換本地使用者的 SID（未確認）。直接寫入 SID 也相同 | 用步驟 2 的 .NET 的 `SetAccessControl`，只寫入 DACL |
| `icacls /inheritance:r` 之後，所有者也不能建立子項 | 在 3 個父目錄上重現 | 在停止繼承的同一個操作中，添加自己的 ACE |
| 未被允許的使用者的讀取看起來成功了 | 沿用了與同一個伺服器名稱之前的連線，或者沒有檢視連線的失敗（1 次） | 執行 `net use * /delete /y` 之後，用 DNS 名稱和 IP 地址區分伺服器，確認連線的退出程式碼後重新測量 |
| 用於管理的使用者既不能列出父目錄，也不能執行 `icacls`（加入 AD） | 沒有放入父目錄的 ACL 的目錄管理員使用者不是 Domain Admins 的成員，也沒有被當作 SVM 的儲存管理員 | 用於管理的使用者也要放入父目錄的 ACL |
| SMB 的列出不是拒絕，而是「意外的網路錯誤」（加入 AD） | 未被允許的使用者的 3 次列出中有 1 次 | 原因沒有確認。與拒絕一樣，讀取父目錄的 ACL 來確認 |
| ONTAP 的審計中沒有記錄 | 沒有 SACL 的父目錄之下為 0 條。日誌在關閉之前不能讀取 | 回讀父目錄是否有 SACL、審計是否為 `enabled`，關閉日誌之後再讀取 |

#### LDAP 的 UNIX 使用者作為 Access Point 檔案系統使用者的步驟

UNIX 安全樣式的磁碟區的 Access Point，以名稱接收檔案系統使用者（UNIX），由 ONTAP 把該名稱解析為 UID 和 GID。解析由 SVM 的 name service switch（ns-switch）的設定決定，`passwd` 和 `group` 兩者都需要有效的 source，例如 `files`（ONTAP 本地的 UNIX 使用者和 UNIX 組）或 `ldap`（[Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)，2026-12-09 確認）。`UnixUser` 的專案只有名稱，沒有用來傳遞 UID 和 GID 的專案（[OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html)，2026-12-09 確認）。使用 LDAP 的 UNIX 使用者，可以讓匯入的檔案的所有者成為 LDAP 的 `uidNumber` 和 `gidNumber`。

下面的命令是測量中使用的。請把 `<...>` 換成自己環境中的值。ONTAP REST 以 `fsxadmin` 呼叫檔案系統的管理端點。請求的正文是根據回讀的設定組裝的，沒有保留實測中傳送的正文的全文。LDAP 伺服器是同一個 VPC 中的 OpenLDAP 2.6.10（Ubuntu 24.04），埠 389，明文，匿名讀取。389 要從 FSx for ONTAP 的安全組中放行。LDAPS、STARTTLS、帶繫結的情況沒有測量（理由：時間）。

1. 以 RFC 2307 的模式，建立 SVM 的 LDAP 客戶端的組態。`schema` 以 ONTAP 的預設模式名 `RFC-2307`（大寫，連字元）傳遞。`rfc_2307` 不被 ONTAP 接受為模式名，以程式碼 4915203 被拒絕（1 次）。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端點>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名稱>"}, "servers": ["<LDAP 伺服器的 IP 地址>"], "schema": "RFC-2307", "base_dn": "<基礎 DN>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<管理端點>/api/name-services/ldap?svm.name=<SVM 名稱>&fields=*"
   ```

2. 把 ns-switch 的 `passwd` 和 `group` 設為 `files,ldap`。PATCH 會返回非同步的作業，因此用回讀來確認。

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<管理端點>/api/svm/svms/<SVM 的 UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<管理端點>/api/svm/svms/<SVM 的 UUID>?fields=nsswitch"
   ```

3. 把 LDAP 中存在的名稱指定為 `UnixUser`，建立 Access Point。無論能否解析使用者，建立的 API 都會返回 `CREATING`。用 `describe-s3-access-point-attachments` 等待，直到變為 `AVAILABLE` 或 `FAILED`。測量中為 12〜45 秒。

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<LDAP 中存在的使用者名>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point 的名稱> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point 的名稱> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. 執行匯入（`CopyObject`，或者狀態機器的 `targetPrefix`）。檔案的所有者，透過 NFS 掛載後用 `ls -ln` 讀取數值。在沒有設定 ID 域的對映的環境中，NFSv4.1 的所有者無論哪個使用者都顯示為 65534，因此所有者的確認用 NFSv3 進行（下表）。

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <鍵> --copy-source <源儲存貯體>/<鍵>
   sudo mount -t nfs -o vers=3 <SVM 的 NFS 端點>:/<junction> /mnt/v3
   ls -ln /mnt/v3/<鍵>
   ```

   SVM 的 unix-user 快取的設定，用下面的命令讀取。測量中，把 `ttl` 設為預設的 `P1D` 和 `PT1M` 這 2 種（`PT1M` 時的回讀，`ttl` 和 `negative_ttl` 均為 `PT1M`）。

   ```bash
   curl -sk --user fsxadmin "https://<管理端點>/api/name-services/cache/unix-user/settings/<SVM 的 UUID>"
   ```

#### LDAP 使用者的期望結果

條件：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），UNIX 安全樣式的磁碟區。LDAP 的使用者是 `ldapuser1`（uid 20001，主組 gid 20100）和 `ldapuser2`（uid 20002，主組 gid 20200）。組 `ldapgrp`（gid 20100）的成員只有 `ldapuser1`。次數和各條件，在 [LDAP、OIDC、UNIX 的審計、還原等待的確認結果](#ldapoidcunix-的審計還原等待的確認結果)中。

| 確認的專案 | 期望的結果 |
|---|---|
| 用只存在於 LDAP 的使用者建立 Access Point | `AVAILABLE`（3/3）。LDAP 設定之前（1/1）、從 ns-switch 中去掉 `ldap` 的狀態（3/3）、LDAP 和本地都沒有的名稱（3/3）、把數值的 UID 作為名稱的情況（3/3）為 `FAILED`。API 的呼叫成功，39〜45 秒之後變為 `FAILED` |
| 匯入的檔案的所有者（NFSv3） | uid 是 LDAP 的 `uidNumber`，gid 是 LDAP 的 `gidNumber`（使用者的主組），模式 644。`ldapuser1` 為 20001:20100，`ldapuser2` 為 20002:20200。`CopyObject` 和 `PutObject` 相同（每個 Access Point 各 3 次）。組的 `memberUid` 不會被使用 |
| 同一個檔案的所有者（NFSv4.1） | LDAP 的使用者和本地的 UNIX 使用者（對照）都是 uid 65534、gid 65534（`nobody`）。在 NFSv3 中可以讀取到數值。設定了 ID 域對映的情況沒有測量 |
| 模式 640 的檔案的讀取（所有者 20001，組 20100） | uid 20001、gid 20100（所有者和組一致的一側）用 NFSv3 可以讀取 3/3。uid 20002、gid 20200 為 3/3 `Permission denied`。NFSv4.1 也相同（各 1 次）。在 S3 中，`ldapuser1` 的 Access Point 的 `GetObject` 為 3/3 成功，`ldapuser2` 的 Access Point 為 3/3 `AccessDenied` |
| LDAP 伺服器的停止（停止 `slapd`，關閉埠 389） | 已解析的使用者的 Access Point 保持 `AVAILABLE`，`CopyObject` 和 `PutObject` 持續成功。`ttl=P1D` 時 5 分 8 秒內 28/28，`ttl=PT1M` 時 32 分 25 秒內 96/96。停止期間，用已解析的名稱建立 Access Point 為 `AVAILABLE`（3/3），用一次也沒有解析過的名稱為 `FAILED`（1/1）。在 6 小時 0 分 7 秒的停止（`ttl=PT1M`，1 次）中，對現有 6 個 Access Point 的 `CopyObject` 150/150 成功，沒有出現 `MISCONFIGURED`。停止期間的建立中，已解析的 `ldapuser1` 為 3/3 `AVAILABLE`，一次也沒有解析過的 `ldapuser9` 為 3/3 `FAILED` |
| LDAP 的 `uidNumber` 的更改 | 不會反映。透過現有 Access Point 的 `PutObject`、透過新的 Access Point、清除 ONTAP 的 `unix-user` 快取之後建立的 Access Point，都建立了舊 uid 的檔案（預設的 `ttl`（`P1D`）和 `PT1M` 各 3/3）。刪除該使用者名稱的所有 Access Point 再重新建立 1 個，得到了新的 uid（1/1）。只刪除最初的 1 個而保留其他的，得到的是舊 uid（1/1） |

根據這個結果，以下面幾點為前提。

- 使用者以名稱傳遞。把數值的 UID 傳給名稱欄時的處理，在確認的範圍內的文件（API 參考和使用者指南）中沒有找到，在實際環境中 3/3 為 `FAILED`。
- 已解析的 UID 和 GID，並沒有在每個請求時去查詢 LDAP。觀察：更改 LDAP 的 `uidNumber` 之後，現有的 Access Point 和清除快取之後建立的新 Access Point，都保持舊的 uid（各 3/3）。ONTAP 自身的 LDAP 查詢（相當於 `getpwbyname`）返回了新的 uid。規格的記載：`unix-user` 快取的預設 `ttl` 為 24 小時，刪除 `user-by-name` 會清除快取（[settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html)，2026-12-09 確認）。AWS 的頁面沒有寫 uid 是在建立時決定，還是在每個請求時決定（沒有找到記載。2026-12-10 確認，查閱的頁面：Troubleshooting S3 access point issues 和 OntapFileSystemIdentity）。判斷：保留舊 uid 的層在 `unix-user` 快取之外，其名稱不明。假設是「只要同一使用者名稱的 Access Point 還剩 1 個，就使用最初解析的 uid」。這來自各 1 次的觀測，機制沒有確認。下一步：更改 `uidNumber` 時，刪除該使用者的所有 Access Point 並重新建立，然後用 `ls -ln`（實際的檔案）和 `vserver services access-check authentication show-creds -node <node> -vserver <SVM> -unix-user-name <name> -show-partial-unix-creds true`（ONTAP 的解析結果）兩者確認。不要寫成清除快取或縮短 `ttl` 就會反映。詳情見 [Adoption Playbook 的筆記](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)。
- 比 6 小時更長的停止的行為沒有測量。在 6 小時 0 分 7 秒的停止（`ttl=PT1M`，1 次）中，現有的 Access Point 也沒有變為 `MISCONFIGURED`。定期讀取 `aws fsx describe-s3-access-point-attachments` 的 `Lifecycle` 和 `LifecycleTransitionReason`。

#### LDAP 的 Access Point 變為 FAILED 時的判斷方法

| 症狀 | 確認的內容 | 判斷方法與處理 |
|---|---|---|
| 建立約 40 秒之後 `Lifecycle=FAILED`，`LifecycleTransitionReason.Message` 為 `Failed to lookup the provided user in ONTAP.` | LDAP 設定之前、LDAP 和本地都沒有的名稱、數值的 UID、從 ns-switch 中去掉 `ldap` 的狀態，共 10 次，全部是這種形式 | 按順序確認。(1) 名稱是否存在於 LDAP（`ldapsearch`）。(2) 讀取 SVM 的 LDAP 組態（步驟 1 的回讀）。(3) ns-switch 的 `passwd` 和 `group` 兩者中是否都有 `ldap`。(4) 是否以字串傳遞名稱。修正之後，用 `aws fsx detach-and-delete-s3-access-point --name <名稱>` 刪除 `FAILED` 的 Access Point 並重新建立（`FAILED` 的會保留在列表中） |
| `LifecycleTransitionReason` 的 `OntapError` 為空 | `FAILED` 的所有情況下都為空，只有 `Message` 中有內容 | API 參考中有的 `OntapError` 一欄，在這種失敗中是空的。請讀取 `Message` |
| 想在 ONTAP 中確認名稱解析，但 `show-creds` 為 `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` 為 `405`，`cluster/nodes` 為 0 條（`fsxadmin` 的 REST，1 次） | 第 1 次返回了 `405`，所以用 REST 無法確認。在 2026-12-10 的測量中，帶 `-node`、`-vserver`、`-unix-user-name` 的 `show-creds` 透過 REST 的私有 CLI 返回了 `200`（各 1 次。是否是呼叫形式的差異造成的，沒有確認）。Access Point 的建立成敗也可以作為判斷依據 |
| 剛把 ns-switch 恢復為 `files,ldap` 之後 | 70 秒之後的建立為 3/3 `AVAILABLE` | 恢復之後，不用等待就可以建立 |
| LDAP 停止期間的建立 | 已解析的名稱為 `AVAILABLE`（3/3），一次也沒有解析過的名稱為 `FAILED`（1/1） | 恢復 LDAP 之後再建立 |

#### LDAP 的 TLS 設定與確認方法

這是 ONTAP 與 LDAP 伺服器之間使用 TLS 時的判斷。是 2026-12-10 的測量（ONTAP 9.19.1P4D3，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，1 臺 OpenLDAP 2.6.10 的 LDAP 伺服器，自簽名 CA，各情況 3 次，LDAP 為匿名讀取）的要點。各情況的伺服器日誌和設定，見 [Adoption Playbook 的筆記](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)。

| 情況 | ONTAP 的 LDAP 設定與伺服器的證書 | Access Point 的建立（3 次） |
|---|---|---|
| 明文（對照） | 埠 389，沒有 TLS | 3/3 `AVAILABLE` |
| STARTTLS | 埠 389。把伺服器的 CA 放入 SVM，證書的 SAN 中有伺服器的 IP | 3/3 `AVAILABLE`（伺服器日誌中有 `STARTTLS` 和 `TLS established`） |
| LDAPS | 埠 636（`ldaps_enabled`），相同的證書 | 3/3 `AVAILABLE` |
| 由沒有放入 SVM 的 CA 簽名的證書（STARTTLS 和 LDAPS 各 3 次） | 同上 | 6/6 `FAILED` |
| 證書的 CN 和 SAN 與伺服器的 IP 不一致（STARTTLS 和 LDAPS 各 3 次） | 同上 | 6/6 `FAILED` |
| 伺服器沒有 TLS（STARTTLS） | `slapd` 對 STARTTLS 返回 `Protocol error (2)` | 3/3 `FAILED` |

- 觀察：`FAILED` 的訊息，無論原因為何都是 `Failed to lookup the provided user in ONTAP`（15/15）。原因出現在 ONTAP 的 LDAP 狀態（`GET /api/name-services/ldap/{svm.uuid}?fields=status`）中：CA 不一致時為 `certificate verify failed (unable to get local issuer certificate)`，位址不一致時為 `hostname (<IP>) does not match CN`。ONTAP 在 `PATCH` LDAP 組態時會驗證連線，並以 `400`（`Certificate verification failed`）拒絕了無效的證書。指定 `skip_config_validation=true` 時，組態被接受，狀態變為 `down`。證書無效時，ONTAP 沒有退回到明文。為 STARTTLS 把埠設為 636 的 `PATCH` 被 `400`（`Cannot use port "636" when "ldaps_enabled" is "false"`）拒絕
- 規格的記載：STARTTLS 需要安裝 LDAP 伺服器的自簽名根 CA 證書，埠保持預設的 389（[Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html)，2026-12-10 確認）。REST 的欄位見 [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html)（2026-12-10 確認）。LDAPS 的步驟頁面沒有閱讀
- 判斷：可以說的是：把自簽名 CA 放入 SVM，伺服器的證書由該 CA 簽名，並且伺服器的位址與 CN 或 SAN 一致時，STARTTLS 和 LDAPS 可以運作。CA 不一致、位址不一致、伺服器沒有 TLS 時，無法建立 Access Point。不能說的是：證書的到期（理由：技術上困難。OpenSSL 3.0 的 `x509 -req` 無法建立過去到期日的證書）、多臺 LDAP 伺服器，以及 LDAPS 步驟的規格（理由：時間）
- 下一步：`servers` 中寫 IP 位址時，在證書的 SAN 中放入相同的 IP。更改 LDAP 組態之後，建立 Access Point 之前，讀取 `GET /api/name-services/ldap/{svm.uuid}?fields=status`，確認狀態沒有停留在 `down`。STARTTLS 時不要更改埠

#### 在已加入 AD 的 SVM 上匯入的判斷

這是 2026-12-09 到 2026-12-10（UTC）的測量：ONTAP 9.19.1P4D3，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），加入 AWS Managed Microsoft AD 的 SVM（啟用 NFS v4.1 和審計），以 `MapConcurrency=4` 和 `ApprovalSigning` 匯入。詳情見 [Adoption Playbook 的筆記](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)。

- 所有者、ACL 和審計（NTFS 樣式的磁碟區，WINDOWS 的 Access Point）：5 個檔案的匯入執行了 3 次，3/3 以 `INGEST_VERIFIED` 結束。匯入的全部 15 個檔案，所有者都是 Access Point 的域使用者，ACL 繼承自父目錄。SMB 的允許和拒絕在 9/9 的確認中與期望一致（與匯入使用者相同的使用者 `authorized` 被允許，`denied` 和不在 Administrators 中的 `Admin` 被拒絕）。ONTAP 的審計記錄了 `Source=HTTP` 的 4656 和 4663，主體只有 SID（`SubjectUserName` 為 `Not Present`）
- 把 AD 域使用者的名稱作為 UNIX 樣式 Access Point 的使用者
  - 觀察：即使有 `win_unix` 的對映，用 `AVDGOVK\authorized` 和 `authorized` 建立都以 `FAILED` 結束。在 SVM 的 files 中新增同名的 UNIX 使用者之後變為 `AVAILABLE`，ONTAP REST 顯示所有者 uid 21001、gid 1000、模式 644（4 個檔案中 2 個檔案各自相同）
  - 規格的記載：`UnixUser` 必須透過 ONTAP 的 ns-switch 的 passwd 和 group（files、ldap）解析為 uid 和 gid。沒有提到名稱對映（[Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)，2026-12-10 確認。查閱的頁面：同一頁、`create-access-points.html`、`s3-ap-manage-access-fsxn.html`）
  - 判斷：`UnixUser` 只透過 passwd 和 group 解析，不使用 `win_unix`。要把 AD 的使用者用於 UNIX 的 Access Point，SVM 的 files 或 LDAP 中需要有 UNIX 使用者。次數是 `AVDGOVK\authorized` 和 `authorized` 各 1 次，`denied` 3 次，新增 UNIX 使用者之後建立的 Access Point 1 個
  - 下一步：UNIX 樣式的磁碟區的 Access Point，先用 `vserver services name-service unix-user create`（或 LDAP）決定 uid 和 gid，再建立。需要與 AD 的 SID 對應時，使用 NTFS 樣式的磁碟區和 WINDOWS 的 Access Point
- NFS 客戶端把所有者顯示為 `65534`
  - 觀察：ONTAP REST 返回了 uid 20001（對照）和 21001，但 NFSv4 的客戶端對對照顯示 `65534 65534`，對 `authorized` 顯示 `21001 65534`。客戶端上沒有同名的使用者和組
  - 規格的記載：ONTAP 以名稱傳遞 NFSv4 的所有者，ID 域是 NIS 域，沒有 NIS 域時是 DNS 域（[Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html)，2026-12-10 確認）
  - 判斷：顯示的差異，推測是因為客戶端解析 NFSv4 名稱失敗（推測）。ONTAP 中的值才是正確的所有者。但是 `idmapd.conf` 的 `Domain` 沒有設定，沒有確認域是否一致
  - 下一步：用 ONTAP REST，或者用 `sec=sys` 的 NFSv3 比較 uid。要讓 NFSv4 上的名稱一致，在客戶端建立同名的使用者和組
- 使用 Kerberos NFS（`krb5`、`krb5i`、`krb5p`）時，銷燬票證之後掛載仍然可用
  - 觀察：對匯入的檔案，`authorized` 在 3 種模式下都可以讀取、列出和建立，`denied` 在 `krb5` 下建立時為 `Permission denied`（3/3）。沒有票證的新掛載，即使是 `authorized` 也是 `Permission denied`（3/3）。執行 `kdestroy` 並保持掛載時，讀取和建立仍然成功（3 次）。匯入（`Source=HTTP`）不伴隨 Kerberos 的登入（4624）。NFSv4 的 Kerberos 登入沒有出現在審計中
  - 規格的記載：RPCSEC_GSS 的安全上下文是兩端共有的、用憑證建立的狀態（[rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html)，2026-12-10 確認）。man 頁面沒有說明上下文的有效期與票證刪除的關係
  - 判斷：認為已建立的上下文被繼續使用（沒有確認。沒有等到上下文過期）。票證過期或被刪除，不一定會停止透過已在使用的掛載的存取
  - 下一步：要切斷存取，卸載掛載。沒有測量等待票證有效期（預設 10 小時）過去的情況（理由：時間）
- 以 `sec=sys` 用 NFS 掛載 NTFS 樣式的磁碟區時，可能出現 `access denied by server`
  - 觀察：`sec=sys` 的掛載失敗了 2 次，第 3 次成功。其間依次更改了匯出策略規則、NFS 的憑證快取和 root 的 `unix_win` 對映（`root` 對映到電腦帳戶）
  - 規格的記載：NFS Kerberos 的要求頁面（2026-12-10 確認）沒有寫 NTFS 樣式的磁碟區需要從 UNIX 使用者到 Windows 使用者的對映
  - 判斷：原因是 root 的 `unix_win`、匯出策略規則或快取之一，因為同時更改了 3 個條件，無法分離。認為 root 的 `unix_win` 是原因（沒有確認）
  - 下一步：透過 NFS 使用 NTFS 樣式的磁碟區時，先建立 root 和各 UNIX 使用者的 `unix_win` 對映。要分離原因，只刪除 root 的 `unix_win`，測量 3 次掛載是否再次失敗（這次的測量沒有進行）
- 關閉繼承的父目錄下的 1,000 個檔案
  - 觀察：在用 `icacls /inheritance:r` 關閉了繼承的父目錄（只有 `authorized`、`GrpA`、Administrators 和 SYSTEM）下，匯入了 1,000 個 1 KiB 的物件。4 次執行全部是 1,000/1,000 `INGEST_VERIFIED`，所有檔案的 ACL 都只有這 4 個主體，沒有 Everyone（繼承磁碟區預設值的對照父目錄下，1,000 個檔案全部有 Everyone 完全控制）。耗時：2 次單獨執行為 705.5 秒和 669.0 秒，與其他執行同時開始的 3 次為 642.5 秒、1,027.1 秒和 637.4 秒（對照父目錄）。Lambda 的失敗和節流為 0
  - 規格的記載：匯入的並行度是 `MapConcurrency`（這裡為 4）。AWS 的公開文件沒有保證每個檔案的耗時（查閱的頁面：只有本模式的 README。沒有查閱 AWS 的文件）
  - 判斷：3 次同時執行中，只有 1,027.1 秒的一次較慢，其原因無法確定。不要把 1 次的耗時一般化
  - 下一步：耗時的估算以單獨執行為依據（`MapConcurrency=4` 時 1,000 個檔案為 669〜705 秒），並分別測量並行執行的情況

#### 以 OIDC 的身份作為呼叫方的組態

這是把呼叫方（呼叫 `CopyObject` 等的主體），不是 IAM 的使用者或角色，而是外部 OIDC IdP 的身份的組態。測量中，把 Amazon Cognito 的使用者池作為 IdP。在 IAM 中註冊 OIDC 提供商，並在角色的信任策略中允許 `sts:AssumeRoleWithWebIdentity`。所擔任的角色，由 Access Point 的策略和 IAM 的策略進行授權。檔案系統一側的授權，不是 OIDC 的身份，而是 Access Point 的檔案系統使用者。

1. 在 IAM 中註冊 OIDC 提供商。issuer 是 `https://cognito-idp.<區域>.amazonaws.com/<使用者池 ID>`，客戶端 ID 是 Cognito 的應用客戶端的 ID。下面的命令是按 IAM 文件的形式寫的，沒有保留測量中執行的參數的全文。

   ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<區域>.amazonaws.com/<使用者池 ID> \
     --client-id-list <應用客戶端的 ID>
   ```

2. 在角色的信任策略中，寫入 `aud` 和 `sub` 的條件。`<ISS>` 是從 issuer 中去掉 `https://` 的 `cognito-idp.<區域>.amazonaws.com/<使用者池 ID>`。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<賬戶 ID>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<應用客戶端的 ID>", "<ISS>:sub": "<允許的使用者的 sub>"}}
     }]
   }
   ```

   IAM 的 OIDC 的預設條件鍵是 `amr`、`aud`、`email`、`oaud`、`sub`（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)，2026-12-09 確認）。想按組收窄，把 `<ISS>:cognito:groups` 和 `<ISS>:groups` 寫入條件時，`create-role` 以 `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` 被拒絕（2 次）。測量中用 `sub` 收窄。按組篩選的組態（用 Cognito 的 Pre token generation Lambda 把組名放入 `principal_tags`），見「[OIDC 的群組篩選、權杖的過期與 SAML](#oidc-的群組篩選權杖的過期與-saml)」。在使用者池一側按組區分應用客戶端（`aud`）的設計沒有測量（理由：範圍外）。

3. 在 Access Point 的策略中，點名允許角色，並拒絕其他的。用於管理的角色，放入例外。策略用 `aws s3control put-access-point-policy --account-id <12 位> --name <Access Point 的名稱> --policy file://ap-policy.json` 附加。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<賬戶 ID>:role/<OIDC 用的角色>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<區域>:<賬戶 ID>:accesspoint/<Access Point 的名稱>", "arn:aws:s3:<區域>:<賬戶 ID>:accesspoint/<Access Point 的名稱>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<區域>:<賬戶 ID>:accesspoint/<Access Point 的名稱>", "arn:aws:s3:<區域>:<賬戶 ID>:accesspoint/<Access Point 的名稱>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<賬戶 ID>:role/<OIDC 用的角色>", "arn:aws:iam::<賬戶 ID>:role/<管理用的角色>"]}}}
     ]
   }
   ```

4. 用 IdP 簽發的 ID 權杖，擔任角色並進行呼叫。權杖不要儲存到檔案中，或者在使用之後刪除。

   ```bash
   aws sts assume-role-with-web-identity --role-arn <OIDC 用的角色的 ARN> --role-session-name <每個使用者的名稱> --web-identity-token file://<權杖的檔案>
   ```

   用返回的臨時憑證呼叫 `aws s3api copy-object`。要區分使用者，使用的不是角色，而是會話名稱（`roleSessionName`）和 `sub`。

測量的結果如下。條件是：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，UNIX 樣式的磁碟區，Access Point 的使用者是 ONTAP 本地的 UNIX 使用者（uid 30001，gid 30100）。

| 確認的專案 | 期望的結果 |
|---|---|
| 用被允許的使用者的權杖擔任角色並執行 `CopyObject` | 擔任 3/3 成功，`CopyObject` 3/3 成功 |
| 用沒有被允許的使用者的權杖擔任角色 | 3/3 `AccessDenied`（`Not authorized to perform sts:AssumeRoleWithWebIdentity`）。被允許的使用者擔任信任的 `sub` 不同的角色的對照也是 `AccessDenied`（1/1） |
| 用 Access Point 的策略拒絕其他的角色 | 被允許的角色 3/3 成功。擔任成功但策略不允許的角色，為 3/3 `AccessDenied`（CloudTrail 的 `errorMessage` 為 `with an explicit deny in a resource-based policy`），不會建立檔案。作為例外的管理用的 SSO 角色 3/3 成功 |
| CloudTrail 的管理事件（`AssumeRoleWithWebIdentity`） | `userIdentity.type` 為 `WebIdentityUser`。`identityProvider`（issuer）、`userName`（`sub`）、`principalId`、`responseElements` 的 `subjectFromWebIdentityToken`、`provider`、`audience`、`requestParameters.roleArn`、`roleSessionName` 中留有 OIDC 的身份（成功 11 條） |
| CloudTrail 的資料事件（`CopyObject`、`GetObject`） | `userIdentity.type` 為 `AssumedRole`（不是 `WebIdentityUser`）。角色的 ARN 上帶有會話名稱，OIDC 的身份留在 `sessionContext.webIdFederationData` 的 `federatedProvider` 和 `attributes`（`<ISS>:amr`、`:aud`、`:sub`）中。每執行 1 次 `CopyObject`，附帶 1 條 `AWS Internal` 的 `GetObject` |
| 失敗的 `AssumeRoleWithWebIdentity` | 所使用的 trail 中為 0 條（用 `lookup-events` 也是 0 條）。失敗了 4 次。沒有確認沒有出現在 trail 中的原因 |
| 檔案一側（所有者和 ONTAP 的審計） | OIDC 的 6 次和 SSO 的 6 次的建立，全部是 uid 30001、gid 30100，ONTAP 的審計是 `Source=HTTP`、`uid=30001 gid=30100` 的 12 條。OIDC 的 `sub`、角色、會話名稱，在檔案和審計中都不會出現 |

「誰」呼叫的留在 CloudTrail 中，「以哪個檔案的身份」建立的留在 ONTAP 的審計中，因此用鍵和時間來比對。用於 CloudTrail 記錄的 trail，是這次會話沒有建立的現有 trail。

也嘗試了用 S3 Access Grants 把權限授予 OIDC 的身份的組態。S3 Access Grants 的文件中作為位置列出的，是預設的 `s3://`、儲存貯體、儲存貯體中的字首（[concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html)、[locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html)，2026-12-09 確認）。FSx for ONTAP 的文件中作為 Access Point 的授權列出的，是呼叫方的 IAM 策略、Access Point 的策略、VPC 端點的策略、SCP、檔案系統使用者（[Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)，2026-12-09 確認）。實測中，可以建立對通用儲存貯體的字首的 grant，`GetDataAccess` 返回了 `s3://<儲存貯體>/t5/*`（對照）。以 FSx for ONTAP 的 Access Point 為物件的 grant，把別名作為儲存貯體指定時為 `InvalidAccessGrant`（提示找不到所請求的 S3 儲存貯體的訊息），以 Access Point 的 ARN 的形式為 `InvalidAccessGrant: The specified Access Grant is invalid`，無法建立（各 1 次）。因此，呼叫方的收窄，用 Access Point 的策略和 IAM 的角色來進行。註冊位置的角色的信任策略中，需要 `aws:SourceArn` 和 `aws:SourceAccount` 的條件（添加之前為 `InvalidIamRole`，1 次）。

#### OIDC 的群組篩選、權杖的過期與 SAML

這是 2026-12-10 的測量。OIDC 的 IdP 是 Amazon Cognito 的使用者池（Essentials，Pre token generation Lambda `V2_0`），SAML 的 IdP 是 EC2 上的 Keycloak 26.8.2（`start-dev`）。Access Point 的使用者是 ONTAP 的本地 UNIX 使用者（uid 30001、gid 30100）。詳情見 Adoption Playbook 的 [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) 和 [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) 的筆記。

- 按組篩選（OIDC）
  - 觀察：Lambda 把組名放入了 ID 權杖的 `https://aws.amazon.com/tags` 下的 `principal_tags.group`。用 `oidc-allowed`（屬於組 `ingest-writers`）和 `oidc-denied`（不屬於任何組），以 3 種篩選方式各執行 6 次。在信任策略中使用 `aws:RequestTag/group` 時，`oidc-denied` 的擔任為 `AccessDenied` 6/6。在角色的身份策略中使用 `aws:PrincipalTag/group`，或者在 Access Point 的策略中對 `aws:PrincipalTag/group` 使用 `Deny` 時，擔任為成功 6/6，`CopyObject` 為 `AccessDenied` 6/6。`oidc-allowed` 在所有方式下都是成功 6/6。信任策略中沒有 `sts:TagSession` 時，即使是被允許的使用者也是 `AccessDenied` 6/6（對照）。建立的 42 個檔案全部是 uid 30001、gid 30100，OIDC 的 `sub` 和組沒有出現在檔案的所有者中
  - 規格的記載：IAM 的 OIDC 條件鍵是 `amr`、`aud`、`email`、`oaud` 和 `sub`，不能使用組（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)，2026-12-10 確認）
  - 判斷：要按組篩選，IdP 必須把組作為工作階段標籤（`principal_tags`）傳遞，並且信任策略必須允許 `sts:TagSession`。3 個篩選位置都可以運作
  - 下一步：選擇 1 個篩選位置。確認拒絕時，要區分擔任失敗（信任策略）和 `CopyObject` 失敗（身份策略、Access Point 的策略）
- 權杖的過期
  - 觀察：在 `exp` 之後，`AssumeRoleWithWebIdentity` 到 288 秒為止仍然成功，308 秒時返回了 `ExpiredTokenException`（3/3 的權杖邊界相同，以 20 秒的間隔確認）。已擔任的工作階段（`DurationSeconds=900`）在權杖過期之後，`CopyObject` 仍然成功 3/3，擔任之後過了 900 秒則返回 `ExpiredToken` 3/3
  - 規格的記載：IAM 在 `exp` 之後，為了時鐘偏差允許 5 分鐘的寬限（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)，2026-12-10 確認）
  - 判斷：觀察到的邊界（288〜308 秒）與規定的 5 分鐘一致。權杖過期之後，仍然可以在 5 分鐘內擔任角色，已擔任的工作階段在工作階段過期之前都可以使用。使權杖失效（例如 Cognito 的 `GlobalSignOut`）時，已擔任的工作階段是否會停止，不明（理由：範圍外）
  - 下一步：要切斷呼叫方，不要依賴權杖的過期。縮短角色的工作階段（`DurationSeconds`），或者在 Access Point 的策略中拒絕（`Deny` 在 6/6 中生效。工作階段中途更改策略沒有測量）
- 擔任失敗不會出現在 CloudTrail 中
  - 觀察：成功的 101 個 `AssumeRoleWithWebIdentity` 事件，`userIdentity.type` 全部為 `WebIdentityUser`，`requestParameters.principalTags` 為 `{"group":"ingest-writers"}`（87 個事件）或 `{"group":"none"}`（14 個事件）。失敗（至少 18 次 `AccessDenied` 和至少 20 次 `ExpiredTokenException`）在 ap-northeast-1 和 us-east-1 的 `lookup-events` 中為 0 個事件。資料事件的 `userIdentity.type` 為 `AssumedRole`，OIDC 的 `sub` 等留在 `sessionContext.webIdFederationData` 中，`principal_tags` 沒有出現
  - 規格的記載：CloudTrail 會記錄未經身份驗證的 `AssumeRoleWithWebIdentity` 請求，但不符合被視為合法的條件的請求可能不會被記錄（[Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html)，2026-12-10 確認）
  - 判斷：觀察結果與這個有條件的記載並不矛盾。在什麼條件下失敗不會被記錄，不明
  - 下一步：不要只用 CloudTrail 的管理事件監控失敗。同時使用 Cognito 的日誌和 IdP 的日誌
- 使用 SAML 2.0 的呼叫方
  - 觀察（各 3 次）：用帶有 Role 屬性的 SAMLResponse 執行 `assume-role-with-saml`，成功 3/3，`CopyObject` 成功 3/3。在有效期內再次使用同一個 SAMLResponse，也成功 3/3。沒有 Role 屬性的 SAMLResponse，返回了 `InvalidIdentityToken`（`Invalid base64 SAMLResponse`）3/3。發行 330 秒之後返回了 `ExpiredTokenException`（`Token must be redeemed within 5 minutes of issuance`）3/3，而已擔任的工作階段在 330 秒之後 `CopyObject` 仍然成功 3/3。建立的 9 個檔案全部是 uid 30001、gid 30100，SAML 的 NameID 沒有出現在檔案中
  - 規格的記載：Role 屬性必須包含 1 個以上的角色與提供者的組合（[Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html)，2026-12-10 確認）。錯誤訊息和 SAMLResponse 的重複使用沒有記載（沒有找到記載。查閱的頁面：同一頁和 `troubleshoot_saml.html`）
  - 判斷：拒絕符合規格，但 `Invalid base64 SAMLResponse` 沒有指出原因（缺少 Role 屬性）。把它理解為「base64 壞了」而去懷疑 IdP 的編碼，是繞了遠路。SAMLResponse 可以在 5 分鐘內重複使用。對於沒有 Role 屬性的回應，因為同時修正了 3 處，沒有分離原因是缺少簽名、Role 的值不是 ARN，還是設定生效的時間
  - 下一步：遇到這個錯誤時，先解碼 SAMLResponse，確認有沒有 Role 屬性。因為 SAMLResponse 可以重複使用，不要保留在記錄中。`SubjectConfirmationData` 的 `NotOnOrAfter`（1 分鐘）和 `Conditions`（5 分鐘）哪一個有效，沒有測量（理由：時間）
  - 呼叫方的記錄：CloudTrail 的管理事件 `AssumeRoleWithSAML` 出現了 6 次（與 6 次成功一致），`userIdentity.type=SAMLUser`，NameID 在 `userName` 中，`sAMLAssertionID` 和 `roleSessionName` 在 `requestParameters` 中。6 次失敗為 0 個事件。資料事件是 `AssumedRole`，顯示使用者的只有角色的工作階段名稱

#### 在 UNIX 磁碟區上設定 NFSv4 的審計 ACE 進行審計的步驟

在 UNIX 安全樣式的磁碟區中，代替 SMB 的 SACL，用 NFSv4 的 ACL 的審計 ACE，決定 ONTAP 審計的物件。測量的條件是：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，UNIX 樣式的磁碟區（Access Point 的使用者是 root）。

1. 啟用 SVM 的 NFSv4 的 ACL。預設是 `v40_features.acl_enabled` 和 `v41_features.acl_enabled` 均為 `false`。在啟用之前不能使用 `nfs4_setfacl`（在客戶端中安裝 `nfs4-acl-tools`）。

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<管理端點>/api/protocols/nfs/services/<SVM 的 UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<管理端點>/api/protocols/nfs/services/<SVM 的 UUID>?fields=protocol"
   ```

2. 啟用 ONTAP 的審計。日誌用的磁碟區，與 NTFS 的步驟 5 相同，用 FSx 的 API 另外建立（這次測量的 junction path 是 `/audit_log`）。正文是根據回讀的設定組裝的。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端點>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名稱>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. 用 NFSv4.1 掛載，在存放位置的父目錄上設定審計 ACE。`U` 是審計的 ACE，`f` 和 `d` 是對檔案和目錄的繼承，`S` 和 `F` 是成功和失敗的記錄。透過回讀，確認了父目錄的 ACE，以及繼承到其下新建立的檔案上的 ACE（`U:SF:EVERYONE@:rwadxtTnNcCoy`）。

   ```bash
   sudo mount -t nfs -o vers=4.1 <SVM 的 NFS 端點>:/<junction> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<父目錄>
   sudo nfs4_getfacl /mnt/v4/<父目錄>
   ```

4. 執行 `CopyObject`、`PutObject`、`GetObject`，關閉日誌之後讀取。從關閉到能看到日誌檔案（`audit_<SVM 名稱>_D….xml`），用了 20〜60 秒。NFS 的讀取，在丟棄客戶端的頁面快取（`echo 3 > /proc/sys/vm/drop_caches`）之前，審計中為 0 條。這是因為寫入之後立即進行的讀取，從快取中返回。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端點>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<SVM 名稱>"}'
   ```

記錄的結果如下（在有 NFSv4 的審計 ACE 的父目錄之下。各 3 次，`uid 20001` 的 NFSv4.1 的寫入為 1 次）。

| 操作 | 審計的記錄 | `Source` | 主體 |
|---|---|---|---|
| S3 的 `CopyObject`、`PutObject` | `4656 Create Object`（`CopyObject` 和 `PutObject` 形式相同。沒有區分的欄位。不附帶 `4663 Write Object`） | HTTP | `SubjectUnix Uid=0 Gid=1`（Access Point 的 root。數值） |
| S3 的 `GetObject` | `4663 Read Object` | HTTP | 相同 |
| NFSv3 的寫入 | `4656 Create Object` 和 `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| NFSv4.1 的寫入 | `4656 Open Object`、`4663 Write Object`、`4658 Close Object` | NFSv4 | `Uid=0`，以 `uid 20001` 寫入時為 `Uid=20001 Gid=20100`（不是名稱，而是數值） |
| NFS 的讀取（丟棄快取之後。NFSv3 為 6 次，NFSv4.1 為 3 次） | `4663 Read Object`（NFSv4 還附帶 `4656` 和 `4658`） | NFSv3、NFSv4 | `Uid=0 Gid=0` |
| 沒有審計 ACE 的父目錄之下的全部操作（S3 和 NFS，各 3 次） | 0 條 | | |

即使設定了 NFSv4 的審計 ACE，Access Point 的 `CopyObject`、`PutObject`、`GetObject`（9/9）也沒有變為 `AccessDenied`。在 UNIX 樣式中，與 NTFS 的 SMB 的記錄不同，`SubjectUnix` 中是數值的 uid 和 gid，沒有使用者名。IAM 的主體不會出現在審計中。日誌用的磁碟區的撤除，與 NTFS 相同，要先刪除審計的設定（[故障時的處理](#故障時的處理)）。

#### 設計的指引

| 想知道的內容 | 檢視的位置 | 該記錄中不會出現的內容 |
|---|---|---|
| 哪個 IAM 主體，從哪個儲存貯體的哪個鍵，複製到了哪個鍵 | CloudTrail 的資料事件（`userIdentity`、`x-amz-copy-source`、`key`） | 檔案系統一側的使用者（包括 SID） |
| 哪個檔案標識（SID）建立並讀取了哪個路徑 | ONTAP 的審計（`Source=HTTP`）。只限有 SACL 的父目錄之下 | IAM 主體、呼叫方的 IP 地址（`SubjectIP` 是 AWS 一側的地址）、是複製這件事、複製源的讀取 |
| 誰透過 SMB 打開了檔案 | ONTAP 的審計（`Source=CIFS`） | S3 路徑的操作 |

下面的 2 張表，按身份的種類，彙總檔案和記錄中會出現什麼。第 1 張是 Access Point 的檔案系統使用者的種類，第 2 張是呼叫方的身份的種類。

| Access Point 的檔案系統使用者 | 匯入的檔案的所有者 | ONTAP 審計的主體（S3 的路徑） |
|---|---|---|
| 工作組的 CIFS 伺服器的本地使用者（WINDOWS） | `<CIFS 伺服器名>\<使用者名>`，組為 `<CIFS 伺服器名>\None` | 只有 SID。`SubjectUserName` 為 `Not Present` |
| AD 的域使用者（WINDOWS） | `<域>\<使用者名>`，組為 `Domain Users` | 只有 SID。`SubjectUserName` 為 `Not Present` |
| LDAP 的 UNIX 使用者（UNIX） | uid 是 LDAP 的 `uidNumber`，gid 是 LDAP 的 `gidNumber`（用 NFSv3 讀取的數值） | 沒有測量 LDAP 使用者的審計（理由：時間）。本地的 UNIX 使用者為數值的 uid 和 gid |
| ONTAP 本地的 UNIX 使用者（UNIX） | ONTAP 的 unix-user 的 uid 和 gid（測量中的 `localuser1` 為 30001:30100） | `SubjectUnix` 的數值的 uid 和 gid（`uid=30001 gid=30100`）。root 為 `Uid=0 Gid=1`。不會出現名稱 |

| 呼叫方的身份 | CloudTrail 的主體 | 是否出現在檔案的所有者和 ONTAP 的審計中 |
|---|---|---|
| IAM 的角色（包括 Identity Center 的角色） | 資料事件的 `userIdentity.type` 為 `AssumedRole`。會出現角色的 ARN 和會話名稱。Identity Center 的使用者為 `onBehalfOf` | 不會出現。所有者和審計的主體，是 Access Point 的檔案系統使用者 |
| OIDC 的身份（`AssumeRoleWithWebIdentity`） | 管理事件為 `WebIdentityUser`（`identityProvider`，`userName` 是 `sub`）。資料事件為 `AssumedRole`，OIDC 的身份留在 `sessionContext.webIdFederationData` 中 | 不會出現。所有者和審計的主體，是 Access Point 的檔案系統使用者 |

- 審計由 2 種記錄分擔不同的作用，因此按鍵和時間進行比對。CloudTrail 的日誌檔案，在事件之後 9〜457 秒放置到 S3 中（工作組為 9〜301 秒的 36 條，加入 AD 為 10〜457 秒的 122 條）。ONTAP 的日誌在關閉之前不能讀取。每執行 1 次 `CopyObject`，會附帶 1 條複製源讀取的 `GetObject`（`AWS Internal`）的記錄，因此統計條數時要排除
- FSx for ONTAP 的 S3 Access Points 的相容性表把 `PutObjectAcl` 列為不支援（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)），因此匯入的檔案的 ACL，只由繼承自存放位置的父目錄來決定。在匯入之前，先在父目錄上設定 ACL。匯入之後更改父目錄的 ACL 時，對已匯入的檔案的反映，沒有測量（理由：範圍外）
- 匯入的檔案和隱式建立的目錄的所有者，始終是 Access Point 的使用者。執行匯入的人不會出現在所有者中，因此用 CloudTrail 追蹤。按部門的檢視權限，是把檢視的組放入父目錄的 ACL，而對 Access Point 的使用者只授予匯入所需的範圍。測量的是修改（Modify）權限，是否可以用更小的權限匯入，沒有測量（理由：時間）
- POSIX 中繼資料（`file-owner`、`file-group`、`file-permissions`、`file-mtime`），在 NTFS 的磁碟區中不會反映到所有者、ACL、更新時間。`HeadObject` 的響應是傳入的中繼資料，不是檔案實際的所有者，因此不用於權限的確認。`reapply.sh` 是在 NFS 上恢復 POSIX 的屬性，不會恢復 NTFS 的 ACL 和所有者（[屬性的重新設定](#屬性的重新設定)）
- 啟用了 ONTAP 審計的磁碟區和日誌用的磁碟區，在撤除之前要先刪除審計的設定。審計的設定殘留時，日誌用的磁碟區的刪除無法完成，SVM 的刪除以 `BadRequest` 停止（[故障時的處理](#故障時的處理)）
- 快照、SnapMirror、ARP 是匯入目標的磁碟區的設定。本節的測量中沒有設定。快照和 SnapMirror 在本模式中的行為，在「在實際環境的執行中確認的行為」中

## 核准操作

### 核准的決定方式

核准是人對「是否可以刪除」的判斷。複本核對一致是輔助訊號，不能代替判斷。保留和銷燬的規則、法令，以及是否屬於保全（法律保留）對象的判斷，不在本模式的範圍內，由使用者的組織決定。

| 角色 | 決定的事項 | 在本模式中的操作 |
|---|---|---|
| 資料所有者 | 對象的資料夾和天數、已排除保全對象、轉移之後的恢復要求 | 決定啟動的輸入（`prefix`、`olderThanDays`、`excludePrefixes`）。做出核准的判斷 |
| 啟動者 | 正確填寫輸入 | `start-execution`。把自己的 ARN 填入 `requestedBy` |
| 核准者 | 清單的內容是否可以核准 | `send-task-success` 或 `send-task-failure`。使用與啟動者不同的 IAM 角色 |
| 維運負責人 | 通知目標、對警示的處理、恢復請求的入口 | 訂閱通知主題、處理警示 |
| 審計負責人 | 確認核准和刪除的記錄 | 用 `AuditPrincipalArn` 指定的角色執行 `tools/verify_approval_chain.py` |

核准者透過通知和清單（`manifests/<runId>.json`）確認下面的專案。清單中包含選擇的條件（`selectionRule`）和各檔案的修改時間（ONTAP 返回時，為最後存取時間）。

| 檢視的內容 | 判斷 |
|---|---|
| 數量和大小的合計 | 是否在預想的範圍內。如果數量級不同，就拒絕 |
| 鍵的字首 | 是否只有對象資料夾。是否包含了保全對象 |
| 最後修改或最後存取的日期 | 是否符合選擇的條件（`olderThanDays`） |
| 儲存類別和最短保管期限 | 是否可以接受所選的類別和最短保管期限（90 天或 180 天） |
| 有無第 2 份複本 | 沒有時，刪除之後封存用儲存貯體中的物件就是唯一的複本。是否可以接受 |
| 有無超過 50 GiB 的檔案 | 有的話，無法恢復到 Access Point。從儲存貯體取出是否足夠 |
| 備份的保留期限 | 對刪除的核准，通知中附有確認備份保留期限的 1 句話。刪除之前要確認是否存在備份 |

核准是 CLI 的操作。資料所有者不使用 CLI 時，由所有者確認清單，透過工單等方式核准，持有核准用 IAM 角色的維運負責人執行 `send-task-success`。這種情況下，`approver` 是執行操作的維運負責人的 ARN，所以所有者的判斷記錄，要保留在工單等其他地方。可以把該工單的編號等寫入 `reference`（下一節「核准命令」中的 `send-task-success`）。

### 核准命令

核准的通知中不包含權杖。權杖在 Systems Manager Parameter Store 的 SecureString（`/<stack>/approvals/<runId>`）中。`<runId>` 在通知的主題（`Approval needed: archive run <runId>`）中。核准者是持有讀取該參數的權限和 `states:SendTaskSuccess` 權限的人。

通知中包含選擇的條件、儲存類別和最短保管期限、便於閱讀的大小，以及清單的 SHA-256。清單的摘要，在執行寫入的時刻儲存在執行的狀態中，如果在記錄核准的時刻，已儲存的清單與該摘要不同，就會以 `MANIFEST_CHANGED` 拒絕，不核准任何內容。通知中的 SHA-256，是供核准者與用 `aws s3api get-object` 等取得的清單的摘要進行核對的值。

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<工單編號等，資料所有者認可的記錄>\"}"
# 拒絕:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<原因>"
```

`reference` 是可選的，是 256 個字元以下的字串。它會進入台帳（`approvalReference`）、`manifests/<runId>-approval.json`，以及 `ApprovalSigning=true` 時的簽名記錄。進入簽名記錄的 `reference`，如果改寫台帳的值，驗證就會失敗。不是字串，或者超過 256 個字元的值是 `INVALID_REFERENCE`，不核准任何內容。

核准之後，`approval` 函式把 `approver` 與啟動時的 `requestedBy` 比較（`RequireSeparateApprover=true`，預設）。如果是同一主體，就不把任何內容設為 `APPROVED`，以 `APPROVAL_REFUSED` 結束。角色的 ARN 與該角色的會話 ARN，視為同一主體。如果不同，就把清單中各檔案在台帳中設為 `APPROVED`，並記錄 `approvedBy`、`approvedAt` 和執行的 ARN。`delete` 函式只刪除有這條記錄的檔案。即使直接呼叫函式，沒有核准記錄的檔案也不會被刪除。

`approver` 和 `requestedBy` 都是呼叫方的申報。啟動者與核准者的比較，是對申報的 2 個值的比較，不是強制由不同的主體核准的機制，也不主張有這樣的強制。台帳的 `deletedBy` 取自台帳的 `approvedBy`。表明實際啟動的主體和核准的主體的，是 CloudTrail 的 `StartExecution` 和 `SendTaskSuccess` 事件的 `userIdentity`。要以主體為單位保證職責分離，需要把啟動和核准的 IAM 角色分開。事後的管控，透過與 CloudTrail 的核對進行（「與 CloudTrail 的核對」）。

### 核准的有效範圍與權杖的處理

`delete` 函式只刪除滿足下面 3 個條件的條目。台帳為 `APPROVED`。`approvalExecutionArn` 與呼叫方執行的 ARN（`claim`）相同。`approvedAt` 在 `ApprovalValidityHours`（預設 24 小時）以內。核准之後停止執行時，會殘留 `APPROVED` 的條目。該條目的 `approvalExecutionArn` 與其他執行的 `claim` 不一致，所以直接呼叫 `delete` 函式也會是 `NOT_APPROVED`。超過期限的核准也一樣。殘留的條目由 `reconcile` 恢復為 `VERIFIED`。即使把已停止執行自身的 ARN（記錄在台帳中）作為 `claim` 傳入，只要該執行不是 `RUNNING`，也會拒絕。讀取不到執行的狀態時也會拒絕。

權杖在下面的情形中刪除。核准成立時，以及拒絕與啟動者相同的主體的核准時（都由 `approval` 函式完成）。核准被拒絕、逾時或執行失敗之後（封存由 `summarize` 函式，匯入由 `ingest` 函式完成）。執行沒有進行到那一步而殘留的權杖，由 `watchdog` 函式刪除超過「核准逾時時間加 1 小時」的那些。權杖的 Parameter Store 參數，用堆疊的客戶管理 KMS 金鑰（輸出 `ApprovalTokenKeyArn`）加密。

權杖除了在 Parameter Store 中，也包含在 Step Functions 執行的輸入（`RequestApproval` 傳給 Lambda 函式的負載）中。執行歷史（`GetExecutionHistory`）中是否留有權杖，沒有確認。如果留有，被允許 `states:GetExecutionHistory` 的主體，不需要 Parameter Store 和 KMS 的權限，就能讀取權杖。`states:SendTaskSuccess` 和 `states:SendTaskFailure` 在 IAM 中不能指定資源（[Step Functions 的授權參考](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html)，2026-11-26 確認），不能只限定於這個狀態機器的執行。持有權杖的人可以核准該執行。因此，對不是核准主體的角色，除了 `states:SendTaskSuccess`、`states:SendTaskFailure` 之外，也不要允許 `states:GetExecutionHistory`。

### 核准者角色與啟動者角色的範例

建立有順序要求。審計用的角色，要在部署之前建立。因為要把它的 ARN 傳給 `AuditPrincipalArn`，金鑰策略會點名這個 ARN。核准者角色的 `kms:Decrypt` 語句，要在部署之後建立。因為 `Resource` 的 `ApprovalTokenKeyArn` 在部署之後的堆疊輸出中。最初版本的語句，可以把 `Resource` 設為 `key/*`（賬戶的全部 KMS 金鑰），用 `kms:ViaService` 的條件來收窄。拿到輸出之後，替換為 `ApprovalTokenKeyArn`。在 2026-12-08 的確認中，分別建立了核准者和啟動者的角色，在同一個賬戶的不同會話中承擔角色並走通了。

這是核准者角色的 IAM 策略範例。請不要把 `StartExecution` 附加到這個角色上。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadApprovalToken",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    },
    {
      "Sid": "DecryptApprovalToken",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "<ApprovalTokenKeyArn>",
      "Condition": {"StringEquals": {"kms:ViaService": "ssm.<region>.amazonaws.com"}}
    },
    {
      "Sid": "ReportApproval",
      "Effect": "Allow",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure"],
      "Resource": "*"
    }
  ]
}
```

這是啟動者角色的範例。明確拒絕核准，以及讀取權杖的操作。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "StartArchiveRuns",
      "Effect": "Allow",
      "Action": "states:StartExecution",
      "Resource": ["<ArchiveStateMachineArn>", "<RestoreStateMachineArn>"]
    },
    {
      "Sid": "NeverApproveOrReadTheToken",
      "Effect": "Deny",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure", "states:GetExecutionHistory"],
      "Resource": "*"
    },
    {
      "Sid": "NeverReadApprovalTokens",
      "Effect": "Deny",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    }
  ]
}
```

請不要同時把核准者角色和啟動者角色分配給同一個人。在同一個人可以使用兩個角色的組織中，這種分離只能靠組織的維運（申請與核准的分離）來維持。

## 核准記錄的篡改檢測

台帳和清單是任何可以寫入表和儲存貯體的主體都能改寫的資料。如果誰核准了、檔案的檢查總和是什麼能被改寫，`delete` 函式就會服從這種改寫。`ApprovalSigning=true`（預設）時，對每個受理的核准，用 AWS KMS 的非對稱金鑰簽名，並與前一個簽名連結起來，由 `delete` 函式在刪除之前驗證該簽名。其設計是對 2 個公開機制的延伸。[CloudTrail 的日誌檔案完整性驗證](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)對每小時的摘要檔案簽名，該簽名包含前一個摘要的簽名（[自行驗證](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)）。[AWS KMS 的非對稱簽名](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)由金鑰策略決定可以簽名的主體，[Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) 的呼叫會記錄在 CloudTrail 中。它用於檢測變更，而不是防止變更。本模式不使用 S3 Object Lock 等保留設定。

### 簽名的內容、簽名的主體與驗證的主體

`approval` 函式在受理核准時（核准者確認之後，把任何條目設為 `APPROVED` 之前），生成規範化的 JSON 負載（鍵按升序、沒有空白、UTF-8、沒有浮點數），並用堆疊的金鑰（`ECC_NIST_P256`、`ECDSA_SHA_256`）對其 SHA-256 簽名。負載包含 `version`、`runId`、`executionArn`、`approver`、`requestedBy`、`approvedAt`（與寫入台帳的值相同）、`manifestKey`、`manifestSha256`（已儲存清單的位元組序列的 SHA-256）、`items`（按鍵的順序排列的，與台帳中一致的 key、size、ETag、sha256、crc64nvme）和 `prevSignature`。記錄 `manifests/<runId>-approval-signed.json` 中包含負載、`payloadSha256`、base64 的 `signature`、`keyId` 和 `signingAlgorithm`。核准的台帳各條目附有 `approvalSigKey` 和 `approvalPayloadSha256`。

`prevSignature` 是鏈的頭部，也就是台帳條目 `#CHAIN`/`head` 的簽名。頭部透過以前一個簽名為條件的條件更新來推進，所以不會發生同時的 2 個核准指向同一個前一個簽名的情況。失敗的一方讀取新的頭部重新簽名，最多 10 次，用盡後核准失敗，不會把任何內容設為 `APPROVED`。同一個核准的重試（Step Functions 會重試任務），只會把相同執行和相同核准者的記錄，當作第一次嘗試寫入的記錄來重用。對同一個 `runId` 執行 `resume` 的執行的核准，不會改寫之前的記錄，而是作為下一輪的記錄 `manifests/<runId>/resume-<n>-approval-signed.json`（`n` 從 2 開始。上限見「中斷的刪除的修復」）追加到同一條鏈中。該輪的清單也不會覆蓋第一輪的 `manifests/<runId>.json`，而是寫入 `manifests/<runId>/resume-<n>.json`（條目的列表在同一位置的 `resume-<n>-items.json`），記錄的 `manifestKey` 指向它。`runId` 中不能使用 `/`，所以其他執行不會寫入這個鍵。

| 操作 | 主體 | 強制的機制 |
|---|---|---|
| `kms:Sign` | 只有 `approval` 函式的角色 | 金鑰策略。賬戶根的語句不包含 `kms:Sign` 和 `kms:CreateGrant`。但是，被允許 `kms:PutKeyPolicy` 的主體，可以改寫金鑰策略來允許簽名（本表「金鑰的管理」一行） |
| `kms:Verify`、`kms:GetPublicKey` | `delete` 函式的角色、部署了匯入時的 `ingest` 函式的角色（不附加 `kms:Sign`）、設定了時的 `AuditPrincipalArn` | 金鑰策略，以及角色的 IAM 策略中的相同權限 |
| 金鑰的管理 | 賬戶的根（包括更改金鑰策略的 `kms:PutKeyPolicy`、預約刪除的 `kms:ScheduleKeyDeletion`） | CloudTrail 會記錄 `PutKeyPolicy` 和 `ScheduleKeyDeletion` |

`delete` 函式在 `DeleteObject` 之前（claim 和有效期的確認之後），讀取條目所指向的記錄，根據 `payload` 重新計算摘要，用堆疊的金鑰 ID 呼叫 `kms:Verify`（檔案內的 `keyId` 可以被改寫，所以不使用），並把台帳的條目與已簽名的條目核對。核對的是 `approvedBy`、`approvedAt`、執行的 ARN、`requestedBy`、size、ETag 和檢查總和。沒有記錄、`kms:Verify` 失敗（或無法到達）、任何一項不同，都會返回 `NOT_APPROVED`（status 為 `approval signature invalid`），不刪除任何內容。`ApprovalSigning=false` 時不建立金鑰，`delete` 函式和 `ingest` 函式也不進行簽名的驗證。

費用：1 個非對稱 KMS 金鑰，每次核准 1 次 `Sign`，每個被要求由 `delete` 函式刪除的檔案 1 次 `Verify`（已驗證的記錄在一次呼叫中快取，一次呼叫處理 1 個檔案）。單價不在此書寫。請確認區域和日期，從 [AWS KMS 的定價](https://aws.amazon.com/kms/pricing/)獲取。在 AWS 上確認的內容，見「測量記錄」的「核准簽名的確認結果」。

### 簽名金鑰的儲存

簽名金鑰即使刪除堆疊也會保留（`DeletionPolicy: Retain`、`UpdateReplacePolicy: Retain`）。因為金鑰一旦消失，就無法用 `kms:Verify` 驗證封存用儲存貯體中殘留的簽名記錄。請了解下面 5 點。

- 金鑰的月費會持續產生。AWS KMS 的定價是每個金鑰每月 1 美元（按小時折算。非對稱金鑰也是同樣的金額）。簽名和驗證的請求另外計費（[AWS KMS 的定價](https://aws.amazon.com/kms/pricing/)，2026-12-08 確認。單價會變化，請確認區域和日期）。已預約刪除的金鑰不計費（同一頁面）
- 別名（`alias/<stack>-approval-signing`）會隨堆疊一起消失。刪除堆疊之前，請記下輸出 `ApprovalSigningKeyArn` 中的金鑰 ID。刪除之後，從 `aws kms list-keys` 的清單中，查詢說明為 `Signs the <stack> approval records` 的金鑰
- 把 `ApprovalSigning` 改為 `false` 的更新，金鑰也會保留。AWS 的記載是，在堆疊更新使資源脫離堆疊的情況下，`Retain` 也適用（[DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html)，2026-12-08 確認）。在實際環境中，`true` → `false` 的更新使別名消失而金鑰保留，`false` → `true` 的更新新建了金鑰（2026-12-08，1 次。用堆疊事件確認）
- 把 `ApprovalSigning` 切換為 `true` → `false` → `true` 後，切換之前核准的匯入，會全部被拒絕。因為 `delete` 函式和 `ingest` 函式，不是用簽名記錄的 `keyId`，而是用函式的環境變數中的金鑰（堆疊當前的金鑰）呼叫 `kms:Verify`（閱讀實現後確認）。在實際環境中，切換之前核准的匯入 2 次的全部 10 個檔案，以 `NOT_APPROVED`、理由 `APPROVAL_SIGNATURE_INVALID`（`kms:Verify failed: KMSInvalidSignatureException`）被拒絕（2026-12-08）。封存的 `delete` 的拒絕，是閱讀同一個驗證的程式碼後推導的，沒有在實際環境中觀測。請在沒有等待核准的執行時切換。切換之後，已核准但尚未執行的匯入和刪除，要從核准重新開始（封存用 `reconcile` 和 `resume`，匯入用新的 `runId`）。能否用舊金鑰驗證切換之前的記錄，沒有確認
- 不再需要時，在核准記錄的儲存期限結束之後，用 `aws kms schedule-key-deletion --key-id <金鑰 ID>` 預約刪除

部署之後，請立即獲取公鑰，放在與封存用儲存貯體不同的保管位置（審計用賬戶等）。有了公鑰，即使金鑰消失之後，也可以用 `tools/verify_approval_chain.py --offline-public-key` 驗證。

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### 審計工具的執行

`tools/verify_approval_chain.py` 會列出所有 `*-approval-signed.json` 和 `resume` 各輪的鍵（`<runId>/resume-<n>-approval-signed.json`），按鏈的順序（各記錄把前一個簽名作為 `prevSignature` 的順序。頭部是 `prevSignature` 為空的記錄）遍歷。它不按 `approvedAt` 的順序排列。同時的核准是先取得 `approvedAt`，再以條件更新鏈的頭部，所以相差數毫秒的 2 個核准，可能以與時間相反的順序連線。沒能遍歷到的記錄（分叉、缺失、被改寫的 `prevSignature`），按時間順序追加在最後，並報告 `prevSignature` 的 `BREAK`。對每個記錄確認下面的內容。

- 簽名可以驗證
- `prevSignature` 與前一個記錄的簽名相等
- 最後的簽名與台帳鏈的頭部相等
- 根據記錄的 `manifestKey` 所指的清單重新計算的 `manifestSha256`，與記錄相等。第一輪是 `manifests/<runId>.json`，`resume` 的輪是 `manifests/<runId>/resume-<n>.json`。每一輪與自己的清單核對，所以 `resume` 時不會出現前一輪的 `BREAK`
- 對於記錄列出的檔案，台帳條目的大小、ETag 和檢查總和，與簽名時的值相等。台帳條目消失、缺少大小或 ETag、值不同，都是 `BREAK`。在之後的輪中重新核准的條目，與之後的輪的記錄比較。不屬於任何記錄的條目也是 `BREAK`。`approvedBy`、`approvedAt`、執行的 ARN、`requestedBy`、`reference`，本審計工具不比較（`delete` 函式會比較）

每個記錄輸出 `OK` 或 `BREAK` 的 1 行，只要有 1 個損壞，就以退出程式碼 1 結束。需要封存用儲存貯體的 `s3:GetObject` 和 `s3:ListBucket`、台帳的 `dynamodb:GetItem`（記錄列出的每個檔案 1 次。1,000 個檔案就是 1,000 次），以及 `kms:Verify`（附加 `--offline-public-key` 時不需要）。

輸出的讀法如下（輸出的文字是 `tools/verify_approval_chain.py` 的內容）。

| 輸出 | 含義 | 檢視的內容 |
|---|---|---|
| `OK    <runId> <核准時刻> approver=... files=<件數>`（每個記錄），以及最後的 `OK    chain head matches the last record (<N> records)` | 所有記錄的簽名、鏈、清單、台帳的值都一致，最後的簽名與鏈的頭部相等 | 無 |
| `BREAK <runId> ...: manifest differs from manifestSha256` | 記錄所指的清單，與核准時不同 | 該清單被改寫或替換。但是，在加入把清單按輪分開的變更之前執行過 `resume` 的執行，第一輪的記錄會指向被覆蓋之後的清單，出現這個 `BREAK`。該記錄無法恢復被覆蓋的第一輪的清單，所以無法修復 |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | 按鏈的順序，沒有指向前一個記錄的簽名 | 記錄的缺失、替換、分叉。在按鏈的順序遍歷的版本中，僅憑相差數毫秒的並行核准不會出現 |
| 台帳的值的 `BREAK`（沒有條目、缺少大小或 ETag、值不同、不屬於任何記錄的條目） | 核准之後，台帳的條目被改寫 | 台帳的條目，以及簽名的記錄 |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### 與 CloudTrail 的核對

簽名保護的是台帳和清單，而不是人。透過下面的核對，把記錄與 CloudTrail 所看到的內容聯絡起來。
1. 使用記錄 `SendTaskSuccess` 管理事件和 Access Point 的 S3 資料事件的跟蹤，並啟用日誌檔案完整性驗證。
2. 定期執行 `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`。
3. 把台帳的 `approvedBy` 與同一執行的 `SendTaskSuccess` 事件的 `userIdentity` 比較。
4. 分別比較下面 2 組。台帳中 `DELETED` 的條目數，與 `delete` 函式的角色產生的 `DeleteObject` 事件數。已簽名記錄的數量，與 `approval` 函式的角色產生的 `kms:Sign` 事件數

### 簽名驗證失敗時

`kms:Verify`、簽名記錄的讀取和 `states:DescribeExecution` 暫時失敗時（節流、5xx），不嘗試刪除，而是重試（從 10 秒開始成倍增加，最多 5 次）。重試用盡的檔案會保持 `APPROVED`，`FilesStuckDeletingAlarm` 會觸發。這與簽名不一致時（沒有記錄、被改寫）的 `NOT_APPROVED`（status 為 `approval signature invalid`）是有區別的。後者會在條目上標記 `approvalCheck=INVALID`，計入結果檔案的 `approvalSignatureInvalid` 和指標 `ApprovalSignatureInvalid`，並觸發 `ApprovalSignatureInvalidAlarm`。這個警示觸發時，在 `resume` 之前執行 `tools/verify_approval_chain.py`。匯入的條目不會標記 `approvalCheck=INVALID`（標記的只有 `delete`）。匯入中籤名不一致的條目，不會觸發 `ApprovalSignatureInvalidAlarm`（這是從實現推導的記述，沒有在實際環境中觀測到警示不觸發）。匯入的失敗，用結果的 `notCopied` 和 `IngestNotCopiedAlarm` 檢視。切換 `ApprovalSigning` 之後，切換之前核准的條目，全部以這種形式被拒絕（[簽名金鑰的儲存](#簽名金鑰的儲存)）。台帳的條目保持 `INGEST_APPROVED`，不附加理由，所以原因要從執行輸出和 `ingest` 函式的日誌（`kms:Verify failed`）中讀取。

### 無法檢測的內容

- 可以作為 `approval` 函式的角色執行的主體，可以呼叫 `kms:Sign`，對新的有效記錄簽名。
- 如果整個賬戶被刪除，記錄、台帳和金鑰會一起消失。
- 發現變更的時機，是該檔案下一次 `delete` 呼叫或下一次審計時，而不是變更發生的時刻。
- `approver` 和 `requestedBy` 是呼叫方申報的值。簽名會固定這些值，但不能證明它們是正確的。
- 如果台帳鏈頭部的條目被刪除，下一個核准會被受理，該檔案會被刪除。因為 `delete` 函式不確認鏈是否連續。該記錄的 `prevSignature` 為空，報告 `BREAK` 的只有審計工具
- 核准的簽名不會固定複本的存在。複本的存在和核對，由刪除之前的確認（「處理流程」的步驟 8）檢視
- `EnableArchiveVersioning=false`（預設）時，被覆蓋或刪除的簽名記錄，無法從封存用儲存貯體中恢復。如果在檢測到簽名問題之後需要恢復記錄，請啟用版本控制

## 維運與上線

### 部署後附加的 Access Point 策略

本堆疊不建立 Access Point（透過參數接收已有的），也不管理它的策略。策略在部署之後附加。指令碼根據堆疊輸出的角色 ARN，生成只允許 `delete` 函式的角色執行 `s3:DeleteObject`、只允許恢復的角色執行 `s3:PutObject` 的策略。部署了匯入時，輸出中的匯入的 2 個角色（函式負責讀取和列出，狀態機器負責寫入）也會包含在內。

在同一個賬戶中，確認過即使沒有策略，只靠堆疊的 IAM 角色也能透過（「在實際環境的執行中確認的行為」）。因此，這個策略並不是執行的必要條件，而是用於收窄權限的追加限制。但是，只有 Allow 的策略，不會拒絕策略中沒有出現名稱的其他主體（在 IAM 一側被允許）的操作。同一賬戶中的其他角色（例如持有 `s3:*` 的角色）能否透過 Access Point 執行 `DeleteObject`，沒有測量。正式環境中，請用 IAM 策略、服務控制策略和 Access Point 的策略，限定可以使用 Access Point 的主體。

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Access Point 已經有策略時，會被覆蓋。請與已有的語句合併之後再附加。開始使用匯入時（設定了 `IngestSourceBucketName` 時），要重新生成策略，使其包含匯入的角色，然後再附加。

### Fargate 的映象

只有在處理超過 5 GiB 的檔案時，才需要構建 Fargate 的映象。在倉庫的根目錄構建，push 到自己的 ECR 倉庫，然後指定給 `FargateImageUri`。位於本模式的目錄（步驟 1 中 `cd` 進入的位置）時，請先回到根目錄再執行。

```bash
cd <倉庫的根目錄>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <倉庫> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # push 之後，獲取摘要
```

該映象的任務會把超過 5 GiB 的檔案的檢查總和寫入台帳，寫入的值是刪除的依據。請遵守下面幾點。

- `FargateImageUri` 推薦 `<倉庫的 URI>@sha256:<摘要>` 的形式。標籤可以被改指到另一個映象。用標籤指定時，要把 ECR 倉庫的標籤設為不可變（immutable）。範本只接受帶標籤或 digest 的引用
- Dockerfile 的基礎映象用摘要固定，Python 的依賴連間接依賴也用版本和雜湊固定（`pip install --require-hashes --no-deps`）。更新的步驟，在 `fargate/Dockerfile` 和 `fargate/requirements.txt` 開頭的註釋中
- 更新基礎映象、更新依賴，或者修改 `shared/archive_verify/` 時，要重新構建映象並 push，然後更新 `FargateImageUri`

### 部署與維運的前提條件

下表是本模式執行所必須滿足的 AWS 一側的條件。它也是更改範本時，以及遷移到其他機制時的確認專案。「本模式中的處理」一列，寫明瞭本模式如何滿足該條件。

| # | 條件 | 不滿足時的症狀 | 本模式中的處理 |
|---|---|---|---|
| 1 | 在 `selection=ATIME` 時，封存狀態機器的角色可以呼叫 ONTAP REST 函式 | 在選擇階段失敗 | 給角色附加 `lambda:InvokeFunction` |
| 2 | ONTAP REST 函式可以處理 FSx for ONTAP 管理端點的證書。該證書不是由公共 CA 簽名的 | 始終驗證 TLS 時，會以 `CERTIFICATE_VERIFY_FAILED` 失敗 | 參數 `OntapVerifySsl`（預設 `false`）。為 `false` 期間，ONTAP 的憑證會透過不認證對端的連線傳送（路徑在 VPC 內） |
| 3 | 把還原請求的重複提交，當作正在進行的還原來處理。重複提交會返回 HTTP 409 `RestoreAlreadyInProgress`，Step Functions 的 SDK 整合以 `S3.S3Exception` 返回 | 與指定了 `S3.RestoreAlreadyInProgressException` 的 `Catch` 不匹配，會變成檔案的失敗 | 接收 `S3.S3Exception`，轉入完成的等待 |
| 4 | 狀態機器的角色可以設定日誌的投遞目標 | 部署以 `The state machine IAM Role is not authorized to access the Log Destination` 失敗 | 給角色附加 `logs:CreateLogDelivery` 等 |
| 5 | `delete` 和 `restore` 函式持有 `s3:ListBucket`。沒有該權限的主體，對不存在的鍵執行 `HeadObject` 時返回的是 403 而不是 404 | 刪除之後的重試和 `reconcile` 會因 403 而失敗 | 在 IAM 和 Access Point 的策略中都允許 `s3:ListBucket` |
| 6 | CloudWatch 警示可以釋出到用 KMS 加密的主題。金鑰策略和主題策略中都需要允許 `cloudwatch.amazonaws.com` | 警示的通知以 `CloudWatch Alarms is not authorized to perform: SNS:Publish` 失敗 | 在金鑰和主題兩者的策略中都放置語句 |
| 7 | 狀態機器的角色持有 `ecs:runTask.sync` 狀態所需的 `events:PutRule` 等。即使不使用 Fargate（`FargateImageUri` 為空），定義中也有這個狀態，所以建立時會被檢查 | 部署以 `is not authorized to create managed-rule` 失敗 | 把權限放在 `UseFargate` 的條件之外 |
| 8 | 在加入 Active Directory 的 SVM 的 Access Point 中，資料操作需要能到達 AD 的域控制器 | 不能到達域控制器時，大約 3〜5 分鐘之後，對 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 不會是 `AccessDenied`，而會以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失敗，`HeadBucket` 則交替返回成功和 `409 Conflict`（ONTAP 9.19.1P4D1，觀測到 2 次）。恢復規則之後，在 5 分鐘之內恢復。在另一個檔案系統（ONTAP 9.19.1P4D3，2026-12-09，1 次）中，失敗的開始是在刪除規則的 65 秒之後，恢復規則之後，`CopyObject` 和 `PutObject` 的失敗也間歇性地持續到約 18 分鐘 | 本模式沒有專門的處理。保持通往域控制器的路徑（安全組）。`HeadBucket` 成功不能作為可到達的證據 |

### 上線前確認專案

下表是在對正式的磁碟區使用 `dryRun=false` 之前，按順序確認的專案。參數名稱，以及命令中的 `<stack>`、`<runId>` 等，請替換為自己環境的值。寫著「未測量」的期望值，是本模式沒有測量過的值。請確認之後再繼續。

#### 連線與權限

| 專案 | 確認方法 | 期望的結果 | 失敗時的處理 |
|---|---|---|---|
| Access Point 的 `NetworkOrigin` 和狀態 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | 對象 Access Point 的 `Lifecycle` 為 `AVAILABLE`，`Vpc` 為 `null`（Internet 源）。VPC 源時，從 VPC 之外呼叫的 Lambda 函式和 Step Functions 無法到達（根據 AWS 的記載。在本模式中的執行未測量。理由：範圍外） | `NetworkOrigin` 在建立之後不能更改。建立 Internet 源的 Access Point，並替換 `AccessPointAlias` 和 `AccessPointArn` |
| Access Point 的檔案系統使用者 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`。讀取 `Identity` 的 `Type`（`UNIX` 或 `WINDOWS`），以及 `UnixUser` 或 `WindowsUser` 的 `Name` | 使用 UNIX root、非 root 使用者、Windows 使用者中的哪一個，已經在 [Access Point 的檔案系統使用者](#access-point-的檔案系統使用者)中決定。使用非 root 使用者時，無法刪除的檔案會停留在 `DELETING`（實測見「測量記錄」的 `pcuser`） | 使用者在建立之後不能更改。重新建立 Access Point |
| Access Point 的策略是否會阻止其他主體 | 附加策略之後，用本堆疊之外的同一賬戶中的角色（持有 `s3:*` 的），對 1 個測試用檔案執行 `aws s3api delete-object --bucket <AccessPointAlias> --key <測試用的鍵>`（不要對正式的檔案執行） | `AccessDenied`（未測量。理由：時間。「測量記錄」只到「沒有策略也能透過」） | 如果成功了，說明只有 Allow 的策略沒有阻止其他主體。追加 `Deny`（`ArnNotEquals` 的 `aws:PrincipalArn`）的語句，並重新確認堆疊的角色可以透過，而其他角色是 `AccessDenied` |
| 核准者的角色與啟動者的角色在 IAM 中是分開的 | `aws iam simulate-principal-policy --policy-source-arn <啟動者的角色> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`，以同樣的形式對核准者的角色執行 `states:StartExecution` | 啟動者的角色不被允許 `states:SendTaskSuccess`。核准者的角色不被允許 `states:StartExecution` | 把權限分開。無法分開時，要告知核准者 `approver` 和 `requestedBy` 是申報的值，並在事後用 CloudTrail 的 `userIdentity` 核對 |
| ONTAP 憑證的權限 | 金鑰中的使用者不是管理員，而是以只讀方式允許讀取對象磁碟區的檔案的 REST 角色（`security login rest-role create -role <角色> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`）的使用者 | 把 `maxFiles` 設為 1 的 `selection=ATIME` 的 dry run 可以透過（使用該角色時的執行未測量。理由：時間） | 不能透過時，在 `ontap_rest` 的日誌中讀取被拒絕的 API，用最小範圍決定要給角色追加的內容。如果判斷使用管理員使用者，要向核准者說明理由和範圍 |
| ONTAP 管理端點的證書驗證 | 讀取 `OntapVerifySsl` 的值。為 `false` 時，確認 `OntapRestSecurityGroup` 的出站目標 | 為 `false` 期間，出站只有 ONTAP 管理端點的 443，以及通往 AWS 服務的路徑。驗證證書的組態（`true`）在目前的部署中不能使用（函式會讀取環境變數 `ONTAP_CA_CERT_PATH` 的證書，但範本中沒有傳遞證書的設定。未測量。理由：技術上尚未著手） | 收窄出站。需要驗證時，加入把證書傳給函式的變更，並先確認用 FSx for ONTAP 的證書能否透過 |
| 對 ONTAP 管理端點的入站許可 | 用 `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'` 獲取 ID，並確認 FSx for ONTAP 網路介面的安全組的入站規則中，有來自該 ID 的 443 | 存在入站規則。`selection=ATIME` 的 dry run（`maxFiles` 為 1）可以透過 | 新增規則。在因逾時而失敗期間，不要繼續重新執行（不要增加 ONTAP 一側認證失敗的次數） |
| 網路路徑 | 按照[網路的前提](#網路的前提)，確認 `ontap_rest` 和 Fargate 可以到達的目標。沒有把 `ontap_rest` 放在公有子網中 | 把 `maxFiles` 設為 1 的 `selection=ATIME` 的 dry run，以及包含 1 個超過 5 GiB 的檔案的 dry run 可以透過 | 新增路徑（NAT 或 VPC 端點）。公有子網中的 Lambda 無法存取外部 |
| 封存用儲存貯體的版本控制 | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | `EnableArchiveVersioning=true` 時為 `Enabled`，`false`（預設）時為 `Suspended`（2026-12-08，`false` 時 1 次）。在 `Suspended` 的儲存貯體中，`DeleteObject` 會加上不保留前一個版本的 `null` 的刪除標記 | 希望能從覆蓋和刪除中恢復簽名記錄和複本時，設為 `EnableArchiveVersioning=true` 並更新 |
| 匯入目標的父目錄的 ACL（NTFS 樣式） | 在 Windows 中用 `icacls \\<SVM 的 DNS 名稱>\<共享名>\<父目錄>`，或讀取 ONTAP REST 的 `/api/protocols/file-security/permissions/<SVM 的 UUID>/<URL 編碼後的路徑>` | Access Point 的使用者（或其所屬的組）有帶繼承（`(OI)(CI)`）的修改權限的 ACE。匯入的檔案的所有者是 Access Point 的使用者，ACL 繼承自父目錄（ONTAP 9.19.1P4D3，2026-12-09，工作組和加入 AD，各 3 次以上） | 匯入以 `AccessDenied` 結束且什麼都沒有建立時，把 Access Point 的使用者添加到父目錄的 ACL。在工作組中 `icacls /grant` 因轉換錯誤而失敗時，直接傳入 SID 來寫入 DACL（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)） |
| ONTAP 的審計（NTFS 樣式） | `curl -sk --user fsxadmin "https://<管理端點>/api/protocols/audit?svm.name=<SVM 名稱>&fields=*"`，以及用 ONTAP REST 讀取父目錄的 SACL | `enabled` 為 `true`，`events.file_operations` 為 `true`，`log_path` 在 junction path 上的日誌用磁碟區中。在有 SACL 的父目錄之下，`CopyObject` 以 4656（Create Object）、`Source=HTTP`、只有 SID 來記錄。沒有 SACL 的父目錄之下為 0 條（ONTAP 9.19.1P4D3，2026-12-09，各 3 次以上） | 沒有記錄時，確認父目錄的 SACL、審計的 `enabled`、是否關閉了日誌。日誌用的磁碟區要另外建立（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)） |
| LDAP 的 UNIX 使用者（UNIX 樣式。ns-switch 與快取） | `curl -sk --user fsxadmin "https://<管理端點>/api/name-services/ldap?svm.name=<SVM 名稱>&fields=*"`、`curl -sk --user fsxadmin "https://<管理端點>/api/svm/svms/<SVM 的 UUID>?fields=nsswitch"`、`aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | LDAP 組態的 `schema` 為 `RFC-2307`，`servers` 和 `base_dn` 是自己的 LDAP，ns-switch 的 `passwd` 和 `group` 兩者中都有 `ldap`。指定了名稱的 Access Point 為 `AVAILABLE`。匯入的檔案的所有者是 LDAP 的 `uidNumber` 和 `gidNumber`（ONTAP 9.19.1P4D3，2026-12-09，3 次以上）。停止 LDAP 之後，已解析的使用者的資料操作仍持續了 32 分 25 秒（96/96），但 `uidNumber` 的更改沒有反映 | `FAILED` 時，按名稱、LDAP 組態、ns-switch 的順序讀取（[LDAP 的 Access Point 變為 FAILED 時的判斷方法](#ldap-的-access-point-變為-failed-時的判斷方法)）。有更改 `uidNumber` 的維運時，用檔案的所有者確認反映。讓它反映的手段沒有測量 |
| 以 OIDC 的身份作為呼叫方時的信任策略 | `aws iam get-role --role-name <角色名> --query Role.AssumeRolePolicyDocument`、`aws s3control get-access-point-policy --account-id <12 位> --name <Access Point 的名稱>` | 信任策略的條件只有 `aud` 和 `sub` 等 IAM 的 OIDC 的預設條件鍵。用沒有被允許的使用者的權杖擔任角色時為 `AccessDenied`（3/3）。Access Point 的策略點名允許角色，並拒絕其他的（2026-12-09，各 3 次） | 把組（`cognito:groups` 等）寫入條件時，`create-role` 以 `MalformedPolicyDocument` 被拒絕（2 次）。用 `sub` 收窄，或者採用區分應用客戶端的設計（後者未測量。理由：時間）。失敗的擔任沒有留在所使用的 trail 中，因此用客戶端一側的錯誤來區分 |
| NFSv4 的審計 ACE（UNIX 樣式） | `curl -sk --user fsxadmin "https://<管理端點>/api/protocols/nfs/services/<SVM 的 UUID>?fields=protocol"`、`nfs4_getfacl <父目錄的路徑>`、`curl -sk --user fsxadmin "https://<管理端點>/api/protocols/audit?svm.name=<SVM 名稱>&fields=*"` | `v40_features.acl_enabled` 和 `v41_features.acl_enabled` 為 `true`，父目錄上有 `U:fdSF:EVERYONE@` 的審計 ACE，審計為 `enabled`。S3 的路徑以 `4656`（Create Object）、`4663`（Read Object）、`Source=HTTP`、數值的 uid 和 gid 記錄。沒有審計 ACE 的父目錄之下為 0 條（ONTAP 9.19.1P4D3，2026-12-09，各 3 次） | 啟用 NFSv4 的 ACL 之後再使用 `nfs4_setfacl`（預設為 `false`）。NFS 的讀取為 0 條時，丟棄客戶端的頁面快取之後再讀取。關閉日誌之後再讀取（[在 UNIX 磁碟區上設定 NFSv4 的審計 ACE 進行審計的步驟](#在-unix-磁碟區上設定-nfsv4-的審計-ace-進行審計的步驟)） |
| CloudTrail 的資料事件（匯入的呼叫方的記錄） | 用 `aws cloudtrail get-event-selectors --trail-name <trail 的名稱>` 確認 `AWS::S3::AccessPoint` 是否在物件之內 | 投遞目標的 S3 的日誌中，留有 `CopyObject` 的 `userIdentity`、存放位置的鍵、`x-amz-copy-source`。從事件到日誌檔案放置的延遲，最長 457 秒（122 條，加入 AD），最長 301 秒（36 條，工作組）。檔案系統一側的使用者不會出現 | 預設不記錄。在匯入之前啟用。在延遲期間，即使看不到記錄，也不一定是匯入失敗 |

#### 核准、刪除、恢復

| 專案 | 確認方法 | 期望的結果 | 失敗時的處理 |
|---|---|---|---|
| 第一次執行的輸入 | 在輸入中寫入 `storageClass`。把 `maxFiles` 設為 20。不寫 `dryRun` | 台帳中 `archiveKey` 的物件，其 `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` 與所選的類別一致 | 如果以不同的類別複製了，該複本會保留最短保管期限的費用。刪除後，用新的 `runId` 重新執行 |
| 通知郵件的訂閱 | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | 沒有 `PendingConfirmation`。可以收到 dry run 的核准請求郵件。在收不到郵件的試用堆疊中，`PendingConfirmation` 會保留，核准透過 Parameter Store 的權杖走通（2026-12-08，1 次） | 點選訂閱的確認連結。收不到時，確認垃圾郵件的分揀，以及目標是共享的目標。正式環境中，使用可以收到郵件的共享目標 |
| 等待核准的警示設定 | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` 小於 `ApprovalTimeoutHours`（預設為 24 和 72） | `ApprovalAlarmHours` 在 `ApprovalTimeoutHours` 以上時，在等待核准因逾時而結束之前，警示不會觸發。調小 `ApprovalAlarmHours` 並更新 |
| 拒絕自我核准 | 用與啟動者相同的主體核准（`send-task-success`） | 以 `APPROVAL_REFUSED` 結束，沒有任何條目變為 `DELETED` | 確認 `RequireSeparateApprover` 是否為 `true` |
| 等待核准期間的改寫 | 不是 dry run，而是在測試用的磁碟區上，在核准之前透過 NFS 改寫 1 個檔案 | 核准之後，該檔案以 `CHANGED` 保留 | 確認台帳的 `etag` 和 `size`，並讀取 `delete` 函式的日誌 |
| dry run 之後的 `selection=ATIME` | 在 `selection=ATIME` 的 dry run（`olderThanDays` 為 1 以上）之後，用相同的輸入再執行一次 `selection=ATIME`。磁碟區的設定，用 `GET /api/private/cli/volume?volume=<磁碟區名>&fields=atime_update,atime_update_period`（ONTAP REST）讀取 | 第 2 次為 0 個（在 `atime_update=true`、`atime_update_period=0` 的磁碟區上，3 次中 3 次。所讀檔案的 atime 變成當前時間）。新的 atime 出現在 ONTAP 的檔案列表中，要有延遲：讀取之後晚於 7 秒、在 28 秒以內 | 希望在正式執行中選中相同的候選時，設為 `selection=MTIME`。在 dry run 之後恢復 atime 之後立即的選擇，可能為 0 個，2 次觀測無法解釋（8 秒之後和 80 秒之後被選中） |
| 恢復的完整執行 | 刪除小檔案，然後執行 `restore`。接著，用測試用的檔案，進行向 Access Point 寫入相同的鍵的其他內容之後再恢復的對照，以及刪除封存用儲存貯體中的複本之後再恢復的對照 | `RESTORE_VERIFIED`，寫入 `reapply.sh` 和 `manifests/<runId>-restore-<restoreRunId>-result.json`。耗時接近所選類別和 `tier` 的實測（恢復一節）。有相同的鍵時，條目為 `EXISTS`，磁碟區上的檔案保持所寫入的內容。沒有複本時，條目為 `FAILED`（`S3.NoSuchKeyException`），`outcome` 為 `COMPLETED_WITH_ERRORS`，台帳保持 `DELETED`，並帶有 `restoreOutcome=FAILED` 和 `restoreError`（2026-12-08，各 1 次。此時 `EXISTS` 的理由只在執行輸出中） | 在[還原等待的間隔](#還原等待的間隔)中確認恢復的等待設定。沒有結果檔案時，確認堆疊是否是寫入結果檔案的版本 |
| 簽名的驗證與公鑰的儲存 | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing`（用已安裝 `boto3` 的 Python 執行）、`aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | 所有記錄都是 `OK`，最後一行是 `OK    chain head matches the last record (<N> records)`。`resume` 的輪，也與該輪的清單核對併為 `OK`（2026-12-08 的實際環境中，在 `resume` 之前的版本中第一輪出現 `BREAK`，相差數毫秒的並行核准出現了 3 個 `BREAK`，兩者都已修復。修復後的版本只有單元測試）。公鑰檔案已儲存在堆疊之外 | `BREAK` 表示台帳或記錄被改寫。參見[故障時的處理](#故障時的處理)的「懷疑核准者或啟動者的憑證洩露」 |

#### 監控與停止

| 專案 | 確認方法 | 期望的結果 | 失敗時的處理 |
|---|---|---|---|
| 警示的連通 | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`，對 1 個警示執行 `aws cloudwatch set-alarm-state --alarm-name <警示名稱> --state-value ALARM --state-reason drill` | 全部為 `OK` 或 `INSUFFICIENT_DATA`。`set-alarm-state` 之後，通知郵件送達（這個狀態變更持續到下一次評估）。但是，在一次執行都沒有的期間，沒有資料 | 收不到郵件時，確認主題的訂閱、主題的策略和金鑰的策略（`cloudwatch.amazonaws.com`） |
| `watchdog` 的執行 | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <3 小時前的 UTC> --end-time <現在的 UTC> --period 900 --statistics SampleCount` | 每 15 分鐘有 1 條以上的資料 | 確認 `/aws/lambda/<stack>-watchdog` 的日誌和排程規則 |
| 停止的演練 | 在測試用的磁碟區上，核准之後執行 `aws stepfunctions stop-execution`，並用 `aws stepfunctions list-map-runs --execution-arn <父執行的 ARN>` 讀取子執行的狀態 | 記錄父執行停止時，子執行會怎樣（未測量。理由：時間）。`APPROVED` 的條目會保留，並且不會被其他執行的 `claim` 刪除（「測量記錄」） | 子執行不停止時，把同時使用 `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0` 作為步驟。解除用 `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| 台帳的還原演練 | 在驗證用的環境中，確認 `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'`，並執行 `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time` | `PointInTimeRecoveryStatus` 為 `ENABLED`。建立一個新名稱的表（還原會成為新的表） | 透過這次演練，決定把條目從還原的表寫回原來的表的步驟。確認之後，刪除驗證用的表 |

#### 容量、時間、費用

| 專案 | 確認方法 | 期望的結果 | 失敗時的處理 |
|---|---|---|---|
| Lambda 的併發執行數 | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` 是 `MapConcurrency` 的數倍 | `Lambda.TooManyRequestsException` 持續出現時，條目會變為 `FAILED`。調低 `MapConcurrency`，或者透過 Service Quotas 申請提高 |
| `MapConcurrency` | 按照[並行度的決定方法](#並行度的決定方法)確定起點，並在執行期間檢視 FSx for ONTAP 的 `NetworkThroughputUtilization` 和業務客戶端的延遲 | 使用率的最大值在 58% 以下，客戶端的 p99 在執行前的 2 倍以內 | 把 `MapConcurrency` 調低 1 |
| 恢復的輪詢間隔 | 相對於 `RestoreMaxWaitHours`，`RestorePollMinutes` 在[還原等待的間隔](#還原等待的間隔)的表中的值以上 | 在表中的值以上。在有 `Rules` 的版本中，不足的組合（1 分鐘和 24 小時以上等），在更新的時點被拒絕（`Rules` 的評估在 CloudFormation 本體中沒有確認。先用變更集各試 1 次會被拒絕的組合 `1` 和 `72`，以及會被接受的組合 `4` 和 `72`）。在沒有 `Rules` 的版本中，更新可以透過，最初的恢復會以 `InvalidConfiguration` 失敗（2026-12-08，1 次）。用 `aws stepfunctions get-execution-history --execution-arn <子執行的 ARN> --reverse-order --max-items 1 --query 'events[0].id'`，分別在第 1 次和第 2 次輪詢之後讀取，取 1 次輪詢的實際事件數之差 | 如果大於 14，重新計算表中的最小值 |
| 匯入中還原的等待與核准有效期 | 匯入中使用 S3 Glacier 的 `Standard` 以下的取回方式時，估算（檔案數 ÷ `MapConcurrency`，向上取整）×（還原所需時間 + `RestorePollMinutes`）是否小於 `ApprovalValidityHours`。`MapConcurrency=1` 時，為檔案數 ×（還原所需時間 + `RestorePollMinutes`） | 估算結果比 `ApprovalValidityHours` 短。參考（2026-12-09〜2026-12-10，各 1 次）：S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5` 匯入 5 個檔案，還原為 3 小時 1 分〜3 小時 11 分，執行的整體為 3 小時 30 分 26 秒（`ApprovalValidityHours=1` 為 5/5 `APPROVAL_EXPIRED`，24 為 5/5 `INGEST_VERIFIED`）。`MapConcurrency=1` 的序列耗時 17 小時 31 分 14 秒（24 時為 5/5 `INGEST_VERIFIED`）。S3 Glacier Deep Archive 且 `ApprovalValidityHours=72` 時，`Standard` 為 8 小時 30 分 35 秒，`Bulk` 為 36 小時 31 分 36 秒。這些值是 1 個環境的，不是一般規律 | 估算超過 `ApprovalValidityHours` 時，提高 `MapConcurrency`，或者延長 `ApprovalValidityHours`。因此而被拒絕的檔案會出現在 `approvalExpired` 中（還原的費用已經付出） |
| 規模與所需時間 | 在[規模與所需時間](#規模與所需時間)中，根據數量估算所需時間和狀態轉換的費用 | 一次執行的數量，是核准者可以確認清單的數量，並且在預定的時間段內完成 | 用 `prefix` 分開，確定 `maxFiles` 後重復執行 |
| 保留期限的決定 | 與管理記錄的人一起，決定台帳、`manifests/`、dry run 的複本和日誌的保留期限 | 文件中寫明瞭決定的期限，以及到期之後的刪除方式 | 在決定之前，不要刪除台帳和 `manifests/` |

#### 變更與撤除

| 專案 | 確認方法 | 期望的結果 | 失敗時的處理 |
|---|---|---|---|
| 更新前的變更集確認 | 在 `sam deploy` 的變更集確認（`confirm_changeset = true`）中，讀取 `aws cloudformation describe-change-set --change-set-name <名稱> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"` | 儲存貯體、台帳表和 KMS 金鑰沒有被替換 | 有替換時，不要執行。確認[部署後不更改的參數](#部署後不更改的參數) |
| 部署後不更改的參數 | [部署後不更改的參數](#部署後不更改的參數)，以及沒有等待核准的執行（`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`） | 沒有正在執行的執行 | 等待執行結束。要停止時，參見[故障時的處理](#故障時的處理) |
| `ApprovalSigning` 的切換 | 切換之前，用 `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`，以及台帳中沒有 `APPROVED`、`INGEST_APPROVED` 的條目，來確認（匯入時也要確認 `<IngestStateMachineArn>`） | 沒有等待核准的執行，也沒有已核准但尚未執行的條目。切換之後會新建簽名金鑰，切換之前核准的匯入全部被 `APPROVAL_SIGNATURE_INVALID` 拒絕（匯入 2 次的全部 10 個檔案，2026-12-08）。封存的刪除是從實現推導的，沒有在實際環境中觀測 | 切換之後，已核准但尚未執行的匯入和刪除，要從核准重新開始。能否用舊金鑰驗證切換之前的記錄，沒有確認 |
| 撤除前的儲存 | 公鑰（[簽名金鑰的儲存](#簽名金鑰的儲存)）、台帳的匯出、`manifests/` 的複本、Step Functions 執行歷史的匯出（結束 90 天之後無法獲取） | 匯出的檔案在堆疊之外 | 儲存之後再執行 `aws cloudformation delete-stack` |
| Lambda 執行時的期限 | `python3.13` 的預定廢棄日期是 2029-06-30（[AWS 的記載](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)，2026-12-08 確認。這是預定日期，可能變化） | 在期限的 6 個月之前，有更新的計劃 | 把 `template.yaml` 的 `Runtime` 換成新的版本，並透過 `tests/` 和 dry run |
| 檔案系統的維護時間 | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | 與執行的時間段不重疊（重疊時的行為未測量。理由：無法有意觸發） | 錯開時間段 |
| 啟用了 ONTAP 審計的磁碟區的撤除 | 撤除之前，用 `curl -sk --user fsxadmin -X DELETE "https://<管理端點>/api/protocols/audit/<SVM 的 UUID>"` 刪除審計的設定，用 `GET /api/protocols/audit?svm.name=<SVM 名稱>` 確認為空 | 審計的設定消失，可以刪除日誌用的磁碟區和 SVM（ONTAP 9.19.1P4D3，2026-12-09，1 次） | 設定殘留時，日誌用的磁碟區的刪除等了 30 分鐘也沒有完成（`Cannot delete the volume because it is configured to hold audit logs`），SVM 的刪除以 `BadRequest` 停止。刪除之後立即返回「Final consolidation is in progress」的 500，第 2 次成功 |

封存的列確認完畢後，前往[正式執行](#正式執行)。

### 故障時的處理

收到通知後，先在「應該看到的結果」一列中縮小原因範圍，再進入「處理」一列。警示會在執行結束時輸出的指標之後，約 5 分鐘恢復為 `OK`。即使恢復為 `OK`，檔案的狀態也沒有改變。警示的清單在「Success Metrics」的「Measurement Method」中。


| 症狀或警示 | 確認方法 | 應該看到的結果 | 處理 |
|---|---|---|---|
| 執行失敗的通知（`ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm`、失敗的 EventBridge 規則的郵件） | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`、`aws stepfunctions get-execution-history --execution-arn <執行的 ARN> --reverse-order --max-items 20` | 末尾的 `ExecutionFailed` 的 `error` 和 `cause`。在核准之前失敗的執行，沒有刪除任何內容 | 輸入的錯誤（已使用的 `runId`、`dryRun` 的字串），修正後用新的 `runId` 執行。權限的錯誤，讀取 `delete` 等函式的日誌 `/aws/lambda/<stack>-<函式名>`。核准之後失敗時，進入「刪除的滯留」一行 |
| 等待核准的警示（`ApprovalPendingAlarm`、`WatchdogHeartbeatAlarm`） | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`、`aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | 正在等待的 `runId` 及其經過的時間。如果訂閱是 `PendingConfirmation`，說明郵件沒有送達 | 通知核准者。不核准時，拒絕（`aws stepfunctions send-task-failure`），或者等待在 `ApprovalTimeoutHours` 時結束。無論哪種，都不會刪除任何內容。`WatchdogHeartbeatAlarm` 時，確認 `/aws/lambda/<stack>-watchdog` 的日誌和排程規則 |
| 刪除的滯留（`FilesStuckDeletingAlarm`） | 用台帳的查詢（「中斷的刪除的修復」中的台帳查詢），讀取殘留 `DELETING` 和 `APPROVED` 的條目 | 殘留的鍵和 `status`。結果 JSON 的 `stuckDeleting` 和 `notDeleted` | 對同一個 `runId` 附加 `"resume": true`，啟動封存的狀態機器（「中斷的刪除的修復」）。`reconcile` 會整理，對殘留的檔案再次請求核准 |
| 匯入中沒有被複制的條目（`IngestFailedAlarm`、`IngestNotCopiedAlarm`） | 匯入結果 JSON（`manifests/<runId>-result.json`）的 `approvalExpired` 和 `notCopied`，以及台帳中 `FAILED` 條目的 `reason` | 核准過期的條目會出現在 `approvalExpired` 中，台帳的 `notCopiedReason` 為 `APPROVAL_EXPIRED`。簽名不一致的條目，條目的結果為 `NOT_APPROVED`（`reason` 為 `APPROVAL_SIGNATURE_INVALID`），記入結果的 `notCopied`。台帳保持 `INGEST_APPROVED`，不附加理由。沒有刪除任何內容 | 核准過期時，調高 `ApprovalValidityHours`，或者把匯入的 `tier` 設為 `Standard`，然後重新匯入（還原的費用已經付出）。`FAILED` 的話，讀取台帳的 `reason` 和 `ingest` 函式的日誌 |
| 複本的不一致（`FilesMismatchAlarm`） | 讀取台帳中 `MISMATCH` 的條目，並用 `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED` 讀取複本的檢查總和 | 原檔案沒有被刪除（`MISMATCH` 會被排除在刪除對象之外）。台帳的值與儲存貯體的值不同 | 不能使用同一個 `runId`。查明原因（改寫、傳輸的失敗），用新的 `runId` 重新執行。不一致的複本，在確認最短保管期限之後刪除 |
| 恢復的不一致（`RestoreMismatchAlarm`） | 讀取台帳中 `RESTORE_MISMATCH` 的條目 | Access Point 中的複本與台帳不一致 | 確認封存用儲存貯體中的複本是正確的，附加 `"retryMismatched": true` 執行恢復（會覆蓋 Access Point 中不一致的複本） |
| 失敗的條目（`FilesFailedAlarm`） | 讀取台帳中 `FAILED` 的條目，並讀取台帳的 `reason` 和相應函式的日誌 | 失敗的階段（複製、雜湊計算、刪除）和理由。如果是節流，則是 `Lambda.TooManyRequestsException` | 節流時，調低 `MapConcurrency`。權限問題，確認 `AccessDenied` 的主體和操作。重新執行用新的 `runId` |
| 恢復沒有結束 | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`、台帳的 `restoreOutcome` | `ongoing-request="true"` 表示還原中。`RESTORE_TIMEOUT` 表示超過了 `RestoreMaxWaitHours` | 還原的等待時間由類別和 `tier` 決定（恢復一節的實測）。超過的條目，再次執行恢復（還原的重複請求會被當作進行中處理） |
| 懷疑誤封存（選擇了非預期的檔案。尚未核准） | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | 等待核准的執行。檔案沒有被刪除 | 不核准，而是拒絕（`send-task-failure`）。複本會保留最短保管期限的費用，所以刪除之前要確認 |
| 懷疑誤刪除（核准之後，有檔案消失了） | `aws stepfunctions stop-execution --execution-arn <父執行的 ARN> --cause "<原因>"`、`aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`。讀取台帳中 `DELETED` 的條目 | 停止之後，新的刪除呼叫會被拒絕（子執行如何停止，未測量。理由：時間。在停止的演練中確認）。消失的條目，在封存用儲存貯體中有複本 | 用「恢復」的狀態機器恢復。等待時間是實測的 1 次的值，`Standard` 時 S3 Glacier Flexible Retrieval 為 3 小時 10 分鐘，`Bulk` 為 5 小時 28 分鐘，S3 Glacier Deep Archive 約為 8 小時 21 分鐘（第 1 個檔案）。確認原因之後，用 `aws lambda delete-function-concurrency --function-name <stack>-delete` 解除停止 |
| 懷疑核准者或啟動者的憑證洩露 | 把 CloudTrail 的 `SendTaskSuccess`（管理事件）和 `DeleteObject`（資料事件）的 `userIdentity`，與台帳的 `approvedBy` 核對。執行 `python3 tools/verify_approval_chain.py ...` | 核准的記錄與 CloudTrail 一致。`BREAK` 表示台帳或記錄被改寫 | 在 IAM 中去除有嫌疑角色的權限，並用 `aws ssm delete-parameter --name /<stack>/approvals/<runId>` 刪除等待核准的權杖（執行會因逾時而結束，不會刪除任何內容）。保全台帳和 `manifests/`（下一行） |
| 台帳的損壞或丟失 | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED`，以及可以還原的範圍（`EarliestRestorableDateTime`、`LatestRestorableDateTime`）。可以還原的期間，在不指定 `RecoveryPeriodInDays` 時，預設為最近 35 天。範本沒有指定（[Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html)，2026-12-08 確認） | 用 `aws dynamodb restore-table-to-point-in-time` 還原到新名稱的表中。寫回原來的表，按照台帳還原演練中決定的步驟進行。還原期間，不要開始新的執行 |
| 無法到達 ONTAP REST，認證失敗 | `/aws/lambda/<stack>-ontap-rest` 的日誌、`OntapRestSecurityGroup` 的出站，以及 FSx for ONTAP 一側的入站 | 因逾時而失敗時，原因是從 `ontap_rest` 函式到 ONTAP 管理端點的網路路徑（安全組、子網的路由）。認證失敗時，是金鑰的值與 ONTAP 管理使用者的密碼不同 | 不要重複認證失敗（ONTAP 的管理使用者有因認證失敗的反覆發生而被鎖定的設定。次數請在 ONTAP 的文件中確認）。修正值之後，把 `maxFiles` 設為 1 重新執行 |
| Fargate 的任務不結束，或者失敗 | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`、`/ecs/<stack>-archive-task` 的日誌 | 任務超過 `FargateTimeoutSeconds`（預設 7,200 秒）時，會以 `States.Timeout` 停止，重試 1 次之後，該條目變為 `FAILED` | 確認映象的獲取（ECR）、網路路徑和記憶體不足（日誌）。修復之後，用新的 `runId` 重新執行 |
| 對 Access Point 的操作以 `InvalidBucketState` 失敗（加入 AD 的 SVM） | [部署與維運的前提條件](#部署與維運的前提條件)的 8 | 缺少到域控制器的可達性（實測的症狀。在另一個環境的 1 次測量中，開始於 65 秒之後，恢復規則之後的失敗持續到約 18 分鐘） | 恢復安全組的規則。`HeadBucket` 成功不能作為可到達的證據 |
| 歸檔的複製（`CopyArchive`、`CopySecond`、Fargate 的分段複製）以 `AccessDenied` 結束，歸檔用儲存貯體中什麼都沒有建立（2026-12-21 在另一個環境中觀測到的、以 Access Point 作為複製來源的方向） | 在 CloudTrail 的資料事件中，查看與失敗的 `CopyObject` 同一秒、`userIdentity.invokedBy` 為 `AWS Internal` 的 `GetObject` 是否為 403。若為 NTFS 樣式，查看 ONTAP 的審計中是否有該複製的記錄 | 若內部的 `GetObject` 為 403，且 ONTAP 的審計中沒有記錄，則拒絕發生在到達 ONTAP 之前。在 2026-12-21 的觀測（`ap-northeast-1`，第 1 代 `SINGLE_AZ_1` 的 1 個檔案系統，ONTAP 9.19.1P4D3，9 個條件各 1 次，全部為 403）中，更改 IAM 角色、Access Point 政策、父目錄的 ACL，結果都沒有變化；從儲存貯體到 Access Point 的複製，以及同一 Access Point 內部的複製成功。本儲存庫沒有嘗試用 Step Functions 的 `copyObject` 重現 | 原因尚未確定。從 Access Point 用 `GetObject` 讀取，再用 `PutObject`（大檔案用分段上傳）寫入儲存貯體的方法，在同一天成功了（SHA-256 一致，2 個檔案）。資料會經過用戶端，因此在本模式的 Lambda 或 Fargate 中，需要確認執行時間和頻寬。詳細記錄（日語）見 [以 Access Point 為複製來源的伺服器端複製回傳 403 的現象記錄](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md) |
| 匯入以 `AccessDenied` 結束，存放位置什麼都沒有建立（NTFS 樣式） | 用 `icacls` 或 ONTAP REST 讀取存放位置的父目錄的 ACL。CloudTrail 的 `CopyObject` 的 `errorCode` | 父目錄的 ACL 中，既沒有 Access Point 的使用者，也沒有其所屬的組（工作組 6/6、加入 AD 7/7 被拒絕）。隱式建立的目錄也不會建立 | 把 Access Point 的使用者（或其所屬的組）以修改權限添加到父目錄的 ACL，然後重新匯入。步驟見 [對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計) |
| ONTAP 的審計中沒有匯入的記錄（NTFS 樣式） | 回讀審計的設定（`enabled`、`events.file_operations`、`log_path`），讀取父目錄的 SACL。關閉日誌之後，讀取日誌檔案 | 沒有 SACL 的父目錄之下為 0 條。S3 的路徑以 `Source=HTTP`、只有 SID 來記錄，`CopyObject` 和 `PutObject` 以相同的形式記錄 | 在父目錄上設定 SACL。呼叫方的 IAM 主體，用 CloudTrail 的資料事件確認 |
| LDAP 的 UNIX 使用者的 Access Point 為 `FAILED`（UNIX 樣式） | `aws fsx describe-s3-access-point-attachments --names <名稱> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`、`curl -sk --user fsxadmin "https://<管理端點>/api/svm/svms/<SVM 的 UUID>?fields=nsswitch"` | 建立約 40 秒之後為 `FAILED`，`Message` 為 `Failed to lookup the provided user in ONTAP.`。`OntapError` 在 `FAILED` 的所有情況下都為空 | 確認名稱是否存在於 LDAP、LDAP 的組態、ns-switch 的 `passwd` 和 `group` 兩者中的 `ldap`。修正之後，用 `aws fsx detach-and-delete-s3-access-point --name <名稱>` 刪除 `FAILED` 的 Access Point，並重新建立 |
| LDAP 伺服器停止了（UNIX 樣式） | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`，以及對 LDAP 伺服器的埠 389 的連通性 | 已解析的使用者的 Access Point 保持 `AVAILABLE`，`CopyObject` 和 `PutObject` 持續成功（32 分 25 秒內 96/96，6 小時內 150/150）。一次也沒有解析過的名稱的建立為 `FAILED` | 恢復 LDAP。停止期間，不要建立使用新名稱的 Access Point。`MISCONFIGURED` 在 32 分 25 秒和 6 小時的停止中沒有出現，比 6 小時更長的停止沒有測量 |
| OIDC 身份的角色無法擔任，或者 Access Point 為 `AccessDenied` | 客戶端一側的錯誤、`aws iam get-role --role-name <角色名> --query Role.AssumeRolePolicyDocument`、`aws s3control get-access-point-policy --account-id <12 位> --name <Access Point 的名稱>`、CloudTrail 的 `errorMessage` | 擔任的失敗為 `Not authorized to perform sts:AssumeRoleWithWebIdentity`（3/3）。Access Point 的拒絕為 `with an explicit deny in a resource-based policy`（3/3）。失敗的擔任沒有出現在所使用的 trail 中 | 擔任的失敗，把信任策略的 `aud` 和 `sub` 與權杖的值進行比較。Access Point 的拒絕，讀取策略的 `aws:PrincipalArn` 中是否有該角色 |
| 證據的保全（事故之後） | 台帳的查詢結果、`manifests/` 的複本、`aws stepfunctions get-execution-history` 的匯出、`aws cloudwatch describe-alarm-history --alarm-name <警示名稱> --history-item-type StateUpdate`、函式的日誌 | 匯出的檔案在堆疊之外。Step Functions 的歷史在結束 90 天之後、警示的歷史在 30 天之後無法獲取 | 在刪除堆疊或更改日誌保留期限之前進行 |

### 中斷的刪除的修復

在刪除的途中 Lambda 函式停止，或者重試用盡等情況下，台帳中可能殘留 `DELETING` 或 `APPROVED`。即使警示恢復為 `OK`，檔案的狀態也不會改變。收到通知後，用下面的命令確認該 `runId` 的台帳中是否殘留 `DELETING` 或 `APPROVED`（`status` 和 `key` 是 DynamoDB 的保留字，所以在表示式中替換為 `#s`、`#k`）。替換 `:a` 和 `:b` 的值，也可以查詢 `FAILED` 等條目。

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

是否有殘留，也可以透過結果的 `COMPLETED_WITH_ERRORS`、`stuckDeleting`、`notDeleted`，以及 `FilesStuckDeletingAlarm` 得知。對同一個 `runId` 附加 `"resume": true` 並啟動封存的狀態機器，`reconcile` 會按下面的方式整理，並對殘留的檔案再次請求核准。

| 台帳 | Access Point | 整理的結果 |
|---|---|---|
| `DELETING` | 檔案不存在 | `DELETED`（刪除已經完成。`reconciled: true`） |
| `DELETING`、`APPROVED` | 檔案存在，且 ETag 和大小與台帳相同 | 恢復為 `VERIFIED`。要刪除，需要新的核准 |
| `DELETING`、`APPROVED` | 檔案存在，且與台帳不同 | `CHANGED` |
| 任一 | 持有該條目的執行仍在執行 | 不處理 |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

`ApprovalSigning=true`（預設）時，也可以對同一個 `runId` 使用 `"resume": true`。`resume` 的核准不會改寫最初的簽名記錄（`manifests/<runId>-approval-signed.json`），而是作為下一輪的記錄，追加到 `manifests/<runId>/resume-<n>-approval-signed.json`（`n` 從 2 開始）。之前的記錄會保留，並接在同一條簽名鏈上。同一個 `runId` 的核准最多 50 次。超過時，用新的 `runId` 重新選擇。

重新開始的輪是新的核准的物件。該輪的清單不會改寫第一輪的 `manifests/<runId>.json`，而是寫入 `manifests/<runId>/resume-<n>.json`（條目的列表是 `resume-<n>-items.json`）。第一次核准所簽名的清單不會改變。新的核准以什麼為物件，開啟 `manifests/<runId>/resume-<n>.json` 確認。核准請求的通知，用 `Manifest: s3://.../<manifestKey>` 顯示該輪的鍵。`tools/verify_approval_chain.py` 把每個記錄，與該記錄的 `manifestKey` 所指的清單核對。不使用核准簽名時（`ApprovalSigning=false`），沒有需要保護的記錄，所以輪保持為 1，清單與以前一樣被覆蓋。

確認的範圍如下。帶簽名的 `resume`（2026-12-08，15 個檔案，`MapConcurrency=1`）在實際環境中走通了。刪除 2 個之後停止執行，用同一個 `runId` 加上 `"resume": true` 啟動，`reconcile` 把剩下的 13 個恢復為 `VERIFIED`，寫入了新的核准記錄 `manifests/a4/resume-2-approval-signed.json`（13 個），15 個全部變為 `DELETED`（1 次）。該版本中，`resume` 用 13 個檔案的清單覆蓋了 `manifests/<runId>.json`，所以審計工具對第一輪的記錄輸出了 `manifest differs from manifestSha256` 的 `BREAK`（退出程式碼 1。鏈的連線和頭部一致），為了修復這一點，改為按輪分開的清單。按輪分開的清單這一變更，只用單元測試（moto）確認過，沒有在實際環境中確認。

需要把 `DELETING` 狀態的檔案恢復時，由恢復的狀態機器從封存用儲存貯體的複本恢復。

### 屬性的重新設定

恢復的最後會寫入 `manifests/<runId>-reapply.sh`。對象只限 `RESTORE_VERIFIED` 的檔案。恢復的檔案，所有者為 0:1（透過 NFSv3 看到時。NFSv4.x 為 0:2），模式為 644，修改時間為恢復的時刻，因此要重新設定原來的值。指令碼在透過 NFS 掛載了該磁碟區的主機上，以 root 身份執行。

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

指令碼只包含 `chown`、`chmod` 和 `touch -d`，台帳的值要按嚴格的格式檢查，鍵用 shell 的引號處理為 1 個詞。不符合格式的值會變成註釋，不會被執行。因為沒有試過透過 ONTAP REST API 設定所有者、組、模式和修改時間，所以這條路徑沒有包含在內。

- 執行之前，確認適用於該主機的匯出策略規則的 `superuser`。ONTAP 匯出策略規則的 `-superuser` 的預設值是 `none`，為 `none` 時 uid 0 的請求會被對映為匿名使用者，`chown` 會失敗（[vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html)，2026-12-08 確認）。透過 SSH 連線到 SVM 的管理端點，執行 `vserver export-policy rule show -policyname <策略名稱> -fields clientmatch,rorule,rwrule,superuser`。已確認環境的匯出策略的值，沒有記錄
- 在 NTFS 樣式的磁碟區中，原來的 ACL 和所有者不會恢復。`reapply.sh` 只處理 POSIX 的 uid、gid、mode 和 mtime。把 Windows 使用者作為 Access Point 的使用者時，恢復的檔案的所有者是該使用者，ACL 是繼承來的 1 行（Everyone，完全控制）（透過 `PutObject` 測量。ONTAP 9.19.1P4D1，2026-11-30，Playbook 的[筆記](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md)）。匯入的 `CopyObject` 中，所有者是 Access Point 的使用者，ACL 繼承自存放位置的父目錄（ONTAP 9.19.1P4D3，2026-12-09，工作組和加入 AD，各 3 次以上。[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)）。沒有透過恢復的狀態機器的 `CopyObject` 讀取 ACL 的記錄。如果原來的存取權限是遷移的要求，恢復之後還需要另外重新設定 ACL
- 在恢復之前，曾經查詢過一次該檔案的名稱並得到「不存在」結果的 NFS 客戶端，在恢復之後約 30 秒內，可能仍然看不到該檔案（NFSv3、v4.0、v4.1 的預設掛載中為 29.6〜29.9 秒，各 5 次。Playbook 的筆記）

### 更新、撤除、重建

| 操作 | 保留的內容 | 消失的內容 | 步驟 |
|---|---|---|---|
| 更新失敗（`sam deploy`） | 更新前的狀態（`samconfig.toml.example` 的預設為 `disable_rollback = false`） | 更新中建立了一半的資源 | 用 `aws cloudformation describe-stack-events --stack-name <stack>` 讀取失敗的原因，修正參數後重新執行。有等待核准的執行期間，不要更新 |
| 刪除堆疊 | 封存用儲存貯體、台帳表、簽名金鑰（都是 `Retain`） | Lambda 函式、狀態機器、警示、通知主題、日誌組、通知用和任務權杖用的 KMS 金鑰（等待 7 天刪除之後）、簽名金鑰的別名 | 刪除之前，先完成儲存簽名金鑰的公鑰、匯出日誌和台帳，以及確認沒有正在執行的執行。撤除前的儲存，見「上線前確認專案」的「變更與撤除」 |
| 用相同的堆疊名稱重建 | 台帳表 `<stack>-ledger`、封存用儲存貯體 | 無 | 台帳表的名稱會與殘留的衝突，建立應該會失敗（根據固定的名稱和 `Retain` 推斷，沒有重建確認過）。在決定繼承台帳之前，用另一個堆疊名稱建立。舊的台帳，為了恢復舊堆疊的檔案，以讀取方式保留 |

用舊版範本放入的值，如果不符合新版的約束，更新會在部署之前失敗。例子有：`ArchiveBucketKmsKeyArn` 是別名（alias）的 ARN 的情況（執行時 IAM 的語句不匹配，被拒絕的值）、`ArchivePrefix` 不以 `/` 結尾的情況、`VpcId` 為空卻設定了 ONTAP REST 的 3 項或 `FargateImageUri` 的情況、`SecondCopyBucketName` 與 `ArchiveBucketName` 相同的情況，此外還有 `FargateImageUri` 是既沒有標籤也沒有 digest 的引用的情況、`AuditPrincipalArn` 是賬戶根或會話的 ARN 的情況、`ArchivePrefix` 中使用了空白或日文等非 ASCII 字元的情況，以及 `FargateCpu` 和 `FargateMemory` 的組合不匹配的情況。更新之前，用 `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"` 讀取當前的值，並與參數列的「約束」一列對照。

升級本模式的版本時，要在同一次更新中放入範本和函式的程式碼。只更新一方時，刪除會全部變為 `NOT_VERIFIED`，帶簽名的匯入會全部變為 `NOT_APPROVED`（兩者都會倒向不刪除、不複製的一側）。簽名記錄的 `version` 不是 `1` 時，`delete` 和 `ingest` 會以 `unsupported payload version` 拒絕。更新要在沒有正在執行的執行時進行。

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### 部署後不更改的參數

| 參數 | 更改時發生的事情 | 可以更改的條件 |
|---|---|---|
| `ArchiveBucketName`、`ArchivePrefix` | 只有新值的儲存貯體或字首會被允許用於恢復的 IAM，用舊值複製的條目將無法恢復。核准之後更改，尚未刪除的條目的刪除也會以 `NOT_VERIFIED` 被拒絕（因為刪除之前的確認，會根據當前的設定組裝儲存貯體和鍵）。更改儲存貯體名稱時，會建立新的儲存貯體，原來的儲存貯體保留（`UpdateReplacePolicy: Retain`） | 不要更改。需要其他位置時，用另一個堆疊名稱建立堆疊，原來的堆疊為了恢復而保留 |
| `AccessPointAlias`、`AccessPointArn` | 函式的環境變數和 IAM 會被替換。等待核准的執行，會嘗試對新的 Access Point 執行刪除 | 沒有正在執行的執行和等待核准的執行時 |
| `ApprovalSigning` | `true` → `false`：刪除之前的簽名驗證消失。`false` → `true`：沒有簽名記錄的 `APPROVED` 條目不會被刪除（`NOT_APPROVED`）。無論哪種情況，簽名金鑰都會保留。`false` → `true` 會新建金鑰，`true` → `false` → `true` 切換後，切換之前核准的條目全部被 `APPROVAL_SIGNATURE_INVALID` 拒絕（匯入 2 次的全部 10 個檔案中觀測到。2026-12-08。封存的刪除是從實現推導的） | 沒有正在執行的執行，也沒有 `APPROVED` 和 `INGEST_APPROVED` 的條目時。切換之後，已核准但尚未執行的匯入和刪除，要從核准重新開始 |
| `RequireSeparateApprover` | 設為 `false` 時，啟動者與核准者的比較消失 | 由另一個人核准了該變更時 |
| `ApprovalTimeoutHours` | `watchdog` 會刪除比「新值加 1 小時」更早的權杖。調低該值時，等待核准的執行的權杖會先消失 | 沒有等待核准的執行時 |
| `ApprovalValidityHours` | 從下一次 `delete` 呼叫開始，用新的有效期判定 | 沒有殘留的 `APPROVED` 條目時 |
| `RestorePollMinutes`、`RestoreMaxWaitHours`、`MapConcurrency` | 從新開始的執行起生效（值在執行開始時進入計劃） | 自由。但要在「還原等待的間隔」的範圍內 |
| `ExcludePatterns`、`ExcludePrefixes` | 從新的執行起生效。設為空時，預設的保護會失效 | 不要設為空 |
| `IngestSourceBucketName` | 空 → 有值：建立匯入的函式、狀態機器和角色。有值 → 空：它們會被刪除。台帳中 `direction: INGEST` 的條目保留 | 沒有正在執行的匯入執行時 |
| `VpcId`、`SubnetIds`、`OntapSecretArn`、`OntapManagementIp`、`VolumeUuid` | `ontap_rest` 函式會被建立或刪除 | 沒有正在執行的執行時 |
| `FargateImageUri` | 建立新的任務定義修訂版，狀態機器的定義被更新。正在執行的執行會繼續使用舊的定義 | 沒有正在執行的執行時 |

變更集要在更新之前閱讀。有儲存貯體、台帳表和 KMS 金鑰的替換時，不要執行。

```bash
aws cloudformation describe-change-set --change-set-name <名稱> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success Metrics

### Outcome

經過核對和人的核准，把存取頻率低的檔案轉移到 S3 Glacier 系列的類別，降低磁碟區的使用量。已轉移的檔案可以從台帳中查詢並恢復。

### Metrics

目標值由使用者決定。這裡不放數值。

| 類別 | 指標 | 定義 |
|---|---|---|
| Business Outcome | 釋放的容量 | 執行前後磁碟區使用量的差（快照整理之後）。執行前的值，要在執行前用 `aws fsx describe-volumes` 等記下來。`bytesDeleted`（`-result.json`）是已刪除檔案大小的合計，不是騰出的容量。快照保留期間，磁碟區的使用量不會下降，對於壓縮和去重生效的資料，騰出的量小於邏輯大小。對象的數量和大小，可以在執行之前，透過 dry run 清單的 `count` 和 `totalBytes` 得知 |
| Business Outcome | 每月保管費用差的估計 | （從容量池轉移的 GB × 單價之差）−（封存用類別的保管、每個物件的追加部分、取出的費用）。單價見[費用估算](#費用估算)。只有放在容量池中的資料才是這個式子的對象。放在 SSD 上的資料，在第 1 代檔案系統中 SSD 的預置容量不會減少，所以即使轉移，SSD 的費用也不會下降（[適用與不適用的條件](#適用與不適用的條件)） |
| Technical KPI | 核對的一致率 | `VERIFIED` ÷（`VERIFIED` + `MISMATCH`） |
| Technical KPI | 未刪除的數量 | `CHANGED`、`MISMATCH` 和 `FAILED` 的合計 |
| Technical KPI | 恢復核對的一致率 | `RESTORE_VERIFIED` ÷（`RESTORE_VERIFIED` + `RESTORE_MISMATCH`） |
| Quality KPI | 未經核准而被刪除的數量 | 應為 0。統計 `DELETED` 而 `approvedBy` 或 `approvedAt` 為空的條目 |
| Cost KPI | 每次執行的 Lambda、Fargate、DynamoDB、S3 請求、狀態轉換、封存用類別的保管費用 | 用[費用估算](#費用估算)的式子，根據 `dryRun=true` 和較小 `maxFiles` 的實測得出 |
| Go / No-Go | 技術條件：在實際環境的完整執行中，複製的全部檔案為 `VERIFIED`，有意製造 `CHANGED` 時不會被刪除，啟動者的自我核准被拒絕，恢復之後為 `RESTORE_VERIFIED`。業務條件：預計的削減金額超過維運的費用（核准的工時、對恢復請求的處理），恢復請求的入口和響應的目標時間（包含類別的還原時間）已經確定，對使用者的說明已經完成，備份的有無和保留期限符合方針 | 在滿足之前，不要對正式的磁碟區使用 `dryRun=false`。先確定判定的負責人（資料所有者、核准者、維運負責人）。確認的專案見[上線前確認專案](#上線前確認專案) |

PoC 的計劃和上線前的確認專案，在 FSx for ONTAP Adoption Playbook 的[上線前評審清單](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md)和[遷移前的盤點](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md)中。在本模式的 PoC 中，把 `maxFiles` 依次增加到 20、200、2,000，並記錄父執行的耗時、狀態轉換的數量和 Fargate 的秒數，就可以得出每個檔案的值。 PoC 的計劃表在 Playbook 的[在自己的環境中開始的方法](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#%E8%87%AA%E7%92%B0%E5%A2%83%E3%81%A7%E3%81%AE%E5%A7%8B%E3%82%81%E6%96%B9)中。

### Measurement Method

Step Functions 的執行歷史和日誌（`/aws/vendedlogs/states/<stack>-archive`、`-restore`。不包含執行的資料）、`manifests/<runId>-result.json`、`manifests/<runId>-approval.json`、CloudWatch 的 EMF 指標（`FilesVerified`、`FilesDeleted`、`FilesMismatch`、`FilesChanged`、`FilesFailed`、`FilesStuckDeleting`、`BytesVerified`、`BytesDeleted`、`RestoreVerified`、`RestoreMismatch`、`ApprovalPendingHours`）、台帳。

警示用 `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` 查詢（CloudFormation 附加的名稱是 `<stack>-<邏輯 ID>-<隨機數>`）。通知全部傳送到通知主題。

| 警示 | 觸發條件 | 觸發之後的狀態 | 首先檢視的位置 |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm` | 5 分鐘內有 1 次以上的執行失敗、逾時或中止 | 約 5 分鐘後恢復為 `OK` | 「故障時的處理」的「執行失敗的通知」 |
| `ApprovalPendingAlarm` | 核准請求等待回答的時間超過 `ApprovalAlarmHours`（預設 24） | 權杖消失（核准、拒絕、逾時）後恢復為 `OK` | 同「等待核准的警示」 |
| `WatchdogHeartbeatAlarm` | `watchdog` 函式在 45 分鐘（15 分鐘週期的 3 次）內沒有輸出 `ApprovalPendingHours` | 開始輸出後恢復為 `OK` | 同「等待核准的警示」（`watchdog` 的日誌和排程） |
| `FilesStuckDeletingAlarm` | 執行結束時殘留了 `DELETING` 或 `APPROVED` | 約 5 分鐘後恢復為 `OK`。檔案保持殘留 | 同「刪除的滯留」 |
| `FilesFailedAlarm` | 執行結束時有 `FAILED` 的條目（執行以 `COMPLETED_WITH_ERRORS` 結束） | 約 5 分鐘後恢復為 `OK` | 同「失敗的條目」 |
| `ApprovalSignatureInvalidAlarm` | 存在因簽名不一致而沒有刪除的條目 | 約 5 分鐘後恢復為 `OK` | `tools/verify_approval_chain.py`（在 `resume` 之前） |
| `FilesMismatchAlarm`、`RestoreMismatchAlarm` | 複本或已恢復的檔案與台帳不一致 | 約 5 分鐘後恢復為 `OK`。不一致的條目保留 | 同「複本的不一致」「恢復的不一致」 |
| `IngestMismatchAlarm`（只在部署了匯入時） | 匯入的檔案與源不一致 | 約 5 分鐘後恢復為 `OK` | 匯入結果的 `filesByStatus` |
| `IngestFailedAlarm`（只在部署了匯入時） | 匯入的執行結束時有 `FAILED` 的條目（在複製階段出現了異常。執行視為已結束） | 約 5 分鐘後恢復為 `OK` | 同「匯入中沒有被複制的條目」 |
| `IngestNotCopiedAlarm`（只在部署了匯入時） | 列入清單，或已被核准的條目，沒有被複制而殘留。包括在還原等待期間核准過期的條目（`APPROVAL_EXPIRED`），以及簽名不一致的條目 | 約 5 分鐘後恢復為 `OK` | 同「匯入中沒有被複制的條目」 |

警示只在狀態變化時通知（[Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html)，2026-12-08 確認）。`FilesStuckDeletingAlarm`、`FilesFailedAlarm`、`ApprovalSignatureInvalidAlarm`、`FilesMismatchAlarm`、`RestoreMismatchAlarm`、`IngestMismatchAlarm` 的指標只在執行結束時輸出 1 次，所以約 5 分鐘後恢復為 `OK`。即使恢復為 `OK`，檔案的狀態也沒有改變。收到通知後，請用「中斷的刪除的修復」中的台帳查詢，確認該 `runId` 的條目。如果設定成讓警示長時間保持 `ALARM`，則在保持期間發生的下一個問題，因為狀態沒有變化，不會被通知。本模式優先保證通知送達，狀態則由台帳來儲存。

執行結果的 `outcome`，在殘留 `DELETING` 或 `APPROVED`，以及殘留 `FAILED` 或 `MISMATCH` 時，為 `COMPLETED_WITH_ERRORS`（只殘留 `CHANGED` 時是 `COMPLETED`）。

通知主題用客戶管理的 KMS 金鑰加密。AWS 管理的金鑰（`alias/aws/sns`）不能編輯金鑰策略，而 EventBridge 和 CloudWatch 警示要向加密的主題釋出，需要給服務主體允許 `kms:GenerateDataKey*` 和 `kms:Decrypt` 的客戶管理金鑰（[Amazon SNS 的金鑰管理](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html)，2026-11-26 查閱）。在確認排除與核准的執行（2026-11-26）中，確認了 EventBridge 的失敗通知和警示的通知都會送達。

## Performance Considerations

並行度的預設值，是根據下面 3 個測量（256 KiB 的 1,000 個檔案、5.3 GB 的 1 個檔案、2 GiB 的 4 個檔案）決定的。除此之外都是設計上的因素，沒有測量。
- 原檔案會被讀取 2 次。第 1 次為了計算雜湊，從 Access Point 讀取，第 2 次由 `CopyObject` 在伺服器端讀取。會產生讀取請求的費用，對於位於容量池中的資料，還會產生容量池的讀取費用
- 並行度是 `MapConcurrency`（預設 1，封存和恢復都適用）。在一次測量中，Lambda 從 Access Point 用 69.8 秒讀取了 5.3 GB（約 4.94 GiB）。單個讀取約為 76 MB/s，約是該環境吞吐量容量 128 MBps 的 6 成。設為 2 個讀取時，約為 152 MB/s，計算上超過了容量，而且檔案會被讀取 2 次，同一個磁碟區還要承接業務的讀寫，所以預設設為 1。用較高並行度讀取大檔案的結果，見下一項。256 KiB 的 1,000 個檔案中，`MapConcurrency` 10 時整體耗時為 7 分 7 秒，比 1 時的 69 分 10 秒更短。調高時，請在執行期間檢視檔案系統的 `DataReadBytes` 和業務客戶端的延遲
- 2 GiB 的 4 個檔案（`GLACIER`，到雜湊計算和複製為止的 dry run），與對同一個磁碟區的 NFSv3 探針（從另一個客戶端，每 0.5 秒執行一次以 `O_DIRECT` 讀取 4 KiB、以 `O_DSYNC` 寫入 4 KiB 的操作，並測量其延遲的小型操作。本倉庫中不包含）並行測量（2026-12-06 UTC，128 MBps 的第 1 代 `SINGLE_AZ_1`，每種設定 1 次）。兩者都讀取了 16 GiB。這是因為每個檔案會被讀取 2 次。`MapConcurrency` 4 時，雜湊計算和複製在 1 分 19 秒內結束，檔案系統的讀取在最忙的 1 分鐘內約為 286 MB/s，`NetworkThroughputUtilization` 最大為 113 %，CPU 最大為 43 %。探針的讀取延遲上升到 p90 6.0 ms、p99 554 ms、最大 575 ms（空閒時的 p50 為 0.9 ms）。寫入為 p99 8.3 ms。`MapConcurrency` 1 時用了 4 分 30 秒，讀取約為 72 MB/s，使用率最大為 58 %，CPU 最大為 18 %，探針的讀取為 p99 2.7 ms、最大 4.3 ms。在 128 MBps 的檔案系統上讀取大檔案時，如果把 `MapConcurrency` 調到 1 以上，其他客戶端的讀取延遲可能達到數百 ms。執行期間請檢視 `DataReadBytes`、`NetworkThroughputUtilization` 和客戶端的延遲
- `LargeFileThresholdBytes` 的預設值 5 GiB，由一次 `CopyObject` 的上限決定。如果單個讀取固定在約 76 MB/s，在 Lambda 的 15 分鐘（900 秒）內，計算上可以讀取約 63 GiB，但這是 1 個點的測量
- 清單會把 `ListObjectsV2` 的全部結果放入 1 個 Lambda 的記憶體。超過數百萬個時，請用 `prefix` 分開
- `selection=ATIME` 以深度優先遍歷目錄。遍歷的上限是 200,000 個條目（`ONTAP_SCAN_LIMIT`），超過時返回到中途為止的結果
- 恢復的等待時間由類別和 `tier` 決定。AWS 的記載是 S3 Glacier Deep Archive 標準在 12 小時以內，大容量在 48 小時以內。`RestoreMaxWaitHours` 的預設值是 72。對於等待很長的類別，調大 `RestorePollMinutes` 可以減少輪詢的狀態轉換。在實測的 `Standard` 和 `Bulk` 的恢復中，第 1 個檔案為 3 小時 10 分鐘和 5 小時 28 分鐘，在預設的 `MapConcurrency` 1 時，每個檔案的等待會累積（恢復一節）。在本模式的恢復中測量的 `Standard` 恢復裡，S3 Glacier Deep Archive 的第 1 個檔案約為 8 小時 21 分鐘（`MapConcurrency` 4，恢復一節）
- Fargate 的任務在 `FargateTimeoutSeconds`（預設 7200 秒）時中止。每個 Task 都有 `TimeoutSeconds`，逾時屬於重試的對象

#### 規模與所需時間

| 數量 | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1,000 | 69 分 10 秒（測量） | 7 分 7 秒（測量） |
| 10,000 | 約 11.5 小時（按每個 4.15 秒外推） | 約 1.2 小時（按每個 0.43 秒外推） |
| 100,000（`maxFiles` 的上限） | 約 4.8 天 | 約 11.9 小時 |

1,000 個的一行，是 256 KiB 的檔案、`GLACIER`、2026-11-29〜2026-11-30 UTC、各測量 1 次（包含核准的等待）。10,000 個以上，是把 1,000 個的值按線性延伸的計算，沒有測量（理由：費用和時間）。檔案較大，或者核准的等待較長時，不適用這些值。數量很多時，用 `prefix` 分開，重複執行確定了 `maxFiles` 的執行。核准之後的刪除，要控制在能於 `ApprovalValidityHours`（預設 24 小時）之內完成的數量。

刪除階段每次呼叫處理 1 個檔案。簽名記錄（已核准的所有檔案的清單），每個 Lambda 執行環境只從 S3 讀取 1 次，並用 KMS 驗證。在該執行環境中接著處理的檔案，使用已驗證的記錄。簽名記錄的大小與已核准檔案的數量成正比。調大 `MapConcurrency` 時，`kms:Verify` 和簽名記錄的讀取，也會按執行環境的數量增加。只針對刪除階段的耗時，以及 10,000 個以上的簽名記錄的讀取，沒有測量。

## 費用估算

賬單金額，針對 256 KiB 的 1,000 個檔案的 2 次執行讀取過（本節「使用量的種類」的表）。下面是根據使用量的實測，以及公開的單價記載進行估算的式子。

每個檔案的狀態轉換，在 2 次完整執行中如下（均為 1 次的值）。

| 執行 | 每個檔案的狀態轉換 | 出處 |
|---|---|---|
| 封存的 dry run | 17（119 ÷ 7）、18（72 ÷ 4） | 包含 5.5 GiB 的 7 個檔案的執行、確認排除與核准的執行 |
| 封存的正式執行（包含刪除） | 18（127 ÷ 7）、19.5（78 ÷ 4） | 包含 5.5 GiB 的 7 個檔案的執行、確認排除與核准的執行 |
| 恢復（`Expedited`。確認排除與核准的執行包含恢復之後的核對） | 18（107 ÷ 6）、14（56 ÷ 4） | 包含 5.5 GiB 的 7 個檔案的執行、確認排除與核准的執行 |

對於等待很長的類別，每進行 1 次輪詢，狀態轉換就會增加。

1,000 個檔案的執行的請求數，在「測量記錄」的「使用量」中。

這是 1,000 個檔案的執行的賬單（2026-11-30 UTC 的 1 天的量，ap-northeast-1，Cost Explorer 中賬戶單位的值）。S3、Lambda 和 Step Functions 沒有資源單位的資料，不是與 2 次執行相關聯的值。同一天其他的 S3 請求中包含了別的工作的部分，所以沒有列出。

| 使用量的種類 | 數量 | 賬單金額 |
|---|---|---|
| Step Functions 的狀態轉換 | 32,975 | $0.82 |
| 對 S3 Glacier Flexible Retrieval 的 PUT 請求 | 2,031 | $0.07 |
| Lambda | 每種使用量不到 $0.001 | 不到 $0.001 |

每 1,000 個檔案，狀態轉換約為 $0.41（每個檔案約 16.5 次），對 Glacier 的 PUT 約為 $0.035。不包括保管費用和最短保管期限。在自己的估算中，請從定價頁面獲取符合區域和日期的單價。

每個物件的追加保管（[Amazon S3 儲存類別的比較](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)，2026-11-26 查閱）：

| 類別 | 最短保管期限 | 每個物件的追加部分，最小計費大小 |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 天 | 最小計費大小 128 KB |
| S3 Glacier Flexible Retrieval | 90 天 | 中繼資料 40 KB（32 KB 按該類別的單價，8 KB 按 S3 Standard 的單價） |
| S3 Glacier Deep Archive | 180 天 | 中繼資料 40 KB（32 KB 按該類別的單價，8 KB 按 S3 Standard 的單價） |

估算的式子：每月費用 ≒ 數量 × 每個檔案的狀態轉換 × 狀態轉換的單價 + Lambda 和 Fargate 的執行時間 × 單價 + 數量 ×（`CopyObject`、`HeadObject`、`DeleteObject` 等請求的單價）+ 保管（資料 + 數量 × 追加部分）× 類別的單價 + 恢復時的取出費用。單價請在 [Amazon S3 的定價](https://aws.amazon.com/s3/pricing/)和 [AWS Step Functions 的定價](https://aws.amazon.com/step-functions/pricing/)中，確認區域和日期後填入。這裡不寫單價。

### 費用的監控與固定費用

- 一次執行的上限是 `maxFiles`（預設 1,000，最大 100,000）。試用的執行設為 5〜20
- 建立堆疊後，會留下下面的固定費用。KMS 金鑰 2 個（通知用和任務權杖用），`ApprovalSigning=true`（預設）時，簽名金鑰是第 3 個。每個每月 1 美元（[AWS KMS 的定價](https://aws.amazon.com/kms/pricing/)，2026-12-08 確認）。CloudWatch 的警示有 12 個（匯入的警示 3 個，只在部署了匯入時），單價請在 [Amazon CloudWatch 的定價](https://aws.amazon.com/cloudwatch/pricing/)中，確認區域和日期。使用 Fargate 或 VPC 內的 Lambda 函式時，還需要 NAT 閘道器（按時間和處理的 GB 計費）。這個值沒有測量
- 在 Cost Explorer 中，無法獲取每次執行的費用。因為 S3、Lambda 和 Step Functions 沒有資源單位的資料。執行多個堆疊時，按堆疊附加標籤，並啟用成本分配標籤。啟用之後，反映需要時間。預算（AWS Budgets）和成本異常檢測，由使用者設定。本堆疊不會建立
- 恢復等待的狀態轉換，每隔 `RestorePollMinutes` 增加。1 次確認有 4 個狀態（`WaitRestore`、`HeadRestore`、`CheckRestore`、`RestoreStateChoice`），每個狀態算 1 次轉換（根據狀態機器的定義計算的值，不是賬單的測量）。每個檔案的等待轉換，是 4 × 向上取整（還原的耗時 ÷ `RestorePollMinutes`）。S3 Glacier Deep Archive 的 `Standard`（實測第一個檔案約 8 小時 21 分鐘），按預設的 30 分鐘間隔等待，約 17 次確認，約 67 次轉換，5 分鐘間隔則約 101 次，約 401 次轉換。對於等待數小時以上的 `tier`，請調大 `RestorePollMinutes`
- 透過 Access Point 的讀取和複製請求，也會產生 S3 請求的費用。FSx for ONTAP 的 S3 Access Points 的計費條件，請在 [FSx for ONTAP 的定價頁面](https://aws.amazon.com/fsx/netapp-ontap/pricing/)中確認。1,000 個檔案的執行的數量，在「使用量」中
- 恢復時，會產生 S3 Glacier 的取出費用、還原請求的費用、臨時複本的保管（`days` 天）和等待的狀態轉換。各類別和 `tier` 的單價，請在 [Amazon S3 的定價](https://aws.amazon.com/s3/pricing/)中確認
- dry run 的複本，也是封存用類別的保管費用和最短保管期限的物件（[dry run 之後的清理](#dry-run-之後的清理)）。`EnableArchiveVersioning=true` 時，覆蓋和刪除產生的版本會持續保留（本範本中沒有讓舊版本過期的規則）

## Governance Note

> 本模式提供技術架構的指導。不是法律、合規或監管方面的建議。請組織諮詢合格的專家。
- 核對的結果和核准，是供人做最終判斷的輔助訊號。沒有使用 AI
- 需要滿足保留期限和不可變性時，本模式不支援。因為沒有使用 Object Lock 等，所以有權限就可以刪除
- 輸出的分類：台帳和清單中包含檔案的路徑、大小、雜湊和屬性。路徑中可能包含個人姓名、患者或專案的識別符號，因此輸出的 `data_classification` 預設為 `RESTRICTED`（`shared/data_classification.py` 的「受限存取」）。原始資料的分類更嚴格時，請用參數 `DataClassification` 與之保持一致。決定分類的是使用者。檔案的內容會進入封存用儲存貯體，所以請按與原始資料相同的分類處理
- Human Review：刪除全部要透過人的核准。沒有基於置信度的自動核准。匯入不刪除任何內容，`requireApproval` 的預設值是 `true`，但可以用 `"requireApproval": false` 在不核准的情況下執行。預設情況下，啟動的主體與核准的主體相同時不會刪除。這個比較是對申報的值的比較，不是對主體的證明。事後的管控依靠 CloudTrail 的 `userIdentity`
- IAM：持有 Access Point 的 `s3:DeleteObject` 的，只有 `delete` 函式的角色，持有對 Access Point 的 `s3:PutObject` 的，只有恢復的狀態機器和恢復用 Fargate 的任務角色。封存用的 Fargate 任務只負責複製，既沒有刪除原檔案的權限，也沒有覆蓋的權限。沒有把刪除台帳條目的權限授予任何人。部署了匯入時，持有對 Access Point 的 `s3:PutObject` 的主體中，會增加匯入狀態機器的角色。匯入不會刪除任何內容。本堆疊的任何函式，都沒有刪除封存用儲存貯體中物件的權限。但是，同一賬戶中被允許 `s3:DeleteObject` 的其他主體，可以刪除複本。刪除之前，`delete` 函式會重新讀取複本，如果不存在或與台帳不同，就不會刪除磁碟區上的檔案（`NOT_VERIFIED`）。可以刪除儲存貯體中物件的主體，請由使用者透過 IAM 策略、服務控制策略和儲存貯體策略來限定。版本控制（`EnableArchiveVersioning`）使覆蓋和刪除可以被撤銷，但它不是 Object Lock，有權限時版本也可以刪除。
- 審計：核准和刪除記錄在台帳（`approvedBy`、`approvedAt`、`requestedBy`、`deletedBy`、`deletedAt`）、`manifests/<runId>-approval.json`、Step Functions 的執行歷史和日誌中。CloudTrail 中留下刪除記錄，只限於在跟蹤中啟用了 S3 資料事件的情況。在確認核准與恢復路徑的檢查（2026-11-28）中，在把 `resources.type` 選為 `AWS::S3::AccessPoint` 的跟蹤中留下了 11 條 `DeleteObject`，全部來自 `delete` 函式的角色
- 複本的數量：如果不設定第 2 份複本，刪除之後封存用儲存貯體中的物件就是唯一的複本。核准的通知會寫明這一點
- 收到刪除請求（個人資料的刪除請求等）時，這是檔案資訊留存的位置。本模式不會自動刪除這些內容。刪除哪些、什麼時候刪除，由使用者的組織決定。本文件不是法務的判斷

  | 位置 | 留存的資訊 | 留存的期間 |
  |---|---|---|
  | 封存用儲存貯體（`EnableArchiveVersioning=true` 時，還有舊版本） | 檔案的內容 | 直到有權限的主體刪除為止 |
  | 第 2 份複本的儲存貯體 | 檔案的內容 | 直到有權限的主體刪除為止 |
  | 台帳（DynamoDB） | 路徑、大小、檢查總和、uid、gid、mode、mtime、atime、核准的記錄 | 條目沒有期限（TTL），刪除堆疊之後也會保留 |
  | `manifests/` | 包含路徑的清單、核准的記錄、結果 | 直到有權限的主體刪除為止 |
  | 磁碟區的快照、SnapMirror 的目標、磁碟區的備份 | 已刪除檔案的內容 | 取決於各自的保留設定 |
  | CloudTrail 的資料事件 | 鍵名 | 取決於跟蹤的設定 |
  | Step Functions 的執行歷史 | 可能包含檔案的鍵 | 執行關閉後 90 天 |
  | 函式的日誌 | 可能包含檔案的鍵（`delete` 函式的日誌輸出 SHA-256 的前 12 位代替鍵） | `LogRetentionInDays`（預設 90 天）。隨堆疊的刪除而消失 |
  | 警示的歷史 | 警示名稱和狀態 | 30 天 |

- 台帳、`manifests/`、dry run 的複本和日誌的保留期限，要先與管理記錄的人決定。在決定之前，不要刪除台帳和 `manifests/`
- 廢棄已封存的物件時（透過 S3 的生命週期等刪除時），不會經過本模式的核准流程。廢棄的核准，要另行取得。透過 S3 的生命週期刪除儲存貯體中的物件後，台帳仍保持 `DELETED`，並繼續保留存在複本的記錄。之後啟動恢復時的行為，沒有測量

## 限制與未確認事項

- 從 Access Point 直接複製到其他區域的儲存貯體，是 `AccessDenied`（1 個 Access Point，1 次）。第 2 份複本只以同一區域的儲存貯體為對象
- 這是在 UNIX 樣式的磁碟區上的確認。在不改變大小和 mtime 的內容變更，用 ETag 和大小的確認檢測不出來（「測量記錄」的「在實際環境的執行中確認的行為」）。`chown` 和 `chmod` 既沒有改變 ETag，也沒有改變 `LastModified`（64 KiB 的檔案，30 秒後也相同，2026-12-06 UTC，1 次）。因此，所有者和模式的變更，也無法用 ETag 和大小的確認檢測出來
- 屬性的獲取使用的是目錄的清單。為了 1 個檔案要讀取整個父目錄，所以對大目錄會變慢
- 封存用儲存貯體的版本控制不是 Object Lock。版本會保留，但有權限時版本也可以刪除
- 預設不選擇超過 50 GiB 的檔案。用 `allowOversize: true` 包含時，恢復會請求 S3 Glacier 的還原，但不會複製到 Access Point，台帳變為 `RESTORED_IN_BUCKET`。要從儲存貯體的鍵直接下載
- `requestedBy` 和 `approver` 是申報的值。以主體為單位的分離，請用 IAM 和 CloudTrail 確認
- 匯入在 1 個堆疊中只以 1 個源儲存貯體為對象（`IngestSourceBucketName`）。一次執行最多 1,000 個，清單的 `HeadObject` 由 1 個 Lambda 完成。沒有繼續中斷的執行的機制，再次匯入相同內容時要使用新的 `runId`。已複製的鍵會變為 `EXISTS`
- 匯入中沒有測量的內容。理由的分類：技術上困難，或者不在這次確認的範圍內。專案如下：Fargate（超過 5 GiB）的任務角色是否也需要 `kms:Decrypt`（SSE-KMS 的源儲存貯體。理由：範圍外）。S3 Glacier Deep Archive 的 `Standard` 和 `Bulk`、`MapConcurrency=1` 的 5 個檔案的序列等待、SSE-KMS 的源儲存貯體的匯入，已於 2026-12-10 測量（「追加確認的結果」）。S3 Glacier Flexible Retrieval 的 `Bulk` 的還原之後的複製沒有測量（理由：時間）。2026-12-07 的確認中沒有測量的下面 4 項，已在 2026-12-08 測量（「變更後版本的實際環境確認」）。複製的內容與源不同時的 `INGEST_MISMATCH`（並行執行改寫複製目標 Access Point 的鍵的處理來重現）、1,000 個檔案的執行和 `MapConcurrency` 的更改、對匯入核准記錄執行 `tools/verify_approval_chain.py` 的驗證、`ApprovalSigning=false` 時的匯入
- LDAP 的 UNIX 使用者、OIDC、UNIX 樣式的審計中沒有測量的內容。理由的分類，是時間、範圍外、技術上困難中的某一個。帶繫結的 LDAP、LDAP 響應的延遲（理由：時間。測量是匿名、1 臺）。向 `MISCONFIGURED` 的轉變（32 分 25 秒和 6 小時的停止中沒有出現。比 6 小時更長的停止，理由：時間）。保留舊 uid 的層的名稱，以及執行 `vserver nfs credentials flush`（理由：時間。REST 的呼叫返回了 `404`）。LDAP 使用者的 Access Point 上的 ONTAP 審計（理由：時間）。S3 Access Grants 以 FSx for ONTAP 的 Access Point 為物件時的其他指定形式（理由：2 種形式被拒絕，因此沒有再嘗試）。LDAPS、STARTTLS、把 AD 的使用者作為 `UnixUser`、OIDC 的按組篩選與權杖過期之後的行為、SAML，已於 2026-12-10 測量（「追加確認的結果」）
- 在不覆蓋的確認與寫入之間，仍留有空窗。因為 FSx for ONTAP 的 S3 Access Points 不支援條件寫入（FSx for ONTAP User Guide 的「Access point compatibility」的 Limitations，2026-12-08 確認），所以在確認之後、寫入完成之前，如果建立了同名的檔案，就會被覆蓋。空窗在閾值（預設 5 GiB）以下的檔案中，是從確認到 `CopyObject` 完成為止。對於超過的檔案，是從 Fargate 任務的確認到分段複製完成為止。空窗的長度沒有測量。在恢復之前先建立磁碟區的快照，就可以從快照恢復被覆蓋之前的內容
- 刪除之前的確認的空窗：Access Point 的 `DeleteObject` 不支援條件刪除，所以在用 `HeadObject` 確認之後到刪除之前被改寫，也檢測不出來。這個空窗相當於 1 次 API 呼叫的往返
- 恢復和匯入不會恢復 NTFS 的 ACL 和所有者（「屬性的重新設定」）。匯入的檔案的 ACL，由繼承自存放位置的父目錄來決定（[對匯入的檔案應用權限與審計](#對匯入的檔案應用權限與審計)）
- 請不要把表格式資料的目錄指定為匯入的對象（沒有排除模式）。不能持續同步（「匯入的使用區分」）

## 測量記錄

本模式的執行，透過單元測試和 AWS 上的實際環境確認進行了驗證。實際環境的確認，從 2026-11-24 到 2026-12-10（UTC），在 ap-northeast-1 的 FSx for ONTAP（ONTAP 9.19.1P4D1。只有 2026-12-08 的確認沒有記錄版本。2026-12-09 的確認為 9.19.1P4D3）上進行。2026-12-09 的確認每個專案 3 次以上（寫明次數的除外），其他各專案均為 1 次。除非特別註明，檔案系統是第 1 代 `SINGLE_AZ_1`（128 MBps）。第 2 代的 `MULTI_AZ_2`（384 MBps）只使用了 1 次。加入 AD 的 SVM 也只有 1 次。作為對照，建立在與未加入 AD 的 SVM 相同的檔案系統（第 1 代）上（「在實際環境的執行中確認的行為」的 Active Directory 一項）。2026-12-09 的權限與審計的確認中，工作組的 CIFS 伺服器的 SVM 和加入 AD 的 SVM，建立在不同的檔案系統上（均為第 1 代 `SINGLE_AZ_1`）。LDAP、OIDC、UNIX 的審計、還原等待的確認，建立在另一個檔案系統上（第 1 代 `SINGLE_AZ_1`，1,024 GiB，128 MBps）。結論是：(1) 複製、核對、核准、刪除、恢復、匯入的流程走通了；(2) 沒有核准的刪除、複本核對的不一致、等待核准期間的改寫，都沒有刪除檔案；(3) 沒有測量的範圍，寫在「沒有確認的內容」和「限制與未確認事項」中。需要數值依據時，請展開下面的摺疊部分。

<details>
<summary>確認的清單、各步驟的結果、使用量、在實際環境中確認的行為、簽名、匯入、權限與審計、LDAP 與 OIDC 的確認結果（約 440 行）</summary>

### 確認的清單

在各專案的標題之下，寫明環境和條件，以及確認的內容。除非另有說明，環境與開頭的專案（對作為前提的 AWS 行為的確認）相同。

#### 對作為前提的 AWS 行為的確認（2026-11-24、2026-11-26）

條件：本模式所依賴的 AWS 行為，在實際環境中各確認了 1 次（記錄在概述中列出的比較資料裡，2026-11-24 和 2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root）

- 給 `CopyObject` 附加 `ChecksumAlgorithm=SHA256` 後，儲存貯體的 `ChecksumSHA256` 為 `FULL_OBJECT`，與檔案的 SHA-256 一致（最大 8 MiB）。
- 5.5 GiB 的分段上傳中，SHA-256 變為 `COMPOSITE`，CRC64NVME 為 `FULL_OBJECT` 且一致。
- 使用舊 ETag 的 `--copy-source-if-match` 返回 `PreconditionFailed`。
- Access Point 的 `DeleteObject` 不支援 `If-Match`。
- 在 Step Functions 的 SDK 整合中，可以把 Access Point 的別名傳給 `Bucket`

#### 單元測試與結構測試

條件：在本倉庫中確認

- 使用 moto 的單元測試，以及狀態機器和 IAM 的結構測試。
- 沒有連線 AWS。
- [部署與維運的前提條件](#部署與維運的前提條件)中的權限和設定，由測試進行檢查

#### 包含 5.5 GiB 的 7 個檔案的執行（2026-11-26）

條件：在包含 5.5 GiB 的 7 個檔案的執行中各確認 1 次（2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root，`selection=ATIME`，`GLACIER`，7 個檔案）

- 透過 ONTAP REST API，可以按 `accessed_time` 選擇，並獲取 uid、gid、mode、mtime、atime。根是磁碟區的根，路徑開頭不加斜槓。`unix_permissions` 以整數 `640` 返回
- Distributed Map 的 `ItemReader` 和 `ResultWriter` 正常執行
- Fargate 進行了 5.5 GiB 的分段複製（帶 `CopySourceIfMatch`），CRC64NVME 與台帳一致
- Lambda 用 69.8 秒計算了 5.3 GB（約 4.94 GiB）的雜湊（記憶體 2048 MB，使用 152 MB）
- 建立了第 2 份複本，並透過了核對
- 核准之後，已核准的 6 個檔案變為 `DELETED`
- 等待核准期間在 NFS 上改寫的檔案變為 `CHANGED`，沒有被刪除
- 拒絕核准後，什麼都沒有被刪除
- `Expedited` 的恢復（包含 5.5 GiB）透過了，恢復的 6 個檔案的 SHA-256 一致。7 個檔案中剩下的 1 個，已被改寫，既沒有被刪除也沒有被恢復
- 用 `reapply.sh` 把 uid、gid、mode、mtime 恢復為原來的值

#### 確認排除與核准的執行（2026-11-26）

條件：在確認排除與核准的執行中各確認 1 次（2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root，`GLACIER`，有第 2 份複本。dry run 使用 `selection=ATIME`，正式執行使用 `selection=MTIME` 和 ONTAP REST 的屬性獲取。64 B 至 1 MiB 的檔案，以及 51 GiB 的稀疏檔案）

這次執行確認了在包含 5.5 GiB 的 7 個檔案的執行中沒有確認的專案。

- 在 `maxFiles=50` 的選擇中，64 B 的 3 個檔案和 131,071 B 的 1 個檔案因最小大小被排除，131,073 B 的檔案被保留
- `*.vmdk` 檔案，以及作為保全而指定的字首的檔案，被排除在選擇之外
- 51 GiB 的稀疏檔案被記錄到台帳中，狀態為 `SKIPPED_TOO_LARGE`，沒有被複制
- 已使用的 `runId`，以及沒有 `requestedBy` 的正式執行的輸入，因輸入錯誤而停止
- 用與啟動者相同的 ARN 核准，結果為 `APPROVAL_REFUSED`，沒有刪除任何內容
- 在沒有核准的情況下直接呼叫 `delete` 函式，返回 `NOT_APPROVED`，沒有刪除
- 由不同的主體核准時，刪除了 3 個檔案，等待核准期間被改寫的 1 個檔案以 `CHANGED` 保留
- 恢復之後的核對中，3 個檔案變為 `RESTORE_VERIFIED`
- 警示可以釋出到用 KMS 加密的主題

#### 刪除函式的直接呼叫的確認（2026-11-26）

條件：在確認直接呼叫的檢查中各確認 1 次（2026-11-26，同一賬戶的同一個 Access Point，`selection=MTIME`，`GLACIER`，沒有 Fargate，8 個 256 KiB 的檔案，`MapConcurrency=1`）

- 核准之後立即停止執行，留下了 `APPROVED` 的條目。
- 對這些條目直接呼叫 `delete` 函式，使用其他執行的 `claim` 時為 `NOT_APPROVED`（`approval not current`），把已停止執行自身的 ARN 作為 `claim` 時也是 `NOT_APPROVED`（`claiming execution is not running`），兩種情況都沒有刪除。
- `reconcile` 把殘留的條目恢復為 `VERIFIED`。
- 在執行中的執行里正常刪除，所有已核准的條目都變為 `DELETED`。
- 核准之後和拒絕之後，任務權杖的參數都已被刪除。
- 權杖使用堆疊的 KMS 金鑰加密

#### 核准與恢復路徑的確認（2026-11-28）

條件：在確認核准與恢復路徑的檢查中各確認 1 次（2026-11-28，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root，`GLACIER`，有第 2 份複本，有 Fargate，`ApprovalTimeoutHours=1`，`ApprovalValidityHours=1`，`ApprovalAlarmHours=1`）

- 使用僅用於核准的臨時 IAM 角色核准後，3 個檔案（包含 5.5 GiB）變為 `DELETED`。
- 與啟動者相同主體的核准為 `APPROVAL_REFUSED`。
- 在 CloudTrail 中，`SendTaskSuccess`（管理事件）的 `userIdentity`，在被受理的核准中是核准用的角色，在被拒絕的核准中是啟動者。
- 全部 11 條 `DeleteObject`（`resources.type` 為 `AWS::S3::AccessPoint` 的資料事件跟蹤）均來自 `delete` 函式的角色，`resources` 中包含 `AWS::FSx::Volume`、`AWS::S3::AccessPoint` 和 `AWS::S3::Object`。
- 恢復 5.5 GiB 的檔案時，複製和恢復之後的核對在 Fargate 任務中執行，結果為 `RESTORE_VERIFIED`（SHA-256 與事先在 NFS 上記錄的值一致）。
- 用執行中的執行的 `claim` 重試刪除，已經不存在的檔案變為 `DELETED`（`already gone on retry`）。
- 用 `"resume": true` 啟動以 `COMPLETED_WITH_ERRORS` 結束的執行後，`reconcile` 把已不存在的 1 個條目設為 `DELETED`，仍然存在的 1 個條目設為 `VERIFIED`，該條目在核准之後被刪除。
- 核准超過 1 小時的 `APPROVED` 條目，即使使用執行中的執行的 `claim`，也是 `NOT_APPROVED`（`approval not current`），把核准時間設為剛剛之前的對照則為 `DELETED`。
- 核准等待持續約 69 分鐘後，`ApprovalPendingAlarm` 變為 `ALARM`，通知已送達。
- 在已刪除的路徑上透過 NFS 放置另一個檔案後再恢復，結果為 `EXISTS`，NFS 檔案的 SHA-256 沒有變化。
- 把封存用儲存貯體中的複本替換為內容不同的版本後再恢復，結果為 `RESTORE_MISMATCH`，`RestoreMismatchAlarm` 變為 `ALARM`。
- 把原來的版本重新設為最新版本後，用 `"retryMismatched": true` 恢復，結果為 `RESTORE_VERIFIED`。
- 用 `touch -d` 把 atime 設為 2020 年之後，12 秒後和約 5 分鐘後的 `selection=ATIME` dry run，都選中了 2 個檔案

#### 核准簽名的確認（2026-11-29）

條件：在確認核准簽名的檢查中各確認 1 次（2026-11-29，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root，`selection=MTIME`，`GLACIER`，沒有第 2 份複本，沒有 Fargate，256 KiB 的檔案，`ApprovalSigning=true`）

- 確認了已簽名的核准記錄的建立、刪除之前的驗證、審計工具的執行，以及與 CloudTrail 的核對。結果見「[核准簽名的確認結果](#核准簽名的確認結果)」

#### 追加的確認（2026-11-29〜2026-11-30 UTC）

條件：在追加的確認中各確認 1 次（2026-11-29〜2026-11-30 UTC，除另有說明外為 ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root，`GLACIER`，`ApprovalSigning=true`，`ApprovalTimeoutHours=1`，除另有說明外 `MapConcurrency=1`）

- 確認了等待核准以 `States.Timeout` 結束，以及 `watchdog` 函式會刪除殘留的任務權杖
- 測量了 `Standard` 和 `Bulk` 的恢復等待時間
- 以 `MapConcurrency` 為 1 和 10，測量了 256 KiB 的 1,000 個檔案的執行
- 確認了可以從磁碟區的快照讀取已刪除的檔案，以及刪除之後歸還的容量
- 在 `touch -a` 約 10 秒之後執行 10 次 `selection=ATIME` 的 dry run，確認是否被選中
- 對已簽名的記錄和台帳鏈的頭部，進行替換、恢復和刪除，確認了檢測的結果
- 在第 2 代 Multi-AZ、非 root 的 UNIX 使用者、使用本地 Windows 使用者的 NTFS 樣式的磁碟區上，確認了封存、刪除和恢復的結果
- 把 51 GiB 的檔案從 Access Point 複製到儲存貯體
- 結果見下面各節和「[核准簽名的確認結果](#核准簽名的確認結果)」

#### 變更設定的確認（2026-12-06 UTC）

條件：各確認 1 次（2026-12-06 UTC。環境與開頭的專案相同，檔案系統為 128 MBps，除另有說明外 `ApprovalSigning=true`）

- 在沒有給 Access Point 附加策略的狀態下，只靠同一賬戶中堆疊的 IAM 角色，就從核准一直到刪除都透過了（256 KiB 的 2 個檔案，`DEEP_ARCHIVE`）
- 以 `Standard`、`MapConcurrency` 4 恢復了存放在 S3 Glacier Deep Archive 的 256 KiB 的 2 個檔案。兩者均為 `RESTORE_VERIFIED`（經 NFS 讀取的 SHA-256 與台帳一致），所有者 0:1，模式 644，結果 `COMPLETED`
- 對 2 GiB 的 4 個檔案做 dry run（`GLACIER`），分別用 `MapConcurrency` 4 和 1，並測量了對同一個磁碟區的 NFSv3 探針的延遲
- 確認了可以從 SnapMirror 的目標端（同一 SVM 內，`MirrorAllSnapshots`）恢復，以及已刪除的檔案在目標端保留多久
- 在加入 Active Directory 的 SVM（AWS Managed Microsoft AD，NTFS 樣式的磁碟區）上，確認了從封存到恢復可以走通，以及域控制器不可達時的錯誤
- 用 `allowOversize: true`，對 51 GiB 的檔案的選擇、雜湊計算、複製和核准之後的刪除都透過了
- 用 Cost Explorer 讀取了 2026-11-30 UTC 兩次 1,000 個檔案的執行的賬單
- 結果見下面各節

#### 匯入處理的確認（2026-12-07 UTC）

條件：各確認 1 次（2026-12-07 UTC。環境與開頭的專案相同，檔案系統為 128 MBps，為這次確認新建的 UNIX 樣式的磁碟區，`ApprovalSigning=true`，`RestorePollMinutes=1`）

- 無需核准和需要核准兩種方式，匯入了 S3 Standard 的 64 B 與 1 MiB 的物件
- 核准被拒絕、由啟動者本人核准、核准逾時，在任何一種情況下都沒有複製任何內容
- 以 `Expedited` 匯入了 S3 Glacier Flexible Retrieval 的 256 KiB 物件
- Access Point 上已有相同鍵時，結果為 `EXISTS`，沒有被覆蓋
- 匯入了帶有 POSIX 中繼資料的物件，並在 NFS 上執行了 `reapply.sh`
- 匯入了以分段 SHA-256（不能用作整體值）存放的 10 MiB
- 匯入了超過 50 GiB（約 50.8 GiB）的物件，以及經 Fargate 處理的超過 5 GiB（約 5.08 GiB）的物件
- 結果見「[匯入的確認結果](#匯入的確認結果)」

#### 變更後版本的實際環境確認（2026-12-08 UTC）

條件：各確認 1 次（2026-12-08 UTC，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（128 MBps），UNIX 樣式的磁碟區，Access Point 的使用者為 UNIX root。這次確認沒有記錄 ONTAP 的版本。啟動者的角色和核准者的角色分開，在不同的會話中承擔角色使用，`RequireSeparateApprover=true`，`ApprovalSigning=true`，`ApprovalValidityHours=24`。部署的版本，是修復後述缺陷之前的程式碼）

- 在封存方向確認了從核准到刪除的完整執行、`NOT_VERIFIED`、`MANIFEST_CHANGED` 和帶簽名的 `resume`
- 在恢復方向確認了 `EXISTS` 和 `FAILED`，以及對 `RestorePollMinutes=1` 的拒絕
- 在匯入方向確認了匯入的簽名失敗、無簽名、核准過期（透過改寫核准時刻來重現）、1,000 個檔案和 `INGEST_MISMATCH`
- 對整條鏈以及並行的核准執行了審計工具
- 確認了 ATIME 的更新及其在 ONTAP 檔案列表中出現之前的延遲、`chown` 和 `chmod` 之後的 ETag、啟用版本控制的儲存貯體中舊版本的類別
- 在匯入中，用 `MapConcurrency` 1 和 4，測量了 S3 Glacier Flexible Retrieval 的 `Standard` 還原完成之前的時間。各 5 個檔案，`ApprovalValidityHours=24`。兩次執行都在驗證中途切換過 `ApprovalSigning`，所以還原之後的複製，全部檔案都被簽名確認拒絕
- 結果見「[變更後版本的確認結果](#變更後版本的確認結果)」

#### 對匯入的檔案的權限與審計的確認（2026-12-09 UTC）

條件：ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），NTFS 樣式的磁碟區，Access Point 的使用者為 WINDOWS。工作組的 CIFS 伺服器的 SVM 和加入 AD 的 SVM，是不同的檔案系統。Windows 客戶端為 Windows Server 2022（t3.large）。每個專案 3 次以上（寫了次數的除外）

- 用 Windows 和 ONTAP REST，讀取了透過 `CopyObject`（對照為 `PutObject`）匯入的檔案的所有者和 ACL
- 事先在父目錄上設定 ACL 後進行匯入，讀取了新檔案和目錄的 ACL。也匯入了沒有把 Access Point 的使用者放入父目錄 ACL 的對照
- 在同一次執行中，確認了被允許的使用者和未被允許的使用者能否透過 SMB 打開同一個檔案
- 啟用 ONTAP 的審計，在設定了 SACL 的父目錄和沒有設定的父目錄（對照）之下，讀取了 S3 路徑和 SMB 路徑的記錄
- 從投遞目標的 S3 讀取了 CloudTrail 的資料事件
- 匯入了帶有 POSIX 中繼資料的物件
- 在工作組中，用 5 個檔案把匯入的狀態機器完整執行了 1 次。在加入 AD 的環境中，制造了 1 次域控制器的不可達
- 結果在「[權限與審計的確認結果](#權限與審計的確認結果)」中

### 環境與各步驟的結果

環境為 ap-northeast-1、FSx for ONTAP 第 1 代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX 安全樣式的磁碟區，Access Point 的檔案系統使用者為 UNIX root。執行日期為 2026-11-26（時間為日本標準時間），每個步驟只執行了 1 次。組態為 `selection=ATIME`、`GLACIER`、有第 2 份複本，Fargate 為 arm64 的 2 vCPU 和 8 GiB。資料為 6 個小檔案（3 個 64 B、3 個 8 MiB，所有者 1234:5678，模式 640，mtime 和 atime 為 2020-01-02）和 1 個 5,905,580,032 B 的檔案。

| 步驟 | 結果 | 耗時 |
|---|---|---|
| 1. 部署 | 成功 | |
| 2. dry run（`dryRun=true`） | 成功。7 個檔案全部 `VERIFIED`（SHA-256 一致 6 個，CRC64NVME 一致 1 個），第 2 份複本也是 `VERIFIED`。刪除 0 位元組，NFS 上 7 個檔案全部保留 | 244 秒（含等待核准約 70 秒） |
| 3. 等待核准期間的改寫 | 在 NFS 上把 1 個檔案以相同大小覆蓋寫入 4 KiB（mtime 更新）。核准後變為 `CHANGED`（ETag 或大小不一致），沒有被刪除 | |
| 4. 正式執行（`dryRun=false`）與核准 | 6 個檔案為 `DELETED`，1 個為 `CHANGED`。`bytesDeleted` 為 5,922,357,440。NFS 上 6 個檔案消失，只剩被改寫的 1 個 | 310 秒（到發出核准請求 172 秒，從核准到完成約 6 秒） |
| 5. 恢復（`tier=Expedited`，`days=1`） | 6 個檔案為 `RESTORED`（含 5.5 GiB）。6 個檔案的 SHA-256 都與步驟 1 之前在 NFS 上記錄的值一致。`CHANGED` 的 1 個檔案不在物件內 | 287 秒（5 個小檔案約 2.5 分鐘，5.5 GiB 的 Fargate 複製用時 2 分 38 秒） |
| 6. 拒絕核准（`send-task-failure`） | 執行以 `REJECTED_OR_TIMED_OUT` 結束，3 個檔案仍為 `VERIFIED`。`deletedBy` 為空，NFS 上 3 個檔案都保留 | 16 秒 |
| 追加：在 Lambda 中對 5.3 GB（約 4.94 GiB）計算雜湊 | `VERIFIED`（SHA-256 與 NFS 的值一致），第 2 份複本也是 `VERIFIED` | `record` 函式 69.8 秒（組態記憶體 2048 MB，使用 152 MB） |
| 追加：重複提交還原請求 | 第 2 次返回 HTTP 409 `RestoreAlreadyInProgress`。Step Functions 的 SDK 整合以 `S3.S3Exception` 返回 | |

撤除時刪除了全部資源，並透過讀回進行了確認。

### 使用量（1 次執行。不是賬單金額）

| 執行 | 檔案數 | 耗時 | 狀態轉換（父 + 子 Map 執行） | Fargate 任務 |
|---|---|---|---|---|
| dry run | 7 | 244 秒 | 12 + 107 = 119 | 2 次（雜湊與複製 96 秒，第 2 份複本 35 秒） |
| 正式執行 | 7 | 310 秒 | 13 + 114 = 127 | 2 次（94 秒，35 秒） |
| 恢復 | 6 | 287 秒 | 4 + 103 = 107 | 1 次（156 秒） |
| 拒絕 | 3 | 16 秒 | 10 + 45 = 55 | 0 次 |

- Lambda 執行時間合計（CloudWatch。含失敗的呼叫，不含 4.94 GiB 的執行）：`select` 13 次 5.9 秒，`ontap_rest` 11 次 13.4 秒（失敗 2 次），`record` 17 次 11.7 秒，`ledger` 34 次 9.1 秒，`approval` 6 次 4.3 秒，`delete` 7 次 5.6 秒，`summarize` 5 次 5.1 秒，`restore` 26 次 9.2 秒
- Fargate 共 5 個任務，合計約 416 秒（2 vCPU、8 GiB、arm64）。DynamoDB（按需）讀取 68.5 RCU、寫入 74 WCU（全部執行合計）。本表中恢復的 Fargate 秒數（156 秒）與步驟表中 5.5 GiB 複製的用時（2 分 38 秒）相差 2 秒。各值的取得方式沒有記錄，因此無法確定哪個正確
- 只在下面 1,000 個檔案的 2 次執行中測量了 S3 請求數。其他執行沒有測量（沒有啟用請求指標）
確認排除與核准的執行（2026-11-26，小檔案，有第 2 份複本，`MapConcurrency=2`）的狀態轉換如下。各為 1 次的值，會隨檔案大小和路徑而變化。

| 執行 | 對象的檔案 | 耗時 | 狀態轉換（父 + 子 Map 執行） | 每個檔案 |
|---|---|---|---|---|
| dry run | 4 | 66 秒（含等待核准約 20 秒） | 12 + 60 = 72 | 18 |
| 正式執行（刪除 3 個，1 個為 `CHANGED`） | 4 | 45 秒（含等待核准） | 14 + 64 = 78 | 19.5 |
| 恢復（Expedited，帶核對，1 個為 `EXISTS`） | 4 | 192 秒 | 4 + 52 = 56 | 14 |

256 KiB 的 1,000 個檔案，包含核准的正式執行（2026-11-29〜2026-11-30 UTC，`selection=MTIME`，`GLACIER`）。每種設定各 1 次。

| `MapConcurrency` | 從開始到核准請求 | 整體耗時 |
|---|---|---|
| 1 | 36 分 | 69 分 10 秒 |
| 10 | 3 分 37 秒 | 7 分 7 秒 |

每次執行，Lambda 的呼叫次數是 `record`、`ledger`、`delete` 各 1,000 次。Access Point 的 CloudTrail 資料事件為：`GetObject` 2,000，`HeadObject` 3,000（`MapConcurrency` 10 的執行為 2,997。統計時有尚未送達的日誌檔案），`DeleteObject` 1,000，`CopyObject` 1,000（作為複製源），`ListObjects` 2。封存用儲存貯體的請求指標為：PUT 約 1,012，HEAD 1,010〜1,142，GET 1,007。賬單金額見「費用估算」。`MapConcurrency` 10 的測量使用的是 256 KiB 的檔案。用較高並行度讀取大檔案的結果，見「Performance Considerations」。

### 在實際環境的執行中確認的行為

這是本模式的設計所依據的行為。
- 在 `selection=ATIME` 時，本模式自身的讀取會更新 `accessed_time`（dry run 之後在 NFS 上讀取的 atime，變成了執行時刻。2026-11-26，1 次）。用 `dryRun=true` 執行一次後，雜湊計算的讀取會使檔案的 atime 變成執行時刻，用相同的輸入執行 `dryRun=false`，可能不會被選中。結果為 0 個而結束的是 2026-11-26 的 2 次（dry run 之後立即用相同輸入執行的正式執行，以及用 `touch -d` 恢復 atime 約 10 秒後的執行）。在另一次 7 個檔案的執行中，dry run 之後沒有恢復 atime 的記錄，緊接著的正式執行選中了 7 個檔案。原因沒有查明。在 dry run 之後立即用相同的候選執行正式執行時，請使用 `selection=MTIME`（`LastModified` 不會因讀取而改變）。在 `touch -a` 約 10 秒之後執行 `selection=ATIME` 的 dry run 的確認，10 次中有 10 次選中了 2 個檔案（結果為 0 個的 2 次，兩次都沒有重現）。dry run 的複製也會讀取檔案，所以 atime 會變成讀取的時刻。2026-12-08 的測量中，3 次中有 3 次重現了 dry run 之後的重新選擇為 0 個的條件（「處理流程」的 `selection=ATIME` 的說明）。上面 2026-11-26 的 0 箇中，dry run 之後立即的正式執行是相同的條件，但在 7 個檔案的執行中，相同條件的正式執行選中了 7 個，這個差異沒有得到解釋
- 關於 ETag，官方的記述和本環境的測量如下。官方頁面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 查閱）寫明 "The ETag reflects changes only to the contents of an object, not its metadata"。在本環境的 1 次測量中，大小相同、mtime 相同而內容不同的 3 個檔案，返回了相同的 ETag。因此，本模式把大小和 mtime 都不變的內容變更，視為無法透過刪除之前的 ETag 和大小的確認發現的情況。等待核准期間，大小相同而 mtime 更新的改寫被檢測到了（包含 5.5 GiB 的 7 個檔案的執行的步驟 3，確認排除與核准的執行的正式執行）
- 透過 Access Point 刪除最後一個檔案後，變空的父目錄也會消失（在確認排除與核准的執行中確認）。恢復的 `CopyObject` 會重新建立父目錄
- 恢復的檔案，所有者為 0:1，模式為 644，修改時間為恢復的時刻。在透過 NFS 掛載了該磁碟區的主機上，以 root 身份執行生成的 `reapply.sh`，就恢復為原來的 uid、gid、mode、mtime（1234:5678、640、2020-01-02 03:04:05），內容的 SHA-256 沒有變化
- 恢復的狀態機器，對以 `CHANGED` 保留的檔案，只要封存用儲存貯體中有複本，也會選為對象。Access Point 中已有相同鍵時，以 `EXISTS` 保留，不覆蓋（在確認排除與核准的執行的恢復中確認了 1 個）
- 恢復的 5.5 GiB 檔案，`Expedited` 的請求被受理，完成也在約 4 分鐘以內
- 沒有被核准的執行，在 `ApprovalTimeoutHours=1` 時，等待核准在 1 小時 0 分 11 秒之後以 `States.Timeout` 結束，進入拒絕的 `summarize`，以 `SUCCEEDED` 結束。條目保持 `VERIFIED`，檔案保留在磁碟區上，任務權杖的參數由 `summarize` 刪除
- 在等待核准期間停止的執行，留下了任務權杖。`watchdog` 函式在儲存後 2 小時 14 分鐘（核准逾時的 1 小時加上 1 小時，排程為每 15 分鐘）後把它刪除了。透過 CloudTrail 的 `DeleteParameter` 事件（由 `watchdog` 函式的角色執行）確認
- 刪除之前先建立磁碟區的快照，已刪除的檔案，在 NFS 上可以透過 `.snapshot/<name>/<path>` 讀取，在 Access Point 上可以透過鍵 `.snapshot/<name>/<path>` 讀取。在 NFS 上用 `cp -p` 恢復，所有者、模式和 mtime 得以保留。透過 Access Point 用 `.snapshot/...` 的鍵執行 `CopyObject` 恢復，所有者是 Access Point 的使用者（0:1、644），mtime 是複製的時刻。SHA-256 兩者都一致。
- 如果沒有在寫入檔案之後建立的快照，刪除 1 GiB 的檔案後，容量在 10 秒之內恢復。有這個快照時，快照的使用量為 1,253 MiB，超過了快照預留的 1,024 MiB，約 229 MiB 佔用了磁碟區的使用量。這與殘留了約 240 MiB 的使用量相符
- Access Point 的檔案系統使用者是非 root 的 UNIX 使用者（`pcuser`、uid 65534）時，該使用者所擁有的目錄中的檔案被刪除了。在 root 所有的 755 目錄中，複製成功，但 `DeleteObject` 為 `AccessDenied`，條目停留在 `DELETING`，執行以 `SUCCEEDED` 結束，`summarize` 的結果為 `COMPLETED_WITH_ERRORS`，檔案保留了下來
- 在第 2 代 Multi-AZ（`MULTI_AZ_2`，1 個 HA 對，384 MBps，ONTAP 9.19.1P4D1）上，3 個檔案的封存、核准、刪除和 `Expedited` 的恢復都透過了，變為 `RESTORE_VERIFIED`。在 NTFS 樣式的磁碟區（使用未加入 Active Directory 的工作組 CIFS 伺服器的本地 Windows 使用者的 Access Point）上，3 個檔案的封存、刪除和 `Expedited` 的恢復都透過了，SHA-256 與原檔案一致。
- 用 `aws s3 cp` 把 51 GiB（54,760,833,024 B）的檔案，從 Access Point 複製到通用儲存貯體（8 MiB 的 `UploadPartCopy` 共 6,528 個分段的分段複製）。用了 3 分 9 秒，經過客戶端網路卡的只有 25 MB，複製的 SHA-256 一致。這不是經過本模式的確認。如果沒有 `allowOversize`，本模式會排除超過 50 GiB 的檔案
- 即使 Access Point 沒有策略（`NoSuchAccessPointPolicy`），在同一賬戶中，只靠堆疊的 IAM 角色，核准、選擇、複製、`HeadObject` 和刪除都透過了（256 KiB 的 2 個檔案，`DEEP_ARCHIVE`，2026-12-06 UTC，1 次）。因此，`tools/render_access_point_policy.py` 生成的策略，在同一賬戶之內並不是必需的，而是用於收窄權限的追加限制
- SnapMirror 的目標端（同一 SVM 內，策略 `MirrorAllSnapshots`，DP 磁碟區）。本模式刪除 3 個檔案之後，在下一次更新之前，這 3 個檔案仍保留在目標端。在 NFS 上用 `cp -p` 恢復，所有者、模式和 mtime 得以保留，SHA-256 一致。更新 1 次之後，已刪除的檔案不在目標端的活動檔案系統中。在上一個 SnapMirror 快照中有，在新的快照中沒有。觀測到的就是這 2 點（1 次）。更新 2 次以上之後的狀態，以及在保留策略下的行為，沒有測量。要讓已刪除的檔案繼續保留在目標端，我們認為需要有保留包含該檔案的快照的機制（例如在源端保留的快照）（未確認）
- 在加入 Active Directory 的 SVM（AWS Managed Microsoft AD，`FileSystemAdministratorsGroup` 為 "Domain Admins"，有中間 OU，NTFS 樣式的磁碟區，Access Point 的使用者是域使用者）上，3 個檔案的封存、核准、刪除和 `Expedited` 的恢復都透過了，變為 `RESTORE_VERIFIED`，SHA-256 一致。撤銷目錄控制器的安全組的所有入站規則，使其無法到達域控制器後，大約 3〜5 分鐘內操作仍能透過，之後對該 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 不會是 `AccessDenied`，而是以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失敗，`HeadBucket` 則交替返回成功和 `409 Conflict`。同一檔案系統中未加入 AD 的 SVM 的 Access Point 持續正常執行（對照）。恢復規則之後，在 5 分鐘之內恢復。在 1 個會話中觀測到 2 次（ONTAP 9.19.1P4D1）
- 用 `allowOversize: true` 讓 51 GiB（54,760,833,024 B）的檔案透過了本模式（Fargate arm64，2 vCPU，8 GiB，`GLACIER`）。選擇、雜湊計算和複製由 Fargate 完成，從開始到核准請求用了 13 分鐘。台帳的 SHA-256 與在 NFS 上計算的值一致，封存用儲存貯體的物件長度相同並帶有 CRC64NVME，核准之後變為 `DELETED`（1 次）。用 `Standard`（`GLACIER`）恢復這個檔案，從請求到恢復完成約 3 小時 5 分鐘（1 次）


#### LDAP 的 UNIX 使用者、UNIX 磁碟區的審計、還原等待、OIDC 的確認（2026-12-09 UTC）

條件：ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），UNIX 樣式的磁碟區（Access Point 的預設使用者是 root）和 NTFS 樣式的磁碟區（工作組的 CIFS 伺服器）。客戶端是 Amazon Linux 2023（t3.large）。LDAP 伺服器是 Ubuntu 24.04 的 t3.small，OpenLDAP 2.6.10，明文，匿名。各專案的次數，寫在結果的表中

- 確認了以 LDAP 的 UNIX 使用者作為 `UnixUser` 的 Access Point 的建立、所有者、模式、LDAP 伺服器的停止、`uidNumber` 的更改
- 在 UNIX 樣式的磁碟區上設定 NFSv4 的審計 ACE，讀取了 S3 和 NFS 的操作的 ONTAP 審計的記錄
- 用 `ApprovalValidityHours` 為 1 和 24 的堆疊，各用 5 個檔案，確認了等待 S3 Glacier Flexible Retrieval 的 `Standard` 還原的匯入
- 向 NTFS 樣式的磁碟區匯入了 1,000 個
- 用以 Amazon Cognito 為 IdP 的 OIDC 的身份，確認了角色的擔任、Access Point 的策略、CloudTrail、檔案一側的記錄。嘗試了 S3 Access Grants
- 結果在「[LDAP、OIDC、UNIX 的審計、還原等待的確認結果](#ldapoidcunix-的審計還原等待的確認結果)」中

#### 追加的確認（2026-12-09〜2026-12-10 UTC）

條件：ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps）。各專案的次數，在「[追加確認的結果](#追加確認的結果)」和各小節中。加入 AD 的 SVM 建立在相同組態的另一個檔案系統上。

- 以各 5 個檔案，確認了等待 S3 Glacier Deep Archive 的 `Standard` 和 `Bulk`，以及 S3 Glacier Flexible Retrieval 的 `Standard`（序列，`MapConcurrency=1`）還原的匯入
- 在更改角色的權限的同時，確認了來自 SSE-KMS 的源儲存貯體的匯入
- 確認了 LDAP 的 `uidNumber` 的更改與 ONTAP 的 `unix-user` 快取、LDAPS 和 STARTTLS、OIDC 的按組篩選、權杖的過期，以及 SAML 2.0
- 在加入 AD 的 SVM 上，確認了匯入的檔案的所有者和 ACL、把 AD 的名稱用於 UNIX 的 Access Point、Kerberos NFS，以及關閉繼承的父目錄下的 1,000 個檔案
- 對匯入的 10 個情況（沒有核准、核准、拒絕、與啟動者相同的主體核准、逾時、`Expedited`、已有的鍵、POSIX 中繼資料、超過 50 GiB、Fargate）各重新測量了 3 次

### 沒有確認的內容

- 收到 S3 的 HTTP 503 `SlowDown` 時的重試（在實際環境中沒有發生）。S3 的服務模型中沒有 `SlowDown` 的錯誤型別，在實際環境中看到的、模型中沒有的 2 個錯誤（409 的還原重複提交和 412 的前提條件不一致），都以 `S3.S3Exception` 返回。因此，S3 SDK 整合的任務，除了 `S3.SlowDownException` 之外，也會重試 `S3.S3Exception`（412 也會重試最多 3 次，之後檔案變為 `CHANGED`）。理由的分類：技術上困難（無法有意觸發）
- `kms:Verify` 的節流。理由的分類：技術上困難（需要超過 KMS 配額的請求速率）
- 本模式自身對 SMB 的使用。理由的分類：範圍外（本模式不使用 SMB）。為確認匯入的檔案的 ACL，從 Windows 透過 SMB 打開的確認，已於 2026-12-09 進行（「權限與審計的確認結果」）
- SNS 和 Parameter Store 之外的核准路徑。理由的分類：範圍外（本模式沒有實現）
- 把工作組的本地組用於 ACL 的組態、EVTX 格式的審計日誌、用 ONTAP 的 CLI（`vserver security file-directory ntfs sacl`）設定 SACL 的方法。理由的分類：範圍外（2026-12-09 的 NTFS 的確認限定為本地使用者、XML 格式、REST 與 SMB）
- LDAP 使用者的 Access Point 上的 ONTAP 審計。理由的分類：時間（UNIX 樣式的審計，是在 root 和本地 UNIX 使用者的 Access Point 上測量的）
- 透過 NFS 執行 `reapply.sh` 時 NTFS 磁碟區的行為。理由的分類：範圍外（寫入的路徑是 NFS 的 root，對 NTFS 的所有者的影響是另一個問題）
- `RequireSeparateApprover=true` 的匯入中的 NTFS 確認、超過 5 GiB 的檔案和 Fargate 路徑的 NTFS 確認、1 MiB 以上的物件的匯入的 NTFS 確認。理由的分類：時間（省略了啟動者和核准者的角色的建立。加入 AD 的確認的物件為 21 位元組）
- 其他的 SAML 和 OIDC 專案：IdP 中繼資料中證書的更新、SAML 的加密、OIDC 中使權杖失效之後的已擔任工作階段（`GlobalSignOut`），以及區分 IAM OIDC 的 `aud` 的設計。理由的分類：範圍外。SAML 的 `SubjectConfirmationData` 的 `NotOnOrAfter`（1 分鐘）和 `Conditions`（5 分鐘）哪一個有效。理由的分類：時間
- LDAP 的 TLS：證書的到期（理由的分類：技術上困難。OpenSSL 3.0 的 `x509 -req` 無法建立過去到期日的證書）、多臺 LDAP 伺服器，以及 LDAPS 步驟的規格（理由的分類：時間）
- 加入 AD 的 SVM 上的匯入：1 MiB 以上的物件，以及之後從關閉繼承的父目錄中移除 `Everyone`（理由的分類：範圍外）。等待 Kerberos 票證過期、NFSv4 的 Kerberos 審計事件（沒有出現，但沒有確認審計的事件型別是否被收窄），以及分離 `sec=sys` 掛載失敗的原因（理由的分類：時間）
- 等待還原的匯入：每個檔案的還原用了幾分鐘、`Bulk` 的分鐘級完成時間（理由的分類：時間。輪詢記錄有缺口）、S3 Glacier Flexible Retrieval 的 `Bulk` 的還原之後的複製（理由的分類：時間）、SSE-KMS 的源的 Fargate 任務角色的權限，以及超過 5 GiB 時多個 Fargate 任務並行的上限（理由的分類：範圍外）

### 匯入的確認結果

環境為 2026-12-07（UTC），ap-northeast-1，第 1 代 `SINGLE_AZ_1`（128 MBps），ONTAP 9.19.1P4D1，為這次確認新建的 UNIX 樣式的磁碟區（Access Point 的使用者為 UNIX root），`ApprovalSigning=true`，`ApprovalTimeoutHours=1`，`RestorePollMinutes=1`，`MapConcurrency=1`。Fargate 為 arm64 的 2 vCPU 和 8 GiB。每個用例只執行了 1 次。耗時取自 Step Functions 執行歷史的時間。

| 用例 | 結果 | 耗時 |
|---|---|---|
| `requireApproval: false`，S3 Standard 的 64 B 和 1 MiB | 2 個都是 `INGEST_VERIFIED`。期望值是源的 CRC64NVME。在 NFS 上讀取的 SHA-256 與原檔案一致 | 整個執行 9.3 秒（每個檔案 1.9 秒和 2.4 秒） |
| 同樣 2 個檔案，省略 `requireApproval`（預設 `true`） | 等待核准期間，Access Point 的存放位置為 0 個，台帳為 `INGEST_LISTED`。啟動 27 秒後核准，2 個都是 `INGEST_VERIFIED` | 整個執行 38.1 秒（核准的記錄 2.2 秒，複製與核對 7.4 秒） |
| 拒絕核准（`send-task-failure`） | `REJECTED_OR_TIMED_OUT`。Access Point 為 0 個，台帳保持 `INGEST_LISTED` | 從拒絕到結束 0.7 秒 |
| 與作為啟動者申報的主體相同的主體的核准 | `APPROVAL_REFUSED`。Access Point 為 0 個，台帳保持 `INGEST_LISTED` | 從核准到結束 1.7 秒 |
| 核准逾時（`ApprovalTimeoutHours=1`） | 等待核准以 `States.Timeout` 在請求之後 1 小時 0 分 0 秒結束，為 `REJECTED_OR_TIMED_OUT`。Access Point 為 0 個，台帳保持 `INGEST_LISTED`。任務權杖的參數已經消失 | 從逾時到結束 1.6 秒（整個執行 3,602.5 秒） |
| S3 Glacier Flexible Retrieval 的 256 KiB，`tier: Expedited` | `Expedited` 被受理，不需要切換到 `Standard`。還原請求在執行 0.8 秒之後。以 1 分鐘為間隔的第 1 次確認（61 秒後）未完成，第 2 次（122 秒後）完成，為 `INGEST_VERIFIED` | 整個執行 128.2 秒 |
| Access Point 上已有相同的鍵（Access Point 為 64 B，源為 128 B） | `EXISTS`。Access Point 的檔案保持 64 B。結果為 `COMPLETED` | 整個執行 5.0 秒 |
| 帶 POSIX 中繼資料（`file-owner` 1234，`file-group` 5678，`file-permissions` 0100640，`file-mtime` 2020-01-02 03:04:05 UTC） | `INGEST_VERIFIED` 和 `reapply.sh`。在 NFS 上剛複製之後為 0:1，模式 644。以 root 執行 `reapply.sh` 之後為 1234:5678，模式 640，修改時間 2020-01-02 03:04:05 UTC。SHA-256 沒有變化 | 整個執行 5.9 秒 |
| 以分段 SHA-256 存放的 10 MiB（不能用作整體值） | 複製之前，`ingest` 函式讀取源物件，計算 SHA-256 和 CRC64NVME（0.6 秒）。`INGEST_VERIFIED`。NFS 的 SHA-256 與原檔案一致 | 整個執行 6.3 秒 |
| 54,525,952,000 B（約 50.8 GiB，S3 Standard） | `RESTORED_IN_BUCKET`。Access Point 為 0 個。結果中保留 `s3Uri`，`outcome` 為 `COMPLETED_WITH_ERRORS` | 整個執行 5.1 秒 |
| 5,452,595,200 B（約 5.08 GiB，S3 Standard，Fargate） | 複製和讀回都由 Fargate 完成。`INGEST_VERIFIED`。NFS 的 SHA-256 與原檔案一致。所有者 0:1，模式 644 | 整個執行 257.8 秒（複製的任務 150 秒，讀回的任務 102 秒） |

在這次確認中，透過 `PutObject` 放入 S3 的新物件，即使沒有指定檢查總和，也帶有 CRC64NVME（`HeadObject` 的 `ChecksumType` 為 `FULL_OBJECT`）。因此，在複製之前讀取源物件進行計算的路徑，只有分段 SHA-256 的 1 個檔案執行了。

### 核准簽名的確認結果

環境：ap-northeast-1，2026-11-29（日本時間為 11-30），1 個 `ApprovalSigning=true` 的堆疊，每次執行 2 個或 3 個 256 KiB 的檔案，封存的儲存類別為 S3 Glacier Flexible Retrieval，NFS 磁碟區上的 FSx for ONTAP S3 Access Points。在確認拒絕的用例中，在已核准的執行仍在執行期間，直接呼叫了 `delete` 函式。

| 確認的內容 | 結果 |
|---|---|
| 通常的執行 | 寫入了已簽名的記錄。對其 `payloadSha256` 執行 `aws kms verify --message-type DIGEST`，返回 `SignatureValid: true`，對全 0 的摘要則返回 `KMSInvalidSignatureException` |
| 核准之後改寫台帳的 `approvedBy` 時 | `NOT_APPROVED`（`approval signature invalid`）。檔案保留在磁碟區上 |
| 在已簽名的記錄中，把 1 個條目的 size 增加 1 時 | 同樣被拒絕。檔案保留 |
| 刪除已簽名的記錄時 | 同樣被拒絕。恢復記錄之後，同一個檔案被刪除了 |
| 審計工具（`--key-id` 和 `--offline-public-key` 兩種） | 6 個記錄的鏈為 `OK`。改寫中間的記錄時，輸出 `BREAK`（`payloadSha256 does not match the payload`），並以退出程式碼 1 結束。前後的記錄為 `OK` |
| CloudTrail | 6 條 `SendTaskSuccess` 事件全部來自核准者，與 `approvedBy` 一致。`approval` 函式的角色產生的 6 條 `kms:Sign` 事件，與 6 個已簽名的記錄對應。`delete` 函式的角色產生的 8 條 `DeleteObject` 資料事件，與 `DELETED` 的 8 個條目對應，沒有對被拒絕的檔案的事件。`validate-logs` 報告資料事件跟蹤的摘要檔案和日誌檔案有效 |
| 把一個執行的已簽名記錄，替換為另一個執行的有效記錄的複本時 | 審計工具報告 `BREAK`（`prevSignature` 不是前一個記錄的簽名。鏈的頭部不同），退出程式碼為 1。把簽名的記錄恢復為之前版本的物件，就回到了 `OK`。能恢復到之前版本，只限於封存用儲存貯體啟用了版本控制的情況，預設（`EnableArchiveVersioning=false`）時無法恢復。這次確認中的版本控制設定，沒有留下記錄 |
| 刪除台帳鏈頭部的條目時 | 審計工具報告 `BREAK`（缺少鏈頭部的條目），退出程式碼為 1 |
| 該刪除之後的下一個核准 | 被受理，該檔案被刪除了（`delete` 函式不確認鏈是否連續）。該記錄的 `prevSignature` 為空，審計工具對該記錄報告了 `BREAK` |

`kms:Sign` 和 `SendTaskSuccess` 的事件，是從 CloudTrail 的事件歷史中讀取的。因為在該賬戶中，記錄管理事件的跟蹤沒有啟用日誌檔案完整性驗證。核對步驟 1 需要啟用這個驗證。

只用單元測試（moto）確認的內容：台帳的 `approvedAt`、size、ETag 和檢查總和的改寫，用其他鍵建立的簽名，`kms:Verify` 的失敗和不可到達，`ApprovalSigning=false`，同時的核准，刪除中間或最後的記錄。沒有確認的內容：`kms:Verify` 的節流，4 個以上檔案的執行。「把已簽名的記錄替換為另一個執行的複本時」「刪除台帳鏈頭部的條目時」「該刪除之後的下一個核准」這 3 行，在 2026-11-29〜2026-11-30（UTC）於同一環境中確認。

### 變更後版本的確認結果

環境見「變更後版本的實際環境確認（2026-12-08 UTC）」。各用例為 1 次（寫了次數或個數的，按所寫的為準）。只有 1,000 個檔案的匯入，把 `MapConcurrency` 設為 1 和 4，各測量了 1 次。

| 確認的內容 | 結果 |
|---|---|
| 從核准到刪除的完整執行（3 個檔案，`dryRun=false`，啟動者和核准者是不同角色的會話） | `COMPLETED`。台帳 3 個都是 `DELETED`，`deletedBy` 是核准者的會話。磁碟區上的檔案消失了。`tools/verify_approval_chain.py` 為 `OK`（記錄 1 個），與鏈的頭部一致 |
| 核准之後、刪除之前，用不同的內容覆蓋封存用儲存貯體中的複本 | `NOT_VERIFIED`。沒有檢查總和的 `put-object` 是 `ChecksumSHA256 absent on the archived object`，附加了其他內容的 SHA-256 的 `put-object` 是 `ChecksumSHA256 differs`。檔案留在磁碟區上，`outcome` 為 `COMPLETED_WITH_ERRORS`，記入 `notDeleted`。台帳的 `status` 保持 `APPROVED` |
| 核准之前，改寫清單的 `selectionRule.olderThanDays` | 核准記錄了 `{approved: false, reason: MANIFEST_CHANGED}`，`outcome` 為 `APPROVAL_REFUSED`。台帳為 `VERIFIED`，沒有寫入簽名記錄，檔案保留 |
| 帶簽名的 `resume`（15 個檔案，刪除 2 個之後停止） | 寫入了新的核准記錄，15 個全部變為 `DELETED`。第一輪的記錄出現 `BREAK`（清單被覆蓋）。處理流程見「中斷的刪除的修復」 |
| 恢復時，Access Point 上已有相同的鍵（`Expedited`，還原等待的間隔 60 秒，在 S3 Glacier 的還原完成之前，向 Access Point 寫入了其他內容） | 條目為 `EXISTS`，磁碟區上的檔案保持所寫入的內容，台帳為 `DELETED`，`outcome` 為 `COMPLETED`。理由不在台帳中，只在執行輸出中 |
| 恢復時，封存用儲存貯體中的複本已被刪除 | 條目為 `FAILED`（`S3.NoSuchKeyException`），`outcome` 為 `COMPLETED_WITH_ERRORS`，台帳保持 `DELETED`，並帶有 `restoreOutcome=FAILED` 和 `restoreError`（AWS SDK 的錯誤的 JSON 字串）。磁碟區上沒有寫入任何內容 |
| 以 `RestorePollMinutes=1`、`RestoreMaxWaitHours=72` 開始恢復 | CloudFormation 接受了更新，恢復在 1 秒後以 `InvalidConfiguration`（60480 個事件）失敗 |
| 匯入時，核准之後改寫台帳的 `size`（帶簽名，S3 Glacier Flexible Retrieval 的 `Expedited` 的還原等待中） | 條目為 `NOT_APPROVED`，不復制。`outcome` 為 `COMPLETED_WITH_ERRORS`，記入結果的 `notCopied`。台帳保持 `INGEST_APPROVED`，沒有理由。審計工具沒有報告這一改寫（該版本的審計工具沒有比較台帳的值） |
| 匯入時，`ApprovalSigning=false`（3 個檔案） | 3 個都是 `INGEST_VERIFIED`。沒有簽名記錄，台帳中沒有 `approvalSigKey` 和 `approvalPayloadSha256` |
| 匯入時，把台帳的核准時刻改寫為 2026-12-07T10:00Z（`ApprovalValidityHours=24`。不是實際的等待，而是透過改寫來重現） | 台帳帶有 `notCopiedReason=APPROVAL_EXPIRED`（`status` 為 `INGEST_APPROVED`）。結果的 `approvalExpired` 和 `notCopied` 中有該鍵，`outcome` 為 `COMPLETED_WITH_ERRORS`。沒有在實際超過核准有效期的等待下確認 |
| 匯入的 1,000 個檔案（1 KiB 的物件，S3 Standard，`maxFiles` 1,000） | `MapConcurrency=1` 為 37 分 46 秒，4 為 10 分 7 秒（3.7 倍）。兩者都是 1,000 個 `INGEST_VERIFIED`。包含核准的等待 13 秒。每個檔案的子執行，狀態轉換 11 次，Lambda 呼叫 3 次。沒有估算金額（沒能取得單價） |
| 匯入的 `INGEST_MISMATCH`（128 MiB 的物件 3 個。並行執行一個處理，在鍵出現在 Access Point 之後立即用 21 位元組覆蓋） | 3 個都是 `INGEST_MISMATCH`，`outcome` 為 `COMPLETED_WITH_ERRORS`，`mismatches` 中有 3 個。被覆蓋的 21 位元組的檔案留在 Access Point 上。覆蓋發生在鍵可見之後的 58〜169 ms。沒有用小物件試過 |
| 匯入時，S3 Glacier Flexible Retrieval（`GLACIER`）的 `Standard` 還原（以 `MapConcurrency=4` 同時請求 4 個 256 KiB 的物件。第 5 個等待空出的名額） | 從請求到還原完成，分別為 3 小時 2 分 23 秒、3 小時 4 分 23 秒、3 小時 12 分 26 秒、3 小時 13 分 27 秒（每 60 秒確認一次，2026-12-08，1 次）。AWS 的記載是 3〜5 小時。4 個請求在 0.2 秒內發出，但沒有同時結束。用 `MapConcurrency=1` 每 30 分鐘確認 1 個物件的另一次執行，在 3 小時 0 分〜3 小時 30 分完成。第 5 個檔案在第 1 個完成之後（3 小時 2 分之後）開始。沒有測量的是物件大小造成的差異（全部是 256 KiB）、時間段造成的差異、第 2 次執行 |
| 匯入時，`Standard` 的還原完成之後的複製，以及 `MapConcurrency=1` 的 5 個檔案的等待 | 在這次執行中沒有觀測。2 次執行（共 10 個檔案）是在切換了 `ApprovalSigning` 之後，所以全部檔案都以 `NOT_APPROVED`、理由 `APPROVAL_SIGNATURE_INVALID` 被簽名確認拒絕（從核准到最後一次拒絕，為 3 小時 14 分和 3 小時 30 分，在有效期 24 小時之內。不是過期）。在 `MapConcurrency=1` 的執行中，第 2〜5 個檔案在請求還原之前，於核准 3 小時 30 分之後被拒絕。還原完成之後的複製，已於 2026-12-09 在另一個環境中觀測（「LDAP、OIDC、UNIX 的審計、還原等待的確認結果」）。`MapConcurrency=1` 的 5 個檔案的序列，已於 2026-12-10 另行測量（「追加確認的結果」） |
| 把 `ApprovalSigning` 切換為 `true` → `false` → `true`（2 分鐘，2026-12-08） | `false` 的更新使別名消失，金鑰保留；`true` 的更新新建了金鑰。切換之前核准的匯入 2 次的全部 10 個檔案，以 `kms:Verify failed: KMSInvalidSignatureException` 變為 `APPROVAL_SIGNATURE_INVALID`。台帳保持 `INGEST_APPROVED`，沒有理由 |
| 審計工具的整體（記錄 15 個） | 在並行的核准中，把相差數毫秒（9 ms）的 2 個核准按時間順序排列，所以鏈明明是正確的，卻有 3 個 `BREAK`（`prevSignature is not the signature of the record before it`）。鏈的頭部與最後的記錄一致。另有 1 個第一輪的 `BREAK`（`resume` 的清單被覆蓋）。包括 1,000 個檔案的記錄在內，其餘為 `OK` |
| ATIME 的更新（各 3 個檔案，把 atime 設為 10 天前之後，`olderThanDays=5`） | 見「處理流程」的 `selection=ATIME` 的說明。dry run 的讀取 3 次中有 3 次，NFS 的讀取和 `touch -a` 3 次中有 3 次，變成了當前時間。延遲晚於 7 秒、在 28 秒以內（3 次）。恢復 atime 之後立即的選擇為 0 個的 2 次，無法解釋 |
| `chown` 和 `chmod` 之後的 ETag 和修改時間（100,000 位元組的檔案 3 個） | 3 個的 ETag 和 `LastModified` 都沒有變化。內容相同的 3 個檔案，是 3 個不同的 ETag |
| 在啟用版本控制的儲存貯體中，用 `CopyObject` 把相同的鍵替換為 `GLACIER` | 舊版本的儲存類別保持 `STANDARD`，新版本為 `GLACIER` |
| `EnableArchiveVersioning=false` 的堆疊的封存用儲存貯體 | `get-bucket-versioning` 為 `Suspended`。`DeleteObject` 加上了 `null` 的刪除標記 |

這次確認中發現的缺陷，以及修復後的狀態如下。修復後版本的程式碼，只用單元測試（moto）確認過，沒有部署到實際環境。

| 發現的缺陷 | 修復後的狀態 |
|---|---|
| `resume` 覆蓋了 `manifests/<runId>.json`，審計工具對第一輪輸出了 `BREAK` | 改為按輪分開的清單（`manifests/<runId>/resume-<n>.json`）。只有單元測試 |
| 在並行的核准（相差數毫秒）中，審計工具對鏈中正確的記錄輸出了 `BREAK` | 改為按鏈的順序遍歷的版本。只有單元測試 |
| 審計工具沒有報告核准之後對台帳的 `size` 的改寫 | 改為比較台帳的值的版本。只有單元測試 |
| 恢復沒有寫入結果檔案 | 改為寫入的版本。只有單元測試 |
| 恢復的 `EXISTS` 的理由不在台帳中 | 改為寫入台帳的版本。只有單元測試 |
| CloudFormation 接受了 `RestorePollMinutes` 和 `RestoreMaxWaitHours` 的組合 | 在範本中新增了 `Rules`。用 `cfn-lint` 和 SAM 的轉換確認，CloudFormation 中的評估沒有確認 |
| 切換 `ApprovalSigning` 使簽名金鑰變新，切換之前的核准全部被拒絕。在 `MapConcurrency=1` 時，拒絕要到每個檔案的輪次才被發現 | 沒有修復。把切換的條件，寫在本 README 的 `ApprovalSigning` 的行、簽名金鑰的儲存、部署後不更改的參數中 |
| 匯入的簽名失敗、`EnableArchiveVersioning=false` 的 `Suspended`、dry run 的 atime 更新 | 沒有更改程式碼。在本 README 中寫明瞭實際的行為 |


### 權限與審計的確認結果

環境如「對匯入的檔案的權限與審計的確認（2026-12-09 UTC）」所述。表中的次數是成功或得到期望結果的次數 / 嘗試的次數。

| 確認的內容 | 工作組（本地使用者） | 加入 AD（域使用者） |
|---|---|---|
| 所有者和 ACL（只有 Everyone 的繼承的父目錄之下） | `CopyObject` 3/3、`PutObject`（對照）3/3，所有者均為 Access Point 的使用者，ACL 均為繼承來的 Everyone 完全控制的 1 行。隱式建立的目錄的所有者也相同 | `CopyObject` 4/4、`PutObject`（對照）4/4 均相同。組為 `Domain Users`。ONTAP REST 的所有者的顯示也一致 |
| 包含 Access Point 的使用者的父目錄的 ACL（停止繼承並明確指定） | 對條件不同的 2 種父目錄，`CopyObject` 各 6/6 成功。父目錄的 ACE 被繼承到檔案和目錄（檔案為 `ID`，目錄為 `OICIID`） | 對包含 GrpA 的父目錄，`CopyObject` 8/8（現有的目錄 4，隱式建立的目錄 4。包含 2 層）、`PutObject` 6/6 成功。繼承了父目錄的 3 行，ONTAP REST 的 `apply_to` 與 Windows 的顯示一致 |
| 不包含 Access Point 的使用者的父目錄的 ACL | `CopyObject` 6/6 為 `AccessDenied`。檔案和隱式的目錄都沒有建立 | `CopyObject` 3/3、`PutObject` 4/4（包含對隱式目錄的 1 次）、列出 1/1 為 `AccessDenied` |
| SMB 的允許和拒絕 | 被允許的使用者，讀取 9/9、追加 9/9 成功。未被允許的使用者，讀取 9/9、追加 9/9、父目錄的列出 3/3 被拒絕。只有 Everyone 的繼承的 6 個檔案（對照），2 個使用者都 6/6 成功。透過狀態機器匯入的檔案，也是允許 7/7 成功、不允許 7/7 被拒絕 | 被允許的使用者，讀取、列出、建立、追加 3/3 成功。未被允許的使用者 3/3 被拒絕（列出為拒絕 2 次和「意外的網路錯誤」1 次）。不屬於任何一個組的管理員使用者也是 3/3 被拒絕（因為是所有者，只有父目錄的 ACL 的讀取 3/3 成功）。Everyone 的對照，3 個使用者都 3/3 成功 |
| ONTAP 的審計（S3 的路徑） | 在有 SACL 的父目錄之下，`CopyObject` 3 次和 `PutObject` 3 次為 4656（Create Object），`GetObject` 3 次為 4663（Read Object）。`Source=HTTP`，只有 SID，`SubjectUserName` 為 `Not Present`。寫入資料的 4663 沒有出現。沒有 SACL 的父目錄之下為 0 條 | `CopyObject` 3 次和 `PutObject` 3 次為 4656，`GetObject` 1 次為 4663。`Source=HTTP`，只有 SID，為 `Not Present`。`CopyObject` 和 `PutObject` 的專案和 `HandleID` 的形式都相同。複製源的讀取沒有出現。沒有 SACL 的父目錄之下為 0 條 |
| ONTAP 的審計（SMB 的路徑） | 被允許的使用者讀取了 6 個檔案，4656（Open Object）、4663 以 `Source=CIFS` 記錄，使用者名可以解析 | 被允許的使用者 3 次、未被允許的使用者 3 次的讀取，以及 1 次寫入，以 `Source=CIFS` 記錄，使用者名和域名可以解析。登錄為 4624，Kerberos |
| CloudTrail 的資料事件 | 記錄了 `CopyObject` 36/36（成功 30，`AccessDenied` 6）。可以讀到 `userIdentity`、存放位置的鍵、`x-amz-copy-source`。每執行 1 次 `CopyObject`，附帶 1 條 `AWS Internal` 的 `GetObject` 的記錄。日誌的投遞在事件之後 9〜301 秒（中位數 221 秒） | 記錄了 `CopyObject` 122/122（成功 94，`AccessDenied` 3，`InvalidBucketState` 25）。可以讀到相同的專案，附帶 122 條 `AWS Internal` 的 `GetObject`。檔案系統一側的使用者沒有出現在任何事件中。投遞為 10〜457 秒（中位數 154 秒）。`resources` 中，複製源的鍵以 Access Point 之下的物件的形式記載（複製源是另一個儲存貯體，這個 ARN 並不存在） |
| 帶有 POSIX 中繼資料的物件 | `CopyObject` 的 COPY 3/3、REPLACE 3/3 沒有錯誤。所有者是 Access Point 的使用者，ACL 是 Everyone 的繼承 1 行，更新時間是複製的時間。`HeadObject` 返回了傳入的值。對照的 UNIX 的 Access Point（3/3）也沒有反映所有者等 | `CopyObject` 的 COPY 3/3、`PutObject` 3/3、REPLACE 1/1 結果相同。沒有中繼資料的對照 3/3 也是相同的所有者和 ACL。沒有用於中繼資料的備用資料流 |
| 匯入的狀態機器的完整執行（1 次） | 5 個檔案為 `INGEST_VERIFIED`，`bytesCopied` 為 60，26 秒（包含核準的操作。`RequireSeparateApprover=false`）。所有者是 Access Point 的使用者，ACL 繼承自設定的父目錄。生成了 `reapply.sh`，沒有執行 | 沒有測量 |
| 域控制器的不可達（1 次） | 不適用 | 刪除全部入站規則之後，從 65 秒之後起 `CopyObject` 和 `PutObject` 為 `InvalidBucketState`。恢復規則之後，`CopyObject` 和 `PutObject` 的最後一次失敗在 1,076 秒之後，`ListObjectsV2` 在 1,350 秒之後。恢復之後的 84 次中，`CopyObject` 21 次、`PutObject` 23 次、`ListObjectsV2` 21 次失敗。`HeadBucket` 和 `ListObjectsV2`，在 `CopyObject` 和 `PutObject` 失敗期間也有時成功 |

**有 1 處測量的錯誤。** 工作組的第一次確認中，未被允許的使用者的讀取 6/6 成功。認為是因為對同一個伺服器的 IP 地址，已用另一個使用者連線著另一個共享（審計日誌用），因而沿用了該連線（或者連線失敗了）。由於丟棄了連線的結果，沒有讀取錯誤。刪除全部連線後重新測量，7/7 被拒絕。之後顯示了連線的成敗。

這次確認中與期望不同的有下面 3 點。在加入 AD 的 SVM 中，原本期望 ONTAP 審計的 `SubjectUserName` 在 S3 的路徑中也能解析，但仍是 `Not Present`（SID 在 Windows 中可以轉換為 `<域>\<使用者名>`）。目錄管理員使用者不是 Domain Admins 的成員，在沒有放入父目錄的 ACL 時，父目錄之下的列出失敗了。ONTAP 的審計，在刪除啟用了審計的磁碟區之前如果不刪除設定，磁碟區和 SVM 的刪除就會停止。

### LDAP、OIDC、UNIX 的審計、還原等待的確認結果

環境如「LDAP 的 UNIX 使用者、UNIX 磁碟區的審計、還原等待、OIDC 的確認（2026-12-09 UTC）」所述。表中的次數是得到期望結果的次數 / 嘗試的次數。時間是 UTC。

以 LDAP 的 UNIX 使用者建立 Access Point 的結果。建立的 API 全部返回了 `CREATING`。

| 確認的內容 | 結果 |
|---|---|
| `ldapuser1`。LDAP 設定之前 | `FAILED` 1/1（44 秒）。`Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`。已設定 LDAP 和 ns-switch | `AVAILABLE` 3/3 |
| `ldapuser2`。相同的設定 | `AVAILABLE` 1/1（24 秒） |
| 對照：ONTAP 本地的 UNIX 使用者 `localuser1` | `AVAILABLE` 3/3（29〜40 秒） |
| 對照：LDAP 和本地都沒有的 `nosuchuser` | `FAILED` 3/3（45 秒） |
| 把數值的 UID `20001` 指定為名稱 | `FAILED` 3/3（45 秒） |
| 對照：用 `ldapuser5`，從 ns-switch 的 `passwd` 和 `group` 中去掉 `ldap` | `FAILED` 3/3（39 秒） |
| 同一個 `ldapuser5`。恢復為 `files,ldap` 的 70 秒之後 | `AVAILABLE` 3/3（23 秒） |

`LifecycleTransitionReason` 的 `OntapError`，在 `FAILED` 的所有情況下都為空，只有 `Message` 中有內容。

匯入和寫入的所有者、模式 640 的讀取。磁碟區的 `t1/`（模式 777），複製源是同一個賬戶的通用儲存貯體，NFSv3 用 `ls -ln`。

| 確認的內容 | 結果 |
|---|---|
| 所有者（NFSv3）。在 `ldapuser1`、`ldapuser2`、`localuser1` 的各 Access Point 上，`CopyObject` 3 次和 `PutObject` 3 次 | 各 6/6，20001:20100、20002:20200、30001:30100。模式全部為 644。`ldapgrp` 的 `memberUid` 沒有被使用 |
| 所有者（NFSv4.1） | 3 個 Access Point 都是 65534:65534。沒有設定 ID 域的對映 |
| 模式 640 的讀取（用 `setpriv` 切換 uid 和 gid） | uid 20001、gid 20100 用 NFSv3 可以讀取 3/3。uid 20002、gid 20200 為 3/3 `Permission denied`。NFSv4.1 也各 1 次相同。S3 的 `GetObject`，`ldapuser1` 的 Access Point 為 3/3 成功，`ldapuser2` 的 Access Point 為 3/3 `AccessDenied` |

LDAP 伺服器的停止（停止 `slapd`，確認埠 389 已關閉）。探測把 `CopyObject`、`PutObject`、`describe-s3-access-point-attachments` 作為 1 組，以固定的間隔重複。

| 條件 | 結果 |
|---|---|
| 預設的 `ttl=P1D`。15:26:04 到 15:31:12（5 分 8 秒）。14 次，間隔約 21 秒。`ldapuser1` 的 Access Point | 28/28 成功（0.30〜0.67 秒）。保持 `AVAILABLE` |
| `ttl=PT1M`。15:32:30 到 16:04:55（32 分 25 秒）。48 次（間隔 12 秒 18 次，間隔 55 秒 30 次）。`ldapuser3` 的 Access Point | 96/96 成功（0.28〜0.79 秒）。保持 `AVAILABLE`。沒有出現 `MISCONFIGURED` |
| `ttl=PT1M`。2026-12-10 04:39:29 到 10:39:36（6 小時 0 分 7 秒）。25 次（每 15 分鐘）。LDAP 使用者 `ldapuser1` 的 3 個 Access Point 和 SVM 本地使用者的 3 個 Access Point | 150/150 成功（0.70〜1.35 秒，僅 1 次為 11.21 秒）。6 個都保持 `AVAILABLE`。沒有出現 `MISCONFIGURED`。停止期間的建立中，`ldapuser1` 為 3/3 `AVAILABLE`，一次也沒有解析過的 `ldapuser9` 為 3/3 `FAILED` |
| 停止期間 Access Point 的建立。已解析的名稱（`ldapuser1` 在停止約 3 分鐘和 13 分鐘之後，`ldapuser3` 在 13 分鐘之後） | `AVAILABLE` 3/3（12〜22 秒） |
| 停止期間的建立。LDAP 中也不存在的 `ldapuser9` | `FAILED` 1/1（43 秒） |
| 把 LDAP 的 `ldapuser3` 的 `uidNumber` 從 20003 更改為 29003（16:05:47，LDAP 在執行） | 現有 Access Point 的 `PutObject` 3 次（5 秒之後、約 1 分 20 秒之後、約 3 分 50 秒之後），以及用 `ttl=PT1M` 在約 4 分鐘之後建立的新的 Access Point 的 1 次，全部建立了更改之前的 uid 20003 的檔案 |

UNIX 磁碟區的 NFSv4 的審計 ACE。把 SVM 的 `v40_features.acl_enabled` 和 `v41_features.acl_enabled` 設為 `true`（回讀確認，1 次），在父目錄 `t2/audited/` 上設定 `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy`。`t2/plain/` 是沒有審計 ACE 的對照。操作是 S3 的 `CopyObject`、`PutObject`、`GetObject`（root 的 Access Point，各 3 次）、NFSv3 的寫入和讀取、NFSv4.1 的寫入和讀取（root）、`uid 20001` 的 NFSv4.1 的寫入（1 次）。

| 確認的內容 | 結果 |
|---|---|
| S3 的 9 次（`audited`） | 9/9 成功。沒有出現 `AccessDenied`。`4656 Create Object` 6 條，`4663 Read Object` 3 條，`Source=HTTP`，`SubjectUnix Uid=0 Gid=1` |
| NFS 的寫入 | NFSv3 為 `4656 Create Object` 和 `4663 Write Object`（`Uid=0 Gid=0`）。NFSv4.1 為 `4656 Open Object`、`4663 Write Object`、`4658 Close Object`（`Uid=0`。`uid 20001` 為 `Uid=20001 Gid=20100`） |
| NFS 的讀取（丟棄快取之後） | NFSv3 的 6 次和 NFSv4.1 的 3 次，`4663 Read Object` 共 9 條。丟棄快取之前為 0 條 |
| `plain`（沒有審計 ACE）的全部操作 | 0 條 |

等待 S3 Glacier Flexible Retrieval 的 `Standard` 還原的匯入。條件是：256 KiB 的物件 5 個（`GLACIER`，`tier=Standard`，`days=7`），UNIX 樣式的磁碟區（root 的 Access Point），`ApprovalSigning=true`（沒有切換），`RequireSeparateApprover=false`，`MapConcurrency=5`，`RestorePollMinutes=30`，`RestoreMaxWaitHours=72`。2 個堆疊在同一時刻啟動，執行的開始是 15:22:18 到 15:22:19，核准是 15:22:28。

| 專案 | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| 還原請求 | 15:22:32〜15:22:34（5 個） | 15:22:33〜15:22:34（5 個） |
| 從請求到還原完成（每 60 秒的 `head-object`） | 3 小時 1 分 32 秒〜3 小時 11 分 | 3 小時 3 分 38 秒〜3 小時 8 分 54 秒 |
| 執行發現完成的時刻（30 分鐘間隔的第 7 次確認） | 18:52:40〜18:52:41 | 18:52:40〜18:52:41 |
| 結果 | 5/5 為 `APPROVAL_EXPIRED`（`COMPLETED_WITH_ERRORS`）。沒有複製，`bytesCopied=0`。台帳保持 `INGEST_APPROVED`，全部帶有 `notCopiedReason=APPROVAL_EXPIRED` | 5/5 為 `INGEST_VERIFIED`（`COMPLETED`）。`bytesCopied=1,310,720` |
| 執行的整體 | 3 小時 30 分 26 秒 | 3 小時 30 分 28 秒 |

從還原完成（18:24〜18:33）到執行發現，最長為 28 分 34 秒。沒有出現簽名不一致（`APPROVAL_SIGNATURE_INVALID`）。2026-12-08 的 4 個檔案的還原為 3 小時 2 分〜3 小時 13 分，與這次範圍相同。

向 NTFS 樣式的磁碟區匯入 1,000 個。條件是：1 KiB 的物件 1,000 個（`t4src/`），`MapConcurrency=4`，WINDOWS 的 Access Point（工作組的本地使用者），在存放位置的父目錄上用 ONTAP REST 添加了明確的 ACE 的狀態。

| 確認的內容 | 結果 |
|---|---|
| 匯入 1 次 | 1,000/1,000 為 `INGEST_VERIFIED`。核准的 7 秒之後開始。執行的整體 10 分 2 秒（匯入的 Map 為 9 分 43 秒）。`bytesCopied=1,024,000`。不一致、失敗、已存在均為 0 |
| 抽查 1 個 | 所有者是 Access Point 的使用者。ACL 繼承了父目錄的 3 行（Administrators、Access Point 的使用者、Everyone）。繼承來的 `Everyone` 的 ACE，用 REST 無法去掉，保留了下來 |

UNIX 的 1,000 個，在另一個檔案系統上為 10 分 7 秒（2026-12-08，`MapConcurrency=4`）。兩者都是 1 次測量，因此 5 秒的差，不解讀為速度的差異。

OIDC 的身份與 S3 Access Grants。IdP 是 Cognito 的使用者池（使用者 `oidc-allowed` 和 `oidc-denied`，組 `ingest-writers` 只有 `oidc-allowed`，ID 權杖的有效期 60 分鐘），Access Point 的使用者是 ONTAP 本地的 UNIX 使用者。

| 確認的內容 | 結果 |
|---|---|
| 用 `oidc-allowed` 的權杖擔任 OIDC 用的角色，並執行 `CopyObject` | 擔任 3/3，`CopyObject` 3/3 |
| 用 `oidc-denied` 的權杖擔任同一個角色 | 3/3 `AccessDenied`（無法擔任） |
| 對照：用 `oidc-allowed` 的權杖，擔任信任的 `sub` 不同的角色 | 1/1 `AccessDenied`（無法擔任） |
| 對照：用 Identity Center 的角色執行 `CopyObject` | 6/6 成功（附加 Access Point 的策略之前 3 次，之後 3 次） |
| Access Point 的策略。被允許的角色 | 3/3 成功 |
| 同一個策略。沒有被允許的角色（擔任成功） | 3/3 `AccessDenied`。沒有建立檔案 |
| 同一個策略。作為例外的 Identity Center 的管理用角色 | 3/3 成功 |
| CloudTrail | 管理事件的 `AssumeRoleWithWebIdentity`（成功）11 條。失敗的 4 次，在所使用的 trail 和 `lookup-events` 中都是 0 條。資料事件的 `CopyObject` 15 條（OIDC 6、Identity Center 6、`AccessDenied` 3），各附帶 1 條 `GetObject`（`AWS Internal`） |
| 檔案一側 | OIDC 的 6 個和 Identity Center 的 6 個共 12 個檔案，全部是 uid 30001、gid 30100、模式 644。ONTAP 的審計是 12 條 `4656 Create Object`，`Source=HTTP`，`uid=30001 gid=30100` |
| S3 Access Grants。對通用儲存貯體的字首的 grant（對照） | 建立 1/1。`GetDataAccess` 返回了 `s3://<儲存貯體>/t5/*`（給角色添加 `s3:GetDataAccess` 之後。添加之前為 `AccessDenied`） |
| S3 Access Grants。以 FSx for ONTAP 的 Access Point 為物件的 grant | 把別名作為儲存貯體指定：無法建立 1/1（`InvalidAccessGrant`，提示找不到所請求的 S3 儲存貯體的訊息）。Access Point 的 ARN 的形式：無法建立 1/1（`The specified Access Grant is invalid`）。把別名傳給 `GetDataAccess` 的物件時為 `AccessDenied`（沒有 grant） |
| 位置的註冊 | 信任策略中沒有 `aws:SourceArn` 時為 `InvalidIamRole`（1 次）。添加條件後成功。清理時，刪除了 grant、位置、例項、角色 |

這次確認中與期望不同的有下面幾點。

- 即使停止 LDAP 伺服器，Access Point 的資料操作在 32 分鐘內，也一次都沒有失敗。改為 `ttl=PT1M` 也相同。在 6 小時的停止（1 次）中，對現有 Access Point 的 `CopyObject` 150/150 也成功了。與更改 LDAP 的 `uidNumber` 也沒有反映合在一起，可以認為已解析的值保留在 ONTAP 的某處（沒有確認機制）。
- 使用者解析的失敗，不是 API 的錯誤，而是約 40 秒之後的 `FAILED`。
- 在 NFSv4.1 中，在沒有設定 ID 域對映的環境下，LDAP 的使用者和本地的使用者都顯示為 65534。
- 把數值的 UID 傳給 `UnixUser` 的名稱時，為 `FAILED`。
- S3 的路徑的建立的審計只有 `Create Object`，沒有附帶 NFS 的建立中會附帶的 `Write Object`。
- 無法在 OIDC 的角色的信任策略中寫入組的條件鍵。
- 失敗的 `AssumeRoleWithWebIdentity`，沒有出現在所使用的 trail 中。
- OIDC 的身份的資料事件的 `userIdentity.type` 為 `AssumedRole`，`WebIdentityUser` 只在管理事件中。

### 追加確認的結果

環境為 2026-12-09 到 2026-12-10（UTC），ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps）。次數是用新的名稱（使用者、Access Point、執行 ID）重複相同步驟的次數。時間全部是 UTC。

等待 S3 Glacier 還原的匯入：5 個 256 KiB 的物件，UNIX 樣式的磁碟區，`RestorePollMinutes=30`，`RestoreMaxWaitHours=72`。

| 儲存類別與 `tier` | `MapConcurrency` | `ApprovalValidityHours` | 執行的整體 | 從請求到還原完成 | 結果 |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive，`Standard` | 5 | 72 | 8 小時 30 分 35 秒 | 8 小時 10 分〜8 小時 25 分 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive，`Bulk` | 5 | 72 | 36 小時 31 分 36 秒 | 36 小時 1 分〜36 小時 31 分 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval，`Standard` | 1 | 24 | 17 小時 31 分 14 秒 | 每個檔案 3 小時 30 分以內 | 5/5 `INGEST_VERIFIED` |

- 觀察：如上表（各 1 次）。序列執行的子執行逐個執行（開始時間為 23:35:25、03:05:38、06:35:50、10:06:04 和 13:36:16），每個約 3 小時 30 分 12 秒。`Bulk` 的 5 個檔案並行執行，全部在每 30 分鐘一次的第 73 次確認時發現還原完成（第 72 次確認，即請求 36 小時 1 分之後，還原仍在進行中）
- 規格的記載：S3 Glacier Flexible Retrieval 的 `Standard` 為 3〜5 小時，S3 Glacier Deep Archive 的 `Standard` 在 12 小時以內（透過 Batch Operations 為 9〜12 小時），`Bulk` 在 48 小時以內（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-09 確認）
- 判斷：可以說的是：觀察值都在規定的範圍內。把每個檔案 3 小時 30 分代入公式（檔案數 ÷ `MapConcurrency`，向上取整）×（還原所需時間 + `RestorePollMinutes`），為 17 小時 30 分，與實測的 17 小時 31 分 14 秒一致。預設的 `ApprovalValidityHours=24`，對 36 小時 31 分的 `Bulk` 不夠。不能說的是：每個檔案的還原用了幾分鐘，以及 `Bulk` 的分鐘級完成時間（理由：時間。本地的輪詢記錄有缺口，沒有重新測量）
- 下一步：把 `ApprovalValidityHours` 設為比估算值更長的時間。S3 Glacier Deep Archive 的 `Bulk` 用 72 可以運作。10 個檔案的序列執行需要 35 小時（計算值，沒有測量），所以 24 不夠

來自以 SSE-KMS 加密的源儲存貯體的匯入：3 個 256 KiB 的物件，使用範本為角色建立的預設權限。

| 條件 | 次數 | 結果 | 失敗的階段 |
|---|---|---|---|
| 預設的角色（沒有 `kms:Decrypt`） | 3 | `COMPLETED_WITH_ERRORS`，3 個 `FAILED`，複製 0 B | `HashSource` 的 `GetObject`（`IngestFunctionRole`）因 `kms:Decrypt` 而 `AccessDenied`（16〜18 秒結束） |
| 只對 `IngestFunctionRole` 新增 `kms:Decrypt` | 1 | `COMPLETED_WITH_ERRORS`，3 個 `FAILED` | 下一個階段，`IngestCopy`（Step Functions 的 S3 `copyObject`，`IngestStateMachineRole`）的 `S3.AccessDeniedException` |
| 對兩個角色新增 | 3 | `COMPLETED`，3 個 `INGEST_VERIFIED`，786,432 B | 無 |

- 規格的記載：下載 SSE-KMS 的物件需要該金鑰的 `kms:Decrypt`（[Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html)，2026-12-10 確認）。範本的說明中也寫了不會新增
- 判斷：需要權限的角色有 2 個（為雜湊和核對而讀取的函式，以及呼叫複製的狀態機器），只修正一個，失敗會移到下一個階段。Fargate（超過 5 GiB）的任務角色是否也需要，沒有測量（理由：範圍外）
- 下一步：源是 SSE-KMS 時，在核准之前，把該金鑰的 `kms:Decrypt` 同時新增給 `IngestFunctionRole` 和 `IngestStateMachineRole`

匯入 10 個情況的重新測量：`RequireSeparateApprover=true`，`ApprovalTimeoutHours=1`，`RestorePollMinutes=1`，`MapConcurrency=1`，各 3 次。

| 情況 | 結果（各 3 次） | 執行時間 |
|---|---|---|
| 沒有核准（`requireApproval: false`），64 B 和 1 MiB | `COMPLETED`，2 個檔案 `INGEST_VERIFIED` | 8.4〜9.0 秒 |
| 有核准（預設），約 30 秒後核准 | `COMPLETED`，2 個檔案 `INGEST_VERIFIED`。核准之前為 0 個檔案 | 35.6、42.1 和 42.7 秒 |
| 核准被拒絕 | `REJECTED_OR_TIMED_OUT`，0 個檔案 | 4.9〜5.2 秒 |
| 與啟動者相同的主體核准 | `APPROVAL_REFUSED` | 5.0〜5.1 秒 |
| 核准逾時（1 小時） | `REJECTED_OR_TIMED_OUT`（`States.Timeout`） | 3,602.2〜3,603.5 秒 |
| S3 Glacier Flexible Retrieval，256 KiB，`Expedited` | 1 個檔案 `INGEST_VERIFIED` | 127.8〜128.1 秒 |
| Access Point 中已有相同的鍵（64 B。源為 128 B） | 1 個檔案 `EXISTS`。Access Point 中的檔案保持 64 B | 4.2〜4.5 秒 |
| POSIX 中繼資料（所有者 1234、組 5678、模式 0100640、mtime 2020-01-02 03:04:05 UTC） | 複製之後立即為 0:1 和模式 644。`reapply.sh` 之後為 1234:5678、640、mtime 2020-01-02 03:04:05 UTC。SHA-256 不變 | 11.5〜13.8 秒 |
| 54,525,952,000 B（約 50.8 GiB） | `COMPLETED_WITH_ERRORS`，1 個檔案 `RESTORED_IN_BUCKET`。Access Point 中為 0 個檔案 | 4.2〜5.5 秒 |
| 5,452,595,200 B（約 5.08 GiB），Fargate，3 次同時執行 | 1 個檔案 `INGEST_VERIFIED`。NFS 的 SHA-256 與源一致（3/3） | 409.2〜410.6 秒 |

- 觀察：10 個情況的結果類別，全部與 2026-12-07 到 2026-12-08 的測量一致。Fargate 的情況耗時 409〜411 秒，單獨執行時為 257.8 秒。POSIX 中繼資料的情況中，複製之後立即的所有者是 0:1，gid 因環境而異（2026-12-08 的測量中為 2）
- 規格的記載：沒有關於 Fargate 的啟動和傳輸時間的記載（2026-12-10 確認，查閱的頁面：本模式的 README）。AWS 的疑難排解頁面中的 `show-creds` 範例，把 root 的 GID 顯示為 `daemon`（gid 1）
- 判斷：Fargate 的情況在 3 次同時執行、FSx for ONTAP 的另一個實例，以及經由 NAT 的子網上不同，所以不用於比較速度。能說的只是同一個實作在約 410 秒內核對了 5.08 GiB
- 下一步：寫耗時時要寫明條件，例如「3 次同時執行，約 410 秒（2026-12-10，128 MBps）」。寫 gid 時，附上 `show-creds` 的輸出。把 STS 的 ARN（`assumed-role/...`）作為 `requestedBy` 傳遞，被 `InvalidInput` 拒絕（8 次）。請傳遞 IAM 角色的 ARN

</details>

## 目錄結構與測試

```
archive-verify-delete/
├── template.yaml                # SAM。儲存貯體、台帳、10 個 Lambda 函式、3 個狀態機器（archive、restore、ingest）、Fargate（可選）、12 個警示
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

領域邏輯（檢查總和、輸入的檢查、台帳、恢復之後的核對）在 [`shared/archive_verify/`](../../../shared/archive_verify/) 中，用 `shared/tests/` 測試。對 Access Point 的讀寫，透過 `shared/s3ap_helper.py` 進行。

### 本地測試

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

為了確認刪除的判定一旦被破壞就能被檢測到，用去掉 ETag 比較的樁程式碼，各執行 1 次 `test_does_not_delete_when_etag_changed` 和 `test_does_not_delete_when_size_differs_but_etag_equal`，確認 2 個測試都以 `assert 'DELETED' == 'CHANGED'` 失敗。核准記錄的檢查和 50 GiB 的排除，先寫測試，在修改前的程式碼上執行，確認以 `assert 'DELETED' != 'DELETED'` 和 `KeyError: 'skippedTooLarge'` 失敗之後，才進行實現。

## 相關文件

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i)（英文）
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m)（英文）
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo)（英文）
- [架構](docs/architecture.md)
- [S3 Access Points 的相容性備忘](../../../docs/s3ap-compatibility-notes.md)
- [轉移到封存類別的 9 種機制的比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）
- [將檔案移到 S3 Glacier 類並從磁碟區中移除的用途與整合對象（Adoption Playbook）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md)（日文）
- [匯入檔案的擁有者、ACL 與稽核（Adoption Playbook）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject)（英文）
- [Access Point 的 2 層授權與匯入的測量（Adoption Playbook）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## 上線前需要閱讀的內容

部署後才會遇到的限制如何轉化為設計決策，記錄在 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。同一內容放在兩處時，停止更新的那份會比已修正的那份留存更久。

- [資料活用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 透過存取點存取資料的限制（所有模式通用）
- [資料保護](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — 該模式的決策集中之處
- [建置](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 上線前通讀（所有模式通用）
<!-- playbook-reading:end -->
