# FPolicy 设置指南

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | [English](fpolicy-setup-guide-en.md) | [한국어](fpolicy-setup-guide-ko.md) | 简体中文 | [繁體中文](fpolicy-setup-guide-zh-TW.md) | [Français](fpolicy-setup-guide-fr.md) | [Deutsch](fpolicy-setup-guide-de.md) | [Español](fpolicy-setup-guide-es.md)

**Phase 10 — ONTAP FPolicy 事件驱动集成**

## 概述

本指南说明如何使用 FSx for ONTAP 的 FPolicy 功能，
将文件操作事件转发到 AWS 服务（SQS → EventBridge → Step Functions）
所需的设置步骤。

## 前提条件

### AWS 侧
- 已部署 `shared/cfn/fpolicy-ingestion.yaml` 堆栈
- 已部署 `shared/cfn/fpolicy-routing.yaml` 堆栈
- 已获取 SQS Ingestion Queue URL
- 已获取 FPolicy Engine Lambda ARN

### ONTAP 侧
- 已创建 FSx for ONTAP 文件系统
- 已配置 SVM（Storage Virtual Machine）
- 可以使用管理员权限访问

## 架构

```
ONTAP SVM（文件操作）
  → FPolicy Engine（外部服务器 / Lambda）
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → 按 UC 划分的 EventBridge Rule
            → Step Functions
```

## ONTAP FPolicy 设置步骤

### Step 1: 注册 FPolicy 外部引擎

```bash
# 通过 ONTAP CLI 注册外部引擎（ONTAP 9.11+ 推荐格式）
# Note: `vserver` 前缀已不推荐使用，但保持向后兼容
# 指定 FPolicy Engine Lambda 的 Function URL 或 ALB 端点

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**参数说明：**
- `-vserver`：SVM 名称
- `-engine-name`：引擎标识名（任意）
- `-primary-servers`：FPolicy Engine 的端点 IP
- `-port`：FPolicy Engine 的监听端口
- `-extern-engine-type`：`asynchronous`（异步模式 = 仅通知，不阻塞）
- `-ssl-option`：SSL 设置（生产环境推荐 `server-auth`）

### Step 2: 定义 FPolicy 事件

```bash
# 定义要监控的文件操作
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**参数说明：**
- `-event-name`：事件定义名称
- `-protocol`：监控协议（`cifs` = SMB、`nfsv3`、`nfsv4`）
- `-file-operations`：监控的操作
- `-filters`：`first-write` = 仅在首次写入时通知（减少重复）

### Step 3: 创建 FPolicy 策略

```bash
# 创建 FPolicy 策略
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**参数说明：**
- `-policy-name`：策略名称
- `-events`：Step 2 中创建的事件定义
- `-engine`：Step 1 中创建的外部引擎
- `-is-mandatory`：`false` = 即使引擎连接失败也允许文件操作

### Step 4: 启用 FPolicy 策略

```bash
# 启用策略（优先级 1 = 最高优先级）
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5: 设置范围（可选）

```bash
# 仅监控特定卷/目录时
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## 运行验证

### 确认 FPolicy 连接状态

```bash
# 确认 FPolicy 引擎的连接状态
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# 确认 FPolicy 策略的状态
fpolicy show \
  -vserver <svm_name>
```

### 创建测试文件

```bash
# 通过 SMB/NFS 创建测试文件
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# 确认消息是否已到达 SQS 队列
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### 确认 EventBridge 事件

