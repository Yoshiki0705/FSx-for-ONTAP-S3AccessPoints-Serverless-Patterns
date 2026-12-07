# archive-verify-delete：仅用 S3 API 复制、核对，并在批准后删除的归档
🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | 简体中文 | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
📚 **文档**: [Architecture (EN)](docs/architecture.en.md) | [アーキテクチャ (JA)](docs/architecture.md)
## 概述

![两层结构图。归档方向：Amazon FSx for NetApp ONTAP 卷上的文件经 S3 Access Points 复制到 S3 存储桶，完成完整性检查和批准后删除原文件。导入方向：S3 存储桶中的对象经 S3 Access Points 复制到卷，不删除任何内容。](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[深色版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

本模式把 Amazon FSx for NetApp ONTAP（以下简称 FSx for ONTAP）卷上很少被读取的文件，转移到 S3 Glacier 系列的存储类别。文件的读取、写入和删除使用 S3 Access Points 的 S3 API，不为此挂载 NFS。但有两件事需要更多条件：按最后访问时间选择（`selection=ATIME`）和获取属性要使用 ONTAP REST API（VPC 内的 Lambda 函数、ONTAP 凭据、管理端点）；恢复后把所有者、模式和修改时间放回原值，则需要通过 NFS 挂载该卷的主机。
一个文件按下列顺序处理。在任何一步中条件不再成立的文件，会被排除在删除对象之外。
1. 在台账（DynamoDB 表）中记录大小、ETag、SHA-256 和 CRC64NVME
2. 指定存储类别，用 `CopyObject` 复制到归档用存储桶（键为 `<prefix><runId>/<original key>`）
3. 把存储桶返回的校验和与台账中的值进行比较
4. 由人批准一致文件的清单。批准会在台账中记录为 `APPROVED`；批准者与启动运行的主体相同时会被拒绝（默认；比较的是申报的值，不是主体的证明）
5. 确认 Access Point 的 ETag 和大小仍与台账相同后，只删除台账中为 `APPROVED` 的文件

恢复时，本模式先在台账中查找文件，在存储桶中请求恢复，等待完成后用 `CopyObject` 复制回 Access Point，然后把恢复的每个文件读回，与台账中的 SHA-256 和 CRC64NVME 比较。
本模式不使用 S3 Object Lock、S3 Glacier Vault Lock、AWS Backup Vault Lock、SnapLock 和快照锁定，模板中也没有写入。因为不设置保留期限，所以对归档用存储桶中的对象，只要有权限就可以删除。
本模式的前提，以及与其他方式的比较，见[转移到归档类别的 9 种机制的比较](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）。
## 已测量和未测量的内容
| 类别 | 内容 |
|---|---|
| 各组成部分已在实际环境中各确认 1 次（记录在上述比较资料中，2026-11-24 和 2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式卷，Access Point 用户为 UNIX root） | 给 `CopyObject` 指定 `ChecksumAlgorithm=SHA256` 后，存储桶的 `ChecksumSHA256` 为 `FULL_OBJECT`，与文件的 SHA-256 一致（最大 8 MiB）。5.5 GiB 的分段上传中 SHA-256 变为 `COMPOSITE`，CRC64NVME 为 `FULL_OBJECT` 且一致。使用旧 ETag 的 `--copy-source-if-match` 返回 `PreconditionFailed`。Access Point 的 `DeleteObject` 不支持 `If-Match`。在 Step Functions 的 SDK 集成中，可以把 Access Point 别名传给 `Bucket` |
| 在本仓库中确认 | 使用 moto 的单元测试，以及状态机和 IAM 结构的测试。未连接 AWS。下面「部署与运行的前提条件」中的权限和设置由测试确认 |
| 在包含 5.5 GiB 的 7 个文件的运行中各确认 1 次（2026-11-26，与上述相同的环境，`selection=ATIME`，`GLACIER`，7 个文件） | 通过 ONTAP REST API 按 `accessed_time` 选择，并获取 uid、gid、mode、mtime、atime（根是卷的根，路径开头没有斜杠；`unix_permissions` 以整数 `640` 返回）。Distributed Map 的 `ItemReader` 和 `ResultWriter`。用 Fargate 进行 5.5 GiB 的分段复制（带 `CopySourceIfMatch`，CRC64NVME 与台账一致）。在 Lambda 中对 5.3 GB（约 4.94 GiB）计算哈希（69.8 秒，配置内存 2048 MB，使用 152 MB）。第二份副本。批准后的删除。等待批准期间在 NFS 上改写的文件变为 `CHANGED`，没有被删除。拒绝批准后什么都没有被删除。用 `Expedited` 恢复（含 5.5 GiB），恢复的 6 个文件 SHA-256 一致（7 个文件中剩下的 1 个已被改写，既没有被删除也没有被恢复）。用 `reapply.sh` 恢复 uid、gid、mode、mtime |
| 在确认排除与批准的运行中各确认 1 次（2026-11-26，同一环境，`GLACIER`，开启第二份副本。dry run 使用 `selection=ATIME`，正式运行使用 `selection=MTIME`，属性来自 ONTAP REST。文件为 64 B 至 1 MiB，另有 1 个 51 GiB 的稀疏文件） | 包含 5.5 GiB 的 7 个文件的运行中没有的项目的确认。在 `maxFiles=50` 下，3 个 64 B 的文件和 1 个 131,071 B 的文件低于最小大小，131,073 B 的文件被保留。`*.vmdk` 和法律保留前缀被排除。51 GiB 的稀疏文件被记录为 `SKIPPED_TOO_LARGE`，没有被复制。重复使用的 `runId`，以及没有 `requestedBy` 的正式运行输入，都作为输入错误而停止。批准者 ARN 与启动者相同的批准以 `APPROVAL_REFUSED` 结束，没有任何删除。在没有批准的情况下直接调用 `delete` 函数，返回 `NOT_APPROVED` 且没有删除。批准者不同时，删除了 3 个文件，等待期间被改写的 1 个文件保留为 `CHANGED`。恢复后，3 个文件为 `RESTORE_VERIFIED`。告警已发布到 KMS 加密的主题 |
| 在确认直接调用的检查中各确认 1 次（2026-11-26，同一账户和 Access Point，`selection=MTIME`，`GLACIER`，无 Fargate，8 个 256 KiB 的文件，`MapConcurrency=1`） | 批准之后立即停止执行，留下了 `APPROVED` 条目。对这些条目直接调用 `delete` 函数，无论是用其他执行的 `claim`（`approval not current`），还是把已停止执行自身的 ARN 作为 `claim`（`claiming execution is not running`），都返回 `NOT_APPROVED`，没有任何删除。`reconcile` 把剩余的条目恢复为 `VERIFIED`。在运行中的执行里正常删除，所有已批准的条目都变为 `DELETED`。批准之后和拒绝之后，任务令牌的参数都已被删除。令牌使用堆栈的 KMS 密钥加密 |
| 在确认批准与恢复路径的检查中各确认 1 次（2026-11-28，同一环境，`GLACIER`，开启第二份副本，开启 Fargate，`ApprovalTimeoutHours=1`，`ApprovalValidityHours=1`，`ApprovalAlarmHours=1`） | 使用仅用于批准的临时 IAM 角色批准后，3 个文件（包含 5.5 GiB）变为 `DELETED`。与启动者相同主体的批准为 `APPROVAL_REFUSED`。在 CloudTrail 中，`SendTaskSuccess`（管理事件）的 `userIdentity`，在被接受的批准中是批准用的角色，在被拒绝的批准中是启动者。全部 11 条 `DeleteObject` 事件（`resources.type` 为 `AWS::S3::AccessPoint` 的数据事件跟踪）均来自 `delete` 函数的角色，`resources` 中包含 `AWS::FSx::Volume`、`AWS::S3::AccessPoint` 和 `AWS::S3::Object`。恢复 5.5 GiB 的文件时，复制和恢复后的验证在 Fargate 任务中运行，结果为 `RESTORE_VERIFIED`（SHA-256 与事先在 NFS 上记录的值一致）。用运行中的执行的 `claim` 重试删除，已经不存在的文件变为 `DELETED`（`already gone on retry`）。用 `"resume": true` 启动以 `COMPLETED_WITH_ERRORS` 结束的执行后，`reconcile` 把已不存在的条目设为 `DELETED`，仍然存在的条目设为 `VERIFIED`，该条目在批准后被删除。批准超过 1 小时的 `APPROVED` 条目，即使使用运行中的执行的 `claim`，也是 `NOT_APPROVED`（`approval not current`）；把批准时间设为刚刚之前的对照则为 `DELETED`。批准等待持续约 69 分钟后，`ApprovalPendingAlarm` 变为 `ALARM`，通知已送达。在已删除的路径上通过 NFS 放置另一个文件后再恢复，结果为 `EXISTS`，NFS 文件的 SHA-256 没有变化。把归档存储桶中的副本替换为内容不同的版本后再恢复，结果为 `RESTORE_MISMATCH`，`RestoreMismatchAlarm` 变为 `ALARM`。把原来的版本重新设为当前版本后，用 `"retryMismatched": true` 恢复，结果为 `RESTORE_VERIFIED`。用 `touch -d` 把 atime 设为 2020 年后，12 秒后和约 5 分钟后的 `selection=ATIME` dry run 都选中了 2 个文件 |
| 在确认批准签名的检查中各确认 1 次（2026-11-29，同一环境，`selection=MTIME`，`GLACIER`，无第二份副本，无 Fargate，256 KiB 的文件，`ApprovalSigning=true`） | 已签名的批准记录、删除前的验证、审计工具，以及与 CloudTrail 的核对。详见「[在 AWS 上的确认结果](#在-aws-上的确认结果)」 |
| 在补充检查中各确认 1 次（2026-11-29 至 2026-11-30 UTC，除另有说明外为同一环境，`GLACIER`，`ApprovalSigning=true`，`ApprovalTimeoutHours=1`，除另有说明外 `MapConcurrency=1`） | 批准等待以 `States.Timeout` 结束，以及看门狗删除残留的任务令牌。`Standard` 和 `Bulk` 恢复。256 KiB 的 1,000 个文件，`MapConcurrency` 为 1 和 10。从卷快照读取已删除的文件，以及删除后归还的容量。`touch -a` 约 10 秒后运行 10 次 `selection=ATIME`。替换、恢复和删除已签名记录与台账链头条目。第 2 代 Multi-AZ、非 root 的 UNIX 用户、使用本地 Windows 用户的 NTFS 风格卷。从 Access Point 到存储桶的 51 GiB 复制。详见以下各节和「[在 AWS 上的确认结果](#在-aws-上的确认结果)」 |
| 在配置变更检查中各确认 1 次（2026-12-06 UTC，ap-northeast-1，同一个第 1 代 `SINGLE_AZ_1` 文件系统，128 MBps，ONTAP 9.19.1P4D1，UNIX 风格的卷，除另有说明外 Access Point 用户为 UNIX root，`ApprovalSigning=true`） | 没有 Access Point 策略时的完整运行（同一账户，2 个 256 KiB 的文件，`DEEP_ARCHIVE`）。通过该模式恢复存放在 S3 Glacier Deep Archive 的 2 个 256 KiB 文件，使用 `Standard` 和 `MapConcurrency` 4（1 次）：两者均为 `RESTORE_VERIFIED`（经 NFS 读取的 SHA-256 与台账一致），所有者 0:1，模式 644，结果 `COMPLETED`。对 4 个 2 GiB 的文件做 dry run（`GLACIER`），分别用 `MapConcurrency` 4 和 1，并用同一个卷上的 NFSv3 探针测量延迟。从 SnapMirror 目标端（同一 SVM 内，`MirrorAllSnapshots`）恢复，以及已删除的文件在目标端保留多久。加入 Active Directory 的 SVM（AWS Managed Microsoft AD，NTFS 风格的卷）上的完整运行，以及域控制器不可达时的错误。用 `allowOversize: true` 对 51 GiB 的文件进行选择、哈希计算、复制和批准后的删除。2026-11-30 UTC 两次 1,000 个文件的运行的账单（Cost Explorer）。详情见以下各节 |
| 在导入方向的确认中各确认 1 次（2026-12-07 UTC、ap-northeast-1、同一个第 1 代 `SINGLE_AZ_1` 文件系统、128 MBps、ONTAP 9.19.1P4D1、新建的 UNIX 风格卷、Access Point 用户为 UNIX root、`ApprovalSigning=true`、`RestorePollMinutes=1`） | 无需批准和需要批准两种方式导入 S3 Standard 的 64 B 与 1 MiB 对象。批准被拒绝、由启动者本人批准、批准超时时都没有任何复制。以 `Expedited` 导入 S3 Glacier Flexible Retrieval 的 256 KiB 对象。Access Point 上已有相同键时的 `EXISTS`。带 POSIX 元数据的对象，以及在 NFS 上执行 `reapply.sh`。以分段 SHA-256（不能用作整体值）存放的 10 MiB。超过 50 GiB（约 50.8 GiB）的对象，以及经 Fargate 处理的超过 5 GiB（约 5.08 GiB）的对象。详见“[导入的确认结果](#导入的确认结果)” |
### 环境与各步骤的结果
环境为 ap-northeast-1、FSx for ONTAP 第 1 代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX 安全样式的卷，Access Point 的文件系统用户为 UNIX root。运行日期为 2026-11-26（时间为日本标准时间），每个步骤只运行了 1 次。配置为 `selection=ATIME`、`GLACIER`、有第二份副本，Fargate 为 arm64 的 2 vCPU 和 8 GiB。数据为 6 个小文件（3 个 64 B、3 个 8 MiB，所有者 1234:5678，模式 640，mtime 和 atime 为 2020-01-02）和 1 个 5,905,580,032 B 的文件。
| 步骤 | 结果 | 耗时 |
|---|---|---|
| 1. 部署 | 成功 | |
| 2. dry run（`dryRun=true`） | 成功。7 个文件全部 `VERIFIED`（SHA-256 一致 6 个，CRC64NVME 一致 1 个），第二份副本也是 `VERIFIED`。删除 0 字节，NFS 上 7 个文件全部保留 | 244 秒（含等待批准约 70 秒） |
| 3. 等待批准期间的改写 | 在 NFS 上把 1 个文件以相同大小覆盖写入 4 KiB（mtime 更新）。批准后变为 `CHANGED`（ETag 或大小不一致），没有被删除 | |
| 4. 正式运行（`dryRun=false`）与批准 | 6 个 `DELETED`，1 个 `CHANGED`。`bytesDeleted` 为 5,922,357,440。NFS 上 6 个文件消失，只剩被改写的 1 个 | 310 秒（到发出批准请求 172 秒，从批准到完成约 6 秒） |
| 5. 恢复（`tier=Expedited`，`days=1`） | 6 个 `RESTORED`（含 5.5 GiB）。6 个文件的 SHA-256 都与步骤 1 之前在 NFS 上记录的值一致。`CHANGED` 的 1 个不在对象内 | 287 秒（5 个小文件约 2.5 分钟，5.5 GiB 的 Fargate 复制用时 2 分 38 秒） |
| 6. 拒绝批准（`send-task-failure`） | 执行以 `REJECTED_OR_TIMED_OUT` 结束，3 个文件仍为 `VERIFIED`。`deletedBy` 为空，NFS 上 3 个文件都保留 | 16 秒 |
| 追加：在 Lambda 中对 5.3 GB（约 4.94 GiB）计算哈希 | `VERIFIED`（SHA-256 与 NFS 的值一致），第二份副本也是 `VERIFIED` | `record` 函数 69.8 秒（配置内存 2048 MB，使用 152 MB） |
| 追加：重复提交恢复请求 | 第二次返回 HTTP 409 `RestoreAlreadyInProgress`。Step Functions 的 SDK 集成以 `S3.S3Exception` 返回 | |
之后已删除全部资源，并通过回读确认。
### 使用量（各运行 1 次，不是账单）
| 运行 | 文件数 | 耗时 | 状态转换（父 + 子 Map 执行） | Fargate 任务 |
|---|---|---|---|---|
| dry run | 7 | 244 秒 | 12 + 107 = 119 | 2 次（哈希与复制 96 秒，第二份副本 35 秒） |
| 正式运行 | 7 | 310 秒 | 13 + 114 = 127 | 2 次（94 秒，35 秒） |
| 恢复 | 6 | 287 秒 | 4 + 103 = 107 | 1 次（156 秒） |
| 拒绝 | 3 | 16 秒 | 10 + 45 = 55 | 0 次 |
- Lambda 执行时间合计（CloudWatch。含失败的调用，不含 4.94 GiB 的运行）：`select` 13 次 5.9 秒，`ontap_rest` 11 次 13.4 秒（失败 2 次），`record` 17 次 11.7 秒，`ledger` 34 次 9.1 秒，`approval` 6 次 4.3 秒，`delete` 7 次 5.6 秒，`summarize` 5 次 5.1 秒，`restore` 26 次 9.2 秒
- Fargate 共 5 个任务，合计约 416 秒（2 vCPU、8 GiB、arm64）。DynamoDB（按需）读取 68.5 RCU、写入 74 WCU（全部运行合计）。本表中恢复的 Fargate 秒数（156 秒）与步骤表中 5.5 GiB 复制的用时（2 分 38 秒）相差 2 秒。各值的取得方式未作记录，因此无法确定哪个正确
- 只在下面 1,000 个文件的 2 次运行中测量了 S3 请求数。其他运行未测量（未启用请求指标）
确认排除与批准的运行中的状态转换（2026-11-26，小文件，开启第二份副本，`MapConcurrency=2`），各运行 1 次；会随文件大小和路径而变化。

| 执行 | 文件数 | 耗时 | 状态转换（父 + 子 Map 执行） | 每个文件 |
|---|---|---|---|---|
| dry run | 4 | 66 秒（含约 20 秒的批准等待） | 12 + 60 = 72 | 18 |
| 正式运行（删除 3 个，`CHANGED` 1 个） | 4 | 45 秒（含批准等待） | 14 + 64 = 78 | 19.5 |
| 恢复（Expedited，含核对，`EXISTS` 1 个） | 4 | 192 秒 | 4 + 52 = 56 | 14 |

256 KiB 的 1,000 个文件，含批准的正式运行（2026-11-29 至 2026-11-30 UTC，`selection=MTIME`，`GLACIER`），每种设置运行 1 次。

| `MapConcurrency` | 从开始到批准请求 | 总耗时 |
|---|---|---|
| 1 | 36 分钟 | 69 分 10 秒 |
| 10 | 3 分 37 秒 | 7 分 7 秒 |

每次运行中，`record`、`ledger`、`delete` 的 Lambda 调用各为 1,000 次。Access Point 的 CloudTrail 数据事件为 `GetObject` 2,000、`HeadObject` 3,000（`MapConcurrency` 为 10 的运行为 2,997，因为统计时有些日志文件尚未送达）、`DeleteObject` 1,000、`CopyObject` 1,000（作为复制源）、`ListObjects` 2。归档存储桶的请求指标为 PUT 约 1,012、HEAD 1,010 至 1,142、GET 1,007。账单见「费用估算」。`MapConcurrency` 10 用 256 KiB 的文件测量。大文件在更高并行度下的结果见「Performance Considerations」。
### 部署与运行的前提条件
模板和生成策略的脚本是按满足这些条件来编写的。修改模板，或把设计迁移到其他机制时，请逐项确认。
| # | 条件 | 不满足时的现象 | 本模式的处理 |
|---|---|---|---|
| 1 | 使用 `selection=ATIME` 时，归档状态机的角色可以调用 ONTAP REST 函数 | 选择阶段失败 | 角色具有 `lambda:InvokeFunction` |
| 2 | ONTAP REST 函数能够处理 FSx for ONTAP 管理端点的证书（该证书不是由公共 CA 签发） | 始终验证 TLS 会因 `CERTIFICATE_VERIFY_FAILED` 失败 | 参数 `OntapVerifySsl`（默认 `false`）。为 `false` 时，ONTAP 的凭据会通过不对对端进行认证的连接发送（该路径位于 VPC 内） |
| 3 | 把重复提交的恢复请求视为进行中的恢复。它返回 HTTP 409 `RestoreAlreadyInProgress`，Step Functions 的 SDK 集成把它以 `S3.S3Exception` 返回 | 与 `S3.RestoreAlreadyInProgressException` 的 `Catch` 不匹配，文件失败 | 捕获 `S3.S3Exception`，送入等待完成的循环 |
| 4 | 状态机的角色可以配置日志目标 | 部署因 `The state machine IAM Role is not authorized to access the Log Destination` 失败 | 角色具有 `logs:CreateLogDelivery` 及相关权限 |
| 5 | `delete` 和 `restore` 函数具有 `s3:ListBucket`。对没有该权限的调用方，对不存在的键执行 `HeadObject` 返回 403 而不是 404 | 删除后的重试和 `reconcile` 因 403 失败 | 在 IAM 和 Access Point 策略中都允许 `s3:ListBucket` |
| 6 | CloudWatch 告警可以发布到 KMS 加密的主题。密钥策略和主题策略都需要允许 `cloudwatch.amazonaws.com` | 告警通知因 `CloudWatch Alarms is not authorized to perform: SNS:Publish` 失败 | 两个策略都包含该语句 |
| 7 | 状态机的角色具有 `ecs:runTask.sync` 状态所需的 `events:PutRule` 等权限。不使用 Fargate（`FargateImageUri` 为空）时，定义中仍含有这些状态，因此在创建时会被检查 | 部署因 `is not authorized to create managed-rule` 失败 | 这些权限位于 `UseFargate` 条件之外 |
| 8 | 对加入 Active Directory 的 SVM 的 Access Point，数据操作需要能到达 AD 域控制器 | 域控制器不可达时，约 3 至 5 分钟后，对 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 会以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失败，而不是 `AccessDenied`，`HeadBucket` 则在成功和 `409 Conflict` 之间交替（ONTAP 9.19.1P4D1，观察到 2 次）。恢复规则后，5 分钟内操作恢复 | 该模式没有专门的处理。保持通往域控制器的路径（安全组）畅通。`HeadBucket` 成功不能证明域控制器可达 |
### 端到端运行中确认的行为
本模式的设计依赖于这些行为。
- 在 `selection=ATIME` 下，本模式自身的读取会更新 `accessed_time`。用 `dryRun=true` 运行一次后，计算哈希的读取使每个文件的 atime 变为运行时间，因此用相同输入运行 `dryRun=false` 可能不会选中任何文件。以 0 个文件结束的只有一次。在另一次 7 个文件的运行中，dry run 之后没有恢复 atime 的记录，紧随其后的正式运行却选中了 7 个文件。原因尚未查明。若要在 dry run 之后立即对相同的候选正式运行，请使用 `selection=MTIME`（`LastModified` 不会因读取而改变）。在 `touch -a` 约 10 秒后运行 `selection=ATIME` 的检查，10 次中有 10 次都选中了 2 个文件（候选为 0 的那 1 次没有再现）。dry run 中的复制也会读取文件，因此 atime 会变成复制的时刻
- 关于 ETag，官方的表述和本环境的测量如下。官方页面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 阅读）写道 "The ETag reflects changes only to the contents of an object, not its metadata"。在本环境的 1 次测量中，大小和 mtime 相同、内容不同的 3 个文件返回了相同的 ETag。因此本模式认为，删除前对 ETag 和大小的确认，无法发现大小和 mtime 都不变的内容变更。大小相同但在等待批准期间 mtime 更新的改写被检测到了(包含 5.5 GiB 的 7 个文件的运行的步骤 3，以及确认排除与批准的运行中的正式运行) [E-023]
- 通过 Access Point 删除目录中的最后一个文件时，变空的上级目录也会一并消失（在确认排除与批准的运行中确认）。恢复时的 `CopyObject` 会重新创建该目录
- 恢复后的文件所有者为 0:1，模式为 644，修改时间为恢复的时间。在通过 NFS 挂载了卷的主机上，以 root 运行生成的 `reapply.sh` 后，恢复为原来的 uid、gid、mode、mtime（1234:5678、640、2020-01-02 03:04:05），内容的 SHA-256 没有变化
- 当归档用存储桶中有副本时，恢复状态机也会选择保留为 `CHANGED` 的文件。如果 Access Point 上已存在该键，则保留为 `EXISTS`，不覆盖（在确认排除与批准的运行的恢复中确认过 1 次）
- 5.5 GiB 文件的 `Expedited` 恢复请求被接受，并在约 4 分钟内完成
- 未获批准的执行在 `ApprovalTimeoutHours=1` 下，批准等待在 1 小时 0 分 11 秒后以 `States.Timeout` 结束，进入拒绝路径的 `summarize`，以 `SUCCEEDED` 结束。条目保持 `VERIFIED`，文件仍在卷上，任务令牌参数已被 `summarize` 删除
- 在批准等待期间被停止的执行留下了任务令牌。`watchdog` 函数在保存 2 小时 14 分后（批准超时 1 小时加 1 小时，计划每 15 分钟一次）将其删除。已由 CloudTrail 的 `DeleteParameter` 事件（由 `watchdog` 函数的角色执行）确认
- 在 `DeleteObject` 之前对卷做快照，已删除的文件在 NFS 上可通过 `.snapshot/<name>/<path>` 读取，在 Access Point 上可通过键 `.snapshot/<name>/<path>` 读取。通过 NFS 用 `cp -p` 恢复，所有者、模式和 mtime 保持不变。通过 Access Point 从 `.snapshot/...` 键用 `CopyObject` 恢复，所有者为 Access Point 用户（0:1、644），mtime 为复制的时刻。两种方式的 SHA-256 都一致。
- 如果没有在写入文件之后创建的快照，删除 1 GiB 的文件后，容量在 10 秒内归还。有该快照时，快照用量为 1,253 MiB，超过了 1,024 MiB 的快照预留，约 229 MiB 溢出到卷的已用空间。这与残留约 240 MiB 已用空间相符
- 当 Access Point 的文件系统用户是非 root 的 UNIX 用户（`pcuser`，uid 65534）时，该用户所拥有目录中的文件被删除。在 root 所有的 755 目录中，复制成功，但 `DeleteObject` 返回 `AccessDenied`，条目保持 `DELETING`，执行以 `SUCCEEDED` 结束，汇总结果为 `COMPLETED_WITH_ERRORS`，文件仍在
- 在第 2 代 Multi-AZ（`MULTI_AZ_2`，1 个 HA 对，384 MBps，ONTAP 9.19.1P4D1）上，3 个文件的归档、批准、删除和 `Expedited` 恢复都成功，结果为 `RESTORE_VERIFIED`。在 NTFS 风格的卷上（使用未加入 Active Directory 的工作组 CIFS 服务器的本地 Windows 用户的 Access Point），3 个文件的归档、删除和 `Expedited` 恢复成功，SHA-256 与原文件一致。
- 一个 51 GiB（54,760,833,024 B）的文件用 `aws s3 cp` 从 Access Point 复制到通用存储桶（8 MiB 的 `UploadPartCopy` 共 6,528 个分段的分段复制），用时 3 分 9 秒，经过客户端网卡的数据为 25 MB，副本的 SHA-256 一致。这不是通过该模式完成的；除非设置 `allowOversize`，该模式会排除超过 50 GiB 的文件
- 没有 Access Point 策略（`NoSuchAccessPointPolicy`）时，在同一账户内，仅用堆栈的 IAM 角色，批准、选择、复制、`HeadObject` 和删除都成功了（2 个 256 KiB 的文件，`DEEP_ARCHIVE`，2026-12-06 UTC，1 次）。因此，`tools/render_access_point_policy.py` 生成的策略在同一账户内不是必需的，而是进一步收紧权限的附加限制
- SnapMirror 目标端（同一 SVM 内，策略 `MirrorAllSnapshots`，DP 卷）。该模式删除 3 个文件之后，到下一次更新为止，目标端仍有这 3 个文件。通过 NFS 用 `cp -p` 复制回去，所有者、模式和 mtime 得以保留，SHA-256 一致。更新 1 次后，目标端的活动文件系统中已没有被删除的文件；前一个 SnapMirror 快照中仍有，较新的快照中没有。因此在 `MirrorAllSnapshots` 下，被删除的文件只会在目标端保留到下下次更新，除非保留了包含该文件的快照（保管库，或在源端保留的快照）。未尝试保留策略（1 次）
- 加入 Active Directory 的 SVM（AWS Managed Microsoft AD，`FileSystemAdministratorsGroup` 为 "Domain Admins"，含中间的 OU，NTFS 风格的卷，Access Point 用户为域用户）：3 个文件的归档、批准、删除和 `Expedited` 恢复成功，结果为 `RESTORE_VERIFIED`，SHA-256 一致。撤销目录控制器的安全组上的全部入站规则，使域控制器不可达后，操作在约 3 至 5 分钟内仍然正常；之后，对该 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失败，而不是 `AccessDenied`，`HeadBucket` 在成功和 `409 Conflict` 之间交替。同一文件系统上未加入 AD 的 SVM 的 Access Point 仍然正常（对照）。恢复规则后，5 分钟内操作恢复。在一个会话中观察到 2 次（ONTAP 9.19.1P4D1）
- 用 `allowOversize: true` 让 51 GiB（54,760,833,024 B）的文件通过了该模式（Fargate arm64，2 vCPU，8 GiB，`GLACIER`）。选择、哈希计算和复制在 Fargate 中完成，从开始到发出批准请求用了 13 分钟。账本中的 SHA-256 与通过 NFS 计算的 SHA-256 一致，归档存储桶中的对象长度相同并带有 CRC64NVME，批准后变为 `DELETED`（1 次）。用 `Standard`（`GLACIER`）恢复该文件，从请求到恢复完成约 3 小时 5 分钟（1 次）
### 未确认的事项
- 收到 S3 的 HTTP 503 `SlowDown` 时的重试（运行中未发生）。S3 服务模型中没有 `SlowDown` 错误类型，实际运行中见到的 2 个未建模错误（重复恢复请求的 409 与前提条件不满足的 412）都以 `S3.S3Exception` 返回。因此 S3 SDK 集成的任务在 `S3.SlowDownException` 之外也重试 `S3.S3Exception`（412 也会最多重试 3 次，之后文件变为 `CHANGED`）。原因类别：技术上困难（无法有意触发）
- `kms:Verify` 的限流。原因类别：技术上困难（需要超过 KMS 配额的请求速率）
- Windows 客户端通过 SMB 访问。原因类别：范围外（该模式不使用 SMB）
- SNS 和 Parameter Store 以外的批准渠道。原因类别：范围外（该模式未实现）
### 删除前确认中残留的写入窗口
删除前的确认中仍残留一个写入窗口。Access Point 的 `DeleteObject` 不支持条件删除，因此在用 `HeadObject` 确认之后到删除之前被改写的情况无法检测。该窗口相当于一次 API 调用往返。
## 处理流程
### 归档

![结构图。AWS Step Functions 调用 AWS Lambda、AWS Fargate 和 Amazon DynamoDB，并请求批准。文件从卷经 S3 Access Points 复制到 S3 Glacier 存储桶，第二个存储桶可选。](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[深色版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

`olderThanDays` 为必填，`dryRun` 的默认值为 `true`。当 `RequireSeparateApprover=true`（默认）时，`dryRun=false` 的运行需要在 `requestedBy` 中给出启动主体的 ARN。
| 步骤 | 处理 | 实现 |
|---|---|---|
| 1. 选择 | `MTIME`：Access Point `ListObjectsV2` 的 `LastModified`。`ATIME`：ONTAP REST API 的 `accessed_time`（VPC 内的 Lambda）。应用排除条件（见下表） | `select`、`ontap_rest` |
| 2. 记录 | 把大小、ETag、SHA-256、CRC64NVME，以及可获取时的 uid、gid、mode、mtime、atime 写入台账。5 GiB 以下用 Lambda，超出部分用 Fargate | `record`、Fargate 任务 |
| 3. 复制 | 5 GiB 以下用 SDK 集成的 `copyObject`（`SHA256`，把台账的 ETag 作为 `CopySourceIfMatch`）。超出部分用 Fargate 的分段复制（`CRC64NVME`） | Step Functions、Fargate |
| 4. 核对 | 把存储桶 `HeadObject`（`ChecksumMode=ENABLED`）的大小和校验和与台账比较。不一致则保留为 `MISMATCH`，并排除在删除对象之外 | `ledger` |
| 5. 第二份副本（可选） | 从 Access Point 复制到同一区域的另一个存储桶，并做同样的核对。不一致则排除在删除对象之外 | Step Functions、`ledger` |
| 6. 批准 | 把一致的清单写入 `manifests/<runId>.json`，通过 SNS 通知，并用 `waitForTaskToken` 等待。只有一份副本时，以及文件无法恢复时，通知中会写明 | `approval` |
| 7. 记录批准 | 仅在 `dryRun=false` 时执行。批准者与启动者相同则拒绝。否则在台账中把清单中的每个文件从 `VERIFIED` 改为 `APPROVED`，并写入 `manifests/<runId>-approval.json` | `approval` |
| 8. 删除 | 仅限台账中为 `APPROVED` 的文件。逐个文件确认 ETag 和大小，相同则 `DeleteObject`，不同则保留为 `CHANGED` | `delete` |
| 9. 记录 | `manifests/<runId>-result.json` 和 EMF 指标（件数、字节数、排除数）。仍有 `DELETING` 或 `APPROVED` 的条目时为 `COMPLETED_WITH_ERRORS` | `summarize` |
即使 `dryRun=true`，也会执行到第 6 步。也就是说会进行复制，并产生归档类别的存储费用（有最短存储期限）。试用时请把 `maxFiles` 设小。不会执行删除。
台账的状态按 `SELECTED`、`RECORDED`、`COPIED`、`VERIFIED`、`APPROVED`、`DELETING`、`DELETED`、`RESTORED`、`RESTORE_VERIFIED` 的顺序推进，中途的出口是 `CHANGED`、`MISMATCH`、`FAILED`、`SKIPPED_TOO_LARGE`、`RESTORE_MISMATCH` 和 `RESTORED_IN_BUCKET`。只有 `APPROVED` 的文件（要求第二份副本时，还须其第二份副本也已核对）才能被删除。

已使用过的 `runId` 会成为输入错误。要继续中断的运行，请给出相同的 `runId` 并加上 `"resume": true`（见下文“从中断的删除中恢复”）。归档键中带有 `runId`，因此 dry run 与正式运行之间，或改写后的重新归档，都不会互相覆盖对象。未启用版本控制时，覆盖会删除先前的对象，在有最短存储期限的类别中，这可能产生提前删除费用。

选择时排除的内容：

| 条件 | 默认 | 原因 |
|---|---|---|
| 超过 50 GiB | 排除，并在台账中记录为 `SKIPPED_TOO_LARGE`。`allowOversize: true` 会将其包含在内 | 官方页面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 阅读）写道 "Maximum object size is 50 GiB for uploads, but you can download objects larger than that"。恢复是通过 Access Point 写入的，因此更大的文件不会复制到那里。会请求 S3 Glacier 恢复，台账记录 `RESTORED_IN_BUCKET`，由操作人员从存储桶的键直接下载 [E-021] |
| 小于 `MinFileSizeBytes` | 131,072 字节（128 KiB）。可用输入的 `minSizeBytes` 更改 | 根据[Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)（2026-11-26 阅读），Standard-IA 和 Glacier Instant Retrieval 每个对象至少按 128 KB 计费，Glacier Flexible Retrieval 和 Deep Archive 每个对象另加 40 KB 的元数据（32 KB 按该类别的价格，8 KB 按 Standard 的价格）。对小文件来说，这比数据本身还大 |
| `ExcludePatterns`（glob）、`ExcludePrefixes` | `ExcludePatterns` 为下面的列表，`ExcludePrefixes` 为空 | 堆栈的值始终适用；输入的 `excludePatterns` 和 `excludePrefixes` 只能追加。请把法律保留的前缀放在这里 |

Iceberg、Delta 或 Hive 表的数据文件、运行中的数据库的文件、虚拟机磁盘镜像（`*.vmdk`、`*.vhd`、`*.qcow2` 等）一律排除。本模式逐个文件移动，不了解表的元数据，也不了解持有文件打开状态的进程。请用表自身的功能（分离分区、让快照过期）整理表，只以整理后剩下的路径为对象。是否处于法律保留，由贵方的法务部门判断，本模式不做这个判断。
`ExcludePatterns` 的默认值是起点而不是完整列表，列出的是容易造成实际事故的文件类型。虚拟机磁盘镜像（`*.vmdk`、`*.vhd`、`*.vhdx`、`*.vdi`、`*.qcow2`）在虚拟机打开期间持续写入，逐个文件复制会得到损坏的副本。数据库的数据和日志文件（SQL Server 的 `*.mdf`、`*.ndf`、`*.ldf`，MySQL InnoDB 的 `*.ibd`，Oracle 的 `*.dbf`）由数据库打开并写入。表格式的元数据目录（Delta 的 `_delta_log/`、Hudi 的 `.hoodie/`、Iceberg 的 `metadata/`）保存数据文件的清单，只移动数据文件会破坏表。匹配区分大小写（`*.VMDK` 不匹配）。名为 `metadata/` 但不是 Iceberg 的目录也会被排除。`*.parquet` 这类表的数据文件不在默认值中，请添加适合您环境的模式。只有卷上完全没有这类文件时，才可以设为空。
### 恢复
输入为 `runId`，以及 `keys` 或 `prefix` 中的一个。可以指定 `tier`（默认 `Bulk`）和 `days`（默认 7）。
1. 在台账中选择 `DELETED` 的文件。当归档用存储桶中有副本时，`DELETING` 和 `CHANGED` 的文件也会被选择（因此可以恢复中断的删除所留下的条目）
2. 如果 Access Point 上已存在相同的键，则保留为 `EXISTS`，不覆盖
3. 对 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的对象请求 `RestoreObject`（S3 Glacier Instant Retrieval 不需要）
4. 完成等待采用轮询（每隔 `RestorePollMinutes` 读取 `HeadObject` 的 `Restore` 头，到 `RestoreMaxWaitHours` 时放弃）。不使用 EventBridge 的 `Object Restore Completed`。存储桶的 EventBridge 通知已启用，因此以后可以切换
5. 从存储桶向 Access Point 执行 `CopyObject`（超过 5 GiB 用 Fargate）。台账设为 `RESTORED`
6. 通过 Access Point 把恢复的文件读回，计算哈希，并与台账中的 SHA-256、CRC64NVME 和大小比较（超过 5 GiB 用 Fargate）。一致为 `RESTORE_VERIFIED`，不一致为 `RESTORE_MISMATCH`
7. 仅针对 `RESTORE_VERIFIED` 的文件，写出用于重新设置属性的脚本 `manifests/<runId>-reapply.sh`

超过 50 GiB（Access Point 的上传上限）的文件，会请求 S3 Glacier 恢复，恢复完成后不复制到 Access Point。台账变为 `RESTORED_IN_BUCKET`，原因记在 `restoreNote` 中。恢复出的文件位于归档存储桶的 `archiveKey`，用 `aws s3 cp s3://<归档存储桶>/<archiveKey> <保存位置>` 下载（临时副本在 `days` 指定的天数后消失）。最后一步（`reapply`）的结果中，只要有 `RESTORE_MISMATCH` 的文件、仍为 `RESTORED` 而未核对的文件、失败或超过等待上限的文件（`failed`）、仅恢复到存储桶的文件（`restoredInBucketOnly`：存储桶、`archiveKey`、`s3Uri`），`outcome` 就是 `COMPLETED_WITH_ERRORS`；都没有时为 `COMPLETED`。已在 AWS 上确认 1 次（2026-12-06，ap-northeast-1，51 GiB 的文件，`Standard`）。对已恢复对象的恢复在 1 分钟内以 `RESTORED_IN_BUCKET` 结束，结果为 `COMPLETED_WITH_ERRORS`，`restoredInBucketOnly` 中给出 S3 URI。用 `aws s3 cp` 将该对象复制到 NFS 挂载的卷耗时 420 秒，SHA-256 与原文件一致。

恢复后的文件，所有者为 0:1，模式为 644，修改时间为恢复的时刻（上述环境中的确认）。原来的值无法通过 `CopyObject` 恢复。
`RESTORE_MISMATCH` 的文件默认不会被选为恢复对象：Access Point 上的副本与台账不一致，若直接选中会作为 `EXISTS` 保留。要重做时，在恢复输入中加上 `"retryMismatched": true`（JSON 布尔值）。只有此时，该 `runId` 的台账当前为 `RESTORE_MISMATCH` 的条目才会被选中，并用存储桶中的副本覆盖 Access Point 上不一致的副本。其他状态的条目即使指定了该标志，也不会覆盖已有文件。覆盖之后，同样的回读会得到 `RESTORE_VERIFIED` 或 `RESTORE_MISMATCH`。

各层级的恢复等待（S3 Glacier Flexible Retrieval，每次运行 2 个 256 KiB 的文件，`MapConcurrency=1`）：`Standard` 的第一个文件在请求 3 小时 10 分后恢复，第二个在 6 小时 17 分后恢复。`Bulk` 的第一个文件在请求 5 小时 28 分后恢复，第二个在 10 小时 54 分后恢复。恢复状态机在 Map 内以 `MaxConcurrency` = `MapConcurrency` 对每个文件发出恢复请求并等待完成。默认值 1 时，第二个文件的恢复请求要等第一个文件恢复后才发送，所以 N 个文件的运行大约需要恢复时间的 N 倍。在这一行为改变之前，恢复等待较长的层级时请调高 `MapConcurrency`。该值也决定归档时的复制并行度。 单个 51 GiB（54,760,833,024 B）文件的 `Standard` 恢复（`GLACIER`），在请求约 3 小时 5 分钟后完成（1 次）。对 S3 Glacier Deep Archive 中的 2 个 256 KiB 文件，用 `Standard` 和 `MapConcurrency=4` 恢复时（1 次），第一个文件在请求约 8 小时 21 分钟后恢复，第二个在 5 分钟后（`RestorePollMinutes=5` 的轮询间隔）恢复，两者均为 `RESTORE_VERIFIED`。因为 `MapConcurrency` 为 4，两个恢复请求在开始时一起发出，文件之间没有互相等待。
### 导入

![结构图。AWS Step Functions 请求批准；源 S3 存储桶中的对象若在 S3 Glacier 则先恢复，再经 S3 Access Points 复制到卷并回读。已存在的键不会被覆盖。](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[深色版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

导入是把已经存放在通用存储桶中的对象，经由 Access Point 复制到 FSx for ONTAP 卷的方向。它与归档相反，不删除源存储桶的对象，也不删除 Access Point 上的文件。复制的对象不是从台账中选取，而是从源存储桶的列表（`prefix`）或指定的键（`keys`）中选取。它是与归档、还原分开的状态机（堆栈输出 `IngestStateMachineArn`），只有在部署时把源存储桶名称填入参数 `IngestSourceBucketName` 才会创建。输入的 `sourceBucket` 必须与这一个存储桶相同，IAM 也仅限于读取该存储桶。归档用存储桶不能作为源。

| 输入 | 必需 | 默认值 | 内容 |
|---|---|---|---|
| `runId` | 必需 | | 台账的分类键。已使用过的 `runId` 会导致输入错误 |
| `sourceBucket` | 必需 | | 与 `IngestSourceBucketName` 相同的存储桶 |
| `prefix` 或 `keys` | 二选一 | | 用于源存储桶列表的前缀，或键的数组。以 `/` 结尾的键（文件夹标记）会被排除 |
| `targetPrefix` | 可选 | 空 | 在 Access Point 上的存放位置。键为 `<targetPrefix><源键>`（不会去掉 `prefix`） |
| `tier`、`days` | 可选 | `Bulk`、7 | S3 Glacier Flexible Retrieval 与 S3 Glacier Deep Archive 的还原。与还原相同 |
| `requireApproval` | 可选 | `true` | JSON 布尔值。字符串 `"false"` 会导致输入错误 |
| `requestedBy` | 需要批准且 `RequireSeparateApprover=true` 时必需 | | 启动运行的主体的 ARN（自行声明） |
| `maxFiles` | 可选 | 100 | 一次运行的上限。最大 1,000 |

`requireApproval` 的默认值是 `true`。省略时，运行会把列表写入 `manifests/<runId>.json` 并等待人工批准，批准之前不复制任何内容。要跳过批准，请把 `"requireApproval": false` 作为 JSON 布尔值传入。

1. 列出源存储桶（`keys` 使用 `HeadObject`），按对象把大小、ETag、存储类、整体校验和，以及 `file-owner`、`file-group`、`file-permissions`、`file-mtime` 元数据，以 `INGEST_LISTED` 记入台账。条目带有 `direction: INGEST`
2. `requireApproval: true` 时，使用与归档相同的 `approval` 函数、任务令牌、SNS 通知、`ApprovalValidityHours` 和 `ApprovalSigning` 请求批准。与启动运行的主体相同的主体所作的批准是 `APPROVAL_REFUSED`。获批的条目变为 `INGEST_APPROVED`，拒绝和超时以 `REJECTED_OR_TIMED_OUT` 结束，两者都不复制任何内容。`false` 时不等待，直接进入 3
3. 逐个对象确认：有批准时，该条目是当前执行设置的 `INGEST_APPROVED` 且在有效期内。Access Point 上已有相同键时，记录 `EXISTS`，不覆盖
4. 对 S3 Glacier Flexible Retrieval 与 S3 Glacier Deep Archive 的对象请求 `RestoreObject`，并每隔 `RestorePollMinutes` 确认是否完成（与还原相同）
5. 超过 50 GiB 的对象不复制到 Access Point，台账记为 `RESTORED_IN_BUCKET`（保留 `restoreNote` 和 `s3Uri`）。请用 `aws s3 cp s3://<源存储桶>/<键> <NFS 挂载路径>` 从存储桶复制
6. 源对象带有整体校验和（CRC64NVME，或单段上传的 SHA-256）时，以该值作为期望值。没有时（分段 SHA-256 是各段值的组合，不能与文件整体的 SHA-256 比较），`ingest` 函数在复制之前读取源并计算 SHA-256 和 CRC64NVME
7. 用 `CopyObject` 复制到 Access Point。列表时的 ETag 会作为 `CopySourceIfMatch` 传入，所以列表之后源发生变化就会失败。超过 5 GiB 的使用 Fargate 的分段复制。台账变为 `INGESTED`
8. 经由 Access Point 重新读取，计算 SHA-256 和 CRC64NVME，并与期望值和大小比较。一致为 `INGEST_VERIFIED`，不一致为 `INGEST_MISMATCH`。超过 5 GiB 的由 Fargate 重新读取

运行结束时会写入 `manifests/<runId>-result.json`，输出 EMF 指标（`IngestVerified`、`IngestMismatch`、`IngestExists`、`IngestBytesCopied`），发送通知，并删除仍然保留的任务令牌。当所有对象都是 `INGEST_VERIFIED` 或 `EXISTS` 时 `outcome` 为 `COMPLETED`，其他情况为 `COMPLETED_WITH_ERRORS`。`INGEST_MISMATCH` 的文件会留在 Access Point 上。该方向不删除任何内容，是否移除请根据结果自行判断。

导入的条目不会与归档的条目混在一起。条目带有 `direction: INGEST`，状态名（`INGEST_LISTED`、`INGEST_APPROVED`、`INGESTED`、`INGEST_VERIFIED`、`INGEST_MISMATCH`、`EXISTS`）不与归档的重叠，也不会变成 `APPROVED`，所以 `delete` 函数不会选中它。作为另一重保险，`delete` 函数会以 `NOT_APPROVED` 拒绝 `direction` 为 `INGEST` 的条目，还原的选择也会排除这类条目。

源对象带有 POSIX 元数据（`file-owner`、`file-group`、`file-permissions`、`file-mtime`，格式见 [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) 与 [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) 的指南）时，会为 `INGEST_VERIFIED` 的文件写入与还原相同形式的 `manifests/<runId>-reapply.sh`。用法与“重新设置属性”相同。模式只使用低 9 位，不会沿用 setuid 等位。没有元数据时，所有者为 Access Point 的文件系统用户（在该环境中为 0:1、模式 644，修改时间为复制的时间）。

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```
### 导入的确认结果
环境为 2026-12-07（UTC）、ap-northeast-1、第 1 代 `SINGLE_AZ_1`（128 MBps）、ONTAP 9.19.1P4D1、为本次确认新建的 UNIX 风格卷（Access Point 用户为 UNIX root）、`ApprovalSigning=true`、`ApprovalTimeoutHours=1`、`RestorePollMinutes=1`、`MapConcurrency=1`。Fargate 为 arm64、2 vCPU、8 GiB。每个用例只执行了 1 次。耗时取自 Step Functions 执行历史中的时间。

| 用例 | 结果 | 耗时 |
|---|---|---|
| `requireApproval: false`，S3 Standard 的 64 B 与 1 MiB | 2 个都是 `INGEST_VERIFIED`。期望值为源的 CRC64NVME。经 NFS 读取的 SHA-256 与源文件一致 | 整个执行 9.3 秒（每个文件 1.9 秒和 2.4 秒） |
| 同样 2 个对象，省略 `requireApproval`（默认 `true`） | 等待期间 Access Point 上的目标为 0 个，台账为 `INGEST_LISTED`。启动 27 秒后批准，2 个都是 `INGEST_VERIFIED` | 整个执行 38.1 秒（记录批准 2.2 秒，复制与检查 7.4 秒） |
| 拒绝批准（`send-task-failure`） | `REJECTED_OR_TIMED_OUT`。Access Point 上为 0 个，台账保持 `INGEST_LISTED` | 从拒绝到结束 0.7 秒 |
| 与声明为启动者的主体相同的主体所作的批准 | `APPROVAL_REFUSED`。Access Point 上为 0 个，台账保持 `INGEST_LISTED` | 从批准到结束 1.7 秒 |
| 批准超时（`ApprovalTimeoutHours=1`） | 等待批准在请求 1 小时 0 分 0 秒后以 `States.Timeout` 结束，结果为 `REJECTED_OR_TIMED_OUT`。Access Point 上为 0 个，台账保持 `INGEST_LISTED`。任务令牌参数已被删除 | 从超时到结束 1.6 秒（整个执行 3,602.5 秒） |
| S3 Glacier Flexible Retrieval 的 256 KiB，`tier: Expedited` | `Expedited` 被接受，无需改为 `Standard`。还原请求在运行开始 0.8 秒后发出。间隔 1 分钟的第 1 次确认（61 秒后）尚未完成，第 2 次（122 秒后）完成，对象为 `INGEST_VERIFIED` | 整个执行 128.2 秒 |
| Access Point 上已有相同键（Access Point 上 64 B，源为 128 B） | `EXISTS`。Access Point 上的文件仍为 64 B。结果为 `COMPLETED` | 整个执行 5.0 秒 |
| 带 POSIX 元数据（`file-owner` 1234、`file-group` 5678、`file-permissions` 0100640、`file-mtime` 2020-01-02 03:04:05 UTC） | `INGEST_VERIFIED` 和 `reapply.sh`。复制后立即在 NFS 上看到 0:1、模式 644。以 root 执行 `reapply.sh` 之后为 1234:5678、模式 640、修改时间 2020-01-02 03:04:05 UTC，SHA-256 不变 | 整个执行 5.9 秒 |
| 以分段 SHA-256 存放的 10 MiB（不能用作整体值） | 复制之前 `ingest` 函数读取源并计算 SHA-256 和 CRC64NVME（0.6 秒）。`INGEST_VERIFIED`。NFS 上的 SHA-256 与源一致 | 整个执行 6.3 秒 |
| 54,525,952,000 B（约 50.8 GiB，S3 Standard） | `RESTORED_IN_BUCKET`。Access Point 上为 0 个。结果中有 `s3Uri`，`outcome` 为 `COMPLETED_WITH_ERRORS` | 整个执行 5.1 秒 |
| 5,452,595,200 B（约 5.08 GiB，S3 Standard，Fargate） | 复制和重新读取都由 Fargate 完成。`INGEST_VERIFIED`。NFS 上的 SHA-256 与源一致。所有者 0:1，模式 644 | 整个执行 257.8 秒（复制任务 150 秒，重新读取任务 102 秒） |

在本次确认中，用 `PutObject` 放入 S3 的新对象即使没有指定校验和也带有 CRC64NVME（`HeadObject` 的 `ChecksumType` 为 `FULL_OBJECT`）。因此，在复制之前读取源并计算的路径只对分段 SHA-256 的 1 个对象运行过。
### 从中断的删除中恢复
Lambda 在删除中途停止，或重试次数用尽，可能使台账中的条目留在 `DELETING` 或 `APPROVED`。结果中会显示为 `COMPLETED_WITH_ERRORS`、`stuckDeleting` 和 `notDeleted`，并且 `FilesStuckDeletingAlarm` 会触发。用相同的 `runId` 和 `"resume": true` 启动归档状态机，会运行 `reconcile`，按下表处理这些条目，然后对剩下的文件重新请求批准。
| 台账 | Access Point | 结果 |
|---|---|---|
| `DELETING` | 没有文件 | `DELETED`（删除已经发生；`reconciled: true`） |
| `DELETING`、`APPROVED` | 文件存在，ETag 和大小与台账相同 | 回到 `VERIFIED`；删除需要重新批准 |
| `DELETING`、`APPROVED` | 文件存在，与台账不同 | `CHANGED` |
| 任一 | 持有该条目的执行仍在运行 | 不处理 |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
需要把留在 `DELETING` 的条目找回来时，恢复状态机会从归档用存储桶中的副本恢复它。
## 批准操作
批准通知中不包含令牌。令牌在 Systems Manager Parameter Store 的 SecureString（`/<stack>/approvals/<runId>`）中。批准的人需要具有读取该参数的权限和 `states:SendTaskSuccess` 权限。
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# 拒绝：
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
批准之后，`approval` 函数会把 `approver` 与启动输入中的 `requestedBy` 比较（`RequireSeparateApprover=true`，默认）。相同的主体会以 `APPROVAL_REFUSED` 结束运行，不会把任何文件标记为 `APPROVED`。角色的 ARN 和该角色的会话 ARN 视为同一主体。否则，清单中的每个文件都会在台账中变为 `APPROVED`，并带有 `approvedBy`、`approvedAt` 和执行 ARN。`delete` 函数只删除带有这条记录的文件；直接调用它，也不会删除没有这条记录的文件。

`approver` 和 `requestedBy` 都是调用方自行申报的值。台账的 `deletedBy` 取自其 `approvedBy`。实际启动和批准的主体，记录在 CloudTrail 的 `StartExecution` 和 `SendTaskSuccess` 事件中。若要按主体保证职责分离，请在 IAM 中把启动和批准的角色分开。 启动者与批准者的比较，是对两个自行申报的值的比较。它不强制由其他主体批准，本文档也不声称它能强制。事后的控制是 CloudTrail 的 `userIdentity`：核对执行 `StartExecution` 和 `SendTaskSuccess` 的主体。
### 批准的有效范围与令牌的处理
`delete` 函数只删除这样的条目：台账为 `APPROVED`，`approvalExecutionArn` 与当前执行相同，且 `approvedAt` 在 `ApprovalValidityHours`（默认 24 小时）以内。批准之后停止执行会留下 `APPROVED` 条目，但它们与其他执行的 `claim` 不一致，因此直接调用 `delete` 函数也会得到 `NOT_APPROVED`。超过期限的批准同样被拒绝。留下的条目由 `reconcile` 恢复为 `VERIFIED`。 即使 `claim` 是已停止的执行自身的 ARN（台账中有记录），只要该执行不是 `RUNNING`，也会被拒绝。无法读取执行状态时同样拒绝。

任务令牌在批准成立时（`approval` 函数）、拒绝与启动者相同主体的批准时，以及批准被拒绝、超时或执行失败之后（`summarize`）删除。没有到达 `summarize` 而残留的令牌，由 `watchdog` 在超过批准超时加 1 小时后删除。令牌使用堆栈的客户管理 KMS 密钥（输出 `ApprovalTokenKeyArn`）加密，因此读取它需要 `ssm:GetParameter`，以及该密钥的 `kms:Decrypt`。

批准者角色的 IAM 策略示例。IAM 无法为 `states:SendTaskSuccess` 和 `states:SendTaskFailure` 指定资源（[Step Functions 授权参考](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html)，2026-11-26 查阅） [E-024]，所以不能把它们限定在此状态机的执行上。持有令牌的人就能回应该执行，因此能收窄的是读取令牌的途径。不要给这个角色授予 `StartExecution`。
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
## 批准记录的篡改检测
账本（ledger）和清单（manifest）是普通数据：能写入表或存储桶的主体可以修改是谁批准了某次运行，或某个文件的校验和是什么，`delete` 函数会照这个修改去执行。`ApprovalSigning=true`（默认）时，每次被接受的批准都用 AWS KMS 非对称密钥签名，并链接到上一个签名，`delete` 函数在删除前先验证签名。该设计扩展了两种已公开的机制：[CloudTrail 日志文件完整性验证](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)每小时对摘要文件签名，其签名涵盖上一个摘要的签名（[自定义验证](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)）；[AWS KMS 非对称签名](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)由密钥策略决定谁能签名，每次 [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) 调用都会记录在 CloudTrail 中。它检测变更，但不阻止变更，本模式不使用 S3 Object Lock 或任何其他保留设置。
### 签名的内容、签名的主体与验证的主体
`approval` 函数接受批准后（在检查批准人之后、把任何条目设为 `APPROVED` 之前），构造规范化的 JSON 载荷（键按字典序、无空白、UTF-8、无浮点数），并用堆栈的密钥（`ECC_NIST_P256`、`ECDSA_SHA_256`）对其 SHA-256 签名。载荷包含 `version`、`runId`、`executionArn`、`approver`、`requestedBy`、`approvedAt`（与写入账本的值相同）、`manifestKey`、`manifestSha256`（所存清单对象的 SHA-256）、`items`（账本中记录的 key、size、ETag、sha256、crc64nvme，按 key 排序）和 `prevSignature`。记录 `manifests/<runId>-approval-signed.json` 包含载荷、`payloadSha256`、base64 的 `signature`、`keyId` 和 `signingAlgorithm`。每个已批准的账本条目会带上 `approvalSigKey` 和 `approvalPayloadSha256`。
`prevSignature` 是链头的签名，链头即账本条目 `#CHAIN`/`head`。链头通过要求上一个签名的条件写入来推进，因此两个并发的批准不会接在同一个前驱之后；落败的一方读取新的链头并重新签名，最多 10 次，仍失败则该批准失败，没有任何条目变为 `APPROVED`。同一批准的重试（Step Functions 会重试该任务）沿用第一次尝试写入的记录。已有来自其他执行或其他批准人的记录的 `runId` 会被拒绝。
| 操作 | 主体 | 强制方式 |
|---|---|---|
| `kms:Sign` | 仅 `approval` 函数的角色 | 密钥策略。账户根的语句只列出管理类操作，不含 `kms:Sign`，因此无法通过 IAM 策略把签名权限授予其他主体 |
| `kms:Verify`、`kms:GetPublicKey` | `delete` 函数的角色，以及已设置时的 `AuditPrincipalArn` | 密钥策略，以及角色 IAM 策略中的相同权限 |
| 密钥管理 | 账户根（修改密钥策略、计划删除） | CloudTrail 记录 `PutKeyPolicy` 和 `ScheduleKeyDeletion` |
在 `DeleteObject` 之前（claim 和有效期检查之后），`delete` 函数读取条目指向的记录，用 `payload` 重新计算摘要，以堆栈的密钥 ID 调用 `kms:Verify`（不使用文件中的 `keyId`，因为它可以被修改），并把账本条目与已签名的条目比较：`approvedBy`、`approvedAt`、执行 ARN、`requestedBy`、大小、ETag 和校验和。记录缺失、`kms:Verify` 失败（或无法连接）或任何不一致，都返回 `NOT_APPROVED`（status 为 `approval signature invalid`），不删除任何内容。`ApprovalSigning=false` 时不创建密钥，两个函数的行为与以前相同。
费用：一个非对称 KMS 密钥，每次批准一次 `Sign` 请求，`delete` 函数每被要求删除一个文件一次 `Verify` 请求（已验证的记录在一次调用内缓存，一次调用处理一个文件）。此处不给出单价；请按所在区域和日期从 [AWS KMS 定价页](https://aws.amazon.com/kms/pricing/)获取。在 AWS 上确认的内容见「[在 AWS 上的确认结果](#在-aws-上的确认结果)」。
### 运行审计工具
`tools/verify_approval_chain.py` 列出所有 `*-approval-signed.json`，按 `approvedAt` 排序，验证每个签名，检查每个 `prevSignature` 等于前一条记录的签名、最后一个签名等于账本中的链头，并用当前存储的清单重新计算 `manifestSha256`。它为每条记录输出一行 `OK` 或 `BREAK`，有任何断裂则以退出码 1 结束。它需要归档存储桶的 `s3:GetObject` 和 `s3:ListBucket`、账本的 `dynamodb:GetItem` 以及 `kms:Verify`（使用 `--offline-public-key` 时不需要）。
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### 与 CloudTrail 的核对
签名涵盖的是账本和清单，不是人。下面的核对把记录与 CloudTrail 所见的内容联系起来：
1. 使用记录 `SendTaskSuccess` 管理事件和 Access Point 的 S3 数据事件的跟踪，并启用日志文件完整性验证。
2. 定期运行 `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`。
3. 把账本中的 `approvedBy` 与同一执行的 `SendTaskSuccess` 事件的 `userIdentity` 比较。
4. 把 `DELETED` 条目的数量与 `delete` 函数角色产生的 `DeleteObject` 事件数比较，把 `approval` 函数角色产生的 `kms:Sign` 事件数与已签名记录的数量比较。
### 无法检测的情况
- 能够扮演 `approval` 函数角色的主体可以调用 `kms:Sign`，签出新的有效记录。
- 整个账户被删除时，记录、账本和密钥会一起消失。
- 变更是在该文件下一次 `delete` 调用或下一次审计时发现的，而不是变更发生的那一刻。
- `approver` 和 `requestedBy` 是调用方声明的值；签名固定了这些值，但不证明其真实。
- 台账的链头条目被删除后，下一次批准会被受理，其文件会被删除，因为 `delete` 函数不检查链是否连续。该记录的 `prevSignature` 为空，只有审计工具会报告 `BREAK`
### 在 AWS 上的确认结果
环境：ap-northeast-1，2026-11-29，一个 `ApprovalSigning=true` 的堆栈，每次运行 2 或 3 个各 256 KiB 的文件，归档存储类别为 S3 Glacier Flexible Retrieval，NFS 卷上的 FSx for ONTAP S3 Access Points。在确认拒绝的情形中，趁批准的执行仍在运行时直接调用了 `delete` 函数。
| 确认内容 | 结果 |
|---|---|
| 正常运行 | 写入了已签名的记录。对其 `payloadSha256` 执行 `aws kms verify --message-type DIGEST` 返回 `SignatureValid: true`；全零的摘要返回 `KMSInvalidSignatureException` |
| 批准后修改台账的 `approvedBy` | `NOT_APPROVED`（`approval signature invalid`）；文件留在卷上 |
| 将已签名记录中一个条目的 size 加 1 | 同样被拒绝；文件留存 |
| 删除已签名的记录 | 同样被拒绝。放回记录后，同一文件被删除 |
| 审计工具（`--key-id` 与 `--offline-public-key` 两种方式） | 6 条记录的链为 `OK`。修改中间的记录后输出 `BREAK`（`payloadSha256 does not match the payload`），退出码为 1；前后记录为 `OK` |
| CloudTrail | 6 个 `SendTaskSuccess` 事件全部来自批准者，与 `approvedBy` 一致。`approval` 函数角色的 6 个 `kms:Sign` 事件对应 6 条已签名记录。`delete` 函数角色的 8 个 `DeleteObject` 数据事件对应 8 个 `DELETED` 条目，被拒绝的文件没有事件。`validate-logs` 报告数据事件跟踪的摘要文件和日志文件有效 |
| 将一次运行的已签名记录替换为另一次运行的有效记录的副本 | 审计工具报告 `BREAK`（`prevSignature` 不是上一条记录的签名；链头不同），退出码 1。恢复为较早的对象版本后回到 `OK` |
| 删除台账的链头条目 | 审计工具报告 `BREAK`（没有链头条目），退出码 1 |
| 该删除之后的下一次批准 | 被受理，其文件被删除（`delete` 函数不检查链是否连续）。该记录的 `prevSignature` 为空，审计工具对该记录报告了 `BREAK` |
`kms:Sign` 和 `SendTaskSuccess` 事件是从 CloudTrail 事件历史记录中读取的，因为该账户中记录管理事件的跟踪关闭了日志文件完整性验证。核对的第 1 步需要开启该验证。
仅由单元测试（moto）覆盖：修改台账中的 `approvedAt`、size、ETag 或校验和，用另一个密钥做出的签名，`kms:Verify` 失败或无法访问，`ApprovalSigning=false`，同时批准，以及移除中间或最后一条记录。未测试：`kms:Verify` 的限流，以及 4 个文件以上的运行。上表的最后 3 行于 2026-11-29 至 2026-11-30（UTC）在同一环境中确认。
## 重新设置属性
恢复的最后会写出 `manifests/<runId>-reapply.sh`。在通过 NFS 挂载了该卷的主机上，以 root 身份执行。
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
脚本只包含 `chown`、`chmod` 和 `touch -d`，台账中的值按严格的格式检查，键通过 shell 引用成为一个单词。不符合格式的值会变成注释，不会被执行。ONTAP REST API 能否设置所有者、组、模式和修改时间尚未确认，因此未实现这条路径。
## 部署
### 前提
- Access Point 的别名和 ARN 两者都需要（IAM 需要两种形式。仅有别名的策略可以部署，但运行时会被拒绝）
- Access Point 策略。此堆栈不创建 Access Point（通过参数接收已有的 Access Point），也不管理其策略，因此在部署后按下面的步骤附加。不附加时，在同一账户内仅用堆栈的 IAM 角色也能通过（见「端到端运行中确认的行为」）。该策略是进一步收紧权限的附加限制，为了最小权限请附加它
- 归档用存储桶的名称（由堆栈创建。`DeletionPolicy: Retain`、Block Public Access、默认 SSE-S3、KMS 可选、启用 EventBridge 通知、必须使用 TLS）
- 仅在使用 `selection=ATIME` 和属性记录时需要：VPC、子网、保存 ONTAP 凭据的密钥、管理端点、卷 UUID、`OntapVerifySsl`。FSx for ONTAP 管理端点的证书不是由公共 CA 签发，因此默认值为 `false`（不验证）。此时 ONTAP 凭据会通过不对对端进行认证的连接发送（路径在 VPC 内）。设为 `true` 时验证会失败，运行在选择阶段停止（在实机上观察到）。需要从 VPC 内的 Lambda 到 Secrets Manager 和 S3 的路径（VPC 端点或 NAT）
- 仅在处理超过 5 GiB 的文件时需要：放在 ECR 中的镜像。Access Point 是 Internet-origin，因此 Fargate 的子网需要 NAT 网关或公网 IP
- 已确认的通知订阅。SNS 的电子邮件订阅在收件人点击确认链接之前不会生效；没有确认，就没有人会看到批准请求
- 仅在使用导入时：源通用存储桶的名称（参数 `IngestSourceBucketName`）。堆栈的 IAM 仅限于对该存储桶的读取和还原请求。SSE-KMS 的源存储桶需要为导入角色添加 `kms:Decrypt`，本模板不会添加
### 步骤
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # 替换所有 <PLACEHOLDER>
sam build && sam deploy
```
部署后，附加 Access Point 策略。该脚本根据堆栈输出中的角色 ARN 生成策略：只把 `s3:DeleteObject` 授予 `delete` 函数的角色，只把 `s3:PutObject` 授予恢复用的角色。 部署了导入时，输出中的两个导入角色也会包含在内（函数负责读取和列出，状态机负责写入）。
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # 不再有 PendingConfirmation
```
如果 Access Point 已有策略，这样做会替换它；请先合并已有的语句。
使用 Fargate 时，在仓库根目录构建镜像，push 到自己的 ECR 仓库，并指定给 `FargateImageUri`。
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
运行时，先用省略 `dryRun`（即为 `true`）的输入执行。
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
要执行到删除，请把 `"dryRun": false` 作为 JSON 布尔值传入，并在 `requestedBy` 中填写启动主体。字符串 `"false"` 会成为输入错误，不会执行删除。
## 目录结构
```
archive-verify-delete/
├── template.yaml                # SAM：存储桶、台账、9 个 Lambda、2 个状态机、Fargate（可选）、告警
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```
领域逻辑（校验和、输入检查、台账、恢复后的核对）位于 [`shared/archive_verify/`](../../../shared/archive_verify/)，在 `shared/tests/` 中测试。对 Access Point 的读写都经过 `shared/s3ap_helper.py`。
## 本地测试
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
为了确认删除判定被破坏时能够被检测到，用去掉 ETag 比较的桩代码把 `test_does_not_delete_when_etag_changed` 和 `test_does_not_delete_when_size_differs_but_etag_equal` 运行了 1 次，2 个测试都以 `assert 'DELETED' == 'CHANGED'` 失败。批准记录的检查和 50 GiB 的排除，是先写测试的：在实现之前，对更早的代码运行了 1 次，分别以 `assert 'DELETED' != 'DELETED'` 和 `KeyError: 'skippedTooLarge'` 失败。
## Success Metrics
### Outcome
把很少被读取的文件，经过核对和人的批准后转移到 S3 Glacier 系列的类别，降低卷的使用量。转移后的文件可以从台账中查找并恢复。
### Metrics
目标值由使用者决定。这里不给出数值。
| 类别 | 指标 | 定义 |
|---|---|---|
| Business Outcome | 释放的容量 | 运行前后卷已用空间的差值（在整理快照之后）。`bytesDeleted`（`-result.json`）是被删除文件的总大小，不是释放的空间：只要快照还在，卷的使用量就不会下降；对于压缩或去重的数据，释放的空间小于逻辑大小 |
| Business Outcome | 预期的每月存储节省额 | （移出容量池的 GB 数 × 价格差）−（归档类别的存储费用、每个对象的额外开销、取回费用）。价格见下文“费用估算” |
| Technical KPI | 核对一致率 | `VERIFIED` ÷（`VERIFIED` + `MISMATCH`） |
| Technical KPI | 未删除的件数 | `CHANGED`、`MISMATCH` 和 `FAILED` 的合计 |
| Technical KPI | 恢复核对一致率 | `RESTORE_VERIFIED` ÷（`RESTORE_VERIFIED` + `RESTORE_MISMATCH`） |
| Quality KPI | 未经批准而被删除的件数 | 必须为 0。统计 `approvedBy` 或 `approvedAt` 为空的 `DELETED` 条目 |
| Cost KPI | 每次运行的 Lambda、Fargate、DynamoDB、S3 请求、状态转换和归档类别的存储费用 | 根据用较小的 `maxFiles` 实测的 `dryRun=true` 运行，用“费用估算”中的公式估算 |
| Go / No-Go | 技术方面：在实际环境的运行中，所有已复制的文件都变为 `VERIFIED`，有意制造的 `CHANGED` 文件不会被删除，启动者的自我批准被拒绝，恢复后的文件为 `RESTORE_VERIFIED`。业务方面：预期的节省额超过运营成本（批准的工作量、处理恢复请求）；已确定恢复请求的入口和目标响应时间（包括该类别的恢复时间）；已通知用户 | 在全部满足之前，不要对生产卷使用 `dryRun=false`。请先确定每一项由谁决定（数据所有者、批准者、运营负责人） |

PoC 的规划和上生产前的确认，见 FSx for ONTAP Adoption Playbook 的[上生产前评审检查清单](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md)和[迁移前盘点](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md)（均为日文）。对本模式的 PoC，把 `maxFiles` 依次提高到 20、200、2,000，同时记录父执行的耗时、状态转换和 Fargate 秒数，就能得到每个文件的值。 PoC 规划表见 Playbook 的[在自己的环境中开始](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方)（日文）。
### Measurement Method
Step Functions 的执行历史和日志（`/aws/vendedlogs/states/<stack>-archive` 和 `-restore`，不含执行数据）、`manifests/<runId>-result.json`、`manifests/<runId>-approval.json`、CloudWatch 的 EMF 指标（`FilesVerified`、`FilesDeleted`、`FilesMismatch`、`FilesChanged`、`FilesFailed`、`FilesStuckDeleting`、`BytesVerified`、`BytesDeleted`、`RestoreVerified`、`RestoreMismatch`、`ApprovalPendingHours`）、台账。

告警（全部发送到通知主题）：

| 告警 | 条件 |
|---|---|
| `ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm` | 5 分钟内有 1 次以上失败、超时或中止的执行 |
| `ApprovalPendingAlarm` | 某个批准请求的等待时间超过 `ApprovalAlarmHours`（默认 24） |
| `FilesStuckDeletingAlarm` | 某次运行结束时仍有 `DELETING` 或 `APPROVED` 的条目 |
| `FilesMismatchAlarm` | 归档的副本不一致（`MISMATCH`） |
| `RestoreMismatchAlarm` | 恢复的文件与台账不一致 |
通知主题使用客户管理的 KMS 密钥加密。AWS 托管密钥（`alias/aws/sns`）的密钥策略无法编辑，而 EventBridge 和 CloudWatch 告警只有在客户管理的密钥允许服务主体使用 `kms:GenerateDataKey*` 和 `kms:Decrypt` 时，才能向加密的主题发布（[Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html)，2026-11-26 阅读）。第二次运行确认，EventBridge 的失败通知和告警通知都能送达。 [E-022]
## Performance Considerations
默认并行度依据下面的 1 次测量。其余是设计上的因素，未测量。
- 源文件会被读取 2 次。第 1 次是为计算哈希而通过 Access Point 读取，第 2 次是 `CopyObject` 在服务器端读取。会产生读取请求费用，位于容量池中的数据还会产生容量池的读取费用
- 并行度为 `MapConcurrency`（默认 1，归档和恢复相同）。在 1 次测量中，一个 Lambda 函数通过 Access Point 用 69.8 秒读取了 5.3 GB（约 4.94 GiB），单个流约 76 MB/s，约为本环境 128 MBps 吞吐量容量的 60%。2 个流约为 152 MB/s，超过该容量。每个文件会被读取 2 次，而且同一个卷还要服务用户，所以默认值为 1。大文件在更高并行度下的结果见下一项。256 KiB 的 1,000 个文件，`MapConcurrency` 为 10 时总耗时 7 分 7 秒，短于 1 时的 69 分 10 秒。调高之前，请在运行期间观察文件系统的 `DataReadBytes` 和客户端延迟
- 4 个 2 GiB 的文件（`GLACIER`，做哈希计算和复制的 dry run）与同一个卷上的 NFSv3 探针（每 0.5 秒用 `O_DIRECT` 读取 4 KiB、用 `O_DSYNC` 写入 4 KiB）同时进行了测量（2026-12-06 UTC，第 1 代 `SINGLE_AZ_1`，128 MBps，每种设置 1 次）。两次运行都读取了 16 GiB，因为每个文件会被读取 2 次。`MapConcurrency` 为 4 时，哈希计算和复制用了 1 分 19 秒，文件系统的读取在最繁忙的 1 分钟达到约 286 MB/s，`NetworkThroughputUtilization` 最高 113 %，CPU 最高 43 %。探针的读取延迟升至 p90 6.0 ms、p99 554 ms、最大 575 ms（空闲时 p50 为 0.9 ms）；写入 p99 为 8.3 ms。`MapConcurrency` 为 1 时用了 4 分 30 秒，读取约 72 MB/s，使用率最高 58 %，CPU 最高 18 %，探针读取 p99 为 2.7 ms，最大 4.3 ms。在 128 MBps 的文件系统上读取大文件时，把 `MapConcurrency` 调到 1 以上，可能使其他客户端看到数百 ms 的读取延迟。运行期间请观察 `DataReadBytes`、`NetworkThroughputUtilization` 和客户端延迟
- `LargeFileThresholdBytes` 的默认值 5 GiB，来自单个请求 `CopyObject` 的上限。按上述速度，Lambda 的 15 分钟大约可覆盖 63 GiB，但这只是 1 个数据点
- 清单会把 `ListObjectsV2` 的全部结果载入一个 Lambda 的内存。超过数百万个对象时，请用 `prefix` 分开处理
- `selection=ATIME` 以深度优先遍历目录。扫描上限为 200,000 个条目（`ONTAP_SCAN_LIMIT`），超出时返回到中途为止的结果
- 恢复的等待时间由类别和 `tier` 决定。AWS 记载 S3 Glacier Deep Archive 在 Standard 下 12 小时以内，在 Bulk 下 48 小时以内。`RestoreMaxWaitHours` 的默认值为 72。对于等待时间长的类别，把 `RestorePollMinutes` 调大，可以减少轮询产生的状态转换。在实测的 `Standard` 和 `Bulk` 恢复中，第一个文件分别用了 3 小时 10 分和 5 小时 28 分，默认的 `MapConcurrency` 为 1 时每个文件的等待会累加（见恢复一节）。通过该模式做 `Standard` 恢复时，S3 Glacier Deep Archive 的第一个文件用了约 8 小时 21 分（`MapConcurrency` 4，见恢复一节）
- Fargate 任务受 `FargateTimeoutSeconds`（默认 7200 秒）限制。每个 Task 都有 `TimeoutSeconds`，超时会重试
## 费用估算
账单读取的是 256 KiB 的 1,000 个文件的 2 次运行（下表）。下面是用于估算的实测使用量和已公布的每个对象的条款。
两次运行中每个文件的状态转换（各运行 1 次）：

| 执行 | 每个文件的状态转换 | 来源 |
|---|---|---|
| 归档 dry run | 17（119 ÷ 7）、18（72 ÷ 4） | 包含 5.5 GiB 的 7 个文件的运行、确认排除与批准的运行 |
| 归档正式运行（含删除） | 18（127 ÷ 7）、19.5（78 ÷ 4） | 同上 |
| 恢复（`Expedited`；确认排除与批准的运行含核对） | 18（107 ÷ 6）、14（56 ÷ 4） | 同上 |
等待时间长的类别，每次轮询都会增加状态转换。
1,000 个文件的运行的请求数见上面的用量一节。

1,000 个文件的运行的账单（2026-11-30 UTC 的整天，ap-northeast-1，Cost Explorer 的账户级别的值）。S3、Lambda、Step Functions 没有资源级别的数据，因此这些值没有与这 2 次运行关联。同一天的其他 S3 请求包含其他工作的部分，未列出。

| 用量类型 | 数量 | 费用 |
|---|---|---|
| Step Functions 状态转换 | 32,975 | $0.82 |
| 向 S3 Glacier Flexible Retrieval 的 PUT 请求 | 2,031 | $0.07 |
| Lambda | 每种用量类型低于 $0.001 | 低于 $0.001 |

按每 1,000 个文件计，状态转换约 $0.41（每个文件约 16.5 次），向 Glacier 的 PUT 约 $0.035。存储费用和最短存储期限另计。自行估算时，请从价格页面按所在区域和日期取单价。
每个对象的存储条款（[Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)，2026-11-26 阅读）：

| 类别 | 最短存储期限 | 每个对象的额外开销、最小计费大小 |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 天 | 最小计费对象大小 128 KB |
| S3 Glacier Flexible Retrieval | 90 天 | 40 KB 元数据（32 KB 按该类别的价格，8 KB 按 S3 Standard 的价格） |
| S3 Glacier Deep Archive | 180 天 | 40 KB 元数据（拆分相同） |
公式：每月费用 ≈ 文件数 × 每个文件的状态转换 × 每次转换的价格 + Lambda 和 Fargate 的运行时间 × 价格 + 文件数 ×（`CopyObject`、`HeadObject`、`DeleteObject` 等的请求价格）+（数据 + 文件数 × 额外开销）× 类别价格 + 恢复时的取回费用。价格请按您的区域和日期，从 [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) 和 [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/) 获取；这里不写价格。
## Governance Note
> 本模式提供技术架构方面的指导。它不是法律、合规或监管方面的建议。请咨询合格的专业人士。
- 核对结果和批准是供人做最终判断的辅助信号。未使用 AI
- 本模式不满足保留期限和不可变性的要求。因为没有使用 Object Lock 等功能，所以有权限就可以删除
- 输出分类：台账和清单包含文件路径、大小、哈希、属性。路径中可能包含个人的姓名，或患者、案件的标识符，因此输出默认带有 `data_classification` 为 `RESTRICTED`（`shared/data_classification.py` 中的 "Restricted — Limited access"）。当数据本身的分类更严格时，请把 `DataClassification` 参数设为该分类。分类由您决定。文件内容会进入归档用存储桶，请按与原始数据相同的分类处理
- Human Review：每次运行都必须批准。没有基于置信度的自动批准。默认情况下，启动者和批准者是同一主体时，不会删除任何文件。这是对申报值的比较，不是主体的证明；事后的控制手段是 CloudTrail 的 `userIdentity`
- IAM：在 Access Point 上持有 `s3:DeleteObject` 的只有 `delete` 函数的角色；在那里持有 `s3:PutObject` 的只有恢复状态机和恢复用 Fargate 任务的角色。归档用的 Fargate 任务只负责复制，既不能删除也不能覆盖源文件。没有任何主体可以删除台账条目 部署了导入时，持有 Access Point 上 `s3:PutObject` 的主体中会增加导入状态机的角色。导入不删除任何内容。
- 审计：批准和删除会记录在台账（`approvedBy`、`approvedAt`、`requestedBy`、`deletedBy`、`deletedAt`）、`manifests/<runId>-approval.json`，以及 Step Functions 的执行历史和日志中。只有跟踪启用了 S3 数据事件时，CloudTrail 才会记录删除。在批准与恢复路径的确认（2026-11-28）中，`resources.type` 选为 `AWS::S3::AccessPoint` 的跟踪记录了 11 条 `DeleteObject`，全部来自 `delete` 函数的角色
- 副本数量：没有第二份副本时，删除之后归档用存储桶中的对象就是唯一的副本。批准通知中会写明这一点
## 限制与未确认事项
- 从 Access Point 直接复制到其他区域的存储桶时返回了 `AccessDenied`（1 个 Access Point，1 次）。第二份副本仅以同一区域的存储桶为对象
- 在 UNIX 样式的卷上确认。大小和 mtime 都不变的内容变更，无法通过 ETag 和大小的确认检测到（参见“端到端运行中确认的行为”）。`chown` 是否会改变 ETag 尚未确认
- 属性是通过目录清单获取的。为了一个文件要读取整个父目录，因此对大目录会变慢
- 归档用存储桶的版本控制不是 Object Lock。版本会保留，但有权限就可以删除版本
- 超过 50 GiB 的文件默认不会被选择。若用 `allowOversize: true` 将其包含在内，恢复时会请求 S3 Glacier 恢复，但不复制到 Access Point，台账为 `RESTORED_IN_BUCKET`；请从存储桶的键直接下载
- `requestedBy` 和 `approver` 是自行申报的值。请用 IAM 和 CloudTrail 按主体确认职责分离
- 导入在一个堆栈中只面向一个源存储桶（`IngestSourceBucketName`）。一次运行最多 1,000 个对象，列表的 `HeadObject` 由一个 Lambda 函数调用。没有从中断处继续运行的机制；要再次导入相同内容，请使用新的 `runId`。已复制的键会得到 `EXISTS`
- 导入中未测量的内容（原因：技术上困难，或超出本次确认的范围）：副本与源不同时的 `INGEST_MISMATCH`（仅有单元测试，没有故意破坏副本的办法）、SSE-KMS 的源存储桶、S3 Glacier Deep Archive 以及 `Standard`、`Bulk` 层级、1,000 个对象的运行与 `MapConcurrency` 的变更、用 `tools/verify_approval_chain.py` 验证导入批准记录的签名（所用主体不是 `AuditPrincipalArn`，已确认链头一致）、`ApprovalSigning=false` 时的导入
## 相关文档
- [Architecture (EN)](docs/architecture.en.md)
- [S3 Access Points 兼容性备忘](../../../docs/s3ap-compatibility-notes.md)
- [转移到归档类别的 9 种机制的比较](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）

---

<!-- playbook-reading:start -->
## 上生产前需要阅读的内容

部署后才会遇到的约束如何转化为设计决策，记录在 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。同一内容放在两处时，停止更新的那份会比已修正的那份存留更久。

- [数据利用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 通过访问点访问数据的约束（所有模式通用）
- [数据保护](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — 该模式的决策集中之处
- [构建](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 上生产前通读（所有模式通用）
<!-- playbook-reading:end -->
