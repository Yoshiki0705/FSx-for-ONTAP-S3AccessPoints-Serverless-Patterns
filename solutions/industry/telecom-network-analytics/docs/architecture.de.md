# UC18: Telekommunikation / Netzwerkanalyse — Anomalieerkennung in CDR und Netzwerk-Logs, Compliance-Bericht

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | [Français](architecture.fr.md) | Deutsch | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Telekommunikationsdaten<br/>.csv/.asn1/.parquet (CDR-Dateien)<br/>syslog / SNMP-Traps (Logs von Netzwerkgeräten)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — täglich um 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Discovery-Lambda<br/>• Läuft im VPC<br/>• Erkennung von CDR-/syslog-Dateien<br/>• Anwendung von Suffix-Filtern<br/>• Manifest-Erzeugung"]
        CA["2⃣ CDR-Analyzer-Lambda<br/>• CDRs über den S3 AP abrufen<br/>• Extraktion von Anruf-Metadaten<br/>(Anrufer-ID, Angerufenen-ID, Gesprächsdauer, Zeitstempel, Basisstations-ID)<br/>• Athena-Abfragen für Verkehrsstatistiken<br/>(Gesprächsvolumen nach Tageszeit, durchschnittliche Gesprächsdauer, Spitze gleichzeitiger Verbindungen)"]
        LA["3⃣ Log-Analyzer-Lambda<br/>• Syslog-RFC-5424-Parsing<br/>• Analyse von SNMP-Traps<br/>• Erkennung von Geräteausfällen<br/>(link-down, Hardwarefehler, Prozessabstürze)<br/>• Erkennung von Kapazitätsschwellen-Überschreitungen (Standard 80 %)"]
        AD["4⃣ Anomaly-Detector-Lambda<br/>• Bedrock InvokeModel<br/>• Vergleich mit einer gleitenden 7-Tage-Baseline<br/>• Markierung von Anomalien über 3σ<br/>• Anomaliebewertung"]
        RL["5⃣ Report-Lambda<br/>• Erzeugung der täglichen Zusammenfassung zur Netzwerkgesundheit<br/>• Erzeugung des Berichts zu Anomaliewarnungen<br/>• S3-Ausgabe (reports/daily/{YYYY-MM-DD}/)<br/>• SNS-Benachrichtigung<br/>• Senden von CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>CDR-Verkehrsstatistiken"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>Ergebnis der Analyse von Geräteausfällen"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>Ergebnis der Anomalieerkennung"]
        ERROUT["errors/cdr/{filename}.json<br/>Protokoll der CDR-Parsing-Fehler"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>(Warnung bei schwerer Anomalie und Geräteausfall)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> CA
    DISC --> LA
    CA --> AD
    LA --> AD
    AD --> RL
    CA --> CDROUT
    LA --> LOGOUT
    AD --> ANOMOUT
    RL --> ERROUT
    RL --> SNS
```

---

## Data Flow Detail

### Input
| Punkt | Beschreibung |
|------|------|
| **Quelle** | FSx-for-ONTAP-Volume |
| **Dateitypen** | .csv / .asn1 / .parquet (CDR), syslog-Text (Logs von Netzwerkgeräten) |
| **Zugriffsmethode** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Lesestrategie** | Suffix-Filter (bis zu 20 Muster, Standard: `.csv,.asn1,.parquet`) |

### Processing
| Schritt | Dienst | Verarbeitung |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Erkennung von CDR-/syslog-Dateien, Manifest-Erzeugung |
| CDR Analyzer | Lambda + Athena | CDR-Parsing, Extraktion von Anruf-Metadaten, Aggregation von Verkehrsstatistiken |
| Log Analyzer | Lambda | Syslog-RFC-5424-Parsing, SNMP-Analyse, Erkennung von Geräteausfällen |
| Anomaly Detector | Lambda + Bedrock | Vergleich mit der 7-Tage-Baseline, 3σ-Anomalieerkennung |
| Report | Lambda | Erzeugung des Tagesberichts, SNS-Warnung |

### Output
| Artefakt | Format | Beschreibung |
|--------------|---------|------|
| CDR-Verkehrsstatistiken | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | Gesprächsvolumen nach Tageszeit, durchschnittliche Gesprächsdauer, Spitze gleichzeitiger Verbindungen |
| Analyse von Geräteausfällen | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | Liste der Ausfallereignisse (Typ, Geräte-ID, Zeitstempel) |
| Ergebnis der Anomalieerkennung | `reports/daily/{YYYY-MM-DD}/anomalies.json` | Liste anomaler Metriken (Score, Schwellenwert, empfohlene Maßnahme) |
| Bericht zur Netzwerkgesundheit | `reports/daily/{YYYY-MM-DD}/network-health.json` | Tageszusammenfassung (Anzahl Erfolge, Anzahl Fehler, Schweregradverteilung) |
| CDR-Parsing-Fehler | `errors/cdr/{filename}.json` | Dateipfad, Fehlerkategorie, Fehlerdetails |
| SNS-Benachrichtigung | Email | Warnung bei schwerer Anomalie und Geräteausfall |

---

## Key Design Decisions

1. **Parallele Verarbeitung von CDR und syslog** — CDR-Analyse und Log-Analyse können unabhängig laufen. Sie werden mit einem Map State von Step Functions parallelisiert, um den Durchsatz zu erhöhen
2. **Großskalige CDR-Aggregation mit Athena** — aggregiert eine große Zahl von CDR-Datensätzen effizient mit serverlosem SQL, sodass eine In-Memory-Verarbeitung in Lambda entfällt
3. **Gleitende 7-Tage-Baseline** — statistische Anomalieerkennung, die Wochentagsmerkmale berücksichtigt. Unterscheidet kurzzeitige Spitzen von echten Anomalien
4. **Anomalie-Markierung mit 3σ-Schwelle** — erkennt nur statistisch signifikante Anomalien. Minimiert Fehlerkennungen und entlastet die Operatoren
5. **Fehlerisolierung** — CDR-Parsing-Fehler werden in `errors/cdr/` protokolliert und stoppen nicht den gesamten Batch
6. **Polling-basiert** — ein S3 AP bietet keine Ereignisbenachrichtigungen, daher läuft die Verarbeitung täglich über EventBridge Scheduler

---

## AWS Services Used

| Dienst | Rolle |
|---------|------|
| FSx for ONTAP | Speicher für CDRs und Netzwerk-Logs |
| S3 Access Points | Serverloser Zugriff auf ONTAP-Volumes |
| EventBridge Scheduler | Täglicher Auslöser (00:00 UTC) |
| Step Functions | Workflow-Orchestrierung (paralleler Map State) |
| Lambda | Compute (Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report) |
| Amazon Athena | SQL-Abfragen für CDR-Verkehrsstatistiken |
| Amazon Bedrock | Inferenz zur Anomalieerkennung (Claude / Nova) |
| SNS | Warnbenachrichtigung bei schwerer Anomalie und Geräteausfall |
| Secrets Manager | Verwaltung der Zugangsdaten für die ONTAP-REST-API |
| CloudWatch + X-Ray | Observability (EMF Metrics, Tracing) |
