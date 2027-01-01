# FPolicy-Einrichtungsleitfaden

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | [English](fpolicy-setup-guide-en.md) | [한국어](fpolicy-setup-guide-ko.md) | [简体中文](fpolicy-setup-guide-zh-CN.md) | [繁體中文](fpolicy-setup-guide-zh-TW.md) | [Français](fpolicy-setup-guide-fr.md) | Deutsch | [Español](fpolicy-setup-guide-es.md)

**Phase 10 — ONTAP-FPolicy-Integration auf Ereignisbasis**

## Überblick

Dieser Leitfaden beschreibt die Einrichtungsschritte, mit denen sich über die FPolicy-Funktion von FSx for ONTAP
Dateioperations-Ereignisse an AWS-Dienste (SQS → EventBridge → Step Functions)
weiterleiten lassen.

## Voraussetzungen

### AWS-Seite
- Der Stack `shared/cfn/fpolicy-ingestion.yaml` ist bereitgestellt
- Der Stack `shared/cfn/fpolicy-routing.yaml` ist bereitgestellt
- Die URL der SQS Ingestion Queue liegt vor
- Die ARN der FPolicy-Engine-Lambda liegt vor

### ONTAP-Seite
- Das FSx-for-ONTAP-Dateisystem ist erstellt
- Die SVM (Storage Virtual Machine) ist eingerichtet
- Zugriff mit Administratorrechten ist möglich

## Architektur

```
ONTAP SVM (Dateioperationen)
  → FPolicy Engine (externer Server / Lambda)
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → EventBridge Rule je UC
            → Step Functions
```

## ONTAP-FPolicy-Einrichtungsschritte

### Step 1: Externe FPolicy-Engine registrieren

```bash
# Externe Engine per ONTAP CLI registrieren (empfohlenes Format ab ONTAP 9.11+)
# Note: Das Präfix `vserver` ist veraltet, bleibt aber abwärtskompatibel
# Function URL der FPolicy-Engine-Lambda oder ALB-Endpunkt angeben

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**Parameterbeschreibung:**
- `-vserver`: SVM-Name
- `-engine-name`: Bezeichner der Engine (frei wählbar)
- `-primary-servers`: Endpunkt-IP der FPolicy Engine
- `-port`: Listener-Port der FPolicy Engine
- `-extern-engine-type`: `asynchronous` (asynchroner Modus = nur Benachrichtigung, keine Blockierung)
- `-ssl-option`: SSL-Einstellung (in der Produktion wird `server-auth` empfohlen)

### Step 2: FPolicy-Ereignisse definieren

```bash
# Zu überwachende Dateioperationen definieren
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**Parameterbeschreibung:**
- `-event-name`: Name der Ereignisdefinition
- `-protocol`: überwachtes Protokoll (`cifs` = SMB, `nfsv3`, `nfsv4`)
- `-file-operations`: überwachte Operationen
- `-filters`: `first-write` = nur beim ersten Schreibzugriff benachrichtigen (weniger Duplikate)

### Step 3: FPolicy-Richtlinie erstellen

```bash
# FPolicy-Richtlinie erstellen
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**Parameterbeschreibung:**
- `-policy-name`: Richtlinienname
- `-events`: in Step 2 erstellte Ereignisdefinition
- `-engine`: in Step 1 erstellte externe Engine
- `-is-mandatory`: `false` = Dateioperationen auch bei fehlgeschlagener Engine-Verbindung zulassen

### Step 4: FPolicy-Richtlinie aktivieren

```bash
# Richtlinie aktivieren (Priorität 1 = höchste Priorität)
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5: Geltungsbereich festlegen (optional)

```bash
# Wenn nur bestimmte Volumes/Verzeichnisse überwacht werden sollen
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## Funktionsprüfung

### FPolicy-Verbindungsstatus prüfen

```bash
# Verbindungsstatus der FPolicy-Engine prüfen
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# Status der FPolicy-Richtlinie prüfen
fpolicy show \
  -vserver <svm_name>
