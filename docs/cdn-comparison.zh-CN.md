# CDN / 边缘分发集成对比 — 从 FSx for ONTAP S3 Access Points 分发

🌐 **Language / 言語**: [日本語](cdn-comparison.md) | [English](cdn-comparison.en.md) | [한국어](cdn-comparison.ko.md) | 简体中文 | [繁體中文](cdn-comparison.zh-TW.md) | [Français](cdn-comparison.fr.md) | [Deutsch](cdn-comparison.de.md) | [Español](cdn-comparison.es.md)

## 0. 范围

整理从 FSx for ONTAP S3 Access Points（S3 AP）上的数据通过 CDN/边缘网络分发时的**技术可行性**的参考资料。
本文档**不**进行厂商优劣对比、价格/性能对比或营销主张。仅讨论针对 FSx for ONTAP S3 AP 的约束，**哪些可实现、
哪些不可实现、哪些需验证**。分发厂商选型由客户结合本文档范围之外的因素（合同·SLA·运维体系·区域要求等）判断。

## 1. 决定分发设计的 S3 AP 约束

| 约束 | 内容 | 对分发的影响 |
|------|------|------------|
| 强制 Block Public Access（不可禁用） | 默认开启·不可变更 | 无认证的公开源不可用；需源认证 |
| 源认证为 SigV4（IAM） | 由 IAM / AP 策略评估 | CDN 回源请求须用 AWS SigV4 签名 |
| 双层授权（AWS + ONTAP） | 先 IAM 再 ONTAP 文件身份（UNIX UID / Windows AD） | 分发对象限于 ONTAP 身份可读范围 |
| 支持 Presigned URL（2026-09 已更正） | 公开文档已支持 | 面向观众仍用 CDN 原生令牌：Presigned URL 直接指向接入点端点，会绕过 CDN |
| NetworkOrigin（Internet/VPC，不可变更） | CDN 从托管/外部网络访问 | CDN 集成需 **Internet origin** |
| 对象大小上限 50 GB | 单次 PUT 限制为 5 GB | 超过 5 GB 的写回需分段上传 |

## 2. 集成机制（厂商中立）
将 S3 AP 连接到分发网络的方式，在技术上分为以下四类。

### M1：原生 SigV4 回源拉取（CDN 直接获取 S3 AP）
```
观看者 → CDN Edge ──(SigV4 签名)──> S3 AP (Internet origin) → FSx for ONTAP
```

- 适用于 CDN **内置**在缓存未命中时用 AWS SigV4 对回源请求签名的能力的情况。
- **可实现**：无需移动数据，直接分发 FSx for ONTAP 上的成果物。
- **不可实现 / 需验证**：S3 AP 与标准 S3 存储桶的**寻址方式（`accesspoint alias` 主机名）不同**。
  各 CDN 的 SigV4 实现能否针对 AP alias 主机 + 区域 + `s3` 服务名的组合正确签名，
  **需要实机验证**（标准存储桶上的实绩不能自动适用于 AP）。

### M2：通过边缘计算进行 SigV4 签名
```
观看者 → CDN Edge（在 Worker/Compute 中进行 SigV4 签名）→ S3 AP → FSx for ONTAP
```

- 当 CDN 没有内置回源签名时，在边缘运行环境中自行实现 SigV4。
- **可实现**：即使 CDN 没有原生回源签名，也能实现等同于 M1 的效果，并完全掌控签名逻辑。
- **不可实现 / 需验证**：需要自行维护签名实现、密钥管理和缓存键设计。
  如何向边缘提供 AWS 凭证（避免长期密钥、使用短期凭证）是设计课题。

### M3：发布到 CDN 原生的 S3 兼容存储（Push）
```
FSx for ONTAP ─(S3 AP 读取)→ 处理 ─push→ CDN 侧 S3 兼容存储 → CDN Edge → 观看者
```

- 将 FSx for ONTAP 保留为主数据，**仅把已批准、已转码的成果物**写出到 CDN 的对象存储。
- **可实现**：**规避** S3 AP 的回源认证问题。与 CDN 无关。主数据与分发层可以物理隔离。
- **不可实现 / 需验证**：分发存储是 FSx for ONTAP 的副本，需要设计同步延迟、一致性和双重保管。
  不适合有实时性要求的分发。

