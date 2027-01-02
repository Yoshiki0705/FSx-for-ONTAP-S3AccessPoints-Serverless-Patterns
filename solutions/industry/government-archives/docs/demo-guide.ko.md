# 정부·공문서 — FOIA 대응 및 PII 마스킹 워크플로 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

지자체·행정 공문서 관리의 디지털화에서, FOIA(정보공개) 청구의 법정 기한(20영업일) 안에 PII 탐지와 마스킹을 마치는 부담이 과제가 되고 있다. 이 데모에서는 Textract의 OCR, Comprehend의 PII 탐지, Bedrock의 문서 분류를 결합한 서버리스 파이프라인으로, 수작업으로 몇 시간 걸리던 마스킹 처리를 몇 분 만에 자동화한다. FSx for ONTAP S3 AP로 기존 파일 스토리지에 zero-copy로 접근하며, NARA GRS 보존 기간의 자동 관리도 실현한다.

## Target Audience & Persona

| 항목 | 내용 |
|------|------|
| **유스케이스 ID** | UC16 |
| **산업** | 정부·공문서 관리 |
| **주요 페르소나** | 행정기관 정보공개 담당 / 공문서 관리 책임자 |
| **역할** | FOIA 청구 대응, 공문서의 분류·보존·마스킹 관리 |
| **과제** | PII 탐지와 마스킹이 수작업이라 법정 기한 안의 처리가 어렵다 |
| **기대하는 성과** | AI의 자동 PII 탐지·마스킹으로 처리 시간을 수 시간에서 수 분으로 단축하고 법정 기한을 준수 |
| **기술 수준** | 문서 관리 시스템 조작에 숙달, 클라우드 기술은 초급~중급 |

## Demo Scenario

```mermaid
graph LR
    A[공문서 PDF/이미지] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 워크플로]
    C --> D[OCR<br/>Textract]
    D --> E[Classification<br/>Comprehend/Bedrock]
    E --> F[PII Detection<br/>Comprehend]
    F --> G[Redaction<br/>마스킹]
    G --> H[Index Generation<br/>OpenSearch]
    C --> I[FOIA Deadline<br/>DynamoDB + SNS]
    G --> J[S3 출력 버킷]
    I --> K[리마인더 알림]
```

**워크플로 개요**:

1. 공문서(PDF/이미지)를 FSx for ONTAP 볼륨에 배치(S3 AP를 통해 접근)
2. Textract로 OCR 텍스트 추출
3. Comprehend / Bedrock로 문서 분류(기밀 수준 판정)
4. Comprehend로 PII(개인정보) 엔터티 탐지
5. 탐지된 PII를 자동 마스킹(해시 + 오프셋만 저장)
6. OpenSearch에 인덱스 생성(선택 사항)
7. FOIA 기한 관리 + SNS 리마인더 알림

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

다음 환경이 갖춰져 있는지 확인하십시오:

- AWS 계정, ap-northeast-1 리전
- FSx for ONTAP + S3 Access Point 구성 완료
- `government-archives/template-deploy.yaml` 배포(`OpenSearchMode=none`으로 비용 억제)
- AWS CLI v2 설치 완료
- 적절한 IAM 권한(CloudFormation, Step Functions, S3, Lambda, Textract, Comprehend, Bedrock)

```bash
# AWS CLI 확인
aws --version
aws sts get-caller-identity

# S3 Access Point 연결 확인
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 리포지토리 복제와 디렉터리 이동

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/government-archives
```

### Step 3: 테스트용 샘플 데이터 배치

```bash
# 샘플 PDF(기밀 정보 포함) 업로드
aws s3 cp sample-foia-request.pdf \
  s3://<s3-ap-arn>/archives/2026/05/req-001.pdf
```

### Step 4: SAM 빌드와 배포

