# 스마트시티 — 지리공간 데이터 분석 파이프라인 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

지자체의 도시 계획·재난 대응·인프라 보전에서 GIS 데이터 활용이 늘고 있지만, 분석은 ArcGIS / QGIS 같은 전문 소프트웨어 중심이라 자동화가 어려웠다. 이 데모에서는 FSx for ONTAP S3 AP + 서버리스로 CRS 정규화, 토지 이용 분류, 재난 위험 평가, Bedrock을 통한 도시 계획 보고서 생성을 자동화한다. 분석 담당자는 파일 서버 상의 GIS 데이터를 그대로 활용하면서 AI를 통한 고도의 지리공간 분석을 실현할 수 있다.

## Target Audience & Persona

| 항목 | 내용 |
|------|------|
| **유스케이스 ID** | UC17 |
| **산업** | 스마트시티 / 지자체 |
| **주요 페르소나** | 지자체 도시 계획 담당 / 스마트시티 추진실 |
| **역할** | 도시 계획 수립, 재난 위험 평가, 인프라 갱신 계획 |
| **과제** | GIS 분석의 전문성이 높아 도시 계획 보고서 작성에 시간이 걸린다 |
| **기대하는 성과** | AI의 자동 위험 평가와 Bedrock 보고서 생성으로 데이터 기반 도시 계획을 신속히 추진 |
| **기술 수준** | GIS 도구(QGIS 등)의 기본 조작, 클라우드는 초급 수준 |

## Demo Scenario

```mermaid
graph LR
    A[항공 사진/GIS 데이터] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 워크플로]
    C --> D[Preprocessing<br/>CRS 정규화]
    D --> E[Land Use<br/>토지 이용 분류]
    E --> F[Infrastructure<br/>인프라 평가]
    F --> G[Risk Map<br/>재난 위험 계산]
    G --> H[Report Generation<br/>Bedrock]
    H --> I[S3 출력 버킷]
    E --> J[DynamoDB<br/>landuse-history]
    G --> K[SNS 알림]
```

**워크플로 개요**:

1. 항공 사진(GeoTIFF)을 FSx for ONTAP 볼륨에 배치(S3 AP를 통해 접근)
2. CRS(좌표 참조계) 정규화로 혼재하는 데이터 소스를 통일
3. 토지 이용 분류(주거·상업·농지·산림 등)
4. 인프라 상태 평가
5. 홍수·지진·산사태의 재난 위험 점수 계산
6. Bedrock(Nova Lite)으로 도시 계획 보고서(Markdown) 자동 생성
7. DynamoDB에 토지 이용 이력을 시계열로 저장

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

다음 환경이 갖춰져 있는지 확인하십시오:

- AWS 계정, ap-northeast-1 리전
- FSx for ONTAP + S3 Access Point 구성 완료
- Bedrock Nova Lite v1:0 모델 사용 활성화(Bedrock 콘솔에서 모델 액세스를 활성화)
- AWS CLI v2 설치 완료
- 적절한 IAM 권한(CloudFormation, Step Functions, S3, Lambda, Bedrock)

```bash
# AWS CLI 확인
aws --version
aws sts get-caller-identity

# Bedrock 모델 액세스 확인
aws bedrock list-foundation-models \
  --query "modelSummaries[?modelId=='amazon.nova-lite-v1:0'].modelId" \
  --output text

# S3 Access Point 연결 확인
aws s3 ls s3://<your-ap-ext-s3alias>/ --max-items 5
```

### Step 2: 리포지토리 복제와 디렉터리 이동

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/smart-city-geospatial
```

### Step 3: 테스트용 샘플 데이터 배치

```bash
# 샘플 항공 사진 업로드(센다이시의 일부)
aws s3 cp sendai_district.tif \
  s3://<s3-ap-arn>/gis/2026/05/sendai.tif
```

### Step 4: SAM 빌드와 배포

```bash
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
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

배포 완료까지 약 5분. CloudFormation 콘솔에서 스택 상태가 `CREATE_COMPLETE`가 되는지 확인.

### Step 5: 워크플로 수동 실행

```bash
# Step Functions 실행
aws stepfunctions start-execution \
  --state-machine-arn <uc17-StateMachineArn> \
  --input '{}'
```

- AWS 콘솔에서 Step Functions 그래프 확인(Preprocessing → LandUse → Infrastructure → RiskMap → ReportGeneration)
- SUCCEEDED까지의 실행 시간 확인(보통 3-5분, Bedrock 보고서 생성 포함)

### Step 6: 출력 결과 확인

```bash
# CRS 정규화 메타데이터
aws s3 ls s3://<output-bucket>/preprocessed/

# 토지 이용 분류 결과
aws s3 ls s3://<output-bucket>/landuse/

# 재난 위험 맵
aws s3 ls s3://<output-bucket>/risk-maps/

# Bedrock 생성 보고서
aws s3 ls s3://<output-bucket>/reports/
```

