# UC18 : Télécoms / Analyse de réseau — Détection d'anomalies dans les CDR et les journaux réseau, rapports de conformité

🌐 **Language / 言語**: [日本語](architecture.md) | [English](architecture.en.md) | [한국어](architecture.ko.md) | [简体中文](architecture.zh-CN.md) | [繁體中文](architecture.zh-TW.md) | Français | [Deutsch](architecture.de.md) | [Español](architecture.es.md)

## End-to-End Architecture (Input → Output)

---

## Architecture Diagram

```mermaid
flowchart TB
    subgraph INPUT["📥 Input — FSx for ONTAP"]
        DATA["Données télécoms<br/>.csv/.asn1/.parquet (fichiers CDR)<br/>syslog / traps SNMP (journaux des équipements réseau)"]
    end

    subgraph S3AP["🔗 S3 Access Point"]
        ALIAS["S3 AP Alias<br/>ListObjectsV2 / GetObject"]
    end

    subgraph TRIGGER["⏰ Trigger"]
        EB["EventBridge Scheduler<br/>cron(0 0 * * ? *) — tous les jours à 00:00 UTC"]
    end

    subgraph SFN["⚙️ Step Functions Workflow"]
        DISC["1⃣ Lambda Discovery<br/>• Exécution dans le VPC<br/>• Détection des fichiers CDR/syslog<br/>• Application de filtres de suffixe<br/>• Génération du Manifest"]
        CA["2⃣ Lambda CDR Analyzer<br/>• Récupération des CDR via le S3 AP<br/>• Extraction des métadonnées d'appel<br/>(ID de l'appelant, ID de l'appelé, durée d'appel, horodatage, ID de la station de base)<br/>• Requêtes Athena de statistiques de trafic<br/>(volume d'appels par tranche horaire, durée moyenne des appels, pic de connexions simultanées)"]
        LA["3⃣ Lambda Log Analyzer<br/>• Analyse de Syslog RFC 5424<br/>• Analyse des traps SNMP<br/>• Détection des pannes d'équipement<br/>(link-down, erreurs matérielles, plantages de processus)<br/>• Détection des dépassements de seuil de capacité (80 % par défaut)"]
        AD["4⃣ Lambda Anomaly Detector<br/>• Bedrock InvokeModel<br/>• Comparaison avec une référence glissante de 7 jours<br/>• Marquage des anomalies au-delà de 3σ<br/>• Notation des anomalies"]
        RL["5⃣ Lambda Report<br/>• Génération du résumé quotidien de santé du réseau<br/>• Génération du rapport d'alertes d'anomalies<br/>• Sortie S3 (reports/daily/{YYYY-MM-DD}/)<br/>• Notification SNS<br/>• Envoi de CloudWatch EMF Metrics"]
    end

    subgraph OUTPUT["📤 Output — S3 Bucket"]
        CDROUT["reports/daily/{YYYY-MM-DD}/cdr-stats.json<br/>Statistiques de trafic CDR"]
        LOGOUT["reports/daily/{YYYY-MM-DD}/log-analysis.json<br/>Résultat de l'analyse des pannes d'équipement"]
        ANOMOUT["reports/daily/{YYYY-MM-DD}/anomalies.json<br/>Résultat de la détection d'anomalies"]
        ERROUT["errors/cdr/{filename}.json<br/>Enregistrement d'erreur d'analyse des CDR"]
    end

    subgraph NOTIFY["📧 Notification"]
        SNS["Amazon SNS<br/>Email / Slack<br/>(alerte d'anomalie grave et de panne d'équipement)"]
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
| Élément | Description |
|------|------|
| **Source** | Volume FSx for ONTAP |
| **Types de fichiers** | .csv / .asn1 / .parquet (CDR), texte syslog (journaux des équipements réseau) |
| **Méthode d'accès** | S3 Access Point (ListObjectsV2 + GetObject) |
| **Stratégie de lecture** | Filtre de suffixe (20 motifs maximum, par défaut : `.csv,.asn1,.parquet`) |

### Processing
| Étape | Service | Traitement |
|---------|---------|---------|
| Discovery | Lambda (VPC) | Détection des fichiers CDR/syslog, génération du Manifest |
| CDR Analyzer | Lambda + Athena | Analyse des CDR, extraction des métadonnées d'appel, agrégation des statistiques de trafic |
| Log Analyzer | Lambda | Analyse Syslog RFC 5424, analyse SNMP, détection des pannes d'équipement |
| Anomaly Detector | Lambda + Bedrock | Comparaison avec la référence de 7 jours, détection d'anomalies à 3σ |
| Report | Lambda | Génération du rapport quotidien, alerte SNS |

### Output
| Livrable | Format | Description |
|--------------|---------|------|
| Statistiques de trafic CDR | `reports/daily/{YYYY-MM-DD}/cdr-stats.json` | Volume d'appels par tranche horaire, durée moyenne des appels, pic de connexions simultanées |
| Analyse des pannes d'équipement | `reports/daily/{YYYY-MM-DD}/log-analysis.json` | Liste des événements de panne (type, ID de l'équipement, horodatage) |
| Résultat de la détection d'anomalies | `reports/daily/{YYYY-MM-DD}/anomalies.json` | Liste des métriques anormales (score, seuil, action recommandée) |
| Rapport de santé du réseau | `reports/daily/{YYYY-MM-DD}/network-health.json` | Résumé quotidien (nombre de succès, nombre d'erreurs, répartition par gravité) |
| Erreurs d'analyse des CDR | `errors/cdr/{filename}.json` | Chemin du fichier, catégorie d'erreur, détails de l'erreur |
| Notification SNS | Email | Alerte d'anomalie grave et de panne d'équipement |

---

## Key Design Decisions

1. **Traitement parallèle des CDR et des syslog** — l'analyse des CDR et l'analyse des journaux peuvent s'exécuter indépendamment. Elles sont parallélisées avec un Map State de Step Functions pour augmenter le débit
2. **Agrégation de CDR à grande échelle avec Athena** — agrège efficacement un grand nombre d'enregistrements CDR avec du SQL sans serveur, ce qui évite le traitement en mémoire dans Lambda
3. **Référence glissante de 7 jours** — détection statistique d'anomalies qui tient compte des caractéristiques du jour de la semaine. Distingue les pics de courte durée des vraies anomalies
4. **Marquage des anomalies avec un seuil de 3σ** — ne détecte que les anomalies statistiquement significatives. Minimise les fausses détections et allège la charge des opérateurs
5. **Isolation des erreurs** — les échecs d'analyse des CDR sont enregistrés dans `errors/cdr/` et n'arrêtent pas tout le lot
6. **Fondé sur le polling** — un S3 AP n'offre pas de notifications d'événements ; l'exécution est donc quotidienne via EventBridge Scheduler

---

## AWS Services Used

| Service | Rôle |
|---------|------|
| FSx for ONTAP | Stockage des CDR et des journaux réseau |
| S3 Access Points | Accès sans serveur aux volumes ONTAP |
| EventBridge Scheduler | Déclencheur quotidien (00:00 UTC) |
| Step Functions | Orchestration du workflow (Map State parallèle) |
| Lambda | Calcul (Discovery, CDR Analyzer, Log Analyzer, Anomaly Detector, Report) |
| Amazon Athena | Requêtes SQL de statistiques de trafic CDR |
| Amazon Bedrock | Inférence de détection d'anomalies (Claude / Nova) |
| SNS | Notification d'alerte d'anomalie grave et de panne d'équipement |
| Secrets Manager | Gestion des identifiants de l'API REST ONTAP |
| CloudWatch + X-Ray | Observabilité (EMF Metrics, traçage) |
