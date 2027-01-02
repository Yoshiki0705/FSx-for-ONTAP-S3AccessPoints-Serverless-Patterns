# UC22: 运输与铁路 — 设备巡检图像分析 / 维护报告管理架构

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | 简体中文 | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["铁路基础设施数据<br/>JPEG/PNG/TIFF（巡检图像：轨道、桥梁、信号设备）<br/>PDF/Excel（维护报告）<br/>按巡检线路和日期整理"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• 在 VPC 内运行<br/>• 检测巡检图像（按线路和日期）<br/>• 检测维护报告（PDF/Excel）<br/>• 生成 Manifest（键、大小、最后更新）"]
        DD["2⃣ Deterioration Detector Lambda<br/>• Rekognition DetectLabels<br/>  - 标准阈值：80%<br/>  - ⚠ 安全关键阈值：60%<br/>（桥梁、信号、钢轨接头）<br/>• 检测劣化指标（裂纹、锈蚀、位移）<br/>• Bedrock 严重程度分类<br/>（critical/major/minor/observation）<br/>• < 90% → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Maintenance Extractor Lambda<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• 提取维修历史<br/>（安装日期、最后维修日期、部件使用年限、更换计划）<br/>• Comprehend 实体提取"]
        RL["4⃣ Report Lambda<br/>• 12 个月劣化趋势分析<br/>• 维护优先级排序<br/>（按严重程度等级 × 部件使用年限）<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>12 个月劣化趋势"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>维护优先级排序"]
        REVIEW["reports/{date}/human-review-queue.json<br/>等待人工复核的队列"]
        ERR["errors/{date}/"]
    end

    DATA --> ALIAS --> DISC
    DISC --> DD
    DISC --> ME
    DD --> RL
    ME --> RL
    RL --> TREND
    RL --> PRIOR
    RL --> REVIEW
    RL --> ERR
```

---

## Safety-Critical Design

### 双阈值架构

```mermaid
graph TD
    IMG[巡检图像] --> CAT{判定基础设施类别}
    CAT -->|标准| STD[Rekognition ≥ 80%]
    CAT -->|安全关键<br/>桥梁/信号/钢轨接头| SAFE[Rekognition ≥ 60%]
    STD --> CLASS[Bedrock 严重程度分类]
    SAFE --> CLASS
    CLASS --> CONF{置信度 < 90%?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[自动记录]
```

### 低分辨率图像处理

- 分辨率 < 1024×768 像素：标记 `requires-reinspection`
- 记录质量指标：实际分辨率、文件大小、分析所需的最低分辨率

---

## Key Design Decisions

1. **双阈值** — 用安全关键基础设施（60%）与标准基础设施（80%）区分检测灵敏度
2. **强制人工复核** — 低于 90% 的检测全部由工程师复核。把假阴性风险降到最低
3. **12 个月趋势分析** — 通过可视化随时间变化的劣化模式，支持预防性维护计划
4. **严重程度 × 部件使用年限** — 优先级排序的双轴评估
5. **Cross-Region Textract** — 为准确解析维护报告而使用 us-east-1
6. **错误隔离** — 单张图像处理失败不会使整个批处理停止

---

## AWS Services Used

| 服务 | 职责 |
|---------|------|
| FSx for ONTAP | 巡检图像和维护报告的存储 |
| S3 Access Points | 对 ONTAP 卷的无服务器访问 |
| Amazon Rekognition | 劣化指标检测（双阈值） |
| Amazon Bedrock | 严重程度分类（4 级） |
| Amazon Textract | 维护报告解析（Cross-Region us-east-1） |
| Amazon Comprehend | 实体提取 |
| Step Functions | 工作流编排 |
| EventBridge Scheduler | 每日触发 |
| SNS | Critical 警报通知 |
| CloudWatch + X-Ray | 可观测性 |
