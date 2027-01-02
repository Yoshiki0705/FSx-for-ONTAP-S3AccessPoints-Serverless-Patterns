# Telekommunikationsnetz-Analyse — Anomalieerkennung in CDR und Netzwerk-Logs Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Diese Demo zeigt eine automatische Analyse-Pipeline für CDRs (Call Detail Records) und Logs von Netzwerkgeräten. Verkehrsstatistiken mit Athena und Anomalieerkennung mit Bedrock automatisieren die frühzeitige Erkennung von Netzwerkstörungen und Compliance-Berichte.

**Kernbotschaft der Demo**: KI analysiert CDRs und Netzwerk-Logs automatisch, erkennt Anomalien in Echtzeit und erzeugt den Tagesbericht automatisch.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Position** | Netzwerkbetriebsingenieur / NOC-Operator |
| **Tägliche Arbeit** | Netzwerküberwachung, Störungsbehebung, Verkehrsanalyse, Erstellung von Compliance-Berichten |
| **Herausforderung** | Anomalien in einer großen Menge von CDRs und Logs früh erkennen und die Berichte an die Aufsichtsbehörde automatisieren |
| **Erwartetes Ergebnis** | Kürzere MTTR (mittlere Wiederherstellungszeit) und weniger Aufwand für die Berichtserstellung |

### Persona: Herr/Frau Tanaka (Netzwerkbetriebsingenieur)

- Verarbeitet täglich Millionen von CDRs und große Mengen Syslog
- „Ich möchte, dass das System Anomalien automatisch erkennt und ich nur die wichtigen Warnungen prüfe“
- Möchte den monatlichen Netzwerkqualitätsbericht für die Aufsichtsbehörde automatisieren

---

## Demo Scenario: Anomalieerkennung und Berichtsautomatisierung für ein Telekommunikationsnetz

### Gesamtablauf des Workflows

```
CDR / Netzwerk-Logs  →  automatische Erkennung  →  statistische Analyse / Anomalieerkennung  →  Tagesbericht
 (FSx for ONTAP)              S3 AP        Athena / Bedrock        S3 + SNS-Warnung
```

---

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

```bash
# AWS-CLI-Version prüfen
aws --version   # v2.x erforderlich

# SAM-CLI-Version prüfen
sam --version   # 1.x oder höher

# Python-Version prüfen
python3 --version  # 3.9 oder höher

# AWS-Anmeldedaten prüfen
aws sts get-caller-identity
```

### Step 2: Repository klonen und Verzeichnis wechseln

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/telecom-network-analytics
```

### Step 3: Beispieldaten für den Test ablegen

Beispieldaten mit der folgenden Struktur auf dem FSx-for-ONTAP-Volume ablegen:

```
/cdr/
  2026/06/02/morning.csv       # CDR-Datei (CSV-Format)
  2026/06/02/afternoon.csv
  2026/06/02/evening.parquet   # CDR-Datei (Parquet-Format)
/syslog/
  2026/06/02/router01.log      # Syslog im Format RFC 5424
  2026/06/02/switch01.log
```

**CDR-Beispieldaten (CSV-Format)**:
```csv
caller_id,callee_id,duration_sec,timestamp,cell_tower_id
09012345678,09098765432,120,2026-06-02T09:15:30Z,TOWER-001
09087654321,09011112222,45,2026-06-02T09:16:00Z,TOWER-002
```

**Syslog-Beispieldaten (Format RFC 5424)**:
```
<34>1 2026-06-02T09:20:00Z router01 kernel - - link-down interface GigabitEthernet0/1
<165>1 2026-06-02T09:21:00Z switch01 system - - CPU utilization 85% exceeds threshold
```


**Beispiel für NFS-Mount und Dateiablage:**

```bash
# NFS-Mount von FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Beispieldaten ablegen
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM-Build und Bereitstellung

```bash
# SAM-Build
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

# Bereitstellen (samconfig.toml.example kopieren und bearbeiten)
cp samconfig.toml.example samconfig.toml
# parameter_overrides in samconfig.toml bearbeiten

# Oder direkt bereitstellen
sam deploy \
  --stack-name fsxn-telecom-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    CdrSuffixFilter=".csv,.asn1,.parquet" \
    AnomalyThresholdStdDev=3 \
    CapacityThresholdPercent=80 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Bereitstellung prüfen

```bash
# Stack-Status prüfen
aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Lambda-Funktionen auflisten
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'telecom')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: Workflow manuell ausführen

