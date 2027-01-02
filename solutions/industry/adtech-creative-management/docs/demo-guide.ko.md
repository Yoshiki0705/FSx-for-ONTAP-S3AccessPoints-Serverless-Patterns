# 크리에이티브 에셋 관리 — 에셋 카탈로그화와 브랜드 컴플라이언스 검사 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

이 데모에서는 광고 크리에이티브 에셋의 자동 카탈로그화와 브랜드 컴플라이언스 검사 파이프라인을 시연한다. Rekognition을 통한 비주얼 분석과 Bedrock을 통한 브랜드 가이드라인 준수 검사로 광고 제작의 품질 관리를 자동화한다.

**데모의 핵심 메시지**: 크리에이티브 에셋을 AI가 자동 분석하여 브랜드 가이드라인 준수를 검증하고, 에셋 카탈로그를 자동 생성한다.

**예상 소요 시간**: 3~5분

---

## Target Audience & Persona

| 항목 | 상세 |
|------|------|
| **직책** | 크리에이티브 운영 매니저 / 브랜드 매니저 |
| **일상 업무** | 에셋 관리, 브랜드 가이드라인 준수 확인, 컴플라이언스 리뷰 |
| **과제** | 대량의 크리에이티브 에셋의 브랜드 준수를 효율적으로 확인하고 문제 콘텐츠를 조기에 발견하고 싶다 |
| **기대하는 성과** | 에셋 카탈로그 작성 공수 절감과 컴플라이언스 위반의 조기 탐지 |

### Persona: 사토 씨(크리에이티브 운영 매니저)

- 매일 수백 건의 크리에이티브 에셋(배너, 동영상, SNS용 이미지)을 관리
- "브랜드 가이드라인에 어긋나는 에셋을 사전에 자동 탐지하여 리뷰 부담을 줄이고 싶다"
- 에셋의 메타데이터 부여와 카탈로그화를 자동화하여 검색성을 높이고 싶다

---

## Demo Scenario: 크리에이티브 에셋의 카탈로그화와 컴플라이언스 검사

### 워크플로 전체 그림

```
크리에이티브 에셋  →  자동 탐지  →  비주얼 분석 / 브랜드 검사  →  에셋 카탈로그
 (FSx for ONTAP)              S3 AP        Rekognition / Textract / Bedrock     S3 + SNS 알림
```

---

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

```bash
# AWS CLI 버전 확인
aws --version   # v2.x 필수

# SAM CLI 버전 확인
sam --version   # 1.x 이상

# Python 버전 확인
python3 --version  # 3.9 이상

# AWS 자격 증명 확인
aws sts get-caller-identity
```

### Step 2: 리포지토리 복제와 디렉터리 이동

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/adtech-creative-management
```

### Step 3: 테스트용 샘플 데이터 배치

FSx for ONTAP 볼륨에 다음 구조로 샘플 데이터를 배치합니다:

```
/creative-assets/
  campaigns/
    summer-2026/
      banner-001.jpeg       # 웹 배너 광고
      banner-002.png        # SNS용 이미지
      video-001.mp4         # 동영상 광고(15초)
  brand/
    logo-usage-001.png      # 로고 사용 예
    product-shot-001.tiff   # 상품 촬영 이미지
```

**브랜드 가이드라인 JSON(output 버킷에 배치)**:
```json
{
  "brand_name": "SampleBrand",
  "required_terms": ["SampleBrand", "공식"],
  "prohibited_terms": ["최저가", "No.1", "업계 최초"],
  "required_disclaimers": ["※개인의 감상입니다", "※효과에는 개인차가 있습니다"],
  "prohibited_moderation_categories": ["Explicit Nudity", "Violence", "Drugs"],
  "dimension_constraints": {
    "min_width": 300,
    "min_height": 250,
    "max_file_size_mb": 5000
  }
}
```


**NFS 마운트와 파일 배치 예:**

```bash
# FSx for ONTAP NFS 마운트
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# 샘플 데이터 배치
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM 빌드와 배포

