# Transport et ferroviaire — Analyse d'images d'inspection des équipements / gestion des rapports de maintenance Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

## Executive Summary

Cette démo montre comment détecter automatiquement des indicateurs de dégradation à partir d'images d'inspection d'équipements ferroviaires, avec un mécanisme de détection à seuil bas et de marquage pour relecture humaine pour les infrastructures critiques pour la sécurité. Elle présente aussi le classement automatique des priorités de maintenance fondé sur la tendance de dégradation sur 12 mois.

**Message clé de la démo** : l'IA détecte la dégradation dans les images d'inspection et en classe la gravité. Pour les infrastructures critiques pour la sécurité, un seuil bas et une relecture humaine obligatoire minimisent le risque de détection manquée.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Responsable de la maintenance des voies d'une compagnie ferroviaire / responsable de la gestion des équipements d'un exploitant de transport |
| **Travail quotidien** | Inspection périodique des véhicules et des voies, gestion des rapports de maintenance, traitement des incidents |
| **Problème** | La vérification visuelle des images d'inspection prend du temps, et la consolidation des rapports de maintenance est manuelle |
| **Résultat attendu** | Détection automatique d'anomalies dans les images d'inspection et structuration des rapports de maintenance |

---

## Procédure pas à pas de déploiement et de vérification

### Step 1 : Vérifier les prérequis

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2 : Cloner le dépôt et changer de répertoire

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3 : Placer les données d'exemple pour le test

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # Voie courante (seuil standard 80 %)
    bridge-span-01.jpg           # Pont (seuil critique pour la sécurité 60 %)
    signal-unit-01.png           # Équipement de signalisation (seuil critique pour la sécurité 60 %)
    rail-joint-01.tiff           # Joint de rail (seuil critique pour la sécurité 60 %)
/maintenance-reports/
  2026/06/report-route-A.pdf     # Rapport de maintenance (PDF)
  2026/06/lifecycle-data.xlsx    # Données de cycle de vie (Excel)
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

### Step 5 : Exécuter le workflow et vérifier les résultats

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Liste de contrôle de vérification

| Élément vérifié | Résultat attendu |
|------------|--------------|
| Détection d'images | Les images sont détectées par ligne et par date |
| Détection au seuil standard | Les images de voie courante sont détectées au seuil de 80 % |
| Détection au seuil critique pour la sécurité | Les ponts, signaux et joints de rail sont détectés au seuil de 60 % |
| Marquage pour relecture humaine | Les détections < 90 % reçoivent `human_review_required: true` |
| Classification de gravité | Quatre niveaux : critical/major/minor/observation |
| Marquage basse résolution | Les images < 1024×768 reçoivent `requires-reinspection` |
| Extraction des rapports de maintenance | L'historique des réparations et les données de cycle de vie sont structurés |
| Classement des priorités | Classement trié par gravité × âge du composant |

---

## Dépannage

| Symptôme | Cause | Solution |
|------|------|--------|
| Délai dépassé de Discovery | Échec d'accès au S3 AP | Vérifier le paramètre NetworkOrigin |
| Aucun résultat Rekognition | Mauvaise qualité d'image | Vérifier la résolution et le contraste |
| Échec de Textract | Paramétrage Cross-Region incomplet | Vérifier les paramètres de connexion à us-east-1 |
| `AccessDenied` | Format d'ARN IAM erroné | Vérifier le format de l'ARN accesspoint |

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes, ainsi que le symptôme « l'exécution réussit mais le résultat est vide », classés par symptôme.

---

## Nettoyage

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## Guide de capture

### Préparation

```bash
# Créer le package Lambda
cd solutions/industry/transportation-maintenance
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