출력 구조:
- `preprocessed/gis/2026/05/sendai.tif.metadata.json`(CRS 정보)
- `landuse/gis/2026/05/sendai.tif.json`(토지 이용 분포)
- `risk-maps/gis/2026/05/sendai.tif.json`(재난 위험 점수)
- `reports/2026/05/10/gis/2026/05/sendai.tif.md`(Bedrock 생성 보고서)

추가 확인:
- DynamoDB `landuse-history` 테이블에서 시계열 변화 확인
- Bedrock 생성 보고서의 Markdown 표시
- 홍수·지진·산사태 위험 점수 시각화(CRITICAL/HIGH/MEDIUM/LOW)

## 검증 체크리스트

| # | 검증 항목 | 기대 결과 | 확인 방법 |
|---|----------|----------|----------|
| 1 | CloudFormation 스택 생성 | `CREATE_COMPLETE` | AWS 콘솔 |
| 2 | Step Functions 실행 | `SUCCEEDED` | 실행 이력 |
| 3 | CRS 정규화 | `preprocessed/` 아래에 metadata.json | S3 버킷 |
| 4 | 토지 이용 분류 | `landuse/` 아래에 JSON | S3 버킷 |
| 5 | 위험 맵 생성 | `risk-maps/` 아래에 JSON(점수 포함) | S3 버킷 |
| 6 | Bedrock 보고서 | `reports/` 아래에 .md 파일 | S3 버킷 |
| 7 | 토지 이용 이력 | DynamoDB에 레코드 추가 | DynamoDB 콘솔 |
| 8 | 위험 알림 통지 | SNS 메일 수신(CRITICAL/HIGH 시) | 메일 확인 |

## 자주 묻는 질문과 답변

**Q. CRS 변환은 실제로 수행되나요?**
A. rasterio / pyproj Layer를 배치했을 때만 수행됩니다. `PYPROJ_AVAILABLE` 확인으로 폴백합니다.

**Q. Bedrock 모델의 선택 기준은?**
A. Nova Lite는 비용/정확도 균형이 좋습니다. 긴 문장이 필요하면 Claude Sonnet을 권장합니다.
A. Nova Lite는 일본어 보고서 생성에서 비용 효율이 높습니다. Claude 3 Haiku는 정확도를 우선할 때의 대안입니다.

**Q. Amazon Location Service와의 연계는?**
A. 향후 Location Service의 Geofence / Tracker와 통합하여 실시간 위치 정보 분석을 계획 중입니다.

**Q. 포인트 클라우드 데이터(LAS)를 처리할 수 있나요?**
A. 본격 운영 시 LAS Layer를 배포하면 가능합니다. 현재 프로토타입은 GeoTIFF만 지원합니다.

**Q. 위험 점수의 계산식은?**
A. 홍수(하천 거리·표고), 지진(활단층 거리·지반 종류), 산사태(경사각·강수량)의 복합 점수입니다.

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Bedrock이 `AccessDeniedException` | 모델 액세스가 활성화되지 않음 | Bedrock 콘솔에서 `amazon.nova-lite-v1:0`의 모델 액세스를 활성화 |
| CRS 정규화가 건너뛰어짐 | rasterio / pyproj Lambda Layer가 배치되지 않음 | `PYPROJ_AVAILABLE=false`의 폴백 모드로 동작(CRS는 그대로 유지) |
| S3 AP에서 `AccessDenied` | IAM 정책의 ARN 형식이 잘못됨 | `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 형식 사용 |
| Bedrock 보고서가 비어 있음 | 입력 토큰이 부족 | landuse / risk-maps의 출력이 정상적으로 생성되었는지 확인 |
| DynamoDB에 이력 레코드가 없음 | LandUse Lambda 오류 | CloudWatch Logs에서 Lambda 실행 로그를 확인 |
| Step Functions 타임아웃 | Bedrock 응답이 느림 | Lambda 타임아웃을 300초 이상으로 설정 |
| 배포 시 `ROLLBACK_COMPLETE` | Bedrock 모델 ID 지정 실수 | `BedrockModelId=amazon.nova-lite-v1:0`을 정확히 지정 |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## 출력 위치: OutputDestination으로 선택 가능 (Pattern B)

UC17 smart-city-geospatial은 2026-05-11 업데이트로 `OutputDestination` 파라미터를 지원합니다
(`docs/output-destination-patterns.md` 참조).

**대상 워크로드**: CRS 정규화 메타데이터 / 토지 이용 분류 / 인프라 평가 / 위험 맵 / Bedrock 생성 보고서

**2가지 모드**:

### STANDARD_S3 (기본값, 기존 방식)
새 S3 버킷(`${AWS::StackName}-output-${AWS::AccountId}`)을 생성하고
AI 산출물을 그곳에 기록합니다. Discovery Lambda의 manifest만 S3 Access Point에
기록됩니다(기존과 동일).

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (기타 필수 파라미터)
```

