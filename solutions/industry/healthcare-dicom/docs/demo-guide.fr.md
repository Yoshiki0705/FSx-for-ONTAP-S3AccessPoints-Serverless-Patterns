# Flux de travail d'anonymisation DICOM — Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | Français | [Deutsch](demo-guide.de.md) | [Español](demo-guide.es.md)

> Note : Cette traduction est produite par Amazon Bedrock Claude. Les contributions pour améliorer la qualité de la traduction sont les bienvenues.

## Executive Summary

Cette démo illustre un workflow d'anonymisation d'images médicales (DICOM). Elle présente le processus de suppression automatique des informations personnelles des patients pour le partage de données de recherche et la vérification de la qualité de l'anonymisation.

**Message clé de la démo** : Supprimer automatiquement les informations d'identification des patients des fichiers DICOM et générer en toute sécurité des ensembles de données anonymisées utilisables pour la recherche.

**Durée estimée** : 3 à 5 minutes

---

## Target Audience & Persona

| Élément | Détails |
|------|------|
| **Poste** | Administrateur d'informations médicales / Gestionnaire de données de recherche clinique |
| **Tâches quotidiennes** | Gestion d'images médicales, fourniture de données de recherche, protection de la vie privée |
| **Défis** | L'anonymisation manuelle de grands volumes de fichiers DICOM prend du temps et comporte des risques d'erreur |
| **Résultats attendus** | Automatisation de l'anonymisation sécurisée et fiable avec piste d'audit |

### Persona : Takahashi-san (Gestionnaire de données de recherche clinique)

- Besoin d'anonymiser plus de 10 000 fichiers DICOM pour une recherche collaborative multi-sites
- Suppression fiable requise des noms de patients, ID, dates de naissance, etc.
- « Je veux garantir zéro fuite d'anonymisation tout en maintenant la qualité d'image »

---

## Demo Scenario : Anonymisation DICOM pour le partage de données de recherche

### Vue d'ensemble du workflow

```
Fichiers DICOM     Analyse tags      Traitement          Vérification
(avec infos     →  Extraction    →   Suppression     →   Confirmation
 patients)          métadonnées       infos perso.        anonymisation
                                      Hachage             Génération rapport
```

---

## Storyboard (5 sections / 3 à 5 minutes)

### Section 1 : Problem Statement (0:00–0:45)

**Résumé de la narration** :
> Il est nécessaire d'anonymiser 10 000 fichiers DICOM pour une recherche collaborative multi-sites. Le traitement manuel comporte des risques d'erreur et les fuites d'informations personnelles sont inacceptables.

**Visuel clé** : Liste de fichiers DICOM, mise en évidence des tags d'informations patients

### Section 2 : Workflow Trigger (0:45–1:30)

**Résumé de la narration** :
> Spécifier l'ensemble de données à anonymiser et déclencher le workflow d'anonymisation. Configurer les règles d'anonymisation (suppression, hachage, généralisation).

**Visuel clé** : Déclenchement du workflow, écran de configuration des règles d'anonymisation

### Section 3 : De-identification (1:30–2:30)

**Résumé de la narration** :
> Traitement automatique des tags d'informations personnelles de chaque fichier DICOM. Nom du patient → hachage, date de naissance → tranche d'âge, nom de l'établissement → code anonyme. Les données de pixels d'image sont conservées.

**Visuel clé** : Progression du traitement d'anonymisation, avant/après de la conversion des tags

### Section 4 : Quality Verification (2:30–3:45)

**Résumé de la narration** :
> Vérification automatique des fichiers après anonymisation. Scanner tous les tags pour détecter d'éventuelles informations personnelles résiduelles. Vérifier également l'intégrité des images.

**Visuel clé** : Résultats de vérification — taux de réussite de l'anonymisation, liste des tags à risque résiduel

### Section 5 : Audit Report (3:45–5:00)

**Résumé de la narration** :
> Génération automatique d'un rapport d'audit du traitement d'anonymisation. Enregistrement du nombre de traitements, du nombre de tags supprimés et des résultats de vérification. Utilisable comme document de soumission au comité d'éthique de la recherche.

**Visuel clé** : Rapport d'audit (résumé du traitement + piste de conformité)

---

## Screen Capture Plan

| # | Écran | Section |
|---|------|-----------|
| 1 | Liste de fichiers DICOM (avant anonymisation) | Section 1 |
| 2 | Déclenchement du workflow et configuration des règles | Section 2 |
| 3 | Progression du traitement d'anonymisation | Section 3 |
| 4 | Résultats de vérification de qualité | Section 4 |
| 5 | Rapport d'audit | Section 5 |

---

## Narration Outline

