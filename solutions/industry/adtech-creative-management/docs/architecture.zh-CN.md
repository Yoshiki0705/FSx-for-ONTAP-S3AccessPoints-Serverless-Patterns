# UC19: 广告与营销 / 创意素材管理 — 素材编目与品牌合规检查

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | 简体中文 | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["创意素材<br/>.jpeg/.png/.tiff（图像）<br/>.mp4/.mov（视频）<br/>.psd（设计文件）"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 每天 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 内运行<br/>• 检测媒体文件<br/>• 格式 + 大小过滤（上限 5 GB）<br/>• 生成 Manifest"]
        VA["2⃣ Visual Analyzer Lambda<br/>• 通过 S3 AP 获取素材<br/>• Rekognition DetectLabels（80% 置信度阈值）<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• 每个素材最多生成 50 个标签"]
        TC["3⃣ Text Compliance Lambda<br/>• Textract 文本提取（us-east-1 跨区域）<br/>• 加载品牌术语指南 JSON<br/>• Bedrock InvokeModel — 品牌合规检查<br/>• 结果：compliant / non-compliant + 匹配术语列表"]
        RL["4⃣ Report Lambda<br/>• 生成素材目录（JSON + CSV）<br/>• 标记审核违规（requires-review）<br/>• 发送 CloudWatch EMF Metrics<br/>• SNS 通知"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>素材目录（每个素材一条记录）"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>CSV 格式目录"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>审核违规素材列表"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>处理错误记录"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>（检测到审核违规的警报）"]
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
| 项目 | 说明 |
|------|------|
| **来源** | FSx for ONTAP 卷 |
| **文件类型** | .jpeg / .png / .tiff（图像）、.mp4 / .mov（视频）、.psd（设计文件） |
| **访问方式** | S3 Access Point（ListObjectsV2 + GetObject） |
| **过滤策略** | 媒体格式过滤 + 5 GB 大小上限 |

### Processing
| 步骤 | 服务 | 处理内容 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 检测媒体文件、格式和大小过滤、生成 Manifest |
| Visual Analyzer | Lambda + Rekognition | DetectLabels（80% 阈值）、DetectModerationLabels、DetectText、生成标签（最多 50） |
| Text Compliance | Lambda + Textract + Bedrock | 提取文字叠加内容、对照品牌术语指南、判定合规/不合规 |
| Report | Lambda | 生成素材目录（JSON + CSV）、标记审核违规、SNS 通知 |

### Output
| 产出物 | 格式 | 说明 |
|--------------|---------|------|
| 素材目录（JSON） | `reports/{execution-id}/asset-catalog.json` | 所有已处理素材的标签、合规状态、标签 |
| 素材目录（CSV） | `reports/{execution-id}/asset-catalog.csv` | CSV 格式目录（用于 BI 工具集成） |
| 被标记的素材 | `reports/{execution-id}/flagged-assets.json` | 审核违规素材列表（violation_category, confidence, path） |
| 处理错误 | `errors/{execution-id}/{filename}.json` | 文件路径、错误类型、时间戳 |
| SNS 通知 | Email | 检测到审核违规的警报 |

---

## Key Design Decisions

1. **Visual Analyzer 与 Text Compliance 的并行处理** — 图像分析和文本合规检查相互独立。用 Step Functions 的 Map State 并行化以缩短处理时间
2. **Rekognition + Bedrock 的混合分析** — Rekognition 负责定量的标签/审核判定，Bedrock 负责品牌指南合规的语境判断
3. **Cross-Region Textract** — Textract 的部分功能仅在 us-east-1 可用，因此通过 shared/cross_region_client.py 让跨区域调用透明化
4. **审核 80% 阈值** — 在减少误报的同时，把漏掉问题内容的风险降到最低的平衡点
5. **JSON + CSV 双格式输出** — JSON 用于 API 集成，CSV 用于在 BI 工具 / Excel 中审阅
6. **5 GB 文件大小上限** — 考虑了 S3 AP 的 PutObject 限制和 Lambda 内存的实用上限
7. **基于轮询** — S3 AP 没有事件通知，因此通过 EventBridge Scheduler 每日运行

---

## AWS Services Used

| 服务 | 职责 |
|---------|------|
| FSx for ONTAP | 创意素材的存储 |
| S3 Access Points | 对 ONTAP 卷的无服务器访问 |
| EventBridge Scheduler | 每日触发（00:00 UTC） |
| Step Functions | 工作流编排（并行 Map State） |
| Lambda | 计算（Discovery, Visual Analyzer, Text Compliance, Report） |
| Amazon Rekognition | 视觉分析（标签、审核、文字检测） |
| Amazon Textract | 文字叠加内容提取（us-east-1 跨区域） |
| Amazon Bedrock | 品牌指南合规检查推理（Claude / Nova） |
| SNS | 审核违规警报通知 |
| Secrets Manager | ONTAP REST API 凭证管理 |
| CloudWatch + X-Ray | 可观测性（EMF Metrics、追踪） |