```

### Testdatei erstellen

```bash
# Testdatei über SMB/NFS erstellen
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# Prüfen, ob die Nachricht in der SQS-Warteschlange angekommen ist
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### EventBridge-Ereignisse prüfen

```bash
# Logs der Bridge-Lambda in CloudWatch Logs prüfen
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## Fehlerbehebung

### Problem 1: FPolicy-Engine verbindet sich nicht

**Symptom**: Status `disconnected` bei `fpolicy show-engine`

**Ursachen und Abhilfe:**
1. Prüfen, ob die Security Group eingehenden Verkehr auf Port 9898 erlaubt
2. Prüfen, ob die Endpunkt-IP der FPolicy Engine stimmt
3. Prüfen, ob die FPolicy-Engine-Lambda bzw. der ECS-Task läuft

### Problem 2: Ereignisse erreichen SQS nicht

**Symptom**: Die SQS-Warteschlange bleibt nach Dateioperationen leer

**Ursachen und Abhilfe:**
1. Prüfen, ob die FPolicy-Richtlinie aktiviert ist (`fpolicy show`)
2. Prüfen, ob das Ziel-Volume im Geltungsbereich enthalten ist
3. Fehler in den CloudWatch Logs der FPolicy-Engine-Lambda prüfen
4. Prüfen, ob `-is-mandatory false` gesetzt ist (bei true blockiert eine fehlgeschlagene Verbindung die Dateioperationen)

### Problem 3: Schemavalidierung schlägt fehl

**Symptom**: Nachrichten sammeln sich in der DLQ

**Ursachen und Abhilfe:**
1. Feld `validation_errors` der DLQ-Nachrichten prüfen
2. Ereignis-Konvertierungslogik der FPolicy Engine prüfen
3. Übereinstimmung mit dem JSON Schema (`shared/schemas/fpolicy-event-schema.json`) prüfen

### Problem 4: EventBridge-Regel trifft nicht zu

**Symptom**: SQS → EventBridge gelingt, aber Step Functions startet nicht

**Ursachen und Abhilfe:**
1. Muster der EventBridge-Regel prüfen (Dateipfad-Präfix, Erweiterung)
2. In CloudTrail den Zustellstatus des EventBridge-Ereignisses prüfen
3. Prüfen, ob die Ausführungsrolle von Step Functions die Berechtigung `states:StartExecution` hat

## Sicherheitsüberlegungen

### Empfohlene Einstellungen für die Produktion

1. **SSL/TLS**: Verschlüsselte Kommunikation mit `-ssl-option server-auth` aktivieren
2. **Netzwerkisolation**: FPolicy Engine in einem Private Subnet platzieren
3. **IAM mit minimalen Rechten**: Der FPolicy-Engine-Lambda nur das Senden an SQS erlauben
4. **DLQ-Überwachung**: Alarm auf die Anzahl der DLQ-Nachrichten einrichten
5. **Log-Aufbewahrung**: Aufbewahrungsdauer der CloudWatch Logs festlegen (30 Tage empfohlen)

### Hinweise zum Lambda-Packaging (Erkenntnisse aus dem Deployment von Phase 10)

1. **jsonschema-Version**: `4.17.x` verwenden. `4.18+` hängt von `rpds-py` ab und führt in ARM64-Lambda-Umgebungen zu Kompatibilitätsproblemen mit nativen Binärdateien
2. **Ablage der Schemadatei**: `fpolicy-event-schema.json` im selben Verzeichnis wie `handler.py` ablegen
3. **Umgebungsvariable SCHEMA_PATH**: `fpolicy-event-schema.json` (relativer Pfad) in den Lambda-Umgebungsvariablen angeben
4. **Packaging-Skript**: Mit `scripts/package_fpolicy_lambdas.sh` einen reproduzierbaren Build ausführen
5. **Guard Hook**: `Resource: "*"` verstößt gegen Guard-Regeln. Das Format `arn:aws:cloudwatch:${Region}:${AccountId}:*` verwenden

### Einschränkungen von EventBridge Archive

Eine EventBridge-Archive-Ressource kann an der PropertyValidation von CloudFormation scheitern.
Wird ein Archive benötigt, es getrennt vom Hauptstack manuell anlegen oder per Stack-Update hinzufügen.

### Erkenntnisse zum Deployment des FPolicy Servers (ECS Fargate)

#### Problem mit der FPolicy-Verbindung über NLB (wichtig)

**Ergebnis der Überprüfung: Der Handshake von ONTAP FPolicy wurde über den TCP-Passthrough eines NLB nicht abgeschlossen.**

- Der NLB baut die TCP-Verbindung auf, aber der FPolicy-Handshake NEGO_REQ/RESP wird nicht abgeschlossen
- Als Ursache wird ein Zusammenspiel der Sitzungsverwaltung der external-engine von ONTAP FPolicy mit dem NLB/Fargate-Zielpfad vermutet (Erhalt der Quell-IP, Störung durch Health Checks, Semantik der Verbindungswiederverwendung usw.)
- Dies ist eine Beobachtung in dieser Prüfumgebung und keine Aussage über eine allgemeine Einschränkung des NLB
- Für die external-engine von ONTAP die **direkte Private IP des Fargate-Tasks** angeben
- Der NLB dient nur für Health Checks + Service Discovery

#### Betriebsvoraussetzungen für Fargate Direct IP

- Ausgelegt auf `DesiredCount=1` (die IP-Updater-Lambda registriert die IP eines einzelnen Tasks in ONTAP)
- Da ONTAP die TCP-Verbindung initiiert, muss in der Security Group **inbound TCP 9898** erlaubt sein
- Bei `is-mandatory: false` gehen Ereignisse verloren, solange der Server getrennt ist (Dateioperationen laufen weiter)
- Wenn kein Ereignis verloren gehen darf, ONTAP Persistent Store (9.14.1+) erwägen
- Die IP-Updater-Lambda erkennt ECS Task State Change und aktualisiert automatisch über die ONTAP-REST-API

#### Timeout-Einstellungen

- `conn.settimeout` des Servers auf **300 Sekunden oder mehr** setzen
- Der Standardwert von `keep_alive_interval` in ONTAP beträgt 2 Minuten (120 Sekunden)
- Ist der Timeout kleiner oder gleich keep_alive_interval, wird die Verbindung vor dem Empfang von KEEP_ALIVE getrennt

#### Anforderungen an VPC Endpoints

ECS Fargate (Private Subnet) benötigt zwingend die folgenden VPC Endpoints:

| Endpoint | Type | Zweck |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | Abruf von Container-Images |
| `com.amazonaws.<region>.ecr.api` | Interface | Abruf des ECR-Authentifizierungstokens |
| `com.amazonaws.<region>.s3` | Gateway | ECR-Image-Layer (über S3) |
| `com.amazonaws.<region>.logs` | Interface | Ausgabe nach CloudWatch Logs |
| `com.amazonaws.<region>.sts` | Interface | Authentifizierung der IAM-Rolle |
| `com.amazonaws.<region>.sqs` | Interface | Senden von SQS-Nachrichten (realtime-Modus) |

#### Security-Group-Einstellungen

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (über VPC Endpoints)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (gesamter VPC-CIDR)
```

