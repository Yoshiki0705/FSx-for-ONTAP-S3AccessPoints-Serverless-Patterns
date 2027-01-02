# 智慧城市 — 地理空间数据分析流水线 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | 简体中文 | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

地方政府在城市规划、灾害应对和基础设施维护中越来越多地使用 GIS 数据，但分析以 ArcGIS / QGIS 等专业软件为中心，难以自动化。本演示用 FSx for ONTAP S3 AP + 无服务器，自动化 CRS 归一化、土地利用分类、灾害风险评估，以及用 Bedrock 生成城市规划报告。分析人员可以直接使用文件服务器上的 GIS 数据，并借助 AI 实现高级地理空间分析。

## Target Audience & Persona

| 项目 | 内容 |
|------|------|
| **用例 ID** | UC17 |
| **行业** | 智慧城市 / 地方政府 |
| **主要角色** | 地方政府城市规划负责人 / 智慧城市推进室 |
| **职责** | 制定城市规划、评估灾害风险、规划基础设施更新 |
| **挑战** | GIS 分析专业性强，编制城市规划报告耗时 |
| **期望成果** | 通过 AI 的自动风险评估和 Bedrock 报告生成，快速推进数据驱动的城市规划 |
| **技术水平** | 掌握 GIS 工具（QGIS 等）的基本操作，云为初级水平 |

## Demo Scenario

```mermaid
graph LR
    A[航拍照片/GIS 数据] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 工作流]
    C --> D[Preprocessing<br/>CRS 归一化]
    D --> E[Land Use<br/>土地利用分类]
    E --> F[Infrastructure<br/>基础设施评估]
    F --> G[Risk Map<br/>灾害风险计算]
    G --> H[Report Generation<br/>Bedrock]
    H --> I[S3 输出存储桶]
    E --> J[DynamoDB<br/>landuse-history]
    G --> K[SNS 通知]
```

**工作流概览**：

1. 把航拍照片（GeoTIFF）放到 FSx for ONTAP 卷上（通过 S3 AP 访问）
2. 通过 CRS（坐标参考系）归一化统一混杂的数据源
3. 土地利用分类（住宅、商业、农地、森林等）
4. 基础设施状态评估
5. 计算洪水、地震、山体滑坡的灾害风险评分
6. 用 Bedrock（Nova Lite）自动生成城市规划报告（Markdown）
7. 把土地利用历史按时间序列保存到 DynamoDB

## 分步部署与验证步骤

### Step 1: 确认前提条件

请确认已具备以下环境：

- AWS 账户、ap-northeast-1 区域
- 已配置 FSx for ONTAP + S3 Access Point
- 启用 Bedrock Nova Lite v1:0 模型（在 Bedrock 控制台启用模型访问）
- 已安装 AWS CLI v2
- 适当的 IAM 权限（CloudFormation、Step Functions、S3、Lambda、Bedrock）

```bash
# 确认 AWS CLI
aws --version
aws sts get-caller-identity

# 确认 Bedrock 模型访问
aws bedrock list-foundation-models \
  --query "modelSummaries[?modelId=='amazon.nova-lite-v1:0'].modelId" \
  --output text

# 确认 S3 Access Point 的连通性
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 克隆仓库并切换目录

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/smart-city-geospatial
```

### Step 3: 放置测试用示例数据

```bash
# 上传示例航拍照片（仙台市的一角）
aws s3 cp sendai_district.tif \
  s3://<s3-ap-arn>/gis/2026/05/sendai.tif
```

### Step 4: SAM 构建与部署

```bash
# 前提：需要 AWS SAM CLI。sam build 会自动打包代码和共享层。
sam build

sam deploy \
  --stack-name fsxn-uc17-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    BedrockModelId=amazon.nova-lite-v1:0 \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

部署大约需要 5 分钟。请在 CloudFormation 控制台确认堆栈状态变为 `CREATE_COMPLETE`。

### Step 5: 手动运行工作流

```bash
# 运行 Step Functions
aws stepfunctions start-execution \
  --state-machine-arn <uc17-StateMachineArn> \
  --input '{}'
