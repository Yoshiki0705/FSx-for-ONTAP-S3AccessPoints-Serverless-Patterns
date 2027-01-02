# Verkehr und Bahn — Analyse von Inspektionsbildern von Anlagen / Verwaltung von Wartungsberichten Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | Deutsch | [Español](demo-guide.es.md)

## Executive Summary

Diese Demo zeigt, wie aus Inspektionsbildern von Bahnanlagen automatisch Verschleißindikatoren erkannt werden, mit einer Erkennung mit niedrigem Schwellenwert und einer Markierung für die menschliche Prüfung bei sicherheitskritischer Infrastruktur. Außerdem wird die automatische Rangfolge der Wartungsprioritäten auf Basis des 12-Monats-Verschleißtrends vorgestellt.

**Kernbotschaft der Demo**: KI erkennt Verschleiß in Inspektionsbildern und klassifiziert den Schweregrad. Bei sicherheitskritischer Infrastruktur minimieren ein niedriger Schwellenwert und verpflichtende menschliche Prüfung das Risiko übersehener Befunde.

**Geschätzte Dauer**: 3–5 Minuten

---

## Target Audience & Persona

| Punkt | Details |
|------|------|
| **Position** | Leitung Gleisinstandhaltung einer Bahngesellschaft / Verantwortliche für das Anlagenmanagement eines Verkehrsunternehmens |
| **Tägliche Arbeit** | Regelmäßige Inspektion von Fahrzeugen und Gleisen, Verwaltung von Wartungsberichten, Störungsbehebung |
| **Herausforderung** | Die visuelle Prüfung von Inspektionsbildern dauert lange, die Zusammenführung der Wartungsberichte erfolgt manuell |
| **Erwartetes Ergebnis** | Automatische Anomalieerkennung in Inspektionsbildern und Strukturierung der Wartungsberichte |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3: Beispieldaten für den Test ablegen

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # Reguläres Gleis (Standardschwellenwert 80 %)
    bridge-span-01.jpg           # Brücke (sicherheitskritischer Schwellenwert 60 %)
    signal-unit-01.png           # Signaltechnik (sicherheitskritischer Schwellenwert 60 %)
    rail-joint-01.tiff           # Schienenstoß (sicherheitskritischer Schwellenwert 60 %)
/maintenance-reports/
  2026/06/report-route-A.pdf     # Wartungsbericht (PDF)
  2026/06/lifecycle-data.xlsx    # Lebenszyklusdaten (Excel)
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
  --stack-name fsxn-transport-demo \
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
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Prüfcheckliste

| Prüfpunkt | Erwartetes Ergebnis |
|------------|--------------|
| Bilderkennung | Bilder werden nach Strecke und Datum erkannt |
| Erkennung mit Standardschwellenwert | Bilder regulärer Gleise werden mit dem Schwellenwert von 80 % erkannt |
| Erkennung mit sicherheitskritischem Schwellenwert | Brücken, Signale und Schienenstöße werden mit dem Schwellenwert von 60 % erkannt |
| Markierung für menschliche Prüfung | Erkennungen unter 90 % erhalten `human_review_required: true` |
| Schweregradklassifizierung | Vier Stufen: critical/major/minor/observation |
| Markierung niedriger Auflösung | Bilder unter 1024×768 erhalten `requires-reinspection` |
| Extraktion von Wartungsberichten | Reparaturhistorie und Lebenszyklusdaten werden strukturiert |
| Prioritäten-Rangfolge | Rangfolge sortiert nach Schweregrad × Bauteilalter |

---

## Fehlerbehebung

| Symptom | Ursache | Lösung |
|------|------|--------|
| Discovery-Timeout | S3-AP-Zugriff fehlgeschlagen | NetworkOrigin-Einstellung prüfen |
| Kein Rekognition-Ergebnis | Schlechte Bildqualität | Auflösung und Kontrast prüfen |
| Textract schlägt fehl | Cross-Region-Einstellungen unvollständig | Verbindungseinstellungen zu us-east-1 prüfen |
| `AccessDenied` | Falsches IAM-ARN-Format | ARN-Format des Access Points prüfen |

> Bei Problemen mit Bereitstellung oder Ausführung siehe den gemeinsamen [Bereitstellungsleitfaden](../../../../docs/en/deployment-guide.md#troubleshooting).
> Er enthält neben den häufigen Bereitstellungsfehlern auch das Symptom „Ausführung erfolgreich, Ergebnis aber leer“, nach Symptomen geordnet.

---

## Aufräumen

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## Aufnahmeleitfaden

### Vorbereitung

```bash
# Lambda-Paket erstellen
cd solutions/industry/transportation-maintenance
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

