# FPolicy 설정 가이드

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | [English](fpolicy-setup-guide-en.md) | 한국어 | [简体中文](fpolicy-setup-guide-zh-CN.md) | [繁體中文](fpolicy-setup-guide-zh-TW.md) | [Français](fpolicy-setup-guide-fr.md) | [Deutsch](fpolicy-setup-guide-de.md) | [Español](fpolicy-setup-guide-es.md)

**Phase 10 — ONTAP FPolicy 이벤트 드리븐 통합**

## 개요

이 가이드는 FSx for ONTAP의 FPolicy 기능을 사용하여
파일 작업 이벤트를 AWS 서비스(SQS → EventBridge → Step Functions)로
전달하기 위한 설정 절차를 설명한다.

## 사전 요구 사항

### AWS 측
- `shared/cfn/fpolicy-ingestion.yaml` 스택이 배포되어 있을 것
- `shared/cfn/fpolicy-routing.yaml` 스택이 배포되어 있을 것
- SQS Ingestion Queue URL을 확보했을 것
- FPolicy Engine Lambda ARN을 확보했을 것

### ONTAP 측
- FSx for ONTAP 파일 시스템이 생성되어 있을 것
- SVM(Storage Virtual Machine)이 구성되어 있을 것
- 관리자 권한으로 접근할 수 있을 것

## 아키텍처

```
ONTAP SVM (파일 작업)
  → FPolicy Engine (외부 서버 / Lambda)
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → UC별 EventBridge Rule
            → Step Functions
```

## ONTAP FPolicy 설정 절차

### Step 1: FPolicy 외부 엔진 등록

```bash
# ONTAP CLI로 외부 엔진을 등록 (ONTAP 9.11+ 권장 형식)
# Note: `vserver` 접두사는 더 이상 권장되지 않지만 하위 호환성이 있음
# FPolicy Engine Lambda의 Function URL 또는 ALB 엔드포인트를 지정

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**파라미터 설명:**
- `-vserver`: SVM 이름
- `-engine-name`: 엔진 식별 이름(임의)
- `-primary-servers`: FPolicy Engine의 엔드포인트 IP
- `-port`: FPolicy Engine의 수신 포트
- `-extern-engine-type`: `asynchronous`(비동기 모드 = 알림만, 차단 없음)
- `-ssl-option`: SSL 설정(운영 환경에서는 `server-auth` 권장)

### Step 2: FPolicy 이벤트 정의

```bash
# 감시 대상 파일 작업을 정의
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**파라미터 설명:**
- `-event-name`: 이벤트 정의 이름
- `-protocol`: 감시 프로토콜(`cifs` = SMB, `nfsv3`, `nfsv4`)
- `-file-operations`: 감시 대상 작업
- `-filters`: `first-write` = 첫 번째 쓰기만 알림(중복 감소)

### Step 3: FPolicy 정책 생성

```bash
# FPolicy 정책을 생성
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**파라미터 설명:**
- `-policy-name`: 정책 이름
- `-events`: Step 2에서 만든 이벤트 정의
- `-engine`: Step 1에서 만든 외부 엔진
- `-is-mandatory`: `false` = 엔진 연결에 실패해도 파일 작업을 허용

### Step 4: FPolicy 정책 활성화

```bash
# 정책을 활성화 (우선순위 1 = 최고 우선순위)
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5: 범위 설정(선택 사항)

```bash
# 특정 볼륨/디렉터리만 감시하는 경우
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## 동작 확인

### FPolicy 연결 상태 확인

```bash
# FPolicy 엔진의 연결 상태를 확인
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# FPolicy 정책의 상태를 확인
fpolicy show \
  -vserver <svm_name>
```

### 테스트 파일 생성

```bash
# SMB/NFS를 통해 테스트 파일을 생성
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# SQS 큐에 메시지가 도착했는지 확인
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### EventBridge 이벤트 확인