```

- 在 AWS 控制台确认 Step Functions 图（Preprocessing → LandUse → Infrastructure → RiskMap → ReportGeneration）
- 确认到 SUCCEEDED 的运行时间（通常 3-5 分钟，包含 Bedrock 报告生成）

### Step 6: 确认输出结果

```bash
# CRS 归一化元数据
aws s3 ls s3://<output-bucket>/preprocessed/

# 土地利用分类结果
aws s3 ls s3://<output-bucket>/landuse/

# 灾害风险图
aws s3 ls s3://<output-bucket>/risk-maps/

# Bedrock 生成的报告
aws s3 ls s3://<output-bucket>/reports/
```

输出结构：
- `preprocessed/gis/2026/05/sendai.tif.metadata.json`（CRS 信息）
- `landuse/gis/2026/05/sendai.tif.json`（土地利用分布）
- `risk-maps/gis/2026/05/sendai.tif.json`（灾害风险评分）
- `reports/2026/05/10/gis/2026/05/sendai.tif.md`（Bedrock 生成的报告）

补充确认：
- 在 DynamoDB `landuse-history` 表中确认时间序列变化
- 显示 Bedrock 生成报告的 Markdown
- 可视化洪水、地震、山体滑坡的风险评分（CRITICAL/HIGH/MEDIUM/LOW）

## 验证检查清单

| # | 验证项目 | 预期结果 | 确认方法 |
|---|----------|----------|----------|
| 1 | 创建 CloudFormation 堆栈 | `CREATE_COMPLETE` | AWS 控制台 |
| 2 | 运行 Step Functions | `SUCCEEDED` | 运行历史 |
| 3 | CRS 归一化 | `preprocessed/` 下有 metadata.json | S3 存储桶 |
| 4 | 土地利用分类 | `landuse/` 下有 JSON | S3 存储桶 |
| 5 | 生成风险图 | `risk-maps/` 下有 JSON（含评分） | S3 存储桶 |
| 6 | Bedrock 报告 | `reports/` 下有 .md 文件 | S3 存储桶 |
| 7 | 土地利用历史 | DynamoDB 中新增记录 | DynamoDB 控制台 |
| 8 | 风险警报通知 | 收到 SNS 邮件（CRITICAL/HIGH 时） | 确认邮件 |

## 常见问题与解答

**Q. CRS 转换会真正执行吗？**
A. 只有部署了 rasterio / pyproj Layer 时才会执行。通过 `PYPROJ_AVAILABLE` 检查进行回退。

**Q. 选择 Bedrock 模型的标准是什么？**
A. Nova Lite 在成本和精度之间比较均衡。需要长文时推荐 Claude Sonnet。
A. Nova Lite 生成日语报告的成本效率高。Claude 3 Haiku 是精度优先时的替代方案。

**Q. 如何与 Amazon Location Service 联动？**
A. 计划将来与 Location Service 的 Geofence / Tracker 集成，进行实时位置信息分析。

**Q. 能处理点云数据（LAS）吗？**
A. 正式运行时部署 LAS Layer 即可。当前原型只支持 GeoTIFF。

**Q. 风险评分的计算公式是什么？**
A. 由洪水（河流距离、海拔）、地震（活动断层距离、地基类型）和山体滑坡（坡度、降水量）组成的综合评分。

## 故障排查

| 症状 | 原因 | 解决方法 |
|------|------|--------|
| Bedrock 返回 `AccessDeniedException` | 未启用模型访问 | 在 Bedrock 控制台启用 `amazon.nova-lite-v1:0` 的模型访问 |
| CRS 归一化被跳过 | 未部署 rasterio / pyproj Lambda Layer | 以 `PYPROJ_AVAILABLE=false` 的回退模式运行（CRS 保持原样） |
| S3 AP 返回 `AccessDenied` | IAM 策略的 ARN 格式不正确 | 使用 `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 格式 |
| Bedrock 报告为空 | 输入令牌不足 | 确认 landuse / risk-maps 的输出已正常生成 |
| DynamoDB 中没有历史记录 | LandUse Lambda 出错 | 在 CloudWatch Logs 中确认 Lambda 运行日志 |
| Step Functions 超时 | Bedrock 响应慢 | 把 Lambda 超时设置为 300 秒以上 |
| 部署时出现 `ROLLBACK_COMPLETE` | Bedrock 模型 ID 指定错误 | 准确指定 `BedrockModelId=amazon.nova-lite-v1:0` |

