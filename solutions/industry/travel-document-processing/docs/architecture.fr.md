# UC20 : Voyage et hôtellerie — Traitement des documents de réservation / Analyse d'images d'inspection des installations — Architecture

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | Français | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Données de voyage et d'hôtellerie<br/>.pdf/.jpg/.png/.tiff (documents de réservation / images d'inspection des installations)<br/>Confirmations de réservation, avis d'annulation, correspondance avec les clients<br/>Photos d'inspection des installations (chambres, parties communes, extérieur)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — tous les jours à 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Exécution dans le VPC<br/>• Détection des documents de réservation / images d'inspection des installations<br/>• Application de filtres par motif de chemin<br/>• Génération du Manifest"]
        RE["2⃣ Lambda Reservation Extractor<br/>• Récupération des documents via le S3 AP<br/>• Textract AnalyzeDocument (Cross-Region us-east-1)<br/>• Détection de la langue → réglage de l'indice Textract<br/>• Extraction d'entités avec Comprehend<br/>(nom du client, dates, type de chambre, montant)"]
        FI["3⃣ Lambda Facility Inspector<br/>• Récupération des images via le S3 AP<br/>• Rekognition DetectLabels<br/>(détection de dommages, score de propreté 0–100)<br/>• Bedrock InvokeModel<br/>(génération de recommandations de maintenance)"]
        RL["4⃣ Lambda Report<br/>• Génération du rapport de tendance de l'état des installations<br/>• Génération du résumé du traitement des réservations<br/>• Sortie JSON + format lisible par un humain<br/>• Envoi de CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        RESOUT["reports/{date}/reservation-summary.json<br/>Résumé du traitement des réservations"]
        FACOUT["reports/{date}/facility-condition.json<br/>Résultat de l'analyse de l'état des installations"]
        TRDOUT["reports/{date}/facility-trend.json<br/>Rapport de tendance de l'état des installations"]
        ERROUT["errors/{date}/{filename}.json<br/>Enregistrement d'erreur d'extraction"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email<br/>(alerte de dommage grave aux installations)"]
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
| Élément | Description |
|------|------|
| **Source** | Volume FSx for ONTAP |
| **Types de fichiers** | PDF, images numérisées (documents de réservation), JPEG/PNG/TIFF (images d'inspection des installations) |
| **Méthode d'accès** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Stratégie de lecture** | Motif de chemin + filtre d'extension |

### Processing
| Étape | Service | Traitement |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Détection des documents de réservation et des images d'inspection, génération du Manifest |
| Reservation Extractor | Lambda + Textract (Cross-Region) + Comprehend | Extraction structurée des données de réservation (multilingue) |
| Facility Inspector | Lambda + Rekognition + Bedrock | Analyse de l'état des installations + recommandations de maintenance |
| Report | Lambda | Rapport de tendance + génération du résumé |

### Output
| Livrable | Format | Description |
|--------------|---------|------|
| Résumé du traitement des réservations | `reports/{date}/reservation-summary.json` | Nom du client, dates, type de chambre, montant |
| Analyse de l'état des installations | `reports/{date}/facility-condition.json` | Résultats de détection de dommages, score de propreté (0–100) |
| Tendance de l'état des installations | `reports/{date}/facility-trend.json` | Analyse des évolutions dans le temps, recommandations de maintenance |
| Erreurs d'extraction | `errors/{date}/{filename}.json` | Chemin du fichier, catégorie d'erreur, détails |

---

## Key Design Decisions

1. **Traitement parallèle des documents de réservation et des images d'installations** — le Reservation Extractor et le Facility Inspector s'exécutent indépendamment, parallélisés par un Map State
2. **Textract Cross-Region** — certaines fonctions de Textract sont limitées dans ap-northeast-1 ; us-east-1 est donc utilisé
3. **Détection automatique du multilinguisme** — Comprehend détecte la langue du document, et l'indice Textract ainsi que le modèle Comprehend adapté sont sélectionnés automatiquement
4. **Score de propreté** — Bedrock interprète les libellés Rekognition et les convertit en un score numérique de 0 à 100
5. **Isolation des erreurs** — l'échec d'extraction d'un document est enregistré individuellement et n'arrête pas tout le lot
6. **Fondé sur le polling** — un S3 AP n'offre pas de notifications d'événements ; l'exécution est donc quotidienne via EventBridge Scheduler

---

## AWS Services Used

| Service | Rôle |
|---------|------|
| FSx for ONTAP | Stockage des documents de réservation et des images d'inspection |
| S3 Access Points | Accès sans serveur aux volumes ONTAP |
| EventBridge Scheduler | Déclencheur quotidien |
| Step Functions | Orchestration du workflow |
| Lambda | Calcul (Discovery, Reservation Extractor, Facility Inspector, Report) |
| Amazon Textract | Analyse de documents et extraction de texte (Cross-Region us-east-1) |
| Amazon Comprehend | Extraction d'entités et détection de la langue |
| Amazon Rekognition | Analyse d'images de l'état des installations |
| Amazon Bedrock | Génération de recommandations de maintenance |
| SNS | Notification d'alerte de dommage grave |
| Secrets Manager | Gestion des identifiants de l'API REST ONTAP |
| CloudWatch + X-Ray | Observabilité |
