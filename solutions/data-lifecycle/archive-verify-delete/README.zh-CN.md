# archive-verify-delete：实现“归档无感化”（archiveless）、带核对与批准的归档与导入工作流

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | 简体中文 | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **文档**: [架构](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## 概述

![两层结构图。归档处理：Amazon FSx for NetApp ONTAP 卷上的文件经 S3 Access Points 复制到 S3 存储桶，完成完整性检查和批准后删除原文件。导入处理：S3 存储桶中的对象经 S3 Access Points 复制到卷，不删除任何内容](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview@2x.png)

[深色背景版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-dark@2x.png)

Amazon FSx for NetApp ONTAP（以下简称 FSx for ONTAP，AWS 的托管文件存储）的卷（存放文件的地方）里，比如已结束项目的文件会保留多年却几乎没人打开，持续占用容量。反过来，也有人想在文件访问权限和 ONTAP 审计日志的管控下使用放在 S3 里的数据。

Archiveless（归档无感化）的想法是：正如无服务器让用户不必关心服务器在哪里、由哪些资源运行，它让用户（使用文件的人）不必关心已归档数据存放在哪里、由哪些资源保存。名称中的“less”与 serverless 的“less”含义相同：服务器并没有消失，而是用户不必再关心它在哪里；归档同样仍然存在，只是用户不必再管理它存放在哪里。

archive-verify-delete（本代码）在 FSx for ONTAP 与 Amazon S3 之间实现这一想法。有两个处理，即归档处理（从卷到 S3 Glacier）和导入处理（从 S3 到卷）。Archiveless 这个名称同时指这两个处理。

- **归档**: 把卷上访问频率低的文件复制到 S3 Glacier 系列存储类别（面向长期保存的低价类别）的存储桶。通过完整性检查确认副本与原文件一致，并经人批准后，从卷中移除原文件，腾出容量。
- **导入**: 把 S3 中的数据作为文件复制到 FSx for ONTAP 卷。文件处于文件访问权限（Windows ACL、UNIX 所有者）和 ONTAP 审计日志的管控之下。不移除任何内容。

名称 archive-verify-delete 中的 `delete` 指归档处理中移除原文件的步骤。导入处理不移除任何内容。

两个处理都是基于 AWS Step Functions（工作流服务）和 AWS Lambda（函数执行服务）的、带检查与批准的无服务器工作流。卷中的文件通过 S3 Access Points（用 S3 API 操作卷的入口）读写。

**Archiveless 的范围。** 这不等于透明访问。已归档并移除的文件无法在原路径打开。

**取回时的等待。** 取回需要发出恢复请求，并等待 S3 Glacier 对象的还原。等待为数分钟到 48 小时，取决于存储类别和 `tier`（S3 Glacier 还原速度的指定）。用户必须接受这一等待。

**不必追踪位置的分工。** 台账（DynamoDB 表）记录每个文件的去向。状态机（Step Functions 工作流）负责复制、完整性检查、移除、恢复和导入。运行期间，人负责启动运行和批准。此外，初始设置（Access Point 策略，以及导入之前的上级文件夹 ACL）和恢复之后的属性重设（在以 NFS 挂载了卷的主机上设置所有者、模式、修改时间）也由人完成。启动并批准运行的人，在本文档中称为“运维人员”（[本文使用的术语](#本文使用的术语)）。

**能得到什么。** 可重复使用的代码。AWS SAM 模板创建 2 个状态机（`archive`、`restore`），只有设置了 `IngestSourceBucketName` 时才再创建 `ingest`。Lambda 函数最多 10 个，导入函数和 ONTAP REST 函数只在设置相应参数时创建。代码位于仓库 FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns（以下称模式仓库）的 `solutions/data-lifecycle/archive-verify-delete/`。

**适用对象。**

- 判断是否与自己的组织相关的人（IT 管理员、规划人员、管理者）：本概述可以让你判断是否存在“想腾出卷的容量”或“想在文件权限和审计下使用 S3 数据”的课题。移除文件之前一定有人的批准。
- 部署的工程师：能使用 AWS CLI 和 AWS SAM CLI，并能给 FSx for ONTAP 卷挂接 S3 Access Points。

**如何开始。** 从下面两项中选一项开始。前提（工具、权限、Access Point 的条件）见[准备事项](#准备事项)。

- 归档：从 5 个以内文件的 dry run 开始。不移除原文件，要决定的值只有 4 个。[首次 dry run](#首次-dry-run)
- 导入：导入几个对象，先等待运维人员批准。批准之前不复制任何内容。[导入的首次运行](#导入的首次运行)

### 已确认的范围与影响判断的限制

**已确认的范围。** 通过单元测试，以及在东京区域（ap-northeast-1）的真实环境中确认。已确认和未确认的内容见[测量记录](#测量记录)和[限制与未确认事项](#限制与未确认事项)。

**影响判断的限制。**

- 已归档并移除的文件无法在原路径打开。取回时等待还原的时间为数分钟到 48 小时。48 小时是 AWS 记载的 S3 Glacier Deep Archive `Bulk` 的通常耗时，不是上限的保证（见[参数的选择](#参数的选择)中的 `ApprovalValidityHours` 和 `RestorePollMinutes`）。等待时间是每个文件的值。`restore` 的 `tier` 默认值是 `Bulk`，`MapConcurrency` 的默认值是 1，所以恢复多个文件时的等待会按文件数累加。估算用的公式在[上线前确认项目](#上线前确认项目)的“导入的还原等待与批准有效期”行。
- 这不是备份。副本只有 1 份（设置第二个存储桶时为 2 份），没有特定时间点的恢复点（[与备份的分工](#与备份的分工)）。
- 归档用存储桶不设置不可变性机制（[保留期限与不可变性的处理](#保留期限与不可变性的处理)）。
- 适合与不适合的条件见[适用与不适用的条件](#适用与不适用的条件)中的表。

### 阅读顺序

部署时按下列顺序阅读。

| 阶段 | 阅读位置 | 能得到什么 |
|---|---|---|
| 1. 确认前提 | [准备事项](#准备事项) | 所需的工具、权限和 Access Point 的条件 |
| 2a. 首次运行（归档） | [首次 dry run](#首次-dry-run) | 复制并检查不超过 5 个文件（不移除原文件）。要决定的值只有 4 个 |
| 2b. 首次移除（归档） | [首次移除（测试用）](#首次移除测试用) | 批准之后，实际移除 1 到 3 个测试文件，并确认结果 |
| 2c. 首次还原（归档） | [首次还原](#首次还原) | 还原 1 个已移除的测试文件，确认等待时间和结果 |
| 2d. 首次运行（导入） | [导入的首次运行](#导入的首次运行) | 加上 `IngestSourceBucketName` 部署，批准后导入几个对象。不移除任何内容 |
| 3. 自己环境的值 | [参数的选择](#参数的选择) | 决定 37 个参数的顺序和依据 |
| 4. 理解工作原理 | [处理流程](#处理流程)、[批准操作](#批准操作) | 状态的转换，批准与拒绝的操作 |
| 5. 上线之前 | [上线前确认项目](#上线前确认项目)、[正式运行](#正式运行) | 在生产卷上允许移除之前的确认。每一行标明适用对象（归档、导入、通用）。确认之后进行归档的正式运行 |
| 6. 参考 | [测量记录](#测量记录)、[限制与未确认事项](#限制与未确认事项) | 已确认的内容和未确认的内容 |
| 遇到问题时 | [首次运行中的问题与对策](#首次运行中的问题与对策) | Python、SSO、已有的 `samconfig.toml` 等因环境而起的失败 |

### 工作要点

**文件的读写路径。** 复制、完整性检查、移除、恢复这些工作使用 S3 Access Points 的 S3 API。这些工作既不需要挂载 NFS，也不需要 SMB 共享。例外有两个：按最后访问时间选择的 `selection=ATIME` 和属性的获取，要使用 ONTAP REST API（VPC 内的 Lambda 函数、ONTAP 凭据、管理端点）；恢复之后重新设置所有者、模式和修改时间，要在通过 NFS 挂载了该卷的主机上进行。

1. 在台账（DynamoDB 表）中记录原文件的大小、ETag、SHA-256 和 CRC64NVME
2. 指定存储类别，用 `CopyObject` 复制到归档用存储桶（键为 `<ArchivePrefix><runId>/<原来的键>`）
3. 把存储桶返回的校验和与台账中的值进行比较
4. 由人批准一致文件的清单。批准会在台账中记录为 `APPROVED`。如果启动者与批准者相同，则拒绝该批准（默认。比较的是申报的值，不是对主体的证明）
5. 只对台账中为 `APPROVED` 的文件，在确认 Access Point 上原文件的 ETag 和大小与台账相同之后，删除原文件

恢复时，先从台账中查找对象文件，请求还原存储桶中的对象，等待完成，再用 `CopyObject` 把文件放回 Access Point。恢复的文件会被重新读取，并与台账中的 SHA-256 和 CRC64NVME 核对。

### 保留期限与不可变性的处理
本模式不使用 S3 Object Lock、S3 Glacier Vault Lock、AWS Backup Vault Lock、SnapLock 和快照锁定，模板中也没有写入。因为不设置保留期限，所以对归档用存储桶中的对象，只要有权限就可以删除。本模式的前提，以及与其他方式的比较，见[转移到归档类别的 9 种机制的比较](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）。
### 适用与不适用的条件

| 适用的条件 | 不适用的条件（请选择其他手段） |
|---|---|
| 访问频率低的文件占用着 SSD 容量，并且文件系统的 SSD 容量可以缩小 | 第 1 代文件系统的 SSD 预置容量只能增加，不能减少（AWS 文档的记载）。因此我认为转移文件后 SSD 的费用不会下降（这是根据该记载得出的判断，费用没有测量）。第 2 代和第 3 代可以缩小，但需要数小时到数周，并且 SSD 使用率超过 80 % 时会暂停（[File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html)，2026-12-08 确认）。请先确认容量池分层是否已经足够 |
| 单个文件的大小在 128 KiB 以上（默认下限），且每个文件都可以独立读取 | 小文件占大多数的卷。S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 会在每个对象上增加 40 KB 的元数据，S3 Glacier Instant Retrieval 则把每个对象至少按 128 KB 计费（[Amazon S3 存储类别的比较](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)，2026-11-26 确认）。对于小文件，增加的部分会比实际数据还大 |
| 转移之前人可以确认清单，并且可以接受等待批准的时间 | 希望不经批准就自动删除的运维方式。本模式的删除在没有批准时不会执行 |
| 恢复可以花数分钟到数十小时（取决于存储类别和 `tier`） | 打开后持续写入的文件（数据库、VM 的磁盘映像），以及只转移表格式数据中一部分的用途 |
| 没有保留期限或不可变性的要求，或者由其他机制满足 | 只靠本模式来满足保留期限和不可变性（WORM）的用途。本模式不使用 Object Lock 等 |
| 不需要由分析类服务直接读取归档目标存储桶中的对象 | 希望用 Amazon Athena 直接查询已归档文件的用途。Athena 如果不对每个表把 `read_restored_glacier_objects` 设为 `true`，就会跳过 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的对象。即使设为 `true`，能读取的也只是已还原的对象，Athena 不会执行还原。该设置只适用于 Apache Hive 表（[Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html)，2026-12-08 确认）。这一行只针对 Athena，没有涉及其他分析类服务 |

### 与备份的分工

本模式的归档不是备份。副本只有归档用存储桶中的 1 份（设置了第 2 个存储桶时为 2 份），没有特定时间点的恢复点，也不能用来恢复整个卷。请根据想要保护的对象选择手段。

| 想要保护的对象 | 适用的手段 | 手段一侧的条件（文档的记载，2026-12-08 确认） |
|---|---|---|
| 因误删或损坏，需要恢复到某个时间点的卷 | FSx for ONTAP 卷的备份（自动每日备份、AWS Backup） | 恢复目标是同一区域 FSx for ONTAP 文件系统上的新卷。为备份创建快照时，如果卷的 SSD 使用率超过 98 %，备份会失败（[Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)） |
| 以文件为单位恢复最近的误删 | 卷的快照 | 占用同一个卷的容量。快照保留着已移除的文件时，文件的全部大小不会空出来。测量中，在写入后做了快照的 1 GiB 文件被移除后，使用量减少了约 800 MiB（有存储效率功能的卷，1 次。快照的使用量超过了快照预留的部分，侵占了卷的使用量）。没有快照时，10 秒内就空出来了 |
| 复制到另一个文件系统 | SnapMirror | 目标端也需要容量 |
| 长期保管访问频率低的文件，并按文件取出 | 本模式 | 不满足保留期限和不可变性。恢复的等待时间为数分钟到数十小时 |

FSx for ONTAP 卷的自动每日备份在创建文件系统时默认启用，保留期限默认为 30 天（最长 90 天）（同一页面）。已归档并删除的文件，在此期间仍会保留在备份中。保留期限可以用 `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"` 读取。批准删除之前，请确认备份的有无和保留期限是否符合组织的方针。

已归档并移除的文件会在快照、SnapMirror 目标和备份中的哪些副本里保留多久，以及如何关闭从 S3 Access Points 读取快照的路径，见 FSx-for-ONTAP-Cyber-Resilience-Patterns 仓库中的[删除请求与删除后仍保留的副本](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md)。若要让恢复点在到期前无法删除，其步骤和限制见同一仓库的 [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md)。本模式自身不会设置这两种锁定。

### 本文使用的术语

| 术语 | 含义 |
|---|---|
| 用户 | 使用文件的人。想取回文件时，必须接受还原的等待 |
| 运维人员 | 启动运行并批准的人。运行期间人的日常工作是这两件事；初始设置和恢复之后的属性重设也由人完成 |
| 主体 | IAM 用户或角色等调用 API 的一方。“启动的人和批准的人相同”指的是这个主体相同 |
| Access Point | 附加到卷上的 S3 Access Points 的一个入口。与 S3 存储桶一样，可以用别名（代替存储桶名称使用的名称）来调用。功能的名称是“S3 Access Points” |
| 台账 | 保存每个文件的状态（`SELECTED`、`VERIFIED`、`APPROVED`、`DELETED` 等）、校验和、属性和批准记录的 DynamoDB 表。键为 `(runId, key)` |
| `runId` | 一次执行的标识符。会出现在归档用存储桶的键和台账的键中。如果输入中没有指定，则使用 Step Functions 执行的名称 |
| 副本 | 在归档用存储桶中创建的对象。第 2 份副本是在同一区域的另一个存储桶中创建的另一个副本 |
| dry run | `dryRun=true` 的执行。进行到创建副本和核对为止，不删除原文件。也有等待批准的步骤 |
| 恢复 | 从副本把文件放回卷的 Access Point 的处理（`restore` 状态机）。使 S3 Glacier 的对象变为可读的操作写作“还原”，是恢复的一部分 |
| ETag | S3 为每个对象返回的值。在 FSx for ONTAP 的 S3 Access Points 上，它不是内容的哈希。在本环境的测量中（各 1 次），用 `touch` 只改修改时间时它会变化；大小和 mtime 相同但内容不同的 3 个文件返回了相同的值；`chown` 和 `chmod` 不会使它变化。本代码把 ETag 当作大小或修改时间变化的信号，与台账的值比较，内容是否一致则用 SHA-256 和 CRC64NVME 确认 |
| SHA-256、CRC64NVME | 整个文件内容的校验和 |
| 任务令牌 | Step Functions 的 `waitForTaskToken` 发出的、用于接收批准响应的字符串。批准者用它返回批准或拒绝 |
| `claim` | 调用 `delete` 函数时传入的、调用方执行的 ARN。只删除与台账中的 `approvalExecutionArn` 一致的条目 |
| `reconcile` | `delete` 函数的一种动作，根据 Access Point 的状态整理中断的删除所残留的 `DELETING` 和 `APPROVED` 条目。它不是独立的 Lambda 函数。对同一个 `runId` 附加 `"resume": true` 启动时执行 |
| EMF | CloudWatch 的 Embedded Metric Format。从函数的日志生成指标的格式 |

## 首次 dry run

dry run（`dryRun=true`）会把选中的文件复制到归档用存储桶并核对，然后等待批准。不会删除原文件。但是，副本放在归档用的存储类别中，因此会产生该类别的保管费用和最短保管期限（`GLACIER` 为 90 天，`DEEP_ARCHIVE` 为 180 天）。试用时请把文件控制在 5 个以内。包含 5.5 GiB 的 7 个文件的 dry run 用了 244 秒（包含约 70 秒的批准等待。2026-11-26，1 次）。

### 准备事项

- 工具：AWS CLI、AWS SAM CLI、Python 3（用于 `tools/render_access_point_policy.py` 和 `tools/verify_approval_chain.py`）。`tools/verify_approval_chain.py` 会 import `boto3`，所以要用 `python3 -m pip install boto3` 安装到运行它的 Python 中。Homebrew 的 Python 因 PEP 668 会拒绝 `pip install`，所以创建虚拟环境（`python3 -m venv .venv && .venv/bin/python -m pip install boto3`），用 `.venv/bin/python tools/verify_approval_chain.py ...` 运行（2026-12-08，在 Homebrew 的 Python 3.15 上，确认没有 `boto3` 时会出现 `ModuleNotFoundError: No module named 'boto3'`）。`tools/render_access_point_policy.py` import 的只有标准库的 `argparse`、`json`、`sys`。Lambda 函数的运行时是 `python3.13`（`template.yaml` 的 `Globals`）。本地的 Python 版本是否适合 `sam build`，没有确认。本地没有 Python 3.13 时，可以用 `sam build --use-container` 在容器中构建（需要 Docker。[Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html)，2026-12-08 确认）。用 Fargate 处理超过 5 GiB 的文件时也需要 Docker
- 部署所用账户的权限：可以创建 CloudFormation 堆栈，以及堆栈所创建的 IAM 角色、KMS 密钥、Lambda 函数、Step Functions 状态机、DynamoDB 表、SNS 主题、S3 存储桶、CloudWatch 告警和 EventBridge 规则。SAM 的首次部署还会创建存放构建产物的 S3 存储桶（`samconfig.toml` 的 `resolve_s3 = true`）。`capabilities = "CAPABILITY_IAM"` 是堆栈创建 IAM 角色所必需的
- 附加在 FSx for ONTAP 卷上的 Access Point。请满足下面 3 点
  - 状态为 `AVAILABLE`
  - 网络源为 `Internet`。因为大部分 Lambda 函数和 Step Functions 是从 VPC 之外调用 Access Point 的。VPC 源的 Access Point 不能直接使用。网络源在创建之后不能更改，因此不能使用时，请重新创建 Internet 源的 Access Point（确认方法，以及 VPC 源时失败的形式，见上线前确认项目。在 VPC 源上运行本模式，没有测量）
  - Access Point 的文件系统用户可以读取对象文件。执行删除的运行中，该用户还需要能写入父目录
- 还没有 Access Point 时：对已有的卷，用 `aws fsx create-and-attach-s3-access-point` 或 FSx 控制台附加。条件是卷已挂载（有 junction path）（[Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html)，2026-12-08 确认）。如果想连同试用的文件系统一起准备，可以使用本模式的验证环境所在的 FSx for ONTAP Adoption Playbook 仓库（以下简称 Playbook）中的 [S3 Access Points 复制验证环境](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy)（英文），它用 1 个模板和脚本创建并删除一次性的环境。日文的步骤在[重建步骤的笔记](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md)中。该 README 的“Using this environment with archive-verify-delete”的表中，写明了本模式的 `AccessPointAlias`、`AccessPointArn`、`VolumeUuid`、`OntapManagementIp`、`OntapSecretArn`、`VpcId`、`SubnetIds` 分别取自该环境的哪个值。费用和清理，请先阅读同一 README 的“Cost”和“Teardown”。这不是正式环境的设计
- 试用的文件：不超过 5 个、128 KiB 以上的文件。比这更小的文件默认不会被选中（`MinFileSizeBytes`）
- 归档用存储桶的名称（由堆栈新建），以及接收批准请求的电子邮件地址

Access Point 的别名、ARN、状态、所附加的卷、文件系统用户和网络源，用下面的命令获取。`Identity` 的 `Type` 为 `UNIX` 或 `WINDOWS`，用户名在 `UnixUser` 或 `WindowsUser` 的 `Name` 中（依据 AWS CLI 模型的 `FileSystemIdentity`。实际环境的输出，本 README 中没有确认）。

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <12 位的账户 ID> --name <Access Point 的名称> --query NetworkOrigin
```

### 步骤

1. 在仓库的根目录进入本模式的目录，创建 `samconfig.toml`。

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. 只把 `samconfig.toml` 中的下面 4 项替换为自己的值。其余保持默认即可运行。`AccessPointArn` 中示例的账户 ID 和区域也要一并替换。

   | 参数 | 值 |
   |---|---|
   | `AccessPointAlias` | 查询 Access Point 的命令中的 `Alias`。包含末尾的 `-ext-s3alias`，全部照写 |
   | `AccessPointArn` | 查询 Access Point 的命令中的 `Arn` |
   | `ArchiveBucketName` | 由堆栈创建的新存储桶的名称。在 S3 的所有账户中必须唯一 |
   | `NotificationEmail` | 接收批准请求的地址。只是试用的话，收不到邮件也能通过（步骤 4 的补充） |

   `<stack>` 是 `samconfig.toml` 的 `stack_name`（示例的值为 `fsxn-s3ap-archive-verify-delete`）。后面命令中的 `<stack>`，请替换为这个值。在东京区域（`ap-northeast-1`）之外试用时，请把 `samconfig.toml` 的 `region` 和 `AccessPointArn` 的区域设为相同的值。

3. 构建并部署。对变更集的确认（`confirm_changeset = true`）回答 `y`。

   ```bash
   sam build && sam deploy
   ```

   堆栈状态变为 `CREATE_COMPLETE` 即为成功。以 `ROLLBACK_COMPLETE` 结束时，用 `aws cloudformation describe-stack-events --stack-name <stack>` 读取失败的原因，删除堆栈，修正后重新执行。Access Point 的策略在 dry run 中不需要（在同一账户中确认过没有策略也能通过。参见“在实际环境的运行中确认的行为”）。在正式运行之前附加（[部署后附加的 Access Point 策略](#部署后附加的-access-point-策略)）。

   使用 IAM Identity Center（SSO）的配置文件执行 `sam deploy` 时，有时会以 `Error when retrieving token from sso: Token has expired and refresh failed` 结束（SAM CLI 1.169.0，1 次。同一时刻 `aws sts get-caller-identity` 是成功的）。把短期凭据导出到环境变量后重新执行，就通过了。

   ```bash
   eval "$(aws configure export-credentials --format env)"
   sam deploy
   ```

   步骤 1 的 `cp` 会覆盖已有的 `samconfig.toml`。不想直接使用已经带有上一次验证的值的 `samconfig.toml` 和 `.aws-sam/` 的模式目录时，用 `sam build --build-dir <目录> --cache-dir <目录>` 和 `sam deploy --config-file <文件>` 指定其他位置（2026-12-09，没有编辑仓库中的文件就通过了，1 次。更改 `sam build` 的输出位置时，传给 `sam deploy` 的模板的指定方式，没有确认）。

4. 确认 SNS 订阅。点击发送到 `NotificationEmail` 的邮件中的确认链接。如果不点击，批准请求的邮件就不会送达，会停在等待批准的状态。

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # 不应残留 PendingConfirmation
   ```

   `NotificationEmail` 收不到邮件时，试运行也能执行到最后。批准的任务令牌在 Parameter Store 的 `/<stack>/approvals/<runId>` 中，`runId` 在步骤 5 由自己决定，所以步骤 6 不需要邮件。这种情况下，批准请求和结果的邮件不会送达。订阅会保持 `PendingConfirmation`。2026-12-08，用收不到邮件的 `example.com` 地址部署，确认从批准到删除都能走通（1 次）。`NotificationEmail` 请填入符合参数 `AllowedPattern` 的值。

5. 开始 dry run。`<ArchiveStateMachineArn>` 在 `outputs.json` 中。`runId` 由自己决定（省略时使用 Step Functions 执行的名称）。恢复和中断后的整理会使用同一个 `runId`，请记下来。

   `prefix` 是从 Access Point 看到的键的前缀。它是相对于卷根目录的路径，以 `/` 结尾。用下面的命令查看最上层的文件夹，以及其下 128 KiB 以上的文件，选出符合条件的文件不超过 5 个的文件夹（这 2 个命令没有为本 README 执行过）。

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <文件夹>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<存放试用文件的文件夹>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   省略 `storageClass` 时会复制到 `DEEP_ARCHIVE`（最短保管期限 180 天）。示例中为了降低试用的费用，明确指定了 `GLACIER`（90 天）。因为 `olderThanDays` 为 0，所以 `prefix` 之下 128 KiB 以上的所有文件都是对象。正式运行时，填入想要选择的天数。

6. 等待批准请求的邮件（主题为 `Approval needed: archive run trial-001`）送达，然后批准。收不到邮件时，可以不等请求，用下面的命令批准（步骤 4 的补充）。dry run 也会等待批准。如果不批准，会在 `ApprovalTimeoutHours`（默认 72 小时）后结束，结果为 `REJECTED_OR_TIMED_OUT`。dry run 中不会运行区分启动者和批准者的检查（步骤 7 只在 `dryRun=false` 时运行），因此试用时可以用自己的主体批准。所需权限是读取令牌的 `ssm:GetParameter` 和 KMS 解密，以及 `states:SendTaskSuccess`。

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   正式运行的批准方式、批准者的角色和拒绝的操作，见[批准操作](#批准操作)。

7. 确认结果。如果执行为 `SUCCEEDED`，并且结果文件的 `outcome` 为 `DRY_RUN_COMPLETED`，即为成功。原文件仍留在卷上。

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | 含义 |
   |---|---|
   | `DRY_RUN_COMPLETED` | 已复制并核对，收到批准后结束。没有删除 |
   | `NO_FILES` | 符合条件的文件为 0 个。请重新检查 `prefix`、`olderThanDays`、`MinFileSizeBytes` 和排除设置 |
   | `NO_VERIFIED_FILES` | 已选出文件，但通过副本核对的为 0 个。请查看台账中 `MISMATCH` 和 `FAILED` 的条目 |
   | `REJECTED_OR_TIMED_OUT` | 批准被拒绝，或超过了 `ApprovalTimeoutHours`。没有删除任何内容 |
   | `COMPLETED_WITH_ERRORS` | 残留了删除的滞留、失败或不一致（dry run 中为 `FAILED` 和 `MISMATCH`）。请参见[故障时的处理](#故障时的处理) |

   执行失败时，在 Step Functions 控制台打开执行历史，读取失败状态的 `error` 和 `cause`。日志在 `/aws/vendedlogs/states/<stack>-archive` 中。文件的键不会出现在日志中。

### dry run 之后的清理

dry run 的副本留在归档用存储桶的 `<ArchivePrefix>trial-001/` 之下。每次 dry run 都会用不同的 `runId` 增加副本，每个副本都会产生最短保管期限的费用。本堆栈的函数没有删除不再需要的副本的权限，因此由有权限的主体来删除。在最短保管期限之前删除，会按剩余天数计费。

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

`EnableArchiveVersioning=true` 时，会残留删除标记和旧版本。撤除试用堆栈的步骤，见[更新、撤除、重建](#更新撤除重建)。

接下来是[首次移除（测试用）](#首次移除测试用)。

### 首次移除（测试用）
dry run 之后，实际移除几个测试文件，确认批准、移除条件和账本（ledger）的记录。这次运行移除的文件，是[首次还原](#首次还原)的对象。移除后的文件无法在原路径打开，所以只使用 1 到 3 个可以移除的测试文件。
本节的步骤，来自本 README 的[启动输入](#归档archive-状态机)表、代码（`functions/delete/handler.py`、`functions/approval/handler.py`、`shared/archive_verify/plan.py`）和 `template.yaml`。这组输入，没有为本 README 运行过。从批准到删除的运行，用其他输入确认过 1 次（2026-12-08，见[首次 dry run](#首次-dry-run)步骤 4 的补充）。
开始之前，先满足下面几点。

- 在非正式环境的文件夹中，放 1 到 3 个可以移除的测试文件（128 KiB 以上）。小于 128 KiB 的文件，默认不会被选中（`MinFileSizeBytes`）。
- 让 Access Point 的用户可以写入这些文件的上级目录。不能写入时，复制能完成，但 `DeleteObject` 会因 `AccessDenied` 失败，条目停在 `DELETING`，文件保留（[Access Point 的文件系统用户](#access-point-的文件系统用户)）。
- 移除之后，归档用存储桶中的副本，就是该文件唯一的实体（未设置第二个副本时）。这个副本，在首次还原完成之前不要删除。与 dry run 一样，会产生存储费用和最短存储期限（`GLACIER` 为 90 天，`DEEP_ARCHIVE` 为 180 天）。

步骤：
1. 决定由谁批准。
   - 两个人试用：启动的人和批准的人使用不同的 IAM 角色。`RequireSeparateApprover` 保持 `true`（默认值）（[批准者角色与启动者角色的示例](#批准者角色与启动者角色的示例)）。
   - 一个人试用：只在试用的堆栈上，把 `samconfig.toml` 中的 `"RequireSeparateApprover=true"` 改为 `"RequireSeparateApprover=false"`，用 `sam build && sam deploy` 更新。在没有等待批准的运行时进行（[更新、撤除、重建](#更新撤除重建)）。代价是，启动运行的人可以批准自己的运行，所以把启动和批准分开的检查不起作用。这是用于验证的设置，生产环境保持 `true`（[自己批准会得到 `APPROVAL_REFUSED`](#自己批准会得到-approval_refused)）。
2. 启动移除运行。`runId` 使用与 dry run 不同的值（用过的 `runId` 会成为输入错误）。`prefix` 是开始前准备好的测试文件所在的文件夹，以 `/` 结尾。`dryRun` 是 JSON 的布尔值 `false`，字符串 `"false"` 会成为输入错误。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   `RequireSeparateApprover=true` 时，在输入中加上 `requestedBy`，值为启动者的主体 ARN（`aws sts get-caller-identity --query Arn --output text` 的输出）。为 `false` 时可以省略。
3. 批准。收到批准请求的邮件（主题 `Approval needed: archive run trial-002`）后，先在批准之前阅读移除清单，确认其中只有可以移除的文件（[批准的决定方式](#批准的决定方式)）。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   批准和拒绝的命令在[批准命令](#批准命令)中。令牌位于 `/<stack>/approvals/trial-002`。如果无人批准，运行会在 `ApprovalTimeoutHours`（默认 72 小时）后结束，不会移除任何文件。
4. 确认结果。下面 3 点全部成立，就说明文件已被移除。
   - 运行是 `SUCCEEDED`，结果文件的 `outcome` 是 `COMPLETED`。
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - 账本条目的 `status` 是 `DELETED`。
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - Access Point 中已没有该键。
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   `outcome` 为 `COMPLETED_WITH_ERRORS` 时，前往[故障时的处理](#故障时的处理)。其他 `outcome` 的含义，见[首次 dry run](#首次-dry-run)步骤 7 的表。
5. 下一步是[首次还原](#首次还原)。`runId` 用 `trial-002`，`keys` 用被移除文件的键。
6. 为了一个人试用而设为 `RequireSeparateApprover=false` 的堆栈，要改回 `true` 并更新，或者重新创建。

### 首次还原
把归档运行移除的测试文件还原 1 个，并确认等待时间和结果。在移除原文件的运行（`dryRun=false`。[首次移除（测试用）](#首次移除测试用)）之后进行。dry run 不移除任何文件，所以没有可还原的对象。移除后的文件无法在原路径打开，要取回就需要提出恢复请求并等待。等待时间由存储类别和 `tier` 决定，从几分钟到 48 小时。
1. 决定要还原的文件。`runId` 是移除该文件的归档运行的 ID（示例中为 `trial-002`），`keys` 是归档输入选中该文件时的键。台账中为 `DELETED` 的文件是对象。
2. 启动 `restore` 状态机（堆栈输出 `RestoreStateMachineArn`）。`restoreRunId` 由您自己决定，它会成为结果文件名的一部分。`tier` 是 `Expedited`、`Standard`、`Bulk` 之一，省略时为 `Bulk`。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. 等待。运行每隔 `RestorePollMinutes`（默认 30 分钟）确认一次恢复是否完成。在 S3 Glacier Flexible Retrieval 的 `Standard` 下，第 1 个 256 KiB 文件在请求 3 小时 10 分钟后回来了（1 次观测。[恢复](#恢复)）。还原多个文件时，如果 `MapConcurrency` 为 1，等待时间会按文件数累加。
4. 确认结果。运行为 `SUCCEEDED`，且运行输出中的 `reapply.outcome` 为 `COMPLETED` 时，文件已回到 Access Point，并与台账的 SHA-256、CRC64NVME 和大小一致（台账项目为 `RESTORE_VERIFIED`）。为 `COMPLETED_WITH_ERRORS` 时，请看 [恢复](#恢复) 中的 4 个条件。结果文件可用下面的命令读取。在 2026-12-08 的 2 次真实还原中，结果文件没有写出，结果只出现在运行输出中；读不到时，请读运行输出。这 2 个命令没有为本 README 执行过。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. 还原后文件的所有者、模式和修改时间与原文件不同。重新设置的步骤在 [属性的重新设置](#属性的重新设置) 中。

全部输入项见 [恢复（`restore` 状态机）](#恢复restore-状态机)。

接下来，先过一遍[上线前确认项目](#上线前确认项目)中“对象”为“归档”和“通用”的行，然后进行[正式运行](#正式运行)。

### 正式运行

先做[首次移除（测试用）](#首次移除测试用)和[首次还原](#首次还原)。在允许对正式的卷执行删除之前，先过一遍[上线前确认项目](#上线前确认项目)中“对象”为“归档”和“通用”的行。执行到删除为止的运行，用 JSON 的布尔值传入 `"dryRun": false`，并把启动者的主体 ARN 填入 `requestedBy`。字符串 `"false"` 会成为输入错误，不会执行删除。

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

批准由与启动运行的主体不同的主体进行（[批准操作](#批准操作)）。运行为 `SUCCEEDED`，且结果文件的 `outcome` 为 `COMPLETED` 时，账本条目是 `DELETED`，原文件已从 Access Point 消失。确认用的命令与[首次移除（测试用）](#首次移除测试用)的步骤 4 相同（替换 `runId`）。为 `COMPLETED_WITH_ERRORS` 时，前往[故障时的处理](#故障时的处理)。

## 导入的首次运行

导入把 S3 存储桶中的对象，通过 Access Point 作为文件复制到 FSx for ONTAP 卷。不移除任何内容。与归档不同，导入的输入没有 `dryRun`。取而代之，`requireApproval` 的默认值 `true` 是首次运行的安全措施。运行会把要导入的清单写入 `manifests/<runId>.json` 并等待批准，批准之前不复制任何内容。拒绝批准，则运行结束且不复制任何内容。整体处理见[处理流程](#处理流程)中的[导入](#导入)。

### 导入的前提

- 工具、部署权限和 Access Point 的条件与归档相同（[准备事项](#准备事项)）。
- 1 个导入源存储桶。它是与 Access Point 同一区域的通用存储桶，与归档用存储桶不同。堆栈不会创建它。用 SSE-KMS 加密的存储桶，要在部署之后，给 `IngestFunctionRole` 和 `IngestStateMachineRole` 两者都加上该密钥的 `kms:Decrypt`。不加的话，所有文件都会失败。
- 导入位置。Access Point 的文件系统用户能写入导入位置的目录。在 NTFS 风格的卷上，要先把这个用户（或其组）加入导入位置父目录的 ACL（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)）。
- 要试的对象。选几个不需要还原的存储类别（如 S3 Standard）的对象。只有 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的对象才会发出还原请求，并增加等待和还原费用（[导入](#导入)）。
- 启动的人和批准的人。`RequireSeparateApprover` 的默认值是 `true`，与启动者相同的主体做出的批准会成为 `APPROVAL_REFUSED`。一个人试用时，只在试用的堆栈上设为 `RequireSeparateApprover=false`（用于验证。生产环境保持 `true`）。

### 导入的步骤

1. 填入导入源存储桶名并部署。必须决定的值是与归档相同的 4 个（`AccessPointAlias`、`AccessPointArn`、`ArchiveBucketName`、`NotificationEmail`）和导入专用的 `IngestSourceBucketName`。导入也使用 `ArchiveBucketName` 的存储桶，并把要导入的清单和结果文件写入 `manifests/`。把 `samconfig.toml` 中的 `"IngestSourceBucketName=\"\""` 一行改为 `"IngestSourceBucketName=<导入源存储桶名>"`。
   - 尚未创建堆栈时：执行[首次 dry run](#首次-dry-run)的步骤 1～4。
   - 已为归档部署过时：确认没有正在运行的导入，然后执行 `sam build && sam deploy`。在变更集中确认存储桶、台账表和 KMS 密钥没有被替换（[部署后不更改的参数](#部署后不更改的参数)）。
   部署之后，记下堆栈输出中的 `IngestStateMachineArn`。
   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. 如果给 Access Point 附加了策略，要重新生成策略并附加，使导入的角色包含在内（[部署后附加的 Access Point 策略](#部署后附加的-access-point-策略)）。不附加策略时导入能否通过，无法从本 README 的记录中读出。
3. 开始导入。`runId` 自己决定，已用过的值会成为输入错误。`maxFiles` 设为 5（默认为 100）。`prefix` 是导入源存储桶中键的前缀，`targetPrefix` 是 Access Point 上的导入位置。导入后的键为 `<targetPrefix><原来的键>`。`RequireSeparateApprover=true` 时必须提供 `requestedBy`（`false` 时可省略）。
   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder with the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. 批准。批准请求邮件的主题是 `Approval needed: ingest run ingest-trial-001`。批准之前，可以从归档用存储桶读取要导入的清单（`manifests/ingest-trial-001.json`）。批准与拒绝的操作与归档相同（[批准命令](#批准命令)。令牌在 `/<stack>/approvals/ingest-trial-001`）。只想看清单而不复制任何内容时，就拒绝。
5. 确认结果。运行为 `SUCCEEDED` 且结果文件的 `outcome` 为 `COMPLETED` 时，所有项目都是 `INGEST_VERIFIED`（重新读取复制目标，完整性检查通过）或 `EXISTS`（Access Point 上已有同一个键，未覆盖）。
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```
   | `outcome` | 含义 |
   |---|---|
   | `COMPLETED` | 所有项目都是 `INGEST_VERIFIED` 或 `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | 因 `INGEST_MISMATCH`、`FAILED`、批准过期等，仍有未复制或不一致的项目。`INGEST_MISMATCH` 的文件留在 Access Point 上。请阅读台账项目的状态和原因 |
   | `REJECTED_OR_TIMED_OUT` | 批准被拒绝或超时。没有复制任何内容 |
   第二个命令（`list-objects-v2`）没有为本 README 执行过。

### 导入之后的清理

导入的文件留在卷上。本代码在导入中不移除任何内容。不需要时，用平常的文件操作移除。导入的清单、结果和台账项目（`direction: INGEST`）留在归档用存储桶和台账中。保留期限在[上线前确认项目](#上线前确认项目)的“保留期限的决定”中决定。

### 导入的正式运行

首次运行通过之后，向生产卷导入之前，先过一遍[上线前确认项目](#上线前确认项目)中“对象”为“导入”和“通用”的行。输入与首次运行（步骤 3）形式相同，`runId` 用新值。与首次运行不同的地方如下。

- 把启动的人和批准的人分开。`RequireSeparateApprover` 保持 `true`（默认值）。
- 先给导入位置的父目录设置权限（NTFS 风格为 ACL，UNIX 风格为所有者）和审计（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)）。父目录的 ACL 中没有 Access Point 用户时，导入会以 `AccessDenied` 结束，且不创建任何内容。
- 导入 S3 Glacier Flexible Retrieval 或 S3 Glacier Deep Archive 的对象时，把 `ApprovalValidityHours`（默认 24）设得比还原等待更长。等待太长会使批准过期，该文件不会被复制（`NOT_APPROVED`，原因 `APPROVAL_EXPIRED`）。决定方法见[选择依据与警告](#选择依据与警告)。
- 把 `maxFiles` 从首次运行的 5 改为想导入的件数（默认为 100）。

## 首次运行中的问题与对策

这是首次 dry run 和导入的首次运行中出现过的问题。有因环境而起的（下面前 5 项）、导入特有的（2 项），以及归档的移除与导入共通的（最后 1 项）。这里没有的失败见[故障时的处理](#故障时的处理)。

### 安装 Python 与 `boto3`

`tools/verify_approval_chain.py` 会 import `boto3`，所以要用 `python3 -m pip install boto3` 安装到运行它的 Python 中。在 macOS 上使用 Homebrew 的 Python 时，由于 PEP 668（把系统 Python 视为外部管理的规则），`pip install` 会被拒绝。请创建虚拟环境（`python3 -m venv .venv && .venv/bin/python -m pip install boto3`），再用 `.venv/bin/python tools/verify_approval_chain.py ...` 运行（2026-12-08，在 Homebrew 的 Python 3.15 上确认：没有 `boto3` 时会出现 `ModuleNotFoundError: No module named 'boto3'`）。`tools/render_access_point_policy.py` import 的只有标准库的 `argparse`、`json`、`sys`。

### Python 版本与 `sam build`

Lambda 函数的运行时是 `python3.13`（`template.yaml` 的 `Globals`）。本机的 Python 版本是否适合 `sam build`，没有确认过。本机没有 Python 3.13 时，可以用 `sam build --use-container` 在容器中构建（需要 Docker。[Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html)，2026-12-08 确认）。

### 以 `ROLLBACK_COMPLETE` 结束的堆栈

用 `aws cloudformation describe-stack-events --stack-name <stack>` 读取失败原因，删除堆栈，修复后重新执行。

### `sam deploy` 中 SSO 令牌过期

用 IAM Identity Center（SSO）的配置文件执行 `sam deploy` 时，有时会以 `Error when retrieving token from sso: Token has expired and refresh failed` 结束（SAM CLI 1.169.0，1 次。同一时刻 `aws sts get-caller-identity` 是成功的）。把短期凭据导出到环境变量后重新执行，就通过了。

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### 保留着上次验证的设置重新运行

步骤 1 的 `cp` 会覆盖已有的 `samconfig.toml`。如果不想原样使用含有上次验证值的 `samconfig.toml` 和 `.aws-sam/` 所在的代码目录，可用 `sam build --build-dir <目录> --cache-dir <目录>` 和 `sam deploy --config-file <文件>` 指定其他位置（2026-12-09，在不编辑仓库文件的情况下通过，1 次。改变 `sam build` 的输出位置时传给 `sam deploy` 的模板指定，没有确认过）。

### 导入以 `AccessDenied` 结束，且没有创建任何内容

在 NTFS 风格的卷上，如果导入位置父目录的 ACL 中没有 Access Point 用户（或其组），`CopyObject` 会被 `AccessDenied` 拒绝，文件和目录都不会创建（工作组为 6/6，加入 AD 的为 7/7 被拒绝）。用 `icacls` 或 ONTAP REST 读取父目录的 ACL，加上拥有修改权限的 ACE，再重新导入（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)、[故障时的处理](#故障时的处理)）。

### 从 SSE-KMS 存储桶导入时所有文件都失败

给 `IngestFunctionRole` 和 `IngestStateMachineRole` 两者都加上该密钥的 `kms:Decrypt`（[导入的前提](#导入的前提)）。

### 自己批准会得到 `APPROVAL_REFUSED`

因为 `RequireSeparateApprover` 的默认值是 `true`，与启动者相同的主体做出的批准会被拒绝。归档中移除原文件的运行（`dryRun=false`）也一样（dry run 不做这项检查）。一个人试用时，只在试用的堆栈上设为 `RequireSeparateApprover=false`（用于验证。生产环境保持 `true`）。
## 参数的选择

`template.yaml` 的参数有 37 个。按下面的顺序决定。

1. 必须决定的 4 个（类别“必须”。组 1）。模板中没有默认值
2. 选择要使用的功能（下一节“按功能决定的参数”）。不使用的功能的参数，保持默认（空）
3. 确认是否可以保持默认（类别“可默认”的 17 个。“不应保持默认值的条件”）

| 类别 | 个数 | 含义 |
|---|---|---|
| 必须 | 4 | 没有默认值。必须填入自己环境的值 |
| 可默认 | 17 | 保持默认值也可以部署并运行。需要重新审视的条件在“选择方法”一列 |
| 有条件 | 16 | 只在使用该功能时才决定。不使用时，保持为空（或默认值） |

值写在 `samconfig.toml` 的 `parameter_overrides` 中（[`samconfig.toml` 的写法](#samconfigtoml-的写法)）。参数的类型、默认值和约束，以 `template.yaml` 的 `Parameters` 为准。本 README 的表，是把这些内容按决定的顺序排列而成。

各参数的查询方法和选择方法，在“各组的表”的组 1〜10 的表中。在 CloudFormation 控制台部署时，会按相同的编号和顺序以组的形式显示（组名为英文）。AWS CLI 和 `sam deploy` 不显示组，因此本 README 中各组的表就是它们的替代（`AWS::CloudFormation::Interface` 是只有控制台使用的键。[AWS 文档](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html)，2026-12-08 确认）。

### 按功能决定的参数

| 想做的事 | 需要决定的参数 | 不使用时 |
|---|---|---|
| 按最后访问时间（`selection=ATIME`）选择。把所有者、组、模式和修改时间记录到台账 | 组 8 的 `VpcId`、`SubnetIds`，以及组 9 的 `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid`（这 3 项一起设置）。需要时再加 `OntapVerifySsl`、`OntapPathPrefix` | 全部保持为空。按修改时间（`MTIME`）选择，不记录属性 |
| 处理超过 `LargeFileThresholdBytes`（默认 5 GiB）的文件 | 组 10 的 `FargateImageUri`，以及组 8 的 `VpcId`、`SubnetIds`。需要时再加 `FargateAssignPublicIp`、`FargateCpu`、`FargateMemory`、`FargateTimeoutSeconds` | `FargateImageUri` 保持为空。超过阈值的文件被排除在对象之外，计入结果的 `skipped` |
| 从 S3 存储桶导入到卷 | 组 7 的 `IngestSourceBucketName` | 保持为空。不创建导入的状态机 |
| 保存 2 份副本 | 组 2 的 `SecondCopyBucketName` | 保持为空。删除之后，归档用存储桶中的对象是唯一的副本 |
| 用 KMS 加密归档用存储桶 | 组 2 的 `ArchiveBucketKmsKeyArn` | 保持为空。使用 SSE-S3 |
| 让 `delete` 函数以外的主体验证已签名的批准记录 | 组 4 的 `AuditPrincipalArn`（`ApprovalSigning=true` 时） | 保持为空 |

### 各组的表

表中的“查询方法”是控制台的路径，或者 `aws` 和 ONTAP 的命令。“决定者”是角色，在不同的组织中可能由同一个人兼任。

#### 组 1：必须决定的 4 个（Access Point 与通知目标）

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | 必须 | String，无 | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | 控制台：在 FSx for ONTAP 的页面中，从“卷”打开对象 ONTAP 卷，选择“S3”后打开 Access Point（[Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html)，2026-12-08 查阅）。CLI：`aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | 这不是需要选择的值，而是把附加在归档源卷上的 Access Point 的别名（`<名称>-<随机字符>-ext-s3alias`）完整粘贴到末尾。条件有 3 个。`State` 为 `AVAILABLE`。网络源为 `Internet`。文件系统用户可以读取并删除对象文件（创建之后不能更改）。导入到 WINDOWS 用户的 Access Point 时，要把这个用户（或其所属的组）放入存放位置的父目录的 ACL（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)）。确认的命令和依据，在“选择依据与警告”的 `AccessPointAlias` 中 | 存储管理员。`AccessPointArn`（同一个 Access Point 的另一种写法）、`ArchiveBucketName`（同一区域） |
| `AccessPointArn` | 必须 | String，无 | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | `AccessPointAlias` 一行的命令中的 `Arn`（`S3AccessPoint.ResourceARN`） | 同一个 Access Point 的 ARN（`arn:aws:s3:<区域>:<12 位>:accesspoint/<名称>`）。IAM 需要两种形式，如果只传别名，部署能通过，但执行时会被拒绝 | 存储管理员。`AccessPointAlias` |
| `ArchiveBucketName` | 必须 | String，无 | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | 这不是需要查询的值，而是新取的名称。是否未被使用，用 `aws s3api head-bucket --bucket <名称>` 确认（返回 404，说明该名称未被使用。403 表示存在该名称的存储桶，而自己没有权限）。命名规则：[General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)（2026-12-08 查阅） | 这是由堆栈创建的新存储桶的名称（使用已有的名称，部署会失败）。名称在同一分区的所有账户、所有区域中唯一。由 3〜63 个小写字母、数字、句点和连字符构成，以 `-s3alias` 结尾的名称保留给 Access Point 的别名，不能使用。存储桶创建在与 Access Point 相同的区域。即使删除堆栈，存储桶也会保留（`DeletionPolicy: Retain`），因此请在确定组织的命名规则和保留期限之后再取名 | 基础设施管理员。`AccessPointArn`、`ArchivePrefix`、`SecondCopyBucketName`、`IngestSourceBucketName` |
| `NotificationEmail` | 必须 | String，无 | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`；MaxLength 254 | 这不是需要查询的值。使用所有批准者都能收到的目标（邮件分发列表） | 这是接收批准请求和执行结果的目标。SNS 的邮件订阅在收件人点击确认链接之前不会生效，未经确认的订阅会在 48 小时后删除（[Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html)，2026-12-08 查阅）。堆栈创建的订阅只有 1 个。要发送给多个人时，在部署之后再添加订阅。如果用个人的地址，该人不在时，没有人会注意到批准请求 | 批准者所在的组织。`ApprovalTimeoutHours`、`ApprovalAlarmHours` |

#### 组 2：归档用存储桶与第 2 份副本

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | 可默认 | String，`data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | 这不是需要查询的值 | 这是存储桶内的存放位置。使用以 `/` 结尾的 1 层以上的路径（例如 `data/`、`archive/2026/`）。不要留空。IAM 允许读取 `<ArchivePrefix>*`，因此留空会扩大到包含清单的整个存储桶，没有 `/` 时 `data` 也会匹配 `database/`。保存的键为 `<ArchivePrefix><runId>/<原来的键>` | 基础设施管理员。`ArchiveBucketName` |
| `EnableArchiveVersioning` | 可默认 | String，`false` | AllowedValues: true, false | 这不是需要查询的值 | 为 `false` 时，对同一个键的覆盖写入会变成对之前对象的删除，在有最短保管期限的类别中，可能产生提前删除的费用。键中包含 `runId`，因此通常的执行不会覆盖同一个键。希望保留版本，以便从误覆盖中恢复时，设为 `true`。保管量会增加，并且版本在有权限时也可以删除，因此不能代替 Object Lock。`false` 时，模板不是把版本控制设为“从未启用”，而是设为 `Suspended`（暂停）（`aws s3api get-bucket-versioning` 返回 `Suspended`）。在这种状态下调用 `DeleteObject`，会加上版本 ID 为 `null` 的删除标记，该键就读取不到了。与 `true` 时的删除标记不同，之前的版本不会保留（2026-12-08，1 次。确认了 `Suspended` 的返回，以及删除之后的列表中只能看到 `null` 的删除标记。没有用覆盖写入试过）。要保留版本，请设为 `true` | 安全负责人和基础设施管理员。`ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | 有条件 | String，空（SSE-S3） | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<别名> --query KeyMetadata.Arn --output text`（[KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html)，2026-12-08 查阅）。使用与存储桶相同区域的密钥 | 为空是 SSE-S3，有值是 SSE-KMS。需要审计密钥的使用、希望通过禁用密钥使数据不可读，或者组织的规程要求 KMS 时，才指定。传入的不是别名，而是密钥的 ARN（`key/<ID>`）（因为 IAM 的语句用 ARN 指向密钥）。会产生密钥的月费和 KMS 请求的费用。单价请在 [AWS KMS 的定价](https://aws.amazon.com/kms/pricing/)中，按区域和日期确认 | 安全负责人。`EnableArchiveVersioning`、`IngestSourceBucketName`（与导入源存储桶的 KMS 不同） |
| `SecondCopyBucketName` | 有条件 | String，空（不创建） | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`，区域用 `aws s3api get-bucket-location --bucket <名称>` | 为空时，删除之后的副本只有归档用存储桶中的 1 份（批准通知中会这样写明）。有值时，也会复制到同一区域的另一个已有存储桶，并进行同样的核对。不能使用其他区域（从 Access Point 直接复制到其他区域的存储桶时是 `AccessDenied`。“限制与未确认事项”）。只有在因故障或误删的需要而要求保存 2 份副本时才指定。存储桶需要事先创建（堆栈不会创建） | 数据所有者和安全负责人。`ArchiveBucketName`（使用不同的存储桶） |

#### 组 3：选择文件的条件

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | 可默认 | Number，`131072`（128 KiB） | 0 以上 | 这不是需要查询的值。卷中小文件的数量，在已挂载的主机上用 `find <挂载点> -type f -size -128k -print -quit` 等命令查看有无 | 小于该值的文件不会被选中。S3 Standard-IA、S3 One Zone-IA 和 S3 Glacier Instant Retrieval 对每个对象最低按 128 KB 计费，S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 则对每个对象增加 40 KB 的元数据（[S3 存储类别的比较](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)）。在小文件很多的卷上，数量 × 40 KB 可能比实际数据还大。每次执行时，可以用启动时输入的 `minSizeBytes` 降低 | 数据所有者。`storageClass`（启动时的输入） |
| `ExcludePatterns` | 可默认 | CommaDelimitedList，VM 磁盘映像、DB 的数据和日志、表格式元数据共 16 个模式（全文见 `template.yaml`） | 无 | 在已挂载的主机上，按扩展名查看卷中有哪些种类的文件（例如 `find <挂载点> -type f -name '*.parquet' -print -quit`）。哪个应用会让哪个目录保持打开状态，请询问应用的负责人 | 默认值是起点，不是完整的清单。请根据自己的环境，补充持续写入的文件，以及与其他文件一体才有意义的文件（例如 `*.parquet`）的类型。**如果在堆栈的参数中写入值，默认的清单会被替换**（不会追加）。只有卷中完全没有这类文件时，才可以设为空。添加的方法，见“选择依据与警告”的 `ExcludePatterns` | 数据所有者和应用负责人。`ExcludePrefixes` |
| `ExcludePrefixes` | 可默认 | CommaDelimitedList，空 | 无 | 因保全（法律保留）、审计、争议中等原因不能触碰的文件夹，向数据所有者和法务询问后列成清单 | 用逗号列出不能触碰的文件夹的前缀（例如 `legal-hold/`）。堆栈中的值始终有效，启动时的输入只能追加，不能去除。是否属于保全对象，由使用者的法务判断，本模式不能代替。如果存在保全对象，就不要保持为空 | 数据所有者。`ExcludePatterns` |
| `LargeFileThresholdBytes` | 可默认 | Number，`5368709120`（5 GiB） | 1048576〜5368709120 | 这不是需要查询的值。Lambda 的读取速度，用较小的 `maxFiles` 运行 1 次 `dryRun=true`，根据 `record` 函数的耗时估算 | 超过该值的文件由 Fargate 处理。`FargateImageUri` 为空时，这些文件被排除在对象之外，计入 `skipped`。默认值是一次 `CopyObject` 的上限。Lambda 在 15 分钟时被中止，因此如果 1 个读取的速度 × 900 秒小于该值，就调低（一次测量中，5.3 GB 用了 69.8 秒，约 76 MB/s）。范围是 1 MiB〜5 GiB | 基础设施管理员。`FargateImageUri`、`FargateCpu`、`FargateMemory` |

#### 组 4：批准与职责分离

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | 可默认 | String，`true` | AllowedValues: true, false | 这不是需要查询的值 | 为 `true` 时，执行删除的运行需要启动者的 ARN（`requestedBy`），批准者是同一主体时会被拒绝。正式环境保持 `true`。`false` 用于验证，允许启动者自己批准。该值是调用方的申报，实际的主体要用 CloudTrail 确认。只有把启动和批准的 IAM 角色分开，才算实现了职责分离 | 安全负责人。`ApprovalSigning`、`requestedBy`（启动时的输入） |
| `ApprovalSigning` | 可默认 | String，`true` | AllowedValues: true, false | 这不是需要查询的值 | 为 `true` 时，每次批准都用 KMS 的非对称密钥签名，并在删除之前验证。可以在删除之前检测到对台账和清单的改写。费用是 1 个密钥，以及 `Sign` 和 `Verify` 的请求（单价请在 [AWS KMS 的定价](https://aws.amazon.com/kms/pricing/)中确认）。`false` 不创建密钥，也检测不到批准记录的篡改。正式环境是否设为 `false`，由组织决定。签名密钥即使删除堆栈也会保留，月费会持续产生（[签名密钥的保存](#签名密钥的保存)）。`true` → `false` → `true` 切换后，会新建签名密钥，切换之前批准的导入全部被 `APPROVAL_SIGNATURE_INVALID` 拒绝（2026-12-08，2 次执行的全部 10 个文件）。请在没有等待批准的执行时切换，已批准但尚未执行的导入和删除，要从批准重新开始（[签名密钥的保存](#签名密钥的保存)） | 安全负责人。`AuditPrincipalArn`、`RequireSeparateApprover` |
| `AuditPrincipalArn` | 有条件 | String，空（可以验证的只有 delete 函数的角色） | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <名称> --query Role.Arn --output text` | 这是运行 `tools/verify_approval_chain.py` 的审计用 IAM 角色（或用户）的 ARN。只允许 `kms:Verify` 和 `kms:GetPublicKey`，不附加 `kms:Sign`。不要传入 assumed-role 的会话 ARN。密钥策略会点名这个 ARN，所以要在部署之前创建角色（[批准者角色与启动者角色的示例](#批准者角色与启动者角色的示例)）。`ApprovalSigning=false` 时会被忽略 | 审计负责人。`ApprovalSigning` |
| `ApprovalTimeoutHours` | 可默认 | Number，`72` | 1〜720 | 询问批准者，最晚什么时候可以响应 | 范围为 1〜720。批准的等待超过该时间时，执行会以 `States.Timeout` 结束，不会删除任何内容（用 1 小时确认过）。跨越连休的运维要设长，当天就要决定的运维要设短 | 批准者所在的组织。`ApprovalAlarmHours`（要比它小）、`NotificationEmail` |
| `ApprovalValidityHours` | 可默认 | Number，`24` | 1〜720 | 根据数量和 `MapConcurrency`，估算批准之后的删除所需时间（256 KiB 的文件 1,000 个的执行，`MapConcurrency=1` 时整体为 69 分 10 秒，10 时为 7 分 7 秒。包含批准的等待，各 1 次的值） | 范围为 1〜720。这是从批准到删除完成的允许时间。太短时，批准会在删除完成之前失效，剩下的会回到 `VERIFIED`，需要重新批准。太长时，批准之后停止执行的情况下，已批准的条目保持有效的时间会变长。导入时，S3 Glacier 的还原等待也包含在这个时间中。默认的 24 对 S3 Glacier Deep Archive 的 `Bulk` 不够。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5` 导入 5 个文件时，还原在 3 小时 1 分〜3 小时 11 分完成，执行的整体为 3 小时 30 分 26 秒。此时 `ApprovalValidityHours=1` 为 5/5 `APPROVAL_EXPIRED`，24 为 5/5 `INGEST_VERIFIED`（2026-12-09，各 1 次）。S3 Glacier Deep Archive 的 `Bulk`、`ApprovalValidityHours=72`、`MapConcurrency=5` 时，执行耗时 36 小时 31 分 36 秒，结果为 5/5 `INGEST_VERIFIED`。S3 Glacier Flexible Retrieval 的 `Standard` 下 5 个文件的串行，在 `MapConcurrency=1`、24 时耗时 17 小时 31 分 14 秒（2026-12-10，各 1 次。[追加确认的结果](#追加确认的结果)）。以 `Standard` 以下的取回方式导入时，请设为比还原所需时间加上 `RestorePollMinutes` 的延迟更长的时间。依据是 1 个环境的各 1 次观测，不是一般规律（[导入](#导入)）。依据见“选择依据与警告”的 `ApprovalValidityHours` | 安全负责人和运维负责人。`MapConcurrency`、`ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | 可默认 | Number，`24` | 1〜720 | 这不是需要查询的值 | 范围为 1〜720。批准请求等待回答超过该时间时，`ApprovalPendingAlarm` 会触发。要比 `ApprovalTimeoutHours` 小（如果更大，会在告警之前因超时而结束）。测量每 15 分钟一次，因此即使设为不到 1 小时，也只会以 15 分钟为单位响应 | 运维负责人。`ApprovalTimeoutHours`、`NotificationEmail` |

#### 组 5：并行度与恢复的等待

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `MapConcurrency` | 可默认 | Number，`1` | 1〜1000 | 在执行期间查看 CloudWatch 的文件系统指标 `DataReadBytes` 和 `NetworkThroughputUtilization`，以及业务客户端的延迟 | 这是同时处理的文件数，归档和恢复都会使用。每个文件会被读取 2 次，并且同一个卷还要承接业务的读写，所以默认为 1。提高之前，请先测量对业务的影响。实测值，以及达到 Lambda 并发执行数上限时的行为，见“选择依据与警告”的 `MapConcurrency` 和[并行度的决定方法](#并行度的决定方法)。导入时使用 S3 Glacier 的 `Standard` 以下的还原时，保持 1 的话会逐个文件等待还原（5 个文件的串行耗时 17 小时 31 分 14 秒，见[导入](#导入)）。提高之后，还原请求会同时发出（`MapConcurrency=5` 时 5 个请求在 2 秒之内发出，3 小时 1 分〜3 小时 11 分完成。2026-12-09，2 个堆栈各 1 次）。与批准有效期的关系，见 `ApprovalValidityHours` 的行 | 运维负责人和存储管理员。`ApprovalValidityHours`、`RestorePollMinutes` |
| `RestorePollMinutes` | 可默认 | Number，`30` | 1〜720 | AWS 的记载：S3 Glacier Flexible Retrieval 的 `Expedited` 为 1〜5 分钟，`Standard` 为 3〜5 小时，`Bulk` 为 5〜12 小时。S3 Glacier Deep Archive 的 `Standard` 在 12 小时以内，`Bulk` 在 48 小时以内（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查阅） | 范围为 1〜720。这是确认还原是否完成的间隔。太短会增加状态转换，太长会延迟发现完成。还原数分钟即可完成的 `Expedited` 设短一些，需要数小时的 `Standard`、`Bulk` 和 S3 Glacier Deep Archive 则设为默认值以上。相对于 `RestoreMaxWaitHours` 过短的值，会在创建和更新堆栈的时点被拒绝（模板的 `Rules` 的 `RestorePollMinutes1FitsRestoreMaxWaitHours` 到 `RestorePollMinutes7FitsRestoreMaxWaitHours`。在 CloudFormation 本体中的评估，还没有确认）。被拒绝的组合是：`1` 分钟时 `RestoreMaxWaitHours` 为 24 以上，`2` 分钟时为 48 以上，`3` 分钟时为 72 以上，`4` 分钟时为 96 以上，`5` 分钟时为 120 以上，`6` 分钟时为 143 以上，`7` 分钟时为 167 以上。`8` 分钟以上可以接受到 168 小时。以 `Expedited` 设短间隔时，也要降低 `RestoreMaxWaitHours`（例：`RestorePollMinutes=1` 和 `RestoreMaxWaitHours=6`）。在没有 `Rules` 的版本的堆栈中，更新可以通过，最初的恢复（`restore` 的 `select`）会以 `InvalidConfiguration` 失败。2026-12-08，用 `RestorePollMinutes=1` 和 `RestoreMaxWaitHours=72` 确认了 1 次，执行在开始 1 秒后失败（`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`）。运行时的拒绝（`restore` 和 `ingest` 的 `select`），与 `Rules` 分开保留（[能放入历史上限的最小值](#还原等待的间隔)）。实测的等待时间见“选择依据与警告”的 `RestorePollMinutes` | 运维负责人。`RestoreMaxWaitHours`、`tier`（恢复的输入） |
| `RestoreMaxWaitHours` | 可默认 | Number，`72` | 1〜168 | 在 [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)（2026-12-08 查阅）中，确认所用存储类别和 `tier` 的还原时间 | 范围为 1〜168。这是等待的上限，超过的条目会报告为 `RESTORE_TIMEOUT`。AWS 的记载是 S3 Glacier Deep Archive 的 `Standard` 在 12 小时以内，`Bulk` 在 48 小时以内，72 相当于在这 48 小时上加了余量。不使用 Deep Archive 的 `Bulk` 时可以调低 | 运维负责人。`RestorePollMinutes`、`storageClass`（启动时的输入） |

#### 组 6：日志与数据分类

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `DataClassification` | 可默认 | String，`RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | 在组织的数据分类表中确认原始数据的分类 | 这是写入清单、结果和批准记录中的分类标签。台账和清单中包含文件路径，而路径中可能包含个人姓名或项目的标识符，所以默认为 `RESTRICTED`。原始数据的分类不同时，与之保持一致。可选的值有 `INTERNAL`、`RESTRICTED`、`HIGHLY_RESTRICTED`（面向企业），以及 `CUI`、`CONFIDENTIAL`（面向公共部门）（定义在 `shared/data_classification.py`）。决定分类的是使用者 | 数据所有者。`ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | 可默认 | Number，`90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | 确认组织的日志保留规程 | 这是堆栈创建的所有日志组的保留天数。只能指定 CloudWatch Logs 接受的值（1、3、5、7、14、30、60、90、120、150、180、365、400、545、731、1096、1827、2192、2557、2922、3288、3653。[PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html)，2026-12-08 查阅） | 运维负责人。`StateMachineLogLevel` |
| `StateMachineLogLevel` | 可默认 | String，`ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | 这不是需要查询的值 | 从 `ERROR`（仅失败）、`ALL`（全部）、`FATAL`、`OFF` 中选择。执行的数据（文件的键），在任何级别下都不会进入日志。仅在调查期间设为 `ALL`，并考虑日志量与 `LogRetentionInDays` 的平衡 | 运维负责人。`LogRetentionInDays` |

#### 组 7：导入处理（可选）

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | 有条件 | String，空（不创建导入） | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`，区域用 `aws s3api get-bucket-location --bucket <名称>`，加密用 `aws s3api get-bucket-encryption --bucket <名称>` | 为空时，不创建导入的状态机。有值时，只允许对该 1 个存储桶进行读取和还原请求。对 Access Point 的 `CopyObject` 只限同一区域，因此源存储桶也在同一区域（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-12-08 查阅）。不能指定归档用存储桶（状态机会拒绝）。SSE-KMS 的存储桶，在部署之后要把该密钥的 `kms:Decrypt` 同时添加到 `IngestFunctionRole` 和 `IngestStateMachineRole`。只修正其中一个，失败只会转移到下一个阶段（2026-12-10，[追加确认的结果](#追加确认的结果)）。部署之后，要重新生成 Access Point 的策略，使其包含导入的角色。导入到 NTFS 样式的卷时，文件的所有者是 Access Point 的 WINDOWS 用户，ACL 继承自存放位置的父目录。源对象的 `file-owner` 等元数据不会反映到所有者和 ACL，`reapply.sh` 用于 NFS（在 NTFS 的卷上执行时的行为没有测量）。步骤和测量的结果，在[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)中 | 数据所有者和存储管理员。`ArchiveBucketName`（使用不同的存储桶）、Access Point 的策略（重新生成） |

#### 组 8：ONTAP REST 与 Fargate 共用的网络（可选）

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `VpcId` | 有条件 | String，空（不创建 ONTAP REST 和 Fargate） | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | 使用 ONTAP REST 或 Fargate 时指定。值只有 1 个，两者共用。到 ONTAP 管理端点的路径，来自文件系统所在的 VPC，因此指定该 VPC | 基础设施管理员。`SubnetIds`、`OntapSecretArn`、`FargateImageUri` |
| `SubnetIds` | 有条件 | CommaDelimitedList，空 | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | 用 `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"` 查看文件系统的子网，用 `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` 查看路由目标 | 用逗号分隔，写入 `VpcId` 中的 1 个以上的子网。ONTAP REST 的函数和 Fargate 的任务使用相同的子网。ONTAP REST 的函数除了管理端点之外，还需要通往 Secrets Manager 和 S3 的路径（NAT 网关或 VPC 终端节点）。Fargate 的路径见 `FargateAssignPublicIp` 一行。两者都使用时，选择有 NAT 的私有子网。理由见“选择依据与警告”的 `SubnetIds` 和[网络的前提](#网络的前提) | 基础设施管理员。`VpcId`、`FargateAssignPublicIp` |

#### 组 9：ONTAP REST API（可选。3 项一起决定）

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | 有条件 | String，空 | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <名称> --query ARN --output text`。使用包含末尾 `-XXXXXX` 的完整 ARN（[describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html)，2026-12-08 查阅） | 值是 JSON 的 `{"username": "...", "password": "..."}`。确认是用 ONTAP 文件系统整体的管理员 `fsxadmin` 进行的。只读的 REST 角色是否足够，没有测量。放入管理员用户时，请向批准者说明理由和范围。每个文件系统创建 1 个，并在标签（`FileSystemId`）中写明它属于哪个文件系统。不要重复发送认证失败的值。理由和传递密码的方法，见“选择依据与警告”的 `OntapSecretArn` | 存储管理员。`OntapManagementIp`、`VolumeUuid`、`VpcId` |
| `OntapManagementIp` | 有条件 | String，空 | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | 控制台：文件系统详情的“Administration”选项卡中有管理端点的 DNS 名称和 IP 地址（[Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html)，2026-12-08 查阅）。CLI：`aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | 这是文件系统的管理端点（不是 SVM 的）的 IPv4 地址或 DNS 名称。在附加到文件系统 ENI 的安全组中，允许来自 ONTAP REST 函数的安全组的 TCP 443（ONTAP REST API 使用 TCP 443。[Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html)，2026-12-08 查阅）。堆栈创建的安全组的 ID，在输出 `OntapRestSecurityGroupId` 中。在 WINDOWS 用户的 Access Point 上，进行 ONTAP 的审计和 ACL 的回读的工作，也使用同一个管理端点，但与堆栈的函数是不同的工作（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)） | 存储管理员。`OntapSecretArn`、`VolumeUuid`、`OntapVerifySsl` |
| `VolumeUuid` | 有条件 | String，空 | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`。`fsvol-ID` 是 `AccessPointAlias` 一行的命令中的 `Volume`。在 VPC 内的主机上，也可以通过 ONTAP REST 获取：`GET /api/storage/volumes?name=<卷名>&fields=uuid`（参考：[NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)） | 这是附加了 Access Point 的卷的 UUID。不是以 `fsvol-` 开头的 ID，而是 8-4-4-4-12 的十六进制。如果填入其他卷的 UUID，选择的结果会为空，原因很难看出来 | 存储管理员。`AccessPointAlias`、`OntapManagementIp` |
| `OntapPathPrefix` | 有条件 | String，空 | 无 | 这不是需要查询的值 | 这是 Access Point 的根所对应的卷内路径。空表示卷的根，已确认的配置全部为空。非空的情况没有测量 | 存储管理员。`VolumeUuid` |
| `OntapVerifySsl` | 有条件 | String，`false` | AllowedValues: true, false | AWS 的记载：ONTAP REST API 要么禁用 TLS 验证，要么信任 AWS 的 CA 证书包（`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<区域>.pem`）（[Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api)，2026-12-08 查阅） | 为 `false` 时，会通过不认证对端的连接发送 ONTAP 的凭据（路径在 VPC 内）。`true` 在当前的部署中不能使用（因为模板不会把证书传给函数）。保持 `false`，并收窄 `OntapRestSecurityGroup` 的出站目标和密钥的权限。正式环境选择哪一种，由组织的安全判断决定。`true` 不能使用的依据，见“选择依据与警告”的 `OntapVerifySsl` | 安全负责人。`OntapManagementIp` |

#### 组 10：Fargate（可选）

| 名称 | 类别 | 类型与默认值 | 约束 | 查询方法 | 选择方法 | 决定者，以及需要一起决定的项目 |
|---|---|---|---|---|---|---|
| `FargateImageUri` | 有条件 | String，空（不创建 Fargate） | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | 已 push 的镜像：`aws ecr describe-images --repository-name <仓库名> --query "imageDetails[].[imageTags,imageDigest]"`。URI 为 `<账户>.dkr.ecr.<区域>.amazonaws.com/<仓库>:<标签>` 或 `...@sha256:<摘要>` | 为空时不创建 Fargate，超过 `LargeFileThresholdBytes` 的文件被排除在对象之外。有值时，这些文件由 Fargate 处理。比起标签，推荐 `<仓库的 URI>@sha256:<摘要>` 的形式。镜像按 arm64 构建（[Fargate 的镜像](#fargate-的镜像)）。推荐的理由和摘要的获取方法，见“选择依据与警告”的 `FargateImageUri` | 基础设施管理员。`VpcId`、`SubnetIds`、`LargeFileThresholdBytes`、`FargateCpu`、`FargateMemory` |
| `FargateAssignPublicIp` | 有条件 | String，`DISABLED` | AllowedValues: ENABLED, DISABLED | 子网的路由目标：`aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`（`0.0.0.0/0` 的目标是 `igw-` 则为公有子网，`nat-` 则为经由 NAT） | 任务需要有可以获取镜像、并能调用 S3 和 DynamoDB 的路径（AWS 的记载：获取镜像需要通往互联网的路径，或 ECR 的 VPC 终端节点。[task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)，2026-12-08 查阅）。`ENABLED` 在公有子网中分配公有 IP。`DISABLED` 在私有子网中经由 NAT 网关。只用 VPC 终端节点封闭的配置，本模式没有确认 | 基础设施管理员和安全负责人。`SubnetIds`、`FargateImageUri` |
| `FargateCpu` | 有条件 | String，`2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | 这不是需要查询的值 | 从 `1024`、`2048`、`4096`、`8192`、`16384` 中选择。测量过的配置是 2048（2 vCPU）和 `FargateMemory=8192`（arm64），文件为 5.5 GiB 和 51 GiB。没有可作为更改依据的测量 | 基础设施管理员。`FargateMemory` |
| `FargateMemory` | 有条件 | String，`8192` | AllowedPattern: `^[0-9]{4,6}$` | 这不是需要查询的值 | 这是以 MiB 为单位的整数。与 `FargateCpu` 的组合由 ECS 的表决定：1024 为 2048〜8192（以 1024 为步长），2048 为 4096〜16384（以 1024 为步长），4096 为 8192〜30720（以 1024 为步长），8192 为 16384〜61440（以 4096 为步长），16384 为 32768〜122880（以 8192 为步长）。组合不匹配时，TaskDefinition 的创建会被拒绝（[Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html)，2026-12-08 查阅） | 基础设施管理员。`FargateCpu` |
| `FargateTimeoutSeconds` | 有条件 | Number，`7200` | 300〜86400 | 实测最大文件的耗时（51 GiB 的哈希计算和复制，在 2 vCPU、8 GiB 的 Fargate 上，从开始到批准请求为 13 分钟） | 范围为 300〜86400。这是 Fargate 的 1 个任务（1 个文件的哈希计算和复制，或恢复和核对）的上限。设为最大文件耗时的数倍。超时属于重试的对象 | 运维负责人。`LargeFileThresholdBytes`、`FargateCpu` |

### 选择依据与警告

这是“各组的表”中“选择方法”一列放不下的依据与警告。按与表中的行相同的名称分项书写。

- `AccessPointAlias`：网络源用 `aws s3control get-access-point --account-id <12 位> --name <名称> --query NetworkOrigin` 确认。VPC 源的 Access Point 会拒绝不经过该 VPC 的 VPC 终端节点的请求，所以在 VPC 之外运行的函数无法通过（[Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html)，2026-12-08 查阅）。文件系统用户在创建之后不能更改。选择方法见 [Access Point 的文件系统用户](#access-point-的文件系统用户)
- `ExcludePatterns`：只写 1 个，会使 VM 磁盘映像和数据库文件的保护失效。添加时，要接在 `template.yaml` 中默认清单的全部内容之后书写，或者使用启动时的输入 `excludePatterns`（只能追加）。分隔符是逗号，不能写含有逗号的名称
- `ApprovalValidityHours`：导入会在还原完成时再次确认批准。还原的等待很长时，批准会过期，该文件不会被复制（`NOT_APPROVED`，理由 `APPROVAL_EXPIRED`）。AWS 的记载是 S3 Glacier Deep Archive 的 `Bulk` 在 48 小时以内，`Standard` 在 12 小时以内（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查阅）。导入的 `tier` 默认为 `Bulk`，因此要把 `ApprovalValidityHours` 设为比 48 更长的值（例如 72），或者把导入的 `tier` 设为 `Standard`。AWS 的记载是通常的耗时（`Bulk` 通常在 48 小时以内，`Standard` 通常在 12 小时以内），并不是上限的保证。该值是同时用于归档删除有效期的共用参数，所以调高之后，批准之后停止执行的情况下，已批准的条目保持有效的时间也会变长。被拒绝的条目会保留在结果 JSON 的 `approvalExpired` 和台账的 `notCopiedReason=APPROVAL_EXPIRED` 中。还原的费用已经付出，所以要调高 `ApprovalValidityHours`，重新进行导入。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5`、`RestorePollMinutes=30` 导入 5 个 256 KiB 的对象时，从还原请求到完成为 3 小时 1 分〜3 小时 11 分（2026-12-09，ap-northeast-1，2 个堆栈各 1 次。AWS 的记载是 3〜5 小时。[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查阅）。执行发现完成的是每 30 分钟的确认，最长在还原完成之后 28 分 34 秒。从批准到执行结束为 3 小时 30 分 26 秒，`ApprovalValidityHours=1` 时 5/5 为 `APPROVAL_EXPIRED`，24 时 5/5 为 `INGEST_VERIFIED`。还原的费用，在过期时也已经付出。以 `Standard` 以下的取回方式导入时，请把 `ApprovalValidityHours` 设为比还原所需时间加上 `RestorePollMinutes` 的延迟更长的时间。`MapConcurrency=1` 的 5 个文件的串行，合计耗时 17 小时 31 分 14 秒，在 `ApprovalValidityHours=24` 之内，结果为 5/5 `INGEST_VERIFIED`。S3 Glacier Deep Archive、`MapConcurrency=5`、`ApprovalValidityHours=72` 时，`Standard` 耗时 8 小时 30 分 35 秒，`Bulk` 耗时 36 小时 31 分 36 秒，均为 5/5 `INGEST_VERIFIED`（2026-12-10，各 1 次。[追加确认的结果](#追加确认的结果)）。该值的依据是 1 个环境的观测，不是一般规律
- `MapConcurrency`：在 128 MBps 的文件系统上处理 4 个 2 GiB 的文件，同时从另一个 NFS 客户端对同一个卷读取 4 KiB，其延迟在 `MapConcurrency=4` 时为 p99 554 ms，在 1 时为 p99 2.7 ms（各 1 次）。256 KiB 的文件很多时，设为 10 使整体耗时从 69 分钟缩短到 7 分钟。达到账户的 Lambda 并发执行数上限时，会对 `Lambda.TooManyRequestsException` 最多重试 3 次，用尽重试的条目变为 `FAILED`。导入时等待 S3 Glacier 的还原的话，`MapConcurrency=1` 会逐个文件依次等待，所以整体耗时约为还原时间乘以文件数。`MapConcurrency=4` 时，4 个还原请求在 0.2 秒内发出，第 5 个文件等待空出的名额（2026-12-08，S3 Glacier Flexible Retrieval 的 `Standard`，1 次）
- `RestorePollMinutes`：实测的等待时间（均为 1 次）是，S3 Glacier Flexible Retrieval 的 `Standard` 第 1 个为 3 小时 10 分钟，`Bulk` 为 5 小时 28 分钟，S3 Glacier Deep Archive 的 `Standard` 约为 8 小时 21 分钟。AWS 的记载是，S3 Glacier Flexible Retrieval 的 `Expedited` 为 1〜5 分钟，`Standard` 为 3〜5 小时，`Bulk` 为 5〜12 小时，S3 Glacier Deep Archive 的 `Standard` 在 12 小时以内，`Bulk` 在 48 小时以内（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-08 查阅）
- `SubnetIds`：即使把 Lambda 连接到公有子网，也无法访问互联网（[Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html)，2026-12-08 查阅）。如果为了 Fargate 而选择公有子网（`FargateAssignPublicIp=ENABLED`），同一子网中的 ONTAP REST 函数就无法到达 Secrets Manager 和 S3。这是因为连接到公有子网的 Lambda 的 ENI 不会分配公有 IP
- `OntapSecretArn`：本模式使用的 ONTAP REST API，只有读取卷中文件的列表和属性（`/api/storage/volumes/{uuid}/files`）。ONTAP 的管理用户可能因认证失败的反复发生而被锁定。次数请在 ONTAP 的文档中确认。为了不让密码留在命令历史中，从文件（权限 600）传入（[部署前收集值的命令](#部署前收集值的命令)的 5）
- `OntapVerifySsl`：设为 `true` 时，管理端点的证书不是由公共 CA 签名，所以验证失败，会在选择阶段停止（在实际环境中确认）。函数中有读取环境变量 `ONTAP_CA_CERT_PATH` 所指证书的实现，但该模板中没有把证书传给函数的设置
- `FargateImageUri`：该镜像的任务会把超过 5 GiB 的文件的校验和写入台账，而这个值是删除的依据。标签可以被改指到另一个镜像。摘要用 `aws ecr describe-images --repository-name <仓库> --image-ids imageTag=<标签> --query 'imageDetails[0].imageDigest' --output text` 获取。用标签指定时，要把 ECR 仓库的标签设为不可变（immutable）。模板只接受带标签或 digest 的引用

### 需要一起决定的组合

下面的组合，在模板的 `Rules` 中设置了规则，使 CloudFormation 在部署之前就拒绝。`Rules` 的评估，在 cfn-lint 和 SAM 的转换中确认过，但在 CloudFormation 本身中是否被评估，没有确认。

| 组合 | 检查 | 失败时 CloudFormation 的显示（英文） |
|---|---|---|
| 使用 ONTAP REST 或 Fargate | 只要设置了 `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid`、`FargateImageUri` 中的任何一个，`VpcId` 就不能为空 | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| ONTAP REST 的 3 项 | 只要设置了 `OntapSecretArn`、`OntapManagementIp`、`VolumeUuid` 中的任何一个，3 个都要设置 | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| 第 2 份副本 | `SecondCopyBucketName` 与 `ArchiveBucketName` 不同 | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| 导入源 | `IngestSourceBucketName` 与 `ArchiveBucketName` 不同 | `IngestSourceBucketName must not be the archive bucket.` |
| 前缀 | `ArchivePrefix` 不是 `manifests/` | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| 还原等待的间隔 | `RestorePollMinutes` 为 1〜7 时，`RestoreMaxWaitHours` 在该间隔下能放入历史上限的范围内（1 分钟为 23 以下，2 分钟为 47 以下，3 分钟为 71 以下，4 分钟为 95 以下，5 分钟为 119 以下，6 分钟为 142 以下，7 分钟为 166 以下。8 分钟以上到 168） | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |
| Fargate 的 CPU 与内存 | 各 `FargateCpu` 对应的 `FargateMemory`（MiB）。1024 为 2048〜8192，2048 为 4096〜16384（到这里以 1024 为步长），4096 为 8192〜30720（以 1024 为步长），8192 为 16384〜61440（以 4096 为步长），16384 为 32768〜122880（以 8192 为步长）（[Amazon ECS 的 Task CPU and memory](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html)，2026-12-08 确认） | `For FargateCpu <n>, FargateMemory must be one of: …（MiB）.` |

`Rules` 无法检查的组合，用表中的“选择方法”来确认。

| 组合 | 需要确认的事项 |
|---|---|
| `ApprovalAlarmHours` 与 `ApprovalTimeoutHours` | 让 `ApprovalAlarmHours` 小于 `ApprovalTimeoutHours`（设为相等或更大时，会在告警之前因超时而结束） |
| `SubnetIds` 与 `VpcId` | `SubnetIds` 要使用 `VpcId` 中的子网。设置了 `VpcId` 之后，也要设置 1 个以上的 `SubnetIds`。保持为空时，没有可以放置 ONTAP REST 函数和 Fargate 任务的子网（`cfn-lint` 会对空值给出警告。部署中的结果，没有确认） |
| `ApprovalValidityHours` 与删除的耗时 | 设得比批准之后删除完成所需的时间更长 |
| `FargateAssignPublicIp` 与子网 | 与子网的种类（公有，还是经由 NAT）保持一致 |
| `AccessPointAlias` 与 `AccessPointArn` | 使用同一个 Access Point 的 2 种写法。IAM 两者都需要，只有一个时，部署能通过，但执行时会被拒绝 |

### 不应保持默认值的条件

- `ExcludePatterns`：卷中有默认的 16 个模式之外的“持续写入的文件”或“与其他文件一体的文件”时（例如 `*.parquet`）
- `ExcludePrefixes`：存在保全（法律保留）对象的文件夹时
- `DataClassification`：原始数据的分类与 `RESTRICTED` 不同时
- `MapConcurrency`：卷还在承接业务读写期间，保持为 1
- `RequireSeparateApprover` 与 `ApprovalSigning`：正式环境保持 `true`
- `ApprovalTimeoutHours`：向批准者确认，是否与批准者可以响应的时间一致
- `EnableArchiveVersioning`：希望能从覆盖或误删中恢复批准记录和副本时，设为 `true`

### 部署前收集值的命令

```bash
# 1. Access Point: 别名、ARN、状态、所附加的卷、文件系统用户
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. 网络源（必须是 Internet）
aws s3control get-access-point --account-id <12 位的账户 ID> --name <Access Point 的名称> --query NetworkOrigin
# 3. 卷: UUID、安全样式、快照与分层的设置、junction path、文件系统
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. 文件系统: VPC、子网、管理端点
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. ONTAP REST 的凭据（密码从文件传入。creds.json 为 {"username":"<用户名>","password":"<密码>"}，权限 600）
aws secretsmanager create-secret --name <名称> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <名称> --query ARN --output text
```

### `samconfig.toml` 的写法

- 空值写作 `"Name=\"\""`。只有 `"Name="` 的行，会被 SAM CLI（在 1.169.0 中确认）以 `is not a valid format` 拒绝，部署不会开始。默认值为空的参数，也可以删除该行
- 列表把逗号分隔的内容作为 1 个元素，不要加空格（`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`）
- `ExcludePatterns` 的行不在示例中。写入值之后，默认的清单会被替换。设为空时，默认的保护会全部失效
- 示例中参数的排列，与 CloudFormation 控制台的组相同

### Access Point 的文件系统用户

Access Point 的文件系统用户在创建之后不能更改。需要重新选择时，重新创建 Access Point，并替换 `AccessPointAlias` 和 `AccessPointArn`。

| 用户 | 在本模式中的行为（环境见“测量记录”） | 限制 |
|---|---|---|
| UNIX root | 可以读取、复制、删除所有者为 1234:5678、模式为 640 的文件 | 不会发生基于所有者和模式的拒绝。权限的边界只剩 AWS 一侧（IAM 和 Access Point 的策略） |
| 非 root 的 UNIX 用户（`pcuser`、uid 65534，测量 1 次） | 自己所拥有的目录中的文件被删除了。在 root 所有的 755 目录中，副本创建成功，但 `DeleteObject` 为 `AccessDenied`，条目停留在 `DELETING`，结果为 `COMPLETED_WITH_ERRORS`，文件保留了下来 | 请选择可以写入对象目录的用户。无法删除的文件会保留 |
| LDAP 的 UNIX 用户（UNIX 样式。用 LDAP 和 ns-switch 解析名称） | 用 `ldapuser1` 和 `ldapuser2`，创建分别为 3/3 和 1/1 `AVAILABLE`。导入的文件的所有者，是 LDAP 的 `uidNumber` 和主组的 `gidNumber`（NFSv3 中为 20001:20100 和 20002:20200） | 需要 SVM 的 LDAP 配置，以及 ns-switch 的 `passwd` 和 `group`。无法解析时，约 40 秒之后为 `FAILED`。即使停止 LDAP，已解析的用户的数据操作也持续了 32 分 25 秒。步骤见 [LDAP 的 UNIX 用户作为 Access Point 文件系统用户的步骤](#ldap-的-unix-用户作为-access-point-文件系统用户的步骤) |
| 把加入 AD 的域用户的名称用作 `UnixUser`（UNIX 样式） | 除非 SVM 中有同名的 UNIX 用户，否则创建以 `FAILED` 结束（`Failed to lookup the provided user in ONTAP.`），`AVDGOVK\authorized` 的形式和仅用户名的形式都一样。向 SVM 的 files 中添加 UNIX 用户后变为 `AVAILABLE`。`win_unix` 的名称映射没有被参照（2026-12-10，`FAILED` 7 次，`AVAILABLE` 2 次） | 请先在 SVM 的 files 或 LDAP 中创建 UNIX 用户，并决定 uid 和 gid。需要与 AD 的 SID 对应时，请使用 NTFS 样式的卷和 WINDOWS 类型的 Access Point。判断方法见[在已加入 AD 的 SVM 上导入的决定事项](#在已加入-ad-的-svm-上导入的决定事项) |
| Windows 用户（NTFS 样式。未加入 AD 的 CIFS 服务器的本地用户，以及加入 AD 的 SVM 的域用户） | 3 个文件的归档、删除和 `Expedited` 的恢复都通过了 | 加入 AD 的 SVM 需要能够到达域控制器（[部署与运维的前提条件](#部署与运维的前提条件)的 8）。NTFS 的所有者和 ACL 不会恢复（[属性的重新设置](#属性的重新设置)）。导入时，事先在存放位置的父目录上设置 ACL，并包含 Access Point 的用户（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)） |

### 网络的前提

Access Point 使用网络源为 `Internet` 的。因为 `ontap_rest` 之外的 9 个 Lambda 函数在 VPC 之外运行，Step Functions 的 SDK 集成也从 VPC 之外调用 Access Point。网络源在创建之后不能更改。

| 组成部分 | 运行的位置 | 访问的目标 | 路径的选择 |
|---|---|---|---|
| `select`、`record`、`ledger`、`approval`、`delete`、`summarize`、`restore`、`ingest`、`watchdog` 各函数 | VPC 之外 | Access Point、归档用存储桶、DynamoDB 等 | AWS 的公共端点（不需要设置） |
| `ontap_rest` 函数 | `SubnetIds` 的 VPC 之中 | ONTAP 管理端点的 TCP 443、Secrets Manager、S3 | NAT 网关，或者 Secrets Manager 的接口终端节点加 S3 的网关终端节点。即使放在公有子网中，Lambda 的 ENI 也没有公有 IP，无法访问外部（[AWS 文档](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html)，2026-12-08 确认） |
| Fargate 的任务（超过 5 GiB 的文件） | `SubnetIds` 的 VPC 之中 | Access Point、归档用存储桶、DynamoDB、ECR、CloudWatch Logs | NAT 网关，或者公有子网加 `FargateAssignPublicIp=ENABLED`。只用 VPC 终端节点封闭的配置，本模式没有测量 |

ONTAP REST 函数要到达管理端点，需要在文件系统网络接口的安全组中，允许来自 `OntapRestSecurityGroup` 的 TCP 443。该安全组的 ID 在堆栈的输出 `OntapRestSecurityGroupId` 中。

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### 并行度的决定方法

`MapConcurrency` 是同时处理的文件数。在 128 MBps 的第 1 代 `SINGLE_AZ_1` 上，`MapConcurrency=1` 时，文件系统的 `NetworkThroughputUtilization` 最大为 58 %，对同一个卷的 NFS 探针读取为 p99 2.7 ms。为 4 时，使用率最大为 113 %，p99 为 554 ms（4 个 2 GiB 的文件，各 1 次。“Performance Considerations”）。对没有测量过的配置，从下面的起点开始每次增加 1，并在每个阶段查看这两个值。

| 吞吐量容量 | 起点的 `MapConcurrency` | 依据 |
|---|---|---|
| 128 MBps（第 1 代 `SINGLE_AZ_1`） | 1 | 已测量 |
| 384 MBps | 3 | `0.58 × 384 ÷ 72` 的计算（把 1 个读取约设为 72 MB/s 得到的值）。没有测量 |

需要调回的条件是：执行期间 `NetworkThroughputUtilization` 的最大值超过 58 %，或者业务客户端的 p99 超过执行前的 2 倍。把 `MapConcurrency` 调低 1。（从新的执行开始生效。）还要确认账户的 Lambda 并发执行数（`aws lambda get-account-settings --query 'AccountLimit'` 中的 `UnreservedConcurrentExecutions`）是 `MapConcurrency` 的数倍。

### 还原等待的间隔

恢复和导入的还原等待，在每个文件的执行中，每隔 `RestorePollMinutes` 重复一次。一次执行的历史最多 25,000 个事件。一次重复按 14 个事件计算（Wait 2、Task 5、Task 5、Choice 2。这是根据事件的种类算出的值，没有在执行历史中测量）。放不进上限 80 % 的 `RestorePollMinutes`，在创建和更新堆栈时会被模板的 `Rules` 拒绝（在 CloudFormation 本体中的评估，还没有确认）。通过了 `Rules` 的值，也会被 `restore` 和 `ingest` 的 `select` 以 `InvalidConfiguration` 拒绝。在 2026-12-08 的实际环境中，没有 `Rules` 的版本的堆栈接受了 `RestorePollMinutes=1`、`RestoreMaxWaitHours=72` 的更新，最初的恢复在 1 秒后变为 `InvalidConfiguration`。`RestorePollMinutes=1` 时可以接受的 `RestoreMaxWaitHours` 为 23 以下（因为 `floor(24 × 60 ÷ 1) × 14` 为 20,160，超过上限 80 % 的 20,000）。

| `RestoreMaxWaitHours` | 最大重复次数（`RestorePollMinutes=1` 时） | 可接受的 `RestorePollMinutes` 的最小值 |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1,440 | 2 |
| 48 | 2,880 | 3 |
| 72（默认） | 4,320 | 4 |
| 168（最大） | 10,080 | 8 |

### 启动时的输入

这是开始执行时的输入（JSON）。它不是模板的参数。实现在 `shared/archive_verify/plan.py` 中。布尔值用 JSON 的 `true` / `false` 传入。字符串 `"false"` 是输入错误（CloudFormation 的参数是 `"true"` / `"false"` 的字符串）。

#### 归档（`archive` 状态机）

| 名称 | 类型 | 是否必须 | 默认值 | 范围与内容 |
|---|---|---|---|---|
| `olderThanDays` | 整数 | 必须 | 无 | 0 以上。`selection=MTIME` 选择自最后修改起，`ATIME` 选择自最后访问起，超过这个天数的文件 |
| `runId` | 字符串 | 可选 | Step Functions 执行的名称 | `[A-Za-z0-9._-]` 的 1〜64 个字符。以 `-items`、`-selection`、`-candidates`、`-approval`、`-approval-signed`、`-result`、`-reapply`、`-map-results`、`-delete-results`、`-ingest-results` 结尾的值，以及包含 `-restore-` 的值，是输入错误（因为 `manifests/` 之下的键会与其他执行的相同） |
| `dryRun` | 布尔值 | 可选 | `true` | 设为 `false` 时执行到删除。即使是 `true`，也会创建副本 |
| `storageClass` | 字符串 | 可选 | `DEEP_ARCHIVE` | `GLACIER_IR`、`GLACIER`、`DEEP_ARCHIVE`。最短保管期限为：`GLACIER_IR` 和 `GLACIER` 90 天，`DEEP_ARCHIVE` 180 天。`dryRun=true` 也会写入该类别，所以试用的执行要明确指定类别 |
| `selection` | 字符串 | 可选 | `MTIME` | `MTIME`、`ATIME`。`ATIME` 需要 ONTAP REST 的参数 |
| `maxFiles` | 整数 | 可选 | `1000` | 1〜100,000。这是一次执行的上限。试用的执行设为 5〜20 |
| `prefix` | 字符串 | 可选 | 空 | 作为对象的键的前缀。以 `/` 开头的，以及包含 `..` 的段，是输入错误 |
| `requestedBy` | 字符串 | `dryRun=false` 且 `RequireSeparateApprover=true` 时必须 | 无 | 启动者的主体 ARN（`aws sts get-caller-identity --query Arn --output text`）。2,048 个字符以下 |
| `captureAttributes` | 字符串 | 可选 | `selection=ATIME` 时为 `ONTAP_REST`，其他情况为 `NONE` | `NONE`、`ONTAP_REST`。`ONTAP_REST` 需要 ONTAP REST 的参数 |
| `minSizeBytes` | 整数 | 可选 | `MinFileSizeBytes`（131,072） | 0 以上。不选择小于该大小的文件 |
| `excludePatterns`、`excludePrefixes` | 字符串数组 | 可选 | 空 | 50 项以下，每项 512 个字符以下。会追加到堆栈的值上（不能去除） |
| `allowOversize` | 布尔值 | 可选 | `false` | 设为 `true` 时，也会选择超过 50 GiB 的文件。恢复时不会复制到 Access Point（`RESTORED_IN_BUCKET`） |
| `resume` | 布尔值 | 可选 | `false` | 设为 `true` 时，对中断执行的 `runId` 进行删除的整理（`reconcile`）和重新批准 |

#### 恢复（`restore` 状态机）

| 名称 | 类型 | 是否必须 | 默认值 | 范围与内容 |
|---|---|---|---|---|
| `runId` | 字符串 | 必须 | 无 | 要恢复的对象的台账中的 `runId`（归档执行的 `runId`） |
| `keys` 或 `prefix` | 字符串数组，或字符串 | 二选一 | 无 | 要恢复的键的清单，或者前缀。两者都有，或者两者都没有的输入，是输入错误 |
| `tier` | 字符串 | 可选 | `Bulk` | `Expedited`、`Standard`、`Bulk`。这是 S3 Glacier 还原的层级 |
| `days` | 整数 | 可选 | `7` | 1〜365。保留还原出的临时副本的天数 |
| `retryMismatched` | 布尔值 | 可选 | `false` | 设为 `true` 时，只对 `RESTORE_MISMATCH` 的条目，用存储桶中的副本覆盖并重新恢复 |
| `restoreRunId` | 字符串 | 可选 | Step Functions 执行的名称 | 恢复执行的标识符。规则与 `runId` 相同 |

#### 导入（`ingest` 状态机）

见“处理流程”的“导入”一节中的表（只有设置了 `IngestSourceBucketName` 时才能使用）。

## 处理流程

### 归档

![结构图。AWS Step Functions 调用 AWS Lambda、AWS Fargate 和 Amazon DynamoDB，并请求批准。文件从卷经 S3 Access Points 复制到 S3 Glacier 存储桶，第 2 个存储桶为可选](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[深色背景版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

启动时的输入，见“参数的选择”中的[启动时的输入](#归档archive-状态机)。`olderThanDays` 必须指定，`dryRun` 的默认值是 `true`。`dryRun=false` 的执行，在 `RequireSeparateApprover=true`（默认）时，必须把启动者的主体 ARN 填入 `requestedBy`。

| 步骤 | 处理 | 实现 |
|---|---|---|
| 1. 选择 | `MTIME`：Access Point 的 `ListObjectsV2` 的 `LastModified`。`ATIME`：ONTAP REST API 的 `accessed_time`（VPC 内的 Lambda）。应用排除设置（“从选择中排除的项目”的表） | `select`、`ontap_rest` |
| 2. 记录 | 把大小、ETag、SHA-256、CRC64NVME，以及能取得时的 uid、gid、mode、mtime、atime 记入台账。5 GiB 以下由 Lambda 处理，超过的部分由 Fargate 处理 | `record`、Fargate 的任务 |
| 3. 复制 | 5 GiB 以下用 SDK 集成的 `copyObject`（`SHA256`，把台账的 ETag 作为 `CopySourceIfMatch`）。超过的部分用 Fargate 的分段复制（`CRC64NVME`） | Step Functions、Fargate |
| 4. 核对 | 把存储桶的 `HeadObject`（`ChecksumMode=ENABLED`）的大小和校验和与台账比较。不一致时以 `MISMATCH` 保留，并排除在删除对象之外 | `ledger` |
| 5. 第 2 份副本（可选） | 从 Access Point 复制到同一区域的另一个存储桶，并进行同样的核对。不一致时排除在删除对象之外 | Step Functions、`ledger` |
| 6. 请求批准 | 把一致的清单写入 `manifests/<runId>.json`，通过 SNS 通知，并用 `waitForTaskToken` 等待。清单和通知中包含的内容，列在这张表之后 | `approval` |
| 7. 记录批准 | 只在 `dryRun=false` 时执行。批准者与启动者相同时拒绝。不同时，把清单中各文件在台账中从 `VERIFIED` 变为 `APPROVED`，并写入 `manifests/<runId>-approval.json` | `approval` |
| 8. 删除 | 只处理台账为 `APPROVED` 的文件。对每个文件，确认 Access Point 和副本，只有所有确认都通过时才调用 `DeleteObject`。确认的内容和结果的处理，列在这张表之后 | `delete` |
| 9. 记录 | `manifests/<runId>-result.json` 和 EMF 的指标（数量、字节数、排除的数量）。如果残留 `DELETING` 或 `APPROVED`，则为 `COMPLETED_WITH_ERRORS` | `summarize` |

步骤 6 的清单和通知中包含下面的内容。

- 清单中包含选择的条件（`selectionRule`）和各文件的修改时间（ONTAP 返回时，为最后访问时间）。
- 通知中包含选择的条件、存储类别和最短保管期限、大小，以及清单的 SHA-256。
- 存在只有 1 份副本的文件时，通知中也包含相应的警告。
- 存在超过 50 GiB 而无法恢复到 Access Point 的文件时，通知中也包含相应的警告（通过复制保留在归档用存储桶中）。
- 对删除的批准，通知中也包含 1 句确认备份保留期限的话。

步骤 8 对每个文件按下面的顺序执行。

1. 把 Access Point 的 ETag 和大小与台账比较。
2. 对归档用存储桶中的副本（设置了 `SecondCopyBucketName` 时，也包括第 2 份副本）执行 `HeadObject`（带校验和），并与台账的校验和比较。
3. 全部相同时，调用 `DeleteObject`。
4. ETag 或大小不同时，以 `CHANGED` 保留。
5. 副本不存在、校验和不同、没有校验和或无法读取时，变为 `NOT_VERIFIED`（status 为 `archive copy missing or changed: …`），文件不会被删除。
6. 暂时性的失败（限流、5xx）会重试。

`selection=ATIME` 依赖于卷的 atime（最后访问时间）的更新设置。使用之前，要在 ONTAP 中读取下面 2 个设置。用 ONTAP REST API 的非公开 CLI 读取 `GET /api/private/cli/volume?volume=<卷名>&fields=atime_update,atime_update_period` 即可读取（不需要 ssh）。用 ONTAP 的命令读取时，用 `ssh fsxadmin@<文件系统管理端点的 DNS 名称>` 连接，在 `set -privilege advanced` 之后执行 `volume show -vserver <SVM 名称> -volume <卷名> -fields atime-update,atime-update-period`（这条 ssh 的路径，没有为本 README 执行过）。ONTAP 的命令参考，把 `-atime-update` 说明为“读取文件时是否更新 inode 的最后访问时间”的设置，并写明默认值为 `true`。`-atime-update-period` 是两次更新之间至少要间隔的秒数，只在 `-atime-update` 启用时使用。该页面没有写默认值（[volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html)，2026-12-08 查阅）。2026-12-08，在第 1 代 `SINGLE_AZ_1`（128 MBps）的 1 个卷上用 REST 读取，`atime_update` 为 `true`，`atime_update_period` 为 `0`（1 次。其他设置没有测量）。

本模式的读取会更新所读文件的 atime。dry run（哈希计算和复制的读取）、经由 Access Point 的其他读取、NFS 的读取、`touch -a`，全都会把 atime 变成当前时间。因此，在 `selection=ATIME` 的 dry run 之后，用相同的输入运行 `olderThanDays` 为 1 以上的 `selection=ATIME`，结果为 0 个。实测（2026-12-08，各 3 个文件）如下。把 atime 恢复到 10 天前的 3 个文件，用 `olderThanDays=5` 的 dry run 选择，3 次中有 3 次，读取之后 atime 立即变成当前时间，用相同的输入接着运行的执行选中了 0 个。NFS 的读取和 `touch -a` 也使 atime 变成当前时间（各 3 个文件，3 次中 3 次）。更新出现在 ONTAP 的文件列表中，有一定的延迟，在经由 Access Point 的读取之后，晚于 7 秒、在 28 秒以内（3 次。读取后 7、20、21 秒时看不到，14、27、28 秒时能看到）。恢复的读取也读取同一个卷，但恢复的读取对 atime 的影响，没有测量。想用 `selection=ATIME` 选择的文件，请不要在另一次执行之前读取。dry run 之后想在正式运行中选中相同的候选时，使用 `selection=MTIME`。

有无法解释的 0 个。6 次确认中有 2 次，恢复 atime 之后立即的选择为 0 个，8 秒之后和 80 秒之后选中了相同的文件。当时没有取得 ONTAP 的响应，所以上面的延迟是否能解释，没有确认。更改 `atime_update` 和 `atime_update_period` 的情况，没有测量。

即使是 `dryRun=true`，也会进行到步骤 6。也就是说，会执行复制，并产生归档用类别的保管费用（有最短保管期限）。试用时请把 `maxFiles` 设小。不会执行删除。结果的 `outcome` 的含义，见“首次 dry run”的表。删除之前的确认，用来防止这样的情形：在复制之后的核对（`VERIFIED`）到删除之间（包含批准的等待），副本被删除或被替换，只有卷上的文件被删除了。

台账的状态按 `SELECTED`、`RECORDED`、`COPIED`、`VERIFIED`、`APPROVED`、`DELETING`、`DELETED`、`RESTORED`、`RESTORE_VERIFIED` 的顺序推进，中途的出口是 `CHANGED`、`MISMATCH`、`FAILED`、`SKIPPED_TOO_LARGE`、`RESTORE_MISMATCH`、`RESTORED_IN_BUCKET`。可以删除的只有 `APPROVED`（设置了 `SecondCopyBucketName` 时，是已完成第 2 份副本核对的）。

已使用的 `runId` 是输入错误。其他执行刚以同一个 `runId` 开始，台账中还没有条目的期间，也是一样（`already used by another execution`）。在清单结束之前失败的执行的 `runId` 也不能使用，所以要使用新的 `runId`。只有继续中断的执行时，才对同一个 `runId` 附加 `"resume": true`（[中断的删除的修复](#中断的删除的修复)）。结尾与 `manifests/` 之下的键重叠的 `runId` 也是输入错误（结尾的清单见[启动时的输入](#归档archive-状态机)的 `runId` 一行）。

归档用存储桶的键中包含 `runId`，所以 dry run 和正式运行，以及改写之后的重新归档，不会互相覆盖对象。没有版本控制时，覆盖会变成对之前对象的删除，在有最短保管期限的类别中，可能产生提前删除的费用。复制中途停止的执行（停留在 `SELECTED`、`RECORDED`、`COPIED` 的条目），不能用 `resume` 继续。用新的 `runId` 重新选择时，旧 `runId` 的副本会以台账不是 `VERIFIED` 的状态残留在归档用存储桶中。在有最短保管期限的类别中，它们是提前删除费用的对象，所以旧的副本要与台账的条目核对之后，由有权限的主体删除。

从选择中排除的项目：

| 条件 | 默认 | 理由 |
|---|---|---|
| 超过 50 GiB | 排除，并在台账中记录 `SKIPPED_TOO_LARGE`。可以用 `allowOversize: true` 包含 | 官方页面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 查阅）写明了 "Maximum object size is 50 GiB for uploads, but you can download objects larger than that"。恢复是对 Access Point 的写入，所以超过的文件不会复制到 Access Point。会请求 S3 Glacier 的还原，在台账中记录 `RESTORED_IN_BUCKET`，由使用者从存储桶的键直接下载 |
| 小于 `MinFileSizeBytes` | 131,072 字节（128 KiB）。可以用输入的 `minSizeBytes` 更改 | 根据 [Amazon S3 存储类别的比较](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)（2026-11-26 查阅），Standard-IA 和 Glacier Instant Retrieval 对每个对象最低按 128 KB 计费，Glacier Flexible Retrieval 和 Deep Archive 则对每个对象增加 40 KB（32 KB 按该类别的单价，8 KB 按 Standard 的单价）的元数据。对于小文件，这部分会比实际数据还大 |
| `ExcludePatterns`（glob）、`ExcludePrefixes` | `ExcludePatterns` 是“参数的选择”的表中的默认值，`ExcludePrefixes` 为空 | 堆栈的值始终应用，输入的 `excludePatterns`、`excludePrefixes` 只能追加。属于保全（法律保留）对象的前缀要放在这里 |

Iceberg、Delta、Hive 格式的表的数据文件、使用中的数据库文件、VM 的磁盘映像（`*.vmdk`、`*.vhd`、`*.qcow2` 等）必须排除。本模式是逐个移动文件，不了解表的元数据，也不了解哪些进程正在打开文件。表要先用表自身的功能（分区的分离、快照的过期）整理，然后只把分离之后的路径作为对象。是否属于保全对象，是使用者的法务判断，本模式不能代替。

`ExcludePatterns` 的默认值，是列出了容易引发实际事故的文件类型的起点，不是完整的清单。VM 的磁盘映像（`*.vmdk`、`*.vhd`、`*.vhdx`、`*.vdi`、`*.qcow2`）由 VM 打开并持续写入，所以逐个文件移动会产生损坏的副本。数据库的数据和日志文件（SQL Server 的 `*.mdf`、`*.ndf`、`*.ldf`，MySQL InnoDB 的 `*.ibd`，Oracle 的 `*.dbf`）由数据库打开并写入。表格式元数据的目录（Delta 的 `_delta_log/`、Hudi 的 `.hoodie/`、Iceberg 的 `metadata/`）持有数据文件的清单，所以只移动数据文件会损坏表。核对区分大小写（`*.VMDK` 不匹配）。名为 `metadata/` 但不是 Iceberg 的目录也会被排除。`*.parquet` 这样的表的数据文件没有放入默认值。请补充自己环境的排除模式。只有卷中完全没有这类文件时，才可以设为空。

### 恢复

输入是 `runId`，以及 `keys` 或 `prefix` 二选一。可以指定 `tier`（默认 `Bulk`）和 `days`（默认 7）。
1. 在台账中选择 `DELETED` 的文件。`DELETING` 和 `CHANGED` 的文件，只要归档用存储桶中有副本，也会选择（以便恢复删除中断时残留的条目）
2. Access Point 中已经有相同键时，以 `EXISTS` 保留，不覆盖。台账的条目保持 `DELETED`，并附加 `restoreRunId`、`restoreOutcome=EXISTS`、`restoreNote`（说明 Access Point 上已有文件，没有写入任何内容）。这个把记录写入台账的变更，只用单元测试确认过，没有在实际环境中确认（在 2026-12-08 的实际环境确认中，`EXISTS` 的结果只在执行输出中，台账保持 `DELETED`）。即使看台账的 `status`，卷上已有的文件也不一定与原文件相同。需要时，把该文件的 SHA-256 与归档用存储桶中的副本比较。这个确认进行 2 次。第 1 次在还原请求之前，第 2 次在 S3 Glacier 的还原等待刚结束之后，即复制之前。超过 5 GiB 的文件，在 Fargate 的任务开始写入之前还会再确认一次，存在时不写入，作为失败保留（记入结果的 `failed`）。确认与写入之间的空窗，见“限制与未确认事项”
3. 对 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的对象请求 `RestoreObject`（S3 Glacier Instant Retrieval 不需要）
4. 完成的等待采用轮询（每隔 `RestorePollMinutes` 读取 `HeadObject` 的 `Restore` 头，到 `RestoreMaxWaitHours` 时中止）。没有使用 EventBridge 的 `Object Restore Completed`。存储桶的 EventBridge 通知已启用，所以以后可以切换
5. 从存储桶用 `CopyObject` 复制到 Access Point（超过 5 GiB 的用 Fargate）。台账为 `RESTORED`
6. 把恢复的文件从 Access Point 重新读取并计算哈希，与台账的 SHA-256、CRC64NVME 和大小比较（超过 5 GiB 的用 Fargate）。一致则为 `RESTORE_VERIFIED`，不同则为 `RESTORE_MISMATCH`
7. 写入用于重新设置属性的脚本 `manifests/<runId>-reapply.sh`，以及这次恢复的结果 `manifests/<runId>-restore-<restoreRunId>-result.json`。脚本的对象只限 `RESTORE_VERIFIED` 的文件。结果文件的内容与执行输出的 `reapply` 相同（`outcome`、`files`、`restoreMismatch`、`restoredNotVerified`、`restoredInBucketOnly`、`failed`），再加上 `runId`、`restoreRunId`、`resultKey` 等。写入结果文件的这一变更，只用单元测试确认过，没有在实际环境中确认。2026-12-08 实际环境的恢复（2 次）没有写入，结果只在执行输出（`reapply.outcome`、`reapply.failed`）中

超过 50 GiB（Access Point 的上传上限）的文件，会请求 S3 Glacier 的还原，在还原结束之后不会复制到 Access Point。台账变为 `RESTORED_IN_BUCKET`，理由保留在台账的 `restoreNote` 中。恢复的文件在归档用存储桶的 `archiveKey` 中，用 `aws s3 cp s3://<归档用存储桶>/<archiveKey> <保存位置>` 下载（临时副本在 `days` 指定的天数之后消失）。

恢复的结果（`manifests/<runId>-restore-<restoreRunId>-result.json` 等，恢复执行所写入的结果）的 `outcome`，如果有下面 4 项中的任何一项，则为 `COMPLETED_WITH_ERRORS`，一项也没有则为 `COMPLETED`。

- `RESTORE_MISMATCH` 的条目
- 停留在 `RESTORED` 而未核对的条目
- 失败的条目，或者还原的等待超过 `RestoreMaxWaitHours` 的条目（结果的 `failed`）
- 只恢复到归档用存储桶中的条目（结果的 `restoredInBucketOnly`。包含存储桶、`archiveKey` 和 `s3Uri`）

归档用存储桶中的副本已经消失时，条目的结果为 `FAILED`，台账会附加 `restoreOutcome=FAILED` 和 `restoreError`（`status` 保持 `DELETED`，卷上不会写入任何内容）。`restoreError` 是把 AWS SDK 的错误（`S3.NoSuchKeyException`）原样转成 JSON 的字符串，不是易读的说明文字。它会出现在结果的 `failed` 中，`outcome` 为 `COMPLETED_WITH_ERRORS`（2026-12-08，1 次。在 `EnableArchiveVersioning=false` 的存储桶中，对副本执行 `DeleteObject` 之后用 `Expedited` 恢复）。

超过 50 GiB 的文件的恢复，在 AWS 上确认过 1 次（2026-12-06，ap-northeast-1，51 GiB 的文件，`Standard`）。对已还原的对象的恢复，在 1 分钟内以 `RESTORED_IN_BUCKET` 结束，结果为 `COMPLETED_WITH_ERRORS` 和 `restoredInBucketOnly` 的 S3 URI。用 `aws s3 cp` 从该 URI 复制到 NFS 的卷，用了 420 秒，SHA-256 与原文件一致。

恢复的文件，所有者为 0:1，模式为 644，修改时间为恢复的时刻（“测量记录”的环境的确认）。原来的值不会通过 `CopyObject` 恢复。

`RESTORE_MISMATCH` 是指恢复到 Access Point 的文件与台账的值不一致的条目。默认不作为恢复的对象选择。直接选择的话，Access Point 中已有相同键的文件，所以会以 `EXISTS` 保留。重新执行时，在恢复的输入中附加 `"retryMismatched": true`（JSON 的布尔值）。有这个指定时，只有该 `runId` 的台账现在为 `RESTORE_MISMATCH` 的条目才是对象，并用归档用存储桶中的副本覆盖 Access Point 中不一致的文件。其他状态的条目，即使有这个指定，也不会覆盖已有的文件。覆盖之后，与此前一样重新读取，变为 `RESTORE_VERIFIED` 或 `RESTORE_MISMATCH`。

各层级的恢复等待（S3 Glacier Flexible Retrieval，1 次 2 个 256 KiB 的文件，`MapConcurrency=1`）：`Standard` 的第 1 个文件在请求 3 小时 10 分钟之后恢复，第 2 个在 6 小时 17 分钟之后恢复。`Bulk` 的第 1 个文件在请求 5 小时 28 分钟之后恢复，第 2 个在 10 小时 54 分钟之后恢复。恢复的状态机在 Map 中以 `MaxConcurrency` = `MapConcurrency` 对每个文件进行还原请求和完成的等待。默认的 1 时，第 2 个文件的还原请求要在第 1 个恢复之后才发送，所以 N 个文件的执行大约需要还原时间的 N 倍。在等待很长的层级恢复时，请调高 `MapConcurrency`。这个值也决定归档时复制的并行度（[并行度的决定方法](#并行度的决定方法)）。等待间隔的限制，见[还原等待的间隔](#还原等待的间隔)。51 GiB（54,760,833,024 B）的 1 个文件的 `Standard` 恢复（`GLACIER`），在请求约 3 小时 5 分钟之后完成（1 次）。在 S3 Glacier Deep Archive 的 `Standard` 上，用 `MapConcurrency=4` 恢复 2 个 256 KiB 的文件时（1 次），第 1 个在请求约 8 小时 21 分钟之后，第 2 个在其 5 分钟之后（`RestorePollMinutes=5` 的轮询间隔）恢复，两者都是 `RESTORE_VERIFIED`。因为 `MapConcurrency` 为 4，所以 2 个还原请求在开始时一并发送，文件之间没有互相等待。

### 导入

![结构图。AWS Step Functions 请求批准，对导入源 S3 存储桶的对象，如果是 S3 Glacier 则先还原，然后经 S3 Access Points 复制到卷并读回。已有的键不会被覆盖](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[深色背景版本](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

这是把存储桶中的对象，经 Access Point 复制到 FSx for ONTAP 卷的方向。它与归档方向相反，不删除源存储桶的对象，也不删除 Access Point 的文件。与归档不同，没有排除模式。如果把表格式数据（Iceberg、Delta、Hudi）的目录指定为 `prefix`，数据文件和元数据文件会被逐个文件（一次执行最多 1,000 个）复制，所以可能出现只复制了表的一部分的状态。请不要把表的目录作为导入的对象。要复制的对象，不是从台账，而是从源存储桶的清单（`prefix`）或指定的键（`keys`）中选择。这是与归档、恢复分开的状态机（堆栈的输出 `IngestStateMachineArn`），只有在部署时把源存储桶名称填入参数 `IngestSourceBucketName` 时才会创建。输入的 `sourceBucket` 必须与这个存储桶相同，IAM 也只限于这个存储桶的读取。如果把归档用存储桶指定为源，状态机会拒绝。

| 输入 | 是否必须 | 默认 | 内容 |
|---|---|---|---|
| `runId` | 必须 | | 台账的分类键。已使用的 `runId` 是输入错误 |
| `sourceBucket` | 必须 | | 与 `IngestSourceBucketName` 相同的存储桶 |
| `prefix` 或 `keys` | 二选一 | | 用于源存储桶清单的前缀，或者键的数组。以 `/` 结尾的键（文件夹标记）会被去除 |
| `targetPrefix` | 可选 | 空 | Access Point 上的存放位置。键为 `<targetPrefix><原来的键>`（不削减 `prefix`）。在 NTFS 样式的卷中，事先在这个存放位置的目录上设置 ACL，并包含 Access Point 的用户（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)） |
| `tier`、`days` | 可选 | `Bulk`、7 | S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的还原。与恢复相同 |
| `requireApproval` | 可选 | `true` | JSON 的布尔值。字符串 `"false"` 是输入错误 |
| `requestedBy` | 需要批准且 `RequireSeparateApprover=true` 时必须 | | 启动者的主体 ARN（申报） |
| `maxFiles` | 可选 | 100 | 一次执行的上限。最大 1,000。与归档的 `maxFiles`（默认 1,000，最大 100,000）是不同的值 |

`requireApproval` 的默认值是 `true`。省略时，会把清单写入 `manifests/<runId>.json` 并等待人的批准，批准之前不会复制任何内容。要省略批准，用 JSON 的布尔值传入 `"requireApproval": false`。

1. 列出源存储桶（`keys` 用 `HeadObject`），对每个文件，把大小、ETag、存储类别、整体校验和，以及 `file-owner`、`file-group`、`file-permissions`、`file-mtime` 的元数据，以 `INGEST_LISTED` 记入台账。条目带有 `direction: INGEST`
2. `requireApproval: true` 时，用与归档相同的 `approval` 函数、任务令牌和 SNS 通知来请求批准。批准的有效期是 `ApprovalValidityHours`，签名是 `ApprovalSigning`，两者都使用与归档相同的堆栈参数（没有导入专用的值）。`ApprovalSigning=true` 时，导入的每个文件在复制之前，都要通过与 `delete` 函数相同的验证（签名记录覆盖台账的条目）。不符合的文件不会被复制，该条目的结果为 `outcome: NOT_APPROVED`、`reason: APPROVAL_SIGNATURE_INVALID`（`status` 为 `approval signature invalid`）。这个理由会保留在 Step Functions 的条目输出和结果文件的 `notCopied` 中。台账的条目保持 `INGEST_APPROVED`，不会附加理由的属性（只有批准过期，才会在台账中写入 `notCopiedReason`）。2026-12-08，在批准之后改写台账的 `size`，确认了 1 次。与启动者相同的主体的批准为 `APPROVAL_REFUSED`。被批准的条目变为 `INGEST_APPROVED`。批准被拒绝和超时的情况，以 `REJECTED_OR_TIMED_OUT` 结束，不复制任何内容。为 `false` 时，不等待而直接进入步骤 3
3. 对每个文件，如果有批准，要确认该条目是当前执行设为 `INGEST_APPROVED` 的，并且批准在有效期之内。Access Point 中已有相同键时，记录 `EXISTS`，不覆盖。有 S3 Glacier 还原等待的文件，在等待之后再次确认这两点，然后复制。还原的等待超过 `ApprovalValidityHours` 时，批准过期，该文件不会被复制（`NOT_APPROVED`）。超过 5 GiB 的文件，在 Fargate 的任务开始写入之前再次确认是否存在相同的键，存在时不写入，把条目设为 `FAILED`
4. 对 S3 Glacier Flexible Retrieval 和 S3 Glacier Deep Archive 的对象请求 `RestoreObject`，每隔 `RestorePollMinutes` 确认是否完成（与恢复相同）
5. 超过 50 GiB 的对象不复制到 Access Point，记录 `RESTORED_IN_BUCKET`（保留 `restoreNote` 和 `s3Uri`）。使用者用 `aws s3 cp s3://<源存储桶>/<键> <NFS 的挂载点>` 从存储桶复制
6. 源对象带有整体校验和（CRC64NVME，或单个分段的 SHA-256）时，把该值作为期望值。没有时（多个分段的 SHA-256 是各部分的值的组合，不能与整体的值比较），`ingest` 函数在复制之前读取源对象，计算 SHA-256 和 CRC64NVME
7. 用 `CopyObject` 复制到 Access Point。把清单时的 ETag 作为 `CopySourceIfMatch`，所以清单之后源发生变化时会失败。超过 5 GiB 的部分用 Fargate 的分段复制。台账为 `INGESTED`
8. 从 Access Point 重新读取并计算 SHA-256 和 CRC64NVME，与期望值和大小比较。一致则为 `INGEST_VERIFIED`，不同则为 `INGEST_MISMATCH`。超过 5 GiB 的部分用 Fargate 重新读取

在执行的最后，写入 `manifests/<runId>-result.json`，输出 EMF 的指标（`IngestVerified`、`IngestMismatch`、`IngestExists`、`IngestFailed`、`IngestNotCopied`、`IngestBytesCopied`），发送通知，并删除残留的任务令牌。`outcome` 在全部为 `INGEST_VERIFIED` 或 `EXISTS` 时是 `COMPLETED`，残留其他状态时是 `COMPLETED_WITH_ERRORS`。`INGEST_MISMATCH` 的文件会留在 Access Point 中。这个方向不删除任何内容，所以是否清除，请看结果之后再决定。

导入的条目不会与归档的条目混在一起。条目带有 `direction: INGEST`，状态名（`INGEST_LISTED`、`INGEST_APPROVED`、`INGESTED`、`INGEST_VERIFIED`、`INGEST_MISMATCH`、`EXISTS`）不重叠，也不会变为 `APPROVED`，所以 `delete` 函数不会选择它们。为慎重起见，`delete` 函数会以 `NOT_APPROVED` 拒绝 `direction` 为 `INGEST` 的条目，恢复的选择也会把它们排除。

导入中使用 S3 Glacier 的 `Standard` 以下的取回方式时，要决定还原的等待与批准有效期的关系。S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5`、`RestorePollMinutes=30` 导入 5 个 256 KiB 的对象时，5 个还原请求在 2 秒之内发出，从请求到还原完成为 3 小时 1 分〜3 小时 11 分（2026-12-09，ap-northeast-1，2 个堆栈各 1 次。AWS 的记载是 3〜5 小时）。执行发现完成的是每 30 分钟的确认，因此是在还原结束之后最长 28 分 34 秒。从批准到执行结束，为 3 小时 30 分 26 秒。以 `ApprovalValidityHours=1` 导入同样的 5 个文件，5/5 为 `APPROVAL_EXPIRED` 而没有复制（`COMPLETED_WITH_ERRORS`），24 时 5/5 为 `INGEST_VERIFIED`（`COMPLETED`）。为 1 时，即使还原已经完成，再次确认是在批准的 3 小时 30 分之后，超过了有效期。还原的费用，在过期时也已经付出。`ApprovalValidityHours` 要设为比还原所需时间加上 `RestorePollMinutes` 的延迟（发现完成之前的最长时间）更长的时间。`MapConcurrency=1` 时，下一个文件的还原请求，在前一个文件的执行结束之后才发出，因此等待会按文件数累积。S3 Glacier Flexible Retrieval 的 `Standard`、`MapConcurrency=1`、`ApprovalValidityHours=24` 时，5 个文件的串行合计耗时 17 小时 31 分 14 秒（2026-12-10，1 次）。子执行逐个运行，每个约 3 小时 30 分，与 5 × 3.5 小时 = 17 小时 30 分一致。S3 Glacier Deep Archive、`MapConcurrency=5`、`ApprovalValidityHours=72` 时，`Standard` 耗时 8 小时 30 分 35 秒，`Bulk` 耗时 36 小时 31 分 36 秒，均为 5/5 `INGEST_VERIFIED`（各 1 次。`Standard` 的还原在请求之后 8 小时 10 分〜8 小时 25 分完成，`Bulk` 在 36 小时 1 分〜36 小时 31 分完成，都在 AWS 记载的 12 小时和 48 小时之内）。估算公式是（文件数 ÷ `MapConcurrency`，向上取整）×（还原所需时间 + `RestorePollMinutes`）。这些值是 1 个环境、每个设置 1 次的观测，不是一般规律。`Expedited` 的还原之后的复制走通了（2026-12-08，1 次）。

源对象带有 POSIX 元数据（`file-owner`、`file-group`、`file-permissions`、`file-mtime`。[Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) 和 [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html) 的指南中的格式）时，会对 `INGEST_VERIFIED` 的文件写入与恢复相同形式的 `manifests/<runId>-reapply.sh`。用法与“属性的重新设置”相同。模式只使用低 9 位，不继承 setuid 等。没有元数据时，所有者是 Access Point 的文件系统用户（在这个环境中为 0:1，模式 644，修改时间为复制的时刻）。

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### 导入的使用区分

| 情形 | 适用的手段 | 手段一侧的条件 |
|---|---|---|
| 仅此一次，1,000 个以下，希望留下批准和核对 | 本模式的导入 | 一个堆栈只能有一个源存储桶。键已存在时以 `EXISTS` 保留，不覆盖。即使源对象更新，第 2 次以后的执行也不会反映（不用于持续同步）。1,000 个文件的执行耗时，对于 1 KiB 的对象 1,000 个（S3 Standard，`ApprovalSigning=true`，包含批准的等待 13 秒），`MapConcurrency=1` 为 37 分 46 秒，4 为 10 分 7 秒（2026-12-08，各 1 次。向 NTFS 样式的卷（工作组的 CIFS 服务器、WINDOWS 的 Access Point、父目录上有明确的 ACL），以 `MapConcurrency=4` 导入同样的 1 KiB 的对象 1,000 个，用了 10 分 2 秒（2026-12-09，1 次）。因为与 UNIX 的测量是不同的文件系统，所以不解读为速度的差异。其他对象大小和包含还原的情况没有测量。归档一侧，256 KiB 的文件 1,000 个，`MapConcurrency=1` 为 69 分 10 秒） |
| 想对导入的文件应用 NTFS 的 ACL 和 ONTAP 的审计（NTFS 样式的卷） | 本模式的导入。事先在存放位置的父目录上设置 ACL | 不会继承源对象的权限和元数据。步骤和测量的结果，在[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)中 |
| 想让导入的文件的所有者成为 LDAP 的 UNIX 用户，并用 NFSv4 的审计 ACE 进行审计（UNIX 样式的卷）。想让调用方成为 OIDC 的身份 | 本模式的导入。把 Access Point 的文件系统用户设为 LDAP 的名称，调用方用 IAM 的角色收窄 | 需要 LDAP 和 ns-switch 的设置。调用方的身份，不会出现在文件的所有者中，也不会出现在 ONTAP 的审计中。步骤和测量的结果，在[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)的 LDAP、OIDC、NFSv4 的小节中 |
| 想从 S3 Glacier 导入并等待还原（S3 Glacier Deep Archive、S3 Glacier Flexible Retrieval） | 本模式的导入。把批准有效期设为比还原等待的估算更长 | 还原的等待包含在批准有效期中。`MapConcurrency=1` 时，等待会按文件数累积。实测值和估算公式见[导入](#导入)和[追加确认的结果](#追加确认的结果) |
| 源存储桶以 SSE-KMS 加密 | 本模式的导入。部署之后，把该密钥的 `kms:Decrypt` 同时添加到 `IngestFunctionRole` 和 `IngestStateMachineRole` | 模板不会添加 `kms:Decrypt`。没有它，所有文件都在 `HashSource` 阶段失败，只添加到 `IngestFunctionRole` 时，失败只会转移到 `IngestCopy` 阶段（2026-12-10，各 3 个文件。[追加确认的结果](#追加确认的结果)） |
| 需要持续同步、超过 1,000 个的迁移，或者完整继承元数据（包括 ACL） | 用于迁移和复制的 AWS 服务，或者 ONTAP 的功能 | 请在各自的文档中，确认对 FSx for ONTAP 的 S3 Access Points 的支持情况和可继承的元数据后再选择 |
| 手工操作即可的少量文件 | 用 `aws s3 cp` 等直接复制 | 核对和批准的记录要自己保留 |

### 对导入的文件应用权限与审计

把存储桶的对象导入后，它们会成为卷中的文件，成为 NTFS 的 ACL（UNIX 样式为模式和 NFSv4 的 ACL）和 ONTAP 审计的对象。本节写明配合导入设置权限和审计的步骤、期望的结果、失败时的判断方法，以及设计的指引。对象有 2 种。NTFS 安全样式的卷和文件系统用户为 WINDOWS 的 Access Point，在“ACL 与审计的设置步骤”之后的小节中。UNIX 安全样式的卷和文件系统用户为 UNIX 的 Access Point，在 LDAP、OIDC、NFSv4 的审计 ACE 的小节中。本节是技术上的设计指引，不是对法律和法规符合性的判断。

#### 导入要解决的需求与适合的手段

确认日期是 2026-12-09。右列是针对同一需求的其他选项的条件，不表示手段的优劣。

| 需求 | 本模式的导入所满足的部分 | 适合其他手段的条件 |
|---|---|---|
| 按部门划分可以查看导入文件的范围 | 导入的文件继承事先设置在存放位置的父目录上的 NTFS 的 ACL | 想只用 S3 API 为每个对象设置不同的权限。FSx for ONTAP 的 S3 Access Points 的兼容性表把 `PutObjectAcl` 列为不支持（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)）。适合使用 S3 的存储桶策略或标签进行控制 |
| 以 AD 的组为单位，把存储桶的数据提供给 SMB（Windows）的使用者 | 在加入 AD 的 SVM 中，把 AD 的组放入父目录的 ACL | 需要超过 1,000 个的迁移或持续同步。AWS DataSync 从 S3 复制到 SMB 的位置时，会把所有者设为指定的用户，权限从存放位置的父目录继承（[Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)） |
| 在文件一侧的审计日志中留下谁在什么时候打开了文件 | 在设置了 SACL 的父目录之下，导入的文件的创建和读取会留在 ONTAP 的审计中 | 想按调用方的 IAM 主体或 IP 地址筛选。这些不会出现在 ONTAP 的审计中，因此适合使用 CloudTrail 的数据事件 |
| 用快照、SnapMirror、备份、Autonomous Ransomware Protection（ARP）保护导入的数据 | 属于卷的功能，导入不会改变设置。本节的测量中没有设置 | 存储桶一侧的保护（版本控制、复制、生命周期）就足够。这些是存储桶的功能 |
| 把存储桶的过往数据只一次性放入卷中 | 带有列表、批准和核对的记录，从 1 个存储桶导入 | 持续同步、超过 1,000 个的迁移、完整继承元数据。“导入的使用区分”的表的“持续同步”的行 |
| 保持存储桶为正本，以 NFS 或 SMB 的文件读取 | 不适用。导入会创建副本，因此数据会同时留在存储桶和卷这 2 处 | Amazon S3 Files 把 POSIX 的所有者和权限保存在对象的用户定义元数据中（[POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)）。AWS Storage Gateway 的 S3 File Gateway 最多保存 10 个 SMB 的 ACL 条目，不处理 SACL（[Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)） |

#### 前提

- NTFS 的步骤，以卷是 NTFS 安全样式、Access Point 的文件系统用户是 WINDOWS 为前提。UNIX 样式的卷和 UNIX 用户的权限，由模式位或 NFSv4 的 ACL 判定（[Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)）。UNIX 样式的步骤和测量，在 LDAP、OIDC、NFSv4 的审计 ACE 的小节中
- SVM 的 CIFS 服务器是工作组或加入 AD 中的某一种。有下表的区别
- 有 1 台 Windows 客户端，用于通过 SMB 设置 ACL，并确认允许和拒绝。测量中通过 SSM 会话操作了 Windows Server 2022（t3.large）
- 有可以通过 HTTPS 到达 ONTAP 管理端点的位置（文件系统的 VPC 内），并有文件系统管理员的凭据。用于审计的设置和 ACL 的回读。这项工作与堆栈的 `OntapSecretArn` 不同，不能成为把管理员的凭据放入堆栈的密钥中的理由

| 项目 | 工作组的 CIFS 服务器（本地用户） | 加入 AD 的 SVM（域用户） |
|---|---|---|
| Access Point 的 WINDOWS 用户的写法 | `<CIFS 服务器名>\<用户名>` | `<域>\<用户名>` |
| 导入的文件的所有者的显示 | `<CIFS 服务器名>\<用户名>`，组为 `<CIFS 服务器名>\None` | `<域>\<用户名>`，组为 `Domain Users` |
| 向 ACL 添加用户或组 | Windows 客户端的 `icacls /grant` 和 `Set-Acl`，5 种方式都因转换错误而失败。把 SID 直接传给 .NET 的 `SetAccessControl` 就通过了 | 向 `icacls` 传入域的组名就通过了 |
| 以部门为单位的权限 | 只测量了把本地用户逐个放入 ACL 的情况。没有测量本地组 | 把 AD 的组（测量中为 GrpA、GrpB）放入了 ACL |
| ONTAP 审计的 `SubjectUserName`（S3 的路径） | `Not Present`（只有 SID） | `Not Present`（只有 SID） |
| ONTAP 审计的 `SubjectUserName`（SMB 的路径） | 可以解析 | 可以解析 |
| 域控制器的可达性 | 不需要 | 需要。不能到达时为 `InvalidBucketState`（[部署与运维的前提条件](#部署与运维的前提条件)的 8） |

#### ACL 与审计的设置步骤

这是测量中使用的命令。`<...>` 请替换为自己环境的值，示例的域 `EXAMPLE` 和 SVM 的名称也请替换。

1. 创建 WINDOWS 用户的 Access Point（如果已有用于导入的则不需要）。文件系统用户在创建之后不能更改。在同一个卷上可以创建第 2 个 Access Point。

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<用户名>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point 的名称> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point 的名称> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   `Lifecycle` 变为 `AVAILABLE` 之后，把别名用于 `AccessPointAlias`。

2. 通过 SMB 创建存放位置的父目录，并事先设置 ACL。**把 Access Point 的用户（或包含该用户的组）放入这个 ACL。** 不放入的话，导入会以 `AccessDenied` 结束，什么都不会创建。

   在加入 AD 的 SVM 中，向 `icacls` 传入组名。用于管理的用户也要放入 ACL。不放入的话，该用户将无法列出父目录之下的内容。

   ```powershell
   net use \\<SVM 的 DNS 名称>\<共享名> * /user:EXAMPLE\<管理用户>
   mkdir \\<SVM 的 DNS 名称>\<共享名>\<父目录>
   icacls \\<SVM 的 DNS 名称>\<共享名>\<父目录> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   在工作组中，`icacls` 和 `Set-Acl` 因本地用户的转换错误而失败，因此在 Windows PowerShell 5.1 中，只根据 SID 写入 DACL。本地用户的 SID，用 ONTAP REST 的 `/api/protocols/cifs/local-users` 读取。用 `SetAccessRuleProtection` 停止继承之后，立即添加 ACE。

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<SVM 的 DNS 名称>\<共享名>\<父目录>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<Access Point 的用户的 SID>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. 执行导入。无论是直接调用 `CopyObject`，还是向 `ingest` 状态机传入 `targetPrefix`，存放位置的键都设为 `<父目录>/...`。

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <父目录>/<键> --copy-source <源存储桶>/<键>
   ```

   在状态机中，在输入里放入 `"targetPrefix": "<父目录>/"`。存放位置是 `<targetPrefix><原来的键>`。

4. 通过 SMB，确认被允许的用户和未被允许的用户能否打开同一个文件。**2 个用户的连接，要用不同的服务器名称来建立。** 用同一个服务器名称更换凭据，会沿用之前的连接。每次连接都要确认退出代码。

   ```powershell
   net use * /delete /y
   net use \\<SVM 的 DNS 名称>\<共享名> * /user:EXAMPLE\<允许的用户>
   net use \\<SVM 的 IP 地址>\<共享名> * /user:EXAMPLE\<不允许的用户>
   Get-Content \\<SVM 的 DNS 名称>\<共享名>\<父目录>\<键>
   Get-Content \\<SVM 的 IP 地址>\<共享名>\<父目录>\<键>
   ```

5. 启用 ONTAP 的审计，并在父目录上设置 SACL。日志的存放位置，是用 FSx 的 API 创建的另一个卷（测量中为 5 GiB，junction path 为 `/audit_logs`）。下面的请求体是根据回读的设置组装的，实际测量中发送的请求体的全文没有保留。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端点>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名称>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<管理端点>/api/protocols/audit?svm.name=<SVM 名称>&fields=*"
   ```

   回读时确认 `enabled`、`events.file_operations`、`log_path`。在 `events` 中放入 `authorization_policy_change` 时，被以 `Unexpected argument` 拒绝。

   在父目录上设置的 SACL，是以 `ContainerInherit` 和 `ObjectInherit` 设置针对 Everyone 的成功审计（读取和写入）。测量中，工作组通过 SMB 写入 SACL，加入 AD 的则通过 ONTAP REST 设置。通过 SMB 写入的用户，要事先授予 `SeSecurityPrivilege`。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端点>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名称>"}, "name": "<CIFS 服务器名>\\<用户名>", "privileges": ["sesecurityprivilege"]}'
   ```

   SACL 的回读，用 `/api/protocols/file-security/permissions/<SVM 的 UUID>/<对以 junction path 开头的路径做 URL 编码后的值>`。用 ONTAP 的 CLI（`vserver security file-directory ntfs sacl`）设置的方法，没有测量。

6. 在 CloudTrail 中，启用 Access Point 的数据事件。下面的命令是根据 CloudTrail 文档中 `resources.type` 的值（`AWS::S3::AccessPoint`）组装的，本次测量中没有执行。测量中使用了以全部 Access Point 为对象的现有 trail，以及以名称以固定前缀开头的 Access Point 为对象的 trail。

   ```bash
   aws cloudtrail put-event-selectors --trail-name <trail 的名称> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. 读取 ONTAP 的审计文件和 CloudTrail 的日志，按键和时间进行比对。ONTAP 的日志，在关闭文件的操作（相当于 ONTAP 的 `rotate-log` 的操作）之后才能读取。CloudTrail 的数据事件，从投递目标的 S3 的日志文件中读取。

#### 期望的结果

条件：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），NTFS 样式的卷。工作组的 SVM 和加入 AD 的 SVM 是不同的文件系统。每个项目 3 次以上（状态机的完整执行，以及域控制器的不可达，为 1 次）。次数和各环境的结果，在[权限与审计的确认结果](#权限与审计的确认结果)中。

| 确认的项目 | 期望的结果 |
|---|---|
| 导入的文件的所有者和 ACL | 所有者是 Access Point 的 WINDOWS 用户。ACL 继承自父目录。与 `PutObject` 相同。隐式创建的目录也相同 |
| 父目录的 ACL 中没有 Access Point 的用户 | `CopyObject` 以 `AccessDenied` 结束，文件和目录都不会创建 |
| SMB 的允许和拒绝 | 被允许的用户可以读取和追加，未被允许的用户的读取、追加、列出被拒绝 |
| ONTAP 的审计（S3 的路径） | 在有 SACL 的父目录之下，`CopyObject` 为 4656（Create Object），`Source=HTTP`，用户只有 SID（名称为 `Not Present`）。`GetObject` 为 4663（Read Object）。没有区分 `CopyObject` 和 `PutObject` 的字段。没有 SACL 的父目录之下为 0 条 |
| ONTAP 的审计（SMB 的路径） | `Source=CIFS`，用户名可以解析 |
| CloudTrail 的数据事件 | 可以读到 `CopyObject` 的调用方（`userIdentity`）、存放位置的键、复制源的存储桶和键（`x-amz-copy-source`）。不会出现文件系统一侧的用户 |
| 带有 POSIX 元数据（`file-owner` 等）的对象 | 不会出错，也不会反映到所有者、ACL、更新时间。`HeadObject` 返回传入的值 |

#### 失败时的判断方法

| 症状 | 确认的内容 | 判断方法与处理 |
|---|---|---|
| `CopyObject` 为 `AccessDenied`，存放位置什么都没有创建 | 在父目录的 ACL 不包含 Access Point 的用户的配置下，工作组 6/6、加入 AD 7/7 被拒绝 | 用 `icacls` 或 ONTAP REST 读取父目录的 DACL，确认 Access Point 的用户或其组的 ACE。添加之后重新导入 |
| 对 Access Point 的操作为 `InvalidBucketState`（加入 AD） | 在删除了域控制器的安全组的全部入站规则的 1 次测量中，从 65 秒之后起 `CopyObject` 和 `PutObject` 失败 | 恢复通往域控制器的路径（安全组）。`HeadBucket` 成功不能作为可达的证据。恢复规则之后，失败仍间歇性地持续到约 18 分钟（观测到 1 次） |
| `icacls /grant` 或 `Set-Acl` 报 “No mapping between account names and security IDs”“Some or all identity references could not be translated”（工作组） | 认为是客户端无法转换本地用户的 SID（未确认）。直接写入 SID 也相同 | 用步骤 2 的 .NET 的 `SetAccessControl`，只写入 DACL |
| `icacls /inheritance:r` 之后，所有者也不能创建子项 | 在 3 个父目录上重现 | 在停止继承的同一个操作中，添加自己的 ACE |
| 未被允许的用户的读取看起来成功了 | 沿用了与同一个服务器名称之前的连接，或者没有查看连接的失败（1 次） | 执行 `net use * /delete /y` 之后，用 DNS 名称和 IP 地址区分服务器，确认连接的退出代码后重新测量 |
| 用于管理的用户既不能列出父目录，也不能执行 `icacls`（加入 AD） | 没有放入父目录的 ACL 的目录管理员用户不是 Domain Admins 的成员，也没有被当作 SVM 的存储管理员 | 用于管理的用户也要放入父目录的 ACL |
| SMB 的列出不是拒绝，而是“意外的网络错误”（加入 AD） | 未被允许的用户的 3 次列出中有 1 次 | 原因没有确认。与拒绝一样，读取父目录的 ACL 来确认 |
| ONTAP 的审计中没有记录 | 没有 SACL 的父目录之下为 0 条。日志在关闭之前不能读取 | 回读父目录是否有 SACL、审计是否为 `enabled`，关闭日志之后再读取 |

#### LDAP 的 UNIX 用户作为 Access Point 文件系统用户的步骤

UNIX 安全样式的卷的 Access Point，以名称接收文件系统用户（UNIX），由 ONTAP 把该名称解析为 UID 和 GID。解析由 SVM 的 name service switch（ns-switch）的设置决定，`passwd` 和 `group` 两者都需要有效的 source，例如 `files`（ONTAP 本地的 UNIX 用户和 UNIX 组）或 `ldap`（[Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)，2026-12-09 确认）。`UnixUser` 的项目只有名称，没有用来传递 UID 和 GID 的项目（[OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html)，2026-12-09 确认）。使用 LDAP 的 UNIX 用户，可以让导入的文件的所有者成为 LDAP 的 `uidNumber` 和 `gidNumber`。

下面的命令是测量中使用的。请把 `<...>` 换成自己环境中的值。ONTAP REST 以 `fsxadmin` 调用文件系统的管理端点。请求的正文是根据回读的设置组装的，没有保留实测中发送的正文的全文。LDAP 服务器是同一个 VPC 中的 OpenLDAP 2.6.10（Ubuntu 24.04），端口 389，明文，匿名读取。389 要从 FSx for ONTAP 的安全组中放行。LDAPS、STARTTLS、带绑定的情况没有测量（理由：时间）。

1. 以 RFC 2307 的模式，创建 SVM 的 LDAP 客户端的配置。`schema` 以 ONTAP 的默认模式名 `RFC-2307`（大写，连字符）传递。`rfc_2307` 不被 ONTAP 接受为模式名，以代码 4915203 被拒绝（1 次）。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端点>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名称>"}, "servers": ["<LDAP 服务器的 IP 地址>"], "schema": "RFC-2307", "base_dn": "<基础 DN>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<管理端点>/api/name-services/ldap?svm.name=<SVM 名称>&fields=*"
   ```

2. 把 ns-switch 的 `passwd` 和 `group` 设为 `files,ldap`。PATCH 会返回异步的作业，因此用回读来确认。

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<管理端点>/api/svm/svms/<SVM 的 UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<管理端点>/api/svm/svms/<SVM 的 UUID>?fields=nsswitch"
   ```

3. 把 LDAP 中存在的名称指定为 `UnixUser`，创建 Access Point。无论能否解析用户，创建的 API 都会返回 `CREATING`。用 `describe-s3-access-point-attachments` 等待，直到变为 `AVAILABLE` 或 `FAILED`。测量中为 12〜45 秒。

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<LDAP 中存在的用户名>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point 的名称> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point 的名称> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. 执行导入（`CopyObject`，或者状态机的 `targetPrefix`）。文件的所有者，通过 NFS 挂载后用 `ls -ln` 读取数值。在没有设置 ID 域的映射的环境中，NFSv4.1 的所有者无论哪个用户都显示为 65534，因此所有者的确认用 NFSv3 进行（下表）。

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <键> --copy-source <源存储桶>/<键>
   sudo mount -t nfs -o vers=3 <SVM 的 NFS 端点>:/<junction> /mnt/v3
   ls -ln /mnt/v3/<键>
   ```

   SVM 的 unix-user 缓存的设置，用下面的命令读取。测量中，把 `ttl` 设为默认的 `P1D` 和 `PT1M` 这 2 种（`PT1M` 时的回读，`ttl` 和 `negative_ttl` 均为 `PT1M`）。

   ```bash
   curl -sk --user fsxadmin "https://<管理端点>/api/name-services/cache/unix-user/settings/<SVM 的 UUID>"
   ```

#### LDAP 用户的期望结果

条件：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），UNIX 安全样式的卷。LDAP 的用户是 `ldapuser1`（uid 20001，主组 gid 20100）和 `ldapuser2`（uid 20002，主组 gid 20200）。组 `ldapgrp`（gid 20100）的成员只有 `ldapuser1`。次数和各条件，在 [LDAP、OIDC、UNIX 的审计、还原等待的确认结果](#ldapoidcunix-的审计还原等待的确认结果)中。

| 确认的项目 | 期望的结果 |
|---|---|
| 用只存在于 LDAP 的用户创建 Access Point | `AVAILABLE`（3/3）。LDAP 设置之前（1/1）、从 ns-switch 中去掉 `ldap` 的状态（3/3）、LDAP 和本地都没有的名称（3/3）、把数值的 UID 作为名称的情况（3/3）为 `FAILED`。API 的调用成功，39〜45 秒之后变为 `FAILED` |
| 导入的文件的所有者（NFSv3） | uid 是 LDAP 的 `uidNumber`，gid 是 LDAP 的 `gidNumber`（用户的主组），模式 644。`ldapuser1` 为 20001:20100，`ldapuser2` 为 20002:20200。`CopyObject` 和 `PutObject` 相同（每个 Access Point 各 3 次）。组的 `memberUid` 不会被使用 |
| 同一个文件的所有者（NFSv4.1） | LDAP 的用户和本地的 UNIX 用户（对照）都是 uid 65534、gid 65534（`nobody`）。在 NFSv3 中可以读取到数值。设置了 ID 域映射的情况没有测量 |
| 模式 640 的文件的读取（所有者 20001，组 20100） | uid 20001、gid 20100（所有者和组一致的一侧）用 NFSv3 可以读取 3/3。uid 20002、gid 20200 为 3/3 `Permission denied`。NFSv4.1 也相同（各 1 次）。在 S3 中，`ldapuser1` 的 Access Point 的 `GetObject` 为 3/3 成功，`ldapuser2` 的 Access Point 为 3/3 `AccessDenied` |
| LDAP 服务器的停止（停止 `slapd`，关闭端口 389） | 已解析的用户的 Access Point 保持 `AVAILABLE`，`CopyObject` 和 `PutObject` 持续成功。`ttl=P1D` 时 5 分 8 秒内 28/28，`ttl=PT1M` 时 32 分 25 秒内 96/96。停止期间，用已解析的名称创建 Access Point 为 `AVAILABLE`（3/3），用一次也没有解析过的名称为 `FAILED`（1/1）。在 6 小时 0 分 7 秒的停止（`ttl=PT1M`，1 次）中，对现有 6 个 Access Point 的 `CopyObject` 150/150 成功，没有出现 `MISCONFIGURED`。停止期间的创建中，已解析的 `ldapuser1` 为 3/3 `AVAILABLE`，一次也没有解析过的 `ldapuser9` 为 3/3 `FAILED` |
| LDAP 的 `uidNumber` 的更改 | 不会反映。通过现有 Access Point、通过新的 Access Point、通过清除 ONTAP 的 `unix-user` 缓存之后创建的 Access Point 的 `PutObject`，在默认的 `ttl`（`P1D`）和 `PT1M` 下，都创建了旧 uid 的文件（各 3/3）。删除该用户名的所有 Access Point 再重新创建，得到了新的 uid（1/1）。只删除最初的 1 个而保留其他的，得到的是旧 uid（1/1） |

根据这个结果，以下面几点为前提。

- 用户以名称传递。把数值的 UID 传给名称栏时的处理，在确认的范围内的文档（API 参考和用户指南）中没有找到，在实际环境中 3/3 为 `FAILED`。
- 已解析的 UID 和 GID，并没有在每个请求时去查询 LDAP。观测：更改 LDAP 的 `uidNumber` 之后，现有的 Access Point 和清除缓存之后创建的新 Access Point，都保持旧 uid（各 3/3）。ONTAP 自身的 LDAP 查询（相当于 `getpwbyname`）返回了新的 uid。规格的记载：`unix-user` 缓存的默认 `ttl` 为 24 小时，删除 `user-by-name` 即可清除（[settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html)，2026-12-09 确认）。AWS 的页面没有写 uid 是在创建时决定，还是在每个请求时决定（没有找到记载。2026-12-10 确认，查阅的页面：Troubleshooting S3 access point issues 和 OntapFileSystemIdentity）。判断：保留旧 uid 的层在 `unix-user` 缓存之外，其名称不明。假设是“只要同一用户名的 Access Point 还剩 1 个，就使用最初解析的 uid”。这来自各 1 次的观测，机制没有确认。下一步：更改 `uidNumber` 时，删除该用户的所有 Access Point 再重新创建，然后同时确认 `ls -ln`（实际的文件）和 `vserver services access-check authentication show-creds -node <node> -vserver <SVM> -unix-user-name <name> -show-partial-unix-creds true`（ONTAP 的解析）。不要写成清除缓存或缩短 `ttl` 就能反映。详情见 [Adoption Playbook 的备忘](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)
- 比 6 小时更长的停止的行为没有测量。在 6 小时 0 分 7 秒的停止（`ttl=PT1M`，1 次）中，现有的 Access Point 也没有变为 `MISCONFIGURED`。定期读取 `aws fsx describe-s3-access-point-attachments` 的 `Lifecycle` 和 `LifecycleTransitionReason`。

#### LDAP 的 Access Point 变为 FAILED 时的判断方法

| 症状 | 确认的内容 | 判断方法与处理 |
|---|---|---|
| 创建约 40 秒之后 `Lifecycle=FAILED`，`LifecycleTransitionReason.Message` 为 `Failed to lookup the provided user in ONTAP.` | LDAP 设置之前、LDAP 和本地都没有的名称、数值的 UID、从 ns-switch 中去掉 `ldap` 的状态，共 10 次，全部是这种形式 | 按顺序确认。(1) 名称是否存在于 LDAP（`ldapsearch`）。(2) 读取 SVM 的 LDAP 配置（步骤 1 的回读）。(3) ns-switch 的 `passwd` 和 `group` 两者中是否都有 `ldap`。(4) 是否以字符串传递名称。修正之后，用 `aws fsx detach-and-delete-s3-access-point --name <名称>` 删除 `FAILED` 的 Access Point 并重新创建（`FAILED` 的会保留在列表中） |
| `LifecycleTransitionReason` 的 `OntapError` 为空 | `FAILED` 的所有情况下都为空，只有 `Message` 中有内容 | API 参考中有的 `OntapError` 一栏，在这种失败中是空的。请读取 `Message` |
| 想在 ONTAP 中确认名称解析，但 `show-creds` 为 `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` 为 `405`，`cluster/nodes` 为 0 条（`fsxadmin` 的 REST，1 次） | 第一次调用返回了 `405`，因此无法用 REST 确认。2026-12-10 的测量中，带 `-node`、`-vserver`、`-unix-user-name` 的 `show-creds` 通过 REST 的私有 CLI 返回了 `200`（各 1 次。是否是调用形式的差异造成的，没有确认）。Access Point 的创建成败也能作为判断依据 |
| 刚把 ns-switch 恢复为 `files,ldap` 之后 | 70 秒之后的创建为 3/3 `AVAILABLE` | 恢复之后，不用等待就可以创建 |
| LDAP 停止期间的创建 | 已解析的名称为 `AVAILABLE`（3/3），一次也没有解析过的名称为 `FAILED`（1/1） | 恢复 LDAP 之后再创建 |

#### LDAP 的 TLS 设置与确认
这是在 ONTAP 与 LDAP 服务器之间使用 TLS 时的判断依据。汇总了 2026-12-10 的测量（ONTAP 9.19.1P4D3，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，1 台 OpenLDAP 2.6.10 服务器，自签名的 CA，每种情形 3 次，对 LDAP 的匿名读取）。各情形的服务器日志和设置，在 [Adoption Playbook 的备忘](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)中。

| 情形 | ONTAP 的 LDAP 设置与服务器证书 | Access Point 的创建（3 次） |
|---|---|---|
| 明文（对照） | 端口 389，不使用 TLS | 3/3 `AVAILABLE` |
| STARTTLS | 端口 389。服务器的 CA 已安装到 SVM，证书的 SAN 含有服务器的 IP | 3/3 `AVAILABLE`（服务器日志中有 `STARTTLS` 和 `TLS established`） |
| LDAPS | 端口 636（`ldaps_enabled`），证书相同 | 3/3 `AVAILABLE` |
| 由未安装到 SVM 的 CA 签名的证书（STARTTLS 和 LDAPS 各 3 次） | 与上面相同的设置 | 6/6 `FAILED` |
| 证书的 CN 和 SAN 与服务器的 IP 不一致（STARTTLS 和 LDAPS 各 3 次） | 与上面相同的设置 | 6/6 `FAILED` |
| 服务器没有 TLS（STARTTLS） | `slapd` 以 `Protocol error (2)` 回应 STARTTLS | 3/3 `FAILED` |

- 观测：无论原因如何，`FAILED` 的消息都是 `Failed to lookup the provided user in ONTAP`（15/15）。原因在 ONTAP 的 LDAP 状态（`GET /api/name-services/ldap/{svm.uuid}?fields=status`）中：CA 不一致时显示 `certificate verify failed (unable to get local issuer certificate)`，地址不一致时显示 `hostname (<IP>) does not match CN`。ONTAP 在 `PATCH` LDAP 配置时会核对连接，对无效的证书以 `400`（`Certificate verification failed`）拒绝。指定 `skip_config_validation=true` 时配置被接受，状态变为 `down`。ONTAP 没有在证书无效时回退到明文。为 STARTTLS 设置端口 636 的 `PATCH`，以 `400`（`Cannot use port "636" when "ldaps_enabled" is "false"`）被拒绝
- 规格的记载：STARTTLS 需要安装 LDAP 服务器的自签名根 CA 证书，端口保持默认的 389（[Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html)，2026-12-10 确认）。REST 的字段见 [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html)（2026-12-10 确认）。LDAPS 步骤的页面没有阅读
- 判断：能说的是：把自签名的 CA 安装到 SVM，服务器证书由该 CA 签名，并且服务器地址与 CN 或 SAN 一致时，STARTTLS 和 LDAPS 都能工作。CA 不一致、地址不一致、服务器没有 TLS 时，Access Point 无法创建。不能说的是：证书过期（理由：技术上困难。OpenSSL 3.0 的 `x509 -req` 无法创建过去日期的过期证书）、多台 LDAP 服务器、LDAPS 步骤的规格（理由：时间）
- 下一步：`servers` 中是 IP 地址时，在证书的 SAN 中放入同一个 IP。更改 LDAP 配置之后，创建 Access Point 之前，读取 `GET /api/name-services/ldap/{svm.uuid}?fields=status`，确认状态没有停留在 `down`。STARTTLS 不要更改端口

#### 在已加入 AD 的 SVM 上导入的决定事项
这是 2026-12-09〜2026-12-10（UTC）的测量：ONTAP 9.19.1P4D3，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），加入 AWS Managed Microsoft AD 的 SVM（启用 NFS v4.1 和审计），以 `MapConcurrency=4` 和 `ApprovalSigning` 导入。详情见 [Adoption Playbook 的备忘](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)。

- 所有者、ACL 与审计（NTFS 样式的卷，WINDOWS 类型的 Access Point）：导入 5 个文件的运行执行了 3 次，3/3 以 `INGEST_VERIFIED` 结束。导入的全部 15 个文件，所有者都是 Access Point 的域用户，ACL 继承自父目录。SMB 的允许与拒绝，9 项确认全部与期望一致（与导入用户相同的 `authorized` 被允许，`denied` 和不在 Administrators 中的 `Admin` 被拒绝）。ONTAP 的审计记录了 `Source=HTTP` 的 4656 和 4663，主体只有 SID（`SubjectUserName` 为 `Not Present`）
- 把 AD 域用户的名称用作 UNIX 类型 Access Point 的用户
  - 观测：用 `AVDGOVK\authorized` 和 `authorized`，即使有 `win_unix` 的映射，创建也以 `FAILED` 结束。向 SVM 的 files 中添加同名的 UNIX 用户之后变为 `AVAILABLE`，ONTAP REST 显示所有者为 uid 21001、gid 1000、模式 644（4 个文件中各有 2 个相同）
  - 规格的记载：`UnixUser` 必须能通过 ONTAP 的 ns-switch 的 passwd 和 group（files、ldap）解析为 uid 和 gid。没有提到名称映射（[Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html)，2026-12-10 确认；查阅的页面：同一页面、`create-access-points.html`、`s3-ap-manage-access-fsxn.html`）
  - 判断：`UnixUser` 只通过 passwd 和 group 解析，不使用 `win_unix`。要把 AD 用户用于 UNIX 类型的 Access Point，SVM 的 files 或 LDAP 中需要有 UNIX 用户。次数为：`AVDGOVK\authorized` 和 `authorized` 各 1 次，`denied` 3 次，添加 UNIX 用户之后创建的 Access Point 1 个
  - 下一步：UNIX 样式的卷的 Access Point，先用 `vserver services name-service unix-user create`（或 LDAP）决定 uid 和 gid，再创建。需要与 AD 的 SID 对应时，请使用 NTFS 样式的卷和 WINDOWS 类型的 Access Point
- NFS 客户端把所有者显示为 `65534`
  - 观测：ONTAP REST 返回了 uid 20001（对照）和 21001，但 NFSv4 的客户端对对照显示 `65534 65534`，对 `authorized` 显示 `21001 65534`。客户端上没有同名的用户或组
  - 规格的记载：ONTAP 以名称传递 NFSv4 的所有者，ID 域是 NIS 域，没有时为 DNS 域（[Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html)，2026-12-10 确认）
  - 判断：显示上的差异，推测是因为客户端解析 NFSv4 名称失败（推测）。ONTAP 中的值是正确的所有者。但是，`idmapd.conf` 的 `Domain` 没有设置，也没有确认域是否一致
  - 下一步：通过 ONTAP REST 或 `sec=sys` 的 NFSv3 比较 uid。要让 NFSv4 的名称一致，请在客户端上创建同名的用户和组
- 使用 Kerberos NFS（`krb5`、`krb5i`、`krb5p`）时，销毁票据之后挂载仍然保持可用
  - 观测：对于导入的文件，`authorized` 在 3 种模式下都能读取、列出和创建，`denied` 在 `krb5` 下创建时得到 `Permission denied`（3/3）。没有票据的新挂载，即使是 `authorized` 也得到 `Permission denied`（3/3）。执行 `kdestroy` 并保持挂载时，读取和创建仍然成功（3 次）。导入（`Source=HTTP`）不伴随 Kerberos 登录（4624）。NFSv4 的 Kerberos 登录没有出现在审计中
  - 规格的记载：RPCSEC_GSS 的安全上下文是双方共有的状态，用凭据建立（[rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html)，2026-12-10 确认）。手册页没有说明上下文的有效期与删除票据的关系
  - 判断：认为已建立的上下文被继续使用（没有确认，也没有等到上下文过期）。票据过期或被删除，不一定会让正在使用的挂载停止访问
  - 下一步：要切断访问，请卸载。等待票据的有效期（默认 10 小时）经过的情形没有测量（理由：时间）
- 以 `sec=sys` 通过 NFS 挂载 NTFS 样式的卷时，可能出现 `access denied by server`
  - 观测：`sec=sys` 的挂载失败了 2 次，第 3 次成功。期间依次更改了导出策略规则、NFS 的凭据缓存、root 的 `unix_win` 映射（`root` 到机器账户）
  - 规格的记载：NFS Kerberos 的要求页面（2026-12-10 确认）没有写 NTFS 样式的卷需要从 UNIX 用户到 Windows 用户的映射
  - 判断：原因是 root 的 `unix_win`、导出策略规则、缓存中的某一个，因为同时更改了 3 个条件，没有能分开。认为是 root 的 `unix_win`（没有确认）
  - 下一步：通过 NFS 使用 NTFS 样式的卷时，先为 root 和各 UNIX 用户创建 `unix_win` 映射。要分开原因，只删除 root 的 `unix_win`，测量 3 次挂载是否再次失败（这次测量中没有做）
- 关闭继承的父目录之下的 1,000 个文件
  - 观测：在用 `icacls /inheritance:r` 关闭了继承的父目录（只有 `authorized`、`GrpA`、Administrators、SYSTEM）之下，导入了 1,000 个 1 KiB 的对象。4 次运行全部为 1,000/1,000 `INGEST_VERIFIED`，所有文件的 ACL 只有这 4 个主体，没有 Everyone（继承卷默认值的对照父目录下，1,000 个文件全都有 Everyone 完全控制）。耗时：2 次单独运行分别为 705.5 秒和 669.0 秒，与其他运行同时启动的 3 次分别为 642.5 秒、1,027.1 秒和 637.4 秒（对照父目录）。Lambda 的失败和限流为 0
  - 规格的记载：导入的并发是 `MapConcurrency`（这里为 4）。AWS 的公开文档没有保证每个文件的耗时（查阅的页面：只有本模式的 README，没有查阅 AWS 的文档）
  - 判断：3 个并发运行中，只有 1,027.1 秒的一次较慢，原因没有确认。不要把 1 次的耗时一般化
  - 下一步：时间的估算以单独运行为依据（`MapConcurrency=4` 下 1,000 个文件为 669〜705 秒），并行运行另行测量

#### 以 OIDC 的身份作为调用方的配置

这是把调用方（调用 `CopyObject` 等的主体），不是 IAM 的用户或角色，而是外部 OIDC IdP 的身份的配置。测量中，把 Amazon Cognito 的用户池作为 IdP。在 IAM 中注册 OIDC 提供商，并在角色的信任策略中允许 `sts:AssumeRoleWithWebIdentity`。所担任的角色，由 Access Point 的策略和 IAM 的策略进行授权。文件系统一侧的授权，不是 OIDC 的身份，而是 Access Point 的文件系统用户。

1. 在 IAM 中注册 OIDC 提供商。issuer 是 `https://cognito-idp.<区域>.amazonaws.com/<用户池 ID>`，客户端 ID 是 Cognito 的应用客户端的 ID。下面的命令是按 IAM 文档的形式写的，没有保留测量中执行的参数的全文。

   ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<区域>.amazonaws.com/<用户池 ID> \
     --client-id-list <应用客户端的 ID>
   ```

2. 在角色的信任策略中，写入 `aud` 和 `sub` 的条件。`<ISS>` 是从 issuer 中去掉 `https://` 的 `cognito-idp.<区域>.amazonaws.com/<用户池 ID>`。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<账户 ID>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<应用客户端的 ID>", "<ISS>:sub": "<允许的用户的 sub>"}}
     }]
   }
   ```

   IAM 的 OIDC 的默认条件键是 `amr`、`aud`、`email`、`oaud`、`sub`（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)，2026-12-09 确认）。想按组收窄，把 `<ISS>:cognito:groups` 和 `<ISS>:groups` 写入条件时，`create-role` 以 `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` 被拒绝（2 次）。测量中用 `sub` 收窄。按组收窄的配置（用 Cognito 的 Pre token generation Lambda 把组名放入 `principal_tags`），见“[OIDC 的组过滤、令牌过期与 SAML](#oidc-的组过滤令牌过期与-saml)”。在用户池一侧按应用客户端（`aud`）区分各组的设计，没有测量（理由：范围外）。

3. 在 Access Point 的策略中，点名允许角色，并拒绝其他的。用于管理的角色，放入例外。策略用 `aws s3control put-access-point-policy --account-id <12 位> --name <Access Point 的名称> --policy file://ap-policy.json` 附加。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<账户 ID>:role/<OIDC 用的角色>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<区域>:<账户 ID>:accesspoint/<Access Point 的名称>", "arn:aws:s3:<区域>:<账户 ID>:accesspoint/<Access Point 的名称>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<区域>:<账户 ID>:accesspoint/<Access Point 的名称>", "arn:aws:s3:<区域>:<账户 ID>:accesspoint/<Access Point 的名称>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<账户 ID>:role/<OIDC 用的角色>", "arn:aws:iam::<账户 ID>:role/<管理用的角色>"]}}}
     ]
   }
   ```

4. 用 IdP 签发的 ID 令牌，担任角色并进行调用。令牌不要保存到文件中，或者在使用之后删除。

   ```bash
   aws sts assume-role-with-web-identity --role-arn <OIDC 用的角色的 ARN> --role-session-name <每个用户的名称> --web-identity-token file://<令牌的文件>
   ```

   用返回的临时凭据调用 `aws s3api copy-object`。要区分用户，使用的不是角色，而是会话名称（`roleSessionName`）和 `sub`。

测量的结果如下。条件是：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，UNIX 样式的卷，Access Point 的用户是 ONTAP 本地的 UNIX 用户（uid 30001，gid 30100）。

| 确认的项目 | 期望的结果 |
|---|---|
| 用被允许的用户的令牌担任角色并执行 `CopyObject` | 担任 3/3 成功，`CopyObject` 3/3 成功 |
| 用没有被允许的用户的令牌担任角色 | 3/3 `AccessDenied`（`Not authorized to perform sts:AssumeRoleWithWebIdentity`）。被允许的用户担任信任的 `sub` 不同的角色的对照也是 `AccessDenied`（1/1） |
| 用 Access Point 的策略拒绝其他的角色 | 被允许的角色 3/3 成功。担任成功但策略不允许的角色，为 3/3 `AccessDenied`（CloudTrail 的 `errorMessage` 为 `with an explicit deny in a resource-based policy`），不会创建文件。作为例外的管理用的 SSO 角色 3/3 成功 |
| CloudTrail 的管理事件（`AssumeRoleWithWebIdentity`） | `userIdentity.type` 为 `WebIdentityUser`。`identityProvider`（issuer）、`userName`（`sub`）、`principalId`、`responseElements` 的 `subjectFromWebIdentityToken`、`provider`、`audience`、`requestParameters.roleArn`、`roleSessionName` 中留有 OIDC 的身份（成功 11 条） |
| CloudTrail 的数据事件（`CopyObject`、`GetObject`） | `userIdentity.type` 为 `AssumedRole`（不是 `WebIdentityUser`）。角色的 ARN 上带有会话名称，OIDC 的身份留在 `sessionContext.webIdFederationData` 的 `federatedProvider` 和 `attributes`（`<ISS>:amr`、`:aud`、`:sub`）中。每执行 1 次 `CopyObject`，附带 1 条 `AWS Internal` 的 `GetObject` |
| 失败的 `AssumeRoleWithWebIdentity` | 所使用的 trail 中为 0 条（用 `lookup-events` 也是 0 条）。失败了 4 次。没有确认没有出现在 trail 中的原因 |
| 文件一侧（所有者和 ONTAP 的审计） | OIDC 的 6 次和 SSO 的 6 次的创建，全部是 uid 30001、gid 30100，ONTAP 的审计是 `Source=HTTP`、`uid=30001 gid=30100` 的 12 条。OIDC 的 `sub`、角色、会话名称，在文件和审计中都不会出现 |

“谁”调用的留在 CloudTrail 中，“以哪个文件的身份”创建的留在 ONTAP 的审计中，因此用键和时间来比对。用于 CloudTrail 记录的 trail，是这次会话没有创建的现有 trail。

也尝试了用 S3 Access Grants 把权限授予 OIDC 的身份的配置。S3 Access Grants 的文档中作为位置列出的，是默认的 `s3://`、存储桶、存储桶中的前缀（[concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html)、[locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html)，2026-12-09 确认）。FSx for ONTAP 的文档中作为 Access Point 的授权列出的，是调用方的 IAM 策略、Access Point 的策略、VPC 终端节点的策略、SCP、文件系统用户（[Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)，2026-12-09 确认）。实测中，可以创建对通用存储桶的前缀的 grant，`GetDataAccess` 返回了 `s3://<存储桶>/t5/*`（对照）。以 FSx for ONTAP 的 Access Point 为对象的 grant，把别名作为存储桶指定时为 `InvalidAccessGrant`（提示找不到所请求的 S3 存储桶的消息），以 Access Point 的 ARN 的形式为 `InvalidAccessGrant: The specified Access Grant is invalid`，无法创建（各 1 次）。因此，调用方的收窄，用 Access Point 的策略和 IAM 的角色来进行。注册位置的角色的信任策略中，需要 `aws:SourceArn` 和 `aws:SourceAccount` 的条件（添加之前为 `InvalidIamRole`，1 次）。

#### OIDC 的组过滤、令牌过期与 SAML
这是 2026-12-10 的测量。OIDC 的 IdP 是 Amazon Cognito 的用户池（Essentials，Pre token generation Lambda `V2_0`），SAML 的 IdP 是 EC2 上的 Keycloak 26.8.2（`start-dev`）。Access Point 的用户是 ONTAP 的本地 UNIX 用户（uid 30001，gid 30100）。详情见 Adoption Playbook 的备忘中的 [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) 和 [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)。

- 按组过滤（OIDC）
  - 观测：Lambda 把组名放入了 ID 令牌的 `https://aws.amazon.com/tags` 下的 `principal_tags.group`。对 `oidc-allowed`（属于组 `ingest-writers`）和 `oidc-denied`（不属于任何组），用 3 种过滤方式各尝试 6 次。在信任策略中使用 `aws:RequestTag/group` 时，`oidc-denied` 的担任为 `AccessDenied` 6/6。在角色的身份策略中使用 `aws:PrincipalTag/group`，或者在 Access Point 的策略中对 `aws:PrincipalTag/group` 使用 `Deny` 时，担任成功 6/6，`CopyObject` 为 `AccessDenied` 6/6。`oidc-allowed` 在所有方式下都成功 6/6。信任策略中没有 `sts:TagSession` 时，即使是被允许的用户也得到 `AccessDenied` 6/6（对照）。创建的 42 个文件全部为 uid 30001、gid 30100，OIDC 的 `sub` 和组没有出现在文件的所有者中
  - 规格的记载：IAM 的 OIDC 条件键是 `amr`、`aud`、`email`、`oaud`、`sub`，不能使用组（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)，2026-12-10 确认）
  - 判断：要按组过滤，IdP 必须把组作为会话标签（`principal_tags`）传递，并且信任策略要允许 `sts:TagSession`。3 个过滤位置都有效
  - 下一步：选定 1 个过滤位置。确认拒绝时，要区分担任失败（信任策略）和 `CopyObject` 失败（身份策略、Access Point 的策略）
- 令牌过期
  - 观测：`exp` 之后，`AssumeRoleWithWebIdentity` 到 288 秒为止仍然成功，308 秒时返回 `ExpiredTokenException`（3 个令牌的边界相同，以 20 秒的间隔确认）。已经担任的会话（`DurationSeconds=900`），在令牌过期之后 `CopyObject` 仍然成功 3/3，从担任起经过 900 秒之后返回 `ExpiredToken` 3/3
  - 规格的记载：IAM 考虑到时钟偏差，在 `exp` 之后允许 5 分钟的宽限（[OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html)，2026-12-10 确认）
  - 判断：观测到的边界（288〜308 秒）与规格的 5 分钟一致。令牌过期之后 5 分钟内仍能担任角色，已担任的会话在会话过期之前都能工作。使令牌失效（例如 Cognito 的 `GlobalSignOut`）时已担任的会话是否停止，不明（理由：范围外）
  - 下一步：要切断调用方，不要依赖令牌的过期。缩短角色会话（`DurationSeconds`），或者在 Access Point 的策略中拒绝（`Deny` 有效，6/6。会话期间更改策略没有测量）
- 失败的担任不会出现在 CloudTrail 中
  - 观测：成功的 101 条 `AssumeRoleWithWebIdentity` 事件全部为 `userIdentity.type=WebIdentityUser`，`requestParameters.principalTags` 中是 `{"group":"ingest-writers"}`（87 条）或 `{"group":"none"}`（14 条）。失败的（至少 18 次 `AccessDenied` 和至少 20 次 `ExpiredTokenException`），在 ap-northeast-1 和 us-east-1 的 `lookup-events` 中为 0 条。数据事件的 `userIdentity.type` 是 `AssumedRole`，OIDC 的 `sub` 等留在 `sessionContext.webIdFederationData` 中，`principal_tags` 没有出现
  - 规格的记载：CloudTrail 会记录未认证的 `AssumeRoleWithWebIdentity` 请求，但不满足被视为合法的条件的请求可能不被记录（[Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html)，2026-12-10 确认）
  - 判断：观测与这个有条件的记述并不矛盾。在什么条件下失败不被记录，不明
  - 下一步：不要只用 CloudTrail 的管理事件监控失败。请同时使用 Cognito 的日志和 IdP 的日志
- 使用 SAML 2.0 的调用方
  - 观测（各 3 次）：用带 Role 属性的 SAMLResponse 执行 `assume-role-with-saml` 成功 3/3，`CopyObject` 成功 3/3。在有效期内再次使用同一个 SAMLResponse 也成功 3/3。没有 Role 属性的 SAMLResponse 返回 `InvalidIdentityToken`（`Invalid base64 SAMLResponse`）3/3。签发 330 秒之后返回 `ExpiredTokenException`（`Token must be redeemed within 5 minutes of issuance`）3/3，而已担任的会话在 330 秒之后 `CopyObject` 仍然成功 3/3。创建的 9 个文件全部为 uid 30001、gid 30100，SAML 的 NameID 没有出现在文件中
  - 规格的记载：Role 属性必须包含 1 个以上的角色与提供商的组合（[Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html)，2026-12-10 确认）。错误消息和 SAMLResponse 的再次使用没有记载（没有找到记载；查阅的页面：同一页面和 `troubleshoot_saml.html`）
  - 判断：拒绝符合规格，但 `Invalid base64 SAMLResponse` 没有指出原因（缺少 Role 属性）。把它理解为“base64 坏了”而去怀疑 IdP 的编码，会绕远路。SAMLResponse 可以在 5 分钟内再次使用。没有 Role 属性的响应之后，因为同时修正了 3 项，没有分开是缺少签名、Role 的值不是 ARN，还是设置的生效造成的
  - 下一步：遇到这个错误时，先解码 SAMLResponse，查找 Role 属性。因为 SAMLResponse 可以再次使用，不要把它留在记录中。`SubjectConfirmationData` 的 `NotOnOrAfter`（1 分钟）和 `Conditions`（5 分钟）哪一个有效，没有测量（理由：时间）
  - 调用方的记录：CloudTrail 的管理事件 `AssumeRoleWithSAML` 出现了 6 次（与 6 次成功一致），`userIdentity.type=SAMLUser`，`userName` 中是 NameID，`requestParameters` 中有 `sAMLAssertionID` 和 `roleSessionName`。6 次失败为 0 条。数据事件是 `AssumedRole`，能看到用户的只有角色会话名

#### 在 UNIX 卷上设置 NFSv4 的审计 ACE 进行审计的步骤

在 UNIX 安全样式的卷中，代替 SMB 的 SACL，用 NFSv4 的 ACL 的审计 ACE，决定 ONTAP 审计的对象。测量的条件是：ONTAP 9.19.1P4D3，2026-12-09 UTC，ap-northeast-1，UNIX 样式的卷（Access Point 的用户是 root）。

1. 启用 SVM 的 NFSv4 的 ACL。默认是 `v40_features.acl_enabled` 和 `v41_features.acl_enabled` 均为 `false`。在启用之前不能使用 `nfs4_setfacl`（在客户端中安装 `nfs4-acl-tools`）。

   ```bash
   curl -sk --user fsxadmin -X PATCH "https://<管理端点>/api/protocols/nfs/services/<SVM 的 UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<管理端点>/api/protocols/nfs/services/<SVM 的 UUID>?fields=protocol"
   ```

2. 启用 ONTAP 的审计。日志用的卷，与 NTFS 的步骤 5 相同，用 FSx 的 API 另外创建（这次测量的 junction path 是 `/audit_log`）。正文是根据回读的设置组装的。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端点>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 名称>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. 用 NFSv4.1 挂载，在存放位置的父目录上设置审计 ACE。`U` 是审计的 ACE，`f` 和 `d` 是对文件和目录的继承，`S` 和 `F` 是成功和失败的记录。通过回读，确认了父目录的 ACE，以及继承到其下新创建的文件上的 ACE（`U:SF:EVERYONE@:rwadxtTnNcCoy`）。

   ```bash
   sudo mount -t nfs -o vers=4.1 <SVM 的 NFS 端点>:/<junction> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<父目录>
   sudo nfs4_getfacl /mnt/v4/<父目录>
   ```

4. 执行 `CopyObject`、`PutObject`、`GetObject`，关闭日志之后读取。从关闭到能看到日志文件（`audit_<SVM 名称>_D….xml`），用了 20〜60 秒。NFS 的读取，在丢弃客户端的页面缓存（`echo 3 > /proc/sys/vm/drop_caches`）之前，审计中为 0 条。这是因为写入之后立即进行的读取，从缓存中返回。

   ```bash
   curl -sk --user fsxadmin -X POST "https://<管理端点>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<SVM 名称>"}'
   ```

记录的结果如下（在有 NFSv4 的审计 ACE 的父目录之下。各 3 次，`uid 20001` 的 NFSv4.1 的写入为 1 次）。

| 操作 | 审计的记录 | `Source` | 主体 |
|---|---|---|---|
| S3 的 `CopyObject`、`PutObject` | `4656 Create Object`（`CopyObject` 和 `PutObject` 形式相同。没有区分的字段。不附带 `4663 Write Object`） | HTTP | `SubjectUnix Uid=0 Gid=1`（Access Point 的 root。数值） |
| S3 的 `GetObject` | `4663 Read Object` | HTTP | 相同 |
| NFSv3 的写入 | `4656 Create Object` 和 `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| NFSv4.1 的写入 | `4656 Open Object`、`4663 Write Object`、`4658 Close Object` | NFSv4 | `Uid=0`，以 `uid 20001` 写入时为 `Uid=20001 Gid=20100`（不是名称，而是数值） |
| NFS 的读取（丢弃缓存之后。NFSv3 为 6 次，NFSv4.1 为 3 次） | `4663 Read Object`（NFSv4 还附带 `4656` 和 `4658`） | NFSv3、NFSv4 | `Uid=0 Gid=0` |
| 没有审计 ACE 的父目录之下的全部操作（S3 和 NFS，各 3 次） | 0 条 | | |

即使设置了 NFSv4 的审计 ACE，Access Point 的 `CopyObject`、`PutObject`、`GetObject`（9/9）也没有变为 `AccessDenied`。在 UNIX 样式中，与 NTFS 的 SMB 的记录不同，`SubjectUnix` 中是数值的 uid 和 gid，没有用户名。IAM 的主体不会出现在审计中。日志用的卷的撤除，与 NTFS 相同，要先删除审计的设置（[故障时的处理](#故障时的处理)）。

#### 设计的指引

| 想知道的内容 | 查看的位置 | 该记录中不会出现的内容 |
|---|---|---|
| 哪个 IAM 主体，从哪个存储桶的哪个键，复制到了哪个键 | CloudTrail 的数据事件（`userIdentity`、`x-amz-copy-source`、`key`） | 文件系统一侧的用户（包括 SID） |
| 哪个文件标识（SID）创建并读取了哪个路径 | ONTAP 的审计（`Source=HTTP`）。只限有 SACL 的父目录之下 | IAM 主体、调用方的 IP 地址（`SubjectIP` 是 AWS 一侧的地址）、是复制这件事、复制源的读取 |
| 谁通过 SMB 打开了文件 | ONTAP 的审计（`Source=CIFS`） | S3 路径的操作 |

下面的 2 张表，按身份的种类，汇总文件和记录中会出现什么。第 1 张是 Access Point 的文件系统用户的种类，第 2 张是调用方的身份的种类。

| Access Point 的文件系统用户 | 导入的文件的所有者 | ONTAP 审计的主体（S3 的路径） |
|---|---|---|
| 工作组的 CIFS 服务器的本地用户（WINDOWS） | `<CIFS 服务器名>\<用户名>`，组为 `<CIFS 服务器名>\None` | 只有 SID。`SubjectUserName` 为 `Not Present` |
| AD 的域用户（WINDOWS） | `<域>\<用户名>`，组为 `Domain Users` | 只有 SID。`SubjectUserName` 为 `Not Present` |
| LDAP 的 UNIX 用户（UNIX） | uid 是 LDAP 的 `uidNumber`，gid 是 LDAP 的 `gidNumber`（用 NFSv3 读取的数值） | 没有测量 LDAP 用户的审计（理由：时间）。本地的 UNIX 用户为数值的 uid 和 gid |
| ONTAP 本地的 UNIX 用户（UNIX） | ONTAP 的 unix-user 的 uid 和 gid（测量中的 `localuser1` 为 30001:30100） | `SubjectUnix` 的数值的 uid 和 gid（`uid=30001 gid=30100`）。root 为 `Uid=0 Gid=1`。不会出现名称 |

| 调用方的身份 | CloudTrail 的主体 | 是否出现在文件的所有者和 ONTAP 的审计中 |
|---|---|---|
| IAM 的角色（包括 Identity Center 的角色） | 数据事件的 `userIdentity.type` 为 `AssumedRole`。会出现角色的 ARN 和会话名称。Identity Center 的用户为 `onBehalfOf` | 不会出现。所有者和审计的主体，是 Access Point 的文件系统用户 |
| OIDC 的身份（`AssumeRoleWithWebIdentity`） | 管理事件为 `WebIdentityUser`（`identityProvider`，`userName` 是 `sub`）。数据事件为 `AssumedRole`，OIDC 的身份留在 `sessionContext.webIdFederationData` 中 | 不会出现。所有者和审计的主体，是 Access Point 的文件系统用户 |

- 审计由 2 种记录分担不同的作用，因此按键和时间进行比对。CloudTrail 的日志文件，在事件之后 9〜457 秒放置到 S3 中（工作组为 9〜301 秒的 36 条，加入 AD 为 10〜457 秒的 122 条）。ONTAP 的日志在关闭之前不能读取。每执行 1 次 `CopyObject`，会附带 1 条复制源读取的 `GetObject`（`AWS Internal`）的记录，因此统计条数时要排除
- FSx for ONTAP 的 S3 Access Points 的兼容性表把 `PutObjectAcl` 列为不支持（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)），因此导入的文件的 ACL，只由继承自存放位置的父目录来决定。在导入之前，先在父目录上设置 ACL。导入之后更改父目录的 ACL 时，对已导入的文件的反映，没有测量（理由：范围外）
- 导入的文件和隐式创建的目录的所有者，始终是 Access Point 的用户。执行导入的人不会出现在所有者中，因此用 CloudTrail 追踪。按部门的查看权限，是把查看的组放入父目录的 ACL，而对 Access Point 的用户只授予导入所需的范围。测量的是修改（Modify）权限，是否可以用更小的权限导入，没有测量（理由：时间）
- POSIX 元数据（`file-owner`、`file-group`、`file-permissions`、`file-mtime`），在 NTFS 的卷中不会反映到所有者、ACL、更新时间。`HeadObject` 的响应是传入的元数据，不是文件实际的所有者，因此不用于权限的确认。`reapply.sh` 是在 NFS 上恢复 POSIX 的属性，不会恢复 NTFS 的 ACL 和所有者（[属性的重新设置](#属性的重新设置)）
- 启用了 ONTAP 审计的卷和日志用的卷，在撤除之前要先删除审计的设置。审计的设置残留时，日志用的卷的删除无法完成，SVM 的删除以 `BadRequest` 停止（[故障时的处理](#故障时的处理)）
- 快照、SnapMirror、ARP 是导入目标的卷的设置。本节的测量中没有设置。快照和 SnapMirror 在本模式中的行为，在“在实际环境的运行中确认的行为”中

## 批准操作

### 批准的决定方式

批准是人对“是否可以删除”的判断。副本核对一致是辅助信号，不能代替判断。保留和销毁的规则、法令，以及是否属于保全（法律保留）对象的判断，不在本模式的范围内，由使用者的组织决定。

| 角色 | 决定的事项 | 在本模式中的操作 |
|---|---|---|
| 数据所有者 | 对象的文件夹和天数、已排除保全对象、转移之后的恢复要求 | 决定启动的输入（`prefix`、`olderThanDays`、`excludePrefixes`）。做出批准的判断 |
| 启动者 | 正确填写输入 | `start-execution`。把自己的 ARN 填入 `requestedBy` |
| 批准者 | 清单的内容是否可以批准 | `send-task-success` 或 `send-task-failure`。使用与启动者不同的 IAM 角色 |
| 运维负责人 | 通知目标、对告警的处理、恢复请求的入口 | 订阅通知主题、处理告警 |
| 审计负责人 | 确认批准和删除的记录 | 用 `AuditPrincipalArn` 指定的角色运行 `tools/verify_approval_chain.py` |

批准者通过通知和清单（`manifests/<runId>.json`）确认下面的项目。清单中包含选择的条件（`selectionRule`）和各文件的修改时间（ONTAP 返回时，为最后访问时间）。

| 查看的内容 | 判断 |
|---|---|
| 数量和大小的合计 | 是否在预想的范围内。如果数量级不同，就拒绝 |
| 键的前缀 | 是否只有对象文件夹。是否包含了保全对象 |
| 最后修改或最后访问的日期 | 是否符合选择的条件（`olderThanDays`） |
| 存储类别和最短保管期限 | 是否可以接受所选的类别和最短保管期限（90 天或 180 天） |
| 有无第 2 份副本 | 没有时，删除之后归档用存储桶中的对象就是唯一的副本。是否可以接受 |
| 有无超过 50 GiB 的文件 | 有的话，无法恢复到 Access Point。从存储桶取出是否足够 |
| 备份的保留期限 | 对删除的批准，通知中附有确认备份保留期限的 1 句话。删除之前要确认是否存在备份 |

批准是 CLI 的操作。数据所有者不使用 CLI 时，由所有者确认清单，通过工单等方式批准，持有批准用 IAM 角色的运维负责人执行 `send-task-success`。这种情况下，`approver` 是执行操作的运维负责人的 ARN，所以所有者的判断记录，要保留在工单等其他地方。可以把该工单的编号等写入 `reference`（下一节“批准命令”中的 `send-task-success`）。

### 批准命令

批准的通知中不包含令牌。令牌在 Systems Manager Parameter Store 的 SecureString（`/<stack>/approvals/<runId>`）中。`<runId>` 在通知的主题（`Approval needed: archive run <runId>`）中。批准者是持有读取该参数的权限和 `states:SendTaskSuccess` 权限的人。

通知中包含选择的条件、存储类别和最短保管期限、便于阅读的大小，以及清单的 SHA-256。清单的摘要，在执行写入的时刻保存在执行的状态中，如果在记录批准的时刻，已保存的清单与该摘要不同，就会以 `MANIFEST_CHANGED` 拒绝，不批准任何内容。通知中的 SHA-256，是供批准者与用 `aws s3api get-object` 等取得的清单的摘要进行核对的值。

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<工单编号等，数据所有者认可的记录>\"}"
# 拒绝:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<原因>"
```

`reference` 是可选的，是 256 个字符以下的字符串。它会进入台账（`approvalReference`）、`manifests/<runId>-approval.json`，以及 `ApprovalSigning=true` 时的签名记录。进入签名记录的 `reference`，如果改写台账的值，验证就会失败。不是字符串，或者超过 256 个字符的值是 `INVALID_REFERENCE`，不批准任何内容。

批准之后，`approval` 函数把 `approver` 与启动时的 `requestedBy` 比较（`RequireSeparateApprover=true`，默认）。如果是同一主体，就不把任何内容设为 `APPROVED`，以 `APPROVAL_REFUSED` 结束。角色的 ARN 与该角色的会话 ARN，视为同一主体。如果不同，就把清单中各文件在台账中设为 `APPROVED`，并记录 `approvedBy`、`approvedAt` 和执行的 ARN。`delete` 函数只删除有这条记录的文件。即使直接调用函数，没有批准记录的文件也不会被删除。

`approver` 和 `requestedBy` 都是调用方的申报。启动者与批准者的比较，是对申报的 2 个值的比较，不是强制由不同的主体批准的机制，也不主张有这样的强制。台账的 `deletedBy` 取自台账的 `approvedBy`。表明实际启动的主体和批准的主体的，是 CloudTrail 的 `StartExecution` 和 `SendTaskSuccess` 事件的 `userIdentity`。要以主体为单位保证职责分离，需要把启动和批准的 IAM 角色分开。事后的管控，通过与 CloudTrail 的核对进行（“与 CloudTrail 的核对”）。

### 批准的有效范围与令牌的处理

`delete` 函数只删除满足下面 3 个条件的条目。台账为 `APPROVED`。`approvalExecutionArn` 与调用方执行的 ARN（`claim`）相同。`approvedAt` 在 `ApprovalValidityHours`（默认 24 小时）以内。批准之后停止执行时，会残留 `APPROVED` 的条目。该条目的 `approvalExecutionArn` 与其他执行的 `claim` 不一致，所以直接调用 `delete` 函数也会是 `NOT_APPROVED`。超过期限的批准也一样。残留的条目由 `reconcile` 恢复为 `VERIFIED`。即使把已停止执行自身的 ARN（记录在台账中）作为 `claim` 传入，只要该执行不是 `RUNNING`，也会拒绝。读取不到执行的状态时也会拒绝。

令牌在下面的情形中删除。批准成立时，以及拒绝与启动者相同的主体的批准时（都由 `approval` 函数完成）。批准被拒绝、超时或执行失败之后（归档由 `summarize` 函数，导入由 `ingest` 函数完成）。执行没有进行到那一步而残留的令牌，由 `watchdog` 函数删除超过“批准超时时间加 1 小时”的那些。令牌的 Parameter Store 参数，用堆栈的客户管理 KMS 密钥（输出 `ApprovalTokenKeyArn`）加密。

令牌除了在 Parameter Store 中，也包含在 Step Functions 执行的输入（`RequestApproval` 传给 Lambda 函数的负载）中。执行历史（`GetExecutionHistory`）中是否留有令牌，没有确认。如果留有，被允许 `states:GetExecutionHistory` 的主体，不需要 Parameter Store 和 KMS 的权限，就能读取令牌。`states:SendTaskSuccess` 和 `states:SendTaskFailure` 在 IAM 中不能指定资源（[Step Functions 的授权参考](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html)，2026-11-26 确认），不能只限定于这个状态机的执行。持有令牌的人可以批准该执行。因此，对不是批准主体的角色，除了 `states:SendTaskSuccess`、`states:SendTaskFailure` 之外，也不要允许 `states:GetExecutionHistory`。

### 批准者角色与启动者角色的示例

创建有顺序要求。审计用的角色，要在部署之前创建。因为要把它的 ARN 传给 `AuditPrincipalArn`，密钥策略会点名这个 ARN。批准者角色的 `kms:Decrypt` 语句，要在部署之后创建。因为 `Resource` 的 `ApprovalTokenKeyArn` 在部署之后的堆栈输出中。最初版本的语句，可以把 `Resource` 设为 `key/*`（账户的全部 KMS 密钥），用 `kms:ViaService` 的条件来收窄。拿到输出之后，替换为 `ApprovalTokenKeyArn`。在 2026-12-08 的确认中，分别创建了批准者和启动者的角色，在同一个账户的不同会话中承担角色并走通了。

这是批准者角色的 IAM 策略示例。请不要把 `StartExecution` 附加到这个角色上。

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

这是启动者角色的示例。明确拒绝批准，以及读取令牌的操作。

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

请不要同时把批准者角色和启动者角色分配给同一个人。在同一个人可以使用两个角色的组织中，这种分离只能靠组织的运维（申请与批准的分离）来维持。

## 批准记录的篡改检测

台账和清单是任何可以写入表和存储桶的主体都能改写的数据。如果谁批准了、文件的校验和是什么能被改写，`delete` 函数就会服从这种改写。`ApprovalSigning=true`（默认）时，对每个受理的批准，用 AWS KMS 的非对称密钥签名，并与前一个签名链接起来，由 `delete` 函数在删除之前验证该签名。其设计是对 2 个公开机制的延伸。[CloudTrail 的日志文件完整性验证](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)对每小时的摘要文件签名，该签名包含前一个摘要的签名（[自行验证](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)）。[AWS KMS 的非对称签名](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)由密钥策略决定可以签名的主体，[Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) 的调用会记录在 CloudTrail 中。它用于检测变更，而不是防止变更。本模式不使用 S3 Object Lock 等保留设置。

### 签名的内容、签名的主体与验证的主体

`approval` 函数在受理批准时（批准者确认之后，把任何条目设为 `APPROVED` 之前），生成规范化的 JSON 负载（键按升序、没有空白、UTF-8、没有浮点数），并用堆栈的密钥（`ECC_NIST_P256`、`ECDSA_SHA_256`）对其 SHA-256 签名。负载包含 `version`、`runId`、`executionArn`、`approver`、`requestedBy`、`approvedAt`（与写入台账的值相同）、`manifestKey`、`manifestSha256`（已保存清单的字节序列的 SHA-256）、`items`（按键的顺序排列的，与台账中一致的 key、size、ETag、sha256、crc64nvme）和 `prevSignature`。记录 `manifests/<runId>-approval-signed.json` 中包含负载、`payloadSha256`、base64 的 `signature`、`keyId` 和 `signingAlgorithm`。批准的台账各条目附有 `approvalSigKey` 和 `approvalPayloadSha256`。

`prevSignature` 是链的头部，也就是台账条目 `#CHAIN`/`head` 的签名。头部通过以前一个签名为条件的条件更新来推进，所以不会发生同时的 2 个批准指向同一个前一个签名的情况。失败的一方读取新的头部重新签名，最多 10 次，用尽后批准失败，不会把任何内容设为 `APPROVED`。同一个批准的重试（Step Functions 会重试任务），只会把相同执行和相同批准者的记录，当作第一次尝试写入的记录来重用。对同一个 `runId` 执行 `resume` 的执行的批准，不会改写之前的记录，而是作为下一轮的记录 `manifests/<runId>/resume-<n>-approval-signed.json`（`n` 从 2 开始。上限见“中断的删除的修复”）追加到同一条链中。该轮的清单也不会覆盖第一轮的 `manifests/<runId>.json`，而是写入 `manifests/<runId>/resume-<n>.json`（条目的列表在同一位置的 `resume-<n>-items.json`），记录的 `manifestKey` 指向它。`runId` 中不能使用 `/`，所以其他执行不会写入这个键。

| 操作 | 主体 | 强制的机制 |
|---|---|---|
| `kms:Sign` | 只有 `approval` 函数的角色 | 密钥策略。账户根的语句不包含 `kms:Sign` 和 `kms:CreateGrant`。但是，被允许 `kms:PutKeyPolicy` 的主体，可以改写密钥策略来允许签名（本表“密钥的管理”一行） |
| `kms:Verify`、`kms:GetPublicKey` | `delete` 函数的角色、部署了导入时的 `ingest` 函数的角色（不附加 `kms:Sign`）、设置了时的 `AuditPrincipalArn` | 密钥策略，以及角色的 IAM 策略中的相同权限 |
| 密钥的管理 | 账户的根（包括更改密钥策略的 `kms:PutKeyPolicy`、预约删除的 `kms:ScheduleKeyDeletion`） | CloudTrail 会记录 `PutKeyPolicy` 和 `ScheduleKeyDeletion` |

`delete` 函数在 `DeleteObject` 之前（claim 和有效期的确认之后），读取条目所指向的记录，根据 `payload` 重新计算摘要，用堆栈的密钥 ID 调用 `kms:Verify`（文件内的 `keyId` 可以被改写，所以不使用），并把台账的条目与已签名的条目核对。核对的是 `approvedBy`、`approvedAt`、执行的 ARN、`requestedBy`、size、ETag 和校验和。没有记录、`kms:Verify` 失败（或无法到达）、任何一项不同，都会返回 `NOT_APPROVED`（status 为 `approval signature invalid`），不删除任何内容。`ApprovalSigning=false` 时不创建密钥，`delete` 函数和 `ingest` 函数也不进行签名的验证。

费用：1 个非对称 KMS 密钥，每次批准 1 次 `Sign`，每个被要求由 `delete` 函数删除的文件 1 次 `Verify`（已验证的记录在一次调用中缓存，一次调用处理 1 个文件）。单价不在此书写。请确认区域和日期，从 [AWS KMS 的定价](https://aws.amazon.com/kms/pricing/)获取。在 AWS 上确认的内容，见“测量记录”的“批准签名的确认结果”。

### 签名密钥的保存

签名密钥即使删除堆栈也会保留（`DeletionPolicy: Retain`、`UpdateReplacePolicy: Retain`）。因为密钥一旦消失，就无法用 `kms:Verify` 验证归档用存储桶中残留的签名记录。请了解下面 5 点。

- 密钥的月费会持续产生。AWS KMS 的定价是每个密钥每月 1 美元（按小时折算。非对称密钥也是同样的金额）。签名和验证的请求另外计费（[AWS KMS 的定价](https://aws.amazon.com/kms/pricing/)，2026-12-08 确认。单价会变化，请确认区域和日期）。已预约删除的密钥不计费（同一页面）
- 别名（`alias/<stack>-approval-signing`）会随堆栈一起消失。删除堆栈之前，请记下输出 `ApprovalSigningKeyArn` 中的密钥 ID。删除之后，从 `aws kms list-keys` 的清单中，查找说明为 `Signs the <stack> approval records` 的密钥
- 把 `ApprovalSigning` 改为 `false` 的更新，密钥也会保留。AWS 的记载是，在堆栈更新使资源脱离堆栈的情况下，`Retain` 也适用（[DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html)，2026-12-08 确认）。在实际环境中，`true` → `false` 的更新使别名消失而密钥保留，`false` → `true` 的更新新建了密钥（2026-12-08，1 次。用堆栈事件确认）
- 把 `ApprovalSigning` 切换为 `true` → `false` → `true` 后，切换之前批准的导入，会全部被拒绝。因为 `delete` 函数和 `ingest` 函数，不是用签名记录的 `keyId`，而是用函数的环境变量中的密钥（堆栈当前的密钥）调用 `kms:Verify`（阅读实现后确认）。在实际环境中，切换之前批准的导入 2 次的全部 10 个文件，以 `NOT_APPROVED`、理由 `APPROVAL_SIGNATURE_INVALID`（`kms:Verify failed: KMSInvalidSignatureException`）被拒绝（2026-12-08）。归档的 `delete` 的拒绝，是阅读同一个验证的代码后推导的，没有在实际环境中观测。请在没有等待批准的执行时切换。切换之后，已批准但尚未执行的导入和删除，要从批准重新开始（归档用 `reconcile` 和 `resume`，导入用新的 `runId`）。能否用旧密钥验证切换之前的记录，没有确认
- 不再需要时，在批准记录的保存期限结束之后，用 `aws kms schedule-key-deletion --key-id <密钥 ID>` 预约删除

部署之后，请立即获取公钥，放在与归档用存储桶不同的保管位置（审计用账户等）。有了公钥，即使密钥消失之后，也可以用 `tools/verify_approval_chain.py --offline-public-key` 验证。

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### 审计工具的运行

`tools/verify_approval_chain.py` 会列出所有 `*-approval-signed.json` 和 `resume` 各轮的键（`<runId>/resume-<n>-approval-signed.json`），按链的顺序（各记录把前一个签名作为 `prevSignature` 的顺序。头部是 `prevSignature` 为空的记录）遍历。它不按 `approvedAt` 的顺序排列。同时的批准是先取得 `approvedAt`，再以条件更新链的头部，所以相差数毫秒的 2 个批准，可能以与时间相反的顺序连接。没能遍历到的记录（分叉、缺失、被改写的 `prevSignature`），按时间顺序追加在最后，并报告 `prevSignature` 的 `BREAK`。对每个记录确认下面的内容。

- 签名可以验证
- `prevSignature` 与前一个记录的签名相等
- 最后的签名与台账链的头部相等
- 根据记录的 `manifestKey` 所指的清单重新计算的 `manifestSha256`，与记录相等。第一轮是 `manifests/<runId>.json`，`resume` 的轮是 `manifests/<runId>/resume-<n>.json`。每一轮与自己的清单核对，所以 `resume` 时不会出现前一轮的 `BREAK`
- 对于记录列出的文件，台账条目的大小、ETag 和校验和，与签名时的值相等。台账条目消失、缺少大小或 ETag、值不同，都是 `BREAK`。在之后的轮中重新批准的条目，与之后的轮的记录比较。不属于任何记录的条目也是 `BREAK`。`approvedBy`、`approvedAt`、执行的 ARN、`requestedBy`、`reference`，本审计工具不比较（`delete` 函数会比较）

每个记录输出 `OK` 或 `BREAK` 的 1 行，只要有 1 个损坏，就以退出代码 1 结束。需要归档用存储桶的 `s3:GetObject` 和 `s3:ListBucket`、台账的 `dynamodb:GetItem`（记录列出的每个文件 1 次。1,000 个文件就是 1,000 次），以及 `kms:Verify`（附加 `--offline-public-key` 时不需要）。

输出的读法如下（输出的文字是 `tools/verify_approval_chain.py` 的内容）。

| 输出 | 含义 | 查看的内容 |
|---|---|---|
| `OK    <runId> <批准时刻> approver=... files=<件数>`（每个记录），以及最后的 `OK    chain head matches the last record (<N> records)` | 所有记录的签名、链、清单、台账的值都一致，最后的签名与链的头部相等 | 无 |
| `BREAK <runId> ...: manifest differs from manifestSha256` | 记录所指的清单，与批准时不同 | 该清单被改写或替换。但是，在加入把清单按轮分开的变更之前执行过 `resume` 的执行，第一轮的记录会指向被覆盖之后的清单，出现这个 `BREAK`。该记录无法恢复被覆盖的第一轮的清单，所以无法修复 |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | 按链的顺序，没有指向前一个记录的签名 | 记录的缺失、替换、分叉。在按链的顺序遍历的版本中，仅凭相差数毫秒的并行批准不会出现 |
| 台账的值的 `BREAK`（没有条目、缺少大小或 ETag、值不同、不属于任何记录的条目） | 批准之后，台账的条目被改写 | 台账的条目，以及签名的记录 |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### 与 CloudTrail 的核对

签名保护的是台账和清单，而不是人。通过下面的核对，把记录与 CloudTrail 所看到的内容联系起来。
1. 使用记录 `SendTaskSuccess` 管理事件和 Access Point 的 S3 数据事件的跟踪，并启用日志文件完整性验证。
2. 定期执行 `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`。
3. 把台账的 `approvedBy` 与同一执行的 `SendTaskSuccess` 事件的 `userIdentity` 比较。
4. 分别比较下面 2 组。台账中 `DELETED` 的条目数，与 `delete` 函数的角色产生的 `DeleteObject` 事件数。已签名记录的数量，与 `approval` 函数的角色产生的 `kms:Sign` 事件数

### 签名验证失败时

`kms:Verify`、签名记录的读取和 `states:DescribeExecution` 暂时失败时（限流、5xx），不尝试删除，而是重试（从 10 秒开始成倍增加，最多 5 次）。重试用尽的文件会保持 `APPROVED`，`FilesStuckDeletingAlarm` 会触发。这与签名不一致时（没有记录、被改写）的 `NOT_APPROVED`（status 为 `approval signature invalid`）是有区别的。后者会在条目上标记 `approvalCheck=INVALID`，计入结果文件的 `approvalSignatureInvalid` 和指标 `ApprovalSignatureInvalid`，并触发 `ApprovalSignatureInvalidAlarm`。这个告警触发时，在 `resume` 之前运行 `tools/verify_approval_chain.py`。导入的条目不会标记 `approvalCheck=INVALID`（标记的只有 `delete`）。导入中签名不一致的条目，不会触发 `ApprovalSignatureInvalidAlarm`（这是从实现推导的记述，没有在实际环境中观测到告警不触发）。导入的失败，用结果的 `notCopied` 和 `IngestNotCopiedAlarm` 查看。切换 `ApprovalSigning` 之后，切换之前批准的条目，全部以这种形式被拒绝（[签名密钥的保存](#签名密钥的保存)）。台账的条目保持 `INGEST_APPROVED`，不附加理由，所以原因要从执行输出和 `ingest` 函数的日志（`kms:Verify failed`）中读取。

### 无法检测的内容

- 可以作为 `approval` 函数的角色运行的主体，可以调用 `kms:Sign`，对新的有效记录签名。
- 如果整个账户被删除，记录、台账和密钥会一起消失。
- 发现变更的时机，是该文件下一次 `delete` 调用或下一次审计时，而不是变更发生的时刻。
- `approver` 和 `requestedBy` 是调用方申报的值。签名会固定这些值，但不能证明它们是正确的。
- 如果台账链头部的条目被删除，下一个批准会被受理，该文件会被删除。因为 `delete` 函数不确认链是否连续。该记录的 `prevSignature` 为空，报告 `BREAK` 的只有审计工具
- 批准的签名不会固定副本的存在。副本的存在和核对，由删除之前的确认（“处理流程”的步骤 8）查看
- `EnableArchiveVersioning=false`（默认）时，被覆盖或删除的签名记录，无法从归档用存储桶中恢复。如果在检测到签名问题之后需要恢复记录，请启用版本控制

## 运维与上线

### 部署后附加的 Access Point 策略

本堆栈不创建 Access Point（通过参数接收已有的），也不管理它的策略。策略在部署之后附加。脚本根据堆栈输出的角色 ARN，生成只允许 `delete` 函数的角色执行 `s3:DeleteObject`、只允许恢复的角色执行 `s3:PutObject` 的策略。部署了导入时，输出中的导入的 2 个角色（函数负责读取和列出，状态机负责写入）也会包含在内。

在同一个账户中，确认过即使没有策略，只靠堆栈的 IAM 角色也能通过（“在实际环境的运行中确认的行为”）。因此，这个策略并不是运行的必要条件，而是用于收窄权限的追加限制。但是，只有 Allow 的策略，不会拒绝策略中没有出现名称的其他主体（在 IAM 一侧被允许）的操作。同一账户中的其他角色（例如持有 `s3:*` 的角色）能否通过 Access Point 执行 `DeleteObject`，没有测量。正式环境中，请用 IAM 策略、服务控制策略和 Access Point 的策略，限定可以使用 Access Point 的主体。

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Access Point 已经有策略时，会被覆盖。请与已有的语句合并之后再附加。开始使用导入时（设置了 `IngestSourceBucketName` 时），要重新生成策略，使其包含导入的角色，然后再附加。

### Fargate 的镜像

只有在处理超过 5 GiB 的文件时，才需要构建 Fargate 的镜像。在仓库的根目录构建，push 到自己的 ECR 仓库，然后指定给 `FargateImageUri`。位于本模式的目录（步骤 1 中 `cd` 进入的位置）时，请先回到根目录再执行。

```bash
cd <仓库的根目录>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <仓库> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # push 之后，获取摘要
```

该镜像的任务会把超过 5 GiB 的文件的校验和写入台账，写入的值是删除的依据。请遵守下面几点。

- `FargateImageUri` 推荐 `<仓库的 URI>@sha256:<摘要>` 的形式。标签可以被改指到另一个镜像。用标签指定时，要把 ECR 仓库的标签设为不可变（immutable）。模板只接受带标签或 digest 的引用
- Dockerfile 的基础镜像用摘要固定，Python 的依赖连间接依赖也用版本和哈希固定（`pip install --require-hashes --no-deps`）。更新的步骤，在 `fargate/Dockerfile` 和 `fargate/requirements.txt` 开头的注释中
- 更新基础镜像、更新依赖，或者修改 `shared/archive_verify/` 时，要重新构建镜像并 push，然后更新 `FargateImageUri`

### 部署与运维的前提条件

下表是本模式运行所必须满足的 AWS 一侧的条件。它也是更改模板时，以及迁移到其他机制时的确认项目。“本模式中的处理”一列，写明了本模式如何满足该条件。

| # | 条件 | 不满足时的症状 | 本模式中的处理 |
|---|---|---|---|
| 1 | 在 `selection=ATIME` 时，归档状态机的角色可以调用 ONTAP REST 函数 | 在选择阶段失败 | 给角色附加 `lambda:InvokeFunction` |
| 2 | ONTAP REST 函数可以处理 FSx for ONTAP 管理端点的证书。该证书不是由公共 CA 签名的 | 始终验证 TLS 时，会以 `CERTIFICATE_VERIFY_FAILED` 失败 | 参数 `OntapVerifySsl`（默认 `false`）。为 `false` 期间，ONTAP 的凭据会通过不认证对端的连接发送（路径在 VPC 内） |
| 3 | 把还原请求的重复提交，当作正在进行的还原来处理。重复提交会返回 HTTP 409 `RestoreAlreadyInProgress`，Step Functions 的 SDK 集成以 `S3.S3Exception` 返回 | 与指定了 `S3.RestoreAlreadyInProgressException` 的 `Catch` 不匹配，会变成文件的失败 | 接收 `S3.S3Exception`，转入完成的等待 |
| 4 | 状态机的角色可以设置日志的投递目标 | 部署以 `The state machine IAM Role is not authorized to access the Log Destination` 失败 | 给角色附加 `logs:CreateLogDelivery` 等 |
| 5 | `delete` 和 `restore` 函数持有 `s3:ListBucket`。没有该权限的主体，对不存在的键执行 `HeadObject` 时返回的是 403 而不是 404 | 删除之后的重试和 `reconcile` 会因 403 而失败 | 在 IAM 和 Access Point 的策略中都允许 `s3:ListBucket` |
| 6 | CloudWatch 告警可以发布到用 KMS 加密的主题。密钥策略和主题策略中都需要允许 `cloudwatch.amazonaws.com` | 告警的通知以 `CloudWatch Alarms is not authorized to perform: SNS:Publish` 失败 | 在密钥和主题两者的策略中都放置语句 |
| 7 | 状态机的角色持有 `ecs:runTask.sync` 状态所需的 `events:PutRule` 等。即使不使用 Fargate（`FargateImageUri` 为空），定义中也有这个状态，所以创建时会被检查 | 部署以 `is not authorized to create managed-rule` 失败 | 把权限放在 `UseFargate` 的条件之外 |
| 8 | 在加入 Active Directory 的 SVM 的 Access Point 中，数据操作需要能到达 AD 的域控制器 | 不能到达域控制器时，大约 3〜5 分钟之后，对 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 不会是 `AccessDenied`，而会以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失败，`HeadBucket` 则交替返回成功和 `409 Conflict`（ONTAP 9.19.1P4D1，观测到 2 次）。恢复规则之后，在 5 分钟之内恢复。在另一个文件系统（ONTAP 9.19.1P4D3，2026-12-09，1 次）中，失败的开始是在删除规则的 65 秒之后，恢复规则之后，`CopyObject` 和 `PutObject` 的失败也间歇性地持续到约 18 分钟 | 本模式没有专门的处理。保持通往域控制器的路径（安全组）。`HeadBucket` 成功不能作为可到达的证据 |

### 上线前确认项目

下表是在对正式的卷使用 `dryRun=false` 之前，按顺序确认的项目。参数名称，以及命令中的 `<stack>`、`<runId>` 等，请替换为自己环境的值。写着“未测量”的期望值，是本模式没有测量过的值。请确认之后再继续。

#### 连接与权限

| 项目 | 确认方法 | 期望的结果 | 失败时的处理 |
|---|---|---|---|
| Access Point 的 `NetworkOrigin` 和状态 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | 对象 Access Point 的 `Lifecycle` 为 `AVAILABLE`，`Vpc` 为 `null`（Internet 源）。VPC 源时，从 VPC 之外调用的 Lambda 函数和 Step Functions 无法到达（根据 AWS 的记载。在本模式中的运行未测量。理由：范围外） | `NetworkOrigin` 在创建之后不能更改。创建 Internet 源的 Access Point，并替换 `AccessPointAlias` 和 `AccessPointArn` |
| Access Point 的文件系统用户 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`。读取 `Identity` 的 `Type`（`UNIX` 或 `WINDOWS`），以及 `UnixUser` 或 `WindowsUser` 的 `Name` | 使用 UNIX root、非 root 用户、Windows 用户中的哪一个，已经在 [Access Point 的文件系统用户](#access-point-的文件系统用户)中决定。使用非 root 用户时，无法删除的文件会停留在 `DELETING`（实测见“测量记录”的 `pcuser`） | 用户在创建之后不能更改。重新创建 Access Point |
| Access Point 的策略是否会阻止其他主体 | 附加策略之后，用本堆栈之外的同一账户中的角色（持有 `s3:*` 的），对 1 个测试用文件执行 `aws s3api delete-object --bucket <AccessPointAlias> --key <测试用的键>`（不要对正式的文件执行） | `AccessDenied`（未测量。理由：时间。“测量记录”只到“没有策略也能通过”） | 如果成功了，说明只有 Allow 的策略没有阻止其他主体。追加 `Deny`（`ArnNotEquals` 的 `aws:PrincipalArn`）的语句，并重新确认堆栈的角色可以通过，而其他角色是 `AccessDenied` |
| 批准者的角色与启动者的角色在 IAM 中是分开的 | `aws iam simulate-principal-policy --policy-source-arn <启动者的角色> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`，以同样的形式对批准者的角色执行 `states:StartExecution` | 启动者的角色不被允许 `states:SendTaskSuccess`。批准者的角色不被允许 `states:StartExecution` | 把权限分开。无法分开时，要告知批准者 `approver` 和 `requestedBy` 是申报的值，并在事后用 CloudTrail 的 `userIdentity` 核对 |
| ONTAP 凭据的权限 | 密钥中的用户不是管理员，而是以只读方式允许读取对象卷的文件的 REST 角色（`security login rest-role create -role <角色> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`）的用户 | 把 `maxFiles` 设为 1 的 `selection=ATIME` 的 dry run 可以通过（使用该角色时的运行未测量。理由：时间） | 不能通过时，在 `ontap_rest` 的日志中读取被拒绝的 API，用最小范围决定要给角色追加的内容。如果判断使用管理员用户，要向批准者说明理由和范围 |
| ONTAP 管理端点的证书验证 | 读取 `OntapVerifySsl` 的值。为 `false` 时，确认 `OntapRestSecurityGroup` 的出站目标 | 为 `false` 期间，出站只有 ONTAP 管理端点的 443，以及通往 AWS 服务的路径。验证证书的配置（`true`）在目前的部署中不能使用（函数会读取环境变量 `ONTAP_CA_CERT_PATH` 的证书，但模板中没有传递证书的设置。未测量。理由：技术上尚未着手） | 收窄出站。需要验证时，加入把证书传给函数的变更，并先确认用 FSx for ONTAP 的证书能否通过 |
| 对 ONTAP 管理端点的入站许可 | 用 `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'` 获取 ID，并确认 FSx for ONTAP 网络接口的安全组的入站规则中，有来自该 ID 的 443 | 存在入站规则。`selection=ATIME` 的 dry run（`maxFiles` 为 1）可以通过 | 添加规则。在因超时而失败期间，不要继续重新执行（不要增加 ONTAP 一侧认证失败的次数） |
| 网络路径 | 按照[网络的前提](#网络的前提)，确认 `ontap_rest` 和 Fargate 可以到达的目标。没有把 `ontap_rest` 放在公有子网中 | 把 `maxFiles` 设为 1 的 `selection=ATIME` 的 dry run，以及包含 1 个超过 5 GiB 的文件的 dry run 可以通过 | 添加路径（NAT 或 VPC 终端节点）。公有子网中的 Lambda 无法访问外部 |
| 归档用存储桶的版本控制 | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | `EnableArchiveVersioning=true` 时为 `Enabled`，`false`（默认）时为 `Suspended`（2026-12-08，`false` 时 1 次）。在 `Suspended` 的存储桶中，`DeleteObject` 会加上不保留前一个版本的 `null` 的删除标记 | 希望能从覆盖和删除中恢复签名记录和副本时，设为 `EnableArchiveVersioning=true` 并更新 |
| 导入目标的父目录的 ACL（NTFS 样式） | 在 Windows 中用 `icacls \\<SVM 的 DNS 名称>\<共享名>\<父目录>`，或读取 ONTAP REST 的 `/api/protocols/file-security/permissions/<SVM 的 UUID>/<URL 编码后的路径>` | Access Point 的用户（或其所属的组）有带继承（`(OI)(CI)`）的修改权限的 ACE。导入的文件的所有者是 Access Point 的用户，ACL 继承自父目录（ONTAP 9.19.1P4D3，2026-12-09，工作组和加入 AD，各 3 次以上） | 导入以 `AccessDenied` 结束且什么都没有创建时，把 Access Point 的用户添加到父目录的 ACL。在工作组中 `icacls /grant` 因转换错误而失败时，直接传入 SID 来写入 DACL（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)） |
| ONTAP 的审计（NTFS 样式） | `curl -sk --user fsxadmin "https://<管理端点>/api/protocols/audit?svm.name=<SVM 名称>&fields=*"`，以及用 ONTAP REST 读取父目录的 SACL | `enabled` 为 `true`，`events.file_operations` 为 `true`，`log_path` 在 junction path 上的日志用卷中。在有 SACL 的父目录之下，`CopyObject` 以 4656（Create Object）、`Source=HTTP`、只有 SID 来记录。没有 SACL 的父目录之下为 0 条（ONTAP 9.19.1P4D3，2026-12-09，各 3 次以上） | 没有记录时，确认父目录的 SACL、审计的 `enabled`、是否关闭了日志。日志用的卷要另外创建（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)） |
| LDAP 的 UNIX 用户（UNIX 样式。ns-switch 与缓存） | `curl -sk --user fsxadmin "https://<管理端点>/api/name-services/ldap?svm.name=<SVM 名称>&fields=*"`、`curl -sk --user fsxadmin "https://<管理端点>/api/svm/svms/<SVM 的 UUID>?fields=nsswitch"`、`aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | LDAP 配置的 `schema` 为 `RFC-2307`，`servers` 和 `base_dn` 是自己的 LDAP，ns-switch 的 `passwd` 和 `group` 两者中都有 `ldap`。指定了名称的 Access Point 为 `AVAILABLE`。导入的文件的所有者是 LDAP 的 `uidNumber` 和 `gidNumber`（ONTAP 9.19.1P4D3，2026-12-09，3 次以上）。停止 LDAP 之后，已解析的用户的数据操作仍持续了 32 分 25 秒（96/96），但 `uidNumber` 的更改没有反映 | `FAILED` 时，按名称、LDAP 配置、ns-switch 的顺序读取（[LDAP 的 Access Point 变为 FAILED 时的判断方法](#ldap-的-access-point-变为-failed-时的判断方法)）。有更改 `uidNumber` 的运维时，用文件的所有者确认反映。让它反映的手段没有测量 |
| 以 OIDC 的身份作为调用方时的信任策略 | `aws iam get-role --role-name <角色名> --query Role.AssumeRolePolicyDocument`、`aws s3control get-access-point-policy --account-id <12 位> --name <Access Point 的名称>` | 信任策略的条件只有 `aud` 和 `sub` 等 IAM 的 OIDC 的默认条件键。用没有被允许的用户的令牌担任角色时为 `AccessDenied`（3/3）。Access Point 的策略点名允许角色，并拒绝其他的（2026-12-09，各 3 次） | 把组（`cognito:groups` 等）写入条件时，`create-role` 以 `MalformedPolicyDocument` 被拒绝（2 次）。用 `sub` 收窄，或者采用区分应用客户端的设计（后者未测量。理由：时间）。失败的担任没有留在所使用的 trail 中，因此用客户端一侧的错误来区分 |
| NFSv4 的审计 ACE（UNIX 样式） | `curl -sk --user fsxadmin "https://<管理端点>/api/protocols/nfs/services/<SVM 的 UUID>?fields=protocol"`、`nfs4_getfacl <父目录的路径>`、`curl -sk --user fsxadmin "https://<管理端点>/api/protocols/audit?svm.name=<SVM 名称>&fields=*"` | `v40_features.acl_enabled` 和 `v41_features.acl_enabled` 为 `true`，父目录上有 `U:fdSF:EVERYONE@` 的审计 ACE，审计为 `enabled`。S3 的路径以 `4656`（Create Object）、`4663`（Read Object）、`Source=HTTP`、数值的 uid 和 gid 记录。没有审计 ACE 的父目录之下为 0 条（ONTAP 9.19.1P4D3，2026-12-09，各 3 次） | 启用 NFSv4 的 ACL 之后再使用 `nfs4_setfacl`（默认为 `false`）。NFS 的读取为 0 条时，丢弃客户端的页面缓存之后再读取。关闭日志之后再读取（[在 UNIX 卷上设置 NFSv4 的审计 ACE 进行审计的步骤](#在-unix-卷上设置-nfsv4-的审计-ace-进行审计的步骤)） |
| CloudTrail 的数据事件（导入的调用方的记录） | 用 `aws cloudtrail get-event-selectors --trail-name <trail 的名称>` 确认 `AWS::S3::AccessPoint` 是否在对象之内 | 投递目标的 S3 的日志中，留有 `CopyObject` 的 `userIdentity`、存放位置的键、`x-amz-copy-source`。从事件到日志文件放置的延迟，最长 457 秒（122 条，加入 AD），最长 301 秒（36 条，工作组）。文件系统一侧的用户不会出现 | 默认不记录。在导入之前启用。在延迟期间，即使看不到记录，也不一定是导入失败 |

#### 批准、删除、恢复

| 项目 | 确认方法 | 期望的结果 | 失败时的处理 |
|---|---|---|---|
| 第一次执行的输入 | 在输入中写入 `storageClass`。把 `maxFiles` 设为 20。不写 `dryRun` | 台账中 `archiveKey` 的对象，其 `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` 与所选的类别一致 | 如果以不同的类别复制了，该副本会保留最短保管期限的费用。删除后，用新的 `runId` 重新执行 |
| 通知邮件的订阅 | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | 没有 `PendingConfirmation`。可以收到 dry run 的批准请求邮件。在收不到邮件的试用堆栈中，`PendingConfirmation` 会保留，批准通过 Parameter Store 的令牌走通（2026-12-08，1 次） | 点击订阅的确认链接。收不到时，确认垃圾邮件的分拣，以及目标是共享的目标。正式环境中，使用可以收到邮件的共享目标 |
| 等待批准的告警设置 | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` 小于 `ApprovalTimeoutHours`（默认为 24 和 72） | `ApprovalAlarmHours` 在 `ApprovalTimeoutHours` 以上时，在等待批准因超时而结束之前，告警不会触发。调小 `ApprovalAlarmHours` 并更新 |
| 拒绝自我批准 | 用与启动者相同的主体批准（`send-task-success`） | 以 `APPROVAL_REFUSED` 结束，没有任何条目变为 `DELETED` | 确认 `RequireSeparateApprover` 是否为 `true` |
| 等待批准期间的改写 | 不是 dry run，而是在测试用的卷上，在批准之前通过 NFS 改写 1 个文件 | 批准之后，该文件以 `CHANGED` 保留 | 确认台账的 `etag` 和 `size`，并读取 `delete` 函数的日志 |
| dry run 之后的 `selection=ATIME` | 在 `selection=ATIME` 的 dry run（`olderThanDays` 为 1 以上）之后，用相同的输入再运行一次 `selection=ATIME`。卷的设置，用 `GET /api/private/cli/volume?volume=<卷名>&fields=atime_update,atime_update_period`（ONTAP REST）读取 | 第 2 次为 0 个（在 `atime_update=true`、`atime_update_period=0` 的卷上，3 次中 3 次。所读文件的 atime 变成当前时间）。新的 atime 出现在 ONTAP 的文件列表中，要有延迟：读取之后晚于 7 秒、在 28 秒以内 | 希望在正式运行中选中相同的候选时，设为 `selection=MTIME`。在 dry run 之后恢复 atime 之后立即的选择，可能为 0 个，2 次观测无法解释（8 秒之后和 80 秒之后被选中） |
| 恢复的完整运行 | 删除小文件，然后执行 `restore`。接着，用测试用的文件，进行向 Access Point 写入相同的键的其他内容之后再恢复的对照，以及删除归档用存储桶中的副本之后再恢复的对照 | `RESTORE_VERIFIED`，写入 `reapply.sh` 和 `manifests/<runId>-restore-<restoreRunId>-result.json`。耗时接近所选类别和 `tier` 的实测（恢复一节）。有相同的键时，条目为 `EXISTS`，卷上的文件保持所写入的内容。没有副本时，条目为 `FAILED`（`S3.NoSuchKeyException`），`outcome` 为 `COMPLETED_WITH_ERRORS`，台账保持 `DELETED`，并带有 `restoreOutcome=FAILED` 和 `restoreError`（2026-12-08，各 1 次。此时 `EXISTS` 的理由只在执行输出中） | 在[还原等待的间隔](#还原等待的间隔)中确认恢复的等待设置。没有结果文件时，确认堆栈是否是写入结果文件的版本 |
| 签名的验证与公钥的保存 | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing`（用已安装 `boto3` 的 Python 运行）、`aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | 所有记录都是 `OK`，最后一行是 `OK    chain head matches the last record (<N> records)`。`resume` 的轮，也与该轮的清单核对并为 `OK`（2026-12-08 的实际环境中，在 `resume` 之前的版本中第一轮出现 `BREAK`，相差数毫秒的并行批准出现了 3 个 `BREAK`，两者都已修复。修复后的版本只有单元测试）。公钥文件已保存在堆栈之外 | `BREAK` 表示台账或记录被改写。参见[故障时的处理](#故障时的处理)的“怀疑批准者或启动者的凭据泄露” |

#### 监控与停止

| 项目 | 确认方法 | 期望的结果 | 失败时的处理 |
|---|---|---|---|
| 告警的连通 | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`，对 1 个告警执行 `aws cloudwatch set-alarm-state --alarm-name <告警名称> --state-value ALARM --state-reason drill` | 全部为 `OK` 或 `INSUFFICIENT_DATA`。`set-alarm-state` 之后，通知邮件送达（这个状态变更持续到下一次评估）。但是，在一次执行都没有的期间，没有数据 | 收不到邮件时，确认主题的订阅、主题的策略和密钥的策略（`cloudwatch.amazonaws.com`） |
| `watchdog` 的运行 | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <3 小时前的 UTC> --end-time <现在的 UTC> --period 900 --statistics SampleCount` | 每 15 分钟有 1 条以上的数据 | 确认 `/aws/lambda/<stack>-watchdog` 的日志和调度规则 |
| 停止的演练 | 在测试用的卷上，批准之后执行 `aws stepfunctions stop-execution`，并用 `aws stepfunctions list-map-runs --execution-arn <父执行的 ARN>` 读取子执行的状态 | 记录父执行停止时，子执行会怎样（未测量。理由：时间）。`APPROVED` 的条目会保留，并且不会被其他执行的 `claim` 删除（“测量记录”） | 子执行不停止时，把同时使用 `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0` 作为步骤。解除用 `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| 台账的还原演练 | 在验证用的环境中，确认 `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'`，并执行 `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time` | `PointInTimeRecoveryStatus` 为 `ENABLED`。创建一个新名称的表（还原会成为新的表） | 通过这次演练，决定把条目从还原的表写回原来的表的步骤。确认之后，删除验证用的表 |

#### 容量、时间、费用

| 项目 | 确认方法 | 期望的结果 | 失败时的处理 |
|---|---|---|---|
| Lambda 的并发执行数 | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` 是 `MapConcurrency` 的数倍 | `Lambda.TooManyRequestsException` 持续出现时，条目会变为 `FAILED`。调低 `MapConcurrency`，或者通过 Service Quotas 申请提高 |
| `MapConcurrency` | 按照[并行度的决定方法](#并行度的决定方法)确定起点，并在执行期间查看 FSx for ONTAP 的 `NetworkThroughputUtilization` 和业务客户端的延迟 | 使用率的最大值在 58% 以下，客户端的 p99 在执行前的 2 倍以内 | 把 `MapConcurrency` 调低 1 |
| 恢复的轮询间隔 | 相对于 `RestoreMaxWaitHours`，`RestorePollMinutes` 在[还原等待的间隔](#还原等待的间隔)的表中的值以上 | 在表中的值以上。在有 `Rules` 的版本中，不足的组合（1 分钟和 24 小时以上等），在更新的时点被拒绝（`Rules` 的评估在 CloudFormation 本体中没有确认。先用变更集各试 1 次会被拒绝的组合 `1` 和 `72`，以及会被接受的组合 `4` 和 `72`）。在没有 `Rules` 的版本中，更新可以通过，最初的恢复会以 `InvalidConfiguration` 失败（2026-12-08，1 次）。用 `aws stepfunctions get-execution-history --execution-arn <子执行的 ARN> --reverse-order --max-items 1 --query 'events[0].id'`，分别在第 1 次和第 2 次轮询之后读取，取 1 次轮询的实际事件数之差 | 如果大于 14，重新计算表中的最小值 |
| 导入的还原等待与批准有效期 | 导入中使用 S3 Glacier 的 `Standard` 以下的取回方式时，估算（文件数 ÷ `MapConcurrency`，向上取整）×（还原所需时间 + `RestorePollMinutes`）是否小于 `ApprovalValidityHours`。`MapConcurrency=1` 时，为文件数 ×（还原所需时间 + `RestorePollMinutes`） | 估算结果比 `ApprovalValidityHours` 短。参考（2026-12-09〜2026-12-10，各 1 次）：S3 Glacier Flexible Retrieval 的 `Standard`，以 `MapConcurrency=5` 导入 5 个文件，还原为 3 小时 1 分〜3 小时 11 分，执行的整体为 3 小时 30 分 26 秒（`ApprovalValidityHours=1` 为 5/5 `APPROVAL_EXPIRED`，24 为 5/5 `INGEST_VERIFIED`）。`MapConcurrency=1` 的串行耗时 17 小时 31 分 14 秒（24 时为 5/5 `INGEST_VERIFIED`）。S3 Glacier Deep Archive 且 `ApprovalValidityHours=72` 时，`Standard` 耗时 8 小时 30 分 35 秒，`Bulk` 耗时 36 小时 31 分 36 秒。这些值是 1 个环境的，不是一般规律 | 估算超过 `ApprovalValidityHours` 时，提高 `MapConcurrency`，或者延长 `ApprovalValidityHours`。因此而被拒绝的文件，会出现在 `approvalExpired` 中（还原的费用已经付出） |
| 规模与所需时间 | 在[规模与所需时间](#规模与所需时间)中，根据数量估算所需时间和状态转换的费用 | 一次执行的数量，是批准者可以确认清单的数量，并且在预定的时间段内完成 | 用 `prefix` 分开，确定 `maxFiles` 后重复执行 |
| 保留期限的决定 | 与管理记录的人一起，决定台账、`manifests/`、dry run 的副本和日志的保留期限 | 文档中写明了决定的期限，以及到期之后的删除方式 | 在决定之前，不要删除台账和 `manifests/` |

#### 变更与撤除

| 项目 | 确认方法 | 期望的结果 | 失败时的处理 |
|---|---|---|---|
| 更新前的变更集确认 | 在 `sam deploy` 的变更集确认（`confirm_changeset = true`）中，读取 `aws cloudformation describe-change-set --change-set-name <名称> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"` | 存储桶、台账表和 KMS 密钥没有被替换 | 有替换时，不要执行。确认[部署后不更改的参数](#部署后不更改的参数) |
| 部署后不更改的参数 | [部署后不更改的参数](#部署后不更改的参数)，以及没有等待批准的执行（`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`） | 没有正在运行的执行 | 等待执行结束。要停止时，参见[故障时的处理](#故障时的处理) |
| `ApprovalSigning` 的切换 | 切换之前，用 `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`，以及台账中没有 `APPROVED`、`INGEST_APPROVED` 的条目，来确认（导入时也要确认 `<IngestStateMachineArn>`） | 没有等待批准的执行，也没有已批准但尚未执行的条目。切换之后会新建签名密钥，切换之前批准的导入全部被 `APPROVAL_SIGNATURE_INVALID` 拒绝（导入 2 次的全部 10 个文件，2026-12-08）。归档的删除是从实现推导的，没有在实际环境中观测 | 切换之后，已批准但尚未执行的导入和删除，要从批准重新开始。能否用旧密钥验证切换之前的记录，没有确认 |
| 撤除前的保存 | 公钥（[签名密钥的保存](#签名密钥的保存)）、台账的导出、`manifests/` 的副本、Step Functions 执行历史的导出（结束 90 天之后无法获取） | 导出的文件在堆栈之外 | 保存之后再执行 `aws cloudformation delete-stack` |
| Lambda 运行时的期限 | `python3.13` 的预定废弃日期是 2029-06-30（[AWS 的记载](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html)，2026-12-08 确认。这是预定日期，可能变化） | 在期限的 6 个月之前，有更新的计划 | 把 `template.yaml` 的 `Runtime` 换成新的版本，并通过 `tests/` 和 dry run |
| 文件系统的维护时间 | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | 与执行的时间段不重叠（重叠时的行为未测量。理由：无法有意触发） | 错开时间段 |
| 启用了 ONTAP 审计的卷的撤除 | 撤除之前，用 `curl -sk --user fsxadmin -X DELETE "https://<管理端点>/api/protocols/audit/<SVM 的 UUID>"` 删除审计的设置，用 `GET /api/protocols/audit?svm.name=<SVM 名称>` 确认为空 | 审计的设置消失，可以删除日志用的卷和 SVM（ONTAP 9.19.1P4D3，2026-12-09，1 次） | 设置残留时，日志用的卷的删除等了 30 分钟也没有完成（`Cannot delete the volume because it is configured to hold audit logs`），SVM 的删除以 `BadRequest` 停止。删除之后立即返回“Final consolidation is in progress”的 500，第 2 次成功 |

归档的行确认完毕后，前往[正式运行](#正式运行)。

### 故障时的处理

收到通知后，先在“应该看到的结果”一列中缩小原因范围，再进入“处理”一列。告警会在执行结束时输出的指标之后，约 5 分钟恢复为 `OK`。即使恢复为 `OK`，文件的状态也没有改变。告警的清单在“Success Metrics”的“Measurement Method”中。


| 症状或告警 | 确认方法 | 应该看到的结果 | 处理 |
|---|---|---|---|
| 执行失败的通知（`ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm`、失败的 EventBridge 规则的邮件） | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`、`aws stepfunctions get-execution-history --execution-arn <执行的 ARN> --reverse-order --max-items 20` | 末尾的 `ExecutionFailed` 的 `error` 和 `cause`。在批准之前失败的执行，没有删除任何内容 | 输入的错误（已使用的 `runId`、`dryRun` 的字符串），修正后用新的 `runId` 执行。权限的错误，读取 `delete` 等函数的日志 `/aws/lambda/<stack>-<函数名>`。批准之后失败时，进入“删除的滞留”一行 |
| 等待批准的告警（`ApprovalPendingAlarm`、`WatchdogHeartbeatAlarm`） | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`、`aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | 正在等待的 `runId` 及其经过的时间。如果订阅是 `PendingConfirmation`，说明邮件没有送达 | 通知批准者。不批准时，拒绝（`aws stepfunctions send-task-failure`），或者等待在 `ApprovalTimeoutHours` 时结束。无论哪种，都不会删除任何内容。`WatchdogHeartbeatAlarm` 时，确认 `/aws/lambda/<stack>-watchdog` 的日志和调度规则 |
| 删除的滞留（`FilesStuckDeletingAlarm`） | 用台账的查询（“中断的删除的修复”中的台账查询），读取残留 `DELETING` 和 `APPROVED` 的条目 | 残留的键和 `status`。结果 JSON 的 `stuckDeleting` 和 `notDeleted` | 对同一个 `runId` 附加 `"resume": true`，启动归档的状态机（“中断的删除的修复”）。`reconcile` 会整理，对残留的文件再次请求批准 |
| 导入中没有被复制的条目（`IngestFailedAlarm`、`IngestNotCopiedAlarm`） | 导入结果 JSON（`manifests/<runId>-result.json`）的 `approvalExpired` 和 `notCopied`，以及台账中 `FAILED` 条目的 `reason` | 批准过期的条目会出现在 `approvalExpired` 中，台账的 `notCopiedReason` 为 `APPROVAL_EXPIRED`。签名不一致的条目，条目的结果为 `NOT_APPROVED`（`reason` 为 `APPROVAL_SIGNATURE_INVALID`），记入结果的 `notCopied`。台账保持 `INGEST_APPROVED`，不附加理由。没有删除任何内容 | 批准过期时，调高 `ApprovalValidityHours`，或者把导入的 `tier` 设为 `Standard`，然后重新导入（还原的费用已经付出）。`FAILED` 的话，读取台账的 `reason` 和 `ingest` 函数的日志 |
| 副本的不一致（`FilesMismatchAlarm`） | 读取台账中 `MISMATCH` 的条目，并用 `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED` 读取副本的校验和 | 原文件没有被删除（`MISMATCH` 会被排除在删除对象之外）。台账的值与存储桶的值不同 | 不能使用同一个 `runId`。查明原因（改写、传输的失败），用新的 `runId` 重新执行。不一致的副本，在确认最短保管期限之后删除 |
| 恢复的不一致（`RestoreMismatchAlarm`） | 读取台账中 `RESTORE_MISMATCH` 的条目 | Access Point 中的副本与台账不一致 | 确认归档用存储桶中的副本是正确的，附加 `"retryMismatched": true` 执行恢复（会覆盖 Access Point 中不一致的副本） |
| 失败的条目（`FilesFailedAlarm`） | 读取台账中 `FAILED` 的条目，并读取台账的 `reason` 和相应函数的日志 | 失败的阶段（复制、哈希计算、删除）和理由。如果是限流，则是 `Lambda.TooManyRequestsException` | 限流时，调低 `MapConcurrency`。权限问题，确认 `AccessDenied` 的主体和操作。重新执行用新的 `runId` |
| 恢复没有结束 | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`、台账的 `restoreOutcome` | `ongoing-request="true"` 表示还原中。`RESTORE_TIMEOUT` 表示超过了 `RestoreMaxWaitHours` | 还原的等待时间由类别和 `tier` 决定（恢复一节的实测）。超过的条目，再次执行恢复（还原的重复请求会被当作进行中处理） |
| 怀疑误归档（选择了非预期的文件。尚未批准） | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | 等待批准的执行。文件没有被删除 | 不批准，而是拒绝（`send-task-failure`）。副本会保留最短保管期限的费用，所以删除之前要确认 |
| 怀疑误删除（批准之后，有文件消失了） | `aws stepfunctions stop-execution --execution-arn <父执行的 ARN> --cause "<原因>"`、`aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`。读取台账中 `DELETED` 的条目 | 停止之后，新的删除调用会被拒绝（子执行如何停止，未测量。理由：时间。在停止的演练中确认）。消失的条目，在归档用存储桶中有副本 | 用“恢复”的状态机恢复。等待时间是实测的 1 次的值，`Standard` 时 S3 Glacier Flexible Retrieval 为 3 小时 10 分钟，`Bulk` 为 5 小时 28 分钟，S3 Glacier Deep Archive 约为 8 小时 21 分钟（第 1 个文件）。确认原因之后，用 `aws lambda delete-function-concurrency --function-name <stack>-delete` 解除停止 |
| 怀疑批准者或启动者的凭据泄露 | 把 CloudTrail 的 `SendTaskSuccess`（管理事件）和 `DeleteObject`（数据事件）的 `userIdentity`，与台账的 `approvedBy` 核对。执行 `python3 tools/verify_approval_chain.py ...` | 批准的记录与 CloudTrail 一致。`BREAK` 表示台账或记录被改写 | 在 IAM 中去除有嫌疑角色的权限，并用 `aws ssm delete-parameter --name /<stack>/approvals/<runId>` 删除等待批准的令牌（执行会因超时而结束，不会删除任何内容）。保全台账和 `manifests/`（下一行） |
| 台账的损坏或丢失 | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED`，以及可以还原的范围（`EarliestRestorableDateTime`、`LatestRestorableDateTime`）。可以还原的期间，在不指定 `RecoveryPeriodInDays` 时，默认为最近 35 天。模板没有指定（[Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html)，2026-12-08 确认） | 用 `aws dynamodb restore-table-to-point-in-time` 还原到新名称的表中。写回原来的表，按照台账还原演练中决定的步骤进行。还原期间，不要开始新的执行 |
| 无法到达 ONTAP REST，认证失败 | `/aws/lambda/<stack>-ontap-rest` 的日志、`OntapRestSecurityGroup` 的出站，以及 FSx for ONTAP 一侧的入站 | 因超时而失败时，原因是从 `ontap_rest` 函数到 ONTAP 管理端点的网络路径（安全组、子网的路由）。认证失败时，是密钥的值与 ONTAP 管理用户的密码不同 | 不要重复认证失败（ONTAP 的管理用户有因认证失败的反复发生而被锁定的设置。次数请在 ONTAP 的文档中确认）。修正值之后，把 `maxFiles` 设为 1 重新执行 |
| Fargate 的任务不结束，或者失败 | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`、`/ecs/<stack>-archive-task` 的日志 | 任务超过 `FargateTimeoutSeconds`（默认 7,200 秒）时，会以 `States.Timeout` 停止，重试 1 次之后，该条目变为 `FAILED` | 确认镜像的获取（ECR）、网络路径和内存不足（日志）。修复之后，用新的 `runId` 重新执行 |
| 对 Access Point 的操作以 `InvalidBucketState` 失败（加入 AD 的 SVM） | [部署与运维的前提条件](#部署与运维的前提条件)的 8 | 缺少到域控制器的可达性（实测的症状。在另一个环境的 1 次测量中，开始于 65 秒之后，恢复规则之后的失败持续到约 18 分钟） | 恢复安全组的规则。`HeadBucket` 成功不能作为可到达的证据 |
| 归档的复制（`CopyArchive`、`CopySecond`、Fargate 的分段复制）以 `AccessDenied` 结束，归档用存储桶中什么都没有创建（2026-12-21 在另一个环境中观测到的、以 Access Point 作为复制源的方向） | 在 CloudTrail 的数据事件中，查看与失败的 `CopyObject` 同一秒、`userIdentity.invokedBy` 为 `AWS Internal` 的 `GetObject` 是否为 403。若为 NTFS 样式，查看 ONTAP 的审计中是否有该复制的记录 | 若内部的 `GetObject` 为 403，且 ONTAP 的审计中没有记录，则拒绝发生在到达 ONTAP 之前。在 2026-12-21 的观测（`ap-northeast-1`，第 1 代 `SINGLE_AZ_1` 的 1 个文件系统，ONTAP 9.19.1P4D3，9 个条件各 1 次，全部为 403）中，更改 IAM 角色、Access Point 策略、父目录的 ACL，结果都没有变化；从存储桶到 Access Point 的复制，以及同一 Access Point 内部的复制成功。本仓库没有尝试用 Step Functions 的 `copyObject` 复现 | 原因尚未确定。从 Access Point 用 `GetObject` 读取，再用 `PutObject`（大文件用分段上传）写入存储桶的方法，在同一天成功了（SHA-256 一致，2 个文件）。数据会经过客户端，因此在本模式的 Lambda 或 Fargate 中，需要确认执行时间和带宽。详细记录（日语）见 [以 Access Point 为复制源的服务器端复制返回 403 的现象记录](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md) |
| 导入以 `AccessDenied` 结束，存放位置什么都没有创建（NTFS 样式） | 用 `icacls` 或 ONTAP REST 读取存放位置的父目录的 ACL。CloudTrail 的 `CopyObject` 的 `errorCode` | 父目录的 ACL 中，既没有 Access Point 的用户，也没有其所属的组（工作组 6/6、加入 AD 7/7 被拒绝）。隐式创建的目录也不会创建 | 把 Access Point 的用户（或其所属的组）以修改权限添加到父目录的 ACL，然后重新导入。步骤见 [对导入的文件应用权限与审计](#对导入的文件应用权限与审计) |
| ONTAP 的审计中没有导入的记录（NTFS 样式） | 回读审计的设置（`enabled`、`events.file_operations`、`log_path`），读取父目录的 SACL。关闭日志之后，读取日志文件 | 没有 SACL 的父目录之下为 0 条。S3 的路径以 `Source=HTTP`、只有 SID 来记录，`CopyObject` 和 `PutObject` 以相同的形式记录 | 在父目录上设置 SACL。调用方的 IAM 主体，用 CloudTrail 的数据事件确认 |
| LDAP 的 UNIX 用户的 Access Point 为 `FAILED`（UNIX 样式） | `aws fsx describe-s3-access-point-attachments --names <名称> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`、`curl -sk --user fsxadmin "https://<管理端点>/api/svm/svms/<SVM 的 UUID>?fields=nsswitch"` | 创建约 40 秒之后为 `FAILED`，`Message` 为 `Failed to lookup the provided user in ONTAP.`。`OntapError` 在 `FAILED` 的所有情况下都为空 | 确认名称是否存在于 LDAP、LDAP 的配置、ns-switch 的 `passwd` 和 `group` 两者中的 `ldap`。修正之后，用 `aws fsx detach-and-delete-s3-access-point --name <名称>` 删除 `FAILED` 的 Access Point，并重新创建 |
| LDAP 服务器停止了（UNIX 样式） | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`，以及对 LDAP 服务器的端口 389 的连通性 | 已解析的用户的 Access Point 保持 `AVAILABLE`，`CopyObject` 和 `PutObject` 持续成功（32 分 25 秒内 96/96，6 小时内 150/150）。一次也没有解析过的名称的创建为 `FAILED` | 恢复 LDAP。停止期间，不要创建使用新名称的 Access Point。`MISCONFIGURED` 在 32 分 25 秒和 6 小时的停止中没有出现，比 6 小时更长的停止没有测量 |
| OIDC 身份的角色无法担任，或者 Access Point 为 `AccessDenied` | 客户端一侧的错误、`aws iam get-role --role-name <角色名> --query Role.AssumeRolePolicyDocument`、`aws s3control get-access-point-policy --account-id <12 位> --name <Access Point 的名称>`、CloudTrail 的 `errorMessage` | 担任的失败为 `Not authorized to perform sts:AssumeRoleWithWebIdentity`（3/3）。Access Point 的拒绝为 `with an explicit deny in a resource-based policy`（3/3）。失败的担任没有出现在所使用的 trail 中 | 担任的失败，把信任策略的 `aud` 和 `sub` 与令牌的值进行比较。Access Point 的拒绝，读取策略的 `aws:PrincipalArn` 中是否有该角色 |
| 证据的保全（事故之后） | 台账的查询结果、`manifests/` 的副本、`aws stepfunctions get-execution-history` 的导出、`aws cloudwatch describe-alarm-history --alarm-name <告警名称> --history-item-type StateUpdate`、函数的日志 | 导出的文件在堆栈之外。Step Functions 的历史在结束 90 天之后、告警的历史在 30 天之后无法获取 | 在删除堆栈或更改日志保留期限之前进行 |

### 中断的删除的修复

在删除的途中 Lambda 函数停止，或者重试用尽等情况下，台账中可能残留 `DELETING` 或 `APPROVED`。即使告警恢复为 `OK`，文件的状态也不会改变。收到通知后，用下面的命令确认该 `runId` 的台账中是否残留 `DELETING` 或 `APPROVED`（`status` 和 `key` 是 DynamoDB 的保留字，所以在表达式中替换为 `#s`、`#k`）。替换 `:a` 和 `:b` 的值，也可以查找 `FAILED` 等条目。

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

是否有残留，也可以通过结果的 `COMPLETED_WITH_ERRORS`、`stuckDeleting`、`notDeleted`，以及 `FilesStuckDeletingAlarm` 得知。对同一个 `runId` 附加 `"resume": true` 并启动归档的状态机，`reconcile` 会按下面的方式整理，并对残留的文件再次请求批准。

| 台账 | Access Point | 整理的结果 |
|---|---|---|
| `DELETING` | 文件不存在 | `DELETED`（删除已经完成。`reconciled: true`） |
| `DELETING`、`APPROVED` | 文件存在，且 ETag 和大小与台账相同 | 恢复为 `VERIFIED`。要删除，需要新的批准 |
| `DELETING`、`APPROVED` | 文件存在，且与台账不同 | `CHANGED` |
| 任一 | 持有该条目的执行仍在运行 | 不处理 |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

`ApprovalSigning=true`（默认）时，也可以对同一个 `runId` 使用 `"resume": true`。`resume` 的批准不会改写最初的签名记录（`manifests/<runId>-approval-signed.json`），而是作为下一轮的记录，追加到 `manifests/<runId>/resume-<n>-approval-signed.json`（`n` 从 2 开始）。之前的记录会保留，并接在同一条签名链上。同一个 `runId` 的批准最多 50 次。超过时，用新的 `runId` 重新选择。

重新开始的轮是新的批准的对象。该轮的清单不会改写第一轮的 `manifests/<runId>.json`，而是写入 `manifests/<runId>/resume-<n>.json`（条目的列表是 `resume-<n>-items.json`）。第一次批准所签名的清单不会改变。新的批准以什么为对象，打开 `manifests/<runId>/resume-<n>.json` 确认。批准请求的通知，用 `Manifest: s3://.../<manifestKey>` 显示该轮的键。`tools/verify_approval_chain.py` 把每个记录，与该记录的 `manifestKey` 所指的清单核对。不使用批准签名时（`ApprovalSigning=false`），没有需要保护的记录，所以轮保持为 1，清单与以前一样被覆盖。

确认的范围如下。带签名的 `resume`（2026-12-08，15 个文件，`MapConcurrency=1`）在实际环境中走通了。删除 2 个之后停止执行，用同一个 `runId` 加上 `"resume": true` 启动，`reconcile` 把剩下的 13 个恢复为 `VERIFIED`，写入了新的批准记录 `manifests/a4/resume-2-approval-signed.json`（13 个），15 个全部变为 `DELETED`（1 次）。该版本中，`resume` 用 13 个文件的清单覆盖了 `manifests/<runId>.json`，所以审计工具对第一轮的记录输出了 `manifest differs from manifestSha256` 的 `BREAK`（退出代码 1。链的连接和头部一致），为了修复这一点，改为按轮分开的清单。按轮分开的清单这一变更，只用单元测试（moto）确认过，没有在实际环境中确认。

需要把 `DELETING` 状态的文件恢复时，由恢复的状态机从归档用存储桶的副本恢复。

### 属性的重新设置

恢复的最后会写入 `manifests/<runId>-reapply.sh`。对象只限 `RESTORE_VERIFIED` 的文件。恢复的文件，所有者为 0:1（通过 NFSv3 看到时。NFSv4.x 为 0:2），模式为 644，修改时间为恢复的时刻，因此要重新设置原来的值。脚本在通过 NFS 挂载了该卷的主机上，以 root 身份执行。

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

脚本只包含 `chown`、`chmod` 和 `touch -d`，台账的值要按严格的格式检查，键用 shell 的引号处理为 1 个词。不符合格式的值会变成注释，不会被执行。因为没有试过通过 ONTAP REST API 设置所有者、组、模式和修改时间，所以这条路径没有包含在内。

- 执行之前，确认适用于该主机的导出策略规则的 `superuser`。ONTAP 导出策略规则的 `-superuser` 的默认值是 `none`，为 `none` 时 uid 0 的请求会被映射为匿名用户，`chown` 会失败（[vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html)，2026-12-08 确认）。通过 SSH 连接到 SVM 的管理端点，执行 `vserver export-policy rule show -policyname <策略名称> -fields clientmatch,rorule,rwrule,superuser`。已确认环境的导出策略的值，没有记录
- 在 NTFS 样式的卷中，原来的 ACL 和所有者不会恢复。`reapply.sh` 只处理 POSIX 的 uid、gid、mode 和 mtime。把 Windows 用户作为 Access Point 的用户时，恢复的文件的所有者是该用户，ACL 是继承来的 1 行（Everyone，完全控制）（通过 `PutObject` 测量。ONTAP 9.19.1P4D1，2026-11-30，Playbook 的[笔记](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md)）。导入的 `CopyObject` 中，所有者是 Access Point 的用户，ACL 继承自存放位置的父目录（ONTAP 9.19.1P4D3，2026-12-09，工作组和加入 AD，各 3 次以上。[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)）。没有通过恢复的状态机的 `CopyObject` 读取 ACL 的记录。如果原来的访问权限是迁移的要求，恢复之后还需要另外重新设置 ACL
- 在恢复之前，曾经查询过一次该文件的名称并得到“不存在”结果的 NFS 客户端，在恢复之后约 30 秒内，可能仍然看不到该文件（NFSv3、v4.0、v4.1 的默认挂载中为 29.6〜29.9 秒，各 5 次。Playbook 的笔记）

### 更新、撤除、重建

| 操作 | 保留的内容 | 消失的内容 | 步骤 |
|---|---|---|---|
| 更新失败（`sam deploy`） | 更新前的状态（`samconfig.toml.example` 的默认为 `disable_rollback = false`） | 更新中创建了一半的资源 | 用 `aws cloudformation describe-stack-events --stack-name <stack>` 读取失败的原因，修正参数后重新执行。有等待批准的执行期间，不要更新 |
| 删除堆栈 | 归档用存储桶、台账表、签名密钥（都是 `Retain`） | Lambda 函数、状态机、告警、通知主题、日志组、通知用和任务令牌用的 KMS 密钥（等待 7 天删除之后）、签名密钥的别名 | 删除之前，先完成保存签名密钥的公钥、导出日志和台账，以及确认没有正在运行的执行。撤除前的保存，见“上线前确认项目”的“变更与撤除” |
| 用相同的堆栈名称重建 | 台账表 `<stack>-ledger`、归档用存储桶 | 无 | 台账表的名称会与残留的冲突，创建应该会失败（根据固定的名称和 `Retain` 推断，没有重建确认过）。在决定继承台账之前，用另一个堆栈名称创建。旧的台账，为了恢复旧堆栈的文件，以读取方式保留 |

用旧版模板放入的值，如果不符合新版的约束，更新会在部署之前失败。例子有：`ArchiveBucketKmsKeyArn` 是别名（alias）的 ARN 的情况（执行时 IAM 的语句不匹配，被拒绝的值）、`ArchivePrefix` 不以 `/` 结尾的情况、`VpcId` 为空却设置了 ONTAP REST 的 3 项或 `FargateImageUri` 的情况、`SecondCopyBucketName` 与 `ArchiveBucketName` 相同的情况，此外还有 `FargateImageUri` 是既没有标签也没有 digest 的引用的情况、`AuditPrincipalArn` 是账户根或会话的 ARN 的情况、`ArchivePrefix` 中使用了空白或日文等非 ASCII 字符的情况，以及 `FargateCpu` 和 `FargateMemory` 的组合不匹配的情况。更新之前，用 `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"` 读取当前的值，并与参数表的“约束”一列对照。

升级本模式的版本时，要在同一次更新中放入模板和函数的代码。只更新一方时，删除会全部变为 `NOT_VERIFIED`，带签名的导入会全部变为 `NOT_APPROVED`（两者都会倒向不删除、不复制的一侧）。签名记录的 `version` 不是 `1` 时，`delete` 和 `ingest` 会以 `unsupported payload version` 拒绝。更新要在没有正在运行的执行时进行。

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### 部署后不更改的参数

| 参数 | 更改时发生的事情 | 可以更改的条件 |
|---|---|---|
| `ArchiveBucketName`、`ArchivePrefix` | 只有新值的存储桶或前缀会被允许用于恢复的 IAM，用旧值复制的条目将无法恢复。批准之后更改，尚未删除的条目的删除也会以 `NOT_VERIFIED` 被拒绝（因为删除之前的确认，会根据当前的设置组装存储桶和键）。更改存储桶名称时，会创建新的存储桶，原来的存储桶保留（`UpdateReplacePolicy: Retain`） | 不要更改。需要其他位置时，用另一个堆栈名称创建堆栈，原来的堆栈为了恢复而保留 |
| `AccessPointAlias`、`AccessPointArn` | 函数的环境变量和 IAM 会被替换。等待批准的执行，会尝试对新的 Access Point 执行删除 | 没有正在运行的执行和等待批准的执行时 |
| `ApprovalSigning` | `true` → `false`：删除之前的签名验证消失。`false` → `true`：没有签名记录的 `APPROVED` 条目不会被删除（`NOT_APPROVED`）。无论哪种情况，签名密钥都会保留。`false` → `true` 会新建密钥，`true` → `false` → `true` 切换后，切换之前批准的条目全部被 `APPROVAL_SIGNATURE_INVALID` 拒绝（导入 2 次的全部 10 个文件中观测到。2026-12-08。归档的删除是从实现推导的） | 没有正在运行的执行，也没有 `APPROVED` 和 `INGEST_APPROVED` 的条目时。切换之后，已批准但尚未执行的导入和删除，要从批准重新开始 |
| `RequireSeparateApprover` | 设为 `false` 时，启动者与批准者的比较消失 | 由另一个人批准了该变更时 |
| `ApprovalTimeoutHours` | `watchdog` 会删除比“新值加 1 小时”更早的令牌。调低该值时，等待批准的执行的令牌会先消失 | 没有等待批准的执行时 |
| `ApprovalValidityHours` | 从下一次 `delete` 调用开始，用新的有效期判定 | 没有残留的 `APPROVED` 条目时 |
| `RestorePollMinutes`、`RestoreMaxWaitHours`、`MapConcurrency` | 从新开始的执行起生效（值在执行开始时进入计划） | 自由。但要在“还原等待的间隔”的范围内 |
| `ExcludePatterns`、`ExcludePrefixes` | 从新的执行起生效。设为空时，默认的保护会失效 | 不要设为空 |
| `IngestSourceBucketName` | 空 → 有值：创建导入的函数、状态机和角色。有值 → 空：它们会被删除。台账中 `direction: INGEST` 的条目保留 | 没有正在运行的导入执行时 |
| `VpcId`、`SubnetIds`、`OntapSecretArn`、`OntapManagementIp`、`VolumeUuid` | `ontap_rest` 函数会被创建或删除 | 没有正在运行的执行时 |
| `FargateImageUri` | 创建新的任务定义修订版，状态机的定义被更新。正在运行的执行会继续使用旧的定义 | 没有正在运行的执行时 |

变更集要在更新之前阅读。有存储桶、台账表和 KMS 密钥的替换时，不要执行。

```bash
aws cloudformation describe-change-set --change-set-name <名称> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success Metrics

### Outcome

经过核对和人的批准，把访问频率低的文件转移到 S3 Glacier 系列的类别，降低卷的使用量。已转移的文件可以从台账中查找并恢复。

### Metrics

目标值由使用者决定。这里不放数值。

| 类别 | 指标 | 定义 |
|---|---|---|
| Business Outcome | 释放的容量 | 执行前后卷使用量的差（快照整理之后）。执行前的值，要在执行前用 `aws fsx describe-volumes` 等记下来。`bytesDeleted`（`-result.json`）是已删除文件大小的合计，不是腾出的容量。快照保留期间，卷的使用量不会下降，对于压缩和去重生效的数据，腾出的量小于逻辑大小。对象的数量和大小，可以在执行之前，通过 dry run 清单的 `count` 和 `totalBytes` 得知 |
| Business Outcome | 每月保管费用差的估计 | （从容量池转移的 GB × 单价之差）−（归档用类别的保管、每个对象的追加部分、取出的费用）。单价见[费用估算](#费用估算)。只有放在容量池中的数据才是这个式子的对象。放在 SSD 上的数据，在第 1 代文件系统中 SSD 的预置容量不会减少，所以即使转移，SSD 的费用也不会下降（[适用与不适用的条件](#适用与不适用的条件)） |
| Technical KPI | 核对的一致率 | `VERIFIED` ÷（`VERIFIED` + `MISMATCH`） |
| Technical KPI | 未删除的数量 | `CHANGED`、`MISMATCH` 和 `FAILED` 的合计 |
| Technical KPI | 恢复核对的一致率 | `RESTORE_VERIFIED` ÷（`RESTORE_VERIFIED` + `RESTORE_MISMATCH`） |
| Quality KPI | 未经批准而被删除的数量 | 应为 0。统计 `DELETED` 而 `approvedBy` 或 `approvedAt` 为空的条目 |
| Cost KPI | 每次执行的 Lambda、Fargate、DynamoDB、S3 请求、状态转换、归档用类别的保管费用 | 用[费用估算](#费用估算)的式子，根据 `dryRun=true` 和较小 `maxFiles` 的实测得出 |
| Go / No-Go | 技术条件：在实际环境的完整运行中，复制的全部文件为 `VERIFIED`，有意制造 `CHANGED` 时不会被删除，启动者的自我批准被拒绝，恢复之后为 `RESTORE_VERIFIED`。业务条件：预计的削减金额超过运维的费用（批准的工时、对恢复请求的处理），恢复请求的入口和响应的目标时间（包含类别的还原时间）已经确定，对使用者的说明已经完成，备份的有无和保留期限符合方针 | 在满足之前，不要对正式的卷使用 `dryRun=false`。先确定判定的负责人（数据所有者、批准者、运维负责人）。确认的项目见[上线前确认项目](#上线前确认项目) |

PoC 的计划和上线前的确认项目，在 FSx for ONTAP Adoption Playbook 的[上线前评审清单](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md)和[迁移前的盘点](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md)中。在本模式的 PoC 中，把 `maxFiles` 依次增加到 20、200、2,000，并记录父执行的耗时、状态转换的数量和 Fargate 的秒数，就可以得出每个文件的值。 PoC 的计划表在 Playbook 的[在自己的环境中开始的方法](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#%E8%87%AA%E7%92%B0%E5%A2%83%E3%81%A7%E3%81%AE%E5%A7%8B%E3%82%81%E6%96%B9)中。

### Measurement Method

Step Functions 的执行历史和日志（`/aws/vendedlogs/states/<stack>-archive`、`-restore`。不包含执行的数据）、`manifests/<runId>-result.json`、`manifests/<runId>-approval.json`、CloudWatch 的 EMF 指标（`FilesVerified`、`FilesDeleted`、`FilesMismatch`、`FilesChanged`、`FilesFailed`、`FilesStuckDeleting`、`BytesVerified`、`BytesDeleted`、`RestoreVerified`、`RestoreMismatch`、`ApprovalPendingHours`）、台账。

告警用 `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` 查找（CloudFormation 附加的名称是 `<stack>-<逻辑 ID>-<随机数>`）。通知全部发送到通知主题。

| 告警 | 触发条件 | 触发之后的状态 | 首先查看的位置 |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`、`RestoreExecutionsFailedAlarm` | 5 分钟内有 1 次以上的执行失败、超时或中止 | 约 5 分钟后恢复为 `OK` | “故障时的处理”的“执行失败的通知” |
| `ApprovalPendingAlarm` | 批准请求等待回答的时间超过 `ApprovalAlarmHours`（默认 24） | 令牌消失（批准、拒绝、超时）后恢复为 `OK` | 同“等待批准的告警” |
| `WatchdogHeartbeatAlarm` | `watchdog` 函数在 45 分钟（15 分钟周期的 3 次）内没有输出 `ApprovalPendingHours` | 开始输出后恢复为 `OK` | 同“等待批准的告警”（`watchdog` 的日志和调度） |
| `FilesStuckDeletingAlarm` | 执行结束时残留了 `DELETING` 或 `APPROVED` | 约 5 分钟后恢复为 `OK`。文件保持残留 | 同“删除的滞留” |
| `FilesFailedAlarm` | 执行结束时有 `FAILED` 的条目（执行以 `COMPLETED_WITH_ERRORS` 结束） | 约 5 分钟后恢复为 `OK` | 同“失败的条目” |
| `ApprovalSignatureInvalidAlarm` | 存在因签名不一致而没有删除的条目 | 约 5 分钟后恢复为 `OK` | `tools/verify_approval_chain.py`（在 `resume` 之前） |
| `FilesMismatchAlarm`、`RestoreMismatchAlarm` | 副本或已恢复的文件与台账不一致 | 约 5 分钟后恢复为 `OK`。不一致的条目保留 | 同“副本的不一致”“恢复的不一致” |
| `IngestMismatchAlarm`（只在部署了导入时） | 导入的文件与源不一致 | 约 5 分钟后恢复为 `OK` | 导入结果的 `filesByStatus` |
| `IngestFailedAlarm`（只在部署了导入时） | 导入的执行结束时有 `FAILED` 的条目（在复制阶段出现了异常。执行视为已结束） | 约 5 分钟后恢复为 `OK` | 同“导入中没有被复制的条目” |
| `IngestNotCopiedAlarm`（只在部署了导入时） | 列入清单，或已被批准的条目，没有被复制而残留。包括在还原等待期间批准过期的条目（`APPROVAL_EXPIRED`），以及签名不一致的条目 | 约 5 分钟后恢复为 `OK` | 同“导入中没有被复制的条目” |

告警只在状态变化时通知（[Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html)，2026-12-08 确认）。`FilesStuckDeletingAlarm`、`FilesFailedAlarm`、`ApprovalSignatureInvalidAlarm`、`FilesMismatchAlarm`、`RestoreMismatchAlarm`、`IngestMismatchAlarm` 的指标只在执行结束时输出 1 次，所以约 5 分钟后恢复为 `OK`。即使恢复为 `OK`，文件的状态也没有改变。收到通知后，请用“中断的删除的修复”中的台账查询，确认该 `runId` 的条目。如果设置成让告警长时间保持 `ALARM`，则在保持期间发生的下一个问题，因为状态没有变化，不会被通知。本模式优先保证通知送达，状态则由台账来保存。

执行结果的 `outcome`，在残留 `DELETING` 或 `APPROVED`，以及残留 `FAILED` 或 `MISMATCH` 时，为 `COMPLETED_WITH_ERRORS`（只残留 `CHANGED` 时是 `COMPLETED`）。

通知主题用客户管理的 KMS 密钥加密。AWS 管理的密钥（`alias/aws/sns`）不能编辑密钥策略，而 EventBridge 和 CloudWatch 告警要向加密的主题发布，需要给服务主体允许 `kms:GenerateDataKey*` 和 `kms:Decrypt` 的客户管理密钥（[Amazon SNS 的密钥管理](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html)，2026-11-26 查阅）。在确认排除与批准的运行（2026-11-26）中，确认了 EventBridge 的失败通知和告警的通知都会送达。

## Performance Considerations

并行度的默认值，是根据下面 3 个测量（256 KiB 的 1,000 个文件、5.3 GB 的 1 个文件、2 GiB 的 4 个文件）决定的。除此之外都是设计上的因素，没有测量。
- 原文件会被读取 2 次。第 1 次为了计算哈希，从 Access Point 读取，第 2 次由 `CopyObject` 在服务器端读取。会产生读取请求的费用，对于位于容量池中的数据，还会产生容量池的读取费用
- 并行度是 `MapConcurrency`（默认 1，归档和恢复都适用）。在一次测量中，Lambda 从 Access Point 用 69.8 秒读取了 5.3 GB（约 4.94 GiB）。单个读取约为 76 MB/s，约是该环境吞吐量容量 128 MBps 的 6 成。设为 2 个读取时，约为 152 MB/s，计算上超过了容量，而且文件会被读取 2 次，同一个卷还要承接业务的读写，所以默认设为 1。用较高并行度读取大文件的结果，见下一项。256 KiB 的 1,000 个文件中，`MapConcurrency` 10 时整体耗时为 7 分 7 秒，比 1 时的 69 分 10 秒更短。调高时，请在执行期间查看文件系统的 `DataReadBytes` 和业务客户端的延迟
- 2 GiB 的 4 个文件（`GLACIER`，到哈希计算和复制为止的 dry run），与对同一个卷的 NFSv3 探针（从另一个客户端，每 0.5 秒执行一次以 `O_DIRECT` 读取 4 KiB、以 `O_DSYNC` 写入 4 KiB 的操作，并测量其延迟的小型操作。本仓库中不包含）并行测量（2026-12-06 UTC，128 MBps 的第 1 代 `SINGLE_AZ_1`，每种设置 1 次）。两者都读取了 16 GiB。这是因为每个文件会被读取 2 次。`MapConcurrency` 4 时，哈希计算和复制在 1 分 19 秒内结束，文件系统的读取在最忙的 1 分钟内约为 286 MB/s，`NetworkThroughputUtilization` 最大为 113 %，CPU 最大为 43 %。探针的读取延迟上升到 p90 6.0 ms、p99 554 ms、最大 575 ms（空闲时的 p50 为 0.9 ms）。写入为 p99 8.3 ms。`MapConcurrency` 1 时用了 4 分 30 秒，读取约为 72 MB/s，使用率最大为 58 %，CPU 最大为 18 %，探针的读取为 p99 2.7 ms、最大 4.3 ms。在 128 MBps 的文件系统上读取大文件时，如果把 `MapConcurrency` 调到 1 以上，其他客户端的读取延迟可能达到数百 ms。执行期间请查看 `DataReadBytes`、`NetworkThroughputUtilization` 和客户端的延迟
- `LargeFileThresholdBytes` 的默认值 5 GiB，由一次 `CopyObject` 的上限决定。如果单个读取固定在约 76 MB/s，在 Lambda 的 15 分钟（900 秒）内，计算上可以读取约 63 GiB，但这是 1 个点的测量
- 清单会把 `ListObjectsV2` 的全部结果放入 1 个 Lambda 的内存。超过数百万个时，请用 `prefix` 分开
- `selection=ATIME` 以深度优先遍历目录。遍历的上限是 200,000 个条目（`ONTAP_SCAN_LIMIT`），超过时返回到中途为止的结果
- 恢复的等待时间由类别和 `tier` 决定。AWS 的记载是 S3 Glacier Deep Archive 标准在 12 小时以内，大容量在 48 小时以内。`RestoreMaxWaitHours` 的默认值是 72。对于等待很长的类别，调大 `RestorePollMinutes` 可以减少轮询的状态转换。在实测的 `Standard` 和 `Bulk` 的恢复中，第 1 个文件为 3 小时 10 分钟和 5 小时 28 分钟，在默认的 `MapConcurrency` 1 时，每个文件的等待会累积（恢复一节）。在本模式的恢复中测量的 `Standard` 恢复里，S3 Glacier Deep Archive 的第 1 个文件约为 8 小时 21 分钟（`MapConcurrency` 4，恢复一节）
- Fargate 的任务在 `FargateTimeoutSeconds`（默认 7200 秒）时中止。每个 Task 都有 `TimeoutSeconds`，超时属于重试的对象

#### 规模与所需时间

| 数量 | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1,000 | 69 分 10 秒（测量） | 7 分 7 秒（测量） |
| 10,000 | 约 11.5 小时（按每个 4.15 秒外推） | 约 1.2 小时（按每个 0.43 秒外推） |
| 100,000（`maxFiles` 的上限） | 约 4.8 天 | 约 11.9 小时 |

1,000 个的一行，是 256 KiB 的文件、`GLACIER`、2026-11-29〜2026-11-30 UTC、各测量 1 次（包含批准的等待）。10,000 个以上，是把 1,000 个的值按线性延伸的计算，没有测量（理由：费用和时间）。文件较大，或者批准的等待较长时，不适用这些值。数量很多时，用 `prefix` 分开，重复执行确定了 `maxFiles` 的运行。批准之后的删除，要控制在能于 `ApprovalValidityHours`（默认 24 小时）之内完成的数量。

删除阶段每次调用处理 1 个文件。签名记录（已批准的所有文件的清单），每个 Lambda 执行环境只从 S3 读取 1 次，并用 KMS 验证。在该执行环境中接着处理的文件，使用已验证的记录。签名记录的大小与已批准文件的数量成正比。调大 `MapConcurrency` 时，`kms:Verify` 和签名记录的读取，也会按执行环境的数量增加。只针对删除阶段的耗时，以及 10,000 个以上的签名记录的读取，没有测量。

## 费用估算

账单金额，针对 256 KiB 的 1,000 个文件的 2 次执行读取过（本节“使用量的种类”的表）。下面是根据使用量的实测，以及公开的单价记载进行估算的式子。

每个文件的状态转换，在 2 次完整运行中如下（均为 1 次的值）。

| 执行 | 每个文件的状态转换 | 出处 |
|---|---|---|
| 归档的 dry run | 17（119 ÷ 7）、18（72 ÷ 4） | 包含 5.5 GiB 的 7 个文件的运行、确认排除与批准的运行 |
| 归档的正式运行（包含删除） | 18（127 ÷ 7）、19.5（78 ÷ 4） | 包含 5.5 GiB 的 7 个文件的运行、确认排除与批准的运行 |
| 恢复（`Expedited`。确认排除与批准的运行包含恢复之后的核对） | 18（107 ÷ 6）、14（56 ÷ 4） | 包含 5.5 GiB 的 7 个文件的运行、确认排除与批准的运行 |

对于等待很长的类别，每进行 1 次轮询，状态转换就会增加。

1,000 个文件的执行的请求数，在“测量记录”的“使用量”中。

这是 1,000 个文件的执行的账单（2026-11-30 UTC 的 1 天的量，ap-northeast-1，Cost Explorer 中账户单位的值）。S3、Lambda 和 Step Functions 没有资源单位的数据，不是与 2 次执行相关联的值。同一天其他的 S3 请求中包含了别的工作的部分，所以没有列出。

| 使用量的种类 | 数量 | 账单金额 |
|---|---|---|
| Step Functions 的状态转换 | 32,975 | $0.82 |
| 对 S3 Glacier Flexible Retrieval 的 PUT 请求 | 2,031 | $0.07 |
| Lambda | 每种使用量不到 $0.001 | 不到 $0.001 |

每 1,000 个文件，状态转换约为 $0.41（每个文件约 16.5 次），对 Glacier 的 PUT 约为 $0.035。不包括保管费用和最短保管期限。在自己的估算中，请从定价页面获取符合区域和日期的单价。

每个对象的追加保管（[Amazon S3 存储类别的比较](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)，2026-11-26 查阅）：

| 类别 | 最短保管期限 | 每个对象的追加部分，最小计费大小 |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 天 | 最小计费大小 128 KB |
| S3 Glacier Flexible Retrieval | 90 天 | 元数据 40 KB（32 KB 按该类别的单价，8 KB 按 S3 Standard 的单价） |
| S3 Glacier Deep Archive | 180 天 | 元数据 40 KB（32 KB 按该类别的单价，8 KB 按 S3 Standard 的单价） |

估算的式子：每月费用 ≒ 数量 × 每个文件的状态转换 × 状态转换的单价 + Lambda 和 Fargate 的执行时间 × 单价 + 数量 ×（`CopyObject`、`HeadObject`、`DeleteObject` 等请求的单价）+ 保管（数据 + 数量 × 追加部分）× 类别的单价 + 恢复时的取出费用。单价请在 [Amazon S3 的定价](https://aws.amazon.com/s3/pricing/)和 [AWS Step Functions 的定价](https://aws.amazon.com/step-functions/pricing/)中，确认区域和日期后填入。这里不写单价。

### 费用的监控与固定费用

- 一次执行的上限是 `maxFiles`（默认 1,000，最大 100,000）。试用的执行设为 5〜20
- 创建堆栈后，会留下下面的固定费用。KMS 密钥 2 个（通知用和任务令牌用），`ApprovalSigning=true`（默认）时，签名密钥是第 3 个。每个每月 1 美元（[AWS KMS 的定价](https://aws.amazon.com/kms/pricing/)，2026-12-08 确认）。CloudWatch 的告警有 12 个（导入的告警 3 个，只在部署了导入时），单价请在 [Amazon CloudWatch 的定价](https://aws.amazon.com/cloudwatch/pricing/)中，确认区域和日期。使用 Fargate 或 VPC 内的 Lambda 函数时，还需要 NAT 网关（按时间和处理的 GB 计费）。这个值没有测量
- 在 Cost Explorer 中，无法获取每次执行的费用。因为 S3、Lambda 和 Step Functions 没有资源单位的数据。运行多个堆栈时，按堆栈附加标签，并启用成本分配标签。启用之后，反映需要时间。预算（AWS Budgets）和成本异常检测，由使用者设置。本堆栈不会创建
- 恢复等待的状态转换，每隔 `RestorePollMinutes` 增加。1 次确认有 4 个状态（`WaitRestore`、`HeadRestore`、`CheckRestore`、`RestoreStateChoice`），每个状态算 1 次转换（根据状态机的定义计算的值，不是账单的测量）。每个文件的等待转换，是 4 × 向上取整（还原的耗时 ÷ `RestorePollMinutes`）。S3 Glacier Deep Archive 的 `Standard`（实测第一个文件约 8 小时 21 分钟），按默认的 30 分钟间隔等待，约 17 次确认，约 67 次转换，5 分钟间隔则约 101 次，约 401 次转换。对于等待数小时以上的 `tier`，请调大 `RestorePollMinutes`
- 通过 Access Point 的读取和复制请求，也会产生 S3 请求的费用。FSx for ONTAP 的 S3 Access Points 的计费条件，请在 [FSx for ONTAP 的定价页面](https://aws.amazon.com/fsx/netapp-ontap/pricing/)中确认。1,000 个文件的执行的数量，在“使用量”中
- 恢复时，会产生 S3 Glacier 的取出费用、还原请求的费用、临时副本的保管（`days` 天）和等待的状态转换。各类别和 `tier` 的单价，请在 [Amazon S3 的定价](https://aws.amazon.com/s3/pricing/)中确认
- dry run 的副本，也是归档用类别的保管费用和最短保管期限的对象（[dry run 之后的清理](#dry-run-之后的清理)）。`EnableArchiveVersioning=true` 时，覆盖和删除产生的版本会持续保留（本模板中没有让旧版本过期的规则）

## Governance Note

> 本模式提供技术架构的指导。不是法律、合规或监管方面的建议。请组织咨询合格的专家。
- 核对的结果和批准，是供人做最终判断的辅助信号。没有使用 AI
- 需要满足保留期限和不可变性时，本模式不支持。因为没有使用 Object Lock 等，所以有权限就可以删除
- 输出的分类：台账和清单中包含文件的路径、大小、哈希和属性。路径中可能包含个人姓名、患者或项目的标识符，因此输出的 `data_classification` 默认为 `RESTRICTED`（`shared/data_classification.py` 的“受限访问”）。原始数据的分类更严格时，请用参数 `DataClassification` 与之保持一致。决定分类的是使用者。文件的内容会进入归档用存储桶，所以请按与原始数据相同的分类处理
- Human Review：删除全部要通过人的批准。没有基于置信度的自动批准。导入不删除任何内容，`requireApproval` 的默认值是 `true`，但可以用 `"requireApproval": false` 在不批准的情况下执行。默认情况下，启动的主体与批准的主体相同时不会删除。这个比较是对申报的值的比较，不是对主体的证明。事后的管控依靠 CloudTrail 的 `userIdentity`
- IAM：持有 Access Point 的 `s3:DeleteObject` 的，只有 `delete` 函数的角色，持有对 Access Point 的 `s3:PutObject` 的，只有恢复的状态机和恢复用 Fargate 的任务角色。归档用的 Fargate 任务只负责复制，既没有删除原文件的权限，也没有覆盖的权限。没有把删除台账条目的权限授予任何人。部署了导入时，持有对 Access Point 的 `s3:PutObject` 的主体中，会增加导入状态机的角色。导入不会删除任何内容。本堆栈的任何函数，都没有删除归档用存储桶中对象的权限。但是，同一账户中被允许 `s3:DeleteObject` 的其他主体，可以删除副本。删除之前，`delete` 函数会重新读取副本，如果不存在或与台账不同，就不会删除卷上的文件（`NOT_VERIFIED`）。可以删除存储桶中对象的主体，请由使用者通过 IAM 策略、服务控制策略和存储桶策略来限定。版本控制（`EnableArchiveVersioning`）使覆盖和删除可以被撤销，但它不是 Object Lock，有权限时版本也可以删除。
- 审计：批准和删除记录在台账（`approvedBy`、`approvedAt`、`requestedBy`、`deletedBy`、`deletedAt`）、`manifests/<runId>-approval.json`、Step Functions 的执行历史和日志中。CloudTrail 中留下删除记录，只限于在跟踪中启用了 S3 数据事件的情况。在确认批准与恢复路径的检查（2026-11-28）中，在把 `resources.type` 选为 `AWS::S3::AccessPoint` 的跟踪中留下了 11 条 `DeleteObject`，全部来自 `delete` 函数的角色
- 副本的数量：如果不设置第 2 份副本，删除之后归档用存储桶中的对象就是唯一的副本。批准的通知会写明这一点
- 收到删除请求（个人数据的删除请求等）时，这是文件信息留存的位置。本模式不会自动删除这些内容。删除哪些、什么时候删除，由使用者的组织决定。本文档不是法务的判断

  | 位置 | 留存的信息 | 留存的期间 |
  |---|---|---|
  | 归档用存储桶（`EnableArchiveVersioning=true` 时，还有旧版本） | 文件的内容 | 直到有权限的主体删除为止 |
  | 第 2 份副本的存储桶 | 文件的内容 | 直到有权限的主体删除为止 |
  | 台账（DynamoDB） | 路径、大小、校验和、uid、gid、mode、mtime、atime、批准的记录 | 条目没有期限（TTL），删除堆栈之后也会保留 |
  | `manifests/` | 包含路径的清单、批准的记录、结果 | 直到有权限的主体删除为止 |
  | 卷的快照、SnapMirror 的目标、卷的备份 | 已删除文件的内容 | 取决于各自的保留设置 |
  | CloudTrail 的数据事件 | 键名 | 取决于跟踪的设置 |
  | Step Functions 的执行历史 | 可能包含文件的键 | 执行关闭后 90 天 |
  | 函数的日志 | 可能包含文件的键（`delete` 函数的日志输出 SHA-256 的前 12 位代替键） | `LogRetentionInDays`（默认 90 天）。随堆栈的删除而消失 |
  | 告警的历史 | 告警名称和状态 | 30 天 |

- 台账、`manifests/`、dry run 的副本和日志的保留期限，要先与管理记录的人决定。在决定之前，不要删除台账和 `manifests/`
- 废弃已归档的对象时（通过 S3 的生命周期等删除时），不会经过本模式的批准流程。废弃的批准，要另行取得。通过 S3 的生命周期删除存储桶中的对象后，台账仍保持 `DELETED`，并继续保留存在副本的记录。之后启动恢复时的行为，没有测量

## 限制与未确认事项

- 从 Access Point 直接复制到其他区域的存储桶，是 `AccessDenied`（1 个 Access Point，1 次）。第 2 份副本只以同一区域的存储桶为对象
- 这是在 UNIX 样式的卷上的确认。在不改变大小和 mtime 的内容变更，用 ETag 和大小的确认检测不出来（“测量记录”的“在实际环境的运行中确认的行为”）。`chown` 和 `chmod` 既没有改变 ETag，也没有改变 `LastModified`（64 KiB 的文件，30 秒后也相同，2026-12-06 UTC，1 次）。因此，所有者和模式的变更，也无法用 ETag 和大小的确认检测出来
- 属性的获取使用的是目录的清单。为了 1 个文件要读取整个父目录，所以对大目录会变慢
- 归档用存储桶的版本控制不是 Object Lock。版本会保留，但有权限时版本也可以删除
- 默认不选择超过 50 GiB 的文件。用 `allowOversize: true` 包含时，恢复会请求 S3 Glacier 的还原，但不会复制到 Access Point，台账变为 `RESTORED_IN_BUCKET`。要从存储桶的键直接下载
- `requestedBy` 和 `approver` 是申报的值。以主体为单位的分离，请用 IAM 和 CloudTrail 确认
- 导入在 1 个堆栈中只以 1 个源存储桶为对象（`IngestSourceBucketName`）。一次执行最多 1,000 个，清单的 `HeadObject` 由 1 个 Lambda 完成。没有继续中断的执行的机制，再次导入相同内容时要使用新的 `runId`。已复制的键会变为 `EXISTS`
- 导入中没有测量的内容。理由的分类：技术上困难，或者不在这次确认的范围内。如下所示。Fargate（超过 5 GiB）的任务角色是否也需要 `kms:Decrypt`（SSE-KMS 的源存储桶。理由：范围外）。S3 Glacier Deep Archive 的 `Standard` 和 `Bulk`、`MapConcurrency=1` 的 5 个文件的串行等待、以及来自 SSE-KMS 源存储桶的导入，已于 2026-12-10 测量（“追加确认的结果”）。S3 Glacier Flexible Retrieval 的 `Bulk` 的还原之后的复制，没有测量（理由：时间）。2026-12-07 的确认中没有测量的下面 4 项，已在 2026-12-08 测量（“变更后版本的实际环境确认”）。复制的内容与源不同时的 `INGEST_MISMATCH`（并行运行改写复制目标 Access Point 的键的处理来重现）、1,000 个文件的执行和 `MapConcurrency` 的更改、对导入批准记录执行 `tools/verify_approval_chain.py` 的验证、`ApprovalSigning=false` 时的导入
- LDAP 的 UNIX 用户、OIDC、UNIX 样式的审计中没有测量的内容。理由的分类，是时间、范围外、技术上困难中的某一个。带绑定的 LDAP，以及 LDAP 响应的延迟（理由：时间。测量用的是匿名访问和 1 台服务器）。向 `MISCONFIGURED` 的转变（32 分 25 秒和 6 小时的停止中没有出现。比 6 小时更长的停止，理由：时间）。保留旧 uid 的层的名称，以及执行 `vserver nfs credentials flush`（理由：时间。REST 调用返回了 `404`）。LDAP 用户的 Access Point 上的 ONTAP 审计（理由：时间）。S3 Access Grants 以 FSx for ONTAP 的 Access Point 为对象时的其他指定形式（理由：2 种形式被拒绝，因此没有再尝试）。LDAPS、STARTTLS、把 AD 的用户用作 `UnixUser`、OIDC 的组过滤和令牌过期之后的行为、以及 SAML，已于 2026-12-10 测量（“追加确认的结果”）。
- 在不覆盖的确认与写入之间，仍留有空窗。因为 FSx for ONTAP 的 S3 Access Points 不支持条件写入（FSx for ONTAP User Guide 的“Access point compatibility”的 Limitations，2026-12-08 确认），所以在确认之后、写入完成之前，如果创建了同名的文件，就会被覆盖。空窗在阈值（默认 5 GiB）以下的文件中，是从确认到 `CopyObject` 完成为止。对于超过的文件，是从 Fargate 任务的确认到分段复制完成为止。空窗的长度没有测量。在恢复之前先创建卷的快照，就可以从快照恢复被覆盖之前的内容
- 删除之前的确认的空窗：Access Point 的 `DeleteObject` 不支持条件删除，所以在用 `HeadObject` 确认之后到删除之前被改写，也检测不出来。这个空窗相当于 1 次 API 调用的往返
- 恢复和导入不会恢复 NTFS 的 ACL 和所有者（“属性的重新设置”）。导入的文件的 ACL，由继承自存放位置的父目录来决定（[对导入的文件应用权限与审计](#对导入的文件应用权限与审计)）
- 请不要把表格式数据的目录指定为导入的对象（没有排除模式）。不能持续同步（“导入的使用区分”）

## 测量记录

本模式的运行，通过单元测试和 AWS 上的实际环境确认进行了验证。实际环境的确认，从 2026-11-24 到 2026-12-10（UTC），在 ap-northeast-1 的 FSx for ONTAP（ONTAP 9.19.1P4D1。只有 2026-12-08 的确认没有记录版本。2026-12-09 的确认为 9.19.1P4D3）上进行。2026-12-09 的确认每个项目 3 次以上（写明次数的除外），其他各项目均为 1 次。除非特别注明，文件系统是第 1 代 `SINGLE_AZ_1`（128 MBps）。第 2 代的 `MULTI_AZ_2`（384 MBps）只使用了 1 次。加入 AD 的 SVM 也只有 1 次。作为对照，创建在与未加入 AD 的 SVM 相同的文件系统（第 1 代）上（“在实际环境的运行中确认的行为”的 Active Directory 一项）。2026-12-09 的权限与审计的确认中，工作组的 CIFS 服务器的 SVM 和加入 AD 的 SVM，创建在不同的文件系统上（均为第 1 代 `SINGLE_AZ_1`）。LDAP、OIDC、UNIX 的审计、还原等待的确认，创建在另一个文件系统上（第 1 代 `SINGLE_AZ_1`，1,024 GiB，128 MBps）。结论是：(1) 复制、核对、批准、删除、恢复、导入的流程走通了；(2) 没有批准的删除、副本核对的不一致、等待批准期间的改写，都没有删除文件；(3) 没有测量的范围，写在“没有确认的内容”和“限制与未确认事项”中。需要数值依据时，请展开下面的折叠部分。

<details>
<summary>确认的清单、各步骤的结果、使用量、在实际环境中确认的行为、签名、导入、权限与审计、LDAP 与 OIDC 的确认结果（约 440 行）</summary>

### 确认的清单

在各项目的标题之下，写明环境和条件，以及确认的内容。除非另有说明，环境与开头的项目（对作为前提的 AWS 行为的确认）相同。

#### 对作为前提的 AWS 行为的确认（2026-11-24、2026-11-26）

条件：本模式所依赖的 AWS 行为，在实际环境中各确认了 1 次（记录在概述中列出的比较资料里，2026-11-24 和 2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式的卷，Access Point 的用户为 UNIX root）

- 给 `CopyObject` 附加 `ChecksumAlgorithm=SHA256` 后，存储桶的 `ChecksumSHA256` 为 `FULL_OBJECT`，与文件的 SHA-256 一致（最大 8 MiB）。
- 5.5 GiB 的分段上传中，SHA-256 变为 `COMPOSITE`，CRC64NVME 为 `FULL_OBJECT` 且一致。
- 使用旧 ETag 的 `--copy-source-if-match` 返回 `PreconditionFailed`。
- Access Point 的 `DeleteObject` 不支持 `If-Match`。
- 在 Step Functions 的 SDK 集成中，可以把 Access Point 的别名传给 `Bucket`

#### 单元测试与结构测试

条件：在本仓库中确认

- 使用 moto 的单元测试，以及状态机和 IAM 的结构测试。
- 没有连接 AWS。
- [部署与运维的前提条件](#部署与运维的前提条件)中的权限和设置，由测试进行检查

#### 包含 5.5 GiB 的 7 个文件的运行（2026-11-26）

条件：在包含 5.5 GiB 的 7 个文件的运行中各确认 1 次（2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式的卷，Access Point 的用户为 UNIX root，`selection=ATIME`，`GLACIER`，7 个文件）

- 通过 ONTAP REST API，可以按 `accessed_time` 选择，并获取 uid、gid、mode、mtime、atime。根是卷的根，路径开头不加斜杠。`unix_permissions` 以整数 `640` 返回
- Distributed Map 的 `ItemReader` 和 `ResultWriter` 正常运行
- Fargate 进行了 5.5 GiB 的分段复制（带 `CopySourceIfMatch`），CRC64NVME 与台账一致
- Lambda 用 69.8 秒计算了 5.3 GB（约 4.94 GiB）的哈希（内存 2048 MB，使用 152 MB）
- 创建了第 2 份副本，并通过了核对
- 批准之后，已批准的 6 个文件变为 `DELETED`
- 等待批准期间在 NFS 上改写的文件变为 `CHANGED`，没有被删除
- 拒绝批准后，什么都没有被删除
- `Expedited` 的恢复（包含 5.5 GiB）通过了，恢复的 6 个文件的 SHA-256 一致。7 个文件中剩下的 1 个，已被改写，既没有被删除也没有被恢复
- 用 `reapply.sh` 把 uid、gid、mode、mtime 恢复为原来的值

#### 确认排除与批准的运行（2026-11-26）

条件：在确认排除与批准的运行中各确认 1 次（2026-11-26，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式的卷，Access Point 的用户为 UNIX root，`GLACIER`，有第 2 份副本。dry run 使用 `selection=ATIME`，正式运行使用 `selection=MTIME` 和 ONTAP REST 的属性获取。64 B 至 1 MiB 的文件，以及 51 GiB 的稀疏文件）

这次运行确认了在包含 5.5 GiB 的 7 个文件的运行中没有确认的项目。

- 在 `maxFiles=50` 的选择中，64 B 的 3 个文件和 131,071 B 的 1 个文件因最小大小被排除，131,073 B 的文件被保留
- `*.vmdk` 文件，以及作为保全而指定的前缀的文件，被排除在选择之外
- 51 GiB 的稀疏文件被记录到台账中，状态为 `SKIPPED_TOO_LARGE`，没有被复制
- 已使用的 `runId`，以及没有 `requestedBy` 的正式运行的输入，因输入错误而停止
- 用与启动者相同的 ARN 批准，结果为 `APPROVAL_REFUSED`，没有删除任何内容
- 在没有批准的情况下直接调用 `delete` 函数，返回 `NOT_APPROVED`，没有删除
- 由不同的主体批准时，删除了 3 个文件，等待批准期间被改写的 1 个文件以 `CHANGED` 保留
- 恢复之后的核对中，3 个文件变为 `RESTORE_VERIFIED`
- 告警可以发布到用 KMS 加密的主题

#### 删除函数的直接调用的确认（2026-11-26）

条件：在确认直接调用的检查中各确认 1 次（2026-11-26，同一账户的同一个 Access Point，`selection=MTIME`，`GLACIER`，没有 Fargate，8 个 256 KiB 的文件，`MapConcurrency=1`）

- 批准之后立即停止执行，留下了 `APPROVED` 的条目。
- 对这些条目直接调用 `delete` 函数，使用其他执行的 `claim` 时为 `NOT_APPROVED`（`approval not current`），把已停止执行自身的 ARN 作为 `claim` 时也是 `NOT_APPROVED`（`claiming execution is not running`），两种情况都没有删除。
- `reconcile` 把残留的条目恢复为 `VERIFIED`。
- 在运行中的执行里正常删除，所有已批准的条目都变为 `DELETED`。
- 批准之后和拒绝之后，任务令牌的参数都已被删除。
- 令牌使用堆栈的 KMS 密钥加密

#### 批准与恢复路径的确认（2026-11-28）

条件：在确认批准与恢复路径的检查中各确认 1 次（2026-11-28，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式的卷，Access Point 的用户为 UNIX root，`GLACIER`，有第 2 份副本，有 Fargate，`ApprovalTimeoutHours=1`，`ApprovalValidityHours=1`，`ApprovalAlarmHours=1`）

- 使用仅用于批准的临时 IAM 角色批准后，3 个文件（包含 5.5 GiB）变为 `DELETED`。
- 与启动者相同主体的批准为 `APPROVAL_REFUSED`。
- 在 CloudTrail 中，`SendTaskSuccess`（管理事件）的 `userIdentity`，在被受理的批准中是批准用的角色，在被拒绝的批准中是启动者。
- 全部 11 条 `DeleteObject`（`resources.type` 为 `AWS::S3::AccessPoint` 的数据事件跟踪）均来自 `delete` 函数的角色，`resources` 中包含 `AWS::FSx::Volume`、`AWS::S3::AccessPoint` 和 `AWS::S3::Object`。
- 恢复 5.5 GiB 的文件时，复制和恢复之后的核对在 Fargate 任务中运行，结果为 `RESTORE_VERIFIED`（SHA-256 与事先在 NFS 上记录的值一致）。
- 用运行中的执行的 `claim` 重试删除，已经不存在的文件变为 `DELETED`（`already gone on retry`）。
- 用 `"resume": true` 启动以 `COMPLETED_WITH_ERRORS` 结束的执行后，`reconcile` 把已不存在的 1 个条目设为 `DELETED`，仍然存在的 1 个条目设为 `VERIFIED`，该条目在批准之后被删除。
- 批准超过 1 小时的 `APPROVED` 条目，即使使用运行中的执行的 `claim`，也是 `NOT_APPROVED`（`approval not current`），把批准时间设为刚刚之前的对照则为 `DELETED`。
- 批准等待持续约 69 分钟后，`ApprovalPendingAlarm` 变为 `ALARM`，通知已送达。
- 在已删除的路径上通过 NFS 放置另一个文件后再恢复，结果为 `EXISTS`，NFS 文件的 SHA-256 没有变化。
- 把归档用存储桶中的副本替换为内容不同的版本后再恢复，结果为 `RESTORE_MISMATCH`，`RestoreMismatchAlarm` 变为 `ALARM`。
- 把原来的版本重新设为最新版本后，用 `"retryMismatched": true` 恢复，结果为 `RESTORE_VERIFIED`。
- 用 `touch -d` 把 atime 设为 2020 年之后，12 秒后和约 5 分钟后的 `selection=ATIME` dry run，都选中了 2 个文件

#### 批准签名的确认（2026-11-29）

条件：在确认批准签名的检查中各确认 1 次（2026-11-29，ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式的卷，Access Point 的用户为 UNIX root，`selection=MTIME`，`GLACIER`，没有第 2 份副本，没有 Fargate，256 KiB 的文件，`ApprovalSigning=true`）

- 确认了已签名的批准记录的创建、删除之前的验证、审计工具的运行，以及与 CloudTrail 的核对。结果见“[批准签名的确认结果](#批准签名的确认结果)”

#### 追加的确认（2026-11-29〜2026-11-30 UTC）

条件：在追加的确认中各确认 1 次（2026-11-29〜2026-11-30 UTC，除另有说明外为 ap-northeast-1，第 1 代 `SINGLE_AZ_1`，ONTAP 9.19.1P4D1，UNIX 样式的卷，Access Point 的用户为 UNIX root，`GLACIER`，`ApprovalSigning=true`，`ApprovalTimeoutHours=1`，除另有说明外 `MapConcurrency=1`）

- 确认了等待批准以 `States.Timeout` 结束，以及 `watchdog` 函数会删除残留的任务令牌
- 测量了 `Standard` 和 `Bulk` 的恢复等待时间
- 以 `MapConcurrency` 为 1 和 10，测量了 256 KiB 的 1,000 个文件的执行
- 确认了可以从卷的快照读取已删除的文件，以及删除之后归还的容量
- 在 `touch -a` 约 10 秒之后运行 10 次 `selection=ATIME` 的 dry run，确认是否被选中
- 对已签名的记录和台账链的头部，进行替换、恢复和删除，确认了检测的结果
- 在第 2 代 Multi-AZ、非 root 的 UNIX 用户、使用本地 Windows 用户的 NTFS 样式的卷上，确认了归档、删除和恢复的结果
- 把 51 GiB 的文件从 Access Point 复制到存储桶
- 结果见下面各节和“[批准签名的确认结果](#批准签名的确认结果)”

#### 变更设置的确认（2026-12-06 UTC）

条件：各确认 1 次（2026-12-06 UTC。环境与开头的项目相同，文件系统为 128 MBps，除另有说明外 `ApprovalSigning=true`）

- 在没有给 Access Point 附加策略的状态下，只靠同一账户中堆栈的 IAM 角色，就从批准一直到删除都通过了（256 KiB 的 2 个文件，`DEEP_ARCHIVE`）
- 以 `Standard`、`MapConcurrency` 4 恢复了存放在 S3 Glacier Deep Archive 的 256 KiB 的 2 个文件。两者均为 `RESTORE_VERIFIED`（经 NFS 读取的 SHA-256 与台账一致），所有者 0:1，模式 644，结果 `COMPLETED`
- 对 2 GiB 的 4 个文件做 dry run（`GLACIER`），分别用 `MapConcurrency` 4 和 1，并测量了对同一个卷的 NFSv3 探针的延迟
- 确认了可以从 SnapMirror 的目标端（同一 SVM 内，`MirrorAllSnapshots`）恢复，以及已删除的文件在目标端保留多久
- 在加入 Active Directory 的 SVM（AWS Managed Microsoft AD，NTFS 样式的卷）上，确认了从归档到恢复可以走通，以及域控制器不可达时的错误
- 用 `allowOversize: true`，对 51 GiB 的文件的选择、哈希计算、复制和批准之后的删除都通过了
- 用 Cost Explorer 读取了 2026-11-30 UTC 两次 1,000 个文件的运行的账单
- 结果见下面各节

#### 导入处理的确认（2026-12-07 UTC）

条件：各确认 1 次（2026-12-07 UTC。环境与开头的项目相同，文件系统为 128 MBps，为这次确认新建的 UNIX 样式的卷，`ApprovalSigning=true`，`RestorePollMinutes=1`）

- 无需批准和需要批准两种方式，导入了 S3 Standard 的 64 B 与 1 MiB 的对象
- 批准被拒绝、由启动者本人批准、批准超时，在任何一种情况下都没有复制任何内容
- 以 `Expedited` 导入了 S3 Glacier Flexible Retrieval 的 256 KiB 对象
- Access Point 上已有相同键时，结果为 `EXISTS`，没有被覆盖
- 导入了带有 POSIX 元数据的对象，并在 NFS 上执行了 `reapply.sh`
- 导入了以分段 SHA-256（不能用作整体值）存放的 10 MiB
- 导入了超过 50 GiB（约 50.8 GiB）的对象，以及经 Fargate 处理的超过 5 GiB（约 5.08 GiB）的对象
- 结果见“[导入的确认结果](#导入的确认结果)”

#### 变更后版本的实际环境确认（2026-12-08 UTC）

条件：各确认 1 次（2026-12-08 UTC，ap-northeast-1，第 1 代 `SINGLE_AZ_1`（128 MBps），UNIX 样式的卷，Access Point 的用户为 UNIX root。这次确认没有记录 ONTAP 的版本。启动者的角色和批准者的角色分开，在不同的会话中承担角色使用，`RequireSeparateApprover=true`，`ApprovalSigning=true`，`ApprovalValidityHours=24`。部署的版本，是修复后述缺陷之前的代码）

- 在归档方向确认了从批准到删除的完整运行、`NOT_VERIFIED`、`MANIFEST_CHANGED` 和带签名的 `resume`
- 在恢复方向确认了 `EXISTS` 和 `FAILED`，以及对 `RestorePollMinutes=1` 的拒绝
- 在导入方向确认了导入的签名失败、无签名、批准过期（通过改写批准时刻来重现）、1,000 个文件和 `INGEST_MISMATCH`
- 对整条链以及并行的批准运行了审计工具
- 确认了 ATIME 的更新及其在 ONTAP 文件列表中出现之前的延迟、`chown` 和 `chmod` 之后的 ETag、启用版本控制的存储桶中旧版本的类别
- 在导入中，用 `MapConcurrency` 1 和 4，测量了 S3 Glacier Flexible Retrieval 的 `Standard` 还原完成之前的时间。各 5 个文件，`ApprovalValidityHours=24`。两次执行都在验证中途切换过 `ApprovalSigning`，所以还原之后的复制，全部文件都被签名确认拒绝
- 结果见“[变更后版本的确认结果](#变更后版本的确认结果)”

#### 对导入的文件的权限与审计的确认（2026-12-09 UTC）

条件：ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），NTFS 样式的卷，Access Point 的用户为 WINDOWS。工作组的 CIFS 服务器的 SVM 和加入 AD 的 SVM，是不同的文件系统。Windows 客户端为 Windows Server 2022（t3.large）。每个项目 3 次以上（写了次数的除外）

- 用 Windows 和 ONTAP REST，读取了通过 `CopyObject`（对照为 `PutObject`）导入的文件的所有者和 ACL
- 事先在父目录上设置 ACL 后进行导入，读取了新文件和目录的 ACL。也导入了没有把 Access Point 的用户放入父目录 ACL 的对照
- 在同一次执行中，确认了被允许的用户和未被允许的用户能否通过 SMB 打开同一个文件
- 启用 ONTAP 的审计，在设置了 SACL 的父目录和没有设置的父目录（对照）之下，读取了 S3 路径和 SMB 路径的记录
- 从投递目标的 S3 读取了 CloudTrail 的数据事件
- 导入了带有 POSIX 元数据的对象
- 在工作组中，用 5 个文件把导入的状态机完整执行了 1 次。在加入 AD 的环境中，制造了 1 次域控制器的不可达
- 结果在“[权限与审计的确认结果](#权限与审计的确认结果)”中

### 环境与各步骤的结果

环境为 ap-northeast-1、FSx for ONTAP 第 1 代 `SINGLE_AZ_1`、ONTAP 9.19.1P4D1、UNIX 安全样式的卷，Access Point 的文件系统用户为 UNIX root。运行日期为 2026-11-26（时间为日本标准时间），每个步骤只运行了 1 次。配置为 `selection=ATIME`、`GLACIER`、有第 2 份副本，Fargate 为 arm64 的 2 vCPU 和 8 GiB。数据为 6 个小文件（3 个 64 B、3 个 8 MiB，所有者 1234:5678，模式 640，mtime 和 atime 为 2020-01-02）和 1 个 5,905,580,032 B 的文件。

| 步骤 | 结果 | 耗时 |
|---|---|---|
| 1. 部署 | 成功 | |
| 2. dry run（`dryRun=true`） | 成功。7 个文件全部 `VERIFIED`（SHA-256 一致 6 个，CRC64NVME 一致 1 个），第 2 份副本也是 `VERIFIED`。删除 0 字节，NFS 上 7 个文件全部保留 | 244 秒（含等待批准约 70 秒） |
| 3. 等待批准期间的改写 | 在 NFS 上把 1 个文件以相同大小覆盖写入 4 KiB（mtime 更新）。批准后变为 `CHANGED`（ETag 或大小不一致），没有被删除 | |
| 4. 正式运行（`dryRun=false`）与批准 | 6 个文件为 `DELETED`，1 个为 `CHANGED`。`bytesDeleted` 为 5,922,357,440。NFS 上 6 个文件消失，只剩被改写的 1 个 | 310 秒（到发出批准请求 172 秒，从批准到完成约 6 秒） |
| 5. 恢复（`tier=Expedited`，`days=1`） | 6 个文件为 `RESTORED`（含 5.5 GiB）。6 个文件的 SHA-256 都与步骤 1 之前在 NFS 上记录的值一致。`CHANGED` 的 1 个文件不在对象内 | 287 秒（5 个小文件约 2.5 分钟，5.5 GiB 的 Fargate 复制用时 2 分 38 秒） |
| 6. 拒绝批准（`send-task-failure`） | 执行以 `REJECTED_OR_TIMED_OUT` 结束，3 个文件仍为 `VERIFIED`。`deletedBy` 为空，NFS 上 3 个文件都保留 | 16 秒 |
| 追加：在 Lambda 中对 5.3 GB（约 4.94 GiB）计算哈希 | `VERIFIED`（SHA-256 与 NFS 的值一致），第 2 份副本也是 `VERIFIED` | `record` 函数 69.8 秒（配置内存 2048 MB，使用 152 MB） |
| 追加：重复提交还原请求 | 第 2 次返回 HTTP 409 `RestoreAlreadyInProgress`。Step Functions 的 SDK 集成以 `S3.S3Exception` 返回 | |

撤除时删除了全部资源，并通过回读进行了确认。

### 使用量（1 次执行。不是账单金额）

| 执行 | 文件数 | 耗时 | 状态转换（父 + 子 Map 执行） | Fargate 任务 |
|---|---|---|---|---|
| dry run | 7 | 244 秒 | 12 + 107 = 119 | 2 次（哈希与复制 96 秒，第 2 份副本 35 秒） |
| 正式运行 | 7 | 310 秒 | 13 + 114 = 127 | 2 次（94 秒，35 秒） |
| 恢复 | 6 | 287 秒 | 4 + 103 = 107 | 1 次（156 秒） |
| 拒绝 | 3 | 16 秒 | 10 + 45 = 55 | 0 次 |

- Lambda 执行时间合计（CloudWatch。含失败的调用，不含 4.94 GiB 的运行）：`select` 13 次 5.9 秒，`ontap_rest` 11 次 13.4 秒（失败 2 次），`record` 17 次 11.7 秒，`ledger` 34 次 9.1 秒，`approval` 6 次 4.3 秒，`delete` 7 次 5.6 秒，`summarize` 5 次 5.1 秒，`restore` 26 次 9.2 秒
- Fargate 共 5 个任务，合计约 416 秒（2 vCPU、8 GiB、arm64）。DynamoDB（按需）读取 68.5 RCU、写入 74 WCU（全部运行合计）。本表中恢复的 Fargate 秒数（156 秒）与步骤表中 5.5 GiB 复制的用时（2 分 38 秒）相差 2 秒。各值的取得方式没有记录，因此无法确定哪个正确
- 只在下面 1,000 个文件的 2 次运行中测量了 S3 请求数。其他运行没有测量（没有启用请求指标）
确认排除与批准的运行（2026-11-26，小文件，有第 2 份副本，`MapConcurrency=2`）的状态转换如下。各为 1 次的值，会随文件大小和路径而变化。

| 执行 | 对象的文件 | 耗时 | 状态转换（父 + 子 Map 执行） | 每个文件 |
|---|---|---|---|---|
| dry run | 4 | 66 秒（含等待批准约 20 秒） | 12 + 60 = 72 | 18 |
| 正式运行（删除 3 个，1 个为 `CHANGED`） | 4 | 45 秒（含等待批准） | 14 + 64 = 78 | 19.5 |
| 恢复（Expedited，带核对，1 个为 `EXISTS`） | 4 | 192 秒 | 4 + 52 = 56 | 14 |

256 KiB 的 1,000 个文件，包含批准的正式运行（2026-11-29〜2026-11-30 UTC，`selection=MTIME`，`GLACIER`）。每种设置各 1 次。

| `MapConcurrency` | 从开始到批准请求 | 整体耗时 |
|---|---|---|
| 1 | 36 分 | 69 分 10 秒 |
| 10 | 3 分 37 秒 | 7 分 7 秒 |

每次执行，Lambda 的调用次数是 `record`、`ledger`、`delete` 各 1,000 次。Access Point 的 CloudTrail 数据事件为：`GetObject` 2,000，`HeadObject` 3,000（`MapConcurrency` 10 的执行为 2,997。统计时有尚未送达的日志文件），`DeleteObject` 1,000，`CopyObject` 1,000（作为复制源），`ListObjects` 2。归档用存储桶的请求指标为：PUT 约 1,012，HEAD 1,010〜1,142，GET 1,007。账单金额见“费用估算”。`MapConcurrency` 10 的测量使用的是 256 KiB 的文件。用较高并行度读取大文件的结果，见“Performance Considerations”。

### 在实际环境的运行中确认的行为

这是本模式的设计所依据的行为。
- 在 `selection=ATIME` 时，本模式自身的读取会更新 `accessed_time`（dry run 之后在 NFS 上读取的 atime，变成了执行时刻。2026-11-26，1 次）。用 `dryRun=true` 运行一次后，哈希计算的读取会使文件的 atime 变成执行时刻，用相同的输入运行 `dryRun=false`，可能不会被选中。结果为 0 个而结束的是 2026-11-26 的 2 次（dry run 之后立即用相同输入运行的正式运行，以及用 `touch -d` 恢复 atime 约 10 秒后的运行）。在另一次 7 个文件的运行中，dry run 之后没有恢复 atime 的记录，紧接着的正式运行选中了 7 个文件。原因没有查明。在 dry run 之后立即用相同的候选运行正式运行时，请使用 `selection=MTIME`（`LastModified` 不会因读取而改变）。在 `touch -a` 约 10 秒之后运行 `selection=ATIME` 的 dry run 的确认，10 次中有 10 次选中了 2 个文件（结果为 0 个的 2 次，两次都没有重现）。dry run 的复制也会读取文件，所以 atime 会变成读取的时刻。2026-12-08 的测量中，3 次中有 3 次重现了 dry run 之后的重新选择为 0 个的条件（“处理流程”的 `selection=ATIME` 的说明）。上面 2026-11-26 的 0 个中，dry run 之后立即的正式运行是相同的条件，但在 7 个文件的运行中，相同条件的正式运行选中了 7 个，这个差异没有得到解释
- 关于 ETag，官方的记述和本环境的测量如下。官方页面（[Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)，2026-11-26 查阅）写明 "The ETag reflects changes only to the contents of an object, not its metadata"。在本环境的 1 次测量中，大小相同、mtime 相同而内容不同的 3 个文件，返回了相同的 ETag。因此，本模式把大小和 mtime 都不变的内容变更，视为无法通过删除之前的 ETag 和大小的确认发现的情况。等待批准期间，大小相同而 mtime 更新的改写被检测到了（包含 5.5 GiB 的 7 个文件的运行的步骤 3，确认排除与批准的运行的正式运行）
- 通过 Access Point 删除最后一个文件后，变空的父目录也会消失（在确认排除与批准的运行中确认）。恢复的 `CopyObject` 会重新创建父目录
- 恢复的文件，所有者为 0:1，模式为 644，修改时间为恢复的时刻。在通过 NFS 挂载了该卷的主机上，以 root 身份执行生成的 `reapply.sh`，就恢复为原来的 uid、gid、mode、mtime（1234:5678、640、2020-01-02 03:04:05），内容的 SHA-256 没有变化
- 恢复的状态机，对以 `CHANGED` 保留的文件，只要归档用存储桶中有副本，也会选为对象。Access Point 中已有相同键时，以 `EXISTS` 保留，不覆盖（在确认排除与批准的运行的恢复中确认了 1 个）
- 恢复的 5.5 GiB 文件，`Expedited` 的请求被受理，完成也在约 4 分钟以内
- 没有被批准的执行，在 `ApprovalTimeoutHours=1` 时，等待批准在 1 小时 0 分 11 秒之后以 `States.Timeout` 结束，进入拒绝的 `summarize`，以 `SUCCEEDED` 结束。条目保持 `VERIFIED`，文件保留在卷上，任务令牌的参数由 `summarize` 删除
- 在等待批准期间停止的执行，留下了任务令牌。`watchdog` 函数在保存后 2 小时 14 分钟（批准超时的 1 小时加上 1 小时，调度为每 15 分钟）后把它删除了。通过 CloudTrail 的 `DeleteParameter` 事件（由 `watchdog` 函数的角色执行）确认
- 删除之前先创建卷的快照，已删除的文件，在 NFS 上可以通过 `.snapshot/<name>/<path>` 读取，在 Access Point 上可以通过键 `.snapshot/<name>/<path>` 读取。在 NFS 上用 `cp -p` 恢复，所有者、模式和 mtime 得以保留。通过 Access Point 用 `.snapshot/...` 的键执行 `CopyObject` 恢复，所有者是 Access Point 的用户（0:1、644），mtime 是复制的时刻。SHA-256 两者都一致。
- 如果没有在写入文件之后创建的快照，删除 1 GiB 的文件后，容量在 10 秒之内恢复。有这个快照时，快照的使用量为 1,253 MiB，超过了快照预留的 1,024 MiB，约 229 MiB 占用了卷的使用量。这与残留了约 240 MiB 的使用量相符
- Access Point 的文件系统用户是非 root 的 UNIX 用户（`pcuser`、uid 65534）时，该用户所拥有的目录中的文件被删除了。在 root 所有的 755 目录中，复制成功，但 `DeleteObject` 为 `AccessDenied`，条目停留在 `DELETING`，执行以 `SUCCEEDED` 结束，`summarize` 的结果为 `COMPLETED_WITH_ERRORS`，文件保留了下来
- 在第 2 代 Multi-AZ（`MULTI_AZ_2`，1 个 HA 对，384 MBps，ONTAP 9.19.1P4D1）上，3 个文件的归档、批准、删除和 `Expedited` 的恢复都通过了，变为 `RESTORE_VERIFIED`。在 NTFS 样式的卷（使用未加入 Active Directory 的工作组 CIFS 服务器的本地 Windows 用户的 Access Point）上，3 个文件的归档、删除和 `Expedited` 的恢复都通过了，SHA-256 与原文件一致。
- 用 `aws s3 cp` 把 51 GiB（54,760,833,024 B）的文件，从 Access Point 复制到通用存储桶（8 MiB 的 `UploadPartCopy` 共 6,528 个分段的分段复制）。用了 3 分 9 秒，经过客户端网卡的只有 25 MB，复制的 SHA-256 一致。这不是经过本模式的确认。如果没有 `allowOversize`，本模式会排除超过 50 GiB 的文件
- 即使 Access Point 没有策略（`NoSuchAccessPointPolicy`），在同一账户中，只靠堆栈的 IAM 角色，批准、选择、复制、`HeadObject` 和删除都通过了（256 KiB 的 2 个文件，`DEEP_ARCHIVE`，2026-12-06 UTC，1 次）。因此，`tools/render_access_point_policy.py` 生成的策略，在同一账户之内并不是必需的，而是用于收窄权限的追加限制
- SnapMirror 的目标端（同一 SVM 内，策略 `MirrorAllSnapshots`，DP 卷）。本模式删除 3 个文件之后，在下一次更新之前，这 3 个文件仍保留在目标端。在 NFS 上用 `cp -p` 恢复，所有者、模式和 mtime 得以保留，SHA-256 一致。更新 1 次之后，已删除的文件不在目标端的活动文件系统中。在上一个 SnapMirror 快照中有，在新的快照中没有。观测到的就是这 2 点（1 次）。更新 2 次以上之后的状态，以及在保留策略下的行为，没有测量。要让已删除的文件继续保留在目标端，我们认为需要有保留包含该文件的快照的机制（例如在源端保留的快照）（未确认）
- 在加入 Active Directory 的 SVM（AWS Managed Microsoft AD，`FileSystemAdministratorsGroup` 为 "Domain Admins"，有中间 OU，NTFS 样式的卷，Access Point 的用户是域用户）上，3 个文件的归档、批准、删除和 `Expedited` 的恢复都通过了，变为 `RESTORE_VERIFIED`，SHA-256 一致。撤销目录控制器的安全组的所有入站规则，使其无法到达域控制器后，大约 3〜5 分钟内操作仍能通过，之后对该 Access Point 的 `ListObjectsV2`、`GetObject`、`PutObject` 不会是 `AccessDenied`，而是以 `InvalidBucketState`（"The request is not valid for the current state of the bucket"）失败，`HeadBucket` 则交替返回成功和 `409 Conflict`。同一文件系统中未加入 AD 的 SVM 的 Access Point 持续正常运行（对照）。恢复规则之后，在 5 分钟之内恢复。在 1 个会话中观测到 2 次（ONTAP 9.19.1P4D1）
- 用 `allowOversize: true` 让 51 GiB（54,760,833,024 B）的文件通过了本模式（Fargate arm64，2 vCPU，8 GiB，`GLACIER`）。选择、哈希计算和复制由 Fargate 完成，从开始到批准请求用了 13 分钟。台账的 SHA-256 与在 NFS 上计算的值一致，归档用存储桶的对象长度相同并带有 CRC64NVME，批准之后变为 `DELETED`（1 次）。用 `Standard`（`GLACIER`）恢复这个文件，从请求到恢复完成约 3 小时 5 分钟（1 次）


#### LDAP 的 UNIX 用户、UNIX 卷的审计、还原等待、OIDC 的确认（2026-12-09 UTC）

条件：ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps），UNIX 样式的卷（Access Point 的默认用户是 root）和 NTFS 样式的卷（工作组的 CIFS 服务器）。客户端是 Amazon Linux 2023（t3.large）。LDAP 服务器是 Ubuntu 24.04 的 t3.small，OpenLDAP 2.6.10，明文，匿名。各项目的次数，写在结果的表中

- 确认了以 LDAP 的 UNIX 用户作为 `UnixUser` 的 Access Point 的创建、所有者、模式、LDAP 服务器的停止、`uidNumber` 的更改
- 在 UNIX 样式的卷上设置 NFSv4 的审计 ACE，读取了 S3 和 NFS 的操作的 ONTAP 审计的记录
- 用 `ApprovalValidityHours` 为 1 和 24 的堆栈，各用 5 个文件，确认了等待 S3 Glacier Flexible Retrieval 的 `Standard` 还原的导入
- 向 NTFS 样式的卷导入了 1,000 个
- 用以 Amazon Cognito 为 IdP 的 OIDC 的身份，确认了角色的担任、Access Point 的策略、CloudTrail、文件一侧的记录。尝试了 S3 Access Grants
- 结果在“[LDAP、OIDC、UNIX 的审计、还原等待的确认结果](#ldapoidcunix-的审计还原等待的确认结果)”中

#### 追加的确认（2026-12-09〜2026-12-10 UTC）
条件：ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps）。各项目的次数，在“[追加确认的结果](#追加确认的结果)”和各小节中。加入 AD 的 SVM，创建在相同配置的另一个文件系统上。

- 各用 5 个文件，确认了等待 S3 Glacier Deep Archive 的 `Standard` 和 `Bulk`、以及 S3 Glacier Flexible Retrieval 的 `Standard`（串行，`MapConcurrency=1`）还原的导入
- 在更改角色权限的同时，确认了来自 SSE-KMS 源存储桶的导入
- 确认了 LDAP 的 `uidNumber` 的更改与 ONTAP 的 `unix-user` 缓存、LDAPS 与 STARTTLS、OIDC 的组过滤、令牌过期、SAML 2.0
- 在加入 AD 的 SVM 上，确认了导入的文件的所有者与 ACL、把 AD 的名称用于 UNIX 类型的 Access Point、Kerberos NFS、关闭继承的父目录之下的 1,000 个文件
- 对导入的 10 种情形各重新测量了 3 次（没有批准、批准、拒绝、同一主体的批准、超时、`Expedited`、已有的键、POSIX 元数据、超过 50 GiB、Fargate）

### 没有确认的内容

- 收到 S3 的 HTTP 503 `SlowDown` 时的重试（在实际环境中没有发生）。S3 的服务模型中没有 `SlowDown` 的错误类型，在实际环境中看到的、模型中没有的 2 个错误（409 的还原重复提交和 412 的前提条件不一致），都以 `S3.S3Exception` 返回。因此，S3 SDK 集成的任务，除了 `S3.SlowDownException` 之外，也会重试 `S3.S3Exception`（412 也会重试最多 3 次，之后文件变为 `CHANGED`）。理由的分类：技术上困难（无法有意触发）
- `kms:Verify` 的限流。理由的分类：技术上困难（需要超过 KMS 配额的请求速率）
- 本模式自身对 SMB 的使用。理由的分类：范围外（本模式不使用 SMB）。为确认导入的文件的 ACL，从 Windows 通过 SMB 打开的确认，已于 2026-12-09 进行（“权限与审计的确认结果”）
- SNS 和 Parameter Store 之外的批准路径。理由的分类：范围外（本模式没有实现）
- 把工作组的本地组用于 ACL 的配置、EVTX 格式的审计日志、用 ONTAP 的 CLI（`vserver security file-directory ntfs sacl`）设置 SACL 的方法。理由的分类：范围外（2026-12-09 的 NTFS 的确认限定为本地用户、XML 格式、REST 与 SMB）
- LDAP 用户的 Access Point 上的 ONTAP 审计。理由的分类：时间（UNIX 样式的审计，是在 root 和本地 UNIX 用户的 Access Point 上测量的）
- 通过 NFS 执行 `reapply.sh` 时 NTFS 卷的行为。理由的分类：范围外（写入的路径是 NFS 的 root，对 NTFS 的所有者的影响是另一个问题）
- `RequireSeparateApprover=true` 的导入中的 NTFS 确认、超过 5 GiB 的文件和 Fargate 路径的 NTFS 确认、1 MiB 以上的对象的导入的 NTFS 确认。理由的分类：时间（省略了启动者和批准者的角色的创建。加入 AD 的确认的对象为 21 字节）

- SAML 和 OIDC 的其他项目：IdP 元数据中证书的更新、SAML 的加密、OIDC 中令牌失效（`GlobalSignOut`）之后已担任的会话、区分 IAM 的 OIDC `aud` 的设计。理由的分类：范围外。SAML 的 `SubjectConfirmationData` 的 `NotOnOrAfter`（1 分钟）和 `Conditions`（5 分钟）哪一个有效。理由的分类：时间
- LDAP 的 TLS：证书过期（理由的分类：技术上困难。OpenSSL 3.0 的 `x509 -req` 无法创建过去日期的过期证书）、多台 LDAP 服务器、LDAPS 步骤的规格（理由的分类：时间）
- 加入 AD 的 SVM 上的导入：1 MiB 以上的对象，以及之后从关闭继承的父目录中删除 `Everyone`（理由的分类：范围外）。等待 Kerberos 票据过期、NFSv4 Kerberos 的审计事件（没有出现，但没有确认审计事件的类型是否被收窄）、以及分开 `sec=sys` 挂载失败的原因（理由的分类：时间）
- 等待还原的导入：每个文件的还原用了多少分钟、`Bulk` 的分钟级的完成时间（理由的分类：时间。轮询的记录有缺口）、S3 Glacier Flexible Retrieval 的 `Bulk` 的还原之后的复制（理由的分类：时间）、SSE-KMS 源存储桶时 Fargate 任务角色的权限、以及超过 5 GiB 的多个 Fargate 任务并行的上限（理由的分类：范围外）
### 导入的确认结果

环境为 2026-12-07（UTC），ap-northeast-1，第 1 代 `SINGLE_AZ_1`（128 MBps），ONTAP 9.19.1P4D1，为这次确认新建的 UNIX 样式的卷（Access Point 的用户为 UNIX root），`ApprovalSigning=true`，`ApprovalTimeoutHours=1`，`RestorePollMinutes=1`，`MapConcurrency=1`。Fargate 为 arm64 的 2 vCPU 和 8 GiB。每个用例只运行了 1 次。耗时取自 Step Functions 执行历史的时间。

| 用例 | 结果 | 耗时 |
|---|---|---|
| `requireApproval: false`，S3 Standard 的 64 B 和 1 MiB | 2 个都是 `INGEST_VERIFIED`。期望值是源的 CRC64NVME。在 NFS 上读取的 SHA-256 与原文件一致 | 整个执行 9.3 秒（每个文件 1.9 秒和 2.4 秒） |
| 同样 2 个文件，省略 `requireApproval`（默认 `true`） | 等待批准期间，Access Point 的存放位置为 0 个，台账为 `INGEST_LISTED`。启动 27 秒后批准，2 个都是 `INGEST_VERIFIED` | 整个执行 38.1 秒（批准的记录 2.2 秒，复制与核对 7.4 秒） |
| 拒绝批准（`send-task-failure`） | `REJECTED_OR_TIMED_OUT`。Access Point 为 0 个，台账保持 `INGEST_LISTED` | 从拒绝到结束 0.7 秒 |
| 与作为启动者申报的主体相同的主体的批准 | `APPROVAL_REFUSED`。Access Point 为 0 个，台账保持 `INGEST_LISTED` | 从批准到结束 1.7 秒 |
| 批准超时（`ApprovalTimeoutHours=1`） | 等待批准以 `States.Timeout` 在请求之后 1 小时 0 分 0 秒结束，为 `REJECTED_OR_TIMED_OUT`。Access Point 为 0 个，台账保持 `INGEST_LISTED`。任务令牌的参数已经消失 | 从超时到结束 1.6 秒（整个执行 3,602.5 秒） |
| S3 Glacier Flexible Retrieval 的 256 KiB，`tier: Expedited` | `Expedited` 被受理，不需要切换到 `Standard`。还原请求在执行 0.8 秒之后。以 1 分钟为间隔的第 1 次确认（61 秒后）未完成，第 2 次（122 秒后）完成，为 `INGEST_VERIFIED` | 整个执行 128.2 秒 |
| Access Point 上已有相同的键（Access Point 为 64 B，源为 128 B） | `EXISTS`。Access Point 的文件保持 64 B。结果为 `COMPLETED` | 整个执行 5.0 秒 |
| 带 POSIX 元数据（`file-owner` 1234，`file-group` 5678，`file-permissions` 0100640，`file-mtime` 2020-01-02 03:04:05 UTC） | `INGEST_VERIFIED` 和 `reapply.sh`。在 NFS 上刚复制之后为 0:1，模式 644。以 root 执行 `reapply.sh` 之后为 1234:5678，模式 640，修改时间 2020-01-02 03:04:05 UTC。SHA-256 没有变化 | 整个执行 5.9 秒 |
| 以分段 SHA-256 存放的 10 MiB（不能用作整体值） | 复制之前，`ingest` 函数读取源对象，计算 SHA-256 和 CRC64NVME（0.6 秒）。`INGEST_VERIFIED`。NFS 的 SHA-256 与原文件一致 | 整个执行 6.3 秒 |
| 54,525,952,000 B（约 50.8 GiB，S3 Standard） | `RESTORED_IN_BUCKET`。Access Point 为 0 个。结果中保留 `s3Uri`，`outcome` 为 `COMPLETED_WITH_ERRORS` | 整个执行 5.1 秒 |
| 5,452,595,200 B（约 5.08 GiB，S3 Standard，Fargate） | 复制和读回都由 Fargate 完成。`INGEST_VERIFIED`。NFS 的 SHA-256 与原文件一致。所有者 0:1，模式 644 | 整个执行 257.8 秒（复制的任务 150 秒，读回的任务 102 秒） |

在这次确认中，通过 `PutObject` 放入 S3 的新对象，即使没有指定校验和，也带有 CRC64NVME（`HeadObject` 的 `ChecksumType` 为 `FULL_OBJECT`）。因此，在复制之前读取源对象进行计算的路径，只有分段 SHA-256 的 1 个文件运行了。

### 批准签名的确认结果

环境：ap-northeast-1，2026-11-29（日本时间为 11-30），1 个 `ApprovalSigning=true` 的堆栈，每次执行 2 个或 3 个 256 KiB 的文件，归档的存储类别为 S3 Glacier Flexible Retrieval，NFS 卷上的 FSx for ONTAP S3 Access Points。在确认拒绝的用例中，在已批准的执行仍在运行期间，直接调用了 `delete` 函数。

| 确认的内容 | 结果 |
|---|---|
| 通常的执行 | 写入了已签名的记录。对其 `payloadSha256` 执行 `aws kms verify --message-type DIGEST`，返回 `SignatureValid: true`，对全 0 的摘要则返回 `KMSInvalidSignatureException` |
| 批准之后改写台账的 `approvedBy` 时 | `NOT_APPROVED`（`approval signature invalid`）。文件保留在卷上 |
| 在已签名的记录中，把 1 个条目的 size 增加 1 时 | 同样被拒绝。文件保留 |
| 删除已签名的记录时 | 同样被拒绝。恢复记录之后，同一个文件被删除了 |
| 审计工具（`--key-id` 和 `--offline-public-key` 两种） | 6 个记录的链为 `OK`。改写中间的记录时，输出 `BREAK`（`payloadSha256 does not match the payload`），并以退出代码 1 结束。前后的记录为 `OK` |
| CloudTrail | 6 条 `SendTaskSuccess` 事件全部来自批准者，与 `approvedBy` 一致。`approval` 函数的角色产生的 6 条 `kms:Sign` 事件，与 6 个已签名的记录对应。`delete` 函数的角色产生的 8 条 `DeleteObject` 数据事件，与 `DELETED` 的 8 个条目对应，没有对被拒绝的文件的事件。`validate-logs` 报告数据事件跟踪的摘要文件和日志文件有效 |
| 把一个执行的已签名记录，替换为另一个执行的有效记录的副本时 | 审计工具报告 `BREAK`（`prevSignature` 不是前一个记录的签名。链的头部不同），退出代码为 1。把签名的记录恢复为之前版本的对象，就回到了 `OK`。能恢复到之前版本，只限于归档用存储桶启用了版本控制的情况，默认（`EnableArchiveVersioning=false`）时无法恢复。这次确认中的版本控制设置，没有留下记录 |
| 删除台账链头部的条目时 | 审计工具报告 `BREAK`（缺少链头部的条目），退出代码为 1 |
| 该删除之后的下一个批准 | 被受理，该文件被删除了（`delete` 函数不确认链是否连续）。该记录的 `prevSignature` 为空，审计工具对该记录报告了 `BREAK` |

`kms:Sign` 和 `SendTaskSuccess` 的事件，是从 CloudTrail 的事件历史中读取的。因为在该账户中，记录管理事件的跟踪没有启用日志文件完整性验证。核对步骤 1 需要启用这个验证。

只用单元测试（moto）确认的内容：台账的 `approvedAt`、size、ETag 和校验和的改写，用其他键创建的签名，`kms:Verify` 的失败和不可到达，`ApprovalSigning=false`，同时的批准，删除中间或最后的记录。没有确认的内容：`kms:Verify` 的限流，4 个以上文件的执行。“把已签名的记录替换为另一个执行的副本时”“删除台账链头部的条目时”“该删除之后的下一个批准”这 3 行，在 2026-11-29〜2026-11-30（UTC）于同一环境中确认。

### 变更后版本的确认结果

环境见“变更后版本的实际环境确认（2026-12-08 UTC）”。各用例为 1 次（写了次数或个数的，按所写的为准）。只有 1,000 个文件的导入，把 `MapConcurrency` 设为 1 和 4，各测量了 1 次。

| 确认的内容 | 结果 |
|---|---|
| 从批准到删除的完整运行（3 个文件，`dryRun=false`，启动者和批准者是不同角色的会话） | `COMPLETED`。台账 3 个都是 `DELETED`，`deletedBy` 是批准者的会话。卷上的文件消失了。`tools/verify_approval_chain.py` 为 `OK`（记录 1 个），与链的头部一致 |
| 批准之后、删除之前，用不同的内容覆盖归档用存储桶中的副本 | `NOT_VERIFIED`。没有校验和的 `put-object` 是 `ChecksumSHA256 absent on the archived object`，附加了其他内容的 SHA-256 的 `put-object` 是 `ChecksumSHA256 differs`。文件留在卷上，`outcome` 为 `COMPLETED_WITH_ERRORS`，记入 `notDeleted`。台账的 `status` 保持 `APPROVED` |
| 批准之前，改写清单的 `selectionRule.olderThanDays` | 批准记录了 `{approved: false, reason: MANIFEST_CHANGED}`，`outcome` 为 `APPROVAL_REFUSED`。台账为 `VERIFIED`，没有写入签名记录，文件保留 |
| 带签名的 `resume`（15 个文件，删除 2 个之后停止） | 写入了新的批准记录，15 个全部变为 `DELETED`。第一轮的记录出现 `BREAK`（清单被覆盖）。处理流程见“中断的删除的修复” |
| 恢复时，Access Point 上已有相同的键（`Expedited`，还原等待的间隔 60 秒，在 S3 Glacier 的还原完成之前，向 Access Point 写入了其他内容） | 条目为 `EXISTS`，卷上的文件保持所写入的内容，台账为 `DELETED`，`outcome` 为 `COMPLETED`。理由不在台账中，只在执行输出中 |
| 恢复时，归档用存储桶中的副本已被删除 | 条目为 `FAILED`（`S3.NoSuchKeyException`），`outcome` 为 `COMPLETED_WITH_ERRORS`，台账保持 `DELETED`，并带有 `restoreOutcome=FAILED` 和 `restoreError`（AWS SDK 的错误的 JSON 字符串）。卷上没有写入任何内容 |
| 以 `RestorePollMinutes=1`、`RestoreMaxWaitHours=72` 开始恢复 | CloudFormation 接受了更新，恢复在 1 秒后以 `InvalidConfiguration`（60480 个事件）失败 |
| 导入时，批准之后改写台账的 `size`（带签名，S3 Glacier Flexible Retrieval 的 `Expedited` 的还原等待中） | 条目为 `NOT_APPROVED`，不复制。`outcome` 为 `COMPLETED_WITH_ERRORS`，记入结果的 `notCopied`。台账保持 `INGEST_APPROVED`，没有理由。审计工具没有报告这一改写（该版本的审计工具没有比较台账的值） |
| 导入时，`ApprovalSigning=false`（3 个文件） | 3 个都是 `INGEST_VERIFIED`。没有签名记录，台账中没有 `approvalSigKey` 和 `approvalPayloadSha256` |
| 导入时，把台账的批准时刻改写为 2026-12-07T10:00Z（`ApprovalValidityHours=24`。不是实际的等待，而是通过改写来重现） | 台账带有 `notCopiedReason=APPROVAL_EXPIRED`（`status` 为 `INGEST_APPROVED`）。结果的 `approvalExpired` 和 `notCopied` 中有该键，`outcome` 为 `COMPLETED_WITH_ERRORS`。没有在实际超过批准有效期的等待下确认 |
| 导入的 1,000 个文件（1 KiB 的对象，S3 Standard，`maxFiles` 1,000） | `MapConcurrency=1` 为 37 分 46 秒，4 为 10 分 7 秒（3.7 倍）。两者都是 1,000 个 `INGEST_VERIFIED`。包含批准的等待 13 秒。每个文件的子执行，状态转换 11 次，Lambda 调用 3 次。没有估算金额（没能取得单价） |
| 导入的 `INGEST_MISMATCH`（128 MiB 的对象 3 个。并行运行一个处理，在键出现在 Access Point 之后立即用 21 字节覆盖） | 3 个都是 `INGEST_MISMATCH`，`outcome` 为 `COMPLETED_WITH_ERRORS`，`mismatches` 中有 3 个。被覆盖的 21 字节的文件留在 Access Point 上。覆盖发生在键可见之后的 58〜169 ms。没有用小对象试过 |
| 导入时，S3 Glacier Flexible Retrieval（`GLACIER`）的 `Standard` 还原（以 `MapConcurrency=4` 同时请求 4 个 256 KiB 的对象。第 5 个等待空出的名额） | 从请求到还原完成，分别为 3 小时 2 分 23 秒、3 小时 4 分 23 秒、3 小时 12 分 26 秒、3 小时 13 分 27 秒（每 60 秒确认一次，2026-12-08，1 次）。AWS 的记载是 3〜5 小时。4 个请求在 0.2 秒内发出，但没有同时结束。用 `MapConcurrency=1` 每 30 分钟确认 1 个对象的另一次执行，在 3 小时 0 分〜3 小时 30 分完成。第 5 个文件在第 1 个完成之后（3 小时 2 分之后）开始。没有测量的是对象大小造成的差异（全部是 256 KiB）、时间段造成的差异、第 2 次执行 |
| 导入时，`Standard` 的还原完成之后的复制，以及 `MapConcurrency=1` 的 5 个文件的等待 | 在这次执行中没有观测。2 次执行（共 10 个文件）是在切换了 `ApprovalSigning` 之后，所以全部文件都以 `NOT_APPROVED`、理由 `APPROVAL_SIGNATURE_INVALID` 被签名确认拒绝（从批准到最后一次拒绝，为 3 小时 14 分和 3 小时 30 分，在有效期 24 小时之内。不是过期）。在 `MapConcurrency=1` 的执行中，第 2〜5 个文件在请求还原之前，于批准 3 小时 30 分之后被拒绝。还原完成之后的复制，已于 2026-12-09 在另一个环境中观测（“LDAP、OIDC、UNIX 的审计、还原等待的确认结果”）。`MapConcurrency=1` 的 5 个文件的串行，已于 2026-12-10 另行测量（“追加确认的结果”） |
| 把 `ApprovalSigning` 切换为 `true` → `false` → `true`（2 分钟，2026-12-08） | `false` 的更新使别名消失，密钥保留；`true` 的更新新建了密钥。切换之前批准的导入 2 次的全部 10 个文件，以 `kms:Verify failed: KMSInvalidSignatureException` 变为 `APPROVAL_SIGNATURE_INVALID`。台账保持 `INGEST_APPROVED`，没有理由 |
| 审计工具的整体（记录 15 个） | 在并行的批准中，把相差数毫秒（9 ms）的 2 个批准按时间顺序排列，所以链明明是正确的，却有 3 个 `BREAK`（`prevSignature is not the signature of the record before it`）。链的头部与最后的记录一致。另有 1 个第一轮的 `BREAK`（`resume` 的清单被覆盖）。包括 1,000 个文件的记录在内，其余为 `OK` |
| ATIME 的更新（各 3 个文件，把 atime 设为 10 天前之后，`olderThanDays=5`） | 见“处理流程”的 `selection=ATIME` 的说明。dry run 的读取 3 次中有 3 次，NFS 的读取和 `touch -a` 3 次中有 3 次，变成了当前时间。延迟晚于 7 秒、在 28 秒以内（3 次）。恢复 atime 之后立即的选择为 0 个的 2 次，无法解释 |
| `chown` 和 `chmod` 之后的 ETag 和修改时间（100,000 字节的文件 3 个） | 3 个的 ETag 和 `LastModified` 都没有变化。内容相同的 3 个文件，是 3 个不同的 ETag |
| 在启用版本控制的存储桶中，用 `CopyObject` 把相同的键替换为 `GLACIER` | 旧版本的存储类别保持 `STANDARD`，新版本为 `GLACIER` |
| `EnableArchiveVersioning=false` 的堆栈的归档用存储桶 | `get-bucket-versioning` 为 `Suspended`。`DeleteObject` 加上了 `null` 的删除标记 |

这次确认中发现的缺陷，以及修复后的状态如下。修复后版本的代码，只用单元测试（moto）确认过，没有部署到实际环境。

| 发现的缺陷 | 修复后的状态 |
|---|---|
| `resume` 覆盖了 `manifests/<runId>.json`，审计工具对第一轮输出了 `BREAK` | 改为按轮分开的清单（`manifests/<runId>/resume-<n>.json`）。只有单元测试 |
| 在并行的批准（相差数毫秒）中，审计工具对链中正确的记录输出了 `BREAK` | 改为按链的顺序遍历的版本。只有单元测试 |
| 审计工具没有报告批准之后对台账的 `size` 的改写 | 改为比较台账的值的版本。只有单元测试 |
| 恢复没有写入结果文件 | 改为写入的版本。只有单元测试 |
| 恢复的 `EXISTS` 的理由不在台账中 | 改为写入台账的版本。只有单元测试 |
| CloudFormation 接受了 `RestorePollMinutes` 和 `RestoreMaxWaitHours` 的组合 | 在模板中添加了 `Rules`。用 `cfn-lint` 和 SAM 的转换确认，CloudFormation 中的评估没有确认 |
| 切换 `ApprovalSigning` 使签名密钥变新，切换之前的批准全部被拒绝。在 `MapConcurrency=1` 时，拒绝要到每个文件的轮次才被发现 | 没有修复。把切换的条件，写在本 README 的 `ApprovalSigning` 的行、签名密钥的保存、部署后不更改的参数中 |
| 导入的签名失败、`EnableArchiveVersioning=false` 的 `Suspended`、dry run 的 atime 更新 | 没有更改代码。在本 README 中写明了实际的行为 |


### 权限与审计的确认结果

环境如“对导入的文件的权限与审计的确认（2026-12-09 UTC）”所述。表中的次数是成功或得到期望结果的次数 / 尝试的次数。

| 确认的内容 | 工作组（本地用户） | 加入 AD（域用户） |
|---|---|---|
| 所有者和 ACL（只有 Everyone 的继承的父目录之下） | `CopyObject` 3/3、`PutObject`（对照）3/3，所有者均为 Access Point 的用户，ACL 均为继承来的 Everyone 完全控制的 1 行。隐式创建的目录的所有者也相同 | `CopyObject` 4/4、`PutObject`（对照）4/4 均相同。组为 `Domain Users`。ONTAP REST 的所有者的显示也一致 |
| 包含 Access Point 的用户的父目录的 ACL（停止继承并明确指定） | 对条件不同的 2 种父目录，`CopyObject` 各 6/6 成功。父目录的 ACE 被继承到文件和目录（文件为 `ID`，目录为 `OICIID`） | 对包含 GrpA 的父目录，`CopyObject` 8/8（现有的目录 4，隐式创建的目录 4。包含 2 层）、`PutObject` 6/6 成功。继承了父目录的 3 行，ONTAP REST 的 `apply_to` 与 Windows 的显示一致 |
| 不包含 Access Point 的用户的父目录的 ACL | `CopyObject` 6/6 为 `AccessDenied`。文件和隐式的目录都没有创建 | `CopyObject` 3/3、`PutObject` 4/4（包含对隐式目录的 1 次）、列出 1/1 为 `AccessDenied` |
| SMB 的允许和拒绝 | 被允许的用户，读取 9/9、追加 9/9 成功。未被允许的用户，读取 9/9、追加 9/9、父目录的列出 3/3 被拒绝。只有 Everyone 的继承的 6 个文件（对照），2 个用户都 6/6 成功。通过状态机导入的文件，也是允许 7/7 成功、不允许 7/7 被拒绝 | 被允许的用户，读取、列出、创建、追加 3/3 成功。未被允许的用户 3/3 被拒绝（列出为拒绝 2 次和“意外的网络错误”1 次）。不属于任何一个组的管理员用户也是 3/3 被拒绝（因为是所有者，只有父目录的 ACL 的读取 3/3 成功）。Everyone 的对照，3 个用户都 3/3 成功 |
| ONTAP 的审计（S3 的路径） | 在有 SACL 的父目录之下，`CopyObject` 3 次和 `PutObject` 3 次为 4656（Create Object），`GetObject` 3 次为 4663（Read Object）。`Source=HTTP`，只有 SID，`SubjectUserName` 为 `Not Present`。写入数据的 4663 没有出现。没有 SACL 的父目录之下为 0 条 | `CopyObject` 3 次和 `PutObject` 3 次为 4656，`GetObject` 1 次为 4663。`Source=HTTP`，只有 SID，为 `Not Present`。`CopyObject` 和 `PutObject` 的项目和 `HandleID` 的形式都相同。复制源的读取没有出现。没有 SACL 的父目录之下为 0 条 |
| ONTAP 的审计（SMB 的路径） | 被允许的用户读取了 6 个文件，4656（Open Object）、4663 以 `Source=CIFS` 记录，用户名可以解析 | 被允许的用户 3 次、未被允许的用户 3 次的读取，以及 1 次写入，以 `Source=CIFS` 记录，用户名和域名可以解析。登录为 4624，Kerberos |
| CloudTrail 的数据事件 | 记录了 `CopyObject` 36/36（成功 30，`AccessDenied` 6）。可以读到 `userIdentity`、存放位置的键、`x-amz-copy-source`。每执行 1 次 `CopyObject`，附带 1 条 `AWS Internal` 的 `GetObject` 的记录。日志的投递在事件之后 9〜301 秒（中位数 221 秒） | 记录了 `CopyObject` 122/122（成功 94，`AccessDenied` 3，`InvalidBucketState` 25）。可以读到相同的项目，附带 122 条 `AWS Internal` 的 `GetObject`。文件系统一侧的用户没有出现在任何事件中。投递为 10〜457 秒（中位数 154 秒）。`resources` 中，复制源的键以 Access Point 之下的对象的形式记载（复制源是另一个存储桶，这个 ARN 并不存在） |
| 带有 POSIX 元数据的对象 | `CopyObject` 的 COPY 3/3、REPLACE 3/3 没有错误。所有者是 Access Point 的用户，ACL 是 Everyone 的继承 1 行，更新时间是复制的时间。`HeadObject` 返回了传入的值。对照的 UNIX 的 Access Point（3/3）也没有反映所有者等 | `CopyObject` 的 COPY 3/3、`PutObject` 3/3、REPLACE 1/1 结果相同。没有元数据的对照 3/3 也是相同的所有者和 ACL。没有用于元数据的备用数据流 |
| 导入的状态机的完整执行（1 次） | 5 个文件为 `INGEST_VERIFIED`，`bytesCopied` 为 60，26 秒（包含批准的操作。`RequireSeparateApprover=false`）。所有者是 Access Point 的用户，ACL 继承自设置的父目录。生成了 `reapply.sh`，没有执行 | 没有测量 |
| 域控制器的不可达（1 次） | 不适用 | 删除全部入站规则之后，从 65 秒之后起 `CopyObject` 和 `PutObject` 为 `InvalidBucketState`。恢复规则之后，`CopyObject` 和 `PutObject` 的最后一次失败在 1,076 秒之后，`ListObjectsV2` 在 1,350 秒之后。恢复之后的 84 次中，`CopyObject` 21 次、`PutObject` 23 次、`ListObjectsV2` 21 次失败。`HeadBucket` 和 `ListObjectsV2`，在 `CopyObject` 和 `PutObject` 失败期间也有时成功 |

**有 1 处测量的错误。** 工作组的第一次确认中，未被允许的用户的读取 6/6 成功。认为是因为对同一个服务器的 IP 地址，已用另一个用户连接着另一个共享（审计日志用），因而沿用了该连接（或者连接失败了）。由于丢弃了连接的结果，没有读取错误。删除全部连接后重新测量，7/7 被拒绝。之后显示了连接的成败。

这次确认中与期望不同的有下面 3 点。在加入 AD 的 SVM 中，原本期望 ONTAP 审计的 `SubjectUserName` 在 S3 的路径中也能解析，但仍是 `Not Present`（SID 在 Windows 中可以转换为 `<域>\<用户名>`）。目录管理员用户不是 Domain Admins 的成员，在没有放入父目录的 ACL 时，父目录之下的列出失败了。ONTAP 的审计，在删除启用了审计的卷之前如果不删除设置，卷和 SVM 的删除就会停止。

### LDAP、OIDC、UNIX 的审计、还原等待的确认结果

环境如“LDAP 的 UNIX 用户、UNIX 卷的审计、还原等待、OIDC 的确认（2026-12-09 UTC）”所述。表中的次数是得到期望结果的次数 / 尝试的次数。时间是 UTC。

以 LDAP 的 UNIX 用户创建 Access Point 的结果。创建的 API 全部返回了 `CREATING`。

| 确认的内容 | 结果 |
|---|---|
| `ldapuser1`。LDAP 设置之前 | `FAILED` 1/1（44 秒）。`Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`。已设置 LDAP 和 ns-switch | `AVAILABLE` 3/3 |
| `ldapuser2`。相同的设置 | `AVAILABLE` 1/1（24 秒） |
| 对照：ONTAP 本地的 UNIX 用户 `localuser1` | `AVAILABLE` 3/3（29〜40 秒） |
| 对照：LDAP 和本地都没有的 `nosuchuser` | `FAILED` 3/3（45 秒） |
| 把数值的 UID `20001` 指定为名称 | `FAILED` 3/3（45 秒） |
| 对照：用 `ldapuser5`，从 ns-switch 的 `passwd` 和 `group` 中去掉 `ldap` | `FAILED` 3/3（39 秒） |
| 同一个 `ldapuser5`。恢复为 `files,ldap` 的 70 秒之后 | `AVAILABLE` 3/3（23 秒） |

`LifecycleTransitionReason` 的 `OntapError`，在 `FAILED` 的所有情况下都为空，只有 `Message` 中有内容。

导入和写入的所有者、模式 640 的读取。卷的 `t1/`（模式 777），复制源是同一个账户的通用存储桶，NFSv3 用 `ls -ln`。

| 确认的内容 | 结果 |
|---|---|
| 所有者（NFSv3）。在 `ldapuser1`、`ldapuser2`、`localuser1` 的各 Access Point 上，`CopyObject` 3 次和 `PutObject` 3 次 | 各 6/6，20001:20100、20002:20200、30001:30100。模式全部为 644。`ldapgrp` 的 `memberUid` 没有被使用 |
| 所有者（NFSv4.1） | 3 个 Access Point 都是 65534:65534。没有设置 ID 域的映射 |
| 模式 640 的读取（用 `setpriv` 切换 uid 和 gid） | uid 20001、gid 20100 用 NFSv3 可以读取 3/3。uid 20002、gid 20200 为 3/3 `Permission denied`。NFSv4.1 也各 1 次相同。S3 的 `GetObject`，`ldapuser1` 的 Access Point 为 3/3 成功，`ldapuser2` 的 Access Point 为 3/3 `AccessDenied` |

LDAP 服务器的停止（停止 `slapd`，确认端口 389 已关闭）。探测把 `CopyObject`、`PutObject`、`describe-s3-access-point-attachments` 作为 1 组，以固定的间隔重复。

| 条件 | 结果 |
|---|---|
| 默认的 `ttl=P1D`。15:26:04 到 15:31:12（5 分 8 秒）。14 次，间隔约 21 秒。`ldapuser1` 的 Access Point | 28/28 成功（0.30〜0.67 秒）。保持 `AVAILABLE` |
| `ttl=PT1M`。15:32:30 到 16:04:55（32 分 25 秒）。48 次（间隔 12 秒 18 次，间隔 55 秒 30 次）。`ldapuser3` 的 Access Point | 96/96 成功（0.28〜0.79 秒）。保持 `AVAILABLE`。没有出现 `MISCONFIGURED` |
| `ttl=PT1M`。2026-12-10 04:39:29 到 10:39:36（6 小时 0 分 7 秒）。25 次（每 15 分钟）。LDAP 用户 `ldapuser1` 的 3 个 Access Point 和 SVM 本地用户的 3 个 Access Point | 150/150 成功（0.70〜1.35 秒，仅 1 次为 11.21 秒）。6 个都保持 `AVAILABLE`。没有出现 `MISCONFIGURED`。停止期间的创建中，`ldapuser1` 为 3/3 `AVAILABLE`，一次也没有解析过的 `ldapuser9` 为 3/3 `FAILED` |
| 停止期间 Access Point 的创建。已解析的名称（`ldapuser1` 在停止约 3 分钟和 13 分钟之后，`ldapuser3` 在 13 分钟之后） | `AVAILABLE` 3/3（12〜22 秒） |
| 停止期间的创建。LDAP 中也不存在的 `ldapuser9` | `FAILED` 1/1（43 秒） |
| 把 LDAP 的 `ldapuser3` 的 `uidNumber` 从 20003 更改为 29003（16:05:47，LDAP 在运行） | 现有 Access Point 的 `PutObject` 3 次（5 秒之后、约 1 分 20 秒之后、约 3 分 50 秒之后），以及用 `ttl=PT1M` 在约 4 分钟之后创建的新的 Access Point 的 1 次，全部创建了更改之前的 uid 20003 的文件 |

UNIX 卷的 NFSv4 的审计 ACE。把 SVM 的 `v40_features.acl_enabled` 和 `v41_features.acl_enabled` 设为 `true`（回读确认，1 次），在父目录 `t2/audited/` 上设置 `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy`。`t2/plain/` 是没有审计 ACE 的对照。操作是 S3 的 `CopyObject`、`PutObject`、`GetObject`（root 的 Access Point，各 3 次）、NFSv3 的写入和读取、NFSv4.1 的写入和读取（root）、`uid 20001` 的 NFSv4.1 的写入（1 次）。

| 确认的内容 | 结果 |
|---|---|
| S3 的 9 次（`audited`） | 9/9 成功。没有出现 `AccessDenied`。`4656 Create Object` 6 条，`4663 Read Object` 3 条，`Source=HTTP`，`SubjectUnix Uid=0 Gid=1` |
| NFS 的写入 | NFSv3 为 `4656 Create Object` 和 `4663 Write Object`（`Uid=0 Gid=0`）。NFSv4.1 为 `4656 Open Object`、`4663 Write Object`、`4658 Close Object`（`Uid=0`。`uid 20001` 为 `Uid=20001 Gid=20100`） |
| NFS 的读取（丢弃缓存之后） | NFSv3 的 6 次和 NFSv4.1 的 3 次，`4663 Read Object` 共 9 条。丢弃缓存之前为 0 条 |
| `plain`（没有审计 ACE）的全部操作 | 0 条 |

等待 S3 Glacier Flexible Retrieval 的 `Standard` 还原的导入。条件是：256 KiB 的对象 5 个（`GLACIER`，`tier=Standard`，`days=7`），UNIX 样式的卷（root 的 Access Point），`ApprovalSigning=true`（没有切换），`RequireSeparateApprover=false`，`MapConcurrency=5`，`RestorePollMinutes=30`，`RestoreMaxWaitHours=72`。2 个堆栈在同一时刻启动，执行的开始是 15:22:18 到 15:22:19，批准是 15:22:28。

| 项目 | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| 还原请求 | 15:22:32〜15:22:34（5 个） | 15:22:33〜15:22:34（5 个） |
| 从请求到还原完成（每 60 秒的 `head-object`） | 3 小时 1 分 32 秒〜3 小时 11 分 | 3 小时 3 分 38 秒〜3 小时 8 分 54 秒 |
| 执行发现完成的时刻（30 分钟间隔的第 7 次确认） | 18:52:40〜18:52:41 | 18:52:40〜18:52:41 |
| 结果 | 5/5 为 `APPROVAL_EXPIRED`（`COMPLETED_WITH_ERRORS`）。没有复制，`bytesCopied=0`。台账保持 `INGEST_APPROVED`，全部带有 `notCopiedReason=APPROVAL_EXPIRED` | 5/5 为 `INGEST_VERIFIED`（`COMPLETED`）。`bytesCopied=1,310,720` |
| 执行的整体 | 3 小时 30 分 26 秒 | 3 小时 30 分 28 秒 |

从还原完成（18:24〜18:33）到执行发现，最长为 28 分 34 秒。没有出现签名不一致（`APPROVAL_SIGNATURE_INVALID`）。2026-12-08 的 4 个文件的还原为 3 小时 2 分〜3 小时 13 分，与这次范围相同。

向 NTFS 样式的卷导入 1,000 个。条件是：1 KiB 的对象 1,000 个（`t4src/`），`MapConcurrency=4`，WINDOWS 的 Access Point（工作组的本地用户），在存放位置的父目录上用 ONTAP REST 添加了明确的 ACE 的状态。

| 确认的内容 | 结果 |
|---|---|
| 导入 1 次 | 1,000/1,000 为 `INGEST_VERIFIED`。批准的 7 秒之后开始。执行的整体 10 分 2 秒（导入的 Map 为 9 分 43 秒）。`bytesCopied=1,024,000`。不一致、失败、已存在均为 0 |
| 抽查 1 个 | 所有者是 Access Point 的用户。ACL 继承了父目录的 3 行（Administrators、Access Point 的用户、Everyone）。继承来的 `Everyone` 的 ACE，用 REST 无法去掉，保留了下来 |

UNIX 的 1,000 个，在另一个文件系统上为 10 分 7 秒（2026-12-08，`MapConcurrency=4`）。两者都是 1 次测量，因此 5 秒的差，不解读为速度的差异。

OIDC 的身份与 S3 Access Grants。IdP 是 Cognito 的用户池（用户 `oidc-allowed` 和 `oidc-denied`，组 `ingest-writers` 只有 `oidc-allowed`，ID 令牌的有效期 60 分钟），Access Point 的用户是 ONTAP 本地的 UNIX 用户。

| 确认的内容 | 结果 |
|---|---|
| 用 `oidc-allowed` 的令牌担任 OIDC 用的角色，并执行 `CopyObject` | 担任 3/3，`CopyObject` 3/3 |
| 用 `oidc-denied` 的令牌担任同一个角色 | 3/3 `AccessDenied`（无法担任） |
| 对照：用 `oidc-allowed` 的令牌，担任信任的 `sub` 不同的角色 | 1/1 `AccessDenied`（无法担任） |
| 对照：用 Identity Center 的角色执行 `CopyObject` | 6/6 成功（附加 Access Point 的策略之前 3 次，之后 3 次） |
| Access Point 的策略。被允许的角色 | 3/3 成功 |
| 同一个策略。没有被允许的角色（担任成功） | 3/3 `AccessDenied`。没有创建文件 |
| 同一个策略。作为例外的 Identity Center 的管理用角色 | 3/3 成功 |
| CloudTrail | 管理事件的 `AssumeRoleWithWebIdentity`（成功）11 条。失败的 4 次，在所使用的 trail 和 `lookup-events` 中都是 0 条。数据事件的 `CopyObject` 15 条（OIDC 6、Identity Center 6、`AccessDenied` 3），各附带 1 条 `GetObject`（`AWS Internal`） |
| 文件一侧 | OIDC 的 6 个和 Identity Center 的 6 个共 12 个文件，全部是 uid 30001、gid 30100、模式 644。ONTAP 的审计是 12 条 `4656 Create Object`，`Source=HTTP`，`uid=30001 gid=30100` |
| S3 Access Grants。对通用存储桶的前缀的 grant（对照） | 创建 1/1。`GetDataAccess` 返回了 `s3://<存储桶>/t5/*`（给角色添加 `s3:GetDataAccess` 之后。添加之前为 `AccessDenied`） |
| S3 Access Grants。以 FSx for ONTAP 的 Access Point 为对象的 grant | 把别名作为存储桶指定：无法创建 1/1（`InvalidAccessGrant`，提示找不到所请求的 S3 存储桶的消息）。Access Point 的 ARN 的形式：无法创建 1/1（`The specified Access Grant is invalid`）。把别名传给 `GetDataAccess` 的对象时为 `AccessDenied`（没有 grant） |
| 位置的注册 | 信任策略中没有 `aws:SourceArn` 时为 `InvalidIamRole`（1 次）。添加条件后成功。清理时，删除了 grant、位置、实例、角色 |

这次确认中与期望不同的有下面几点。

- 即使停止 LDAP 服务器，Access Point 的数据操作在 32 分钟内，也一次都没有失败。改为 `ttl=PT1M` 也相同。在 6 小时的停止（1 次）中，对现有 Access Point 的 `CopyObject` 150/150 也成功了。与更改 LDAP 的 `uidNumber` 也没有反映合在一起，可以认为已解析的值保留在 ONTAP 的某处（没有确认机制）。
- 用户解析的失败，不是 API 的错误，而是约 40 秒之后的 `FAILED`。
- 在 NFSv4.1 中，在没有设置 ID 域映射的环境下，LDAP 的用户和本地的用户都显示为 65534。
- 把数值的 UID 传给 `UnixUser` 的名称时，为 `FAILED`。
- S3 的路径的创建的审计只有 `Create Object`，没有附带 NFS 的创建中会附带的 `Write Object`。
- 无法在 OIDC 的角色的信任策略中写入组的条件键。
- 失败的 `AssumeRoleWithWebIdentity`，没有出现在所使用的 trail 中。
- OIDC 的身份的数据事件的 `userIdentity.type` 为 `AssumedRole`，`WebIdentityUser` 只在管理事件中。

### 追加确认的结果
环境是 2026-12-09〜2026-12-10（UTC），ap-northeast-1，ONTAP 9.19.1P4D3，第 1 代 `SINGLE_AZ_1`（1,024 GiB，128 MBps）。次数，是用新的名称（用户、Access Point、执行 ID）重复同一步骤的次数。时间均为 UTC。

等待 S3 Glacier 还原的导入：5 个 256 KiB 的对象，UNIX 样式的卷，`RestorePollMinutes=30`，`RestoreMaxWaitHours=72`。

| 存储类别与 `tier` | `MapConcurrency` | `ApprovalValidityHours` | 执行的整体 | 从请求到还原完成 | 结果 |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive，`Standard` | 5 | 72 | 8 小时 30 分 35 秒 | 8 小时 10 分〜8 小时 25 分 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive，`Bulk` | 5 | 72 | 36 小时 31 分 36 秒 | 36 小时 1 分〜36 小时 31 分 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval，`Standard` | 1 | 24 | 17 小时 31 分 14 秒 | 每个文件在 3 小时 30 分之内 | 5/5 `INGEST_VERIFIED` |

- 观测：如上表（各 1 次）。串行运行的子执行逐个运行（开始于 23:35:25、03:05:38、06:35:50、10:06:04、13:36:16），每个约 3 小时 30 分 12 秒。`Bulk` 的 5 个文件并行运行，全部在第 73 次确认（每 30 分钟 1 次）时发现还原已完成（第 72 次确认，即请求之后 36 小时 1 分时，还原仍在进行中）
- 规格的记载：S3 Glacier Flexible Retrieval 的 `Standard` 为 3〜5 小时，S3 Glacier Deep Archive 的 `Standard` 在 12 小时以内（通过 Batch Operations 为 9〜12 小时），`Bulk` 在 48 小时以内（[Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)，2026-12-09 确认）
- 判断：能说的是：观测值都在规格的范围之内。把每个文件 3 小时 30 分代入（文件数 ÷ `MapConcurrency`，向上取整）×（还原所需时间 + `RestorePollMinutes`）的公式，得到 17 小时 30 分，与实测的 17 小时 31 分 14 秒一致。默认的 `ApprovalValidityHours=24` 对 36 小时 31 分的 `Bulk` 不够。不能说的是：每个文件的还原用了多少分钟，以及 `Bulk` 的分钟级的完成时间（理由：时间。本地的轮询记录有缺口，没有再测量）
- 下一步：把 `ApprovalValidityHours` 设为比你的估算更长。S3 Glacier Deep Archive 的 `Bulk`，72 可以使用。10 个文件的串行需要 35 小时（计算值，没有测量），所以 24 不够

来自 SSE-KMS 加密的源存储桶的导入：3 个 256 KiB 的对象，角色使用模板创建的默认权限。

| 条件 | 次数 | 结果 | 失败的阶段 |
|---|---|---|---|
| 默认的角色（没有 `kms:Decrypt`） | 3 | `COMPLETED_WITH_ERRORS`，3 个 `FAILED`，复制 0 B | `HashSource` 的 `GetObject`（`IngestFunctionRole`）因 `kms:Decrypt` 得到 `AccessDenied`（16〜18 秒结束） |
| 只向 `IngestFunctionRole` 添加 `kms:Decrypt` | 1 | `COMPLETED_WITH_ERRORS`，3 个 `FAILED` | 晚一个阶段，在 `IngestCopy`（Step Functions 的 S3 `copyObject`，`IngestStateMachineRole`）得到 `S3.AccessDeniedException` |
| 添加到两个角色 | 3 | `COMPLETED`，3 个 `INGEST_VERIFIED`，786,432 B | 无 |

- 规格的记载：下载 SSE-KMS 的对象，需要该密钥的 `kms:Decrypt`（[Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html)，2026-12-10 确认）。模板的说明中也写了不会添加它
- 判断：需要权限的角色有 2 个（为计算哈希和核对而读取的函数，以及调用复制的状态机），只修正其中一个，失败会转移到下一个阶段。Fargate（超过 5 GiB）的任务角色是否也需要，没有测量（理由：范围外）
- 下一步：源是 SSE-KMS 时，在批准之前，把该密钥的 `kms:Decrypt` 同时添加到 `IngestFunctionRole` 和 `IngestStateMachineRole`

导入的 10 种情形的重新测量：`RequireSeparateApprover=true`，`ApprovalTimeoutHours=1`，`RestorePollMinutes=1`，`MapConcurrency=1`，各 3 次。

| 情形 | 结果（各 3 次） | 执行时间 |
|---|---|---|
| 没有批准（`requireApproval: false`），64 B 和 1 MiB | `COMPLETED`，2 个文件 `INGEST_VERIFIED` | 8.4〜9.0 秒 |
| 有批准（默认），约 30 秒之后批准 | `COMPLETED`，2 个文件 `INGEST_VERIFIED`。批准之前为 0 个文件 | 35.6、42.1 和 42.7 秒 |
| 批准被拒绝 | `REJECTED_OR_TIMED_OUT`，0 个文件 | 4.9〜5.2 秒 |
| 与启动者相同的主体批准 | `APPROVAL_REFUSED` | 5.0〜5.1 秒 |
| 批准超时（1 小时） | `REJECTED_OR_TIMED_OUT`（`States.Timeout`） | 3,602.2〜3,603.5 秒 |
| S3 Glacier Flexible Retrieval，256 KiB，`Expedited` | 1 个文件 `INGEST_VERIFIED` | 127.8〜128.1 秒 |
| Access Point 中已有相同的键（64 B。源为 128 B） | 1 个文件 `EXISTS`。Access Point 中的文件仍为 64 B | 4.2〜4.5 秒 |
| POSIX 元数据（所有者 1234，组 5678，模式 0100640，mtime 2020-01-02 03:04:05 UTC） | 复制之后立即为 0:1 和模式 644。执行 `reapply.sh` 之后：1234:5678，640，mtime 2020-01-02 03:04:05 UTC。SHA-256 不变 | 11.5〜13.8 秒 |
| 54,525,952,000 B（约 50.8 GiB） | `COMPLETED_WITH_ERRORS`，1 个文件 `RESTORED_IN_BUCKET`。Access Point 中 0 个文件 | 4.2〜5.5 秒 |
| 5,452,595,200 B（约 5.08 GiB），Fargate，3 次同时运行 | 1 个文件 `INGEST_VERIFIED`。NFS 的 SHA-256 与源一致，3/3 | 409.2〜410.6 秒 |

- 观测：10 种情形的结果类别，全部与 2026-12-07〜2026-12-08 的测量一致。Fargate 的情形耗时 409〜411 秒，单独运行为 257.8 秒。POSIX 元数据的情形中，复制之后立即的所有者为 0:1，gid 因环境而异（2026-12-08 的测量中为 2）
- 规格的记载：没有关于 Fargate 启动和传输时间的记述（2026-12-10 确认，查阅的页面：本模式的 README）。AWS 的故障排除页面中的 `show-creds` 示例，把 root 的 GID 显示为 `daemon`（gid 1）
- 判断：Fargate 的情形在 3 次同时运行、另一个 FSx for ONTAP 实例、经由 NAT 的子网这几点上不同，因此不用于比较速度。能说的只有：同一个实现在约 410 秒内核对了 5.08 GiB
- 下一步：写时间时，要写明条件，例如“3 次同时运行时约 410 秒（2026-12-10，128 MBps）”。写 gid 时，附上 `show-creds` 的输出。把 STS 的 ARN（`assumed-role/...`）作为 `requestedBy` 传入，被 `InvalidInput` 拒绝（8 次）。请传入 IAM 角色的 ARN

</details>

## 目录结构与测试

```
archive-verify-delete/
├── template.yaml                # SAM。存储桶、台账、10 个 Lambda 函数、3 个状态机（archive、restore、ingest）、Fargate（可选）、12 个告警
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

领域逻辑（校验和、输入的检查、台账、恢复之后的核对）在 [`shared/archive_verify/`](../../../shared/archive_verify/) 中，用 `shared/tests/` 测试。对 Access Point 的读写，通过 `shared/s3ap_helper.py` 进行。

### 本地测试

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

为了确认删除的判定一旦被破坏就能被检测到，用去掉 ETag 比较的桩代码，各运行 1 次 `test_does_not_delete_when_etag_changed` 和 `test_does_not_delete_when_size_differs_but_etag_equal`，确认 2 个测试都以 `assert 'DELETED' == 'CHANGED'` 失败。批准记录的检查和 50 GiB 的排除，先写测试，在修改前的代码上运行，确认以 `assert 'DELETED' != 'DELETED'` 和 `KeyError: 'skippedTooLarge'` 失败之后，才进行实现。

## 相关文档

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i)（英文）
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m)（英文）
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo)（英文）
- [架构](docs/architecture.md)
- [S3 Access Points 的兼容性备忘](../../../docs/s3ap-compatibility-notes.md)
- [转移到归档类别的 9 种机制的比较](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)（日文）
- [将文件移到 S3 Glacier 类并从卷中移除的用途与集成对象（Adoption Playbook）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md)（日文）
- [导入文件的所有者、ACL 与审计（Adoption Playbook）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject)（英文）
- [Access Point 的 2 个授权层与导入的测量（Adoption Playbook）](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## 上生产前需要阅读的内容

部署后才会遇到的约束如何转化为设计决策，记录在 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)。同一内容放在两处时，停止更新的那份会比已修正的那份存留更久。

- [数据利用](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 通过访问点访问数据的约束（所有模式通用）
- [数据保护](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — 该模式的决策集中之处
- [构建](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 上生产前通读（所有模式通用）
<!-- playbook-reading:end -->