> 部署或运行遇到问题时，请参阅通用的[部署指南](../../../../docs/en/deployment-guide.md#troubleshooting)。
> 其中除了常见的部署错误，还按症状整理了“运行成功但结果为空”一类的症状。

---

## 输出位置：可通过 OutputDestination 选择 (Pattern B)

UC17 smart-city-geospatial 自 2026-05-11 的更新起支持 `OutputDestination` 参数
（参见 `docs/output-destination-patterns.md`）。

**目标工作负载**：CRS 归一化元数据 / 土地利用分类 / 基础设施评估 / 风险图 / Bedrock 生成的报告

**两种模式**：

### STANDARD_S3（默认，与以往相同）
创建新的 S3 存储桶（`${AWS::StackName}-output-${AWS::AccountId}`），
把 AI 产出物写入其中。只有 Discovery Lambda 的 manifest 会写入 S3 Access Point
（与以往相同）。

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... （其他必需参数）
```

### FSXN_S3AP（"no data movement" 模式）
把 CRS 归一化元数据、土地利用分类结果、基础设施评估、风险图以及 Bedrock 生成的
城市规划报告（Markdown），通过 FSx for ONTAP S3 Access Point 写回与原始 GIS 数据
**同一个 FSx for ONTAP 卷**。
城市规划负责人可以在 SMB/NFS 的现有目录结构中直接查看 AI 产出物。
不会创建标准 S3 存储桶。

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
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
- Bedrock 报告以 Markdown（`text/markdown; charset=utf-8`）写出，因此可在 SMB/NFS
  客户端的文本编辑器中直接查看
- 由 AWS 规格带来的限制，请参阅
  [项目 README](../README.zh-CN.md)
  和 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)

---

## 清理

演示结束后，请按以下步骤删除资源：

```bash
# 删除 CloudFormation 堆栈
aws cloudformation delete-stack \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# 等待删除完成
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# 手动删除 S3 输出存储桶（存储桶不为空时）
aws s3 rb s3://fsxn-uc17-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc17-demo/step-functions-graph-succeeded.png)

![S3 输出存储桶](../../../../docs/screenshots/masked/uc17-demo/s3-output-bucket.png)

![DynamoDB landuse_history 表](../../../../docs/screenshots/masked/uc17-demo/dynamodb-landuse-history-table.png)

### 重新验证时的 UI/UX 目标画面（推荐截图清单）

- S3 输出存储桶（tiles/、land-use/、change-detection/、risk-maps/、reports/）
- Bedrock 生成的城市规划报告（Markdown 预览）
- DynamoDB landuse_history 表（土地利用分类历史）
- 风险图 JSON 预览（CRITICAL/HIGH/MEDIUM/LOW 分类）
- FSx for ONTAP 卷上的 AI 产出物（FSXN_S3AP 模式时 — 可通过 SMB/NFS 查看的 Markdown 报告）

### 截图指南

1. **事前准备**：
   - 用 `bash scripts/verify_phase7_prerequisites.sh` 确认前提（是否有共用 VPC/S3 AP）
   - 用 `UC=smart-city-geospatial bash scripts/package_generic_uc.sh` 打包 Lambda
   - 用 `bash scripts/deploy_generic_ucs.sh UC17` 部署

2. **放置示例数据**：
   - 通过 S3 AP Alias 在 `gis/` 前缀下上传示例 GeoTIFF
   - 启动 Step Functions `fsxn-smart-city-geospatial-demo-workflow`（输入 `{}`）

3. **截图**（关闭 CloudShell 和终端，浏览器右上角的用户名涂黑）：
   - S3 输出存储桶 `fsxn-smart-city-geospatial-demo-output-<account>` 总览
   - 在浏览器中预览 Bedrock 报告的 Markdown
   - DynamoDB landuse_history 表的项目列表
   - 确认风险图 JSON 的结构

4. **打码处理**：
   - 用 `python3 scripts/mask_uc_demos.py smart-city-geospatial-demo` 自动打码
   - 按 `docs/screenshots/MASK_GUIDE.md` 视需要追加打码

5. **清理**：
   - 用 `bash scripts/cleanup_generic_ucs.sh UC17` 删除
   - VPC Lambda ENI 释放需要 15-30 分钟（AWS 规格）
