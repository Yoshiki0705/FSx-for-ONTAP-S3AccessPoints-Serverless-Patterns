# Reisen und Gastgewerbe — Verarbeitung von Buchungsdokumenten / Analyse von Inspektionsbildern von Einrichtungen Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Diese Demo zeigt eine automatische Analyse-Pipeline für Buchungsdokumente und Inspektionsbilder von Einrichtungen in Hotels und Ryokan. Die Extraktion von Buchungsdaten mit Textract/Comprehend und die Analyse des Einrichtungszustands mit Rekognition/Bedrock automatisieren die Betriebseffizienz und die Qualitätssicherung der Einrichtungen.

**Kernbotschaft der Demo**: KI analysiert Buchungsdokumente automatisch und extrahiert strukturierte Daten; aus Inspektionsbildern der Einrichtungen erzeugt sie automatisch Zustandsbewertungen und Wartungsempfehlungen.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Position** | Betriebsleitung einer Hotelkette / Verantwortliche für das Facility Management |
| **Tägliche Arbeit** | Buchungsverwaltung, Inspektion der Einrichtungen, Wartungsplanung, Qualitätsmanagement |
| **Herausforderung** | Manuelle Verarbeitung vieler Buchungsdokumente und quantitative Erfassung des Einrichtungszustands |
| **Erwartetes Ergebnis** | Kürzere Dokumentenbearbeitungszeit und sichtbare Qualität der Einrichtungen |

---

## Demo Scenario: Automatisierung der Buchungsdokumentenverarbeitung und der Analyse des Einrichtungszustands

### Gesamtablauf des Workflows

```
Buchungsdokumente / Bilder der Einrichtung  →  automatische Erkennung  →  Datenextraktion / Zustandsanalyse  →  Berichtserstellung
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3: Beispieldaten für den Test ablegen

Beispieldaten mit der folgenden Struktur auf dem FSx-for-ONTAP-Volume ablegen:

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # Buchungsbestätigung
  2026/06/cancellation-notice-002.pdf     # Stornierungsmitteilung
  2026/06/guest-correspondence-003.pdf    # Gästekorrespondenz
/inspections/
  2026/06/room-101-bathroom.jpg           # Inspektionsbild eines Gästezimmers
  2026/06/lobby-entrance.png              # Inspektionsbild eines Gemeinschaftsbereichs
  2026/06/exterior-wall-north.tiff        # Inspektionsbild der Fassade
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
# Voraussetzung: AWS SAM CLI ist erforderlich. sam build packt den Code und den gemeinsamen Layer automatisch.
sam build

cp samconfig.toml.example samconfig.toml
# samconfig.toml bearbeiten

sam deploy \
  --stack-name fsxn-travel-demo \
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
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6: Ausgabe prüfen

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# Zusammenfassung der Buchungsverarbeitung prüfen
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Bericht zum Einrichtungszustand prüfen
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## Prüfcheckliste

| Prüfpunkt | Prüfmethode | Erwartetes Ergebnis |
|------------|---------|--------------|
| Erkennung von Buchungsdokumenten | Step-Functions-Log | Discovery liefert die Anzahl der Dokumentdateien |
| Datenextraktion | reservation-summary.json | Gastname, Daten, Zimmertyp und Betrag sind enthalten |
| Mehrsprachigkeit | Mit einem englischen Dokument testen | Spracherkennung + Auswahl eines passenden Modells |
| Analyse des Einrichtungszustands | facility-condition.json | Ein Sauberkeits-Score (0–100) ist enthalten |
| Wartungsempfehlungen | facility-condition.json | Von Bedrock erzeugte Empfehlungen sind enthalten |
| Fehlerbehandlung | Verzeichnis errors/ | Fehleraufzeichnungen zu Dokumenten, bei denen die Extraktion fehlschlug |

---

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Timeout der Discovery-Lambda | S3-AP-Zugriff fehlgeschlagen | NetworkOrigin-Einstellung prüfen |
| Textract-Fehler | Cross-Region-Einstellungen unvollständig | Verbindungseinstellungen zu us-east-1 prüfen |
| Spracherkennung fehlgeschlagen | Schlechte Scanqualität | Ein hochauflösender Scan wird empfohlen |
| `AccessDenied` | Falsches ARN-Format in der IAM-Richtlinie | Format `arn:aws:s3:{region}:{account}:accesspoint/{name}` prüfen |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Aufräumen

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
```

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## Aufnahmeleitfaden

### Vorbereitung

```bash
# Lambda-Paket erstellen
cd solutions/industry/travel-document-processing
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