```bash
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

sam deploy \
  --stack-name fsxn-uc16-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
    OpenSearchMode=none \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

배포 완료까지 약 5분. CloudFormation 콘솔에서 스택 상태가 `CREATE_COMPLETE`가 되는지 확인.

### Step 5: 워크플로 수동 실행

```bash
# Step Functions 실행
aws stepfunctions start-execution \
  --state-machine-arn <uc16-StateMachineArn> \
  --input '{"opensearch_enabled": "none"}'
```

FOIA 기한 추적 테스트:

```bash
# FOIA 청구 등록
aws dynamodb put-item \
  --table-name <fsxn-uc16-demo>-foia-requests \
  --item '{
    "request_id": {"S": "REQ-001"},
    "status": {"S": "PENDING"},
    "deadline": {"S": "2026-05-25"},
    "requester": {"S": "jane@example.com"}
  }'

# FOIA Deadline Lambda 수동 실행
aws lambda invoke \
  --function-name <fsxn-uc16-demo>-foia-deadline \
  --payload '{}' \
  response.json && cat response.json
```

SNS 알림 메일을 확인한다.

### Step 6: 출력 결과 확인

```bash
# OCR 텍스트 결과
aws s3 ls s3://<output-bucket>/ocr-results/

# 문서 분류 결과
aws s3 ls s3://<output-bucket>/classifications/

# PII 탐지 결과
aws s3 ls s3://<output-bucket>/pii-entities/

# 마스킹된 텍스트
aws s3 ls s3://<output-bucket>/redacted/

