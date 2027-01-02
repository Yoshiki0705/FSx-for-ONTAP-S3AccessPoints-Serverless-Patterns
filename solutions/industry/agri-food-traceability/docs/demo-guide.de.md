# Landwirtschaft und Lebensmittel — Analyse von Luftbildern landwirtschaftlicher Flächen / Verwaltung von Rückverfolgbarkeitsdokumenten Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Diese Demo zeigt eine Pipeline, die Pflanzenanomalien in Drohnenbildern von Ackerflächen erkennt und Rückverfolgbarkeitsdokumente automatisch klassifiziert. Vegetationsanalyse mit Rekognition/Bedrock und Extraktion von Chargeninformationen mit Textract/Comprehend automatisieren das Lebensmittelsicherheitsmanagement.

**Kernbotschaft der Demo**: KI erkennt Pflanzenanomalien in Drohnenbildern automatisch und klassifiziert und strukturiert Rückverfolgbarkeitsdokumente automatisch nach Charge.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Position** | Leitung Qualitätssicherung eines Agrarbetriebs / Verantwortliche für die Rückverfolgbarkeit bei einem Lebensmittelhersteller |
| **Tägliche Arbeit** | Feldüberwachung, Verwaltung von Herkunftsnachweisen, Verwaltung von Rückverfolgbarkeitsdokumenten |
| **Herausforderung** | Manuelle Verwaltung vieler Feldbilder und Versanddokumente, frühzeitige Erkennung des Risikos gefälschter Herkunftsangaben |
| **Erwartetes Ergebnis** | Automatische Analyse von Luftbildern und Digitalisierung der Rückverfolgbarkeitsdokumente |

---

## Schritt-für-Schritt-Bereitstellung und -Prüfung

### Step 1: Voraussetzungen prüfen

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: Repository klonen und Verzeichnis wechseln

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3: Beispieldaten für den Test ablegen

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF (mit GPS-Metadaten)
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # Ernteprotokoll
  shipping/manifest-2026-001.pdf      # Versandmanifest
  inspection/cert-2026-001.pdf        # Prüfzertifikat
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
sam deploy \
  --stack-name fsxn-agri-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Workflow ausführen und Ergebnisse prüfen

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Prüfcheckliste

| Prüfpunkt | Erwartetes Ergebnis |
|------------|--------------|
| Bilderkennung | GeoTIFF-/JPEG-Dateien werden erkannt |
| Analyse von Pflanzenanomalien | Anomalien mit Konfidenz ≥ 0.70 werden klassifiziert |
| Standort nicht verifiziert | Bilder ohne GPS erhalten "location-unverified" |
| Extraktion der Rückverfolgbarkeit | Chargen-ID, Datum und Herkunft werden extrahiert |
| Dokumente mit niedriger Konfidenz | Dokumente unter 0.80 erhalten "review-required" |
| Berichterstellung | Abschluss innerhalb von 120 Sekunden |

---

## Aufräumen

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## Aufnahmeleitfaden

### Vorbereitung

```bash
# Lambda-Paket erstellen
cd solutions/industry/agri-food-traceability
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

---

## Zugehörige Dokumente

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.