```bash
# SAM 빌드
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

# 배포(samconfig.toml.example을 복사하여 편집)
cp samconfig.toml.example samconfig.toml
# samconfig.toml의 parameter_overrides 편집

# 또는 직접 배포
sam deploy \
  --stack-name fsxn-adtech-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    BrandGuidelinesS3Key=brand-guidelines.json \
    ModerationConfidenceThreshold=80 \
    MaxTagsPerAsset=50 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: 배포 확인

```bash
# 스택 상태 확인
aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Lambda 함수 목록 확인
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'adtech')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: 워크플로 수동 실행

```bash
# Step Functions ARN 가져오기
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 워크플로 수동 실행
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: 실행 상태 모니터링

```bash
# 실행 상태 확인
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# 단계별 실행 이력 확인
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: 출력 결과 확인

```bash
# 출력 버킷 이름 가져오기
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-adtech-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# 실행 ID로 보고서 확인
EXECUTION_ID=$(echo $EXECUTION_ARN | rev | cut -d':' -f1 | rev)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/ --region ap-northeast-1

# 에셋 카탈로그(JSON) 확인
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/asset-catalog.json \
  - --region ap-northeast-1 | python3 -m json.tool

# 플래그가 붙은 에셋(모더레이션 위반) 확인
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/${EXECUTION_ID}/flagged-assets.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: CloudWatch 메트릭 확인

```bash
# 처리 통계 메트릭 확인
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=adtech-creative-management \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## 검증 체크리스트

| 확인 항목 | 확인 방법 | 기대 결과 |
|------------|---------|--------------|
| 미디어 파일 탐지 | Step Functions 실행 로그 | Discovery 단계가 에셋 파일 수를 반환 |
| 레이블 추출 | `asset-catalog.json` 확인 | 각 에셋에 최대 50개 태그가 부여되어 있다 |
| 모더레이션 검사 | `flagged-assets.json` 확인 | 문제 콘텐츠가 플래그와 함께 나열되어 있다 |
| 텍스트 추출 | 에셋 카탈로그 확인 | 텍스트 오버레이가 추출되어 있다 |
| 브랜드 준수 검사 | 카탈로그의 compliance_status 확인 | compliant / non-compliant가 올바르게 판정된다 |
| SNS 알림 | 메일 수신 확인 | 모더레이션 위반이 있을 때만 알림 메일이 도착한다 |

---

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Discovery Lambda 타임아웃 | VPC 내에서 S3 AP로의 접근 실패 | NetworkOrigin 설정을 확인. Internet Origin AP인 경우 VPC 밖에서 실행하거나 NAT Gateway 경유가 필요 |
| Rekognition 호출 오류 | 리전 미지원 또는 모델 액세스 미허용 | Rekognition을 해당 리전에서 사용할 수 있는지 확인 |
| Textract 호출 오류 | 크로스 리전 설정 미비 | shared/cross_region_client.py의 us-east-1 설정을 확인 |
| Bedrock 호출 실패 | 모델 액세스 미허용 | Bedrock 콘솔에서 모델 액세스를 활성화 |
| S3 AP에서 `AccessDenied` | IAM 정책의 ARN 형식이 잘못됨 | `arn:aws:s3:{region}:{account}:accesspoint/{name}` 형식을 사용하는지 확인 |
| 브랜드 가이드라인을 찾지 못함 | S3 키가 잘못됨 | `BrandGuidelinesS3Key` 파라미터와 output 버킷 내 파일 경로를 확인 |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## Storyboard(5개 섹션 / 3~5분)

### Section 1: Problem Statement（0:00–0:45）

**내레이션 요지**:
> 매일 수백 건의 크리에이티브 에셋이 제작된다. 수작업으로 브랜드 가이드라인 준수를 확인하려면 공수가 들고, 문제 콘텐츠를 놓칠 위험이 있다.

**Key Visual**: 크리에이티브 에셋 목록, 브랜드 가이드라인 PDF

### Section 2: Data Discovery（0:45–1:30）

**내레이션 요지**:
> EventBridge Scheduler가 매일 00:00 UTC에 워크플로를 시작한다. Discovery Lambda가 S3 AP를 통해 크리에이티브 에셋을 자동 탐지한다. 5 GB 이하의 미디어 파일을 필터링한다.

**Key Visual**: Step Functions 그래프, Discovery 단계의 실행 로그

### Section 3: Visual Analysis（1:30–2:30）