# 마스킹 메타데이터(sidecar)
aws s3 ls s3://<output-bucket>/redaction-metadata/
```

출력 구조:
- `ocr-results/archives/2026/05/req-001.pdf.txt`(원문 텍스트)
- `classifications/archives/2026/05/req-001.pdf.json`(분류 결과)
- `pii-entities/archives/2026/05/req-001.pdf.json`(PII 탐지)
- `redacted/archives/2026/05/req-001.pdf.txt`(마스킹 버전)
- `redaction-metadata/archives/2026/05/req-001.pdf.json`（sidecar）

## 검증 체크리스트

| # | 검증 항목 | 기대 결과 | 확인 방법 |
|---|----------|----------|----------|
| 1 | CloudFormation 스택 생성 | `CREATE_COMPLETE` | AWS 콘솔 |
| 2 | Step Functions 실행 | `SUCCEEDED` | 실행 이력 |
| 3 | OCR 텍스트 추출 | `ocr-results/` 아래에 .txt | S3 버킷 |
| 4 | 문서 분류 | `classifications/` 아래에 JSON | S3 버킷 |
| 5 | PII 탐지 | `pii-entities/` 아래에 JSON | S3 버킷 |
| 6 | 마스킹 처리 | `redacted/` 아래에 마스킹된 텍스트 | S3 버킷 |
| 7 | FOIA 기한 관리 | DynamoDB에 레코드 등록 | DynamoDB 콘솔 |
| 8 | 리마인더 알림 | SNS 메일 수신 | 메일 확인 |

## 자주 묻는 질문과 답변

**Q. 일본의 정보공개법(30일)에 대응할 수 있나요?**
A. `REMINDER_DAYS_BEFORE`와 20영업일의 하드코딩을 수정하면 대응할 수 있습니다(미국 연방 공휴일 → 일본 공휴일로).

**Q. 원문 PII는 어디에 저장되나요?**
A. 어디에도 저장하지 않습니다. `pii-entities/*.json`은 SHA-256 해시만, `redaction-metadata/*.json`도 해시 + 오프셋만 담습니다. 복원하려면 원문에서 다시 실행해야 합니다.

**Q. OpenSearch Serverless의 비용을 줄이는 방법은?**
A. 최소 2 OCU = 월 $350 정도. 운영 환경 외에는 중지를 권장합니다.
A. `OpenSearchMode=none`으로 건너뛰거나, `OpenSearchMode=managed` + `t3.small.search × 1`로 월 ~$25 수준으로 억제합니다.

**Q. OpenSearch를 활성화하는 경로는?**
A. `OpenSearchMode=serverless`로 본격 검색이 가능합니다. FedRAMP High 요건에는 GovCloud 이전을 권장합니다.

**Q. Bedrock 에이전트와의 연계는?**
A. 다음 단계로, Bedrock 에이전트로 대화형 FOIA 답변 생성을 계획 중입니다.

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Textract가 `UnsupportedDocumentException` | 지원하지 않는 파일 형식 | PDF, PNG, JPEG, TIFF만 지원. 파일 형식을 확인 |
| Comprehend가 `TextSizeLimitExceededException` | 텍스트가 100KB 초과 | 텍스트를 나누어 처리하거나 Comprehend 배치 API 사용 |
| S3 AP에서 `AccessDenied` | IAM 정책의 ARN 형식이 잘못됨 | `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 형식 사용 |
| FOIA Deadline Lambda 오류 | DynamoDB 테이블 이름 불일치 | 스택 출력의 정확한 테이블 이름 사용 |
| OpenSearch 연결 오류 | `OpenSearchMode=none`으로 실행 중 | OpenSearch 관련 단계는 건너뛰는 사양. `serverless`로 변경하여 배포 |
| SNS 알림이 오지 않음 | 메일 구독이 확인되지 않음 | SNS 구독 확인 메일을 승인한다 |
| Textract Cross-Region 오류 | ap-northeast-1에서 Textract가 제공하지 않는 API | Textract의 일부 API는 us-east-1로 라우팅된다(사양대로) |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## 출력 위치: OutputDestination으로 선택 가능 (Pattern B)

UC16 government-archives는 2026-05-11 업데이트로 `OutputDestination` 파라미터를 지원합니다
(`docs/output-destination-patterns.md` 참조).

**대상 워크로드**: OCR 텍스트 / 문서 분류 / PII 탐지 / 마스킹 / OpenSearch 앞단 문서

**2가지 모드**:

### STANDARD_S3 (기본값, 기존 방식)
새 S3 버킷(`${AWS::StackName}-output-${AWS::AccountId}`)을 생성하고
AI 산출물을 그곳에 기록합니다. Discovery Lambda의 manifest만 S3 Access Point에
기록됩니다(기존과 동일).

```bash
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (기타 필수 파라미터)
```

### FSXN_S3AP ("no data movement" 패턴)
OCR 텍스트, 분류 결과, PII 탐지 결과, 마스킹된 문서, 마스킹 메타데이터를 FSx for ONTAP S3 Access Point
를 통해 원본 문서와 **같은 FSx for ONTAP 볼륨**에 다시 기록합니다.
공문서 담당자가 SMB/NFS의 기존 디렉터리 구조 안에서 AI 산출물을 직접 참조할 수 있습니다.
표준 S3 버킷은 생성되지 않습니다.

```bash
sam deploy \
  --stack-name fsxn-government-archives-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (기타 필수 파라미터)
```

**체인 구조의 읽기 복귀**:

UC16은 앞 단계의 산출물을 뒤 단계 Lambda가 다시 읽는 체인 구조(OCR → Classification →
EntityExtraction → Redaction → IndexGeneration)이므로, `shared/output_writer.py`의
`get_bytes/get_text/get_json`으로 기록한 곳과 같은 destination에서 읽습니다.
따라서 `OutputDestination=FSXN_S3AP`일 때도 FSx for ONTAP S3 Access Point에서의
읽기가 성립하며, 체인 전체가 일관된 destination에서 동작합니다.

**주의 사항**:

- `S3AccessPointName` 지정을 강력히 권장(Alias 형식과 ARN 형식 모두 IAM에서 허용하기 위함)
- 객체 크기 상한은 50 GB(AWS 사양). 단일 PutObject는 5 GB까지이므로 5 GB를 넘으면 멀티파트 업로드 필수
- ComplianceCheck Lambda는 DynamoDB만 사용하므로 `OutputDestination`의 영향을 받지 않습니다
- FoiaDeadlineReminder Lambda는 DynamoDB + SNS만 사용하므로 영향을 받지 않습니다
- OpenSearch 인덱스는 `OpenSearchMode` 파라미터로 별도 관리됩니다(`OutputDestination`과는 독립)
- AWS 사양에서 비롯된 제약은
  [프로젝트 README](../README.ko.md)
  및 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)를 참조

---

## 정리

데모가 끝나면 다음 절차로 리소스를 삭제하십시오:

```bash
# CloudFormation 스택 삭제
aws cloudformation delete-stack \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# 삭제 완료 대기
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc16-demo \
  --region ap-northeast-1

# S3 출력 버킷 수동 삭제(버킷이 비어 있지 않은 경우)
aws s3 rb s3://fsxn-uc16-demo-output-<account-id> --force
```

> **주의**: VPC Lambda의 ENI 해제에 15-30분이 걸릴 수 있습니다(AWS 사양). `DELETE_FAILED`가 되면 몇 분 뒤에 다시 시도하십시오.

---

## 검증된 UI/UX 스크린샷

Phase 7 UC15/16/17 및 UC6/11/14 데모와 같은 방침으로, **최종 사용자가 일상 업무에서 실제로
보는 UI/UX 화면**을 대상으로 한다. 기술자용 뷰(Step Functions 그래프, CloudFormation
스택 이벤트 등)는 `docs/verification-results-*.md`에 모아 둔다.

### 이 유스케이스의 검증 상태

- ✅ **E2E 검증**: SUCCEEDED (Phase 7 Extended Round, commit b77fc3b)
- 📸 **UI/UX 촬영**: ✅ 완료 (Phase 8 Theme D, commit d7ebabd)

### 기존 스크린샷 (Phase 7 검증 시)

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc16-demo/step-functions-graph-succeeded.png)

![S3 출력 버킷](../../../../docs/screenshots/masked/uc16-demo/s3-output-bucket.png)

![DynamoDB retention 테이블](../../../../docs/screenshots/masked/uc16-demo/dynamodb-retention-table.png)

### 재검증 시 UI/UX 대상 화면 (권장 촬영 목록)

- S3 출력 버킷(ocr-results/, classified/, redacted/, compliance/)
- Textract OCR 결과 JSON 미리보기(Cross-Region us-east-1)
- 마스킹(Redaction)된 문서 미리보기
- DynamoDB retention 테이블(FOIA 기한 관리)
- FOIA 리마인더 SNS 메일 알림
- OpenSearch 인덱스(IndexGeneration 결과, OpenSearchMode 활성 시)
- FSx for ONTAP 볼륨 상의 AI 산출물(FSXN_S3AP 모드 시)

### 촬영 가이드

1. **사전 준비**:
   - `bash scripts/verify_phase7_prerequisites.sh`로 전제 확인(공통 VPC/S3 AP 유무)
   - `UC=government-archives bash scripts/package_generic_uc.sh`로 Lambda 패키지
   - `bash scripts/deploy_generic_ucs.sh UC16`로 배포

2. **샘플 데이터 배치**:
   - S3 AP Alias를 통해 `archives/` 프리픽스에 샘플 PDF/이미지 업로드
   - Step Functions `fsxn-government-archives-demo-workflow` 시작(입력 `{}`)

3. **촬영**(CloudShell·터미널은 닫고, 브라우저 오른쪽 위의 사용자 이름은 가린다):
   - S3 출력 버킷 `fsxn-government-archives-demo-output-<account>` 전체 보기
   - OCR / Classification / Redaction 각 단계의 출력 JSON 미리보기
   - DynamoDB retention 테이블의 항목 목록
   - SNS FOIA 리마인더 메일

4. **마스킹 처리**:
   - `python3 scripts/mask_uc_demos.py government-archives-demo`로 자동 마스킹
   - `docs/screenshots/MASK_GUIDE.md`에 따라 필요에 맞게 추가 마스킹

5. **정리**:
   - `bash scripts/cleanup_generic_ucs.sh UC16`로 삭제
   - VPC Lambda ENI 해제에 15-30분(AWS 사양)