```bash
# 在 CloudWatch Logs 中确认 Bridge Lambda 的日志
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## 故障排查

### 问题 1: FPolicy 引擎无法连接

**症状**：`fpolicy show-engine` 显示 `disconnected` 状态

**原因与处理：**
1. 确认 Security Group 是否允许端口 9898 的入站流量
2. 确认 FPolicy Engine 的端点 IP 是否正确
3. 确认 FPolicy Engine Lambda/ECS 任务是否已启动

### 问题 2: 事件未到达 SQS

**症状**：文件操作之后 SQS 队列仍为空

**原因与处理：**
1. 确认 FPolicy 策略已启用（`fpolicy show`）
2. 确认范围设置中包含目标卷
3. 在 FPolicy Engine Lambda 的 CloudWatch Logs 中确认错误
4. 确认已设置 `-is-mandatory false`（为 true 时，连接失败会阻塞文件操作）

### 问题 3: 模式校验失败

**症状**：DLQ 中堆积消息

**原因与处理：**
1. 确认 DLQ 消息的 `validation_errors` 字段
2. 确认 FPolicy Engine 的事件转换逻辑
3. 确认与 JSON Schema（`shared/schemas/fpolicy-event-schema.json`）的一致性

### 问题 4: EventBridge 规则不匹配

**症状**：SQS → EventBridge 成功，但 Step Functions 未启动

**原因与处理：**
1. 确认 EventBridge 规则的模式（文件路径前缀、扩展名）
2. 在 CloudTrail 中确认 EventBridge 事件的投递状态
3. 确认 Step Functions 的执行角色具有 `states:StartExecution` 权限

## 安全注意事项

### 生产环境推荐设置

1. **SSL/TLS**：用 `-ssl-option server-auth` 启用加密通信
2. **网络隔离**：将 FPolicy Engine 放在 Private Subnet 中
3. **IAM 最小权限**：FPolicy Engine Lambda 仅允许发送到 SQS
4. **DLQ 监控**：为 DLQ 消息数量设置告警
5. **日志保留**：设置 CloudWatch Logs 的保留期限（推荐 30 天）

### Lambda 打包注意事项（Phase 10 部署经验）

1. **jsonschema 版本**：请使用 `4.17.x`。`4.18+` 依赖 `rpds-py`，在 ARM64 Lambda 环境中会出现原生二进制兼容性问题
2. **模式文件位置**：`fpolicy-event-schema.json` 与 `handler.py` 放在同一目录
3. **SCHEMA_PATH 环境变量**：通过 Lambda 环境变量指定 `fpolicy-event-schema.json`（相对路径）
4. **打包脚本**：使用 `scripts/package_fpolicy_lambdas.sh` 执行可重现的构建
5. **Guard Hook**：`Resource: "*"` 违反 Guard 规则。请使用 `arn:aws:cloudwatch:${Region}:${AccountId}:*` 格式

### EventBridge Archive 的限制

EventBridge Archive 资源有时会在 CloudFormation 的 PropertyValidation 中失败。
如果需要 Archive，请在主堆栈之外手动创建，或通过堆栈更新添加。

### FPolicy Server (ECS Fargate) 部署经验

#### 经由 NLB 的 FPolicy 连接问题（重要）

**验证结果：ONTAP FPolicy 经由 NLB TCP 透传时，握手未能完成。**

- NLB 能建立 TCP 连接，但 FPolicy 的 NEGO_REQ/RESP 握手无法完成
- 推测原因是 ONTAP FPolicy 的 external-engine 会话管理与 NLB/Fargate 目标路径之间的相互作用（源 IP 保留、健康检查干扰、连接复用语义等）
- 这是在本验证环境中的观测结果，并非断言这是 NLB 的通用限制
- 请为 ONTAP external-engine 指定 **Fargate 任务的直接 Private IP**
- NLB 仅用于健康检查 + 服务发现

#### Fargate Direct IP 的运维前提

- 以 `DesiredCount=1` 为前提的设计（IP Updater Lambda 将单个任务的 IP 注册到 ONTAP）
- 由于是 ONTAP 发起 TCP 连接，需要在 Security Group 中允许 **inbound TCP 9898**
- 设置 `is-mandatory: false` 时，服务器断开期间事件会被丢弃（文件操作继续）
- 如果需要零事件丢失，请考虑 ONTAP Persistent Store (9.14.1+)
- IP Updater Lambda 检测 ECS Task State Change，并通过 ONTAP REST API 自动更新

#### 超时设置

- 服务器的 `conn.settimeout` 请设置为 **300 秒以上**
- ONTAP 的 `keep_alive_interval` 默认为 2 分钟（120 秒）
- 如果超时小于等于 keep_alive_interval，会在收到 KEEP_ALIVE 之前断开连接

#### VPC Endpoints 要求

ECS Fargate (Private Subnet) 必须具备以下 VPC Endpoints：

| Endpoint | Type | 用途 |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | 拉取容器镜像 |
| `com.amazonaws.<region>.ecr.api` | Interface | 获取 ECR 认证令牌 |
| `com.amazonaws.<region>.s3` | Gateway | ECR 镜像层（经由 S3） |
| `com.amazonaws.<region>.logs` | Interface | 输出到 CloudWatch Logs |
| `com.amazonaws.<region>.sts` | Interface | IAM 角色认证 |
| `com.amazonaws.<region>.sqs` | Interface | 发送 SQS 消息（realtime 模式） |

#### Security Group 设置

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (经由 VPC Endpoints)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (整个 VPC CIDR)
```