**내레이션 요지**:
> Visual Analyzer가 Rekognition으로 각 에셋을 분석한다. 레이블 추출(최대 50개 태그), 텍스트 탐지, 모더레이션 검사를 실행한다. 문제 콘텐츠에는 자동으로 플래그를 붙인다.

**Key Visual**: Rekognition 레이블 결과, 모더레이션 탐지 결과

### Section 4: Brand Compliance（2:30–3:45）

**내레이션 요지**:
> Textract가 텍스트 오버레이를 추출한다. Bedrock이 브랜드 용어 가이드라인과 대조하여 준수/비준수를 판정한다. 금지 용어나 필수 면책 조항의 유무를 검사한다.

**Key Visual**: 텍스트 추출 결과, 브랜드 준수 검사 결과(compliant / non-compliant)

### Section 5: Asset Catalog（3:45–5:00）

**내레이션 요지**:
> Report Lambda가 에셋 카탈로그를 JSON + CSV로 자동 생성한다. 모더레이션 위반 에셋은 "requires-review"로 플래그가 붙고 SNS로 알림이 간다. 리뷰 담당자는 문제 에셋만 확인하면 된다.

**Key Visual**: 에셋 카탈로그 JSON, CSV 파일, SNS 알림 메일

---

## 정리

```bash
# 출력 버킷의 데이터 삭제
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# 스택 삭제
aws cloudformation delete-stack \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

# 삭제 완료까지 대기
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-adtech-demo \
  --region ap-northeast-1

echo "정리 완료"
```

---

## Technical Notes

| 구성 요소 | 역할 |
|--------------|------|
| Step Functions | 워크플로 오케스트레이션(병렬 Map State) |
| Lambda (Discovery) | S3 AP에서 미디어 파일 탐지 |
| Lambda (Visual Analyzer) | Rekognition 레이블 + 모더레이션 + 텍스트 탐지 |
| Lambda (Text Compliance) | Textract 텍스트 추출 + Bedrock 브랜드 검사 |
| Lambda (Report) | 에셋 카탈로그 생성 + SNS 알림 |

### 폴백

| 시나리오 | 대응 |
|---------|------|
| Rekognition 호출 실패 | exponential backoff로 3회 재시도 후 오류 기록 |
| Textract 추출 실패 | exponential backoff로 3회 재시도 후 오류 기록 |
| Bedrock 추론 실패 | exponential backoff로 3회 재시도 후 SNS 알림 |
| 파일 손상·미지원 포맷 | 오류를 기록하고 나머지 파일을 계속 처리 |

---

*이 문서는 기술 프레젠테이션용 데모 영상 제작 가이드입니다.*
## 검증된 UI/UX 스크린샷

### 검증 상태

- ⏳ **E2E 검증**: 미실시(배포·실행 예정)
- 📸 **UI/UX 촬영**: 미실시(검증 후 촬영 예정)

### 권장 촬영 목록

다음 화면을 검증 시에 촬영할 예정입니다:

- Step Functions 워크플로 실행 성공 화면
- S3 출력 버킷의 디렉터리 구조
- AI/ML 처리 결과의 JSON 미리보기
- SNS 알림 메일
- CloudWatch 메트릭 대시보드

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc19-demo/step-functions-graph-view.png)

## 촬영 가이드

### 사전 준비

```bash
# Lambda 패키지 생성
cd solutions/industry/adtech-creative-management
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

# 배포
sam deploy --guided
```

### 촬영 절차

1. **샘플 데이터 배치**: S3 AP를 통해 테스트 파일을 업로드
2. **워크플로 실행**: Step Functions를 수동 실행
3. **화면 촬영**:
   - Step Functions 실행 그래프(SUCCEEDED 상태)
   - S3 출력 버킷 전체 보기
   - AI 처리 결과 JSON 미리보기
   - SNS 알림 메일(수신 확인)
4. **마스킹 처리**: `python3 scripts/mask_uc_demos.py <stack-name>`로 자동 마스킹

### 마스킹 대상

- AWS 계정 ID(12자리)
- 리소스 ID(vpc-xxx, subnet-xxx 등)
- IP 주소
- 이메일 주소
- 브라우저의 사용자 이름 표시

> 자세한 내용은 [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md)를 참조하십시오.