#### NFSv3-Ereigniseinstellungen

FPolicy-Ereignisse müssen je Protokoll erstellt werden:

```bash
# Für CIFS (SMB)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# Für NFSv3 (als separates Ereignis erstellen)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# Beide Ereignisse an die Richtlinie binden
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## SMB-(CIFS-)Testablauf (Active Directory erforderlich)

### Voraussetzungen (Ergänzung für SMB)

- AWS Managed Microsoft AD (oder Self-Managed AD)
- Die FSx-for-ONTAP-SVM ist der AD-Domäne beigetreten (**die AD-Konfiguration muss beim Erstellen der SVM enthalten sein**)
- Eine CIFS-Freigabe ist erstellt

### Schritte zum Aufbau der SMB-Umgebung

```bash
# 1. AWS Managed Microsoft AD erstellen (20–30 Minuten)
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. FSx-for-ONTAP-SVM erstellen (mit AD-Beitritt)
# Wichtig: CIFS lässt sich einer bestehenden reinen NFS-SVM nicht nachträglich hinzufügen (Einschränkung von FSx for ONTAP)
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. Volume erstellen (NTFS-Sicherheitsstil)
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. CIFS-Freigabe erstellen (ONTAP-REST-API)
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. FPolicy-Konfiguration (CIFS-Ereignisse)
# Engine: dieselbe fpolicy_aws_engine verwenden
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy: dieselbe Konfiguration