| Section | Durée | Message clé |
|-----------|------|--------------|
| Problem | 0:00–0:45 | « Les fuites d'anonymisation de grands volumes DICOM sont inacceptables » |
| Trigger | 0:45–1:30 | « Configurer les règles d'anonymisation et déclencher le workflow » |
| Processing | 1:30–2:30 | « Suppression automatique des tags d'infos personnelles, qualité d'image maintenue » |
| Verification | 2:30–3:45 | « Scanner tous les tags pour confirmer zéro fuite d'anonymisation » |
| Report | 3:45–5:00 | « Génération automatique de piste d'audit, soumission possible au comité d'éthique » |

---

## Sample Data Requirements

| # | Données | Usage |
|---|--------|------|
| 1 | Fichiers DICOM de test (20 fichiers) | Cible de traitement principale |
| 2 | DICOM avec structure de tags complexe (5 fichiers) | Cas limites |
| 3 | DICOM contenant des tags privés (3 fichiers) | Vérification à haut risque |

---

## Timeline

### Réalisable en 1 semaine

| Tâche | Temps requis |
|--------|---------|
| Préparation des données DICOM de test | 3 heures |
| Confirmation de l'exécution du pipeline | 2 heures |
| Capture d'écran | 2 heures |
| Rédaction du script de narration | 2 heures |
| Montage vidéo | 4 heures |

### Future Enhancements

- Détection et suppression automatiques du texte dans l'image (burn-in)
- Gestion du mapping d'anonymisation via intégration FHIR
- Anonymisation différentielle (traitement incrémental de données supplémentaires)

---

## Technical Notes

| Composant | Rôle |
|--------------|------|
| Step Functions | Orchestration du workflow |
| Lambda (Tag Parser) | Analyse des tags DICOM et détection d'informations personnelles |
| Lambda (De-identifier) | Traitement d'anonymisation des tags |
| Lambda (Verifier) | Vérification de la qualité de l'anonymisation |
| Lambda (Report Generator) | Génération de rapport d'audit |

### Fallback

| Scénario | Réponse |
|---------|------|
| Échec du parsing DICOM | Utiliser des données prétraitées |
| Erreur de vérification | Basculer vers un flux de confirmation manuelle |

---

*Ce document est un guide de production de vidéo de démonstration pour présentation technique.*

---

## À propos de la destination de sortie : FSx for ONTAP S3 Access Point (Pattern A)

UC5 healthcare-dicom est classé comme **Pattern A: Native S3AP Output**
(voir `docs/output-destination-patterns.md`).

**Conception** : Les métadonnées DICOM, les résultats d'anonymisation et les journaux de détection PII sont tous écrits
via FSx for ONTAP S3 Access Point dans le **même volume FSx for ONTAP** que les images médicales DICOM originales. Aucun bucket S3 standard n'est
créé (pattern "no data movement").

**Paramètres CloudFormation** :
- `S3AccessPointAlias` : S3 AP Alias pour la lecture des données d'entrée
- `S3AccessPointOutputAlias` : S3 AP Alias pour l'écriture de sortie (peut être identique à l'entrée)

**Exemple de déploiement** :
```bash
# 前提: AWS SAM CLI が必要です。sam build がコードと共有レイヤーを自動でパッケージングします。
sam build

sam deploy \
  --stack-name fsxn-healthcare-dicom-demo \
  --parameter-overrides \
    S3AccessPointAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    S3AccessPointOutputAlias=eda-demo-s3ap-XYZ-ext-s3alias \
    ... (autres paramètres requis)
```

**Vue depuis les utilisateurs SMB/NFS** :
```
/vol/dicom/
  ├── patient_001/study_A/image.dcm    # DICOM original
  └── metadata/patient_001/             # Résultats d'anonymisation AI (même volume)
      └── study_A_anonymized.json
```