### M4：通过自管 SigV4 签名代理形成通用 HTTP 源站
```
观看者 → CDN Edge → 签名代理（附加 SigV4）→ S3 AP → FSx for ONTAP
```

- 即使 CDN 既没有 SigV4 回源签名也没有边缘计算，只要把执行签名的中间层（Lambda + Function URL / ALB 等）
  作为源站，也可以集成。
- **可实现**：几乎所有 CDN 都能实现等同于 M1 的效果。
- **不可实现 / 需验证**：中间层会成为单点故障和扩缩容对象。代理需要自己的可用性设计。

> **适用于所有机制**：不要把 S3 预签名 URL 交给观看者。自 2026-09 的文档更正起它已受支持，
> 但该 URL 直接指向访问点，观看者使用它会绕过 CDN、缓存和边缘授权。
> 观看者认证请使用各 CDN 原生的令牌 / 签名 URL 机制实现。
> 此外，公开分发不经过 ONTAP NFS/SMB ACL，因此**分发对象仅限于已批准的成果物**（见第 4 节）。

---

## 2.5 性能与吞吐量考量（存储设计）
CDN 集成会影响 FSx for ONTAP 的共享吞吐量设计。需要了解各分发机制的读取负载特征。

| 考量点 | ORIGIN_PULL (M1/M2/M4) | PUBLISH_PUSH (M3) |
|--------|------------------------|-------------------|
| FSx for ONTAP 读取负载 | 每次缓存未命中时产生（持续） | 仅在首次复制时产生（稳态为零） |
| 缓存击穿（cache stampede） | 并发回源获取可能集中到 FSx for ONTAP | 由分发存储吸收（与 FSx for ONTAP 无关） |
| 与业务 NFS/SMB 的带宽争用 | 有（S3 AP/NFS/SMB 共享吞吐量） | 仅在首次复制时 |
| 大体积媒体的部分获取 | Range GET 有效（取决于 CDN→S3 AP 的 Range 支持） | 取决于分发存储的 Range 分发 |

### 可实现内容 / 设计注意事项（基于事实）
- FSx for ONTAP 的预置吞吐量由 NFS/SMB/S3 AP 共享。ORIGIN_PULL 的回源获取与业务工作负载分享带宽，
  因此需要**估算缓存未命中率和并发连接数**。
- CDN 侧的 **Origin Shield / 较高 TTL / 分层缓存** 可以减少回源获取次数（各 CDN 的功能）。
- 可以选择使用 **FlexCache**，将分发读取用的缓存卷与业务卷分离
  （ONTAP 原生，详见 FlexCache 模式集）。这是根据需求和成本做出的设计判断。
- PUBLISH_PUSH 在首次复制之后的稳态分发中不产生 FSx for ONTAP 读取，因此对业务工作负载的影响较小。

> 所有定量值都取决于 FSx for ONTAP 配置（吞吐量容量）、文件大小和缓存命中率，
> 因此**生产环境估算必须基于实测**（不要把一般性说明当作特定环境的数值提出）。

## 2.6 成本考量（定性）
| 机制 | 主要成本要素 |
|------|--------------|
| ORIGIN_PULL | FSx 读取（缓存未命中部分）+ AWS 数据传出（S3 AP → CDN）+ CDN 分发费用 |
| PUBLISH_PUSH | 分发存储的存储费（仅已批准成果物）+ 首次复制的传输 + CDN 分发费用 |

> 以上是**成本要素的定性整理**，并非金额。实际成本取决于流量、对象大小、缓存命中率和各厂商的最新价格。
> 请用实际流量预测和最新价格计算，不要把示例运行的成本外推到生产环境。

## 3. 各分发网络的机制支持（基于事实）

○ = 有官方功能 / △ = 有条件·自实现 / − = 无该功能 / TBV = 需 S3 AP 专属验证。