# 6. SMB-Test
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. SQS prüfen
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### SMB-spezifische Hinweise

- **AD-Konfiguration beim Erstellen der SVM erforderlich**: In FSx for ONTAP lässt sich das CIFS-Protokoll einer bestehenden reinen NFS-SVM nicht nachträglich hinzufügen
- **OU-Angabe**: Bei AWS Managed AD `OU=Computers,OU=<domain>,DC=<domain>,DC=local` verwenden
- **SMB-Port 445**: wird nur geöffnet, wenn die SVM das CIFS-Protokoll enthält
- **Authentifizierung**: Anmeldung mit einem AD-Benutzer (`DOMAIN\username`). Mit `fsxadmin` ist keine SMB-Authentifizierung möglich

---

## Zugehörige Dokumente

- [README zur Ereignissteuerung (Schnellstart)](../event-driven/README.md)
- [Architekturentwurf der Ereignissteuerung](../event-driven/architecture-design.md)
- [FPolicy-Konfigurationsreferenz](../event-driven/fpolicy-configuration-reference.md)
- [Deployment-Architektur des FPolicy Servers](../event-driven/fpolicy-server-deployment-architecture.md)
- [Migrationsleitfaden](../event-driven/migration-guide.md)
- [ONTAP-FPolicy-Dokumentation](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## E2E-Prüfablauf (Zugriff innerhalb der VPC erforderlich)

Die folgenden Schritte müssen von einer EC2-Instanz innerhalb der VPC aus ausgeführt werden.

### Voraussetzungen

- SSH-Zugriff auf eine EC2-Instanz in der VPC ist möglich
- SSH-Zugriff auf den Verwaltungsendpunkt der FSx-for-ONTAP-SVM (<SVM_MGMT_IP>) ist möglich
- Das fsxadmin-Passwort ist bekannt

### Step 1: Private IP des NLB ermitteln

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2: ONTAP-FPolicy-Konfiguration (SVM-Verwaltungs-CLI)

```bash
# Von EC2 per SSH zur FSx-for-ONTAP-SVM verbinden
ssh fsxadmin@<SVM_MGMT_IP>

# Externe Engine erstellen
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# Ereignis definieren
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# Richtlinie erstellen
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# Geltungsbereich festlegen
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# Aktivieren
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# Verbindung prüfen
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3: Testdatei erstellen

```bash
# Mit NFSv4.1 mounten (empfohlen)
# Wichtig: vers=4 wird zu NFSv4.2 ausgehandelt, das FPolicy nicht unterstützt
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# Testdatei erstellen
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4: Logs des FPolicy Servers prüfen

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

Erwartete Logs:
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5: SQS-Nachrichten prüfen

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6: EventBridge-Ereignisse prüfen

Prüfen, ob Ereignisse auf dem benutzerdefinierten EventBridge-Bus `fsxn-fpolicy-events` eintreffen.
Zur Prüfung eine CloudWatch-Logs-Regel zu Testzwecken anlegen.
