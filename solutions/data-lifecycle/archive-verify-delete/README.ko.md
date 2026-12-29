# archive-verify-delete: 아카이브리스를 구현하는, 검증과 승인이 있는 아카이브·가져오기 워크플로

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | 한국어 | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **문서**: [Architecture (JA)](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## 개요

![2단 구성도. 아카이브 처리에서는 Amazon FSx for NetApp ONTAP 볼륨의 파일을 S3 Access Points를 통해 S3 버킷으로 복사하고, 정합성 검사와 승인 후에 원본을 삭제한다. 가져오기 처리에서는 S3 버킷의 객체를 S3 Access Points를 통해 볼륨으로 복사하며, 아무것도 삭제하지 않는다.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[어두운 배경 버전](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

Amazon FSx for NetApp ONTAP(이하 FSx for ONTAP. AWS의 관리형 파일 스토리지)의 볼륨(파일을 두는 곳)에는, 예를 들어 끝난 프로젝트의 파일이 수년째 남아 있지만 거의 열리지 않은 채 용량을 계속 차지합니다. 반대로 S3에 둔 데이터를 파일 접근 권한과 ONTAP 감사 로그 아래에서 쓰고 싶은 경우도 있습니다.

아카이브리스는 서버리스에서 서버의 위치와 리소스를 의식하지 않아도 되는 것처럼, 아카이브한 데이터의 위치와 리소스를 사용자(파일을 사용하는 사람)가 의식하지 않아도 되게 하는 개념입니다. 이름의 '리스(-less)'는 서버리스와 같은 뜻입니다. 서버가 없어지는 것이 아니라 사용자가 그 위치를 의식하지 않아도 되는 것이며, 아카이브도 그대로 남고 그 보관 위치를 사용자가 관리하지 않아도 됩니다.

archive-verify-delete(이 코드)는 그 개념을 FSx for ONTAP과 Amazon S3 사이에서 구현합니다. 처리는 2가지이며, 아카이브 처리(볼륨에서 S3 Glacier로)와 가져오기 처리(S3에서 볼륨으로)입니다. 아카이브리스라는 이름은 두 처리를 모두 가리킵니다.

- **아카이브**: 볼륨에 있는, 접근 빈도가 낮은 파일을 S3 Glacier 계열 스토리지 클래스(장기 보관용 저비용 클래스)의 버킷으로 복사합니다. 복사본이 원본과 일치하는지 무결성 검사로 확인하고 사람이 승인한 뒤에, 원본 파일을 볼륨에서 제거해 용량을 비웁니다.
- **가져오기**: S3의 데이터를 FSx for ONTAP 볼륨에 파일로 복사합니다. 파일은 파일 접근 권한(Windows ACL, UNIX 소유자)과 ONTAP 감사 로그 아래에 놓입니다. 아무것도 제거하지 않습니다.

이름 archive-verify-delete의 `delete`는 아카이브 처리에서 원본 파일을 제거하는 단계를 가리킵니다. 가져오기 처리은 아무것도 제거하지 않습니다.

두 처리 모두 AWS Step Functions(워크플로 서비스)와 AWS Lambda(함수 실행 서비스)로 만든, 확인과 승인이 있는 서버리스 워크플로입니다. 볼륨의 파일은 S3 Access Points(볼륨을 S3 API로 다루는 입구)를 통해 읽고 씁니다.

**아카이브리스의 범위.** 투명하게 열 수 있다는 뜻은 아닙니다. 아카이브하여 제거한 파일은 원래 경로에서 열 수 없습니다.

**되돌릴 때의 대기.** 되돌리려면 되돌리기 요청을 하고 S3 Glacier 객체의 복원을 기다립니다. 대기는 수 분에서 48시간이며, 스토리지 클래스와 `tier`(S3 Glacier 복원 속도의 지정)에 따라 정해집니다. 사용자는 이 대기를 받아들여야 합니다.

**위치를 추적하지 않아도 되게 하는 분담.** 원장(DynamoDB 테이블)이 모든 파일의 행선지를 기록합니다. 상태 머신(Step Functions 워크플로)이 복사, 무결성 검사, 제거, 되돌리기, 가져오기 작업을 합니다. 운영 중에 사람이 하는 일은 실행의 시작과 승인입니다. 이 밖에 초기 설정(Access Point 정책, 가져오기 전의 상위 폴더 ACL)과, 되돌린 뒤 볼륨을 NFS로 마운트한 호스트에서 소유자, 모드, 수정 시각을 다시 적용하는 일도 사람이 합니다. 실행을 시작하고 승인하는 사람을 이 문서에서는 '운영자'라고 부릅니다([이 문서에서 사용하는 용어](#이-문서에서-사용하는-용어)).

**얻을 수 있는 것.** 재사용할 수 있는 코드입니다. AWS SAM 템플릿이 상태 머신 2개(`archive`, `restore`)를 만들고, `IngestSourceBucketName`을 설정했을 때만 `ingest`를 더합니다. Lambda 함수는 최대 10개이며, 가져오기 함수와 ONTAP REST 함수는 해당 파라미터를 설정했을 때만 만들어집니다. 이 코드는 리포지터리 FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns(이하 패턴 리포지터리)의 `solutions/data-lifecycle/archive-verify-delete/`에 있습니다.

**대상 독자.**

- 자기 조직과 관련이 있는지 판단하려는 분(IT 관리자, 기획, 관리직): '볼륨의 용량을 비우고 싶다', 'S3 데이터를 파일 권한과 감사 아래에서 다루고 싶다'는 과제가 있는지 이 개요에서 판단할 수 있습니다. 파일을 제거하기 전에는 사람의 승인이 반드시 들어갑니다.
- 도입하는 엔지니어: AWS CLI와 AWS SAM CLI를 사용할 수 있고, FSx for ONTAP 볼륨에 S3 Access Points를 연결할 수 있는 분입니다.

**시작하는 방법.** 다음 둘 중 하나로 시작합니다. 전제(도구, 권한, Access Point의 조건)는 [준비물](#준비물)에 있습니다.

- 아카이브: 파일 5개 이하의 dry run으로 시작합니다. 원본 파일은 제거하지 않으며, 정할 값은 4개뿐입니다. [첫 dry run](#첫-dry-run)
- 가져오기: 몇 개의 객체를 운영자의 승인을 기다린 뒤에 가져옵니다. 승인 전에는 아무것도 복사하지 않습니다. [가져오기의 첫 실행](#가져오기의-첫-실행)

### 확인한 범위와 판단에 영향을 주는 제약

**확인한 범위.** 단위 테스트와 도쿄 리전(ap-northeast-1)의 실제 환경에서 확인했습니다. 확인한 내용과 확인하지 않은 내용은 [측정 기록](#측정-기록)와 [제약과 미확인 사항](#제약과-미확인-사항)에 있습니다.

**판단에 영향을 주는 제약.**

- 아카이브하여 제거한 파일은 원래 경로에서 열 수 없습니다. 되돌릴 때 복원을 기다리는 시간은 수 분에서 48시간입니다. 48시간은 AWS가 기재한 S3 Glacier Deep Archive `Bulk`의 통상 소요 시간이며 상한의 보증이 아닙니다([파라미터 선택](#파라미터-선택)의 `ApprovalValidityHours`와 `RestorePollMinutes`). 대기 시간은 파일 1개당 값입니다. `restore`의 `tier` 기본값은 `Bulk`, `MapConcurrency` 기본값은 1이므로, 여러 파일을 되돌릴 때의 대기는 파일 수만큼 쌓입니다. 추정하는 식은 [운영 투입 전 확인 항목](#운영-투입-전-확인-항목)의 '가져오기의 복원 대기와 승인의 유효 기간' 행에 있습니다.
- 백업이 아닙니다. 사본은 1개(두 번째 버킷을 설정하면 2개)이며 특정 시점의 복구 지점이 없습니다([백업과의 역할 분담](#백업과의-역할-분담)).
- 불변성 기능은 아카이브용 버킷에 설정하지 않습니다([보존 기간과 불변성의 취급](#보존-기간과-불변성의-취급)).
- 적합한 조건과 적합하지 않은 조건은 [적합한 조건과 적합하지 않은 조건](#적합한-조건과-적합하지-않은-조건)의 표에 있습니다.

### 읽는 순서

도입할 때는 다음 순서로 읽습니다.

| 단계 | 읽을 곳 | 얻을 수 있는 것 |
|---|---|---|
| 1. 전제 확인 | [준비물](#준비물) | 필요한 도구, 권한, Access Point의 조건 |
| 2a. 첫 실행(아카이브) | [첫 dry run](#첫-dry-run) | 5개 이하의 파일을 복사해 무결성 검사를 한다(원본은 제거하지 않음). 정할 값은 4개뿐 |
| 2b. 첫 제거(아카이브) | [첫 제거(테스트용)](#첫-제거테스트용) | 테스트용 파일 1~3개를 승인한 뒤 실제로 제거하고 결과를 확인한다 |
| 2c. 첫 복원(아카이브) | [첫 복원](#첫-복원) | 제거한 테스트용 파일 1개를 되돌려 대기 시간과 결과를 확인한다 |
| 2d. 첫 실행(가져오기) | [가져오기의 첫 실행](#가져오기의-첫-실행) | `IngestSourceBucketName`을 더해 배포하고, 몇 개를 승인 뒤에 가져온다. 아무것도 제거하지 않음 |
| 3. 자기 환경의 값 | [파라미터 선택](#파라미터-선택) | 37개 파라미터를 정하는 순서와 근거 |
| 4. 동작 원리의 이해 | [처리 흐름](#처리-흐름), [승인 조작](#승인-조작) | 상태의 전이, 승인과 거부의 조작 |
| 5. 운영 전 | [운영 투입 전 확인 항목](#운영-투입-전-확인-항목), [운영 실행](#운영-실행) | 운영 볼륨에서 제거를 허용하기 전의 확인. 행마다 해당 대상(아카이브, 가져오기, 공통)을 표시. 확인 후 아카이브의 운영 실행 |
| 6. 참조 | [측정 기록](#측정-기록), [제약과 미확인 사항](#제약과-미확인-사항) | 확인한 내용과 확인하지 않은 내용 |
| 문제가 생겼을 때 | [첫 실행에서의 문제와 대처](#첫-실행에서의-문제와-대처) | Python, SSO, 기존 `samconfig.toml` 등 환경에 따른 실패 |

### 동작의 요점

**파일을 읽고 쓰는 경로.** 복사, 무결성 검사, 제거, 되돌리기 작업은 S3 Access Points의 S3 API로 합니다. NFS 마운트도 SMB 공유도 이 작업들에는 필요 없습니다. 예외는 2가지입니다. 마지막 접근 시각으로 고르는 `selection=ATIME`과 속성 조회는 ONTAP REST API(VPC 안의 Lambda 함수, ONTAP 자격 증명, 관리 엔드포인트)를 사용합니다. 되돌린 뒤의 소유자, 모드, 수정 시각 재적용은 볼륨을 NFS로 마운트한 호스트에서 합니다.

1. 원장(DynamoDB 테이블)에 원본 파일의 크기, ETag, SHA-256, CRC64NVME를 기록한다
2. 아카이브용 버킷으로 스토리지 클래스를 지정해 `CopyObject`로 복사한다(키는 `<ArchivePrefix><runId>/<원본 키>`)
3. 버킷이 반환하는 체크섬을 원장의 값과 비교한다
4. 일치한 파일의 목록을 사람이 승인한다. 승인은 원장에 `APPROVED`로 기록된다. 실행을 시작한 사람과 승인한 사람이 같으면 승인을 거부한다(기본값. 신고된 값의 비교이며, 주체의 증명이 아니다)
5. 원장이 `APPROVED`인 파일만, Access Point 위의 원본 파일의 ETag와 크기가 원장과 같음을 확인한 뒤에 원본 파일을 삭제한다

되돌릴 때는 원장에서 대상 파일을 찾고, 버킷 객체의 복원을 요청하고, 완료를 기다린 뒤, Access Point로 `CopyObject`를 사용해 파일을 되돌립니다. 되돌린 파일은 다시 읽어서 원장의 SHA-256 및 CRC64NVME와 대조합니다.

### 보존 기간과 불변성의 취급
이 패턴은 S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock, 스냅샷 잠금을 사용하지 않습니다. 템플릿에도 쓰여 있지 않습니다. 보존 기간은 설정하지 않으므로, 아카이브용 버킷의 객체는 권한이 있으면 삭제할 수 있습니다. 이 패턴의 전제와 다른 방법과의 비교는 [아카이브용 클래스로 옮기는 9가지 방식의 비교](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)(JA)에 있습니다.
### 적합한 조건과 적합하지 않은 조건

| 적합한 조건 | 적합하지 않은 조건(다른 수단을 선택) |
|---|---|
| 접근 빈도가 낮은 파일이 SSD 용량을 차지하고 있다. 파일 시스템의 SSD 용량을 줄일 수 있는 구성이다 | 1세대 파일 시스템에서는 SSD 프로비저닝 용량을 늘릴 수만 있고 줄일 수 없습니다(AWS 문서의 기재). 따라서 파일을 옮겨도 SSD 요금은 내려가지 않는다고 생각합니다(이 기재에서 이끈 판단이며, 요금은 측정하지 않았습니다). 2세대와 3세대에서는 줄일 수 있지만 몇 시간에서 몇 주가 걸리며, SSD 사용률이 80 %를 넘으면 일시 중지됩니다([File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html), 2026-12-08 확인). 먼저 용량 풀 계층화로 충분한지 확인하십시오 |
| 파일 하나의 크기가 128 KiB 이상(기본 하한)이고, 하나하나를 독립적으로 읽을 수 있는 파일 | 작은 파일이 대부분인 볼륨. S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive는 객체당 40 KB의 메타데이터가 더해지고, S3 Glacier Instant Retrieval은 객체당 최소 128 KB로 과금합니다([Amazon S3 스토리지 클래스 비교](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), 2026-11-26 확인). 작은 파일에서는 추가분이 실제 데이터보다 커집니다 |
| 옮기기 전에 사람이 목록을 확인할 수 있고, 승인 대기 시간이 허용된다 | 승인 없이 자동으로 삭제하려는 운용. 이 패턴의 삭제는 승인 없이는 수행되지 않습니다 |
| 되돌리기에 몇 분에서 수십 시간(클래스와 `tier`에 따라)이 걸려도 된다 | 연 채로 계속 쓰는 파일(데이터베이스, VM 디스크 이미지), 표 형식 데이터의 일부만 옮기는 용도 |
| 보존 기간이나 불변성 요건이 없거나 다른 방법으로 충족한다 | 보존 기간과 불변성(WORM)을 이 패턴만으로 충족하려는 용도. 이 패턴은 Object Lock 등을 사용하지 않습니다 |
| 아카이브 대상 버킷의 객체를 분석 서비스에서 직접 읽을 필요가 없다 | 아카이브한 파일을 Amazon Athena로 직접 쿼리하려는 용도. Athena는 테이블마다 `read_restored_glacier_objects`를 `true`로 하지 않으면 S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 객체를 건너뜁니다. `true`로 해도 읽을 수 있는 것은 복원이 끝난 객체이며, Athena는 복원하지 않습니다. 이 설정은 Apache Hive 테이블만 대상입니다([Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html), 2026-12-08 확인). 이 행은 Athena에 대해 쓴 것이며 다른 분석 서비스는 다루지 않았습니다 |

### 백업과의 역할 분담

이 패턴의 아카이브는 백업이 아닙니다. 사본은 아카이브용 버킷에 1개(두 번째 버킷을 설정하면 2개)뿐이고, 특정 시점의 복구 지점이 없으며, 볼륨 전체를 되돌리는 수단도 되지 않습니다. 지키려는 대상에 따라 수단을 선택합니다.

| 지키려는 대상 | 적합한 수단 | 수단 쪽의 조건(문서의 기재, 2026-12-08 확인) |
|---|---|---|
| 실수로 인한 삭제나 손상에서 특정 시점의 볼륨으로 되돌린다 | FSx for ONTAP 볼륨의 백업(자동 일일 백업, AWS Backup) | 복원 대상은 같은 리전의 FSx for ONTAP 파일 시스템 위의 새 볼륨입니다. 백업용 스냅샷을 만들 때 볼륨의 SSD 사용률이 98 %를 넘으면 백업은 실패합니다([Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)) |
| 최근의 실수로 인한 삭제를 파일 단위로 되돌린다 | 볼륨의 스냅샷 | 같은 볼륨의 용량을 사용합니다. 스냅샷이 제거한 파일을 보존하는 동안에는 파일 크기 전체가 비지 않습니다. 측정에서는 쓴 뒤에 스냅샷을 만든 1 GiB 파일을 제거했을 때 사용량이 약 800 MiB 줄었습니다(스토리지 효율화가 있는 볼륨, 1회. 스냅샷 사용량이 스냅샷용 예약을 넘은 만큼이 볼륨 사용량을 잠식했기 때문). 스냅샷이 없으면 10초 이내에 비었습니다 |
| 다른 파일 시스템으로의 복제 | SnapMirror | 대상에도 용량이 필요합니다 |
| 접근 빈도가 낮은 파일의 장기 보관과 파일 단위의 반출 | 이 패턴 | 보존 기간과 불변성을 충족하지 않습니다. 되돌리기 대기는 몇 분에서 수십 시간입니다 |

FSx for ONTAP 볼륨의 자동 일일 백업은 파일 시스템 생성 시 기본으로 켜져 있고, 보존 기간 기본값은 30일(최대 90일)입니다(같은 페이지). 아카이브하고 삭제한 파일이 그 기간 동안은 백업에도 남습니다. 보존 기간은 `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"`로 읽을 수 있습니다. 삭제를 승인하기 전에, 백업의 유무와 보존 기간이 조직의 방침에 맞는지 확인하십시오.

아카이브하고 제거한 파일이 스냅샷, SnapMirror 대상, 백업 중 어디에 언제까지 남는지의 목록과, S3 Access Points로 스냅샷을 읽는 경로를 닫는 방법은 FSx-for-ONTAP-Cyber-Resilience-Patterns 리포지토리의 [삭제 요청과 삭제 후에도 남는 사본](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md)에 있습니다. 복구 시점을 만료일까지 삭제할 수 없는 형태로 남기고 싶을 때의 절차와 제약은 같은 리포지토리의 [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md)에 있습니다. 이 패턴 자체는 두 가지 잠금을 모두 설정하지 않습니다.

### 이 문서에서 사용하는 용어

| 용어 | 의미 |
|---|---|
| 사용자 | 파일을 사용하는 사람입니다. 되돌리고 싶은 파일이 있을 때는 복원 대기를 받아들여야 합니다 |
| 운영자 | 실행을 시작하고 승인하는 사람입니다. 운영 중의 일상 작업은 이 두 가지이고, 초기 설정과 되돌린 뒤의 속성 재적용도 사람이 합니다 |
| 주체 | IAM 사용자나 역할 등 API를 호출한 쪽입니다. '시작한 사람과 승인한 사람이 같다'는 이 주체가 같다는 뜻입니다 |
| Access Point | 볼륨에 연결한 S3 Access Points의 입구 중 하나. S3 버킷처럼 별칭(버킷 이름 대신 쓰는 이름)으로 부를 수 있습니다. 기능의 이름은 "S3 Access Points"입니다 |
| 원장 | 파일별 상태(`SELECTED`, `VERIFIED`, `APPROVED`, `DELETED` 등)와 체크섬, 속성, 승인 기록을 가진 DynamoDB 테이블. 키는 `(runId, key)`입니다 |
| `runId` | 1회 실행의 식별자. 아카이브용 버킷의 키와 원장의 키에 들어갑니다. 입력에서 지정하지 않으면 Step Functions 실행의 이름이 사용됩니다 |
| 사본 | 아카이브용 버킷에 만든 객체. 두 번째 사본은 같은 리전의 다른 버킷에 만드는 또 하나입니다 |
| dry run | `dryRun=true`인 실행. 사본 생성과 대조까지 하고, 원본 파일은 삭제하지 않습니다. 승인 대기도 있습니다 |
| 되돌리기 | 사본에서 볼륨의 Access Point로 파일을 되돌리는 처리(`restore` 상태 머신). S3 Glacier 객체를 읽을 수 있는 상태로 만드는 작업은 "복원"이라고 쓰며, 되돌리기의 일부입니다 |
| ETag | S3가 객체마다 반환하는 값입니다. FSx for ONTAP의 S3 Access Points에서는 내용의 해시가 아닙니다. 이 환경의 측정(각 1회)에서는 `touch`로 수정 시각만 바꾸면 변했고, 크기와 mtime이 같고 내용만 다른 파일 3개는 같은 값을 반환했으며, `chown`과 `chmod`로는 변하지 않았습니다. 이 코드는 ETag를 크기나 수정 시각의 변화를 보는 값으로 원장의 값과 비교하고, 내용의 일치는 SHA-256과 CRC64NVME로 확인합니다 |
| SHA-256, CRC64NVME | 파일 전체 내용의 체크섬입니다 |
| 태스크 토큰 | Step Functions의 `waitForTaskToken`이 발행하는, 승인 응답을 받기 위한 문자열. 승인하는 사람은 이것을 사용해 승인 또는 거부를 반환합니다 |
| `claim` | `delete` 함수를 호출할 때 전달하는, 호출한 실행의 ARN. 원장의 `approvalExecutionArn`과 일치하는 항목만 삭제합니다 |
| `reconcile` | 중단된 삭제에서 남은 `DELETING`과 `APPROVED` 항목을 Access Point의 상태에 맞춰 정리하는 `delete` 함수의 동작. 독립된 Lambda 함수가 아닙니다. 같은 `runId`에 `"resume": true`를 붙여 시작하면 동작합니다 |
| EMF | CloudWatch의 Embedded Metric Format. 함수 로그에서 메트릭을 만드는 형식입니다 |

## 첫 dry run

dry run(`dryRun=true`)은 선택한 파일을 아카이브용 버킷으로 복사하고 대조한 뒤 승인을 기다립니다. 원본 파일은 삭제하지 않습니다. 다만 사본은 아카이브용 클래스에 놓이므로, 그 클래스의 보관 요금과 최소 보관 기간(`GLACIER`는 90일, `DEEP_ARCHIVE`는 180일)이 발생합니다. 시험할 때는 파일을 5개 이하로 합니다. 5.5 GiB 파일을 포함한 7개 파일의 dry run은 244초가 걸렸습니다(승인 대기 약 70초 포함. 2026-11-26, 1회).

### 준비물

- 도구: AWS CLI, AWS SAM CLI, Python 3(`tools/render_access_point_policy.py`와 `tools/verify_approval_chain.py`에 사용). `tools/verify_approval_chain.py`는 `boto3`를 import하므로, 실행하는 Python에 `python3 -m pip install boto3`로 설치합니다. Homebrew의 Python은 PEP 668 때문에 `pip install`이 거부되므로, 가상 환경(`python3 -m venv .venv && .venv/bin/python -m pip install boto3`)을 만들고 `.venv/bin/python tools/verify_approval_chain.py ...`로 실행합니다(2026-12-08, Homebrew의 Python 3.15에서 `boto3`가 없으면 `ModuleNotFoundError: No module named 'boto3'`가 되는 것을 확인). `tools/render_access_point_policy.py`가 import하는 것은 표준 라이브러리의 `argparse`, `json`, `sys`뿐입니다. Lambda 함수의 런타임은 `python3.13`입니다(`template.yaml`의 `Globals`). 사용 중인 환경의 Python 버전이 `sam build`에 맞는지는 확인하지 않았습니다. 사용 중인 환경에 Python 3.13이 없으면 `sam build --use-container`로 컨테이너 안에서 빌드할 수 있습니다(Docker가 필요합니다. [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), 2026-12-08 확인). Docker는 5 GiB를 넘는 파일을 Fargate로 처리할 때도 필요합니다
- 배포하는 계정의 권한: CloudFormation 스택과, 스택이 만드는 IAM 역할, KMS 키, Lambda 함수, Step Functions 상태 머신, DynamoDB 테이블, SNS 토픽, S3 버킷, CloudWatch 경보, EventBridge 규칙을 만들 수 있을 것. SAM의 첫 배포는 산출물을 두는 S3 버킷도 만듭니다(`samconfig.toml`의 `resolve_s3 = true`). `capabilities = "CAPABILITY_IAM"`은 스택이 IAM 역할을 만들기 위해 필요합니다
- FSx for ONTAP 볼륨에 연결된 Access Point. 다음 3가지를 충족하십시오
  - 상태가 `AVAILABLE`일 것
  - 네트워크 오리진이 `Internet`일 것. Lambda 함수 대부분과 Step Functions는 VPC 밖에서 Access Point를 호출하기 때문입니다. VPC 오리진 Access Point는 그대로는 사용할 수 없습니다. 네트워크 오리진은 생성 후에 바꿀 수 없으므로, 쓸 수 없을 때는 인터넷 오리진 Access Point를 다시 만듭니다(확인 방법과 VPC 오리진에서 실패하는 형태는 운영 투입 전 확인 항목에 있습니다. VPC 오리진에서 이 패턴을 실행하는 것은 측정하지 않았습니다)
  - Access Point의 파일 시스템 사용자가 대상 파일을 읽을 수 있을 것. 삭제하는 실행에서는 그 사용자가 상위 디렉터리에 쓸 수 있어야 합니다
- 아직 Access Point가 없을 때: 기존 볼륨에는 `aws fsx create-and-attach-s3-access-point` 또는 FSx 콘솔로 연결합니다. 볼륨이 마운트되어 있어야(정션 경로가 있어야) 합니다([Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html), 2026-12-08 확인). 시험용 파일 시스템까지 함께 준비하려면, 이 패턴의 검증용 환경이 있는 FSx for ONTAP Adoption Playbook 리포지토리(이하 Playbook)의 [S3 Access Points 복사 검증 환경](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy)(영어)이 일회용 환경을 템플릿 1개와 스크립트로 만들고 지웁니다. 일본어 절차는 [재구축 절차 노트](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md)에 있습니다. 그 README의 "Using this environment with archive-verify-delete" 표에, 이 패턴의 `AccessPointAlias`, `AccessPointArn`, `VolumeUuid`, `OntapManagementIp`, `OntapSecretArn`, `VpcId`, `SubnetIds`를 그 환경의 어느 값에서 가져오는지가 쓰여 있습니다. 비용과 정리는 같은 README의 "Cost"와 "Teardown"을 먼저 읽습니다. 운영 설계는 아닙니다
- 시험할 파일: 128 KiB 이상의 파일 5개 이하. 이보다 작은 파일은 기본적으로 선택되지 않습니다(`MinFileSizeBytes`)
- 아카이브용 버킷의 이름(스택이 새로 만듭니다)과 승인 요청을 받을 이메일 주소

Access Point의 별칭, ARN, 상태, 연결된 볼륨, 파일 시스템 사용자, 네트워크 오리진은 다음 명령으로 가져옵니다. `Identity`의 `Type`은 `UNIX` 또는 `WINDOWS`이고, 사용자 이름은 `UnixUser` 또는 `WindowsUser`의 `Name`에 있습니다(AWS CLI 모델의 `FileSystemIdentity`에 따름. 실제 환경의 출력은 이 README에서는 확인하지 않았습니다).

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <12자리 계정 ID> --name <Access Point 이름> --query NetworkOrigin
```

### 절차

1. 리포지토리 루트에서 패턴의 디렉터리로 이동해 `samconfig.toml`을 만듭니다.

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. `samconfig.toml`의 다음 4개만 자신의 값으로 바꿉니다. 나머지는 기본값 그대로 동작합니다. `AccessPointArn`은 샘플의 계정 ID와 리전도 바꿉니다.

   | 파라미터 | 값 |
   |---|---|
   | `AccessPointAlias` | Access Point를 조회하는 명령의 `Alias`. 끝의 `-ext-s3alias`까지 전부 |
   | `AccessPointArn` | Access Point를 조회하는 명령의 `Arn` |
   | `ArchiveBucketName` | 스택이 만드는 새 버킷의 이름. S3의 모든 계정에서 고유해야 합니다 |
   | `NotificationEmail` | 승인 요청을 받을 주소. 시험만 한다면 수신할 수 없어도 통과합니다(절차 4의 보충) |

   `<stack>`은 `samconfig.toml`의 `stack_name`입니다(샘플의 값은 `fsxn-s3ap-archive-verify-delete`). 이후 명령의 `<stack>`은 이 값으로 바꿉니다. 도쿄 리전(`ap-northeast-1`) 이외에서 시험할 때는 `samconfig.toml`의 `region`과 `AccessPointArn`의 리전을 같은 값으로 합니다.

3. 빌드하고 배포합니다. 변경 세트 확인(`confirm_changeset = true`)에는 `y`로 답합니다.

   ```bash
   sam build && sam deploy
   ```

   스택의 상태가 `CREATE_COMPLETE`가 되면 성공입니다. `ROLLBACK_COMPLETE`로 끝났을 때는 `aws cloudformation describe-stack-events --stack-name <stack>`으로 실패 이유를 읽고, 스택을 삭제한 뒤 고쳐서 다시 실행합니다. Access Point의 정책은 dry run에는 필요 없습니다(같은 계정에서는 정책 없이 통과함을 확인했습니다. "실기 통합 실행으로 확인한 동작"). 운영 전에 연결합니다([배포 후에 연결하는 Access Point 정책](#배포-후에-연결하는-access-point-정책)).

   IAM Identity Center(SSO) 프로파일로 `sam deploy`를 실행하면 `Error when retrieving token from sso: Token has expired and refresh failed`로 끝나는 경우가 있습니다(SAM CLI 1.169.0, 1회. 같은 시각에 `aws sts get-caller-identity`는 성공했습니다). 단기 인증 정보를 환경 변수로 내보낸 뒤 다시 실행하자 통과했습니다.

   ```bash
   eval "$(aws configure export-credentials --format env)"
   sam deploy
   ```

   1단계의 `cp`는 이미 있는 `samconfig.toml`을 덮어씁니다. 이전 검증의 값이 들어 있는 `samconfig.toml`과 `.aws-sam/`이 있는 패턴 디렉터리를 그대로 쓰고 싶지 않을 때는 `sam build --build-dir <디렉터리> --cache-dir <디렉터리>`와 `sam deploy --config-file <파일>`로 다른 위치를 지정합니다(2026-12-09, 리포지터리의 파일을 편집하지 않고 통과했습니다, 1회. `sam build`의 출력 위치를 바꿨을 때 `sam deploy`에 넘기는 템플릿의 지정은 확인하지 않았습니다).

4. SNS 구독을 확인합니다. `NotificationEmail`로 도착한 메일의 확인 링크를 누릅니다. 누르지 않으면 승인 요청 메일이 도착하지 않아 승인 대기에서 멈춥니다.

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # PendingConfirmation이 남아 있지 않을 것
   ```

   `NotificationEmail`로 메일을 수신할 수 없을 때도, 시험 실행은 끝까지 통과합니다. 승인의 태스크 토큰은 Parameter Store의 `/<stack>/approvals/<runId>`에 있고, `runId`는 절차 5에서 직접 정하므로 절차 6에 메일은 필요 없습니다. 이 경우 승인 요청과 결과 메일은 도착하지 않습니다. 구독은 `PendingConfirmation`인 채로 남습니다. 2026-12-08에 수신할 수 없는 `example.com` 주소로 배포하여, 승인부터 삭제까지 통과하는 것을 확인했습니다(1회). `NotificationEmail`에는 파라미터의 `AllowedPattern`에 맞는 값을 넣습니다.

5. dry run을 시작합니다. `<ArchiveStateMachineArn>`은 `outputs.json`에 있습니다. `runId`는 직접 정합니다(생략하면 Step Functions 실행의 이름이 사용됩니다). 되돌리기와 중단 정리에서 같은 `runId`를 사용하므로 적어 두십시오.

   `prefix`는 Access Point에서 본 키의 접두사입니다. 볼륨 루트에서의 상대 경로이며 끝은 `/`로 합니다. 다음 명령으로 최상위 폴더와 그 아래의 128 KiB 이상 파일을 조사하고, 해당 파일이 5개 이하인 폴더를 고릅니다(이 두 명령은 이 README를 위해 실행하지 않았습니다).

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <폴더>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<시험할 파일이 있는 폴더>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   `storageClass`를 생략하면 `DEEP_ARCHIVE`(최소 보관 기간 180일)로 복사됩니다. 예에서는 시험 비용을 줄이려고 `GLACIER`(90일)를 명시했습니다. `olderThanDays`가 0이므로 `prefix` 아래의 128 KiB 이상 파일이 모두 대상이 됩니다. 운영에서는 고르려는 일수를 넣습니다.

6. 승인 요청 메일(제목 `Approval needed: archive run trial-001`)이 도착할 때까지 기다렸다가 승인합니다. 메일을 수신할 수 없을 때는 요청을 기다리지 않고 다음 명령으로 승인할 수 있습니다(절차 4의 보충). dry run도 승인을 기다립니다. 승인하지 않으면 `ApprovalTimeoutHours`(기본 72시간)가 지나 끝나며, 결과는 `REJECTED_OR_TIMED_OUT`이 됩니다. dry run에서는 시작한 사람과 승인한 사람을 나누는 검사가 동작하지 않으므로(단계 7은 `dryRun=false`일 때만), 시험할 때는 자신의 주체로 승인할 수 있습니다. 필요한 권한은 토큰을 읽는 `ssm:GetParameter`와 KMS 복호화, `states:SendTaskSuccess`입니다.

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   운영에서의 승인 방법, 승인자의 역할, 거부 조작은 [승인 조작](#승인-조작)에 있습니다.

7. 결과를 확인합니다. 실행이 `SUCCEEDED`이고 결과 파일의 `outcome`이 `DRY_RUN_COMPLETED`이면 성공입니다. 원본 파일은 볼륨에 남아 있습니다.

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | 의미 |
   |---|---|
   | `DRY_RUN_COMPLETED` | 복사하고 대조해서 승인을 받고 끝났다. 삭제는 하지 않았다 |
   | `NO_FILES` | 조건에 맞는 파일이 0건이었다. `prefix`, `olderThanDays`, `MinFileSizeBytes`, 제외를 다시 확인한다 |
   | `NO_VERIFIED_FILES` | 파일은 선택되었지만 사본의 대조를 통과한 것이 0건이었다. 원장의 `MISMATCH`와 `FAILED` 항목을 본다 |
   | `REJECTED_OR_TIMED_OUT` | 승인이 거부되었거나 `ApprovalTimeoutHours`가 지났다. 아무것도 삭제되지 않았다 |
   | `COMPLETED_WITH_ERRORS` | 삭제의 정체, 실패, 불일치가 남았다(dry run에서는 `FAILED`와 `MISMATCH`). [장애 시 대처](#장애-시-대처)로 |

   실행이 실패했을 때는 Step Functions 콘솔에서 실행 이력을 열고, 실패한 상태의 `error`와 `cause`를 읽습니다. 로그는 `/aws/vendedlogs/states/<stack>-archive`에 있습니다. 파일의 키는 로그에 나오지 않습니다.

### dry run 후 정리

dry run의 사본은 아카이브용 버킷의 `<ArchivePrefix>trial-001/` 아래에 남습니다. dry run 때마다 다른 `runId`로 사본이 늘어나고, 사본마다 최소 보관 기간의 요금이 발생합니다. 불필요한 사본은 이 스택의 함수에 삭제 권한이 없으므로 권한이 있는 주체가 지웁니다. 최소 보관 기간 전에 지우면 남은 일수만큼 과금됩니다.

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

`EnableArchiveVersioning=true`일 때는 삭제 마커와 이전 버전이 남습니다. 시험용 스택을 철거하는 절차는 [업데이트, 철거, 재생성](#업데이트-철거-재생성)에 있습니다.

다음은 [첫 제거(테스트용)](#첫-제거테스트용)입니다.

### 첫 제거(테스트용)
dry run 다음에, 테스트용 파일을 실제로 제거해서 승인, 제거 조건의 확인, 원장(ledger)의 기록까지 확인합니다. 이 실행이 제거한 파일이 [첫 복원](#첫-복원)의 대상이 됩니다. 제거한 파일은 원래 경로에서 열 수 없으므로, 제거해도 되는 테스트용 파일을 1~3개만 사용합니다.
이 절의 절차는 이 README의 [시작 입력](#아카이브archive-상태-머신) 표와 코드(`functions/delete/handler.py`, `functions/approval/handler.py`, `shared/archive_verify/plan.py`), `template.yaml`에서 끌어냈습니다. 이 입력의 조합은 이 README를 위해 실행하지 않았습니다. 승인부터 삭제까지의 실행은 다른 입력으로 1회 확인했습니다(2026-12-08, [첫 dry run](#첫-dry-run)의 4단계 보충).
시작하기 전에 다음을 충족합니다.

- 제거해도 되는 테스트용 파일(128 KiB 이상)을 운영이 아닌 폴더에 1~3개 둡니다. 128 KiB 미만의 파일은 기본값에서는 선택되지 않습니다(`MinFileSizeBytes`).
- Access Point의 사용자가 그 파일의 상위 디렉터리에 쓸 수 있게 합니다. 쓸 수 없으면 복사는 되어도 `DeleteObject`가 `AccessDenied`가 되고, 항목은 `DELETING`인 채로, 파일은 남습니다([Access Point의 파일 시스템 사용자](#access-point의-파일-시스템-사용자)).
- 제거한 뒤에는 아카이브용 버킷의 복사본이 그 파일의 유일한 실체입니다(두 번째 복사본을 설정하지 않았을 때). 이 복사본은 첫 복원이 끝날 때까지 지우지 않습니다. dry run과 마찬가지로 보관 요금과 최소 보관 기간(`GLACIER`는 90일, `DEEP_ARCHIVE`는 180일)이 발생합니다.

절차:
1. 승인 분담을 정합니다.
   - 2명이 시험하는 경우: 시작하는 사람과 승인하는 사람을 서로 다른 IAM 역할로 합니다. `RequireSeparateApprover`는 `true`(기본값) 그대로 둡니다([승인자 역할과 시작하는 사람의 역할 예](#승인자-역할과-시작하는-사람의-역할-예)).
   - 혼자 시험하는 경우: 시험용 스택에서만 `samconfig.toml`의 `"RequireSeparateApprover=true"`를 `"RequireSeparateApprover=false"`로 바꾸고 `sam build && sam deploy`로 업데이트합니다. 승인을 기다리는 실행이 없을 때 합니다([업데이트, 철거, 재생성](#업데이트-철거-재생성)). 대신 시작한 사람이 자기 실행을 승인할 수 있으므로, 시작과 승인을 나누는 검사는 동작하지 않습니다. 검증용 설정이며 운영에서는 `true` 그대로 둡니다([스스로 승인하면 `APPROVAL_REFUSED`가 된다](#스스로-승인하면-approval_refused가-된다)).
2. 제거하는 실행을 시작합니다. `runId`는 dry run과 다른 값으로 합니다(사용한 `runId`는 입력 오류입니다). `prefix`는 시작하기 전에 준비한 테스트용 파일이 있는 폴더이며, 끝을 `/`로 합니다. `dryRun`은 JSON 불리언 `false`이고, 문자열 `"false"`는 입력 오류입니다.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   `RequireSeparateApprover=true`일 때는 입력에 `requestedBy`를 더하고, 값을 시작하는 주체의 ARN(`aws sts get-caller-identity --query Arn --output text`의 출력)으로 합니다. `false`일 때는 생략할 수 있습니다.
3. 승인합니다. 승인 요청 메일(제목 `Approval needed: archive run trial-002`)이 도착하면, 승인하기 전에 제거 목록을 읽고 제거해도 되는 파일만 실려 있는지 확인합니다([승인 판단 방법](#승인-판단-방법)).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   승인과 거부 명령은 [승인 명령](#승인-명령)에 있습니다. 토큰은 `/<stack>/approvals/trial-002`에 있습니다. 승인하지 않으면 `ApprovalTimeoutHours`(기본값 72시간)에 끝나며 아무것도 제거되지 않습니다.
4. 결과를 확인합니다. 다음 3가지가 모두 맞으면 제거된 것입니다.
   - 실행이 `SUCCEEDED`이고, 결과 파일의 `outcome`이 `COMPLETED`입니다.
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - 원장 항목의 `status`가 `DELETED`입니다.
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - Access Point에 그 키가 없습니다.
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   `outcome`이 `COMPLETED_WITH_ERRORS`일 때는 [장애 시 대처](#장애-시-대처)로 갑니다. 다른 `outcome`의 뜻은 [첫 dry run](#첫-dry-run)의 7단계 표에 있습니다.
5. 다음은 [첫 복원](#첫-복원)입니다. `runId`는 `trial-002`, `keys`는 제거한 파일의 키로 합니다.
6. 혼자 시험하려고 `RequireSeparateApprover=false`로 한 스택은 `true`로 되돌려 업데이트하거나 다시 만듭니다.

### 첫 복원
아카이브 실행이 제거한 테스트용 파일 1개를 되돌려, 대기 시간과 결과를 확인합니다. 원본을 제거하는 실행(`dryRun=false`. [첫 제거(테스트용)](#첫-제거테스트용)) 뒤에 합니다. dry run은 아무것도 제거하지 않으므로 되돌릴 대상이 없습니다. 제거한 파일은 원래 경로에서 열 수 없으므로, 되돌리려면 복원 요청과 대기가 필요합니다. 대기는 스토리지 클래스와 `tier`에 따라 몇 분에서 48시간입니다.
1. 되돌릴 파일을 정합니다. `runId`는 파일을 제거한 아카이브 실행의 것(예에서는 `trial-002`)이고, `keys`는 아카이브 입력이 그 파일을 고를 때의 키입니다. 원장에서 `DELETED`인 파일이 대상입니다.
2. `restore` 상태 머신(스택 출력 `RestoreStateMachineArn`)을 시작합니다. `restoreRunId`는 직접 정하며, 결과 파일의 이름에 들어갑니다. `tier`는 `Expedited`, `Standard`, `Bulk` 중 하나이고, 생략하면 `Bulk`입니다.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. 기다립니다. 실행은 `RestorePollMinutes`(기본 30분)마다 복원이 끝났는지 확인합니다. S3 Glacier Flexible Retrieval의 `Standard`에서는 256 KiB 파일의 첫 번째가 요청 3시간 10분 뒤에 돌아왔습니다(1회 관측. [되돌리기](#되돌리기)). 파일을 여러 개 되돌릴 때 `MapConcurrency`가 1이면 대기가 파일 수만큼 쌓입니다.
4. 결과를 확인합니다. 실행이 `SUCCEEDED`이고 실행 출력의 `reapply.outcome`이 `COMPLETED`이면, 파일은 Access Point로 돌아왔고 원장의 SHA-256, CRC64NVME, 크기와 일치합니다(원장 항목은 `RESTORE_VERIFIED`). `COMPLETED_WITH_ERRORS`이면 [되돌리기](#되돌리기)의 4가지 조건을 봅니다. 결과 파일은 다음 명령으로 읽을 수 있습니다. 2026-12-08의 실제 복원 2회에서는 결과 파일이 쓰이지 않았고 결과는 실행 출력에만 있었습니다. 읽을 수 없으면 실행 출력을 읽습니다. 이 명령 2개는 이 README를 위해 실행하지 않았습니다.
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. 되돌린 파일의 소유자, 모드, 수정 시각은 원본과 다릅니다. 다시 적용하는 절차는 [속성 재적용](#속성-재적용)에 있습니다.

입력 항목 전체는 [되돌리기(`restore` 상태 머신)](#되돌리기restore-상태-머신)에 있습니다.

다음은 [운영 투입 전 확인 항목](#운영-투입-전-확인-항목) 중 '대상'이 '아카이브'와 '공통'인 행을 확인한 뒤, [운영 실행](#운영-실행)을 합니다.

### 운영 실행

먼저 [첫 제거(테스트용)](#첫-제거테스트용)와 [첫 복원](#첫-복원)을 합니다. 운영 볼륨에서 삭제를 허용하기 전에 [운영 투입 전 확인 항목](#운영-투입-전-확인-항목) 중 '대상'이 '아카이브'와 '공통'인 행을 확인합니다. 삭제까지 하는 실행은 `"dryRun": false`를 JSON 불리언으로 전달하고, 시작하는 주체의 ARN을 `requestedBy`에 넣습니다. 문자열 `"false"`는 입력 오류가 되며 삭제되지 않습니다.

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

승인은 실행을 시작한 주체와 다른 주체가 합니다([승인 조작](#승인-조작)). 실행이 `SUCCEEDED`이고 결과 파일의 `outcome`이 `COMPLETED`이면, 원장 항목은 `DELETED`이고 원본 파일은 Access Point에서 사라져 있습니다. 확인하는 명령은 [첫 제거(테스트용)](#첫-제거테스트용)의 4단계와 같습니다(`runId`를 바꿉니다). `COMPLETED_WITH_ERRORS`일 때는 [장애 시 대처](#장애-시-대처)로 갑니다.

## 가져오기의 첫 실행

가져오기는 S3 버킷의 객체를 Access Point를 통해 FSx for ONTAP 볼륨에 파일로 복사합니다. 아무것도 제거하지 않습니다. 아카이브와 달리 가져오기 입력에는 `dryRun`이 없습니다. 대신 `requireApproval`의 기본값 `true`가 첫 실행의 안전장치가 됩니다. 실행은 가져올 목록을 `manifests/<runId>.json`에 쓰고 승인을 기다리며, 승인 전에는 아무것도 복사하지 않습니다. 승인을 거부하면 아무것도 복사되지 않고 끝납니다. 전체 처리는 [처리 흐름](#처리-흐름)의 [가져오기](#가져오기)에 있습니다.

### 가져오기의 전제

- 도구, 배포 권한, Access Point의 조건은 아카이브와 같습니다([준비물](#준비물)).
- 가져오기 원본 버킷 1개. Access Point와 같은 리전의 범용 버킷이며 아카이브용 버킷과는 별개입니다. 스택은 이 버킷을 만들지 않습니다. SSE-KMS로 암호화한 버킷은 배포 뒤에 `IngestFunctionRole`과 `IngestStateMachineRole` 양쪽에 그 키의 `kms:Decrypt`를 추가합니다. 추가하지 않으면 모든 파일이 실패합니다.
- 가져올 위치. Access Point의 파일 시스템 사용자가 가져올 위치의 디렉터리에 쓸 수 있어야 합니다. NTFS 스타일 볼륨에서는 가져올 위치 상위 디렉터리의 ACL에 이 사용자(또는 그 그룹)를 먼저 넣습니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)).
- 시험할 객체. 몇 개이며, S3 Standard처럼 복원이 필요 없는 클래스의 것을 고릅니다. 복원 요청이 나가는 것은 S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 객체뿐이며, 대기와 복원 요금이 더해집니다([가져오기](#가져오기)).
- 시작하는 사람과 승인하는 사람. `RequireSeparateApprover`의 기본값은 `true`이며, 시작한 사람과 같은 주체의 승인은 `APPROVAL_REFUSED`가 됩니다. 혼자 시험할 때는 시험용 스택에서만 `RequireSeparateApprover=false`로 합니다(검증용입니다. 운영에서는 `true` 그대로 둡니다).

### 가져오기의 절차

1. 가져오기 원본 버킷 이름을 넣어 배포합니다. 반드시 정할 값은 아카이브와 같은 4개(`AccessPointAlias`, `AccessPointArn`, `ArchiveBucketName`, `NotificationEmail`)와 가져오기용 `IngestSourceBucketName`입니다. 가져오기도 `ArchiveBucketName`의 버킷을 사용하며, 가져올 목록과 결과 파일을 `manifests/`에 씁니다. `samconfig.toml`의 `"IngestSourceBucketName=\"\""` 행을 `"IngestSourceBucketName=<가져오기 원본 버킷 이름>"`으로 바꿉니다.
   - 스택을 아직 만들지 않았을 때: [첫 dry run](#첫-dry-run)의 절차 1~4를 수행합니다.
   - 아카이브용으로 이미 배포했을 때: 가져오기 실행이 진행 중이 아님을 확인하고 `sam build && sam deploy`를 실행합니다. 변경 세트에서 버킷, 원장 테이블, KMS 키의 교체가 없는지 확인합니다([배포 후에 바꾸지 않는 파라미터](#배포-후에-바꾸지-않는-파라미터)).
   배포 뒤 스택 출력의 `IngestStateMachineArn`을 메모합니다.
   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. Access Point에 정책을 붙여 둔 경우에는 가져오기 역할이 포함되도록 정책을 다시 만들어 붙입니다([배포 후에 연결하는 Access Point 정책](#배포-후에-연결하는-access-point-정책)). 정책을 붙이지 않고 가져오기가 통과하는지는 이 README의 기록에서 확인되지 않습니다.
3. 가져오기를 시작합니다. `runId`는 직접 정하며, 이미 쓴 값은 입력 오류가 됩니다. `maxFiles`는 5로 합니다(기본값은 100). `prefix`는 가져오기 원본 버킷의 키 접두사이고, `targetPrefix`는 Access Point 위의 가져올 위치입니다. 가져온 키는 `<targetPrefix><원래 키>`가 됩니다. `requestedBy`는 `RequireSeparateApprover=true`일 때 필수입니다(`false`면 생략할 수 있습니다).
   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder with the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. 승인합니다. 승인 요청 메일의 제목은 `Approval needed: ingest run ingest-trial-001`입니다. 승인 전에 가져올 목록(`manifests/ingest-trial-001.json`)을 아카이브용 버킷에서 읽을 수 있습니다. 승인과 거부의 조작은 아카이브와 같습니다([승인 명령](#승인-명령). 토큰은 `/<stack>/approvals/ingest-trial-001`에 있습니다). 목록만 보고 아무것도 복사하지 않으려면 거부합니다.
5. 결과를 확인합니다. 실행이 `SUCCEEDED`이고 결과 파일의 `outcome`이 `COMPLETED`이면, 모든 항목이 `INGEST_VERIFIED`(복사본을 다시 읽어 무결성 검사를 통과) 또는 `EXISTS`(같은 키가 Access Point에 이미 있어 덮어쓰지 않음)입니다.
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```
   | `outcome` | 의미 |
   |---|---|
   | `COMPLETED` | 모든 항목이 `INGEST_VERIFIED` 또는 `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | `INGEST_MISMATCH`, `FAILED`, 승인 기한 만료 등으로 복사되지 않았거나 일치하지 않는 항목이 남음. `INGEST_MISMATCH` 파일은 Access Point에 남음. 원장 항목의 상태와 이유를 읽는다 |
   | `REJECTED_OR_TIMED_OUT` | 승인이 거부되었거나 시간 초과. 아무것도 복사하지 않음 |
   두 번째 명령(`list-objects-v2`)은 이 README를 위해 실행하지 않았습니다.

### 가져오기 후 정리

가져온 파일은 볼륨에 남습니다. 이 코드는 가져오기에서는 아무것도 제거하지 않습니다. 필요 없으면 평소의 파일 조작으로 제거합니다. 가져온 목록, 결과, 원장 항목(`direction: INGEST`)은 아카이브용 버킷과 원장에 남습니다. 보존 기간은 [운영 투입 전 확인 항목](#운영-투입-전-확인-항목)의 '보존 기간 결정'에서 정합니다.

### 가져오기의 운영 실행

첫 실행이 통과하면, 운영 볼륨으로 가져오기 전에 [운영 투입 전 확인 항목](#운영-투입-전-확인-항목) 중 '대상'이 '가져오기'와 '공통'인 행을 확인합니다. 입력은 첫 실행(절차 3)과 같은 형태이며 `runId`는 새 값으로 합니다. 첫 실행과 바꾸는 점은 다음과 같습니다.

- 시작하는 사람과 승인하는 사람을 나눕니다. `RequireSeparateApprover`는 `true`(기본값) 그대로 둡니다.
- 가져올 위치의 상위 디렉터리에 권한(NTFS 스타일은 ACL, UNIX 스타일은 소유자)과 감사 설정을 먼저 붙입니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)). 상위 ACL에 Access Point 사용자가 없으면 가져오기는 `AccessDenied`로 끝나고 아무것도 만들어지지 않습니다.
- S3 Glacier Flexible Retrieval 또는 S3 Glacier Deep Archive의 객체를 가져올 때는 `ApprovalValidityHours`(기본값 24)를 복원 대기보다 길게 합니다. 대기가 길면 승인 기한이 만료되어 그 파일은 복사되지 않습니다(`NOT_APPROVED`, 이유 `APPROVAL_EXPIRED`). 정하는 방법은 [선택의 근거와 경고](#선택의-근거와-경고)에 있습니다.
- `maxFiles`를 첫 실행의 5에서 가져오려는 개수로 바꿉니다(기본값은 100).

## 첫 실행에서의 문제와 대처

첫 dry run과 가져오기의 첫 실행에서 생긴 문제입니다. 환경에 따른 것(아래 5개 항목), 가져오기에 고유한 것(2개 항목), 아카이브의 제거와 가져오기에 공통인 것(마지막 1개 항목)이 있습니다. 여기에 없는 실패는 [장애 시 대처](#장애-시-대처)에 있습니다.

### Python과 `boto3` 설치

`tools/verify_approval_chain.py`는 `boto3`를 import하므로, 실행하는 Python에 `python3 -m pip install boto3`로 설치합니다. macOS에서 Homebrew의 Python을 쓰면 PEP 668(시스템 Python을 외부 관리로 보는 규칙) 때문에 `pip install`이 거부됩니다. 가상 환경(`python3 -m venv .venv && .venv/bin/python -m pip install boto3`)을 만들고 `.venv/bin/python tools/verify_approval_chain.py ...`로 실행합니다(2026-12-08, Homebrew의 Python 3.15에서 `boto3`가 없으면 `ModuleNotFoundError: No module named 'boto3'`가 나는 것을 확인). `tools/render_access_point_policy.py`가 import하는 것은 표준 라이브러리의 `argparse`, `json`, `sys`뿐입니다.

### Python 버전과 `sam build`

Lambda 함수의 런타임은 `python3.13`입니다(`template.yaml`의 `Globals`). 손에 있는 Python 버전이 `sam build`에 맞는지는 확인하지 않았습니다. Python 3.13이 없으면 `sam build --use-container`로 컨테이너 안에서 빌드할 수 있습니다(Docker가 필요합니다. [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), 2026-12-08 확인).

### `ROLLBACK_COMPLETE`로 끝난 스택

`aws cloudformation describe-stack-events --stack-name <stack>`으로 실패 이유를 읽고, 스택을 삭제한 뒤 고쳐서 다시 실행합니다.

### `sam deploy`에서의 SSO 토큰 만료

IAM Identity Center(SSO) 프로파일로 `sam deploy`를 실행하면 `Error when retrieving token from sso: Token has expired and refresh failed`로 끝나는 경우가 있습니다(SAM CLI 1.169.0, 1회. 같은 시각에 `aws sts get-caller-identity`는 성공했습니다). 단기 자격 증명을 환경 변수로 내보내 다시 실행하자 통과했습니다.

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### 이전 검증의 설정이 남은 채로 다시 실행

절차 1의 `cp`는 이미 있는 `samconfig.toml`을 덮어씁니다. 이전 검증의 값이 든 `samconfig.toml`과 `.aws-sam/`이 있는 코드 디렉터리를 그대로 쓰고 싶지 않다면, `sam build --build-dir <디렉터리> --cache-dir <디렉터리>`와 `sam deploy --config-file <파일>`로 다른 위치를 지정합니다(2026-12-09, 리포지터리의 파일을 편집하지 않고 통과했습니다, 1회. `sam build`의 출력 위치를 바꿨을 때 `sam deploy`에 넘기는 템플릿 지정은 확인하지 않았습니다).

### 가져오기가 `AccessDenied`로 끝나고 아무것도 만들어지지 않는다

NTFS 스타일 볼륨에서 가져올 위치 상위 디렉터리의 ACL에 Access Point 사용자(또는 그 그룹)가 없으면, `CopyObject`가 `AccessDenied`로 거부되어 파일도 디렉터리도 만들어지지 않습니다(워크그룹은 6/6, AD 참가는 7/7이 거부됨). 상위 ACL을 `icacls` 또는 ONTAP REST로 읽고, 변경 권한의 ACE를 추가한 뒤 다시 가져옵니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용), [장애 시 대처](#장애-시-대처)).

### SSE-KMS 버킷에서 가져오면 모든 파일이 실패한다

`IngestFunctionRole`과 `IngestStateMachineRole` 양쪽에 그 키의 `kms:Decrypt`를 추가합니다([가져오기의 전제](#가져오기의-전제)).

### 스스로 승인하면 `APPROVAL_REFUSED`가 된다

`RequireSeparateApprover`의 기본값이 `true`이고, 시작한 사람과 같은 주체의 승인은 거부되기 때문입니다. 아카이브에서 원본을 제거하는 실행(`dryRun=false`)도 같습니다(dry run은 이 검사가 동작하지 않습니다). 혼자 시험할 때는 시험용 스택에서만 `RequireSeparateApprover=false`로 합니다(검증용입니다. 운영에서는 `true` 그대로 둡니다).
## 파라미터 선택

`template.yaml`의 파라미터는 37개입니다. 다음 순서로 정합니다.

1. 반드시 정하는 4개(구분 "필수". 그룹 1). 템플릿에 기본값이 없습니다
2. 사용할 기능을 고른다(다음의 "기능별로 정하는 파라미터"). 사용하지 않는 기능의 파라미터는 기본값(빈 값) 그대로 둡니다
3. 기본값 그대로 괜찮은지 확인한다(구분 "기본값 가능"의 17개. "기본값 그대로 두지 않는 조건")

| 구분 | 개수 | 의미 |
|---|---|---|
| 필수 | 4 | 기본값이 없습니다. 자신의 환경의 값을 반드시 넣습니다 |
| 기본값 가능 | 17 | 기본값 그대로 배포할 수 있고 동작합니다. 재검토 조건은 "선택 방법" 열에 있습니다 |
| 조건부 | 16 | 그 기능을 사용할 때만 정합니다. 사용하지 않으면 빈 값(또는 기본값) 그대로 둡니다 |

값은 `samconfig.toml`의 `parameter_overrides`에 씁니다([`samconfig.toml` 작성법](#samconfigtoml-작성법)). 파라미터의 타입, 기본값, 제약의 정본은 `template.yaml`의 `Parameters`입니다. 이 README의 표는 그 내용을 정하는 순서로 늘어놓은 것입니다.

각 파라미터의 조회 방법과 선택 방법은 "그룹별 표"의 그룹 1~10 표에 있습니다. CloudFormation 콘솔에서 배포할 때는 같은 번호와 순서의 그룹으로 표시됩니다(그룹 이름은 영어입니다). AWS CLI와 `sam deploy`는 그룹을 표시하지 않으므로, 이 README의 그룹별 표가 그 대신입니다(`AWS::CloudFormation::Interface`는 콘솔만 사용하는 키입니다. [AWS 문서](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html), 2026-12-08 확인).

### 기능별로 정하는 파라미터

| 하고 싶은 것 | 정하는 파라미터 | 사용하지 않을 때 |
|---|---|---|
| 마지막 접근 시각(`selection=ATIME`)으로 고른다. 소유자, 그룹, 모드, 수정 시각을 원장에 기록한다 | 그룹 8의 `VpcId`, `SubnetIds`와 그룹 9의 `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid`(이 3가지는 함께). 필요하면 `OntapVerifySsl`, `OntapPathPrefix` | 모두 빈 값 그대로. 선택은 수정 시각(`MTIME`)으로 이루어지며 속성은 기록되지 않습니다 |
| `LargeFileThresholdBytes`(기본 5 GiB)를 넘는 파일을 다룬다 | 그룹 10의 `FargateImageUri`와 그룹 8의 `VpcId`, `SubnetIds`. 필요하면 `FargateAssignPublicIp`, `FargateCpu`, `FargateMemory`, `FargateTimeoutSeconds` | `FargateImageUri`를 빈 값 그대로. 임계값을 넘는 파일은 대상에서 제외되고 결과의 `skipped`로 집계됩니다 |
| S3 버킷에서 볼륨으로 가져온다 | 그룹 7의 `IngestSourceBucketName` | 빈 값 그대로. 가져오기 상태 머신은 만들어지지 않습니다 |
| 사본을 2개로 한다 | 그룹 2의 `SecondCopyBucketName` | 빈 값 그대로. 삭제 후에는 아카이브용 버킷의 객체가 유일한 사본이 됩니다 |
| 아카이브용 버킷을 KMS로 암호화한다 | 그룹 2의 `ArchiveBucketKmsKeyArn` | 빈 값 그대로. SSE-S3가 됩니다 |
| 서명한 승인 기록을 `delete` 함수 이외의 주체가 검증한다 | 그룹 4의 `AuditPrincipalArn`(`ApprovalSigning=true`일 때) | 빈 값 그대로 |

### 그룹별 표

표의 "조회 방법"은 콘솔 경로 또는 `aws`와 ONTAP 명령입니다. "정하는 사람"은 역할이며, 조직에 따라 같은 사람이 겸합니다.

#### 그룹 1: 반드시 정하는 4개(Access Point와 알림 대상)

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | 필수 | String, 없음 | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | 콘솔: FSx for ONTAP 화면에서 "볼륨"으로 대상 ONTAP 볼륨을 열고 "S3"를 선택해 Access Point를 엽니다([Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html), 2026-12-08 열람). CLI: `aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | 고르는 값이 아니라, 아카이브 원본 볼륨에 연결된 Access Point의 별칭(`<이름>-<무작위>-ext-s3alias`)을 끝까지 붙여 넣습니다. 조건은 3가지입니다. `State`가 `AVAILABLE`일 것. 네트워크 오리진이 `Internet`일 것. 파일 시스템 사용자가 대상 파일을 읽고 지울 수 있을 것(생성 후에 바꿀 수 없습니다). WINDOWS 사용자의 Access Point로 가져올 때는 놓는 위치의 부모 디렉터리의 ACL에 이 사용자(또는 그 그룹)를 넣습니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)). 확인 명령과 근거는 "선택의 근거와 경고"의 `AccessPointAlias`에 있습니다 | 스토리지 관리자. `AccessPointArn`(같은 Access Point의 다른 표기), `ArchiveBucketName`(같은 리전) |
| `AccessPointArn` | 필수 | String, 없음 | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | `AccessPointAlias` 행의 명령의 `Arn`(`S3AccessPoint.ResourceARN`) | 같은 Access Point의 ARN(`arn:aws:s3:<리전>:<12자리>:accesspoint/<이름>`). IAM에 두 형식이 모두 필요하며, 별칭만 전달하면 배포는 통과하고 실행 시에 거부됩니다 | 스토리지 관리자. `AccessPointAlias` |
| `ArchiveBucketName` | 필수 | String, 없음 | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | 조회하는 값이 아니라 새로 붙이는 이름입니다. 사용되지 않았는지는 `aws s3api head-bucket --bucket <이름>`으로 확인합니다(404가 반환되면 그 이름은 사용되지 않습니다. 403은 그 이름의 버킷이 있고 자신에게 권한이 없는 경우입니다). 명명 규칙: [General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)(2026-12-08 열람) | 스택이 만드는 새 버킷의 이름입니다(기존 이름이면 배포가 실패합니다). 이름은 같은 파티션의 모든 계정과 모든 리전에서 고유합니다. 3~63자의 소문자, 숫자, 마침표, 하이픈이며, `-s3alias`로 끝나는 이름은 Access Point 별칭용으로 예약되어 있어 사용할 수 없습니다. Access Point와 같은 리전에 만들어집니다. 스택을 지워도 버킷은 남으므로(`DeletionPolicy: Retain`), 조직의 명명 규칙과 남겨 둘 기간을 정한 뒤에 붙입니다 | 인프라 관리자. `AccessPointArn`, `ArchivePrefix`, `SecondCopyBucketName`, `IngestSourceBucketName` |
| `NotificationEmail` | 필수 | String, 없음 | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`; MaxLength 254 | 조회하는 값이 아닙니다. 승인하는 사람 모두가 받을 수 있는 수신처(배포 목록)를 사용합니다 | 승인 요청과 실행 결과가 도착하는 수신처입니다. SNS 이메일 구독은 수신자가 확인 링크를 누를 때까지 유효하지 않고, 확인되지 않은 구독은 48시간 후에 삭제됩니다([Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html), 2026-12-08 열람). 스택이 만드는 구독은 1개입니다. 여러 사람에게 보낼 때는 배포 후에 구독을 추가합니다. 개인 주소로 하면 그 사람이 부재일 때 아무도 승인 요청을 알아차리지 못합니다 | 승인자의 조직. `ApprovalTimeoutHours`, `ApprovalAlarmHours` |

#### 그룹 2: 아카이브용 버킷과 두 번째 사본

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | 기본값 가능 | String, `data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | 조회하는 값이 아닙니다 | 버킷 안의 저장 위치입니다. 끝이 `/`인 1개 이상의 경로(예 `data/`, `archive/2026/`)로 합니다. 비워 두지 않습니다. IAM은 `<ArchivePrefix>*`에 대한 읽기를 허용하므로, 비어 있으면 매니페스트를 포함한 버킷 전체로 넓어지고, `/`가 없으면 `data`가 `database/`에도 일치합니다. 저장되는 키는 `<ArchivePrefix><runId>/<원본 키>`입니다 | 인프라 관리자. `ArchiveBucketName` |
| `EnableArchiveVersioning` | 기본값 가능 | String, `false` | AllowedValues: true, false | 조회하는 값이 아닙니다 | `false`에서는 같은 키에 덮어쓰면 이전 객체의 삭제가 되며, 최소 보관 기간이 있는 클래스에서는 조기 삭제 요금이 붙을 수 있습니다. 키에 `runId`가 들어가므로 일반 실행은 같은 키를 덮어쓰지 않습니다. 잘못 덮어썼을 때 되돌릴 수 있도록 버전을 남기려면 `true`로 합니다. 보관량은 늘어나고, 버전도 권한이 있으면 지울 수 있으므로 Object Lock의 대용이 되지 않습니다. `false`일 때 템플릿은 버저닝을 '한 번도 켜지 않은' 상태가 아니라 `Suspended`(일시 중지)로 설정합니다(`aws s3api get-bucket-versioning`이 `Suspended`를 반환합니다). 이 상태에서 `DeleteObject`를 호출하면 버전 ID가 `null`인 삭제 마커가 붙고, 그 키는 읽을 수 없게 됩니다. `true`일 때의 삭제 마커와 달리 이전 버전은 남지 않습니다(2026-12-08, 1회. `Suspended`의 응답과, 삭제 후의 목록에 `null` 삭제 마커만 보인 것을 확인. 덮어쓰기로는 시험하지 않았습니다). 버전을 남기려면 `true`로 합니다 | 보안 담당자와 인프라 관리자. `ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | 조건부 | String, 빈 값(SSE-S3) | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<별칭> --query KeyMetadata.Arn --output text`([KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html), 2026-12-08 열람). 버킷과 같은 리전의 키 | 빈 값은 SSE-S3, 값이 있으면 SSE-KMS입니다. 키 사용을 감사하고 싶을 때, 키 비활성화로 읽지 못하게 하고 싶을 때, 조직의 규정이 KMS를 요구할 때 중 하나에 지정합니다. 별칭이 아니라 키의 ARN(`key/<ID>`)을 전달합니다(IAM 문이 키를 ARN으로 가리키기 때문). 키의 월 요금과 KMS 요청 요금이 부과됩니다. 단가는 리전과 날짜를 [AWS KMS 요금](https://aws.amazon.com/kms/pricing/)에서 확인합니다 | 보안 담당자. `EnableArchiveVersioning`, `IngestSourceBucketName`(가져오기 원본 버킷의 KMS와는 별개) |
| `SecondCopyBucketName` | 조건부 | String, 빈 값(만들지 않음) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`, 리전은 `aws s3api get-bucket-location --bucket <이름>` | 빈 값이면 삭제 후의 사본이 아카이브용 버킷의 1개뿐이 됩니다(승인 통지에 그렇게 쓰입니다). 값이 있으면 같은 리전의 기존 다른 버킷에도 복사하고, 같은 대조를 합니다. 다른 리전은 사용할 수 없습니다(Access Point에서 다른 리전 버킷으로의 직접 복사는 `AccessDenied`였습니다. "제약과 미확인 사항"). 장애나 실수로 인한 삭제에 대비해 사본을 2개로 해야 하는 요건이 있을 때만 지정합니다. 버킷은 사전에 만들어 둡니다(스택은 만들지 않습니다) | 데이터 소유자와 보안 담당자. `ArchiveBucketName`(다른 버킷으로 한다) |

#### 그룹 3: 선택할 파일의 조건

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | 기본값 가능 | Number, `131072`(128 KiB) | 0 이상 | 조회하는 값이 아닙니다. 볼륨의 작은 파일 수는 마운트한 호스트에서 `find <마운트 위치> -type f -size -128k -print -quit` 등으로 유무를 봅니다 | 이보다 작은 파일은 선택하지 않습니다. S3 Standard-IA, S3 One Zone-IA, S3 Glacier Instant Retrieval은 객체당 최소 128 KB를 과금하고, S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive는 객체당 40 KB의 메타데이터를 더합니다([S3 스토리지 클래스 비교](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)). 작은 파일이 많은 볼륨에서는 개수 × 40 KB가 실제 데이터보다 커질 수 있습니다. 실행마다 시작 시의 입력 `minSizeBytes`로 낮출 수 있습니다 | 데이터 소유자. `storageClass`(시작 시의 입력) |
| `ExcludePatterns` | 기본값 가능 | CommaDelimitedList, VM 디스크 이미지, DB 데이터와 로그, 표 형식 메타데이터의 16개 패턴(전문은 `template.yaml`) | 없음 | 볼륨에 어떤 종류의 파일이 있는지를 마운트한 호스트에서 확장자별로 조사합니다(예 `find <마운트 위치> -type f -name '*.parquet' -print -quit`). 어느 애플리케이션이 어느 디렉터리를 연 채로 두는지는 애플리케이션 담당자에게 묻습니다 | 기본값은 출발점이며 완전한 목록이 아닙니다. 연 채로 계속 쓰는 파일과, 다른 파일과 하나로 의미를 가지는 파일(예 `*.parquet`)의 유형을 자신의 환경에 맞게 추가합니다. **스택 파라미터에 값을 쓰면 기본 목록은 교체됩니다**(추가되지 않습니다). 비울 수 있는 것은 이런 종류의 파일이 볼륨에 하나도 없을 때뿐입니다. 추가하는 방법은 "선택의 근거와 경고"의 `ExcludePatterns`에 있습니다 | 데이터 소유자와 애플리케이션 담당자. `ExcludePrefixes` |
| `ExcludePrefixes` | 기본값 가능 | CommaDelimitedList, 빈 값 | 없음 | 보전(리걸 홀드), 감사, 분쟁 중 등으로 건드려서는 안 되는 폴더를 데이터 소유자와 법무에 물어 목록으로 만듭니다 | 건드려서는 안 되는 폴더의 접두사(예 `legal-hold/`)를 쉼표로 나열합니다. 스택의 값은 항상 적용되며, 시작 시의 입력으로는 추가만 할 수 있고 제외할 수는 없습니다. 보전 대상인지 여부는 이용자의 법무 판단이며, 이 패턴은 그것을 대신하지 않습니다. 보전 대상이 있다면 비워 두지 않습니다 | 데이터 소유자. `ExcludePatterns` |
| `LargeFileThresholdBytes` | 기본값 가능 | Number, `5368709120`(5 GiB) | 1048576~5368709120 | 조회하는 값이 아닙니다. Lambda의 읽기 속도는 작은 `maxFiles`로 `dryRun=true`를 1회 돌려, `record` 함수의 소요 시간으로 추정합니다 | 이것을 넘는 파일은 Fargate가 처리합니다. `FargateImageUri`가 비어 있으면 대상에서 제외되고 `skipped`로 집계됩니다. 기본값은 `CopyObject` 1회의 상한입니다. Lambda는 15분에 중단되므로, 1개의 읽기 속도 × 900초가 이 값보다 작으면 낮춥니다(1회 측정은 5.3 GB를 69.8초, 약 76 MB/s). 범위는 1 MiB~5 GiB입니다 | 인프라 관리자. `FargateImageUri`, `FargateCpu`, `FargateMemory` |

#### 그룹 4: 승인과 직무 분리

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | 기본값 가능 | String, `true` | AllowedValues: true, false | 조회하는 값이 아닙니다 | `true`에서는 삭제하는 실행에 시작한 사람의 ARN(`requestedBy`)이 필요하며, 승인자가 같은 주체이면 거부합니다. 운영에서는 `true` 그대로 둡니다. `false`는 검증용이며 시작한 사람의 자기 승인을 허용합니다. 값은 호출하는 쪽의 신고이며, 실제 주체는 CloudTrail에서 확인합니다. 시작과 승인의 IAM 역할을 분리해야 비로소 직무 분리가 됩니다 | 보안 담당자. `ApprovalSigning`, `requestedBy`(시작 시의 입력) |
| `ApprovalSigning` | 기본값 가능 | String, `true` | AllowedValues: true, false | 조회하는 값이 아닙니다 | `true`에서는 승인마다 KMS 비대칭 키로 서명하고, 삭제 전에 검증합니다. 원장이나 매니페스트의 변조를 삭제 전에 검출합니다. 비용은 키 1개와 `Sign`, `Verify` 요청입니다(단가는 [AWS KMS 요금](https://aws.amazon.com/kms/pricing/)에서 확인). `false`는 키를 만들지 않으며 승인 기록의 변조를 검출하지 않습니다. 운영에서 `false`로 할지는 조직이 정합니다. 서명 키는 스택을 삭제해도 남으며 월 요금이 계속됩니다([서명 키의 보존](#서명-키의-보존)). `true` → `false` → `true`로 전환하면 서명 키가 새로 만들어지고, 전환 전에 승인한 가져오기는 모두 `APPROVAL_SIGNATURE_INVALID`로 거부되었습니다(2026-12-08, 2회 실행의 전체 10개 파일). 승인 대기 중인 실행이 없는 상태에서 전환하고, 승인했지만 아직 실행하지 않은 가져오기와 삭제는 승인부터 다시 합니다([서명 키의 보존](#서명-키의-보존)) | 보안 담당자. `AuditPrincipalArn`, `RequireSeparateApprover` |
| `AuditPrincipalArn` | 조건부 | String, 빈 값(검증할 수 있는 것은 delete 함수의 역할뿐) | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <이름> --query Role.Arn --output text` | `tools/verify_approval_chain.py`를 실행하는 감사용 IAM 역할(또는 사용자)의 ARN입니다. `kms:Verify`와 `kms:GetPublicKey`만 허용되며 `kms:Sign`은 부여되지 않습니다. assumed-role의 세션 ARN은 전달하지 않습니다. 키 정책이 이 ARN을 지명하므로 역할은 배포 전에 만듭니다([승인자 역할과 시작하는 사람의 역할 예](#승인자-역할과-시작하는-사람의-역할-예)). `ApprovalSigning=false`일 때는 무시됩니다 | 감사 담당자. `ApprovalSigning` |
| `ApprovalTimeoutHours` | 기본값 가능 | Number, `72` | 1~720 | 승인하는 사람에게 언제까지 응답할 수 있는지 묻습니다 | 범위는 1~720. 승인 대기가 이 시간을 넘으면 실행은 `States.Timeout`으로 끝나며 아무것도 삭제되지 않습니다(1시간으로 확인). 연휴를 넘기는 운용에서는 길게, 당일 중에 결정하는 운용에서는 짧게 합니다 | 승인자의 조직. `ApprovalAlarmHours`(이것보다 작게), `NotificationEmail` |
| `ApprovalValidityHours` | 기본값 가능 | Number, `24` | 1~720 | 개수와 `MapConcurrency`로 승인 후 삭제의 소요 시간을 추정합니다(256 KiB 파일 1,000개의 실행은 `MapConcurrency=1`에서 전체 69분 10초, 10에서 7분 7초. 승인 대기를 포함하며 각 1회의 값) | 범위는 1~720. 승인부터 삭제가 끝날 때까지의 허용 시간입니다. 짧으면 삭제가 끝나기 전에 승인이 만료되어, 나머지는 `VERIFIED`로 돌아가 재승인이 필요합니다. 길면 승인 후에 실행을 멈췄을 때 승인된 항목이 유효한 채로 있는 시간이 늘어납니다. 가져오기에서는 S3 Glacier 복원 대기도 이 시간에 포함됩니다. 기본값 24는 S3 Glacier Deep Archive의 `Bulk`에는 부족합니다. S3 Glacier Flexible Retrieval의 `Standard`는 5개 파일을 `MapConcurrency=5`로 가져왔을 때 복원이 3시간 1분~3시간 11분에 끝났고, 실행의 전체는 3시간 30분 26초였습니다. 이때 `ApprovalValidityHours=1`은 5/5가 `APPROVAL_EXPIRED`, 24는 5/5가 `INGEST_VERIFIED`였습니다(2026-12-09, 각 1회). S3 Glacier Deep Archive의 `Bulk`는 `ApprovalValidityHours=72`, `MapConcurrency=5`에서 36시간 31분 36초, 5/5가 `INGEST_VERIFIED`였습니다. S3 Glacier Flexible Retrieval `Standard`의 직렬 5개 파일은 `MapConcurrency=1`, 24에서 17시간 31분 14초였습니다(2026-12-10, 각 1회. [추가 확인 결과](#추가-확인-결과)). `Standard` 이하의 꺼내기로 가져온다면 복원의 소요에 `RestorePollMinutes`의 지연을 더한 시간보다 길게 합니다. 근거는 한 환경의 각 1회의 관측이며 일반 법칙이 아닙니다([가져오기](#가져오기)). 근거는 "선택의 근거와 경고"의 `ApprovalValidityHours`에 있습니다 | 보안 담당자와 운영 담당자. `MapConcurrency`, `ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | 기본값 가능 | Number, `24` | 1~720 | 조회하는 값이 아닙니다 | 범위는 1~720. 승인 요청이 이 시간보다 오래 응답을 기다리면 `ApprovalPendingAlarm`이 울립니다. `ApprovalTimeoutHours`보다 작게 합니다(크면 경보 전에 시간 초과로 끝납니다). 측정은 15분마다이므로, 1시간 미만으로 해도 15분 단위로만 반응합니다 | 운영 담당자. `ApprovalTimeoutHours`, `NotificationEmail` |

#### 그룹 5: 병렬도와 되돌리기 대기

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `MapConcurrency` | 기본값 가능 | Number, `1` | 1~1000 | CloudWatch의 파일 시스템 메트릭 `DataReadBytes`와 `NetworkThroughputUtilization`, 업무 클라이언트의 지연 시간을 실행 중에 봅니다 | 동시에 처리하는 파일의 수이며, 아카이브와 되돌리기 양쪽에서 사용됩니다. 각 파일은 2회 읽히고, 같은 볼륨이 업무의 읽기와 쓰기도 받으므로 기본값은 1입니다. 올리기 전에 업무에 미치는 영향을 측정합니다. 실측값과 Lambda 동시 실행 수의 상한에 닿았을 때의 동작은 "선택의 근거와 경고"의 `MapConcurrency`와 [병렬도 결정 방법](#병렬도-결정-방법)에 있습니다. 가져오기에서 S3 Glacier의 `Standard` 이하 복원을 사용할 때는 1로 두면 복원을 파일 하나씩 기다립니다(5개 파일의 직렬은 17시간 31분 14초였습니다. [가져오기](#가져오기)). 올리면 복원 요청이 동시에 나갑니다(`MapConcurrency=5`에서 5개 요청이 2초 사이에 나가 3시간 1분~3시간 11분에 끝났습니다. 2026-12-09, 2개의 스택에서 각 1회). 승인 유효 기간과의 관계는 `ApprovalValidityHours`의 행에 있습니다 | 운영 담당자와 스토리지 관리자. `ApprovalValidityHours`, `RestorePollMinutes` |
| `RestorePollMinutes` | 기본값 가능 | Number, `30` | 1~720 | AWS의 기재: S3 Glacier Flexible Retrieval은 `Expedited`가 1~5분, `Standard`가 3~5시간, `Bulk`가 5~12시간. S3 Glacier Deep Archive는 `Standard`가 12시간 이내, `Bulk`가 48시간 이내([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), 2026-12-08 열람) | 범위는 1~720. 복원의 완료를 확인하는 간격입니다. 짧으면 상태 전이가 늘고, 길면 완료를 알아차리는 것이 늦어집니다. 복원이 몇 분에 끝나는 `Expedited`는 짧게, 몇 시간이 걸리는 `Standard`, `Bulk`와 S3 Glacier Deep Archive는 기본값 이상으로 합니다. `RestoreMaxWaitHours`에 비해 너무 짧은 값은 스택의 생성과 업데이트 시점에 거부됩니다(템플릿의 `Rules`의 `RestorePollMinutes1FitsRestoreMaxWaitHours`부터 `RestorePollMinutes7FitsRestoreMaxWaitHours`까지. CloudFormation 자체에서의 평가는 아직 확인하지 않았습니다). 거부되는 조합은 `1`분이면 `RestoreMaxWaitHours`가 24 이상, `2`분이면 48 이상, `3`분이면 72 이상, `4`분이면 96 이상, `5`분이면 120 이상, `6`분이면 143 이상, `7`분이면 167 이상입니다. `8`분 이상은 168시간까지 받아들입니다. `Expedited`에서 짧은 간격으로 할 때는 `RestoreMaxWaitHours`도 낮춥니다(예: `RestorePollMinutes=1`과 `RestoreMaxWaitHours=6`). `Rules`가 없는 버전의 스택에서는 업데이트는 통과하고, 첫 되돌리기(`restore`의 `select`)가 `InvalidConfiguration`으로 실패합니다. 2026-12-08에 `RestorePollMinutes=1`과 `RestoreMaxWaitHours=72`로 1회 확인했으며, 실행은 시작 1초 후에 실패했습니다(`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`). 실행 시의 거부(`restore`와 `ingest`의 `select`)는 `Rules`와 별도로 남아 있습니다([이력 상한에 들어가는 최솟값](#복원-대기-간격)). 실측 대기 시간은 "선택의 근거와 경고"의 `RestorePollMinutes`에 있습니다 | 운영 담당자. `RestoreMaxWaitHours`, `tier`(되돌리기의 입력) |
| `RestoreMaxWaitHours` | 기본값 가능 | Number, `72` | 1~168 | 사용하는 스토리지 클래스와 `tier`의 복원 시간을 [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html)(2026-12-08 열람)에서 확인합니다 | 범위는 1~168. 대기의 상한이며, 넘은 항목은 `RESTORE_TIMEOUT`으로 보고됩니다. S3 Glacier Deep Archive의 `Standard`는 12시간 이내, `Bulk`는 48시간 이내가 AWS의 기재이며, 72는 그 48시간에 여유를 더한 값에 해당합니다. Deep Archive의 `Bulk`를 사용하지 않으면 낮출 수 있습니다 | 운영 담당자. `RestorePollMinutes`, `storageClass`(시작 시의 입력) |

#### 그룹 6: 로그와 데이터 분류

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `DataClassification` | 기본값 가능 | String, `RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | 원본 데이터의 분류를 조직의 데이터 분류표에서 확인합니다 | 매니페스트, 결과, 승인 기록에 쓰는 분류 레이블입니다. 원장과 매니페스트에는 파일 경로가 들어가고, 경로에는 개인 이름이나 안건 식별자가 들어갈 수 있으므로 기본값은 `RESTRICTED`입니다. 원본 데이터의 분류가 다르면 그쪽에 맞춥니다. 선택할 수 있는 값은 `INTERNAL`, `RESTRICTED`, `HIGHLY_RESTRICTED`(기업용)와 `CUI`, `CONFIDENTIAL`(공공용)입니다(정의는 `shared/data_classification.py`). 분류를 정하는 것은 이용자입니다 | 데이터 소유자. `ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | 기본값 가능 | Number, `90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | 조직의 로그 보존 규정을 확인합니다 | 스택이 만드는 모든 로그 그룹의 보존 일수입니다. CloudWatch Logs가 받아들이는 값만 지정할 수 있습니다(1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653. [PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html), 2026-12-08 열람) | 운영 담당자. `StateMachineLogLevel` |
| `StateMachineLogLevel` | 기본값 가능 | String, `ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | 조회하는 값이 아닙니다 | `ERROR`(실패만), `ALL`(전부), `FATAL`, `OFF` 중에서 고릅니다. 실행의 데이터(파일의 키)는 어느 수준에서도 로그에 들어가지 않습니다. 조사하는 동안만 `ALL`로 하고, 로그의 양과 `LogRetentionInDays`의 균형을 봅니다 | 운영 담당자. `LogRetentionInDays` |

#### 그룹 7: 가져오기 처리(선택)

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | 조건부 | String, 빈 값(가져오기를 만들지 않음) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`, 리전은 `aws s3api get-bucket-location --bucket <이름>`, 암호화는 `aws s3api get-bucket-encryption --bucket <이름>` | 빈 값이면 가져오기 상태 머신을 만들지 않습니다. 값이 있으면 그 버킷 1개의 읽기와 복원 요청만 허용합니다. Access Point로의 `CopyObject`는 같은 리전에서만 가능하므로 원본 버킷도 같은 리전입니다([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), 2026-12-08 열람). 아카이브용 버킷은 지정하지 않습니다(상태 머신이 거부합니다). SSE-KMS 버킷은 배포 후에 `IngestFunctionRole`과 `IngestStateMachineRole` 양쪽에 그 키의 `kms:Decrypt`를 추가합니다. 한쪽만으로는 실패 단계가 다음으로 옮겨질 뿐입니다(2026-12-10, [추가 확인 결과](#추가-확인-결과)). 배포 후에는 가져오기 역할이 들어가도록 Access Point 정책을 다시 만듭니다. NTFS 스타일 볼륨으로 가져오면 파일의 소유자는 Access Point의 WINDOWS 사용자, ACL은 놓는 위치의 부모에서의 상속이 됩니다. 원본 객체의 `file-owner` 등의 메타데이터는 소유자나 ACL에 반영되지 않으며, `reapply.sh`는 NFS용입니다(NTFS 볼륨에서 실행했을 때의 동작은 측정하지 않았습니다). 절차와 측정 결과는 [가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)에 있습니다 | 데이터 소유자와 스토리지 관리자. `ArchiveBucketName`(별개로 한다), Access Point 정책(재생성) |

#### 그룹 8: ONTAP REST와 Fargate가 공유하는 네트워크(선택)

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `VpcId` | 조건부 | String, 빈 값(ONTAP REST와 Fargate를 만들지 않음) | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | ONTAP REST 또는 Fargate를 사용할 때 지정합니다. 값은 1개이며 둘 다에 사용됩니다. ONTAP 관리 엔드포인트에는 파일 시스템의 VPC에서 닿으므로, 그 VPC를 지정합니다 | 인프라 관리자. `SubnetIds`, `OntapSecretArn`, `FargateImageUri` |
| `SubnetIds` | 조건부 | CommaDelimitedList, 빈 값 | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"`로 파일 시스템의 서브넷을 보고, `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`로 라우팅 대상을 봅니다 | `VpcId` 안의 서브넷을 쉼표로 구분해 1개 이상 씁니다. ONTAP REST 함수와 Fargate 태스크는 같은 서브넷을 사용합니다. ONTAP REST 함수에는 관리 엔드포인트에 더해 Secrets Manager와 S3에 닿는 경로(NAT 게이트웨이 또는 VPC 엔드포인트)가 필요합니다. Fargate의 경로는 `FargateAssignPublicIp` 행을 봅니다. 둘 다 사용한다면 NAT가 있는 비공개 서브넷으로 합니다. 이유는 "선택의 근거와 경고"의 `SubnetIds`와 [네트워크 전제](#네트워크-전제)에 있습니다 | 인프라 관리자. `VpcId`, `FargateAssignPublicIp` |

#### 그룹 9: ONTAP REST API(선택. 3가지는 함께 정한다)

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | 조건부 | String, 빈 값 | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <이름> --query ARN --output text`. 끝의 `-XXXXXX`까지 포함한 완전한 ARN을 사용합니다([describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html), 2026-12-08 열람) | 값은 JSON `{"username": "...", "password": "..."}`입니다. 확인은 ONTAP 파일 시스템 전체의 관리자 `fsxadmin`으로 했습니다. 읽기 전용 REST 역할로 충분한지는 측정하지 않았습니다. 관리자 사용자를 넣을 때는 그 이유와 범위를 승인자에게 제시하십시오. 파일 시스템마다 1개를 만들고, 어느 파일 시스템용인지를 태그(`FileSystemId`)에 씁니다. 인증에 실패하는 값을 반복해서 보내지 마십시오. 이유와 비밀번호를 전달하는 방법은 "선택의 근거와 경고"의 `OntapSecretArn`에 있습니다 | 스토리지 관리자. `OntapManagementIp`, `VolumeUuid`, `VpcId` |
| `OntapManagementIp` | 조건부 | String, 빈 값 | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | 콘솔: 파일 시스템 상세의 "Administration" 탭에 관리 엔드포인트의 DNS 이름과 IP 주소가 있습니다([Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html), 2026-12-08 열람). CLI: `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | 파일 시스템의 관리 엔드포인트(SVM의 것이 아닙니다)의 IPv4 주소 또는 DNS 이름입니다. 파일 시스템의 ENI에 붙은 보안 그룹에서, ONTAP REST 함수의 보안 그룹으로부터의 TCP 443을 허용합니다(ONTAP REST API는 TCP 443. [Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html), 2026-12-08 열람). 스택이 만드는 보안 그룹의 ID는 출력 `OntapRestSecurityGroupId`에 있습니다. WINDOWS 사용자의 Access Point에서 ONTAP 감사나 ACL 되읽기를 하는 작업도 같은 관리 엔드포인트를 사용하지만, 스택의 함수와는 별개의 작업입니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)) | 스토리지 관리자. `OntapSecretArn`, `VolumeUuid`, `OntapVerifySsl` |
| `VolumeUuid` | 조건부 | String, 빈 값 | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`. `fsvol-ID`는 `AccessPointAlias` 행의 명령의 `Volume`입니다. VPC 안의 호스트에서는 ONTAP REST로도 가져올 수 있습니다: `GET /api/storage/volumes?name=<볼륨 이름>&fields=uuid`(레퍼런스: [NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)) | Access Point를 붙인 볼륨의 UUID입니다. `fsvol-`로 시작하는 ID가 아니라 8-4-4-4-12의 16진수입니다. 다른 볼륨의 UUID를 넣으면 선택 결과가 비고 원인을 알기 어렵습니다 | 스토리지 관리자. `AccessPointAlias`, `OntapManagementIp` |
| `OntapPathPrefix` | 조건부 | String, 빈 값 | 없음 | 조회하는 값이 아닙니다 | Access Point의 루트에 대응하는 볼륨 안의 경로입니다. 빈 값은 볼륨의 루트이며, 확인한 구성은 모두 빈 값이었습니다. 빈 값 이외는 측정하지 않았습니다 | 스토리지 관리자. `VolumeUuid` |
| `OntapVerifySsl` | 조건부 | String, `false` | AllowedValues: true, false | AWS의 기재: ONTAP REST API는 TLS 검증을 비활성화하거나 AWS CA의 인증서 번들(`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<리전>.pem`)을 신뢰합니다([Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api), 2026-12-08 열람) | `false`에서는 ONTAP 자격 증명을 상대를 인증하지 않는 연결로 보냅니다(경로는 VPC 안). `true`는 현재 배포에서는 사용할 수 없습니다(템플릿이 인증서를 함수로 전달하지 않기 때문). `false` 그대로 `OntapRestSecurityGroup`의 송신 대상과 시크릿의 권한을 좁힙니다. 운영에서 어느 쪽을 고를지는 조직의 보안 판단입니다. `true`를 쓸 수 없는 근거는 "선택의 근거와 경고"의 `OntapVerifySsl`에 있습니다 | 보안 담당자. `OntapManagementIp` |

#### 그룹 10: Fargate(선택)

| 이름 | 구분 | 타입과 기본값 | 제약 | 조회 방법 | 선택 방법 | 정하는 사람과 함께 정하는 것 |
|---|---|---|---|---|---|---|
| `FargateImageUri` | 조건부 | String, 빈 값(Fargate를 만들지 않음) | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | push한 이미지: `aws ecr describe-images --repository-name <리포지토리 이름> --query "imageDetails[].[imageTags,imageDigest]"`. URI는 `<계정>.dkr.ecr.<리전>.amazonaws.com/<리포지토리>:<태그>` 또는 `...@sha256:<다이제스트>`입니다 | 빈 값이면 Fargate를 만들지 않으며, `LargeFileThresholdBytes`를 넘는 파일은 대상에서 제외됩니다. 값이 있으면 그 파일을 Fargate로 처리합니다. 태그보다 `<리포지토리의 URI>@sha256:<다이제스트>` 형태를 권장합니다. 이미지는 arm64로 빌드합니다([Fargate 이미지](#fargate-이미지)). 권장하는 이유와 다이제스트를 가져오는 방법은 "선택의 근거와 경고"의 `FargateImageUri`에 있습니다 | 인프라 관리자. `VpcId`, `SubnetIds`, `LargeFileThresholdBytes`, `FargateCpu`, `FargateMemory` |
| `FargateAssignPublicIp` | 조건부 | String, `DISABLED` | AllowedValues: ENABLED, DISABLED | 서브넷의 라우팅 대상: `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`(`0.0.0.0/0`의 대상이 `igw-`이면 공개 서브넷, `nat-`이면 NAT 경유) | 태스크가 이미지를 가져올 수 있고 S3와 DynamoDB를 호출할 수 있는 경로가 필요합니다(AWS의 기재: 이미지를 가져오려면 인터넷으로의 경로 또는 ECR의 VPC 엔드포인트가 필요합니다. [task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html), 2026-12-08 열람). `ENABLED`는 공개 서브넷에서 공개 IP를 붙입니다. `DISABLED`는 비공개 서브넷에서 NAT 게이트웨이를 통과합니다. VPC 엔드포인트만으로 닫은 구성은 이 패턴에서는 확인하지 않았습니다 | 인프라 관리자와 보안 담당자. `SubnetIds`, `FargateImageUri` |
| `FargateCpu` | 조건부 | String, `2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | 조회하는 값이 아닙니다 | `1024`, `2048`, `4096`, `8192`, `16384` 중에서 고릅니다. 측정한 구성은 2048(2 vCPU)과 `FargateMemory=8192`(arm64)이며, 5.5 GiB와 51 GiB의 파일입니다. 바꿀 근거가 되는 측정은 없습니다 | 인프라 관리자. `FargateMemory` |
| `FargateMemory` | 조건부 | String, `8192` | AllowedPattern: `^[0-9]{4,6}$` | 조회하는 값이 아닙니다 | MiB 단위의 정수입니다. `FargateCpu`와의 조합은 ECS의 표로 정해집니다: 1024는 2048~8192(1024 단위), 2048은 4096~16384(1024 단위), 4096은 8192~30720(1024 단위), 8192는 16384~61440(4096 단위), 16384는 32768~122880(8192 단위). 조합이 맞지 않으면 TaskDefinition 생성이 거부됩니다([Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html), 2026-12-08 열람) | 인프라 관리자. `FargateCpu` |
| `FargateTimeoutSeconds` | 조건부 | Number, `7200` | 300~86400 | 가장 큰 파일의 소요 시간을 실측합니다(51 GiB의 해시 계산과 복사는 2 vCPU, 8 GiB의 Fargate에서 시작부터 승인 요청까지 13분이었습니다) | 범위는 300~86400. Fargate 태스크 1개(파일 1개의 해시 계산과 복사, 또는 되돌리기와 대조)의 상한입니다. 가장 큰 파일의 소요 시간의 몇 배로 합니다. 타임아웃은 재시도의 대상입니다 | 운영 담당자. `LargeFileThresholdBytes`, `FargateCpu` |

### 선택의 근거와 경고

그룹별 표의 "선택 방법" 열에 담기지 않는 근거와 경고입니다. 표의 행과 같은 이름의 항목별로 씁니다.

- `AccessPointAlias`: 네트워크 오리진은 `aws s3control get-access-point --account-id <12자리> --name <이름> --query NetworkOrigin`으로 확인합니다. VPC 오리진 Access Point는 그 VPC의 VPC 엔드포인트를 거치지 않는 요청을 거부하므로, VPC 밖에서 동작하는 함수는 통과하지 못합니다([Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html), 2026-12-08 열람). 파일 시스템 사용자는 생성 후에 바꿀 수 없습니다. 선택 방법은 [Access Point의 파일 시스템 사용자](#access-point의-파일-시스템-사용자)에 있습니다
- `ExcludePatterns`: 1개만 쓰면 VM 디스크 이미지와 데이터베이스 파일의 보호가 해제됩니다. 추가할 때는 `template.yaml`의 기본 목록 전체에 이어서 쓰거나, 시작 시의 입력 `excludePatterns`(추가만 가능)를 사용합니다. 구분자는 쉼표이며, 쉼표를 포함한 이름은 쓸 수 없습니다
- `ApprovalValidityHours`: 가져오기는 복원이 끝났을 때 승인을 한 번 더 확인합니다. 복원 대기가 길면 승인의 기한이 지나, 그 파일은 복사되지 않습니다(`NOT_APPROVED`, 이유 `APPROVAL_EXPIRED`). S3 Glacier Deep Archive의 `Bulk`는 48시간 이내, `Standard`는 12시간 이내가 AWS의 기재입니다([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), 2026-12-08 열람). 가져오기의 `tier` 기본값은 `Bulk`이므로, `ApprovalValidityHours`를 48보다 긴 값(예 72)으로 하거나 가져오기의 `tier`를 `Standard`로 합니다. AWS의 기재는 통상의 소요 시간(`Bulk`는 통상 48시간 이내, `Standard`는 통상 12시간 이내)이며 상한의 보증이 아닙니다. 이 값은 아카이브 삭제의 유효 기간에도 사용하는 공유 파라미터이므로, 올리면 승인 후에 실행을 멈췄을 때 승인된 항목이 유효한 채로 있는 시간도 늘어납니다. 거부된 항목은 결과 JSON의 `approvalExpired`와 원장의 `notCopiedReason=APPROVAL_EXPIRED`에 남습니다. 복원 요금은 이미 지불한 뒤이므로, `ApprovalValidityHours`를 올려서 가져오기를 다시 실행합니다. S3 Glacier Flexible Retrieval의 `Standard`는 256 KiB 객체 5개를 `MapConcurrency=5`, `RestorePollMinutes=30`으로 가져오면, 복원 요청부터 완료까지 3시간 1분~3시간 11분이었습니다(2026-12-09, ap-northeast-1, 2개의 스택에서 각 1회. AWS의 기재는 3~5시간. [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), 2026-12-08 열람). 실행이 완료를 알아차리는 것은 30분마다의 확인이며, 복원의 완료로부터 최대 28분 34초 후였습니다. 승인부터 실행의 종료까지 3시간 30분 26초이며, `ApprovalValidityHours=1`에서는 5/5가 `APPROVAL_EXPIRED`, 24에서는 5/5가 `INGEST_VERIFIED`였습니다. 복원 요금은 기한이 지났을 때도 이미 지불한 뒤입니다. `Standard` 이하의 꺼내기로 가져온다면 `ApprovalValidityHours`를 복원의 소요에 `RestorePollMinutes`의 지연을 더한 시간보다 길게 합니다. `MapConcurrency=1`의 직렬 5개 파일은 실행 전체가 17시간 31분 14초였고 `ApprovalValidityHours=24`에 들어가 5/5가 `INGEST_VERIFIED`였습니다. S3 Glacier Deep Archive는 `MapConcurrency=5`, `ApprovalValidityHours=72`에서 `Standard`가 8시간 30분 35초, `Bulk`가 36시간 31분 36초였고 둘 다 5/5가 `INGEST_VERIFIED`였습니다(2026-12-10, 각 1회. [추가 확인 결과](#추가-확인-결과)). 값의 근거는 한 환경의 관측이며 일반 법칙이 아닙니다
- `MapConcurrency`: 128 MBps 파일 시스템에서 2 GiB 파일 4개를 처리하면서 같은 볼륨에서 다른 NFS 클라이언트로 4 KiB를 읽으면, 그 지연 시간은 `MapConcurrency=4`에서 p99 554 ms, 1에서 p99 2.7 ms였습니다(각 1회). 256 KiB 파일이 많을 때는 10에서 전체 소요 시간이 69분에서 7분으로 짧아졌습니다. 계정의 Lambda 동시 실행 수의 상한에 닿으면 `Lambda.TooManyRequestsException`을 최대 3회 재시도하고, 소진된 항목은 `FAILED`가 됩니다. 가져오기에서 S3 Glacier의 복원을 기다릴 때 `MapConcurrency=1`은 파일마다 차례로 기다리므로, 전체 소요는 복원 시간의 약 파일 수 배입니다. `MapConcurrency=4`에서는 4개의 복원 요청이 0.2초 이내에 나가고, 5번째 파일은 빈 슬롯을 기다렸습니다(2026-12-08, S3 Glacier Flexible Retrieval의 `Standard`, 1회)
- `RestorePollMinutes`: 실측 대기 시간(모두 1회)은 S3 Glacier Flexible Retrieval의 `Standard`에서 첫 번째가 3시간 10분, `Bulk`에서 5시간 28분, S3 Glacier Deep Archive의 `Standard`에서 약 8시간 21분이었습니다. AWS의 기재는 S3 Glacier Flexible Retrieval의 `Expedited`가 1~5분, `Standard`가 3~5시간, `Bulk`가 5~12시간, S3 Glacier Deep Archive의 `Standard`가 12시간 이내, `Bulk`가 48시간 이내입니다([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), 2026-12-08 열람)
- `SubnetIds`: Lambda를 공개 서브넷에 연결해도 인터넷으로 나갈 수 없습니다([Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), 2026-12-08 열람). Fargate를 위해 공개 서브넷(`FargateAssignPublicIp=ENABLED`)을 고르면, 같은 서브넷의 ONTAP REST 함수는 Secrets Manager와 S3에 닿지 못합니다. 공개 서브넷에 연결한 Lambda의 ENI에는 공개 IP가 붙지 않기 때문입니다
- `OntapSecretArn`: 이 패턴이 사용하는 ONTAP REST API는 볼륨의 파일 목록과 속성의 읽기(`/api/storage/volumes/{uuid}/files`)뿐입니다. ONTAP 관리 사용자는 인증 실패의 반복으로 잠길 수 있습니다. 횟수는 ONTAP 문서에서 확인하십시오. 비밀번호를 명령 이력에 남기지 않도록 파일(권한 600)로 전달합니다([배포 전에 값을 모으는 명령](#배포-전에-값을-모으는-명령)의 5)
- `OntapVerifySsl`: `true`로 하면 관리 엔드포인트의 인증서가 공인 CA의 서명이 아니어서 검증에 실패해 선택 단계에서 멈춥니다(실기에서 확인). 함수는 환경 변수 `ONTAP_CA_CERT_PATH`의 인증서를 읽는 구현을 가지고 있지만, 이 템플릿에는 인증서를 함수로 전달하는 설정이 없습니다
- `FargateImageUri`: 이 이미지의 태스크는 5 GiB를 넘는 파일의 체크섬을 원장에 쓰며, 그 값이 삭제의 근거가 됩니다. 태그는 다른 이미지를 가리키도록 바꿔 붙일 수 있습니다. 다이제스트는 `aws ecr describe-images --repository-name <리포지토리> --image-ids imageTag=<태그> --query 'imageDetails[0].imageDigest' --output text`로 가져옵니다. 태그로 지정할 때는 ECR 리포지토리의 태그를 변경 불가(불변)로 합니다. 템플릿은 태그나 다이제스트가 있는 참조만 받아들입니다

### 함께 정하는 조합

다음 조합은 CloudFormation이 배포 전에 거부하도록 템플릿의 `Rules`에 설정했습니다. `Rules`의 평가는 cfn-lint와 SAM 변환으로는 확인했지만, CloudFormation 자체에서의 평가는 확인하지 않았습니다.

| 조합 | 검사 | 실패할 때의 CloudFormation 표시(영어) |
|---|---|---|
| ONTAP REST 또는 Fargate를 사용한다 | `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid`, `FargateImageUri` 중 하나라도 설정하면 `VpcId`는 비어 있지 않다 | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| ONTAP REST의 3가지 | `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` 중 하나라도 설정하면 3개 모두 설정 | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| 두 번째 사본 | `SecondCopyBucketName`은 `ArchiveBucketName`과 다르다 | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| 가져오기 원본 | `IngestSourceBucketName`은 `ArchiveBucketName`과 다르다 | `IngestSourceBucketName must not be the archive bucket.` |
| 접두사 | `ArchivePrefix`는 `manifests/` 이외 | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| 복원 대기 간격 | `RestorePollMinutes`가 1~7일 때, `RestoreMaxWaitHours`가 그 간격으로 이력 상한에 들어가는 범위 안(1분은 23 이하, 2분은 47 이하, 3분은 71 이하, 4분은 95 이하, 5분은 119 이하, 6분은 142 이하, 7분은 166 이하. 8분 이상은 168까지) | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |
| Fargate의 CPU와 메모리 | `FargateCpu`별 `FargateMemory`(MiB). 1024는 2048~8192, 2048은 4096~16384(여기까지 1024 단위), 4096은 8192~30720(1024 단위), 8192는 16384~61440(4096 단위), 16384는 32768~122880(8192 단위)([Amazon ECS의 Task CPU and memory](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html), 2026-12-08 확인) | `For FargateCpu <n>, FargateMemory must be one of: … (MiB).` |

`Rules`로 검사할 수 없는 조합은 표의 "선택 방법"에서 확인합니다.

| 조합 | 확인할 것 |
|---|---|
| `ApprovalAlarmHours`와 `ApprovalTimeoutHours` | `ApprovalAlarmHours`를 `ApprovalTimeoutHours`보다 작게 합니다(이상으로 하면 경보 전에 시간 초과로 끝납니다) |
| `SubnetIds`와 `VpcId` | `SubnetIds`는 `VpcId` 안의 서브넷으로 합니다. `VpcId`를 설정했으면 `SubnetIds`도 1개 이상 설정합니다. 비워 두면 ONTAP REST 함수와 Fargate 태스크를 둘 서브넷이 없습니다(`cfn-lint`는 빈 값을 경고합니다. 배포에서의 결과는 확인하지 않았습니다) |
| `ApprovalValidityHours`와 삭제의 소요 시간 | 승인 후 삭제가 끝날 때까지보다 길게 합니다 |
| `FargateAssignPublicIp`와 서브넷 | 서브넷의 종류(공개 또는 NAT 경유)에 맞춥니다 |
| `AccessPointAlias`와 `AccessPointArn` | 같은 Access Point의 두 가지 표기로 합니다. IAM에 둘 다 필요하며, 한쪽만 있으면 배포는 통과하고 실행 시에 거부됩니다 |

### 기본값 그대로 두지 않는 조건

- `ExcludePatterns`: 볼륨에 기본 16개 패턴에 없는 "연 채로 계속 쓰는 파일"이나 "다른 파일과 하나로 의미를 가지는 파일"이 있을 때(예 `*.parquet`)
- `ExcludePrefixes`: 보전(리걸 홀드) 대상 폴더가 있을 때
- `DataClassification`: 원본 데이터의 분류가 `RESTRICTED`와 다를 때
- `MapConcurrency`: 볼륨이 업무의 읽기와 쓰기도 받고 있는 동안은 1 그대로 둡니다
- `RequireSeparateApprover`와 `ApprovalSigning`: 운영에서는 `true` 그대로 둡니다
- `ApprovalTimeoutHours`: 승인하는 사람이 응답할 수 있는 시간과 맞는지를 승인하는 사람에게 확인합니다
- `EnableArchiveVersioning`: 승인 기록과 사본을 덮어쓰기나 실수로 인한 삭제에서 되돌릴 수 있게 하고 싶을 때 `true`로 합니다

### 배포 전에 값을 모으는 명령

```bash
# 1. Access Point: 별칭, ARN, 상태, 연결된 볼륨, 파일 시스템 사용자
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. 네트워크 오리진(Internet이어야 함)
aws s3control get-access-point --account-id <12자리 계정 ID> --name <Access Point 이름> --query NetworkOrigin
# 3. 볼륨: UUID, 보안 스타일, 스냅샷과 계층화 설정, 정션 경로, 파일 시스템
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. 파일 시스템: VPC, 서브넷, 관리 엔드포인트
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. ONTAP REST 자격 증명(비밀번호는 파일로 전달한다. creds.json은 {"username":"<사용자 이름>","password":"<비밀번호>"}, 권한 600)
aws secretsmanager create-secret --name <이름> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <이름> --query ARN --output text
```

### `samconfig.toml` 작성법

- 빈 값은 `"Name=\"\""`로 씁니다. `"Name="`만 있는 행은 SAM CLI(1.169.0에서 확인)가 `is not a valid format`으로 거부하여 배포가 시작되지 않습니다. 기본값이 빈 값인 파라미터는 행을 지워도 됩니다
- 리스트는 쉼표로 구분한 것을 하나의 요소로 하고 공백을 넣지 않습니다(`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`)
- `ExcludePatterns` 행은 샘플에 없습니다. 값을 쓰면 기본 목록이 교체됩니다. 비우면 기본 보호가 모두 해제됩니다
- 샘플의 파라미터 배열은 CloudFormation 콘솔의 그룹과 같습니다

### Access Point의 파일 시스템 사용자

Access Point의 파일 시스템 사용자는 생성 후에 바꿀 수 없습니다. 다시 고를 때는 Access Point를 다시 만들고 `AccessPointAlias`와 `AccessPointArn`을 교체합니다.

| 사용자 | 이 패턴에서의 동작(환경은 "측정 기록") | 제약 |
|---|---|---|
| UNIX root | 소유자 1234:5678, 모드 640인 파일을 읽고, 복사하고, 삭제할 수 있었다 | 소유자와 모드에 의한 거부가 일어나지 않습니다. 권한의 경계는 AWS 쪽(IAM과 Access Point 정책)뿐이 됩니다 |
| root 이외의 UNIX 사용자(`pcuser`, uid 65534, 1회 측정) | 자신이 소유한 디렉터리의 파일은 삭제되었다. root 소유의 755 디렉터리에서는 복사는 되었지만 `DeleteObject`가 `AccessDenied`가 되었고, 항목은 `DELETING`인 채로, 결과는 `COMPLETED_WITH_ERRORS`, 파일은 남았다 | 대상 디렉터리에 쓸 수 있는 사용자를 선택합니다. 지울 수 없는 파일은 남습니다 |
| LDAP의 UNIX 사용자(UNIX 스타일. 이름을 LDAP과 ns-switch로 해석한다) | `ldapuser1`과 `ldapuser2`로, 생성이 각 3/3과 1/1 `AVAILABLE`. 가져온 파일의 소유자는 LDAP의 `uidNumber`와 주 그룹의 `gidNumber`(NFSv3에서 20001:20100과 20002:20200) | SVM의 LDAP 구성과, ns-switch의 `passwd`와 `group`이 필요합니다. 해석할 수 없으면 약 40초 후에 `FAILED`. LDAP을 멈춰도, 해석된 사용자의 데이터 조작은 32분 25초 계속되었습니다. 절차는 [LDAP의 UNIX 사용자를 Access Point의 파일 시스템 사용자로 하는 절차](#ldap의-unix-사용자를-access-point의-파일-시스템-사용자로-하는-절차) |
| AD 도메인 사용자의 이름을 `UnixUser`로 한다(UNIX 스타일) | SVM에 같은 이름의 UNIX 사용자가 없으면, `AVDGOVK\authorized` 형식이든 사용자 이름만이든 생성이 `FAILED`(`Failed to lookup the provided user in ONTAP.`). SVM의 files에 UNIX 사용자를 추가하면 `AVAILABLE`. 이름 매핑 `win_unix`는 참조되지 않았습니다(2026-12-10, `FAILED` 7회, `AVAILABLE` 2회) | 먼저 SVM의 files나 LDAP에 UNIX 사용자를 만들고 uid와 gid를 정합니다. AD의 SID와의 대응이 필요하면 NTFS 스타일 볼륨과 WINDOWS의 Access Point를 사용합니다. 판단은 [AD에 가입한 SVM에서 가져오기의 판단](#ad에-가입한-svm에서-가져오기의-판단) |
| Windows 사용자(NTFS 스타일. AD에 가입하지 않은 CIFS 서버의 로컬 사용자와, AD에 가입한 SVM의 도메인 사용자) | 3개 파일의 아카이브, 삭제, `Expedited` 되돌리기가 통과했다 | AD에 가입한 SVM은 도메인 컨트롤러에 대한 도달성이 필요합니다([배포와 운영의 전제 조건](#배포와-운영의-전제-조건)의 8). NTFS의 소유자와 ACL은 되돌아오지 않습니다([속성 재적용](#속성-재적용)). 가져오기에서는 놓는 위치의 부모에 먼저 ACL을 붙이고 Access Point의 사용자를 포함시킵니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)) |

### 네트워크 전제

Access Point는 네트워크 오리진이 `Internet`인 것을 사용합니다. `ontap_rest` 이외의 9개 Lambda 함수는 VPC 밖에서 동작하고, Step Functions의 SDK 통합도 VPC 밖에서 Access Point를 호출하기 때문입니다. 네트워크 오리진은 생성 후에 바꿀 수 없습니다.

| 구성 요소 | 동작하는 곳 | 닿는 대상 | 경로의 선택지 |
|---|---|---|---|
| `select`, `record`, `ledger`, `approval`, `delete`, `summarize`, `restore`, `ingest`, `watchdog` 각 함수 | VPC 밖 | Access Point, 아카이브용 버킷, DynamoDB 등 | AWS의 공개 엔드포인트(설정 불필요) |
| `ontap_rest` 함수 | `SubnetIds`의 VPC 안 | ONTAP 관리 엔드포인트의 TCP 443, Secrets Manager, S3 | NAT 게이트웨이, 또는 Secrets Manager의 인터페이스 엔드포인트와 S3의 게이트웨이 엔드포인트. 공개 서브넷에 두어도 Lambda의 ENI는 공개 IP를 가지지 않아 밖으로 나갈 수 없습니다([AWS 문서](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), 2026-12-08 확인) |
| Fargate 태스크(5 GiB를 넘는 파일) | `SubnetIds`의 VPC 안 | Access Point, 아카이브용 버킷, DynamoDB, ECR, CloudWatch Logs | NAT 게이트웨이, 또는 공개 서브넷과 `FargateAssignPublicIp=ENABLED`. VPC 엔드포인트만으로 닫은 구성은 이 패턴에서는 측정하지 않았습니다 |

ONTAP REST 함수가 관리 엔드포인트에 닿으려면, 파일 시스템의 네트워크 인터페이스의 보안 그룹에서 `OntapRestSecurityGroup`으로부터의 TCP 443을 허용합니다. 이 보안 그룹의 ID는 스택의 출력 `OntapRestSecurityGroupId`에 있습니다.

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### 병렬도 결정 방법

`MapConcurrency`는 동시에 처리하는 파일의 수입니다. 128 MBps의 1세대 `SINGLE_AZ_1`에서 `MapConcurrency=1`일 때 파일 시스템의 `NetworkThroughputUtilization`은 최대 58 %, 같은 볼륨에 대한 NFS 프로브의 읽기는 p99 2.7 ms였습니다. 4일 때는 사용률이 최대 113 %, p99 554 ms였습니다(2 GiB 파일 4개, 각 1회. "Performance Considerations"). 측정하지 않은 구성에서는 다음의 출발점에서 1씩 올리며, 각 단계에서 이 2가지를 봅니다.

| 처리량 용량 | 출발점의 `MapConcurrency` | 근거 |
|---|---|---|
| 128 MBps(1세대 `SINGLE_AZ_1`) | 1 | 측정 완료 |
| 384 MBps | 3 | `0.58 × 384 ÷ 72`의 계산(읽기 1개를 약 72 MB/s로 한 값). 측정하지 않았습니다 |

되돌리는 조건은 실행 중 `NetworkThroughputUtilization`의 최댓값이 58 %를 넘었을 때, 또는 업무 클라이언트의 p99가 실행 전의 2배를 넘었을 때입니다. `MapConcurrency`를 1 낮춥니다(새 실행부터 반영됩니다). 계정의 Lambda 동시 실행 수(`aws lambda get-account-settings --query 'AccountLimit'`의 `UnreservedConcurrentExecutions`)가 `MapConcurrency`의 몇 배인지도 확인하십시오.

### 복원 대기 간격

되돌리기와 가져오기의 복원 대기는 파일 하나하나의 실행 안에서 `RestorePollMinutes`마다 반복됩니다. 1회 실행의 이력은 25,000 이벤트까지입니다. 1회 반복은 14 이벤트로 세었습니다(Wait 2, Task 5, Task 5, Choice 2. 이벤트 종류에서 센 값이며, 실행 이력에서 측정한 것은 아닙니다). 상한의 80 %에 들어가지 않는 `RestorePollMinutes`는 스택의 생성과 업데이트 때 템플릿의 `Rules`가 거부합니다(CloudFormation 자체에서의 평가는 아직 확인하지 않았습니다). `Rules`를 통과한 값도 `restore`와 `ingest`의 `select`가 `InvalidConfiguration`으로 거부합니다. 2026-12-08의 실기에서는 `Rules`가 없는 버전의 스택이 `RestorePollMinutes=1`, `RestoreMaxWaitHours=72`의 업데이트를 받아들였고, 첫 되돌리기가 1초 만에 `InvalidConfiguration`이 되었습니다. `RestorePollMinutes=1`에서 받아들이는 `RestoreMaxWaitHours`는 23 이하입니다(`floor(24 × 60 ÷ 1) × 14`가 20,160이며, 상한의 80 %인 20,000을 넘기 때문입니다).

| `RestoreMaxWaitHours` | 최대 반복 횟수(`RestorePollMinutes=1`일 때) | 받아들이는 `RestorePollMinutes`의 최솟값 |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1,440 | 2 |
| 48 | 2,880 | 3 |
| 72(기본값) | 4,320 | 4 |
| 168(최대) | 10,080 | 8 |

### 시작 시의 입력

실행을 시작할 때의 입력(JSON)입니다. 템플릿의 파라미터가 아닙니다. 구현은 `shared/archive_verify/plan.py`에 있습니다. 불리언은 JSON의 `true` / `false`로 전달합니다. 문자열 `"false"`는 입력 오류입니다(CloudFormation의 파라미터는 `"true"` / `"false"` 문자열입니다).

#### 아카이브(`archive` 상태 머신)

| 이름 | 타입 | 필수 여부 | 기본값 | 범위와 내용 |
|---|---|---|---|---|
| `olderThanDays` | 정수 | 필수 | 없음 | 0 이상. `selection=MTIME`은 마지막 수정으로부터, `ATIME`은 마지막 접근으로부터 이 일수가 지난 파일을 선택합니다 |
| `runId` | 문자열 | 선택 | Step Functions 실행의 이름 | `[A-Za-z0-9._-]`의 1~64자. `-items`, `-selection`, `-candidates`, `-approval`, `-approval-signed`, `-result`, `-reapply`, `-map-results`, `-delete-results`, `-ingest-results`로 끝나는 값과 `-restore-`를 포함하는 값은 입력 오류(`manifests/` 아래의 키가 다른 실행의 것과 같아지기 때문) |
| `dryRun` | 불리언 | 선택 | `true` | `false`에서 삭제까지 합니다. `true`에서도 사본은 만들어집니다 |
| `storageClass` | 문자열 | 선택 | `DEEP_ARCHIVE` | `GLACIER_IR`, `GLACIER`, `DEEP_ARCHIVE`. 최소 보관 기간은 `GLACIER_IR`와 `GLACIER`가 90일, `DEEP_ARCHIVE`가 180일입니다. `dryRun=true`에서도 이 클래스로 쓰므로, 시험하는 실행에서는 클래스를 명시합니다 |
| `selection` | 문자열 | 선택 | `MTIME` | `MTIME`, `ATIME`. `ATIME`에는 ONTAP REST의 파라미터가 필요합니다 |
| `maxFiles` | 정수 | 선택 | `1000` | 1~100,000. 1회 실행의 상한입니다. 시험하는 실행에서는 5~20으로 합니다 |
| `prefix` | 문자열 | 선택 | 빈 값 | 대상으로 할 키의 접두사. 처음이 `/`인 것, `..`을 포함한 구분은 입력 오류 |
| `requestedBy` | 문자열 | `dryRun=false`이고 `RequireSeparateApprover=true`일 때 필수 | 없음 | 시작하는 주체의 ARN(`aws sts get-caller-identity --query Arn --output text`). 2,048자 이하 |
| `captureAttributes` | 문자열 | 선택 | `selection=ATIME`이면 `ONTAP_REST`, 그 외는 `NONE` | `NONE`, `ONTAP_REST`. `ONTAP_REST`에는 ONTAP REST의 파라미터가 필요합니다 |
| `minSizeBytes` | 정수 | 선택 | `MinFileSizeBytes`(131,072) | 0 이상. 이 크기 미만의 파일은 선택하지 않습니다 |
| `excludePatterns`, `excludePrefixes` | 문자열 배열 | 선택 | 빈 값 | 50개 이하, 각 512자 이하. 스택의 값에 추가됩니다(제외할 수 없습니다) |
| `allowOversize` | 불리언 | 선택 | `false` | `true`에서 50 GiB를 넘는 파일도 선택합니다. 되돌리기에서는 Access Point로 복사되지 않습니다(`RESTORED_IN_BUCKET`) |
| `resume` | 불리언 | 선택 | `false` | `true`에서 중단된 실행의 `runId`에 대한 삭제 정리(`reconcile`)와 재승인을 합니다 |

#### 되돌리기(`restore` 상태 머신)

| 이름 | 타입 | 필수 여부 | 기본값 | 범위와 내용 |
|---|---|---|---|---|
| `runId` | 문자열 | 필수 | 없음 | 되돌릴 대상 원장의 `runId`(아카이브 실행의 것) |
| `keys` 또는 `prefix` | 문자열 배열 또는 문자열 | 둘 중 하나 | 없음 | 되돌릴 키의 목록 또는 접두사. 둘 다이거나 둘 다 없는 입력은 입력 오류 |
| `tier` | 문자열 | 선택 | `Bulk` | `Expedited`, `Standard`, `Bulk`. S3 Glacier 복원의 계층입니다 |
| `days` | 정수 | 선택 | `7` | 1~365. 복원한 임시 사본을 남기는 일수입니다 |
| `retryMismatched` | 불리언 | 선택 | `false` | `true`에서 `RESTORE_MISMATCH`인 항목만 버킷의 사본으로 덮어써서 다시 되돌립니다 |
| `restoreRunId` | 문자열 | 선택 | Step Functions 실행의 이름 | 되돌리기 실행의 식별자. `runId`와 같은 규칙입니다 |

#### 가져오기(`ingest` 상태 머신)

"처리 흐름"의 "가져오기" 표에 있습니다(`IngestSourceBucketName`을 설정했을 때만 사용할 수 있습니다).

## 처리 흐름

### 아카이브

![구성도. AWS Step Functions가 AWS Lambda, AWS Fargate, Amazon DynamoDB를 호출하고 승인을 요청한다. 파일은 볼륨에서 S3 Access Points를 통해 S3 Glacier 버킷으로 복사되며, 두 번째 버킷은 선택 사항이다.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[어두운 배경 버전](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

시작 시의 입력은 "파라미터 선택"의 [시작 시의 입력](#아카이브archive-상태-머신)에 있습니다. `olderThanDays`가 필수이며, `dryRun`의 기본값은 `true`입니다. `dryRun=false` 실행은 `RequireSeparateApprover=true`(기본값)일 때 시작하는 주체의 ARN을 `requestedBy`에 넣어야 합니다.

| 단계 | 처리 | 구현 |
|---|---|---|
| 1. 선택한다 | `MTIME`: Access Point의 `ListObjectsV2`의 `LastModified`. `ATIME`: ONTAP REST API의 `accessed_time`(VPC 안의 Lambda). 제외("선택에서 제외하는 것"의 표)를 적용한다 | `select`, `ontap_rest` |
| 2. 기록한다 | 크기, ETag, SHA-256, CRC64NVME, 가져올 수 있는 경우 uid, gid, mode, mtime, atime을 원장에. 5 GiB 이하는 Lambda, 넘는 것은 Fargate | `record`, Fargate 태스크 |
| 3. 복사한다 | 5 GiB 이하는 SDK 통합의 `copyObject`(`SHA256`, 원장의 ETag를 `CopySourceIfMatch`에 붙인다). 넘는 것은 Fargate의 멀티파트 복사(`CRC64NVME`) | Step Functions, Fargate |
| 4. 대조한다 | 버킷의 `HeadObject`(`ChecksumMode=ENABLED`)의 크기와 체크섬을 원장과 비교한다. 일치하지 않으면 `MISMATCH`로 남기고 삭제 대상에서 제외한다 | `ledger` |
| 5. 두 번째 사본(선택) | 같은 리전의 다른 버킷에 Access Point에서 복사하고 같은 대조를 한다. 불일치이면 삭제 대상에서 제외한다 | Step Functions, `ledger` |
| 6. 승인한다 | 일치한 목록을 `manifests/<runId>.json`에 쓰고, SNS로 통지하고 `waitForTaskToken`으로 기다린다. 매니페스트와 통지에 들어가는 내용은 이 표 뒤에 열거한다 | `approval` |
| 7. 승인을 기록한다 | `dryRun=false`일 때만. 승인자가 시작한 사람과 같으면 거부한다. 다르면 목록의 각 파일을 원장에서 `VERIFIED`에서 `APPROVED`로 하고 `manifests/<runId>-approval.json`을 쓴다 | `approval` |
| 8. 삭제한다 | 원장이 `APPROVED`인 파일만. 파일마다 Access Point와 사본을 확인하고, 모든 확인을 통과했을 때만 `DeleteObject`를 호출한다. 확인의 내용과 결과의 취급은 이 표 뒤에 열거한다 | `delete` |
| 9. 기록한다 | `manifests/<runId>-result.json`과 EMF 메트릭(건수, 바이트 수, 제외 건수). `DELETING`이나 `APPROVED`가 남으면 `COMPLETED_WITH_ERRORS` | `summarize` |

단계 6의 매니페스트와 통지에는 다음이 들어갑니다.

- 매니페스트에는 선택 조건(`selectionRule`)과 각 파일의 수정 시각(ONTAP이 반환했을 때는 마지막 접근 시각)이 들어간다.
- 통지에는 선택 조건, 스토리지 클래스와 최소 보관 기간, 크기, 매니페스트의 SHA-256이 들어간다.
- 사본이 1개뿐인 파일이 있을 때는 통지에 그 경고도 들어간다.
- 50 GiB를 넘어 Access Point로 되돌릴 수 없는 파일이 있을 때는 통지에 그 경고도 들어간다(복사로 아카이브용 버킷에 남는다).
- 삭제의 승인일 때는 통지에 백업의 보존 기간을 확인하라는 1문장도 들어간다.

단계 8은 파일마다 다음 순서로 동작합니다.

1. Access Point의 ETag와 크기를 원장과 비교한다.
2. 아카이브용 버킷의 사본에(`SecondCopyBucketName`을 설정했을 때는 두 번째 사본에도) `HeadObject`(체크섬 포함)를 수행하고, 원장의 체크섬과 비교한다.
3. 모두 같으면 `DeleteObject`를 호출한다.
4. ETag나 크기가 다르면 `CHANGED`로 남긴다.
5. 사본이 없거나, 체크섬이 다르거나, 없거나, 읽을 수 없을 때는 `NOT_VERIFIED`(status는 `archive copy missing or changed: …`)가 되며, 파일은 삭제되지 않는다.
6. 일시적인 실패(스로틀링, 5xx)는 재시도한다.

`selection=ATIME`은 볼륨의 atime(마지막 접근 시각) 갱신 설정에 의존합니다. 사용하기 전에 다음 2가지 설정을 ONTAP에서 읽습니다. ONTAP REST API의 비공개 CLI 읽기 `GET /api/private/cli/volume?volume=<볼륨 이름>&fields=atime_update,atime_update_period`로 읽을 수 있습니다(ssh는 필요 없습니다). ONTAP 명령으로 읽을 때는 `ssh fsxadmin@<파일 시스템의 관리 엔드포인트의 DNS 이름>`으로 접속하고, `set -privilege advanced` 다음에 `volume show -vserver <SVM 이름> -volume <볼륨 이름> -fields atime-update,atime-update-period`를 실행합니다(이 ssh 경로는 이 README를 위해 실행하지 않았습니다). ONTAP 명령 레퍼런스는 `-atime-update`를 "파일을 읽었을 때 inode의 마지막 접근 시각을 갱신할지"의 설정으로 하고, 기본값을 `true`라고 씁니다. `-atime-update-period`는 갱신과 갱신 사이에 두는 최소 초 수이며, `-atime-update`가 유효할 때만 사용됩니다. 기본값은 그 페이지에 쓰여 있지 않습니다([volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html), 2026-12-08 열람). 2026-12-08에 1세대 `SINGLE_AZ_1`(128 MBps)의 볼륨 1개에서 REST로 읽었더니 `atime_update`는 `true`, `atime_update_period`는 `0`이었습니다(1회. 다른 설정은 측정하지 않았습니다).

이 패턴의 읽기는 읽은 파일의 atime을 갱신합니다. dry run(해시 계산과 복사의 읽기), Access Point를 통한 그 밖의 읽기, NFS의 읽기, `touch -a`는 모두 atime을 현재 시각으로 만듭니다. 그래서 `selection=ATIME`의 dry run 직후에 같은 입력으로 `olderThanDays`가 1 이상인 `selection=ATIME`을 돌리면 0건이 됩니다. 실측(2026-12-08, 각 3개 파일)은 다음과 같습니다. 10일 전으로 되돌린 atime의 파일 3개를 `olderThanDays=5`의 dry run으로 선택하면, 3회 중 3회, 읽은 직후부터 atime이 현재 시각이 되었고, 같은 입력으로 이어서 돌린 실행은 0건을 선택했습니다. NFS의 읽기와 `touch -a`에서도 atime은 현재 시각이 되었습니다(3개 파일씩, 3회 중 3회). 갱신이 ONTAP의 파일 목록에 나타나기까지는 지연이 있으며, Access Point를 통한 읽기 후 7초보다 뒤, 28초 이내였습니다(3회. 읽기 후 7, 20, 21초에는 보이지 않았고, 14, 27, 28초에 보였다). 복원(되돌리기)의 읽기도 같은 볼륨을 읽지만, 되돌리기의 읽기가 atime에 주는 영향은 측정하지 않았습니다. `selection=ATIME`의 대상으로 삼고 싶은 파일은 다른 실행 전에 읽지 마십시오. dry run 후에 같은 후보를 운영에서 선택하고 싶을 때는 `selection=MTIME`을 사용합니다.

설명하지 못한 0건이 있습니다. 6회의 확인 중 2회에서, atime을 되돌린 직후의 선택이 0건이 되었고, 8초 후와 80초 후에 같은 파일이 선택되었습니다. 그때의 ONTAP의 응답을 받지 않았으므로, 위의 지연으로 설명할 수 있는지는 확인하지 않았습니다. `atime_update`와 `atime_update_period`를 바꾼 경우는 측정하지 않았습니다.

`dryRun=true`에서도 단계 6까지는 진행됩니다. 즉 복사는 이루어지며, 아카이브용 클래스의 보관 요금(최소 보관 기간 있음)이 발생합니다. 시험할 때는 `maxFiles`를 작게 하십시오. 삭제는 이루어지지 않습니다. 결과의 `outcome`의 의미는 "첫 dry run"의 표에 있습니다. 삭제 직전의 확인은, 복사 직후의 대조(`VERIFIED`)부터 삭제까지의 사이(승인 대기 포함)에 사본이 사라지거나 바뀌어서 볼륨의 파일만 삭제되는 형태를 막습니다.

원장의 상태는 `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED` 순으로 진행되고, 도중의 출구가 `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH`, `RESTORED_IN_BUCKET`입니다. 삭제할 수 있는 것은 `APPROVED`(`SecondCopyBucketName`을 설정한 경우에는 두 번째 사본의 대조도 끝난 것)뿐입니다.

사용이 끝난 `runId`는 입력 오류가 됩니다. 다른 실행이 같은 `runId`로 막 시작하여 원장에 항목이 아직 없는 동안도 마찬가지입니다(`already used by another execution`). 목록이 끝나기 전에 실패한 실행의 `runId`도 사용할 수 없으므로 새 `runId`를 사용합니다. 중단된 실행을 이어갈 때만 같은 `runId`에 `"resume": true`를 붙입니다([중단된 삭제의 복구](#중단된-삭제의-복구)). `manifests/` 아래의 키와 겹치는 어미를 가진 `runId`도 입력 오류입니다(어미의 목록은 [시작 시의 입력](#아카이브archive-상태-머신)의 `runId` 행).

아카이브용 버킷의 키에 `runId`가 들어가므로, dry run과 운영, 고친 뒤의 재아카이브가 서로의 객체를 덮어쓰지 않습니다. 덮어쓰기는 버전 관리가 없으면 이전 객체의 삭제가 되며, 최소 보관 기간이 있는 클래스에서는 조기 삭제 요금이 붙을 수 있습니다. 복사 도중에 멈춘 실행(`SELECTED`, `RECORDED`, `COPIED`인 채로 남은 항목)은 `resume`으로는 이어갈 수 없습니다. 새 `runId`로 다시 선택하면 이전 `runId`의 사본이 원장이 `VERIFIED`가 아닌 채로 아카이브용 버킷에 남습니다. 최소 보관 기간이 있는 클래스에서는 조기 삭제 요금의 대상이 되므로, 이전 사본은 원장의 항목과 대조한 뒤에 권한이 있는 주체가 지웁니다.

선택에서 제외하는 것:

| 조건 | 기본값 | 이유 |
|---|---|---|
| 50 GiB를 넘음 | 제외하고 원장에 `SKIPPED_TOO_LARGE`를 기록한다. `allowOversize: true`로 포함할 수 있다 | 공식 페이지([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), 2026-11-26 열람)가 "Maximum object size is 50 GiB for uploads, but you can download objects larger than that"라고 쓰고 있다. 되돌리기는 Access Point로의 쓰기이므로, 넘는 파일은 Access Point로 복사하지 않는다. S3 Glacier의 복원은 요청하고, 원장에 `RESTORED_IN_BUCKET`을 기록하며, 이용자가 버킷의 키에서 직접 다운로드한다 |
| `MinFileSizeBytes` 미만 | 131,072바이트(128 KiB). 입력의 `minSizeBytes`로 바꿀 수 있다 | [Amazon S3 스토리지 클래스 비교](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)(2026-11-26 열람)에 따르면, Standard-IA와 Glacier Instant Retrieval은 객체당 최소 128 KB로 과금하고, Glacier Flexible Retrieval과 Deep Archive는 객체당 40 KB(32 KB는 그 클래스의 단가, 8 KB는 Standard의 단가)의 메타데이터를 더한다. 작은 파일에서는 이 분량이 실제 데이터보다 커진다 |
| `ExcludePatterns`(glob), `ExcludePrefixes` | `ExcludePatterns`는 "파라미터 선택"의 표의 기본값, `ExcludePrefixes`는 빈 값 | 스택의 값은 항상 적용하며, 입력의 `excludePatterns`, `excludePrefixes`는 추가만 할 수 있다. 보전(리걸 홀드) 대상의 접두사는 여기에 넣는다 |

Iceberg, Delta, Hive 형식의 표 데이터 파일, 사용 중인 데이터베이스 파일, VM의 디스크 이미지(`*.vmdk`, `*.vhd`, `*.qcow2` 등)는 반드시 제외하십시오. 이 패턴은 파일을 하나씩 옮기며, 표의 메타데이터나 파일을 열고 있는 프로세스를 알지 못합니다. 표는 표의 기능(파티션 분리, 스냅샷 만료)으로 정리한 뒤, 분리한 후의 경로만 대상으로 합니다. 보전 대상인지의 판단은 이용자의 법무 판단이며, 이 패턴은 그것을 대신하지 않습니다.

`ExcludePatterns`의 기본값은 실제 사고가 일어나기 쉬운 파일 유형을 늘어놓은 출발점이며, 완전한 목록이 아닙니다. VM 디스크 이미지(`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`)는 VM이 연 채로 계속 쓰므로, 파일을 하나씩 옮기면 깨진 사본이 됩니다. 데이터베이스의 데이터와 로그 파일(SQL Server의 `*.mdf`, `*.ndf`, `*.ldf`, MySQL InnoDB의 `*.ibd`, Oracle의 `*.dbf`)은 데이터베이스가 열고 씁니다. 표 형식 메타데이터의 디렉터리(Delta의 `_delta_log/`, Hudi의 `.hoodie/`, Iceberg의 `metadata/`)는 데이터 파일의 목록을 가지고 있으므로, 데이터 파일만 옮기면 표가 깨집니다. 대조는 대소문자를 구분합니다(`*.VMDK`는 일치하지 않습니다). Iceberg가 아닌 `metadata/`라는 이름의 디렉터리도 제외됩니다. `*.parquet` 같은 표의 데이터 파일은 기본값에 넣지 않았습니다. 자신의 환경의 제외 패턴을 추가하십시오. 비울 수 있는 것은 이런 종류의 파일이 볼륨에 전혀 없는 경우뿐입니다.

### 되돌리기

입력은 `runId`와, `keys` 또는 `prefix` 중 하나입니다. `tier`(기본 `Bulk`)와 `days`(기본 7)를 지정할 수 있습니다.
1. 원장에서 `DELETED`인 파일을 선택한다. `DELETING`과 `CHANGED`인 파일도 아카이브용 버킷에 사본이 있으면 선택한다(삭제의 중단으로 남은 항목을 되돌릴 수 있도록)
2. Access Point에 같은 키가 이미 있으면 `EXISTS`로 남기고 덮어쓰지 않습니다. 원장의 항목은 `DELETED`인 채로, `restoreRunId`, `restoreOutcome=EXISTS`, `restoreNote`(Access Point에 이미 파일이 있어 아무것도 쓰지 않았다는 취지)가 붙습니다. 이 기록을 원장에 쓰는 변경은 단위 테스트로만 확인했으며 실기에서는 확인하지 않았습니다(2026-12-08의 실기 확인에서는 `EXISTS`의 결과가 실행의 출력에만 있었고, 원장은 `DELETED`인 채였습니다). 원장의 `status`를 봐도, 볼륨에 있는 기존 파일이 원래 파일과 같다고는 할 수 없습니다. 필요하면 그 파일의 SHA-256을 아카이브용 버킷의 사본과 비교합니다. 이 확인은 2회 합니다. 1회째는 복원 요청 전, 2회째는 S3 Glacier의 복원 대기가 끝난 직후이며 복사 직전입니다. 5 GiB를 넘는 파일은 Fargate 태스크가 쓰기 시작하기 직전에 한 번 더 확인하고, 있으면 쓰지 않고 실패로 남깁니다(결과의 `failed`에 실립니다). 확인과 쓰기 사이의 틈은 "제약과 미확인 사항"에 있습니다
3. S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 객체는 `RestoreObject`를 요청한다(S3 Glacier Instant Retrieval은 불필요)
4. 완료 대기는 폴링입니다(`RestorePollMinutes`마다 `HeadObject`의 `Restore` 헤더를 읽고, `RestoreMaxWaitHours`에서 중단). EventBridge의 `Object Restore Completed`는 사용하지 않습니다. 버킷의 EventBridge 알림은 켜 두었으므로, 나중에 바꿀 수 있습니다
5. 버킷에서 Access Point로 `CopyObject`(5 GiB 초과는 Fargate). 원장은 `RESTORED`
6. 되돌린 파일을 Access Point에서 다시 읽어 해시를 계산하고, 원장의 SHA-256, CRC64NVME, 크기와 비교한다(5 GiB 초과는 Fargate). 일치하면 `RESTORE_VERIFIED`, 다르면 `RESTORE_MISMATCH`
7. 속성 재적용용 스크립트 `manifests/<runId>-reapply.sh`와, 이 되돌리기의 결과 `manifests/<runId>-restore-<restoreRunId>-result.json`을 쓴다. 스크립트의 대상은 `RESTORE_VERIFIED`인 파일뿐. 결과 파일은 실행 출력의 `reapply`와 같은 내용(`outcome`, `files`, `restoreMismatch`, `restoredNotVerified`, `restoredInBucketOnly`, `failed`)에 `runId`, `restoreRunId`, `resultKey` 등을 더한 것. 결과 파일을 쓰는 변경은 단위 테스트로만 확인했으며 실기에서는 확인하지 않았습니다. 2026-12-08의 실기 되돌리기(2회)에서는 쓰이지 않았고, 결과는 실행의 출력(`reapply.outcome`, `reapply.failed`)에만 있었습니다

50 GiB(Access Point의 업로드 상한)를 넘는 파일은 S3 Glacier의 복원을 요청하되, 복원이 끝난 뒤에 Access Point로는 복사하지 않습니다. 원장은 `RESTORED_IN_BUCKET`이 되고, 이유는 원장의 `restoreNote`에 남습니다. 되돌린 파일은 아카이브용 버킷의 `archiveKey`에 있으므로, `aws s3 cp s3://<아카이브용 버킷>/<archiveKey> <저장 위치>`로 다운로드합니다(임시 사본은 `days`로 지정한 일수가 지나면 사라집니다).

되돌리기의 결과(`manifests/<runId>-restore-<restoreRunId>-result.json` 등, 되돌리기 실행이 쓰는 결과)의 `outcome`은 다음 4가지 중 하나라도 있으면 `COMPLETED_WITH_ERRORS`, 어느 것도 없으면 `COMPLETED`입니다.

- `RESTORE_MISMATCH`인 항목
- `RESTORED`인 채로 대조되지 않은 항목
- 실패한 항목, 또는 복원 대기가 `RestoreMaxWaitHours`를 넘은 항목(결과의 `failed`)
- 아카이브용 버킷에만 되돌린 항목(결과의 `restoredInBucketOnly`. 버킷, `archiveKey`, `s3Uri`를 포함)

아카이브용 버킷의 사본이 사라져 있을 때는 항목의 결과가 `FAILED`가 되고, 원장에 `restoreOutcome=FAILED`와 `restoreError`가 붙습니다(`status`는 `DELETED`인 채로, 볼륨에는 아무것도 쓰이지 않습니다). `restoreError`는 AWS SDK의 오류(`S3.NoSuchKeyException`)를 그대로 JSON으로 만든 문자열이며, 읽기 쉬운 설명문이 아닙니다. 결과의 `failed`에 실리고 `outcome`은 `COMPLETED_WITH_ERRORS`입니다(2026-12-08, 1회. `EnableArchiveVersioning=false`인 버킷에서, 사본을 `DeleteObject`한 뒤 `Expedited`로 되돌렸다).

50 GiB를 넘는 파일의 되돌리기는 AWS에서 1회 확인했습니다(2026-12-06, ap-northeast-1, 51 GiB 파일, `Standard`). 복원이 끝난 객체에 대한 되돌리기는 1분 이내에 `RESTORED_IN_BUCKET`으로 끝났고, 결과는 `COMPLETED_WITH_ERRORS`와 `restoredInBucketOnly`의 S3 URI였습니다. 그 URI에서 `aws s3 cp`로 NFS 볼륨에 복사하자 420초가 걸렸고, SHA-256은 원본 파일과 일치했습니다.

되돌린 파일의 소유자는 0:1, 모드는 644, 수정 시각은 되돌린 시각이었습니다("측정 기록"의 환경 확인). 원래의 값은 `CopyObject`로는 되돌아오지 않습니다.

`RESTORE_MISMATCH`는 Access Point에 되돌린 파일이 원장의 값과 일치하지 않은 항목입니다. 기본값에서는 되돌리기의 대상으로 선택하지 않습니다. 그대로 선택하면 Access Point에 같은 키의 파일이 있으므로 `EXISTS`로 남기 때문입니다. 다시 할 때는 되돌리기의 입력에 `"retryMismatched": true`(JSON 불리언)를 붙입니다. 이 지정일 때는 그 `runId`의 원장이 지금 `RESTORE_MISMATCH`인 항목만 대상이 되며, Access Point에 있는 불일치 파일을 아카이브용 버킷의 사본으로 덮어씁니다. 다른 상태의 항목은 이 지정에서도 기존 파일을 덮어쓰지 않습니다. 덮어쓴 뒤에는 지금까지와 같은 재읽기로 `RESTORE_VERIFIED` 또는 `RESTORE_MISMATCH`가 됩니다.

계층별 되돌리기 대기(S3 Glacier Flexible Retrieval, 1회에 256 KiB 파일 2개, `MapConcurrency=1`): `Standard`는 첫 번째 파일이 요청 3시간 10분 후, 두 번째가 6시간 17분 후에 되돌아왔습니다. `Bulk`는 첫 번째 파일이 요청 5시간 28분 후에 되돌아왔고, 두 번째는 10시간 54분 후에 되돌아왔습니다. 되돌리기 상태 머신은 Map 안에서 `MaxConcurrency` = `MapConcurrency`로, 파일마다 복원 요청과 완료 대기를 합니다. 기본값 1에서는 두 번째 파일의 복원 요청이 첫 번째가 되돌아온 뒤에 전송되므로, N개 파일의 실행은 복원 시간의 약 N배가 걸립니다. 대기가 긴 계층으로 되돌릴 때는 `MapConcurrency`를 올리십시오. 이 값은 아카이브할 때의 복사 병렬도도 정합니다([병렬도 결정 방법](#병렬도-결정-방법)). 대기 간격의 제약은 [복원 대기 간격](#복원-대기-간격)에 있습니다. 51 GiB(54,760,833,024 B) 파일 1개의 `Standard` 되돌리기(`GLACIER`)는 요청 약 3시간 5분 후에 완료되었습니다(1회). S3 Glacier Deep Archive의 `Standard`에서 256 KiB 파일 2개를 `MapConcurrency=4`로 되돌렸더니(1회), 첫 번째는 요청 약 8시간 21분 후, 두 번째는 그 5분 후(`RestorePollMinutes=5`의 폴링 간격)에 되돌아왔으며, 둘 다 `RESTORE_VERIFIED`였습니다. `MapConcurrency`가 4이므로 2개의 복원 요청은 시작 때 함께 전송되었고, 파일끼리 서로 기다리지 않았습니다.

### 가져오기

![구성도. AWS Step Functions가 승인을 요청하고, 가져오기 원본 S3 버킷의 객체를 S3 Glacier이면 복원한 뒤 S3 Access Points를 통해 볼륨으로 복사하고 다시 읽는다. 이미 있는 키는 덮어쓰지 않는다.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[어두운 배경 버전](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

버킷에 있는 객체를 Access Point를 통해 FSx for ONTAP 볼륨으로 복사하는 방향입니다. 아카이브와 반대 방향이며, 원본 버킷의 객체도 Access Point의 파일도 삭제하지 않습니다. 아카이브와 달리 제외 패턴은 없습니다. 표 형식 데이터(Iceberg, Delta, Hudi)의 디렉터리를 `prefix`에 지정하면 데이터 파일과 메타데이터 파일을 하나씩(1회 실행에서 최대 1,000건) 복사하므로, 표의 일부만 복사된 상태가 될 수 있습니다. 표의 디렉터리는 가져오기의 대상으로 하지 마십시오. 복사할 대상은 원장이 아니라 원본 버킷의 목록(`prefix`) 또는 지정한 키(`keys`)에서 선택합니다. 아카이브, 되돌리기와는 별개의 상태 머신(스택의 출력 `IngestStateMachineArn`)이며, 배포 시에 파라미터 `IngestSourceBucketName`에 원본 버킷 이름을 넣었을 때만 만들어집니다. 입력의 `sourceBucket`은 이 1개의 버킷과 같아야 하며, IAM도 이 버킷의 읽기로 한정하고 있습니다. 아카이브용 버킷을 원본으로 지정하면 상태 머신이 거부합니다.

| 입력 | 필수 | 기본값 | 내용 |
|---|---|---|---|
| `runId` | 필수 | | 원장의 분류 키. 사용이 끝난 `runId`는 입력 오류 |
| `sourceBucket` | 필수 | | `IngestSourceBucketName`과 같은 버킷 |
| `prefix` 또는 `keys` | 둘 중 하나 | | 원본 버킷의 목록에 사용하는 접두사, 또는 키의 배열. 끝이 `/`인 키(폴더 마커)는 제외한다 |
| `targetPrefix` | 선택 | 빈 값 | Access Point 위의 놓는 위치. 키는 `<targetPrefix><원본 키>`(`prefix`는 자르지 않는다). NTFS 스타일 볼륨에서는 이 놓는 위치의 디렉터리에 먼저 ACL을 붙이고 Access Point의 사용자를 포함시킵니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)) |
| `tier`, `days` | 선택 | `Bulk`, 7 | S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 복원. 되돌리기와 같다 |
| `requireApproval` | 선택 | `true` | JSON 불리언. 문자열 `"false"`는 입력 오류 |
| `requestedBy` | 승인 있음에서 `RequireSeparateApprover=true`일 때 필수 | | 시작하는 주체의 ARN(신고) |
| `maxFiles` | 선택 | 100 | 1회 실행의 상한. 최대 1,000. 아카이브의 `maxFiles`(기본 1,000, 최대 100,000)와는 별개의 값 |

`requireApproval`의 기본값은 `true`입니다. 생략하면 목록을 `manifests/<runId>.json`에 쓰고 사람의 승인을 기다리며, 승인 전에는 아무것도 복사하지 않습니다. 승인을 생략하려면 `"requireApproval": false`를 JSON 불리언으로 전달합니다.

1. 원본 버킷을 나열하고(`keys`는 `HeadObject`), 파일마다 크기, ETag, 스토리지 클래스, 전체 체크섬, `file-owner`, `file-group`, `file-permissions`, `file-mtime` 메타데이터를 원장에 `INGEST_LISTED`로 기록한다. 항목에는 `direction: INGEST`가 붙는다
2. `requireApproval: true`에서는 승인을 아카이브와 같은 `approval` 함수, 태스크 토큰, SNS 통지로 요청한다. 승인의 유효 기간은 `ApprovalValidityHours`, 서명은 `ApprovalSigning`이며, 둘 다 아카이브와 같은 스택 파라미터를 사용한다(가져오기 전용 값은 없다). `ApprovalSigning=true`일 때, 가져오기의 각 파일은 복사 전에 `delete` 함수와 같은 검증(서명 기록이 원장의 항목을 덮고 있을 것)을 통과한다. 맞지 않는 파일은 복사되지 않으며, 그 항목의 결과는 `outcome: NOT_APPROVED`, `reason: APPROVAL_SIGNATURE_INVALID`가 된다(`status`는 `approval signature invalid`). 이 이유는 Step Functions의 항목 출력과 결과 파일의 `notCopied`에 남는다. 원장의 항목은 `INGEST_APPROVED`인 채로, 이유의 속성은 붙지 않는다(승인의 기한 만료만 원장에 `notCopiedReason`을 쓴다). 2026-12-08에 승인 후에 원장의 `size`를 바꿔 1회 확인했다. 시작한 사람과 같은 주체의 승인은 `APPROVAL_REFUSED`. 승인된 항목은 `INGEST_APPROVED`가 된다. 승인이 거부된 경우와 시간 초과인 경우는 `REJECTED_OR_TIMED_OUT`으로 끝나며 아무것도 복사하지 않는다. `false`에서는 기다리지 않고 절차 3으로 진행한다
3. 파일마다, 승인이 있으면 지금의 실행이 `INGEST_APPROVED`로 만든 항목인지와 승인이 유효 기간 안인지를 확인한다. Access Point에 같은 키가 있으면 `EXISTS`를 기록하고 덮어쓰지 않는다. S3 Glacier의 복원 대기가 있는 파일은 대기 후에 이 2가지를 한 번 더 확인하고 나서 복사한다. 복원 대기가 `ApprovalValidityHours`를 넘으면 승인의 기한이 지나, 그 파일은 복사되지 않는다(`NOT_APPROVED`). 5 GiB를 넘는 파일은 Fargate 태스크가 쓰기 시작하기 직전에 한 번 더 같은 키의 유무를 확인하고, 있으면 쓰지 않고 항목을 `FAILED`로 한다
4. S3 Glacier Flexible Retrieval과 S3 Glacier Deep Archive의 객체는 `RestoreObject`를 요청하고, `RestorePollMinutes`마다 완료를 확인한다(되돌리기와 같다)
5. 50 GiB를 넘는 객체는 Access Point로 복사하지 않고 `RESTORED_IN_BUCKET`을 기록한다(`restoreNote`와 `s3Uri`가 남는다). 이용자가 버킷에서 `aws s3 cp s3://<원본 버킷>/<키> <NFS 마운트 위치>`로 복사한다
6. 원본 객체가 전체 체크섬(CRC64NVME, 또는 단일 파트의 SHA-256)을 가지고 있으면 그 값을 기댓값으로 한다. 가지고 있지 않을 때(멀티파트의 SHA-256은 부분 값의 합성이며 전체 값과 비교할 수 없다)는, `ingest` 함수가 복사 전에 원본을 읽어 SHA-256과 CRC64NVME를 계산한다
7. `CopyObject`로 Access Point에 복사한다. 목록 때의 ETag를 `CopySourceIfMatch`에 붙이므로, 목록 이후에 원본이 바뀌면 실패한다. 5 GiB를 넘는 것은 Fargate의 멀티파트 복사. 원장은 `INGESTED`
8. Access Point에서 다시 읽어 SHA-256과 CRC64NVME를 계산하고, 기댓값과 크기로 비교한다. 일치하면 `INGEST_VERIFIED`, 다르면 `INGEST_MISMATCH`. 5 GiB를 넘는 것은 Fargate에서 다시 읽는다

실행의 마지막에 `manifests/<runId>-result.json`을 쓰고, EMF 메트릭(`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestFailed`, `IngestNotCopied`, `IngestBytesCopied`)을 내보내고, 통지를 보내고, 남은 태스크 토큰을 지웁니다. `outcome`은 전 건이 `INGEST_VERIFIED` 또는 `EXISTS`이면 `COMPLETED`, 그 외가 남으면 `COMPLETED_WITH_ERRORS`입니다. `INGEST_MISMATCH`인 파일은 Access Point에 남습니다. 이 방향은 아무것도 삭제하지 않으므로, 제거할지는 결과를 보고 정하십시오.

가져오기의 항목은 아카이브의 항목과 섞이지 않습니다. 항목에 `direction: INGEST`가 붙고, 상태 이름(`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`)이 겹치지 않으며, `APPROVED`도 되지 않으므로 `delete` 함수가 선택하는 일은 없습니다. 만일을 위해 `delete` 함수는 `direction`이 `INGEST`인 항목을 `NOT_APPROVED`로 거부하고, 되돌리기의 선택에서도 제외합니다.

S3 Glacier의 `Standard` 이하의 꺼내기로 가져올 때는, 복원 대기와 승인 유효 기간의 관계를 정합니다. S3 Glacier Flexible Retrieval의 `Standard`에서, 256 KiB 객체 5개를 `MapConcurrency=5`, `RestorePollMinutes=30`으로 가져오면, 5개의 복원 요청이 2초 사이에 나가고, 요청부터 복원 완료까지 3시간 1분~3시간 11분이었습니다(2026-12-09, ap-northeast-1, 2개의 스택에서 각 1회. AWS의 기재는 3~5시간). 실행이 완료를 알아차리는 것은 30분마다의 확인이므로, 복원이 끝나고 나서 최대 28분 34초 후였습니다. 승인부터 실행의 종료까지는 3시간 30분 26초입니다. 같은 5개 파일을 `ApprovalValidityHours=1`로 가져오면 5/5가 `APPROVAL_EXPIRED`로 복사되지 않았고(`COMPLETED_WITH_ERRORS`), 24에서는 5/5가 `INGEST_VERIFIED`(`COMPLETED`)였습니다. 1일 때는 복원이 끝나 있어도 재확인이 승인의 3시간 30분 후였으며 유효 기간을 넘어 있었습니다. 복원 요금은 기한이 지났을 때도 이미 지불한 뒤입니다. `ApprovalValidityHours`는 복원의 소요에 `RestorePollMinutes`의 지연(완료를 알아차릴 때까지의 최대)을 더한 시간보다 길게 합니다. `MapConcurrency=1`에서는 다음 파일의 복원 요청이 이전 파일의 실행이 끝난 뒤에 나가므로, 대기가 파일의 수만큼 쌓입니다. 직렬 5개 파일은 S3 Glacier Flexible Retrieval의 `Standard`, `MapConcurrency=1`, `ApprovalValidityHours=24`에서 실행 전체가 17시간 31분 14초였습니다(2026-12-10, 1회). 자식 실행은 한 건씩 차례로 움직였고 한 건당 약 3시간 30분이며, 5 × 3.5시간인 17시간 30분과 일치합니다. S3 Glacier Deep Archive는 `MapConcurrency=5`, `ApprovalValidityHours=72`에서 `Standard`가 8시간 30분 35초, `Bulk`가 36시간 31분 36초였고 5/5가 `INGEST_VERIFIED`였습니다(각 1회. 복원 완료는 요청에서 `Standard`가 8시간 10분~8시간 25분, `Bulk`가 36시간 1분~36시간 31분이며 AWS 기재의 12시간과 48시간 안쪽). 추정식은 (파일 수 ÷ `MapConcurrency`, 올림) × (복원 소요 + `RestorePollMinutes`)입니다. 이 값은 한 환경의, 설정마다 1회의 관측이며 일반 법칙이 아닙니다. `Expedited` 복원 후의 복사는 통과했습니다(2026-12-08, 1회).

원본 객체에 POSIX 메타데이터(`file-owner`, `file-group`, `file-permissions`, `file-mtime`. [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)와 [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html)의 가이드에 있는 형식)가 붙어 있을 때는, `INGEST_VERIFIED`인 파일에 대해 되돌리기와 같은 형태의 `manifests/<runId>-reapply.sh`를 씁니다. 사용법은 "속성 재적용"과 같습니다. 모드는 하위 9비트만 사용하며 setuid 등은 이어받지 않습니다. 메타데이터가 없으면 소유자는 Access Point의 파일 시스템 사용자(이 환경에서는 0:1, 모드 644, 수정 시각은 복사한 시각)가 됩니다.

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### 가져오기의 구분 사용

| 상황 | 적합한 수단 | 수단 쪽의 조건 |
|---|---|---|
| 단 한 번, 1,000건 이하이며 승인과 대조를 남기고 싶다 | 이 패턴의 가져오기 | 스택 1개에 원본 버킷 1개만. 키가 이미 있으면 `EXISTS`로 덮어쓰지 않습니다. 원본 객체가 갱신되어도 2회째 이후의 실행에 반영되지 않습니다(지속적인 동기화 용도로는 사용하지 않습니다). 1,000건 실행의 소요 시간은 1 KiB 객체 1,000개(S3 Standard, `ApprovalSigning=true`, 승인 대기 13초 포함)에서 `MapConcurrency=1`이 37분 46초, 4가 10분 7초였습니다(2026-12-08, 각 1회. NTFS 스타일 볼륨(워크그룹의 CIFS 서버, WINDOWS의 Access Point, 부모에 명시의 ACL)에 같은 1 KiB 객체 1,000개를 `MapConcurrency=4`로 가져오면 10분 2초였습니다(2026-12-09, 1회). UNIX의 측정과는 다른 파일 시스템이므로 속도의 차이로는 읽지 않습니다. 다른 객체 크기와 복원을 포함하는 경우는 측정하지 않았습니다. 아카이브 쪽은 256 KiB 파일 1,000개, `MapConcurrency=1`에서 69분 10초) |
| 가져온 파일에 NTFS의 ACL과 ONTAP의 감사를 적용하고 싶다(NTFS 스타일 볼륨) | 이 패턴의 가져오기. 놓는 위치의 부모 디렉터리에 먼저 ACL을 붙입니다 | 원본 객체의 권한과 메타데이터는 인계되지 않습니다. 절차와 측정 결과는 [가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)에 있습니다 |
| 가져온 파일의 소유자를 LDAP의 UNIX 사용자로 하고, NFSv4의 감사 ACE로 감사하고 싶다(UNIX 스타일 볼륨). 호출 측을 OIDC의 ID로 하고 싶다 | 이 패턴의 가져오기. Access Point의 파일 시스템 사용자를 LDAP의 이름으로 하고, 호출 측은 IAM의 역할로 좁힙니다 | LDAP과 ns-switch의 설정이 필요합니다. 호출 측의 ID는 파일의 소유자에도 ONTAP의 감사에도 나오지 않습니다. 절차와 측정 결과는 [가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)의 LDAP, OIDC, NFSv4 소절에 있습니다 |
| S3 Glacier의 복원을 기다리면서 가져오고 싶다(S3 Glacier Deep Archive, S3 Glacier Flexible Retrieval) | 이 패턴의 가져오기. 승인의 유효 기간을 복원 대기의 추정보다 길게 합니다 | 복원 대기는 승인의 유효 기간에 포함됩니다. `MapConcurrency=1`에서는 대기가 파일 수만큼 쌓입니다. 측정값과 추정식은 [가져오기](#가져오기)와 [추가 확인 결과](#추가-확인-결과)에 있습니다 |
| 가져오기 원본 버킷이 SSE-KMS로 암호화되어 있다 | 이 패턴의 가져오기. 배포 후에 `IngestFunctionRole`과 `IngestStateMachineRole` 양쪽에 그 키의 `kms:Decrypt`를 추가합니다 | 템플릿은 `kms:Decrypt`를 추가하지 않습니다. 추가하지 않으면 전부 `HashSource` 단계에서 실패하고, `IngestFunctionRole`에만 추가하면 `IngestCopy` 단계에서 실패합니다(2026-12-10, 각 3건. [추가 확인 결과](#추가-확인-결과)) |
| 지속적인 동기화, 1,000건을 넘는 마이그레이션, 메타데이터의 완전한 인계(ACL 포함)가 필요하다 | 마이그레이션이나 복제용 AWS 서비스, ONTAP의 기능 | 각각의 문서에서 FSx for ONTAP의 S3 Access Points 지원과 인계할 수 있는 메타데이터를 확인하고 선택합니다 |
| 수작업으로 충분한 소수의 파일 | `aws s3 cp` 등으로 직접 복사한다 | 대조와 승인의 기록은 직접 남깁니다 |

### 가져온 파일에 대한 권한과 감사의 적용

버킷의 객체를 가져오면 볼륨의 파일이 되어 NTFS의 ACL(UNIX 스타일에서는 모드와 NFSv4의 ACL)과 ONTAP 감사의 대상이 됩니다. 이 절은 가져오기에 맞춰 권한과 감사를 설정하는 절차, 기대하는 결과, 실패했을 때의 보는 법, 설계 지침을 설명합니다. 대상은 2가지입니다. NTFS 보안 스타일 볼륨과 WINDOWS 파일 시스템 사용자를 가진 Access Point는 "ACL과 감사의 설정 절차" 이후의 소절에 있습니다. UNIX 보안 스타일 볼륨과 UNIX 파일 시스템 사용자를 가진 Access Point는 LDAP, OIDC, NFSv4의 감사 ACE 소절에 있습니다. 이 절은 기술적인 설계 지침이며, 법령이나 규제에의 적합 여부를 판단하는 것이 아닙니다.

#### 가져오기로 풀고 싶은 요건과 적합한 수단

확인일은 2026-12-09입니다. 오른쪽 열은 같은 요건에 대한 다른 선택지의 조건이며, 수단의 우열을 나타내는 것이 아닙니다.

| 요건 | 이 패턴의 가져오기로 충족하는 부분 | 다른 수단이 적합한 조건 |
|---|---|---|
| 부서별로 가져온 파일을 볼 수 있는 범위를 나눈다 | 놓는 위치의 부모 디렉터리에 먼저 붙인 NTFS ACL을 가져온 파일이 상속한다 | 객체마다 다른 권한을 S3 API만으로 붙이고 싶다. FSx for ONTAP의 S3 Access Points 호환성 표는 `PutObjectAcl`을 미지원으로 하고 있습니다([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). S3의 버킷 정책이나 태그에 의한 제어가 적합합니다 |
| SMB(Windows) 이용자에게 버킷의 데이터를 AD 그룹 단위로 건넨다 | AD에 가입한 SVM에서 AD 그룹을 부모의 ACL에 넣는다 | 1,000건을 넘는 마이그레이션이나 지속적인 동기화가 필요하다. AWS DataSync는 S3에서 SMB 위치로 복제할 때 소유자를 지정한 사용자로 하고, 권한을 놓는 위치의 부모에서 상속합니다([Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)) |
| 누가 언제 열었는지를 파일 쪽 감사 로그에 남긴다 | SACL을 붙인 부모 아래에서 가져온 파일의 생성과 읽기가 ONTAP 감사에 남는다 | 호출한 IAM 주체나 IP 주소로 좁히고 싶다. 이들은 ONTAP 감사에 나오지 않으므로 CloudTrail의 데이터 이벤트가 적합합니다 |
| 가져온 데이터를 스냅샷, SnapMirror, 백업, Autonomous Ransomware Protection(ARP)으로 보호한다 | 볼륨의 기능이며, 가져오기는 설정을 바꾸지 않는다. 이 절의 측정에서는 설정하지 않았다 | 버킷 쪽 보호(버저닝, 복제, 라이프사이클)로 충분하다. 이들은 버킷의 기능이다 |
| 버킷의 과거 데이터를 볼륨에 한 번만 넣는다 | 목록, 승인, 대조의 기록을 갖춰 1개 버킷에서 가져온다 | 지속적인 동기화, 1,000건을 넘는 마이그레이션, 메타데이터의 완전한 인계. "가져오기의 구분 사용" 표의 "지속적인 동기화" 행 |
| 버킷을 정본으로 둔 채 NFS나 SMB 파일로 읽는다 | 해당하지 않는다. 가져오기는 복제본을 만들므로 데이터가 버킷과 볼륨의 2곳에 남는다 | Amazon S3 Files는 POSIX 소유자와 권한을 객체의 사용자 정의 메타데이터에 저장합니다([POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)). AWS Storage Gateway의 S3 File Gateway는 SMB ACL을 최대 10개 항목까지 저장하며 SACL을 다루지 않습니다([Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)) |

#### 전제

- NTFS 절차는 볼륨이 NTFS 보안 스타일이고, Access Point의 파일 시스템 사용자가 WINDOWS인 것이 전제입니다. UNIX 스타일 볼륨과 UNIX 사용자의 권한은 모드 비트나 NFSv4 ACL로 판정됩니다([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)). UNIX 스타일의 절차와 측정은 LDAP, OIDC, NFSv4의 감사 ACE 소절에 있습니다
- SVM의 CIFS 서버가 워크그룹이거나 AD 가입 중 하나일 것. 다음 표의 차이가 있습니다
- SMB로 ACL을 붙이고 허가와 거부를 확인하기 위한 Windows 클라이언트가 1대 있을 것. 측정에서는 Windows Server 2022(t3.large)를 SSM 세션으로 조작했습니다
- ONTAP 관리 엔드포인트에 HTTPS로 도달할 수 있는 곳(파일 시스템의 VPC 안)과 파일 시스템 관리자의 자격 증명이 있을 것. 감사 설정과 ACL 되읽기에 사용합니다. 이 작업은 스택의 `OntapSecretArn`과는 별개이며, 관리자의 자격 증명을 스택의 시크릿에 넣을 이유가 되지 않습니다

| 항목 | 워크그룹의 CIFS 서버(로컬 사용자) | AD에 가입한 SVM(도메인 사용자) |
|---|---|---|
| Access Point의 WINDOWS 사용자 표기 | `<CIFS 서버 이름>\<사용자명>` | `<도메인>\<사용자명>` |
| 가져온 파일의 소유자 표시 | `<CIFS 서버 이름>\<사용자명>`, 그룹은 `<CIFS 서버 이름>\None` | `<도메인>\<사용자명>`, 그룹은 `Domain Users` |
| ACL에 사용자나 그룹을 추가 | Windows 클라이언트의 `icacls /grant`와 `Set-Acl`은 5가지 모두 변환 오류로 실패했다. .NET의 `SetAccessControl`에 SID를 직접 넘기자 통과했다 | `icacls`에 도메인 그룹 이름을 넘겨 통과했다 |
| 부서 단위의 권한 | 로컬 사용자를 한 명씩 ACL에 넣은 경우만 측정했다. 로컬 그룹은 측정하지 않았다 | AD 그룹(측정에서는 GrpA, GrpB)을 ACL에 넣었다 |
| ONTAP 감사의 `SubjectUserName`(S3 경로) | `Not Present`(SID만) | `Not Present`(SID만) |
| ONTAP 감사의 `SubjectUserName`(SMB 경로) | 해석된다 | 해석된다 |
| 도메인 컨트롤러에 대한 도달성 | 필요 없다 | 필요하다. 닿지 않으면 `InvalidBucketState`([배포와 운영의 전제 조건](#배포와-운영의-전제-조건)의 8) |

#### ACL과 감사의 설정 절차

측정에서 사용한 명령입니다. `<...>`는 자신의 환경의 값으로, 예시 도메인 `EXAMPLE`과 SVM 이름은 바꿔 읽습니다.

1. WINDOWS 사용자의 Access Point를 만듭니다(가져오기에 쓰는 것이 이미 있으면 필요 없음). 파일 시스템 사용자는 생성 후에 바꿀 수 없습니다. 같은 볼륨에 2번째 Access Point를 만들 수 있었습니다.

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<사용자명>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point 이름> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point 이름> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   `Lifecycle`이 `AVAILABLE`이 되면 별칭을 `AccessPointAlias`에 사용합니다.

2. 놓는 위치의 부모 디렉터리를 SMB로 만들고 먼저 ACL을 붙입니다. **Access Point의 사용자(또는 그 사용자를 포함한 그룹)를 이 ACL에 넣습니다.** 넣지 않으면 가져오기는 `AccessDenied`가 되고 아무것도 만들어지지 않습니다.

   AD에 가입한 SVM에서는 `icacls`에 그룹 이름을 넘깁니다. 관리에 쓰는 사용자도 ACL에 넣습니다. 넣지 않으면 그 사용자는 부모 아래를 나열할 수 없게 됩니다.

   ```powershell
   net use \\<SVM의 DNS 이름>\<공유 이름> * /user:EXAMPLE\<관리용 사용자>
   mkdir \\<SVM의 DNS 이름>\<공유 이름>\<부모>
   icacls \\<SVM의 DNS 이름>\<공유 이름>\<부모> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   워크그룹에서는 `icacls`와 `Set-Acl`이 로컬 사용자의 변환 오류로 실패했으므로, Windows PowerShell 5.1에서 DACL만 SID로 씁니다. 로컬 사용자의 SID는 ONTAP REST의 `/api/protocols/cifs/local-users`로 읽습니다. `SetAccessRuleProtection`으로 상속을 멈춘 뒤 바로 ACE를 추가합니다.

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<SVM의 DNS 이름>\<공유 이름>\<부모>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<Access Point 사용자의 SID>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. 가져옵니다. `CopyObject`를 직접 호출하는 경우와 `ingest` 상태 머신에 `targetPrefix`를 넘기는 경우 모두, 놓는 위치의 키는 `<부모>/...`로 합니다.

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <부모>/<키> --copy-source <원본 버킷>/<키>
   ```

   상태 머신에서는 입력에 `"targetPrefix": "<부모>/"`를 넣습니다. 놓는 위치는 `<targetPrefix><원본 키>`입니다.

4. SMB로 허가된 사용자와 허가되지 않은 사용자가 같은 파일을 열 수 있는지를 확인합니다. **두 사람의 연결은 서버 이름을 바꿔서 만듭니다.** 같은 서버 이름에서 자격 증명을 바꾸면 이전 연결이 이어집니다. 연결할 때마다 종료 코드를 확인합니다.

   ```powershell
   net use * /delete /y
   net use \\<SVM의 DNS 이름>\<공유 이름> * /user:EXAMPLE\<허가된 사용자>
   net use \\<SVM의 IP 주소>\<공유 이름> * /user:EXAMPLE\<허가되지 않은 사용자>
   Get-Content \\<SVM의 DNS 이름>\<공유 이름>\<부모>\<키>
   Get-Content \\<SVM의 IP 주소>\<공유 이름>\<부모>\<키>
   ```

5. ONTAP 감사를 활성화하고 부모에 SACL을 붙입니다. 로그의 저장 위치는 FSx의 API로 만든 별도 볼륨(측정에서는 5 GiB, 접합 경로는 `/audit_logs`)입니다. 다음 본문은 되읽은 설정에서 조립한 것이며, 실측에서 보낸 본문의 전문은 남기지 않았습니다.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<관리 엔드포인트>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 이름>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/protocols/audit?svm.name=<SVM 이름>&fields=*"
   ```

   되읽기에서 `enabled`, `events.file_operations`, `log_path`를 확인합니다. `events`에 `authorization_policy_change`를 넣자 `Unexpected argument`로 거부되었습니다.

   부모에 붙이는 SACL은 Everyone에 대한 성공 감사(읽기와 쓰기)를 `ContainerInherit`와 `ObjectInherit`로 붙입니다. 측정에서는 워크그룹은 SMB로 SACL을 쓰고, AD 가입은 ONTAP REST로 붙였습니다. SMB로 쓰는 사용자에게는 먼저 `SeSecurityPrivilege`를 부여합니다.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<관리 엔드포인트>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 이름>"}, "name": "<CIFS 서버 이름>\\<사용자명>", "privileges": ["sesecurityprivilege"]}'
   ```

   SACL의 되읽기는 `/api/protocols/file-security/permissions/<SVM의 UUID>/<접합 경로로 시작하는 경로를 URL 인코딩한 값>`입니다. ONTAP CLI(`vserver security file-directory ntfs sacl`)로 붙이는 방법은 측정하지 않았습니다.

6. CloudTrail에서 Access Point의 데이터 이벤트를 활성화합니다. 다음 명령은 CloudTrail 문서의 `resources.type` 값(`AWS::S3::AccessPoint`)으로 조립한 것이며, 이번 측정에서는 실행하지 않았습니다. 측정에서는 모든 Access Point를 대상으로 한 기존 trail과, 정해진 접두사로 시작하는 이름의 Access Point를 대상으로 한 trail을 사용했습니다.

   ```bash
   aws cloudtrail put-event-selectors --trail-name <trail 이름> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. ONTAP 감사 파일과 CloudTrail 로그를 읽고 키와 시각으로 대조합니다. ONTAP의 로그는 파일을 닫는 조작(ONTAP의 `rotate-log`에 해당하는 조작) 뒤에 읽을 수 있습니다. CloudTrail의 데이터 이벤트는 전달 대상 S3의 로그 파일에서 읽습니다.

#### 기대하는 결과

조건: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps), NTFS 스타일 볼륨. 워크그룹의 SVM과 AD에 가입한 SVM은 서로 다른 파일 시스템입니다. 항목마다 3회 이상(상태 머신의 통합 실행과 도메인 컨트롤러에 대한 도달 불능은 1회). 횟수와 각 환경의 결과는 "[권한과 감사의 확인 결과](#권한과-감사의-확인-결과)"에 있습니다.

| 확인할 항목 | 기대하는 결과 |
|---|---|
| 가져온 파일의 소유자와 ACL | 소유자는 Access Point의 WINDOWS 사용자. ACL은 부모에서 상속. `PutObject`와 같다. 암묵적으로 만들어진 디렉터리도 같다 |
| 부모의 ACL에 Access Point의 사용자가 없다 | `CopyObject`가 `AccessDenied`가 되고, 파일도 디렉터리도 만들어지지 않는다 |
| SMB에서의 허가와 거부 | 허가된 사용자는 읽기와 추가 쓰기가 되고, 허가되지 않은 사용자는 읽기, 추가 쓰기, 목록이 거부된다 |
| ONTAP 감사(S3 경로) | SACL이 있는 부모 아래에서 `CopyObject`가 4656(Create Object), `Source=HTTP`, 사용자는 SID뿐(이름은 `Not Present`). `GetObject`는 4663(Read Object). `CopyObject`와 `PutObject`를 구별하는 필드는 없다. SACL이 없는 부모 아래는 0건 |
| ONTAP 감사(SMB 경로) | `Source=CIFS`, 사용자 이름이 해석된다 |
| CloudTrail의 데이터 이벤트 | `CopyObject`의 호출자(`userIdentity`), 놓는 위치의 키, 복사 원본의 버킷과 키(`x-amz-copy-source`)를 읽을 수 있다. 파일 시스템 쪽 사용자는 나오지 않는다 |
| POSIX 메타데이터(`file-owner` 등)가 붙은 객체 | 오류가 되지 않고, 소유자, ACL, 갱신 시각에는 반영되지 않는다. `HeadObject`는 넘긴 값을 반환한다 |

#### 실패했을 때의 보는 법

| 증상 | 확인한 것 | 보는 법과 대처 |
|---|---|---|
| `CopyObject`가 `AccessDenied`, 놓는 위치에 아무것도 만들어지지 않는다 | 부모의 ACL이 Access Point의 사용자를 포함하지 않는 구성에서, 워크그룹은 6/6, AD 가입은 7/7이 거부되었다 | 부모의 DACL을 `icacls`나 ONTAP REST로 읽고 Access Point 사용자나 그 그룹의 ACE를 확인한다. 추가한 뒤 다시 가져온다 |
| Access Point 조작이 `InvalidBucketState`(AD 가입) | 도메인 컨트롤러의 보안 그룹의 인바운드 규칙을 전부 삭제한 1회의 측정에서, 65초 후부터 `CopyObject`와 `PutObject`가 실패했다 | 도메인 컨트롤러로의 경로(보안 그룹)를 되돌린다. `HeadBucket`의 성공은 도달성의 증거가 되지 않는다. 규칙을 되돌린 뒤에도 실패가 약 18분까지 간헐적으로 이어졌다(1회 관측) |
| `icacls /grant`나 `Set-Acl`이 "No mapping between account names and security IDs", "Some or all identity references could not be translated"(워크그룹) | 로컬 사용자의 SID를 클라이언트가 변환하지 못했다고 생각한다(미확인). SID를 직접 써도 같았다 | 절차 2의 .NET `SetAccessControl`로 DACL만 쓴다 |
| `icacls /inheritance:r` 뒤에 소유자도 하위를 만들 수 없다 | 3개의 부모에서 재현했다 | 상속을 멈추는 것과 같은 조작에서 자신의 ACE를 추가한다 |
| 허가되지 않은 사용자의 읽기가 성공한 것처럼 보인다 | 같은 서버 이름에 대한 이전 연결이 남아 있었거나, 연결의 실패를 보지 않았다(1회) | `net use * /delete /y` 뒤에, 서버를 DNS 이름과 IP 주소로 구분해 쓰고, 연결의 종료 코드를 확인해 다시 측정한다 |
| 관리에 쓰는 사용자가 부모의 목록도 `icacls`도 할 수 없다(AD 가입) | 부모의 ACL에 넣지 않은 디렉터리의 관리자 사용자는 Domain Admins의 멤버가 아니며, SVM의 스토리지 관리자로 취급되지 않았다 | 관리에 쓰는 사용자도 부모의 ACL에 넣는다 |
| SMB의 목록이 거부가 아니라 "예기치 않은 네트워크 오류"가 된다(AD 가입) | 허가되지 않은 사용자의 목록 3회 중 1회 | 원인은 확인하지 않았다. 거부와 마찬가지로 부모의 ACL을 읽어 확인한다 |
| ONTAP 감사에 기록이 없다 | SACL이 없는 부모 아래는 0건. 로그는 닫기 전에는 읽을 수 없다 | 부모에 SACL이 있는지, 감사가 `enabled`인지 되읽고, 로그를 닫은 뒤에 읽는다 |

#### LDAP의 UNIX 사용자를 Access Point의 파일 시스템 사용자로 하는 절차

UNIX 보안 스타일 볼륨의 Access Point는 파일 시스템 사용자(UNIX)를 이름으로 받고, ONTAP이 그 이름을 UID와 GID로 해석합니다. 해석은 SVM의 name service switch(ns-switch) 설정으로 정해지며, `passwd`와 `group` 양쪽에 `files`(ONTAP의 로컬 UNIX 사용자와 UNIX 그룹)나 `ldap` 등 유효한 source가 필요합니다([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), 2026-12-09 확인). `UnixUser` 항목은 이름뿐이며, UID와 GID를 넘기는 항목은 없습니다([OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html), 2026-12-09 확인). LDAP의 UNIX 사용자를 사용하면, 가져온 파일의 소유자를 LDAP의 `uidNumber`와 `gidNumber`로 할 수 있습니다.

다음 명령은 측정에서 사용한 것입니다. `<...>`는 자신의 환경 값으로 바꿔 읽습니다. ONTAP REST는 파일 시스템의 관리 엔드포인트에 `fsxadmin`으로 호출합니다. 요청의 본문은 다시 읽은 설정으로 조립한 것이며, 실측에서 보낸 본문의 전문은 남기지 않았습니다. LDAP 서버는 같은 VPC의 OpenLDAP 2.6.10(Ubuntu 24.04)이며, 포트 389, 평문, 익명 읽기입니다. 389는 FSx for ONTAP의 보안 그룹에서 허용합니다. LDAPS, STARTTLS, 바인드 있음은 측정하지 않았습니다(이유: 시간).

1. SVM의 LDAP 클라이언트 구성을 RFC 2307 스키마로 만듭니다. `schema`는 ONTAP의 기본 스키마 이름 `RFC-2307`(대문자, 하이픈)로 넘깁니다. `rfc_2307`은 ONTAP이 스키마 이름으로 받아들이지 않고 코드 4915203으로 거부했습니다(1회).

      ```bash
   curl -sk --user fsxadmin -X POST "https://<관리 엔드포인트>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 이름>"}, "servers": ["<LDAP 서버의 IP 주소>"], "schema": "RFC-2307", "base_dn": "<베이스 DN>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/name-services/ldap?svm.name=<SVM 이름>&fields=*"
   ```

2. ns-switch의 `passwd`와 `group`을 `files,ldap`로 합니다. PATCH는 비동기 작업을 반환하므로 다시 읽어서 확인합니다.

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<관리 엔드포인트>/api/svm/svms/<SVM의 UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/svm/svms/<SVM의 UUID>?fields=nsswitch"
   ```

3. LDAP에 있는 이름을 `UnixUser`에 지정하여 Access Point를 만듭니다. 생성 API는 사용자를 해석할 수 있었는지와 관계없이 `CREATING`을 반환합니다. `describe-s3-access-point-attachments`로 `AVAILABLE` 또는 `FAILED`가 될 때까지 기다립니다. 측정에서는 12~45초였습니다.

      ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<LDAP에 있는 사용자 이름>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Access Point 이름> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Access Point 이름> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. 가져옵니다(`CopyObject` 또는 상태 머신의 `targetPrefix`). 파일의 소유자는 NFS로 마운트하여 `ls -ln`으로 숫자를 읽습니다. ID 도메인의 대응을 설정하지 않은 환경에서는 NFSv4.1의 소유자가 어느 사용자든 65534로 표시되었으므로, 소유자의 확인은 NFSv3으로 합니다(아래 표).

      ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <키> --copy-source <원본 버킷>/<키>
   sudo mount -t nfs -o vers=3 <SVM의 NFS 엔드포인트>:/<접합 경로> /mnt/v3
   ls -ln /mnt/v3/<키>
   ```

   SVM의 unix-user 캐시 설정은 다음 명령으로 읽습니다. 측정에서는 `ttl`을 기본값 `P1D`와 `PT1M`의 2가지로 했습니다(`PT1M`일 때 다시 읽은 값은 `ttl`과 `negative_ttl`이 모두 `PT1M`).

      ```bash
   curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/name-services/cache/unix-user/settings/<SVM의 UUID>"
   ```

#### LDAP 사용자에서 기대하는 결과

조건: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps), UNIX 보안 스타일 볼륨. LDAP의 사용자는 `ldapuser1`(uid 20001, 주 그룹 gid 20100)과 `ldapuser2`(uid 20002, 주 그룹 gid 20200)입니다. 그룹 `ldapgrp`(gid 20100)의 멤버는 `ldapuser1`뿐입니다. 횟수와 각 조건은 [LDAP, OIDC, UNIX의 감사, 복원 대기의 확인 결과](#ldap-oidc-unix의-감사-복원-대기의-확인-결과)에 있습니다.

| 확인할 항목 | 기대하는 결과 |
|---|---|
| LDAP에만 있는 사용자로 Access Point를 만든다 | `AVAILABLE`(3/3). LDAP 설정 전(1/1), ns-switch에서 `ldap`를 뺀 상태(3/3), LDAP에도 로컬에도 없는 이름(3/3), 숫자 UID를 이름으로 한 경우(3/3)는 `FAILED`. API 호출은 성공하고, 39~45초 후에 `FAILED`가 된다 |
| 가져온 파일의 소유자(NFSv3) | uid는 LDAP의 `uidNumber`, gid는 LDAP의 `gidNumber`(사용자의 주 그룹), 모드 644. `ldapuser1`은 20001:20100, `ldapuser2`는 20002:20200. `CopyObject`와 `PutObject`가 같다(각 Access Point에서 3회씩). 그룹의 `memberUid`는 사용되지 않는다 |
| 같은 파일의 소유자(NFSv4.1) | LDAP의 사용자도 로컬 UNIX 사용자(대조)도 uid 65534, gid 65534(`nobody`). NFSv3에서는 숫자로 읽을 수 있다. ID 도메인의 대응을 설정한 경우는 측정하지 않았다 |
| 모드 640 파일의 읽기(소유자 20001, 그룹 20100) | uid 20001, gid 20100(소유자와 그룹이 맞는 쪽)은 NFSv3에서 3/3 읽힌다. uid 20002, gid 20200은 3/3 `Permission denied`. NFSv4.1도 같다(각 1회). S3에서는 `ldapuser1`의 Access Point의 `GetObject`는 3/3 성공, `ldapuser2`의 Access Point는 3/3 `AccessDenied` |
| LDAP 서버의 정지(`slapd`를 정지하고 포트 389를 닫았다) | 해석된 사용자의 Access Point는 `AVAILABLE`인 채이며, `CopyObject`와 `PutObject`가 계속 성공한다. `ttl=P1D`에서 5분 8초에 28/28, `ttl=PT1M`에서 32분 25초에 96/96. 정지 중에 해석된 이름으로 Access Point를 만들면 `AVAILABLE`(3/3), 한 번도 해석하지 않은 이름이면 `FAILED`(1/1). 6시간 0분 7초의 정지(`ttl=PT1M`, 1회)에서는 기존 Access Point 6개에 대한 `CopyObject`가 150/150 성공했고 `MISCONFIGURED`는 나오지 않았다. 정지 중의 생성은 해석된 `ldapuser1`이 3/3 `AVAILABLE`, 한 번도 해석하지 않은 `ldapuser9`가 3/3 `FAILED` |
| LDAP의 `uidNumber` 변경 | 반영되지 않는다. 기존 Access Point의 `PutObject`, 새 Access Point의 `PutObject`, ONTAP의 `unix-user` 캐시를 지운 뒤에 만든 Access Point의 `PutObject`는, 기본 `ttl`(`P1D`)에서도 `PT1M`에서도 각 3/3이 변경 전 uid의 파일을 만들었다. 그 사용자 이름의 Access Point를 모두 삭제하고 다시 만들면 변경 후의 uid(1/1). 첫 1개만 삭제하고 나머지를 남기면 변경 전의 uid(1/1) |

이 결과에서 다음을 전제로 합니다.

- 사용자는 이름으로 넘깁니다. 숫자 UID를 이름 칸에 넘겼을 때의 취급은 확인한 범위의 문서(API 레퍼런스와 사용자 가이드)에는 보이지 않았고, 실기에서는 3/3이 `FAILED`였습니다.
- 확인한 UID와 GID는 요청마다 LDAP를 조회하지 않습니다. 관측: LDAP의 `uidNumber`를 바꿔도 기존 Access Point도, 캐시를 지운 뒤에 만든 새 Access Point도 변경 전 uid 그대로였습니다(각 3/3). ONTAP 자신의 LDAP 조회(`getpwbyname`에 해당)는 변경 후의 uid를 반환했습니다. 사양의 기술: `unix-user` 캐시는 `ttl`의 기본값이 24시간이고 `user-by-name`의 삭제로 지워집니다([settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html), 확인 2026-12-09). AWS 페이지는 uid를 언제 정하는지(생성 시인지, 요청마다인지) 쓰지 않습니다(사양에 기술 없음. 확인 2026-12-10, 찾은 범위: Troubleshooting S3 access point issues, OntapFileSystemIdentity). 판단: 오래된 uid를 보유한 층은 `unix-user` 캐시의 바깥에 있으며, 그 이름은 모릅니다. "같은 사용자 이름의 Access Point가 1개라도 남아 있으면 처음 확인한 uid가 사용된다"는 가설을 세웠지만, 각 1회의 관측에서 세운 것이며 기구는 확인하지 않았습니다. 다음 수: `uidNumber`를 바꾸는 운용에서는 그 사용자의 Access Point를 모두 삭제하고 다시 만들며, `ls -ln`(실제 파일)과 `vserver services access-check authentication show-creds -node <노드> -vserver <SVM> -unix-user-name <이름> -show-partial-unix-creds true`(ONTAP의 확인) 양쪽으로 확인합니다. 캐시 삭제나 `ttl` 단축으로 반영된다고 쓰지 마십시오. 자세한 내용은 [Adoption Playbook의 노트](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) (EN)에 있습니다
- 6시간보다 긴 정지의 동작은 측정하지 않았습니다. 6시간 0분 7초의 정지(`ttl=PT1M`, 1회)에서도 기존 Access Point는 `MISCONFIGURED`가 되지 않았습니다. `aws fsx describe-s3-access-point-attachments`의 `Lifecycle`과 `LifecycleTransitionReason`을 정기적으로 읽습니다.

#### LDAP의 Access Point가 FAILED가 될 때의 보는 법

| 증상 | 확인한 것 | 보는 법과 대처 |
|---|---|---|
| 생성의 약 40초 후에 `Lifecycle=FAILED`, `LifecycleTransitionReason.Message`가 `Failed to lookup the provided user in ONTAP.` | LDAP 설정 전, LDAP에도 로컬에도 없는 이름, 숫자 UID, ns-switch에서 `ldap`를 뺀 상태의 합계 10회가 모두 이 형태 | 순서대로 확인한다. (1) 이름이 LDAP에 있는지(`ldapsearch`). (2) SVM의 LDAP 구성을 읽는다(절차 1의 다시 읽기). (3) ns-switch의 `passwd`와 `group` 양쪽에 `ldap`가 있는지. (4) 이름을 문자열로 넘기고 있는지. 고친 뒤에는 `FAILED`인 Access Point를 `aws fsx detach-and-delete-s3-access-point --name <이름>`으로 지우고 다시 만든다(`FAILED`인 것은 목록에 남는다) |
| `LifecycleTransitionReason`의 `OntapError`가 비어 있다 | `FAILED` 어느 것이든 비어 있고 `Message`만 들어 있었다 | API 레퍼런스에 있는 `OntapError` 항목은 이 실패에서는 비어 있었다. `Message`를 읽는다 |
| ONTAP에서 이름 해석을 확인하고 싶지만 `show-creds`가 `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds`가 `405`, `cluster/nodes`가 0건(`fsxadmin`의 REST, 1회) | 첫 1회는 `405`여서 REST로는 확인하지 못했다. 2026-12-10의 측정에서는 `-node`, `-vserver`, `-unix-user-name`을 붙인 `show-creds`가 REST의 private CLI에서 `200`을 반환했다(각 1회. 호출 형식의 차이가 원인인지는 확인하지 않았다). Access Point 생성의 성공 여부로도 확인할 수 있다 |
| ns-switch를 `files,ldap`로 되돌린 직후 | 70초 후의 생성이 3/3 `AVAILABLE` | 되돌린 뒤, 기다리지 않고 만들 수 있었다 |
| LDAP이 멈춰 있는 동안의 생성 | 해석된 이름은 `AVAILABLE`(3/3), 한 번도 해석하지 않은 이름은 `FAILED`(1/1) | LDAP을 되돌린 뒤에 만든다 |

#### LDAP의 TLS 설정과 확인 방법

LDAP 서버와의 통신을 TLS로 할 때의 판단입니다. 2026-12-10의 측정(ONTAP 9.19.1P4D3, ap-northeast-1, 1세대 `SINGLE_AZ_1`, OpenLDAP 2.6.10의 LDAP 서버 1대, 자체 서명 CA, 케이스마다 3회, LDAP는 익명 읽기)의 요점입니다. 케이스별 서버 로그와 설정은 [Adoption Playbook의 노트](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) (EN)에 있습니다.

| 케이스 | ONTAP의 LDAP 설정과 서버의 인증서 | Access Point 생성(3회) |
|---|---|---|
| 평문(대조) | 포트 389, TLS 없음 | 3/3 `AVAILABLE` |
| STARTTLS | 포트 389. 서버의 CA를 SVM에 넣고 인증서의 SAN에 서버의 IP가 있음 | 3/3 `AVAILABLE`(서버 로그에 `STARTTLS`와 `TLS established`) |
| LDAPS | 포트 636(`ldaps_enabled`), 같은 인증서 | 3/3 `AVAILABLE` |
| SVM에 넣지 않은 CA가 서명한 인증서(STARTTLS와 LDAPS 각 3회) | 위와 같음 | 6/6 `FAILED` |
| 인증서의 CN과 SAN이 서버의 IP와 맞지 않음(STARTTLS와 LDAPS 각 3회) | 위와 같음 | 6/6 `FAILED` |
| 서버가 TLS를 갖고 있지 않음(STARTTLS) | `slapd`가 STARTTLS에 `Protocol error (2)`를 반환 | 3/3 `FAILED` |

- 관측: `FAILED`의 문구는 원인이 무엇이든 모두 `Failed to lookup the provided user in ONTAP`이었습니다(15/15). 원인은 ONTAP의 LDAP 상태(`GET /api/name-services/ldap/{svm.uuid}?fields=status`)에 나타났고, CA의 불일치는 `certificate verify failed (unable to get local issuer certificate)`, 주소의 불일치는 `hostname (<IP>) does not match CN`으로 나왔습니다. ONTAP은 LDAP 설정을 `PATCH`한 시점에 접속을 검증하여 인증서가 올바르지 않으면 `400`(`Certificate verification failed`)으로 거부했습니다. `skip_config_validation=true`를 붙이면 설정할 수 있었고 상태는 `down`이 되었습니다. 인증서가 올바르지 않을 때 평문으로 돌아가는 일은 없었습니다. STARTTLS에서 포트를 636으로 하는 `PATCH`는 `400`(`Cannot use port "636" when "ldaps_enabled" is "false"`)으로 거부되었습니다
- 사양의 기술: STARTTLS는 LDAP 서버의 자체 서명 루트 CA 인증서의 설치가 필요하고, 포트는 기본값 389 그대로 둡니다([Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html), 확인 2026-12-10). REST의 항목은 [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html)에 있습니다(확인 2026-12-10). LDAPS 절차의 페이지는 읽지 않았습니다
- 판단: 알 수 있는 것: 자체 서명 CA를 SVM에 넣고, 서버의 인증서가 그 CA의 서명이며, 서버의 주소가 CN이나 SAN과 맞으면 STARTTLS와 LDAPS는 동작합니다. CA의 불일치, 주소의 불일치, 서버에 TLS가 없는 경우는 Access Point를 만들 수 없습니다. 알 수 없는 것: 인증서의 기한 만료(이유: 기술적으로 어렵다. OpenSSL 3.0의 `x509 -req`로 과거 기한의 인증서를 만들 수 없다), LDAP 서버가 여러 대일 때, LDAPS 절차의 사양(이유: 시간)
- 다음 수: `servers`에 IP를 쓰면 인증서의 SAN에 같은 IP를 넣습니다. LDAP 설정을 바꾸면 Access Point를 만들기 전에 `GET /api/name-services/ldap/{svm.uuid}?fields=status`를 읽어 상태가 `down`인 채로 남아 있지 않은지 확인합니다. STARTTLS에서는 포트를 바꾸지 않습니다

#### AD에 가입한 SVM에서 가져오기의 판단

2026-12-09부터 2026-12-10(UTC)의 측정입니다. ONTAP 9.19.1P4D3, ap-northeast-1, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps), AWS Managed Microsoft AD에 가입한 SVM(NFS v4.1과 감사를 활성화), 가져오기는 `MapConcurrency=4`, `ApprovalSigning` 있음. 자세한 내용은 [Adoption Playbook의 노트](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) (EN)에 있습니다.

- 소유자, ACL, 감사(NTFS 스타일 볼륨, WINDOWS의 Access Point): 5건의 가져오기를 3회 했고 3/3이 `INGEST_VERIFIED`였으며, 가져온 15건 모두 소유자는 Access Point의 도메인 사용자, ACL은 부모로부터의 상속이었습니다. SMB의 허용과 거부는 9회 중 9회가 기대대로(가져오기 사용자와 같은 `authorized`는 허용, `denied`와 Administrators가 아닌 `Admin`은 거부)였습니다. ONTAP의 감사는 `Source=HTTP`의 4656과 4663이며 주체는 SID뿐(`SubjectUserName`은 `Not Present`)이었습니다
- AD 도메인 사용자의 이름을 UNIX Access Point의 사용자로 한다
  - 관측: `AVDGOVK\authorized`와 `authorized`로 생성이 `FAILED`였습니다. `win_unix`의 매핑이 있어도 같습니다. SVM의 files에 같은 이름의 UNIX 사용자를 추가하면 `AVAILABLE`이 되었고, 파일의 소유자는 ONTAP REST에서 uid 21001, gid 1000, 모드 644였습니다(4건 중 2건씩 같은 값)
  - 사양의 기술: `UnixUser`는 ONTAP의 ns-switch의 passwd와 group(files, ldap)에서 uid와 gid로 확인할 수 있어야 합니다. 이름 매핑은 쓰여 있지 않습니다([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), 확인 2026-12-10. 찾은 범위: 같은 페이지, `create-access-points.html`, `s3-ap-manage-access-fsxn.html`)
  - 판단: `UnixUser`의 확인은 passwd와 group뿐이며 `win_unix`는 사용되지 않습니다. UNIX Access Point에 AD의 사용자를 쓰려면 SVM의 files나 LDAP에 UNIX 사용자가 필요합니다. 횟수는 `AVDGOVK\authorized`와 `authorized`가 각 1회, `denied`가 3회이고, UNIX 사용자를 추가한 뒤에는 Access Point 1개를 1회 만들었을 뿐입니다
  - 다음 수: UNIX 스타일 볼륨의 Access Point에는 먼저 `vserver services name-service unix-user create`(또는 LDAP)로 uid와 gid를 정한 다음 만듭니다. AD의 SID와의 대응이 필요하면 NTFS 스타일 볼륨과 WINDOWS의 Access Point를 사용합니다
- NFS 클라이언트에 소유자가 `65534`로 표시된다
  - 관측: ONTAP REST는 uid 20001(대조)과 21001을 반환했지만, NFSv4의 클라이언트는 대조를 `65534 65534`, `authorized`를 `21001 65534`로 표시했습니다. 클라이언트에는 같은 이름의 사용자와 그룹이 없습니다
  - 사양의 기술: ONTAP은 NFSv4의 소유자를 이름으로 전달하며, ID 도메인은 NIS 도메인, 없으면 DNS 도메인입니다([Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html), 확인 2026-12-10)
  - 판단: 표시의 차이는 클라이언트에서 NFSv4의 이름 확인이 실패했기 때문이라고 봅니다(추측). 파일의 소유자 자체는 ONTAP의 값이 맞습니다. 다만 `idmapd.conf`의 `Domain`은 미설정이었고, 도메인의 일치는 확인하지 않았습니다
  - 다음 수: uid의 비교는 ONTAP REST나 `sec=sys`의 NFSv3로 합니다. NFSv4에서 이름을 일치시키려면 클라이언트에 같은 이름의 사용자와 그룹을 만듭니다
- Kerberos의 NFS(`krb5`, `krb5i`, `krb5p`)에서 티켓을 지워도 마운트를 사용할 수 있다
  - 관측: 가져온 파일은 `authorized`가 3가지 방식 모두에서 읽기, 목록, 생성에 성공했고, `denied`는 `krb5`에서 생성이 `Permission denied`(3/3)였습니다. 티켓 없이 새로 마운트하면 `authorized`도 `Permission denied`(3/3)였습니다. 마운트를 유지한 채 `kdestroy`하면 읽기도 생성도 성공했습니다(3회). 가져오기(`Source=HTTP`)에는 Kerberos의 로그온(4624)이 따르지 않습니다. NFSv4의 Kerberos 로그온은 감사에 나오지 않았습니다
  - 사양의 기술: RPCSEC_GSS의 보안 컨텍스트는 자격 증명으로 확립하는, 양쪽 끝이 공유하는 상태입니다([rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html), 확인 2026-12-10). 컨텍스트의 유효 기간과 티켓 삭제의 관계는 이 man에 쓰여 있지 않습니다
  - 판단: 확립된 컨텍스트가 계속 사용되었다고 생각합니다(미확인. 컨텍스트의 기한이 끝날 때까지 기다리지 않았습니다). 티켓의 만료나 삭제로 사용 중인 마운트의 접근이 곧바로 멈추리라고는 할 수 없습니다
  - 다음 수: 만료로 멈추고 싶을 때는 마운트를 해제합니다. 티켓의 유효 기간(기본 10시간)이 지날 때까지 기다리는 측정은 하지 않았습니다(이유: 시간)
- NTFS 스타일 볼륨을 `sec=sys`의 NFS로 마운트하면 `access denied by server`가 될 수 있다
  - 관측: `sec=sys`의 마운트가 2회 실패하고 3회째에 성공했습니다. 그 사이에 export policy의 rule, NFS의 자격 증명 캐시, root의 `unix_win` 매핑(`root`에서 머신 계정)을 차례로 바꿨습니다
  - 사양의 기술: NFS의 Kerberos 요건 페이지(확인 2026-12-10)에는 NTFS 스타일 볼륨에서 UNIX 사용자를 Windows 사용자로 연결하는 매핑이 필요하다는 기술이 없습니다
  - 판단: 원인은 root의 `unix_win`, export policy의 rule, 캐시 중 하나이며, 바꾼 조건이 3개라서 분리하지 못했습니다. root의 `unix_win`이 원인이라고 생각합니다(미확인)
  - 다음 수: NTFS 스타일 볼륨을 NFS로 쓰는 절차에는 root와 각 UNIX 사용자의 `unix_win`을 먼저 둡니다. 분리하려면 root의 `unix_win`만 제거하고 마운트가 다시 실패하는지 3회 측정합니다(이 측정에서는 하지 않았습니다)
- 상속을 끊은 부모 아래에 1,000건
  - 관측: `icacls /inheritance:r`로 상속을 끊은 부모(`authorized`, `GrpA`, Administrators, SYSTEM만) 아래에 1 KiB의 오브젝트 1,000건을 가져왔습니다. 4회 모두 1,000/1,000 `INGEST_VERIFIED`였고, 전체 파일의 ACL은 4개 주체뿐이며 Everyone을 포함하지 않았습니다(볼륨의 기본값을 상속하는 대조 부모에서는 1,000건 모두 Everyone 풀 컨트롤). 소요는 단독 2회가 705.5초와 669.0초, 다른 실행과 동시에 돌린 3회가 642.5초, 1,027.1초, 637.4초(대조 부모)였습니다. Lambda의 실패와 스로틀은 0입니다
  - 사양의 기술: 가져오기의 병렬도는 `MapConcurrency`(이번에는 4)입니다. 1건당 소요의 보증은 AWS의 공개 문서에 없습니다(찾은 범위: 이 패턴의 README뿐. AWS 문서는 검색하지 않았습니다)
  - 판단: 동시에 돌린 3회 중 1,027.1초만 느렸고, 원인은 특정하지 못했습니다. 1회의 소요 시간은 일반화하지 않습니다
  - 다음 수: 시간의 추정은 단독 실행(1,000건에서 669~705초, `MapConcurrency=4`)을 사용하고, 병렬로 돌릴 때는 따로 측정합니다

#### 호출 측을 OIDC의 ID로 하는 구성

호출 측(`CopyObject` 등을 호출하는 주체)을 IAM의 사용자나 역할이 아니라 외부 OIDC IdP의 ID로 하는 구성입니다. 측정에서는 Amazon Cognito의 사용자 풀을 IdP로 했습니다. IAM에 OIDC 공급자를 등록하고, 역할의 신뢰 정책에서 `sts:AssumeRoleWithWebIdentity`를 허용합니다. 맡은 역할이 Access Point의 정책과 IAM의 정책으로 인가됩니다. 파일 시스템 측의 인가는 OIDC의 ID가 아니라 Access Point의 파일 시스템 사용자입니다.

1. IAM에 OIDC 공급자를 등록합니다. issuer는 `https://cognito-idp.<리전>.amazonaws.com/<사용자 풀 ID>`, 클라이언트 ID는 Cognito의 앱 클라이언트 ID입니다. 다음 명령은 IAM 문서의 형태로 쓴 것이며, 측정에서 실행한 인수의 전문은 남기지 않았습니다.

      ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<리전>.amazonaws.com/<사용자 풀 ID> \
     --client-id-list <앱 클라이언트 ID>
   ```

2. 역할의 신뢰 정책에 `aud`와 `sub`의 조건을 씁니다. `<ISS>`는 issuer에서 `https://`를 뺀 `cognito-idp.<리전>.amazonaws.com/<사용자 풀 ID>`입니다.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<계정 ID>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<앱 클라이언트 ID>", "<ISS>:sub": "<허용하는 사용자의 sub>"}}
     }]
   }
   ```

   IAM의 OIDC 기본 조건 키는 `amr`, `aud`, `email`, `oaud`, `sub`입니다([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), 2026-12-09 확인). 그룹으로 좁히려고 `<ISS>:cognito:groups`와 `<ISS>:groups`를 조건에 쓰면, `create-role`이 `MalformedPolicyDocument: Conditions must be prefaced by a vendor.`로 거부했습니다(2회). 측정에서는 `sub`로 좁혔습니다. 그룹으로 좁히는 구성(Cognito의 Pre token generation Lambda가 그룹 이름을 `principal_tags`에 넣는다)은 "[OIDC의 그룹 필터링, 토큰의 만료, SAML](#oidc의-그룹-필터링-토큰의-만료-saml)"에 있습니다. 사용자 풀 쪽에서 그룹마다 앱 클라이언트(`aud`)를 나누는 설계는 측정하지 않았습니다(이유: 범위 밖).

3. Access Point의 정책에서 역할을 이름으로 허용하고, 그 밖은 거부합니다. 관리에 쓰는 역할은 예외에 넣습니다. 정책은 `aws s3control put-access-point-policy --account-id <12자리> --name <Access Point 이름> --policy file://ap-policy.json`으로 붙입니다.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<계정 ID>:role/<OIDC용 역할>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<리전>:<계정 ID>:accesspoint/<Access Point 이름>", "arn:aws:s3:<리전>:<계정 ID>:accesspoint/<Access Point 이름>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<리전>:<계정 ID>:accesspoint/<Access Point 이름>", "arn:aws:s3:<리전>:<계정 ID>:accesspoint/<Access Point 이름>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<계정 ID>:role/<OIDC용 역할>", "arn:aws:iam::<계정 ID>:role/<관리용 역할>"]}}}
     ]
   }
   ```

4. IdP가 발급한 ID 토큰으로 역할을 맡아 호출합니다. 토큰은 파일에 저장하지 않거나 사용한 뒤에 지웁니다.

      ```bash
   aws sts assume-role-with-web-identity --role-arn <OIDC용 역할의 ARN> --role-session-name <사용자별 이름> --web-identity-token file://<토큰 파일>
   ```

   반환된 임시 자격 증명으로 `aws s3api copy-object`를 호출합니다. 사용자를 구별하려면 역할이 아니라 세션 이름(`roleSessionName`)과 `sub`를 사용합니다.

측정 결과입니다. 조건은 ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, UNIX 스타일 볼륨, Access Point의 사용자는 ONTAP의 로컬 UNIX 사용자(uid 30001, gid 30100)입니다.

| 확인할 항목 | 기대하는 결과 |
|---|---|
| 허용된 사용자의 토큰으로 역할을 맡아 `CopyObject` | 맡기 3/3 성공, `CopyObject` 3/3 성공 |
| 허용되지 않은 사용자의 토큰으로 역할을 맡기 | 3/3 `AccessDenied`(`Not authorized to perform sts:AssumeRoleWithWebIdentity`). 신뢰의 `sub`가 다른 역할을 허용된 사용자가 맡는 대조도 `AccessDenied`(1/1) |
| Access Point의 정책으로 다른 역할을 거부 | 허용한 역할은 3/3 성공. 맡기는 성공하지만 정책이 허용하지 않는 역할은 3/3 `AccessDenied`(CloudTrail의 `errorMessage`는 `with an explicit deny in a resource-based policy`)이며 파일은 만들어지지 않는다. 예외로 한 관리용 SSO 역할은 3/3 성공 |
| CloudTrail의 관리 이벤트(`AssumeRoleWithWebIdentity`) | `userIdentity.type`은 `WebIdentityUser`. `identityProvider`(issuer), `userName`(`sub`), `principalId`, `responseElements`의 `subjectFromWebIdentityToken`, `provider`, `audience`, `requestParameters.roleArn`, `roleSessionName`에 OIDC의 ID가 남는다(성공 11건) |
| CloudTrail의 데이터 이벤트(`CopyObject`, `GetObject`) | `userIdentity.type`은 `AssumedRole`(`WebIdentityUser`가 아님). 역할의 ARN에 세션 이름이 붙고, OIDC의 ID는 `sessionContext.webIdFederationData`의 `federatedProvider`와 `attributes`(`<ISS>:amr`, `:aud`, `:sub`)에 남는다. `CopyObject` 1회마다 `AWS Internal`의 `GetObject`가 1건 붙는다 |
| 실패한 `AssumeRoleWithWebIdentity` | 사용한 trail에 0건(`lookup-events`로도 0건). 실패한 것은 4회. trail에 나오지 않는 이유는 확인하지 않았다 |
| 파일 측(소유자와 ONTAP의 감사) | OIDC 6회와 SSO 6회의 생성이 모두 uid 30001, gid 30100, ONTAP의 감사는 `Source=HTTP`, `uid=30001 gid=30100`의 12건. OIDC의 `sub`, 역할, 세션 이름은 파일에도 감사에도 나오지 않는다 |

"누가" 호출했는지는 CloudTrail에, "어느 파일의 ID로" 만들어졌는지는 ONTAP의 감사에 남으므로, 키와 시각으로 대조합니다. CloudTrail의 기록에 쓴 trail은 이 세션이 만든 것이 아닌 기존 trail이었습니다.

S3 Access Grants로 OIDC의 ID에 권한을 건네는 구성도 시도했습니다. S3 Access Grants의 문서가 위치로 드는 것은 기본의 `s3://`, 버킷, 버킷 안의 접두사입니다([concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html), [locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html), 2026-12-09 확인). FSx for ONTAP의 문서가 Access Point의 인가로 드는 것은 호출자의 IAM 정책, Access Point의 정책, VPC 엔드포인트의 정책, SCP, 파일 시스템 사용자입니다([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html), 2026-12-09 확인). 실측에서는 범용 버킷의 접두사에 대한 grant는 만들 수 있었고, `GetDataAccess`가 `s3://<버킷>/t5/*`를 반환했습니다(대조). FSx for ONTAP의 Access Point를 대상으로 한 grant는, 별칭을 버킷으로 지정하면 `InvalidAccessGrant`(요청한 S3 버킷을 찾을 수 없다는 취지의 메시지), Access Point의 ARN 형태에서는 `InvalidAccessGrant: The specified Access Grant is invalid`로 만들 수 없었습니다(각 1회). 그래서 호출 측의 제한은 Access Point의 정책과 IAM의 역할로 합니다. 위치를 등록하는 역할의 신뢰 정책에는 `aws:SourceArn`과 `aws:SourceAccount`의 조건이 필요했습니다(추가하기 전에는 `InvalidIamRole`, 1회).

#### OIDC의 그룹 필터링, 토큰의 만료, SAML

2026-12-10의 측정입니다. OIDC는 Amazon Cognito 사용자 풀(Essentials, Pre token generation Lambda의 `V2_0`), SAML은 EC2 위의 Keycloak 26.8.2(`start-dev`)를 IdP로 했습니다. Access Point의 사용자는 ONTAP의 로컬 UNIX 사용자(uid 30001, gid 30100)입니다. 자세한 내용은 Adoption Playbook의 노트 [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) (EN)와 [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) (EN)에 있습니다.

- 그룹으로 좁힌다(OIDC)
  - 관측: Lambda가 그룹 이름을 ID 토큰의 `https://aws.amazon.com/tags`의 `principal_tags.group`에 넣었습니다. 그룹 `ingest-writers`의 `oidc-allowed`와 그룹이 없는 `oidc-denied`를 3가지 좁히기 방식으로 각 6회 시도했습니다. 신뢰 정책의 `aws:RequestTag/group`에서는 `oidc-denied`의 인수(assume)가 6/6 `AccessDenied`. 역할의 ID 정책의 `aws:PrincipalTag/group`, 또는 Access Point 정책의 `aws:PrincipalTag/group`에 대한 `Deny`에서는 인수가 6/6 성공하고 `CopyObject`가 6/6 `AccessDenied`였습니다. `oidc-allowed`는 어느 방식에서도 6/6 성공입니다. 신뢰 정책에 `sts:TagSession`이 없으면 허용 사용자도 6/6 `AccessDenied`(대조)였습니다. 만들어진 파일 42건은 모두 uid 30001, gid 30100이며, OIDC의 `sub`나 그룹은 파일의 소유자에 나오지 않았습니다
  - 사양의 기술: IAM의 OIDC 조건 키는 `amr`, `aud`, `email`, `oaud`, `sub`이며 그룹은 사용할 수 없습니다([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), 확인 2026-12-10)
  - 판단: 그룹으로 좁히려면 IdP가 그룹을 세션 태그(`principal_tags`)로 전달하고 신뢰 정책에서 `sts:TagSession`을 허용해야 합니다. 좁히는 3곳 모두 성립했습니다
  - 다음 수: 좁히는 곳은 1곳으로 정하고, 거부를 확인할 때는 인수의 실패(신뢰 정책)와 `CopyObject`의 실패(ID 정책, Access Point 정책)를 구별해서 읽습니다
- 토큰의 만료
  - 관측: `exp` 이후에도 `AssumeRoleWithWebIdentity`는 288초 후까지 성공했고, 308초 후에 `ExpiredTokenException`이 되었습니다(토큰 3개에서 3/3 같은 경계, 20초 간격의 확인). 인수한 세션(`DurationSeconds=900`)은 토큰이 만료된 뒤에도 `CopyObject`에 3/3 성공했고, 인수에서 900초가 지나면 3/3 `ExpiredToken`이었습니다
  - 사양의 기술: IAM은 시계의 어긋남을 위해 `exp` 이후 5분의 유예를 둡니다([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), 확인 2026-12-10)
  - 판단: 관측의 경계(288~308초)는 사양의 5분과 일치합니다. 토큰이 만료되어도 5분 동안은 인수할 수 있고, 인수한 세션은 세션의 기한까지 사용할 수 있습니다. 토큰을 무효로 했을 때(Cognito의 `GlobalSignOut` 등) 인수한 세션이 멈추는지는 모릅니다(이유: 범위 밖)
  - 다음 수: 호출 측을 멈출 때는 토큰의 기한에 의존하지 말고, 역할 세션의 기한(`DurationSeconds`)을 짧게 하거나 Access Point 정책에서 거부합니다(`Deny`가 동작하는 것은 6/6으로 확인했습니다. 세션 도중에 정책을 바꾸는 조작은 측정하지 않았습니다)
- 실패한 인수는 CloudTrail에 나오지 않는다
  - 관측: 성공한 `AssumeRoleWithWebIdentity` 101건은 `userIdentity.type=WebIdentityUser`이고 `requestParameters.principalTags`에 `{"group":"ingest-writers"}`(87건) 또는 `{"group":"none"}`(14건)이 남았습니다. 실패(`AccessDenied` 18회 이상, `ExpiredTokenException` 20회 이상)는 ap-northeast-1과 us-east-1의 `lookup-events`에서 0건이었습니다. 데이터 이벤트의 `userIdentity.type`은 `AssumedRole`이며 OIDC의 `sub` 등은 `sessionContext.webIdFederationData`에 남고 `principal_tags`는 나오지 않습니다
  - 사양의 기술: CloudTrail은 인증되지 않은 `AssumeRoleWithWebIdentity` 요청을 기록하지만, 정당하다고 볼 수 있는 조건을 충족하지 않는 요청은 기록되지 않을 수 있습니다([Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html), 확인 2026-12-10)
  - 판단: 관측은 기술과 모순되지 않습니다(기술이 조건부이기 때문). 실패가 기록되지 않는 조건은 모릅니다
  - 다음 수: 실패의 감시는 CloudTrail의 관리 이벤트만으로 하지 말고, Cognito 쪽 로그와 IdP의 로그를 함께 사용합니다
- SAML 2.0의 호출 측
  - 관측(각 3회): Role 속성이 있는 SAMLResponse로 `assume-role-with-saml`이 3/3 성공했고 `CopyObject`도 3/3 성공했습니다. 같은 SAMLResponse를 유효 기간 안에 한 번 더 사용해도 3/3 성공했습니다. Role 속성이 없는 SAMLResponse는 3/3 `InvalidIdentityToken`(`Invalid base64 SAMLResponse`)이었습니다. 발행 330초 후는 3/3 `ExpiredTokenException`(`Token must be redeemed within 5 minutes of issuance`)이었고, 인수한 세션은 330초 후에도 `CopyObject`가 3/3 성공했습니다. 만들어진 파일 9건은 uid 30001, gid 30100이며 SAML의 NameID는 파일에 나오지 않았습니다
  - 사양의 기술: Role 속성은 1개 이상의 역할과 공급자의 쌍을 포함해야 합니다([Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html), 확인 2026-12-10). 오류 문구와 SAMLResponse의 재사용은 사양에 기술 없음(찾은 범위: 같은 페이지와 `troubleshoot_saml.html`)
  - 판단: 거부는 사양대로이지만 `Invalid base64 SAMLResponse`는 원인(Role 속성의 누락)을 나타내지 않습니다. "base64가 깨졌다"고 읽고 IdP의 인코딩을 의심하면 돌아가게 됩니다. SAMLResponse는 5분 이내라면 재사용할 수 있습니다. Role 속성이 없는 응답 뒤에 서명의 누락, ARN이 아닌 Role 값, 설정의 반영 중 무엇이 원인이었는지는 3가지를 동시에 고쳤으므로 분리하지 못했습니다
  - 다음 수: 이 오류가 나오면 SAMLResponse를 디코드하여 Role 속성의 유무를 먼저 봅니다. SAMLResponse는 재사용할 수 있으므로 기록에 남기지 않습니다. `SubjectConfirmationData`의 `NotOnOrAfter`(1분)와 `Conditions`(5분) 중 어느 쪽이 유효한지는 측정하지 않았습니다(이유: 시간)
  - 호출 측의 기록: CloudTrail의 관리 이벤트 `AssumeRoleWithSAML`은 6건(성공 6회와 일치)이며, `userIdentity.type=SAMLUser`, `userName`에 NameID, `requestParameters`에 `sAMLAssertionID`와 `roleSessionName`이 남습니다. 실패한 6회는 0건이었습니다. 데이터 이벤트는 `AssumedRole`이며 사용자를 나타내는 곳은 역할의 세션 이름뿐입니다

#### UNIX 볼륨에서 NFSv4의 감사 ACE를 붙여 감사하는 절차

UNIX 보안 스타일 볼륨에서는 SMB의 SACL 대신, NFSv4 ACL의 감사 ACE로 ONTAP 감사의 대상을 정합니다. 측정의 조건은 ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, UNIX 스타일 볼륨(Access Point의 사용자는 root)입니다.

1. SVM의 NFSv4 ACL을 활성화합니다. 기본값은 `v40_features.acl_enabled`와 `v41_features.acl_enabled`가 모두 `false`입니다. `nfs4_setfacl`은 활성화하기 전에는 사용할 수 없습니다(클라이언트에는 `nfs4-acl-tools`를 설치합니다).

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<관리 엔드포인트>/api/protocols/nfs/services/<SVM의 UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/protocols/nfs/services/<SVM의 UUID>?fields=protocol"
   ```

2. ONTAP의 감사를 활성화합니다. 로그용 볼륨은 NTFS 절차 5와 마찬가지로 FSx의 API로 따로 만듭니다(이 측정의 접합 경로는 `/audit_log`). 본문은 다시 읽은 설정으로 조립한 것입니다.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<관리 엔드포인트>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM 이름>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. NFSv4.1로 마운트하고, 놓는 위치의 부모에 감사 ACE를 붙입니다. `U`는 감사의 ACE, `f`와 `d`는 파일과 디렉터리로의 상속, `S`와 `F`는 성공과 실패의 기록입니다. 다시 읽어서, 부모의 ACE와 그 아래에 만든 새 파일에 상속된 ACE(`U:SF:EVERYONE@:rwadxtTnNcCoy`)를 확인했습니다.

      ```bash
   sudo mount -t nfs -o vers=4.1 <SVM의 NFS 엔드포인트>:/<접합 경로> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<부모>
   sudo nfs4_getfacl /mnt/v4/<부모>
   ```

4. `CopyObject`, `PutObject`, `GetObject`를 실행하고, 로그를 닫아서 읽습니다. 로그 파일(`audit_<SVM 이름>_D….xml`)이 보일 때까지 닫은 뒤 20~60초 걸렸습니다. NFS의 읽기는 클라이언트의 페이지 캐시를 버릴 때까지(`echo 3 > /proc/sys/vm/drop_caches`) 감사에 0건이었습니다. 쓰기 직후의 읽기가 캐시에서 반환되기 때문입니다.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<관리 엔드포인트>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<SVM 이름>"}'
   ```

기록의 결과입니다(NFSv4 감사 ACE가 있는 부모 아래. 각 3회, `uid 20001`의 NFSv4.1 쓰기는 1회).

| 조작 | 감사의 기록 | `Source` | 주체 |
|---|---|---|---|
| S3의 `CopyObject`, `PutObject` | `4656 Create Object`(`CopyObject`와 `PutObject`가 같은 형태. 구별하는 필드는 없다. `4663 Write Object`는 붙지 않는다) | HTTP | `SubjectUnix Uid=0 Gid=1`(Access Point의 root. 숫자) |
| S3의 `GetObject` | `4663 Read Object` | HTTP | 같다 |
| NFSv3의 쓰기 | `4656 Create Object`와 `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| NFSv4.1의 쓰기 | `4656 Open Object`, `4663 Write Object`, `4658 Close Object` | NFSv4 | `Uid=0`, `uid 20001`로의 쓰기는 `Uid=20001 Gid=20100`(이름이 아니라 숫자) |
| NFS의 읽기(캐시를 버린 뒤. NFSv3은 6회, NFSv4.1은 3회) | `4663 Read Object`(NFSv4에는 `4656`과 `4658`도 붙는다) | NFSv3, NFSv4 | `Uid=0 Gid=0` |
| 감사 ACE가 없는 부모 아래의 모든 조작(S3와 NFS, 각 3회) | 0건 | | |

NFSv4의 감사 ACE를 붙여도, Access Point의 `CopyObject`, `PutObject`, `GetObject`(9/9)는 `AccessDenied`가 되지 않았습니다. UNIX 스타일에서는 NTFS의 SMB 기록과 달리 `SubjectUnix`에 숫자의 uid와 gid가 들어가고 사용자 이름은 들어가지 않습니다. IAM의 주체는 감사에 나오지 않습니다. 로그용 볼륨의 철거는 NTFS와 마찬가지로 감사 설정을 먼저 삭제합니다([장애 시 대처](#장애-시-대처)).

#### 설계 지침

| 알고 싶은 것 | 보는 곳 | 그 기록에 나오지 않는 것 |
|---|---|---|
| 어느 IAM 주체가, 어느 버킷의 어느 키에서 어느 키로 복사했는가 | CloudTrail의 데이터 이벤트(`userIdentity`, `x-amz-copy-source`, `key`) | 파일 시스템 쪽 사용자(SID도) |
| 어느 파일 식별(SID)이 어느 경로를 만들고 읽었는가 | ONTAP 감사(`Source=HTTP`). SACL이 있는 부모 아래만 | IAM 주체, 호출자의 IP 주소(`SubjectIP`는 AWS 쪽 주소), 복사라는 사실, 복사 원본의 읽기 |
| 누가 SMB로 열었는가 | ONTAP 감사(`Source=CIFS`) | S3 경로의 조작 |

다음 2개의 표는 ID의 종류별로 파일과 기록에 무엇이 나오는지를 정리한 것입니다. 첫 번째는 Access Point의 파일 시스템 사용자의 종류, 두 번째는 호출 측의 ID의 종류입니다.

| Access Point의 파일 시스템 사용자 | 가져온 파일의 소유자 | ONTAP 감사의 주체(S3 경로) |
|---|---|---|
| 워크그룹 CIFS 서버의 로컬 사용자(WINDOWS) | `<CIFS 서버 이름>\<사용자명>`, 그룹은 `<CIFS 서버 이름>\None` | SID뿐. `SubjectUserName`은 `Not Present` |
| AD의 도메인 사용자(WINDOWS) | `<도메인>\<사용자명>`, 그룹은 `Domain Users` | SID뿐. `SubjectUserName`은 `Not Present` |
| LDAP의 UNIX 사용자(UNIX) | uid는 LDAP의 `uidNumber`, gid는 LDAP의 `gidNumber`(NFSv3으로 읽은 숫자) | LDAP 사용자로의 감사는 측정하지 않았다(이유: 시간). 로컬 UNIX 사용자에서는 숫자의 uid와 gid |
| ONTAP의 로컬 UNIX 사용자(UNIX) | ONTAP unix-user의 uid와 gid(측정의 `localuser1`은 30001:30100) | `SubjectUnix`의 숫자 uid와 gid(`uid=30001 gid=30100`). root는 `Uid=0 Gid=1`. 이름은 나오지 않는다 |

| 호출 측의 ID | CloudTrail의 주체 | 파일의 소유자와 ONTAP의 감사에 나오는가 |
|---|---|---|
| IAM의 역할(Identity Center의 역할을 포함) | 데이터 이벤트의 `userIdentity.type`은 `AssumedRole`. 역할의 ARN과 세션 이름이 나온다. Identity Center의 사용자는 `onBehalfOf` | 나오지 않는다. 소유자와 감사의 주체는 Access Point의 파일 시스템 사용자 |
| OIDC의 ID(`AssumeRoleWithWebIdentity`) | 관리 이벤트는 `WebIdentityUser`(`identityProvider`, `userName`이 `sub`). 데이터 이벤트는 `AssumedRole`이며, OIDC의 ID는 `sessionContext.webIdFederationData`에 남는다 | 나오지 않는다. 소유자와 감사의 주체는 Access Point의 파일 시스템 사용자 |

- 감사는 2개의 기록으로 역할이 다르므로, 키와 시각으로 대조합니다. CloudTrail의 로그 파일은 이벤트 후 9~457초에 S3에 놓였습니다(워크그룹은 9~301초의 36건, AD 가입은 10~457초의 122건). ONTAP의 로그는 닫기 전에는 읽을 수 없습니다. `CopyObject` 1회마다 복사 원본 읽기의 `GetObject`(`AWS Internal`) 기록이 1건 붙으므로, 건수를 셀 때는 제외합니다
- FSx for ONTAP의 S3 Access Points 호환성 표는 `PutObjectAcl`을 미지원으로 하고 있으므로([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)), 가져온 파일의 ACL은 놓는 위치의 부모에서 상속하는 것만으로 정해집니다. 가져오기 전에 부모에 ACL을 붙입니다. 가져온 뒤에 부모의 ACL을 바꿨을 때 가져온 파일에 반영되는지는 측정하지 않았습니다(이유: 범위 밖)
- 가져온 파일과 암묵적으로 만들어진 디렉터리의 소유자는 항상 Access Point의 사용자입니다. 가져오기를 실행한 사람은 소유자에 나오지 않으므로 CloudTrail로 추적합니다. 부서별 열람은 열람하는 그룹을 부모의 ACL에 넣고, Access Point의 사용자에게는 가져오기에 필요한 범위만 줍니다. 측정한 것은 변경(Modify) 권한이며, 그보다 작은 권한으로 가져올 수 있는지는 측정하지 않았습니다(이유: 시간)
- POSIX 메타데이터(`file-owner`, `file-group`, `file-permissions`, `file-mtime`)는 NTFS 볼륨에서 소유자, ACL, 갱신 시각에 반영되지 않습니다. `HeadObject`의 응답은 넘긴 메타데이터이며 파일의 실제 소유자가 아니므로, 권한 확인에 사용하지 않습니다. `reapply.sh`는 NFS에서 POSIX 속성을 되돌리는 것이며, NTFS의 ACL과 소유자는 되돌아오지 않습니다([속성 재적용](#속성-재적용))
- ONTAP 감사를 활성화한 볼륨과 로그용 볼륨은 철거 전에 감사 설정을 삭제합니다. 감사 설정이 남아 있으면 로그용 볼륨의 삭제가 끝나지 않고, SVM의 삭제가 `BadRequest`로 멈췄습니다([장애 시 대처](#장애-시-대처))
- 스냅샷, SnapMirror, ARP는 가져오기 대상 볼륨의 설정입니다. 이 절의 측정에서는 설정하지 않았습니다. 스냅샷과 SnapMirror의 이 패턴에서의 동작은 "실기 통합 실행으로 확인한 동작"에 있습니다

## 승인 조작

### 승인 판단 방법

승인은 삭제해도 되는지에 대한 사람의 판단입니다. 사본 대조의 일치는 보조 신호이며 판단을 대신하지 않습니다. 보존과 폐기의 규칙, 법령, 보전(리걸 홀드) 대상인지의 판단은 이 패턴의 범위 밖이며, 이용자의 조직이 정합니다.

| 역할 | 정하는 것 | 이 패턴에서의 조작 |
|---|---|---|
| 데이터 소유자 | 대상 폴더와 일수, 보전 대상을 제외한 것, 옮긴 뒤의 복원 요건 | 시작의 입력(`prefix`, `olderThanDays`, `excludePrefixes`)을 정한다. 승인 판단을 한다 |
| 시작하는 사람 | 입력을 올바르게 넣는 것 | `start-execution`. `requestedBy`에 자신의 ARN을 넣는다 |
| 승인하는 사람 | 목록이 승인해도 되는 내용인지 | `send-task-success` 또는 `send-task-failure`. 시작하는 사람과는 다른 IAM 역할로 한다 |
| 운영 소유자 | 통지 대상, 경보 대응, 되돌리기 요청의 창구 | 통지 토픽의 구독, 경보 대응 |
| 감사 담당자 | 승인과 삭제 기록의 확인 | `AuditPrincipalArn`에 지정한 역할로 `tools/verify_approval_chain.py`를 실행한다 |

승인하는 사람은 통지와 매니페스트(`manifests/<runId>.json`)에서 다음 항목을 확인합니다. 매니페스트에는 선택 조건(`selectionRule`)과 각 파일의 수정 시각(ONTAP이 반환했을 때는 마지막 접근 시각)이 들어갑니다.

| 보는 것 | 판단 |
|---|---|
| 건수와 크기의 합계 | 예상한 범위인가. 자릿수가 다르면 거부한다 |
| 키의 접두사 | 대상 폴더뿐인가. 보전 대상이 포함되어 있지 않은가 |
| 마지막 수정 또는 마지막 접근의 날짜 | 선택 조건(`olderThanDays`)대로인가 |
| 스토리지 클래스와 최소 보관 기간 | 선택한 클래스와 최소 보관 기간(90일 또는 180일)을 받아들일 수 있는가 |
| 두 번째 사본의 유무 | 없으면 삭제 후에는 아카이브용 버킷의 객체가 유일한 사본이 된다. 받아들일 수 있는가 |
| 50 GiB를 넘는 파일의 유무 | 있으면 Access Point로 되돌릴 수 없다. 버킷에서 꺼내는 것으로 충분한가 |
| 백업의 보존 기간 | 삭제의 승인일 때 통지가 백업의 보존 기간을 확인하라는 1문장을 싣는다. 삭제 전에 백업이 있는지 확인한다 |

승인은 CLI 조작입니다. 데이터 소유자가 CLI를 사용하지 않을 때는, 소유자가 목록을 확인하여 티켓 등으로 승인하고, 승인하는 IAM 역할을 가진 운영 담당자가 `send-task-success`를 실행합니다. 이 경우 `approver`는 실행한 운영 담당자의 ARN이 되므로, 소유자의 판단 기록은 티켓 등 다른 곳에 남기십시오. `reference`에 그 티켓의 번호 등을 쓸 수 있습니다(다음의 "승인 명령"의 `send-task-success`).

### 승인 명령

승인 통지에는 토큰을 포함하지 않습니다. 토큰은 Systems Manager Parameter Store의 SecureString(`/<stack>/approvals/<runId>`)에 있습니다. `<runId>`는 통지의 제목(`Approval needed: archive run <runId>`)에 있습니다. 승인하는 사람은 그 파라미터를 읽을 수 있는 권한과 `states:SendTaskSuccess` 권한을 가진 사람입니다.

통지에는 선택 조건, 스토리지 클래스와 최소 보관 기간, 사람이 읽을 수 있는 크기, 매니페스트의 SHA-256이 실립니다. 매니페스트는 실행이 쓴 시점의 다이제스트를 실행의 상태에 보관하며, 승인을 기록하는 시점의 저장된 매니페스트가 그 다이제스트와 다르면 `MANIFEST_CHANGED`로 아무것도 승인하지 않습니다. 통지의 SHA-256은 승인하는 사람이 `aws s3api get-object` 등으로 가져온 매니페스트의 다이제스트와 대조하기 위한 값입니다.

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<티켓 번호 등, 데이터 소유자의 양해 기록>\"}"
# 거부:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<이유>"
```

`reference`는 선택이며 256자 이하의 문자열입니다. 원장(`approvalReference`), `manifests/<runId>-approval.json`, `ApprovalSigning=true`일 때는 서명 기록에 들어갑니다. 서명 기록에 들어간 `reference`는 원장의 값을 바꾸면 검증에 실패합니다. 문자열이 아니거나 256자를 넘는 값은 `INVALID_REFERENCE`이며 아무것도 승인하지 않습니다.

승인 후 `approval` 함수가 `approver`를 시작 시의 `requestedBy`와 비교합니다(`RequireSeparateApprover=true`, 기본값). 같은 주체이면 아무것도 `APPROVED`로 하지 않고 `APPROVAL_REFUSED`로 끝냅니다. 역할의 ARN과 그 역할 세션의 ARN은 같은 주체로 취급합니다. 다르면 목록의 각 파일을 원장에서 `APPROVED`로 하고 `approvedBy`, `approvedAt`, 실행의 ARN을 기록합니다. `delete` 함수가 삭제하는 것은 이 기록이 있는 파일뿐입니다. 함수를 직접 호출해도 승인 기록이 없는 파일은 삭제되지 않습니다.

`approver`와 `requestedBy`는 둘 다 호출하는 쪽의 신고입니다. 시작한 사람과 승인한 사람의 비교는 신고된 2개 값의 비교이며, 다른 주체가 승인했음을 강제하는 구조가 아니고, 강제하고 있다고 주장하지 않습니다. 원장의 `deletedBy`는 원장의 `approvedBy`에서 가져옵니다. 실제로 시작한 주체와 승인한 주체를 보여 주는 것은 CloudTrail의 `StartExecution`과 `SendTaskSuccess` 이벤트의 `userIdentity`입니다. 직무 분리를 주체 단위로 보증하려면 시작과 승인의 IAM 역할을 나눕니다. 사후 통제는 CloudTrail 대조로 합니다("CloudTrail과의 대조").

### 승인의 유효 범위와 토큰의 취급

`delete` 함수가 삭제하는 것은 다음 3가지를 충족하는 항목뿐입니다. 원장이 `APPROVED`일 것. `approvalExecutionArn`이 호출한 실행의 ARN(`claim`)과 같을 것. `approvedAt`이 `ApprovalValidityHours`(기본 24시간) 이내일 것. 승인 후에 실행을 멈추면 `APPROVED` 항목이 남습니다. 그 항목의 `approvalExecutionArn`은 다른 실행의 `claim`과 일치하지 않으므로, `delete` 함수를 직접 호출해도 `NOT_APPROVED`가 됩니다. 기간이 지난 승인도 같습니다. 남은 항목은 `reconcile`이 `VERIFIED`로 되돌립니다. `claim`에 정지한 실행 자신의 ARN(원장에 실려 있습니다)을 전달해도, 그 실행이 `RUNNING`이 아니면 거부합니다. 실행의 상태를 읽을 수 없을 때도 거부합니다.

태스크 토큰은 다음 경우에 삭제합니다. 승인이 성립했을 때, 시작한 사람과 같은 주체의 승인을 거부했을 때(둘 다 `approval` 함수). 승인이 거부되었거나, 시간 초과가 되었거나, 실행이 실패한 뒤(아카이브는 `summarize` 함수, 가져오기는 `ingest` 함수). 실행이 거기까지 진행하지 못하고 남은 토큰은 `watchdog` 함수가, 승인의 타임아웃에 1시간을 더한 시간이 지난 것을 삭제합니다. 토큰의 Parameter Store 파라미터는 스택의 고객 관리형 KMS 키(출력 `ApprovalTokenKeyArn`)로 암호화되어 있습니다.

토큰은 Parameter Store 외에도 Step Functions 실행의 입력(`RequestApproval`이 Lambda 함수로 전달하는 페이로드)에도 포함됩니다. 실행 이력(`GetExecutionHistory`)에 토큰이 남는지는 확인하지 않았습니다. 남는 경우, `states:GetExecutionHistory`가 허용된 주체는 Parameter Store와 KMS 권한 없이 토큰을 읽을 수 있습니다. `states:SendTaskSuccess`와 `states:SendTaskFailure`는 IAM에서 리소스를 지정할 수 없어([Step Functions의 인가 레퍼런스](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), 2026-11-26 확인), 이 상태 머신의 실행만으로 좁힐 수 없습니다. 토큰을 가진 사람이 그 실행을 승인할 수 있습니다. 따라서 승인하는 주체가 아닌 역할에는 `states:SendTaskSuccess`, `states:SendTaskFailure`에 더해 `states:GetExecutionHistory`도 허용하지 마십시오.

### 승인자 역할과 시작하는 사람의 역할 예

만드는 순서가 있습니다. 감사용 역할은 배포 전에 만듭니다. `AuditPrincipalArn`에 그 ARN을 전달하고, 키 정책이 그것을 지명하기 때문입니다. 승인자 역할의 `kms:Decrypt` 문은 배포 후에 만듭니다. `Resource`의 `ApprovalTokenKeyArn`이 배포 후 스택의 출력에 있기 때문입니다. 첫 판의 문은 `Resource`를 `key/*`(계정의 KMS 키 전체)로 하고, `kms:ViaService` 조건으로 좁힐 수 있습니다. 출력을 얻으면 `ApprovalTokenKeyArn`으로 바꿉니다. 2026-12-08의 확인에서는 승인자와 시작한 사람의 역할을 따로 만들어, 같은 계정의 다른 세션에서 맡아 통과시켰습니다.

승인자 역할의 IAM 정책 예입니다. `StartExecution`은 이 역할에 붙이지 마십시오.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadApprovalToken",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    },
    {
      "Sid": "DecryptApprovalToken",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "<ApprovalTokenKeyArn>",
      "Condition": {"StringEquals": {"kms:ViaService": "ssm.<region>.amazonaws.com"}}
    },
    {
      "Sid": "ReportApproval",
      "Effect": "Allow",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure"],
      "Resource": "*"
    }
  ]
}
```

시작하는 사람의 역할 예입니다. 승인과 토큰을 읽는 조작을 명시적으로 거부합니다.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "StartArchiveRuns",
      "Effect": "Allow",
      "Action": "states:StartExecution",
      "Resource": ["<ArchiveStateMachineArn>", "<RestoreStateMachineArn>"]
    },
    {
      "Sid": "NeverApproveOrReadTheToken",
      "Effect": "Deny",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure", "states:GetExecutionHistory"],
      "Resource": "*"
    },
    {
      "Sid": "NeverReadApprovalTokens",
      "Effect": "Deny",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    }
  ]
}
```

승인자 역할과 시작하는 사람의 역할을 같은 사람에게 동시에 할당하지 마십시오. 같은 사람이 두 역할을 모두 사용할 수 있는 조직에서는, 이 분리는 조직의 운용(신청과 승인의 분리)으로만 지킬 수 있습니다.

## 승인 기록의 변조 검지

원장과 매니페스트는 테이블이나 버킷에 쓸 수 있는 주체라면 바꿀 수 있는 데이터입니다. 누가 승인했는지, 파일의 체크섬이 무엇인지를 바꿀 수 있으면 `delete` 함수는 그 변경에 따릅니다. `ApprovalSigning=true`(기본값)에서는 수리한 승인마다 AWS KMS 비대칭 키로 서명하고 직전의 서명에 연쇄시키며, `delete` 함수가 삭제하기 전에 그 서명을 검증합니다. 설계는 공개되어 있는 2가지 구조를 연장한 것입니다. [CloudTrail 로그 파일 무결성 검증](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html)은 매시간 다이제스트 파일에 서명하며, 그 서명이 직전 다이제스트의 서명을 포함합니다([독자적인 검증](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)). [AWS KMS의 비대칭 서명](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/)은 서명할 수 있는 주체를 키 정책이 정하고, [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) 호출은 CloudTrail에 기록됩니다. 변경을 검지하는 것이며, 막는 것은 아닙니다. 이 패턴은 S3 Object Lock 등의 보존 설정을 사용하지 않습니다.

### 서명의 내용, 서명하는 주체, 검증하는 주체

`approval` 함수는 승인을 수리하면(승인자 확인 후, 어느 항목도 `APPROVED`로 하기 전에) 정규화한 JSON 페이로드(키를 오름차순, 공백 없음, UTF-8, 부동소수점 없음)를 만들고, 그 SHA-256을 스택의 키(`ECC_NIST_P256`, `ECDSA_SHA_256`)로 서명합니다. 페이로드는 `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt`(원장에 쓰는 값과 같은 것), `manifestKey`, `manifestSha256`(저장된 매니페스트의 바이트열의 SHA-256), `items`(키 순으로 늘어놓은, 원장에 있는 그대로의 key, size, ETag, sha256, crc64nvme), `prevSignature`입니다. 기록 `manifests/<runId>-approval-signed.json`에는 페이로드, `payloadSha256`, base64의 `signature`, `keyId`, `signingAlgorithm`이 들어갑니다. 승인한 원장의 각 항목에는 `approvalSigKey`와 `approvalPayloadSha256`이 붙습니다.

`prevSignature`는 연쇄의 선두, 즉 원장의 항목 `#CHAIN`/`head`의 서명입니다. 선두는 직전 서명을 조건으로 한 조건부 갱신으로 움직이므로, 동시의 2개 승인이 같은 직전 서명을 가리키는 일은 일어나지 않습니다. 진 쪽은 새 선두를 읽고 다시 서명하며, 최대 10회이고, 소진되면 승인이 실패하여 아무것도 `APPROVED`가 되지 않습니다. 같은 승인의 재시도(Step Functions가 태스크를 재시도합니다)는 같은 실행과 같은 승인자의 기록만을, 첫 시도가 쓴 것으로 재사용합니다. 같은 `runId`를 `resume`한 실행의 승인은 이전 기록을 덮어쓰지 않고, 다음 회의 기록 `manifests/<runId>/resume-<n>-approval-signed.json`(`n`은 2부터. 상한은 "중단된 삭제의 복구")으로 같은 연쇄에 추가됩니다. 그 회의 매니페스트도 최초 회의 `manifests/<runId>.json`을 덮어쓰지 않고, `manifests/<runId>/resume-<n>.json`(항목 목록은 같은 곳의 `resume-<n>-items.json`)에 쓰이며, 기록의 `manifestKey`가 그것을 가리킵니다. `runId`에 `/`는 사용할 수 없으므로, 다른 실행이 이 키에 쓰는 일은 없습니다.

| 조작 | 주체 | 강제하는 구조 |
|---|---|---|
| `kms:Sign` | `approval` 함수의 역할뿐 | 키 정책. 계정 루트의 문은 `kms:Sign`과 `kms:CreateGrant`를 포함하지 않습니다. 다만 `kms:PutKeyPolicy`가 허용된 주체는 키 정책을 바꿔 서명을 허가할 수 있습니다(이 표의 "키 관리" 행) |
| `kms:Verify`, `kms:GetPublicKey` | `delete` 함수의 역할, 가져오기를 배포했을 때의 `ingest` 함수의 역할(`kms:Sign`은 붙지 않음), 설정한 경우 `AuditPrincipalArn` | 키 정책과 역할의 IAM 정책의 같은 권한 |
| 키 관리 | 계정 루트(키 정책의 변경 `kms:PutKeyPolicy`, 삭제 예약 `kms:ScheduleKeyDeletion` 포함) | CloudTrail이 `PutKeyPolicy`와 `ScheduleKeyDeletion`을 기록합니다 |

`delete` 함수는 `DeleteObject` 전(claim과 유효 기간 확인 후)에 항목이 가리키는 기록을 읽고, `payload`에서 다이제스트를 다시 계산하고, 스택의 키 ID로 `kms:Verify`를 호출하여(파일 안의 `keyId`는 바꿀 수 있으므로 사용하지 않습니다), 원장의 항목과 서명된 항목을 대조합니다. 보는 것은 `approvedBy`, `approvedAt`, 실행의 ARN, `requestedBy`, size, ETag, 체크섬입니다. 기록이 없거나, `kms:Verify`가 실패하거나(또는 닿지 않거나), 어느 하나가 다르면 `NOT_APPROVED`(status는 `approval signature invalid`)를 반환하고 아무것도 삭제하지 않습니다. `ApprovalSigning=false`에서는 키를 만들지 않으며, `delete` 함수와 `ingest` 함수는 서명 검증을 하지 않습니다.

비용: 비대칭 KMS 키 1개, 승인 1회당 `Sign` 1회, `delete` 함수가 삭제하도록 요청받은 파일 1개당 `Verify` 1회입니다(검증이 끝난 기록은 1회 호출 안에서 캐시하며, 1회 호출은 파일 1개를 다룹니다). 단가는 여기에 쓰지 않습니다. 리전과 날짜를 확인하여 [AWS KMS 요금](https://aws.amazon.com/kms/pricing/)에서 가져오십시오. AWS에서 확인한 내용은 "측정 기록"의 "승인 서명 확인 결과"에 있습니다.

### 서명 키의 보존

서명 키는 스택을 삭제해도 남습니다(`DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`). 키가 사라지면 남은 아카이브용 버킷의 서명 기록을 `kms:Verify`로 검증할 수 없게 되기 때문입니다. 다음 5가지를 알아 두십시오.

- 키의 월 요금이 남습니다. AWS KMS의 요금은 키 1개당 월 1 미국 달러(시간 비례. 비대칭 키도 같은 금액)입니다. 서명과 검증 요청은 별도로 과금됩니다([AWS KMS 요금](https://aws.amazon.com/kms/pricing/), 2026-12-08 확인. 단가는 바뀌므로 리전과 날짜를 확인하십시오). 삭제가 예약된 키는 과금되지 않습니다(같은 페이지)
- 별칭(`alias/<stack>-approval-signing`)은 스택과 함께 사라집니다. 스택을 삭제하기 전에 출력 `ApprovalSigningKeyArn`의 키 ID를 적어 두십시오. 삭제한 후에는 `aws kms list-keys`의 목록에서 설명이 `Signs the <stack> approval records`인 키를 찾습니다
- `ApprovalSigning`을 `false`로 하는 업데이트에서도 키는 남습니다. AWS의 기재에서는 `Retain`은 스택 업데이트로 리소스가 스택에서 빠지는 경우에도 적용됩니다([DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html), 2026-12-08 확인). 실기에서는 `true` → `false` 업데이트로 별칭이 사라지고 키는 남았으며, `false` → `true` 업데이트로 새 키가 만들어졌습니다(2026-12-08, 1회. 스택의 이벤트로 확인)
- `ApprovalSigning`을 `true` → `false` → `true`로 전환하면, 전환 전에 승인한 가져오기는 모두 거부됩니다. `delete` 함수와 `ingest` 함수는 서명 기록의 `keyId`가 아니라 함수의 환경 변수의 키(스택의 현재 키)로 `kms:Verify`를 호출하기 때문입니다(구현을 읽고 확인). 실기에서는 전환 전에 승인한 가져오기 2회의 전체 10개 파일이 `NOT_APPROVED`, 이유 `APPROVAL_SIGNATURE_INVALID`(`kms:Verify failed: KMSInvalidSignatureException`)로 거부되었습니다(2026-12-08). 아카이브의 `delete`의 거부는 같은 검증 코드를 읽고 도출한 것이며 실기에서는 관측하지 않았습니다. 전환은 승인 대기 중인 실행이 없는 상태에서 합니다. 전환한 후에는 승인했지만 아직 실행하지 않은 가져오기와 삭제를 승인부터 다시 합니다(아카이브는 `reconcile`과 `resume`, 가져오기는 새 `runId`). 전환 전의 기록을 이전 키로 검증할 수 있는지는 확인하지 않았습니다
- 불필요해지면 승인 기록의 보존 기간이 끝난 뒤에 `aws kms schedule-key-deletion --key-id <키 ID>`로 삭제를 예약합니다

배포 직후에 공개 키를 가져와서 아카이브용 버킷과는 별도의 보관 장소(감사용 계정 등)에 두십시오. 공개 키가 있으면 키가 사라진 뒤에도 `tools/verify_approval_chain.py --offline-public-key`로 검증할 수 있습니다.

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### 감사 도구 실행

`tools/verify_approval_chain.py`는 `*-approval-signed.json`과 `resume` 회차의 키(`<runId>/resume-<n>-approval-signed.json`)를 모두 열거하고, 연쇄의 순서(각 기록이 직전의 서명을 `prevSignature`로 가지는 순서. 선두는 `prevSignature`가 빈 기록)로 따라갑니다. `approvedAt` 순으로는 늘어놓지 않습니다. 동시의 승인은 `approvedAt`을 먼저 구한 뒤에 연쇄의 선두를 조건부로 갱신하므로, 수 밀리초 차이의 2개 승인은 시각과 반대 순서로 이어질 수 있기 때문입니다. 따라가지 못한 기록(분기, 결손, 바꿔 쓴 `prevSignature`)은 시각순으로 마지막에 덧붙이고, `prevSignature`의 `BREAK`를 보고합니다. 기록마다 다음을 확인합니다.

- 서명이 검증되는 것
- `prevSignature`가 직전 기록의 서명과 같은 것
- 마지막 서명이 원장의 연쇄 선두와 같은 것
- 기록의 `manifestKey`가 가리키는 매니페스트에서 `manifestSha256`을 다시 계산한 값이 기록과 같은 것. 최초 회는 `manifests/<runId>.json`, `resume` 회는 `manifests/<runId>/resume-<n>.json`입니다. 회마다 자신의 매니페스트와 대조하므로 `resume`에서 이전 회의 `BREAK`는 나오지 않습니다
- 기록이 열거하는 파일에 대해, 원장 항목의 크기, ETag, 체크섬이 서명했을 때의 값과 같은 것. 원장의 항목이 없다, 크기나 ETag가 없다, 값이 다르다, 어느 것이나 `BREAK`입니다. 나중 회에서 다시 승인한 항목은 나중 회의 기록과 비교합니다. 어느 기록에도 속하지 않는 항목도 `BREAK`입니다. `approvedBy`, `approvedAt`, 실행의 ARN, `requestedBy`, `reference`는 이 감사 도구는 비교하지 않습니다(`delete` 함수는 비교합니다)

기록마다 `OK` 또는 `BREAK` 1행을 출력하고, 하나라도 깨져 있으면 종료 코드 1로 끝납니다. 아카이브용 버킷의 `s3:GetObject`와 `s3:ListBucket`, 원장의 `dynamodb:GetItem`(기록이 열거하는 파일 1개당 1회. 1,000개 파일이면 1,000회), `kms:Verify`(`--offline-public-key`를 붙이면 불필요)가 필요합니다.

출력의 읽는 법입니다(출력의 문구는 `tools/verify_approval_chain.py`의 것입니다).

| 출력 | 의미 | 볼 것 |
|---|---|---|
| `OK    <runId> <승인 시각> approver=... files=<건수>`(기록마다)와, 마지막의 `OK    chain head matches the last record (<N> records)` | 모든 기록의 서명, 연쇄, 매니페스트, 원장의 값이 일치하고, 마지막 서명이 연쇄의 선두와 같다 | 없음 |
| `BREAK <runId> ...: manifest differs from manifestSha256` | 기록이 가리키는 매니페스트가 승인 때와 다르다 | 그 매니페스트의 바꿔 쓰기나 교체. 다만 매니페스트를 회마다 나누는 변경을 넣기 전에 `resume`한 실행에서는, 최초 회의 기록이 덮어쓴 뒤의 매니페스트를 가리켜 이 `BREAK`가 됩니다. 그 기록은 덮어쓰기 전의 최초 회의 매니페스트를 복원할 수 없으므로 고칠 수 없습니다 |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | 연쇄의 순서에서 직전 기록의 서명을 가리키지 않는다 | 기록의 결손, 교체, 분기. 연쇄의 순서로 따라가는 버전에서는 수 밀리초 차이의 병렬 승인만으로는 나오지 않습니다 |
| 원장의 값의 `BREAK`(항목이 없다, 크기나 ETag가 없다, 값이 다르다, 어느 기록에도 속하지 않는 항목) | 승인 후에 원장의 항목이 바꿔 쓰였다 | 원장의 항목과 서명한 기록 |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### CloudTrail과의 대조

서명이 지키는 것은 원장과 매니페스트이며, 사람이 아닙니다. 다음 대조로 기록과 CloudTrail이 본 것을 연결합니다.
1. `SendTaskSuccess`의 관리 이벤트와 Access Point의 S3 데이터 이벤트를 기록하는 트레일을 사용하고, 로그 파일의 무결성 검증을 활성화합니다.
2. `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`를 정기적으로 실행합니다.
3. 원장의 `approvedBy`를 같은 실행의 `SendTaskSuccess` 이벤트의 `userIdentity`와 비교합니다.
4. 다음 2쌍을 각각 비교합니다. 원장에서 `DELETED`인 항목 수와 `delete` 함수의 역할에 의한 `DeleteObject` 이벤트 수. 서명된 기록의 수와 `approval` 함수의 역할에 의한 `kms:Sign` 이벤트 수

### 서명 확인이 실패했을 때

`kms:Verify`, 서명 기록의 읽기, `states:DescribeExecution`이 일시적으로 실패했을 때(스로틀링, 5xx)는 삭제를 시도하지 않고 재시도합니다(10초부터 배로 늘려 최대 5회). 재시도가 소진된 파일은 `APPROVED`인 채로 남고 `FilesStuckDeletingAlarm`이 울립니다. 서명이 맞지 않을 때(기록이 없음, 바뀌었음)의 `NOT_APPROVED`(status는 `approval signature invalid`)와는 구별됩니다. 후자는 항목에 `approvalCheck=INVALID` 표시가 붙고, 결과 파일의 `approvalSignatureInvalid`와 메트릭 `ApprovalSignatureInvalid`로 집계되며, `ApprovalSignatureInvalidAlarm`이 울립니다. 이 경보가 울렸을 때는 `resume` 전에 `tools/verify_approval_chain.py`를 실행합니다. 가져오기의 항목에는 `approvalCheck=INVALID` 표시가 붙지 않습니다(표시를 붙이는 것은 `delete`뿐입니다). 가져오기에서 서명이 맞지 않은 항목은 `ApprovalSignatureInvalidAlarm`을 울리지 않습니다(구현에서 도출한 기술이며, 경보가 울리지 않는 것은 실기에서 관측하지 않았습니다). 가져오기의 실패는 결과의 `notCopied`와 `IngestNotCopiedAlarm`으로 봅니다. `ApprovalSigning`을 전환한 뒤에는 전환 전에 승인한 항목이 모두 이 형태로 거부됩니다([서명 키의 보존](#서명-키의-보존)). 원장의 항목은 `INGEST_APPROVED`인 채로 이유는 붙지 않으므로, 원인은 실행의 출력과 `ingest` 함수의 로그(`kms:Verify failed`)에서 읽습니다.

### 검지할 수 없는 것

- `approval` 함수의 역할로 동작할 수 있는 주체는 `kms:Sign`을 호출해 새로운 유효한 기록에 서명할 수 있습니다.
- 계정째 삭제되면 기록, 원장, 키가 함께 사라집니다.
- 변경이 발견되는 것은 그 파일의 다음 `delete` 호출 또는 다음 감사 때이며, 변경 시점이 아닙니다.
- `approver`와 `requestedBy`는 호출하는 쪽이 신고한 값입니다. 서명은 그 값을 고정하지만 올바름을 증명하지는 않습니다.
- 원장의 연쇄 선두 항목이 지워지면 다음 승인은 수리되고 그 파일은 삭제됩니다. `delete` 함수는 연쇄가 이어지는지를 확인하지 않기 때문입니다. 그 기록의 `prevSignature`는 비어 있으며, `BREAK`를 보고하는 것은 감사 도구뿐입니다
- 승인의 서명은 사본의 존재를 고정하지 않습니다. 사본의 존재와 대조는 삭제 직전의 확인("처리 흐름"의 단계 8)이 봅니다
- `EnableArchiveVersioning=false`(기본값)에서는 덮어써지거나 삭제된 서명 기록을 아카이브용 버킷에서 되돌릴 수 없습니다. 서명 검지 후에 기록을 복구해야 한다면 버전 관리를 활성화합니다

## 운영과 운영 투입

### 배포 후에 연결하는 Access Point 정책

이 스택은 Access Point를 만들지 않으며(기존 것을 파라미터로 받습니다), 그 정책도 관리하지 않습니다. 정책은 배포 후에 연결합니다. 스크립트는 스택 출력의 역할 ARN에서, `s3:DeleteObject`를 `delete` 함수의 역할에만, `s3:PutObject`를 되돌리기의 역할에만 허용하는 정책을 만듭니다. 가져오기를 배포했을 때는 출력에 있는 가져오기의 2개 역할도 들어갑니다(함수는 읽기와 목록, 상태 머신은 쓰기).

같은 계정에서는 정책 없이도 스택의 IAM 역할만으로 통과함을 확인했습니다("실기 통합 실행으로 확인한 동작"). 따라서 이 정책은 동작을 위한 필수가 아니라 권한을 좁히는 추가 제한입니다. 다만 Allow만 있는 정책은 정책에 이름이 나오지 않는 다른 주체의(IAM 쪽에서 허용된) 조작을 거부하지 않습니다. 같은 계정의 다른 역할(`s3:*`를 가진 것 등)이 Access Point를 통해 `DeleteObject`할 수 있는지는 측정하지 않았습니다. 운영에서는 Access Point를 사용할 수 있는 주체를 IAM 정책, 서비스 제어 정책, Access Point 정책으로 한정하십시오.

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Access Point에 이미 정책이 있을 때는 덮어쓰게 됩니다. 기존 문과 합친 뒤에 연결하십시오. 가져오기를 사용하기 시작했을 때(`IngestSourceBucketName`을 설정했을 때)는 가져오기 역할이 들어가도록 정책을 다시 만들어 연결합니다.

### Fargate 이미지

5 GiB를 넘는 파일을 다룰 때만 Fargate 이미지를 만듭니다. 리포지토리 루트에서 만들고, 자신의 ECR 리포지토리에 push하여 `FargateImageUri`에 지정합니다. 패턴의 디렉터리(절차 1의 `cd` 위치)에 있을 때는 루트로 돌아간 뒤에 실행하십시오.

```bash
cd <리포지토리의 루트>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <리포지토리> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # push 후에 다이제스트를 가져온다
```

이 이미지의 태스크는 5 GiB를 넘는 파일의 체크섬을 원장에 쓰며, 쓴 값이 삭제의 근거가 됩니다. 다음 점을 지키십시오.

- `FargateImageUri`는 `<리포지토리의 URI>@sha256:<다이제스트>` 형태를 권장합니다. 태그는 다른 이미지를 가리키도록 바꿔 붙일 수 있습니다. 태그로 지정할 때는 ECR 리포지토리의 태그를 변경 불가(불변)로 합니다. 템플릿은 태그나 다이제스트가 있는 참조만 받아들입니다
- Dockerfile의 베이스 이미지는 다이제스트로 고정하고, Python 의존성은 전이적인 것까지 버전과 해시로 고정해 두었습니다(`pip install --require-hashes --no-deps`). 갱신 절차는 `fargate/Dockerfile`과 `fargate/requirements.txt` 맨 위의 주석에 있습니다
- 베이스 이미지 갱신, 의존성 갱신, `shared/archive_verify/` 변경 때는 이미지를 다시 만들어 push하고 `FargateImageUri`를 갱신합니다

### 배포와 운영의 전제 조건

다음 표는 이 패턴이 동작하기 위해 충족되어 있어야 하는 AWS 쪽의 조건입니다. 템플릿을 바꿀 때와 다른 구조로 옮길 때의 확인 항목이기도 합니다. "패턴에서의 취급" 열에 이 패턴이 그 조건을 어떻게 충족하는지를 썼습니다.

| # | 조건 | 충족하지 않을 때의 증상 | 패턴에서의 취급 |
|---|---|---|---|
| 1 | `selection=ATIME`에서는 아카이브 상태 머신의 역할이 ONTAP REST 함수를 호출할 수 있다 | 선택 단계에서 실패한다 | 역할에 `lambda:InvokeFunction`을 붙인다 |
| 2 | ONTAP REST 함수가 FSx for ONTAP 관리 엔드포인트의 인증서를 다룰 수 있다. 이 인증서는 공인 CA의 서명이 아니다 | 항상 TLS를 검증하면 `CERTIFICATE_VERIFY_FAILED`로 실패한다 | 파라미터 `OntapVerifySsl`(기본 `false`). `false`인 동안 ONTAP 자격 증명은 상대를 인증하지 않는 연결로 보내진다(경로는 VPC 안) |
| 3 | 복원 요청의 이중 투입을 진행 중인 복원으로 취급한다. 이중 투입은 HTTP 409 `RestoreAlreadyInProgress`이며, Step Functions의 SDK 통합은 `S3.S3Exception`으로 반환한다 | `S3.RestoreAlreadyInProgressException`을 지정한 `Catch`에는 일치하지 않아 파일의 실패가 된다 | `S3.S3Exception`을 받아 완료 대기로 돌린다 |
| 4 | 상태 머신의 역할이 로그의 전달 대상을 설정할 수 있다 | 배포가 `The state machine IAM Role is not authorized to access the Log Destination`으로 실패한다 | 역할에 `logs:CreateLogDelivery` 등을 붙인다 |
| 5 | `delete`와 `restore` 함수가 `s3:ListBucket`을 가진다. 갖지 않은 주체에게는 존재하지 않는 키에 대한 `HeadObject`가 404가 아니라 403으로 반환된다 | 삭제된 뒤의 재시도와 `reconcile`이 403으로 실패한다 | IAM과 Access Point 정책 양쪽에서 `s3:ListBucket`을 허용한다 |
| 6 | CloudWatch 경보가 KMS로 암호화한 토픽으로 발행할 수 있다. 키의 정책과 토픽의 정책 양쪽에 `cloudwatch.amazonaws.com`의 허가가 필요하다 | 경보의 통지가 `CloudWatch Alarms is not authorized to perform: SNS:Publish`로 실패한다 | 키와 토픽 양쪽의 정책에 문을 둔다 |
| 7 | 상태 머신의 역할이 `ecs:runTask.sync` 상태에 필요한 `events:PutRule` 등을 가진다. Fargate를 사용하지 않을(`FargateImageUri`가 빈 값일) 때도 정의에 이 상태가 있으므로 생성 시에 검사된다 | 배포가 `is not authorized to create managed-rule`로 실패한다 | 허가를 `UseFargate` 조건 밖에 둔다 |
| 8 | Active Directory에 가입한 SVM의 Access Point에서는 데이터 조작을 위해 AD의 도메인 컨트롤러에 닿는다 | 도메인 컨트롤러에 닿지 않으면 약 3~5분 후부터 Access Point에 대한 `ListObjectsV2`, `GetObject`, `PutObject`가 `AccessDenied`가 아니라 `InvalidBucketState`("The request is not valid for the current state of the bucket")로 실패하고, `HeadBucket`은 성공과 `409 Conflict`를 번갈아 반환한다(ONTAP 9.19.1P4D1, 2회 관측). 규칙을 되돌리자 5분 이내에 회복했다. 다른 파일 시스템(ONTAP 9.19.1P4D3, 2026-12-09, 1회)에서는 실패의 시작이 규칙 삭제 65초 후였고, 규칙을 되돌린 뒤에도 `CopyObject`와 `PutObject`의 실패가 약 18분까지 간헐적으로 이어졌다 | 이 패턴에 전용 처리는 없다. 도메인 컨트롤러로의 경로(보안 그룹)를 유지한다. `HeadBucket`의 성공은 도달성의 증거가 되지 않는다 |

### 운영 투입 전 확인 항목

다음 표는 `dryRun=false`를 운영 볼륨에 사용하기 전에 순서대로 확인하는 항목입니다. 파라미터 이름, 명령의 `<stack>`, `<runId>` 등은 자신의 환경의 값으로 바꾸십시오. "미측정"이라고 쓴 기댓값은 이 패턴에서 측정하지 않은 값입니다. 확인한 뒤에 진행하십시오.

#### 연결과 권한

| 항목 | 확인 방법 | 기대하는 결과 | 실패 시 대처 |
|---|---|---|---|
| Access Point의 `NetworkOrigin`과 상태 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | 대상 Access Point의 `Lifecycle`이 `AVAILABLE`, `Vpc`가 `null`(인터넷 오리진). VPC 오리진에서는 VPC 밖에서 호출하는 Lambda 함수와 Step Functions가 닿지 않는다(AWS의 기재에서. 이 패턴에서의 실행은 미측정. 이유: 범위 밖) | `NetworkOrigin`은 생성 후에 바꿀 수 없다. 인터넷 오리진 Access Point를 만들고 `AccessPointAlias`와 `AccessPointArn`을 교체한다 |
| Access Point의 파일 시스템 사용자 | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`. `Identity`의 `Type`(`UNIX` 또는 `WINDOWS`)과 `UnixUser` 또는 `WindowsUser`의 `Name`을 읽는다 | UNIX root, root 이외의 사용자, Windows 사용자 중 어느 것을 사용할지를 [Access Point의 파일 시스템 사용자](#access-point의-파일-시스템-사용자)에서 정해 두었다. root 이외에서는 지울 수 없는 파일이 `DELETING`인 채로 남는다(실측은 "측정 기록"의 `pcuser`) | 사용자는 생성 후에 바꿀 수 없다. Access Point를 다시 만든다 |
| Access Point 정책이 다른 주체를 막는가 | 정책을 붙인 뒤, 이 스택 이외의 같은 계정의 역할(`s3:*`를 가진 것)로 테스트용 파일 1개에 `aws s3api delete-object --bucket <AccessPointAlias> --key <테스트용 키>`를 실행한다(운영 파일에서는 하지 않는다) | `AccessDenied`(미측정. 이유: 시간. "측정 기록"은 "정책 없이 통과한다"까지) | 성공했다면 Allow만 있는 정책은 다른 주체를 막고 있지 않다. `Deny`(`ArnNotEquals`의 `aws:PrincipalArn`)의 문을 추가하고, 스택의 역할로 통과하는 것과 다른 역할로 `AccessDenied`가 되는 것을 다시 확인한다 |
| 승인자 역할과 시작하는 사람의 역할이 IAM에서 나뉘어 있다 | `aws iam simulate-principal-policy --policy-source-arn <시작하는 사람의 역할> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`, 같은 형태로 승인자 역할에 `states:StartExecution` | 시작하는 사람의 역할은 `states:SendTaskSuccess`가 허용되지 않는다. 승인자 역할은 `states:StartExecution`이 허용되지 않는다 | 권한을 나눈다. 나눌 수 없는 경우는 `approver`와 `requestedBy`가 신고된 값임을 승인자에게 알리고, 사후에 CloudTrail의 `userIdentity`로 대조한다 |
| ONTAP 자격 증명의 권한 | 시크릿의 사용자가 관리자가 아니라 대상 볼륨의 파일을 읽기 전용으로 허용하는 REST 역할(`security login rest-role create -role <역할> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`)의 사용자일 것 | `maxFiles`를 1로 한 `selection=ATIME`의 dry run이 통과한다(이 역할에서의 동작은 미측정. 이유: 시간) | 통과하지 않으면 거부된 API를 `ontap_rest`의 로그에서 읽고, 역할에 추가할 범위를 최소로 정한다. 관리자 사용자를 사용하기로 판단했다면 이유와 범위를 승인자에게 제시한다 |
| ONTAP 관리 엔드포인트 인증서의 검증 | `OntapVerifySsl`의 값을 읽는다. `false`일 때 `OntapRestSecurityGroup`의 송신 대상을 확인한다 | `false`인 동안 송신은 ONTAP 관리 엔드포인트의 443과 AWS 서비스로의 경로뿐. 인증서를 검증하는 구성(`true`)은 현재 배포에서는 사용할 수 없다(함수는 환경 변수 `ONTAP_CA_CERT_PATH`의 인증서를 읽지만, 템플릿에는 인증서를 전달하는 설정이 없다. 미측정. 이유: 기술적으로 미착수) | 송신을 좁힌다. 검증이 필요할 때는 인증서를 함수로 전달하는 변경을 넣어, FSx for ONTAP의 인증서로 통과하는지를 먼저 확인한다 |
| ONTAP 관리 엔드포인트로의 수신 허가 | `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'`로 ID를 가져와, FSx for ONTAP의 네트워크 인터페이스의 보안 그룹의 인바운드 규칙에 이 ID로부터의 443이 있는지 확인한다 | 인바운드 규칙이 있다. `selection=ATIME`의 dry run(`maxFiles`를 1)이 통과한다 | 규칙을 추가한다. 타임아웃으로 실패하는 동안에는 재실행을 계속하지 않는다(ONTAP 쪽 인증 실패 횟수를 늘리지 않는다) |
| 네트워크 경로 | [네트워크 전제](#네트워크-전제)대로 `ontap_rest`와 Fargate가 닿는 곳을 확인한다. 공개 서브넷에 `ontap_rest`를 두지 않았을 것 | `maxFiles`를 1로 한 `selection=ATIME`의 dry run과, 5 GiB를 넘는 파일을 1개 포함한 dry run이 통과한다 | 경로를 추가한다(NAT 또는 VPC 엔드포인트). 공개 서브넷의 Lambda는 밖으로 나갈 수 없다 |
| 아카이브용 버킷의 버저닝 | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | `EnableArchiveVersioning=true`이면 `Enabled`, `false`(기본값)이면 `Suspended`(2026-12-08, `false`에서 1회). `Suspended`인 버킷에서는 `DeleteObject`가 이전 버전을 남기지 않는 `null` 삭제 마커를 붙인다 | 서명 기록이나 사본을 덮어쓰기와 삭제에서 되돌릴 수 있게 하고 싶을 때는 `EnableArchiveVersioning=true`로 하여 업데이트한다 |
| 가져오기 대상 부모 디렉터리의 ACL(NTFS 스타일) | Windows에서 `icacls \\<SVM의 DNS 이름>\<공유 이름>\<부모>`, 또는 ONTAP REST의 `/api/protocols/file-security/permissions/<SVM의 UUID>/<URL 인코딩한 경로>`를 읽는다 | Access Point의 사용자(또는 그 그룹)에 변경 권한의 ACE가 상속 포함(`(OI)(CI)`)으로 있다. 가져온 파일의 소유자는 Access Point의 사용자이며 ACL은 부모에서의 상속이 된다(ONTAP 9.19.1P4D3, 2026-12-09, 워크그룹과 AD 가입, 각 3회 이상) | 가져오기가 `AccessDenied`가 되고 아무것도 만들어지지 않을 때는 Access Point의 사용자를 부모의 ACL에 추가한다. 워크그룹에서 `icacls /grant`가 변환 오류로 실패하면 SID를 직접 넘겨 DACL을 쓴다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)) |
| ONTAP 감사(NTFS 스타일) | `curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/protocols/audit?svm.name=<SVM 이름>&fields=*"`와 부모의 SACL을 ONTAP REST로 읽는다 | `enabled`가 `true`, `events.file_operations`가 `true`, `log_path`가 접합 경로에 있는 로그용 볼륨. SACL이 있는 부모 아래에서 `CopyObject`가 4656(Create Object), `Source=HTTP`, SID만으로 기록된다. SACL이 없는 부모 아래는 0건(ONTAP 9.19.1P4D3, 2026-12-09, 각 3회 이상) | 기록이 없을 때는 부모의 SACL, 감사의 `enabled`, 로그를 닫았는지를 확인한다. 로그용 볼륨은 따로 만든다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)) |
| LDAP의 UNIX 사용자(UNIX 스타일. ns-switch와 캐시) | `curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/name-services/ldap?svm.name=<SVM 이름>&fields=*"`, `curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/svm/svms/<SVM의 UUID>?fields=nsswitch"`, `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | LDAP 구성의 `schema`가 `RFC-2307`, `servers`와 `base_dn`이 자신의 LDAP, ns-switch의 `passwd`와 `group` 양쪽에 `ldap`가 있다. 이름을 지정한 Access Point가 `AVAILABLE`. 가져온 파일의 소유자가 LDAP의 `uidNumber`와 `gidNumber`(ONTAP 9.19.1P4D3, 2026-12-09, 3회 이상). LDAP을 멈춰도 해석된 사용자의 데이터 조작은 32분 25초 계속되었으나(96/96), `uidNumber`의 변경은 반영되지 않았다 | `FAILED`는 이름, LDAP의 구성, ns-switch의 순서로 읽는다([LDAP의 Access Point가 FAILED가 될 때의 보는 법](#ldap의-access-point가-failed가-될-때의-보는-법)). `uidNumber`를 바꾸는 운용이 있을 때는 반영을 파일의 소유자로 확인한다. 반영시키는 수단은 측정하지 않았다 |
| OIDC의 ID를 호출 측으로 할 때의 신뢰 정책 | `aws iam get-role --role-name <역할 이름> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12자리> --name <Access Point 이름>` | 신뢰 정책의 조건이 `aud`와 `sub` 등 IAM의 OIDC 기본 조건 키뿐. 허용되지 않은 사용자의 토큰에서는 맡기가 `AccessDenied`(3/3). Access Point의 정책이 역할을 이름으로 허용하고, 그 밖은 거부한다(2026-12-09, 각 3회) | 조건에 그룹(`cognito:groups` 등)을 쓰면 `create-role`이 `MalformedPolicyDocument`로 거부한다(2회). `sub`로 좁히거나, 앱 클라이언트를 나누는 설계로 한다(후자는 미측정. 이유: 시간). 실패한 맡기는 사용한 trail에 남지 않았으므로, 클라이언트 측의 오류로 구분한다 |
| NFSv4의 감사 ACE(UNIX 스타일) | `curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/protocols/nfs/services/<SVM의 UUID>?fields=protocol"`, `nfs4_getfacl <부모의 경로>`, `curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/protocols/audit?svm.name=<SVM 이름>&fields=*"` | `v40_features.acl_enabled`와 `v41_features.acl_enabled`가 `true`, 부모에 `U:fdSF:EVERYONE@`의 감사 ACE, 감사가 `enabled`. S3 경로는 `4656`(Create Object), `4663`(Read Object), `Source=HTTP`, 숫자의 uid와 gid로 기록된다. 감사 ACE가 없는 부모 아래는 0건(ONTAP 9.19.1P4D3, 2026-12-09, 각 3회) | NFSv4의 ACL을 활성화하고 나서 `nfs4_setfacl`을 사용한다(기본값은 `false`). NFS의 읽기가 0건일 때는 클라이언트의 페이지 캐시를 버리고 나서 읽는다. 로그를 닫은 뒤에 읽는다([UNIX 볼륨에서 NFSv4의 감사 ACE를 붙여 감사하는 절차](#unix-볼륨에서-nfsv4의-감사-ace를-붙여-감사하는-절차)) |
| CloudTrail의 데이터 이벤트(가져오기 호출자의 기록) | `aws cloudtrail get-event-selectors --trail-name <trail 이름>`으로 `AWS::S3::AccessPoint`가 대상인지 확인한다 | 전달 대상 S3의 로그에 `CopyObject`의 `userIdentity`, 놓는 위치의 키, `x-amz-copy-source`가 남는다. 이벤트에서 로그 파일이 놓이기까지의 지연은 최대 457초(122건, AD 가입), 최대 301초(36건, 워크그룹). 파일 시스템 쪽 사용자는 나오지 않는다 | 기본으로는 기록되지 않는다. 가져오기 전에 활성화한다. 지연되는 동안 기록이 보이지 않는다고 해서 반드시 가져오기의 실패인 것은 아니다 |

#### 승인, 삭제, 되돌리기

| 항목 | 확인 방법 | 기대하는 결과 | 실패 시 대처 |
|---|---|---|---|
| 첫 실행의 입력 | 입력에 `storageClass`를 쓴다. `maxFiles`를 20으로 한다. `dryRun`은 쓰지 않는다 | 원장의 `archiveKey` 객체의 `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass`가 선택한 클래스와 일치한다 | 다른 클래스로 복사된 경우, 그 사본은 최소 보관 기간분의 요금이 남는다. 지우고 새 `runId`로 다시 한다 |
| 통지 메일의 구독 | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | `PendingConfirmation`이 없다. dry run의 승인 요청 메일이 도착한다. 메일을 수신할 수 없는 시험용 스택에서는 `PendingConfirmation`이 남고, 승인은 Parameter Store의 토큰으로 통과한다(2026-12-08, 1회) | 구독 확인 링크를 누른다. 도착하지 않을 때는 스팸 분류와, 수신처가 공유 수신처인지를 확인한다. 운영에서는 수신할 수 있는 공유 주소로 한다 |
| 승인 대기 경보의 설정 | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours`가 `ApprovalTimeoutHours`보다 작다(기본은 24와 72) | `ApprovalAlarmHours`가 `ApprovalTimeoutHours` 이상이면 승인 대기가 시간 초과로 끝날 때까지 경보가 울리지 않습니다. `ApprovalAlarmHours`를 작게 하여 업데이트한다 |
| 자기 승인의 거부 | 시작한 사람과 같은 주체로 승인한다(`send-task-success`) | `APPROVAL_REFUSED`이며, 아무것도 `DELETED`가 되지 않는다 | `RequireSeparateApprover`가 `true`인지 확인한다 |
| 승인 대기 중의 변경 | dry run이 아니라 테스트용 볼륨에서, 승인 전에 NFS로 파일 1개를 고쳐 쓴다 | 승인 후 그 파일이 `CHANGED`로 남는다 | 원장의 `etag`와 `size`를 확인하고 `delete` 함수의 로그를 읽는다 |
| dry run 후의 `selection=ATIME` | `selection=ATIME`의 dry run(`olderThanDays`를 1 이상) 후에, 같은 입력으로 한 번 더 `selection=ATIME`을 돌린다. 볼륨의 설정은 `GET /api/private/cli/volume?volume=<볼륨 이름>&fields=atime_update,atime_update_period`(ONTAP REST)로 읽는다 | 2회째는 0건이 된다(`atime_update=true`, `atime_update_period=0`인 볼륨에서 3회 중 3회. 읽은 파일의 atime이 현재 시각이 된다). 새 atime이 ONTAP의 파일 목록에 나타나기까지, 읽기 후 7초보다 뒤, 28초 이내의 지연이 있다 | 같은 후보를 운영에서 선택하고 싶을 때는 `selection=MTIME`으로 한다. dry run 후에 atime을 되돌린 직후의 선택이 0건이 되는 경우가 있으며, 2회의 관측은 설명하지 못했다(8초 후와 80초 후에는 선택되었다) |
| 되돌리기 통합 실행 | 작은 파일을 지우고 `restore`를 실행한다. 이어서, 같은 키를 Access Point에 다른 내용으로 써 둔 뒤에 되돌리는 대조와, 아카이브용 버킷의 사본을 지운 뒤에 되돌리는 대조를, 테스트용 파일로 한다 | `RESTORE_VERIFIED`, `reapply.sh`와 `manifests/<runId>-restore-<restoreRunId>-result.json`이 쓰인다. 소요 시간이 선택한 클래스와 `tier`의 실측(되돌리기 절)에 가깝다. 같은 키가 있을 때는 항목이 `EXISTS`이며 볼륨의 파일은 써 둔 내용 그대로. 사본이 없을 때는 항목이 `FAILED`(`S3.NoSuchKeyException`)이고, `outcome`이 `COMPLETED_WITH_ERRORS`, 원장이 `DELETED`인 채로 `restoreOutcome=FAILED`와 `restoreError`를 가진다(2026-12-08, 각 1회. 이때의 `EXISTS`의 이유는 실행의 출력에만 있었다) | 되돌리기 대기의 설정을 [복원 대기 간격](#복원-대기-간격)에서 확인한다. 결과 파일이 없으면 스택이 결과 파일을 쓰는 버전인지 확인한다 |
| 서명 검증과 공개 키의 보존 | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing`(`boto3`를 설치한 Python으로 실행한다), `aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | 모든 기록이 `OK`이며 마지막 행이 `OK    chain head matches the last record (<N> records)`. `resume` 회도 그 회의 매니페스트와 대조되어 `OK`(2026-12-08의 실기에서는 `resume` 전의 버전에서 최초 회가 `BREAK`, 수 밀리초 차이의 병렬 승인에서 3건의 `BREAK`가 나왔고, 둘 다 고쳤다. 고친 버전은 단위 테스트만). 공개 키 파일을 스택 밖에 보존했다 | `BREAK`는 원장 또는 기록의 변경. [장애 시 대처](#장애-시-대처)의 "승인자 또는 시작하는 사람의 자격 증명 유출 의심"으로 |

#### 모니터링과 정지

| 항목 | 확인 방법 | 기대하는 결과 | 실패 시 대처 |
|---|---|---|---|
| 경보의 연동 | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`, 경보 1개에 `aws cloudwatch set-alarm-state --alarm-name <경보 이름> --state-value ALARM --state-reason drill` | 모두 `OK` 또는 `INSUFFICIENT_DATA`. `set-alarm-state` 후에 통지 메일이 도착한다(이 상태 변경은 다음 평가까지). 다만 실행이 1회도 없는 동안은 데이터가 없다 | 메일이 도착하지 않으면 토픽의 구독, 토픽의 정책, 키의 정책(`cloudwatch.amazonaws.com`)을 확인한다 |
| `watchdog`의 동작 | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <3시간 전의 UTC> --end-time <현재의 UTC> --period 900 --statistics SampleCount` | 15분마다 1건 이상의 데이터가 있다 | `/aws/lambda/<stack>-watchdog`의 로그와 스케줄 규칙을 확인한다 |
| 정지 훈련 | 테스트용 볼륨에서 승인 후에 `aws stepfunctions stop-execution`을 실행하고, `aws stepfunctions list-map-runs --execution-arn <부모 실행의 ARN>`으로 자식 실행의 상태를 읽는다 | 부모의 정지로 자식 실행이 어떻게 되는지를 기록한다(미측정. 이유: 시간). `APPROVED` 항목이 남고, 다른 실행의 `claim`으로는 삭제되지 않는다("측정 기록") | 자식 실행이 멈추지 않는 경우는 `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`을 병용하는 절차로 한다. 해제는 `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| 원장 복원 훈련 | 검증용 환경에서 `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'`을 확인하고, `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time`을 실행한다 | `PointInTimeRecoveryStatus`가 `ENABLED`. 새 이름의 테이블이 만들어진다(복원은 새 테이블이 된다) | 복원한 테이블에서 원래 테이블로 항목을 다시 쓰는 절차를 이 훈련에서 정한다. 확인 후 검증용 테이블은 지운다 |

#### 용량, 시간, 비용

| 항목 | 확인 방법 | 기대하는 결과 | 실패 시 대처 |
|---|---|---|---|
| Lambda 동시 실행 수 | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions`가 `MapConcurrency`의 몇 배이다 | `Lambda.TooManyRequestsException`이 계속되면 항목은 `FAILED`가 된다. `MapConcurrency`를 낮추거나 Service Quotas에서 상향을 요청한다 |
| `MapConcurrency` | [병렬도 결정 방법](#병렬도-결정-방법)으로 출발점을 정하고, 실행 중에 FSx for ONTAP의 `NetworkThroughputUtilization`과 업무 클라이언트의 지연 시간을 본다 | 사용률의 최댓값이 58 % 이하, 클라이언트의 p99가 실행 전의 2배 이내 | `MapConcurrency`를 1 낮춘다 |
| 되돌리기의 폴링 간격 | `RestoreMaxWaitHours`에 대해 [복원 대기 간격](#복원-대기-간격)의 표의 값 이상의 `RestorePollMinutes` | 표의 값 이상. `Rules`가 있는 버전에서는 부족한 조합(1분과 24시간 이상 등)은 업데이트 시점에 거부된다(`Rules`의 평가는 CloudFormation 자체에서는 미확인. 먼저 거부되는 조합 `1`과 `72`, 받아들이는 조합 `4`와 `72`를 변경 세트로 1회씩 시험한다). `Rules`가 없는 버전에서는 업데이트가 통과하고 첫 되돌리기가 `InvalidConfiguration`으로 실패한다(2026-12-08, 1회). 1회 폴링의 실제 이벤트 수를 `aws stepfunctions get-execution-history --execution-arn <자식 실행의 ARN> --reverse-order --max-items 1 --query 'events[0].id'`로, 1회째와 2회째의 폴링 뒤에 읽어 차이를 구한다 | 14보다 크면 표의 최솟값을 다시 계산한다 |
| 가져오기의 복원 대기와 승인의 유효 기간 | 가져오기에서 S3 Glacier의 `Standard` 이하 복원을 사용할 때, (파일 수 ÷ `MapConcurrency`, 올림) × (복원 소요 + `RestorePollMinutes`)가 `ApprovalValidityHours` 미만인지 추정한다. `MapConcurrency=1`에서는 파일 수 × (복원 소요 + `RestorePollMinutes`) | 추정이 `ApprovalValidityHours`보다 짧다. 참고(2026-12-09~2026-12-10, 각 1회): S3 Glacier Flexible Retrieval의 `Standard`는 5개 파일을 `MapConcurrency=5`로 가져와 복원이 3시간 1분~3시간 11분, 실행 전체가 3시간 30분 26초(`ApprovalValidityHours=1`은 5/5가 `APPROVAL_EXPIRED`, 24는 5/5가 `INGEST_VERIFIED`). `MapConcurrency=1`의 직렬은 17시간 31분 14초(24에서 5/5가 `INGEST_VERIFIED`). S3 Glacier Deep Archive는 `ApprovalValidityHours=72`에서 `Standard`가 8시간 30분 35초, `Bulk`가 36시간 31분 36초. 이 값은 한 환경의 것이며 일반 법칙이 아니다 | 추정이 `ApprovalValidityHours`를 넘을 때는 `MapConcurrency`를 올리거나 `ApprovalValidityHours`를 늘린다. 넘어서 거부된 항목은 `approvalExpired`에 나온다(복원 요금은 이미 낸 뒤) |
| 규모와 소요 시간 | [규모와 소요 시간](#규모와-소요-시간)에서 건수로 소요 시간과 상태 전이의 비용을 추정한다 | 1회 실행이 승인자가 목록을 확인할 수 있는 건수이며, 예정한 시간대에 들어간다 | `prefix`로 나누고 `maxFiles`를 정해 반복한다 |
| 보존 기간의 결정 | 원장, `manifests/`, dry run의 사본, 로그의 보존 기간을 기록을 관리하는 사람과 정한다 | 정한 기간과 기한 후의 삭제 방법이 문서에 있다 | 정해질 때까지 원장과 `manifests/`는 지우지 않는다 |

#### 변경과 철거

| 항목 | 확인 방법 | 기대하는 결과 | 실패 시 대처 |
|---|---|---|---|
| 업데이트 전의 변경 세트 확인 | `sam deploy`의 변경 세트 확인(`confirm_changeset = true`)에서 `aws cloudformation describe-change-set --change-set-name <이름> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"`를 읽는다 | 버킷, 원장 테이블, KMS 키의 교체가 없다 | 교체가 있을 때는 실행하지 않는다. [배포 후에 바꾸지 않는 파라미터](#배포-후에-바꾸지-않는-파라미터)를 확인한다 |
| 배포 후에 바꾸지 않는 파라미터 | [배포 후에 바꾸지 않는 파라미터](#배포-후에-바꾸지-않는-파라미터)와, 승인 대기 중인 실행이 없을 것(`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`) | 실행 중인 실행이 없다 | 실행이 끝날 때까지 기다린다. 멈추는 경우는 [장애 시 대처](#장애-시-대처)로 |
| `ApprovalSigning`의 전환 | 전환 전에 `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`과, 원장에서 `APPROVED`, `INGEST_APPROVED` 항목이 없는지 확인한다(가져오기는 `<IngestStateMachineArn>`도) | 승인 대기 중인 실행과, 승인했지만 아직 실행하지 않은 항목이 없다. 전환하면 서명 키가 새로 만들어지고, 전환 전에 승인한 가져오기는 모두 `APPROVAL_SIGNATURE_INVALID`로 거부된다(가져오기 2회의 전체 10개 파일, 2026-12-08). 아카이브의 삭제는 구현에서의 도출이며 실기에서는 관측하지 않았다 | 전환한 후에는 승인했지만 아직 실행하지 않은 가져오기와 삭제를 승인부터 다시 한다. 전환 전의 기록을 이전 키로 검증할 수 있는지는 확인하지 않았다 |
| 철거 전의 보존 | 공개 키([서명 키의 보존](#서명-키의-보존)), 원장의 내보내기, `manifests/`의 사본, Step Functions 실행 이력의 내보내기(종료 후 90일이 지나면 가져올 수 없다) | 내보낸 파일이 스택 밖에 있다 | 보존한 뒤에 `aws cloudformation delete-stack`을 실행한다 |
| Lambda 런타임의 기한 | `python3.13`의 폐지 예정일은 2029-06-30([AWS의 기재](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html), 2026-12-08 확인. 예정일이며 바뀔 수 있다) | 기한의 6개월 전에 갱신 계획이 있다 | `template.yaml`의 `Runtime`을 새로운 것으로 바꾸고, `tests/`와 dry run을 통과시킨다 |
| 파일 시스템의 유지 보수 시간 | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | 실행의 시간대와 겹치지 않는다(겹쳤을 때의 동작은 미측정. 이유: 의도해서 일으킬 수 없음) | 시간대를 옮긴다 |
| ONTAP 감사를 활성화한 볼륨의 철거 | 철거 전에 `curl -sk --user fsxadmin -X DELETE "https://<관리 엔드포인트>/api/protocols/audit/<SVM의 UUID>"`로 감사 설정을 삭제하고, `GET /api/protocols/audit?svm.name=<SVM 이름>`으로 비어 있음을 확인한다 | 감사 설정이 없어지고, 로그용 볼륨과 SVM을 삭제할 수 있다(ONTAP 9.19.1P4D3, 2026-12-09, 1회) | 설정이 남아 있으면 로그용 볼륨의 삭제가 30분을 기다려도 끝나지 않고(`Cannot delete the volume because it is configured to hold audit logs`), SVM의 삭제가 `BadRequest`로 멈췄다. 삭제 직후에는 "Final consolidation is in progress"로 500이 반환되었고, 2번째에 성공했다 |

아카이브 행의 확인이 끝나면 [운영 실행](#운영-실행)으로 갑니다.

### 장애 시 대처

통지를 받으면 먼저 "보일 결과" 열에서 원인을 좁히고 "대처" 열로 진행합니다. 경보는 실행의 끝에 내보내는 메트릭에서 약 5분 후에 `OK`로 돌아옵니다. `OK`로 돌아와도 파일의 상태는 바뀌지 않았습니다. 경보의 목록은 "Success Metrics"의 "Measurement Method"에 있습니다.


| 증상 또는 경보 | 확인 방법 | 보일 결과 | 대처 |
|---|---|---|---|
| 실행 실패의 통지(`ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm`, 실패 EventBridge 규칙의 메일) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`, `aws stepfunctions get-execution-history --execution-arn <실행의 ARN> --reverse-order --max-items 20` | 끝의 `ExecutionFailed`의 `error`와 `cause`. 승인 전에 실패한 실행은 아무것도 삭제하지 않았다 | 입력의 오류(사용이 끝난 `runId`, `dryRun`의 문자열)는 고쳐서 새 `runId`로 실행한다. 권한의 오류는 `delete` 등의 함수의 로그 `/aws/lambda/<stack>-<함수 이름>`을 읽는다. 승인 후에 실패한 경우는 "삭제의 정체" 행으로 |
| 승인 대기 경보(`ApprovalPendingAlarm`, `WatchdogHeartbeatAlarm`) | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`, `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | 기다리고 있는 `runId`와 그 경과 시간. 구독이 `PendingConfirmation`이면 메일이 도착하지 않은 것 | 승인자에게 알린다. 승인하지 않을 경우는 거부(`aws stepfunctions send-task-failure`)하거나 `ApprovalTimeoutHours`로 끝나기를 기다린다. 어느 쪽이든 아무것도 삭제되지 않는다. `WatchdogHeartbeatAlarm`일 때는 `/aws/lambda/<stack>-watchdog`의 로그와 스케줄 규칙을 확인한다 |
| 삭제의 정체(`FilesStuckDeletingAlarm`) | 원장의 쿼리("중단된 삭제의 복구"의 원장 쿼리)로 `DELETING`과 `APPROVED`가 남은 항목을 읽는다 | 남은 키, `status`. 결과 JSON의 `stuckDeleting`과 `notDeleted` | 같은 `runId`에 `"resume": true`를 붙여 아카이브 상태 머신을 시작한다("중단된 삭제의 복구"). `reconcile`이 정리하고, 남은 파일은 다시 승인을 요청한다 |
| 가져오기에서 복사되지 않은 항목(`IngestFailedAlarm`, `IngestNotCopiedAlarm`) | 가져오기 결과 JSON(`manifests/<runId>-result.json`)의 `approvalExpired`와 `notCopied`, 원장에서 `FAILED`인 항목의 `reason` | 승인의 기한이 지난 항목은 `approvalExpired`에 나오고, 원장의 `notCopiedReason`이 `APPROVAL_EXPIRED`. 서명이 맞지 않은 항목은 항목의 결과가 `NOT_APPROVED`(`reason`은 `APPROVAL_SIGNATURE_INVALID`)이며 결과의 `notCopied`에 실린다. 원장은 `INGEST_APPROVED`인 채로 이유는 붙지 않는다. 아무것도 지워지지 않았다 | 승인 기한 초과는 `ApprovalValidityHours`를 올리거나 가져오기의 `tier`를 `Standard`로 하여 가져오기를 다시 실행한다(복원 요금은 이미 지불한 뒤). `FAILED`는 원장의 `reason`과 `ingest` 함수의 로그를 읽는다 |
| 사본의 불일치(`FilesMismatchAlarm`) | 원장에서 `MISMATCH`인 항목을 읽고, `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED`로 사본의 체크섬을 읽는다 | 원본 파일은 삭제되지 않았다(`MISMATCH`는 삭제 대상에서 제외된다). 원장의 값과 버킷의 값이 다르다 | 같은 `runId`는 사용할 수 없다. 원인(변경, 전송 실패)을 조사하여 새 `runId`로 다시 한다. 불일치 사본은 최소 보관 기간을 확인한 뒤에 지운다 |
| 되돌리기의 불일치(`RestoreMismatchAlarm`) | 원장에서 `RESTORE_MISMATCH`인 항목을 읽는다 | Access Point에 있는 사본이 원장과 일치하지 않는다 | 아카이브용 버킷의 사본이 올바른지 확인하고 `"retryMismatched": true`를 붙여 되돌리기를 실행한다(Access Point의 불일치 사본이 덮어써진다) |
| 실패한 항목(`FilesFailedAlarm`) | 원장에서 `FAILED`인 항목을 읽고, 원장의 `reason`과 해당 함수의 로그를 읽는다 | 실패한 단계(복사, 해시 계산, 삭제)와 이유. 스로틀이면 `Lambda.TooManyRequestsException` | 스로틀은 `MapConcurrency`를 낮춘다. 권한은 `AccessDenied`의 주체와 조작을 확인한다. 다시 하는 것은 새 `runId` |
| 되돌리기가 끝나지 않는다 | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`, 원장의 `restoreOutcome` | `ongoing-request="true"`는 복원 중. `RESTORE_TIMEOUT`은 `RestoreMaxWaitHours`의 초과 | 복원의 대기 시간은 클래스와 `tier`로 정해진다(되돌리기 절의 실측). 초과한 항목은 다시 한 번 되돌리기를 실행한다(복원의 이중 요청은 진행 중으로 취급된다) |
| 잘못된 아카이브 의심(의도하지 않은 파일을 선택했다. 아직 승인하지 않았다) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | 승인 대기 중인 실행. 파일은 삭제되지 않았다 | 승인하지 않고 거부한다(`send-task-failure`). 사본은 최소 보관 기간의 요금이 남으므로, 지우기 전에 확인한다 |
| 잘못된 삭제 의심(승인 후에 사라진 파일이 있다) | `aws stepfunctions stop-execution --execution-arn <부모 실행의 ARN> --cause "<이유>"`, `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. 원장에서 `DELETED`인 항목을 읽는다 | 멈춘 뒤에는 새 삭제 호출이 거부된다(자식 실행이 멈추는 방식은 미측정. 이유: 시간. 정지 훈련에서 확인한다). 사라진 항목은 아카이브용 버킷에 사본이 있다 | "되돌리기" 상태 머신으로 되돌린다. 대기 시간은 실측 1회의 값으로, `Standard`의 S3 Glacier Flexible Retrieval이 3시간 10분, `Bulk`가 5시간 28분, S3 Glacier Deep Archive가 약 8시간 21분(첫 번째 파일). 원인을 확인했으면 `aws lambda delete-function-concurrency --function-name <stack>-delete`로 정지를 푼다 |
| 승인자 또는 시작하는 사람의 자격 증명 유출 의심 | CloudTrail의 `SendTaskSuccess`(관리 이벤트)와 `DeleteObject`(데이터 이벤트)의 `userIdentity`를 원장의 `approvedBy`와 대조한다. `python3 tools/verify_approval_chain.py ...`를 실행한다 | 승인 기록과 CloudTrail이 일치한다. `BREAK`는 원장 또는 기록의 변경 | 의심되는 역할의 권한을 IAM에서 제거하고, `aws ssm delete-parameter --name /<stack>/approvals/<runId>`로 승인 대기 토큰을 지운다(실행은 시간 초과로 끝나며 아무것도 삭제되지 않는다). 원장과 `manifests/`를 보전한다(아래 행) |
| 원장의 파손 또는 소실 | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED`와 복원할 수 있는 범위(`EarliestRestorableDateTime`, `LatestRestorableDateTime`). 복원할 수 있는 기간은 `RecoveryPeriodInDays`를 지정하지 않을 때 기본으로 최근 35일입니다. 템플릿은 지정하지 않았습니다([Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html), 2026-12-08 확인) | `aws dynamodb restore-table-to-point-in-time`으로 새 이름의 테이블에 복원한다. 원래 테이블로의 다시 쓰기는 원장 복원 훈련에서 정한 절차에 따른다. 복원하는 동안은 새 실행을 시작하지 않는다 |
| ONTAP REST에 닿지 않는다, 인증이 실패한다 | `/aws/lambda/<stack>-ontap-rest`의 로그, `OntapRestSecurityGroup`의 송신과 FSx for ONTAP 쪽의 수신 | 타임아웃으로 실패할 때는 `ontap_rest` 함수에서 ONTAP 관리 엔드포인트까지의 네트워크 경로(보안 그룹, 서브넷의 경로)가 원인입니다. 인증이 실패할 때는 시크릿의 값이 ONTAP 관리 사용자의 비밀번호와 다릅니다 | 인증 실패를 거듭하지 않는다(ONTAP 관리 사용자는 인증 실패의 반복으로 잠기는 설정이 있다. 횟수는 ONTAP 문서에서 확인). 값을 고친 뒤에 `maxFiles`를 1로 하여 다시 실행한다 |
| Fargate 태스크가 끝나지 않는다, 실패한다 | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`, `/ecs/<stack>-archive-task`의 로그 | 태스크가 `FargateTimeoutSeconds`(기본 7,200초)를 넘으면 `States.Timeout`으로 멈추고, 1회 재시도한 뒤 그 항목이 `FAILED`가 됩니다 | 이미지 가져오기(ECR), 네트워크 경로, 메모리 부족(로그)을 확인한다. 고쳤으면 새 `runId`로 다시 한다 |
| Access Point 조작이 `InvalidBucketState`로 실패한다(AD에 가입한 SVM) | [배포와 운영의 전제 조건](#배포와-운영의-전제-조건)의 8 | 도메인 컨트롤러에 대한 도달성의 결여(실측의 증상. 다른 환경의 1회 측정에서는 시작이 65초 후, 규칙을 되돌린 뒤의 실패가 약 18분까지 이어졌다) | 보안 그룹의 규칙을 되돌린다. `HeadBucket`의 성공은 도달성의 증거가 되지 않는다 |
| 아카이브 복사(`CopyArchive`, `CopySecond`, Fargate의 멀티파트 복사)가 `AccessDenied`가 되고 아카이브용 버킷에 아무것도 만들어지지 않는다(2026-12-21에 다른 환경에서 관측한, Access Point를 복사 원본으로 한 방향) | CloudTrail 데이터 이벤트에서 실패한 `CopyObject`와 같은 초에 `userIdentity.invokedBy`가 `AWS Internal`인 `GetObject`가 403인지 확인한다. NTFS 스타일이면 ONTAP 감사에 그 복사의 기록이 있는지 확인한다 | 내부 `GetObject`가 403이고 ONTAP 감사에 기록이 없다면, 거부는 ONTAP에 도달하기 전에 일어난 것이다. 2026-12-21의 관측(`ap-northeast-1`, 1세대 `SINGLE_AZ_1` 파일 시스템 1개, ONTAP 9.19.1P4D3, 9개 조건을 각 1회, 모두 403)에서는 IAM 역할, Access Point 정책, 부모 ACL을 바꿔도 결과는 바뀌지 않았고, 버킷에서 Access Point로의 복사와 같은 Access Point 안에서의 복사는 성공했다. 이 저장소에서는 Step Functions의 `copyObject`로 재현을 시도하지 않았다 | 원인은 특정되지 않았다. Access Point에서 `GetObject`로 읽고 버킷에 `PutObject`(큰 파일은 멀티파트)로 쓰는 방법은 같은 날 통과했다(SHA-256 일치, 2개 파일). 데이터가 클라이언트를 거치므로, 이 패턴의 Lambda나 Fargate에서는 실행 시간과 대역폭을 확인한다. 자세한 기록(일본어)은 [Access Point를 복사 원본으로 한 서버 측 복사가 403이 되는 현상의 기록](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md) |
| 가져오기가 `AccessDenied`가 되고 놓는 위치에 아무것도 만들어지지 않는다(NTFS 스타일) | 놓는 위치의 부모 ACL을 `icacls`나 ONTAP REST로 읽는다. CloudTrail의 `CopyObject`의 `errorCode` | 부모의 ACL에 Access Point의 사용자도 그 그룹도 없다(워크그룹은 6/6, AD 가입은 7/7이 거부되었다). 암묵적으로 만들어지는 디렉터리도 만들어지지 않는다 | Access Point의 사용자(또는 그 그룹)를 부모의 ACL에 변경 권한으로 추가하고 다시 가져온다. 절차는 [가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용) |
| ONTAP 감사에 가져오기의 기록이 없다(NTFS 스타일) | 감사 설정을 되읽고(`enabled`, `events.file_operations`, `log_path`), 부모의 SACL을 읽는다. 로그를 닫은 뒤에 로그 파일을 읽는다 | SACL이 없는 부모 아래는 0건. S3 경로는 `Source=HTTP`, SID뿐으로 기록되며, `CopyObject`와 `PutObject`는 같은 형태로 기록된다 | 부모에 SACL을 붙인다. 호출한 IAM 주체는 CloudTrail의 데이터 이벤트로 확인한다 |
| LDAP의 UNIX 사용자의 Access Point가 `FAILED`(UNIX 스타일) | `aws fsx describe-s3-access-point-attachments --names <이름> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`, `curl -sk --user fsxadmin "https://<관리 엔드포인트>/api/svm/svms/<SVM의 UUID>?fields=nsswitch"` | 생성의 약 40초 후에 `FAILED`, `Message`가 `Failed to lookup the provided user in ONTAP.`. `OntapError`는 `FAILED` 어느 것이든 비어 있다 | 이름이 LDAP에 있는지, LDAP의 구성, ns-switch의 `passwd`와 `group` 양쪽의 `ldap`를 확인한다. 고친 뒤에 `FAILED`인 Access Point를 `aws fsx detach-and-delete-s3-access-point --name <이름>`으로 지우고 다시 만든다 |
| LDAP 서버가 멈췄다(UNIX 스타일) | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`, LDAP 서버의 포트 389의 통신 | 해석된 사용자의 Access Point는 `AVAILABLE`인 채이며, `CopyObject`와 `PutObject`가 계속된다(32분 25초에 96/96, 6시간에 150/150). 한 번도 해석하지 않은 이름의 생성은 `FAILED` | LDAP을 되돌린다. 멈춰 있는 동안에 새 이름의 Access Point를 만들지 않는다. `MISCONFIGURED`는 32분 25초와 6시간의 정지에서는 나오지 않았고, 6시간보다 긴 정지는 측정하지 않았다 |
| OIDC의 ID의 역할을 맡을 수 없거나, Access Point가 `AccessDenied` | 클라이언트 측의 오류, `aws iam get-role --role-name <역할 이름> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12자리> --name <Access Point 이름>`, CloudTrail의 `errorMessage` | 맡기의 실패는 `Not authorized to perform sts:AssumeRoleWithWebIdentity`(3/3). Access Point의 거부는 `with an explicit deny in a resource-based policy`(3/3). 실패한 맡기는 사용한 trail에 나오지 않았다 | 맡기의 실패는 신뢰 정책의 `aud`와 `sub`를 토큰의 값과 비교한다. Access Point의 거부는 정책의 `aws:PrincipalArn`에 역할이 있는지를 읽는다 |
| 증적의 보전(인시던트 후) | 원장 쿼리의 결과, `manifests/`의 사본, `aws stepfunctions get-execution-history`의 내보내기, `aws cloudwatch describe-alarm-history --alarm-name <경보 이름> --history-item-type StateUpdate`, 함수의 로그 | 내보낸 파일이 스택 밖에 있다. Step Functions의 이력은 종료 후 90일, 경보의 이력은 30일이 지나면 가져올 수 없다 | 스택의 삭제나 로그 보존 기간의 변경 전에 한다 |

### 중단된 삭제의 복구

삭제 도중에 Lambda 함수가 멈추거나 재시도가 소진되는 등으로 원장에 `DELETING` 또는 `APPROVED`가 남는 일이 있습니다. 경보가 `OK`로 돌아와도 파일의 상태는 바뀌지 않습니다. 통지를 받으면 다음 명령으로 그 `runId`의 원장에 `DELETING` 또는 `APPROVED`가 남아 있지 않은지 확인합니다(`status`와 `key`는 DynamoDB의 예약어이므로 식 안에서는 `#s`, `#k`로 바꿔 놓았습니다). `:a`와 `:b`의 값을 바꾸면 `FAILED` 등의 항목도 찾을 수 있습니다.

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

남아 있는지는 결과의 `COMPLETED_WITH_ERRORS`, `stuckDeleting`, `notDeleted`와 `FilesStuckDeletingAlarm`으로도 알 수 있습니다. 같은 `runId`에 `"resume": true`를 붙여 아카이브 상태 머신을 시작하면 `reconcile`이 다음과 같이 정리하고, 남은 파일에 대해 다시 승인을 요청합니다.

| 원장 | Access Point | 정리 결과 |
|---|---|---|
| `DELETING` | 파일이 없다 | `DELETED`(삭제는 끝나 있었다. `reconciled: true`) |
| `DELETING`, `APPROVED` | 파일이 있고 ETag와 크기가 원장과 같다 | `VERIFIED`로 되돌린다. 삭제하려면 새 승인이 필요하다 |
| `DELETING`, `APPROVED` | 파일이 있고 원장과 다르다 | `CHANGED` |
| 어느 쪽이든 | 그 항목을 가진 실행이 아직 동작 중이다 | 건드리지 않는다 |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

`ApprovalSigning=true`(기본값)일 때도 같은 `runId`로 `"resume": true`를 사용할 수 있습니다. `resume`의 승인은 최초의 서명 기록(`manifests/<runId>-approval-signed.json`)을 바꾸지 않고, 다음 회의 기록으로서 `manifests/<runId>/resume-<n>-approval-signed.json`(`n`은 2부터)에 추가됩니다. 이전 기록은 남고 같은 서명 연쇄에 이어집니다. 같은 `runId`의 승인은 50회까지입니다. 넘었을 때는 새 `runId`로 다시 선택합니다.

재개한 회는 새로운 승인의 대상입니다. 그 회의 매니페스트는 최초 회의 `manifests/<runId>.json`을 덮어쓰지 않고, `manifests/<runId>/resume-<n>.json`(항목 목록은 `resume-<n>-items.json`)에 쓰입니다. 최초의 승인이 서명한 매니페스트는 바뀌지 않습니다. 새로운 승인이 무엇을 대상으로 하는지는 `manifests/<runId>/resume-<n>.json`을 열어 확인합니다. 승인 요청의 통지는 `Manifest: s3://.../<manifestKey>`로 이 회의 키를 나타냅니다. `tools/verify_approval_chain.py`는 각 기록을, 그 기록의 `manifestKey`가 가리키는 매니페스트와 대조합니다. 승인의 서명을 사용하지 않을 때(`ApprovalSigning=false`)는 지킬 기록이 없으므로 회는 1인 채로, 매니페스트는 종래대로 덮어쓰입니다.

확인한 범위입니다. 서명이 있는 `resume`(2026-12-08, 15개 파일, `MapConcurrency=1`)은 실기에서 통과했습니다. 2개를 삭제한 뒤 실행을 멈추고, 같은 `runId`로 `"resume": true`를 붙여 시작하자, `reconcile`이 남은 13개를 `VERIFIED`로 되돌리고, 새로운 승인 기록 `manifests/a4/resume-2-approval-signed.json`(13건)이 쓰였으며, 15개 모두 `DELETED`가 되었습니다(1회). 그 버전은 `resume`이 `manifests/<runId>.json`을 13건의 매니페스트로 덮어썼으므로, 감사 도구가 최초 회의 기록에 `manifest differs from manifestSha256`의 `BREAK`를 냈고(종료 코드 1. 연쇄의 이어짐과 선두는 일치), 이를 고치기 위해 회마다의 매니페스트로 나눴습니다. 회마다의 매니페스트로의 변경은 단위 테스트(moto)로만 확인했으며 실기에서는 확인하지 않았습니다.

`DELETING`인 채로 되돌려야 할 때는 되돌리기 상태 머신이 아카이브용 버킷의 사본에서 되돌립니다.

### 속성 재적용

되돌리기의 마지막에 `manifests/<runId>-reapply.sh`가 쓰입니다. 대상은 `RESTORE_VERIFIED`인 파일뿐입니다. 되돌린 파일의 소유자는 0:1(NFSv3에서 본 경우. NFSv4.x에서는 0:2), 모드는 644, 수정 시각은 되돌린 시각이 되므로, 원래의 값을 다시 적용합니다. 스크립트는 NFS로 볼륨을 마운트한 호스트에서 root로 실행합니다.

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

스크립트는 `chown`, `chmod`, `touch -d`만 포함하며, 원장의 값은 엄격한 형식으로 검사하고, 키는 셸 인용으로 1단어로 만듭니다. 형식에 맞지 않는 값은 주석이 되어 실행되지 않습니다. ONTAP REST API에 의한 소유자, 그룹, 모드, 수정 시각의 설정은 시도하지 않았으므로 이 경로는 포함하지 않았습니다.

- 실행하기 전에 그 호스트에 적용되는 엑스포트 정책 규칙의 `superuser`를 확인합니다. ONTAP 엑스포트 정책 규칙의 `-superuser` 기본값은 `none`이며, `none`에서는 uid 0의 요청이 익명 사용자에 대응되어 `chown`이 실패합니다([vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html), 2026-12-08 확인). SVM의 관리 엔드포인트에 SSH로 접속하여 `vserver export-policy rule show -policyname <정책 이름> -fields clientmatch,rorule,rwrule,superuser`를 실행합니다. 확인한 환경의 엑스포트 정책 값은 기록하지 않았습니다
- NTFS 스타일 볼륨에서는 원래의 ACL과 소유자는 되돌아오지 않습니다. `reapply.sh`는 POSIX의 uid, gid, mode, mtime만 다룹니다. Windows 사용자를 Access Point의 사용자로 하면, 되돌린 파일의 소유자는 그 사용자가 되고 ACL은 상속된 1행(Everyone, 모든 권한)이었습니다(`PutObject`에서의 측정. ONTAP 9.19.1P4D1, 2026-11-30, Playbook의 [노트](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md)(JA)). 가져오기의 `CopyObject`에서는 소유자는 Access Point의 사용자, ACL은 놓는 위치의 부모에서의 상속이었습니다(ONTAP 9.19.1P4D3, 2026-12-09, 워크그룹과 AD 가입, 각 3회 이상. [가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용)). 되돌리기 상태 머신의 `CopyObject`로 ACL을 읽은 기록은 없습니다. 원래의 접근 권한이 마이그레이션의 요건이라면, 되돌린 뒤에 ACL을 다시 적용하는 작업이 따로 필요합니다
- 되돌리기 전에 그 파일의 이름을 한 번 조회하여 "존재하지 않는다"는 결과를 얻은 NFS 클라이언트는, 되돌린 뒤에도 약 30초 동안 그 파일이 보이지 않을 수 있습니다(NFSv3, v4.0, v4.1의 기본 마운트에서 29.6~29.9초, 각 5회. Playbook의 노트)

### 업데이트, 철거, 재생성

| 조작 | 남는 것 | 사라지는 것 | 절차 |
|---|---|---|---|
| 업데이트에 실패했다(`sam deploy`) | 업데이트 전의 상태(`samconfig.toml.example`의 기본값은 `disable_rollback = false`) | 업데이트에서 만들다 만 리소스 | `aws cloudformation describe-stack-events --stack-name <stack>`으로 실패 이유를 읽고, 파라미터를 고쳐 다시 실행한다. 승인 대기 중인 실행이 있는 동안은 업데이트하지 않는다 |
| 스택의 삭제 | 아카이브용 버킷, 원장 테이블, 서명 키(모두 `Retain`) | Lambda 함수, 상태 머신, 경보, 통지 토픽, 로그 그룹, 통지용과 태스크 토큰용 KMS 키(삭제 대기 7일 후), 서명 키의 별칭 | 삭제 전에 서명 키의 공개 키 보존, 로그와 원장의 내보내기, 실행 중인 실행이 없음의 확인을 마친다. 철거 전의 보존은 "운영 투입 전 확인 항목"의 "변경과 철거" |
| 같은 스택 이름으로 다시 만들기 | 원장 테이블 `<stack>-ledger`, 아카이브용 버킷 | 없음 | 원장 테이블의 이름이 남은 것과 충돌하여 생성이 실패할 것입니다(고정 이름과 `Retain`에서 읽은 것이며, 다시 만들어 확인하지는 않았습니다). 원장을 이어받을 판단을 할 때까지 다른 스택 이름으로 만듭니다. 이전 원장은 이전 스택의 파일을 되돌리기 위해 읽기용으로 남깁니다 |

이전 버전의 템플릿으로 넣은 값이 새 버전의 제약에 맞지 않으면 업데이트는 배포 전에 실패합니다. 예는 `ArchiveBucketKmsKeyArn`이 별칭(alias)의 ARN인 경우(실행 시에 IAM 문이 일치하지 않아 거부되던 값), `ArchivePrefix`가 `/`로 끝나지 않는 경우, `VpcId`가 빈 값인 채로 ONTAP REST의 3가지 또는 `FargateImageUri`를 설정한 경우, `SecondCopyBucketName`이 `ArchiveBucketName`과 같은 경우 외에, `FargateImageUri`가 태그도 다이제스트도 없는 참조인 경우, `AuditPrincipalArn`이 계정 루트나 세션의 ARN인 경우, `ArchivePrefix`에 공백이나 일본어 등 ASCII 이외의 문자를 사용하고 있는 경우, `FargateCpu`와 `FargateMemory`의 조합이 맞지 않는 경우입니다. 업데이트 전에 `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"`로 현재의 값을 읽고, 파라미터 표의 "제약" 열과 대조하십시오.

이 패턴의 버전을 올릴 때는 템플릿과 함수 코드를 같은 업데이트에서 넣습니다. 한쪽만이면 삭제는 전 건 `NOT_VERIFIED`, 서명이 있는 가져오기는 전 건 `NOT_APPROVED`가 됩니다(둘 다 삭제하지 않는, 복사하지 않는 쪽으로 기웁니다). 서명 기록의 `version`이 `1` 이외일 때는 `delete`와 `ingest`가 `unsupported payload version`으로 거부합니다. 업데이트는 실행 중인 실행이 없을 때 합니다.

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### 배포 후에 바꾸지 않는 파라미터

| 파라미터 | 바꿨을 때 일어나는 일 | 바꿔도 되는 조건 |
|---|---|---|
| `ArchiveBucketName`, `ArchivePrefix` | 새 값의 버킷 또는 접두사만 되돌리기의 IAM에 허용되고, 이전 값으로 복사한 항목은 되돌릴 수 없게 된다. 승인 후에 바꾸면 아직 삭제하지 않은 항목의 삭제도 `NOT_VERIFIED`로 거부된다(삭제 직전의 확인이 버킷과 키를 현재 설정에서 조립하기 때문). 버킷 이름을 바꾸면 새 버킷이 만들어지고 원래 버킷은 남는다(`UpdateReplacePolicy: Retain`) | 바꾸지 않는다. 다른 위치가 필요할 때는 다른 스택 이름으로 스택을 만들고, 원래 스택은 되돌리기를 위해 남긴다 |
| `AccessPointAlias`, `AccessPointArn` | 함수의 환경 변수와 IAM이 교체된다. 승인 대기 중인 실행은 새 Access Point에 대해 삭제를 시도한다 | 실행 중인 실행과 승인 대기가 없을 때 |
| `ApprovalSigning` | `true` → `false`: 삭제 전의 서명 검증이 없어진다. `false` → `true`: 서명 기록이 없는 `APPROVED` 항목은 삭제되지 않는다(`NOT_APPROVED`). 서명 키는 어느 경우에도 남는다. `false` → `true`에서 새 키가 만들어지고, `true` → `false` → `true`로 전환하면 전환 전에 승인한 항목은 모두 `APPROVAL_SIGNATURE_INVALID`로 거부된다(가져오기 2회의 전체 10개 파일에서 관측. 2026-12-08. 아카이브의 삭제는 구현에서의 도출) | 실행 중인 실행과, `APPROVED`와 `INGEST_APPROVED` 항목이 없을 때. 전환한 후에는 승인했지만 아직 실행하지 않은 가져오기와 삭제를 승인부터 다시 한다 |
| `RequireSeparateApprover` | `false`에서 시작한 사람과 승인한 사람의 비교가 없어진다 | 변경을 다른 사람이 승인했을 때 |
| `ApprovalTimeoutHours` | `watchdog`은 새 값에 1시간을 더한 시간보다 오래된 토큰을 삭제한다. 값을 낮추면 승인 대기 중인 실행의 토큰이 먼저 사라진다 | 승인 대기 중인 실행이 없을 때 |
| `ApprovalValidityHours` | 다음 `delete` 호출부터 새 유효 기간으로 판정한다 | `APPROVED` 항목이 남아 있지 않을 때 |
| `RestorePollMinutes`, `RestoreMaxWaitHours`, `MapConcurrency` | 새로 시작하는 실행부터 반영된다(값은 실행의 시작 시에 계획에 들어간다) | 자유. 다만 "복원 대기 간격"의 범위 안에서 |
| `ExcludePatterns`, `ExcludePrefixes` | 새 실행부터 반영된다. 비우면 기본 보호가 해제된다 | 비우지 않는다 |
| `IngestSourceBucketName` | 빈 값 → 값: 가져오기의 함수, 상태 머신, 역할이 만들어진다. 값 → 빈 값: 그것들이 삭제된다. 원장의 `direction: INGEST` 항목은 남는다 | 가져오기 실행 중인 것이 없을 때 |
| `VpcId`, `SubnetIds`, `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` | `ontap_rest` 함수가 만들어지거나 삭제된다 | 실행 중인 실행이 없을 때 |
| `FargateImageUri` | 새 태스크 정의의 리비전이 만들어지고 상태 머신의 정의가 갱신된다. 실행 중인 실행은 이전 정의를 계속 사용한다 | 실행 중인 실행이 없을 때 |

변경 세트는 업데이트 전에 읽습니다. 버킷, 원장 테이블, KMS 키의 교체가 있을 때는 실행하지 않습니다.

```bash
aws cloudformation describe-change-set --change-set-name <이름> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success Metrics

### Outcome

접근 빈도가 낮은 파일을 대조와 사람의 승인을 거쳐 S3 Glacier 계열 클래스로 옮겨 볼륨의 사용량을 낮춘다. 옮긴 파일은 원장에서 찾아 되돌릴 수 있다.

### Metrics

목표값은 이용자가 정합니다. 여기에는 수치를 두지 않습니다.

| 구분 | 지표 | 정의 |
|---|---|---|
| Business Outcome | 확보한 용량 | 실행 전후의 볼륨 사용량의 차(스냅샷 정리 후). 실행 전의 값은 실행 전에 `aws fsx describe-volumes` 등으로 적어 둔다. `bytesDeleted`(`-result.json`)는 삭제한 파일의 크기 합계이며, 비게 된 용량이 아니다. 스냅샷이 남아 있는 동안은 볼륨의 사용량이 내려가지 않고, 압축과 중복 제거가 적용된 데이터에서는 비는 양이 논리 크기보다 작다. 대상의 건수와 크기는 dry run 매니페스트의 `count`와 `totalBytes`로 실행 전에 알 수 있다 |
| Business Outcome | 월 보관 요금 차이의 추정 | (용량 풀에서 옮긴 GB × 단가의 차) − (아카이브용 클래스의 보관, 객체당 추가분, 반출 요금). 단가는 [비용 추정](#비용-추정). 용량 풀에 놓인 데이터만이 이 식의 대상입니다. SSD에 놓인 데이터는 1세대 파일 시스템에서는 SSD 프로비저닝 용량이 줄지 않으므로, 옮겨도 SSD 요금은 내려가지 않습니다([적합한 조건과 적합하지 않은 조건](#적합한-조건과-적합하지-않은-조건)) |
| Technical KPI | 대조 일치율 | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | 삭제하지 않은 건수 | `CHANGED`와 `MISMATCH`와 `FAILED`의 합계 |
| Technical KPI | 되돌리기 대조 일치율 | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | 승인 없이 삭제된 건수 | 0이어야 한다. `DELETED`이면서 `approvedBy` 또는 `approvedAt`이 빈 항목을 센다 |
| Cost KPI | 실행별 Lambda, Fargate, DynamoDB, S3 요청, 상태 전이, 아카이브용 클래스의 보관 요금 | [비용 추정](#비용-추정)의 식으로, `dryRun=true`와 작은 `maxFiles`의 실측에서 구한다 |
| Go / No-Go | 기술 조건: 실제 환경의 통합 실행에서 복사한 전 건이 `VERIFIED`, `CHANGED`를 의도적으로 만들면 삭제되지 않음, 시작한 사람의 자기 승인이 거부됨, 되돌려서 `RESTORE_VERIFIED`. 사업 조건: 예상 절감액이 운영 비용(승인 공수, 되돌리기 요청 대응)을 웃돈다, 되돌리기 요청의 창구와 응답 목표 시간(클래스의 복원 시간 포함)이 정해져 있다, 이용자에 대한 안내가 끝났다, 백업의 유무와 보존 기간이 방침에 맞는다 | 충족할 때까지는 운영 볼륨에 `dryRun=false`를 사용하지 않는다. 판정 담당(데이터 소유자, 승인하는 사람, 운영 소유자)을 먼저 정한다. 확인 항목은 [운영 투입 전 확인 항목](#운영-투입-전-확인-항목) |

PoC 계획과 운영 전 확인 항목은 FSx for ONTAP Adoption Playbook의 [운영 전 리뷰 체크리스트](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md)(JA)와 [마이그레이션 전 현황 조사](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md)(JA)에 있습니다. 이 패턴의 PoC에서는 `maxFiles`를 20, 200, 2,000으로 늘려 가며 부모 실행의 소요 시간, 상태 전이 수, Fargate의 초 수를 기록하면 파일 1개당의 값을 구할 수 있습니다. PoC 계획표는 Playbook의 [자신의 환경에서 시작하는 방법](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#%E8%87%AA%E7%92%B0%E5%A2%83%E3%81%A7%E3%81%AE%E5%A7%8B%E3%82%81%E6%96%B9)(JA)에 있습니다.

### Measurement Method

Step Functions의 실행 이력과 로그(`/aws/vendedlogs/states/<stack>-archive`, `-restore`. 실행의 데이터는 포함하지 않음), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, CloudWatch의 EMF 메트릭(`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`), 원장.

경보는 `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`로 찾습니다(CloudFormation이 붙이는 이름은 `<stack>-<논리 ID>-<난수>`입니다). 통지는 모두 통지 토픽으로 도착합니다.

| 경보 | 울리는 조건 | 울린 후의 상태 | 처음 볼 곳 |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | 실행의 실패, 타임아웃, 중단이 5분 동안 1건 이상 | 약 5분에 `OK`로 돌아온다 | "장애 시 대처"의 "실행 실패의 통지" |
| `ApprovalPendingAlarm` | 승인 요청이 `ApprovalAlarmHours`(기본 24)보다 오래 응답을 기다리고 있다 | 토큰이 사라지면(승인, 거부, 시간 초과) `OK`로 돌아온다 | 같은 "승인 대기 경보" |
| `WatchdogHeartbeatAlarm` | `watchdog` 함수가 `ApprovalPendingHours`를 45분(15분 주기 3회) 동안 내보내지 않았다 | 내보내기 시작하면 `OK`로 돌아온다 | 같은 "승인 대기 경보"(`watchdog`의 로그와 스케줄) |
| `FilesStuckDeletingAlarm` | 실행의 끝에 `DELETING` 또는 `APPROVED`가 남았다 | 약 5분에 `OK`로 돌아온다. 파일은 남은 채 | 같은 "삭제의 정체" |
| `FilesFailedAlarm` | 실행의 끝에 `FAILED` 항목이 있다(실행은 `COMPLETED_WITH_ERRORS`로 끝난다) | 약 5분에 `OK`로 돌아온다 | 같은 "실패한 항목" |
| `ApprovalSignatureInvalidAlarm` | 서명이 맞지 않아 삭제하지 않은 항목이 있다 | 약 5분에 `OK`로 돌아온다 | `tools/verify_approval_chain.py`(`resume` 전에) |
| `FilesMismatchAlarm`, `RestoreMismatchAlarm` | 사본 또는 되돌린 파일이 원장과 일치하지 않았다 | 약 5분에 `OK`로 돌아온다. 불일치 항목은 남는다 | 같은 "사본의 불일치", "되돌리기의 불일치" |
| `IngestMismatchAlarm`(가져오기를 배포했을 때만) | 가져온 파일이 원본과 일치하지 않았다 | 약 5분에 `OK`로 돌아온다 | 가져오기 결과의 `filesByStatus` |
| `IngestFailedAlarm`(가져오기를 배포했을 때만) | 가져오기 실행의 끝에 `FAILED` 항목이 있다(복사 단계에서 예외가 났다. 실행은 끝난 것으로 취급) | 약 5분에 `OK`로 돌아온다 | 같은 "가져오기에서 복사되지 않은 항목" |
| `IngestNotCopiedAlarm`(가져오기를 배포했을 때만) | 목록에 오른 또는 승인된 항목이 복사되지 않고 남았다. 복원 대기 중에 승인의 기한이 지난 항목(`APPROVAL_EXPIRED`)과 서명이 맞지 않은 항목을 포함한다 | 약 5분에 `OK`로 돌아온다 | 같은 "가져오기에서 복사되지 않은 항목" |

경보는 상태가 바뀌었을 때만 통지합니다([Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html), 2026-12-08 확인). `FilesStuckDeletingAlarm`, `FilesFailedAlarm`, `ApprovalSignatureInvalidAlarm`, `FilesMismatchAlarm`, `RestoreMismatchAlarm`, `IngestMismatchAlarm`의 메트릭은 실행의 끝에 1회만 나오므로 약 5분에 `OK`로 돌아옵니다. `OK`로 돌아와도 파일의 상태는 바뀌지 않습니다. 통지를 받으면 "중단된 삭제의 복구"의 원장 쿼리로 그 `runId`의 항목을 확인하십시오. 경보를 `ALARM`인 채로 길게 유지하는 설정으로 하면, 유지하는 동안 일어난 다음 문제는 상태가 바뀌지 않으므로 통지되지 않습니다. 이 패턴은 통지를 전달하는 것을 우선하고, 상태는 원장에 가지게 합니다.

실행 결과의 `outcome`은 `DELETING` 또는 `APPROVED`가 남았을 때, `FAILED` 또는 `MISMATCH`가 남았을 때 `COMPLETED_WITH_ERRORS`가 됩니다(`CHANGED`만 남았을 때는 `COMPLETED`입니다).

통지 토픽은 고객 관리형 KMS 키로 암호화합니다. AWS 관리형 키(`alias/aws/sns`)는 키 정책을 편집할 수 없고, EventBridge와 CloudWatch 경보가 암호화된 토픽으로 발행하려면 서비스 주체에 `kms:GenerateDataKey*`와 `kms:Decrypt`를 허용한 고객 관리형 키가 필요하기 때문입니다([Amazon SNS의 키 관리](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), 2026-11-26 열람). 제외와 승인을 확인하는 통합 실행(2026-11-26)에서 EventBridge의 실패 통지와 경보의 통지가 도착함을 확인했습니다.

## Performance Considerations

병렬도의 기본값은 다음 3가지 측정(256 KiB 파일 1,000개, 5.3 GB 파일 1개, 2 GiB 파일 4개)에서 정했습니다. 그 외는 설계상의 요인이며 측정하지 않았습니다.
- 원본 파일은 2회 읽힙니다. 1회째는 해시 계산을 위해 Access Point에서 읽고, 2회째는 `CopyObject`가 서버 쪽에서 읽습니다. 읽기 요청 요금이 들고, 용량 풀에 있는 데이터에는 용량 풀의 읽기 요금도 듭니다
- 병렬도는 `MapConcurrency`(기본 1, 아카이브와 되돌리기 양쪽)입니다. 1회의 측정에서 Lambda가 Access Point에서 5.3 GB(약 4.94 GiB)를 69.8초에 읽었습니다. 1개의 읽기에서 약 76 MB/s이며, 이 환경의 처리량 용량 128 MBps의 약 6할입니다. 2개로 하면 약 152 MB/s로 용량을 넘는 계산이 되고, 파일은 2회 읽히며 같은 볼륨이 업무의 읽기와 쓰기도 받으므로 기본값을 1로 했습니다. 큰 파일을 높은 병렬도로 읽은 결과는 다음 항목입니다. 256 KiB 파일 1,000개에서는 `MapConcurrency` 10의 전체 소요가 7분 7초로, 1의 69분 10초보다 짧아졌습니다. 올릴 때는 실행 중에 파일 시스템의 `DataReadBytes`와 업무 클라이언트의 지연 시간을 보십시오
- 2 GiB 파일 4개(`GLACIER`, 해시 계산과 복사까지의 dry run)를 같은 볼륨에 대한 NFSv3 프로브(다른 클라이언트에서 4 KiB를 `O_DIRECT`로 읽고 4 KiB를 `O_DSYNC`로 쓰는 조작을 0.5초마다 하고 그 지연 시간을 재는 작은 조작. 이 리포지토리에는 포함되어 있지 않습니다)와 병행하여 측정했습니다(2026-12-06 UTC, 128 MBps의 1세대 `SINGLE_AZ_1`, 설정마다 1회). 둘 다 16 GiB를 읽었습니다. 각 파일이 2회 읽히기 때문입니다. `MapConcurrency` 4에서는 해시 계산과 복사가 1분 19초에 끝났고, 파일 시스템의 읽기는 가장 바쁜 1분에 약 286 MB/s, `NetworkThroughputUtilization`은 최대 113 %, CPU는 최대 43 %였습니다. 프로브의 읽기 지연 시간은 p90 6.0 ms, p99 554 ms, 최대 575 ms로 올랐습니다(대기 중의 p50은 0.9 ms). 쓰기는 p99 8.3 ms였습니다. `MapConcurrency` 1에서는 4분 30초였고, 읽기는 약 72 MB/s, 사용률은 최대 58 %, CPU는 최대 18 %, 프로브의 읽기는 p99 2.7 ms, 최대 4.3 ms였습니다. 128 MBps 파일 시스템에서 큰 파일을 읽을 때 `MapConcurrency`를 1보다 올리면 다른 클라이언트의 읽기 지연 시간이 수백 ms가 될 수 있습니다. 실행 중에는 `DataReadBytes`, `NetworkThroughputUtilization`, 클라이언트의 지연 시간을 보십시오
- `LargeFileThresholdBytes`의 기본값 5 GiB는 `CopyObject` 1회의 상한으로 정해집니다. 1개의 읽기가 약 76 MB/s로 일정하다면 Lambda의 15분(900초)에 약 63 GiB를 읽을 수 있는 계산이지만, 1점의 측정입니다
- 목록은 `ListObjectsV2`의 전 건을 1개의 Lambda의 메모리에 올립니다. 수백만 건을 넘는 경우는 `prefix`로 나누십시오
- `selection=ATIME`은 디렉터리를 깊이 우선으로 따라갑니다. 탐색의 상한은 200,000 엔트리(`ONTAP_SCAN_LIMIT`)이며, 넘으면 도중까지의 결과를 반환합니다
- 되돌리기의 대기 시간은 클래스와 `tier`로 정해집니다. S3 Glacier Deep Archive는 표준에서 12시간 이내, 대용량에서 48시간 이내가 AWS의 기재입니다. `RestoreMaxWaitHours`의 기본값은 72입니다. 대기가 긴 클래스에서는 `RestorePollMinutes`를 크게 하면 폴링의 상태 전이가 줄어듭니다. 실측한 `Standard`와 `Bulk`의 되돌리기에서는 첫 번째 파일이 3시간 10분과 5시간 28분이었고, 기본값 `MapConcurrency` 1에서는 파일별 대기가 쌓입니다(되돌리기 절). 이 패턴의 되돌리기로 측정한 `Standard`의 되돌리기에서는 S3 Glacier Deep Archive의 첫 번째 파일이 약 8시간 21분이었습니다(`MapConcurrency` 4, 되돌리기 절)
- Fargate 태스크는 `FargateTimeoutSeconds`(기본 7200초)에서 중단합니다. 각 Task에는 `TimeoutSeconds`가 있으며, 타임아웃은 재시도의 대상입니다

#### 규모와 소요 시간

| 건수 | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1,000 | 69분 10초(측정) | 7분 7초(측정) |
| 10,000 | 약 11.5시간(1건 4.15초로 외삽) | 약 1.2시간(1건 0.43초로 외삽) |
| 100,000(`maxFiles`의 상한) | 약 4.8일 | 약 11.9시간 |

1,000건의 행은 256 KiB 파일, `GLACIER`, 2026-11-29~2026-11-30 UTC, 각 1회의 측정입니다(승인 대기 포함). 10,000건 이상은 1,000건의 값을 선형으로 늘린 계산이며 측정하지 않았습니다(이유: 비용과 시간). 파일이 크거나 승인 대기가 길 때는 이 값에 해당하지 않습니다. 건수가 많을 때는 `prefix`로 나누고 `maxFiles`를 정한 실행을 반복합니다. 승인 후의 삭제는 `ApprovalValidityHours`(기본 24시간) 안에 끝나는 건수로 합니다.

삭제 단계는 1회 호출에서 파일 1개를 다룹니다. 서명 기록(승인한 전 파일의 목록)은 1개의 Lambda 실행 환경당 1회만 S3에서 읽고 KMS로 검증합니다. 그 실행 환경에서 이어서 처리하는 파일은 검증이 끝난 기록을 사용합니다. 서명 기록의 크기는 승인한 파일의 수에 비례합니다. `MapConcurrency`를 크게 하면 `kms:Verify`와 서명 기록의 읽기도 실행 환경의 수만큼 늘어납니다. 삭제 단계만의 소요 시간과 10,000건 이상의 서명 기록의 읽기는 측정하지 않았습니다.

## 비용 추정

청구액은 256 KiB 파일 1,000개의 2회 실행에 대해 읽었습니다(이 절의 "사용량의 종류" 표). 다음은 사용량의 실측과 공개된 단가의 기재에서 추정하기 위한 식입니다.

파일 1개당 상태 전이는 2회의 통합 실행에서 다음과 같았습니다(둘 다 1회의 값).

| 실행 | 파일 1개당 상태 전이 | 출처 |
|---|---|---|
| 아카이브의 dry run | 17(119 ÷ 7), 18(72 ÷ 4) | 5.5 GiB를 포함한 7개 파일의 통합 실행, 제외와 승인을 확인하는 통합 실행 |
| 아카이브의 운영(삭제 포함) | 18(127 ÷ 7), 19.5(78 ÷ 4) | 5.5 GiB를 포함한 7개 파일의 통합 실행, 제외와 승인을 확인하는 통합 실행 |
| 되돌리기(`Expedited`. 제외와 승인을 확인하는 통합 실행은 되돌린 뒤의 대조를 포함) | 18(107 ÷ 6), 14(56 ÷ 4) | 5.5 GiB를 포함한 7개 파일의 통합 실행, 제외와 승인을 확인하는 통합 실행 |

대기가 긴 클래스에서는 폴링 1회마다 상태 전이가 늘어납니다.

1,000개 파일 실행의 요청 수는 "측정 기록"의 "사용량"에 있습니다.

1,000개 파일 실행의 청구입니다(2026-11-30 UTC의 1일분, ap-northeast-1, Cost Explorer의 계정 단위 값). S3, Lambda, Step Functions는 리소스 단위의 데이터가 없으며, 2회의 실행에 연결한 값이 아닙니다. 같은 날의 다른 S3 요청에는 다른 작업의 분량이 포함되므로 싣지 않았습니다.

| 사용량의 종류 | 수량 | 청구액 |
|---|---|---|
| Step Functions의 상태 전이 | 32,975 | $0.82 |
| S3 Glacier Flexible Retrieval에 대한 PUT 요청 | 2,031 | $0.07 |
| Lambda | 사용량의 종류마다 $0.001 미만 | $0.001 미만 |

1,000개 파일당으로는 상태 전이가 약 $0.41(파일 1개당 약 16.5회), Glacier에 대한 PUT이 약 $0.035입니다. 보관 요금과 최소 보관 기간은 포함하지 않습니다. 자신의 추정에서는 요금 페이지에서 리전과 날짜에 맞는 단가를 가져오십시오.

객체당 추가 보관([Amazon S3 스토리지 클래스 비교](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), 2026-11-26 열람):

| 클래스 | 최소 보관 기간 | 객체당 추가분, 최소 과금 크기 |
|---|---|---|
| S3 Glacier Instant Retrieval | 90일 | 최소 과금 크기 128 KB |
| S3 Glacier Flexible Retrieval | 90일 | 메타데이터 40 KB(32 KB는 이 클래스의 단가, 8 KB는 S3 Standard의 단가) |
| S3 Glacier Deep Archive | 180일 | 메타데이터 40 KB(32 KB는 이 클래스의 단가, 8 KB는 S3 Standard의 단가) |

추정식: 월 비용 ≒ 건수 × 파일 1개당 상태 전이 × 상태 전이 단가 + Lambda와 Fargate의 실행 시간 × 단가 + 건수 × (`CopyObject`, `HeadObject`, `DeleteObject` 등 요청의 단가) + 보관(데이터 + 건수 × 추가분) × 클래스의 단가 + 되돌릴 때의 반출 요금. 단가는 [Amazon S3 요금](https://aws.amazon.com/s3/pricing/)과 [AWS Step Functions 요금](https://aws.amazon.com/step-functions/pricing/)에서, 리전과 날짜를 확인하여 넣으십시오. 여기에는 단가를 쓰지 않습니다.

### 비용 감시와 고정비

- 1회 실행의 상한은 `maxFiles`(기본 1,000, 최대 100,000)입니다. 시험하는 실행에서는 5~20으로 합니다
- 스택을 만들면 다음 고정비가 남습니다. KMS 키가 2개(통지용과 태스크 토큰용), `ApprovalSigning=true`(기본값)이면 서명 키가 3번째입니다. 1개당 월 1 미국 달러입니다([AWS KMS 요금](https://aws.amazon.com/kms/pricing/), 2026-12-08 확인). CloudWatch의 경보는 12개(가져오기의 경보 3개는 가져오기를 배포했을 때만)이며, 단가는 [Amazon CloudWatch 요금](https://aws.amazon.com/cloudwatch/pricing/)에서 리전과 날짜를 확인하십시오. Fargate 또는 VPC 안의 Lambda 함수를 사용할 때는 NAT 게이트웨이(시간과 처리한 GB의 과금)도 필요합니다. 이 값은 측정하지 않았습니다
- Cost Explorer에서는 실행별 비용을 가져올 수 없습니다. S3, Lambda, Step Functions는 리소스 단위의 데이터가 없기 때문입니다. 여러 스택을 운용할 때는 스택별로 태그를 붙이고 비용 할당 태그를 활성화합니다. 활성화한 뒤 반영에는 시간이 걸립니다. 예산(AWS Budgets)이나 비용 이상 탐지는 이용자가 설정합니다. 이 스택은 만들지 않습니다
- 되돌리기 대기의 상태 전이는 `RestorePollMinutes`마다 늘어납니다. 1회의 확인은 4개의 상태(`WaitRestore`, `HeadRestore`, `CheckRestore`, `RestoreStateChoice`)이며 각 상태가 1전이입니다(상태 머신의 정의에서 센 값이며 청구의 측정이 아닙니다). 파일 1개당 대기의 전이는 4 × 올림(복원 소요 시간 ÷ `RestorePollMinutes`)입니다. S3 Glacier Deep Archive의 `Standard`(실측에서 첫 번째 파일이 약 8시간 21분)를 기본 30분 간격으로 기다리면 약 17회의 확인으로 약 67전이, 5분 간격이면 약 101회로 약 401전이입니다. 대기가 몇 시간 이상인 `tier`에서는 `RestorePollMinutes`를 크게 합니다
- Access Point를 통한 읽기와 복사의 요청에도 S3 요청 요금이 듭니다. FSx for ONTAP의 S3 Access Points 과금 조건은 [FSx for ONTAP 요금 페이지](https://aws.amazon.com/fsx/netapp-ontap/pricing/)에서 확인하십시오. 1,000개 파일 실행의 건수는 "사용량"에 있습니다
- 되돌릴 때는 S3 Glacier의 반출 요금, 복원 요청 요금, 임시 사본의 보관(`days`일), 대기의 상태 전이가 듭니다. 클래스와 `tier`별 단가는 [Amazon S3 요금](https://aws.amazon.com/s3/pricing/)에서 확인하십시오
- dry run의 사본도 아카이브용 클래스의 보관 요금과 최소 보관 기간의 대상입니다([dry run 후 정리](#dry-run-후-정리)). `EnableArchiveVersioning=true`일 때는 덮어쓰기와 삭제의 버전이 계속 남습니다(이전 버전을 만료시키는 규칙은 이 템플릿에 없습니다)

## Governance Note

> 본 패턴은 기술 아키텍처 가이던스를 제공합니다. 법률, 컴플라이언스, 규제상의 조언이 아닙니다. 조직은 자격을 갖춘 전문가와 상담하십시오.
- 대조의 결과와 승인은 사람이 최종 판단을 하기 위한 보조 신호입니다. AI는 사용하지 않았습니다
- 보존 기간과 불변성을 충족해야 하는 경우, 이 패턴은 대응하지 않습니다. Object Lock 등을 사용하지 않으므로, 권한이 있으면 삭제할 수 있습니다
- 출력의 분류: 원장과 매니페스트에는 파일의 경로, 크기, 해시, 속성이 들어갑니다. 경로에는 개인의 이름, 환자나 안건의 식별자가 들어갈 수 있으므로, 출력의 `data_classification`은 기본값으로 `RESTRICTED`(`shared/data_classification.py`의 "제한된 접근")입니다. 원본 데이터의 분류가 더 엄격할 때는 파라미터 `DataClassification`으로 그쪽에 맞추십시오. 분류를 정하는 것은 이용자입니다. 파일의 내용은 아카이브용 버킷에 들어가므로, 원본 데이터와 같은 분류로 다루십시오
- Human Review: 삭제는 전 건이 사람의 승인을 거칩니다. 확신도에 의한 자동 승인은 없습니다. 가져오기는 아무것도 삭제하지 않으며 `requireApproval`의 기본값은 `true`이지만, `"requireApproval": false`로 승인 없이 실행할 수 있습니다. 기본값에서는 시작한 주체와 승인한 주체가 같으면 삭제하지 않습니다. 이 비교는 신고된 값의 비교이며 주체의 증명이 아닙니다. 사후 통제는 CloudTrail의 `userIdentity`입니다
- IAM: Access Point의 `s3:DeleteObject`를 가진 것은 `delete` 함수의 역할뿐이고, Access Point에 대한 `s3:PutObject`를 가진 것은 되돌리기 상태 머신과 되돌리기용 Fargate의 태스크 역할뿐입니다. 아카이브용 Fargate 태스크는 복사만 하며, 원본 파일을 지우는 권한도 덮어쓰는 권한도 가지지 않습니다. 원장의 항목을 지우는 권한은 누구에게도 주지 않았습니다. 가져오기를 배포했을 때는 Access Point에 대한 `s3:PutObject`를 가진 주체에 가져오기 상태 머신의 역할이 추가됩니다. 가져오기는 아무것도 지우지 않습니다. 이 스택의 어떤 함수도 아카이브용 버킷의 객체를 삭제하는 권한을 가지지 않습니다. 다만 같은 계정에서 `s3:DeleteObject`가 허용된 다른 주체는 사본을 삭제할 수 있습니다. 삭제 직전에 `delete` 함수가 사본을 다시 읽고, 없거나 원장과 다르면 볼륨의 파일을 삭제하지 않습니다(`NOT_VERIFIED`). 버킷의 객체를 삭제할 수 있는 주체는 IAM 정책, 서비스 제어 정책, 버킷 정책으로 이용자가 한정하십시오. 버전 관리(`EnableArchiveVersioning`)는 덮어쓰기와 삭제를 되돌릴 수 있는 형태로 만들지만 Object Lock이 아니며, 권한이 있으면 버전도 지울 수 있습니다.
- 감사: 승인과 삭제는 원장(`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), `manifests/<runId>-approval.json`, Step Functions의 실행 이력과 로그에 남습니다. CloudTrail에 삭제가 남는 것은 트레일에서 S3 데이터 이벤트를 활성화했을 때뿐입니다. 승인과 되돌리기의 경로를 확인한 확인(2026-11-28)에서는 `resources.type`에 `AWS::S3::AccessPoint`를 선택한 트레일에 `DeleteObject`가 11건 남았고, 모두 `delete` 함수의 역할이었습니다
- 사본의 수: 두 번째 사본을 설정하지 않으면 삭제 후에는 아카이브용 버킷의 객체가 유일한 사본입니다. 승인 통지는 그 점을 씁니다
- 삭제 요구(개인 데이터의 삭제 요구 등)가 왔을 때 파일의 정보가 남는 곳입니다. 이 패턴은 이것들을 자동으로 삭제하지 않습니다. 어느 것을 언제 삭제할지는 이용자의 조직이 정합니다. 이 문서는 법무의 판단이 아닙니다

  | 장소 | 남는 정보 | 남는 기간 |
  |---|---|---|
  | 아카이브용 버킷(`EnableArchiveVersioning=true`일 때는 이전 버전도) | 파일의 내용 | 권한이 있는 주체가 지울 때까지 |
  | 두 번째 사본의 버킷 | 파일의 내용 | 권한이 있는 주체가 지울 때까지 |
  | 원장(DynamoDB) | 경로, 크기, 체크섬, uid, gid, mode, mtime, atime, 승인 기록 | 항목에 기한(TTL)은 없으며, 스택을 삭제해도 남는다 |
  | `manifests/` | 경로를 포함한 목록, 승인 기록, 결과 | 권한이 있는 주체가 지울 때까지 |
  | 볼륨의 스냅샷, SnapMirror의 대상, 볼륨의 백업 | 삭제한 파일의 내용 | 각각의 보존 설정에 따름 |
  | CloudTrail의 데이터 이벤트 | 키 이름 | 트레일의 설정에 따름 |
  | Step Functions의 실행 이력 | 파일의 키를 포함하는 경우가 있다 | 실행이 닫히고 90일 |
  | 함수의 로그 | 파일의 키를 포함하는 경우가 있다(`delete` 함수의 로그는 키 대신 SHA-256의 앞 12자리를 출력한다) | `LogRetentionInDays`(기본 90일). 스택의 삭제로 사라진다 |
  | 경보의 이력 | 경보 이름과 상태 | 30일 |

- 원장, `manifests/`, dry run의 사본, 로그의 보존 기간은 기록을 관리하는 사람과 먼저 정합니다. 정해질 때까지 원장과 `manifests/`는 지우지 않습니다
- 아카이브한 객체를 폐기할 때(S3 수명 주기 등으로 지울 때)는 이 패턴의 승인 흐름을 거치지 않습니다. 폐기의 승인은 따로 받습니다. S3 수명 주기로 버킷의 객체를 지우면, 원장은 `DELETED`인 채로 사본이 있다는 기록을 계속 가집니다. 그 뒤에 되돌리기를 시작했을 때의 동작은 측정하지 않았습니다

## 제약과 미확인 사항

- Access Point에서 다른 리전 버킷으로의 직접 복사는 `AccessDenied`였습니다(Access Point 1개에서 1회). 두 번째 사본은 같은 리전의 버킷만을 대상으로 합니다
- UNIX 스타일 볼륨에서의 확인입니다. 크기와 mtime을 바꾸지 않는 내용의 변경은 ETag와 크기의 확인으로 검출할 수 없습니다("측정 기록"의 "실기 통합 실행으로 확인한 동작"). `chown`과 `chmod`는 ETag도 `LastModified`도 바꾸지 않았습니다(64 KiB 파일, 30초 후에도 같음, 2026-12-06 UTC, 1회). 따라서 소유자와 모드의 변경도 ETag와 크기의 확인으로는 검출할 수 없습니다
- 속성의 취득은 디렉터리 목록을 사용하고 있습니다. 파일 1개를 위해 상위 디렉터리 전체를 읽으므로, 큰 디렉터리에서는 느려집니다
- 아카이브용 버킷의 버전 관리는 Object Lock이 아닙니다. 버전은 남지만, 권한이 있으면 버전도 지울 수 있습니다
- 50 GiB를 넘는 파일은 기본으로 선택하지 않습니다. `allowOversize: true`로 포함한 경우, 되돌리기에서는 S3 Glacier의 복원을 요청하지만 Access Point로는 복사하지 않고, 원장은 `RESTORED_IN_BUCKET`이 됩니다. 버킷의 키에서 직접 다운로드합니다
- `requestedBy`와 `approver`는 신고입니다. 주체 단위의 분리는 IAM과 CloudTrail로 확인하십시오
- 가져오기는 스택 1개에서 원본 버킷 1개만을 대상으로 합니다(`IngestSourceBucketName`). 1회 실행은 1,000건까지이며, 목록의 `HeadObject`는 1개의 Lambda가 합니다. 중단된 실행을 이어가는 구조는 없으며, 같은 내용을 다시 가져올 때는 새 `runId`를 사용합니다. 복사가 끝난 키는 `EXISTS`가 됩니다
- 가져오기에서 측정하지 않은 것. 이유의 구분: 기술적으로 어렵다, 또는 이 확인의 범위 밖. Fargate(5 GiB 초과) 태스크의 역할에도 `kms:Decrypt`가 필요한지(SSE-KMS의 원본 버킷. 이유: 범위 밖). S3 Glacier Deep Archive의 `Standard`와 `Bulk`, `MapConcurrency=1`의 5개 파일의 직렬 대기, SSE-KMS의 원본 버킷에서의 가져오기는 2026-12-10에 측정했습니다("추가 확인 결과"). S3 Glacier Flexible Retrieval의 `Bulk` 복원 뒤의 복사는 측정하지 않았습니다(이유: 시간). 2026-12-07의 확인에서는 측정하지 않았던 다음 4개 항목은 2026-12-08에 측정했습니다("변경 후 버전의 실기 확인"). 복사한 내용이 원본과 다를 때의 `INGEST_MISMATCH`(복사 대상인 Access Point의 키를 바꿔 쓰는 처리를 병행시켜 재현), 1,000건의 실행과 `MapConcurrency`의 변경, 가져오기의 승인 기록에 대한 `tools/verify_approval_chain.py`의 검증, `ApprovalSigning=false`에서의 가져오기
- LDAP의 UNIX 사용자, OIDC, UNIX 스타일 감사에서 측정하지 않은 것. 이유의 구분은 시간, 범위 밖, 기술적으로 어렵다 중 하나입니다. 바인드가 있는 LDAP, LDAP 응답의 지연(이유: 시간. 측정은 익명, 1대). `MISCONFIGURED`로의 전이(32분 25초와 6시간의 정지에서는 나오지 않았다. 6시간보다 긴 정지는 이유: 시간). 오래된 uid를 보유한 층의 이름과 `vserver nfs credentials flush`의 실행(이유: 시간. REST 호출은 `404`). LDAP 사용자의 Access Point에서의 ONTAP 감사(이유: 시간). S3 Access Grants로 FSx for ONTAP의 Access Point를 대상으로 하는 다른 지정 형식(이유: 2가지 형식이 거부되어 더 이상 시도하지 않았다). LDAPS, STARTTLS, AD 사용자를 `UnixUser`로 하는 구성, OIDC의 그룹 필터링과 토큰 만료 뒤의 동작, SAML은 2026-12-10에 측정했습니다("추가 확인 결과").
- 덮어쓰지 않는 확인과 쓰기 사이에는 틈이 남습니다. FSx for ONTAP의 S3 Access Points는 조건부 쓰기를 지원하지 않으므로(FSx for ONTAP User Guide의 "Access point compatibility"의 Limitations, 2026-12-08 확인), 확인 후 쓰기가 완료되기까지 같은 이름의 파일이 만들어지면 덮어씁니다. 틈은 임계값(기본 5 GiB) 이하의 파일에서는 확인부터 `CopyObject`의 완료까지입니다. 그것을 넘는 파일에서는 Fargate 태스크의 확인부터 멀티파트 복사가 완료될 때까지입니다. 틈의 길이는 측정하지 않았습니다. 되돌리기 전에 볼륨의 스냅샷을 만들어 두면, 덮어써진 이전 내용을 스냅샷에서 되돌릴 수 있습니다
- 삭제 전 확인의 틈: Access Point의 `DeleteObject`는 조건부 삭제를 지원하지 않으므로, `HeadObject`로 확인하고 나서 삭제하기까지 사이에 바뀌어도 검출할 수 없습니다. 이 틈은 API 호출 1왕복분입니다
- 되돌리기와 가져오기에서는 NTFS의 ACL과 소유자를 되돌리지 않습니다("속성 재적용"). 가져온 파일의 ACL은 놓는 위치의 부모에서의 상속으로 정해집니다([가져온 파일에 대한 권한과 감사의 적용](#가져온-파일에-대한-권한과-감사의-적용))
- 가져오기의 대상으로 표 형식 데이터의 디렉터리를 지정하지 마십시오(제외 패턴이 없습니다). 지속적인 동기화는 할 수 없습니다("가져오기의 구분 사용")

## 측정 기록

이 패턴의 동작은 단위 테스트와 AWS에서의 실기 확인으로 확인했습니다. 실기 확인은 2026-11-24부터 2026-12-10(UTC)까지 ap-northeast-1의 FSx for ONTAP(ONTAP 9.19.1P4D1. 2026-12-08의 확인만 버전을 기록하지 않았습니다. 2026-12-09의 확인은 9.19.1P4D3)에서 했습니다. 2026-12-09의 확인은 항목마다 3회 이상(회수를 쓴 것은 제외)이며, 그 밖의 각 항목은 1회씩입니다. 특별히 쓰지 않는 한 파일 시스템은 1세대 `SINGLE_AZ_1`(128 MBps)입니다. 2세대의 `MULTI_AZ_2`(384 MBps)는 1회만 사용했습니다. AD에 가입한 SVM도 1회뿐입니다. 대조로 삼은, AD에 가입하지 않은 SVM과 같은 파일 시스템(1세대)에 만들었습니다("실기 통합 실행으로 확인한 동작"의 Active Directory 항목). 2026-12-09의 권한과 감사의 확인에서는 워크그룹의 CIFS 서버 SVM과 AD에 가입한 SVM을 서로 다른 파일 시스템(둘 다 1세대 `SINGLE_AZ_1`)에 만들었습니다. LDAP, OIDC, UNIX의 감사, 복원 대기의 확인은 또 다른 파일 시스템(1세대 `SINGLE_AZ_1`, 1,024 GiB, 128 MBps)에 만들었습니다. 결론은 (1) 복사, 대조, 승인, 삭제, 되돌리기, 가져오기의 흐름이 통과했다는 것, (2) 승인 없는 삭제, 사본 대조의 불일치, 승인 대기 중의 변경은 파일을 삭제하지 않았다는 것, (3) 측정하지 않은 범위는 "확인하지 않은 것"과 "제약과 미확인 사항"에 썼다는 것입니다. 수치의 근거가 필요할 때는 다음 접힌 부분을 엽니다.

<details>
<summary>확인 목록, 단계별 결과, 사용량, 실기에서 확인한 동작, 서명과 가져오기와 권한과 감사, LDAP과 OIDC의 확인 결과(약 440행)</summary>

### 확인 목록

각 항목의 제목 아래에 환경과 조건, 확인한 내용을 씁니다. 환경은 별도 언급이 없는 한 첫 항목(전제로 하는 AWS 동작의 확인)과 같습니다.

#### 전제로 하는 AWS 동작의 확인(2026-11-24, 2026-11-26)

조건: 이 패턴이 전제로 하는 AWS의 동작을 실기에서 1회씩 확인했다(개요에서 든 비교 자료에 기록, 2026-11-24와 2026-11-26, ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root)

- `CopyObject`에 `ChecksumAlgorithm=SHA256`을 붙이면 버킷의 `ChecksumSHA256`이 `FULL_OBJECT`로 파일의 SHA-256과 일치했다(8 MiB까지).
- 5.5 GiB의 멀티파트는 SHA-256이 `COMPOSITE`가 되고, CRC64NVME는 `FULL_OBJECT`로 일치했다.
- 오래된 ETag의 `--copy-source-if-match`는 `PreconditionFailed`.
- Access Point의 `DeleteObject`는 `If-Match` 미지원.
- Step Functions의 SDK 통합에서 Access Point의 별칭을 `Bucket`에 전달할 수 있었다

#### 단위 테스트와 구조 테스트

조건: 이 리포지토리에서 확인했다

- moto를 사용한 단위 테스트와, 상태 머신과 IAM의 구조 테스트.
- AWS에는 연결하지 않았습니다.
- [배포와 운영의 전제 조건](#배포와-운영의-전제-조건)의 권한과 설정은 테스트로 검사하고 있습니다

#### 5.5 GiB를 포함한 7개 파일의 통합 실행(2026-11-26)

조건: 5.5 GiB를 포함한 7개 파일의 통합 실행에서 1회씩 확인했다(2026-11-26, ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root, `selection=ATIME`, `GLACIER`, 7개 파일)

- ONTAP REST API로 `accessed_time`에 의한 선택과 uid, gid, mode, mtime, atime의 취득이 가능했다. 루트는 볼륨의 루트이며, 경로의 맨 앞에 슬래시를 붙이지 않는다. `unix_permissions`는 `640`의 정수로 반환되었다
- Distributed Map의 `ItemReader`와 `ResultWriter`가 동작했다
- Fargate가 5.5 GiB의 멀티파트 복사(`CopySourceIfMatch` 포함)를 수행했고, CRC64NVME가 원장과 일치했다
- Lambda가 5.3 GB(약 4.94 GiB)의 해시를 69.8초에 계산했다(메모리 2048 MB, 사용 152 MB)
- 두 번째 사본이 만들어지고 대조를 통과했다
- 승인 후에 승인한 6개 파일이 `DELETED`가 되었다
- 승인 대기 중에 NFS에서 고쳐 쓴 파일은 `CHANGED`가 되었고 삭제되지 않았다
- 승인을 거부하자 아무것도 삭제되지 않았다
- `Expedited` 되돌리기(5.5 GiB 포함)가 통과했고, 되돌린 6개 파일의 SHA-256이 일치했다. 7개 파일 중 남은 1개 파일은 고쳐 쓴 상태이며, 삭제도 되돌리기도 되지 않았다
- `reapply.sh`로 uid, gid, mode, mtime이 원래의 값으로 돌아왔다

#### 제외와 승인을 확인하는 통합 실행(2026-11-26)

조건: 제외와 승인을 확인하는 통합 실행에서 1회씩 확인했다(2026-11-26, ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root, `GLACIER`, 두 번째 사본 있음. dry run은 `selection=ATIME`, 운영은 `selection=MTIME`과 ONTAP REST로 속성 취득. 64 B에서 1 MiB의 파일과 51 GiB의 스파스 파일)

이 통합 실행은 5.5 GiB를 포함한 7개 파일의 통합 실행에서 확인하지 않은 항목을 확인했습니다.

- `maxFiles=50`의 선택에서 64 B의 3개 파일과 131,071 B의 1개 파일이 최소 크기로 제외되었고, 131,073 B는 남았다
- `*.vmdk` 파일과 보전용으로 지정한 접두사의 파일이 선택에서 제외되었다
- 51 GiB의 스파스 파일이 `SKIPPED_TOO_LARGE`로 원장에 실렸고, 복사되지 않았다
- 사용이 끝난 `runId`와 `requestedBy`가 없는 운영의 입력이 입력 오류로 멈췄다
- 시작한 주체와 같은 ARN의 승인이 `APPROVAL_REFUSED`가 되었고, 아무것도 삭제되지 않았다
- `delete` 함수를 승인 없이 직접 호출하면 `NOT_APPROVED`가 되어 삭제되지 않았다
- 다른 주체의 승인에서는 3개 파일이 삭제되었고, 승인 대기 중에 고쳐 쓴 1개 파일이 `CHANGED`로 남았다
- 되돌리기 후의 대조에서 3개 파일이 `RESTORE_VERIFIED`가 되었다
- 경보가 KMS로 암호화한 토픽으로 발행할 수 있었다

#### 삭제 함수의 직접 호출 확인(2026-11-26)

조건: 직접 호출을 확인하는 확인에서 1회씩 확인했다(2026-11-26, 같은 계정의 같은 Access Point, `selection=MTIME`, `GLACIER`, Fargate 없음, 256 KiB 파일 8개, `MapConcurrency=1`)

- 승인 직후에 실행을 멈추자 `APPROVED` 항목이 남았다.
- 그 항목에 대한 `delete` 함수의 직접 호출은, 다른 실행의 `claim`에서는 `NOT_APPROVED`(`approval not current`), 멈춘 실행 자신의 ARN의 `claim`에서도 `NOT_APPROVED`(`claiming execution is not running`)이며, 어느 쪽도 삭제되지 않았다.
- `reconcile`은 남은 항목을 `VERIFIED`로 되돌렸다.
- 실행 중인 실행의 통상 삭제에서는 승인한 항목이 모두 `DELETED`가 되었다.
- 승인 후와 거부 후에 태스크 토큰의 파라미터가 사라져 있었다.
- 토큰은 스택의 KMS 키로 암호화되어 있었다

#### 승인과 되돌리기 경로의 확인(2026-11-28)

조건: 승인과 되돌리기 경로를 확인하는 확인에서 1회씩 확인했다(2026-11-28, ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root, `GLACIER`, 두 번째 사본 있음, Fargate 있음, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`)

- 승인 전용 임시 IAM 역할로 승인하자 3개 파일(5.5 GiB 포함)이 `DELETED`가 되었다.
- 시작한 주체와 같은 주체의 승인은 `APPROVAL_REFUSED`였다.
- CloudTrail에서는 `SendTaskSuccess`(관리 이벤트)의 `userIdentity`가, 수리한 승인에서는 승인용 역할, 거부한 승인에서는 시작한 주체였다.
- `DeleteObject`(`resources.type`이 `AWS::S3::AccessPoint`인 데이터 이벤트의 트레일)는 11건 모두 `delete` 함수의 역할이었고, `resources`에 `AWS::FSx::Volume`, `AWS::S3::AccessPoint`, `AWS::S3::Object`가 들어갔다.
- 5.5 GiB 파일의 되돌리기는 Fargate 태스크가 복사와 되돌린 뒤의 대조를 수행하여 `RESTORE_VERIFIED`가 되었다(SHA-256은 사전에 NFS로 기록한 값과 일치).
- 실행 중인 실행의 `claim`에서의 삭제 재시도는 이미 지워진 파일을 `DELETED`(`already gone on retry`)로 했다.
- `COMPLETED_WITH_ERRORS`로 끝난 실행을 `"resume": true`로 시작하자 `reconcile`이 지워져 있던 1건을 `DELETED`, 남아 있던 1건을 `VERIFIED`로 했고, 승인 후에 그 1건이 삭제되었다.
- 승인으로부터 1시간이 지난 `APPROVED` 항목은 실행 중인 실행의 `claim`에서도 `NOT_APPROVED`(`approval not current`)였고, 승인 시각을 직전으로 한 대조군은 `DELETED`였다.
- 승인 대기가 약 69분 이어지자 `ApprovalPendingAlarm`이 `ALARM`이 되었고 통지가 도착했다.
- 지워진 경로에 NFS로 다른 파일을 놓은 뒤에 되돌리면 `EXISTS`였고, NFS 파일의 SHA-256은 바뀌지 않았다.
- 아카이브용 버킷의 사본을 다른 내용의 버전으로 교체한 뒤에 되돌리면 `RESTORE_MISMATCH`가 되었고 `RestoreMismatchAlarm`이 `ALARM`이 되었다.
- 원래의 버전을 최신으로 되돌리고 `"retryMismatched": true`로 되돌리자 `RESTORE_VERIFIED`가 되었다.
- `touch -d`로 atime을 2020년으로 한 12초 후와 약 5분 후의 `selection=ATIME` dry run은 둘 다 2개 파일을 선택했다

#### 승인 서명의 확인(2026-11-29)

조건: 승인 서명을 확인하는 확인에서 1회씩 확인했다(2026-11-29, ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root, `selection=MTIME`, `GLACIER`, 두 번째 사본 없음, Fargate 없음, 256 KiB 파일, `ApprovalSigning=true`)

- 서명한 승인 기록의 작성, 삭제 전의 검증, 감사 도구의 실행, CloudTrail과의 대조를 확인했다. 결과는 "[승인 서명의 확인 결과](#승인-서명의-확인-결과)"에 있다

#### 추가 확인(2026-11-29~2026-11-30 UTC)

조건: 추가 확인에서 1회씩 확인했다(2026-11-29~2026-11-30 UTC, 별도 언급이 없는 한 ap-northeast-1, 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, 별도 언급이 없는 한 `MapConcurrency=1`)

- 승인 대기가 `States.Timeout`으로 끝나는 것과, `watchdog` 함수가 남은 태스크 토큰을 삭제하는 것을 확인했다
- `Standard`와 `Bulk` 되돌리기의 대기 시간을 측정했다
- 256 KiB 파일 1,000개의 실행을 `MapConcurrency` 1과 10으로 측정했다
- 볼륨의 스냅샷에서 삭제한 파일을 읽을 수 있는 것과, 삭제 후에 돌아오는 용량을 확인했다
- `touch -a`의 약 10초 후에 `selection=ATIME`의 dry run을 10회 돌려, 선택되는지를 확인했다
- 서명한 기록과 원장의 연쇄 선두를 교체, 복원, 삭제하여 검지를 확인했다
- 2세대 Multi-AZ, root 이외의 UNIX 사용자, 로컬 Windows 사용자를 사용하는 NTFS 스타일 볼륨에서 아카이브, 삭제, 되돌리기의 결과를 확인했다
- Access Point에서 버킷으로 51 GiB 파일을 복사했다
- 결과는 아래 각 절과 "[승인 서명의 확인 결과](#승인-서명의-확인-결과)"에 있다

#### 설정을 바꾼 확인(2026-12-06 UTC)

조건: 1회씩 확인했다(2026-12-06 UTC. 환경은 첫 항목과 같고, 파일 시스템은 128 MBps, 별도 언급이 없는 한 `ApprovalSigning=true`)

- Access Point에 정책을 붙이지 않은 상태에서, 같은 계정의 스택 IAM 역할만으로 승인부터 삭제까지 통과했다(256 KiB 파일 2개, `DEEP_ARCHIVE`)
- S3 Glacier Deep Archive에 둔 256 KiB 파일 2개를 `Standard`, `MapConcurrency` 4로 되돌렸다. 둘 다 `RESTORE_VERIFIED`(NFS로 읽은 SHA-256이 원장과 일치)이고, 소유자 0:1, 모드 644, 결과 `COMPLETED`였다
- 2 GiB 파일 4개의 dry run(`GLACIER`)을 `MapConcurrency` 4와 1로 돌려, 같은 볼륨에 대한 NFSv3 프로브의 지연 시간을 측정했다
- SnapMirror의 대상(같은 SVM 안, `MirrorAllSnapshots`)에서 되돌릴 수 있는 것과, 삭제한 파일이 대상에 남는 기간을 확인했다
- Active Directory에 가입한 SVM(AWS Managed Microsoft AD, NTFS 스타일 볼륨)에서 아카이브부터 되돌리기까지 통과하는 것과, 도메인 컨트롤러에 닿지 않을 때의 오류를 확인했다
- `allowOversize: true`로 51 GiB 파일의 선택, 해시 계산, 복사, 승인 후의 삭제가 통과했다
- 2026-11-30 UTC의 1,000개 파일 2회 실행의 청구를 Cost Explorer에서 읽었다
- 결과는 아래 각 절에 있다

#### 가져오기 처리의 확인(2026-12-07 UTC)

조건: 1회씩 확인했다(2026-12-07 UTC. 환경은 첫 항목과 같고, 파일 시스템은 128 MBps, 이 확인을 위해 만든 새 UNIX 스타일 볼륨, `ApprovalSigning=true`, `RestorePollMinutes=1`)

- S3 Standard의 64 B와 1 MiB를 승인 없이, 그리고 승인 있이 가져왔다
- 승인의 거부, 시작한 사람 자신의 승인, 승인의 시간 초과 중 어느 것에서도 아무것도 복사되지 않았다
- S3 Glacier Flexible Retrieval의 256 KiB를 `Expedited`로 가져왔다
- Access Point에 같은 키가 있을 때 `EXISTS`가 되어 덮어써지지 않았다
- POSIX 메타데이터가 붙은 객체를 가져와, NFS에서 `reapply.sh`를 실행했다
- 멀티파트의 SHA-256(전체 값으로 사용할 수 없음)으로 둔 10 MiB를 가져왔다
- 50 GiB 초과(약 50.8 GiB)와, Fargate를 사용하는 5 GiB 초과(약 5.08 GiB)의 객체를 가져왔다
- 결과는 "[가져오기의 확인 결과](#가져오기의-확인-결과)"에 있다

#### 변경 후 버전의 실기 확인(2026-12-08 UTC)

조건: 1회씩 확인했다(2026-12-08 UTC, ap-northeast-1, 1세대 `SINGLE_AZ_1`(128 MBps), UNIX 스타일 볼륨, Access Point의 사용자는 UNIX root. ONTAP의 버전은 이 확인에서는 기록하지 않았습니다. 시작한 사람의 역할과 승인자의 역할을 나누고, 다른 세션에서 맡아 사용했으며, `RequireSeparateApprover=true`, `ApprovalSigning=true`, `ApprovalValidityHours=24`. 배포한 버전은 뒤에서 설명하는 결함을 고치기 전의 코드입니다)

- 승인에서 삭제까지의 통과, `NOT_VERIFIED`, `MANIFEST_CHANGED`, 서명이 있는 `resume`을 아카이브 방향에서 확인했다
- 되돌리기의 `EXISTS`와 `FAILED`, `RestorePollMinutes=1`의 거부를 되돌리기 방향에서 확인했다
- 가져오기의 서명 실패, 서명 없음, 승인의 기한 만료(승인 시각의 바꿔 쓰기로 재현), 1,000건, `INGEST_MISMATCH`를 가져오기 방향에서 확인했다
- 감사 도구를 연쇄 전체와 병렬 승인에 대해 실행했다
- atime의 갱신과 ONTAP의 파일 목록에 나타나기까지의 지연, `chown`과 `chmod` 뒤의 ETag, 버저닝을 켠 버킷에서의 이전 버전의 클래스를 확인했다
- 가져오기에서 S3 Glacier Flexible Retrieval의 `Standard` 복원이 끝날 때까지의 시간을 `MapConcurrency` 1과 4에서 쟀다. 5개 파일씩, `ApprovalValidityHours=24`. 두 실행 모두 검증 도중에 `ApprovalSigning`을 전환했으므로, 복원 후의 복사는 모든 파일이 서명 확인에서 거부되었다
- 결과는 "[변경 후 버전의 확인 결과](#변경-후-버전의-확인-결과)"에 있다

#### 가져온 파일에 대한 권한과 감사의 확인(2026-12-09 UTC)

조건: ap-northeast-1, ONTAP 9.19.1P4D3, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps), NTFS 스타일 볼륨, Access Point의 사용자는 WINDOWS. 워크그룹의 CIFS 서버 SVM과 AD에 가입한 SVM은 서로 다른 파일 시스템. Windows 클라이언트는 Windows Server 2022(t3.large). 항목마다 3회 이상(횟수를 쓴 것을 제외)

- `CopyObject`(대조는 `PutObject`)로 가져온 파일의 소유자와 ACL을 Windows와 ONTAP REST로 읽었다
- 부모에 먼저 ACL을 붙이고 가져와서, 새 파일과 디렉터리의 ACL을 읽었다. Access Point의 사용자를 부모의 ACL에 넣지 않은 대조도 가져왔다
- 허가된 사용자와 허가되지 않은 사용자가 SMB로 같은 파일을 열 수 있는지를 같은 실행에서 확인했다
- ONTAP 감사를 활성화하고, SACL을 붙인 부모와 붙이지 않은 부모(대조)에서 S3 경로와 SMB 경로의 기록을 읽었다
- CloudTrail의 데이터 이벤트를 전달 대상 S3에서 읽었다
- POSIX 메타데이터가 붙은 객체를 가져왔다
- 워크그룹에서 가져오기 상태 머신을 5개 파일로 1회 통과시켰다. AD 가입에서 도메인 컨트롤러에 대한 도달 불능을 1회 만들었다
- 결과는 "[권한과 감사의 확인 결과](#권한과-감사의-확인-결과)"에 있다

### 통합 실행의 환경과 단계별 결과

환경은 ap-northeast-1, FSx for ONTAP의 1세대 `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, UNIX 보안 스타일 볼륨이며, Access Point의 파일 시스템 사용자는 UNIX root입니다. 실행일은 2026-11-26(시각은 일본 시간)이며, 각 단계는 1회만 실행했습니다. 구성은 `selection=ATIME`, `GLACIER`, 두 번째 사본 있음, Fargate는 arm64의 2 vCPU와 8 GiB입니다. 데이터는 작은 6개 파일(64 B가 3개, 8 MiB가 3개. 소유자 1234:5678, 모드 640, mtime과 atime은 2020-01-02)과 5,905,580,032 B의 파일 1개입니다.

| 단계 | 결과 | 소요 |
|---|---|---|
| 1. 배포 | 성공 | |
| 2. dry run(`dryRun=true`) | 성공. 7개 파일 모두 `VERIFIED`(SHA-256 일치 6, CRC64NVME 일치 1), 두 번째 사본도 `VERIFIED`. 삭제 0바이트이며, NFS에서는 7개 파일 모두 남았다 | 244초(승인 대기 약 70초 포함) |
| 3. 승인 대기 중의 변경 | NFS에서 1개 파일을 같은 크기인 채로 4 KiB 덮어씀(mtime은 갱신). 승인 후 `CHANGED`(ETag 또는 크기 불일치)가 되었고, 삭제되지 않았다 | |
| 4. 운영(`dryRun=false`)과 승인 | 6개 파일이 `DELETED`, 1개 파일이 `CHANGED`. `bytesDeleted`는 5,922,357,440. NFS에서는 6개 파일이 사라지고, 고쳐 쓴 1개 파일만 남았다 | 310초(승인 요청까지 172초, 승인부터 완료까지 약 6초) |
| 5. 되돌리기(`tier=Expedited`, `days=1`) | 6개 파일이 `RESTORED`(5.5 GiB 포함). SHA-256은 6개 파일 모두 단계 1 전에 NFS로 기록한 값과 일치. `CHANGED`인 1개 파일은 대상 외 | 287초(작은 5개 파일은 약 2.5분, 5.5 GiB의 Fargate 복사는 2분 38초) |
| 6. 승인의 거부(`send-task-failure`) | 실행은 `REJECTED_OR_TIMED_OUT`으로 끝나고, 3개 파일은 `VERIFIED`인 채. `deletedBy`는 빈 값이며, NFS에서는 3개 파일 모두 남았다 | 16초 |
| 추가: Lambda로 5.3 GB(약 4.94 GiB)의 해시 | `VERIFIED`(SHA-256이 NFS의 값과 일치), 두 번째 사본도 `VERIFIED` | `record` 함수 69.8초(메모리 2048 MB 설정, 사용 152 MB) |
| 추가: 복원 요청의 이중 투입 | 2회째는 HTTP 409 `RestoreAlreadyInProgress`. Step Functions의 SDK 통합은 `S3.S3Exception`으로 반환한다 | |

철거는 모든 리소스를 지우고, 다시 읽어서 확인했습니다.

### 사용량(1회 실행. 청구액이 아님)

| 실행 | 파일 수 | 소요 | 상태 전이(부모 + 자식 Map 실행) | Fargate 태스크 |
|---|---|---|---|---|
| dry run | 7 | 244초 | 12 + 107 = 119 | 2회(해시와 복사 96초, 두 번째 사본 35초) |
| 운영 | 7 | 310초 | 13 + 114 = 127 | 2회(94초, 35초) |
| 되돌리기 | 6 | 287초 | 4 + 103 = 107 | 1회(156초) |
| 거부 | 3 | 16초 | 10 + 45 = 55 | 0회 |

- Lambda 실행 시간의 합계(CloudWatch. 실패한 실행을 포함하고, 4.94 GiB의 실행은 포함하지 않음): `select` 13회에 5.9초, `ontap_rest` 11회에 13.4초(실패 2회), `record` 17회에 11.7초, `ledger` 34회에 9.1초, `approval` 6회에 4.3초, `delete` 7회에 5.6초, `summarize` 5회에 5.1초, `restore` 26회에 9.2초
- Fargate는 5개 태스크로 합계 약 416초(2 vCPU, 8 GiB, arm64). DynamoDB(온디맨드)는 읽기 68.5 RCU, 쓰기 74 WCU(전 실행의 합계). 이 표의 되돌리기의 Fargate 초 수(156초)와, 단계 표의 5.5 GiB 복사의 소요(2분 38초)는 2초 어긋납니다. 각각의 값을 가져온 방법을 기록하지 않았으므로 어느 쪽이 맞는지는 정할 수 없습니다
- S3의 요청 수는 아래 1,000개 파일의 2회 실행만 측정했습니다. 그 외의 실행은 측정하지 않았습니다(요청 메트릭을 활성화하지 않았습니다)
제외와 승인을 확인하는 통합 실행(2026-11-26, 작은 파일, 두 번째 사본 있음, `MapConcurrency=2`)의 상태 전이는 다음과 같습니다. 1회씩의 값이며, 파일의 크기와 경로에 따라 바뀝니다.

| 실행 | 대상 파일 | 소요 | 상태 전이(부모 + 자식 Map 실행) | 파일 1개당 |
|---|---|---|---|---|
| dry run | 4 | 66초(승인 대기 약 20초 포함) | 12 + 60 = 72 | 18 |
| 운영(3개 삭제, 1개 `CHANGED`) | 4 | 45초(승인 대기 포함) | 14 + 64 = 78 | 19.5 |
| 되돌리기(Expedited, 대조 포함, 1개는 `EXISTS`) | 4 | 192초 | 4 + 52 = 56 | 14 |

256 KiB 파일 1,000개, 승인을 포함한 운영 실행(2026-11-29~2026-11-30 UTC, `selection=MTIME`, `GLACIER`). 설정마다 1회입니다.

| `MapConcurrency` | 시작부터 승인 요청까지 | 전체 소요 |
|---|---|---|
| 1 | 36분 | 69분 10초 |
| 10 | 3분 37초 | 7분 7초 |

1회 실행당 Lambda 호출은 `record`, `ledger`, `delete`가 각각 1,000회였습니다. Access Point의 CloudTrail 데이터 이벤트는 `GetObject` 2,000, `HeadObject` 3,000(`MapConcurrency` 10 실행은 2,997. 집계 시점에 전달되지 않은 로그 파일이 있었습니다), `DeleteObject` 1,000, `CopyObject` 1,000(복사 원본으로), `ListObjects` 2였습니다. 아카이브용 버킷의 요청 메트릭은 PUT 약 1,012, HEAD 1,010~1,142, GET 1,007이었습니다. 청구액은 "비용 추정"에 있습니다. `MapConcurrency` 10의 측정은 256 KiB 파일입니다. 큰 파일을 높은 병렬도로 읽은 결과는 "Performance Considerations"에 있습니다.

### 실기 통합 실행으로 확인한 동작

패턴의 설계에서 전제로 하고 있는 동작입니다.
- `selection=ATIME`에서는 이 패턴 자신의 읽기가 `accessed_time`을 갱신합니다(dry run 후에 NFS로 읽은 atime이 실행 시각이 되어 있었습니다. 2026-11-26, 1회). `dryRun=true`로 한 번 돌리면 해시 계산의 읽기로 파일의 atime이 실행 시각이 되어, 같은 입력으로 `dryRun=false`를 돌려도 선택되지 않을 수 있습니다. 0건으로 끝난 것은 2026-11-26의 2회입니다(dry run 직후에 같은 입력으로 돌린 운영과, `touch -d`로 atime을 되돌린 약 10초 후의 실행). 다른 7개 파일의 통합 실행에서는 dry run 후에 atime을 되돌린 기록이 없는 채로, 직후의 운영이 7개 파일을 선택했습니다. 원인은 특정하지 않았습니다. dry run 직후에 같은 후보로 운영을 돌린다면 `selection=MTIME`을 사용하십시오(`LastModified`는 읽기로 바뀌지 않습니다). `touch -a`의 약 10초 후에 `selection=ATIME`의 dry run을 돌리는 확인은 10회 중 10회 모두 2개 파일을 선택했습니다(0건이었던 2회는 둘 다 재현되지 않았습니다). dry run의 복사도 파일을 읽으므로 atime은 읽은 시각이 됩니다. 2026-12-08의 측정에서는 dry run 후의 재선택이 0건이 되는 조건을 3회 중 3회 재현했습니다("처리 흐름"의 `selection=ATIME` 설명). 위의 2026-11-26의 0건 중 dry run 직후의 운영은 같은 조건이지만, 7개 파일의 통합 실행에서 같은 조건의 운영이 7건을 선택한 차이는 설명하지 못했습니다
- ETag에 대해 공식 기술과 이 환경의 측정은 다음과 같습니다. 공식 페이지([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), 2026-11-26 열람)는 "The ETag reflects changes only to the contents of an object, not its metadata"라고 쓰고 있습니다. 이 환경의 1회 측정에서 같은 크기와 같은 mtime을 가진 내용이 다른 파일 3개가 같은 ETag를 반환했습니다. 따라서 이 패턴은 크기와 mtime이 바뀌지 않는 내용의 변경은 삭제 전 ETag와 크기의 확인으로 발견되지 않는 것으로 취급합니다. 승인 대기 중에 크기가 같은 채로 mtime이 갱신된 변경은 검출되었습니다(5.5 GiB를 포함한 7개 파일의 통합 실행의 단계 3, 제외와 승인을 확인하는 통합 실행의 운영)
- Access Point를 통해 마지막 파일을 지우면 비게 된 상위 디렉터리도 사라집니다(제외와 승인을 확인하는 통합 실행에서 확인). 되돌리기의 `CopyObject`가 상위 디렉터리를 다시 만듭니다
- 되돌린 파일의 소유자는 0:1, 모드는 644, 수정 시각은 되돌린 시각이었습니다. NFS로 볼륨을 마운트한 호스트에서 생성된 `reapply.sh`를 root로 실행하자 원래의 uid, gid, mode, mtime(1234:5678, 640, 2020-01-02 03:04:05)으로 돌아왔고, 내용의 SHA-256은 바뀌지 않았습니다
- 되돌리기 상태 머신은 `CHANGED`로 남은 파일도 아카이브용 버킷에 사본이 있으면 대상으로 선택합니다. Access Point에 같은 키가 있으면 `EXISTS`로 덮어쓰지 않습니다(제외와 승인을 확인하는 통합 실행의 되돌리기에서 1건을 확인)
- 되돌리기의 5.5 GiB는 `Expedited` 요청이 접수되었고, 완료도 약 4분 이내였습니다
- 승인되지 않은 실행은 `ApprovalTimeoutHours=1`에서 승인 대기가 1시간 0분 11초 후에 `States.Timeout`으로 끝나고, 거부의 `summarize`로 진행하여 `SUCCEEDED`로 끝났습니다. 항목은 `VERIFIED`인 채, 파일은 볼륨에 남았고, 태스크 토큰의 파라미터는 `summarize`가 삭제했습니다
- 승인 대기 중에 멈춘 실행은 태스크 토큰을 남겼습니다. `watchdog` 함수는 저장으로부터 2시간 14분 후(승인의 타임아웃 1시간에 1시간을 더한 시간, 스케줄은 15분마다)에 그것을 삭제했습니다. CloudTrail의 `DeleteParameter` 이벤트(`watchdog` 함수의 역할에 의한)로 확인했습니다
- 삭제 전에 볼륨의 스냅샷을 만들어 두면, 삭제한 파일은 NFS에서는 `.snapshot/<name>/<path>`, Access Point에서는 키 `.snapshot/<name>/<path>`로 읽을 수 있었습니다. NFS에서 `cp -p`를 사용해 되돌리면 소유자, 모드, mtime이 남았습니다. Access Point를 통해 `.snapshot/...` 키에서 `CopyObject`로 되돌리면 소유자는 Access Point의 사용자(0:1, 644), mtime은 복사한 시각이 되었습니다. SHA-256은 둘 다 일치했습니다.
- 파일을 쓴 뒤에 만든 스냅샷이 없으면 1 GiB 파일을 지웠을 때 용량은 10초 이내에 돌아왔습니다. 그 스냅샷이 있으면 스냅샷의 사용량은 1,253 MiB로 스냅샷용 예약 1,024 MiB를 넘었고, 약 229 MiB가 볼륨의 사용량을 파고들었습니다. 약 240 MiB의 사용량이 남은 것과 맞습니다
- Access Point의 파일 시스템 사용자가 root 이외의 UNIX 사용자(`pcuser`, uid 65534)인 경우, 그 사용자가 소유한 디렉터리의 파일은 삭제되었습니다. root가 소유한 755 디렉터리에서는 복사는 되었지만 `DeleteObject`가 `AccessDenied`가 되었고, 항목은 `DELETING`인 채로, 실행은 `SUCCEEDED`로 끝나 `summarize`의 결과는 `COMPLETED_WITH_ERRORS`, 파일은 남았습니다
- 2세대 Multi-AZ(`MULTI_AZ_2`, HA 쌍 1조, 384 MBps, ONTAP 9.19.1P4D1)에서는 3개 파일의 아카이브, 승인, 삭제, `Expedited` 되돌리기가 통과하여 `RESTORE_VERIFIED`가 되었습니다. NTFS 스타일 볼륨(Active Directory에 가입하지 않은 워크그룹 CIFS 서버의 로컬 Windows 사용자를 사용하는 Access Point)에서는 3개 파일의 아카이브, 삭제, `Expedited` 되돌리기가 통과했고, SHA-256은 원본 파일과 일치했습니다.
- 51 GiB(54,760,833,024 B) 파일을 Access Point에서 범용 버킷으로 `aws s3 cp`로 복사했습니다(8 MiB의 `UploadPartCopy` 6,528 파트의 멀티파트 복사). 3분 9초였고, 클라이언트의 NIC를 통과한 것은 25 MB, 복사본의 SHA-256은 일치했습니다. 패턴 자체를 통과시킨 확인은 아닙니다. 패턴은 `allowOversize`가 없으면 50 GiB를 넘는 파일을 제외합니다
- Access Point에 정책이 없어도(`NoSuchAccessPointPolicy`) 같은 계정에서는 스택의 IAM 역할만으로 승인, 선택, 복사, `HeadObject`, 삭제가 통과했습니다(256 KiB 파일 2개, `DEEP_ARCHIVE`, 2026-12-06 UTC, 1회). 따라서 `tools/render_access_point_policy.py`가 만드는 정책은 같은 계정 안에서는 필수가 아니며, 권한을 좁히는 추가 제한입니다
- SnapMirror의 대상(같은 SVM 안, 정책 `MirrorAllSnapshots`, DP 볼륨). 패턴이 3개 파일을 삭제한 뒤에도 다음 업데이트까지는 대상에 그 3개 파일이 남았습니다. NFS의 `cp -p`로 되돌리면 소유자, 모드, mtime이 남았고 SHA-256은 일치했습니다. 1회 업데이트한 뒤에는 삭제한 파일이 대상의 활성 파일 시스템에 없었습니다. 직전의 SnapMirror 스냅샷에는 있고 새 스냅샷에는 없었습니다. 관측은 여기까지의 2가지입니다(1회). 업데이트를 2회 이상 한 뒤의 상태와, 보존하는 정책에서의 동작은 측정하지 않았습니다. 삭제한 파일을 대상에 계속 남기려면, 그 파일을 포함하는 스냅샷을 남기는 구조(소스 쪽에서 남기는 스냅샷 등)가 필요하다고 생각합니다(미확인)
- Active Directory에 가입한 SVM(AWS Managed Microsoft AD, `FileSystemAdministratorsGroup`은 "Domain Admins", 중간 OU 있음, NTFS 스타일 볼륨, Access Point의 사용자는 도메인 사용자)에서 3개 파일의 아카이브, 승인, 삭제, `Expedited` 되돌리기가 통과하여 `RESTORE_VERIFIED`가 되었고 SHA-256은 일치했습니다. 디렉터리 컨트롤러의 보안 그룹의 인바운드 규칙을 모두 취소하여 도메인 컨트롤러에 닿지 않게 하자, 약 3~5분은 조작이 계속 통과했고, 그 뒤에는 그 Access Point에 대한 `ListObjectsV2`, `GetObject`, `PutObject`가 `AccessDenied`가 아니라 `InvalidBucketState`("The request is not valid for the current state of the bucket")로 실패했으며, `HeadBucket`은 성공과 `409 Conflict`를 번갈아 반환했습니다. AD에 가입하지 않은 같은 파일 시스템의 SVM의 Access Point는 계속 동작했습니다(대조). 규칙을 되돌리자 5분 이내에 회복했습니다. 1개의 세션에서 2회 관측했습니다(ONTAP 9.19.1P4D1)
- `allowOversize: true`로 51 GiB(54,760,833,024 B) 파일을 패턴에 통과시켰습니다(Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). 선택, 해시 계산, 복사는 Fargate에서 이루어졌고, 시작부터 승인 요청까지 13분이었습니다. 원장의 SHA-256은 NFS에서 계산한 값과 일치했고, 아카이브용 버킷의 객체는 같은 길이로 CRC64NVME를 가지고 있었으며, 승인 후에 `DELETED`가 되었습니다(1회). 이 파일을 `Standard`(`GLACIER`)로 되돌리자 요청부터 되돌리기 완료까지 약 3시간 5분이었습니다(1회)

#### LDAP의 UNIX 사용자, UNIX 볼륨의 감사, 복원 대기, OIDC의 확인(2026-12-09 UTC)
조건: ap-northeast-1, ONTAP 9.19.1P4D3, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps), UNIX 스타일 볼륨(Access Point의 기본 사용자는 root)과 NTFS 스타일 볼륨(워크그룹의 CIFS 서버). 클라이언트는 Amazon Linux 2023(t3.large). LDAP 서버는 Ubuntu 24.04의 t3.small, OpenLDAP 2.6.10, 평문, 익명. 항목별 횟수는 결과의 표에 썼다
- LDAP의 UNIX 사용자를 `UnixUser`로 한 Access Point의 생성, 소유자, 모드, LDAP 서버의 정지, `uidNumber`의 변경을 확인했다
- UNIX 스타일 볼륨에 NFSv4의 감사 ACE를 붙이고, S3와 NFS 조작의 ONTAP 감사 기록을 읽었다
- S3 Glacier Flexible Retrieval의 `Standard` 복원을 기다리는 가져오기를, `ApprovalValidityHours`가 1과 24인 스택에서 5개 파일씩 확인했다
- NTFS 스타일 볼륨에 1,000건을 가져왔다
- Amazon Cognito를 IdP로 한 OIDC의 ID로, 역할 맡기, Access Point의 정책, CloudTrail, 파일 측의 기록을 확인했다. S3 Access Grants를 시도했다
- 결과는 "[LDAP, OIDC, UNIX의 감사, 복원 대기의 확인 결과](#ldap-oidc-unix의-감사-복원-대기의-확인-결과)"에 있다

#### 추가 확인(2026-12-09~2026-12-10 UTC)

조건: ap-northeast-1, ONTAP 9.19.1P4D3, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps). 항목별 횟수는 "[추가 확인 결과](#추가-확인-결과)"와 각 소절에 썼습니다. AD에 가입한 SVM의 확인은 별도 파일 시스템(같은 구성)에 만들었습니다.

- S3 Glacier Deep Archive의 `Standard`와 `Bulk`, S3 Glacier Flexible Retrieval의 `Standard`(`MapConcurrency=1`의 직렬) 복원을 기다리는 가져오기를 5개 파일씩 확인했다
- SSE-KMS로 암호화한 가져오기 원본 버킷에서의 가져오기를, 역할의 권한을 바꾸면서 확인했다
- LDAP의 `uidNumber` 변경과 ONTAP의 `unix-user` 캐시, LDAPS와 STARTTLS, OIDC의 그룹 필터링, 토큰의 만료, SAML 2.0을 확인했다
- AD에 가입한 SVM에서 가져온 파일의 소유자와 ACL, UNIX Access Point에 AD의 이름을 쓰는 구성, Kerberos의 NFS, 상속을 끊은 부모에 대한 1,000건을 확인했다
- 가져오기의 10가지 케이스(승인 없음, 승인 있음, 거부, 같은 주체의 승인, 시간 초과, `Expedited`, 기존 키, POSIX 메타데이터, 50 GiB 초과, Fargate)를 각 3회 다시 측정했다

### 확인하지 않은 것

- S3의 HTTP 503 `SlowDown`을 받았을 때의 재시도(실기에서는 일어나지 않았습니다). S3 서비스 모델에 `SlowDown`의 오류 타입은 없고, 실기에서 본 모델에 없는 2개 오류(409의 복원 이중 투입과 412의 전제 조건 불일치)는 둘 다 `S3.S3Exception`으로 반환되었습니다. 그래서 S3 SDK 통합의 태스크는 `S3.SlowDownException`과 나란히 `S3.S3Exception`도 재시도합니다(412도 최대 3회 재시도한 뒤에 파일이 `CHANGED`가 됩니다). 이유의 구분: 기술적으로 어렵다(의도해서 일으킬 수 없다)
- `kms:Verify`의 스로틀링. 이유의 구분: 기술적으로 어렵다(KMS 쿼터를 넘는 요청률이 필요하다)
- 이 패턴 자체의 SMB 이용. 이유의 구분: 범위 밖(이 패턴은 SMB를 사용하지 않는다). 가져온 파일의 ACL을 확인하기 위해 Windows에서 SMB로 여는 확인은 2026-12-09에 했습니다("권한과 감사의 확인 결과")
- SNS와 Parameter Store 이외의 승인 경로. 이유의 구분: 범위 밖(패턴이 구현하지 않았다)
- 워크그룹의 로컬 그룹을 ACL에 쓰는 구성, EVTX 형식의 감사 로그, ONTAP CLI(`vserver security file-directory ntfs sacl`)로 SACL을 붙이는 방법. 이유의 구분: 범위 밖(2026-12-09의 NTFS의 확인은 로컬 사용자, XML 형식, REST와 SMB로 좁혔다)
- LDAP 사용자의 Access Point에 대한 ONTAP의 감사. 이유의 구분: 시간(UNIX 스타일의 감사는 root와 로컬 UNIX 사용자의 Access Point로 측정했다)
- NFS에서 `reapply.sh`를 실행했을 때의 NTFS 볼륨의 동작. 이유의 구분: 범위 밖(쓰기 경로가 NFS의 root이며, NTFS 소유자에 미치는 영향은 별개의 물음)
- `RequireSeparateApprover=true`의 가져오기에서의 NTFS 확인, 5 GiB를 넘는 파일과 Fargate 경로의 NTFS 확인, 1 MiB 이상의 객체를 가져오는 NTFS 확인. 이유의 구분: 시간(기동자와 승인자의 역할 작성을 생략했다. AD 가입의 확인 객체는 21바이트)
- SAML과 OIDC의 추가 항목: IdP 메타데이터의 인증서 갱신, SAML의 암호화, OIDC의 토큰 무효화(`GlobalSignOut`) 뒤의 인수한 세션, IAM의 OIDC `aud`를 나누는 설계. 이유의 구분: 범위 밖. SAML의 `SubjectConfirmationData`의 `NotOnOrAfter`(1분)와 `Conditions`(5분) 중 어느 쪽이 유효한지. 이유의 구분: 시간
- LDAP의 TLS: 인증서의 기한 만료(이유의 구분: 기술적으로 어렵다. OpenSSL 3.0의 `x509 -req`로 과거 기한의 인증서를 만들 수 없다), LDAP 서버가 여러 대일 때, LDAPS 절차의 사양(이유의 구분: 시간)
- AD에 가입한 SVM의 가져오기: 1 MiB 이상의 오브젝트, 상속을 끊은 부모에서 `Everyone`을 나중에 제거하는 조작(이유의 구분: 범위 밖). Kerberos 티켓의 기한이 끝날 때까지 기다리는 측정, NFSv4의 Kerberos 감사 이벤트(나오지 않았지만 감사의 이벤트 종류를 좁혔을 가능성을 확인하지 않았다), `sec=sys` 마운트 실패의 원인 분리(이유의 구분: 시간)
- 복원을 기다리는 가져오기: 각 파일의 복원이 몇 분에 끝났는지, `Bulk` 완료의 분 단위 시각(이유의 구분: 시간. 폴링 기록이 일부 빠졌다), S3 Glacier Flexible Retrieval의 `Bulk` 복원 뒤의 복사(이유의 구분: 시간), SSE-KMS 원본에서 Fargate 태스크 역할의 권한, 5 GiB를 넘는 Fargate의 복수 병렬 상한(이유의 구분: 범위 밖)

### 가져오기의 확인 결과

환경은 2026-12-07(UTC), ap-northeast-1, 1세대 `SINGLE_AZ_1`(128 MBps), ONTAP 9.19.1P4D1, 이 확인을 위해 만든 UNIX 스타일 볼륨(Access Point의 사용자는 UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`입니다. Fargate는 arm64의 2 vCPU와 8 GiB입니다. 각 케이스는 1회만 실행했습니다. 소요는 Step Functions 실행 이력의 시각입니다.

| 케이스 | 결과 | 소요 |
|---|---|---|
| `requireApproval: false`, S3 Standard의 64 B와 1 MiB | 2건 모두 `INGEST_VERIFIED`. 기댓값은 원본의 CRC64NVME. NFS로 읽은 SHA-256은 원본 파일과 일치 | 실행 전체 9.3초(파일마다 1.9초와 2.4초) |
| 같은 2건을 `requireApproval`을 생략하고(기본값 `true`) | 승인 대기 중 Access Point의 놓는 위치는 0건이며 원장은 `INGEST_LISTED`. 시작 27초 후에 승인하여 2건 모두 `INGEST_VERIFIED` | 실행 전체 38.1초(승인 기록 2.2초, 복사와 대조 7.4초) |
| 승인의 거부(`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. Access Point는 0건, 원장은 `INGEST_LISTED`인 채 | 거부부터 종료까지 0.7초 |
| 시작한 사람으로 신고한 주체와 같은 주체의 승인 | `APPROVAL_REFUSED`. Access Point는 0건, 원장은 `INGEST_LISTED`인 채 | 승인부터 종료까지 1.7초 |
| 승인의 시간 초과(`ApprovalTimeoutHours=1`) | 승인 대기가 `States.Timeout`으로 요청 1시간 0분 0초 후에 끝나고, `REJECTED_OR_TIMED_OUT`. Access Point는 0건, 원장은 `INGEST_LISTED`인 채. 태스크 토큰의 파라미터는 사라져 있었다 | 시간 초과부터 종료까지 1.6초(실행 전체 3,602.5초) |
| S3 Glacier Flexible Retrieval의 256 KiB, `tier: Expedited` | `Expedited`가 접수되어 `Standard`로 바꿀 필요가 없었다. 복원 요청은 실행의 0.8초 후. 1분 간격의 1회째 확인(61초 후)은 미완료, 2회째(122초 후)에서 완료되어 `INGEST_VERIFIED` | 실행 전체 128.2초 |
| Access Point에 같은 키가 있다(Access Point는 64 B, 원본은 128 B) | `EXISTS`. Access Point의 파일은 64 B인 채. 결과는 `COMPLETED` | 실행 전체 5.0초 |
| POSIX 메타데이터 있음(`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED`와 `reapply.sh`. NFS에서의 복사 직후는 0:1, 모드 644. `reapply.sh`를 root로 실행한 뒤에는 1234:5678, 모드 640, 수정 시각 2020-01-02 03:04:05 UTC. SHA-256은 바뀌지 않음 | 실행 전체 5.9초 |
| 멀티파트의 SHA-256으로 둔 10 MiB(전체 값으로 사용할 수 없음) | 복사 전에 `ingest` 함수가 원본을 읽어 SHA-256과 CRC64NVME를 계산(0.6초). `INGEST_VERIFIED`. NFS의 SHA-256은 원본과 일치 | 실행 전체 6.3초 |
| 54,525,952,000 B(약 50.8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. Access Point는 0건. `s3Uri`가 결과에 남고, `outcome`은 `COMPLETED_WITH_ERRORS` | 실행 전체 5.1초 |
| 5,452,595,200 B(약 5.08 GiB, S3 Standard, Fargate) | 복사도 재읽기도 Fargate. `INGEST_VERIFIED`. NFS의 SHA-256은 원본과 일치. 소유자 0:1, 모드 644 | 실행 전체 257.8초(복사 태스크 150초, 재읽기 태스크 102초) |

이 확인에서는 S3에 `PutObject`로 둔 새 객체는 체크섬을 지정하지 않아도 CRC64NVME를 가지고 있었습니다(`HeadObject`의 `ChecksumType`은 `FULL_OBJECT`). 그래서 복사 전에 원본을 읽어 계산하는 경로가 동작한 것은 멀티파트의 SHA-256 1건뿐입니다.

### 승인 서명의 확인 결과

환경: ap-northeast-1, 2026-11-29(일본 시간으로는 11-30), `ApprovalSigning=true`의 스택 1개, 1회 실행당 256 KiB 파일 2개 또는 3개, 아카이브의 스토리지 클래스는 S3 Glacier Flexible Retrieval, NFS 볼륨의 FSx for ONTAP S3 Access Points. 거부를 확인한 케이스에서는 승인한 실행이 아직 동작하는 동안에 `delete` 함수를 직접 호출했습니다.

| 확인한 내용 | 결과 |
|---|---|
| 통상의 실행 | 서명한 기록이 쓰였습니다. 그 `payloadSha256`에 대한 `aws kms verify --message-type DIGEST`는 `SignatureValid: true`를 반환했고, 전부 0인 다이제스트에서는 `KMSInvalidSignatureException`을 반환했습니다 |
| 승인 후에 원장의 `approvedBy`를 바꾼 경우 | `NOT_APPROVED`(`approval signature invalid`). 파일은 볼륨에 남았습니다 |
| 서명한 기록 안에서 1개 항목의 size를 1 늘린 경우 | 마찬가지로 거부. 파일은 남았습니다 |
| 서명한 기록을 삭제한 경우 | 마찬가지로 거부. 기록을 되돌린 뒤에는 같은 파일이 삭제되었습니다 |
| 감사 도구(`--key-id`와 `--offline-public-key` 둘 다) | 6건의 기록의 연쇄에서 `OK`. 중앙의 기록을 바꾸면 `BREAK`(`payloadSha256 does not match the payload`)를 출력하고 종료 코드 1. 앞뒤의 기록은 `OK` |
| CloudTrail | `SendTaskSuccess` 이벤트 6건은 모두 승인자에 의한 것이며 `approvedBy`와 일치했습니다. `approval` 함수의 역할에 의한 `kms:Sign` 이벤트 6건은 서명한 기록 6건에 대응했습니다. `delete` 함수의 역할에 의한 `DeleteObject` 데이터 이벤트 8건은 `DELETED`인 8개 항목에 대응했고, 거부한 파일에 대한 이벤트는 없었습니다. `validate-logs`는 데이터 이벤트 트레일의 다이제스트 파일과 로그 파일이 유효하다고 보고했습니다 |
| 1개 실행의 서명한 기록을 다른 실행의 유효한 기록의 복제로 교체한 경우 | 감사 도구는 `BREAK`(`prevSignature`가 직전 기록의 서명이 아님. 연쇄의 선두가 다름)를 보고했고 종료 코드 1. 서명 기록을 이전 버전의 객체로 되돌리자 `OK`로 돌아왔습니다. 이전 버전으로 되돌릴 수 있는 것은 아카이브용 버킷의 버전 관리가 활성화되어 있을 때뿐이며, 기본값(`EnableArchiveVersioning=false`)에서는 되돌릴 수 없습니다. 이 확인에서의 버전 관리 설정은 기록에 남아 있지 않습니다 |
| 원장의 연쇄 선두 항목을 삭제한 경우 | 감사 도구는 `BREAK`(연쇄의 선두 항목이 없음)를 보고했고 종료 코드 1 |
| 그 삭제 뒤의 다음 승인 | 수리되어 그 파일은 삭제되었습니다(`delete` 함수는 연쇄의 연속을 확인하지 않습니다). 그 기록의 `prevSignature`는 비어 있으며, 감사 도구는 그 기록에 `BREAK`를 보고했습니다 |

`kms:Sign`과 `SendTaskSuccess`의 이벤트는 CloudTrail의 이벤트 이력에서 읽었습니다. 그 계정에서 관리 이벤트를 기록하는 트레일은 로그 파일 무결성 검증이 비활성화되어 있었기 때문입니다. 대조 절차 1에는 이 검증의 활성화가 필요합니다.

단위 테스트(moto)만으로 확인한 내용: 원장의 `approvedAt`, size, ETag, 체크섬의 변경, 다른 키로 만든 서명, `kms:Verify`의 실패와 도달 불능, `ApprovalSigning=false`, 동시의 승인, 중앙 또는 마지막 기록의 삭제. 확인하지 않은 내용: `kms:Verify`의 스로틀링, 4개 파일 이상의 실행. "서명한 기록을 다른 실행의 복제로 교체한 경우", "원장의 연쇄 선두 항목을 삭제한 경우", "그 삭제 뒤의 다음 승인"의 3개 행은 2026-11-29~2026-11-30(UTC)에 같은 환경에서 확인했습니다.

### 변경 후 버전의 확인 결과

환경은 "변경 후 버전의 실기 확인(2026-12-08 UTC)"과 같습니다. 각 케이스는 1회입니다(횟수나 건수를 쓴 것은 그대로입니다). 1,000건의 가져오기만 `MapConcurrency`를 1과 4로 하여 1회씩 쟀습니다.

| 확인한 내용 | 결과 |
|---|---|
| 승인에서 삭제까지의 통과(3개 파일, `dryRun=false`, 시작한 사람과 승인자는 다른 역할의 세션) | `COMPLETED`. 원장은 3건 모두 `DELETED`이며 `deletedBy`는 승인자의 세션. 볼륨의 파일은 사라졌다. `tools/verify_approval_chain.py`는 `OK`(기록 1건)이며 연쇄의 선두와 일치 |
| 승인 후, 삭제 전에 아카이브용 버킷의 사본을 다른 내용으로 덮어쓰기 | `NOT_VERIFIED`. 체크섬이 없는 `put-object`에서는 `ChecksumSHA256 absent on the archived object`, 다른 내용의 SHA-256을 붙인 `put-object`에서는 `ChecksumSHA256 differs`. 파일은 볼륨에 남고, `outcome`은 `COMPLETED_WITH_ERRORS`, `notDeleted`에 실렸다. 원장의 `status`는 `APPROVED`인 채 |
| 승인 전에 매니페스트의 `selectionRule.olderThanDays`를 바꿔 쓰기 | 승인이 `{approved: false, reason: MANIFEST_CHANGED}`를 기록하고, `outcome`은 `APPROVAL_REFUSED`. 원장은 `VERIFIED`, 서명 기록은 쓰이지 않았고, 파일은 남았다 |
| 서명이 있는 `resume`(15개 파일, 2건 삭제 후에 정지) | 새 승인 기록이 쓰이고 15건 모두 `DELETED`. 최초 회의 기록에 `BREAK`(매니페스트의 덮어쓰기). 처리의 흐름은 "중단된 삭제의 복구" |
| 되돌리기에서 Access Point에 같은 키가 있을 때(`Expedited`, 복원 대기 간격 60초, S3 Glacier의 복원이 끝나기 전에 Access Point에 다른 내용을 썼다) | 항목은 `EXISTS`, 볼륨의 파일은 쓴 내용 그대로, 원장은 `DELETED`, `outcome`은 `COMPLETED`. 이유는 원장에 없고 실행의 출력에만 있었다 |
| 되돌리기에서 아카이브용 버킷의 사본을 지워 두었을 때 | 항목은 `FAILED`(`S3.NoSuchKeyException`), `outcome`은 `COMPLETED_WITH_ERRORS`, 원장은 `DELETED`인 채로 `restoreOutcome=FAILED`와 `restoreError`(AWS SDK의 오류의 JSON 문자열)를 가진다. 볼륨에는 아무것도 쓰이지 않는다 |
| `RestorePollMinutes=1`, `RestoreMaxWaitHours=72`로 되돌리기를 시작 | 업데이트는 CloudFormation이 받아들였고, 되돌리기가 1초 만에 `InvalidConfiguration`(60480 이벤트)으로 실패 |
| 가져오기에서, 승인 후에 원장의 `size`를 바꿔 쓰기(서명 있음, S3 Glacier Flexible Retrieval의 `Expedited` 복원 대기 중) | 항목은 `NOT_APPROVED`이며 복사되지 않는다. `outcome`은 `COMPLETED_WITH_ERRORS`, 결과의 `notCopied`에 실린다. 원장은 `INGEST_APPROVED`인 채로 이유 없음. 감사 도구는 이 바꿔 쓰기를 보고하지 않았다(이 버전의 감사 도구는 원장의 값을 비교하지 않았다) |
| 가져오기에서 `ApprovalSigning=false`(3개 파일) | 3건 모두 `INGEST_VERIFIED`. 서명 기록은 없고, 원장에 `approvalSigKey`와 `approvalPayloadSha256`이 없다 |
| 가져오기에서, 승인 시각을 원장에서 2026-12-07T10:00Z로 바꿔 쓰기(`ApprovalValidityHours=24`. 실제 대기가 아니라 바꿔 쓰기에 의한 재현) | 원장에 `notCopiedReason=APPROVAL_EXPIRED`(`status`는 `INGEST_APPROVED`). 결과의 `approvalExpired`와 `notCopied`에 키, `outcome`은 `COMPLETED_WITH_ERRORS`. 실제로 승인의 유효 기간을 넘는 대기에서는 확인하지 않았습니다 |
| 가져오기의 1,000건(1 KiB 객체, S3 Standard, `maxFiles` 1,000) | `MapConcurrency=1`은 37분 46초, 4는 10분 7초(3.7배). 둘 다 1,000건이 `INGEST_VERIFIED`. 승인 대기 13초를 포함. 파일 1개의 자식 실행은 상태 11회의 전이, Lambda 3회의 호출. 금액은 추정하지 않았습니다(단가를 얻지 못했다) |
| 가져오기의 `INGEST_MISMATCH`(128 MiB 객체 3개. 키가 Access Point에 나타난 직후에 21바이트로 덮어쓰는 처리를 병행) | 3건 모두 `INGEST_MISMATCH`, `outcome`은 `COMPLETED_WITH_ERRORS`, `mismatches`에 3건. 덮어쓴 21바이트의 파일은 Access Point에 남는다. 덮어쓰기는 키가 보이고 나서 58~169 ms 뒤. 작은 객체에서는 시험하지 않았습니다 |
| 가져오기에서, S3 Glacier Flexible Retrieval(`GLACIER`)의 `Standard` 복원(256 KiB 객체 4개를 `MapConcurrency=4`로 동시에 요청. 5번째는 빈 슬롯을 기다렸다) | 요청에서 복원 완료까지 3시간 2분 23초, 3시간 4분 23초, 3시간 12분 26초, 3시간 13분 27초(60초마다 확인, 2026-12-08, 1회). AWS의 기재는 3~5시간. 4개 요청은 0.2초 사이에 나갔지만 동시에는 끝나지 않았다. 객체 1개를 `MapConcurrency=1`로 30분마다 확인한 다른 실행에서는 3시간 0분~3시간 30분에 끝났다. 5번째 파일은 첫 번째가 끝난 뒤(3시간 2분 뒤)에 시작했다. 측정하지 않은 것은 객체 크기에 따른 차이(모두 256 KiB), 시간대에 따른 차이, 2회째의 실행 |
| 가져오기에서 `Standard` 복원이 끝난 뒤의 복사, `MapConcurrency=1`의 5개 파일의 대기 | 이 실행에서는 관측하지 않았다. 2회의 실행(합계 10개 파일)은 `ApprovalSigning`을 전환한 뒤였기 때문에 모든 파일이 `NOT_APPROVED`, 이유 `APPROVAL_SIGNATURE_INVALID`로 서명 확인에서 거부되었다(승인부터 마지막 거부까지 3시간 14분과 3시간 30분으로 유효 기간 24시간 이내. 기한 만료가 아니다). `MapConcurrency=1`의 실행에서는 2~5번째 파일은 복원을 요청하기 전에 승인의 3시간 30분 후에 거부되었다. 복원이 끝난 뒤의 복사는 2026-12-09에 다른 환경에서 관측했다("LDAP, OIDC, UNIX의 감사, 복원 대기의 확인 결과"). `MapConcurrency=1`의 5개 파일의 직렬은 2026-12-10에 따로 측정했다("추가 확인 결과") |
| `ApprovalSigning`을 `true` → `false` → `true`로 전환(2분간, 2026-12-08) | `false` 업데이트에서 별칭이 사라지고 키는 남았으며, `true` 업데이트에서 새 키가 만들어졌다. 전환 전에 승인한 가져오기 2회의 전체 10개 파일이 `kms:Verify failed: KMSInvalidSignatureException`으로 `APPROVAL_SIGNATURE_INVALID`. 원장은 `INGEST_APPROVED`인 채로 이유 없음 |
| 감사 도구의 전체(기록 15건) | 병렬 승인에서 수 밀리초(9 ms) 차이의 2개 승인을 시각순으로 늘어놓아, 연쇄가 올바른데도 3건이 `BREAK`(`prevSignature is not the signature of the record before it`). 연쇄의 선두는 마지막 기록과 일치. 최초 회의 `BREAK`(`resume`의 매니페스트 덮어쓰기)가 별도로 1건. 1,000개 파일의 기록을 포함한 나머지는 `OK` |
| atime의 갱신(각 3개 파일, atime을 10일 전으로 한 뒤 `olderThanDays=5`) | "처리 흐름"의 `selection=ATIME` 설명에 있다. dry run의 읽기로 3회 중 3회, NFS의 읽기와 `touch -a`로 3회 중 3회, 현재 시각이 되었다. 지연은 7초보다 뒤, 28초 이내(3회). atime을 되돌린 직후의 선택이 0건이 된 2회는 설명하지 못했다 |
| `chown`과 `chmod` 뒤의 ETag와 갱신 시각(100,000바이트 파일 3개) | 3개 모두 ETag와 `LastModified`는 바뀌지 않았다. 같은 내용의 3개 파일은 3개의 서로 다른 ETag |
| 버저닝을 켠 버킷에서 같은 키를 `GLACIER`로 `CopyObject`하여 교체 | 이전 버전의 스토리지 클래스는 `STANDARD`인 채로, 새 버전이 `GLACIER` |
| `EnableArchiveVersioning=false`인 스택의 아카이브용 버킷 | `get-bucket-versioning`은 `Suspended`. `DeleteObject`가 `null` 삭제 마커를 붙였다 |

이 확인에서 발견한 결함과 고친 상태는 다음과 같습니다. 고친 버전의 코드는 단위 테스트(moto)로만 확인했으며 실기에는 배포하지 않았습니다.

| 발견한 결함 | 고친 상태 |
|---|---|
| `resume`이 `manifests/<runId>.json`을 덮어쓰고, 감사 도구가 최초 회에 `BREAK`를 냈다 | 회마다의 매니페스트(`manifests/<runId>/resume-<n>.json`)로 나눴다. 단위 테스트만 |
| 병렬 승인(수 밀리초 차이)에서 감사 도구가 연쇄의 올바른 기록에 `BREAK`를 냈다 | 연쇄의 순서로 따라가는 버전으로 했다. 단위 테스트만 |
| 감사 도구가 승인 후의 원장의 `size` 바꿔 쓰기를 보고하지 않았다 | 원장의 값을 비교하는 버전으로 했다. 단위 테스트만 |
| 되돌리기가 결과 파일을 쓰지 않았다 | 쓰는 버전으로 했다. 단위 테스트만 |
| 되돌리기의 `EXISTS`의 이유가 원장에 없었다 | 원장에 쓰는 버전으로 했다. 단위 테스트만 |
| `RestorePollMinutes`와 `RestoreMaxWaitHours`의 조합을 CloudFormation이 받아들였다 | 템플릿에 `Rules`를 더했다. `cfn-lint`와 SAM의 변환으로 확인했으며, CloudFormation에서의 평가는 미확인 |
| `ApprovalSigning`의 전환으로 서명 키가 새로 만들어지고, 전환 전의 승인이 모두 거부되었다. `MapConcurrency=1`에서는 거부가 각 파일의 차례가 될 때까지 발견되지 않았다 | 고치지 않았다. 전환의 조건을 이 README의 `ApprovalSigning`의 행, 서명 키의 보존, 배포 후에 바꾸지 않는 파라미터에 썼다 |
| 가져오기의 서명 실패, `EnableArchiveVersioning=false`의 `Suspended`, dry run의 atime 갱신 | 코드는 바꾸지 않았다. 이 README에 실제의 동작을 썼다 |

### 권한과 감사의 확인 결과

환경은 "가져온 파일에 대한 권한과 감사의 확인(2026-12-09 UTC)"과 같습니다. 표의 횟수는 성공했거나 기대한 대로의 결과였던 횟수 / 시도한 횟수입니다.

| 확인한 내용 | 워크그룹(로컬 사용자) | AD 가입(도메인 사용자) |
|---|---|---|
| 소유자와 ACL(Everyone만 상속하는 부모 아래) | `CopyObject` 3/3, `PutObject`(대조) 3/3 모두 소유자는 Access Point의 사용자, ACL은 상속된 Everyone 모든 권한 1행. 암묵적으로 만들어진 디렉터리의 소유자도 같다 | `CopyObject` 4/4, `PutObject`(대조) 4/4 모두 같다. 그룹은 `Domain Users`. ONTAP REST의 소유자 표시도 일치 |
| Access Point의 사용자를 포함하는 부모의 ACL(상속을 멈추고 명시) | 조건이 다른 2개의 부모에 `CopyObject`가 각 6/6 성공. 파일과 디렉터리에 부모의 ACE가 상속되었다(파일은 `ID`, 디렉터리는 `OICIID`) | GrpA를 포함하는 부모에 `CopyObject` 8/8(기존 디렉터리 4, 암묵적으로 만들어지는 디렉터리 4. 2계층 포함), `PutObject` 6/6이 성공. 부모의 3행이 상속되었고, ONTAP REST의 `apply_to`가 Windows 표시와 일치 |
| Access Point의 사용자를 포함하지 않는 부모의 ACL | `CopyObject` 6/6이 `AccessDenied`. 파일도 암묵적 디렉터리도 만들어지지 않는다 | `CopyObject` 3/3, `PutObject` 4/4(암묵적 디렉터리에 대한 1회 포함), 목록 1/1이 `AccessDenied` |
| SMB의 허가와 거부 | 허가된 사용자는 읽기 9/9, 추가 쓰기 9/9가 성공. 허가되지 않은 사용자는 읽기 9/9, 추가 쓰기 9/9, 부모의 목록 3/3이 거부. Everyone만 상속하는 파일 6개(대조)는 두 사람 모두 6/6 성공. 상태 머신으로 가져온 파일도 허가 7/7 성공, 비허가 7/7 거부 | 허가된 사용자는 읽기, 목록, 생성, 추가 쓰기가 3/3 성공. 허가되지 않은 사용자는 3/3 거부(목록은 거부 2회와 "예기치 않은 네트워크 오류" 1회). 어느 그룹도 아닌 관리자 사용자도 3/3 거부(소유자이므로 부모의 ACL 읽기만 3/3 성공). Everyone의 대조는 3명 모두 3/3 성공 |
| ONTAP 감사(S3 경로) | SACL이 있는 부모 아래에서 `CopyObject` 3회와 `PutObject` 3회가 4656(Create Object), `GetObject` 3회가 4663(Read Object). `Source=HTTP`, SID뿐이며 `SubjectUserName`은 `Not Present`. 쓰기 데이터의 4663은 나오지 않았다. SACL이 없는 부모 아래는 0건 | `CopyObject` 3회와 `PutObject` 3회가 4656, `GetObject` 1회가 4663. `Source=HTTP`, SID뿐이며 `Not Present`. `CopyObject`와 `PutObject`에서 항목도 `HandleID`의 형태도 같다. 복사 원본의 읽기는 나오지 않는다. SACL이 없는 부모 아래는 0건 |
| ONTAP 감사(SMB 경로) | 허가된 사용자가 6개 파일을 읽고, 4656(Open Object), 4663이 `Source=CIFS`로 기록되었으며 사용자 이름이 해석되었다 | 허가된 사용자 3회, 허가되지 않은 사용자 3회의 읽기와 쓰기 1회가 `Source=CIFS`로 기록되었고, 사용자 이름과 도메인 이름이 해석되었다. 로그온은 4624, Kerberos |
| CloudTrail의 데이터 이벤트 | `CopyObject` 36/36이 기록되었다(성공 30, `AccessDenied` 6). `userIdentity`, 놓는 위치의 키, `x-amz-copy-source`를 읽을 수 있었다. `CopyObject` 1회마다 `AWS Internal`의 `GetObject` 기록이 1건 붙었다. 로그의 전달은 이벤트 후 9~301초(중앙값 221초) | `CopyObject` 122/122가 기록되었다(성공 94, `AccessDenied` 3, `InvalidBucketState` 25). 같은 항목을 읽을 수 있고, `AWS Internal`의 `GetObject`가 122건 붙었다. 파일 시스템 쪽 사용자는 어느 이벤트에도 나오지 않는다. 전달은 10~457초(중앙값 154초). `resources`에 복사 원본의 키가 Access Point 아래 객체의 형태로 실린다(복사 원본은 다른 버킷이며, 이 ARN은 실재하지 않는다) |
| POSIX 메타데이터가 붙은 객체 | `CopyObject`의 COPY 3/3, REPLACE 3/3이 오류 없음. 소유자는 Access Point의 사용자, ACL은 Everyone 상속 1행, 갱신 시각은 복사한 시각. `HeadObject`는 넘긴 값을 반환했다. 대조인 UNIX의 Access Point(3/3)도 소유자 등은 반영되지 않았다 | `CopyObject`의 COPY 3/3, `PutObject` 3/3, REPLACE 1/1이 같은 결과. 메타데이터 없는 대조 3/3도 같은 소유자와 ACL. 메타데이터용 대체 데이터 스트림은 없다 |
| 가져오기 상태 머신의 통합 실행(1회) | 5개 파일이 `INGEST_VERIFIED`, `bytesCopied`는 60, 26초(승인 조작 포함. `RequireSeparateApprover=false`). 소유자는 Access Point의 사용자, ACL은 붙인 부모에서 상속. `reapply.sh`가 생성되었고 실행하지 않았다 | 측정하지 않았다 |
| 도메인 컨트롤러에 대한 도달 불능(1회) | 해당 없음 | 인바운드 규칙을 전부 삭제한 뒤 65초 후부터 `CopyObject`와 `PutObject`가 `InvalidBucketState`. 규칙을 되돌린 뒤 `CopyObject`와 `PutObject`의 마지막 실패는 1,076초 후, `ListObjectsV2`는 1,350초 후. 되돌린 뒤의 84회 중 `CopyObject` 21회, `PutObject` 23회, `ListObjectsV2` 21회가 실패. `HeadBucket`과 `ListObjectsV2`는 `CopyObject`와 `PutObject`가 실패하는 동안에도 성공하는 경우가 있었다 |

**측정의 오류가 1건 있었습니다.** 워크그룹의 첫 확인에서 허가되지 않은 사용자의 읽기가 6/6 성공했습니다. 같은 서버의 IP 주소에 다른 공유(감사 로그용)를 다른 사용자로 연결한 채여서, 그 연결을 이어받았거나(또는 연결이 실패했기) 때문이라고 생각합니다. 연결의 결과를 버리고 있었으므로 오류는 읽지 않았습니다. 모든 연결을 지우고 다시 측정하자 7/7 거부였습니다. 이후에는 연결의 성공 여부를 표시했습니다.

이 확인에서 기대와 달랐던 점은 다음 3건입니다. AD에 가입한 SVM에서 ONTAP 감사의 `SubjectUserName`이 S3 경로에서도 해석될 것으로 기대했으나 `Not Present`인 채였습니다(SID는 Windows에서 `<도메인>\<사용자명>`으로 변환할 수 있습니다). 디렉터리의 관리자 사용자는 Domain Admins의 멤버가 아니며, 부모의 ACL에 넣지 않았을 때 부모 아래의 목록이 실패했습니다. ONTAP 감사는 감사를 활성화한 볼륨을 삭제하기 전에 설정을 삭제하지 않으면, 볼륨과 SVM의 삭제가 멈췄습니다.

### LDAP, OIDC, UNIX의 감사, 복원 대기의 확인 결과

환경은 "LDAP의 UNIX 사용자, UNIX 볼륨의 감사, 복원 대기, OIDC의 확인(2026-12-09 UTC)"와 같습니다. 표의 횟수는 기대대로의 결과였던 횟수 / 시도한 횟수입니다. 시각은 UTC입니다.

LDAP의 UNIX 사용자로 Access Point를 만든 결과입니다. 생성 API는 모두 `CREATING`을 반환했습니다.

| 확인한 내용 | 결과 |
|---|---|
| `ldapuser1`. LDAP 설정 전 | `FAILED` 1/1(44초). `Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`. LDAP과 ns-switch를 설정한 상태 | `AVAILABLE` 3/3 |
| `ldapuser2`. 같은 설정 | `AVAILABLE` 1/1(24초) |
| 대조: ONTAP의 로컬 UNIX 사용자 `localuser1` | `AVAILABLE` 3/3(29~40초) |
| 대조: LDAP에도 로컬에도 없는 `nosuchuser` | `FAILED` 3/3(45초) |
| 숫자 UID `20001`을 이름으로 지정 | `FAILED` 3/3(45초) |
| 대조: `ldapuser5`에서 ns-switch의 `passwd`와 `group`에서 `ldap`를 뺀다 | `FAILED` 3/3(39초) |
| 같은 `ldapuser5`. `files,ldap`로 되돌린 70초 후 | `AVAILABLE` 3/3(23초) |

`LifecycleTransitionReason`의 `OntapError`는 `FAILED` 어느 것이든 비어 있고 `Message`만 들어 있었습니다.

가져오기와 쓰기의 소유자, 모드 640의 읽기입니다. 볼륨의 `t1/`(모드 777), 복사 원본은 같은 계정의 범용 버킷, NFSv3은 `ls -ln`입니다.

| 확인한 내용 | 결과 |
|---|---|
| 소유자(NFSv3). `ldapuser1`, `ldapuser2`, `localuser1`의 각 Access Point에서 `CopyObject` 3회와 `PutObject` 3회 | 각 6/6, 20001:20100, 20002:20200, 30001:30100. 모드는 모두 644. `ldapgrp`의 `memberUid`는 사용되지 않았다 |
| 소유자(NFSv4.1) | 3개의 Access Point 모두 65534:65534. ID 도메인의 대응은 설정하지 않았다 |
| 모드 640의 읽기(`setpriv`로 uid와 gid를 전환) | uid 20001, gid 20100은 NFSv3에서 3/3 읽혔다. uid 20002, gid 20200은 3/3 `Permission denied`. NFSv4.1도 각 1회 같았다. S3의 `GetObject`는 `ldapuser1`의 Access Point에서 3/3 성공, `ldapuser2`의 Access Point에서 3/3 `AccessDenied` |

LDAP 서버의 정지(`slapd`를 정지하고 포트 389가 닫힌 것을 확인)입니다. 프로브는 `CopyObject`, `PutObject`, `describe-s3-access-point-attachments`를 한 세트로 하여 일정한 간격으로 반복했습니다.

| 조건 | 결과 |
|---|---|
| 기본의 `ttl=P1D`. 15:26:04부터 15:31:12(5분 8초). 14회, 약 21초 간격. `ldapuser1`의 Access Point | 28/28 성공(0.30~0.67초). `AVAILABLE`인 채 |
| `ttl=PT1M`. 15:32:30부터 16:04:55(32분 25초). 48회(12초 간격 18회, 55초 간격 30회). `ldapuser3`의 Access Point | 96/96 성공(0.28~0.79초). `AVAILABLE`인 채. `MISCONFIGURED`는 나오지 않았다 |
| `ttl=PT1M`. 2026-12-10 04:39:29부터 10:39:36(6시간 0분 7초). 25회(15분마다). LDAP 사용자 `ldapuser1`의 Access Point 3개와 SVM 로컬 사용자의 Access Point 3개 | 150/150 성공(0.70~1.35초, 1회만 11.21초). 6개 모두 `AVAILABLE`인 채. `MISCONFIGURED`는 나오지 않았다. 정지 중의 생성은 `ldapuser1`이 3/3 `AVAILABLE`, 한 번도 해석하지 않은 `ldapuser9`가 3/3 `FAILED` |
| 정지 중의 Access Point 생성. 해석된 이름(`ldapuser1`을 정지의 약 3분 후와 13분 후, `ldapuser3`을 13분 후) | `AVAILABLE` 3/3(12~22초) |
| 정지 중의 생성. LDAP에도 존재하지 않는 `ldapuser9` | `FAILED` 1/1(43초) |
| LDAP의 `ldapuser3`의 `uidNumber`를 20003에서 29003으로 변경(16:05:47, LDAP은 가동 중) | 기존 Access Point의 `PutObject` 3회(5초 후, 약 1분 20초 후, 약 3분 50초 후)와, `ttl=PT1M`으로 약 4분 후에 만든 새 Access Point의 1회가 모두 변경 전의 uid 20003의 파일을 만들었다 |

UNIX 볼륨의 NFSv4 감사 ACE입니다. SVM의 `v40_features.acl_enabled`와 `v41_features.acl_enabled`를 `true`로 하고(다시 읽어서 확인, 1회), 부모 `t2/audited/`에 `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy`를 붙였습니다. `t2/plain/`은 감사 ACE가 없는 대조입니다. 조작은 S3의 `CopyObject`, `PutObject`, `GetObject`(root의 Access Point, 각 3회), NFSv3의 쓰기와 읽기, NFSv4.1의 쓰기와 읽기(root), `uid 20001`의 NFSv4.1의 쓰기(1회)입니다.

| 확인한 내용 | 결과 |
|---|---|
| S3의 9회(`audited`) | 9/9 성공. `AccessDenied`는 나오지 않았다. `4656 Create Object`가 6건, `4663 Read Object`가 3건, `Source=HTTP`, `SubjectUnix Uid=0 Gid=1` |
| NFS의 쓰기 | NFSv3은 `4656 Create Object`와 `4663 Write Object`(`Uid=0 Gid=0`). NFSv4.1은 `4656 Open Object`, `4663 Write Object`, `4658 Close Object`(`Uid=0`. `uid 20001`은 `Uid=20001 Gid=20100`) |
| NFS의 읽기(캐시를 버린 뒤) | NFSv3의 6회와 NFSv4.1의 3회에서 `4663 Read Object`가 9건. 캐시를 버리기 전에는 0건 |
| `plain`(감사 ACE 없음)의 모든 조작 | 0건 |

S3 Glacier Flexible Retrieval의 `Standard` 복원을 기다리는 가져오기입니다. 조건은 256 KiB 객체 5개(`GLACIER`, `tier=Standard`, `days=7`), UNIX 스타일 볼륨(root의 Access Point), `ApprovalSigning=true`(전환 없음), `RequireSeparateApprover=false`, `MapConcurrency=5`, `RestorePollMinutes=30`, `RestoreMaxWaitHours=72`입니다. 2개의 스택을 같은 시각에 기동했고, 실행의 시작은 15:22:18부터 15:22:19, 승인은 15:22:28입니다.

| 항목 | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| 복원의 요청 | 15:22:32~15:22:34(5건) | 15:22:33~15:22:34(5건) |
| 요청부터 복원의 완료(60초마다의 `head-object`) | 3시간 1분 32초~3시간 11분 | 3시간 3분 38초~3시간 8분 54초 |
| 실행이 완료를 알아차린 시각(30분 간격의 7번째 확인) | 18:52:40~18:52:41 | 18:52:40~18:52:41 |
| 결과 | 5/5가 `APPROVAL_EXPIRED`(`COMPLETED_WITH_ERRORS`). 복사 없음, `bytesCopied=0`. 원장은 `INGEST_APPROVED`인 채이며, 전체에 `notCopiedReason=APPROVAL_EXPIRED` | 5/5가 `INGEST_VERIFIED`(`COMPLETED`). `bytesCopied=1,310,720` |
| 실행의 전체 | 3시간 30분 26초 | 3시간 30분 28초 |

복원의 완료(18:24~18:33)부터 실행이 알아차릴 때까지는 최대 28분 34초였습니다. 서명의 불일치(`APPROVAL_SIGNATURE_INVALID`)는 나오지 않았습니다. 2026-12-08의 4개 파일의 복원은 3시간 2분~3시간 13분이며, 이번과 같은 범위입니다.

NTFS 스타일 볼륨으로의 1,000건입니다. 조건은 1 KiB 객체 1,000개(`t4src/`), `MapConcurrency=4`, WINDOWS의 Access Point(워크그룹의 로컬 사용자), 놓는 위치의 부모에 ONTAP REST로 명시의 ACE를 더한 상태입니다.

| 확인한 내용 | 결과 |
|---|---|
| 가져오기 1회 | 1,000/1,000이 `INGEST_VERIFIED`. 승인의 7초 후에 시작. 실행의 전체 10분 2초(가져오기의 Map은 9분 43초). `bytesCopied=1,024,000`. 불일치, 실패, 기존은 0 |
| 샘플 1개 | 소유자는 Access Point의 사용자. ACL은 부모의 3행(Administrators, Access Point의 사용자, Everyone)을 상속. 상속된 `Everyone`의 ACE는 REST로 제거할 수 없어 남았다 |

UNIX의 1,000건은 다른 파일 시스템에서 10분 7초(2026-12-08, `MapConcurrency=4`)였습니다. 둘 다 1회의 측정이므로, 차이 5초는 속도의 차이로 읽지 않습니다.

OIDC의 ID와 S3 Access Grants입니다. IdP는 Cognito의 사용자 풀(사용자 `oidc-allowed`와 `oidc-denied`, 그룹 `ingest-writers`는 `oidc-allowed`뿐, ID 토큰의 유효 기간 60분), Access Point의 사용자는 ONTAP의 로컬 UNIX 사용자입니다.

| 확인한 내용 | 결과 |
|---|---|
| `oidc-allowed`의 토큰으로 OIDC용 역할을 맡아 `CopyObject` | 맡기 3/3, `CopyObject` 3/3 |
| `oidc-denied`의 토큰으로 같은 역할을 맡기 | 3/3이 `AccessDenied`(맡을 수 없었다) |
| 대조: `oidc-allowed`의 토큰으로, 신뢰의 `sub`가 다른 역할을 맡기 | 1/1이 `AccessDenied`(맡을 수 없었다) |
| 대조: Identity Center의 역할로 `CopyObject` | 6/6 성공(Access Point의 정책을 붙이기 전에 3, 붙인 뒤에 3) |
| Access Point의 정책. 허용한 역할 | 3/3 성공 |
| 같은 정책. 허용되지 않은 역할(맡기는 성공) | 3/3 `AccessDenied`. 파일은 만들어지지 않았다 |
| 같은 정책. 예외로 한 Identity Center의 관리용 역할 | 3/3 성공 |
| CloudTrail | 관리 이벤트의 `AssumeRoleWithWebIdentity`(성공) 11건. 실패한 4회는 사용한 trail에도 `lookup-events`에도 0건. 데이터 이벤트의 `CopyObject`는 15건(OIDC 6, Identity Center 6, `AccessDenied` 3)이며, 각 1건의 `GetObject`(`AWS Internal`)가 붙었다 |
| 파일 측 | OIDC의 6건과 Identity Center의 6건의 12개 파일이 모두 uid 30001, gid 30100, 모드 644. ONTAP의 감사는 12건의 `4656 Create Object`, `Source=HTTP`, `uid=30001 gid=30100` |
| S3 Access Grants. 범용 버킷의 접두사에 대한 grant(대조) | 생성 1/1. `GetDataAccess`가 `s3://<버킷>/t5/*`를 반환했다(`s3:GetDataAccess`를 역할에 더한 뒤. 더하기 전에는 `AccessDenied`) |
| S3 Access Grants. FSx for ONTAP의 Access Point를 대상으로 한 grant | 별칭을 버킷으로 지정: 만들 수 없었다 1/1(`InvalidAccessGrant`, 요청한 S3 버킷을 찾을 수 없다는 취지의 메시지). Access Point의 ARN 형태: 만들 수 없었다 1/1(`The specified Access Grant is invalid`). `GetDataAccess`의 대상으로 별칭을 넘기면 `AccessDenied`(grant가 없다) |
| 위치의 등록 | 신뢰 정책에 `aws:SourceArn`이 없을 때 `InvalidIamRole`(1회). 조건을 더해 성공. 뒷정리에서 grant, 위치, 인스턴스, 역할을 삭제했다 |

이 확인에서 기대와 달랐던 점은 다음과 같습니다.

- LDAP 서버를 멈춰도, Access Point의 데이터 조작은 32분간 한 번도 실패하지 않았습니다. `ttl=PT1M`으로 바꿔도 같았습니다. 6시간의 정지(1회)에서도 기존 Access Point에 대한 `CopyObject` 150/150이 성공했습니다. LDAP의 `uidNumber`를 바꿔도 반영되지 않았던 것과 합쳐서, 해석된 값이 ONTAP의 어딘가에 남아 있다고 읽을 수 있습니다(기구는 확인하지 않았습니다).
- 사용자의 해석 실패는 API의 오류가 아니라, 약 40초 후의 `FAILED`였습니다.
- NFSv4.1에서는 ID 도메인의 대응을 설정하지 않은 환경에서, LDAP의 사용자도 로컬의 사용자도 65534로 표시되었습니다.
- 숫자 UID를 `UnixUser`의 이름에 넘기면 `FAILED`였습니다.
- S3 경로의 생성 감사는 `Create Object`뿐이며, NFS의 생성에 붙는 `Write Object`는 붙지 않았습니다.
- OIDC 역할의 신뢰 정책에 그룹의 조건 키를 쓸 수 없었습니다.
- 실패한 `AssumeRoleWithWebIdentity`가 사용한 trail에 나오지 않았습니다.
- OIDC의 ID의 데이터 이벤트의 `userIdentity.type`은 `AssumedRole`이며, `WebIdentityUser`는 관리 이벤트뿐이었습니다.

### 추가 확인 결과

환경은 2026-12-09부터 2026-12-10(UTC), ap-northeast-1, ONTAP 9.19.1P4D3, 1세대 `SINGLE_AZ_1`(1,024 GiB, 128 MBps)입니다. 횟수는 같은 절차를 새 이름(사용자, Access Point, 실행 ID)으로 한 횟수입니다. 시각은 UTC입니다.

S3 Glacier의 복원을 기다리는 가져오기입니다. 256 KiB의 오브젝트 5개, UNIX 스타일 볼륨, `RestorePollMinutes=30`, `RestoreMaxWaitHours=72`입니다.

| 스토리지 클래스와 `tier` | `MapConcurrency` | `ApprovalValidityHours` | 실행 전체 | 요청에서 복원 완료까지 | 결과 |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive, `Standard` | 5 | 72 | 8시간 30분 35초 | 8시간 10분~8시간 25분 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive, `Bulk` | 5 | 72 | 36시간 31분 36초 | 36시간 1분~36시간 31분 | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval, `Standard` | 1 | 24 | 17시간 31분 14초 | 1건당 3시간 30분 이내 | 5/5 `INGEST_VERIFIED` |

- 관측: 위 표와 같습니다(각 1회). 직렬의 자식 실행은 한 건씩 차례로 움직였고(시작은 23:35:25, 03:05:38, 06:35:50, 10:06:04, 13:36:16), 한 건당 3시간 30분 12초 전후였습니다. `Bulk`의 5건은 병렬이며, 모두 30분마다의 확인 중 73번째에서 복원의 완료를 감지했습니다(72번째인 36시간 1분 후에는 아직 복원 중)
- 사양의 기술: S3 Glacier Flexible Retrieval의 `Standard`는 3~5시간, S3 Glacier Deep Archive의 `Standard`는 12시간 이내(Batch Operations 경유는 9~12시간), `Bulk`는 48시간 이내입니다([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), 확인 2026-12-09)
- 판단: 알 수 있는 것: 관측은 사양의 범위 안쪽이며, 추정식 (파일 수 ÷ `MapConcurrency`, 올림) × (복원 소요 + `RestorePollMinutes`)에 1건 3시간 30분을 넣으면 17시간 30분으로, 실측 17시간 31분 14초와 일치했습니다. 기본값 `ApprovalValidityHours=24`는 `Bulk`의 36시간 31분에 부족합니다. 알 수 없는 것: 각 파일의 복원이 몇 분에 끝났는지, `Bulk` 완료의 분 단위 시각(이유: 시간. 로컬 폴링 기록이 일부 빠졌고 다시 측정하지 않았다)
- 다음 수: `ApprovalValidityHours`는 추정보다 길게 합니다. S3 Glacier Deep Archive의 `Bulk`는 72를 사용할 수 있습니다. 직렬의 10개 파일이면 35시간이 되므로(계산이며 측정하지 않음) 24로는 부족합니다

SSE-KMS로 암호화한 가져오기 원본 버킷입니다. 256 KiB의 오브젝트 3개, 역할은 템플릿이 만드는 기본 권한입니다.

| 조건 | 횟수 | 결과 | 실패 단계 |
|---|---|---|---|
| 기본 역할(`kms:Decrypt` 없음) | 3 | `COMPLETED_WITH_ERRORS`, `FAILED` 3건, 복사 0 B | `HashSource`(`IngestFunctionRole`)의 `GetObject`가 `kms:Decrypt`로 `AccessDenied`(16~18초에 종료) |
| `IngestFunctionRole`에만 `kms:Decrypt`를 추가 | 1 | `COMPLETED_WITH_ERRORS`, `FAILED` 3건 | 한 단계 앞의 `IngestCopy`(Step Functions의 S3 `copyObject`, `IngestStateMachineRole`)에서 `S3.AccessDeniedException` |
| 양쪽 역할에 추가 | 3 | `COMPLETED`, 3건이 `INGEST_VERIFIED`, 786,432 B | 없음 |

- 사양의 기술: SSE-KMS 오브젝트를 다운로드하려면 키에 대한 `kms:Decrypt`가 필요합니다([Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html), 확인 2026-12-10). 템플릿의 설명에도 추가하지 않는다고 쓰여 있습니다
- 판단: 권한이 필요한 역할은 2개(해시와 검증을 읽는 함수, 복사를 호출하는 스테이트 머신)이며, 한쪽만 고치면 실패 단계가 다음으로 옮겨질 뿐입니다. Fargate(5 GiB 초과) 태스크의 역할에도 필요한지는 측정하지 않았습니다(이유: 범위 밖)
- 다음 수: 원본이 SSE-KMS이면 `IngestFunctionRole`과 `IngestStateMachineRole` 양쪽에 그 키에 대한 `kms:Decrypt`를 추가한 뒤에 승인합니다

가져오기의 10가지 케이스의 재측정입니다. `RequireSeparateApprover=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`, 각 3회입니다.

| 케이스 | 결과(각 3회) | 실행 소요 |
|---|---|---|
| 승인 없음(`requireApproval: false`), 64 B와 1 MiB | `COMPLETED`, 2건이 `INGEST_VERIFIED` | 8.4~9.0초 |
| 승인 있음(기본), 약 30초 뒤에 승인 | `COMPLETED`, 2건이 `INGEST_VERIFIED`. 승인 전의 파일은 0건 | 35.6, 42.1, 42.7초 |
| 승인의 거부 | `REJECTED_OR_TIMED_OUT`, 파일은 0건 | 4.9~5.2초 |
| 기동자와 같은 주체의 승인 | `APPROVAL_REFUSED` | 5.0~5.1초 |
| 승인의 시간 초과(1시간) | `REJECTED_OR_TIMED_OUT`(`States.Timeout`) | 3,602.2~3,603.5초 |
| S3 Glacier Flexible Retrieval, 256 KiB, `Expedited` | 1건이 `INGEST_VERIFIED` | 127.8~128.1초 |
| Access Point에 같은 키가 있음(64 B. 원본은 128 B) | 1건이 `EXISTS`. Access Point의 파일은 64 B 그대로 | 4.2~4.5초 |
| POSIX 메타데이터(소유자 1234, 그룹 5678, 모드 0100640, 갱신 시각 2020-01-02 03:04:05 UTC) | 복사 직후는 0:1, 모드 644. `reapply.sh` 뒤에는 1234:5678, 640, 갱신 시각 2020-01-02 03:04:05 UTC. SHA-256은 변하지 않음 | 11.5~13.8초 |
| 54,525,952,000 B(약 50.8 GiB) | `COMPLETED_WITH_ERRORS`, 1건이 `RESTORED_IN_BUCKET`. Access Point의 파일은 0건 | 4.2~5.5초 |
| 5,452,595,200 B(약 5.08 GiB), Fargate, 3개를 동시에 실행 | 1건이 `INGEST_VERIFIED`. NFS의 SHA-256은 3/3 원본과 일치 | 409.2~410.6초 |

- 관측: 10가지 케이스의 결과 구분은 2026-12-07부터 2026-12-08의 측정과 일치했습니다. Fargate 케이스는 1개만 돌린 257.8초에 대해 409~411초였습니다. POSIX 메타데이터 케이스에서는 복사 직후의 소유자가 0:1이었고, gid는 환경마다 다릅니다(2026-12-08의 측정에서는 2)
- 사양의 기술: Fargate의 기동과 전송 시간은 사양에 기술 없음(확인 2026-12-10, 찾은 페이지: 이 패턴의 README). AWS 문제 해결 페이지의 `show-creds` 예는 root의 GID가 `daemon`(gid 1)입니다
- 판단: Fargate는 3개의 동시 실행, FSx for ONTAP의 다른 개체, NAT 경유의 서브넷으로 조건이 다르므로 속도의 비교에는 사용하지 않습니다. 같은 구현에서 5.08 GiB가 410초 전후에 검증이 끝난다는 것만 말할 수 있습니다
- 다음 수: 시간을 쓸 때는 "3개 동시에서 410초 전후(2026-12-10, 128 MBps)"처럼 조건을 덧붙입니다. gid를 쓸 때는 `show-creds`의 출력을 덧붙입니다. `requestedBy`에 STS의 ARN(`assumed-role/...`)을 넘기면 입력이 `InvalidInput`으로 거부되었습니다(8회). IAM 역할의 ARN을 넘깁니다

</details>

## 디렉터리 구성과 테스트

```
archive-verify-delete/
├── template.yaml                # SAM. 버킷, 원장, Lambda 함수 10개, 상태 머신 3개(archive, restore, ingest), Fargate(선택), 경보 12개
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

도메인 로직(체크섬, 입력 검사, 원장, 되돌린 뒤의 대조)은 [`shared/archive_verify/`](../../../shared/archive_verify/)에 있으며 `shared/tests/`에서 테스트합니다. Access Point에 대한 읽기와 쓰기는 `shared/s3ap_helper.py`를 거칩니다.

### 로컬 테스트

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

삭제 판정이 깨지면 검출되는지를 확인하기 위해, ETag 비교를 제거한 스텁으로 `test_does_not_delete_when_etag_changed`와 `test_does_not_delete_when_size_differs_but_etag_equal`을 1회 실행하여, 2건 모두 `assert 'DELETED' == 'CHANGED'`로 실패함을 확인했습니다. 승인 기록의 검사와 50 GiB의 제외는 테스트를 먼저 쓰고 변경 전의 코드로 실행하여 `assert 'DELETED' != 'DELETED'`와 `KeyError: 'skippedTooLarge'`로 실패함을 확인한 뒤에 구현했습니다.

## 관련 문서

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i) (영어)
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m) (영어)
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo) (영어)
- [Architecture](docs/architecture.md) (JA)
- [S3 Access Points 호환성 메모](../../../docs/s3ap-compatibility-notes.md)
- [아카이브용 클래스로 옮기는 9가지 방식의 비교](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (JA)
- [파일을 S3 Glacier 계열로 옮기고 볼륨에서 제거하는 용도와 연계 대상(Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (JA)
- [가져온 파일의 소유자·ACL·감사(Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject) (EN)
- [Access Point 인가의 2개 층과 가져오기의 측정(Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) (EN)

---

<!-- playbook-reading:start -->
## 프로덕션 적용 전에 읽을 것

배포 후에 부딪히는 제약을 설계 판단으로 어떻게 옮기는지는 [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook)에 정리되어 있습니다. 같은 내용을 두 곳에 두면 갱신이 멈춘 쪽이 더 오래 남기 때문입니다.

- [데이터 활용](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — 액세스 포인트 경유의 제약 (모든 패턴 공통)
- [데이터 보호](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — 이 패턴에서 판단이 집중되는 곳
- [구축](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — 프로덕션 전에 확인 (모든 패턴 공통)
<!-- playbook-reading:end -->
