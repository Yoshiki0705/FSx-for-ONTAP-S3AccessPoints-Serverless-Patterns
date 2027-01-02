# 国防与航天 — 卫星图像分析流水线 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

卫星图像数据（Sentinel、Landsat、商用 SAR）不断增加，传统 NAS 基于复制的工作流在时间和成本上成为难题。本演示展示基于 FSx for ONTAP S3 Access Point 的 zero-copy 架构，以及用 Step Functions 自动化卫星图像切片、目标检测、变化检测和 Geo enrichment 的流水线。通过与 NTFS ACL 联动，在保持安全性的同时实现无服务器处理。

## Target Audience & Persona

| 项目 | 内容 |
|------|------|
| **用例 ID** | UC15 |
| **行业** | 国防与航天 |
| **主要角色** | 国防部图像情报分析官 / 空间态势监视负责人 |
| **职责** | 获取和分析卫星图像，编制变化检测报告 |
| **挑战** | 大量卫星图像靠人工处理，时效性和覆盖面都有局限 |
| **期望成果** | 通过 AI/ML 的自动目标检测和变化检测，把分析周期从数小时缩短到数分钟 |
| **技术水平** | 熟练使用 GIS 工具，云基础设施为基础水平 |

## Demo Scenario

```mermaid
graph LR
    A[获取卫星图像] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 工作流]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[SNS 通知]
    F --> K[S3 输出存储桶]
    G --> L[DynamoDB 变化历史]
```

**工作流概览**：

1. 把卫星图像（GeoTIFF）放到 FSx for ONTAP 卷上（可通过 S3 AP 访问）
2. Step Functions 自动发现并切片图像
3. 根据图像大小，用 Rekognition（< 5MB）或 SageMaker（≥ 5MB）检测目标
4. 用基于 geohash 的变化检测与过去的图像比较
5. 生成带坐标信息的 enriched 检测结果
6. 检测到异常时通过 SNS 发送警报通知

## 分步部署与验证步骤

### Step 1: 确认前提条件

请确认已具备以下环境：

- AWS 账户、ap-northeast-1 区域
- 已配置 FSx for ONTAP + S3 Access Point
- 已部署 `defense-satellite/template-deploy.yaml`（`EnableSageMaker=false`）
- 已安装 AWS CLI v2
- 适当的 IAM 权限（CloudFormation、Step Functions、S3、Lambda、Rekognition）

```bash
# 确认 AWS CLI
aws --version
aws sts get-caller-identity

# 确认 S3 Access Point 的连通性
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 克隆仓库并切换目录

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3: 放置测试用示例数据

```bash
# 通过 S3 Access Point 上传示例 GeoTIFF
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4: SAM 构建与部署

```bash
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

部署大约需要 5 分钟。请在 CloudFormation 控制台确认堆栈状态变为 `CREATE_COMPLETE`。

### Step 5: 手动运行工作流

```bash
# 运行 Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- 在 AWS 控制台确认 Step Functions 图（Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration）
- 确认到 SUCCEEDED 的运行时间（通常 2-3 分钟）

### Step 6: 确认输出结果

确认 S3 输出存储桶的层级：

```bash
# 切片结果
aws s3 ls s3://<output-bucket>/tiles/

# 目标检测结果
aws s3 ls s3://<output-bucket>/detections/

# Geo enriched 结果
aws s3 ls s3://<output-bucket>/enriched/
```

输出结构：
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

补充确认：
- 在 CloudWatch Logs 中确认 EMF 指标
- 在 DynamoDB `change-history` 表中确认变化检测历史
- 确认收到 SNS 通知邮件

## 验证检查清单

| # | 验证项目 | 预期结果 | 确认方法 |
|---|----------|----------|----------|
| 1 | 创建 CloudFormation 堆栈 | `CREATE_COMPLETE` | AWS 控制台 |
| 2 | 运行 Step Functions | `SUCCEEDED` | 运行历史 |
| 3 | 切片输出 | `tiles/` 下有 metadata.json | S3 存储桶 |
| 4 | 目标检测输出 | `detections/` 下有 JSON | S3 存储桶 |
| 5 | Geo enrichment 输出 | `enriched/` 下有 JSON | S3 存储桶 |
| 6 | 变化检测历史 | DynamoDB 中新增记录 | DynamoDB 控制台 |
| 7 | 警报通知 | 收到 SNS 邮件 | 确认邮件 |
| 8 | EMF 指标 | CloudWatch 中有自定义指标 | CloudWatch 控制台 |

## 常见问题与解答

**Q. SAR 数据（Sentinel-1 的 HDF5）如何处理？**
A. 在 Discovery Lambda 中归类为 `image_type=sar`，Tiling 可用 HDF5 解析器实现（rasterio 或 h5py）。Object Detection 需要专用的 SAR 分析模型（SageMaker）。

**Q. 图像大小阈值（5MB）的依据是什么？**
A. 这是 Rekognition DetectLabels API 的 Bytes 参数上限。通过 S3 可到 15MB。原型采用了 Bytes 路径。

**Q. 变化检测的精度如何？**
A. 当前实现是基于 bbox 面积的简易比较。正式运行时建议使用 SageMaker 的语义分割。

**Q. 可以迁移到 GovCloud 吗？**
A. 同一模板把 `ap-northeast-1` 改为 `us-gov-west-1` 即可。支持 DoD CC SRG、CSfC、FedRAMP。