| 分发网 | M1 原生 SigV4 回源 | M2 边缘签名 | M3 自有 S3 兼容存储 | 观众令牌 | S3 AP 专属 TBV |
|--------|:---:|:---:|:---:|---|---|
| Amazon CloudFront | ○ OAC (SigV4) | △ Lambda@Edge / Functions | （到标准 S3） | CloudFront 签名 URL/Cookie | **有实绩**（AWS 官方教程展示 S3 AP + OAC） |
| Akamai | ○ Cloud Access Manager（AWS 签名） | △ EdgeWorkers | ○ NetStorage / Object Storage | Akamai Token Auth | AP alias 主机上的签名 TBV |
| Fastly | ○ 对 S3 兼容私有源用 SigV4 | △ Compute | ○ Fastly Object Storage | Fastly 签名 URL | AP alias 上的 SigV4 TBV |
| Cloudflare | −（代理本身不内置 SigV4） | ○ 用 Workers 做 SigV4 签名 | ○ R2（S3 兼容） | Cloudflare 签名 URL | Workers 签名 + AP alias TBV |
| Bunny.net | △ S3 回源（AWS S3 源类型） | − | ○ Bunny Storage（S3 兼容 API，beta） | Pull Zone 令牌认证 | AP alias 上的签名 TBV |
| Google Cloud CDN / Media CDN | ○ private S3 兼容源 SigV4 认证 | △ Media CDN 路由 | （GCS / 任意 S3 兼容） | Media CDN 签名 URL/Cookie | 跨云 egress + AP alias TBV |

### 不列入表格/作注释
- **Azure Front Door / Azure CDN**：同一机制（M1/M4）可能适用·TBV。非主要范围。
- **Gcore**：S3 兼容对象存储 + 存储作源（M3）。非主要范围。
- **Edgio（原 Limelight / Edgecast）**：**2025-01-15 停止 CDN 业务**，资产大部分由 Akamai 取得。
  **非在运选项** — 排除。

> 出处为各家公开文档（CloudFront OAC、Akamai Cloud Access Manager、Fastly S3 兼容私有源、Cloudflare
> Workers/R2、Bunny Storage、Google Media CDN）。均为针对**标准 S3 兼容桶**的描述；在 FSx for ONTAP S3 AP
> accesspoint alias 上的行为为 TBV。

## 4. 安全固定要求（机制通用）

1. 公开分发绕过 NFS/SMB ACL — **仅分发已批准成品**。不将受 ACL 控制的主数据直接送入分发层。
2. 分离主数据（受 ACL 控制·机密）与分发成品（公开/准公开）。M3 使该分离结构上自然。
3. 观众认证用 CDN 原生令牌机制（不要把 S3 Presigned URL 交给观众：会绕过 CDN）。
4. 最小权限源凭证；不在边缘放置长期密钥，优先短期凭证。
5. 分发日志：将日志写回 FSx 时，将观众 PII 处理纳入设计。
6. **分发批准追踪**：记录哪个对象由谁在何时批准为公开分发。批准人未记录的对象不阻断，而以 `unrecorded` **可视化**。
7. **数据驻留 / 地域限制**：CDN 全球分发。不可出区的数据应从批准对象排除，或用 geo-blocking 控制；
   批准流程纳入驻留判定。

### 4.1 证据分类
- **公开证据**：第 3 节各分发网功能 — 基于公开文档、**时点相关**，采用前以最新信息再确认。
- **需验证（本项目）**：针对 FSx for ONTAP S3 AP accesspoint alias 的各 CDN SigV4 源签名实际行为。

## 5. 可行性小结

| 问题 | 回答 |
|------|------|
| 能否将 S3 AP 作为无认证的 CDN 源公开 | **否**（强制 BPA） |
| 能否从 S3 AP 经 CDN 直接分发 | **有条件可以** — 支持/实现 SigV4 时 M1/M2。AP alias 签名为 TBV |
| 没有 SigV4 的 CDN 能否分发 | **可以** — M3（推送）或 M4（签名代理） |
| 观众能否用 S3 Presigned URL | **不建议** — 会绕过 CDN。用 CDN 原生令牌 |
| 分发时能否强制 ONTAP ACL | **否** — 以"仅分发已批准成品" + 追踪保障 |
| 验证风险最低的首选 | **M3（推送）** — 规避源认证，厂商中立，便于 DemoMode |

> **Governance Caveat**：本资料为技术参考信息。各家功能会更新，采用前请以最新官方文档再确认。针对 S3 AP
> accesspoint alias 的 SigV4 源签名是本项目的验证项（TBV）。分发厂商选型由客户判断。
