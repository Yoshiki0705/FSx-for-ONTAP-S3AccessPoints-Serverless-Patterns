# Analyse de réseau télécom — Détection d'anomalies dans les CDR et les journaux réseau Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Cette démo présente un pipeline d'analyse automatique des CDR (enregistrements détaillés d'appels) et des journaux d'équipements réseau. Les statistiques de trafic avec Athena et la détection d'anomalies avec Bedrock automatisent la détection précoce des pannes réseau et les rapports de conformité.

**Message clé de la démo** : l'IA analyse automatiquement les CDR et les journaux réseau, détecte les anomalies en temps réel et génère automatiquement le rapport quotidien.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Ingénieur d'exploitation réseau / opérateur NOC |
| **Travail quotidien** | Supervision du réseau, traitement des pannes, analyse du trafic, rédaction des rapports de conformité |
| **Problème** | Détecter tôt les anomalies dans un grand volume de CDR et de journaux, et automatiser les rapports destinés au régulateur |
| **Résultat attendu** | Réduction du MTTR (temps moyen de rétablissement) et de l'effort de rédaction des rapports |

### Persona: M./Mme Tanaka (ingénieur d'exploitation réseau)

- Traite chaque jour des millions de CDR et de nombreux syslog
- « Je veux que le système détecte automatiquement les anomalies pour ne vérifier que les alertes importantes »
- Veut automatiser le rapport mensuel de qualité du réseau destiné au régulateur

---

## Demo Scenario: Détection d'anomalies et automatisation des rapports pour un réseau de télécommunications

### Vue d'ensemble du workflow

```
CDR / journaux réseau  →  détection automatique  →  analyse statistique / détection d'anomalies  →  rapport quotidien
 (FSx for ONTAP)              S3 AP        Athena / Bedrock        S3 + alerte SNS
```

---

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

```bash
# Vérifier la version de l'AWS CLI
aws --version   # v2.x obligatoire

# Vérifier la version de la SAM CLI
sam --version   # 1.x ou supérieure

# Vérifier la version de Python
python3 --version  # 3.9 ou supérieure

# Vérifier les identifiants AWS
aws sts get-caller-identity
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/telecom-network-analytics
```

### Step 3 : Placer les données d'exemple pour le test

Placer les données d'exemple sur le volume FSx for ONTAP selon la structure suivante :

```
/cdr/
  2026/06/02/morning.csv       # Fichier CDR (format CSV)
  2026/06/02/afternoon.csv
  2026/06/02/evening.parquet   # Fichier CDR (format Parquet)
/syslog/
  2026/06/02/router01.log      # Syslog au format RFC 5424
  2026/06/02/switch01.log
```

**Données d'exemple CDR (format CSV)** :
```csv
caller_id,callee_id,duration_sec,timestamp,cell_tower_id
09012345678,09098765432,120,2026-06-02T09:15:30Z,TOWER-001
09087654321,09011112222,45,2026-06-02T09:16:00Z,TOWER-002
```

**Données d'exemple Syslog (format RFC 5424)** :
```
<34>1 2026-06-02T09:20:00Z router01 kernel - - link-down interface GigabitEthernet0/1
<165>1 2026-06-02T09:21:00Z switch01 system - - CPU utilization 85% exceeds threshold
```


**Exemple de montage NFS et de placement des fichiers :**

```bash
# Montage NFS de FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Placer les données d'exemple
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4 : Build et déploiement SAM

```bash
# Build SAM
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

# Déployer (copier samconfig.toml.example et le modifier)
cp samconfig.toml.example samconfig.toml
# Modifier parameter_overrides dans samconfig.toml

# Ou déployer directement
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

### Step 5 : Vérifier le déploiement

```bash
# Vérifier l'état de la pile
aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Lister les fonctions Lambda
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'telecom')].FunctionName" \
  --region ap-northeast-1
```

### Step 6 : Exécuter le workflow manuellement

```bash
# Obtenir l'ARN de Step Functions
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Exécuter le workflow manuellement
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7 : Surveiller l'état d'exécution

```bash
# Vérifier l'état d'exécution
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Vérifier l'historique d'exécution par étape
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8 : Vérifier les résultats en sortie

```bash
# Obtenir le nom du compartiment de sortie
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Vérifier le rapport avec la date du jour
TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/ --region ap-northeast-1

# Vérifier les statistiques de trafic CDR
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/cdr-stats.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Vérifier les résultats de la détection d'anomalies
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/anomalies.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9 : Vérifier les métriques CloudWatch

```bash
# Vérifier les métriques de statistiques de traitement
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

## Liste de contrôle de vérification

| Élément vérifié | Méthode de vérification | Résultat attendu |
|------------|---------|--------------|
| Détection des fichiers CDR | Journal d'exécution de Step Functions | L'étape Discovery renvoie le nombre de fichiers CDR |
| Statistiques de trafic Athena | Vérifier le compartiment S3 de sortie | `cdr-stats.json` est généré |
| Analyse des syslog | Journal d'exécution de Step Functions | L'étape Log Analyzer se termine |
| Détection d'anomalies | Vérifier `anomalies.json` | Des enregistrements marqués comme anomalies sont inclus (selon les données de test) |
| Rapport quotidien | Vérifier le compartiment S3 | `network-health.json` existe sous `reports/daily/{today}/` |
| Alerte SNS | Vérifier la réception de l'e-mail | Un e-mail de notification n'arrive qu'en cas d'anomalie grave |

