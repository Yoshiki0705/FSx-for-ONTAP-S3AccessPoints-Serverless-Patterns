# UC22: 운송·철도 — 설비 점검 이미지 분석 / 보수 보고서 관리 아키텍처

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | 한국어 | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["철도 인프라 데이터<br/>JPEG/PNG/TIFF (점검 이미지: 선로, 교량, 신호 설비)<br/>PDF/Excel (보수 보고서)<br/>점검 노선·날짜별로 정리"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• VPC 내 실행<br/>• 점검 이미지 탐지(노선·날짜별)<br/>• 보수 보고서 탐지(PDF/Excel)<br/>• Manifest 생성(키, 크기, 최종 수정)"]
        DD["2⃣ Deterioration Detector Lambda<br/>• Rekognition DetectLabels<br/>  - 표준 임계값: 80%<br/>  - ⚠ 안전 필수 임계값: 60%<br/>(교량, 신호, 레일 이음부)<br/>• 열화 지표 탐지(균열, 녹, 변위)<br/>• Bedrock 심각도 분류<br/>(critical/major/minor/observation)<br/>• < 90% → human_review_required: true<br/>• < 1024×768 → requires-reinspection"]
        ME["3⃣ Maintenance Extractor Lambda<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• 수리 이력 추출<br/>(설치일, 최종 수리일, 부품 연식, 교체 일정)<br/>• Comprehend 엔터티 추출"]
        RL["4⃣ Report Lambda<br/>• 12개월 열화 추세 분석<br/>• 보수 우선순위 랭킹<br/>(심각도 수준 × 부품 연식 순)<br/>• CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output"]
        TREND["reports/{date}/deterioration-trend.json<br/>12개월 열화 추세"]
        PRIOR["reports/{date}/maintenance-priority.json<br/>보수 우선순위 랭킹"]
        REVIEW["reports/{date}/human-review-queue.json<br/>사람 검토 대기 큐"]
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

### 이중 임계값 아키텍처

```mermaid
graph TD
    IMG[점검 이미지] --> CAT{인프라 카테고리 판정}
    CAT -->|표준| STD[Rekognition ≥ 80%]
    CAT -->|안전 필수<br/>교량/신호/레일 이음부| SAFE[Rekognition ≥ 60%]
    STD --> CLASS[Bedrock 심각도 분류]
    SAFE --> CLASS
    CLASS --> CONF{신뢰도 < 90%?}
    CONF -->|Yes| HR[human_review_required: true]
    CONF -->|No| AUTO[자동 기록]
```

### 저해상도 이미지 처리

- 해상도 < 1024×768 픽셀: `requires-reinspection` 표시
- 품질 메트릭 기록: 실제 해상도, 파일 크기, 분석에 필요한 최소 해상도

---

## Key Design Decisions

1. **이중 임계값** — 안전 필수 인프라(60%)와 표준 인프라(80%)로 탐지 감도를 분리
2. **사람 검토 필수화** — 90% 미만 탐지는 전건 엔지니어 검토. 위음성 위험 최소화
3. **12개월 추세 분석** — 시간 경과에 따른 열화 패턴의 시각화로 예방 보전 계획을 지원
4. **심각도 × 부품 연식** — 우선순위 랭킹의 2축 평가
5. **Cross-Region Textract** — 보수 보고서의 정확한 분석을 위해 us-east-1을 사용
6. **오류 격리** — 개별 이미지의 처리 실패가 배치 전체를 멈추지 않는다

---

## AWS Services Used

| 서비스 | 역할 |
|---------|------|
| FSx for ONTAP | 점검 이미지·보수 보고서의 스토리지 |
| S3 Access Points | ONTAP 볼륨에 대한 서버리스 접근 |
| Amazon Rekognition | 열화 지표 탐지(이중 임계값) |
| Amazon Bedrock | 심각도 분류(4단계) |
| Amazon Textract | 보수 보고서 분석(Cross-Region us-east-1) |
| Amazon Comprehend | 엔터티 추출 |
| Step Functions | 워크플로 오케스트레이션 |
| EventBridge Scheduler | 일일 트리거 |
| SNS | Critical 알림 통지 |
| CloudWatch + X-Ray | 관측성 |
