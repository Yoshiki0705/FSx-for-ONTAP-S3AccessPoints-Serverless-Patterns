# 방위·우주 — 위성 이미지 분석 파이프라인 Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | 한국어 | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

위성 이미지 데이터(Sentinel, Landsat, 상용 SAR)가 늘어나면서, 기존 NAS의 복사 기반 워크플로는 시간과 비용이 과제가 되고 있다. 이 데모에서는 FSx for ONTAP S3 Access Point를 통한 zero-copy 아키텍처와, Step Functions로 위성 이미지 타일링·객체 탐지·변화 탐지·Geo enrichment를 자동화하는 파이프라인을 시연한다. NTFS ACL 연동으로 보안을 유지하면서 서버리스 처리를 실현한다.

## Target Audience & Persona

| 항목 | 내용 |
|------|------|
| **유스케이스 ID** | UC15 |
| **산업** | 방위·우주 |
| **주요 페르소나** | 국방부 영상정보 분석관 / 우주상황 감시 담당 |
| **역할** | 위성 이미지 수집·분석 및 변화 탐지 보고서 작성 |
| **과제** | 대량의 위성 이미지를 수작업으로 처리하고 있어 즉시성·포괄성에 한계가 있다 |
| **기대하는 성과** | AI/ML의 자동 객체 탐지와 변화 탐지로 분석 주기를 수 시간에서 수 분으로 단축 |
| **기술 수준** | GIS 도구 조작에 숙달, 클라우드 인프라는 기초 수준 |

## Demo Scenario

```mermaid
graph LR
    A[위성 이미지 수집] --> B[FSx for ONTAP S3 AP]
    B --> C[Step Functions 워크플로]
    C --> D[Discovery]
    D --> E[Tiling]
    E --> F[Object Detection<br/>Rekognition/SageMaker]
    F --> G[Change Detection]
    G --> H[Geo Enrichment]
    H --> I[Alert Generation]
    I --> J[SNS 알림]
    F --> K[S3 출력 버킷]
    G --> L[DynamoDB 변화 이력]
```

**워크플로 개요**:

1. 위성 이미지(GeoTIFF)를 FSx for ONTAP 볼륨에 배치(S3 AP를 통해 접근 가능)
2. Step Functions가 이미지를 자동으로 발견·타일링
3. 이미지 크기에 따라 Rekognition(< 5MB) 또는 SageMaker(≥ 5MB)로 객체 탐지
4. geohash 기반 변화 탐지로 과거 이미지와 비교
5. 좌표 정보가 포함된 enriched 탐지 결과 생성
6. 이상 감지 시 SNS로 알림 전송

## 단계별 배포 및 검증 절차

### Step 1: 사전 요구 사항 확인

다음 환경이 갖춰져 있는지 확인하십시오:

- AWS 계정, ap-northeast-1 리전
- FSx for ONTAP + S3 Access Point 구성 완료
- `defense-satellite/template-deploy.yaml` 배포 완료(`EnableSageMaker=false`)
- AWS CLI v2 설치 완료
- 적절한 IAM 권한(CloudFormation, Step Functions, S3, Lambda, Rekognition)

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/defense-satellite
```

### Step 3: 테스트용 샘플 데이터 배치

```bash
# 샘플 GeoTIFF를 S3 Access Point를 통해 업로드
aws s3 cp sample-satellite.tif \
  s3://<s3-ap-arn>/satellite/2026/05/tokyo_bay.tif
```

### Step 4: SAM 빌드와 배포

```bash
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

sam deploy \
  --stack-name fsxn-uc15-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-ap-ext-s3alias> \
    VpcId=<vpc-id> \
    PrivateSubnetIds=<subnet-ids> \
    NotificationEmail=ops@example.com \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --region ap-northeast-1
```

배포 완료까지 약 5분. CloudFormation 콘솔에서 스택 상태가 `CREATE_COMPLETE`가 되는지 확인.

### Step 5: 워크플로 수동 실행

```bash
# Step Functions 실행
aws stepfunctions start-execution \
  --state-machine-arn <uc15-StateMachineArn> \
  --input '{}'
```

- AWS 콘솔에서 Step Functions 그래프 확인(Discovery → Map → Tiling → ObjectDetection → ChangeDetection → GeoEnrichment → AlertGeneration)
- SUCCEEDED까지의 실행 시간 확인(보통 2-3분)

### Step 6: 출력 결과 확인

S3 출력 버킷의 계층 확인:

```bash
# 타일링 결과
aws s3 ls s3://<output-bucket>/tiles/

# 객체 탐지 결과
aws s3 ls s3://<output-bucket>/detections/

