# Voyage et hôtellerie — Traitement des documents de réservation / analyse d'images d'inspection des installations Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Cette démo présente un pipeline d'analyse automatique des documents de réservation et des images d'inspection des installations d'hôtels et de ryokan. L'extraction des données de réservation avec Textract/Comprehend et l'analyse de l'état des installations avec Rekognition/Bedrock automatisent l'efficacité opérationnelle et le maintien de la qualité des installations.

**Message clé de la démo** : l'IA analyse automatiquement les documents de réservation pour en extraire des données structurées, et génère automatiquement un score d'état et des recommandations de maintenance à partir des images d'inspection des installations.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Responsable d'exploitation d'une chaîne hôtelière / responsable de la gestion des installations |
| **Travail quotidien** | Gestion des réservations, inspection des installations, planification de la maintenance, gestion de la qualité |
| **Problème** | Traitement manuel d'un grand nombre de documents de réservation et appréciation quantitative de l'état des installations |
| **Résultat attendu** | Réduction du temps de traitement des documents et visibilité de la qualité des installations |

---

## Demo Scenario: Automatisation du traitement des documents de réservation et de l'analyse de l'état des installations

### Vue d'ensemble du workflow

```
Documents de réservation / images d'installations  →  détection automatique  →  extraction de données / analyse d'état  →  génération de rapport
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3 : Placer les données d'exemple pour le test

Placer les données d'exemple sur le volume FSx for ONTAP selon la structure suivante :

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # Confirmation de réservation
  2026/06/cancellation-notice-002.pdf     # Avis d'annulation
  2026/06/guest-correspondence-003.pdf    # Correspondance avec les clients
/inspections/
  2026/06/room-101-bathroom.jpg           # Image d'inspection d'une chambre
  2026/06/lobby-entrance.png              # Image d'inspection des parties communes
  2026/06/exterior-wall-north.tiff        # Image d'inspection de l'extérieur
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
# Prérequis : AWS SAM CLI est nécessaire. sam build empaquette automatiquement le code et la couche partagée.
sam build

cp samconfig.toml.example samconfig.toml
# Modifier samconfig.toml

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

### Step 5 : Exécuter le workflow manuellement

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6 : Vérifier les résultats en sortie

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# Vérifier le résumé du traitement des réservations
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Vérifier le rapport d'état des installations
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## Liste de contrôle de vérification

| Élément vérifié | Méthode de vérification | Résultat attendu |
|------------|---------|--------------|
| Détection des documents de réservation | Journal Step Functions | Discovery renvoie le nombre de fichiers de documents |
| Extraction de données | reservation-summary.json | Le nom du client, les dates, le type de chambre et le montant sont inclus |
| Prise en charge multilingue | Tester avec un document en anglais | Détection de la langue + choix d'un modèle adapté |
| Analyse de l'état des installations | facility-condition.json | Un score de propreté (0–100) est inclus |
| Recommandations de maintenance | facility-condition.json | Les recommandations générées par Bedrock sont incluses |
| Gestion des erreurs | Répertoire errors/ | Enregistrements d'erreur des documents dont l'extraction a échoué |

---

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Délai dépassé de la Lambda Discovery | Échec d'accès au S3 AP | Vérifier le paramètre NetworkOrigin |
| Erreur Textract | Paramétrage Cross-Region incomplet | Vérifier les paramètres de connexion à us-east-1 |
| Échec de la détection de langue | Mauvaise qualité de numérisation | Une numérisation en haute résolution est recommandée |
| `AccessDenied` | Format d'ARN erroné dans la politique IAM | Vérifier le format `arn:aws:s3:{region}:{account}:accesspoint/{name}` |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Nettoyage

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
```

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## Guide de capture

### Préparation

```bash
# Créer le package Lambda
cd solutions/industry/travel-document-processing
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