### FSXN_S3AP ("no data movement" 패턴)
CRS 정규화 메타데이터, 토지 이용 분류 결과, 인프라 평가, 위험 맵, Bedrock이 생성하는
도시 계획 보고서(Markdown)를 FSx for ONTAP S3 Access Point를 통해 원본 GIS 데이터와
**같은 FSx for ONTAP 볼륨**에 다시 기록합니다.
도시 계획 담당자가 SMB/NFS의 기존 디렉터리 구조 안에서 AI 산출물을 직접 참조할 수 있습니다.
표준 S3 버킷은 생성되지 않습니다.

```bash
sam deploy \
  --stack-name fsxn-smart-city-demo \
  --parameter-overrides \
    OutputDestination=FSXN_S3AP \
    OutputS3APPrefix=ai-outputs/ \
    S3AccessPointName=eda-demo-s3ap \
    ... (기타 필수 파라미터)
```

**주의 사항**:

- `S3AccessPointName` 지정을 강력히 권장(Alias 형식과 ARN 형식 모두 IAM에서 허용하기 위함)
- 객체 크기 상한은 50 GB(AWS 사양). 단일 PutObject는 5 GB까지이므로 5 GB를 넘으면 멀티파트 업로드 필수
- ChangeDetection Lambda는 DynamoDB만 사용하므로 `OutputDestination`의 영향을 받지 않습니다
- Bedrock 보고서는 Markdown(`text/markdown; charset=utf-8`)으로 기록되므로 SMB/NFS
  클라이언트의 텍스트 편집기에서 바로 열람할 수 있음
- AWS 사양에서 비롯된 제약은
  [프로젝트 README](../README.ko.md)
  및 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)를 참조

---

## 정리

데모가 끝나면 다음 절차로 리소스를 삭제하십시오:

```bash
# CloudFormation 스택 삭제
aws cloudformation delete-stack \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# 삭제 완료 대기
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc17-demo \
  --region ap-northeast-1

# S3 출력 버킷 수동 삭제(버킷이 비어 있지 않은 경우)
aws s3 rb s3://fsxn-uc17-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc17-demo/step-functions-graph-succeeded.png)

![S3 출력 버킷](../../../../docs/screenshots/masked/uc17-demo/s3-output-bucket.png)

![DynamoDB landuse_history 테이블](../../../../docs/screenshots/masked/uc17-demo/dynamodb-landuse-history-table.png)

### 재검증 시 UI/UX 대상 화면 (권장 촬영 목록)

- S3 출력 버킷(tiles/, land-use/, change-detection/, risk-maps/, reports/)
- Bedrock 생성 도시 계획 보고서(Markdown 미리보기)
- DynamoDB landuse_history 테이블(토지 이용 분류 이력)
- 위험 맵 JSON 미리보기(CRITICAL/HIGH/MEDIUM/LOW 분류)
- FSx for ONTAP 볼륨 상의 AI 산출물(FSXN_S3AP 모드 시 — SMB/NFS로 열람 가능한 Markdown 보고서)

### 촬영 가이드

1. **사전 준비**:
   - `bash scripts/verify_phase7_prerequisites.sh`로 전제 확인(공통 VPC/S3 AP 유무)
   - `UC=smart-city-geospatial bash scripts/package_generic_uc.sh`로 Lambda 패키지
   - `bash scripts/deploy_generic_ucs.sh UC17`로 배포

2. **샘플 데이터 배치**:
   - S3 AP Alias를 통해 `gis/` 프리픽스에 샘플 GeoTIFF 업로드
   - Step Functions `fsxn-smart-city-geospatial-demo-workflow` 시작(입력 `{}`)

3. **촬영**(CloudShell·터미널은 닫고, 브라우저 오른쪽 위의 사용자 이름은 가린다):
   - S3 출력 버킷 `fsxn-smart-city-geospatial-demo-output-<account>` 전체 보기
   - Bedrock 보고서 Markdown의 브라우저 미리보기
   - DynamoDB landuse_history 테이블의 항목 목록
   - 위험 맵 JSON의 구조 확인

4. **마스킹 처리**:
   - `python3 scripts/mask_uc_demos.py smart-city-geospatial-demo`로 자동 마스킹
   - `docs/screenshots/MASK_GUIDE.md`에 따라 필요에 맞게 추가 마스킹

5. **정리**:
   - `bash scripts/cleanup_generic_ucs.sh UC17`로 삭제
   - VPC Lambda ENI 해제에 15-30분(AWS 사양)