# Geo enriched 결과
aws s3 ls s3://<output-bucket>/enriched/
```

출력 구조:
- `tiles/YYYY/MM/DD/<basename>/metadata.json`
- `detections/<tile_key>_detections.json`
- `enriched/YYYY/MM/DD/<tile_id>.json`

추가 확인:
- CloudWatch Logs에서 EMF 메트릭 확인
- DynamoDB `change-history` 테이블에서 변화 탐지 이력 확인
- SNS 알림 메일 수신 확인

## 검증 체크리스트

| # | 검증 항목 | 기대 결과 | 확인 방법 |
|---|----------|----------|----------|
| 1 | CloudFormation 스택 생성 | `CREATE_COMPLETE` | AWS 콘솔 |
| 2 | Step Functions 실행 | `SUCCEEDED` | 실행 이력 |
| 3 | 타일링 출력 | `tiles/` 아래에 metadata.json | S3 버킷 |
| 4 | 객체 탐지 출력 | `detections/` 아래에 JSON | S3 버킷 |
| 5 | Geo enrichment 출력 | `enriched/` 아래에 JSON | S3 버킷 |
| 6 | 변화 탐지 이력 | DynamoDB에 레코드 추가 | DynamoDB 콘솔 |
| 7 | 알림 통지 | SNS 메일 수신 | 메일 확인 |
| 8 | EMF 메트릭 | CloudWatch에 사용자 지정 메트릭 | CloudWatch 콘솔 |

## 자주 묻는 질문과 답변

**Q. SAR 데이터(Sentinel-1의 HDF5)는 어떻게 처리하나요?**
A. Discovery Lambda에서 `image_type=sar`로 분류하며, Tiling은 HDF5 파서로 구현할 수 있습니다(rasterio 또는 h5py). Object Detection에는 전용 SAR 분석 모델(SageMaker)이 필요합니다.

**Q. 이미지 크기 임계값(5MB)의 근거는?**
A. Rekognition DetectLabels API의 Bytes 파라미터 상한입니다. S3 경유라면 15MB까지 가능합니다. 프로토타입은 Bytes 경로를 채택했습니다.

**Q. 변화 탐지의 정확도는?**
A. 현재 구현은 bbox 면적 기반의 간이 비교입니다. 본격 운영에서는 SageMaker의 시맨틱 세그멘테이션을 권장합니다.

**Q. GovCloud로 이전할 수 있나요?**
A. 같은 템플릿에서 `ap-northeast-1` → `us-gov-west-1`로 변경하면 됩니다. DoD CC SRG, CSfC, FedRAMP에 대응합니다.

**Q. 비용 최적화 포인트는?**
A. SageMaker Endpoint는 실제 운영 시에만 활성화합니다(`EnableSageMaker=true`). 개발·데모 시에는 Rekognition만으로 충분합니다.

## 문제 해결

| 증상 | 원인 | 해결책 |
|------|------|--------|
| Step Functions가 `FAILED` | Lambda 타임아웃 | Lambda 메모리·타임아웃 값을 늘린다. VPC Lambda의 경우 ENI 생성 대기일 수 있음 |
| S3 AP에서 `AccessDenied` | IAM 정책의 Resource ARN 형식이 잘못됨 | `arn:aws:s3:{region}:{account}:accesspoint/{name}/object/*` 형식 사용 |
| Rekognition이 `ImageTooLargeException` | 이미지가 5MB 초과 | `EnableSageMaker=true`로 다시 배포하거나 S3 경유 DetectLabels 사용 |
| DynamoDB에 변화 탐지 레코드가 없음 | 첫 실행이라 비교 대상이 없음 | 두 번째 실행부터 변화 탐지가 동작(첫 실행은 기준선 생성) |
| SNS 알림이 오지 않음 | 메일 구독이 확인되지 않음 | SNS 구독 확인 메일을 승인한다 |
| 배포 시 `ROLLBACK_COMPLETE` | 파라미터 부족·권한 부족 | CloudFormation 이벤트에서 오류 상세를 확인 |

> 배포나 실행에서 문제가 발생하면 공통 [배포 가이드](../../../../docs/en/deployment-guide.md#troubleshooting)를 참조하십시오.
> 일반적인 배포 오류와 함께 "실행은 성공했지만 결과가 비어 있는" 증상을 증상별로 정리해 두었습니다.

---

## 출력 위치: OutputDestination으로 선택 가능 (Pattern B)

UC15 defense-satellite는 2026-05-11 업데이트로 `OutputDestination` 파라미터를 지원합니다
(`docs/output-destination-patterns.md` 참조).

**대상 워크로드**: 위성 이미지 타일링 / 객체 탐지 / Geo enrichment

**2가지 모드**:

### STANDARD_S3 (기본값, 기존 방식)
새 S3 버킷(`${AWS::StackName}-output-${AWS::AccountId}`)을 생성하고
AI 산출물을 그곳에 기록합니다. Discovery Lambda의 manifest만 S3 Access Point에
기록됩니다(기존과 동일).

```bash
# 전제: AWS SAM CLI가 필요합니다. sam build가 코드와 공유 레이어를 자동으로 패키징합니다.
sam build

sam deploy \
  --stack-name fsxn-defense-satellite-demo \
  --parameter-overrides \
    OutputDestination=STANDARD_S3 \
    ... (기타 필수 파라미터)
```

### FSXN_S3AP ("no data movement" 패턴)
타일링 metadata, 객체 탐지 JSON, Geo enrichment된 탐지 결과를 FSx for ONTAP S3 Access Point
를 통해 원본 위성 이미지와 **같은 FSx for ONTAP 볼륨**에 다시 기록합니다.
분석 담당자가 SMB/NFS의 기존 디렉터리 구조 안에서 AI 산출물을 직접 참조할 수 있습니다.
표준 S3 버킷은 생성되지 않습니다.

```bash
sam deploy \
  --stack-name fsxn-defense-satellite-demo \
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
- AlertGeneration Lambda는 SNS만 사용하므로 `OutputDestination`의 영향을 받지 않습니다
- AWS 사양에서 비롯된 제약은
  [프로젝트 README](../README.ko.md)
  및 [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md)를 참조

---

## 정리

데모가 끝나면 다음 절차로 리소스를 삭제하십시오:

```bash
# CloudFormation 스택 삭제
aws cloudformation delete-stack \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# 삭제 완료 대기
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-uc15-demo \
  --region ap-northeast-1

# S3 출력 버킷 수동 삭제(버킷이 비어 있지 않은 경우)
aws s3 rb s3://fsxn-uc15-demo-output-<account-id> --force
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

![Step Functions Graph view（SUCCEEDED）](../../../../docs/screenshots/masked/uc15-demo/step-functions-graph-succeeded.png)

![S3 출력 버킷](../../../../docs/screenshots/masked/uc15-demo/s3-output-bucket.png)

![S3 Enriched 출력](../../../../docs/screenshots/masked/uc15-demo/s3-enriched-output.png)

![DynamoDB 변경 이력 테이블](../../../../docs/screenshots/masked/uc15-demo/dynamodb-change-history-table.png)

![SNS 알림 토픽](../../../../docs/screenshots/masked/uc15-demo/sns-notification-topics.png)

### 재검증 시 UI/UX 대상 화면 (권장 촬영 목록)

- S3 출력 버킷(detections/, geo-enriched/, alerts/)
- Rekognition 위성 이미지 객체 탐지 결과 JSON 미리보기
- GeoEnrichment 좌표 포함 탐지 결과
- SNS 알림 메일
- FSx for ONTAP 볼륨 상의 AI 산출물(FSXN_S3AP 모드 시)

### 촬영 가이드

1. **사전 준비**:
   - `bash scripts/verify_phase7_prerequisites.sh`로 전제 확인(공통 VPC/S3 AP 유무)
   - `UC=defense-satellite bash scripts/package_generic_uc.sh`로 Lambda 패키지
   - `bash scripts/deploy_generic_ucs.sh UC15`로 배포

2. **샘플 데이터 배치**:
   - S3 AP Alias를 통해 `satellite-imagery/` 프리픽스에 샘플 GeoTIFF 업로드
   - Step Functions `fsxn-defense-satellite-demo-workflow` 시작(입력 `{}`)

3. **촬영**(CloudShell·터미널은 닫고, 브라우저 오른쪽 위의 사용자 이름은 가린다):
   - S3 출력 버킷 `fsxn-defense-satellite-demo-output-<account>` 전체 보기
   - AI/ML 출력 JSON 미리보기(detections, geo-enriched)
   - SNS 메일 알림(AlertGeneration에서 온 알림)

4. **마스킹 처리**:
   - `python3 scripts/mask_uc_demos.py defense-satellite-demo`로 자동 마스킹
   - `docs/screenshots/MASK_GUIDE.md`에 따라 필요에 맞게 추가 마스킹

5. **정리**:
   - `bash scripts/cleanup_generic_ucs.sh UC15`로 삭제
   - VPC Lambda ENI 해제에 15-30분(AWS 사양)
