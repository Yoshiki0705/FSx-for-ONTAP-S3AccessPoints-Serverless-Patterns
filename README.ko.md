# FSx for ONTAP S3 Access Points — 서버리스 패턴

![tests](https://img.shields.io/badge/tests-2%2C162%2B%20passed-brightgreen) ![cfn-lint](https://img.shields.io/badge/cfn--lint-0%20errors-brightgreen) ![ruff](https://img.shields.io/badge/ruff-0%20errors-brightgreen) ![region](https://img.shields.io/badge/verified-ap--northeast--1-blue)

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | 한국어 | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

---

> **레퍼런스 패턴** — FSx for ONTAP의 엔터프라이즈 NAS 데이터를 S3 Access Points를 통해 서버리스로 처리합니다. **데이터 복사 불필요**.
>
> 28개 산업별 UC + 7개 Operations (OPS) + 10개 FlexCache/FlexClone/SnapMirror + GenAI + SAP + HA 모니터링 + 이벤트 드리븐 + 엣지 배포 + File Portal UI

| | |
|---|---|
| ![Amplify Gen2 포털](solutions/amplify-portal/docs/screenshots/portal-ko-allfiles.png) | ![Nextcloud External Storage](solutions/nextcloud-test/docs/screenshots/nextcloud-files-view.png) |
| *Amplify Gen2: 파일 브라우징, AI 처리, 스토리지 관리, 데이터 보호* | *Nextcloud: S3 AP를 통한 NAS 파일 브라우징* |

---

## 시작하기
처음이라면 **[Start here — 전제 확인부터 정리까지의 순서](docs/en/start-here.md)**부터 시작하세요. 전제 확인 → 파라미터 → 배포 → 동작 확인 → 정리의 5단계를, 각 단계에서 읽을 것과 실행할 명령만으로 보여 줍니다. 목적이 정해져 있다면 아래 표에서 바로 이동하세요.

| 하고 싶은 것 | 가이드 | 소요 시간 |
|---|---|---|
| FSx 없이 데모 체험 | [Demo Mode Guide](docs/demo-mode-guide.en.md) | 5분 |
| 구성도 보기 (라이트 / 다크) | [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 5분 |
| S3 AP의 디렉터리 설계와 성능 특성 이해 | [Design Considerations](docs/design-considerations-en.md) | 15분 |
| 스토리지 방식 비교 (S3 AP / EFS / NFS / DataSync) | [Alternative Architecture Comparison](docs/comparison-alternatives.md) | 15분 |
| AWS에 패턴 배포 | [Deployment Guide](docs/guides/deployment-guide.md) | 30분 |
| 워크로드에 맞는 패턴 찾기 | [Pattern Selection Guide](docs/pattern-selection-guide.en.md) | 15분 |
| 비용 견적 | [Cost Calculator](docs/cost-calculator.md) | 5분 |
| 핸즈온 랩 환경 구축 | [Hands-on Lab IaC](infrastructure/handson-lab/) | 60분 |
| 다른 단말에서 포털 데모 (URL과 계정 발급) | [Portal Handover Guide](solutions/amplify-portal/docs/portal-handover-guide.en.md) | 15분 |

### 파일 포털 — 역할별 진입점
웹 UI에서 파일을 탐색·처리하는 경우의 동선입니다. 먼저 [UI 선택지 (Amplify Gen2 / Nextcloud / 커스텀)](docs/file-portal-amplify-gen2.en.md)에서 방식을 정하고, 이미 정했다면 아래에서 자신의 역할에 맞는 가이드로 이동하세요.

| 역할 | 먼저 읽을 것 | 이어서 | 소요 시간 |
|---|---|---|---|
| **사용자 (초대받아 사용)** | [사용자 가이드](docs/ko/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md) | [스마트폰](docs/en/portal-mobile-guide.md) / [빠른 참조](docs/ko/portal-quick-reference.md) / [섹션 구성](solutions/amplify-portal/docs/portal-tabs-guide.en.md) / [접근성](docs/en/portal-accessibility.md) | 10분 |
| **인프라 담당 (배포·운영)** | [Getting Started](solutions/amplify-portal/docs/GETTING-STARTED.en.md) | [Deployment Runbook](docs/en/portal-deployment-runbook.md) / [ONTAP 연결](solutions/amplify-portal/docs/ONTAP-CONNECTION-GUIDE.en.md) / [인가 설계](docs/en/portal-authorization-design.md) / [인계](solutions/amplify-portal/docs/portal-handover-guide.en.md) / [정리](solutions/amplify-portal/docs/cleanup-guide.en.md) | 15분 |
| **Amplify 개발자 (확장)** | [포털 UI 확장하기](solutions/amplify-portal/docs/CONTRIBUTING-UI.en.md) | [Gen2 + CDK 설계 판단](solutions/amplify-portal/docs/amplify-gen2-cdk-patterns.en.md) / [구현 가이드](solutions/amplify-portal/docs/IMPLEMENTATION.en.md) / [CDK 품질 게이트](docs/agent/portal-cdk-quality-gates.md) / [8개 언어 UI](docs/agent/portal-i18n.md) | 20분 |
| **평가자 (먼저 동작을 보고 싶은 경우)** | [Portal Demo Guide](docs/en/portal-demo-guide.md) | [검증 결과 (실기 확인 범위)](solutions/amplify-portal/docs/verification-results.en.md) / [PoC에서 운영까지](docs/en/portal-poc-to-production.md) | 5분 |

> 전체 가이드 목록은 [File Portal UI Options](docs/file-portal-amplify-gen2.en.md#already-decided-on-amplify-gen2-guides-by-audience)에 있습니다.

---

<details>
<summary><strong>📂 전체 패턴 (클릭하여 펼치기)</strong></summary>

### 산업별 유스케이스 (UC1-UC28 + SAP)

| # | 디렉토리 | 산업 | 요약 |
|---|---|---|---|
| UC1 | [`legal-compliance/`](solutions/industry/legal-compliance/) | 법무 | NTFS ACL 감사 및 컴플라이언스 보고 |
| UC2 | [`financial-idp/`](solutions/industry/financial-idp/) | 금융 | 청구서 OCR 및 엔티티 추출 |
| UC3 | [`manufacturing-analytics/`](solutions/industry/manufacturing-analytics/) | 제조 | IoT 센서 및 품질 검사 |
| UC4 | [`media-vfx/`](solutions/industry/media-vfx/) | 미디어 | VFX 렌더링 품질 검사 |
| UC5 | [`healthcare-dicom/`](solutions/industry/healthcare-dicom/) | 의료 | DICOM 익명화 |
| UC6 | [`semiconductor-eda/`](solutions/industry/semiconductor-eda/) | 반도체 | GDS/OASIS 검증 |
| UC7 | [`genomics-pipeline/`](solutions/industry/genomics-pipeline/) | 유전체학 | FASTQ/VCF 품질 검사 |
| UC8 | [`energy-seismic/`](solutions/industry/energy-seismic/) | 에너지 | SEG-Y 탄성파 데이터 분석 |
| UC9 | [`autonomous-driving/`](solutions/industry/autonomous-driving/) | 자동차 | 영상/LiDAR 전처리 |
| UC10 | [`construction-bim/`](solutions/industry/construction-bim/) | 건설 | BIM 모델 관리 |
| UC11 | [`retail-catalog/`](solutions/industry/retail-catalog/) | 유통 | 상품 이미지 태깅 |
| UC12 | [`logistics-ocr/`](solutions/industry/logistics-ocr/) | 물류 | 배송 문서 OCR |
| UC13 | [`education-research/`](solutions/industry/education-research/) | 교육 | 논문 분류 |
| UC14 | [`insurance-claims/`](solutions/industry/insurance-claims/) | 보험 | 손해 사정 |
| UC15 | [`defense-satellite/`](solutions/industry/defense-satellite/) | 방위 | 위성 이미지 분석 |
| UC16 | [`government-archives/`](solutions/industry/government-archives/) | 정부 | 공문서 및 정보 공개 |
| UC17 | [`smart-city-geospatial/`](solutions/industry/smart-city-geospatial/) | 스마트시티 | 지리공간 분석 |
| UC18 | [`telecom-network-analytics/`](solutions/industry/telecom-network-analytics/) | 통신 | CDR/네트워크 로그 분석 |
| UC19 | [`adtech-creative-management/`](solutions/industry/adtech-creative-management/) | 광고 | 크리에이티브 자산 관리 |
| UC20 | [`travel-document-processing/`](solutions/industry/travel-document-processing/) | 여행 | 예약 문서 처리 |
| UC21 | [`agri-food-traceability/`](solutions/industry/agri-food-traceability/) | 농업 | 이력 추적 |
| UC22 | [`transportation-maintenance/`](solutions/industry/transportation-maintenance/) | 교통 | 장비 점검 |
| UC23 | [`sustainability-esg-reporting/`](solutions/industry/sustainability-esg-reporting/) | ESG | 지표 추출 |
| UC24 | [`nonprofit-grant-management/`](solutions/industry/nonprofit-grant-management/) | 비영리 | 보조금 관리 |
| UC25 | [`utilities-asset-inspection/`](solutions/industry/utilities-asset-inspection/) | 유틸리티 | 드론/SCADA 분석 |
| UC26 | [`real-estate-portfolio/`](solutions/industry/real-estate-portfolio/) | 부동산 | 물건 이미지 및 계약서 |
| UC27 | [`hr-document-screening/`](solutions/industry/hr-document-screening/) | HR | 이력서 스크리닝 |
| UC28 | [`chemical-sds-management/`](solutions/industry/chemical-sds-management/) | 화학 | SDS 및 실험 노트 |
| SAP | [`sap/erp-adjacent/`](solutions/sap/erp-adjacent/) | SAP/ERP | IDoc 및 EDI 처리 |

### FlexCache / FlexClone / SnapMirror (FC1-FC10)

| # | 디렉토리 | 패턴 |
|---|---|---|
| FC1 | [`flexcache/anycast-dr/`](solutions/flexcache/anycast-dr/) | AnyCast / DR 페일오버 |
| FC2 | [`flexcache/dynamic-render-workflow/`](solutions/flexcache/dynamic-render-workflow/) | 작업별 동적 FlexCache |
| FC3 | [`flexcache/rag-enterprise-files/`](solutions/flexcache/rag-enterprise-files/) | 권한 인식 RAG |
| FC4 | [`flexcache/automotive-cae/`](solutions/flexcache/automotive-cae/) | CAE 시뮬레이션 분석 |
| FC5 | [`flexcache/life-sciences-research/`](solutions/flexcache/life-sciences-research/) | 연구 데이터 분류 |
| FC6 | [`flexcache/gaming-build-pipeline/`](solutions/flexcache/gaming-build-pipeline/) | 게임 에셋 품질 검사 |
| FC7 | [`flexcache/devops-cicd/`](solutions/flexcache/devops-cicd/) | FlexClone Dev/Test 및 CI/CD |
| FC8 | [`flexcache/same-region-s3ap/`](solutions/flexcache/same-region-s3ap/) | S3 AP + FlexCache 동일 리전 읽기 가속 |
| FC9 | [`flexcache/cross-region-s3ap/`](solutions/flexcache/cross-region-s3ap/) | S3 AP + FlexCache 리전 간 배포 (<3초) |
| FC10 | [`flexcache/snapmirror-cross-region-dr/`](solutions/flexcache/snapmirror-cross-region-dr/) | S3 AP + SnapMirror 리전 간 DR (RTO 약 3분) |

### GenAI / HA / 이벤트 드리븐 / 엣지 / File Portal

| 디렉토리 | 요약 |
|---|---|
| [`genai/kb-selfservice-curation/`](solutions/genai/kb-selfservice-curation/) | Bedrock KB 셀프서비스 운영 |
| [`genai/quick-agentic-workspace/`](solutions/genai/quick-agentic-workspace/) | 에이전틱 워크스페이스 |
| [`ha/lifekeeper-monitoring/`](solutions/ha/lifekeeper-monitoring/) | HA LifeKeeper AI 모니터링 |
| [`event-driven/fpolicy/`](solutions/event-driven/fpolicy/) | FPolicy 이벤트 드리븐 파이프라인 |
| [`edge/content-delivery/`](solutions/edge/content-delivery/) | CDN/엣지 배포 (벤더 중립) |
| [`amplify-portal/`](solutions/amplify-portal/) | File Portal UI (Amplify Gen2) |
| [`nextcloud-test/`](solutions/nextcloud-test/) | File Portal UI (Nextcloud Docker) |

### 데이터 라이프사이클
| 디렉터리 | 개요 |
|---|---|
| [`data-lifecycle/archive-verify-delete/`](solutions/data-lifecycle/archive-verify-delete/) | 아카이브리스(아카이브한 데이터의 위치나 리소스를 사용자가 의식하지 않아도 되게 하는 개념)의 구현. 접근 빈도가 낮은 파일을 S3 Glacier 계열 버킷으로 복사하고, 정합성 검사와 승인 후 볼륨에서 제거한다. 별도 처리로, S3의 데이터를 FSx for ONTAP 볼륨에 파일로 가져와 접근 권한과 감사 로그 아래 두는 가져오기 처리도 같은 AWS SAM 템플릿에 포함한다. 제거한 파일은 원래 경로로 열 수 없으며, 되돌리려면 수 분에서 48시간의 대기가 필요하다 |

### 인프라 및 공유 모듈

| 디렉토리 | 요약 |
|---|---|
| [`shared/`](shared/) | 공통 Python 모듈 (S3ApHelper, OntapClient, Observability) |
| [`operations/`](operations/) | 운영 최적화 7개 패턴 (용량/효율/티어링/스냅샷/비용/QoS/ONTAP 카탈로그) |
| [`infrastructure/handson-lab/`](infrastructure/handson-lab/) | 핸즈온 랩 IaC (VPC/AD/FSx/EC2/S3AP) |
| [`infrastructure/s3ap-data-collection/`](infrastructure/s3ap-data-collection/) | S3 AP 데이터 수집 인프라 (설계 팁을 반영한 템플릿) |
| [`docs/`](docs/) | 설계 가이드 및 벤치마크 (40+ 문서) |
| [`scripts/`](scripts/) | 배포, 벤치마크, 유틸리티 |
| [`.github/workflows/`](.github/workflows/) | CI (lint → test → security → report)와 가드레일 검사. 배포는 하지 않음 |

</details>

---

## 아키텍처

```
EventBridge Scheduler (주기적 트리거)
  └→ Step Functions State Machine
      ├→ Discovery Lambda: S3 AP를 통해 파일 목록 조회
      ├→ Map State (병렬): 각 파일을 AI/ML로 처리
      └→ Report Lambda: 결과 생성 → SNS 알림
```

이것은 모든 패턴에서 공유하는 공통 흐름입니다. AI/ML 서비스 (Bedrock, Textract, Comprehend, Rekognition)는 UC에 따라 다릅니다.

<details>
<summary><strong>Mermaid 다이어그램 (클릭하여 펼치기)</strong></summary>

```mermaid
graph TB
    EBS[EventBridge Scheduler] --> SFN[Step Functions]
    SFN --> DL[Discovery Lambda<br/>S3 AP ListObjectsV2]
    SFN --> PL[Processing Lambda<br/>AI/ML processing]
    SFN --> RL[Report Lambda<br/>notification]
    DL --> S3AP[S3 Access Point]
    PL --> S3AP
    S3AP --> FSXN[FSx for ONTAP Volume]
    PL --> AI[Bedrock / Textract /<br/>Comprehend / Rekognition]
```

</details>

<details>
<summary><strong>카테고리별 아키텍처 (FlexCache, GenAI, HA, 이벤트 드리븐, 엣지)</strong></summary>

각 카테고리의 상세 아키텍처 다이어그램:
- [FlexCache / FlexClone](docs/industry-workload-mapping.md)
- [GenAI (Bedrock KB / Agentic)](solutions/genai/kb-selfservice-curation/docs/architecture.md)
- [HA LifeKeeper Monitoring](solutions/ha/lifekeeper-monitoring/README.md)
- [Event-Driven FPolicy](solutions/event-driven/fpolicy/README.md)
- [Edge / CDN](solutions/edge/content-delivery/docs/architecture.md)
- [File Portal (Amplify Gen2)](solutions/amplify-portal/README.md)

</details>

---

<details>
<summary><strong>📖 문서 가이드 (보안·운영·설계)</strong></summary>

### 파일 포털
| 문서 | 내용 |
|---|---|
| **[User Guide](docs/ko/portal-user-guide.md) / [EN](docs/en/portal-user-guide.md)** | 초대받은 사용자용. 로그인, 탐색, 미리보기, 다운로드, **스마트폰 사용**. ja / en / zh-CN / zh-TW / fr / de / es도 제공 |
| [Portal Demo Guide](docs/en/portal-demo-guide.md) | 스크린샷이 포함된 데모 플로 (15분) |
| [Deployment Runbook](docs/en/portal-deployment-runbook.md) | 배포·삭제 운영 절차 + 문제 해결 |
| [Portal Authorization Design](docs/en/portal-authorization-design.md) | RBAC 설계 (Viewer/Contributor/Storage Admin/Auditor) |
| [File Portal UI Options](docs/file-portal-amplify-gen2.en.md) | Amplify / Nextcloud / 직접 구축 선택 방법 |
| [Architecture Diagram Index](docs/architecture-diagrams.en.md) | 전체 13개 다이어그램 목록 (라이트 테마 = 기본 / 다크 테마) |
| [Portal README](solutions/amplify-portal/README.md) | 설정 전체 절차 + Known Pitfalls |

### 보안 및 데이터 보호
| 문서 | 내용 |
|---|---|
| [S3 AP Authorization Model](docs/s3ap-authorization-model.en.md) | IAM + File System Identity의 이중 인가 모델 |
| [SaaS Gap Analysis](docs/aws-feature-requests/file-portal-service-gap.en.md) | 15개 SaaS와의 기능 비교 + 프로토콜 접근성 |
| [AD-Joined SVM Prerequisites](docs/en/ad-joined-svm-s3ap-prerequisites.md) | AD 연동 S3 AP의 전제 조건과 제약 |
| [Incident Response Playbook](docs/incident-response-playbook.md) | 보안 인시던트 대응 절차 |

### S3 AP 기술 상세
| 문서 | 내용 |
|---|---|
| [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | API 호환성, Presigned URL, 제약 |
| [S3AP Performance Considerations](docs/s3ap-performance-considerations.en.md) | 처리량 설계, FlexCache 활용 |
| [ONTAP Integration Notes](docs/ontap-integration-notes.en.md) | 멀티 프로토콜 공존, ID 매핑 |

### 운영
| 문서 | 내용 |
|---|---|
| [Demo Mode Guide](docs/demo-mode-guide.en.md) | FSx for ONTAP 없이 검증하는 방법 |
| [Cost Calculator](docs/cost-calculator.md) | 패턴별 월간 비용 견적 |
| [Local Testing Quick Start](docs/local-testing-quick-start.md) | 로컬 pytest + sam local |

</details>

---

## 주요 S3 Access Point 제약 사항

> 이 표는 제약 목록입니다. **각 제약을 설계 판단으로 옮기는 방법**은 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)에 있습니다.

| 제약 사항 | 해결 방법 |
|---|---|
| S3 Event Notifications 미지원 | EventBridge Scheduler 폴링 (FPolicy는 액세스 포인트 경유 쓰기를 감지하지 않음. 2026-08-26 실측, ONTAP 9.18.1P3D1) |
| 최대 객체 크기 50 GB (단일 PutObject 5 GB) | 5 GB 초과 시 Multipart Upload |
| Athena 결과를 S3AP에 쓸 수 없음 | 표준 S3 버킷으로 출력 |
| SSE-FSX 전용 | 볼륨 수준 KMS 암호화 사용 |

상세: [S3AP Compatibility Notes](docs/s3ap-compatibility-notes.en.md) | [Compatibility Matrix (AWS 확인)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations/blob/main/docs/en/compatibility-matrix.md)

---

<details>
<summary><strong>📚 관련 기사 및 리포지토리</strong></summary>

### 기사 시리즈

dev.to에서는 **시리즈를 2개로 나누고 있습니다**. 독자가 다르기 때문입니다 (S3 AP는 데이터 처리 파이프라인을 설계하는 사람, 파일 포털은 사용자에게 웹 UI를 제공하는 사람). 시리즈 이름과 태그 규약은 [dev.to 시리즈 구성과 태그 규약](docs/devto-series-cleanup-guide.en.md)에 있습니다.

#### 시리즈 1: FSx for ONTAP S3 Access Points (서버리스 패턴 모음)

| 주제 | 일본어 | 영어 |
|---|---|---|
| 42 패턴 소개 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part1-introduction) | [dev.to](https://dev.to/aws-builders/industry-specific-serverless-automation-patterns-with-fsx-for-ontap-s3-access-points-3e0a) |
| 프로덕션 아키텍처 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part2-production-architecture) | — |
| 운영 기준선 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part3-operational-baseline) | [dev.to](https://dev.to/aws-builders/production-rollout-vpc-endpoint-auto-detection-and-the-cdk-no-go-fsx-for-ontap-s3-access-3lni) |
| FPolicy 이벤트 드리븐 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part4-event-driven-fpolicy) | [dev.to](https://dev.to/aws-builders/fpolicy-event-driven-pipeline-multi-account-stacksets-and-cost-optimization-fsx-for-ontap-s3-5bd6) |
| 28개 산업 패턴 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part5-field-ready-28-patterns) | [dev.to](https://dev.to/aws-builders/from-serverless-patterns-to-field-ready-reference-architecture-fsx-for-ontap-s3-access-points-dhj) |
| GenAI 통합 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-s3ap-serverless-part6-genai-42-patterns) | — |

#### 시리즈 2: FSx for ONTAP File Portal (파일 포털)

전 7회. 기사와 출처의 대응은 [파일 포털 기사 시리즈 (EN)](docs/devto-file-portal-series.en.md) / [JA](docs/devto-file-portal-series.md)에 있습니다.

| 주제 | 일본어 | 영어 |
|---|---|---|
| 브라우저에서의 접근 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-1-browser-access) | [dev.to](https://dev.to/aws-builders/adding-a-file-portal-to-fsx-for-ontap-s3-access-points-choosing-between-amplify-gen2-and-887) |
| 랜섬웨어 대응과 WORM 보존 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-2-ransomware-worm) | [dev.to](https://dev.to/aws-builders/embedding-storage-operations-into-a-file-portal-from-arpai-incident-response-to-regulatory-1oih) |
| AI 에이전트 통합 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-3-ai-agent-mcp) | [dev.to](https://dev.to/aws-builders/embedding-ai-agents-into-a-file-portal-from-agentcore-mcp-to-multi-agent-teams-part-3-19m1) |
| 운영 작업 위임과 기록 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-4-storage-operations) | [dev.to](https://dev.to/aws-builders/putting-fsx-for-ontap-operations-on-a-file-portal-on-aws-182-actions-and-the-design-of-425g) |
| 실제 환경에서 막힌 것 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-5-what-only-the-cluster-tells-you) | [dev.to](https://dev.to/aws-builders/what-i-learned-driving-fsx-for-ontap-from-a-file-portal-on-aws-flexgroup-creation-capacity-3gkd) |
| ONTAP 기능의 도달 범위 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-6-outside-the-portal) | [dev.to](https://dev.to/aws-builders/what-i-left-off-the-file-portal-on-aws-how-far-fsx-for-ontap-features-reach-and-the-work-handed-hk8) |
| 구축 도구 비교 | [Hatena](https://hakobiya.hatenablog.com/entry/fsxn-file-portal-7-nx-blocks-amplify-gen2) | [dev.to](https://dev.to/aws-builders/what-a-stack-deletion-leaves-behind-nx-plugin-for-aws-10-aws-blocks-and-amplify-gen-2-compared-10fg) |


### 관련 리포지토리

| 리포지토리 | 요약 |
|---|---|
| [FSx-for-ONTAP-Adoption-Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) | **판단의 장소.** 스토리지 방식, 마이그레이션 방식, 모니터링 경로의 의사결정 트리. 이 리포지토리는 "FSx for ONTAP으로 결정된 이후"를 다루므로, 아직 결정 전이라면 여기부터 시작하세요 |
| [FSx-for-ONTAP-App-Modernization-Patterns](https://github.com/Yoshiki0705/FSx-for-ONTAP-App-Modernization-Patterns/blob/main/docs/ja/stage-3-s3-access-points.md) | 3단계에서 애플리케이션 처리의 일부를 FSx for ONTAP S3 Access Points 경유로 AWS Lambda로 옮깁니다 (계획 단계, 미측정). 그 이후의 처리 패턴은 이 리포지토리에 있습니다 |
| [FSx-for-ONTAP-Observability-integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Observability-integrations) | 관측성 통합 (ARP/AI 자동 대응, 메트릭, 알림) |
| [FSx-for-ONTAP-Agentic-Access-Aware-RAG](https://github.com/Yoshiki0705/FSx-for-ONTAP-Agentic-Access-Aware-RAG) | 액세스 제어 대응 Agentic RAG (CDK + Amazon Bedrock) |
| [FSx-for-ONTAP-Lakehouse-Integrations](https://github.com/Yoshiki0705/FSx-for-ONTAP-Lakehouse-Integrations) | 레이크하우스 통합 (Databricks, Snowflake, Athena, Glue, EMR) |
| [S3-Burst-on-ONTAP-Files](https://github.com/Yoshiki0705/S3-Burst-on-ONTAP-Files) | S3 API로 수집한 데이터를 FSx for ONTAP에 정본으로 두고 FlexCache로 NFS / SMB 거점에 제공 (처리량 실측치의 출처) |
| [VMware-Migration-EC2-ONTAP](https://github.com/Yoshiki0705/VMware-Migration-EC2-ONTAP) | VMware → EC2 + FSx for ONTAP 마이그레이션 |

### AWS 공식 리소스
| 리소스 | 요약 |
|---|---|
| [AWS Workshop: Amazon Quick + FSx for ONTAP S3 AP](https://catalog.us-east-1.prod.workshops.aws/workshops/9cd82e0b-8348-456b-932a-818b9e5825a1/en-US/08-quicksuite/61-setup) | Quick Suite와 S3 AP 연동 핸즈온 랩 |
| [AWS Storage Blog: AI-powered analytics on enterprise file data](https://aws.amazon.com/blogs/storage/enabling-ai-powered-analytics-on-enterprise-file-data-configuring-s3-access-points-for-amazon-fsx-for-netapp-ontap-with-active-directory/) | AD 구성 S3 AP + Amazon Quick 연동 절차 |
| [Guidance: Scaling EDA on AWS](https://aws.amazon.com/solutions/guidance/scaling-electronic-design-automation-on-aws/) | 반도체 EDA 워크플로의 클라우드 스케일링 |
| [Semiconductor Design on AWS (Whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/semiconductor-design-on-aws/semiconductor-design-on-aws.pdf) | 반도체 설계 워크플로의 레퍼런스 아키텍처 |

</details>

<details>
<summary><strong>🔧 개발자 가이드 (테스트 및 기여)</strong></summary>

### 설정
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### 테스트
```bash
# 단위 테스트 + 속성 기반 테스트 (1223 tests)
pytest shared/tests/ -v
# Amplify 포털 CDK 하니스 + 컴포넌트 (177 tests)
cd solutions/amplify-portal && npx vitest run
# S3 통합 테스트 (floci, 9 tests / 0.26s)
docker run -d -p 4566:4566 floci/floci:latest
pytest shared/tests/integration/ -v
docker stop floci-test
# Python 린터
ruff check . && ruff format --check .
# CloudFormation 검증
cfn-lint solutions/industry/*/template.yaml
# IAM 정책 검증 (AWS 자격 증명 필요)
python scripts/validate-iam-policies.py solutions/industry/*/template.yaml
```

### CDK / IaC 품질 게이트 (6계층 방어)
| 계층 | 도구 | 검사 대상 |
|:---:|------|---------|
| 1 | cfn-lint | 템플릿 구문 |
| 2 | cdk-nag (AwsSolutionsChecks) | AWS 컴플라이언스 |
| 3 | gitleaks + zizmor | 시크릿 + Actions 보안 |
| 4 | IAM Access Analyzer | 과도한 권한 탐지 |
| 5 | CDK 하니스 테스트 | 구조 회귀 |
| 6 | floci 통합 테스트 | S3 API 동작 검증 |

상세: [IaC Governance Patterns](solutions/amplify-portal/docs/iac-governance-patterns.en.md)

### 기술 스택

Python 3.13 | CloudFormation + SAM | Lambda (ARM64) | Step Functions | EventBridge | Bedrock / Textract / Comprehend / Rekognition | Secrets Manager | Athena + Glue | Amplify Gen2 (React + AppSync + Cognito) | cdk-nag | floci

### 기여 방법

Issue와 Pull Request를 환영합니다. [CONTRIBUTING.md](CONTRIBUTING.md)를 참고해 주세요.

</details>

---

## 라이선스

MIT — [LICENSE](LICENSE)

---

🌐 [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)