```bash
# CloudWatch Logs에서 Bridge Lambda의 로그를 확인
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## 문제 해결

### 문제 1: FPolicy 엔진이 연결되지 않음

**증상**: `fpolicy show-engine`에서 `disconnected` 상태

**원인과 대처:**
1. Security Group에서 포트 9898 인바운드가 허용되어 있는지 확인
2. FPolicy Engine의 엔드포인트 IP가 올바른지 확인
3. FPolicy Engine Lambda/ECS 태스크가 기동 중인지 확인

### 문제 2: 이벤트가 SQS에 도착하지 않음

**증상**: 파일 작업 후에도 SQS 큐가 비어 있음

**원인과 대처:**
1. FPolicy 정책이 활성화되어 있는지 확인(`fpolicy show`)
2. 범위 설정에 대상 볼륨이 포함되어 있는지 확인
3. FPolicy Engine Lambda의 CloudWatch Logs에서 오류를 확인
4. `-is-mandatory false`가 설정되어 있는지 확인(true이면 연결 실패 시 파일 작업이 차단됨)

### 문제 3: 스키마 검증 실패

**증상**: DLQ에 메시지가 쌓임

**원인과 대처:**
1. DLQ 메시지의 `validation_errors` 필드를 확인
2. FPolicy Engine의 이벤트 변환 로직을 확인
3. JSON Schema(`shared/schemas/fpolicy-event-schema.json`)와의 정합성을 확인

### 문제 4: EventBridge 규칙이 일치하지 않음

**증상**: SQS → EventBridge는 성공하지만 Step Functions가 시작되지 않음

**원인과 대처:**
1. EventBridge 규칙의 패턴을 확인(파일 경로 접두사, 확장자)
2. CloudTrail에서 EventBridge 이벤트의 전달 상태를 확인
3. Step Functions의 실행 역할에 `states:StartExecution` 권한이 있는지 확인

## 보안 고려 사항

### 운영 환경 권장 설정

1. **SSL/TLS**: `-ssl-option server-auth`로 암호화 통신을 활성화
2. **네트워크 분리**: FPolicy Engine을 Private Subnet에 배치
3. **IAM 최소 권한**: FPolicy Engine Lambda에는 SQS 전송만 허용
4. **DLQ 모니터링**: DLQ 메시지 수에 대한 알람을 설정
5. **로그 보존**: CloudWatch Logs의 보존 기간을 설정(30일 권장)

### Lambda 패키징 주의 사항 (Phase 10 배포 노하우)

1. **jsonschema 버전**: `4.17.x`를 사용할 것. `4.18+`는 `rpds-py`에 의존하며, ARM64 Lambda 환경에서 네이티브 바이너리 호환성 문제가 발생한다
2. **스키마 파일 배치**: `fpolicy-event-schema.json`은 `handler.py`와 같은 디렉터리에 배치
3. **SCHEMA_PATH 환경 변수**: Lambda 환경 변수로 `fpolicy-event-schema.json`(상대 경로)을 지정
4. **패키징 스크립트**: `scripts/package_fpolicy_lambdas.sh`를 사용하여 재현 가능한 빌드를 실행
5. **Guard Hook**: `Resource: "*"`는 Guard 규칙 위반. `arn:aws:cloudwatch:${Region}:${AccountId}:*` 형식을 사용

### EventBridge Archive의 제한 사항

EventBridge Archive 리소스는 CloudFormation의 PropertyValidation에서 실패하는 경우가 있다.
Archive가 필요하면 메인 스택과 별도로 수동 생성하거나, 스택 업데이트로 추가한다.

### FPolicy Server (ECS Fargate) 배포 노하우

#### NLB 경유 FPolicy 연결 문제 (중요)

**검증 결과: ONTAP FPolicy는 NLB TCP 패스스루를 통해서는 핸드셰이크가 완료되지 않았다.**

- NLB는 TCP 연결을 수립하지만 FPolicy NEGO_REQ/RESP 핸드셰이크가 완료되지 않는다
- 원인은 ONTAP FPolicy의 external-engine 세션 관리와 NLB/Fargate 타깃 경로의 상호작용으로 추정된다(소스 IP 보존, 헬스 체크 간섭, 연결 재사용 의미론 등)
- 이는 이 검증 환경에서의 관측 결과이며, NLB의 일반적인 제한으로 단정하는 것은 아니다
- ONTAP external-engine에는 **Fargate 태스크의 직접 Private IP**를 지정할 것
- NLB는 헬스 체크 + 서비스 디스커버리 용도로만 사용

#### Fargate Direct IP 운영 전제

- `DesiredCount=1`을 전제로 한 설계(IP Updater Lambda는 단일 태스크 IP를 ONTAP에 등록)
- ONTAP이 TCP 연결을 시작하므로 Security Group에서 **inbound TCP 9898**을 허용해야 함
- `is-mandatory: false` 설정 시, 서버 연결이 끊어진 동안 이벤트는 드롭된다(파일 작업은 계속)
- 이벤트 손실이 0이어야 한다면 ONTAP Persistent Store (9.14.1+)를 검토
- IP Updater Lambda가 ECS Task State Change를 감지하여 ONTAP REST API로 자동 갱신한다

#### 타임아웃 설정

- 서버의 `conn.settimeout`은 **300초 이상**으로 설정할 것
- ONTAP의 `keep_alive_interval` 기본값은 2분(120초)
- 타임아웃이 keep_alive_interval 이하이면 KEEP_ALIVE를 수신하기 전에 연결이 끊어진다

#### VPC Endpoints 요건

ECS Fargate (Private Subnet)에는 다음 VPC Endpoints가 필수:

| Endpoint | Type | 용도 |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | 컨테이너 이미지 풀 |
| `com.amazonaws.<region>.ecr.api` | Interface | ECR 인증 토큰 획득 |
| `com.amazonaws.<region>.s3` | Gateway | ECR 이미지 레이어(S3 경유) |
| `com.amazonaws.<region>.logs` | Interface | CloudWatch Logs 출력 |
| `com.amazonaws.<region>.sts` | Interface | IAM 역할 인증 |
| `com.amazonaws.<region>.sqs` | Interface | SQS 메시지 전송(realtime 모드) |

#### Security Group 설정

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (VPC Endpoints 경유)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (VPC CIDR 전체)
```

