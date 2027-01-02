# UC25 : Énergie et services publics — Inspection d'images de drone / Détection d'anomalies SCADA — Architecture

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | Français | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Données métier<br/>Fichiers sur le volume FSx for ONTAP"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — tous les jours à 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Exécution dans le VPC<br/>• Détection et classification des fichiers<br/>• Génération du Manifest"]
        PROC["2⃣ Lambda(s) Processing<br/>• Appel des services IA/ML<br/>• Extraction et analyse des données<br/>• Rekognition, Athena, Bedrock"]
        RL["3⃣ Lambda Report<br/>• Génération du rapport<br/>• Envoi de CloudWatch EMF Metrics<br/>• Notification SNS"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        REPORTS["reports/{date}/summary.json<br/>Rapport des résultats d'analyse"]
        ERROUT["errors/{date}/{filename}.json<br/>Enregistrement d'erreur"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(notification d'alerte)"]
    end

    DATA --> ALIAS
    ALIAS --> DISC
    EB --> SFN
    DISC --> PROC
    PROC --> RL
    RL --> REPORTS
    RL --> ERROUT
    RL --> SNS
```

---

## Key Design Decisions

1. **Isolation des erreurs** — l'échec du traitement d'un fichier n'empêche pas le traitement des autres fichiers
2. **Exponential Backoff** — les nouvelles tentatives vers les services IA/ML sont gérées de façon centralisée dans shared/retry_handler.py
3. **Fondé sur le polling** — un S3 AP n'offre pas de notifications d'événements ; l'exécution est donc quotidienne via EventBridge Scheduler
4. **Prise en charge Cross-Region** — tous les services sont disponibles dans ap-northeast-1
5. **Idempotency** — conçu pour que le retraitement d'un même fichier ne crée pas d'enregistrements en double

---

## AWS Services Used

| Service | Rôle |
|---------|------|
| FSx for ONTAP | Stockage de fichiers |
| S3 Access Points | Accès sans serveur aux volumes ONTAP |
| EventBridge Scheduler | Déclencheur quotidien |
| Step Functions | Orchestration du workflow |
| Lambda | Calcul (Discovery, Defect Detector, SCADA Analyzer, Thermal Analyzer, Report) |
| Amazon Rekognition | Traitement IA/ML |
| Amazon Athena | Traitement IA/ML |
| Amazon Bedrock | Traitement IA/ML |
| SNS | Notification d'alerte |
| Secrets Manager | Gestion des identifiants de l'API REST ONTAP |
| CloudWatch + X-Ray | Observabilité |