Pour les contraintes liées aux spécifications AWS, consultez
[la section "Contraintes des spécifications AWS et solutions de contournement" du README du projet](../README.md#aws-仕様上の制約と回避策)
et [`docs/output-destination-patterns.md`](../../../../docs/output-destination-patterns.md).

---

## Captures d'écran UI/UX vérifiées

Même approche que les démos Phase 7 UC15/16/17 et UC6/11/14 : cibler **les écrans UI/UX que les utilisateurs finaux
voient réellement dans leur travail quotidien**. Les vues techniques (graphe Step Functions, événements de stack CloudFormation,
etc.) sont consolidées dans `docs/verification-results-*.md`.

### Statut de vérification pour ce cas d'usage

- ⚠️ **Vérification E2E** : Fonctionnalités partielles uniquement (vérification supplémentaire recommandée en production)
- 📸 **Capture UI/UX** : ✅ SFN Graph terminé (Phase 8 Theme D, commit c66084f)

### Captures lors de la vérification de redéploiement du 2026-05-10 (centré UI/UX)

#### Vue graphique Step Functions UC5 (SUCCEEDED)

![Vue graphique Step Functions UC5 (SUCCEEDED)](../../../../docs/screenshots/masked/uc5-demo/uc5-stepfunctions-graph.png)

La vue graphique Step Functions visualise par couleur l'état d'exécution de chaque état Lambda / Parallel / Map,
écran le plus important pour l'utilisateur final.

### Captures d'écran existantes (portions pertinentes des Phases 1-6)

![Vue graphique Step Functions UC5 (SUCCEEDED)](../../../../docs/screenshots/masked/uc5-demo/step-functions-graph-succeeded.png)

![Graphique Step Functions UC5 (vue zoomée — détails de chaque étape)](../../../../docs/screenshots/masked/uc5-demo/step-functions-graph-zoomed.png)

### Écrans UI/UX cibles lors de la revérification (liste de captures recommandées)

- Bucket de sortie S3 (dicom-metadata/, deid-reports/, diagnoses/)
- Résultats de détection d'entités Comprehend Medical (Cross-Region)
- JSON de métadonnées DICOM anonymisées

### Guide de capture

1. **Préparation** :
   - `bash scripts/verify_phase7_prerequisites.sh` pour vérifier les prérequis (VPC/S3 AP communs)
   - `UC=healthcare-dicom bash scripts/package_generic_uc.sh` pour packager Lambda
   - `bash scripts/deploy_generic_ucs.sh UC5` pour déployer

2. **Placement des données d'exemple** :
   - Télécharger des fichiers d'exemple via S3 AP Alias vers le préfixe `dicom/`
   - Démarrer Step Functions `fsxn-healthcare-dicom-demo-workflow` (entrée `{}`)

3. **Capture** (fermer CloudShell/terminal, masquer le nom d'utilisateur en haut à droite du navigateur) :
   - Vue d'ensemble du bucket de sortie S3 `fsxn-healthcare-dicom-demo-output-<account>`
   - Aperçu JSON de sortie AI/ML (référence au format `build/preview_*.html`)
   - Notification email SNS (le cas échéant)

4. **Traitement de masquage** :
   - `python3 scripts/mask_uc_demos.py healthcare-dicom-demo` pour masquage automatique
   - Masquage supplémentaire selon `docs/screenshots/MASK_GUIDE.md` (si nécessaire)

5. **Nettoyage** :
   - `bash scripts/cleanup_generic_ucs.sh UC5` pour supprimer
   - Libération ENI Lambda VPC en 15-30 minutes (spécification AWS)

---

## Scénario FlexClone : FlexClone de jeux de données DICOM pour la recherche clinique

### Vue d'ensemble

Un jeu de données d'essai clinique est séparé par étude de recherche avec FlexClone, et chaque équipe de recherche
obtient une copie inscriptible indépendante. NFSv4.1 + Kerberos (sec=krb5p)
garantit la conformité HIPAA, et l'ensemble s'intègre au pipeline d'anonymisation sans serveur via le S3 AP.

**Intérêt de FlexClone** :
- Séparer instantanément un grand jeu de données DICOM (plusieurs centaines de Go) par étude
- Chaque équipe de recherche peut écrire de manière indépendante (par exemple pour stocker les résultats d'anonymisation)
- Contrôle d'accès conforme à HIPAA avec NFSv4.1 + Kerberos
- Intégration au pipeline d'anonymisation sans serveur via le S3 AP

### Architecture

```
Clinical Trial DICOM Dataset (Parent Volume)
    │
    ├── Snapshot: clinical_trial_2026_baseline
    │
    ├── FlexClone: study_cardiology → NFSv4.1 (sec=krb5p) → Cardiology Team
    ├── FlexClone: study_oncology   → NFSv4.1 (sec=krb5p) → Oncology Team
    └── FlexClone: study_neurology  → NFSv4.1 (sec=krb5p) → Neurology Team
                                              │
                                              └── S3AP → Lambda → Anonymization Pipeline
```

### Prérequis

```bash
# Définir les variables d'environnement
export STACK_NAME="fsxn-flexclone-pipeline"
export ONTAP_MGMT_IP="10.0.1.100"
export ONTAP_SECRET="fsxn/ontap-credentials"
export SVM_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export DICOM_VOLUME_UUID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export S3AP_ALIAS="fsxn-dicom-s3ap-xxx-ext-s3alias"
export S3AP_NAME="fsxn-dicom-s3ap"
export SNS_TOPIC_ARN="arn:aws:sns:ap-northeast-1:123456789012:healthcare-notifications"
export VPC_ID="vpc-xxx"
export SUBNET_IDS="subnet-aaa,subnet-bbb"
export SG_ID="sg-xxx"
```

### Step 1 : Déployer le pipeline

```bash
sam deploy \
  --stack-name "${STACK_NAME}" \
  --parameter-overrides \
    S3AccessPointAlias="${S3AP_ALIAS}" \
    S3AccessPointName="${S3AP_NAME}" \
    VpcId="${VPC_ID}" \
  --capabilities CAPABILITY_NAMED_IAM \
  --resolve-s3
```

### Step 2 : Créer un FlexClone par étude de recherche

```bash
# Liste des études de recherche
STUDIES=("cardiology" "oncology" "neurology")
SNAPSHOT_NAME="clinical_trial_2026_baseline"

# Créer un FlexClone pour chaque étude
for STUDY in "${STUDIES[@]}"; do
  aws stepfunctions start-execution \
    --state-machine-arn "arn:aws:states:ap-northeast-1:123456789012:stateMachine:fsxn-s3ap-flexclone-pipeline" \
    --input '{
      "volume_uuid": "'"${DICOM_VOLUME_UUID}"'",
      "snapshot_name": "'"${SNAPSHOT_NAME}"'",
      "clone_name": "study_'"${STUDY}"'",
      "junction_path": "/clinical/'"${STUDY}"'",
      "security_style": "unix",
      "s3ap_alias": "'"${S3AP_ALIAS}"'",
      "file_prefix": "clinical/'"${STUDY}"'/",
      "output_prefix": "clinical/'"${STUDY}"'/_anonymized/",
      "operation": "list_and_metadata",
      "process_files": true,
      "create_cifs_share": false
    }' &
done
wait
echo "All study FlexClones created"
```

### Step 3 : Montage NFSv4.1 + Kerberos par les équipes de recherche

```bash
# Montage NFSv4.1 + Kerberos (conforme à HIPAA)
# sec=krb5p : authentification + chiffrement + protection de l'intégrité
sudo mount -t nfs -o vers=4.1,hard,timeo=600,retrans=2,sec=krb5p \
  "${ONTAP_MGMT_IP}:/clinical/cardiology" /mnt/dicom_study

# Vérifier les données DICOM
ls /mnt/dicom_study/
# → patient_001/  patient_002/  ...  (avant anonymisation)

# Écrire les résultats d'analyse propres à l'équipe de recherche
mkdir -p /mnt/dicom_study/analysis_results/
# dcm2niix -o /mnt/dicom_study/analysis_results/ /mnt/dicom_study/patient_001/
```

### Step 4 : Vérifier le pipeline d'anonymisation via le S3 AP

```bash
# Vérifier les métadonnées d'anonymisation via le S3 AP
aws s3 ls "s3://${S3AP_ALIAS}/clinical/cardiology/_anonymized/"
aws s3 cp "s3://${S3AP_ALIAS}/clinical/cardiology/_anonymized/manifest.json" - | python3 -m json.tool
```

### Sortie attendue

```json
{
  "clone_result": {
    "clone_name": "study_cardiology",
    "clone_uuid": "abc12345-...",
    "junction_path": "/clinical/cardiology",
    "status": "created"
  },
  "process_result": {
    "file_count": 12847,
    "processed": 12847,
    "output_key": "clinical/cardiology/_anonymized/manifest.json"
  }
}
```

### Considérations de sécurité

| Élément | Mesure |
|------|------|
| Contrôle d'accès | NFSv4.1 + Kerberos (sec=krb5p) |
| Chiffrement (en transit) | Chiffrement par Kerberos |
| Chiffrement (au repos) | Chiffrement du volume FSx for ONTAP |
| Piste d'audit | Métadonnées de lignée du S3 AP + CloudTrail |
| Isolation des données | Isolation physique par FlexClone |
| Conformité | HIPAA, loi japonaise sur la protection des informations personnelles |

### Nettoyage

```bash
# Supprimer les FlexClone une fois la recherche terminée
# Remarque : confirmer l'approbation de l'IRB (comité d'éthique) et la politique de conservation des données avant de supprimer

for STUDY in "${STUDIES[@]}"; do
  echo "Deleting FlexClone: study_${STUDY}"
done

# Supprimer la pile
aws cloudformation delete-stack --stack-name "${STACK_NAME}"
aws cloudformation wait stack-delete-complete --stack-name "${STACK_NAME}"
```

### Références

- [Guide FlexClone Serverless Patterns](../../../../docs/guides/flexclone-serverless-patterns-en.md)
- [AWS Docs: Process files serverlessly using Lambda](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/tutorial-process-files-with-lambda.html)
- [HIPAA on AWS](https://aws.amazon.com/compliance/hipaa-compliance/)

---

## Documentation associée

> En cas de problème de déploiement ou d'exécution, consultez le [guide de déploiement](../../../../docs/en/deployment-guide.md#troubleshooting) commun.
> Il recense les erreurs de déploiement courantes ainsi que les symptômes « exécution réussie mais résultat vide ».