#### NFSv3 이벤트 설정

FPolicy 이벤트는 프로토콜별로 생성해야 한다:

```bash
# CIFS (SMB)용
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# NFSv3용 (별도 이벤트로 생성)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# 정책에 두 이벤트를 연결
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## SMB (CIFS) 테스트 절차 (Active Directory 필수)

### 사전 요구 사항 (SMB 추가)

- AWS Managed Microsoft AD (또는 Self-Managed AD)
- FSx for ONTAP SVM이 AD 도메인에 가입되어 있을 것 (**SVM 생성 시 AD 설정을 포함해야 함**)
- CIFS 공유가 생성되어 있을 것

### SMB 환경 구축 절차

```bash
# 1. AWS Managed Microsoft AD 생성 (20-30분)
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. FSx for ONTAP SVM 생성 (AD 가입 포함)
# 중요: 기존 NFS 전용 SVM에 나중에 CIFS를 추가할 수는 없다 (FSx for ONTAP의 제약)
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. 볼륨 생성 (NTFS 보안 스타일)
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. CIFS 공유 생성 (ONTAP REST API)
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. FPolicy 설정 (CIFS 이벤트)
# Engine: 동일한 fpolicy_aws_engine을 사용
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy: 동일한 구성

# 6. SMB 테스트
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. SQS 확인
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### SMB 고유 주의 사항

- **SVM 생성 시 AD 설정 필수**: FSx for ONTAP에서는 기존 NFS 전용 SVM에 나중에 CIFS 프로토콜을 추가할 수 없다
- **OU 지정**: AWS Managed AD에서는 `OU=Computers,OU=<domain>,DC=<domain>,DC=local`을 사용
- **SMB 포트 445**: SVM에 CIFS 프로토콜이 포함되어 있는 경우에만 열린다
- **인증**: AD 사용자(`DOMAIN\username`)로 인증. `fsxadmin`으로는 SMB 인증 불가

---

## 관련 문서

- [이벤트 드리븐 README (퀵 스타트)](../event-driven/README.md)
- [이벤트 드리븐 아키텍처 설계](../event-driven/architecture-design.md)
- [FPolicy 설정 레퍼런스](../event-driven/fpolicy-configuration-reference.md)
- [FPolicy Server 배포 아키텍처](../event-driven/fpolicy-server-deployment-architecture.md)
- [마이그레이션 가이드](../event-driven/migration-guide.md)
- [ONTAP FPolicy 문서](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## E2E 검증 절차 (VPC 내 접근 필요)

다음 절차는 VPC 내 EC2 인스턴스에서 실행해야 한다.

### 사전 요구 사항

- VPC 내 EC2에 SSH로 접근할 수 있을 것
- FSx for ONTAP SVM 관리 엔드포인트(<SVM_MGMT_IP>)에 SSH로 접속할 수 있을 것
- fsxadmin 비밀번호를 알고 있을 것

### Step 1: NLB Private IP 확인

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2: ONTAP FPolicy 설정 (SVM 관리 CLI)

```bash
# EC2에서 FSx for ONTAP SVM으로 SSH 접속
ssh fsxadmin@<SVM_MGMT_IP>

# 외부 엔진 생성
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# 이벤트 정의
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# 정책 생성
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# 범위 설정
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# 활성화
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# 연결 확인
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3: 테스트 파일 생성

```bash
# NFSv4.1로 마운트 (권장)
# 중요: vers=4는 NFSv4.2로 협상되며 FPolicy는 이를 지원하지 않는다
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# 테스트 파일 생성
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4: FPolicy Server 로그 확인

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

기대되는 로그:
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5: SQS 메시지 확인

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6: EventBridge 이벤트 확인

EventBridge 커스텀 버스 `fsxn-fpolicy-events`에 이벤트가 도착했는지 확인한다.
테스트용 CloudWatch Logs 규칙을 만들어 확인한다.