---

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Délai dépassé de la Lambda Discovery | L'accès depuis le VPC vers le S3 AP échoue | Vérifier le paramètre NetworkOrigin. Pour un AP Internet Origin, exécuter hors du VPC ou passer par une NAT Gateway |
| Erreur d'analyse des CDR | Le format de fichier n'est pas celui attendu | Vérifier le paramètre `CdrSuffixFilter`. Le détail de l'erreur est enregistré dans `errors/cdr/` |
| Échec de la requête Athena | Paramétrage du groupe de travail incomplet | Vérifier les paramètres du groupe de travail Athena et du compartiment des résultats de requête |
| Échec de l'appel à Bedrock | Accès au modèle non autorisé | Activer l'accès au modèle dans la console Bedrock |
| `AccessDenied` sur le S3 AP | Format d'ARN erroné dans la politique IAM | Vérifier que le format `arn:aws:s3:{region}:{account}:accesspoint/{name}` est utilisé |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Storyboard (5 sections / 3 à 5 minutes)

### Section 1: Problem Statement（0:00–0:45）

**Résumé de la narration** :
> Des millions de CDR et de journaux réseau s'accumulent chaque jour. L'analyse manuelle prend du temps pour détecter les anomalies, et la rédaction des rapports destinés au régulateur demande aussi du travail.

**Key Visual** : liste des fichiers CDR, état d'accumulation des fichiers syslog

### Section 2: Data Discovery（0:45–1:30）

**Résumé de la narration** :
> EventBridge Scheduler démarre le workflow chaque jour à 00:00 UTC. La Lambda Discovery détecte automatiquement les fichiers CDR et syslog via le S3 AP.

**Key Visual** : graphe Step Functions, journal d'exécution de l'étape Discovery

### Section 3: Traffic Analysis（1:30–2:30）

**Résumé de la narration** :
> Le CDR Analyzer agrège les statistiques d'appels avec Athena. Il calcule le volume d'appels par tranche horaire, la durée moyenne des appels et le pic de connexions simultanées.

**Key Visual** : résultats de requête Athena, graphique des statistiques de trafic

### Section 4: Anomaly Detection（2:30–3:45）

**Résumé de la narration** :
> Bedrock compare avec la référence sur 7 jours et détecte les anomalies supérieures à 3σ. Les événements link-down et de panne d'équipement sont aussi détectés automatiquement à partir des syslog.

**Key Visual** : JSON des résultats de détection d'anomalies, liste des événements de panne d'équipement

### Section 5: Daily Report（3:45–5:00）

**Résumé de la narration** :
> La Lambda Report génère automatiquement le rapport quotidien de santé du réseau. Il est enregistré dans S3, et une alerte SNS est émise en cas d'anomalie grave. Les opérateurs n'ont qu'à vérifier et agir.

**Key Visual** : JSON du rapport de santé du réseau, e-mail de notification SNS

---

## Nettoyage

```bash
# Supprimer les données du compartiment de sortie
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Supprimer la pile
aws cloudformation delete-stack \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

# Attendre la fin de la suppression
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

echo "Nettoyage terminé"
```

---

## Technical Notes

| Composant | Rôle |
|--------------|------|
| Step Functions | Orchestration du workflow (Map State parallèle) |
| Lambda (Discovery) | Détection des fichiers CDR/syslog depuis le S3 AP |
| Lambda (CDR Analyzer) | Analyse des CDR + statistiques de trafic Athena |
| Lambda (Log Analyzer) | Analyse Syslog RFC 5424 + détection de pannes d'équipement |
| Lambda (Anomaly Detector) | Détection d'anomalies à 3σ avec Bedrock |
| Lambda (Report) | Génération du rapport quotidien + alerte SNS |

### Repli

| Scénario | Réponse |
|---------|------|
| Échec de la requête Athena | Enregistrer l'erreur après 3 tentatives avec exponential backoff |
| Échec de l'inférence Bedrock | Notifier via SNS après 3 tentatives avec exponential backoff |
| Échec de l'analyse des CDR | Enregistrer l'erreur dans `errors/cdr/` et continuer le traitement des autres fichiers |

---

*Ce document est un guide de production de vidéos de démonstration pour des présentations techniques.*
## Captures d'écran UI/UX vérifiées

### Statut de vérification

- ⏳ **Vérification E2E** : non réalisée (déploiement et exécution prévus)
- 📸 **Captures UI/UX** : non réalisées (à prendre après la vérification)

### Liste de captures recommandée

Les écrans suivants seront capturés lors de la vérification :

- Écran de réussite de l'exécution du workflow Step Functions
- Structure des répertoires du compartiment S3 de sortie
- Aperçu JSON du résultat de traitement IA/ML
- E-mail de notification SNS
- Tableau de bord des métriques CloudWatch

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc18-demo/step-functions-execution-succeeded.png)

## Guide de capture

### Préparation

```bash
# Créer le package Lambda
cd solutions/industry/telecom-network-analytics
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

# Déployer
sam deploy --guided
```

### Procédure de capture

1. **Placer les données d'exemple** : téléverser des fichiers de test via le S3 AP
2. **Exécuter le workflow** : exécuter Step Functions manuellement
3. **Capturer les écrans** :
   - Graphe d'exécution de Step Functions (état SUCCEEDED)
   - Vue d'ensemble du compartiment S3 de sortie
   - Aperçu JSON du résultat du traitement IA
   - E-mail de notification SNS (confirmation de réception)
4. **Masquage** : masquer automatiquement avec `python3 scripts/mask_uc_demos.py <stack-name>`

### Éléments à masquer

- ID de compte AWS (12 chiffres)
- ID de ressources (vpc-xxx, subnet-xxx, etc.)
- Adresses IP
- Adresses e-mail
- Nom d'utilisateur affiché dans le navigateur

> Voir [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md) pour les détails.

