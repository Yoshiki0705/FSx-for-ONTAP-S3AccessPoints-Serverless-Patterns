# archive-verify-delete：僅用 S3 API 複製、核對，並在批准後刪除的歸檔
🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | 繁體中文 | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
📚 **文件**: [Architecture (EN)](docs/architecture.en.md) | [アーキテクチャ (JA)](docs/architecture.md)
## 概述

![兩層架構圖。封存方向：Amazon FSx for NetApp ONTAP 磁碟區上的檔案經 S3 Access Points 複製到 S3 儲存貯體，完成完整性檢查與核准後刪除原檔。匯入方向：S3 儲存貯體中的物件經 S3 Access Points 複製到磁碟區，不刪除任何內容。](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[深色版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

本模式把 Amazon FSx for NetApp ONTAP（FSx for ONTAP）磁碟區上很少被讀取的檔案，轉移到 S3 Glacier 系列的儲存類別。檔案的讀取、寫入和刪除使用 S3 Access Points 的 S3 API，不使用 NFS 掛載。以下兩點需要額外的條件：依最後存取時間選擇（`selection=ATIME`）和記錄屬性要使用 ONTAP REST API（VPC 內的 Lambda 函數、ONTAP 憑據、管理端點）；恢復後把擁有者、模式和修改時間設回原值，則需要一台以 NFS 掛載該磁碟區的主機。
一個檔案按下列順序處理，中途條件不成立的檔案會被排除在刪除物件之外。
1. 在帳本（DynamoDB 資料表）中記錄大小、ETag、SHA-256 和 CRC64NVME
2. 指定儲存類別，用 `CopyObject` 複製到歸檔用儲存桶（鍵為 `<prefix><runId>/<original key>`）
3. 把儲存桶返回的校驗和與帳本中的值進行比較
4. 由人批准一致檔案的清單。批准會以 `APPROVED` 記錄在帳本中；批准者與啟動執行的主體相同時會被拒絕（預設；比較的是申報的值，不是主體的證明）
5. 確認 Access Point 的 ETag 和大小仍與帳本相同後，只刪除帳本中為 `APPROVED` 的檔案

恢復時，先在帳本中查詢檔案，在儲存桶中請求恢復，等待完成後用 `CopyObject` 複製回 Access Point，再把每個恢復的檔案讀回，與帳本的 SHA-256 和 CRC64NVME 比較。
本模式不使用 S3 Object Lock、S3 Glacier Vault Lock、AWS Backup Vault Lock、SnapLock 和快照鎖定，模板中也沒有寫入。因為不設定保留期限，所以對歸檔用儲存桶中的物件，只要有權限就可以刪除。
本模式的前提，以及與其他方式的比較，見[轉移到歸檔類別的 9 種機制的比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/comparison/archive-tiering-library-options.md)。
## 已測量和未測量的內容
| 類別 | 內容 |
|---|---|
| 各組成部分已在實際環境中各確認 1 次（記錄在上述比較資料中，2026-11-24 和 2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 樣式磁碟區，Access Point 使用者為 UNIX root） | 給 `CopyObject` 指定 `ChecksumAlgorithm=SHA256` 後，儲存桶的 `ChecksumSHA256` 為 `FULL_OBJECT`，與檔案的 SHA-256 一致（最大 8 MiB）。5.5 GiB 的分段上傳中 SHA-256 變為 `COMPOSITE`，CRC64NVME 為 `FULL_OBJECT` 且一致。使用舊 ETag 的 `--copy-source-if-match` 返回 `PreconditionFailed`。Access Point 的 `DeleteObject` 不支援 `If-Match`。在 Step Functions 的 SDK 整合中，可以把 Access Point 別名傳給 `Bucket` |
| 在本儲存庫中確認 | 使用 moto 的單元測試，以及狀態機和 IAM 結構的測試。未連接 AWS。下面「部署與運作的前提條件」中的權限和設定由測試確認 |
| 在包含 5.5 GiB 的 7 個檔案的執行中各確認 1 次（2026-11-26，與上述相同的環境，`selection=ATIME`，`GLACIER`，7 個檔案） | 透過 ONTAP REST API 按 `accessed_time` 選擇，並獲取 uid、gid、mode、mtime、atime（根是磁碟區的根，路徑開頭沒有斜槓；`unix_permissions` 以整數 `640` 返回）。Distributed Map 的 `ItemReader` 和 `ResultWriter`。用 Fargate 進行 5.5 GiB 的分段複制（帶 `CopySourceIfMatch`，CRC64NVME 與帳本一致）。在 Lambda 中對 5.3 GB（約 4.94 GiB）計算雜湊（69.8 秒，設定記憶體 2048 MB，使用 152 MB）。第二份副本。批准後的刪除。等待批准期間在 NFS 上改寫的檔案變為 `CHANGED`，沒有被刪除。拒絕批准後什麼都沒有被刪除。用 `Expedited` 恢復（含 5.5 GiB），恢復的 6 個檔案 SHA-256 一致（7 個檔案中剩下的 1 個已被改寫，既沒有被刪除也沒有被恢復）。用 `reapply.sh` 恢復 uid、gid、mode、mtime |
| 在確認排除與批准的執行中各確認 1 次（2026-11-26，相同環境，`GLACIER`，開啟第二份副本。dry run 使用 `selection=ATIME`，正式執行使用 `selection=MTIME` 並從 ONTAP REST 取得屬性。檔案從 64 B 到 1 MiB，另有 1 個 51 GiB 的稀疏檔案） | 包含 5.5 GiB 的 7 個檔案的執行中沒有的項目的確認。`maxFiles=50` 時，3 個 64 B 的檔案和 1 個 131,071 B 的檔案低於最小大小而被排除，131,073 B 的檔案被保留。`*.vmdk` 和法律保全前綴被排除。51 GiB 的稀疏檔案被記錄為 `SKIPPED_TOO_LARGE`，沒有被複製。重複使用的 `runId`，以及沒有 `requestedBy` 的正式執行輸入，都作為輸入錯誤而停止。與啟動者 ARN 相同的批准以 `APPROVAL_REFUSED` 結束，沒有刪除任何檔案。不經批准直接呼叫 `delete` 函數時返回 `NOT_APPROVED`，沒有刪除任何檔案。由不同的批准者批准後刪除了 3 個檔案，等待期間被改寫的 1 個檔案保留為 `CHANGED`。恢復後 3 個檔案為 `RESTORE_VERIFIED`。告警已發佈到經 KMS 加密的主題 |
| 在確認直接呼叫的檢查中各確認 1 次（2026-11-26，相同帳戶和 Access Point，`selection=MTIME`，`GLACIER`，無 Fargate，8 個 256 KiB 的檔案，`MapConcurrency=1`） | 批准之後立即停止執行，留下了 `APPROVED` 項目。對這些項目直接呼叫 `delete` 函數，無論是用其他執行的 `claim`（`approval not current`），還是把已停止執行本身的 ARN 作為 `claim`（`claiming execution is not running`），都返回 `NOT_APPROVED`，沒有刪除任何檔案。`reconcile` 把剩餘的項目恢復為 `VERIFIED`。在執行中的執行裡正常刪除，所有已批准的項目都變為 `DELETED`。批准之後和拒絕之後，任務權杖的參數都已被刪除。權杖使用堆疊的 KMS 金鑰加密 |
| 在確認批准與恢復路徑的檢查中各確認 1 次（2026-11-28，相同環境，`GLACIER`，開啟第二份副本，開啟 Fargate，`ApprovalTimeoutHours=1`，`ApprovalValidityHours=1`，`ApprovalAlarmHours=1`） | 使用僅供批准的臨時 IAM 角色批准後，3 個檔案（包含 5.5 GiB）變為 `DELETED`。與啟動者相同主體的批准為 `APPROVAL_REFUSED`。在 CloudTrail 中，`SendTaskSuccess`（管理事件）的 `userIdentity`，在被接受的批准中是批准用的角色，在被拒絕的批准中是啟動者。全部 11 筆 `DeleteObject` 事件（`resources.type` 為 `AWS::S3::AccessPoint` 的資料事件追蹤）均來自 `delete` 函數的角色，`resources` 中包含 `AWS::FSx::Volume`、`AWS::S3::AccessPoint` 和 `AWS::S3::Object`。恢復 5.5 GiB 的檔案時，複製和恢復後的驗證在 Fargate 任務中執行，結果為 `RESTORE_VERIFIED`（SHA-256 與事先在 NFS 上記錄的值一致）。用執行中的執行的 `claim` 重試刪除，已經不存在的檔案變為 `DELETED`（`already gone on retry`）。用 `"resume": true` 啟動以 `COMPLETED_WITH_ERRORS` 結束的執行後，`reconcile` 把已不存在的項目設為 `DELETED`，仍然存在的項目設為 `VERIFIED`，該項目在批准後被刪除。批准超過 1 小時的 `APPROVED` 項目，即使使用執行中的執行的 `claim`，也是 `NOT_APPROVED`（`approval not current`）；把批准時間設為剛剛之前的對照則為 `DELETED`。批准等待持續約 69 分鐘後，`ApprovalPendingAlarm` 變為 `ALARM`，通知已送達。在已刪除的路徑上透過 NFS 放置另一個檔案後再恢復，結果為 `EXISTS`，NFS 檔案的 SHA-256 沒有變化。把歸檔儲存貯體中的副本替換為內容不同的版本後再恢復，結果為 `RESTORE_MISMATCH`，`RestoreMismatchAlarm` 變為 `ALARM`。把原來的版本重新設為目前版本後，用 `"retryMismatched": true` 恢復，結果為 `RESTORE_VERIFIED`。用 `touch -d` 把 atime 設為 2020 年後，12 秒後和約 5 分鐘後的 `selection=ATIME` dry run 都選中了 2 個檔案 |
| 在確認核准簽章的檢查中各確認 1 次（2026-11-29，相同環境，`selection=MTIME`，`GLACIER`，無第二份副本，無 Fargate，256 KiB 的檔案，`ApprovalSigning=true`） | 已簽章的核准紀錄、刪除前的驗證、稽核工具，以及與 CloudTrail 的核對。詳見「[在 AWS 上的確認結果](#在-aws-上的確認結果)」 |
| 在補充檢查中各確認 1 次（2026-11-29 至 2026-11-30 UTC，除另有說明外為相同環境，`GLACIER`，`ApprovalSigning=true`，`ApprovalTimeoutHours=1`，除另有說明外 `MapConcurrency=1`） | 核准等待以 `States.Timeout` 結束，以及看門狗刪除殘留的任務權杖。`Standard` 和 `Bulk` 恢復。256 KiB 的 1,000 個檔案，`MapConcurrency` 為 1 和 10。從磁碟區快照讀取已刪除的檔案，以及刪除後歸還的容量。`touch -a` 約 10 秒後執行 10 次 `selection=ATIME`。替換、還原和刪除已簽章紀錄與帳本鏈頭項目。第 2 代 Multi-AZ、非 root 的 UNIX 使用者、使用本機 Windows 使用者的 NTFS 風格磁碟區。從 Access Point 到儲存貯體的 51 GiB 複製。詳見以下各節和「[在 AWS 上的確認結果](#在-aws-上的確認結果)」 |
| 在設定變更檢查中各確認 1 次（2026-12-06 UTC，ap-northeast-1，同一個第 1 代 `SINGLE_AZ_1` 檔案系統，128 MBps，ONTAP 9.19.1P4D1，UNIX 風格的磁碟區，除另有說明外 Access Point 使用者為 UNIX root，`ApprovalSigning=true`） | 沒有 Access Point 政策時的完整執行（同一帳戶，2 個 256 KiB 的檔案，`DEEP_ARCHIVE`）。透過此模式還原存放在 S3 Glacier Deep Archive 的 2 個 256 KiB 檔案，使用 `Standard` 和 `MapConcurrency` 4（1 次）：兩者皆為 `RESTORE_VERIFIED`（經 NFS 讀取的 SHA-256 與帳本一致），擁有者 0:1，模式 644，結果 `COMPLETED`。對 4 個 2 GiB 的檔案做 dry run（`GLACIER`），分別用 `MapConcurrency` 4 和 1，並用同一個磁碟區上的 NFSv3 探針測量延遲。從 SnapMirror 目的端（同一 SVM 內，`MirrorAllSnapshots`）還原，以及已刪除的檔案在目的端保留多久。加入 Active Directory 的 SVM（AWS Managed Microsoft AD，NTFS 風格的磁碟區）上的完整執行，以及網域控制站無法連線時的錯誤。用 `allowOversize: true` 對 51 GiB 的檔案進行選擇、雜湊計算、複製和核准後的刪除。2026-11-30 UTC 兩次 1,000 個檔案的執行的帳單（Cost Explorer）。詳情見以下各節 |
| 在匯入方向的確認中各確認 1 次（2026-12-07 UTC、ap-northeast-1、同一個第 1 代 `SINGLE_AZ_1` 檔案系統、128 MBps、ONTAP 9.19.1P4D1、新建的 UNIX 風格磁碟區、Access Point 使用者為 UNIX root、`ApprovalSigning=true`、`RestorePollMinutes=1`） | 不需核准與需要核准兩種方式匯入 S3 Standard 的 64 B 與 1 MiB 物件。核准被拒絕、由啟動者本人核准、核准逾時時都沒有任何複製。以 `Expedited` 匯入 S3 Glacier Flexible Retrieval 的 256 KiB 物件。Access Point 上已有相同鍵時的 `EXISTS`。帶 POSIX 中繼資料的物件，以及在 NFS 上執行 `reapply.sh`。以分段 SHA-256（不能當作整體值）存放的 10 MiB。超過 50 GiB（約 50.8 GiB）的物件，以及經 Fargate 處理的超過 5 GiB（約 5.08 GiB）的物件。詳見「[匯入的確認結果](#匯入的確認結果)」 |
### 環境與各步驟的結果
環境為 ap-northeast-1、FSx for ONTAP 第 1 代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX 安全樣式的磁碟區，Access Point 的檔案系統使用者為 UNIX root。執行日期為 2026-11-26（時間為日本標準時間），每個步驟只執行了 1 次。設定為 `selection=ATIME`、`GLACIER`、有第二份副本，Fargate 為 arm64 的 2 vCPU 和 8 GiB。資料為 6 個小檔案（3 個 64 B、3 個 8 MiB，所有者 1234:5678，模式 640，mtime 和 atime 為 2020-01-02）和 1 個 5,905,580,032 B 的檔案。
| 步驟 | 結果 | 耗時 |
|---|---|---|
| 1. 部署 | 成功 | |
| 2. dry run（`dryRun=true`） | 成功。7 個檔案全部 `VERIFIED`（SHA-256 一致 6 個，CRC64NVME 一致 1 個），第二份副本也是 `VERIFIED`。刪除 0 字節，NFS 上 7 個檔案全部保留 | 244 秒（含等待批准約 70 秒） |
| 3. 等待批准期間的改寫 | 在 NFS 上把 1 個檔案以相同大小覆寫 4 KiB（mtime 更新）。批准後變為 `CHANGED`（ETag 或大小不一致），沒有被刪除 | |
| 4. 正式執行（`dryRun=false`）與批准 | 6 個 `DELETED`，1 個 `CHANGED`。`bytesDeleted` 為 5,922,357,440。NFS 上 6 個檔案消失，只剩被改寫的 1 個 | 310 秒（到發出批准請求 172 秒，從批准到完成約 6 秒） |
| 5. 恢復（`tier=Expedited`，`days=1`） | 6 個 `RESTORED`（含 5.5 GiB）。6 個檔案的 SHA-256 都與步驟 1 之前在 NFS 上記錄的值一致。`CHANGED` 的 1 個不在物件內 | 287 秒（5 個小檔案約 2.5 分鐘，5.5 GiB 的 Fargate 複制用時 2 分 38 秒） |
| 6. 拒絕批准（`send-task-failure`） | 執行以 `REJECTED_OR_TIMED_OUT` 結束，3 個檔案仍為 `VERIFIED`。`deletedBy` 為空，NFS 上 3 個檔案都保留 | 16 秒 |
| 追加：在 Lambda 中對 5.3 GB（約 4.94 GiB）計算雜湊 | `VERIFIED`（SHA-256 與 NFS 的值一致），第二份副本也是 `VERIFIED` | `record` 函數 69.8 秒（設定記憶體 2048 MB，使用 152 MB） |
| 追加：重複提交恢復請求 | 第二次返回 HTTP 409 `RestoreAlreadyInProgress`。Step Functions 的 SDK 集成以 `S3.S3Exception` 返回 | |
之後已刪除全部資源，並透過讀回確認。
### 使用量（各執行 1 次，不是帳單）
| 執行 | 檔案數 | 耗時 | 狀態轉換（父 + 子 Map 執行） | Fargate 任務 |
|---|---|---|---|---|
| dry run | 7 | 244 秒 | 12 + 107 = 119 | 2 次（雜湊與複制 96 秒，第二份副本 35 秒） |
| 正式執行 | 7 | 310 秒 | 13 + 114 = 127 | 2 次（94 秒，35 秒） |
| 恢復 | 6 | 287 秒 | 4 + 103 = 107 | 1 次（156 秒） |
| 拒絕 | 3 | 16 秒 | 10 + 45 = 55 | 0 次 |
- Lambda 執行時間合計（CloudWatch。含失敗的呼叫，不含 4.94 GiB 的執行）：`select` 13 次 5.9 秒，`ontap_rest` 11 次 13.4 秒（失敗 2 次），`record` 17 次 11.7 秒，`ledger` 34 次 9.1 秒，`approval` 6 次 4.3 秒，`delete` 7 次 5.6 秒，`summarize` 5 次 5.1 秒，`restore` 26 次 9.2 秒
- Fargate 共 5 個任務，合計約 416 秒（2 vCPU、8 GiB、arm64）。DynamoDB（按需）讀取 68.5 RCU、寫入 74 WCU（全部執行合計）。本表中恢復的 Fargate 秒數（156 秒）與步驟表中 5.5 GiB 複製的用時（2 分 38 秒）相差 2 秒。各值的取得方式未作記錄，因此無法確定哪個正確
- 只在下面 1,000 個檔案的 2 次執行中測量了 S3 請求數。其他執行未測量（未啟用請求指標）
確認排除與批准的執行（2026-11-26，小檔案，開啟第二份副本，`MapConcurrency=2`）的狀態轉換，各執行 1 次；會隨檔案大小和路徑而變化。

| 執行 | 檔案數 | 耗時 | 狀態轉換（父 + 子 Map 執行） | 每個檔案 |
|---|---|---|---|---|
| dry run | 4 | 66 秒（含等待批准約 20 秒） | 12 + 60 = 72 | 18 |
| 正式執行（3 個已刪除，1 個 `CHANGED`） | 4 | 45 秒（含等待批准） | 14 + 64 = 78 | 19.5 |
| 恢復（Expedited，含核對，1 個 `EXISTS`） | 4 | 192 秒 | 4 + 52 = 56 | 14 |

256 KiB 的 1,000 個檔案，含核准的正式執行（2026-11-29 至 2026-11-30 UTC，`selection=MTIME`，`GLACIER`），每種設定執行 1 次。

| `MapConcurrency` | 從開始到核准請求 | 總耗時 |
|---|---|---|
| 1 | 36 分鐘 | 69 分 10 秒 |
| 10 | 3 分 37 秒 | 7 分 7 秒 |

每次執行中，`record`、`ledger`、`delete` 的 Lambda 呼叫各為 1,000 次。Access Point 的 CloudTrail 資料事件為 `GetObject` 2,000、`HeadObject` 3,000（`MapConcurrency` 為 10 的執行為 2,997，因為統計時有些記錄檔尚未送達）、`DeleteObject` 1,000、`CopyObject` 1,000（作為複製來源）、`ListObjects` 2。封存儲存貯體的請求指標為 PUT 約 1,012、HEAD 1,010 至 1,142、GET 1,007。帳單見「成本估算」。`MapConcurrency` 10 用 256 KiB 的檔案測量。大檔案在更高並行設定下的結果見「Performance Considerations」。
### 部署與運作的前提條件
範本和產生策略的指令碼是按滿足這些條件來編寫的。修改範本，或把設計遷移到其他機制時，請逐項確認。
| # | 條件 | 不滿足時的現象 | 本模式的處理 |
|---|---|---|---|
| 1 | 使用 `selection=ATIME` 時，歸檔狀態機的角色可以呼叫 ONTAP REST 函數 | 選擇階段失敗 | 角色具有 `lambda:InvokeFunction` |
| 2 | ONTAP REST 函數能夠處理 FSx for ONTAP 管理端點的證書（該證書不是由公共 CA 簽發） | 始終驗證 TLS 會因 `CERTIFICATE_VERIFY_FAILED` 失敗 | 參數 `OntapVerifySsl`（預設 `false`）。為 `false` 時，ONTAP 的憑證會透過不對對端進行認證的連線傳送（該路徑位於 VPC 內） |
| 3 | 把重複提交的恢復請求視為進行中的恢復。它返回 HTTP 409 `RestoreAlreadyInProgress`，Step Functions 的 SDK 集成把它以 `S3.S3Exception` 返回 | 與 `S3.RestoreAlreadyInProgressException` 的 `Catch` 不匹配，檔案失敗 | 捕獲 `S3.S3Exception`，送入等待完成的循環 |
| 4 | 狀態機的角色可以設定日誌目的地 | 部署因 `The state machine IAM Role is not authorized to access the Log Destination` 失敗 | 角色具有 `logs:CreateLogDelivery` 及相關權限 |
| 5 | `delete` 和 `restore` 函數具有 `s3:ListBucket`。對沒有該權限的呼叫者，對不存在的鍵執行 `HeadObject` 返回 403 而不是 404 | 刪除後的重試和 `reconcile` 因 403 失敗 | 在 IAM 和 Access Point 策略中都允許 `s3:ListBucket` |
| 6 | CloudWatch 告警可以發佈到經 KMS 加密的主題。金鑰策略和主題策略都需要允許 `cloudwatch.amazonaws.com` | 告警通知因 `CloudWatch Alarms is not authorized to perform: SNS:Publish` 失敗 | 兩個策略都包含該陳述式 |
| 7 | 狀態機的角色具有 `ecs:runTask.sync` 狀態所需的 `events:PutRule` 等權限。不使用 Fargate（`FargateImageUri` 為空）時，定義中仍含有這些狀態，因此在建立時會被檢查 | 部署因 `is not authorized to create managed-rule` 失敗 | 這些權限位於 `UseFargate` 條件之外 |
| 8 | 對加入 Active Directory 的 SVM 的 Access Point，資料操作需要能連到 AD 網域控制站 | 網域控制站無法連線時，約 3 至 5 分鐘後，對 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 會以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失敗，而不是 `AccessDenied`，`HeadBucket` 則在成功和 `409 Conflict` 之間交替（ONTAP 9.19.1P4D1，觀察到 2 次）。還原規則後，5 分鐘內操作恢復 | 此模式沒有專門的處理。保持通往網域控制站的路徑（安全群組）暢通。`HeadBucket` 成功不能證明網域控制站可連線 |
### 端到端執行中確認的行為
本模式的設計依賴這些行為。
- 在 `selection=ATIME` 下，本模式自身的讀取會更新 `accessed_time`。用 `dryRun=true` 執行一次後，計算雜湊的讀取使每個檔案的 atime 變為執行時間，因此用相同輸入執行 `dryRun=false` 可能不會選中任何檔案。以 0 個檔案結束的只有一次。在另一次 7 個檔案的執行中，dry run 之後沒有還原 atime 的記錄，緊接著的正式執行卻選中了 7 個檔案。原因尚未查明。若要在 dry run 之後立即對相同的候選正式執行，請使用 `selection=MTIME`（`LastModified` 不會因讀取而改變）。在 `touch -a` 約 10 秒後執行 `selection=ATIME` 的檢查，10 次中有 10 次都選中了 2 個檔案（候選為 0 的那 1 次沒有再現）。dry run 中的複製也會讀取檔案，因此 atime 會變成複製的時刻
- 關於 ETag，官方的說明和本環境的測量如下。官方頁面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 閱讀）寫道 "The ETag reflects changes only to the contents of an object, not its metadata"。在本環境的 1 次測量中，大小和 mtime 相同、內容不同的 3 個檔案返回了相同的 ETag。因此本模式認為，刪除前對 ETag 和大小的確認，無法發現大小和 mtime 都不變的內容變更。在等待批准期間，大小相同但 mtime 更新的改寫被檢測到了(包含 5.5 GiB 的 7 個檔案的執行的步驟 3，以及確認排除與批准的執行中的正式執行) [E-023]
- 透過 Access Point 刪除目錄中的最後一個檔案時，變空的上級目錄也會一併消失（在確認排除與批准的執行中確認）。恢復時的 `CopyObject` 會重新建立該目錄
- 恢復後的檔案擁有者為 0:1，模式為 644，修改時間為恢復的時間。在以 NFS 掛載了磁碟區的主機上，以 root 執行生成的 `reapply.sh` 後，恢復為原來的 uid、gid、mode、mtime（1234:5678、640、2020-01-02 03:04:05），內容的 SHA-256 沒有變化
- 當歸檔儲存桶中有 `CHANGED` 檔案的副本時，恢復狀態機也會選擇該檔案。如果 Access Point 上已有相同的鍵，則保留為 `EXISTS`，不覆蓋（在確認排除與批准的執行的恢復中確認過 1 次）
- 5.5 GiB 檔案的 `Expedited` 恢復請求被接受，並在約 4 分鐘內完成
- 未獲核准的執行在 `ApprovalTimeoutHours=1` 下，核准等待在 1 小時 0 分 11 秒後以 `States.Timeout` 結束，進入拒絕路徑的 `summarize`，以 `SUCCEEDED` 結束。項目保持 `VERIFIED`，檔案仍在磁碟區上，任務權杖參數已被 `summarize` 刪除
- 在核准等待期間被停止的執行留下了任務權杖。`watchdog` 函式在儲存 2 小時 14 分後（核准逾時 1 小時加 1 小時，排程每 15 分鐘一次）將其刪除。已由 CloudTrail 的 `DeleteParameter` 事件（由 `watchdog` 函式的角色執行）確認
- 在 `DeleteObject` 之前對磁碟區做快照，已刪除的檔案在 NFS 上可透過 `.snapshot/<name>/<path>` 讀取，在 Access Point 上可透過索引鍵 `.snapshot/<name>/<path>` 讀取。透過 NFS 用 `cp -p` 還原，擁有者、模式和 mtime 保持不變。透過 Access Point 從 `.snapshot/...` 索引鍵用 `CopyObject` 還原，擁有者為 Access Point 使用者（0:1、644），mtime 為複製的時刻。兩種方式的 SHA-256 都一致。
- 如果沒有在寫入檔案之後建立的快照，刪除 1 GiB 的檔案後，容量在 10 秒內歸還。有該快照時，快照用量為 1,253 MiB，超過了 1,024 MiB 的快照保留，約 229 MiB 溢出到磁碟區的已用空間。這與殘留約 240 MiB 已用空間相符
- 當 Access Point 的檔案系統使用者是非 root 的 UNIX 使用者（`pcuser`，uid 65534）時，該使用者所擁有目錄中的檔案被刪除。在 root 所有的 755 目錄中，複製成功，但 `DeleteObject` 回傳 `AccessDenied`，項目保持 `DELETING`，執行以 `SUCCEEDED` 結束，彙總結果為 `COMPLETED_WITH_ERRORS`，檔案仍在
- 在第 2 代 Multi-AZ（`MULTI_AZ_2`，1 個 HA 對，384 MBps，ONTAP 9.19.1P4D1）上，3 個檔案的封存、核准、刪除和 `Expedited` 恢復都成功，結果為 `RESTORE_VERIFIED`。在 NTFS 風格的磁碟區上（使用未加入 Active Directory 的工作群組 CIFS 伺服器的本機 Windows 使用者的 Access Point），3 個檔案的封存、刪除和 `Expedited` 恢復成功，SHA-256 與原檔案一致。
- 一個 51 GiB（54,760,833,024 B）的檔案用 `aws s3 cp` 從 Access Point 複製到一般用途儲存貯體（8 MiB 的 `UploadPartCopy` 共 6,528 個分段的分段複製），用時 3 分 9 秒，經過用戶端網卡的資料為 25 MB，副本的 SHA-256 一致。這不是透過該模式完成的；除非設定 `allowOversize`，該模式會排除超過 50 GiB 的檔案
- 沒有 Access Point 政策（`NoSuchAccessPointPolicy`）時，在同一帳戶內，僅用堆疊的 IAM 角色，核准、選擇、複製、`HeadObject` 和刪除都成功了（2 個 256 KiB 的檔案，`DEEP_ARCHIVE`，2026-12-06 UTC，1 次）。因此，`tools/render_access_point_policy.py` 產生的政策在同一帳戶內不是必要的，而是進一步收緊權限的附加限制
- SnapMirror 目的端（同一 SVM 內，政策 `MirrorAllSnapshots`，DP 磁碟區）。此模式刪除 3 個檔案之後，到下一次更新為止，目的端仍有這 3 個檔案。透過 NFS 用 `cp -p` 複製回去，擁有者、模式和 mtime 得以保留，SHA-256 一致。更新 1 次後，目的端的使用中檔案系統已沒有被刪除的檔案；前一個 SnapMirror 快照中仍有，較新的快照中沒有。因此在 `MirrorAllSnapshots` 下，被刪除的檔案只會在目的端保留到下下次更新，除非保留了包含該檔案的快照（保存庫，或在來源端保留的快照）。未嘗試保留政策（1 次）
- 加入 Active Directory 的 SVM（AWS Managed Microsoft AD，`FileSystemAdministratorsGroup` 為 "Domain Admins"，含中間的 OU，NTFS 風格的磁碟區，Access Point 使用者為網域使用者）：3 個檔案的封存、核准、刪除和 `Expedited` 還原成功，結果為 `RESTORE_VERIFIED`，SHA-256 一致。撤銷目錄控制站的安全群組上的全部輸入規則，使網域控制站無法連線後，操作在約 3 至 5 分鐘內仍然正常；之後，對該 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失敗，而不是 `AccessDenied`，`HeadBucket` 在成功和 `409 Conflict` 之間交替。同一檔案系統上未加入 AD 的 SVM 的 Access Point 仍然正常（對照）。還原規則後，5 分鐘內操作恢復。在一個工作階段中觀察到 2 次（ONTAP 9.19.1P4D1）
- 用 `allowOversize: true` 讓 51 GiB（54,760,833,024 B）的檔案通過了此模式（Fargate arm64，2 vCPU，8 GiB，`GLACIER`）。選擇、雜湊計算和複製在 Fargate 中完成，從開始到送出核准請求用了 13 分鐘。帳本中的 SHA-256 與透過 NFS 計算的 SHA-256 一致，封存儲存貯體中的物件長度相同並帶有 CRC64NVME，核准後變為 `DELETED`（1 次）。用 `Standard`（`GLACIER`）還原該檔案，從請求到還原完成約 3 小時 5 分鐘（1 次）
### 未確認的事項
- 收到 S3 的 HTTP 503 `SlowDown` 時的重試（執行中未發生）。S3 服務模型中沒有 `SlowDown` 錯誤類型，實際執行中見到的 2 個未建模錯誤（重複還原請求的 409 與前提條件不符的 412）都以 `S3.S3Exception` 傳回。因此 S3 SDK 整合的任務在 `S3.SlowDownException` 之外也重試 `S3.S3Exception`（412 也會最多重試 3 次，之後檔案變為 `CHANGED`）。原因類別：技術上困難（無法刻意觸發）
- `kms:Verify` 的節流。原因類別：技術上困難（需要超過 KMS 配額的請求速率）
- Windows 用戶端透過 SMB 存取。原因類別：範圍外（此模式不使用 SMB）
- SNS 和 Parameter Store 以外的核准管道。原因類別：範圍外（此模式未實作）
### 刪除前確認中殘留的寫入視窗
刪除前的確認中仍殘留一個寫入視窗。Access Point 的 `DeleteObject` 不支持條件刪除，因此在用 `HeadObject` 確認之後到刪除之前被改寫的情況無法檢測。該視窗相當於一次 API 呼叫往返。
## 處理流程
### 歸檔

![架構圖。AWS Step Functions 呼叫 AWS Lambda、AWS Fargate 與 Amazon DynamoDB，並請求核准。檔案從磁碟區經 S3 Access Points 複製到 S3 Glacier 儲存貯體，第二個儲存貯體為選用。](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[深色版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

輸入中 `olderThanDays` 為必填，`dryRun` 的預設值為 `true`。`RequireSeparateApprover=true`（預設）時，`dryRun=false` 的執行需要在 `requestedBy` 中填入啟動者主體的 ARN。
| 步驟 | 處理 | 實現 |
|---|---|---|
| 1. 選擇 | `MTIME`：Access Point `ListObjectsV2` 的 `LastModified`。`ATIME`：ONTAP REST API 的 `accessed_time`（VPC 內的 Lambda）。套用排除條件（下表） | `select`、`ontap_rest` |
| 2. 記錄 | 把大小、ETag、SHA-256、CRC64NVME，以及可取得時的 uid、gid、mode、mtime、atime 寫入帳本。5 GiB 以下用 Lambda，超出部分用 Fargate | `record`、Fargate 任務 |
| 3. 複製 | 5 GiB 以下用 SDK 整合的 `copyObject`（`SHA256`，把帳本的 ETag 作為 `CopySourceIfMatch`）。超出部分用 Fargate 的分段複製（`CRC64NVME`） | Step Functions、Fargate |
| 4. 核對 | 把儲存桶 `HeadObject`（`ChecksumMode=ENABLED`）的大小和校驗和與帳本比較。不一致則保留為 `MISMATCH`，並排除在刪除物件之外 | `ledger` |
| 5. 第二份副本（可選） | 從 Access Point 複製到同一區域的另一個儲存桶，並做同樣的核對。不一致則排除在刪除物件之外 | Step Functions、`ledger` |
| 6. 批准 | 把一致的清單寫入 `manifests/<runId>.json`，透過 SNS 通知，並用 `waitForTaskToken` 等待。只有一份副本時，以及檔案無法恢復時，通知中會說明 | `approval` |
| 7. 記錄批准 | 僅在 `dryRun=false` 時執行。批准者與啟動者相同時拒絕。否則把清單中的每個檔案在帳本中從 `VERIFIED` 改為 `APPROVED`，並寫入 `manifests/<runId>-approval.json` | `approval` |
| 8. 刪除 | 只處理帳本中為 `APPROVED` 的檔案。逐個檔案確認 ETag 和大小，相同則 `DeleteObject`，不同則保留為 `CHANGED` | `delete` |
| 9. 記錄 | `manifests/<runId>-result.json` 和 EMF 指標（件數、位元組數、排除數）。仍有 `DELETING` 或 `APPROVED` 項目時為 `COMPLETED_WITH_ERRORS` | `summarize` |
即使 `dryRun=true`，也會執行到第 6 步。也就是說會進行複製，並產生歸檔類別的儲存費用（有最短儲存期限）。試用時請把 `maxFiles` 設小。不會執行刪除。
帳本的狀態按 `SELECTED`、`RECORDED`、`COPIED`、`VERIFIED`、`APPROVED`、`DELETING`、`DELETED`、`RESTORED`、`RESTORE_VERIFIED` 的順序推進，中途的出口是 `CHANGED`、`MISMATCH`、`FAILED`、`SKIPPED_TOO_LARGE`、`RESTORE_MISMATCH` 和 `RESTORED_IN_BUCKET`。只有 `APPROVED` 的檔案（要求第二份副本時，還須完成第二份副本的核對）才能被刪除。

已使用過的 `runId` 是輸入錯誤。要繼續被中斷的執行，請給出相同的 `runId` 並加上 `"resume": true`（見下文「從中斷的刪除中恢復」）。歸檔鍵中包含 `runId`，因此 dry run 與正式執行，或改寫後的重新歸檔，不會互相覆蓋物件。沒有版本控制時，覆蓋會刪除先前的物件，在有最短儲存期限的類別中，這可能產生提前刪除費用。

選擇時排除的內容：

| 條件 | 預設 | 理由 |
|---|---|---|
| 超過 50 GiB | 被排除，並在帳本中記錄為 `SKIPPED_TOO_LARGE`。`allowOversize: true` 會將其納入 | 官方頁面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 閱讀）寫道 "Maximum object size is 50 GiB for uploads, but you can download objects larger than that"。恢復是透過 Access Point 寫入，因此更大的檔案不會複製到那裡。會請求 S3 Glacier 還原，帳本記錄 `RESTORED_IN_BUCKET`，由操作人員從儲存桶的鍵直接下載 [E-021] |
| 小於 `MinFileSizeBytes` | 131,072 位元組（128 KiB）。輸入的 `minSizeBytes` 可以更改 | 根據 [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)（2026-11-26 閱讀），Standard-IA 和 Glacier Instant Retrieval 每個物件至少按 128 KB 計費，Glacier Flexible Retrieval 和 Deep Archive 每個物件另加 40 KB 的中繼資料（32 KB 按該類別的費率，8 KB 按 Standard 的費率）。對小檔案來說，這比資料本身還大 |
| `ExcludePatterns`（glob）、`ExcludePrefixes` | `ExcludePatterns` 為下面的清單，`ExcludePrefixes` 為空 | 堆疊的值始終適用；輸入的 `excludePatterns` 和 `excludePrefixes` 只能追加。法律保全的前綴請放在這裡 |

請始終排除 Iceberg、Delta 或 Hive 資料表的資料檔案、執行中的資料庫的檔案，以及虛擬機器磁碟映像（`*.vmdk`、`*.vhd`、`*.qcow2` 等）。本模式逐個移動檔案，不瞭解資料表的中繼資料，也不知道哪個行程正在開啟檔案。請用資料表自身的功能（分離分割區、使快照過期）整理資料表，只以整理後剩下的路徑為物件。是否處於法律保全，由貴公司的法務部門決定，本模式不做此判斷。
`ExcludePatterns` 的預設值是起點而不是完整清單，列出的是容易造成實際事故的檔案類型。虛擬機器磁碟映像（`*.vmdk`、`*.vhd`、`*.vhdx`、`*.vdi`、`*.qcow2`）在虛擬機器開啟期間持續寫入，逐個檔案複製會得到損毀的副本。資料庫的資料和日誌檔案（SQL Server 的 `*.mdf`、`*.ndf`、`*.ldf`，MySQL InnoDB 的 `*.ibd`，Oracle 的 `*.dbf`）由資料庫開啟並寫入。資料表格式的中繼資料目錄（Delta 的 `_delta_log/`、Hudi 的 `.hoodie/`、Iceberg 的 `metadata/`）保存資料檔案的清單，只移動資料檔案會破壞資料表。比對區分大小寫（`*.VMDK` 不相符）。名為 `metadata/` 但不是 Iceberg 的目錄也會被排除。`*.parquet` 這類資料表的資料檔案不在預設值中，請加入適合您環境的模式。只有磁碟區上完全沒有這類檔案時，才可以設為空。
### 恢復
輸入為 `runId`，以及 `keys` 或 `prefix` 中的一個。可以指定 `tier`（預設 `Bulk`）和 `days`（預設 7）。
1. 在帳本中選擇 `DELETED` 的檔案。當歸檔儲存桶中有 `DELETING` 和 `CHANGED` 檔案的副本時，這些檔案也會被選中（以便恢復被中斷的刪除所留下的項目）
2. 如果 Access Point 上已存在相同的鍵，則保留為 `EXISTS`，不覆蓋
3. 對 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的物件請求 `RestoreObject`（S3 Glacier Instant Retrieval 不需要）
4. 完成等待採用輪詢（每隔 `RestorePollMinutes` 讀取 `HeadObject` 的 `Restore` 標頭，到 `RestoreMaxWaitHours` 時放棄）。不使用 EventBridge 的 `Object Restore Completed`。儲存桶的 EventBridge 通知已啟用，因此以後可以切換
5. 從儲存桶向 Access Point 執行 `CopyObject`（超過 5 GiB 用 Fargate）。帳本設為 `RESTORED`
6. 透過 Access Point 把恢復的檔案讀回，計算雜湊，與帳本的 SHA-256、CRC64NVME 和大小比較（超過 5 GiB 用 Fargate）。一致則為 `RESTORE_VERIFIED`，不一致則為 `RESTORE_MISMATCH`
7. 只針對 `RESTORE_VERIFIED` 的檔案，寫出用於重新設定屬性的指令碼 `manifests/<runId>-reapply.sh`

超過 50 GiB（Access Point 的上傳上限）的檔案，會請求 S3 Glacier 還原，還原完成後不複製到 Access Point。帳本變為 `RESTORED_IN_BUCKET`，原因記在 `restoreNote` 中。還原出的檔案位於封存儲存貯體的 `archiveKey`，用 `aws s3 cp s3://<封存儲存貯體>/<archiveKey> <儲存位置>` 下載（暫時副本在 `days` 指定的天數後消失）。最後一步（`reapply`）的結果中，只要有 `RESTORE_MISMATCH` 的檔案、仍為 `RESTORED` 而未核對的檔案、失敗或超過等待上限的檔案（`failed`）、僅還原到儲存桶的檔案（`restoredInBucketOnly`：儲存桶、`archiveKey`、`s3Uri`），`outcome` 就是 `COMPLETED_WITH_ERRORS`；都沒有時為 `COMPLETED`。已在 AWS 上確認 1 次（2026-12-06，ap-northeast-1，51 GiB 的檔案，`Standard`）。對已還原物件的還原在 1 分鐘內以 `RESTORED_IN_BUCKET` 結束，結果為 `COMPLETED_WITH_ERRORS`，`restoredInBucketOnly` 中提供 S3 URI。以 `aws s3 cp` 將該物件複製到 NFS 掛載的磁碟區耗時 420 秒，SHA-256 與原檔案一致。

恢復後的檔案，擁有者為 0:1，模式為 644，修改時間為恢復的時刻（上述環境中的確認）。原來的值無法透過 `CopyObject` 恢復。
`RESTORE_MISMATCH` 的檔案預設不會被選為恢復對象：Access Point 上的副本與帳本不一致，若直接選中會作為 `EXISTS` 保留。要重做時，在恢復輸入中加上 `"retryMismatched": true`（JSON 布林值）。只有此時，該 `runId` 的帳本目前為 `RESTORE_MISMATCH` 的項目才會被選中，並用儲存桶中的副本覆寫 Access Point 上不一致的副本。其他狀態的項目即使指定了該旗標，也不會覆寫既有檔案。覆寫之後，同樣的回讀會得到 `RESTORE_VERIFIED` 或 `RESTORE_MISMATCH`。

各階層的恢復等待（S3 Glacier Flexible Retrieval，每次執行 2 個 256 KiB 的檔案，`MapConcurrency=1`）：`Standard` 的第一個檔案在請求 3 小時 10 分後恢復，第二個在 6 小時 17 分後恢復。`Bulk` 的第一個檔案在請求 5 小時 28 分後恢復，第二個在 10 小時 54 分後恢復。恢復狀態機在 Map 內以 `MaxConcurrency` = `MapConcurrency` 對每個檔案發出恢復請求並等待完成。預設值 1 時，第二個檔案的恢復請求要等第一個檔案恢復後才送出，所以 N 個檔案的執行大約需要恢復時間的 N 倍。在這一行為改變之前，恢復等待較長的階層時請調高 `MapConcurrency`。該值也決定封存時的複製並行度。 單一 51 GiB（54,760,833,024 B）檔案的 `Standard` 還原（`GLACIER`），在請求約 3 小時 5 分鐘後完成（1 次）。對 S3 Glacier Deep Archive 中的 2 個 256 KiB 檔案，用 `Standard` 和 `MapConcurrency=4` 還原時（1 次），第一個檔案在請求約 8 小時 21 分鐘後還原，第二個在 5 分鐘後（`RestorePollMinutes=5` 的輪詢間隔）還原，兩者皆為 `RESTORE_VERIFIED`。因為 `MapConcurrency` 為 4，兩個還原請求在開始時一起送出，檔案之間沒有互相等待。
### 匯入

![架構圖。AWS Step Functions 請求核准；來源 S3 儲存貯體中的物件若在 S3 Glacier 則先還原，再經 S3 Access Points 複製到磁碟區並回讀。已存在的鍵不會被覆寫。](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[深色版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

匯入是把已經存放在通用儲存貯體中的物件，經由 Access Point 複製到 FSx for ONTAP 磁碟區的方向。它與歸檔相反，不刪除來源儲存貯體的物件，也不刪除 Access Point 上的檔案。複製的物件不是從帳本中選取，而是從來源儲存貯體的清單（`prefix`）或指定的鍵（`keys`）中選取。它是與歸檔、恢復分開的狀態機（堆疊輸出 `IngestStateMachineArn`），只有在部署時把來源儲存貯體名稱填入參數 `IngestSourceBucketName` 才會建立。輸入的 `sourceBucket` 必須與這一個儲存貯體相同，IAM 也僅限於讀取該儲存貯體。歸檔用儲存貯體不能作為來源。

| 輸入 | 必要 | 預設值 | 內容 |
|---|---|---|---|
| `runId` | 必要 | | 帳本的分類鍵。已使用過的 `runId` 會造成輸入錯誤 |
| `sourceBucket` | 必要 | | 與 `IngestSourceBucketName` 相同的儲存貯體 |
| `prefix` 或 `keys` | 二選一 | | 用於來源儲存貯體清單的前綴，或鍵的陣列。以 `/` 結尾的鍵（資料夾標記）會被排除 |
| `targetPrefix` | 選用 | 空 | 在 Access Point 上的存放位置。鍵為 `<targetPrefix><來源鍵>`（不會去掉 `prefix`） |
| `tier`、`days` | 選用 | `Bulk`、7 | S3 Glacier Flexible Retrieval 與 S3 Glacier Deep Archive 的還原。與恢復相同 |
| `requireApproval` | 選用 | `true` | JSON 布林值。字串 `"false"` 會造成輸入錯誤 |
| `requestedBy` | 需要核准且 `RequireSeparateApprover=true` 時必要 | | 啟動執行的主體的 ARN（自行宣告） |
| `maxFiles` | 選用 | 100 | 一次執行的上限。最大 1,000 |

`requireApproval` 的預設值是 `true`。省略時，執行會把清單寫入 `manifests/<runId>.json` 並等待人工核准，核准之前不複製任何內容。要跳過核准，請把 `"requireApproval": false` 作為 JSON 布林值傳入。

1. 列出來源儲存貯體（`keys` 使用 `HeadObject`），依物件把大小、ETag、儲存類別、整體檢查碼，以及 `file-owner`、`file-group`、`file-permissions`、`file-mtime` 中繼資料，以 `INGEST_LISTED` 記入帳本。項目帶有 `direction: INGEST`
2. `requireApproval: true` 時，使用與歸檔相同的 `approval` 函式、任務權杖、SNS 通知、`ApprovalValidityHours` 與 `ApprovalSigning` 請求核准。與啟動執行的主體相同的主體所作的核准是 `APPROVAL_REFUSED`。獲准的項目變為 `INGEST_APPROVED`，拒絕與逾時以 `REJECTED_OR_TIMED_OUT` 結束，兩者都不複製任何內容。`false` 時不等待，直接進入 3
3. 逐個物件確認：有核准時，該項目是目前執行設定的 `INGEST_APPROVED` 且在有效期間內。Access Point 上已有相同鍵時，記錄 `EXISTS`，不覆寫
4. 對 S3 Glacier Flexible Retrieval 與 S3 Glacier Deep Archive 的物件請求 `RestoreObject`，並每隔 `RestorePollMinutes` 確認是否完成（與恢復相同）
5. 超過 50 GiB 的物件不複製到 Access Point，帳本記為 `RESTORED_IN_BUCKET`（保留 `restoreNote` 與 `s3Uri`）。請用 `aws s3 cp s3://<來源儲存貯體>/<鍵> <NFS 掛載路徑>` 從儲存貯體複製
6. 來源物件帶有整體檢查碼（CRC64NVME，或單一分段上傳的 SHA-256）時，以該值作為期望值。沒有時（分段 SHA-256 是各分段值的組合，不能與檔案整體的 SHA-256 比較），`ingest` 函式在複製之前讀取來源並計算 SHA-256 與 CRC64NVME
7. 用 `CopyObject` 複製到 Access Point。清單時的 ETag 會作為 `CopySourceIfMatch` 傳入，所以清單之後來源發生變化就會失敗。超過 5 GiB 的使用 Fargate 的分段複製。帳本變為 `INGESTED`
8. 經由 Access Point 重新讀取，計算 SHA-256 與 CRC64NVME，並與期望值和大小比較。一致為 `INGEST_VERIFIED`，不一致為 `INGEST_MISMATCH`。超過 5 GiB 的由 Fargate 重新讀取

執行結束時會寫入 `manifests/<runId>-result.json`，輸出 EMF 指標（`IngestVerified`、`IngestMismatch`、`IngestExists`、`IngestBytesCopied`），發送通知，並刪除仍然保留的任務權杖。當所有物件都是 `INGEST_VERIFIED` 或 `EXISTS` 時 `outcome` 為 `COMPLETED`，其他情況為 `COMPLETED_WITH_ERRORS`。`INGEST_MISMATCH` 的檔案會留在 Access Point 上。該方向不刪除任何內容，是否移除請依結果自行判斷。

匯入的項目不會與歸檔的項目混在一起。項目帶有 `direction: INGEST`，狀態名稱（`INGEST_LISTED`、`INGEST_APPROVED`、`INGESTED`、`INGEST_VERIFIED`、`INGEST_MISMATCH`、`EXISTS`）不與歸檔的重疊，也不會變成 `APPROVED`，所以 `delete` 函式不會選中它。作為另一重保險，`delete` 函式會以 `NOT_APPROVED` 拒絕 `direction` 為 `INGEST` 的項目，恢復的選擇也會排除這類項目。

來源物件帶有 POSIX 中繼資料（`file-owner`、`file-group`、`file-permissions`、`file-mtime`，格式見 [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) 與 [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) 的指南）時，會為 `INGEST_VERIFIED` 的檔案寫入與恢復相同形式的 `manifests/<runId>-reapply.sh`。用法與「重新設定屬性」相同。模式只使用低 9 位元，不會沿用 setuid 等位元。沒有中繼資料時，擁有者為 Access Point 的檔案系統使用者（在該環境中為 0:1、模式 644，修改時間為複製的時間）。

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```
### 匯入的確認結果
環境為 2026-12-07（UTC）、ap-northeast-1、第 1 代 `SINGLE_AZ_1`（128 MBps）、ONTAP 9.19.1P4D1、為本次確認新建的 UNIX 風格磁碟區（Access Point 使用者為 UNIX root）、`ApprovalSigning=true`、`ApprovalTimeoutHours=1`、`RestorePollMinutes=1`、`MapConcurrency=1`。Fargate 為 arm64、2 vCPU、8 GiB。每個案例只執行了 1 次。耗時取自 Step Functions 執行歷程中的時間。

| 案例 | 結果 | 耗時 |
|---|---|---|
| `requireApproval: false`，S3 Standard 的 64 B 與 1 MiB | 2 個都是 `INGEST_VERIFIED`。期望值為來源的 CRC64NVME。經 NFS 讀取的 SHA-256 與來源檔案一致 | 整個執行 9.3 秒（每個檔案 1.9 秒與 2.4 秒） |
| 同樣 2 個物件，省略 `requireApproval`（預設 `true`） | 等待期間 Access Point 上的目標為 0 個，帳本為 `INGEST_LISTED`。啟動 27 秒後核准，2 個都是 `INGEST_VERIFIED` | 整個執行 38.1 秒（記錄核准 2.2 秒，複製與檢查 7.4 秒） |
| 拒絕核准（`send-task-failure`） | `REJECTED_OR_TIMED_OUT`。Access Point 上為 0 個，帳本維持 `INGEST_LISTED` | 從拒絕到結束 0.7 秒 |
| 與宣告為啟動者的主體相同的主體所作的核准 | `APPROVAL_REFUSED`。Access Point 上為 0 個，帳本維持 `INGEST_LISTED` | 從核准到結束 1.7 秒 |
| 核准逾時（`ApprovalTimeoutHours=1`） | 等待核准在請求 1 小時 0 分 0 秒後以 `States.Timeout` 結束，結果為 `REJECTED_OR_TIMED_OUT`。Access Point 上為 0 個，帳本維持 `INGEST_LISTED`。任務權杖參數已被刪除 | 從逾時到結束 1.6 秒（整個執行 3,602.5 秒） |
| S3 Glacier Flexible Retrieval 的 256 KiB，`tier: Expedited` | `Expedited` 被接受，無需改為 `Standard`。還原請求在執行開始 0.8 秒後發出。間隔 1 分鐘的第 1 次確認（61 秒後）尚未完成，第 2 次（122 秒後）完成，物件為 `INGEST_VERIFIED` | 整個執行 128.2 秒 |
| Access Point 上已有相同鍵（Access Point 上 64 B，來源為 128 B） | `EXISTS`。Access Point 上的檔案仍為 64 B。結果為 `COMPLETED` | 整個執行 5.0 秒 |
| 帶 POSIX 中繼資料（`file-owner` 1234、`file-group` 5678、`file-permissions` 0100640、`file-mtime` 2020-01-02 03:04:05 UTC） | `INGEST_VERIFIED` 與 `reapply.sh`。複製後立即在 NFS 上看到 0:1、模式 644。以 root 執行 `reapply.sh` 之後為 1234:5678、模式 640、修改時間 2020-01-02 03:04:05 UTC，SHA-256 不變 | 整個執行 5.9 秒 |
| 以分段 SHA-256 存放的 10 MiB（不能當作整體值） | 複製之前 `ingest` 函式讀取來源並計算 SHA-256 與 CRC64NVME（0.6 秒）。`INGEST_VERIFIED`。NFS 上的 SHA-256 與來源一致 | 整個執行 6.3 秒 |
| 54,525,952,000 B（約 50.8 GiB，S3 Standard） | `RESTORED_IN_BUCKET`。Access Point 上為 0 個。結果中有 `s3Uri`，`outcome` 為 `COMPLETED_WITH_ERRORS` | 整個執行 5.1 秒 |
| 5,452,595,200 B（約 5.08 GiB，S3 Standard，Fargate） | 複製與重新讀取都由 Fargate 完成。`INGEST_VERIFIED`。NFS 上的 SHA-256 與來源一致。擁有者 0:1，模式 644 | 整個執行 257.8 秒（複製任務 150 秒，重新讀取任務 102 秒） |

在本次確認中，用 `PutObject` 放入 S3 的新物件即使沒有指定檢查碼也帶有 CRC64NVME（`HeadObject` 的 `ChecksumType` 為 `FULL_OBJECT`）。因此，在複製之前讀取來源並計算的路徑只對分段 SHA-256 的 1 個物件執行過。
### 從中斷的刪除中恢復
Lambda 在刪除途中停止，或重試次數用盡，可能使帳本中的項目停留在 `DELETING` 或 `APPROVED`。結果中會以 `COMPLETED_WITH_ERRORS`、`stuckDeleting` 和 `notDeleted` 顯示，並觸發 `FilesStuckDeletingAlarm`。用相同的 `runId` 和 `"resume": true` 啟動歸檔狀態機，會執行 `reconcile`，按下表處理這些項目，然後對剩下的檔案請求新的批准。
| 帳本 | Access Point | 結果 |
|---|---|---|
| `DELETING` | 沒有檔案 | `DELETED`（刪除已經發生；`reconciled: true`） |
| `DELETING`、`APPROVED` | 檔案存在，ETag 和大小與帳本相同 | 回到 `VERIFIED`；刪除需要新的批准 |
| `DELETING`、`APPROVED` | 檔案存在，與帳本不同 | `CHANGED` |
| 任一 | 持有該項目的執行仍在進行 | 不處理 |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
需要找回停留在 `DELETING` 的項目時，由恢復狀態機從歸檔儲存桶的副本中恢復它。
## 批准操作
批准通知中不包含權杖。權杖在 AWS Systems Manager Parameter Store 的 SecureString（`/<stack>/approvals/<runId>`）中。批准的人是具有讀取該參數的權限和 `states:SendTaskSuccess` 權限的人。
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# 拒絕：
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
批准之後，`approval` 函數會把 `approver` 與啟動輸入中的 `requestedBy` 比較（`RequireSeparateApprover=true`，預設）。相同的主體會使執行以 `APPROVAL_REFUSED` 結束，不會把任何檔案標為 `APPROVED`。角色 ARN 和該角色的工作階段 ARN 視為同一個主體。否則清單中的每個檔案在帳本中成為 `APPROVED`，並記錄 `approvedBy`、`approvedAt` 和執行 ARN。`delete` 函數只刪除有這條記錄的檔案；直接呼叫它，也不會刪除沒有記錄的檔案。

`approver` 和 `requestedBy` 都是呼叫者自行申報的值。帳本的 `deletedBy` 取自它的 `approvedBy`。實際啟動和批准的主體記錄在 CloudTrail 的 `StartExecution` 和 `SendTaskSuccess` 事件中。若要按主體保證職責分離，請在 IAM 中分開啟動和批准的角色。 啟動者與批准者的比較，是對兩個自行申報的值的比較。它不強制由其他主體批准，本文件也不宣稱它能強制。事後的控制是 CloudTrail 的 `userIdentity`：核對執行 `StartExecution` 和 `SendTaskSuccess` 的主體。
### 批准的有效範圍與權杖的處理
`delete` 函數只刪除這樣的項目：帳本為 `APPROVED`，`approvalExecutionArn` 與目前的執行相同，且 `approvedAt` 在 `ApprovalValidityHours`（預設 24 小時）以內。批准之後停止執行會留下 `APPROVED` 項目，但它們與其他執行的 `claim` 不一致，因此直接呼叫 `delete` 函數也會得到 `NOT_APPROVED`。超過期限的批准同樣被拒絕。留下的項目由 `reconcile` 恢復為 `VERIFIED`。 即使 `claim` 是已停止的執行本身的 ARN（帳本中有記錄），只要該執行不是 `RUNNING`，也會被拒絕。無法讀取執行狀態時同樣拒絕。

任務權杖在批准成立時（`approval` 函數）、拒絕與啟動者相同主體的批准時，以及批准被拒絕、逾時或執行失敗之後（`summarize`）刪除。沒有到達 `summarize` 而殘留的權杖，由 `watchdog` 在超過批准逾時加 1 小時後刪除。權杖使用堆疊的客戶受管 KMS 金鑰（輸出 `ApprovalTokenKeyArn`）加密，因此讀取它需要 `ssm:GetParameter`，以及該金鑰的 `kms:Decrypt`。

批准者角色的 IAM 政策範例。IAM 無法為 `states:SendTaskSuccess` 和 `states:SendTaskFailure` 指定資源（[Step Functions 授權參考](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html)，2026-11-26 查閱） [E-024]，所以不能把它們限定在此狀態機的執行上。持有權杖的人就能回應該執行，因此能縮小的是讀取權杖的途徑。不要給這個角色授予 `StartExecution`。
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
## 核准紀錄的竄改偵測
帳本（ledger）與清單（manifest）是一般資料：能寫入資料表或儲存貯體的主體可以修改是誰核准了某次執行，或某個檔案的檢查碼是什麼，`delete` 函式會照這個修改去執行。`ApprovalSigning=true`（預設）時，每次被接受的核准都以 AWS KMS 非對稱金鑰簽署，並連結到上一個簽章，`delete` 函式在刪除前先驗證簽章。此設計延伸了兩種已公開的機制：[CloudTrail 日誌檔案完整性驗證](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)每小時對摘要檔案簽署，其簽章涵蓋上一個摘要的簽章（[自訂驗證](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)）；[AWS KMS 非對稱簽署](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)由金鑰政策決定誰能簽署，每次 [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) 呼叫都會記錄在 CloudTrail。它偵測變更，但不阻止變更，本模式不使用 S3 Object Lock 或任何其他保留設定。
### 簽署的內容、簽署的主體與驗證的主體
`approval` 函式接受核准後（在檢查核准者之後、把任何項目設為 `APPROVED` 之前），建構正規化的 JSON 承載（鍵依字典序、無空白、UTF-8、無浮點數），並以堆疊的金鑰（`ECC_NIST_P256`、`ECDSA_SHA_256`）對其 SHA-256 簽署。承載包含 `version`、`runId`、`executionArn`、`approver`、`requestedBy`、`approvedAt`（與寫入帳本的值相同）、`manifestKey`、`manifestSha256`（所存清單物件的 SHA-256）、`items`（帳本中記錄的 key、size、ETag、sha256、crc64nvme，依 key 排序）與 `prevSignature`。紀錄 `manifests/<runId>-approval-signed.json` 包含承載、`payloadSha256`、base64 的 `signature`、`keyId` 與 `signingAlgorithm`。每個已核准的帳本項目會帶上 `approvalSigKey` 與 `approvalPayloadSha256`。
`prevSignature` 是鏈頭的簽章，鏈頭即帳本項目 `#CHAIN`/`head`。鏈頭透過要求上一個簽章的條件式寫入來推進，因此兩個並行的核准不會接在同一個前驅之後；落敗的一方讀取新的鏈頭並重新簽署，最多 10 次，仍失敗則該核准失敗，沒有任何項目變為 `APPROVED`。同一核准的重試（Step Functions 會重試該任務）沿用第一次嘗試寫入的紀錄。已有來自其他執行或其他核准者的紀錄的 `runId` 會被拒絕。
| 操作 | 主體 | 強制方式 |
|---|---|---|
| `kms:Sign` | 僅 `approval` 函式的角色 | 金鑰政策。帳戶根的陳述式只列出管理類操作，不含 `kms:Sign`，因此無法透過 IAM 政策把簽署權限授予其他主體 |
| `kms:Verify`、`kms:GetPublicKey` | `delete` 函式的角色，以及已設定時的 `AuditPrincipalArn` | 金鑰政策，以及角色 IAM 政策中的相同權限 |
| 金鑰管理 | 帳戶根（修改金鑰政策、排定刪除） | CloudTrail 記錄 `PutKeyPolicy` 與 `ScheduleKeyDeletion` |
在 `DeleteObject` 之前（claim 與有效期檢查之後），`delete` 函式讀取項目指向的紀錄，用 `payload` 重新計算摘要，以堆疊的金鑰 ID 呼叫 `kms:Verify`（不使用檔案中的 `keyId`，因為它可以被修改），並把帳本項目與已簽署的項目比較：`approvedBy`、`approvedAt`、執行 ARN、`requestedBy`、大小、ETag 與檢查碼。紀錄缺失、`kms:Verify` 失敗（或無法連線）或任何不一致，都回傳 `NOT_APPROVED`（status 為 `approval signature invalid`），不刪除任何內容。`ApprovalSigning=false` 時不建立金鑰，兩個函式的行為與以前相同。
費用：一個非對稱 KMS 金鑰，每次核准一次 `Sign` 請求，`delete` 函式每被要求刪除一個檔案一次 `Verify` 請求（已驗證的紀錄在一次呼叫內快取，一次呼叫處理一個檔案）。此處不提供單價；請依所在區域與日期從 [AWS KMS 定價頁](https://aws.amazon.com/kms/pricing/)取得。在 AWS 上確認的內容見「[在 AWS 上的確認結果](#在-aws-上的確認結果)」。
### 執行稽核工具
`tools/verify_approval_chain.py` 列出所有 `*-approval-signed.json`，依 `approvedAt` 排序，驗證每個簽章，檢查每個 `prevSignature` 等於前一筆紀錄的簽章、最後一個簽章等於帳本中的鏈頭，並以目前儲存的清單重新計算 `manifestSha256`。它為每筆紀錄輸出一行 `OK` 或 `BREAK`，有任何斷裂則以結束碼 1 結束。它需要封存儲存貯體的 `s3:GetObject` 與 `s3:ListBucket`、帳本的 `dynamodb:GetItem` 以及 `kms:Verify`（使用 `--offline-public-key` 時不需要）。
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### 與 CloudTrail 的核對
簽章涵蓋的是帳本與清單，不是人。下列核對把紀錄與 CloudTrail 所見的內容連結起來：
1. 使用記錄 `SendTaskSuccess` 管理事件與 Access Point 的 S3 資料事件的追蹤，並啟用日誌檔案完整性驗證。
2. 定期執行 `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`。
3. 把帳本中的 `approvedBy` 與同一執行的 `SendTaskSuccess` 事件的 `userIdentity` 比較。
4. 把 `DELETED` 項目的數量與 `delete` 函式角色產生的 `DeleteObject` 事件數比較，把 `approval` 函式角色產生的 `kms:Sign` 事件數與已簽署紀錄的數量比較。
### 無法偵測的情況
- 能夠扮演 `approval` 函式角色的主體可以呼叫 `kms:Sign`，簽出新的有效紀錄。
- 整個帳戶被刪除時，紀錄、帳本與金鑰會一起消失。
- 變更是在該檔案下一次 `delete` 呼叫或下一次稽核時發現的，而不是變更發生的那一刻。
- `approver` 與 `requestedBy` 是呼叫方宣告的值；簽章固定了這些值，但不證明其真實。
- 帳本的鏈頭項目被刪除後，下一次核准會被受理，其檔案會被刪除，因為 `delete` 函式不檢查鏈是否連續。該紀錄的 `prevSignature` 為空，只有稽核工具會回報 `BREAK`
### 在 AWS 上的確認結果
環境：ap-northeast-1，2026-11-29，一個 `ApprovalSigning=true` 的堆疊，每次執行 2 或 3 個各 256 KiB 的檔案，封存儲存類別為 S3 Glacier Flexible Retrieval，NFS 磁碟區上的 FSx for ONTAP S3 Access Points。在確認拒絕的情形中，趁核准的執行仍在運作時直接呼叫了 `delete` 函式。
| 確認內容 | 結果 |
|---|---|
| 正常執行 | 寫入了已簽章的紀錄。對其 `payloadSha256` 執行 `aws kms verify --message-type DIGEST` 傳回 `SignatureValid: true`；全零的摘要傳回 `KMSInvalidSignatureException` |
| 核准後修改帳本的 `approvedBy` | `NOT_APPROVED`（`approval signature invalid`）；檔案留在磁碟區上 |
| 將已簽章紀錄中一個項目的 size 加 1 | 同樣被拒絕；檔案留存 |
| 刪除已簽章的紀錄 | 同樣被拒絕。放回紀錄後，同一檔案被刪除 |
| 稽核工具（`--key-id` 與 `--offline-public-key` 兩種方式） | 6 筆紀錄的鏈為 `OK`。修改中間的紀錄後輸出 `BREAK`（`payloadSha256 does not match the payload`），結束代碼為 1；前後紀錄為 `OK` |
| CloudTrail | 6 個 `SendTaskSuccess` 事件全部來自核准者，與 `approvedBy` 一致。`approval` 函式角色的 6 個 `kms:Sign` 事件對應 6 筆已簽章紀錄。`delete` 函式角色的 8 個 `DeleteObject` 資料事件對應 8 個 `DELETED` 項目，被拒絕的檔案沒有事件。`validate-logs` 回報資料事件追蹤的摘要檔案與日誌檔案有效 |
| 將一次執行的已簽章紀錄替換為另一次執行的有效紀錄的副本 | 稽核工具回報 `BREAK`（`prevSignature` 不是上一筆紀錄的簽章；鏈頭不同），結束碼 1。還原為較早的物件版本後回到 `OK` |
| 刪除帳本的鏈頭項目 | 稽核工具回報 `BREAK`（沒有鏈頭項目），結束碼 1 |
| 該刪除之後的下一次核准 | 被受理，其檔案被刪除（`delete` 函式不檢查鏈是否連續）。該紀錄的 `prevSignature` 為空，稽核工具對該紀錄回報了 `BREAK` |
`kms:Sign` 和 `SendTaskSuccess` 事件是從 CloudTrail 事件歷史記錄中讀取的，因為該帳戶中記錄管理事件的追蹤關閉了日誌檔案完整性驗證。核對的第 1 步需要開啟該驗證。
僅由單元測試（moto）涵蓋：修改帳本中的 `approvedAt`、size、ETag 或檢查碼，以另一把金鑰做出的簽章，`kms:Verify` 失敗或無法連線，`ApprovalSigning=false`，同時核准，以及移除中間或最後一筆紀錄。未測試：`kms:Verify` 的節流，以及 4 個檔案以上的執行。上表的最後 3 列於 2026-11-29 至 2026-11-30（UTC）在相同環境中確認。
## 重新設定屬性
恢復的最後會寫出 `manifests/<runId>-reapply.sh`。在透過 NFS 掛載了該磁碟區的主機上，以 root 身份執行。
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
指令碼只包含 `chown`、`chmod` 和 `touch -d`，帳本中的值按嚴格的格式檢查，鍵透過 shell 引用成為一個單詞。不符合格式的值會變成註釋，不會被執行。ONTAP REST API 能否設定所有者、組、模式和修改時間尚未確認，因此未實現這條路徑。
## 部署
### 前提
- Access Point 的別名和 ARN 兩者都需要（IAM 需要兩種形式。僅有別名的策略可以部署，但執行時會被拒絕）
- Access Point 策略。此堆疊不建立 Access Point（以參數接收既有的 Access Point），也不管理其策略，因此在部署後依下方步驟附加。未附加時，在同一帳戶內僅用堆疊的 IAM 角色也能通過（見「端到端執行中確認的行為」）。此政策是進一步收緊權限的附加限制，為了最小權限請附加它
- 歸檔用儲存桶的名稱（由堆疊建立。`DeletionPolicy: Retain`、Block Public Access、預設 SSE-S3、KMS 可選、啟用 EventBridge 通知、必須使用 TLS）
- 僅在使用 `selection=ATIME` 和屬性記錄時需要：VPC、子網、保存 ONTAP 憑據的金鑰、管理端點、磁碟區 UUID、`OntapVerifySsl`。FSx for ONTAP 管理端點的憑證不是由公共 CA 簽發，因此預設值為 `false`（不驗證）。此時 ONTAP 憑據會透過不對對端進行認證的連線發送（路徑在 VPC 內）。設為 `true` 時驗證失敗，執行在選擇階段停止（在實機上觀察到）。VPC 內的 Lambda 需要到 Secrets Manager 和 S3 的路徑（VPC 端點或 NAT）
- 僅在處理超過 5 GiB 的檔案時需要：放在 ECR 中的映像。Access Point 是 Internet-origin，因此 Fargate 的子網需要 NAT 閘道或公網 IP
- 已確認的通知訂閱。SNS 電子郵件訂閱在收件者點擊確認連結之前不會生效；沒有它，就沒有人會看到批准請求
- 僅在使用匯入時：來源通用儲存貯體的名稱（參數 `IngestSourceBucketName`）。堆疊的 IAM 僅限於對該儲存貯體的讀取與還原請求。SSE-KMS 的來源儲存貯體需要為匯入角色新增 `kms:Decrypt`，本範本不會新增
### 步驟
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # 替換每一個 <PLACEHOLDER>
sam build && sam deploy
```
部署之後，附加 Access Point 策略。該指令碼根據堆疊輸出中的角色 ARN 生成策略：只把 `s3:DeleteObject` 授予 `delete` 函數的角色，只把 `s3:PutObject` 授予恢復用的角色。 部署了匯入時，輸出中的兩個匯入角色也會包含在內（函式負責讀取與列出，狀態機負責寫入）。
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # no PendingConfirmation left
```
如果 Access Point 已有策略，這會取代它；請先合併現有的陳述式。
使用 Fargate 時，在儲存庫根目錄建置映像，推送到自己的 ECR 儲存庫，並指定給 `FargateImageUri`。
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
首次執行時，使用省略 `dryRun`（即為 `true`）的輸入。
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
要執行到刪除，請把 `"dryRun": false` 作為 JSON 布林值傳入，並在 `requestedBy` 中填入啟動者主體。字串 `"false"` 會成為輸入錯誤，不會執行刪除。
## 目錄結構
```
archive-verify-delete/
├── template.yaml                # SAM: bucket, ledger, 9 Lambda functions, 2 state machines, Fargate (optional), alarms
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```
領域邏輯（校驗和、輸入檢查、帳本、恢復後的核對）位於 [`shared/archive_verify/`](../../../shared/archive_verify/)，在 `shared/tests/` 中測試。對 Access Point 的讀寫都經過 `shared/s3ap_helper.py`。
## 本地測試
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
為了確認刪除判定被破壞時能夠被檢測到，用去掉 ETag 比較的樁程式碼把 `test_does_not_delete_when_etag_changed` 和 `test_does_not_delete_when_size_differs_but_etag_equal` 執行了 1 次，2 個測試都以 `assert 'DELETED' == 'CHANGED'` 失敗。批准記錄的檢查和 50 GiB 的排除是先寫測試的：在實作之前，對先前的程式碼執行了 1 次，分別以 `assert 'DELETED' != 'DELETED'` 和 `KeyError: 'skippedTooLarge'` 失敗。
## Success Metrics
### Outcome
把很少被讀取的檔案，經過核對和人的批准後轉移到 S3 Glacier 系列的類別，降低磁碟區的使用量。轉移後的檔案可以從帳本中查詢並恢復。
### Metrics
目標值由使用者決定。這裡不給出數值。
| 類別 | 指標 | 定義 |
|---|---|---|
| Business Outcome | 釋放的容量 | 執行前後磁碟區已用空間的差（整理快照之後）。`bytesDeleted`（`-result.json`）是已刪除檔案的總大小，不是釋放的空間：只要快照還在，磁碟區的使用量就不會下降，對於壓縮或去重的資料，釋放的空間也小於邏輯大小 |
| Business Outcome | 預期的每月儲存節省額 | （從容量池移出的 GB 數 × 價格差）−（歸檔類別的儲存費用、每個物件的額外開銷、取回費用）。價格見下文「成本估算」 |
| Technical KPI | 核對一致率 | `VERIFIED` ÷（`VERIFIED` + `MISMATCH`） |
| Technical KPI | 未刪除的件數 | `CHANGED`、`MISMATCH` 和 `FAILED` 的合計 |
| Technical KPI | 恢復核對一致率 | `RESTORE_VERIFIED` ÷（`RESTORE_VERIFIED` + `RESTORE_MISMATCH`） |
| Quality KPI | 未經批准而被刪除的件數 | 必須為 0。統計 `approvedBy` 或 `approvedAt` 為空的 `DELETED` 項目 |
| Cost KPI | 每次執行的 Lambda、Fargate、DynamoDB、S3 請求、狀態轉換和歸檔類別的儲存費用 | 用「成本估算」中的公式，根據實測的 `dryRun=true`（較小的 `maxFiles`）執行結果估算 |
| Go / No-Go | 技術面：在實際環境的執行中，所有已複製的檔案都變為 `VERIFIED`，有意製造的 `CHANGED` 檔案不會被刪除，啟動者的自我批准被拒絕，恢復的檔案為 `RESTORE_VERIFIED`。業務面：預期的節省額超過營運成本（批准的工作量、處理恢復請求）；恢復請求的受理窗口和目標回應時間（含該類別的恢復時間）已確定；使用者已被告知 | 在全部滿足之前，不要對正式環境磁碟區使用 `dryRun=false`。請先指定每一項由誰決定（資料所有者、批准者、營運負責人） |

PoC 的規劃和上線前的確認，見 FSx for ONTAP Adoption Playbook 的[上線前審查檢查清單](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md)和[遷移前盤點](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md)（均為日文）。就本模式的 PoC 而言，把 `maxFiles` 依次提高到 20、200、2,000，並記錄父執行的耗時、狀態轉換和 Fargate 秒數，即可得到每個檔案的值。 PoC 規劃表見 Playbook 的[在自己的環境中開始](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方)（日文）。
### Measurement Method
Step Functions 的執行歷史和日誌（`/aws/vendedlogs/states/<stack>-archive` 和 `-restore`，不含執行資料）、`manifests/<runId>-result.json`、`manifests/<runId>-approval.json`、CloudWatch 的 EMF 指標（`FilesVerified`、`FilesDeleted`、`FilesMismatch`、`FilesChanged`、`FilesFailed`、`FilesStuckDeleting`、`BytesVerified`、`BytesDeleted`、`RestoreVerified`、`RestoreMismatch`、`ApprovalPendingHours`）、帳本。

告警（全部發送到通知主題）：

| 告警 | 條件 |
|---|---|
| `ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm` | 5 分鐘內有 1 個以上失敗、逾時或被中止的執行 |
| `ApprovalPendingAlarm` | 批准請求的等待時間超過 `ApprovalAlarmHours`（預設 24） |
| `FilesStuckDeletingAlarm` | 有執行結束時仍有 `DELETING` 或 `APPROVED` 的項目 |
| `FilesMismatchAlarm` | 歸檔的副本不一致（`MISMATCH`） |
| `RestoreMismatchAlarm` | 恢復的檔案與帳本不一致 |
通知主題使用客戶管理的 KMS 金鑰加密。AWS 受管金鑰（`alias/aws/sns`）的金鑰策略無法編輯，而 EventBridge 和 CloudWatch 告警要向加密的主題發佈訊息，只能使用允許服務主體執行 `kms:GenerateDataKey*` 和 `kms:Decrypt` 的客戶管理金鑰（[Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html)，2026-11-26 閱讀）。第二次執行確認了 EventBridge 的失敗通知和告警通知都能送達。 [E-022]
## Performance Considerations
預設的並行度依據下面的 1 次測量。其餘是設計上的因素，沒有測量。
- 原始檔會被讀取 2 次。第 1 次是為計算雜湊而透過 Access Point 讀取，第 2 次是 `CopyObject` 在伺服器端讀取。會產生讀取請求費用，位於容量池中的資料還會產生容量池的讀取費用
- 並行度為 `MapConcurrency`（歸檔和恢復都預設為 1）。在 1 次測量中，1 個 Lambda 函數透過 Access Point 在 69.8 秒內讀取了 5.3 GB（約 4.94 GiB），單一串流約 76 MB/s，約為本環境 128 MBps 吞吐量容量的 60%。2 個串流約為 152 MB/s，超過該容量。每個檔案被讀取 2 次，而且同一個磁碟區還在為使用者提供服務，因此預設值為 1。大檔案在更高並行設定下的結果見下一項。256 KiB 的 1,000 個檔案，`MapConcurrency` 為 10 時總耗時 7 分 7 秒，短於 1 時的 69 分 10 秒。提高之前，請在執行期間觀察檔案系統的 `DataReadBytes` 和用戶端延遲
- 4 個 2 GiB 的檔案（`GLACIER`，做雜湊計算和複製的 dry run）與同一個磁碟區上的 NFSv3 探針（每 0.5 秒用 `O_DIRECT` 讀取 4 KiB、用 `O_DSYNC` 寫入 4 KiB）同時進行了測量（2026-12-06 UTC，第 1 代 `SINGLE_AZ_1`，128 MBps，每種設定 1 次）。兩次執行都讀取了 16 GiB，因為每個檔案會被讀取 2 次。`MapConcurrency` 為 4 時，雜湊計算和複製用了 1 分 19 秒，檔案系統的讀取在最繁忙的 1 分鐘達到約 286 MB/s，`NetworkThroughputUtilization` 最高 113 %，CPU 最高 43 %。探針的讀取延遲升至 p90 6.0 ms、p99 554 ms、最大 575 ms（閒置時 p50 為 0.9 ms）；寫入 p99 為 8.3 ms。`MapConcurrency` 為 1 時用了 4 分 30 秒，讀取約 72 MB/s，使用率最高 58 %，CPU 最高 18 %，探針讀取 p99 為 2.7 ms，最大 4.3 ms。在 128 MBps 的檔案系統上讀取大檔案時，把 `MapConcurrency` 調到 1 以上，可能使其他用戶端看到數百 ms 的讀取延遲。執行期間請觀察 `DataReadBytes`、`NetworkThroughputUtilization` 和用戶端延遲
- `LargeFileThresholdBytes` 的預設值 5 GiB 來自單次請求 `CopyObject` 的上限。以上述速度計算，Lambda 的 15 分鐘大約可以處理 63 GiB，但這只是 1 個資料點
- 清單會把 `ListObjectsV2` 的全部結果載入一個 Lambda 的記憶體。超過數百萬件時，請用 `prefix` 分開處理
- `selection=ATIME` 以深度優先遍歷目錄。掃描上限為 200,000 個項目（`ONTAP_SCAN_LIMIT`），超出時返回到中途為止的結果
- 恢復的等待時間由類別和 `tier` 決定。AWS 記載 S3 Glacier Deep Archive 在 Standard 下 12 小時以內，在 Bulk 下 48 小時以內。`RestoreMaxWaitHours` 的預設值為 72。對於等待時間長的類別，把 `RestorePollMinutes` 設大可以減少輪詢產生的狀態轉換。在實測的 `Standard` 和 `Bulk` 恢復中，第一個檔案分別用了 3 小時 10 分和 5 小時 28 分，預設的 `MapConcurrency` 為 1 時每個檔案的等待會累加（見恢復一節）。透過此模式做 `Standard` 還原時，S3 Glacier Deep Archive 的第一個檔案用了約 8 小時 21 分（`MapConcurrency` 4，見恢復一節）
- Fargate 任務受 `FargateTimeoutSeconds`（預設 7200 秒）限制。每個 Task 都有 `TimeoutSeconds`，逾時會重試
## 成本估算
帳單讀取的是 256 KiB 的 1,000 個檔案的 2 次執行（下表）。以下是用於估算的實測使用量，以及公開的每物件條件。
兩次執行中每個檔案的狀態轉換（各執行 1 次）：

| 執行 | 每個檔案的狀態轉換 | 來源 |
|---|---|---|
| 歸檔 dry run | 17（119 ÷ 7），18（72 ÷ 4） | 包含 5.5 GiB 的 7 個檔案的執行、確認排除與批准的執行 |
| 歸檔正式執行（含刪除） | 18（127 ÷ 7），19.5（78 ÷ 4） | 同上 |
| 恢復（`Expedited`；確認排除與批准的執行含核對） | 18（107 ÷ 6），14（56 ÷ 4） | 同上 |
等待時間長的類別，每次輪詢都會增加狀態轉換。
1,000 個檔案的執行的請求數見上面的用量一節。

1,000 個檔案的執行的帳單（2026-11-30 UTC 的整天，ap-northeast-1，Cost Explorer 的帳戶層級的值）。S3、Lambda、Step Functions 沒有資源層級的資料，因此這些值沒有與這 2 次執行關聯。同一天的其他 S3 請求包含其他工作的部分，未列出。

| 使用量類型 | 數量 | 費用 |
|---|---|---|
| Step Functions 狀態轉換 | 32,975 | $0.82 |
| 向 S3 Glacier Flexible Retrieval 的 PUT 請求 | 2,031 | $0.07 |
| Lambda | 每種使用量類型低於 $0.001 | 低於 $0.001 |

按每 1,000 個檔案計，狀態轉換約 $0.41（每個檔案約 16.5 次），向 Glacier 的 PUT 約 $0.035。儲存費用和最短儲存期限另計。自行估算時，請從價格頁面按所在區域和日期取單價。
每個物件的儲存條件（[Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)，2026-11-26 閱讀）：

| 類別 | 最短儲存期限 | 每個物件的額外開銷、最小計費大小 |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 天 | 最小計費物件大小 128 KB |
| S3 Glacier Flexible Retrieval | 90 天 | 40 KB 的中繼資料（32 KB 按該類別的費率，8 KB 按 S3 Standard 的費率） |
| S3 Glacier Deep Archive | 180 天 | 40 KB 的中繼資料（拆分相同） |
公式：每月費用 ≈ 檔案數 × 每個檔案的狀態轉換 × 每次轉換的價格 + Lambda 和 Fargate 的執行時間 × 價格 + 檔案數 ×（`CopyObject`、`HeadObject`、`DeleteObject` 等的請求價格）+（資料 + 檔案數 × 額外開銷）× 類別價格 + 恢復時的取回費用。價格請從 [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) 和 [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/) 按您的區域和日期取得；此處不寫價格。
## Governance Note
> 本模式提供技術架構方面的指導。它不是法律、合規或監管方面的建議。請組織諮詢合格的專業人士。
- 核對結果和批准是供人做最終判斷的輔助訊號。未使用 AI
- 本模式不滿足保留期限和不可變性的要求。因為沒有使用 Object Lock 等功能，所以有權限就可以刪除
- 輸出分類：帳本和清單包含檔案路徑、大小、雜湊、屬性。路徑中可能包含人名或患者、案件的識別碼，因此輸出預設帶有 `data_classification` 的 `RESTRICTED`（`shared/data_classification.py` 中的 "Restricted — Limited access"）。當資料本身的分類更嚴格時，請把 `DataClassification` 參數設為該分類。分類由您決定。檔案內容會進入歸檔用儲存桶，請按與原始資料相同的分類處理
- Human Review：每次執行都必須批准。沒有基於置信度的自動批准。預設情況下，啟動者和批准者為同一主體時，不會刪除任何檔案。這是對申報值的比較，不是主體的證明；事後的控制手段是 CloudTrail 的 `userIdentity`
- IAM：在 Access Point 上持有 `s3:DeleteObject` 的只有 `delete` 函數的角色，持有 `s3:PutObject` 的只有恢復狀態機和恢復用的 Fargate 任務角色。歸檔用的 Fargate 任務只負責複製，既不能刪除也不能覆蓋來源檔案。沒有任何主體可以刪除帳本項目 部署了匯入時，持有 Access Point 上 `s3:PutObject` 的主體中會增加匯入狀態機的角色。匯入不刪除任何內容。
- 審計：批准和刪除會記錄在帳本（`approvedBy`、`approvedAt`、`requestedBy`、`deletedBy`、`deletedAt`）、`manifests/<runId>-approval.json`，以及 Step Functions 的歷史和日誌中。只有在追蹤啟用了 S3 資料事件時，CloudTrail 才會記錄刪除。在核准與還原路徑的確認（2026-11-28）中，`resources.type` 選為 `AWS::S3::AccessPoint` 的追蹤記錄了 11 筆 `DeleteObject`，全部來自 `delete` 函式的角色
- 副本數：沒有第二份副本時，刪除之後歸檔儲存桶中的物件就是唯一的副本。批准通知中會說明這一點
## 限制與未確認事項
- 從 Access Point 直接複製到其他區域的儲存桶時返回了 `AccessDenied`（1 個 Access Point，1 次）。第二份副本僅以同一區域的儲存桶為物件
- 在 UNIX 樣式的磁碟區上確認。大小和 mtime 都不變的內容變更，無法透過 ETag 和大小的確認檢測到（參見「端到端執行中確認的行為」）。`chown` 是否會改變 ETag 尚未確認
- 屬性是透過目錄清單取得的。為了一個檔案要讀取整個父目錄，因此對大目錄會變慢
- 歸檔用儲存桶的版本控制不是 Object Lock。版本會保留，但有權限就可以刪除版本
- 超過 50 GiB 的檔案預設不會被選擇。用 `allowOversize: true` 納入時，還原時會請求 S3 Glacier 還原，但不複製到 Access Point，帳本為 `RESTORED_IN_BUCKET`；請從儲存桶的鍵直接下載
- `requestedBy` 和 `approver` 是申報的值。請用 IAM 和 CloudTrail 按主體檢查職責分離
- 匯入在一個堆疊中只針對一個來源儲存貯體（`IngestSourceBucketName`）。一次執行最多 1,000 個物件，清單的 `HeadObject` 由一個 Lambda 函式呼叫。沒有從中斷處繼續執行的機制；要再次匯入相同內容，請使用新的 `runId`。已複製的鍵會得到 `EXISTS`
- 匯入中未測量的內容（原因：技術上困難，或超出本次確認的範圍）：複本與來源不同時的 `INGEST_MISMATCH`（僅有單元測試，沒有刻意破壞複本的辦法）、SSE-KMS 的來源儲存貯體、S3 Glacier Deep Archive 以及 `Standard`、`Bulk` 層級、1,000 個物件的執行與 `MapConcurrency` 的變更、用 `tools/verify_approval_chain.py` 驗證匯入核准紀錄的簽章（所用主體不是 `AuditPrincipalArn`，已確認鏈首一致）、`ApprovalSigning=false` 時的匯入
## 相關文件
- [Architecture (EN)](docs/architecture.en.md)
- [S3 Access Points 相容性備忘](../../../docs/s3ap-compatibility-notes.md)
- [轉移到歸檔類別的 9 種機制的比較](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）

---

<!-- playbook-reading:start -->
## 上線前需要閱讀的內容

部署後才會遇到的限制如何轉化為設計決策，記錄在 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。同一內容放在兩處時，停止更新的那份會比已修正的那份留存更久。

- [資料活用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 透過存取點存取資料的限制（所有模式通用）
- [資料保護](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — 該模式的決策集中之處
- [建置](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 上線前通讀（所有模式通用）
<!-- playbook-reading:end -->
