# UC19: 광고·마케팅 / 크리에이티브 에셋 관리 — 에셋 카탈로그화와 브랜드 컴플라이언스 검사

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | 한국어 | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["크리에이티브 에셋<br/>.jpeg/.png/.tiff (이미지)<br/>.mp4/.mov (동영상)<br/>.psd (디자인 파일)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — 매일 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery Lambda<br/>• VPC 내 실행<br/>• 미디어 파일 탐지<br/>• 포맷 + 크기 필터(5 GB 상한)<br/>• Manifest 생성"]
        VA["2⃣ Visual Analyzer Lambda<br/>• S3 AP를 통해 에셋 가져오기<br/>• Rekognition DetectLabels(80% 신뢰도 임계값)<br/>• Rekognition DetectModerationLabels<br/>• Rekognition DetectText<br/>• 에셋당 최대 50개 태그 생성"]
        TC["3⃣ Text Compliance Lambda<br/>• Textract 텍스트 추출(us-east-1 크로스 리전)<br/>• 브랜드 용어 가이드라인 JSON 로드<br/>• Bedrock InvokeModel — 브랜드 준수 검사<br/>• 결과: compliant / non-compliant + 일치 용어 목록"]
        RL["4⃣ Report Lambda<br/>• 에셋 카탈로그 생성(JSON + CSV)<br/>• 모더레이션 위반 플래그 부여(requires-review)<br/>• CloudWatch EMF Metrics 전송<br/>• SNS 알림"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CATALOG["reports/{execution-id}/asset-catalog.json<br/>에셋 카탈로그(에셋당 1 레코드)"]
        CSV["reports/{execution-id}/asset-catalog.csv<br/>CSV 형식 카탈로그"]
        FLAGGED["reports/{execution-id}/flagged-assets.json<br/>모더레이션 위반 에셋 목록"]
        ERROUT["errors/{execution-id}/{filename}.json<br/>처리 오류 기록"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(모더레이션 위반 탐지 알림)"]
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
| 항목 | 설명 |
|------|------|
| **소스** | FSx for ONTAP 볼륨 |
| **파일 종류** | .jpeg / .png / .tiff (이미지), .mp4 / .mov (동영상), .psd (디자인 파일) |
| **접근 방법** | S3 Access Point(ListObjectsV2 + GetObject) |
| **필터 전략** | 미디어 포맷 필터 + 5 GB 크기 상한 |

### Processing
| 단계 | 서비스 | 처리 내용 |
|---------|---------|---------|
| Discovery | Lambda (VPC) | 미디어 파일 탐지, 포맷·크기 필터, Manifest 생성 |
| Visual Analyzer | Lambda + Rekognition | DetectLabels(80% 임계값), DetectModerationLabels, DetectText, 태그 생성(최대 50) |
| Text Compliance | Lambda + Textract + Bedrock | 텍스트 오버레이 추출, 브랜드 용어 가이드라인 대조, 준수/비준수 판정 |
| Report | Lambda | 에셋 카탈로그 생성(JSON + CSV), 모더레이션 위반 플래그, SNS 알림 |

### Output
| 산출물 | 형식 | 설명 |
|--------------|---------|------|
| 에셋 카탈로그(JSON) | `reports/{execution-id}/asset-catalog.json` | 전체 처리 에셋의 레이블, 컴플라이언스 상태, 태그 |
| 에셋 카탈로그(CSV) | `reports/{execution-id}/asset-catalog.csv` | CSV 형식 카탈로그(BI 도구 연계용) |
| 플래그가 붙은 에셋 | `reports/{execution-id}/flagged-assets.json` | 모더레이션 위반 에셋 목록(violation_category, confidence, path) |
| 처리 오류 | `errors/{execution-id}/{filename}.json` | 파일 경로, 오류 유형, 타임스탬프 |
| SNS 알림 | Email | 모더레이션 위반 탐지 알림 |

---

## Key Design Decisions

1. **Visual Analyzer와 Text Compliance의 병렬 처리** — 이미지 분석과 텍스트 컴플라이언스 검사는 독립. Step Functions의 Map State로 병렬화하여 처리 시간을 단축
2. **Rekognition + Bedrock의 하이브리드 분석** — Rekognition은 정량적인 레이블/모더레이션 판정, Bedrock은 브랜드 가이드라인 준수의 맥락적 판단을 분담
3. **Cross-Region Textract** — Textract는 us-east-1에서만 일부 기능을 사용할 수 있으므로, shared/cross_region_client.py로 크로스 리전 호출을 투명하게 처리
4. **모더레이션 80% 임계값** — false positive를 줄이면서 문제 콘텐츠를 놓칠 위험을 최소화하는 균형점
5. **JSON + CSV 이중 형식 출력** — JSON은 API 연계용, CSV는 BI 도구 / Excel에서의 검토용
6. **5 GB 파일 크기 상한** — S3 AP의 PutObject 제한과 Lambda 메모리를 고려한 현실적인 상한
7. **폴링 기반** — S3 AP에는 이벤트 알림이 없으므로 EventBridge Scheduler로 매일 실행한다

---

## AWS Services Used

| 서비스 | 역할 |
|---------|------|
| FSx for ONTAP | 크리에이티브 에셋의 스토리지 |
| S3 Access Points | ONTAP 볼륨에 대한 서버리스 접근 |
| EventBridge Scheduler | 일일 트리거(00:00 UTC) |
| Step Functions | 워크플로 오케스트레이션(병렬 Map State) |
| Lambda | 컴퓨트(Discovery, Visual Analyzer, Text Compliance, Report) |
| Amazon Rekognition | 비주얼 분석(레이블, 모더레이션, 텍스트 탐지) |
| Amazon Textract | 텍스트 오버레이 추출(us-east-1 크로스 리전) |
| Amazon Bedrock | 브랜드 가이드라인 준수 검사 추론(Claude / Nova) |
| SNS | 모더레이션 위반 알림 통지 |
| Secrets Manager | ONTAP REST API 자격 증명 관리 |
| CloudWatch + X-Ray | 관측성(EMF Metrics, 트레이싱) |