#### NFSv3 事件设置

FPolicy 事件需要按协议分别创建：

```bash
# 用于 CIFS (SMB)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# 用于 NFSv3（作为单独的事件创建）
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# 将两个事件都关联到策略
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## SMB (CIFS) 测试步骤（必须有 Active Directory）

### 前提条件（SMB 补充）

- AWS Managed Microsoft AD（或 Self-Managed AD）
- FSx for ONTAP SVM 已加入 AD 域（**创建 SVM 时必须包含 AD 设置**）
- 已创建 CIFS 共享

### SMB 环境搭建步骤

```bash
# 1. 创建 AWS Managed Microsoft AD（20-30 分钟）
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. 创建 FSx for ONTAP SVM（含加入 AD）
# 重要：无法事后向仅支持 NFS 的现有 SVM 添加 CIFS（FSx for ONTAP 的限制）
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. 创建卷（NTFS 安全样式）
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. 创建 CIFS 共享（ONTAP REST API）
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. FPolicy 设置（CIFS 事件）
# Engine: 使用相同的 fpolicy_aws_engine
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy: 相同的配置

# 6. SMB 测试
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. 确认 SQS
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### SMB 特有的注意事项

- **创建 SVM 时必须包含 AD 设置**：在 FSx for ONTAP 中，无法事后向仅支持 NFS 的现有 SVM 添加 CIFS 协议
- **指定 OU**：AWS Managed AD 中使用 `OU=Computers,OU=<domain>,DC=<domain>,DC=local`
- **SMB 端口 445**：仅当 SVM 包含 CIFS 协议时才会开放
- **认证**：使用 AD 用户（`DOMAIN\username`）认证。`fsxadmin` 无法进行 SMB 认证

---

## 相关文档

- [事件驱动 README（快速入门）](../event-driven/README.md)
- [事件驱动架构设计](../event-driven/architecture-design.md)
- [FPolicy 设置参考](../event-driven/fpolicy-configuration-reference.md)
- [FPolicy Server 部署架构](../event-driven/fpolicy-server-deployment-architecture.md)
- [迁移指南](../event-driven/migration-guide.md)
- [ONTAP FPolicy 文档](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## E2E 验证步骤（需要 VPC 内访问）

以下步骤必须在 VPC 内的 EC2 实例上执行。

### 前提条件

- 可以 SSH 登录 VPC 内的 EC2
- 可以 SSH 连接到 FSx for ONTAP SVM 管理端点（<SVM_MGMT_IP>）
- 已知 fsxadmin 密码

### Step 1: 确认 NLB Private IP

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2: ONTAP FPolicy 设置（SVM 管理 CLI）

```bash
# 从 EC2 SSH 连接到 FSx for ONTAP SVM
ssh fsxadmin@<SVM_MGMT_IP>

# 创建外部引擎
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# 定义事件
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# 创建策略
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# 设置范围
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# 启用
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# 确认连接
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3: 创建测试文件

```bash
# 使用 NFSv4.1 挂载（推荐）
# 重要：vers=4 会协商为 NFSv4.2，而 FPolicy 不支持 NFSv4.2
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# 创建测试文件
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4: 确认 FPolicy Server 日志

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

预期的日志：
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5: 确认 SQS 消息

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6: 确认 EventBridge 事件

确认事件已到达 EventBridge 自定义总线 `fsxn-fpolicy-events`。
创建用于测试的 CloudWatch Logs 规则来确认。
