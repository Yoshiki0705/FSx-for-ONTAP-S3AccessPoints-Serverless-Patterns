# Energie und Versorgung — Drohneninspektion / SCADA-Anomalieerkennung Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Diese Demo zeigt eine Pipeline, in der KI/ML-Dienste Dateien auf FSx for ONTAP über S3 Access Points automatisch analysieren.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Position** | Leitung Anlagenmanagement eines Energieversorgers / Verantwortliche für die Wartung des Verteilnetzes |
| **Tägliche Arbeit** | Drohneninspektion von Übertragungs- und Verteilanlagen, Überwachung von SCADA-Daten, Wartungsplanung |
| **Herausforderung** | Enormer Zeitaufwand für die visuelle Prüfung von Drohnenbildern, Priorisierung von SCADA-Alarmen |
| **Erwartetes Ergebnis** | Automatische Anomalieerkennung in Drohnenbildern und integrierte Analyse von SCADA-Logs |

---

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2: Repository klonen und Verzeichnis wechseln

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/utilities-asset-inspection
```

### Step 3: Beispieldaten für den Test ablegen

Legen Sie die Beispieldaten auf dem FSx-for-ONTAP-Volume ab.


**Beispiel für NFS-Mount und Dateiablage:**

```bash
# NFS-Mount von FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Beispieldaten ablegen
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: SAM-Build und Bereitstellung

```bash
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

cp samconfig.toml.example samconfig.toml
# samconfig.toml bearbeiten

sam deploy \
  --stack-name fsxn-utilities-inspection-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Workflow manuell ausführen

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1
```

### Step 6: Ausgabe prüfen

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1
```

---

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Discovery-Lambda-Timeout | S3-AP-Zugriff fehlgeschlagen | NetworkOrigin-Einstellung prüfen |
| `AccessDenied` | Falsches ARN-Format in der IAM-Richtlinie | Format `arn:aws:s3:{region}:{account}:accesspoint/{name}` prüfen |
| Fehler im KI/ML-Dienst | Regionseinstellung | Cross-Region-Einstellungen prüfen |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Aufräumen

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
```

---

*Dieses Dokument ist ein Produktionsleitfaden für Demovideos zu technischen Präsentationen.*
---

## Ausgabeziel: mit OutputDestination wählbar

Bei diesem Muster lässt sich mit dem Parameter `OutputDestination` wählen, wohin KI-Ergebnisse geschrieben werden.

| Modus | Beschreibung |
|--------|------|
| `STANDARD_S3` (Standard) | In einen neuen S3-Bucket schreiben |
| `FSXN_S3AP` | Über den S3 AP von FSx for ONTAP auf dasselbe Volume zurückschreiben (NFS/SMB-Benutzer können direkt darauf zugreifen) |

```bash
# Modus STANDARD_S3 (Standard)
sam deploy --parameter-overrides OutputDestination=STANDARD_S3 ...

# Modus FSXN_S3AP (no data movement)
sam deploy --parameter-overrides OutputDestination=FSXN_S3AP OutputS3APPrefix=ai-outputs/ ...
```

Details siehe [output-destination-patterns.md](../../../../docs/output-destination-patterns.md).

---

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc25-demo/step-functions-graph-view.png)

## Aufnahmeleitfaden

### Vorbereitung

```bash
# Lambda-Paket erstellen
cd solutions/industry/utilities-asset-inspection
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