```bash
# ARN von Step Functions abrufen
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Workflow manuell ausführen
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: Ausführungsstatus überwachen

```bash
# Ausführungsstatus prüfen
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Ausführungsverlauf je Schritt prüfen
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: Ausgabe prüfen

```bash
# Namen des Ausgabe-Buckets abrufen
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Bericht mit dem heutigen Datum prüfen
TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/ --region ap-northeast-1

# CDR-Verkehrsstatistiken prüfen
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/cdr-stats.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Ergebnisse der Anomalieerkennung prüfen
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/anomalies.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: CloudWatch-Metriken prüfen

```bash
# Metriken zur Verarbeitungsstatistik prüfen
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=telecom-network-analytics \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## Prüfcheckliste

| Prüfpunkt | Prüfmethode | Erwartetes Ergebnis |
|------------|---------|--------------|
| Erkennung von CDR-Dateien | Step-Functions-Ausführungslog | Der Discovery-Schritt liefert die Anzahl der CDR-Dateien |
| Athena-Verkehrsstatistiken | S3-Ausgabe-Bucket prüfen | `cdr-stats.json` wurde erzeugt |
| Syslog-Parsing | Step-Functions-Ausführungslog | Der Log-Analyzer-Schritt wird abgeschlossen |
| Anomalieerkennung | `anomalies.json` prüfen | Datensätze mit Anomalie-Markierung sind enthalten (abhängig von den Testdaten) |
| Tagesbericht | S3-Bucket prüfen | `network-health.json` liegt unter `reports/daily/{today}/` |
| SNS-Warnung | Eingang der E-Mail prüfen | Eine Benachrichtigungs-E-Mail kommt nur bei schwerwiegenden Anomalien |

---

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Timeout der Discovery-Lambda | Zugriff aus dem VPC auf den S3 AP schlägt fehl | NetworkOrigin-Einstellung prüfen. Bei einem Internet-Origin-AP außerhalb des VPC ausführen oder über ein NAT Gateway gehen |
| CDR-Parsing-Fehler | Das Dateiformat ist unerwartet | Parameter `CdrSuffixFilter` prüfen. Fehlerdetails werden in `errors/cdr/` aufgezeichnet |
| Athena-Abfrage schlägt fehl | Workgroup-Einstellungen unvollständig | Einstellungen der Athena-Workgroup und des Abfrageergebnis-Buckets prüfen |
| Bedrock-Aufruf schlägt fehl | Modellzugriff nicht erlaubt | Modellzugriff in der Bedrock-Konsole aktivieren |
| `AccessDenied` beim S3 AP | Falsches ARN-Format in der IAM-Richtlinie | Prüfen, ob das Format `arn:aws:s3:{region}:{account}:accesspoint/{name}` verwendet wird |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Storyboard (5 Abschnitte / 3–5 Minuten)

### Section 1: Problem Statement（0:00–0:45）

**Kurzfassung des Sprechertexts**:
> Jeden Tag sammeln sich Millionen von CDRs und Netzwerk-Logs an. Die manuelle Analyse braucht lange, um Anomalien zu erkennen, und auch die Berichte an die Aufsichtsbehörde sind aufwendig.

**Key Visual**: Liste der CDR-Dateien, Ansammlung der Syslog-Dateien

### Section 2: Data Discovery（0:45–1:30）

**Kurzfassung des Sprechertexts**:
> EventBridge Scheduler startet den Workflow täglich um 00:00 UTC. Die Discovery-Lambda erkennt CDR- und Syslog-Dateien automatisch über den S3 AP.

**Key Visual**: Step-Functions-Graph, Ausführungslog des Discovery-Schritts

### Section 3: Traffic Analysis（1:30–2:30）

**Kurzfassung des Sprechertexts**:
> Der CDR Analyzer aggregiert Gesprächsstatistiken mit Athena. Er berechnet das Gesprächsvolumen nach Tageszeit, die durchschnittliche Gesprächsdauer und die Spitzenzahl gleichzeitiger Verbindungen.

**Key Visual**: Athena-Abfrageergebnisse, Diagramm der Verkehrsstatistiken

### Section 4: Anomaly Detection（2:30–3:45）