**Q. 成本优化的要点是什么？**
A. SageMaker Endpoint 只在实际运行时启用（`EnableSageMaker=true`）。开发和演示时只用 Rekognition 就足够。

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Step Functions 为 `FAILED` | Lambda 超时 | 增加 Lambda 内存和超时值。VPC Lambda 可能在等待创建 ENI |
| S3 AP 返回 `AccessDenied` | IAM 策略的 Resource ARN 格式不正确 | 使用 `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 格式 |
| Rekognition 返回 `ImageTooLargeException` | 图像超过 5MB | 用 `EnableSageMaker=true` 重新部署，或通过 S3 使用 DetectLabels |
| DynamoDB 中没有变化检测记录 | 首次运行没有可比较的对象 | 第二次运行时变化检测才会生效（首次创建基线） |
| 收不到 SNS 通知 | 邮件订阅尚未确认 | 批准 SNS 订阅的确认邮件 |
| 部署时出现 `ROLLBACK_COMPLETE` | 参数不足或权限不足 | 在 CloudFormation 事件中确认错误详情 |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## 输出位置：可通过 OutputDestination 选择 (Pattern B)

UC15 defense-satellite 自 2026-05-11 的更新起支持 `OutputDestination` 参数
（参见 `docs/output-destination-patterns.md`）。

**目标工作负载**：卫星图像切片 / 目标检测 / Geo enrichment

**两种模式**：

### STANDARD_S3（默认，与以往相同）
创建新的 S3 存储桶（`${AWS::StackName}-output-${AWS::AccountId}`），
把 AI 产出物写入其中。只有 Discovery Lambda 的 manifest 会写入 S3 Access Point
（与以往相同）。

```bash
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... （其他必需参数）
```

### FSXN_S3AP（"no data movement" 模式）
把切片 metadata、目标检测 JSON 和 Geo enrichment 后的检测结果，通过 FSx for ONTAP S3 Access Point
写回与原始卫星图像**同一个 FSx for ONTAP 卷**。
分析人员可以在 SMB/NFS 的现有目录结构中直接查看 AI 产出物。
不会创建标准 S3 存储桶。

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... （其他必需参数）
```

**注意事项**：

- 强烈建议指定 `S3AccessPointName`（Alias 形式和 ARN 形式都要在 IAM 中允许）
- 对象大小上限为 50 GB（AWS 规格）。单次 PutObject 最大 5 GB，因此超过 5 GB 必须使用分段上传
- ChangeDetection Lambda 只使用 DynamoDB，因此不受 `OutputDestination` 影响
- AlertGeneration Lambda 只使用 SNS，因此不受 `OutputDestination` 影响
- 由 AWS 规格带来的限制，请参阅
  [项目 README](../README.zh-CN.md)
  和 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## 清理

演示结束后，请按以下步骤删除资源：

```bash
# 删除 CloudFormation 堆栈
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# 等待删除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# 手动删除 S3 输出存储桶（存储桶不为空时）
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
```

> **注意**：VPC Lambda 的 ENI 释放可能需要 15-30 分钟（AWS 规格）。如果出现 `DELETE_FAILED`，请几分钟后重试。

---

## 已验证的 UI/UX 截图

与 Phase 7 UC15/16/17 及 UC6/11/14 的演示采用相同方针，以**最终用户在日常工作中实际
看到的 UI/UX 画面**为对象。面向技术人员的视图（Step Functions 图、CloudFormation
堆栈事件等）汇总在 `docs/verification-results-*.md` 中。

### 本用例的验证状态

- ✅ **E2E 验证**：SUCCEEDED（Phase 7 Extended Round，commit b77fc3b）
- 📸 **UI/UX 截图**：✅ 已完成（Phase 8 Theme D，commit d7ebabd）

### 现有截图（Phase 7 验证时）

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![S3 输出存储桶](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![S3 Enriched 输出](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![DynamoDB 变更历史表](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![SNS 通知主题](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### 重新验证时的 UI/UX 目标画面（推荐截图清单）

- S3 输出存储桶（detections/、geo-enriched/、alerts/）
- Rekognition 卫星图像目标检测结果的 JSON 预览
- GeoEnrichment 带坐标的检测结果
- SNS 警报通知邮件
- FSx for ONTAP 卷上的 AI 产出物（FSXN_S3AP 模式时）

### 截图指南

1. **事前准备**：
   - 用 `bash scripts/verify_phase7_prerequisites.sh` 确认前提（是否有共用 VPC/S3 AP）
   - 用 `UC=defense-satellite bash scripts/package_generic_uc.sh` 打包 Lambda
   - 用 `bash scripts/deploy_generic_ucs.sh UC15` 部署

2. **放置示例数据**：
   - 通过 S3 AP Alias 在 `satellite-imagery/` 前缀下上传示例 GeoTIFF
   - 启动 Step Functions `fsxn-defense-satellite-demo-workflow`（输入 `{}`）

3. **截图**（关闭 CloudShell 和终端，浏览器右上角的用户名涂黑）：
   - S3 输出存储桶 `fsxn-defense-satellite-demo-output-<account>` 总览
   - AI/ML 输出 JSON 的预览（detections、geo-enriched）
   - SNS 邮件通知（来自 AlertGeneration 的通知）

4. **打码处理**：
   - 用 `python3 scripts/mask_uc_demos.py defense-satellite-demo` 自动打码
   - 按 `docs/screenshots/MASK_GUIDE.md` 视需要追加打码

5. **清理**：
   - 用 `bash scripts/cleanup_generic_ucs.sh UC15` 删除
   - VPC Lambda ENI 释放需要 15-30 分钟（AWS 规格）
