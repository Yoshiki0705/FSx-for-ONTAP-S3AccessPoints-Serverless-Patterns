# Énergie et services publics — Inspection par drone / Détection d'anomalies SCADA Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Cette démo présente un pipeline dans lequel des services d'IA/ML analysent automatiquement les fichiers de FSx for ONTAP via S3 Access Points.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Directeur de la gestion des équipements d'une compagnie d'électricité / responsable de la maintenance du réseau de distribution |
| **Travail quotidien** | Inspection par drone des équipements de transport et de distribution, surveillance des données SCADA, planification de la maintenance |
| **Problème** | Temps considérable passé à vérifier visuellement les images de drone, détermination de la priorité des alarmes SCADA |
| **Résultat attendu** | Détection automatique d'anomalies dans les images de drone et analyse intégrée des journaux SCADA |

---

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/utilities-asset-inspection
```

### Step 3 : Placer les données d'exemple pour le test

Placez les données d'exemple sur le volume FSx for ONTAP.


**Exemple de montage NFS et de placement des fichiers :**

```bash
# Montage NFS de FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Placer les données d'exemple
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4 : Build et déploiement SAM

```bash
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

cp samconfig.toml.example samconfig.toml
# Modifier samconfig.toml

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

### Step 5 : Exécuter le workflow manuellement

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1
```

### Step 6 : Vérifier les résultats en sortie

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1
```

---

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Délai dépassé de la Lambda Discovery | Échec d'accès au S3 AP | Vérifier le paramètre NetworkOrigin |
| `AccessDenied` | Format d'ARN erroné dans la politique IAM | Vérifier le format `arn:aws:s3:{region}:{account}:accesspoint/{name}` |
| Erreur du service IA/ML | Paramétrage de la région | Vérifier les paramètres Cross-Region |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Nettoyage

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
```

---

*Ce document est un guide de production de vidéos de démonstration pour des présentations techniques.*
---

## Destination de sortie : sélectionnable avec OutputDestination

Ce pattern permet de choisir la destination d'écriture des livrables d'IA avec le paramètre `OutputDestination`.

| Mode | Description |
|--------|------|
| `STANDARD_S3` (par défaut) | Écriture dans un nouveau compartiment S3 |
| `FSXN_S3AP` | Réécriture sur le même volume via le S3 AP de FSx for ONTAP (consultable directement par les utilisateurs NFS/SMB) |

```bash
# Mode STANDARD_S3 (par défaut)
sam deploy --parameter-overrides OutputDestination=STANDARD_S3 ...

# Mode FSXN_S3AP (no data movement)
sam deploy --parameter-overrides OutputDestination=FSXN_S3AP OutputS3APPrefix=ai-outputs/ ...
```

Voir [output-destination-patterns.md](../../../../docs/output-destination-patterns.md) pour les détails.

---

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc25-demo/step-functions-graph-view.png)

## Guide de capture

### Préparation

```bash
# Créer le package Lambda
cd solutions/industry/utilities-asset-inspection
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