**Kurzfassung des Sprechertexts**:
> Bedrock vergleicht mit der 7-Tage-Baseline und erkennt Anomalien über 3σ. Auch Link-down- und Geräteausfall-Ereignisse werden automatisch aus dem Syslog erkannt.

**Key Visual**: JSON der Anomalieerkennung, Liste der Geräteausfall-Ereignisse

### Section 5: Daily Report（3:45–5:00）

**Kurzfassung des Sprechertexts**:
> Die Report-Lambda erzeugt den täglichen Netzwerk-Gesundheitsbericht automatisch. Er wird in S3 gespeichert, und bei schwerwiegenden Anomalien wird eine SNS-Warnung ausgelöst. Operatoren müssen nur prüfen und reagieren.

**Key Visual**: JSON des Netzwerk-Gesundheitsberichts, SNS-Benachrichtigungs-E-Mail

---

## Aufräumen

```bash
# Daten im Ausgabe-Bucket löschen
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Stack löschen
aws cloudformation delete-stack \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

# Auf den Abschluss der Löschung warten
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

echo "Aufräumen abgeschlossen"
```

---

## Technical Notes

| Komponente | Aufgabe |
|--------------|------|
| Step Functions | Workflow-Orchestrierung (paralleler Map State) |
| Lambda (Discovery) | Erkennung von CDR-/Syslog-Dateien im S3 AP |
| Lambda (CDR Analyzer) | CDR-Parsing + Athena-Verkehrsstatistiken |
| Lambda (Log Analyzer) | Syslog-RFC-5424-Parsing + Erkennung von Geräteausfällen |
| Lambda (Anomaly Detector) | 3σ-Anomalieerkennung mit Bedrock |
| Lambda (Report) | Tagesberichtserstellung + SNS-Warnung |

### Fallback

| Szenario | Reaktion |
|---------|------|
| Athena-Abfrage schlägt fehl | Fehler nach 3 Wiederholungen mit Exponential Backoff aufzeichnen |
| Bedrock-Inferenz schlägt fehl | Nach 3 Wiederholungen mit Exponential Backoff per SNS benachrichtigen |
| CDR-Parsing schlägt fehl | Fehler in `errors/cdr/` aufzeichnen und die übrigen Dateien weiterverarbeiten |

---

*Dieses Dokument ist ein Produktionsleitfaden für Demovideos zu technischen Präsentationen.*
## Geprüfte UI/UX-Screenshots

### Prüfstatus

- ⏳ **E2E-Prüfung**: noch nicht durchgeführt (Bereitstellung und Ausführung geplant)
- 📸 **UI/UX-Aufnahmen**: noch nicht durchgeführt (nach der Prüfung geplant)

### Empfohlene Aufnahmeliste

Die folgenden Bildschirme sollen bei der Prüfung aufgenommen werden:

- Bildschirm mit erfolgreicher Ausführung des Step-Functions-Workflows
- Verzeichnisstruktur des S3-Ausgabe-Buckets
- JSON-Vorschau des KI/ML-Verarbeitungsergebnisses
- SNS-Benachrichtigungs-E-Mail
- CloudWatch-Metrik-Dashboard

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc18-demo/step-functions-execution-succeeded.png)

## Aufnahmeleitfaden

### Vorbereitung

```bash
# Lambda-Paket erstellen
cd solutions/industry/telecom-network-analytics
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

# Bereitstellen
sam deploy --guided
```

### Aufnahmeablauf

1. **Beispieldaten ablegen**: Testdateien über den S3 AP hochladen
2. **Workflow ausführen**: Step Functions manuell ausführen
3. **Bildschirme aufnehmen**:
   - Ausführungsgraph von Step Functions (Status SUCCEEDED)
   - Gesamtansicht des S3-Ausgabe-Buckets
   - Vorschau des JSON-Ergebnisses der KI-Verarbeitung
   - SNS-Benachrichtigungs-E-Mail (Empfang bestätigen)
4. **Maskierung**: automatisch mit `python3 scripts/mask_uc_demos.py <stack-name>` maskieren

### Zu maskierende Elemente

- AWS-Konto-ID (12 Stellen)
- Ressourcen-IDs (vpc-xxx, subnet-xxx usw.)
- IP-Adressen
- E-Mail-Adressen
- Im Browser angezeigter Benutzername

> Details siehe [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md).

