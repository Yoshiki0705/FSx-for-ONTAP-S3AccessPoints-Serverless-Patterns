# UC20: Reisen und Gastgewerbe — Verarbeitung von Buchungsdokumenten / Analyse von Inspektionsbildern von Einrichtungen — Architektur

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | Deutsch | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Reise- und Gastgewerbedaten<br/>.pdf/.jpg/.png/.tiff (Buchungsdokumente / Inspektionsbilder von Einrichtungen)<br/>Buchungsbestätigungen, Stornierungsmitteilungen, Gästekorrespondenz<br/>Inspektionsfotos von Einrichtungen (Gästezimmer, Gemeinschaftsbereiche, Fassade)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — täglich um 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery-Lambda<br/>• Läuft im VPC<br/>• Erkennung von Buchungsdokumenten / Inspektionsbildern von Einrichtungen<br/>• Anwendung von Pfadmuster-Filtern<br/>• Manifest-Erzeugung"]
        RE["2⃣ Reservation-Extractor-Lambda<br/>• Dokumente über den S3 AP abrufen<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Spracherkennung → Textract-Hinweis setzen<br/>• Comprehend-Entitätsextraktion<br/>(Gastname, Daten, Zimmertyp, Betrag)"]
        FI["3⃣ Facility-Inspector-Lambda<br/>• Bilder über den S3 AP abrufen<br/>• Rekognition DetectLabels<br/>(Schadenserkennung, Sauberkeitsbewertung 0–100)<br/>• Bedrock InvokeModel<br/>(Erzeugung von Wartungsempfehlungen)"]
        RL["4⃣ Report-Lambda<br/>• Erzeugung des Trendberichts zum Einrichtungszustand<br/>• Erzeugung der Zusammenfassung der Buchungsverarbeitung<br/>• Ausgabe als JSON + menschenlesbares Format<br/>• Senden von CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>Zusammenfassung der Buchungsverarbeitung"]
        FACOUT["reports/{date}/facility-condition.json<br/>Ergebnis der Analyse des Einrichtungszustands"]
        TRDOUT["reports/{date}/facility-trend.json<br/>Trendbericht zum Einrichtungszustand"]
        ERROUT["errors/{date}/{filename}.json<br/>Protokoll der Extraktionsfehler"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(Warnung bei schwerem Schaden an Einrichtungen)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> RE
    DISC --> FI
    RE --> RL
    FI --> RL
    RL --> RESOUT
    RL --> FACOUT
    RL --> TRDOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Punkt | Beschreibung |
|------|------|
| **Quelle** | FSx-for-ONTAP-Volume |
| **Dateitypen** | PDF, gescannte Bilder (Buchungsdokumente), JPEG/PNG/TIFF (Inspektionsbilder von Einrichtungen) |
| **Zugriffsmethode** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Lesestrategie** | Pfadmuster + Erweiterungsfilter |

### Processing
| Schritt | Dienst | Verarbeitung |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Erkennung von Buchungsdokumenten und Inspektionsbildern, Manifest-Erzeugung |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | Strukturierte Extraktion von Buchungsdaten (mehrsprachig) |
| Facility Inspector | Lambda + Rekognition + Bedrock | Analyse des Einrichtungszustands + Wartungsempfehlungen |
| Report | Lambda | Trendbericht + Erzeugung der Zusammenfassung |

### Output
| Artefakt | Format | Beschreibung |
|--------------|---------|------|
| Zusammenfassung der Buchungsverarbeitung | `reports/{date}/reservation-summary.json` | Gastname, Daten, Zimmertyp, Betrag |
| Analyse des Einrichtungszustands | `reports/{date}/facility-condition.json` | Ergebnisse der Schadenserkennung, Sauberkeits-Score (0–100) |
| Trend des Einrichtungszustands | `reports/{date}/facility-trend.json` | Analyse der Veränderung im Zeitverlauf, Wartungsempfehlungen |
| Extraktionsfehler | `errors/{date}/{filename}.json` | Dateipfad, Fehlerkategorie, Details |

---

## Key Design Decisions

1. **Parallele Verarbeitung von Buchungsdokumenten und Bildern der Einrichtungen** — Reservation Extractor und Facility Inspector laufen unabhängig, parallelisiert mit einem Map State
2. **Cross-Region-Textract** — einige Textract-Funktionen sind in ap-northeast-1 eingeschränkt, daher wird us-east-1 verwendet
3. **Automatische Mehrsprachenerkennung** — Comprehend erkennt die Dokumentsprache, und der Textract-Hinweis sowie das passende Comprehend-Modell werden automatisch gewählt
4. **Sauberkeitsbewertung** — Bedrock interpretiert die Rekognition-Labels und wandelt sie in einen numerischen Score von 0 bis 100 um
5. **Fehlerisolierung** — ein Extraktionsfehler bei einem Dokument wird einzeln protokolliert und stoppt nicht den gesamten Batch
6. **Polling-basiert** — ein S3 AP bietet keine Ereignisbenachrichtigungen, daher läuft die Verarbeitung täglich über EventBridge Scheduler

---

## AWS Services Used

| Dienst | Rolle |
|---------|------|
| FSx for ONTAP | Speicher für Buchungsdokumente und Inspektionsbilder |
| S3 Access Points | Serverloser Zugriff auf ONTAP-Volumes |
| EventBridge Scheduler | Täglicher Auslöser |
| Step Functions | Workflow-Orchestrierung |
| Lambda | Compute (Discovery, Reservation Extractor, Facility Inspector, Report) |
| Amazon Textract | Dokumentanalyse und Textextraktion (Cross-Region us-east-1) |
| Amazon Comprehend | Entitätsextraktion und Spracherkennung |
| Amazon Rekognition | Bildanalyse des Einrichtungszustands |
| Amazon Bedrock | Erzeugung von Wartungsempfehlungen |
| SNS | Warnbenachrichtigung bei schwerem Schaden |
| Secrets Manager | Verwaltung der Zugangsdaten für die ONTAP-REST-API |
| CloudWatch + X-Ray | Observability |
