# archive-verify-delete : workflows d'archivage et d'ingestion « archiveless », avec vérification et approbation

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Français | [Deutsch](README.de.md) | [Español](README.es.md)

📚 **Documentation** : [Architecture (JA)](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## Vue d'ensemble

![Schéma en deux rangées. Archivage : les fichiers du volume Amazon FSx for NetApp ONTAP sont copiés via S3 Access Points vers un compartiment S3, vérifiés et approuvés, puis les originaux sont supprimés. Ingestion : les objets d'un compartiment S3 sont copiés via S3 Access Points vers le volume, sans suppression.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Version sombre](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

Dans un volume (l'endroit où sont stockés les fichiers) d'Amazon FSx for NetApp ONTAP (FSx for ONTAP, service de stockage de fichiers géré d'AWS), les fichiers d'un projet terminé, par exemple, restent des années sans presque jamais être ouverts et continuent d'occuper de la capacité. À l'inverse, on peut vouloir utiliser des données placées dans S3 sous des permissions d'accès aux fichiers et sous les journaux d'audit d'ONTAP.

L'approche archiveless part de l'idée suivante : de même que le serverless dispense les utilisateurs (les personnes qui utilisent les fichiers) de se soucier de l'emplacement des serveurs et des ressources qui les font tourner, ils n'ont pas à se soucier de l'emplacement des données archivées ni des ressources qui les contiennent. Le « less » a le même sens que dans serverless : les serveurs ne disparaissent pas, ce sont les utilisateurs qui n'ont plus à s'en préoccuper. L'archive existe toujours de la même façon ; les utilisateurs n'ont simplement plus à gérer où elle est conservée.

archive-verify-delete (ce code) met cette idée en œuvre entre FSx for ONTAP et Amazon S3. Il comporte deux processus, le processus d'archivage (du volume vers S3 Glacier) et le processus d'ingestion (de S3 vers le volume), et le nom archiveless désigne les deux.

- **Archivage**: Les fichiers peu consultés du volume sont copiés vers un compartiment d'une classe de stockage S3 Glacier (une classe économique pour la conservation à long terme). Un contrôle d'intégrité confirme que chaque copie est identique à son original ; une fois qu'une personne a approuvé, les fichiers originaux sont retirés du volume, ce qui libère de la capacité.
- **Ingestion**: Les données de S3 sont copiées sur le volume FSx for ONTAP sous forme de fichiers. Les fichiers sont alors placés sous les permissions d'accès aux fichiers (ACL Windows, propriétaire UNIX) et sous les journaux d'audit d'ONTAP. Rien n'est retiré.

Le « delete » du nom archive-verify-delete désigne l'étape qui retire les fichiers originaux dans le processus d'archivage. L'ingestion ne retire rien.

Les deux processus sont des workflows serverless avec vérification et approbation, construits avec AWS Step Functions (service de workflows) et AWS Lambda (service d'exécution de fonctions). Les fichiers du volume sont lus et écrits par S3 Access Points (une entrée qui expose un volume par l'API S3).

**Portée de l'approche archiveless.** Ce n'est pas un accès transparent. Un fichier archivé puis retiré ne peut plus être ouvert à son chemin d'origine.

**Attente pour récupérer un fichier.** Pour le récupérer, on lance une restauration et on attend la récupération (retrieval) de l'objet S3 Glacier. L'attente va de quelques minutes à 48 heures, selon la classe de stockage et le `tier` (le réglage S3 Glacier de la vitesse de récupération). Les utilisateurs doivent accepter cette attente.

**Ce qui dispense de suivre les emplacements.** Un registre (une table DynamoDB) enregistre la destination de chaque fichier. Les machines d'état (workflows Step Functions) copient, contrôlent l'intégrité, retirent, restaurent et ingèrent. En exploitation, les personnes lancent des exécutions et les approuvent. Elles font aussi la configuration initiale (la politique de l'Access Point et, avant une ingestion, l'ACL du dossier parent) et, après une restauration, réappliquent le propriétaire, le mode et l'heure de modification depuis un hôte qui monte le volume en NFS. Dans ce document, les personnes qui lancent et approuvent les exécutions sont les « opérateurs » ([Termes utilisés dans ce document](#termes-utilisés-dans-ce-document)).

**Ce que vous obtenez.** Du code réutilisable. Un modèle AWS SAM crée 2 machines d'état (`archive` et `restore`), plus `ingest` uniquement lorsque `IngestSourceBucketName` est renseigné. Il crée jusqu'à 10 fonctions Lambda ; celles de l'ingestion et d'ONTAP REST n'existent qu'avec leurs paramètres. Le code se trouve dans le dépôt FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns (le dépôt de patterns), sous `solutions/data-lifecycle/archive-verify-delete/`.

**À qui cela s'adresse.**

- Les lecteurs qui décident si cela concerne leur organisation (administrateurs informatiques, planificateurs, responsables) : cet aperçu indique si vous avez le problème « libérer de la capacité sur un volume » ou « traiter des données S3 sous permissions et audit de fichiers ». Une approbation humaine précède toujours le retrait d'un fichier.
- Les ingénieurs qui déploient : vous savez utiliser l'AWS CLI et l'AWS SAM CLI et attacher S3 Access Points à un volume FSx for ONTAP.

**Comment commencer.** Commencez par l'un des deux points suivants. Les prérequis (outils, permissions, conditions de l'Access Point) sont dans [Prérequis](#prérequis).

- Archivage : commencez par un dry run de 5 fichiers au plus. Il ne retire aucun original et vous ne fixez que 4 valeurs. [Premier dry run](#premier-dry-run)
- Ingestion : ingérez quelques objets en attendant d'abord l'approbation d'un opérateur. Rien n'est copié avant l'approbation. [Première ingestion](#première-ingestion)

### Périmètre vérifié et limites qui influencent la décision

**Périmètre vérifié.** Tests unitaires et exécutions sur de vraies ressources AWS dans la Région de Tokyo (ap-northeast-1). Ce qui a été vérifié et ce qui ne l'a pas été figure dans [Journal des mesures](#journal-des-mesures) et [Contraintes et points non vérifiés](#contraintes-et-points-non-vérifiés).

**Limites qui influencent la décision.**

- Un fichier archivé puis retiré ne peut plus être ouvert à son chemin d'origine. L'attente de la récupération lors d'une restauration va de quelques minutes à 48 heures. Les 48 heures sont la durée habituelle de S3 Glacier Deep Archive `Bulk` dans la documentation AWS, pas une limite supérieure garantie (voir `ApprovalValidityHours` et `RestorePollMinutes` dans [Choix des paramètres](#choix-des-paramètres)). L'attente vaut par fichier. Le `tier` par défaut de `restore` est `Bulk` et le `MapConcurrency` par défaut est 1 ; les attentes de plusieurs fichiers s'additionnent donc, à peu près le nombre de fichiers multiplié par l'attente d'un seul. La formule d'estimation figure dans la ligne « Attente de la récupération lors de l'ingestion et durée de validité de l'approbation » des [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production).
- Ce n'est pas une sauvegarde. Il y a une copie (deux si vous configurez un second compartiment) et aucun point de récupération à un instant donné ([Répartition des rôles avec la sauvegarde](#répartition-des-rôles-avec-la-sauvegarde)).
- Ce code ne configure aucune fonction d'immutabilité sur le compartiment d'archivage ([Durée de conservation et immutabilité](#durée-de-conservation-et-immutabilité)).
- Les conditions où ce code convient et celles où il ne convient pas figurent dans le tableau de [Conditions favorables et défavorables](#conditions-favorables-et-défavorables).

### Ordre de lecture

Pour déployer ce code, lisez dans cet ordre.

| Étape | Où lire | Ce que vous obtenez |
|---|---|---|
| 1. Vérifier les prérequis | [Prérequis](#prérequis) | Outils, permissions et conditions de l'Access Point |
| 2a. Première exécution (archivage) | [Premier dry run](#premier-dry-run) | Copier et contrôler jusqu'à 5 fichiers sans retirer les originaux. Vous ne fixez que 4 valeurs |
| 2b. Premier retrait (archivage) | [Premier retrait de test](#premier-retrait-de-test) | Retirer réellement 1 à 3 fichiers de test après approbation et vérifier le résultat |
| 2c. Première restauration (archivage) | [Première restauration](#première-restauration) | Restaurer un fichier de test retiré et vérifier l'attente et le résultat |
| 2d. Première exécution (ingestion) | [Première ingestion](#première-ingestion) | Ajouter `IngestSourceBucketName`, déployer et ingérer quelques objets après approbation. Rien n'est retiré |
| 3. Valeurs pour votre environnement | [Choix des paramètres](#choix-des-paramètres) | L'ordre et la justification des 37 paramètres |
| 4. Fonctionnement | [Flux de traitement](#flux-de-traitement), [Opérations d'approbation](#opérations-dapprobation) | Transitions d'état, approbation et refus |
| 5. Avant la production | [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production), [Exécution en production](#exécution-en-production) | Vérifications avant d'autoriser le retrait sur un volume de production. Chaque ligne indique si elle concerne l'archivage, l'ingestion ou les deux. Ensuite, l'exécution en production de l'archivage |
| 6. Référence | [Journal des mesures](#journal-des-mesures), [Contraintes et points non vérifiés](#contraintes-et-points-non-vérifiés) | Ce qui a été vérifié et ce qui ne l'a pas été |
| En cas de difficulté | [Difficultés de la première exécution](#difficultés-de-la-première-exécution) | Échecs liés à l'environnement : Python, SSO, `samconfig.toml` existant, etc. |

### Points essentiels du fonctionnement

**Lecture et écriture des fichiers.** La copie, le contrôle d'intégrité, le retrait et la restauration utilisent l'API S3 de S3 Access Points. Ces tâches n'exigent ni montage NFS ni partage SMB. Il y a deux exceptions. La sélection par dernière date d'accès (`selection=ATIME`) et la lecture des attributs utilisent l'API REST d'ONTAP, ce qui exige une fonction Lambda dans votre VPC, les identifiants ONTAP et le point de terminaison de gestion. La réapplication du propriétaire, du mode et de l'heure de modification après une restauration se fait depuis un hôte qui monte le volume en NFS.

1. Enregistrer dans le registre (une table DynamoDB) la taille, l'ETag, le SHA-256 et le CRC64NVME du fichier d'origine
2. Le copier avec `CopyObject` vers le compartiment d'archivage en précisant la classe de stockage (la clé est `<ArchivePrefix><runId>/<clé d'origine>`)
3. Comparer les sommes de contrôle renvoyées par le compartiment aux valeurs du registre
4. Une personne approuve la liste des fichiers concordants. L'approbation est enregistrée dans le registre sous la forme `APPROVED`. Si la personne qui a lancé l'exécution et celle qui approuve sont les mêmes, l'approbation est refusée (par défaut ; il s'agit d'une comparaison de valeurs déclarées, pas d'une preuve d'identité du principal)
5. Pour les seuls fichiers `APPROVED` dans le registre, vérifier que l'ETag et la taille du fichier d'origine sur l'Access Point sont identiques à ceux du registre, puis supprimer le fichier d'origine

Pour restaurer, le pattern retrouve les fichiers concernés dans le registre, demande la récupération des objets du compartiment, attend la fin de cette récupération, puis remet les fichiers sur l'Access Point avec `CopyObject`. Les fichiers restaurés sont relus et comparés au SHA-256 et au CRC64NVME du registre.

### Durée de conservation et immutabilité
Ce pattern n'utilise pas S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock ni le verrouillage de snapshot. Le modèle ne les mentionne pas non plus. Comme aucune période de conservation n'est définie, les objets du compartiment d'archivage peuvent être supprimés par toute personne qui en a l'autorisation. Les hypothèses de ce pattern et sa comparaison avec d'autres approches figurent dans [Comparaison de 9 mécanismes de déplacement vers une classe d'archivage](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (JA).
### Conditions favorables et défavorables

| Conditions favorables | Conditions défavorables (choisir un autre moyen) |
|---|---|
| Les fichiers peu consultés occupent de la capacité SSD, et la configuration permet de réduire la capacité SSD du système de fichiers | Sur un système de fichiers de 1re génération, la capacité SSD allouée ne peut qu'augmenter, jamais diminuer (la documentation AWS l'indique). Je considère donc que déplacer les fichiers ne réduit pas la facturation du SSD (jugement tiré de cette indication ; je n'ai pas mesuré la facturation). Sur les 2e et 3e générations, la réduction est possible, mais elle prend de quelques heures à quelques semaines et se met en pause quand l'utilisation du SSD dépasse 80 % ([File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html), vérifié le 2026-12-08). Vérifiez d'abord si le hiérarchisage vers le pool de capacité suffit |
| Des fichiers d'au moins 128 KiB (seuil inférieur par défaut), lisibles indépendamment les uns des autres | Les volumes composés surtout de petits fichiers. S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive ajoutent 40 Ko de métadonnées par objet, et S3 Glacier Instant Retrieval facture au minimum 128 Ko par objet ([Comparaison des classes de stockage Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), vérifié le 2026-11-26). Pour de petits fichiers, la part ajoutée dépasse la taille réelle des données |
| Une personne peut examiner la liste avant le déplacement et le délai d'attente de l'approbation est acceptable | Une exploitation qui veut supprimer automatiquement sans approbation. Dans ce pattern, la suppression n'a jamais lieu sans approbation |
| Une restauration de quelques minutes à plusieurs dizaines d'heures (selon la classe et le `tier`) est acceptable | Les fichiers qui restent ouverts en écriture (bases de données, images disque de VM) et l'usage qui ne déplace qu'une partie de données tabulaires |
| Aucune exigence de conservation ni d'immuabilité, ou une autre solution la satisfait | Un usage où ce pattern seul doit satisfaire la conservation et l'immuabilité (WORM). Ce pattern n'utilise pas Object Lock ni les mécanismes équivalents |
| Aucun service d'analyse n'a besoin de lire directement les objets du compartiment de destination | Un usage où vous voulez interroger directement les fichiers archivés avec Amazon Athena. Athena ignore les objets S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive, sauf si `read_restored_glacier_objects` vaut `true` pour la table. Même avec `true`, Athena ne lit que les objets déjà restaurés et ne lance pas la restauration. Ce paramètre ne concerne que les tables Apache Hive ([Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html), vérifié le 2026-12-08). Cette ligne traite uniquement d'Athena et n'aborde pas les autres services d'analyse |

### Répartition des rôles avec la sauvegarde

L'archivage de ce pattern n'est pas une sauvegarde. La copie n'existe qu'en un seul exemplaire dans le compartiment d'archivage (deux si vous configurez un second compartiment), n'a pas de point de restauration à un instant donné et ne permet pas de restaurer un volume entier. Choisissez le moyen selon ce que vous voulez protéger.

| Ce que vous voulez protéger | Moyen adapté | Conditions propres à ce moyen (d'après la documentation, vérifié le 2026-12-08) |
|---|---|---|
| Revenir à un volume à un instant donné après une suppression accidentelle ou une corruption | Sauvegarde du volume FSx for ONTAP (sauvegarde quotidienne automatique, AWS Backup) | La restauration crée un nouveau volume sur un système de fichiers FSx for ONTAP de la même Région. Lors de la prise du snapshot de sauvegarde, la sauvegarde échoue si l'utilisation du SSD du volume dépasse 98 % ([Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)) |
| Restaurer fichier par fichier une suppression accidentelle récente | Snapshot du volume | Il consomme la capacité du même volume. Tant qu'un snapshot conserve le fichier supprimé, la capacité de tout le fichier n'est pas libérée. Dans une mesure, supprimer un fichier de 1 GiB dont un snapshot avait été pris après l'écriture a réduit l'utilisation du volume d'environ 800 MiB (volume avec efficacité de stockage, une exécution ; l'utilisation du snapshot dépassait la réserve pour snapshots et l'excédent a empiété sur l'utilisation du volume). Sans snapshot, la capacité est revenue en moins de 10 secondes |
| Réplication vers un autre système de fichiers | SnapMirror | La destination exige aussi de la capacité |
| Conservation à long terme des fichiers peu consultés et récupération fichier par fichier | Ce pattern | Il ne satisfait ni la conservation ni l'immuabilité. L'attente de restauration va de quelques minutes à plusieurs dizaines d'heures |

La sauvegarde quotidienne automatique d'un volume FSx for ONTAP est activée par défaut à la création du système de fichiers, avec une conservation par défaut de 30 jours (90 jours au maximum) (même page). Les fichiers archivés puis supprimés restent donc dans la sauvegarde pendant cette période. Vous pouvez lire la durée de conservation avec `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"`. Avant d'approuver une suppression, vérifiez que l'existence de la sauvegarde et sa durée de conservation sont conformes à la politique de votre organisation.

Le tableau des copies (instantanés, destinations SnapMirror, sauvegardes) où les fichiers archivés puis retirés restent, et jusqu'à quand, ainsi que la façon de fermer la voie de lecture des instantanés par S3 Access Points, se trouvent dans le dépôt FSx-for-ONTAP-Cyber-Resilience-Patterns, page [Demandes de suppression et copies conservées après suppression](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md). La procédure et les contraintes pour conserver un point de restauration non supprimable jusqu'à son échéance se trouvent dans [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md), dans le même dépôt. Ce modèle ne configure aucun de ces deux verrous.

### Termes utilisés dans ce document

| Terme | Signification |
|---|---|
| Utilisateur | Personne qui utilise les fichiers. Pour récupérer un fichier, l'utilisateur doit accepter l'attente de la récupération |
| Opérateur | Personne qui lance une exécution et l'approuve. Ce sont les tâches quotidiennes des personnes en exploitation. La configuration initiale et la réapplication des attributs après une restauration leur reviennent aussi |
| Principal | Appelant d'une API, par exemple un utilisateur ou un rôle IAM. « La même personne a lancé et approuvé » signifie le même principal |
| Access Point | L'une des entrées de S3 Access Points attachées à un volume. Comme un compartiment S3, il s'appelle par son alias (un nom utilisé à la place du nom de compartiment). Le nom de la fonctionnalité est « S3 Access Points ». |
| Registre | Table DynamoDB qui conserve l'état de chaque fichier (`SELECTED`, `VERIFIED`, `APPROVED`, `DELETED`, etc.), ses sommes de contrôle, ses attributs et les enregistrements d'approbation. La clé est `(runId, key)`. |
| `runId` | Identifiant d'une exécution. Il fait partie de la clé dans le compartiment d'archivage et de la clé dans le registre. Si vous ne le précisez pas en entrée, le nom de l'exécution Step Functions est utilisé. |
| Copie | Objet créé dans le compartiment d'archivage. La seconde copie est un autre objet, créé dans un autre compartiment de la même Région. |
| dry run | Exécution avec `dryRun=true`. Elle crée et vérifie les copies mais ne supprime pas les fichiers d'origine. Elle attend aussi une approbation. |
| Restauration (machine d'état `restore`) | Traitement qui remet les fichiers des copies sur l'Access Point du volume. L'opération qui rend un objet S3 Glacier lisible est appelée « récupération » dans ce document et fait partie de la restauration. |
| ETag | La valeur que S3 renvoie pour chaque objet. Sur FSx for ONTAP S3 Access Points, ce n'est pas un hachage du contenu. Dans cet environnement (une mesure chacune), il a changé quand `touch` ne modifiait que l'heure de modification, il était identique pour 3 fichiers de même taille et de même heure de modification mais de contenu différent, et il n'a pas changé avec `chown` ni `chmod`. Ce code compare l'ETag au registre comme signal d'un changement de taille ou d'heure de modification, et confirme le contenu avec SHA-256 et CRC64NVME |
| SHA-256, CRC64NVME | Sommes de contrôle du contenu entier du fichier |
| Jeton de tâche | Chaîne émise par `waitForTaskToken` de Step Functions pour recevoir la réponse d'approbation. La personne qui approuve l'utilise pour renvoyer une approbation ou un refus. |
| `claim` | ARN de l'exécution appelante, transmis lors de l'appel de la fonction `delete`. La fonction ne supprime que les éléments dont `approvalExecutionArn` dans le registre lui correspond. |
| `reconcile` | Action de la fonction `delete` qui remet en ordre, selon l'état de l'Access Point, les éléments `DELETING` et `APPROVED` laissés par une suppression interrompue. Ce n'est pas une fonction Lambda distincte. Elle s'exécute quand vous relancez le même `runId` avec `"resume": true`. |
| EMF | Embedded Metric Format de CloudWatch. Format qui crée des métriques à partir des journaux d'une fonction. |

## Premier dry run

Un dry run (`dryRun=true`) copie les fichiers sélectionnés vers le compartiment d'archivage, vérifie les copies et attend l'approbation. Il ne supprime pas les fichiers d'origine. Cependant, les copies sont placées dans une classe d'archivage : la facturation du stockage de cette classe et sa durée de stockage minimale s'appliquent (90 jours pour `GLACIER`, 180 jours pour `DEEP_ARCHIVE`). Pour un essai, limitez-vous à 5 fichiers au plus. Un dry run de 7 fichiers, dont un de 5,5 GiB, a pris 244 secondes (dont environ 70 secondes d'attente de l'approbation ; 2026-11-26, une seule exécution).

### Prérequis

- Outils : AWS CLI, AWS SAM CLI et Python 3 (utilisé par `tools/render_access_point_policy.py` et `tools/verify_approval_chain.py`). `tools/verify_approval_chain.py` importe `boto3` ; installez-le dans le Python qui l'exécute avec `python3 -m pip install boto3`. Avec le Python de Homebrew, `pip install` est refusé par la PEP 668 ; créez un environnement virtuel (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) et exécutez `.venv/bin/python tools/verify_approval_chain.py ...` (vérifié le 2026-12-08 avec le Python 3.15 de Homebrew : sans `boto3`, l'erreur est `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` n'importe que les modules `argparse`, `json` et `sys` de la bibliothèque standard. Le runtime des fonctions Lambda est `python3.13` (`Globals` de `template.yaml`). Je n'ai pas vérifié si la version de Python de votre poste convient à `sam build`. Sans Python 3.13 en local, `sam build --use-container` compile dans un conteneur (Docker est nécessaire ; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), vérifié le 2026-12-08). Docker est aussi nécessaire pour traiter avec Fargate des fichiers de plus de 5 GiB
- Autorisations du compte de déploiement : pouvoir créer la pile CloudFormation et les rôles IAM, clés KMS, fonctions Lambda, machines d'état Step Functions, tables DynamoDB, rubriques SNS, compartiments S3, alarmes CloudWatch et règles EventBridge que la pile crée. Le premier déploiement SAM crée aussi le compartiment S3 qui reçoit les artefacts (`resolve_s3 = true` dans `samconfig.toml`). `capabilities = "CAPABILITY_IAM"` est nécessaire parce que la pile crée des rôles IAM
- Un Access Point attaché à un volume FSx for ONTAP. Il doit satisfaire les trois conditions suivantes
  - Son état est `AVAILABLE`
  - Son origine réseau est `Internet`. La plupart des fonctions Lambda et Step Functions appellent l'Access Point depuis l'extérieur du VPC. Un Access Point d'origine VPC ne fonctionne donc pas en l'état. L'origine réseau ne peut pas être modifiée après la création : si elle ne convient pas, recréez un Access Point d'origine Internet (la vérification et la forme de l'échec avec une origine VPC figurent dans les points à vérifier avant la mise en production. L'exécution de ce pattern avec une origine VPC n'a pas été mesurée)
  - L'utilisateur du système de fichiers de l'Access Point peut lire les fichiers concernés. Pour une exécution qui supprime, il doit aussi pouvoir écrire dans le répertoire parent
- Si vous n'avez pas encore d'Access Point : pour un volume existant, attachez-en un avec `aws fsx create-and-attach-s3-access-point` ou la console FSx. Le volume doit être monté (avoir un chemin de jonction) ([Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html), vérifié le 2026-12-08). Si vous voulez aussi préparer un système de fichiers d'essai, l'[environnement de test de copie S3 Access Points](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy) (en anglais) du dépôt FSx for ONTAP Adoption Playbook (ci-après Playbook), qui contient l'environnement de vérification de ce pattern, crée puis supprime un environnement jetable avec un seul modèle et des scripts. La procédure en japonais figure dans la [note de reconstruction de l'environnement](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md). Dans le tableau « Using this environment with archive-verify-delete » de son README, vous trouvez de quelle valeur de cet environnement tirer `AccessPointAlias`, `AccessPointArn`, `VolumeUuid`, `OntapManagementIp`, `OntapSecretArn`, `VpcId` et `SubnetIds` de ce pattern. Lisez d'abord « Cost » et « Teardown » du même README pour les coûts et le nettoyage. Ce n'est pas une conception de production
- Fichiers d'essai : 5 fichiers d'au moins 128 KiB au plus. Les fichiers plus petits ne sont pas sélectionnés par défaut (`MinFileSizeBytes`)
- Le nom du compartiment d'archivage (que la pile crée) et l'adresse e-mail qui recevra les demandes d'approbation

Les commandes suivantes récupèrent l'alias, l'ARN, l'état, le volume associé, l'utilisateur du système de fichiers et l'origine réseau de l'Access Point. `Type` de `Identity` vaut `UNIX` ou `WINDOWS`, et le nom d'utilisateur se trouve dans `Name` de `UnixUser` ou `WindowsUser` (d'après `FileSystemIdentity` du modèle de l'AWS CLI. Ce README n'a pas vérifié la sortie sur un environnement réel).

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <ID de compte à 12 chiffres> --name <nom de l'Access Point> --query NetworkOrigin
```

### Procédure

1. À la racine du dépôt, placez-vous dans le répertoire du pattern et créez `samconfig.toml`.

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. Remplacez uniquement les 4 valeurs suivantes de `samconfig.toml` par les vôtres. Le reste fonctionne avec les valeurs par défaut. Pour `AccessPointArn`, remplacez aussi l'ID de compte et la Région de l'exemple.

   | Paramètre | Valeur |
   |---|---|
   | `AccessPointAlias` | `Alias` de la commande qui affiche l'Access Point, en entier jusqu'à `-ext-s3alias` |
   | `AccessPointArn` | `Arn` de la commande qui affiche l'Access Point |
   | `ArchiveBucketName` | Nom du nouveau compartiment que la pile crée. Il doit être unique parmi tous les comptes S3 |
   | `NotificationEmail` | Adresse qui recevra les demandes d'approbation. Pour un simple essai, une adresse qui ne reçoit rien convient aussi (remarque de l'étape 4) |

   `<stack>` est le `stack_name` de `samconfig.toml` (la valeur de l'exemple est `fsxn-s3ap-archive-verify-delete`). Dans les commandes suivantes, remplacez `<stack>` par cette valeur. Si vous essayez dans une Région autre que Tokyo (`ap-northeast-1`), donnez la même valeur à `region` dans `samconfig.toml` et à la Région de `AccessPointArn`.

3. Compilez et déployez. Répondez `y` à la confirmation du jeu de modifications (`confirm_changeset = true`).

   ```bash
   sam build && sam deploy
   ```

   Le déploiement réussit quand l'état de la pile devient `CREATE_COMPLETE`. S'il se termine en `ROLLBACK_COMPLETE`, lisez la cause de l'échec avec `aws cloudformation describe-stack-events --stack-name <stack>`, supprimez la pile, corrigez, puis relancez. La stratégie de l'Access Point n'est pas nécessaire pour un dry run (dans le même compte, l'exécution a réussi sans stratégie ; voir « Comportements confirmés par les exécutions de bout en bout »). Vous l'attachez avant la production ([Stratégie d'Access Point à attacher après le déploiement](#stratégie-daccess-point-à-attacher-après-le-déploiement)).

   Si vous exécutez `sam deploy` avec un profil IAM Identity Center (SSO), il peut se terminer par `Error when retrieving token from sso: Token has expired and refresh failed` (SAM CLI 1.169.0, une fois ; `aws sts get-caller-identity` réussissait au même moment). En exportant des identifiants temporaires dans les variables d'environnement avant de relancer, l'exécution a réussi.

   ```bash
   eval "$(aws configure export-credentials --format env)"
   sam deploy
   ```

   La commande `cp` de l'étape 1 écrase un `samconfig.toml` existant. Si vous ne voulez pas réutiliser tel quel un répertoire de pattern qui contient un `samconfig.toml` et un `.aws-sam/` aux valeurs d'une vérification précédente, indiquez d'autres emplacements avec `sam build --build-dir <répertoire> --cache-dir <répertoire>` et `sam deploy --config-file <fichier>` (2026-12-09, a réussi sans modifier les fichiers du dépôt, une fois. Je n'ai pas vérifié comment indiquer à `sam deploy` le modèle quand la destination de sortie de `sam build` est modifiée).

4. Confirmez l'abonnement SNS. Cliquez sur le lien de confirmation de l'e-mail reçu à l'adresse `NotificationEmail`. Sans cela, les e-mails de demande d'approbation n'arrivent pas et l'exécution reste bloquée en attente d'approbation.

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # aucune entrée PendingConfirmation ne doit rester
   ```

   Si vous ne pouvez pas recevoir d'e-mails sur `NotificationEmail`, l'exécution d'essai va quand même jusqu'au bout. Le jeton de tâche d'approbation se trouve dans Parameter Store sous `/<stack>/approvals/<runId>`, et vous choisissez `runId` vous-même à l'étape 5 ; l'étape 6 n'a donc pas besoin d'e-mail. Dans ce cas, ni la demande d'approbation ni l'e-mail de résultat n'arrivent, et l'abonnement reste `PendingConfirmation`. Le 2026-12-08, j'ai déployé avec une adresse `example.com` qui ne reçoit rien et constaté que l'exécution allait de l'approbation à la suppression (une fois). Pour `NotificationEmail`, indiquez une valeur conforme à `AllowedPattern` du paramètre.

5. Lancez le dry run. `<ArchiveStateMachineArn>` se trouve dans `outputs.json`. Vous choisissez `runId` vous-même (si vous l'omettez, le nom de l'exécution Step Functions est utilisé). Notez-le, car la restauration et le nettoyage d'une exécution interrompue réutilisent le même `runId`.

   `prefix` est le préfixe de clé vu depuis l'Access Point. C'est un chemin relatif à la racine du volume, qui se termine par `/`. Les commandes suivantes listent les dossiers de premier niveau et les fichiers de 128 KiB ou plus qu'ils contiennent ; choisissez un dossier qui en contient 5 ou moins (ces deux commandes n'ont pas été exécutées pour ce README).

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <dossier>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<dossier contenant les fichiers d'essai>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   Si vous omettez `storageClass`, les copies vont en `DEEP_ARCHIVE` (durée de stockage minimale de 180 jours). L'exemple précise `GLACIER` (90 jours) pour limiter le coût de l'essai. Comme `olderThanDays` vaut 0, tous les fichiers de 128 KiB ou plus sous `prefix` sont concernés. En production, indiquez le nombre de jours voulu.

6. Attendez l'e-mail de demande d'approbation (objet `Approval needed: archive run trial-001`), puis approuvez. Si vous ne recevez pas d'e-mail, vous pouvez approuver sans attendre la demande avec la commande suivante (remarque de l'étape 4). Le dry run attend lui aussi l'approbation. Sans approbation, l'exécution se termine après `ApprovalTimeoutHours` (72 heures par défaut) avec le résultat `REJECTED_OR_TIMED_OUT`. Dans un dry run, le contrôle qui sépare la personne qui lance de celle qui approuve ne s'exécute pas (l'étape 7 n'a lieu que si `dryRun=false`) ; pour un essai, vous pouvez donc approuver avec votre propre principal. Les autorisations nécessaires sont `ssm:GetParameter` pour lire le jeton, le déchiffrement KMS et `states:SendTaskSuccess`.

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   Les règles d'approbation en production, les rôles des approbateurs et l'opération de refus figurent dans [Opérations d'approbation](#opérations-dapprobation).

7. Vérifiez le résultat. C'est réussi si l'exécution est `SUCCEEDED` et si `outcome` dans le fichier de résultat vaut `DRY_RUN_COMPLETED`. Les fichiers d'origine restent sur le volume.

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | Signification |
   |---|---|
   | `DRY_RUN_COMPLETED` | Copie, vérification et approbation terminées. Rien n'a été supprimé |
   | `NO_FILES` | Aucun fichier ne correspond aux conditions. Revoyez `prefix`, `olderThanDays`, `MinFileSizeBytes` et les exclusions |
   | `NO_VERIFIED_FILES` | Des fichiers ont été sélectionnés, mais aucune copie n'a réussi la vérification. Consultez les éléments `MISMATCH` et `FAILED` du registre |
   | `REJECTED_OR_TIMED_OUT` | L'approbation a été refusée ou `ApprovalTimeoutHours` est dépassé. Rien n'a été supprimé |
   | `COMPLETED_WITH_ERRORS` | Des suppressions en attente, des échecs ou des discordances subsistent (`FAILED` et `MISMATCH` dans un dry run). Voir [Traitement des incidents](#traitement-des-incidents) |

   En cas d'échec de l'exécution, ouvrez l'historique de l'exécution dans la console Step Functions et lisez `error` et `cause` de l'état en échec. Les journaux se trouvent dans `/aws/vendedlogs/states/<stack>-archive`. Les clés des fichiers n'apparaissent pas dans les journaux.

### Nettoyage après un dry run

Les copies d'un dry run restent dans le compartiment d'archivage sous `<ArchivePrefix>trial-001/`. À chaque dry run avec un `runId` différent, les copies s'accumulent, et chaque copie entraîne la facturation de la durée de stockage minimale. Les fonctions de cette pile n'ont pas l'autorisation de supprimer les copies inutiles : un principal autorisé doit les supprimer. Une suppression avant la durée de stockage minimale est facturée pour le nombre de jours restants.

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

Si `EnableArchiveVersioning=true`, les marqueurs de suppression et les anciennes versions restent. La procédure pour retirer la pile d'essai figure dans [Mise à jour, retrait et recréation](#mise-à-jour-retrait-et-recréation).

Vient ensuite [Premier retrait de test](#premier-retrait-de-test).

### Premier retrait de test
Après le dry run, retirez réellement quelques fichiers de test et vérifiez l'approbation, les conditions de retrait et l'enregistrement dans le registre. Les fichiers que cette exécution retire servent d'entrée à [Première restauration](#première-restauration). Un fichier retiré ne s'ouvre plus à son chemin d'origine ; n'utilisez donc que 1 à 3 fichiers de test que vous pouvez vous permettre de retirer.
Les étapes de cette section viennent du tableau de l'[entrée de démarrage](#archivage-machine-détat-archive) de ce README, du code (`functions/delete/handler.py`, `functions/approval/handler.py`, `shared/archive_verify/plan.py`) et de `template.yaml`. Je n'ai pas exécuté cette combinaison d'entrées pour ce README. J'ai confirmé une fois, avec d'autres entrées, une exécution de l'approbation à la suppression (2026-12-08 ; voir la note de l'étape 4 dans [Premier dry run](#premier-dry-run)).
Avant de commencer :

- Placez 1 à 3 fichiers de test (128 KiB ou plus) que vous pouvez retirer dans un dossier qui n'est pas en production. Les fichiers de moins de 128 KiB ne sont pas sélectionnés par défaut (`MinFileSizeBytes`).
- Vérifiez que l'utilisateur de l'Access Point peut écrire dans le répertoire parent de ces fichiers. Sinon, la copie réussit, mais `DeleteObject` échoue avec `AccessDenied`, l'élément reste `DELETING` et le fichier reste en place ([Utilisateur du système de fichiers de l'Access Point](#utilisateur-du-système-de-fichiers-de-laccess-point)).
- Après le retrait, la copie dans le bucket d'archive est la seule copie du fichier (si vous n'avez pas configuré de seconde copie). Ne supprimez pas cette copie avant d'avoir fait la première restauration. Comme pour le dry run, les frais de stockage et la durée minimale de stockage s'appliquent (90 jours pour `GLACIER`, 180 jours pour `DEEP_ARCHIVE`).

Étapes :

1. Décidez qui approuve.
   - Pour tester à deux : utilisez des rôles IAM distincts pour la personne qui lance l'exécution et celle qui approuve. Laissez `RequireSeparateApprover` à `true` (valeur par défaut) ([Exemple de rôle d'approbateur et de rôle de personne qui lance](#exemple-de-rôle-dapprobateur-et-de-rôle-de-personne-qui-lance)).
   - Pour tester seul : sur la pile d'essai uniquement, remplacez `"RequireSeparateApprover=true"` par `"RequireSeparateApprover=false"` dans `samconfig.toml` et mettez à jour avec `sam build && sam deploy`. Faites-le tant qu'aucune exécution n'attend d'approbation ([Mise à jour, retrait et recréation](#mise-à-jour-retrait-et-recréation)). En contrepartie, la personne qui lance une exécution peut l'approuver, donc le contrôle qui sépare le lancement de l'approbation ne fonctionne pas. Ce réglage sert aux tests ; en production, gardez `true` ([Votre propre approbation donne `APPROVAL_REFUSED`](#votre-propre-approbation-donne-approval_refused)).
2. Lancez l'exécution de retrait. Utilisez un `runId` différent de celui du dry run (un `runId` déjà utilisé est une erreur d'entrée). `prefix` est le dossier qui contient les fichiers de test préparés, et il se termine par `/`. `dryRun` est le booléen JSON `false` ; la chaîne `"false"` est une erreur d'entrée.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   Avec `RequireSeparateApprover=true`, ajoutez `requestedBy` à l'entrée, avec l'ARN du principal qui lance l'exécution (la sortie de `aws sts get-caller-identity --query Arn --output text`). Avec `false`, vous pouvez l'omettre.
3. Approuvez. Quand l'e-mail de demande d'approbation (objet `Approval needed: archive run trial-002`) arrive, lisez la liste de retrait avant d'approuver et vérifiez qu'elle ne contient que des fichiers que vous pouvez retirer ([Règles d'approbation](#règles-dapprobation)).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   Les commandes pour approuver et refuser sont dans [Commandes d'approbation](#commandes-dapprobation). Le jeton se trouve sous `/<stack>/approvals/trial-002`. Si personne n'approuve, l'exécution se termine après `ApprovalTimeoutHours` (72 heures par défaut) et rien n'est retiré.
4. Vérifiez le résultat. Le fichier est retiré quand les trois points suivants sont vrais.
   - L'exécution est `SUCCEEDED` et l'`outcome` du fichier de résultat est `COMPLETED`.
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - Le `status` de l'élément du registre est `DELETED`.
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - L'Access Point n'a plus la clé.
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   Avec `COMPLETED_WITH_ERRORS`, allez à [Traitement des incidents](#traitement-des-incidents). La signification des autres valeurs d'`outcome` figure dans le tableau de l'étape 7 de [Premier dry run](#premier-dry-run).
5. L'étape suivante est [Première restauration](#première-restauration). Utilisez `trial-002` comme `runId` et la clé du fichier retiré comme `keys`.
6. Si vous avez mis `RequireSeparateApprover=false` pour tester seul, remettez `true` et mettez la pile à jour, ou recréez la pile.

### Première restauration
Restaurez un fichier de test qu'une exécution d'archivage a retiré, et vérifiez l'attente et le résultat. Faites-le après une exécution qui retire les originaux (`dryRun=false` ; [Premier retrait de test](#premier-retrait-de-test)). Un dry run ne retire rien et ne laisse donc rien à restaurer. Un fichier retiré ne s'ouvre plus à son chemin d'origine ; le récupérer demande une demande de restauration et une attente. L'attente va de quelques minutes à 48 heures, selon la classe de stockage et le `tier`.
1. Choisissez le fichier. `runId` est celui de l'exécution d'archivage qui l'a retiré (`trial-002` dans l'exemple). `keys` contient la clé que le fichier avait quand l'entrée de l'archivage l'a sélectionné. Les fichiers `DELETED` dans le registre conviennent.
2. Démarrez la machine d'état `restore` (sortie de pile `RestoreStateMachineArn`). Vous choisissez `restoreRunId` ; il entre dans le nom du fichier de résultat. `tier` vaut `Expedited`, `Standard` ou `Bulk` ; `Bulk` s'applique si vous l'omettez.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. Attendez. L'exécution vérifie toutes les `RestorePollMinutes` (30 minutes par défaut) si la récupération est terminée. Avec S3 Glacier Flexible Retrieval et `Standard`, le premier fichier de 256 KiB est revenu 3 heures 10 minutes après la demande (une observation ; [Restauration](#restauration)). Si vous restaurez plusieurs fichiers avec `MapConcurrency` à 1, les attentes s'additionnent selon le nombre de fichiers.
4. Vérifiez le résultat. Si l'exécution est `SUCCEEDED` et que `reapply.outcome` dans la sortie vaut `COMPLETED`, le fichier est de retour sur l'Access Point et correspond au SHA-256, au CRC64NVME et à la taille du registre (l'élément du registre est `RESTORE_VERIFIED`). Avec `COMPLETED_WITH_ERRORS`, lisez les quatre conditions dans [Restauration](#restauration). Vous pouvez lire le fichier de résultat avec les commandes ci-dessous. Lors des deux restaurations réelles du 2026-12-08, le fichier de résultat n'a pas été écrit et le résultat n'apparaissait que dans la sortie de l'exécution ; s'il manque, lisez la sortie. Ces deux commandes n'ont pas été exécutées pour ce README.
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. Le propriétaire, le mode et l'heure de modification du fichier restauré diffèrent de l'original. Les étapes pour les réappliquer figurent dans [Réapplication des attributs](#réapplication-des-attributs).

Tous les champs d'entrée figurent dans [Restauration (machine d'état `restore`)](#restauration-machine-détat-restore).

Ensuite, parcourez les lignes des [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production) qui concernent l'archivage ou les deux, puis passez à [Exécution en production](#exécution-en-production).

### Exécution en production

Faites d'abord [Premier retrait de test](#premier-retrait-de-test) et [Première restauration](#première-restauration). Avant d'autoriser la suppression sur un volume de production, parcourez les lignes des [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production) qui concernent l'archivage ou les deux. Pour une exécution qui supprime, passez `"dryRun": false` comme booléen JSON et indiquez l'ARN du principal qui lance l'exécution dans `requestedBy`. La chaîne `"false"` provoque une erreur d'entrée et rien n'est supprimé.

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

L'approbation est donnée par un principal autre que celui qui a lancé l'exécution ([Opérations d'approbation](#opérations-dapprobation)). Si l'exécution est `SUCCEEDED` et que l'`outcome` du fichier de résultat est `COMPLETED`, l'élément du registre est `DELETED` et le fichier d'origine a disparu de l'Access Point. Les commandes de vérification sont celles de l'étape 4 de [Premier retrait de test](#premier-retrait-de-test) (changez le `runId`). Avec `COMPLETED_WITH_ERRORS`, allez à [Traitement des incidents](#traitement-des-incidents).

## Première ingestion

L'ingestion copie des objets d'un compartiment S3 vers un volume FSx for ONTAP, sous forme de fichiers, par l'Access Point. Elle ne retire rien. Contrairement à l'archivage, l'entrée de l'ingestion n'a pas de `dryRun`. C'est la valeur par défaut `requireApproval=true` qui sert de garde-fou à la première exécution. L'exécution écrit la liste des objets à ingérer dans `manifests/<runId>.json`, attend l'approbation et ne copie rien avant celle-ci. Si vous refusez, l'exécution se termine sans rien copier. L'ensemble du traitement est décrit dans [Ingestion](#ingestion) de [Flux de traitement](#flux-de-traitement).

### Prérequis de l'ingestion

- Les outils, les permissions de déploiement et les conditions de l'Access Point sont les mêmes que pour l'archivage ([Prérequis](#prérequis)).
- Un compartiment source. C'est un compartiment à usage général de la même Région que l'Access Point, distinct du compartiment d'archivage. La pile ne le crée pas. Si le compartiment est chiffré avec SSE-KMS, ajoutez après le déploiement `kms:Decrypt` sur cette clé à `IngestFunctionRole` et à `IngestStateMachineRole`. Sans cela, tous les fichiers échouent.
- La destination. L'utilisateur du système de fichiers de l'Access Point peut écrire dans le répertoire de destination. Sur un volume de style NTFS, ajoutez d'abord cet utilisateur (ou son groupe) à l'ACL du répertoire parent de la destination ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)).
- Les objets à essayer. Choisissez quelques objets d'une classe qui n'exige pas de récupération, comme S3 Standard. Une demande de récupération n'est émise que pour les objets de S3 Glacier Flexible Retrieval et de S3 Glacier Deep Archive, et elle ajoute une attente et des frais de récupération ([Ingestion](#ingestion)).
- Qui lance et qui approuve. `RequireSeparateApprover` vaut `true` par défaut, et une approbation par le même principal que celui qui a lancé l'exécution devient `APPROVAL_REFUSED`. Si une seule personne teste, mettez `RequireSeparateApprover=false` uniquement sur la pile d'essai (pour les tests ; gardez `true` en production).

### Étapes de la première ingestion

1. Renseignez le nom du compartiment source et déployez. Les valeurs à fixer sont les mêmes 4 que pour l'archivage (`AccessPointAlias`, `AccessPointArn`, `ArchiveBucketName`, `NotificationEmail`), plus `IngestSourceBucketName` pour l'ingestion. L'ingestion utilise aussi le compartiment `ArchiveBucketName` et y écrit la liste à ingérer et le fichier de résultat sous `manifests/`. Dans `samconfig.toml`, remplacez la ligne `"IngestSourceBucketName=\"\""` par `"IngestSourceBucketName=<nom du compartiment source>"`.
   - Si la pile n'existe pas encore : suivez les étapes 1 à 4 de [Premier dry run](#premier-dry-run).
   - Si vous avez déjà déployé pour l'archivage : vérifiez qu'aucune ingestion n'est en cours, puis exécutez `sam build && sam deploy`. Dans le change set, vérifiez qu'aucun compartiment, table de registre ni clé KMS n'est remplacé ([Paramètres à ne pas modifier après le déploiement](#paramètres-à-ne-pas-modifier-après-le-déploiement)).
   Après le déploiement, notez `IngestStateMachineArn` dans les sorties de la pile.
   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. Si vous avez attaché une politique à l'Access Point, régénérez-la et attachez-la de façon à inclure les rôles d'ingestion ([Stratégie d'Access Point à attacher après le déploiement](#stratégie-daccess-point-à-attacher-après-le-déploiement)). Les enregistrements de ce README ne permettent pas de savoir si l'ingestion passe sans politique.
3. Lancez l'ingestion. Vous choisissez `runId` ; une valeur déjà utilisée est une erreur d'entrée. Mettez `maxFiles` à 5 (100 par défaut). `prefix` est le préfixe de clé dans le compartiment source et `targetPrefix` la destination sur l'Access Point. La clé de destination est `<targetPrefix><clé d'origine>`. `requestedBy` est obligatoire quand `RequireSeparateApprover=true` (facultatif avec `false`).
   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder with the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. Approuvez. L'objet du message de demande d'approbation est `Approval needed: ingest run ingest-trial-001`. Avant l'approbation, vous pouvez lire la liste à ingérer (`manifests/ingest-trial-001.json`) dans le compartiment d'archivage. Les opérations d'approbation et de refus sont les mêmes que pour l'archivage ([Commandes d'approbation](#commandes-dapprobation) ; le jeton est dans `/<stack>/approvals/ingest-trial-001`). Si vous voulez seulement voir la liste sans rien copier, refusez.
5. Vérifiez le résultat. Si l'exécution est `SUCCEEDED` et que `outcome` du fichier de résultat vaut `COMPLETED`, tous les éléments sont `INGEST_VERIFIED` (la destination a été relue et le contrôle d'intégrité est passé) ou `EXISTS` (la même clé existait déjà sur l'Access Point et n'a pas été écrasée).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```
   | `outcome` | Signification |
   |---|---|
   | `COMPLETED` | Tous les éléments sont `INGEST_VERIFIED` ou `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | Des éléments restent non copiés ou non conformes (`INGEST_MISMATCH`, `FAILED`, approbation expirée, etc.). Les fichiers `INGEST_MISMATCH` restent sur l'Access Point. Lisez l'état et la raison dans le registre |
   | `REJECTED_OR_TIMED_OUT` | L'approbation a été refusée ou a expiré. Rien n'a été copié |
   Je n'ai pas exécuté la seconde commande (`list-objects-v2`) pour ce README.

### Nettoyage après la première ingestion

Les fichiers ingérés restent sur le volume. Ce code ne retire rien lors de l'ingestion. Si vous n'en avez plus besoin, retirez-les par vos opérations de fichiers habituelles. La liste, le résultat et les éléments du registre (`direction: INGEST`) restent dans le compartiment d'archivage et le registre. Décidez de leur durée de conservation à la ligne « décision de conservation » de [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production).

### Ingestion en production

Une fois la première ingestion réussie, passez en revue les lignes de [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production) dont la cible est « ingestion » ou « commun » avant d'ingérer dans un volume de production. L'entrée a la même forme qu'à la première exécution (étape 3), avec un nouveau `runId`. Ce qui change par rapport à la première exécution :

- Séparez la personne qui lance de celle qui approuve. Gardez `RequireSeparateApprover` à `true` (valeur par défaut).
- Configurez d'abord les permissions (l'ACL sur un volume de style NTFS, le propriétaire sur un volume de style UNIX) et l'audit du répertoire parent de la destination ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)). Si l'ACL du répertoire parent n'inclut pas l'utilisateur de l'Access Point, l'ingestion se termine par `AccessDenied` et ne crée rien.
- Pour ingérer des objets S3 Glacier Flexible Retrieval ou S3 Glacier Deep Archive, réglez `ApprovalValidityHours` (24 par défaut) au-dessus de l'attente de récupération. Si l'attente est longue, l'approbation expire et ce code ne copie pas le fichier (`NOT_APPROVED`, raison `APPROVAL_EXPIRED`). Le choix de la valeur est décrit dans [Justifications des choix et avertissements](#justifications-des-choix-et-avertissements).
- Remplacez `maxFiles` (5 à la première exécution) par le nombre de fichiers à ingérer (100 par défaut).

## Difficultés de la première exécution

Ce sont les difficultés rencontrées lors du premier dry run et de la première ingestion. Certaines dépendent de l'environnement (les 5 premières rubriques), d'autres sont propres à l'ingestion (2 rubriques), et une vaut à la fois pour le retrait de l'archivage et pour l'ingestion (la dernière). Les échecs absents d'ici sont dans [Traitement des incidents](#traitement-des-incidents).

### Installer Python et `boto3`

`tools/verify_approval_chain.py` importe `boto3` : installez-le dans le Python qui exécute l'outil avec `python3 -m pip install boto3`. Sur macOS avec le Python de Homebrew, `pip install` est refusé à cause de PEP 668 (la règle qui marque le Python du système comme géré en externe). Créez un environnement virtuel (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) et exécutez `.venv/bin/python tools/verify_approval_chain.py ...` (2026-12-08 : avec le Python 3.15 de Homebrew, l'absence de `boto3` donne `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` n'importe que `argparse`, `json` et `sys` de la bibliothèque standard.

### Version de Python et `sam build`

Le runtime Lambda est `python3.13` (`Globals` dans `template.yaml`). Je n'ai pas vérifié quelles versions locales de Python conviennent à `sam build`. Sans Python 3.13, exécutez `sam build --use-container` pour construire dans un conteneur (Docker requis ; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), vérifié le 2026-12-08).

### Pile terminée en `ROLLBACK_COMPLETE`

Lisez la raison de l'échec avec `aws cloudformation describe-stack-events --stack-name <stack>`, supprimez la pile, corrigez la cause et relancez les étapes.

### Jeton SSO expiré pendant `sam deploy`

Avec un profil IAM Identity Center (SSO), `sam deploy` peut se terminer par `Error when retrieving token from sso: Token has expired and refresh failed` (SAM CLI 1.169.0, une fois ; `aws sts get-caller-identity` réussissait au même moment). Cela est passé après avoir exporté des identifiants à court terme dans des variables d'environnement.

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### Relancer sans réutiliser les paramètres d'un essai précédent

Le `cp` de l'étape 1 écrase un `samconfig.toml` existant. Si le répertoire du code contient déjà un `samconfig.toml` et un `.aws-sam/` d'un essai précédent et que vous ne voulez pas les réutiliser, indiquez d'autres emplacements avec `sam build --build-dir <répertoire> --cache-dir <répertoire>` et `sam deploy --config-file <fichier>` (2026-12-09, passé sans modifier les fichiers du dépôt, une fois ; je n'ai pas vérifié comment indiquer le modèle à `sam deploy` quand la sortie de `sam build` change).

### L'ingestion se termine par `AccessDenied` et ne crée rien

Sur un volume de style NTFS, si l'ACL du répertoire parent de la destination n'inclut pas l'utilisateur de l'Access Point (ni son groupe), `CopyObject` est refusé avec `AccessDenied` et ne crée ni fichier ni répertoire (refusé 6/6 sur un SVM en groupe de travail et 7/7 sur un SVM joint à AD). Lisez l'ACL du parent avec `icacls` ou l'API REST d'ONTAP, ajoutez une ACE avec la permission de modification, puis ingérez de nouveau ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés), [Traitement des incidents](#traitement-des-incidents)).

### L'ingestion depuis un compartiment SSE-KMS échoue pour tous les fichiers

Ajoutez `kms:Decrypt` sur cette clé à `IngestFunctionRole` et à `IngestStateMachineRole` ([Prérequis de l'ingestion](#prérequis-de-lingestion)).

### Votre propre approbation donne `APPROVAL_REFUSED`

`RequireSeparateApprover` vaut `true` par défaut, et une approbation par le même principal que celui qui a lancé l'exécution est refusée. Cela vaut aussi pour une exécution d'archivage qui retire les originaux (`dryRun=false`) ; un dry run n'effectue pas ce contrôle. Si une seule personne teste, mettez `RequireSeparateApprover=false` uniquement sur la pile d'essai (pour les tests ; gardez `true` en production).
## Choix des paramètres

`template.yaml` compte 37 paramètres. Décidez-les dans l'ordre suivant.

1. Les 4 paramètres à toujours décider (catégorie « Obligatoire », groupe 1). Le modèle n'a pas de valeur par défaut pour eux
2. Choisir les fonctionnalités à utiliser (« Paramètres à décider par fonctionnalité » ci-dessous). Pour une fonctionnalité inutilisée, laissez ses paramètres à leur valeur par défaut (vide)
3. Vérifier si les valeurs par défaut conviennent (les 17 de la catégorie « Défaut possible » ; « Conditions pour ne pas garder la valeur par défaut »)

| Catégorie | Nombre | Signification |
|---|---|---|
| Obligatoire | 4 | Pas de valeur par défaut. Vous devez saisir la valeur de votre environnement |
| Défaut possible | 17 | Le déploiement fonctionne avec la valeur par défaut. Les conditions de révision figurent dans la colonne « Comment choisir » |
| Conditionnel | 16 | À décider seulement si vous utilisez la fonctionnalité. Sinon, laissez vide (ou la valeur par défaut) |

Vous écrivez les valeurs dans `parameter_overrides` de `samconfig.toml` ([Écrire `samconfig.toml`](#écrire-samconfigtoml)). La référence pour le type, la valeur par défaut et les contraintes d'un paramètre est `Parameters` dans `template.yaml`. Les tableaux de ce README présentent ce contenu dans l'ordre où vous le décidez.

Pour savoir comment consulter et choisir chaque paramètre, voir les tableaux des groupes 1 à 10 de « Tableaux par groupe ». Quand vous déployez avec la console CloudFormation, les paramètres s'affichent dans les groupes de même numéro et de même ordre (les noms de groupes sont en anglais). L'AWS CLI et `sam deploy` n'affichent pas les groupes : les tableaux par groupe de ce README en tiennent lieu (`AWS::CloudFormation::Interface` est une clé que seule la console utilise ; [documentation AWS](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html), vérifié le 2026-12-08).

### Paramètres à décider par fonctionnalité

| Ce que vous voulez faire | Paramètres à décider | Si vous ne l'utilisez pas |
|---|---|---|
| Sélectionner par date de dernier accès (`selection=ATIME`). Enregistrer dans le registre le propriétaire, le groupe, le mode et la date de modification | `VpcId` et `SubnetIds` du groupe 8, et `OntapSecretArn`, `OntapManagementIp` et `VolumeUuid` du groupe 9 (ces 3 ensemble). Si nécessaire, `OntapVerifySsl` et `OntapPathPrefix` | Laissez-les tous vides. La sélection se fait sur la date de modification (`MTIME`) et les attributs ne sont pas enregistrés |
| Traiter les fichiers au-delà de `LargeFileThresholdBytes` (5 GiB par défaut) | `FargateImageUri` du groupe 10, et `VpcId` et `SubnetIds` du groupe 8. Si nécessaire, `FargateAssignPublicIp`, `FargateCpu`, `FargateMemory` et `FargateTimeoutSeconds` | Laissez `FargateImageUri` vide. Les fichiers au-dessus du seuil sont exclus et comptés dans `skipped` du résultat |
| Ingérer d'un compartiment S3 vers le volume | `IngestSourceBucketName` du groupe 7 | Laissez vide. La machine d'état d'ingestion n'est pas créée |
| Avoir deux copies | `SecondCopyBucketName` du groupe 2 | Laissez vide. Après la suppression, l'objet du compartiment d'archivage est l'unique copie |
| Chiffrer le compartiment d'archivage avec KMS | `ArchiveBucketKmsKeyArn` du groupe 2 | Laissez vide. Le chiffrement est SSE-S3 |
| Faire vérifier les enregistrements d'approbation signés par un principal autre que la fonction `delete` | `AuditPrincipalArn` du groupe 4 (quand `ApprovalSigning=true`) | Laissez vide |

### Tableaux par groupe

La colonne « Comment consulter » indique le chemin dans la console, ou les commandes `aws` et ONTAP. « Qui décide » désigne un rôle ; selon l'organisation, une même personne peut en cumuler plusieurs.

#### Groupe 1 : les 4 paramètres à toujours décider (Access Point et destinataire des notifications)

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | Obligatoire | String, aucune | AllowedPattern : `^[a-z0-9-]+-ext-s3alias$` | Console : dans l'écran FSx for ONTAP, ouvrez le volume concerné depuis « Volumes », choisissez « S3 » et ouvrez l'Access Point ([Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html), consulté le 2026-12-08). CLI : `aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | Ce n'est pas une valeur à choisir : collez en entier, jusqu'à la fin, l'alias (`<nom>-<aléatoire>-ext-s3alias`) de l'Access Point attaché au volume source de l'archivage. Il y a trois conditions. `State` est `AVAILABLE`. L'origine réseau est `Internet`. L'utilisateur du système de fichiers peut lire et supprimer les fichiers concernés (non modifiable après la création). Pour ingérer vers l'Access Point d'un utilisateur WINDOWS, placez cet utilisateur (ou son groupe) dans l'ACL du répertoire parent de destination ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)). La commande de vérification et ses justifications figurent sous `AccessPointAlias` dans « Justifications des choix et avertissements » | Administrateur du stockage. `AccessPointArn` (une autre écriture du même Access Point), `ArchiveBucketName` (même Région) |
| `AccessPointArn` | Obligatoire | String, aucune | AllowedPattern : `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | `Arn` (`S3AccessPoint.ResourceARN`) de la commande de la ligne `AccessPointAlias` | L'ARN du même Access Point (`arn:aws:s3:<Région>:<12 chiffres>:accesspoint/<nom>`). IAM a besoin des deux formes ; si vous ne passez que l'alias, le déploiement réussit mais l'exécution est refusée | Administrateur du stockage. `AccessPointAlias` |
| `ArchiveBucketName` | Obligatoire | String, aucune | AllowedPattern : `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | Ce n'est pas une valeur à consulter, mais un nouveau nom à attribuer. Vérifiez qu'il n'est pas utilisé avec `aws s3api head-bucket --bucket <nom>` (404 : le nom n'est pas utilisé. 403 : un compartiment de ce nom existe et vous n'y avez pas accès). Règles de nommage : [General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html) (consulté le 2026-12-08) | Nom du nouveau compartiment que la pile crée (avec un nom existant, le déploiement échoue). Le nom est unique dans tous les comptes et toutes les Régions de la même partition. Il comporte 3 à 63 caractères (minuscules, chiffres, points, traits d'union) ; un nom se terminant par `-s3alias` est réservé aux alias d'Access Point et ne peut pas être utilisé. Il est créé dans la même Région que l'Access Point. Le compartiment subsiste après la suppression de la pile (`DeletionPolicy: Retain`) ; choisissez le nom après avoir fixé la convention de nommage de votre organisation et la durée de conservation | Administrateur d'infrastructure. `AccessPointArn`, `ArchivePrefix`, `SecondCopyBucketName`, `IngestSourceBucketName` |
| `NotificationEmail` | Obligatoire | String, aucune | AllowedPattern : `^[^@\s]+@[^@\s]+\.[^@\s]+$` ; MaxLength 254 | Ce n'est pas une valeur à consulter. Utilisez une adresse que toutes les personnes qui approuvent peuvent recevoir (une liste de diffusion) | Destinataire des demandes d'approbation et des résultats d'exécution. L'abonnement e-mail SNS n'est actif qu'une fois que le destinataire a cliqué sur le lien de confirmation, et un abonnement non confirmé est supprimé au bout de 48 heures ([Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html), consulté le 2026-12-08). La pile crée un seul abonnement. Pour notifier plusieurs personnes, ajoutez des abonnements après le déploiement. Avec une adresse personnelle, personne ne remarque les demandes d'approbation quand cette personne est absente | Organisation des approbateurs. `ApprovalTimeoutHours`, `ApprovalAlarmHours` |

#### Groupe 2 : compartiment d'archivage et seconde copie

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | Défaut possible | String, `data/` | AllowedPattern : `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | Ce n'est pas une valeur à consulter | Emplacement dans le compartiment. Utilisez un ou plusieurs segments de chemin se terminant par `/` (par exemple `data/`, `archive/2026/`). Ne le laissez pas vide. IAM autorise la lecture de `<ArchivePrefix>*` : s'il est vide, l'autorisation s'étend à tout le compartiment, manifestes compris, et sans `/`, `data` correspond aussi à `database/`. La clé enregistrée est `<ArchivePrefix><runId>/<clé d'origine>` | Administrateur d'infrastructure. `ArchiveBucketName` |
| `EnableArchiveVersioning` | Défaut possible | String, `false` | AllowedValues : true, false | Ce n'est pas une valeur à consulter | Avec `false`, écraser une même clé revient à supprimer l'objet précédent, et dans une classe qui a une durée de stockage minimale, des frais de suppression anticipée peuvent s'appliquer. Comme la clé contient `runId`, une exécution normale n'écrase pas la même clé. Choisissez `true` si vous voulez conserver les versions pour pouvoir revenir après un écrasement par erreur. Le volume stocké augmente, et les versions peuvent aussi être supprimées par qui en a l'autorisation : ce n'est pas un substitut à Object Lock. Avec `false`, le modèle place le versionnement à l'état `Suspended` (suspendu) et non à l'état « jamais activé » (`aws s3api get-bucket-versioning` renvoie `Suspended`). Dans cet état, un appel à `DeleteObject` pose un marqueur de suppression dont l'ID de version est `null`, et la clé n'est plus lisible. Contrairement au marqueur de suppression avec `true`, la version précédente ne subsiste pas (2026-12-08, une fois : retour `Suspended` constaté et, dans la liste après la suppression, seul le marqueur de suppression `null` visible ; non essayé avec un écrasement). Pour conserver les versions, utilisez `true` | Responsable de la sécurité et administrateur d'infrastructure. `ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | Conditionnel | String, vide (SSE-S3) | AllowedPattern : `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<alias> --query KeyMetadata.Arn --output text` ([KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html), consulté le 2026-12-08). Une clé de la même Région que le compartiment | Vide : SSE-S3 ; renseigné : SSE-KMS. Indiquez-le si vous voulez auditer l'usage de la clé, rendre les données illisibles en désactivant la clé, ou si la politique de l'organisation exige KMS. Passez l'ARN de la clé (`key/<ID>`), pas un alias (la déclaration IAM désigne la clé par son ARN). Le coût mensuel de la clé et les requêtes KMS sont facturés. Vérifiez le tarif par Région et par date sur [Tarification d'AWS KMS](https://aws.amazon.com/kms/pricing/) | Responsable de la sécurité. `EnableArchiveVersioning`, `IngestSourceBucketName` (distinct du KMS du compartiment source de l'ingestion) |
| `SecondCopyBucketName` | Conditionnel | String, vide (non créé) | AllowedPattern : `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"` ; pour la Région, `aws s3api get-bucket-location --bucket <nom>` | Vide : après la suppression, la copie unique est celle du compartiment d'archivage (la notification d'approbation l'indique). Renseigné : le pattern copie aussi vers un autre compartiment existant de la même Région et applique la même vérification. Une autre Région n'est pas possible (la copie directe d'un Access Point vers un compartiment d'une autre Région a donné `AccessDenied` ; voir « Contraintes et points non vérifiés »). Ne l'indiquez que si vous devez avoir deux copies contre une panne ou une suppression accidentelle. Créez le compartiment à l'avance (la pile ne le crée pas) | Propriétaire des données et responsable de la sécurité. `ArchiveBucketName` (en faire un compartiment distinct) |

#### Groupe 3 : conditions de sélection des fichiers

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | Défaut possible | Number, `131072` (128 KiB) | 0 ou plus | Ce n'est pas une valeur à consulter. Pour savoir s'il y a de petits fichiers dans le volume, utilisez sur l'hôte qui le monte, par exemple, `find <point de montage> -type f -size -128k -print -quit` | Les fichiers plus petits ne sont pas sélectionnés. S3 Standard-IA, S3 One Zone-IA et S3 Glacier Instant Retrieval facturent au minimum 128 Ko par objet, et S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive ajoutent 40 Ko de métadonnées par objet ([Comparaison des classes de stockage S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)). Sur un volume qui contient beaucoup de petits fichiers, nombre de fichiers × 40 Ko peut dépasser la taille réelle des données. Vous pouvez l'abaisser à chaque exécution avec l'entrée de lancement `minSizeBytes` | Propriétaire des données. `storageClass` (entrée de lancement) |
| `ExcludePatterns` | Défaut possible | CommaDelimitedList, 16 motifs (images disque de VM, données et journaux de bases de données, métadonnées de données tabulaires ; texte complet dans `template.yaml`) | Aucune | Sur l'hôte qui monte le volume, recherchez par extension les types de fichiers présents (par exemple `find <point de montage> -type f -name '*.parquet' -print -quit`). Demandez aux responsables des applications quelle application garde ouvert quel répertoire | La valeur par défaut est un point de départ, pas une liste complète. Ajoutez, selon votre environnement, les types de fichiers qui restent ouverts en écriture et ceux dont le sens dépend d'autres fichiers (par exemple `*.parquet`). **Si vous renseignez ce paramètre de la pile, la liste par défaut est remplacée** (rien n'est ajouté). Vous ne pouvez le laisser vide que si le volume ne contient aucun fichier de ce type. La façon d'ajouter figure sous `ExcludePatterns` dans « Justifications des choix et avertissements » | Propriétaire des données et responsables des applications. `ExcludePrefixes` |
| `ExcludePrefixes` | Défaut possible | CommaDelimitedList, vide | Aucune | Demandez au propriétaire des données et au service juridique la liste des dossiers à ne pas toucher (conservation légale, audit, litige, etc.) | Séparez par des virgules les préfixes des dossiers à ne pas toucher (par exemple `legal-hold/`). La valeur de la pile s'applique toujours, et l'entrée de lancement ne peut qu'en ajouter, pas en retirer. Savoir si des données relèvent d'une conservation légale est une décision juridique de l'utilisateur, que ce pattern ne remplace pas. S'il y a des données concernées, ne laissez pas ce paramètre vide | Propriétaire des données. `ExcludePatterns` |
| `LargeFileThresholdBytes` | Défaut possible | Number, `5368709120` (5 GiB) | 1048576 à 5368709120 | Ce n'est pas une valeur à consulter. Estimez la vitesse de lecture de Lambda en lançant une fois un `dryRun=true` avec un petit `maxFiles` et en vous servant de la durée de la fonction `record` | Les fichiers au-dessus de cette valeur sont traités par Fargate. Si `FargateImageUri` est vide, ils sont exclus et comptés dans `skipped`. La valeur par défaut est la limite d'un seul `CopyObject`. Lambda est interrompue au bout de 15 minutes : si la vitesse de lecture d'un flux × 900 secondes est inférieure à cette valeur, abaissez-la (une mesure : 5,3 Go en 69,8 secondes, soit environ 76 Mo/s). La plage va de 1 MiB à 5 GiB | Administrateur d'infrastructure. `FargateImageUri`, `FargateCpu`, `FargateMemory` |

#### Groupe 4 : approbation et séparation des tâches

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | Défaut possible | String, `true` | AllowedValues : true, false | Ce n'est pas une valeur à consulter | Avec `true`, une exécution qui supprime exige l'ARN de la personne qui la lance (`requestedBy`) et refuse l'approbation si l'approbateur est le même principal. Gardez `true` en production. `false` sert à la vérification et autorise l'auto-approbation par la personne qui lance. La valeur est une déclaration de l'appelant ; vérifiez le principal réel dans CloudTrail. La séparation des tâches n'existe que si les rôles IAM de lancement et d'approbation sont distincts | Responsable de la sécurité. `ApprovalSigning`, `requestedBy` (entrée de lancement) |
| `ApprovalSigning` | Défaut possible | String, `true` | AllowedValues : true, false | Ce n'est pas une valeur à consulter | Avec `true`, chaque approbation est signée avec une clé asymétrique KMS et vérifiée avant la suppression. Une modification du registre ou du manifeste est détectée avant la suppression. Le coût comprend une clé et les requêtes `Sign` et `Verify` (vérifiez le tarif sur [Tarification d'AWS KMS](https://aws.amazon.com/kms/pricing/)). Avec `false`, aucune clé n'est créée et une falsification des enregistrements d'approbation n'est pas détectée. C'est à l'organisation de décider si `false` est acceptable en production. La clé de signature subsiste après la suppression de la pile et son coût mensuel continue ([Conservation de la clé de signature](#conservation-de-la-clé-de-signature)). Si vous passez de `true` à `false` puis à `true`, une nouvelle clé de signature est créée et toutes les ingestions approuvées avant le changement ont été refusées avec `APPROVAL_SIGNATURE_INVALID` (2026-12-08, 10 fichiers au total sur 2 exécutions). Changez la valeur quand aucune exécution n'attend l'approbation, et refaites l'approbation des ingestions et suppressions approuvées mais non exécutées ([Conservation de la clé de signature](#conservation-de-la-clé-de-signature)) | Responsable de la sécurité. `AuditPrincipalArn`, `RequireSeparateApprover` |
| `AuditPrincipalArn` | Conditionnel | String, vide (seul le rôle de la fonction delete peut vérifier) | AllowedPattern : `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <nom> --query Role.Arn --output text` | ARN du rôle IAM (ou de l'utilisateur) d'audit qui exécute `tools/verify_approval_chain.py`. Seuls `kms:Verify` et `kms:GetPublicKey` sont autorisés ; `kms:Sign` n'est pas accordé. Ne passez pas l'ARN d'une session assumed-role. La stratégie de clé désigne cet ARN par son nom ; créez donc le rôle avant le déploiement ([Exemple de rôle d'approbateur et de rôle de personne qui lance](#exemple-de-rôle-dapprobateur-et-de-rôle-de-personne-qui-lance)). Ignoré si `ApprovalSigning=false` | Responsable de l'audit. `ApprovalSigning` |
| `ApprovalTimeoutHours` | Défaut possible | Number, `72` | 1 à 720 | Demandez aux approbateurs sous quel délai ils peuvent répondre | Plage de 1 à 720. Si l'attente d'approbation dépasse cette durée, l'exécution se termine avec `States.Timeout` et rien n'est supprimé (confirmé avec 1 heure). Choisissez une valeur longue si l'exploitation traverse des jours fériés consécutifs, courte si la décision se prend dans la journée | Organisation des approbateurs. `ApprovalAlarmHours` (doit être inférieur à cette valeur), `NotificationEmail` |
| `ApprovalValidityHours` | Défaut possible | Number, `24` | 1 à 720 | Estimez la durée de la suppression après l'approbation à partir du nombre de fichiers et de `MapConcurrency` (pour une exécution de 1 000 fichiers de 256 KiB, 69 min 10 s au total avec `MapConcurrency=1` et 7 min 7 s avec 10, attente d'approbation comprise, une mesure chacune) | Plage de 1 à 720. Durée acceptable entre l'approbation et la fin de la suppression. Si elle est courte, l'approbation expire avant la fin de la suppression, le reste repasse à `VERIFIED` et exige une nouvelle approbation. Si elle est longue, les éléments approuvés restent valides plus longtemps quand vous arrêtez l'exécution après l'approbation. Pour l'ingestion, l'attente de la restauration S3 Glacier est aussi comprise dans cette durée. La valeur par défaut de 24 ne suffit pas pour `Bulk` de S3 Glacier Deep Archive. Pour `Standard` de S3 Glacier Flexible Retrieval, 5 fichiers ingérés avec `MapConcurrency=5` ont terminé leur récupération en 3 h 1 min à 3 h 11 min, et l'exécution entière a duré 3 h 30 min 26 s. Avec `ApprovalValidityHours=1`, 5/5 sont passés en `APPROVAL_EXPIRED`, et avec 24, 5/5 en `INGEST_VERIFIED` (2026-12-09, une fois chacun). Avec `Bulk` de S3 Glacier Deep Archive, `ApprovalValidityHours=72` et `MapConcurrency=5`, l'exécution a duré 36 h 31 min 36 s et s'est terminée avec 5/5 `INGEST_VERIFIED`. Une suite de 5 fichiers avec `Standard` de S3 Glacier Flexible Retrieval a duré 17 h 31 min 14 s avec `MapConcurrency=1` et 24 (2026-12-10, une exécution chacune ; [Résultats des vérifications complémentaires](#résultats-des-vérifications-complémentaires)). Pour une ingestion avec une récupération de niveau `Standard` ou plus lent, choisissez une valeur supérieure à la durée de la récupération augmentée du retard de `RestorePollMinutes`. Cette base est une observation par configuration dans un seul environnement, pas une règle générale ([Ingestion](#ingestion)). La justification figure sous `ApprovalValidityHours` dans « Justifications des choix et avertissements » | Responsable de la sécurité et responsable de l'exploitation. `MapConcurrency`, `ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | Défaut possible | Number, `24` | 1 à 720 | Ce n'est pas une valeur à consulter | Plage de 1 à 720. Si une demande d'approbation attend une réponse plus longtemps que cette durée, `ApprovalPendingAlarm` se déclenche. Choisissez une valeur inférieure à `ApprovalTimeoutHours` (si elle est supérieure, l'exécution se termine par expiration avant l'alarme). La mesure a lieu toutes les 15 minutes : même en dessous d'une heure, la réaction n'a lieu que par paliers de 15 minutes | Responsable de l'exploitation. `ApprovalTimeoutHours`, `NotificationEmail` |

#### Groupe 5 : parallélisme et attente de la restauration

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `MapConcurrency` | Défaut possible | Number, `1` | 1 à 1000 | Pendant l'exécution, observez les métriques CloudWatch du système de fichiers `DataReadBytes` et `NetworkThroughputUtilization`, ainsi que la latence des clients applicatifs | Nombre de fichiers traités en même temps, utilisé à la fois pour l'archivage et la restauration. Chaque fichier est lu deux fois et le même volume sert aussi les lectures et écritures de l'activité, d'où la valeur par défaut de 1. Avant de l'augmenter, mesurez l'impact sur l'activité. Les valeurs mesurées et le comportement quand la limite de simultanéité Lambda est atteinte figurent sous `MapConcurrency` dans « Justifications des choix et avertissements » et dans [Choix du parallélisme](#choix-du-parallélisme). Pour une ingestion qui utilise une récupération S3 Glacier de niveau `Standard` ou plus lent, avec la valeur 1 l'attente se fait fichier par fichier (une suite de 5 fichiers a duré 17 h 31 min 14 s ; voir [Ingestion](#ingestion)). En l'augmentant, les demandes de récupération partent ensemble (avec `MapConcurrency=5`, 5 demandes sont parties en 2 s et se sont terminées en 3 h 1 min à 3 h 11 min ; 2026-12-09, une fois dans chacune de 2 piles). Le lien avec la durée de validité de l'approbation figure dans la ligne `ApprovalValidityHours` | Responsable de l'exploitation et administrateur du stockage. `ApprovalValidityHours`, `RestorePollMinutes` |
| `RestorePollMinutes` | Défaut possible | Number, `30` | 1 à 720 | Selon AWS : pour S3 Glacier Flexible Retrieval, `Expedited` prend 1 à 5 minutes, `Standard` 3 à 5 heures, `Bulk` 5 à 12 heures. Pour S3 Glacier Deep Archive, `Standard` prend jusqu'à 12 heures et `Bulk` jusqu'à 48 heures ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consulté le 2026-12-08) | Plage de 1 à 720. Intervalle entre deux vérifications de la fin de la récupération. S'il est court, les transitions d'état augmentent ; s'il est long, la fin est constatée plus tard. Choisissez une valeur courte pour `Expedited`, dont la récupération se termine en quelques minutes, et une valeur égale ou supérieure à la valeur par défaut pour `Standard`, `Bulk` et S3 Glacier Deep Archive, qui prennent plusieurs heures. Une valeur trop courte par rapport à `RestoreMaxWaitHours` est refusée au moment de la création et de la mise à jour de la pile (règles `Rules` du modèle, de `RestorePollMinutes1FitsRestoreMaxWaitHours` à `RestorePollMinutes7FitsRestoreMaxWaitHours` ; leur évaluation par CloudFormation lui-même n'est pas encore vérifiée). Les combinaisons refusées sont les suivantes : avec `1` minute, `RestoreMaxWaitHours` de 24 ou plus ; `2` minutes, 48 ou plus ; `3` minutes, 72 ou plus ; `4` minutes, 96 ou plus ; `5` minutes, 120 ou plus ; `6` minutes, 143 ou plus ; `7` minutes, 167 ou plus. À partir de `8` minutes, jusqu'à 168 heures sont acceptées. Avec un intervalle court pour `Expedited`, diminuez aussi `RestoreMaxWaitHours` (exemple : `RestorePollMinutes=1` et `RestoreMaxWaitHours=6`). Sur une pile sans `Rules`, la mise à jour passe et la première restauration (`select` de `restore`) échoue avec `InvalidConfiguration`. Le 2026-12-08, j'ai vérifié une fois avec `RestorePollMinutes=1` et `RestoreMaxWaitHours=72` : l'exécution a échoué 1 seconde après son début (`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`). Le refus à l'exécution (`select` de `restore` et `ingest`) subsiste séparément de `Rules` ([valeur minimale qui tient dans la limite de l'historique](#intervalle-dattente-de-la-restauration)). Les temps d'attente mesurés figurent sous `RestorePollMinutes` dans « Justifications des choix et avertissements » | Responsable de l'exploitation. `RestoreMaxWaitHours`, `tier` (entrée de la restauration) |
| `RestoreMaxWaitHours` | Défaut possible | Number, `72` | 1 à 168 | Vérifiez la durée de récupération de la classe de stockage et du `tier` utilisés dans [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html) (consulté le 2026-12-08) | Plage de 1 à 168. Durée maximale d'attente ; les éléments qui la dépassent sont signalés `RESTORE_TIMEOUT`. Pour S3 Glacier Deep Archive, AWS indique jusqu'à 12 heures pour `Standard` et jusqu'à 48 heures pour `Bulk` ; 72 correspond à ces 48 heures plus une marge. Vous pouvez la réduire si vous n'utilisez pas `Bulk` de Deep Archive | Responsable de l'exploitation. `RestorePollMinutes`, `storageClass` (entrée de lancement) |

#### Groupe 6 : journaux et classification des données

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `DataClassification` | Défaut possible | String, `RESTRICTED` | AllowedValues : INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | Vérifiez la classification des données d'origine dans le tableau de classification des données de votre organisation | Étiquette de classification inscrite dans le manifeste, le résultat et les enregistrements d'approbation. Le registre et le manifeste contiennent des chemins de fichiers, qui peuvent comporter des noms de personnes ou des identifiants de dossiers ; la valeur par défaut est donc `RESTRICTED`. Si la classification des données d'origine est différente, alignez-vous sur elle. Les valeurs possibles sont `INTERNAL`, `RESTRICTED`, `HIGHLY_RESTRICTED` (usage en entreprise), `CUI` et `CONFIDENTIAL` (usage dans le secteur public) (définies dans `shared/data_classification.py`). C'est à l'utilisateur de décider de la classification | Propriétaire des données. `ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | Défaut possible | Number, `90` | AllowedValues : 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | Vérifiez la politique de conservation des journaux de votre organisation | Durée de conservation en jours de tous les groupes de journaux que la pile crée. Seules les valeurs acceptées par CloudWatch Logs sont possibles (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 ; [PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html), consulté le 2026-12-08) | Responsable de l'exploitation. `StateMachineLogLevel` |
| `StateMachineLogLevel` | Défaut possible | String, `ERROR` | AllowedValues : ALL, ERROR, FATAL, OFF | Ce n'est pas une valeur à consulter | Choisissez parmi `ERROR` (échecs uniquement), `ALL` (tout), `FATAL` et `OFF`. Les données d'exécution (clés de fichiers) n'entrent dans les journaux à aucun niveau. Ne passez à `ALL` que pendant une investigation, en tenant compte du volume de journaux et de `LogRetentionInDays` | Responsable de l'exploitation. `LogRetentionInDays` |

#### Groupe 7 : processus d'ingestion (facultatif)

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | Conditionnel | String, vide (aucune ingestion créée) | AllowedPattern : `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"` ; pour la Région, `aws s3api get-bucket-location --bucket <nom>` ; pour le chiffrement, `aws s3api get-bucket-encryption --bucket <nom>` | Vide : la machine d'état d'ingestion n'est pas créée. Renseigné : seules la lecture de ce compartiment et la demande de restauration sont autorisées. `CopyObject` vers un Access Point ne fonctionne que dans la même Région, donc le compartiment source doit être dans la même Région ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), consulté le 2026-12-08). Ne désignez pas le compartiment d'archivage (la machine d'état le refuse). Pour un compartiment SSE-KMS, ajoutez `kms:Decrypt` sur cette clé à la fois à `IngestFunctionRole` et à `IngestStateMachineRole` après le déploiement. Corriger un seul rôle ne fait que déplacer l'échec à l'étape suivante (2026-12-10, [Résultats des vérifications complémentaires](#résultats-des-vérifications-complémentaires)). Après le déploiement, régénérez la stratégie de l'Access Point pour y inclure le rôle d'ingestion. Avec une ingestion vers un volume de style NTFS, le propriétaire du fichier est l'utilisateur WINDOWS de l'Access Point et l'ACL est héritée du parent de destination. Les métadonnées de l'objet d'origine, comme `file-owner`, ne sont pas répercutées sur le propriétaire ni sur l'ACL, et `reapply.sh` vise NFS (son comportement sur un volume NTFS n'a pas été mesuré). La procédure et les résultats des mesures figurent dans [Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés) | Propriétaire des données et administrateur du stockage. `ArchiveBucketName` (distinct), stratégie de l'Access Point (régénération) |

#### Groupe 8 : réseau partagé par l'API REST ONTAP et Fargate (facultatif)

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `VpcId` | Conditionnel | String, vide (ni API REST ONTAP ni Fargate créés) | AllowedPattern : `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <ID fs> --query "FileSystems[0].VpcId"` | À indiquer si vous utilisez l'API REST ONTAP ou Fargate. La valeur est unique et sert aux deux. Le point de terminaison de gestion ONTAP est joignable depuis le VPC du système de fichiers ; indiquez donc ce VPC | Administrateur d'infrastructure. `SubnetIds`, `OntapSecretArn`, `FargateImageUri` |
| `SubnetIds` | Conditionnel | CommaDelimitedList, vide | AllowedPattern : `^$\|^subnet-[0-9a-f]{8,}$` | Avec `aws fsx describe-file-systems --file-system-ids <ID fs> --query "FileSystems[0].SubnetIds"`, consultez les sous-réseaux du système de fichiers, puis, avec `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<ID sous-réseau> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"`, consultez les destinations de routage | Indiquez, séparés par des virgules, un ou plusieurs sous-réseaux du `VpcId`. La fonction de l'API REST ONTAP et la tâche Fargate utilisent les mêmes sous-réseaux. La fonction de l'API REST ONTAP a besoin, en plus du point de terminaison de gestion, d'un chemin vers Secrets Manager et S3 (une passerelle NAT ou des points de terminaison de VPC). Pour le chemin de Fargate, voir la ligne `FargateAssignPublicIp`. Si vous utilisez les deux, choisissez un sous-réseau privé avec NAT. La raison figure sous `SubnetIds` dans « Justifications des choix et avertissements » et dans [Prérequis réseau](#prérequis-réseau) | Administrateur d'infrastructure. `VpcId`, `FargateAssignPublicIp` |

#### Groupe 9 : API REST ONTAP (facultatif ; les 3 se décident ensemble)

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | Conditionnel | String, vide | AllowedPattern : `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <nom> --query ARN --output text`. Utilisez l'ARN complet, suffixe `-XXXXXX` compris ([describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html), consulté le 2026-12-08) | La valeur est un JSON `{"username": "...", "password": "..."}`. La vérification a été faite avec `fsxadmin`, l'administrateur de l'ensemble du système de fichiers ONTAP. Je n'ai pas mesuré si un rôle REST en lecture seule suffit. Si vous renseignez un utilisateur administrateur, présentez la raison et la portée aux approbateurs. Créez un secret par système de fichiers et indiquez dans l'étiquette (`FileSystemId`) pour quel système de fichiers il est destiné. N'envoyez pas de façon répétée une valeur dont l'authentification échoue. La raison et la façon de transmettre le mot de passe figurent sous `OntapSecretArn` dans « Justifications des choix et avertissements » | Administrateur du stockage. `OntapManagementIp`, `VolumeUuid`, `VpcId` |
| `OntapManagementIp` | Conditionnel | String, vide | AllowedPattern : `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | Console : l'onglet « Administration » des détails du système de fichiers indique le nom DNS et l'adresse IP du point de terminaison de gestion ([Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html), consulté le 2026-12-08). CLI : `aws fsx describe-file-systems --file-system-ids <ID fs> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | Adresse IPv4 ou nom DNS du point de terminaison de gestion du système de fichiers (pas celui d'un SVM). Dans le groupe de sécurité attaché aux ENI du système de fichiers, autorisez le TCP 443 depuis le groupe de sécurité de la fonction de l'API REST ONTAP (l'API REST ONTAP utilise le TCP 443 ; [Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html), consulté le 2026-12-08). L'ID du groupe de sécurité que la pile crée se trouve dans la sortie `OntapRestSecurityGroupId`. Le travail d'audit ONTAP et de relecture des ACL avec l'Access Point d'un utilisateur WINDOWS utilise le même point de terminaison de gestion, mais c'est un travail distinct des fonctions de la pile ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)) | Administrateur du stockage. `OntapSecretArn`, `VolumeUuid`, `OntapVerifySsl` |
| `VolumeUuid` | Conditionnel | String, vide | AllowedPattern : `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <ID fsvol> --query "Volumes[0].OntapConfiguration.UUID" --output text`. `ID fsvol` est le `Volume` de la commande de la ligne `AccessPointAlias`. Depuis un hôte du VPC, vous pouvez aussi l'obtenir avec l'API REST ONTAP : `GET /api/storage/volumes?name=<nom du volume>&fields=uuid` (référence : [NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)) | UUID du volume auquel l'Access Point est attaché. Ce n'est pas un ID commençant par `fsvol-`, mais une valeur hexadécimale au format 8-4-4-4-12. Si vous saisissez l'UUID d'un autre volume, le résultat de la sélection est vide et la cause est difficile à comprendre | Administrateur du stockage. `AccessPointAlias`, `OntapManagementIp` |
| `OntapPathPrefix` | Conditionnel | String, vide | Aucune | Ce n'est pas une valeur à consulter | Chemin dans le volume auquel correspond la racine de l'Access Point. Vide signifie la racine du volume, et toutes les configurations vérifiées étaient vides. Une valeur non vide n'a pas été mesurée | Administrateur du stockage. `VolumeUuid` |
| `OntapVerifySsl` | Conditionnel | String, `false` | AllowedValues : true, false | Selon AWS : l'API REST ONTAP désactive la vérification TLS ou fait confiance au lot de certificats de l'autorité de certification AWS (`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<Région>.pem`) ([Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api), consulté le 2026-12-08) | Avec `false`, les identifiants ONTAP sont envoyés sur une connexion qui n'authentifie pas l'interlocuteur (le chemin reste dans le VPC). `true` n'est pas utilisable avec le déploiement actuel (le modèle ne transmet pas le certificat à la fonction). Gardez `false` et restreignez la destination sortante de `OntapRestSecurityGroup` ainsi que les autorisations du secret. Le choix en production relève d'une décision de sécurité de l'organisation. La justification de l'impossibilité d'utiliser `true` figure sous `OntapVerifySsl` dans « Justifications des choix et avertissements » | Responsable de la sécurité. `OntapManagementIp` |

#### Groupe 10 : Fargate (facultatif)

| Nom | Catégorie | Type et valeur par défaut | Contrainte | Comment consulter | Comment choisir | Qui décide, et avec quoi décider |
|---|---|---|---|---|---|---|
| `FargateImageUri` | Conditionnel | String, vide (Fargate non créé) | AllowedPattern : `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | Image poussée : `aws ecr describe-images --repository-name <nom du dépôt> --query "imageDetails[].[imageTags,imageDigest]"`. L'URI est `<compte>.dkr.ecr.<Région>.amazonaws.com/<dépôt>:<étiquette>` ou `...@sha256:<condensat>` | Vide : Fargate n'est pas créé et les fichiers au-delà de `LargeFileThresholdBytes` sont exclus. Renseigné : ces fichiers sont traités par Fargate. Je recommande la forme `<URI du dépôt>@sha256:<condensat>` plutôt qu'une étiquette. Construisez l'image pour arm64 ([Image Fargate](#image-fargate)). La raison de cette recommandation et la façon d'obtenir le condensat figurent sous `FargateImageUri` dans « Justifications des choix et avertissements » | Administrateur d'infrastructure. `VpcId`, `SubnetIds`, `LargeFileThresholdBytes`, `FargateCpu`, `FargateMemory` |
| `FargateAssignPublicIp` | Conditionnel | String, `DISABLED` | AllowedValues : ENABLED, DISABLED | Destinations de routage du sous-réseau : `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<ID sous-réseau> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` (si la destination de `0.0.0.0/0` commence par `igw-`, le sous-réseau est public ; si elle commence par `nat-`, le trafic passe par NAT) | La tâche a besoin d'un chemin pour récupérer l'image et appeler S3 et DynamoDB (selon AWS : la récupération de l'image exige un chemin vers Internet ou un point de terminaison de VPC ECR ; [task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html), consulté le 2026-12-08). `ENABLED` attribue une adresse IP publique dans un sous-réseau public. `DISABLED` passe par une passerelle NAT dans un sous-réseau privé. Une configuration fermée avec seulement des points de terminaison de VPC n'a pas été vérifiée avec ce pattern | Administrateur d'infrastructure et responsable de la sécurité. `SubnetIds`, `FargateImageUri` |
| `FargateCpu` | Conditionnel | String, `2048` | AllowedValues : 1024, 2048, 4096, 8192, 16384 | Ce n'est pas une valeur à consulter | Choisissez parmi `1024`, `2048`, `4096`, `8192` et `16384`. La configuration mesurée est 2048 (2 vCPU) avec `FargateMemory=8192` (arm64), sur des fichiers de 5,5 GiB et de 51 GiB. Je n'ai pas de mesure qui justifie de la changer | Administrateur d'infrastructure. `FargateMemory` |
| `FargateMemory` | Conditionnel | String, `8192` | AllowedPattern : `^[0-9]{4,6}$` | Ce n'est pas une valeur à consulter | Entier en MiB. Les combinaisons avec `FargateCpu` sont fixées par le tableau d'ECS : 1024 va de 2048 à 8192 (par pas de 1024), 2048 de 4096 à 16384 (pas de 1024), 4096 de 8192 à 30720 (pas de 1024), 8192 de 16384 à 61440 (pas de 4096), 16384 de 32768 à 122880 (pas de 8192). Si la combinaison ne convient pas, la création de la TaskDefinition est refusée ([Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html), consulté le 2026-12-08) | Administrateur d'infrastructure. `FargateCpu` |
| `FargateTimeoutSeconds` | Conditionnel | Number, `7200` | 300 à 86400 | Mesurez la durée du plus gros fichier (le calcul de hachage et la copie d'un fichier de 51 GiB, sur Fargate avec 2 vCPU et 8 GiB, ont pris 13 minutes entre le début et la demande d'approbation) | Plage de 300 à 86400. Limite d'une tâche Fargate (calcul de hachage et copie d'un fichier, ou restauration et vérification). Choisissez un multiple de la durée du plus gros fichier. Une expiration est reprise par une nouvelle tentative | Responsable de l'exploitation. `LargeFileThresholdBytes`, `FargateCpu` |

### Justifications des choix et avertissements

Justifications et avertissements qui ne tiennent pas dans la colonne « Comment choisir » des tableaux par groupe. Ils sont classés par élément portant le même nom que la ligne du tableau.

- `AccessPointAlias` : vérifiez l'origine réseau avec `aws s3control get-access-point --account-id <12 chiffres> --name <nom> --query NetworkOrigin`. Un Access Point d'origine VPC refuse les requêtes qui ne passent pas par le point de terminaison de VPC de ce VPC ; une fonction qui s'exécute hors du VPC ne passe donc pas ([Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html), consulté le 2026-12-08). L'utilisateur du système de fichiers ne peut pas être modifié après la création. Le choix est décrit dans [Utilisateur du système de fichiers de l'Access Point](#utilisateur-du-système-de-fichiers-de-laccess-point)
- `ExcludePatterns` : si vous n'en écrivez qu'un, la protection des images disque de VM et des fichiers de bases de données saute. Pour en ajouter, écrivez-les à la suite de toute la liste par défaut de `template.yaml`, ou utilisez l'entrée de lancement `excludePatterns` (qui ne permet que d'ajouter). Le séparateur est la virgule ; un nom qui contient une virgule ne peut pas être écrit
- `ApprovalValidityHours` : pour l'ingestion, l'approbation est revérifiée quand la récupération est terminée. Si l'attente de la restauration est longue, l'approbation expire et le fichier n'est pas copié (`NOT_APPROVED`, motif `APPROVAL_EXPIRED`). Selon AWS, `Bulk` de S3 Glacier Deep Archive prend jusqu'à 48 heures et `Standard` jusqu'à 12 heures ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consulté le 2026-12-08). La valeur par défaut du `tier` d'ingestion est `Bulk` ; fixez donc `ApprovalValidityHours` à plus de 48 (par exemple 72), ou utilisez le `tier` d'ingestion `Standard`. L'indication d'AWS correspond aux durées habituelles (`Bulk` : habituellement jusqu'à 48 heures ; `Standard` : habituellement jusqu'à 12 heures) et non à une garantie de limite supérieure. Cette valeur est un paramètre partagé, aussi utilisé pour la durée de validité de la suppression d'archivage : l'augmenter allonge aussi la durée pendant laquelle des éléments approuvés restent valides si vous arrêtez l'exécution après l'approbation. Les éléments refusés restent dans `approvalExpired` du JSON de résultat et dans `notCopiedReason=APPROVAL_EXPIRED` du registre. Les frais de récupération sont déjà payés ; augmentez donc `ApprovalValidityHours` et relancez l'ingestion. Pour `Standard` de S3 Glacier Flexible Retrieval, 5 objets de 256 KiB ingérés avec `MapConcurrency=5` et `RestorePollMinutes=30` ont mis de 3 h 1 min à 3 h 11 min entre la demande de récupération et la fin (2026-12-09, ap-northeast-1, une fois dans chacune de 2 piles ; AWS indique 3 à 5 heures. [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consulté le 2026-12-08). L'exécution s'aperçoit de la fin lors du contrôle toutes les 30 minutes, au plus 28 min 34 s après la fin de la récupération. De l'approbation à la fin de l'exécution, il s'est écoulé 3 h 30 min 26 s, et avec `ApprovalValidityHours=1` on a obtenu 5/5 `APPROVAL_EXPIRED`, avec 24 on a obtenu 5/5 `INGEST_VERIFIED`. Les frais de la récupération sont déjà payés même en cas d'expiration. Pour une ingestion avec une récupération de niveau `Standard` ou plus lent, réglez `ApprovalValidityHours` plus long que la durée de la récupération augmentée du retard de `RestorePollMinutes`. Une suite de 5 fichiers avec `MapConcurrency=1` a duré 17 h 31 min 14 s au total, est restée dans `ApprovalValidityHours=24` et s'est terminée avec 5/5 `INGEST_VERIFIED`. Avec S3 Glacier Deep Archive, `MapConcurrency=5` et `ApprovalValidityHours=72`, `Standard` a duré 8 h 30 min 35 s et `Bulk` 36 h 31 min 36 s, tous deux avec 5/5 `INGEST_VERIFIED` (2026-12-10, une exécution chacun ; [Résultats des vérifications complémentaires](#résultats-des-vérifications-complémentaires)). La base des valeurs est une observation par configuration dans un seul environnement, pas une règle générale
- `MapConcurrency` : sur un système de fichiers de 128 Mo/s, en traitant 4 fichiers de 2 GiB tout en lisant 4 KiB depuis un autre client NFS sur le même volume, la latence de cette lecture a été de 554 ms au p99 avec `MapConcurrency=4` et de 2,7 ms au p99 avec 1 (une mesure chacune). Avec beaucoup de fichiers de 256 KiB, 10 a ramené la durée totale de 69 minutes à 7 minutes. Quand la limite de simultanéité Lambda du compte est atteinte, `Lambda.TooManyRequestsException` est retentée jusqu'à 3 fois, et les éléments qui épuisent les tentatives passent à `FAILED`. Quand une ingestion attend une récupération S3 Glacier, `MapConcurrency=1` attend fichier par fichier ; la durée totale est donc d'environ le nombre de fichiers fois la durée de récupération. Avec `MapConcurrency=4`, 4 demandes de récupération sont parties en moins de 0,2 s et le 5e fichier a attendu une place libre (2026-12-08, `Standard` de S3 Glacier Flexible Retrieval, une fois)
- `RestorePollMinutes` : les temps d'attente mesurés (une mesure chacun) ont été de 3 heures 10 minutes pour le premier fichier en `Standard` sur S3 Glacier Flexible Retrieval, de 5 heures 28 minutes en `Bulk`, et d'environ 8 heures 21 minutes en `Standard` sur S3 Glacier Deep Archive. Selon AWS, `Expedited` de S3 Glacier Flexible Retrieval prend 1 à 5 minutes, `Standard` 3 à 5 heures et `Bulk` 5 à 12 heures ; pour S3 Glacier Deep Archive, `Standard` prend jusqu'à 12 heures et `Bulk` jusqu'à 48 heures ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consulté le 2026-12-08)
- `SubnetIds` : connecter Lambda à un sous-réseau public ne donne pas accès à Internet ([Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), consulté le 2026-12-08). Si vous choisissez un sous-réseau public (`FargateAssignPublicIp=ENABLED`) pour Fargate, la fonction de l'API REST ONTAP du même sous-réseau n'atteint ni Secrets Manager ni S3, car l'ENI d'une Lambda connectée à un sous-réseau public ne reçoit pas d'adresse IP publique
- `OntapSecretArn` : la seule API REST ONTAP que ce pattern utilise est la lecture de la liste des fichiers d'un volume et de leurs attributs (`/api/storage/volumes/{uuid}/files`). Un utilisateur d'administration ONTAP peut être verrouillé par des échecs d'authentification répétés ; vérifiez le nombre de tentatives dans la documentation ONTAP. Pour ne pas laisser le mot de passe dans l'historique des commandes, transmettez-le depuis un fichier (droits 600) (point 5 de [Commandes pour rassembler les valeurs avant le déploiement](#commandes-pour-rassembler-les-valeurs-avant-le-déploiement))
- `OntapVerifySsl` : avec `true`, la vérification échoue à l'étape de sélection parce que le certificat du point de terminaison de gestion n'est pas signé par une autorité de certification publique (confirmé sur un environnement réel). La fonction sait lire un certificat dans la variable d'environnement `ONTAP_CA_CERT_PATH`, mais ce modèle n'a aucun réglage qui transmette un certificat à la fonction
- `FargateImageUri` : la tâche de cette image écrit dans le registre les sommes de contrôle des fichiers de plus de 5 GiB, et ces valeurs fondent la suppression. Une étiquette peut être réaffectée à une autre image. Obtenez le condensat avec `aws ecr describe-images --repository-name <dépôt> --image-ids imageTag=<étiquette> --query 'imageDetails[0].imageDigest' --output text`. Si vous indiquez une étiquette, rendez les étiquettes du dépôt ECR immuables. Le modèle n'accepte qu'une référence avec étiquette ou condensat

### Paramètres à décider ensemble

Les combinaisons suivantes sont définies dans `Rules` du modèle, afin que CloudFormation les refuse avant le déploiement. J'ai vérifié l'évaluation de `Rules` avec cfn-lint et la transformation SAM, mais pas avec CloudFormation lui-même.

| Combinaison | Contrôle | Message affiché par CloudFormation en cas d'échec (en anglais) |
|---|---|---|
| Utiliser l'API REST ONTAP ou Fargate | Si l'un de `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` ou `FargateImageUri` est renseigné, `VpcId` n'est pas vide | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| Les 3 de l'API REST ONTAP | Si l'un de `OntapSecretArn`, `OntapManagementIp` ou `VolumeUuid` est renseigné, les trois le sont | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| Seconde copie | `SecondCopyBucketName` est différent de `ArchiveBucketName` | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| Source de l'ingestion | `IngestSourceBucketName` est différent de `ArchiveBucketName` | `IngestSourceBucketName must not be the archive bucket.` |
| Préfixe | `ArchivePrefix` est autre que `manifests/` | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| Intervalle d'attente de la restauration | Quand `RestorePollMinutes` vaut de 1 à 7, `RestoreMaxWaitHours` reste dans la plage qui tient dans la limite de l'historique avec cet intervalle (1 minute : 23 ou moins ; 2 minutes : 47 ou moins ; 3 minutes : 71 ou moins ; 4 minutes : 95 ou moins ; 5 minutes : 119 ou moins ; 6 minutes : 142 ou moins ; 7 minutes : 166 ou moins. À partir de 8 minutes, jusqu'à 168) | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |
| CPU et mémoire de Fargate | `FargateMemory` (en MiB) pour chaque `FargateCpu`. 1024 : 2048 à 8192 ; 2048 : 4096 à 16384 (jusque-là par pas de 1024) ; 4096 : 8192 à 30720 (pas de 1024) ; 8192 : 16384 à 61440 (pas de 4096) ; 16384 : 32768 à 122880 (pas de 8192) ([Task CPU and memory d'Amazon ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html), vérifié le 2026-12-08) | `For FargateCpu <n>, FargateMemory must be one of: … (MiB).` |

Les combinaisons que `Rules` ne peut pas contrôler se vérifient avec la colonne « Comment choisir » des tableaux.

| Combinaison | À vérifier |
|---|---|
| `ApprovalAlarmHours` et `ApprovalTimeoutHours` | Choisissez `ApprovalAlarmHours` inférieur à `ApprovalTimeoutHours` (s'il est égal ou supérieur, l'exécution se termine par expiration avant l'alarme) |
| `SubnetIds` et `VpcId` | `SubnetIds` doit désigner des sous-réseaux du `VpcId`. Si vous renseignez `VpcId`, renseignez aussi au moins un `SubnetIds`. Vide, il n'y a aucun sous-réseau où placer la fonction de l'API REST ONTAP ni la tâche Fargate (`cfn-lint` signale une valeur vide ; je n'ai pas vérifié le résultat au déploiement) |
| `ApprovalValidityHours` et durée de la suppression | Choisissez une valeur supérieure à la durée jusqu'à la fin de la suppression après l'approbation |
| `FargateAssignPublicIp` et sous-réseau | Adaptez-le au type de sous-réseau (public ou via NAT) |
| `AccessPointAlias` et `AccessPointArn` | Ce sont deux écritures du même Access Point. IAM a besoin des deux ; avec une seule, le déploiement réussit mais l'exécution est refusée |

### Conditions pour ne pas garder la valeur par défaut

- `ExcludePatterns` : quand le volume contient des « fichiers qui restent ouverts en écriture » ou des « fichiers indissociables d'autres fichiers » qui ne figurent pas dans les 16 motifs par défaut (par exemple `*.parquet`)
- `ExcludePrefixes` : quand des dossiers relèvent d'une conservation légale
- `DataClassification` : quand la classification des données d'origine diffère de `RESTRICTED`
- `MapConcurrency` : tant que le volume sert aussi les lectures et écritures de l'activité, laissez 1
- `RequireSeparateApprover` et `ApprovalSigning` : en production, laissez `true`
- `ApprovalTimeoutHours` : demandez aux approbateurs si cette durée correspond au délai dans lequel ils peuvent répondre
- `EnableArchiveVersioning` : choisissez `true` si vous voulez pouvoir revenir sur les enregistrements d'approbation et les copies après un écrasement ou une suppression accidentelle

### Commandes pour rassembler les valeurs avant le déploiement

```bash
# 1. Access Point : alias, ARN, état, volume associé, utilisateur du système de fichiers
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. Origine réseau (doit être Internet)
aws s3control get-access-point --account-id <ID de compte à 12 chiffres> --name <nom de l'Access Point> --query NetworkOrigin
# 3. Volume : UUID, style de sécurité, réglages des snapshots et du hiérarchisage, chemin de jonction, système de fichiers
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. Système de fichiers : VPC, sous-réseaux, point de terminaison de gestion
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. Identifiants de l'API REST ONTAP (transmettre le mot de passe depuis un fichier. creds.json est {"username":"<nom d'utilisateur>","password":"<mot de passe>"}, droits 600)
aws secretsmanager create-secret --name <nom> --secret-string file://creds.json --tags Key=FileSystemId,Value=<ID fs>
aws secretsmanager describe-secret --secret-id <nom> --query ARN --output text
```

### Écrire `samconfig.toml`

- Écrivez une valeur vide sous la forme `"Name=\"\""`. Une ligne `"Name="` seule est refusée par la SAM CLI (confirmé avec 1.169.0) avec `is not a valid format`, et le déploiement ne démarre pas. Pour un paramètre dont la valeur par défaut est vide, vous pouvez supprimer la ligne
- Pour une liste, faites un seul élément séparé par des virgules, sans espace (`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`)
- La ligne `ExcludePatterns` n'est pas dans l'exemple. Si vous renseignez une valeur, la liste par défaut est remplacée. Si vous la videz, toutes les protections par défaut sautent
- L'ordre des paramètres de l'exemple est celui des groupes de la console CloudFormation

### Utilisateur du système de fichiers de l'Access Point

L'utilisateur du système de fichiers de l'Access Point ne peut pas être modifié après la création. Pour en choisir un autre, recréez l'Access Point et remplacez `AccessPointAlias` et `AccessPointArn`.

| Utilisateur | Comportement dans ce pattern (environnement : « Journal des mesures ») | Contrainte |
|---|---|---|
| root UNIX | A pu lire, copier et supprimer un fichier de propriétaire 1234:5678 et de mode 640 | Aucun refus lié au propriétaire ou au mode n'a lieu. La limite des droits n'est plus que du côté AWS (stratégies IAM et d'Access Point) |
| Utilisateur UNIX autre que root (`pcuser`, uid 65534, une mesure) | Les fichiers des répertoires qu'il possède ont été supprimés. Dans un répertoire 755 appartenant à root, la copie a réussi mais `DeleteObject` a donné `AccessDenied` : l'élément est resté `DELETING`, le résultat a été `COMPLETED_WITH_ERRORS` et le fichier est resté | Choisissez un utilisateur qui peut écrire dans les répertoires concernés. Les fichiers qu'il ne peut pas supprimer restent |
| Utilisateur UNIX LDAP (style UNIX. Le nom est résolu par LDAP et le ns-switch) | Avec `ldapuser1` et `ldapuser2`, la création de l'Access Point a donné `AVAILABLE` 3/3 et 1/1. Le propriétaire des fichiers ingérés est le `uidNumber` et le `gidNumber` du groupe principal de LDAP (en NFSv3, 20001:20100 et 20002:20200) | La configuration LDAP du SVM ainsi que `passwd` et `group` du ns-switch sont nécessaires. Si le nom n'est pas résolu, l'état passe à `FAILED` après environ 40 secondes. Même avec LDAP arrêté, les opérations de données d'un utilisateur déjà résolu ont continué pendant 32 minutes 25 secondes. La procédure figure sous [Procédure pour faire d'un utilisateur UNIX LDAP l'utilisateur du système de fichiers de l'Access Point](#procédure-pour-faire-dun-utilisateur-unix-ldap-lutilisateur-du-système-de-fichiers-de-laccess-point) |
| Utiliser le nom d'un utilisateur de domaine AD comme `UnixUser` (style UNIX) | Si le SVM n'a pas d'utilisateur UNIX du même nom, la création se termine en `FAILED` (`Failed to lookup the provided user in ONTAP.`), aussi bien sous la forme `AVDGOVK\authorized` qu'avec le nom d'utilisateur seul. Ajouter un utilisateur UNIX aux fichiers du SVM la fait passer à `AVAILABLE`. L'association de noms `win_unix` n'a pas été consultée (2026-12-10, 7 `FAILED`, 2 `AVAILABLE`) | Créez d'abord l'utilisateur UNIX dans les fichiers du SVM ou dans LDAP, et fixez l'uid et le gid. Si vous avez besoin de la correspondance avec le SID d'AD, utilisez un volume de style NTFS et un Access Point WINDOWS. Pour la décision, voir [Décisions pour l'ingestion sur un SVM joint à AD](#décisions-pour-lingestion-sur-un-svm-joint-à-ad) |
| Utilisateur Windows (style NTFS ; utilisateur local d'un serveur CIFS non joint à AD et utilisateur de domaine d'un SVM joint à AD) | L'archivage, la suppression et la restauration `Expedited` de 3 fichiers ont réussi | Un SVM joint à AD a besoin d'un accès aux contrôleurs de domaine (point 8 de [Prérequis de déploiement et d'exploitation](#prérequis-de-déploiement-et-dexploitation)). Le propriétaire et les ACL NTFS ne sont pas restaurés ([Réapplication des attributs](#réapplication-des-attributs)). Pour l'ingestion, posez d'abord une ACL sur le parent de destination et incluez-y l'utilisateur de l'Access Point ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)) |

### Prérequis réseau

Utilisez un Access Point dont l'origine réseau est `Internet`. Les 9 fonctions Lambda autres que `ontap_rest` s'exécutent hors du VPC, et l'intégration SDK de Step Functions appelle aussi l'Access Point depuis l'extérieur du VPC. L'origine réseau ne peut pas être modifiée après la création.

| Composant | Où il s'exécute | Ce qu'il atteint | Options de chemin |
|---|---|---|---|
| Fonctions `select`, `record`, `ledger`, `approval`, `delete`, `summarize`, `restore`, `ingest` et `watchdog` | Hors du VPC | Access Point, compartiment d'archivage, DynamoDB, etc. | Points de terminaison publics d'AWS (aucune configuration) |
| Fonction `ontap_rest` | Dans le VPC de `SubnetIds` | TCP 443 du point de terminaison de gestion ONTAP, Secrets Manager, S3 | Passerelle NAT, ou point de terminaison d'interface de Secrets Manager et point de terminaison de passerelle de S3. Même placée dans un sous-réseau public, l'ENI de Lambda n'a pas d'adresse IP publique et ne peut pas sortir ([documentation AWS](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), vérifié le 2026-12-08) |
| Tâche Fargate (fichiers de plus de 5 GiB) | Dans le VPC de `SubnetIds` | Access Point, compartiment d'archivage, DynamoDB, ECR, CloudWatch Logs | Passerelle NAT, ou sous-réseau public avec `FargateAssignPublicIp=ENABLED`. Une configuration fermée avec seulement des points de terminaison de VPC n'a pas été mesurée avec ce pattern |

Pour que la fonction de l'API REST ONTAP atteigne le point de terminaison de gestion, autorisez le TCP 443 depuis `OntapRestSecurityGroup` dans le groupe de sécurité des interfaces réseau du système de fichiers. L'ID de ce groupe de sécurité se trouve dans la sortie de pile `OntapRestSecurityGroupId`.

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### Choix du parallélisme

`MapConcurrency` est le nombre de fichiers traités en même temps. Sur un système de fichiers `SINGLE_AZ_1` de 1re génération à 128 Mo/s, avec `MapConcurrency=1`, `NetworkThroughputUtilization` du système de fichiers a atteint au plus 58 %, et la lecture de la sonde NFS sur le même volume a été de 2,7 ms au p99. Avec 4, l'utilisation a atteint au plus 113 % et le p99 a été de 554 ms (4 fichiers de 2 GiB, une mesure chacune ; « Performance Considerations »). Pour une configuration non mesurée, partez de la valeur ci-dessous, augmentez de 1 en 1 et observez ces deux indicateurs à chaque étape.

| Capacité de débit | `MapConcurrency` de départ | Justification |
|---|---|---|
| 128 Mo/s (`SINGLE_AZ_1` de 1re génération) | 1 | Mesuré |
| 384 Mo/s | 3 | Calcul `0,58 × 384 ÷ 72` (en prenant environ 72 Mo/s pour une lecture). Non mesuré |

Condition de retour en arrière : le maximum de `NetworkThroughputUtilization` pendant l'exécution dépasse 58 %, ou le p99 des clients applicatifs dépasse le double de sa valeur avant l'exécution. Diminuez `MapConcurrency` de 1 (l'effet vaut pour les nouvelles exécutions). Vérifiez aussi que la simultanéité Lambda du compte (`UnreservedConcurrentExecutions` dans `aws lambda get-account-settings --query 'AccountLimit'`) vaut plusieurs fois `MapConcurrency`.

### Intervalle d'attente de la restauration

L'attente de la récupération dans la restauration et l'ingestion se répète toutes les `RestorePollMinutes`, à l'intérieur de l'exécution de chaque fichier. L'historique d'une exécution est limité à 25 000 événements. J'ai compté 14 événements par répétition (Wait 2, Task 5, Task 5, Choice 2 ; valeur obtenue en comptant les types d'événements, non mesurée dans l'historique d'une exécution). Un `RestorePollMinutes` qui ne tient pas dans 80 % de la limite est refusé, à la création et à la mise à jour de la pile, par `Rules` du modèle (leur évaluation par CloudFormation lui-même n'est pas encore vérifiée). Une valeur qui a passé `Rules` est aussi refusée avec `InvalidConfiguration` par `select` de `restore` et `ingest`. Lors de la vérification réelle du 2026-12-08, une pile sans `Rules` a accepté la mise à jour avec `RestorePollMinutes=1` et `RestoreMaxWaitHours=72`, et la première restauration a échoué en 1 seconde avec `InvalidConfiguration`. Avec `RestorePollMinutes=1`, les `RestoreMaxWaitHours` acceptés sont 23 ou moins (`floor(24 × 60 ÷ 1) × 14` vaut 20 160, ce qui dépasse 20 000, soit 80 % de la limite).

| `RestoreMaxWaitHours` | Nombre maximal de répétitions (avec `RestorePollMinutes=1`) | Valeur minimale de `RestorePollMinutes` acceptée |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1,440 | 2 |
| 48 | 2,880 | 3 |
| 72 (par défaut) | 4 320 | 4 |
| 168 (maximum) | 10 080 | 8 |

### Entrées de lancement

Entrées (JSON) fournies au démarrage d'une exécution. Ce ne sont pas des paramètres du modèle. L'implémentation se trouve dans `shared/archive_verify/plan.py`. Passez les booléens en JSON `true` / `false`. La chaîne `"false"` est une erreur d'entrée (les paramètres CloudFormation, eux, sont les chaînes `"true"` / `"false"`).

#### Archivage (machine d'état `archive`)

| Nom | Type | Obligatoire | Valeur par défaut | Plage et contenu |
|---|---|---|---|---|
| `olderThanDays` | Entier | Obligatoire | Aucune | 0 ou plus. Avec `selection=MTIME`, sélectionne les fichiers dont la dernière modification remonte à plus de ce nombre de jours ; avec `ATIME`, ceux dont le dernier accès remonte à plus de ce nombre de jours |
| `runId` | Chaîne | Facultatif | Nom de l'exécution Step Functions | 1 à 64 caractères parmi `[A-Za-z0-9._-]`. Une valeur qui se termine par `-items`, `-selection`, `-candidates`, `-approval`, `-approval-signed`, `-result`, `-reapply`, `-map-results`, `-delete-results` ou `-ingest-results`, ou qui contient `-restore-`, est une erreur d'entrée (les clés sous `manifests/` coïncideraient avec celles d'une autre exécution) |
| `dryRun` | Booléen | Facultatif | `true` | Avec `false`, l'exécution va jusqu'à la suppression. Avec `true`, les copies sont quand même créées |
| `storageClass` | Chaîne | Facultatif | `DEEP_ARCHIVE` | `GLACIER_IR`, `GLACIER`, `DEEP_ARCHIVE`. La durée de stockage minimale est de 90 jours pour `GLACIER_IR` et `GLACIER`, et de 180 jours pour `DEEP_ARCHIVE`. Même avec `dryRun=true`, l'écriture se fait dans cette classe ; précisez donc la classe pour une exécution d'essai |
| `selection` | Chaîne | Facultatif | `MTIME` | `MTIME`, `ATIME`. `ATIME` exige les paramètres de l'API REST ONTAP |
| `maxFiles` | Entier | Facultatif | `1000` | 1 à 100 000. Limite d'une exécution. Pour un essai, choisissez entre 5 et 20 |
| `prefix` | Chaîne | Facultatif | Vide | Préfixe des clés concernées. Un préfixe qui commence par `/` ou un segment `..` est une erreur d'entrée |
| `requestedBy` | Chaîne | Obligatoire quand `dryRun=false` et `RequireSeparateApprover=true` | Aucune | ARN du principal qui lance l'exécution (`aws sts get-caller-identity --query Arn --output text`). 2 048 caractères au plus |
| `captureAttributes` | Chaîne | Facultatif | `ONTAP_REST` si `selection=ATIME`, sinon `NONE` | `NONE`, `ONTAP_REST`. `ONTAP_REST` exige les paramètres de l'API REST ONTAP |
| `minSizeBytes` | Entier | Facultatif | `MinFileSizeBytes` (131 072) | 0 ou plus. Les fichiers plus petits ne sont pas sélectionnés |
| `excludePatterns`, `excludePrefixes` | Tableau de chaînes | Facultatif | Vide | 50 éléments au plus, 512 caractères au plus chacun. S'ajoutent aux valeurs de la pile (ne peuvent pas les retirer) |
| `allowOversize` | Booléen | Facultatif | `false` | Avec `true`, les fichiers de plus de 50 GiB sont aussi sélectionnés. Lors de la restauration, ils ne sont pas copiés vers l'Access Point (`RESTORED_IN_BUCKET`) |
| `resume` | Booléen | Facultatif | `false` | Avec `true`, effectue le nettoyage de la suppression (`reconcile`) et la nouvelle approbation pour le `runId` d'une exécution interrompue |

#### Restauration (machine d'état `restore`)

| Nom | Type | Obligatoire | Valeur par défaut | Plage et contenu |
|---|---|---|---|---|
| `runId` | Chaîne | Obligatoire | Aucune | `runId` du registre à restaurer (celui de l'exécution d'archivage) |
| `keys` ou `prefix` | Tableau de chaînes, ou chaîne | L'un des deux | Aucune | Liste des clés à restaurer, ou préfixe. Les deux à la fois, ou aucun des deux, sont une erreur d'entrée |
| `tier` | Chaîne | Facultatif | `Bulk` | `Expedited`, `Standard`, `Bulk`. Niveau de récupération S3 Glacier |
| `days` | Entier | Facultatif | `7` | 1 à 365. Nombre de jours pendant lesquels la copie temporaire récupérée est conservée |
| `retryMismatched` | Booléen | Facultatif | `false` | Avec `true`, restaure à nouveau, en écrasant avec la copie du compartiment, uniquement les éléments `RESTORE_MISMATCH` |
| `restoreRunId` | Chaîne | Facultatif | Nom de l'exécution Step Functions | Identifiant de l'exécution de restauration. Mêmes règles que `runId` |

#### Ingestion (machine d'état `ingest`)

Elle figure dans le tableau « Ingestion » de « Flux de traitement » (utilisable seulement si `IngestSourceBucketName` est renseigné).

## Flux de traitement

### Archivage

![Schéma d'architecture. AWS Step Functions appelle AWS Lambda, AWS Fargate et Amazon DynamoDB et demande l'approbation. Les fichiers sont copiés du volume vers le compartiment S3 Glacier via S3 Access Points ; le second compartiment est facultatif.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[Version sombre](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

Les entrées de lancement figurent dans [Entrées de lancement](#archivage-machine-détat-archive) de « Choix des paramètres ». `olderThanDays` est obligatoire et la valeur par défaut de `dryRun` est `true`. Une exécution avec `dryRun=false` doit, quand `RequireSeparateApprover=true` (par défaut), indiquer dans `requestedBy` l'ARN du principal qui la lance.

| Étape | Traitement | Implémentation |
|---|---|---|
| 1. Sélectionner | `MTIME` : `LastModified` de `ListObjectsV2` de l'Access Point. `ATIME` : `accessed_time` de l'API REST ONTAP (Lambda dans le VPC). Applique les exclusions (tableau « Éléments exclus de la sélection ») | `select`, `ontap_rest` |
| 2. Enregistrer | Taille, ETag, SHA-256, CRC64NVME et, si disponibles, uid, gid, mode, mtime et atime, dans le registre. Lambda jusqu'à 5 GiB, Fargate au-delà | `record`, tâche Fargate |
| 3. Copier | Jusqu'à 5 GiB, `copyObject` de l'intégration SDK (`SHA256`, avec l'ETag du registre dans `CopySourceIfMatch`). Au-delà, copie multipart par Fargate (`CRC64NVME`) | Step Functions, Fargate |
| 4. Vérifier | Compare la taille et la somme de contrôle de `HeadObject` du compartiment (`ChecksumMode=ENABLED`) avec le registre. En cas de différence, l'élément reste `MISMATCH` et est retiré de l'ensemble à supprimer | `ledger` |
| 5. Seconde copie (facultative) | Copie depuis l'Access Point vers un autre compartiment de la même Région, avec la même vérification. En cas de différence, retire l'élément de l'ensemble à supprimer | Step Functions, `ledger` |
| 6. Approuver | Écrit la liste concordante dans `manifests/<runId>.json`, notifie via SNS et attend avec `waitForTaskToken`. Le contenu du manifeste et de la notification est énuméré après ce tableau | `approval` |
| 7. Enregistrer l'approbation | Seulement si `dryRun=false`. Refuse si l'approbateur est la personne qui a lancé l'exécution. Sinon, fait passer chaque fichier de la liste de `VERIFIED` à `APPROVED` dans le registre et écrit `manifests/<runId>-approval.json` | `approval` |
| 8. Supprimer | Seulement les fichiers `APPROVED` dans le registre. Pour chaque fichier, vérifie l'Access Point et la copie, et n'appelle `DeleteObject` que si toutes les vérifications réussissent. Le contenu des vérifications et le traitement des résultats sont énumérés après ce tableau | `delete` |
| 9. Consigner | `manifests/<runId>-result.json` et métriques EMF (nombres, octets, nombre d'exclusions). S'il reste des éléments `DELETING` ou `APPROVED`, `COMPLETED_WITH_ERRORS` | `summarize` |

Le manifeste et la notification de l'étape 6 contiennent les éléments suivants.

- Le manifeste contient la condition de sélection (`selectionRule`) et la date de modification de chaque fichier (la date de dernier accès quand ONTAP l'a renvoyée).
- La notification contient la condition de sélection, la classe de stockage et la durée de stockage minimale, la taille et le SHA-256 du manifeste.
- S'il y a des fichiers qui n'ont qu'une seule copie, la notification contient aussi cet avertissement.
- S'il y a des fichiers de plus de 50 GiB qui ne peuvent pas être restaurés vers l'Access Point, la notification contient aussi cet avertissement (ils restent dans le compartiment d'archivage sous forme de copies).
- Pour une approbation de suppression, la notification contient aussi une phrase qui invite à vérifier la durée de conservation de la sauvegarde.

L'étape 8 s'exécute dans l'ordre suivant pour chaque fichier.

1. Comparer l'ETag et la taille sur l'Access Point avec le registre.
2. Faire un `HeadObject` (avec somme de contrôle) sur la copie du compartiment d'archivage (et aussi sur la seconde copie si `SecondCopyBucketName` est renseigné) et comparer avec les sommes de contrôle du registre.
3. Si tout est identique, appeler `DeleteObject`.
4. Si l'ETag ou la taille diffère, laisser l'élément `CHANGED`.
5. Si la copie est absente, si la somme de contrôle diffère, est absente ou est illisible, l'élément passe à `NOT_VERIFIED` (le status est `archive copy missing or changed: …`) et le fichier n'est pas supprimé.
6. Les échecs temporaires (limitation de débit, 5xx) sont retentés.

`selection=ATIME` dépend du réglage de mise à jour d'atime (date de dernier accès) du volume. Avant de l'utiliser, lisez les deux réglages suivants dans ONTAP. Vous pouvez les lire avec la lecture de la CLI non publique de l'API REST ONTAP `GET /api/private/cli/volume?volume=<nom du volume>&fields=atime_update,atime_update_period` (ssh n'est pas nécessaire). Pour les lire avec les commandes ONTAP, connectez-vous avec `ssh fsxadmin@<nom DNS du point de terminaison de gestion du système de fichiers>`, puis, après `set -privilege advanced`, exécutez `volume show -vserver <nom du SVM> -volume <nom du volume> -fields atime-update,atime-update-period` (je n'ai pas exécuté ce chemin ssh pour ce README). La référence des commandes ONTAP décrit `-atime-update` comme le réglage qui détermine si la date de dernier accès de l'inode est mise à jour à la lecture d'un fichier, et indique `true` comme valeur par défaut. `-atime-update-period` est le nombre minimal de secondes à laisser entre deux mises à jour, et ne s'applique que si `-atime-update` est activé. Cette page n'indique pas de valeur par défaut ([volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html), consulté le 2026-12-08). Le 2026-12-08, la lecture REST sur un volume de 1re génération `SINGLE_AZ_1` (128 Mo/s) a donné `atime_update` à `true` et `atime_update_period` à `0` (une fois ; je n'ai pas mesuré les autres réglages).

Les lectures de ce pattern mettent à jour l'atime des fichiers lus. Le dry run (calcul du hachage et lecture de la copie), les autres lectures via l'Access Point, les lectures NFS et `touch -a` mettent tous l'atime à l'heure actuelle. Ainsi, juste après un dry run avec `selection=ATIME`, une exécution avec `selection=ATIME` et la même entrée, où `olderThanDays` vaut 1 ou plus, sélectionne 0 fichier. Mesures (2026-12-08, 3 fichiers à chaque fois) : en sélectionnant par un dry run avec `olderThanDays=5` 3 fichiers dont l'atime avait été ramené 10 jours en arrière, l'atime est passé à l'heure actuelle dès la lecture, 3 fois sur 3, et l'exécution suivante avec la même entrée a sélectionné 0 fichier. Une lecture NFS et `touch -a` ont aussi mis l'atime à l'heure actuelle (3 fichiers chacun, 3 fois sur 3). La mise à jour n'apparaît dans la liste des fichiers d'ONTAP qu'avec un retard : après une lecture via l'Access Point, plus de 7 secondes et au plus 28 secondes (3 fois ; non visible 7, 20 et 21 secondes après la lecture, visible 14, 27 et 28 secondes après). La lecture de la restauration lit aussi le même volume, mais je n'ai pas mesuré son effet sur l'atime. Ne lisez pas avant une autre exécution les fichiers que `selection=ATIME` doit cibler. Si vous voulez sélectionner en production les mêmes candidats après un dry run, utilisez `selection=MTIME`.

Un résultat à 0 fichier reste inexpliqué. Sur 6 vérifications, 2 fois la sélection faite juste après avoir ramené l'atime en arrière a donné 0 fichier, et les mêmes fichiers ont été sélectionnés 8 secondes et 80 secondes plus tard. Je n'ai pas relevé la réponse d'ONTAP à ce moment-là et je n'ai donc pas vérifié si le retard ci-dessus l'explique. Je n'ai pas mesuré le cas où `atime_update` et `atime_update_period` sont modifiés.

Même avec `dryRun=true`, l'exécution va jusqu'à l'étape 6. Autrement dit, la copie a lieu et la facturation du stockage de la classe d'archivage (avec durée de stockage minimale) s'applique. Pour un essai, utilisez un petit `maxFiles`. Aucune suppression n'a lieu. La signification de `outcome` dans le résultat figure dans le tableau de « Premier dry run ». La vérification juste avant la suppression évite le cas où, entre la vérification qui suit la copie (`VERIFIED`) et la suppression (attente d'approbation comprise), la copie disparaît ou est remplacée et où seul le fichier du volume est supprimé.

Le statut du registre progresse dans l'ordre `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED`, et les sorties intermédiaires sont `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH` et `RESTORED_IN_BUCKET`. Seuls les éléments `APPROVED` peuvent être supprimés (si `SecondCopyBucketName` est renseigné, ceux dont la seconde copie a aussi été vérifiée).

Un `runId` déjà utilisé est une erreur d'entrée. Il en va de même tant qu'une autre exécution vient de démarrer avec le même `runId` et que le registre n'a pas encore d'élément (`already used by another execution`). Le `runId` d'une exécution qui a échoué avant la fin de la liste est lui aussi inutilisable : utilisez un nouveau `runId`. Ajoutez `"resume": true` au même `runId` seulement pour poursuivre une exécution interrompue ([Reprise après une suppression interrompue](#reprise-après-une-suppression-interrompue)). Un `runId` dont la fin coïncide avec un suffixe des clés sous `manifests/` est lui aussi une erreur d'entrée (la liste des suffixes est dans la ligne `runId` de [Entrées de lancement](#archivage-machine-détat-archive)).

Comme `runId` fait partie de la clé dans le compartiment d'archivage, un dry run, une exécution réelle et un réarchivage après modification ne s'écrasent pas mutuellement. Sans versionnement, écraser revient à supprimer l'objet précédent, et dans une classe qui a une durée de stockage minimale, des frais de suppression anticipée peuvent s'appliquer. Une exécution arrêtée en cours de copie (éléments restés `SELECTED`, `RECORDED` ou `COPIED`) ne peut pas être poursuivie avec `resume`. Si vous refaites la sélection avec un nouveau `runId`, les copies de l'ancien `runId` restent dans le compartiment d'archivage sans que le registre soit `VERIFIED`. Dans une classe qui a une durée de stockage minimale, elles entraînent des frais de suppression anticipée ; un principal autorisé doit donc supprimer les anciennes copies après les avoir rapprochées des éléments du registre.

Éléments exclus de la sélection :

| Condition | Par défaut | Raison |
|---|---|---|
| Plus de 50 GiB | Exclus, avec `SKIPPED_TOO_LARGE` enregistré dans le registre. `allowOversize: true` permet de les inclure | La page officielle ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), consultée le 2026-11-26) indique "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". La restauration est une écriture vers l'Access Point : un fichier au-delà de cette taille n'est donc pas copié vers l'Access Point. La récupération S3 Glacier est demandée, `RESTORED_IN_BUCKET` est enregistré dans le registre, et l'utilisateur télécharge directement depuis la clé du compartiment |
| Moins de `MinFileSizeBytes` | 131 072 octets (128 KiB). Modifiable avec `minSizeBytes` en entrée | D'après [Comparaison des classes de stockage Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (consultée le 2026-11-26), Standard-IA et Glacier Instant Retrieval facturent au minimum 128 Ko par objet, et Glacier Flexible Retrieval et Deep Archive ajoutent 40 Ko de métadonnées par objet (32 Ko au tarif de cette classe, 8 Ko au tarif de Standard). Pour de petits fichiers, cette part dépasse la taille réelle des données |
| `ExcludePatterns` (glob), `ExcludePrefixes` | `ExcludePatterns` : valeur par défaut du tableau de « Choix des paramètres ». `ExcludePrefixes` : vide | Les valeurs de la pile s'appliquent toujours, et `excludePatterns` et `excludePrefixes` en entrée ne peuvent qu'ajouter. Mettez ici les préfixes soumis à une conservation légale |

Excluez impérativement les fichiers de données de tables aux formats Iceberg, Delta et Hive, les fichiers de bases de données en cours d'utilisation et les images disque de VM (`*.vmdk`, `*.vhd`, `*.qcow2`, etc.). Ce pattern déplace les fichiers un par un et ne connaît ni les métadonnées de tables ni les processus qui ont des fichiers ouverts. Nettoyez d'abord les tables avec les fonctions de table (détachement de partitions, expiration de snapshots), puis ne visez que les chemins détachés. Savoir si des données relèvent d'une conservation légale est une décision juridique de l'utilisateur, que ce pattern ne remplace pas.

La valeur par défaut de `ExcludePatterns` est un point de départ qui énumère des types de fichiers où des accidents réels surviennent facilement, pas une liste complète. Les images disque de VM (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) restent ouvertes en écriture par la VM : les déplacer fichier par fichier produit une copie corrompue. Les fichiers de données et de journaux de bases de données (`*.mdf`, `*.ndf`, `*.ldf` de SQL Server, `*.ibd` de MySQL InnoDB, `*.dbf` d'Oracle) sont ouverts et écrits par la base. Les répertoires de métadonnées de tables (`_delta_log/` de Delta, `.hoodie/` de Hudi, `metadata/` d'Iceberg) contiennent la liste des fichiers de données ; si vous ne déplacez que les fichiers de données, la table est corrompue. La comparaison distingue les majuscules des minuscules (`*.VMDK` ne correspond pas). Les répertoires nommés `metadata/` qui ne sont pas Iceberg sont aussi exclus. Les fichiers de données de tables comme `*.parquet` ne figurent pas dans les valeurs par défaut. Ajoutez les motifs d'exclusion de votre environnement. Vous ne pouvez laisser ce paramètre vide que si le volume ne contient aucun fichier de ce type.

### Restauration

Les entrées sont `runId` et l'un de `keys` ou `prefix`. Vous pouvez préciser `tier` (`Bulk` par défaut) et `days` (7 par défaut).
1. Sélectionner dans le registre les fichiers `DELETED`. Sélectionner aussi les fichiers `DELETING` et `CHANGED` s'ils ont une copie dans le compartiment d'archivage (pour pouvoir restaurer les éléments laissés par une suppression interrompue)
2. Si la même clé existe déjà sur l'Access Point, la laisser en `EXISTS` sans l'écraser. L'élément du registre reste `DELETED` et reçoit `restoreRunId`, `restoreOutcome=EXISTS` et `restoreNote` (précisant que l'Access Point contenait déjà le fichier et que rien n'a été écrit). Cette écriture dans le registre n'est vérifiée que par des tests unitaires, pas sur un environnement réel (lors de la vérification du 2026-12-08, le résultat `EXISTS` ne figurait que dans la sortie de l'exécution et le registre restait `DELETED`). Le `status` du registre ne garantit pas que le fichier déjà présent sur le volume est identique au fichier d'origine ; au besoin, comparez son SHA-256 à celui de la copie du compartiment d'archivage. Ce contrôle a lieu deux fois : avant la demande de récupération, puis juste après la fin de l'attente de la récupération S3 Glacier, juste avant la copie. Pour un fichier de plus de 5 GiB, il est refait juste avant que la tâche Fargate commence à écrire ; si la clé existe, rien n'est écrit et l'élément reste en échec (il figure dans `failed` du résultat). La fenêtre entre le contrôle et l'écriture est décrite dans « Contraintes et points non vérifiés »
3. Demander `RestoreObject` pour les objets S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive (inutile pour S3 Glacier Instant Retrieval)
4. L'attente de la fin se fait par interrogation (lecture de l'en-tête `Restore` de `HeadObject` toutes les `RestorePollMinutes`, abandon à `RestoreMaxWaitHours`). `Object Restore Completed` d'EventBridge n'est pas utilisé. La notification EventBridge du compartiment est activée ; vous pourrez donc changer de méthode plus tard
5. `CopyObject` du compartiment vers l'Access Point (Fargate au-delà de 5 GiB). Le registre passe à `RESTORED`
6. Relire le fichier restauré depuis l'Access Point, calculer le hachage et le comparer au SHA-256, au CRC64NVME et à la taille du registre (Fargate au-delà de 5 GiB). S'ils concordent, `RESTORE_VERIFIED` ; sinon `RESTORE_MISMATCH`
7. Écrire le script de réapplication des attributs `manifests/<runId>-reapply.sh` et le résultat de cette restauration `manifests/<runId>-restore-<restoreRunId>-result.json`. Le script ne concerne que les fichiers `RESTORE_VERIFIED`. Le fichier de résultat reprend le contenu de `reapply` dans la sortie de l'exécution (`outcome`, `files`, `restoreMismatch`, `restoredNotVerified`, `restoredInBucketOnly`, `failed`), auquel s'ajoutent `runId`, `restoreRunId`, `resultKey`, etc. L'écriture du fichier de résultat n'est vérifiée que par des tests unitaires, pas sur un environnement réel. Lors des 2 restaurations réelles du 2026-12-08, il n'a pas été écrit et le résultat ne figurait que dans la sortie de l'exécution (`reapply.outcome`, `reapply.failed`)

Pour un fichier de plus de 50 GiB (limite de téléversement de l'Access Point), la récupération S3 Glacier est demandée, mais le fichier n'est pas copié vers l'Access Point une fois la récupération terminée. Le registre passe à `RESTORED_IN_BUCKET` et la raison reste dans `restoreNote` du registre. Le fichier restauré se trouve dans `archiveKey` du compartiment d'archivage ; téléchargez-le avec `aws s3 cp s3://<compartiment d'archivage>/<archiveKey> <destination>` (la copie temporaire disparaît après le nombre de jours précisé par `days`).

`outcome` dans le résultat de la restauration (le résultat que l'exécution de restauration écrit, par exemple `manifests/<runId>-restore-<restoreRunId>-result.json`) vaut `COMPLETED_WITH_ERRORS` si l'un des 4 cas suivants existe, et `COMPLETED` sinon.

- Des éléments `RESTORE_MISMATCH`
- Des éléments restés `RESTORED` sans vérification
- Des éléments en échec, ou dont l'attente de la récupération a dépassé `RestoreMaxWaitHours` (`failed` du résultat)
- Des éléments restaurés seulement dans le compartiment d'archivage (`restoredInBucketOnly` du résultat, avec le compartiment, `archiveKey` et `s3Uri`)

Quand la copie du compartiment d'archivage a disparu, le résultat de l'élément est `FAILED` et le registre reçoit `restoreOutcome=FAILED` et `restoreError` (`status` reste `DELETED` et rien n'est écrit sur le volume). `restoreError` est l'erreur du kit AWS SDK (`S3.NoSuchKeyException`) sérialisée telle quelle en JSON, et non un message lisible. L'élément figure dans `failed` du résultat et `outcome` vaut `COMPLETED_WITH_ERRORS` (2026-12-08, une fois ; dans un compartiment avec `EnableArchiveVersioning=false`, restauré avec `Expedited` après un `DeleteObject` de la copie).

J'ai vérifié une fois sur AWS la restauration d'un fichier de plus de 50 GiB (2026-12-06, ap-northeast-1, fichier de 51 GiB, `Standard`). La restauration d'un objet déjà récupéré s'est terminée en moins d'une minute avec `RESTORED_IN_BUCKET`, et le résultat était `COMPLETED_WITH_ERRORS` avec le S3 URI dans `restoredInBucketOnly`. Copier depuis cet URI vers le volume NFS avec `aws s3 cp` a pris 420 secondes, et le SHA-256 correspondait à celui du fichier d'origine.

Les fichiers restaurés avaient pour propriétaire 0:1, pour mode 644 et pour date de modification l'heure de la restauration (vérification de l'environnement dans « Journal des mesures »). Les valeurs d'origine ne sont pas restituées par `CopyObject`.

`RESTORE_MISMATCH` désigne un élément dont le fichier restauré sur l'Access Point ne correspond pas aux valeurs du registre. Par défaut, il n'est pas sélectionné pour la restauration, car sélectionné tel quel, il resterait `EXISTS` puisque l'Access Point contient un fichier de même clé. Pour recommencer, ajoutez `"retryMismatched": true` (booléen JSON) à l'entrée de la restauration. Avec cette option, seuls les éléments dont le registre de ce `runId` est actuellement `RESTORE_MISMATCH` sont concernés, et le fichier discordant de l'Access Point est écrasé par la copie du compartiment d'archivage. Les éléments à d'autres statuts n'écrasent pas un fichier existant, même avec cette option. Après l'écrasement, la même relecture que précédemment amène l'élément à `RESTORE_VERIFIED` ou `RESTORE_MISMATCH`.

Attente de restauration par niveau (S3 Glacier Flexible Retrieval, 2 fichiers de 256 KiB à la fois, `MapConcurrency=1`) : avec `Standard`, le premier fichier est revenu 3 heures 10 minutes après la demande et le second 6 heures 17 minutes après. Avec `Bulk`, le premier est revenu 5 heures 28 minutes après la demande et le second 10 heures 54 minutes après. La machine d'état de restauration demande la récupération et attend sa fin fichier par fichier, dans un Map où `MaxConcurrency` vaut `MapConcurrency`. Avec la valeur par défaut 1, la demande de récupération du deuxième fichier n'est envoyée qu'après le retour du premier : une exécution de N fichiers prend environ N fois la durée de récupération. Pour une restauration dans un niveau à longue attente, augmentez `MapConcurrency`. Cette valeur détermine aussi le parallélisme de la copie lors de l'archivage ([Choix du parallélisme](#choix-du-parallélisme)). Les contraintes sur l'intervalle d'attente figurent dans [Intervalle d'attente de la restauration](#intervalle-dattente-de-la-restauration). La restauration `Standard` (`GLACIER`) d'un seul fichier de 51 GiB (54 760 833 024 octets) s'est terminée environ 3 heures 5 minutes après la demande (une mesure). Avec S3 Glacier Deep Archive en `Standard`, en restaurant 2 fichiers de 256 KiB avec `MapConcurrency=4` (une mesure), le premier est revenu environ 8 heures 21 minutes après la demande et le second 5 minutes plus tard (intervalle d'interrogation de `RestorePollMinutes=5`) ; les deux étaient `RESTORE_VERIFIED`. Comme `MapConcurrency` valait 4, les deux demandes de récupération ont été envoyées ensemble au début et les fichiers ne se sont pas attendus.

### Ingestion

![Schéma d'architecture. AWS Step Functions demande l'approbation, récupère si nécessaire (S3 Glacier) les objets du compartiment S3 source de l'ingestion, les copie vers le volume via S3 Access Points, puis les relit. Une clé qui existe déjà n'est pas écrasée.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[Version sombre](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

C'est le sens qui copie les objets d'un compartiment vers un volume FSx for ONTAP via un Access Point. Il est inverse de l'archivage, et ne supprime ni les objets du compartiment source ni les fichiers de l'Access Point. Contrairement à l'archivage, il n'y a pas de motifs d'exclusion. Si vous désignez dans `prefix` un répertoire de données tabulaires (Iceberg, Delta, Hudi), les fichiers de données et les fichiers de métadonnées sont copiés un par un (1 000 éléments au plus par exécution), et seule une partie de la table peut être copiée. N'incluez pas de répertoires de tables dans l'ingestion. Les éléments à copier se choisissent non pas dans le registre, mais dans la liste du compartiment source (`prefix`) ou parmi les clés indiquées (`keys`). C'est une machine d'état distincte de l'archivage et de la restauration (sortie de pile `IngestStateMachineArn`), créée seulement si vous avez renseigné le nom du compartiment source dans le paramètre `IngestSourceBucketName` au déploiement. `sourceBucket` en entrée doit être ce compartiment unique, et IAM se limite à la lecture de ce compartiment. Si vous désignez le compartiment d'archivage comme source, la machine d'état refuse.

| Entrée | Obligatoire | Par défaut | Contenu |
|---|---|---|---|
| `runId` | Obligatoire | | Clé de partition du registre. Un `runId` déjà utilisé est une erreur d'entrée |
| `sourceBucket` | Obligatoire | | Le même compartiment que `IngestSourceBucketName` |
| `prefix` ou `keys` | L'un des deux | | Préfixe utilisé pour lister le compartiment source, ou tableau de clés. Les clés qui se terminent par `/` (marqueurs de dossier) sont écartées |
| `targetPrefix` | Facultatif | Vide | Destination sur l'Access Point. La clé est `<targetPrefix><clé d'origine>` (`prefix` n'est pas retiré). Sur un volume de style NTFS, posez d'abord une ACL sur ce répertoire de destination et incluez-y l'utilisateur de l'Access Point ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)) |
| `tier`, `days` | Facultatif | `Bulk`, 7 | Récupération S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive. Comme pour la restauration |
| `requireApproval` | Facultatif | `true` | Booléen JSON. La chaîne `"false"` est une erreur d'entrée |
| `requestedBy` | Obligatoire avec approbation et `RequireSeparateApprover=true` | | ARN du principal qui lance l'exécution (déclaré) |
| `maxFiles` | Facultatif | 100 | Limite d'une exécution. 1 000 au maximum. Valeur distincte du `maxFiles` de l'archivage (1 000 par défaut, 100 000 au maximum) |

La valeur par défaut de `requireApproval` est `true`. Si vous l'omettez, la liste est écrite dans `manifests/<runId>.json` et une approbation humaine est attendue ; rien n'est copié avant l'approbation. Pour sauter l'approbation, passez `"requireApproval": false` comme booléen JSON.

1. Lister le compartiment source (`HeadObject` pour `keys`) et enregistrer dans le registre, avec `INGEST_LISTED`, pour chaque fichier, la taille, l'ETag, la classe de stockage, la somme de contrôle globale et les métadonnées `file-owner`, `file-group`, `file-permissions` et `file-mtime`. Les éléments portent `direction: INGEST`
2. Avec `requireApproval: true`, demander l'approbation avec la même fonction `approval`, le même jeton de tâche et la même notification SNS que pour l'archivage. La durée de validité de l'approbation est `ApprovalValidityHours` et la signature est `ApprovalSigning`, qui sont les mêmes paramètres de pile que pour l'archivage (il n'y a pas de valeur propre à l'ingestion). Quand `ApprovalSigning=true`, chaque fichier de l'ingestion passe, avant la copie, la même vérification que la fonction `delete` (l'enregistrement signé doit couvrir l'élément du registre). Un fichier qui ne correspond pas n'est pas copié, et le résultat de l'élément est `outcome: NOT_APPROVED`, `reason: APPROVAL_SIGNATURE_INVALID` (`status` vaut `approval signature invalid`). Cette raison figure dans la sortie de l'élément Step Functions et dans `notCopied` du fichier de résultat. L'élément du registre reste `INGEST_APPROVED` et ne reçoit pas d'attribut de raison (seule l'expiration de l'approbation écrit `notCopiedReason` dans le registre). Je l'ai vérifié une fois le 2026-12-08, en modifiant `size` dans le registre après l'approbation. Une approbation du même principal que la personne qui lance est `APPROVAL_REFUSED`. Les éléments approuvés passent à `INGEST_APPROVED`. Si l'approbation est refusée ou expire, l'exécution se termine par `REJECTED_OR_TIMED_OUT` et rien n'est copié. Avec `false`, passer directement à l'étape 3 sans attendre
3. Pour chaque fichier, s'il y a eu approbation, vérifier que l'élément a été mis à `INGEST_APPROVED` par l'exécution en cours et que l'approbation est dans sa durée de validité. Si la même clé existe sur l'Access Point, enregistrer `EXISTS` sans écraser. Pour un fichier qui a eu une attente de récupération S3 Glacier, ces deux vérifications sont refaites après l'attente, avant la copie. Si l'attente de la récupération dépasse `ApprovalValidityHours`, l'approbation expire et le fichier n'est pas copié (`NOT_APPROVED`). Pour un fichier de plus de 5 GiB, la présence de la même clé est vérifiée encore une fois juste avant que la tâche Fargate commence à écrire ; si elle existe, rien n'est écrit et l'élément passe à `FAILED`
4. Pour les objets S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive, demander `RestoreObject` et vérifier la fin toutes les `RestorePollMinutes` (comme pour la restauration)
5. Un objet de plus de 50 GiB n'est pas copié vers l'Access Point : `RESTORED_IN_BUCKET` est enregistré (`restoreNote` et `s3Uri` subsistent). L'utilisateur le copie depuis le compartiment avec `aws s3 cp s3://<compartiment source>/<clé> <point de montage NFS>`
6. Si l'objet source a une somme de contrôle globale (CRC64NVME, ou SHA-256 d'une partie unique), cette valeur sert de valeur attendue. S'il n'en a pas (le SHA-256 de plusieurs parties est une composition des valeurs des parties et ne peut pas être comparé à la valeur globale), la fonction `ingest` lit la source avant la copie et calcule le SHA-256 et le CRC64NVME
7. Copier vers l'Access Point avec `CopyObject`. L'ETag obtenu lors du listage est passé dans `CopySourceIfMatch` ; si la source change après le listage, la copie échoue. Au-delà de 5 GiB, copie multipart par Fargate. Le registre passe à `INGESTED`
8. Relire depuis l'Access Point, calculer le SHA-256 et le CRC64NVME et les comparer, avec la taille, aux valeurs attendues. S'ils concordent, `INGEST_VERIFIED` ; sinon `INGEST_MISMATCH`. Au-delà de 5 GiB, la relecture se fait par Fargate

À la fin de l'exécution, le pattern écrit `manifests/<runId>-result.json`, émet les métriques EMF (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestFailed`, `IngestNotCopied`, `IngestBytesCopied`), envoie la notification et supprime les jetons de tâche restants. `outcome` vaut `COMPLETED` si tous les éléments sont `INGEST_VERIFIED` ou `EXISTS`, et `COMPLETED_WITH_ERRORS` s'il reste autre chose. Les fichiers `INGEST_MISMATCH` restent sur l'Access Point. Ce sens ne supprime rien : décidez de les retirer ou non d'après le résultat.

Les éléments de l'ingestion ne se mélangent pas à ceux de l'archivage. Les éléments portent `direction: INGEST`, les noms de statut (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`) ne se recoupent pas, et ils ne passent jamais à `APPROVED` ; la fonction `delete` ne les sélectionne donc jamais. Par précaution, la fonction `delete` refuse avec `NOT_APPROVED` les éléments dont `direction` est `INGEST`, et la sélection de la restauration les écarte aussi.

Quand vous ingérez avec une récupération de niveau `Standard` ou plus lent de S3 Glacier, décidez du rapport entre l'attente de la récupération et la durée de validité de l'approbation. Avec `Standard` de S3 Glacier Flexible Retrieval, 5 objets de 256 KiB ont été ingérés avec `MapConcurrency=5` et `RestorePollMinutes=30`. Les 5 demandes de récupération sont parties en 2 secondes, et de la demande à la fin de la récupération il s'est écoulé de 3 h 1 min à 3 h 11 min (2026-12-09, ap-northeast-1, une fois dans chacune de 2 piles. AWS indique 3 à 5 heures). L'exécution s'aperçoit de la fin lors du contrôle toutes les 30 minutes, soit au plus 28 min 34 s après la fin de la récupération. De l'approbation à la fin de l'exécution, il s'est écoulé 3 h 30 min 26 s. Les mêmes 5 fichiers, avec `ApprovalValidityHours=1`, n'ont pas été copiés pour 5/5 à cause de `APPROVAL_EXPIRED` (`COMPLETED_WITH_ERRORS`), et avec 24 on a obtenu 5/5 `INGEST_VERIFIED` (`COMPLETED`). Avec 1, même si la récupération était terminée, la revérification est arrivée 3 h 30 min après l'approbation, hors de la durée de validité. Les frais de la récupération sont déjà payés même en cas d'expiration. Choisissez `ApprovalValidityHours` plus long que la durée de la récupération augmentée du retard de `RestorePollMinutes` (le maximum avant de s'apercevoir de la fin). Avec `MapConcurrency=1`, la demande de récupération du fichier suivant part après la fin de l'exécution du précédent, de sorte que l'attente s'accumule avec le nombre de fichiers. Une suite de 5 fichiers a duré 17 h 31 min 14 s au total avec `Standard` de S3 Glacier Flexible Retrieval, `MapConcurrency=1` et `ApprovalValidityHours=24` (2026-12-10, une exécution). Les exécutions enfants se sont déroulées l'une après l'autre, d'environ 3 h 30 min chacune, ce qui correspond à 5 × 3,5 heures = 17 h 30 min. Avec S3 Glacier Deep Archive, `MapConcurrency=5` et `ApprovalValidityHours=72`, `Standard` a duré 8 h 30 min 35 s et `Bulk` 36 h 31 min 36 s, avec 5/5 `INGEST_VERIFIED` (une exécution chacun ; les récupérations se sont terminées 8 h 10 min à 8 h 25 min après la demande pour `Standard` et 36 h 1 min à 36 h 31 min pour `Bulk`, dans les valeurs d'AWS de 12 heures et 48 heures). La formule d'estimation est (nombre de fichiers ÷ `MapConcurrency`, arrondi au supérieur) × (durée de la récupération + `RestorePollMinutes`). Ces valeurs sont une observation par configuration dans un seul environnement, pas une règle générale. La copie après une récupération `Expedited` a réussi (2026-12-08, une fois).

Si l'objet source porte des métadonnées POSIX (`file-owner`, `file-group`, `file-permissions`, `file-mtime` ; format des guides [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) et [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html)), le pattern écrit pour les fichiers `INGEST_VERIFIED` un `manifests/<runId>-reapply.sh` de même forme que pour la restauration. L'usage est le même que dans « Réapplication des attributs ». Pour le mode, seuls les 9 bits de poids faible sont utilisés, et setuid etc. ne sont pas repris. Sans métadonnées, le propriétaire est l'utilisateur du système de fichiers de l'Access Point (dans cet environnement 0:1, mode 644, date de modification égale à l'heure de la copie).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### Choisir l'usage de l'ingestion

| Situation | Moyen adapté | Conditions propres à ce moyen |
|---|---|---|
| Une seule fois, 1 000 éléments ou moins, avec approbation et vérification à consigner | L'ingestion de ce pattern | Un seul compartiment source par pile. Si la clé existe déjà, `EXISTS` est enregistré sans écrasement. Si l'objet source est mis à jour, les exécutions suivantes ne le répercutent pas (à ne pas utiliser pour une synchronisation continue). La durée d'une exécution de 1 000 éléments a été de 37 minutes 46 secondes avec `MapConcurrency=1` et de 10 minutes 7 secondes avec 4, pour 1 000 objets de 1 KiB (S3 Standard, `ApprovalSigning=true`, attente d'approbation de 13 secondes comprise ; 2026-12-08, une fois chacun). Sur un volume de style NTFS (serveur CIFS en groupe de travail, Access Point WINDOWS, ACE explicite sur le répertoire parent), les mêmes 1 000 objets de 1 KiB avec `MapConcurrency=4` ont été ingérés en 10 minutes 2 secondes (2026-12-09, une fois). C'est un autre système de fichiers que celui de la mesure de style UNIX, donc l'écart n'est pas interprété comme une différence de vitesse. Les autres tailles d'objet et les cas avec récupération n'ont pas été mesurés (côté archivage : 1 000 fichiers de 256 KiB avec `MapConcurrency=1`, 69 minutes 10 secondes) |
| Appliquer des ACL NTFS et l'audit ONTAP aux fichiers ingérés (volume de style NTFS) | L'ingestion de ce pattern. Posez d'abord l'ACL sur le répertoire parent de destination | Les droits et métadonnées de l'objet d'origine ne sont pas repris. La procédure et les résultats des mesures figurent dans [Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés) |
| On veut que le propriétaire des fichiers ingérés soit un utilisateur UNIX LDAP et auditer avec un ACE d'audit NFSv4 (volume de style UNIX). On veut que l'appelant soit une identité OIDC | L'ingestion de ce pattern. L'utilisateur du système de fichiers de l'Access Point est un nom LDAP, et l'appelant est restreint par un rôle IAM | La configuration de LDAP et du ns-switch est nécessaire. L'identité de l'appelant n'apparaît ni comme propriétaire du fichier ni dans l'audit ONTAP. La procédure et les résultats mesurés figurent dans les sections LDAP, OIDC et NFSv4 de [Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés) |
| Je veux ingérer depuis S3 Glacier et attendre la récupération (S3 Glacier Deep Archive, S3 Glacier Flexible Retrieval) | L'ingestion de ce pattern. Réglez la durée de validité de l'approbation plus longue que votre estimation de l'attente de récupération | L'attente de récupération est comprise dans la durée de validité de l'approbation. Avec `MapConcurrency=1`, les attentes s'additionnent fichier par fichier. Les valeurs mesurées et la formule d'estimation figurent dans [Ingestion](#ingestion) et [Résultats des vérifications complémentaires](#résultats-des-vérifications-complémentaires) |
| Le compartiment source est chiffré avec SSE-KMS | L'ingestion de ce pattern. Après le déploiement, ajoutez `kms:Decrypt` sur cette clé à la fois à `IngestFunctionRole` et à `IngestStateMachineRole` | Le modèle n'ajoute pas `kms:Decrypt`. Sans cette permission, tous les fichiers échouent à l'étape `HashSource`, et l'ajouter à `IngestFunctionRole` seul ne fait que déplacer l'échec à l'étape `IngestCopy` (2026-12-10, 3 fichiers chacun ; [Résultats des vérifications complémentaires](#résultats-des-vérifications-complémentaires)) |
| Synchronisation continue, migration de plus de 1 000 éléments, reprise complète des métadonnées (ACL comprises) | Services AWS de migration ou de réplication, ou fonctionnalités ONTAP | Vérifiez dans leur documentation la prise en charge de S3 Access Points de FSx for ONTAP et les métadonnées qui peuvent être reprises |
| Un petit nombre de fichiers suffit, à la main | Copie directe avec `aws s3 cp`, etc. | Vous consignez vous-même la vérification et l'approbation |

### Application des droits d'accès et de l'audit aux fichiers ingérés

Une fois ingérés, les objets d'un compartiment deviennent des fichiers du volume et relèvent des ACL NTFS (pour un volume de style UNIX, du mode et de l'ACL NFSv4) et de l'audit ONTAP. Cette section décrit la procédure pour configurer les droits d'accès et l'audit en même temps que l'ingestion, les résultats attendus, la lecture des échecs et les repères de conception. Elle couvre deux cas. Le volume de style de sécurité NTFS et l'Access Point dont l'utilisateur du système de fichiers est WINDOWS sont traités dans les sous-sections à partir de « Procédure de configuration des ACL et de l'audit ». Le volume de style de sécurité UNIX et l'Access Point dont l'utilisateur du système de fichiers est UNIX sont traités dans les sous-sections sur LDAP, OIDC et l'ACE d'audit NFSv4. Cette section est un repère technique de conception et ne juge pas la conformité à des lois ou à des réglementations.

#### Exigences à résoudre par l'ingestion et moyens adaptés

Date de vérification : 2026-12-09. La colonne de droite indique les conditions d'autres options pour la même exigence ; elle ne classe pas les moyens.

| Exigence | Ce que couvre l'ingestion de ce pattern | Conditions où un autre moyen convient |
|---|---|---|
| Répartir par service qui peut voir les fichiers ingérés | Les fichiers ingérés héritent de l'ACL NTFS posée au préalable sur le répertoire parent de destination | Vous voulez attribuer des droits différents objet par objet avec la seule API S3. Le tableau de compatibilité de S3 Access Points de FSx for ONTAP indique que `PutObjectAcl` n'est pas pris en charge ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). Les stratégies de compartiment S3 ou les étiquettes conviennent alors |
| Remettre les données du compartiment à des utilisateurs SMB (Windows) par groupe AD | Dans un SVM joint à AD, ajouter les groupes AD à l'ACL du parent | Une migration de plus de 1 000 éléments ou une synchronisation continue est requise. Pour une copie de S3 vers un emplacement SMB, AWS DataSync fait de l'utilisateur indiqué le propriétaire et hérite les droits du parent de destination ([Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)) |
| Consigner dans le journal d'audit côté fichier qui a ouvert quoi et quand | Sous un parent portant une SACL, la création et la lecture des fichiers ingérés sont consignées dans l'audit ONTAP | Vous voulez filtrer par principal IAM de l'appelant ou par adresse IP. Ils n'apparaissent pas dans l'audit ONTAP ; les événements de données CloudTrail conviennent |
| Protéger les données ingérées par instantanés, SnapMirror, sauvegardes ou Autonomous Ransomware Protection (ARP) | Fonctionnalités du volume ; l'ingestion ne modifie pas ces réglages. Non configurées dans les mesures de cette section | Les protections côté compartiment (versionnement, réplication, cycle de vie) suffisent. Ce sont des fonctionnalités du compartiment |
| Verser une seule fois dans le volume les anciennes données d'un compartiment | Ingestion depuis un compartiment, avec liste, approbation et trace de vérification | Synchronisation continue, migration de plus de 1 000 éléments, reprise complète des métadonnées. Voir la ligne « Synchronisation continue » du tableau « Choisir l'usage de l'ingestion » |
| Lire comme fichiers NFS ou SMB un compartiment qui reste la référence | Non applicable. L'ingestion crée une copie : les données existent à deux endroits, le compartiment et le volume | Amazon S3 Files enregistre le propriétaire et les droits POSIX dans les métadonnées définies par l'utilisateur de l'objet ([POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)). S3 File Gateway d'AWS Storage Gateway conserve les ACL SMB jusqu'à 10 entrées et ne gère pas les SACL ([Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)) |

#### Prérequis

- La procédure NTFS suppose que le volume est de style de sécurité NTFS et que l'utilisateur du système de fichiers de l'Access Point est de type WINDOWS. Sur un volume de style UNIX, les droits d'un utilisateur UNIX sont jugés par les bits de mode ou par les ACL NFSv4 ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)). La procédure et les mesures du style UNIX figurent dans les sous-sections sur LDAP, OIDC et l'ACE d'audit NFSv4
- Le serveur CIFS du SVM est soit en groupe de travail, soit joint à AD. Les différences figurent dans le tableau suivant
- Un client Windows permet de poser les ACL par SMB et de vérifier les autorisations et les refus. Pour la mesure, un Windows Server 2022 (t3.large) a été piloté par session SSM
- Un emplacement d'où le point de terminaison de gestion ONTAP est joignable en HTTPS (dans le VPC du système de fichiers) et les identifiants de l'administrateur du système de fichiers sont disponibles. Ils servent à configurer l'audit et à relire les ACL. Ce travail est distinct du `OntapSecretArn` de la pile et ne justifie pas de placer des identifiants d'administrateur dans le secret de la pile

| Élément | Serveur CIFS en groupe de travail (utilisateur local) | SVM joint à AD (utilisateur de domaine) |
|---|---|---|
| Écriture de l'utilisateur WINDOWS de l'Access Point | `<nom du serveur CIFS>\<utilisateur>` | `<domaine>\<utilisateur>` |
| Affichage du propriétaire des fichiers ingérés | `<nom du serveur CIFS>\<utilisateur>`, groupe `<nom du serveur CIFS>\None` | `<domaine>\<utilisateur>`, groupe `Domain Users` |
| Ajouter des utilisateurs ou des groupes à l'ACL | `icacls /grant` et `Set-Acl` du client Windows ont échoué dans les 5 variantes avec une erreur de traduction. En passant directement le SID à `SetAccessControl` de .NET, cela a fonctionné | `icacls` avec le nom du groupe de domaine a fonctionné |
| Droits par service | Mesuré seulement avec des utilisateurs locaux ajoutés un par un à l'ACL. Groupes locaux non mesurés | Des groupes AD (GrpA et GrpB dans la mesure) ont été placés dans l'ACL |
| `SubjectUserName` de l'audit ONTAP (voie S3) | `Not Present` (SID seul) | `Not Present` (SID seul) |
| `SubjectUserName` de l'audit ONTAP (voie SMB) | Résolu | Résolu |
| Joignabilité des contrôleurs de domaine | Inutile | Requise. Sans elle, `InvalidBucketState` (point 8 de [Prérequis de déploiement et d'exploitation](#prérequis-de-déploiement-et-dexploitation)) |

#### Procédure de configuration des ACL et de l'audit

Ce sont les commandes utilisées pour la mesure. Remplacez `<...>` par les valeurs de votre environnement, ainsi que le domaine d'exemple `EXAMPLE` et le nom du SVM.

1. Créez l'Access Point d'un utilisateur WINDOWS (inutile si vous en avez déjà un pour l'ingestion). L'utilisateur du système de fichiers n'est pas modifiable après la création. Un second Access Point a pu être créé sur le même volume.

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<utilisateur>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <nom de l'Access Point> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <nom de l'Access Point> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   Quand `Lifecycle` passe à `AVAILABLE`, utilisez l'alias comme `AccessPointAlias`.

2. Créez par SMB le répertoire parent de destination et posez d'abord son ACL. **Placez dans cette ACL l'utilisateur de l'Access Point (ou un groupe qui le contient).** Sinon, l'ingestion échoue avec `AccessDenied` et rien n'est créé.

   Dans un SVM joint à AD, passez le nom du groupe à `icacls`. Placez aussi dans l'ACL l'utilisateur qui sert à l'administration. Sinon, il ne peut plus lister le contenu du parent.

   ```powershell
   net use \\<nom DNS du SVM>\<partage> * /user:EXAMPLE\<utilisateur d'administration>
   mkdir \\<nom DNS du SVM>\<partage>\<parent>
   icacls \\<nom DNS du SVM>\<partage>\<parent> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   Dans un groupe de travail, `icacls` et `Set-Acl` ont échoué avec une erreur de traduction du nom de l'utilisateur local. Écrivez donc seulement la DACL à partir des SID, dans Windows PowerShell 5.1. Lisez le SID de l'utilisateur local avec `/api/protocols/cifs/local-users` de l'API REST ONTAP. Après avoir arrêté l'héritage avec `SetAccessRuleProtection`, ajoutez immédiatement les ACE.

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<nom DNS du SVM>\<partage>\<parent>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<SID de l'utilisateur de l'Access Point>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. Ingérez. Que vous appeliez `CopyObject` directement ou que vous passiez `targetPrefix` à la machine d'état `ingest`, la clé de destination est `<parent>/...`.

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <parent>/<clé> --copy-source <compartiment source>/<clé>
   ```

   Avec la machine d'état, mettez `"targetPrefix": "<parent>/"` dans l'entrée. La destination est `<targetPrefix><clé d'origine>`.

4. Vérifiez par SMB qu'un utilisateur autorisé et un utilisateur non autorisé peuvent ou non ouvrir le même fichier. **Établissez les deux connexions avec des noms de serveur différents.** Avec le même nom de serveur et d'autres identifiants, la connexion précédente est reprise. Vérifiez le code de sortie après chaque connexion.

   ```powershell
   net use * /delete /y
   net use \\<nom DNS du SVM>\<partage> * /user:EXAMPLE\<utilisateur autorisé>
   net use \\<adresse IP du SVM>\<partage> * /user:EXAMPLE\<utilisateur non autorisé>
   Get-Content \\<nom DNS du SVM>\<partage>\<parent>\<clé>
   Get-Content \\<adresse IP du SVM>\<partage>\<parent>\<clé>
   ```

5. Activez l'audit ONTAP et posez une SACL sur le parent. Le journal est placé sur un autre volume, créé par l'API FSx (5 GiB dans la mesure, chemin de jonction `/audit_logs`). Le corps de requête ci-dessous est reconstitué à partir de la configuration relue ; le corps exact envoyé pendant la mesure n'a pas été conservé.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<point de terminaison de gestion>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nom du SVM>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/protocols/audit?svm.name=<nom du SVM>&fields=*"
   ```

   Vérifiez à la relecture `enabled`, `events.file_operations` et `log_path`. Mettre `authorization_policy_change` dans `events` a été refusé avec `Unexpected argument`.

   La SACL du parent audite les réussites (lecture et écriture) pour Everyone, avec `ContainerInherit` et `ObjectInherit`. Dans la mesure, le groupe de travail a écrit la SACL par SMB et le SVM joint à AD l'a posée par l'API REST ONTAP. Donnez d'abord `SeSecurityPrivilege` à l'utilisateur qui écrit par SMB.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<point de terminaison de gestion>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nom du SVM>"}, "name": "<nom du serveur CIFS>\\<utilisateur>", "privileges": ["sesecurityprivilege"]}'
   ```

   La SACL se relit avec `/api/protocols/file-security/permissions/<UUID du SVM>/<chemin commençant par le chemin de jonction, encodé en URL>`. La pose par la CLI ONTAP (`vserver security file-directory ntfs sacl`) n'a pas été mesurée.

6. Activez dans CloudTrail les événements de données de l'Access Point. La commande suivante est construite à partir de la valeur `resources.type` (`AWS::S3::AccessPoint`) de la documentation CloudTrail ; elle n'a pas été exécutée dans cette mesure. La mesure a utilisé un trail existant qui couvre tous les Access Points et un trail qui couvre les Access Points dont le nom commence par un préfixe donné.

   ```bash
   aws cloudtrail put-event-selectors --trail-name <nom du trail> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. Lisez les fichiers d'audit ONTAP et les journaux CloudTrail, puis rapprochez-les par clé et par heure. Le journal ONTAP est lisible après la fermeture du fichier (l'opération qui correspond à `rotate-log` d'ONTAP). Les événements de données CloudTrail se lisent dans les fichiers de journal du S3 de destination.

#### Résultats attendus

Conditions : ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, 1re génération `SINGLE_AZ_1` (1 024 GiB, 128 Mo/s), volume de style NTFS. Le SVM en groupe de travail et le SVM joint à AD sont sur des systèmes de fichiers différents. Au moins 3 fois par élément (1 fois pour l'exécution de la machine d'état et pour l'injoignabilité des contrôleurs de domaine). Le nombre de fois et les résultats par environnement figurent dans « [Résultats de la vérification des droits d'accès et de l'audit](#résultats-de-la-vérification-des-droits-daccès-et-de-laudit) ».

| Élément vérifié | Résultat attendu |
|---|---|
| Propriétaire et ACL des fichiers ingérés | Le propriétaire est l'utilisateur WINDOWS de l'Access Point. L'ACL est héritée du parent. Identique à `PutObject`. Les répertoires créés implicitement sont identiques |
| L'utilisateur de l'Access Point n'est pas dans l'ACL du parent | `CopyObject` échoue avec `AccessDenied` ; ni fichier ni répertoire n'est créé |
| Autorisations et refus par SMB | L'utilisateur autorisé peut lire et ajouter ; l'utilisateur non autorisé se voit refuser la lecture, l'ajout et le listage |
| Audit ONTAP (voie S3) | Sous un parent portant une SACL, `CopyObject` donne 4656 (Create Object), `Source=HTTP`, l'utilisateur apparaît seulement par son SID (nom `Not Present`). `GetObject` donne 4663 (Read Object). Aucun champ ne distingue `CopyObject` de `PutObject`. Sous un parent sans SACL : 0 enregistrement |
| Audit ONTAP (voie SMB) | `Source=CIFS`, nom d'utilisateur résolu |
| Événements de données CloudTrail | On lit l'appelant de `CopyObject` (`userIdentity`), la clé de destination, le compartiment et la clé sources (`x-amz-copy-source`). L'utilisateur côté système de fichiers n'apparaît pas |
| Objet avec métadonnées POSIX (`file-owner`, etc.) | Pas d'erreur ; propriétaire, ACL et heure de modification ne sont pas modifiés. `HeadObject` renvoie les valeurs transmises |

#### Lecture des échecs

| Symptôme | Ce qui a été constaté | Lecture et mesure à prendre |
|---|---|---|
| `CopyObject` échoue avec `AccessDenied` et rien n'est créé à destination | Avec une ACL de parent qui ne contient pas l'utilisateur de l'Access Point, 6/6 refusés en groupe de travail, 7/7 en SVM joint à AD | Lisez la DACL du parent avec `icacls` ou l'API REST ONTAP et vérifiez l'ACE de l'utilisateur de l'Access Point ou de son groupe. Après l'avoir ajoutée, ingérez de nouveau |
| Opération vers l'Access Point en `InvalidBucketState` (SVM joint à AD) | Dans une mesure où toutes les règles entrantes du groupe de sécurité du contrôleur de domaine avaient été supprimées (1 fois), `CopyObject` et `PutObject` ont échoué à partir de 65 secondes | Rétablissez le chemin (groupe de sécurité) vers les contrôleurs de domaine. Un `HeadBucket` réussi n'est pas une preuve de joignabilité. Après le rétablissement des règles, les échecs ont continué par intermittence jusqu'à environ 18 minutes (observé 1 fois) |
| `icacls /grant` ou `Set-Acl` échoue avec « No mapping between account names and security IDs » ou « Some or all identity references could not be translated » (groupe de travail) | Je pense que le client n'a pas pu traduire le SID de l'utilisateur local (non confirmé). Écrire directement le SID donne le même résultat | Écrivez seulement la DACL avec `SetAccessControl` de .NET (étape 2) |
| Après `icacls /inheritance:r`, même le propriétaire ne peut plus créer d'enfants | Reproduit sur 3 parents | Dans la même opération qui arrête l'héritage, ajoutez votre propre ACE |
| La lecture d'un utilisateur non autorisé semble réussir | La connexion précédente vers le même nom de serveur était restée, ou l'échec de connexion n'avait pas été vérifié (1 fois) | Après `net use * /delete /y`, utilisez le nom DNS et l'adresse IP pour distinguer les serveurs, vérifiez le code de sortie de la connexion et mesurez de nouveau |
| L'utilisateur d'administration ne peut ni lister le parent ni utiliser `icacls` (joint à AD) | L'utilisateur administrateur du répertoire, non placé dans l'ACL du parent, n'est pas membre de Domain Admins et n'a pas été traité comme administrateur de stockage du SVM | Placez aussi l'utilisateur d'administration dans l'ACL du parent |
| Le listage SMB donne « erreur réseau inattendue » au lieu d'un refus (joint à AD) | 1 fois sur 3 listages d'un utilisateur non autorisé | Cause non vérifiée. Comme pour un refus, lisez l'ACL du parent pour vérifier |
| Aucun enregistrement dans l'audit ONTAP | Sous un parent sans SACL : 0 enregistrement. Le journal n'est lisible qu'une fois fermé | Relisez la configuration pour voir si le parent a une SACL et si l'audit est `enabled`, puis lisez après avoir fermé le journal |

#### Procédure pour faire d'un utilisateur UNIX LDAP l'utilisateur du système de fichiers de l'Access Point

Pour un volume de style de sécurité UNIX, l'Access Point reçoit l'utilisateur du système de fichiers (UNIX) sous forme de nom, et ONTAP résout ce nom en UID et GID. La résolution dépend de la configuration du name service switch (ns-switch) du SVM. `passwd` et `group` ont tous deux besoin d'une source valide, comme `files` (les utilisateurs et groupes UNIX locaux d'ONTAP) ou `ldap` ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), consulté le 2026-12-09). Le champ `UnixUser` ne contient qu'un nom, et il n'existe pas de champ pour transmettre l'UID et le GID ([OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html), consulté le 2026-12-09). Avec un utilisateur UNIX LDAP, le propriétaire des fichiers ingérés devient le `uidNumber` et le `gidNumber` de LDAP.

Les commandes suivantes sont celles utilisées pour les mesures. Remplacez `<...>` par les valeurs de votre environnement. ONTAP REST est appelé avec `fsxadmin` sur le point de terminaison de gestion du système de fichiers. Les corps des requêtes sont reconstitués à partir de la configuration relue, et le texte complet des corps envoyés lors de la mesure n'a pas été conservé. Le serveur LDAP était OpenLDAP 2.6.10 (Ubuntu 24.04) dans le même VPC, port 389, en clair, avec lecture anonyme. Le port 389 est autorisé depuis le groupe de sécurité de FSx for ONTAP. LDAPS, STARTTLS et la liaison avec identifiants n'ont pas été mesurés (raison : temps).

1. Créez la configuration de client LDAP du SVM avec le schéma RFC 2307. Transmettez `schema` avec le nom de schéma par défaut d'ONTAP, `RFC-2307` (majuscules, trait d'union). ONTAP n'a pas accepté `rfc_2307` comme nom de schéma et l'a refusé avec le code 4915203 (une fois).

      ```bash
   curl -sk --user fsxadmin -X POST "https://<point de terminaison de gestion>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nom du SVM>"}, "servers": ["<adresse IP du serveur LDAP>"], "schema": "RFC-2307", "base_dn": "<DN de base>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/name-services/ldap?svm.name=<nom du SVM>&fields=*"
   ```

2. Mettez `passwd` et `group` du ns-switch à `files,ldap`. Le PATCH renvoie une tâche asynchrone, vérifiez donc par une relecture.

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<point de terminaison de gestion>/api/svm/svms/<UUID du SVM>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/svm/svms/<UUID du SVM>?fields=nsswitch"
   ```

3. Créez l'Access Point en indiquant dans `UnixUser` un nom présent dans LDAP. L'API de création renvoie `CREATING` que l'utilisateur ait pu être résolu ou non. Attendez avec `describe-s3-access-point-attachments` jusqu'à `AVAILABLE` ou `FAILED`. Lors des mesures, cela a pris de 12 à 45 secondes.

      ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<nom d'utilisateur présent dans LDAP>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <nom de l'Access Point> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <nom de l'Access Point> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. Ingérez (`CopyObject`, ou `targetPrefix` de la machine d'état). Le propriétaire du fichier se lit en nombre, en montant par NFS et en exécutant `ls -ln`. Dans un environnement sans association du domaine d'ID, NFSv4.1 a affiché 65534 comme propriétaire pour tous les utilisateurs, donc le propriétaire se vérifie en NFSv3 (tableau ci-dessous).

      ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <clé> --copy-source <compartiment source>/<clé>
   sudo mount -t nfs -o vers=3 <point de terminaison NFS du SVM>:/<chemin de jonction> /mnt/v3
   ls -ln /mnt/v3/<clé>
   ```

   La configuration du cache unix-user du SVM se lit avec la commande suivante. Lors des mesures, `ttl` a pris deux valeurs, la valeur par défaut `P1D` et `PT1M` (à la relecture avec `PT1M`, `ttl` et `negative_ttl` valaient tous deux `PT1M`).

      ```bash
   curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/name-services/cache/unix-user/settings/<UUID du SVM>"
   ```

#### Résultats attendus avec des utilisateurs LDAP

Conditions : ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, `SINGLE_AZ_1` de 1re génération (1 024 GiB, 128 Mo/s), volume de style de sécurité UNIX. Les utilisateurs LDAP sont `ldapuser1` (uid 20001, groupe principal gid 20100) et `ldapuser2` (uid 20002, groupe principal gid 20200). Le groupe `ldapgrp` (gid 20100) a pour seul membre `ldapuser1`. Le nombre d'essais et les conditions de chacun figurent sous [Résultats de la vérification de LDAP, d'OIDC, de l'audit UNIX et de l'attente de récupération](#résultats-de-la-vérification-de-ldap-doidc-de-laudit-unix-et-de-lattente-de-récupération).

| Élément à vérifier | Résultat attendu |
|---|---|
| Créer un Access Point avec un utilisateur qui n'existe que dans LDAP | `AVAILABLE` (3/3). `FAILED` avant la configuration de LDAP (1/1), avec `ldap` retiré du ns-switch (3/3), avec un nom absent de LDAP et du local (3/3) et avec un UID numérique donné comme nom (3/3). L'appel d'API réussit, et l'état passe à `FAILED` après 39 à 45 secondes |
| Propriétaire du fichier ingéré (NFSv3) | uid est le `uidNumber` de LDAP, gid est le `gidNumber` de LDAP (le groupe principal de l'utilisateur), mode 644. `ldapuser1` est 20001:20100 et `ldapuser2` est 20002:20200. Identique avec `CopyObject` et `PutObject` (3 fois chacun par Access Point). Le `memberUid` du groupe n'est pas utilisé |
| Propriétaire du même fichier (NFSv4.1) | L'utilisateur LDAP comme l'utilisateur UNIX local (témoin) apparaissent avec uid 65534 et gid 65534 (`nobody`). En NFSv3, la valeur numérique peut être lue. Non mesuré avec l'association du domaine d'ID configurée |
| Lecture d'un fichier de mode 640 (propriétaire 20001, groupe 20100) | uid 20001, gid 20100 (le côté dont le propriétaire et le groupe correspondent) lit 3/3 en NFSv3. uid 20002, gid 20200 reçoit 3/3 `Permission denied`. Identique en NFSv4.1 (une fois chacun). Par S3, `GetObject` réussit 3/3 avec l'Access Point de `ldapuser1` et donne `AccessDenied` 3/3 avec celui de `ldapuser2` |
| Serveur LDAP arrêté (`slapd` arrêté, port 389 fermé) | L'Access Point d'un utilisateur déjà résolu reste `AVAILABLE`, et `CopyObject` et `PutObject` continuent de réussir. Avec `ttl=P1D`, 28/28 en 5 minutes 8 secondes, et avec `ttl=PT1M`, 96/96 en 32 minutes 25 secondes. Pendant l'arrêt, un Access Point avec un nom déjà résolu devient `AVAILABLE` (3/3), et avec un nom jamais résolu `FAILED` (1/1). Lors d'un arrêt de 6 heures 0 minute 7 secondes (`ttl=PT1M`, 1 fois), `CopyObject` vers les 6 Access Points existants a réussi 150/150 et `MISCONFIGURED` n'est pas apparu. Pendant l'arrêt, la création a donné `AVAILABLE` 3/3 pour `ldapuser1` (résolu) et `FAILED` 3/3 pour `ldapuser9` (jamais résolu) |
| Modifier le `uidNumber` dans LDAP | Non répercuté. Un `PutObject` par un Access Point existant, par un nouvel Access Point et par un Access Point créé après avoir vidé le cache `unix-user` d'ONTAP ont tous créé des fichiers avec l'ancien uid, avec le `ttl` par défaut (`P1D`) comme avec `PT1M`, 3/3 chacun. Supprimer tous les Access Points de ce nom d'utilisateur et en recréer un a donné le nouvel uid (1/1). Ne supprimer que le premier en gardant les autres a donné l'ancien uid (1/1) |

De ces résultats, on retient les points suivants.

- L'utilisateur est transmis par son nom. Le traitement d'un UID numérique passé dans le champ du nom ne figure pas dans la documentation consultée (référence d'API et guide de l'utilisateur), et sur l'environnement réel le résultat a été `FAILED` 3/3.
- L'UID et le GID résolus ne sont pas recherchés dans LDAP à chaque requête. Observation : après modification du `uidNumber` de LDAP, l'Access Point existant comme un nouvel Access Point créé après avoir vidé le cache ont conservé l'ancien uid (3/3 chacun). La recherche LDAP propre à ONTAP (l'équivalent de `getpwbyname`) a renvoyé le nouvel uid. Ce que dit la spécification : le cache `unix-user` a un `ttl` par défaut de 24 heures et se vide en supprimant `user-by-name` ([settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html), vérifié le 2026-12-09). Les pages d'AWS n'indiquent pas à quel moment l'uid est décidé, à la création ou à chaque requête (aucune mention trouvée ; vérifié le 2026-12-10, pages parcourues : Troubleshooting S3 access point issues et OntapFileSystemIdentity). Jugement : la couche qui conserve l'ancien uid est extérieure au cache `unix-user`, et je ne connais pas son nom. Mon hypothèse est que « tant qu'un seul Access Point du même nom d'utilisateur subsiste, l'uid résolu en premier est utilisé ». Elle repose sur une observation chacune, et je n'ai pas confirmé le mécanisme. Étape suivante : si vous modifiez un `uidNumber`, supprimez tous les Access Points de cet utilisateur et recréez-les, puis vérifiez à la fois `ls -ln` (le fichier réel) et `vserver services access-check authentication show-creds -node <node> -vserver <SVM> -unix-user-name <name> -show-partial-unix-creds true` (la résolution d'ONTAP). Ne documentez pas que vider le cache ou raccourcir le `ttl` la rend effective. Le détail figure dans la [note de l'Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)
- Le comportement lors d'un arrêt de plus de 6 heures n'a pas été mesuré. Pendant un arrêt de 6 heures 0 minute 7 secondes (`ttl=PT1M`, 1 fois), les Access Points existants ne sont pas non plus passés à `MISCONFIGURED`. Lisez régulièrement `Lifecycle` et `LifecycleTransitionReason` avec `aws fsx describe-s3-access-point-attachments`.

#### Lecture d'un Access Point LDAP à l'état FAILED

| Symptôme | Ce qui a été vérifié | Lecture et conduite à tenir |
|---|---|---|
| Environ 40 secondes après la création, `Lifecycle=FAILED` et `LifecycleTransitionReason.Message` vaut `Failed to lookup the provided user in ONTAP.` | Avant la configuration de LDAP, avec un nom absent de LDAP et du local, avec un UID numérique et avec `ldap` retiré du ns-switch, 10 essais au total, tous de cette forme | Vérifiez dans l'ordre : (1) le nom existe-t-il dans LDAP (`ldapsearch`), (2) lisez la configuration LDAP du SVM (la relecture de l'étape 1), (3) `ldap` figure-t-il à la fois dans `passwd` et dans `group` du ns-switch, (4) le nom est-il transmis comme chaîne. Après correction, supprimez l'Access Point en `FAILED` avec `aws fsx detach-and-delete-s3-access-point --name <nom>` et recréez-le (l'Access Point en `FAILED` reste dans la liste) |
| `OntapError` de `LifecycleTransitionReason` est vide | Vide pour tous les `FAILED`, seul `Message` était renseigné | Le champ `OntapError` indiqué dans la référence d'API était vide pour cet échec. Lisez `Message` |
| On veut vérifier la résolution de noms dans ONTAP, mais `show-creds` renvoie `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` renvoie `405`, et `cluster/nodes` renvoie 0 élément (API REST de `fsxadmin`, une fois) | Le premier appel a renvoyé `405`, donc cette vérification n'a pas été possible par REST. Lors de la mesure du 2026-12-10, `show-creds` avec `-node`, `-vserver` et `-unix-user-name` a renvoyé `200` par la CLI privée REST (un appel chacun ; je n'ai pas confirmé si la différence de forme d'appel en était la cause). La réussite ou l'échec de la création de l'Access Point renseigne aussi |
| Juste après avoir remis le ns-switch à `files,ldap` | La création 70 secondes plus tard a donné `AVAILABLE` 3/3 | Après la remise en état, la création a été possible sans attendre |
| Création pendant que LDAP est arrêté | Un nom déjà résolu est devenu `AVAILABLE` (3/3), un nom jamais résolu `FAILED` (1/1) | Créez l'Access Point après le rétablissement de LDAP |

#### Configuration et vérification de TLS pour LDAP

Voici la décision pour utiliser TLS entre ONTAP et le serveur LDAP. Elle résume la mesure du 2026-12-10 (ONTAP 9.19.1P4D3, ap-northeast-1, `SINGLE_AZ_1` de 1re génération, un serveur OpenLDAP 2.6.10, une CA auto-signée, 3 essais par cas, lecture anonyme de LDAP). Les journaux du serveur et les réglages de chaque cas figurent dans la [note de l'Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

| Cas | Réglage LDAP d'ONTAP et certificat du serveur | Création de l'Access Point (3 essais) |
|---|---|---|
| Texte en clair (témoin) | Port 389, sans TLS | 3/3 `AVAILABLE` |
| STARTTLS | Port 389. La CA du serveur est installée sur le SVM et le SAN du certificat contient l'IP du serveur | 3/3 `AVAILABLE` (`STARTTLS` et `TLS established` dans le journal du serveur) |
| LDAPS | Port 636 (`ldaps_enabled`), même certificat | 3/3 `AVAILABLE` |
| Certificat signé par une CA non installée sur le SVM (3 essais chacun pour STARTTLS et LDAPS) | Identique | 6/6 `FAILED` |
| CN et SAN du certificat ne correspondant pas à l'IP du serveur (3 essais chacun pour STARTTLS et LDAPS) | Identique | 6/6 `FAILED` |
| Le serveur n'a pas TLS (STARTTLS) | `slapd` répond à STARTTLS par `Protocol error (2)` | 3/3 `FAILED` |

- Observation : le message de `FAILED` était toujours `Failed to lookup the provided user in ONTAP`, quelle que soit la cause (15/15). La cause figure dans l'état LDAP d'ONTAP (`GET /api/name-services/ldap/{svm.uuid}?fields=status`) : une CA non concordante donne `certificate verify failed (unable to get local issuer certificate)` et une adresse non concordante donne `hostname (<IP>) does not match CN`. ONTAP vérifie la connexion lors du `PATCH` de la configuration LDAP et a refusé un certificat invalide par `400` (`Certificate verification failed`). Avec `skip_config_validation=true`, la configuration a été acceptée et l'état est passé à `down`. ONTAP n'est pas revenu au texte en clair devant un certificat invalide. Un `PATCH` qui fixe le port 636 pour STARTTLS a été refusé par `400` (`Cannot use port "636" when "ldaps_enabled" is "false"`)
- Ce que dit la spécification : STARTTLS exige que le certificat de la CA racine auto-signée du serveur LDAP soit installé, et le port reste à la valeur par défaut 389 ([Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html), vérifié le 2026-12-10). Les champs REST figurent dans [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html) (vérifié le 2026-12-10). Je n'ai pas lu la page sur la procédure LDAPS
- Jugement : ce que je peux affirmer : STARTTLS et LDAPS fonctionnent quand vous installez la CA auto-signée sur le SVM, que le certificat du serveur est signé par cette CA et que l'adresse du serveur correspond au CN ou au SAN. Une CA non concordante, une adresse non concordante ou un serveur sans TLS empêchent la création de l'Access Point. Ce que je ne peux pas affirmer : l'expiration du certificat (raison : techniquement difficile ; `x509 -req` d'OpenSSL 3.0 ne peut pas créer un certificat dont la date d'expiration est passée), plusieurs serveurs LDAP et la spécification de la procédure LDAPS (raison : temps)
- Étape suivante : si `servers` contient une adresse IP, mettez la même IP dans le SAN du certificat. Après avoir modifié la configuration LDAP, lisez `GET /api/name-services/ldap/{svm.uuid}?fields=status` avant de créer un Access Point et vérifiez que l'état ne reste pas à `down`. Ne changez pas le port pour STARTTLS

#### Décisions pour l'ingestion sur un SVM joint à AD

Voici la mesure du 2026-12-09 au 2026-12-10 (UTC) : ONTAP 9.19.1P4D3, ap-northeast-1, `SINGLE_AZ_1` de 1re génération (1 024 GiB, 128 Mo/s), un SVM joint à AWS Managed Microsoft AD (NFS v4.1 et audit activés), ingestion avec `MapConcurrency=4` et `ApprovalSigning`. Le détail figure dans la [note de l'Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Propriétaire, ACL et audit (volume de style NTFS, Access Point WINDOWS) : j'ai exécuté 3 fois une ingestion de 5 fichiers, et 3/3 se sont terminées en `INGEST_VERIFIED`. Pour les 15 fichiers ingérés, le propriétaire était l'utilisateur de domaine de l'Access Point et l'ACL était héritée du parent. Les autorisations et refus SMB ont correspondu à l'attente dans 9 vérifications sur 9 (`authorized`, le même utilisateur que celui de l'ingestion, a été autorisé ; `denied` et `Admin`, qui n'est pas dans Administrators, ont été refusés). L'audit ONTAP a consigné 4656 et 4663 avec `Source=HTTP` et seulement un SID comme sujet (`SubjectUserName` valait `Not Present`)
- Utiliser le nom d'un utilisateur de domaine AD comme utilisateur d'un Access Point UNIX
  - Observation : la création s'est terminée en `FAILED` avec `AVDGOVK\authorized` et avec `authorized`, même avec une association `win_unix`. Après l'ajout d'un utilisateur UNIX du même nom aux fichiers du SVM, elle est passée à `AVAILABLE`, et l'API REST d'ONTAP a montré le propriétaire uid 21001, gid 1000 et le mode 644 (mêmes valeurs pour 2 fichiers sur 4 chacun)
  - Ce que dit la spécification : `UnixUser` doit se résoudre en uid et gid par passwd et group du ns-switch d'ONTAP (files, ldap). L'association de noms n'est pas mentionnée ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), vérifié le 2026-12-10 ; pages parcourues : la même page, `create-access-points.html`, `s3-ap-manage-access-fsxn.html`)
  - Jugement : `UnixUser` est résolu uniquement par passwd et group, et `win_unix` n'est pas utilisé. Pour utiliser un utilisateur AD avec un Access Point UNIX, les fichiers du SVM ou LDAP doivent contenir un utilisateur UNIX. Les nombres sont 1 essai chacun pour `AVDGOVK\authorized` et `authorized`, 3 essais pour `denied`, et 1 Access Point créé après l'ajout de l'utilisateur UNIX
  - Étape suivante : pour un Access Point sur un volume de style UNIX, fixez d'abord l'uid et le gid avec `vserver services name-service unix-user create` (ou LDAP), puis créez-le. Si vous avez besoin de la correspondance avec le SID d'AD, utilisez un volume de style NTFS et un Access Point WINDOWS
- Le client NFS affiche le propriétaire `65534`
  - Observation : l'API REST d'ONTAP a renvoyé l'uid 20001 (le témoin) et 21001, mais le client NFSv4 a affiché `65534 65534` pour le témoin et `21001 65534` pour `authorized`. Le client n'a ni utilisateur ni groupe du même nom
  - Ce que dit la spécification : ONTAP transmet le propriétaire NFSv4 par son nom, et le domaine d'ID est le domaine NIS, ou le domaine DNS s'il n'y en a pas ([Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html), vérifié le 2026-12-10)
  - Jugement : la différence d'affichage vient probablement d'un échec de la résolution des noms NFSv4 sur le client (hypothèse). La valeur dans ONTAP est le bon propriétaire. Cependant, `Domain` dans `idmapd.conf` n'était pas défini, et la concordance des domaines n'a pas été vérifiée
  - Étape suivante : comparez les uid par l'API REST d'ONTAP ou par NFSv3 avec `sec=sys`. Pour faire concorder les noms en NFSv4, créez sur le client des utilisateurs et des groupes du même nom
- Avec NFS Kerberos (`krb5`, `krb5i`, `krb5p`), le montage continue de fonctionner après la destruction du ticket
  - Observation : pour les fichiers ingérés, `authorized` a pu lire, lister et créer avec les trois modes, et `denied` a reçu `Permission denied` à la création avec `krb5` (3/3). Un nouveau montage sans ticket a reçu `Permission denied` même pour `authorized` (3/3). Quand j'ai exécuté `kdestroy` en gardant le montage, les lectures et les créations ont continué de réussir (3 essais). L'ingestion (`Source=HTTP`) ne s'accompagne pas d'une ouverture de session Kerberos (4624). L'ouverture de session Kerberos NFSv4 n'est pas apparue dans l'audit
  - Ce que dit la spécification : le contexte de sécurité RPCSEC_GSS est un état partagé par les deux extrémités et établi avec les identifiants ([rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html), vérifié le 2026-12-10). La page de manuel ne décrit pas le rapport entre la durée de vie du contexte et la suppression du ticket
  - Jugement : je pense que le contexte établi a continué d'être utilisé (non confirmé ; je n'ai pas attendu l'expiration du contexte). Un ticket expiré ou supprimé n'arrête pas forcément l'accès par un montage déjà utilisé
  - Étape suivante : pour couper l'accès, démontez. Je n'ai pas mesuré l'attente jusqu'à la fin de la durée de vie du ticket (10 heures par défaut) (raison : temps)
- Le montage NFS d'un volume de style NTFS avec `sec=sys` peut échouer avec `access denied by server`
  - Observation : le montage `sec=sys` a échoué deux fois et réussi la troisième. Entre-temps, j'ai modifié successivement la règle de la politique d'export, le cache d'identifiants NFS et l'association `unix_win` de root (`root` vers le compte machine)
  - Ce que dit la spécification : la page sur les exigences de NFS Kerberos (vérifiée le 2026-12-10) ne dit pas qu'un volume de style NTFS exige une association des utilisateurs UNIX vers les utilisateurs Windows
  - Jugement : la cause est l'un de ces éléments : `unix_win` de root, la règle de la politique d'export ou le cache, et je n'ai pas pu les séparer parce que j'ai modifié trois conditions. Je pense que la cause est `unix_win` de root (non confirmé)
  - Étape suivante : quand vous utilisez un volume de style NTFS par NFS, créez d'abord les associations `unix_win` pour root et pour chaque utilisateur UNIX. Pour séparer la cause, supprimez seulement `unix_win` de root et mesurez 3 fois si le montage échoue de nouveau (je ne l'ai pas fait dans cette mesure)
- 1 000 fichiers sous un parent dont l'héritage est désactivé
  - Observation : j'ai ingéré 1 000 objets de 1 KiB sous un parent dont l'héritage a été désactivé par `icacls /inheritance:r` (seulement `authorized`, `GrpA`, Administrators et SYSTEM). Les 4 exécutions se sont terminées avec 1 000/1 000 `INGEST_VERIFIED`, et l'ACL de chaque fichier ne contenait que les 4 principaux et pas Everyone (avec le parent témoin qui hérite de la valeur par défaut du volume, les 1 000 fichiers avaient Everyone en contrôle total). La durée a été de 705,5 secondes et 669,0 secondes pour les 2 exécutions seules, et de 642,5 secondes, 1 027,1 secondes et 637,4 secondes (parent témoin) pour les 3 exécutions lancées en même temps que d'autres. Les échecs et les limitations de Lambda ont été 0
  - Ce que dit la spécification : la simultanéité de l'ingestion est `MapConcurrency` (4 ici). La documentation publique d'AWS ne garantit pas la durée par fichier (pages parcourues : le README de ce pattern seulement ; je n'ai pas parcouru la documentation d'AWS)
  - Jugement : parmi les 3 exécutions simultanées, seule celle de 1 027,1 secondes a été lente, et je n'ai pas pu en identifier la cause. Ne généralisez pas une seule durée
  - Étape suivante : appuyez une estimation de durée sur les exécutions seules (669 à 705 secondes pour 1 000 fichiers à `MapConcurrency=4`), et mesurez séparément les exécutions en parallèle

#### Configuration avec une identité OIDC comme appelant

Dans cette configuration, l'appelant (celui qui appelle `CopyObject` et les autres opérations) est l'identité d'un IdP OIDC externe, et non un utilisateur ou un rôle IAM. Lors des mesures, l'IdP était un groupe d'utilisateurs Amazon Cognito. On enregistre un fournisseur OIDC dans IAM, et la stratégie d'approbation du rôle autorise `sts:AssumeRoleWithWebIdentity`. Le rôle assumé est autorisé par la stratégie de l'Access Point et la stratégie IAM. L'autorisation côté système de fichiers ne dépend pas de l'identité OIDC, mais de l'utilisateur du système de fichiers de l'Access Point.

1. Enregistrez le fournisseur OIDC dans IAM. L'émetteur (issuer) est `https://cognito-idp.<Région>.amazonaws.com/<ID du groupe d'utilisateurs>`, et l'ID client est l'ID du client d'application de Cognito. La commande suivante est écrite sous la forme de la documentation IAM, et le texte complet des arguments exécutés lors de la mesure n'a pas été conservé.

      ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<Région>.amazonaws.com/<ID du groupe d'utilisateurs> \
     --client-id-list <ID du client d'application>
   ```

2. Dans la stratégie d'approbation du rôle, écrivez des conditions sur `aud` et `sub`. `<ISS>` est l'émetteur sans `https://`, soit `cognito-idp.<Région>.amazonaws.com/<ID du groupe d'utilisateurs>`.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<ID de compte>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<ID du client d'application>", "<ISS>:sub": "<sub de l'utilisateur autorisé>"}}
     }]
   }
   ```

   Les clés de condition par défaut d'IAM pour OIDC sont `amr`, `aud`, `email`, `oaud` et `sub` ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), consulté le 2026-12-09). Si, pour restreindre par groupe, on écrit `<ISS>:cognito:groups` ou `<ISS>:groups` comme condition, `create-role` refuse avec `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` (2 fois). Lors des mesures, la restriction s'est faite par `sub`. La configuration qui filtre par groupe (une Lambda Pre token generation de Cognito place le nom du groupe dans `principal_tags`) figure dans « [Filtrage par groupe OIDC, expiration du jeton et SAML](#filtrage-par-groupe-oidc-expiration-du-jeton-et-saml) ». Une conception qui sépare les clients d'application (`aud`) par groupe côté groupe d'utilisateurs n'a pas été mesurée (raison : hors périmètre).

3. Dans la stratégie de l'Access Point, autorisez le rôle nommément et refusez tous les autres. Le rôle d'administration figure dans l'exception. La stratégie se rattache avec `aws s3control put-access-point-policy --account-id <12 chiffres> --name <nom de l'Access Point> --policy file://ap-policy.json`.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<ID de compte>:role/<rôle pour OIDC>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<Région>:<ID de compte>:accesspoint/<nom de l'Access Point>", "arn:aws:s3:<Région>:<ID de compte>:accesspoint/<nom de l'Access Point>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<Région>:<ID de compte>:accesspoint/<nom de l'Access Point>", "arn:aws:s3:<Région>:<ID de compte>:accesspoint/<nom de l'Access Point>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<ID de compte>:role/<rôle pour OIDC>", "arn:aws:iam::<ID de compte>:role/<rôle d'administration>"]}}}
     ]
   }
   ```

4. Assumez le rôle avec le jeton d'ID émis par l'IdP et appelez. Ne conservez pas le jeton dans un fichier, ou supprimez-le après usage.

      ```bash
   aws sts assume-role-with-web-identity --role-arn <ARN du rôle pour OIDC> --role-session-name <nom par utilisateur> --web-identity-token file://<fichier du jeton>
   ```

   Avec les identifiants temporaires renvoyés, appelez `aws s3api copy-object`. Pour distinguer les utilisateurs, n'utilisez pas le rôle mais le nom de session (`roleSessionName`) et `sub`.

Résultat de la mesure. Conditions : ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, volume de style UNIX. L'utilisateur de l'Access Point est un utilisateur UNIX local d'ONTAP (uid 30001, gid 30100).

| Élément à vérifier | Résultat attendu |
|---|---|
| Assumer le rôle avec le jeton d'un utilisateur autorisé et exécuter `CopyObject` | Prise du rôle réussie 3/3, `CopyObject` réussi 3/3 |
| Assumer le rôle avec le jeton d'un utilisateur non autorisé | 3/3 `AccessDenied` (`Not authorized to perform sts:AssumeRoleWithWebIdentity`). Le témoin où l'utilisateur autorisé assume un rôle dont le `sub` d'approbation est différent a aussi donné `AccessDenied` (1/1) |
| Refuser un autre rôle avec la stratégie de l'Access Point | Le rôle autorisé a réussi 3/3. Un rôle qui peut être assumé mais que la stratégie n'autorise pas a donné `AccessDenied` 3/3 (l'`errorMessage` de CloudTrail est `with an explicit deny in a resource-based policy`), et le fichier n'est pas créé. Le rôle SSO d'administration mis en exception a réussi 3/3 |
| Événement de gestion CloudTrail (`AssumeRoleWithWebIdentity`) | `userIdentity.type` est `WebIdentityUser`. L'identité OIDC reste dans `identityProvider` (issuer), `userName` (`sub`), `principalId`, `subjectFromWebIdentityToken`, `provider` et `audience` de `responseElements`, ainsi que dans `requestParameters.roleArn` et `roleSessionName` (11 réussis) |
| Événements de données CloudTrail (`CopyObject`, `GetObject`) | `userIdentity.type` est `AssumedRole` (et non `WebIdentityUser`). L'ARN du rôle porte le nom de session, et l'identité OIDC reste dans `federatedProvider` et `attributes` (`<ISS>:amr`, `:aud`, `:sub`) de `sessionContext.webIdFederationData`. Chaque `CopyObject` s'accompagne d'1 `GetObject` de `AWS Internal` |
| `AssumeRoleWithWebIdentity` en échec | 0 dans le trail utilisé (0 aussi avec `lookup-events`). Il y a eu 4 échecs. La raison pour laquelle ils n'apparaissent pas dans le trail n'a pas été vérifiée |
| Côté fichier (propriétaire et audit ONTAP) | Tous les fichiers issus de 6 créations OIDC et 6 créations SSO ont uid 30001 et gid 30100, et l'audit ONTAP montre 12 enregistrements avec `Source=HTTP` et `uid=30001 gid=30100`. Le `sub` OIDC, le rôle et le nom de session n'apparaissent ni dans le fichier ni dans l'audit |

« Qui » a appelé figure dans CloudTrail, et « avec quelle identité de fichier » la création a eu lieu figure dans l'audit ONTAP, donc rapprochez-les par clé et par heure. Le trail utilisé pour l'enregistrement CloudTrail était un trail existant que cette session n'avait pas créé.

Une configuration où S3 Access Grants accorde des permissions à une identité OIDC a aussi été essayée. La documentation de S3 Access Grants cite comme emplacements la valeur par défaut `s3://`, un compartiment et un préfixe dans un compartiment ([concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html), [locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html), consulté le 2026-12-09). La documentation de FSx for ONTAP cite comme autorisation d'un Access Point la stratégie IAM de l'appelant, la stratégie de l'Access Point, la stratégie du point de terminaison VPC, les SCP et l'utilisateur du système de fichiers ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html), consulté le 2026-12-09). Lors de la mesure, un grant sur un préfixe d'un compartiment à usage général a pu être créé, et `GetDataAccess` a renvoyé `s3://<compartiment>/t5/*` (témoin). Un grant ciblant un Access Point de FSx for ONTAP n'a pas pu être créé : avec l'alias donné comme compartiment, `InvalidAccessGrant` (un message indiquant que le compartiment S3 demandé est introuvable), et avec la forme de l'ARN de l'Access Point, `InvalidAccessGrant: The specified Access Grant is invalid` (une fois chacun). La restriction de l'appelant se fait donc avec la stratégie de l'Access Point et le rôle IAM. La stratégie d'approbation du rôle qui enregistre l'emplacement a exigé des conditions `aws:SourceArn` et `aws:SourceAccount` (avant de les ajouter, `InvalidIamRole`, une fois).

#### Filtrage par groupe OIDC, expiration du jeton et SAML

Voici la mesure du 2026-12-10. Le fournisseur d'identité était un groupe d'utilisateurs Amazon Cognito (Essentials, Lambda Pre token generation `V2_0`) pour OIDC et Keycloak 26.8.2 (`start-dev`) sur EC2 pour SAML. L'utilisateur de l'Access Point était un utilisateur UNIX local d'ONTAP (uid 30001, gid 30100). Le détail figure dans les notes de l'Adoption Playbook sur [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) et [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Filtrage par groupe (OIDC)
  - Observation : la Lambda a placé le nom du groupe dans `principal_tags.group` sous `https://aws.amazon.com/tags` dans le jeton d'ID. J'ai essayé `oidc-allowed` (dans le groupe `ingest-writers`) et `oidc-denied` (dans aucun groupe) avec 3 façons de filtrer, 6 essais chacune. Avec `aws:RequestTag/group` dans la stratégie d'approbation, la prise de rôle de `oidc-denied` a donné `AccessDenied` 6/6. Avec `aws:PrincipalTag/group` dans la stratégie d'identité du rôle, ou avec un `Deny` sur `aws:PrincipalTag/group` dans la stratégie de l'Access Point, la prise de rôle a réussi 6/6 et `CopyObject` a donné `AccessDenied` 6/6. `oidc-allowed` a réussi 6/6 avec chaque façon. Sans `sts:TagSession` dans la stratégie d'approbation, même l'utilisateur autorisé a reçu `AccessDenied` 6/6 (témoin). Les 42 fichiers créés avaient uid 30001 et gid 30100, et le `sub` et le groupe d'OIDC ne sont pas apparus comme propriétaire du fichier
  - Ce que dit la spécification : les clés de condition IAM pour OIDC sont `amr`, `aud`, `email`, `oaud` et `sub`, et un groupe ne peut pas être utilisé ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), vérifié le 2026-12-10)
  - Jugement : pour filtrer par groupe, le fournisseur d'identité doit transmettre le groupe comme balise de session (`principal_tags`) et la stratégie d'approbation doit autoriser `sts:TagSession`. Les 3 endroits où filtrer ont fonctionné
  - Étape suivante : choisissez un seul endroit où filtrer, et quand vous vérifiez un refus, distinguez une prise de rôle échouée (stratégie d'approbation) d'un `CopyObject` échoué (stratégie d'identité, stratégie de l'Access Point)
- Expiration du jeton
  - Observation : après `exp`, `AssumeRoleWithWebIdentity` a encore réussi jusqu'à 288 secondes et a renvoyé `ExpiredTokenException` à 308 secondes (la même limite pour 3 jetons sur 3, contrôlée à intervalles de 20 secondes). Une session déjà prise (`DurationSeconds=900`) a continué de réussir `CopyObject` 3/3 après l'expiration du jeton, et a renvoyé `ExpiredToken` 3/3 une fois 900 secondes écoulées depuis la prise de rôle
  - Ce que dit la spécification : IAM accorde un délai de grâce de 5 minutes après `exp` pour le décalage d'horloge ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), vérifié le 2026-12-10)
  - Jugement : la limite observée (288 à 308 secondes) correspond aux 5 minutes indiquées. Après l'expiration d'un jeton, vous pouvez encore prendre le rôle pendant 5 minutes, et une session prise fonctionne jusqu'à son expiration. Je ne sais pas si une session prise s'arrête quand vous invalidez le jeton (par exemple `GlobalSignOut` de Cognito ; raison : hors périmètre)
  - Étape suivante : pour couper un appelant, ne comptez pas sur l'expiration du jeton. Raccourcissez la session du rôle (`DurationSeconds`) ou refusez dans la stratégie de l'Access Point (un `Deny` a fonctionné 6/6 ; la modification de la stratégie pendant une session n'a pas été mesurée)
- Une prise de rôle échouée n'apparaît pas dans CloudTrail
  - Observation : les 101 événements `AssumeRoleWithWebIdentity` réussis avaient `userIdentity.type=WebIdentityUser`, et `requestParameters.principalTags` contenait `{"group":"ingest-writers"}` (87 événements) ou `{"group":"none"}` (14 événements). Les échecs (au moins 18 `AccessDenied` et au moins 20 `ExpiredTokenException`) ont donné 0 événement dans `lookup-events` pour ap-northeast-1 et us-east-1. Le `userIdentity.type` des événements de données était `AssumedRole`, le `sub` d'OIDC et d'autres éléments restaient dans `sessionContext.webIdFederationData`, et `principal_tags` n'apparaissait pas
  - Ce que dit la spécification : CloudTrail consigne les requêtes `AssumeRoleWithWebIdentity` non authentifiées, mais les requêtes qui ne remplissent pas les conditions pour être considérées comme légitimes peuvent ne pas être consignées ([Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html), vérifié le 2026-12-10)
  - Jugement : l'observation ne contredit pas la description, qui est conditionnelle. Je ne sais pas dans quelle condition un échec n'est pas consigné
  - Étape suivante : ne surveillez pas les échecs avec les seuls événements de gestion de CloudTrail. Utilisez ensemble les journaux de Cognito et ceux du fournisseur d'identité
- Appelants utilisant SAML 2.0
  - Observation (3 essais chacun) : `assume-role-with-saml` avec une SAMLResponse qui contient l'attribut Role a réussi 3/3 et `CopyObject` a réussi 3/3. Réutiliser la même SAMLResponse une fois de plus pendant sa validité a aussi réussi 3/3. Une SAMLResponse sans l'attribut Role a renvoyé `InvalidIdentityToken` (`Invalid base64 SAMLResponse`) 3/3. 330 secondes après l'émission, elle a renvoyé `ExpiredTokenException` (`Token must be redeemed within 5 minutes of issuance`) 3/3, alors que la session déjà prise a encore réussi `CopyObject` 3/3 après 330 secondes. Les 9 fichiers créés avaient uid 30001 et gid 30100, et le NameID de SAML n'apparaissait pas dans les fichiers
  - Ce que dit la spécification : l'attribut Role doit contenir une ou plusieurs paires rôle et fournisseur ([Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html), vérifié le 2026-12-10). Le message d'erreur et la réutilisation d'une SAMLResponse ne sont pas décrits (aucune mention trouvée ; pages parcourues : la même page et `troubleshoot_saml.html`)
  - Jugement : le refus suit la spécification, mais `Invalid base64 SAMLResponse` n'indique pas la cause (l'attribut Role manquant). Le lire comme « le base64 est cassé » et soupçonner l'encodage du fournisseur d'identité est un détour. Une SAMLResponse peut être réutilisée pendant 5 minutes. Après la réponse sans l'attribut Role, je n'ai pas séparé si la cause était la signature manquante, une valeur de Role qui n'est pas un ARN, ou la prise d'effet des réglages, parce que j'ai corrigé les 3 en même temps
  - Étape suivante : quand vous obtenez cette erreur, décodez la SAMLResponse et cherchez d'abord l'attribut Role. Comme une SAMLResponse peut être réutilisée, ne la conservez pas dans les enregistrements. Je n'ai pas mesuré lequel de `NotOnOrAfter` de `SubjectConfirmationData` (1 minute) et de `Conditions` (5 minutes) est effectif (raison : temps)
  - Enregistrement de l'appelant : l'événement de gestion CloudTrail `AssumeRoleWithSAML` est apparu 6 fois (correspondant aux 6 réussites), avec `userIdentity.type=SAMLUser`, le NameID dans `userName`, et `sAMLAssertionID` et `roleSessionName` dans `requestParameters`. Les 6 échecs ont donné 0 événement. Les événements de données sont `AssumedRole`, et le nom de session du rôle est le seul endroit qui désigne l'utilisateur

#### Procédure d'audit avec des ACE d'audit NFSv4 sur un volume UNIX

Pour un volume de style de sécurité UNIX, ce qu'audite ONTAP se décide avec des ACE d'audit de l'ACL NFSv4, à la place de la SACL de SMB. Conditions de la mesure : ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, volume de style UNIX (l'utilisateur de l'Access Point est root).

1. Activez l'ACL NFSv4 du SVM. Par défaut, `v40_features.acl_enabled` et `v41_features.acl_enabled` valent tous deux `false`. `nfs4_setfacl` n'est pas utilisable avant l'activation (installez `nfs4-acl-tools` sur le client).

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<point de terminaison de gestion>/api/protocols/nfs/services/<UUID du SVM>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/protocols/nfs/services/<UUID du SVM>?fields=protocol"
   ```

2. Activez l'audit ONTAP. Le volume des journaux se crée séparément avec l'API FSx, comme à l'étape 5 de NTFS (le chemin de jonction de cette mesure est `/audit_log`). Le corps est reconstitué à partir de la configuration relue.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<point de terminaison de gestion>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nom du SVM>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. Montez en NFSv4.1 et posez un ACE d'audit sur le répertoire parent de destination. `U` est un ACE d'audit, `f` et `d` sont l'héritage vers les fichiers et les répertoires, et `S` et `F` enregistrent la réussite et l'échec. À la relecture, on a vérifié l'ACE du parent et l'ACE hérité par un nouveau fichier créé en dessous (`U:SF:EVERYONE@:rwadxtTnNcCoy`).

      ```bash
   sudo mount -t nfs -o vers=4.1 <point de terminaison NFS du SVM>:/<chemin de jonction> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<parent>
   sudo nfs4_getfacl /mnt/v4/<parent>
   ```

4. Exécutez `CopyObject`, `PutObject` et `GetObject`, fermez le journal, puis lisez-le. Le fichier de journal (`audit_<nom du SVM>_D….xml`) a mis de 20 à 60 secondes à apparaître après la fermeture. Les lectures NFS sont restées à 0 enregistrement dans l'audit jusqu'à ce que le cache de pages du client soit vidé (`echo 3 > /proc/sys/vm/drop_caches`), car une lecture juste après l'écriture est servie par le cache.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<point de terminaison de gestion>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<nom du SVM>"}'
   ```

Résultat de l'enregistrement (sous un parent avec ACE d'audit NFSv4, 3 fois chacun, et 1 fois l'écriture NFSv4.1 avec `uid 20001`).

| Opération | Enregistrement d'audit | `Source` | Sujet |
|---|---|---|---|
| S3 `CopyObject`, `PutObject` | `4656 Create Object` (identique pour `CopyObject` et `PutObject`, aucun champ ne les distingue, et `4663 Write Object` n'est pas ajouté) | HTTP | `SubjectUnix Uid=0 Gid=1` (root de l'Access Point, numérique) |
| S3 `GetObject` | `4663 Read Object` | HTTP | identique |
| Écriture NFSv3 | `4656 Create Object` et `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| Écriture NFSv4.1 | `4656 Open Object`, `4663 Write Object`, `4658 Close Object` | NFSv4 | `Uid=0`, et pour l'écriture avec `uid 20001`, `Uid=20001 Gid=20100` (nombre, pas un nom) |
| Lecture NFS (après avoir vidé le cache. NFSv3 6 fois, NFSv4.1 3 fois) | `4663 Read Object` (en NFSv4, `4656` et `4658` s'y ajoutent) | NFSv3, NFSv4 | `Uid=0 Gid=0` |
| Toutes les opérations sous un parent sans ACE d'audit (S3 et NFS, 3 fois chacune) | 0 enregistrement | | |

Même avec l'ACE d'audit NFSv4, `CopyObject`, `PutObject` et `GetObject` (9/9) de l'Access Point n'ont pas donné `AccessDenied`. Avec le style UNIX, contrairement à l'enregistrement SMB de NTFS, `SubjectUnix` contient l'uid et le gid numériques et pas le nom d'utilisateur. Le sujet IAM n'apparaît pas dans l'audit. Pour retirer le volume des journaux, comme pour NTFS, on supprime d'abord la configuration d'audit ([Traitement des incidents](#traitement-des-incidents)).

#### Repères de conception

| Ce que vous voulez savoir | Où regarder | Ce que cet enregistrement n'indique pas |
|---|---|---|
| Quel principal IAM a copié, depuis quelle clé de quel compartiment, vers quelle clé | Événements de données CloudTrail (`userIdentity`, `x-amz-copy-source`, `key`) | L'utilisateur côté système de fichiers (pas même son SID) |
| Quelle identité de fichier (SID) a créé et lu quel chemin | Audit ONTAP (`Source=HTTP`). Seulement sous un parent portant une SACL | Le principal IAM, l'adresse IP de l'appelant (`SubjectIP` est une adresse côté AWS), le fait qu'il s'agit d'une copie, la lecture de la source de la copie |
| Qui a ouvert par SMB | Audit ONTAP (`Source=CIFS`) | Les opérations de la voie S3 |

Les deux tableaux suivants résument, pour chaque type d'identité, ce qui apparaît dans le fichier et dans les enregistrements. Le premier porte sur le type d'utilisateur du système de fichiers de l'Access Point, le second sur le type d'identité de l'appelant.

| Utilisateur du système de fichiers de l'Access Point | Propriétaire du fichier ingéré | Sujet dans l'audit ONTAP (chemin S3) |
|---|---|---|
| Utilisateur local du serveur CIFS en groupe de travail (WINDOWS) | `<nom du serveur CIFS>\<nom d'utilisateur>`, et le groupe est `<nom du serveur CIFS>\None` | Le SID seulement. `SubjectUserName` vaut `Not Present` |
| Utilisateur de domaine AD (WINDOWS) | `<domaine>\<nom d'utilisateur>`, et le groupe est `Domain Users` | Le SID seulement. `SubjectUserName` vaut `Not Present` |
| Utilisateur UNIX LDAP (UNIX) | uid est le `uidNumber` de LDAP et gid est le `gidNumber` de LDAP (les nombres lus en NFSv3) | Audit avec un utilisateur LDAP non mesuré (raison : temps). Avec un utilisateur UNIX local, uid et gid numériques |
| Utilisateur UNIX local d'ONTAP (UNIX) | uid et gid du unix-user d'ONTAP (`localuser1` de la mesure vaut 30001:30100) | uid et gid numériques dans `SubjectUnix` (`uid=30001 gid=30100`). root est `Uid=0 Gid=1`. Le nom n'apparaît pas |

| Identité de l'appelant | Sujet dans CloudTrail | Apparaît-elle comme propriétaire du fichier et dans l'audit ONTAP ? |
|---|---|---|
| Rôle IAM (y compris les rôles d'Identity Center) | `userIdentity.type` de l'événement de données est `AssumedRole`. L'ARN du rôle et le nom de session apparaissent. Un utilisateur d'Identity Center apparaît dans `onBehalfOf` | Non. Le propriétaire et le sujet de l'audit sont l'utilisateur du système de fichiers de l'Access Point |
| Identité OIDC (`AssumeRoleWithWebIdentity`) | L'événement de gestion est `WebIdentityUser` (`identityProvider`, et `userName` est `sub`). L'événement de données est `AssumedRole`, et l'identité OIDC reste dans `sessionContext.webIdFederationData` | Non. Le propriétaire et le sujet de l'audit sont l'utilisateur du système de fichiers de l'Access Point |

- Les deux enregistrements d'audit ont des rôles différents ; rapprochez-les par clé et par heure. Les fichiers de journal CloudTrail ont été déposés dans S3 de 9 à 457 secondes après l'événement (9 à 301 secondes pour 36 enregistrements en groupe de travail, 10 à 457 secondes pour 122 enregistrements en SVM joint à AD). Le journal ONTAP n'est lisible qu'après sa fermeture. Chaque `CopyObject` s'accompagne d'un enregistrement `GetObject` (`AWS Internal`) pour la lecture de la source ; écartez-les quand vous comptez
- Le tableau de compatibilité de S3 Access Points de FSx for ONTAP indique que `PutObjectAcl` n'est pas pris en charge ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). L'ACL d'un fichier ingéré est donc déterminée uniquement par l'héritage depuis le parent de destination. Posez l'ACL sur le parent avant l'ingestion. L'effet d'une modification de l'ACL du parent après l'ingestion sur les fichiers déjà ingérés n'a pas été mesuré (raison : hors périmètre)
- Le propriétaire des fichiers ingérés et des répertoires créés implicitement est toujours l'utilisateur de l'Access Point. La personne qui a lancé l'ingestion n'apparaît pas comme propriétaire ; suivez-la dans CloudTrail. Pour une consultation par service, placez dans l'ACL du parent le groupe qui consulte, et ne donnez à l'utilisateur de l'Access Point que l'étendue nécessaire à l'ingestion. Le droit mesuré est Modifier (Modify) ; savoir si un droit plus restreint suffit pour ingérer n'a pas été mesuré (raison : temps)
- Les métadonnées POSIX (`file-owner`, `file-group`, `file-permissions`, `file-mtime`) ne sont pas répercutées sur le propriétaire, l'ACL ni l'heure de modification d'un volume NTFS. La réponse de `HeadObject` contient les métadonnées transmises, pas le propriétaire réel du fichier ; ne l'utilisez donc pas pour vérifier les droits. `reapply.sh` restitue des attributs POSIX sur NFS ; il ne restitue ni les ACL NTFS ni le propriétaire ([Réapplication des attributs](#réapplication-des-attributs))
- Avant le retrait, supprimez la configuration d'audit du volume pour lequel l'audit ONTAP est activé et du volume de journaux. Quand la configuration d'audit est restée, la suppression du volume de journaux ne s'est pas terminée et la suppression du SVM s'est arrêtée avec `BadRequest` ([Traitement des incidents](#traitement-des-incidents))
- Instantanés, SnapMirror et ARP sont des réglages du volume de destination de l'ingestion. Ils n'ont pas été configurés dans les mesures de cette section. Le comportement des instantanés et de SnapMirror avec ce pattern figure dans « Comportements confirmés par les exécutions de bout en bout »

## Opérations d'approbation

### Règles d'approbation

L'approbation est la décision d'une personne qui juge s'il est acceptable de supprimer. La concordance de la vérification des copies est un signal auxiliaire et ne remplace pas la décision. Les règles de conservation et d'élimination, la législation et la détermination des données soumises à une conservation légale sont hors du périmètre de ce pattern et relèvent de l'organisation de l'utilisateur.

| Rôle | Ce qu'il décide | Opération dans ce pattern |
|---|---|---|
| Propriétaire des données | Les dossiers et le nombre de jours, le retrait des données soumises à une conservation légale, les exigences de restauration après le déplacement | Décide les entrées de lancement (`prefix`, `olderThanDays`, `excludePrefixes`). Prend la décision d'approbation |
| Personne qui lance | Saisir correctement les entrées | `start-execution`. Indique son propre ARN dans `requestedBy` |
| Approbateur | Si la liste peut être approuvée | `send-task-success` ou `send-task-failure`. Utilise un rôle IAM distinct de celui de la personne qui lance |
| Responsable de l'exploitation | Destinataire des notifications, réponse aux alarmes, point d'entrée des demandes de restauration | Abonnement à la rubrique de notification, réponse aux alarmes |
| Responsable de l'audit | Contrôle des enregistrements d'approbation et de suppression | Exécute `tools/verify_approval_chain.py` avec le rôle désigné dans `AuditPrincipalArn` |

L'approbateur vérifie les éléments suivants dans la notification et le manifeste (`manifests/<runId>.json`). Le manifeste contient la condition de sélection (`selectionRule`) et la date de modification de chaque fichier (la date de dernier accès quand ONTAP l'a renvoyée).

| Ce qu'il regarde | Décision |
|---|---|
| Nombre et taille totale | Est-ce dans la plage attendue ? Refuser si l'ordre de grandeur est différent |
| Préfixe des clés | Uniquement les dossiers visés ? Aucune donnée soumise à conservation légale n'est-elle incluse ? |
| Date de dernière modification ou de dernier accès | Conforme à la condition de sélection (`olderThanDays`) ? |
| Classe de stockage et durée de stockage minimale | La classe choisie et la durée de stockage minimale (90 ou 180 jours) sont-elles acceptables ? |
| Présence d'une seconde copie | S'il n'y en a pas, après la suppression, l'objet du compartiment d'archivage devient l'unique copie. Est-ce acceptable ? |
| Présence de fichiers de plus de 50 GiB | S'il y en a, ils ne peuvent pas être restaurés vers l'Access Point. Une extraction depuis le compartiment suffit-elle ? |
| Durée de conservation de la sauvegarde | Pour l'approbation d'une suppression, la notification comporte une phrase invitant à vérifier la durée de conservation de la sauvegarde. Avant la suppression, vérifiez qu'une sauvegarde existe |

L'approbation est une opération en CLI. Si le propriétaire des données n'utilise pas la CLI, il examine la liste et approuve par un ticket ou équivalent, et un responsable de l'exploitation qui détient le rôle IAM d'approbation exécute `send-task-success`. Dans ce cas, `approver` est l'ARN du responsable de l'exploitation qui a exécuté la commande ; conservez donc l'enregistrement de la décision du propriétaire ailleurs, par exemple dans le ticket. Vous pouvez inscrire dans `reference` le numéro de ce ticket, par exemple (`send-task-success` dans « Commandes d'approbation » ci-dessous).

### Commandes d'approbation

La notification d'approbation ne contient pas le jeton. Le jeton se trouve dans un SecureString de Systems Manager Parameter Store (`/<stack>/approvals/<runId>`). `<runId>` figure dans l'objet de la notification (`Approval needed: archive run <runId>`). L'approbateur est une personne qui a l'autorisation de lire ce paramètre et l'autorisation `states:SendTaskSuccess`.

La notification indique la condition de sélection, la classe de stockage et la durée de stockage minimale, la taille lisible par une personne et le SHA-256 du manifeste. Le manifeste conserve dans l'état de l'exécution le condensat au moment où l'exécution l'a écrit ; si le manifeste enregistré au moment de l'enregistrement de l'approbation diffère de ce condensat, rien n'est approuvé et le résultat est `MANIFEST_CHANGED`. Le SHA-256 de la notification sert à l'approbateur à comparer avec le condensat du manifeste qu'il a obtenu, par exemple avec `aws s3api get-object`.

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<numéro de ticket, etc., trace de l'accord du propriétaire des données>\"}"
# Refus :
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<motif>"
```

`reference` est facultatif et est une chaîne de 256 caractères au plus. Il est inscrit dans le registre (`approvalReference`), dans `manifests/<runId>-approval.json` et, quand `ApprovalSigning=true`, dans l'enregistrement signé. Une fois dans l'enregistrement signé, une modification de la valeur du registre fait échouer la vérification. Une valeur qui n'est pas une chaîne ou qui dépasse 256 caractères donne `INVALID_REFERENCE` et rien n'est approuvé.

Après l'approbation, la fonction `approval` compare `approver` avec `requestedBy` du lancement (`RequireSeparateApprover=true`, par défaut). S'il s'agit du même principal, aucun élément ne passe à `APPROVED` et l'exécution se termine par `APPROVAL_REFUSED`. L'ARN d'un rôle et l'ARN d'une session de ce rôle sont traités comme le même principal. Sinon, chaque fichier de la liste passe à `APPROVED` dans le registre, et `approvedBy`, `approvedAt` et l'ARN de l'exécution sont enregistrés. La fonction `delete` ne supprime que les fichiers qui portent cet enregistrement. Même si vous appelez la fonction directement, un fichier sans enregistrement d'approbation n'est pas supprimé.

`approver` et `requestedBy` sont tous deux des déclarations de l'appelant. La comparaison entre la personne qui lance et l'approbateur est une comparaison de deux valeurs déclarées : ce n'est pas un mécanisme qui impose qu'un autre principal approuve, et ce pattern ne prétend pas l'imposer. `deletedBy` du registre est tiré de `approvedBy` du registre. Ce qui indique le principal qui a réellement lancé et celui qui a approuvé, ce sont les `userIdentity` des événements CloudTrail `StartExecution` et `SendTaskSuccess`. Pour garantir la séparation des tâches par principal, séparez les rôles IAM de lancement et d'approbation. Le contrôle a posteriori se fait par rapprochement avec CloudTrail (« Rapprochement avec CloudTrail »).

### Portée de l'approbation et traitement du jeton

La fonction `delete` ne supprime que les éléments qui remplissent les trois conditions suivantes. Le registre est `APPROVED`. `approvalExecutionArn` est identique à l'ARN de l'exécution appelante (`claim`). `approvedAt` date de moins de `ApprovalValidityHours` (24 heures par défaut). Si vous arrêtez l'exécution après l'approbation, les éléments `APPROVED` restent. Leur `approvalExecutionArn` ne correspond pas au `claim` d'une autre exécution : même si vous appelez directement la fonction `delete`, le résultat est `NOT_APPROVED`. Il en va de même pour une approbation dont la durée est dépassée. `reconcile` remet les éléments restants à `VERIFIED`. Si vous passez comme `claim` l'ARN de l'exécution arrêtée elle-même (il figure dans le registre), la fonction refuse tant que cette exécution n'est pas `RUNNING`. Elle refuse aussi quand elle ne peut pas lire l'état de l'exécution.

Le jeton de tâche est supprimé dans les cas suivants. Quand l'approbation est acceptée, et quand une approbation du même principal que la personne qui lance est refusée (dans les deux cas par la fonction `approval`). Après un refus d'approbation, une expiration ou un échec de l'exécution (par la fonction `summarize` pour l'archivage, par la fonction `ingest` pour l'ingestion). Un jeton qui reste parce que l'exécution n'est pas allée jusque-là est supprimé par la fonction `watchdog` une fois dépassé le délai d'expiration de l'approbation augmenté d'une heure. Le paramètre Parameter Store du jeton est chiffré avec la clé KMS gérée par le client de la pile (sortie `ApprovalTokenKeyArn`).

Outre Parameter Store, le jeton figure dans l'entrée de l'exécution Step Functions (la charge utile que `RequestApproval` transmet à la fonction Lambda). Je n'ai pas vérifié si le jeton subsiste dans l'historique de l'exécution (`GetExecutionHistory`). S'il subsiste, un principal autorisé à utiliser `states:GetExecutionHistory` peut lire le jeton sans autorisation sur Parameter Store ni KMS. `states:SendTaskSuccess` et `states:SendTaskFailure` ne peuvent pas être limités à une ressource dans IAM ([Référence d'autorisation de Step Functions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), vérifié le 2026-11-26) et ne peuvent donc pas être restreints aux seules exécutions de cette machine d'état. Quiconque détient le jeton peut approuver cette exécution. Par conséquent, n'accordez à un rôle qui n'est pas un principal d'approbation ni `states:SendTaskSuccess` ni `states:SendTaskFailure`, ni non plus `states:GetExecutionHistory`.

### Exemple de rôle d'approbateur et de rôle de personne qui lance

L'ordre de création compte. Créez le rôle d'audit avant le déploiement, car vous passez son ARN à `AuditPrincipalArn` et que la stratégie de clé le désigne par son nom. L'instruction `kms:Decrypt` du rôle d'approbateur se crée après le déploiement, car l'`ApprovalTokenKeyArn` de `Resource` figure dans les sorties de la pile déployée. Dans la première version de l'instruction, vous pouvez mettre `key/*` (toutes les clés KMS du compte) dans `Resource` et restreindre avec la condition `kms:ViaService`. Une fois la sortie obtenue, remplacez-le par `ApprovalTokenKeyArn`. Lors de la vérification du 2026-12-08, j'ai créé séparément un rôle d'approbateur et un rôle de personne qui lance, et je les ai assumés dans des sessions distinctes du même compte pour faire passer l'exécution.

Exemple de stratégie IAM du rôle d'approbateur. N'attachez pas `StartExecution` à ce rôle.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadApprovalToken",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    },
    {
      "Sid": "DecryptApprovalToken",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "<ApprovalTokenKeyArn>",
      "Condition": {"StringEquals": {"kms:ViaService": "ssm.<region>.amazonaws.com"}}
    },
    {
      "Sid": "ReportApproval",
      "Effect": "Allow",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure"],
      "Resource": "*"
    }
  ]
}
```

Exemple de rôle de la personne qui lance. Il refuse explicitement l'approbation et la lecture du jeton.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "StartArchiveRuns",
      "Effect": "Allow",
      "Action": "states:StartExecution",
      "Resource": ["<ArchiveStateMachineArn>", "<RestoreStateMachineArn>"]
    },
    {
      "Sid": "NeverApproveOrReadTheToken",
      "Effect": "Deny",
      "Action": ["states:SendTaskSuccess", "states:SendTaskFailure", "states:GetExecutionHistory"],
      "Resource": "*"
    },
    {
      "Sid": "NeverReadApprovalTokens",
      "Effect": "Deny",
      "Action": "ssm:GetParameter",
      "Resource": "arn:aws:ssm:<region>:<account>:parameter/<stack>/approvals/*"
    }
  ]
}
```

N'attribuez pas en même temps le rôle d'approbateur et le rôle de personne qui lance à la même personne. Dans une organisation où une même personne peut utiliser les deux rôles, cette séparation ne peut être maintenue que par l'organisation du travail (séparation de la demande et de l'approbation).

## Détection de la falsification des enregistrements d'approbation

Le registre et le manifeste sont des données que peut modifier tout principal autorisé à écrire dans la table ou le compartiment. Si l'on pouvait réécrire qui a approuvé ou quelles sont les sommes de contrôle d'un fichier, la fonction `delete` se conformerait à cette réécriture. Avec `ApprovalSigning=true` (par défaut), chaque approbation acceptée est signée avec une clé asymétrique AWS KMS, chaînée à la signature précédente, et la fonction `delete` vérifie cette signature avant de supprimer. La conception prolonge deux mécanismes publics. La [validation de l'intégrité des fichiers journaux CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) signe un fichier de condensat toutes les heures, et cette signature contient celle du condensat précédent ([validation personnalisée](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)). Pour la [signature asymétrique d'AWS KMS](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/), la stratégie de la clé détermine qui peut signer, et les appels à [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) sont enregistrés dans CloudTrail. Ce mécanisme détecte les modifications ; il ne les empêche pas. Ce pattern n'utilise aucun réglage de conservation tel que S3 Object Lock.

### Contenu signé, principal qui signe et principal qui vérifie

Quand elle accepte une approbation (après la vérification de l'approbateur et avant de passer un élément à `APPROVED`), la fonction `approval` construit une charge utile JSON normalisée (clés en ordre croissant, sans espaces, UTF-8, sans nombres à virgule flottante) et signe son SHA-256 avec la clé de la pile (`ECC_NIST_P256`, `ECDSA_SHA_256`). La charge utile contient `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (la même valeur que celle écrite dans le registre), `manifestKey`, `manifestSha256` (le SHA-256 des octets du manifeste enregistré), `items` (key, size, ETag, sha256 et crc64nvme tels qu'ils figurent dans le registre, triés par clé) et `prevSignature`. L'enregistrement `manifests/<runId>-approval-signed.json` contient la charge utile, `payloadSha256`, `signature` en base64, `keyId` et `signingAlgorithm`. Chaque élément du registre approuvé reçoit `approvalSigKey` et `approvalPayloadSha256`.

`prevSignature` est la signature de la tête de la chaîne, c'est-à-dire de l'élément du registre `#CHAIN`/`head`. La tête est déplacée par une mise à jour conditionnelle sur la signature précédente : deux approbations simultanées ne peuvent donc pas désigner la même signature précédente. Celle qui perd lit la nouvelle tête et signe à nouveau, jusqu'à 10 fois ; si elle épuise ses tentatives, l'approbation échoue et rien ne passe à `APPROVED`. Une nouvelle tentative de la même approbation (Step Functions réessaie la tâche) ne réutilise, comme écrit par la première tentative, que l'enregistrement de la même exécution et du même approbateur. L'approbation d'une exécution qui fait un `resume` du même `runId` n'écrase pas l'enregistrement précédent : elle s'ajoute à la même chaîne comme enregistrement de l'itération suivante `manifests/<runId>/resume-<n>-approval-signed.json` (`n` à partir de 2 ; la limite est indiquée dans « Reprise après une suppression interrompue »). Le manifeste de cette itération n'écrase pas non plus `manifests/<runId>.json` de la première : il est écrit dans `manifests/<runId>/resume-<n>.json` (la liste des éléments est dans `resume-<n>-items.json` au même endroit), et `manifestKey` de l'enregistrement le désigne. Comme `/` n'est pas autorisé dans `runId`, aucune autre exécution n'écrit à cette clé.

| Opération | Principal | Mécanisme d'application |
|---|---|---|
| `kms:Sign` | Seulement le rôle de la fonction `approval` | Stratégie de clé. La déclaration de la racine du compte n'inclut ni `kms:Sign` ni `kms:CreateGrant`. Cependant, un principal autorisé à utiliser `kms:PutKeyPolicy` peut réécrire la stratégie de clé et s'autoriser à signer (ligne « Gestion de la clé » de ce tableau) |
| `kms:Verify`, `kms:GetPublicKey` | Rôle de la fonction `delete`, rôle de la fonction `ingest` si l'ingestion est déployée (sans `kms:Sign`), et `AuditPrincipalArn` s'il est configuré | La stratégie de clé et la même autorisation dans la stratégie IAM du rôle |
| Gestion de la clé | Racine du compte (y compris la modification de la stratégie de clé `kms:PutKeyPolicy` et la programmation de la suppression `kms:ScheduleKeyDeletion`) | CloudTrail enregistre `PutKeyPolicy` et `ScheduleKeyDeletion` |

Avant `DeleteObject` (après la vérification du claim et de la durée de validité), la fonction `delete` lit l'enregistrement que l'élément désigne, recalcule le condensat à partir de `payload`, appelle `kms:Verify` avec l'ID de clé de la pile (elle n'utilise pas `keyId` du fichier, qui peut être réécrit), puis rapproche l'élément du registre de l'élément signé. Elle compare `approvedBy`, `approvedAt`, l'ARN de l'exécution, `requestedBy`, size, ETag et les sommes de contrôle. Si l'enregistrement est absent, si `kms:Verify` échoue (ou n'aboutit pas), ou si l'un des éléments diffère, elle renvoie `NOT_APPROVED` (status `approval signature invalid`) et ne supprime rien. Avec `ApprovalSigning=false`, aucune clé n'est créée, et les fonctions `delete` et `ingest` ne vérifient pas de signature.

Coût : une clé KMS asymétrique, un `Sign` par approbation et un `Verify` par fichier que la fonction `delete` doit supprimer (l'enregistrement vérifié est mis en cache au sein d'un appel, et un appel traite un fichier). Les tarifs ne sont pas écrits ici. Vérifiez la Région et la date, et prenez-les sur [Tarification d'AWS KMS](https://aws.amazon.com/kms/pricing/). Ce qui a été vérifié sur AWS figure dans « Résultats de la vérification des signatures d'approbation » du « Journal des mesures ».

### Conservation de la clé de signature

La clé de signature subsiste après la suppression de la pile (`DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`). C'est parce que, si la clé disparaissait, il deviendrait impossible de vérifier avec `kms:Verify` les enregistrements de signature restant dans le compartiment d'archivage. Il faut connaître les 5 points suivants.

- Le coût mensuel de la clé subsiste. Selon la tarification d'AWS KMS, une clé coûte 1 dollar US par mois (calculé à l'heure, même tarif pour une clé asymétrique). Les requêtes de signature et de vérification sont facturées à part ([Tarification d'AWS KMS](https://aws.amazon.com/kms/pricing/), vérifié le 2026-12-08. Les tarifs changent : vérifiez la Région et la date). Une clé dont la suppression est programmée n'est pas facturée (même page)
- L'alias (`alias/<stack>-approval-signing`) disparaît avec la pile. Avant de supprimer la pile, notez l'ID de clé de la sortie `ApprovalSigningKeyArn`. Après la suppression, cherchez dans la liste de `aws kms list-keys` la clé dont la description est `Signs the <stack> approval records`
- La clé subsiste aussi lors d'une mise à jour qui passe `ApprovalSigning` à `false`. Selon AWS, `Retain` s'applique aussi quand une mise à jour de pile retire la ressource de la pile ([DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html), vérifié le 2026-12-08). Sur un environnement réel, la mise à jour `true` → `false` a fait disparaître l'alias en gardant la clé, et la mise à jour `false` → `true` a créé une nouvelle clé (2026-12-08, une fois ; constaté dans les événements de la pile)
- Si vous passez `ApprovalSigning` de `true` à `false` puis à `true`, toutes les ingestions approuvées avant le changement sont refusées. En effet, les fonctions `delete` et `ingest` appellent `kms:Verify` avec la clé de la variable d'environnement de la fonction (la clé actuelle de la pile), et non avec le `keyId` de l'enregistrement signé (confirmé en lisant l'implémentation). Sur un environnement réel, les 10 fichiers de 2 ingestions approuvées avant le changement ont été refusés avec `NOT_APPROVED` et la raison `APPROVAL_SIGNATURE_INVALID` (`kms:Verify failed: KMSInvalidSignatureException`) (2026-12-08). Le refus de `delete` pour l'archivage a été déduit de la lecture du même code de vérification, sans observation sur un environnement réel. Changez la valeur quand aucune exécution n'attend l'approbation. Après le changement, refaites l'approbation des ingestions et suppressions approuvées mais non exécutées (pour l'archivage, `reconcile` et `resume` ; pour l'ingestion, un nouveau `runId`). Je n'ai pas vérifié si un enregistrement antérieur au changement peut être vérifié avec l'ancienne clé
- Quand elle devient inutile, programmez sa suppression avec `aws kms schedule-key-deletion --key-id <ID de clé>` une fois la durée de conservation des enregistrements d'approbation écoulée

Juste après le déploiement, récupérez la clé publique et placez-la dans un lieu de conservation distinct du compartiment d'archivage (par exemple un compte d'audit). Avec la clé publique, vous pouvez vérifier avec `tools/verify_approval_chain.py --offline-public-key` même après la disparition de la clé.

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### Exécution de l'outil d'audit

`tools/verify_approval_chain.py` énumère tous les `*-approval-signed.json` et les clés des itérations de `resume` (`<runId>/resume-<n>-approval-signed.json`) et les parcourt dans l'ordre de la chaîne (l'ordre où chaque enregistrement porte la signature précédente dans `prevSignature` ; le premier est celui dont `prevSignature` est vide). Il ne les trie pas par `approvedAt`. Pour les approbations simultanées, `approvedAt` est pris avant la mise à jour conditionnelle de la tête de la chaîne ; deux approbations à quelques millisecondes d'écart peuvent donc se chaîner dans l'ordre inverse de l'heure. Les enregistrements qu'il n'a pas pu parcourir (bifurcation, absence, `prevSignature` réécrit) sont ajoutés à la fin dans l'ordre de l'heure, avec un `BREAK` sur `prevSignature`. Pour chaque enregistrement, il vérifie les points suivants.

- La signature est vérifiable
- `prevSignature` est égal à la signature de l'enregistrement précédent
- La dernière signature est égale à la tête de la chaîne du registre
- La valeur de `manifestSha256` recalculée à partir du manifeste désigné par `manifestKey` de l'enregistrement est égale à celle de l'enregistrement. C'est `manifests/<runId>.json` pour la première itération et `manifests/<runId>/resume-<n>.json` pour une itération de `resume`. Chaque itération est comparée à son propre manifeste ; `resume` ne produit donc pas de `BREAK` sur l'itération précédente
- Pour les fichiers que l'enregistrement énumère, la taille, l'ETag et la somme de contrôle de l'élément du registre sont égaux aux valeurs au moment de la signature. Un élément du registre absent, une taille ou un ETag manquant, ou une valeur différente donnent chacun un `BREAK`. Un élément approuvé de nouveau lors d'une itération ultérieure est comparé à l'enregistrement de cette itération. Un élément qui n'appartient à aucun enregistrement est aussi un `BREAK`. Cet outil ne compare pas `approvedBy`, `approvedAt`, l'ARN de l'exécution, `requestedBy` ni `reference` (la fonction `delete` les compare)

Il affiche une ligne `OK` ou `BREAK` par enregistrement et se termine avec le code 1 si un seul est rompu. Il exige `s3:GetObject` et `s3:ListBucket` sur le compartiment d'archivage, `dynamodb:GetItem` sur le registre (une fois par fichier que l'enregistrement énumère ; 1 000 fois pour 1 000 fichiers) et `kms:Verify` (inutile avec `--offline-public-key`).

Lecture de la sortie (les messages sont ceux de `tools/verify_approval_chain.py`).

| Sortie | Signification | À examiner |
|---|---|---|
| `OK    <runId> <heure d'approbation> approver=... files=<nombre>` (par enregistrement) et, à la fin, `OK    chain head matches the last record (<N> records)` | Les signatures, la chaîne, les manifestes et les valeurs du registre de tous les enregistrements concordent, et la dernière signature est égale à la tête de la chaîne | Rien |
| `BREAK <runId> ...: manifest differs from manifestSha256` | Le manifeste désigné par l'enregistrement diffère de celui de l'approbation | Une réécriture ou un remplacement de ce manifeste. Toutefois, pour une exécution dont `resume` a eu lieu avant l'introduction du manifeste par itération, l'enregistrement de la première itération désigne le manifeste écrasé et donne ce `BREAK`. Cet enregistrement ne peut pas être réparé, car le manifeste écrasé de la première itération ne peut pas être restauré |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | Dans l'ordre de la chaîne, l'enregistrement ne désigne pas la signature du précédent | Un enregistrement manquant, remplacé ou une bifurcation. Dans la version qui suit l'ordre de la chaîne, des approbations parallèles à quelques millisecondes d'écart ne suffisent pas à le provoquer |
| `BREAK` sur une valeur du registre (élément absent, taille ou ETag manquant, valeur différente, élément qui n'appartient à aucun enregistrement) | Un élément du registre a été réécrit après l'approbation | L'élément du registre et l'enregistrement signé |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### Rapprochement avec CloudTrail

La signature protège le registre et le manifeste, pas les personnes. Les rapprochements suivants relient les enregistrements à ce que CloudTrail a observé.
1. Utilisez un journal de suivi qui enregistre les événements de gestion `SendTaskSuccess` et les événements de données S3 de l'Access Point, et activez la validation de l'intégrité des fichiers journaux.
2. Exécutez régulièrement `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`.
3. Comparez `approvedBy` du registre avec `userIdentity` de l'événement `SendTaskSuccess` de la même exécution.
4. Comparez les deux paires suivantes. Le nombre d'éléments `DELETED` du registre et le nombre d'événements `DeleteObject` du rôle de la fonction `delete`. Le nombre d'enregistrements signés et le nombre d'événements `kms:Sign` du rôle de la fonction `approval`

### En cas d'échec de la vérification de signature

Quand `kms:Verify`, la lecture de l'enregistrement de signature ou `states:DescribeExecution` échouent temporairement (limitation de débit, 5xx), la fonction ne tente pas la suppression et réessaie (à partir de 10 secondes, en doublant, 5 fois au maximum). Les fichiers dont les tentatives sont épuisées restent `APPROVED` et `FilesStuckDeletingAlarm` se déclenche. Cela se distingue de `NOT_APPROVED` (status `approval signature invalid`) quand la signature ne correspond pas (enregistrement absent, ou réécrit). Dans ce dernier cas, l'élément est marqué `approvalCheck=INVALID`, il est compté dans `approvalSignatureInvalid` du fichier de résultat et dans la métrique `ApprovalSignatureInvalid`, et `ApprovalSignatureInvalidAlarm` se déclenche. Quand cette alarme se déclenche, exécutez `tools/verify_approval_chain.py` avant `resume`. Les éléments de l'ingestion ne reçoivent pas la marque `approvalCheck=INVALID` (seul `delete` la pose). Un élément de l'ingestion dont la signature ne correspond pas ne déclenche pas `ApprovalSignatureInvalidAlarm` (description déduite de l'implémentation ; je n'ai pas observé sur un environnement réel que l'alarme ne sonne pas). Les échecs de l'ingestion se lisent dans `notCopied` du résultat et dans `IngestNotCopiedAlarm`. Après un changement de `ApprovalSigning`, tous les éléments approuvés avant le changement sont refusés sous cette forme ([Conservation de la clé de signature](#conservation-de-la-clé-de-signature)). L'élément du registre reste `INGEST_APPROVED` sans raison ; lisez donc la cause dans la sortie de l'exécution et dans le journal de la fonction `ingest` (`kms:Verify failed`).

### Ce qui n'est pas détecté

- Un principal qui peut agir avec le rôle de la fonction `approval` peut appeler `kms:Sign` et signer un nouvel enregistrement valide.
- Si le compte entier est supprimé, les enregistrements, le registre et la clé disparaissent ensemble.
- Une modification n'est découverte qu'à l'appel suivant de `delete` pour ce fichier ou à l'audit suivant, pas au moment de la modification.
- `approver` et `requestedBy` sont des valeurs déclarées par l'appelant. La signature fige ces valeurs mais ne prouve pas qu'elles sont exactes.
- Si l'élément en tête de la chaîne du registre est supprimé, l'approbation suivante est acceptée et le fichier est supprimé, car la fonction `delete` ne vérifie pas que la chaîne se poursuit. Le `prevSignature` de cet enregistrement est vide, et seul l'outil d'audit signale `BREAK`
- La signature d'approbation ne fige pas l'existence de la copie. L'existence et la vérification de la copie sont contrôlées par la vérification juste avant la suppression (étape 8 de « Flux de traitement »)
- Avec `EnableArchiveVersioning=false` (par défaut), un enregistrement de signature écrasé ou supprimé ne peut pas être récupéré depuis le compartiment d'archivage. Si vous devez pouvoir récupérer les enregistrements après une détection de signature, activez le versionnement

## Exploitation et mise en production

### Stratégie d'Access Point à attacher après le déploiement

Cette pile ne crée pas d'Access Point (elle reçoit un Access Point existant par paramètre) et ne gère pas non plus sa stratégie. Vous attachez la stratégie après le déploiement. À partir des ARN de rôles des sorties de la pile, le script produit une stratégie qui n'autorise `s3:DeleteObject` qu'au rôle de la fonction `delete` et `s3:PutObject` qu'au rôle de la restauration. Si vous avez déployé l'ingestion, les deux rôles d'ingestion qui figurent dans les sorties sont aussi inclus (la fonction pour la lecture et le listage, la machine d'état pour l'écriture).

Dans le même compte, j'ai confirmé que l'exécution réussit avec les seuls rôles IAM de la pile, sans stratégie (« Comportements confirmés par les exécutions de bout en bout »). Cette stratégie n'est donc pas indispensable au fonctionnement : c'est une restriction supplémentaire qui réduit les autorisations. Toutefois, une stratégie qui ne contient que des Allow ne refuse pas les opérations (autorisées côté IAM) des autres principaux qui n'y figurent pas. Je n'ai pas mesuré si un autre rôle du même compte (par exemple un rôle avec `s3:*`) peut faire `DeleteObject` via l'Access Point. En production, limitez les principaux qui peuvent utiliser l'Access Point avec des stratégies IAM, des stratégies de contrôle de service et la stratégie de l'Access Point.

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Si l'Access Point a déjà une stratégie, elle est écrasée. Fusionnez-la avec les déclarations existantes avant de l'attacher. Quand vous commencez à utiliser l'ingestion (quand vous renseignez `IngestSourceBucketName`), régénérez la stratégie et attachez-la afin d'inclure les rôles d'ingestion.

### Image Fargate

Vous ne construisez l'image Fargate que si vous traitez des fichiers de plus de 5 GiB. Construisez-la à la racine du dépôt, poussez-la vers votre propre dépôt ECR et indiquez-la dans `FargateImageUri`. Si vous êtes dans le répertoire du pattern (là où mène le `cd` de l'étape 1), revenez d'abord à la racine avant d'exécuter les commandes.

```bash
cd <racine du dépôt>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <dépôt> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # après le push, obtenir le condensat
```

La tâche de cette image écrit dans le registre les sommes de contrôle des fichiers de plus de 5 GiB, et les valeurs écrites fondent la suppression. Respectez les points suivants.

- Pour `FargateImageUri`, je recommande la forme `<URI du dépôt>@sha256:<condensat>`. Une étiquette peut être réaffectée à une autre image. Si vous indiquez une étiquette, rendez les étiquettes du dépôt ECR immuables. Le modèle n'accepte qu'une référence avec étiquette ou condensat
- L'image de base du Dockerfile est figée par son condensat, et les dépendances Python, y compris transitives, sont figées par version et par hachage (`pip install --require-hashes --no-deps`). La procédure de mise à jour figure dans les commentaires en tête de `fargate/Dockerfile` et de `fargate/requirements.txt`
- Lors d'une mise à jour de l'image de base, d'une mise à jour des dépendances ou d'une modification de `shared/archive_verify/`, reconstruisez et poussez l'image, puis mettez à jour `FargateImageUri`

### Prérequis de déploiement et d'exploitation

Le tableau suivant liste les conditions, côté AWS, qui doivent être remplies pour que ce pattern fonctionne. Il sert aussi de liste de vérification quand vous modifiez le modèle ou migrez vers un autre mécanisme. La colonne « Traitement dans le pattern » indique comment ce pattern satisfait chaque condition.

| # | Condition | Symptôme si elle n'est pas remplie | Traitement dans le pattern |
|---|---|---|---|
| 1 | Avec `selection=ATIME`, le rôle de la machine d'état d'archivage peut appeler la fonction de l'API REST ONTAP | Échec à l'étape de sélection | Attacher `lambda:InvokeFunction` au rôle |
| 2 | La fonction de l'API REST ONTAP peut gérer le certificat du point de terminaison de gestion de FSx for ONTAP. Ce certificat n'est pas signé par une autorité de certification publique | Si la vérification TLS est toujours activée, échec avec `CERTIFICATE_VERIFY_FAILED` | Paramètre `OntapVerifySsl` (`false` par défaut). Tant qu'il vaut `false`, les identifiants ONTAP sont envoyés sur une connexion qui n'authentifie pas l'interlocuteur (le chemin reste dans le VPC) |
| 3 | Une demande de récupération en double est traitée comme une récupération en cours. La demande en double donne HTTP 409 `RestoreAlreadyInProgress`, que l'intégration SDK de Step Functions renvoie sous la forme `S3.S3Exception` | Un `Catch` qui désigne `S3.RestoreAlreadyInProgressException` ne correspond pas, et le fichier passe en échec | Intercepter `S3.S3Exception` et passer à l'attente de la fin |
| 4 | Le rôle de la machine d'état peut configurer la destination des journaux | Le déploiement échoue avec `The state machine IAM Role is not authorized to access the Log Destination` | Attacher `logs:CreateLogDelivery`, etc., au rôle |
| 5 | Les fonctions `delete` et `restore` ont `s3:ListBucket`. Pour un principal qui ne l'a pas, `HeadObject` sur une clé inexistante renvoie 403 au lieu de 404 | Les nouvelles tentatives après suppression et `reconcile` échouent avec 403 | Autoriser `s3:ListBucket` à la fois dans IAM et dans la stratégie de l'Access Point |
| 6 | Une alarme CloudWatch peut publier dans une rubrique chiffrée par KMS. La stratégie de la clé et celle de la rubrique doivent toutes deux autoriser `cloudwatch.amazonaws.com` | La notification de l'alarme échoue avec `CloudWatch Alarms is not authorized to perform: SNS:Publish` | Mettre une déclaration dans les stratégies de la clé et de la rubrique |
| 7 | Le rôle de la machine d'état a `events:PutRule`, etc., nécessaires à l'état `ecs:runTask.sync`. Même sans Fargate (`FargateImageUri` vide), la définition contient cet état et il est contrôlé à la création | Le déploiement échoue avec `is not authorized to create managed-rule` | Placer l'autorisation en dehors de la condition `UseFargate` |
| 8 | Pour l'Access Point d'un SVM joint à Active Directory, les opérations sur les données atteignent les contrôleurs de domaine AD | Si les contrôleurs de domaine sont injoignables, à partir d'environ 3 à 5 minutes, `ListObjectsV2`, `GetObject` et `PutObject` vers l'Access Point échouent avec `InvalidBucketState` ("The request is not valid for the current state of the bucket") au lieu de `AccessDenied`, et `HeadBucket` renvoie alternativement un succès et `409 Conflict` (ONTAP 9.19.1P4D1, observé 2 fois). Après avoir rétabli la règle, la situation est revenue à la normale en moins de 5 minutes. Sur un autre système de fichiers (ONTAP 9.19.1P4D3, 2026-12-09, une fois), les échecs ont commencé 65 secondes après la suppression des règles, et `CopyObject` et `PutObject` ont continué à échouer par intermittence jusqu'à environ 18 minutes après leur rétablissement | Ce pattern n'a pas de traitement dédié. Conservez le chemin (groupe de sécurité) vers les contrôleurs de domaine. Un `HeadBucket` réussi n'est pas une preuve de joignabilité |

### Points à vérifier avant la mise en production

Le tableau suivant liste, dans l'ordre, les points à vérifier avant d'utiliser `dryRun=false` sur un volume de production. Remplacez les noms de paramètres, `<stack>`, `<runId>`, etc. dans les commandes par les valeurs de votre environnement. Les résultats attendus marqués « non mesuré » sont des valeurs que ce pattern n'a pas mesurées. Vérifiez-les avant de continuer.

#### Connexion et autorisations

| Point | Comment vérifier | Résultat attendu | Que faire en cas d'échec |
|---|---|---|---|
| `NetworkOrigin` et état de l'Access Point | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | `Lifecycle` de l'Access Point concerné est `AVAILABLE` et `Vpc` est `null` (origine Internet). Avec une origine VPC, les fonctions Lambda et Step Functions qui appellent depuis l'extérieur du VPC ne l'atteignent pas (d'après la documentation AWS. Exécution de ce pattern non mesurée. Raison : hors périmètre) | `NetworkOrigin` ne peut pas être modifié après la création. Créez un Access Point d'origine Internet et remplacez `AccessPointAlias` et `AccessPointArn` |
| Utilisateur du système de fichiers de l'Access Point | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`. Lisez `Type` de `Identity` (`UNIX` ou `WINDOWS`) et `Name` de `UnixUser` ou `WindowsUser` | Le choix entre root UNIX, utilisateur autre que root et utilisateur Windows est arrêté dans [Utilisateur du système de fichiers de l'Access Point](#utilisateur-du-système-de-fichiers-de-laccess-point). Avec un utilisateur autre que root, les fichiers qu'il ne peut pas supprimer restent `DELETING` (mesure : `pcuser` dans « Journal des mesures ») | L'utilisateur ne peut pas être modifié après la création. Recréez l'Access Point |
| La stratégie de l'Access Point arrête-t-elle les autres principaux ? | Après avoir attaché la stratégie, avec un rôle du même compte autre que celui de cette pile (avec `s3:*`), exécutez `aws s3api delete-object --bucket <AccessPointAlias> --key <clé de test>` sur un fichier de test (pas sur un fichier de production) | `AccessDenied` (non mesuré. Raison : temps. Le « Journal des mesures » va jusqu'à « passe sans stratégie ») | En cas de succès, une stratégie qui ne contient que des Allow n'arrête pas les autres principaux. Ajoutez une déclaration `Deny` (`aws:PrincipalArn` avec `ArnNotEquals`) et vérifiez à nouveau que cela passe avec les rôles de la pile et que `AccessDenied` est renvoyé avec un autre rôle |
| Le rôle d'approbateur et le rôle de la personne qui lance sont séparés dans IAM | `aws iam simulate-principal-policy --policy-source-arn <rôle de la personne qui lance> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`, et sous la même forme `states:StartExecution` pour le rôle d'approbateur | `states:SendTaskSuccess` n'est pas autorisé pour le rôle de la personne qui lance. `states:StartExecution` n'est pas autorisé pour le rôle d'approbateur | Séparez les autorisations. Si ce n'est pas possible, dites aux approbateurs que `approver` et `requestedBy` sont des valeurs déclarées, et rapprochez-les ensuite des `userIdentity` de CloudTrail |
| Autorisations des identifiants ONTAP | Vérifiez que l'utilisateur du secret n'est pas un administrateur mais un utilisateur d'un rôle REST qui n'autorise que la lecture seule des fichiers du volume concerné (`security login rest-role create -role <rôle> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`) | Un dry run avec `selection=ATIME` et `maxFiles` à 1 passe (le fonctionnement avec ce rôle n'a pas été mesuré. Raison : temps) | Si cela ne passe pas, lisez dans le journal de `ontap_rest` l'API refusée et déterminez le minimum à ajouter au rôle. Si vous décidez d'utiliser un utilisateur administrateur, présentez la raison et la portée aux approbateurs |
| Vérification du certificat du point de terminaison de gestion ONTAP | Lisez la valeur de `OntapVerifySsl`. Si elle vaut `false`, vérifiez la destination sortante de `OntapRestSecurityGroup` | Tant qu'elle vaut `false`, le trafic sortant n'est que le port 443 du point de terminaison de gestion ONTAP et les chemins vers les services AWS. La configuration qui vérifie le certificat (`true`) n'est pas utilisable avec le déploiement actuel (la fonction lit le certificat de la variable d'environnement `ONTAP_CA_CERT_PATH`, mais le modèle n'a pas de réglage pour le lui transmettre. Non mesuré. Raison : techniquement non entamé) | Restreignez le trafic sortant. Si la vérification est nécessaire, ajoutez une modification qui transmet le certificat à la fonction, et vérifiez d'abord que cela passe avec le certificat de FSx for ONTAP |
| Autorisation du trafic entrant vers le point de terminaison de gestion ONTAP | Obtenez l'ID avec `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'`, et vérifiez que les règles entrantes du groupe de sécurité des interfaces réseau de FSx for ONTAP comportent le port 443 depuis cet ID | La règle entrante existe. Un dry run avec `selection=ATIME` (`maxFiles` à 1) passe | Ajoutez la règle. Tant que cela échoue par expiration, ne relancez pas en boucle (n'augmentez pas le nombre d'échecs d'authentification côté ONTAP) |
| Chemin réseau | Comme dans [Prérequis réseau](#prérequis-réseau), vérifiez ce qu'atteignent `ontap_rest` et Fargate. Vérifiez que `ontap_rest` n'est pas placé dans un sous-réseau public | Un dry run avec `selection=ATIME` et `maxFiles` à 1, et un dry run qui comprend un fichier de plus de 5 GiB, passent | Ajoutez un chemin (NAT ou point de terminaison de VPC). Une Lambda dans un sous-réseau public ne peut pas sortir |
| Versionnement du compartiment d'archivage | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | `Enabled` avec `EnableArchiveVersioning=true`, `Suspended` avec `false` (valeur par défaut) (2026-12-08, une fois avec `false`). Dans un compartiment `Suspended`, `DeleteObject` pose un marqueur de suppression `null` qui ne conserve pas la version précédente | Pour pouvoir restaurer les enregistrements de signature et les copies après un écrasement ou une suppression, passez `EnableArchiveVersioning=true` et mettez à jour |
| ACL du répertoire parent de destination (style NTFS) | Lisez `icacls \\<nom DNS du SVM>\<partage>\<parent>` depuis Windows, ou `/api/protocols/file-security/permissions/<UUID du SVM>/<chemin encodé en URL>` de l'API REST ONTAP | L'utilisateur de l'Access Point (ou son groupe) a une ACE de droit Modifier avec héritage (`(OI)(CI)`). Le propriétaire des fichiers ingérés est l'utilisateur de l'Access Point et l'ACL est héritée du parent (ONTAP 9.19.1P4D3, 2026-12-09, groupe de travail et joint à AD, au moins 3 fois chacun) | Si l'ingestion échoue avec `AccessDenied` et que rien n'est créé, ajoutez l'utilisateur de l'Access Point à l'ACL du parent. Si `icacls /grant` échoue avec une erreur de traduction en groupe de travail, écrivez la DACL en passant directement le SID ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)) |
| Audit ONTAP (style NTFS) | `curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/protocols/audit?svm.name=<nom du SVM>&fields=*"`, et lecture de la SACL du parent par l'API REST ONTAP | `enabled` est `true`, `events.file_operations` est `true`, `log_path` est un volume de journaux sous un chemin de jonction. Sous un parent portant une SACL, `CopyObject` est consigné en 4656 (Create Object), `Source=HTTP`, par son SID seul. Sous un parent sans SACL : 0 enregistrement (ONTAP 9.19.1P4D3, 2026-12-09, au moins 3 fois chacun) | En l'absence d'enregistrement, vérifiez la SACL du parent, `enabled` de l'audit et la fermeture du journal. Créez le volume de journaux séparément ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)) |
| Utilisateur UNIX LDAP (style UNIX. ns-switch et cache) | `curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/name-services/ldap?svm.name=<nom du SVM>&fields=*"`, `curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/svm/svms/<UUID du SVM>?fields=nsswitch"`, `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | `schema` de la configuration LDAP vaut `RFC-2307`, `servers` et `base_dn` désignent votre LDAP, et `passwd` et `group` du ns-switch contiennent tous deux `ldap`. L'Access Point avec le nom indiqué est `AVAILABLE`. Le propriétaire du fichier ingéré est le `uidNumber` et le `gidNumber` de LDAP (ONTAP 9.19.1P4D3, 2026-12-09, 3 fois ou plus). Même avec LDAP arrêté, les opérations de données d'un utilisateur déjà résolu ont continué pendant 32 minutes 25 secondes (96/96), mais la modification du `uidNumber` n'a pas été répercutée | En cas de `FAILED`, lisez dans l'ordre le nom, la configuration LDAP et le ns-switch ([Lecture d'un Access Point LDAP à l'état FAILED](#lecture-dun-access-point-ldap-à-létat-failed)). Si vous modifiez le `uidNumber`, vérifiez la répercussion par le propriétaire du fichier. Le moyen de la forcer n'a pas été mesuré |
| Stratégie d'approbation avec une identité OIDC comme appelant | `aws iam get-role --role-name <nom du rôle> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 chiffres> --name <nom de l'Access Point>` | Les conditions de la stratégie d'approbation sont uniquement les clés de condition par défaut d'IAM pour OIDC, comme `aud` et `sub`. Avec le jeton d'un utilisateur non autorisé, la prise du rôle donne `AccessDenied` (3/3). La stratégie de l'Access Point autorise le rôle nommément et refuse tous les autres (2026-12-09, 3 fois chacune) | Si l'on écrit des groupes (comme `cognito:groups`) dans la condition, `create-role` refuse avec `MalformedPolicyDocument` (2 fois). Restreignez par `sub`, ou séparez les clients d'application (ce dernier cas n'a pas été mesuré. Raison : temps). Une prise du rôle en échec n'est pas restée dans le trail utilisé, donc départagez par l'erreur côté client |
| ACE d'audit NFSv4 (style UNIX) | `curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/protocols/nfs/services/<UUID du SVM>?fields=protocol"`, `nfs4_getfacl <chemin du parent>`, `curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/protocols/audit?svm.name=<nom du SVM>&fields=*"` | `v40_features.acl_enabled` et `v41_features.acl_enabled` valent `true`, le parent a l'ACE d'audit `U:fdSF:EVERYONE@`, et l'audit est `enabled`. Le chemin S3 est enregistré comme `4656` (Create Object) et `4663` (Read Object), avec `Source=HTTP` et des uid et gid numériques. Sous un parent sans ACE d'audit, il y a 0 enregistrement (ONTAP 9.19.1P4D3, 2026-12-09, 3 fois chacune) | Activez l'ACL NFSv4 avant d'utiliser `nfs4_setfacl` (par défaut `false`). Si la lecture NFS donne 0 enregistrement, videz le cache de pages du client puis relisez. Lisez après avoir fermé le journal ([Procédure d'audit avec des ACE d'audit NFSv4 sur un volume UNIX](#procédure-daudit-avec-des-ace-daudit-nfsv4-sur-un-volume-unix)) |
| Événements de données CloudTrail (trace de l'appelant de l'ingestion) | `aws cloudtrail get-event-selectors --trail-name <nom du trail>` pour vérifier que `AWS::S3::AccessPoint` est couvert | Les journaux du S3 de destination contiennent `userIdentity` de `CopyObject`, la clé de destination et `x-amz-copy-source`. Le délai entre l'événement et le dépôt du fichier de journal a été au plus de 457 secondes (122 enregistrements, joint à AD) et de 301 secondes (36 enregistrements, groupe de travail). L'utilisateur côté système de fichiers n'apparaît pas | Non enregistré par défaut. Activez-le avant l'ingestion. Pendant le délai, l'absence d'enregistrement visible ne signifie pas forcément un échec de l'ingestion |

#### Approbation, suppression et restauration

| Point | Comment vérifier | Résultat attendu | Que faire en cas d'échec |
|---|---|---|---|
| Entrées de la première exécution | Écrivez `storageClass` dans l'entrée. Mettez `maxFiles` à 20. N'écrivez pas `dryRun` | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` sur l'objet `archiveKey` du registre correspond à la classe choisie | Si la copie est allée dans une autre classe, la facturation de la durée de stockage minimale subsiste pour cette copie. Supprimez-la et recommencez avec un nouveau `runId` |
| Abonnement aux e-mails de notification | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | Pas de `PendingConfirmation`. L'e-mail de demande d'approbation du dry run arrive. Sur une pile d'essai qui ne reçoit pas d'e-mails, `PendingConfirmation` subsiste et l'approbation passe par le jeton de Parameter Store (2026-12-08, une fois) | Cliquez sur le lien de confirmation de l'abonnement. S'il n'arrive pas, vérifiez le tri anti-spam et que l'adresse est une adresse partagée. En production, utilisez une adresse partagée qui reçoit les e-mails |
| Réglage de l'alarme d'attente d'approbation | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` est inférieur à `ApprovalTimeoutHours` (24 et 72 par défaut) | Si `ApprovalAlarmHours` est supérieur ou égal à `ApprovalTimeoutHours`, l'alarme ne se déclenche pas avant que l'attente d'approbation se termine par expiration. Diminuez `ApprovalAlarmHours` et mettez à jour |
| Refus de l'auto-approbation | Approuvez avec le même principal que la personne qui lance (`send-task-success`) | `APPROVAL_REFUSED`, et aucun élément ne passe à `DELETED` | Vérifiez que `RequireSeparateApprover` vaut `true` |
| Modification pendant l'attente d'approbation | Pas avec un dry run : sur un volume de test, modifiez un fichier par NFS avant l'approbation | Après l'approbation, ce fichier reste `CHANGED` | Vérifiez `etag` et `size` du registre et lisez le journal de la fonction `delete` |
| `selection=ATIME` après un dry run | Après un dry run avec `selection=ATIME` (`olderThanDays` de 1 ou plus), relancez `selection=ATIME` avec la même entrée. Lisez les réglages du volume avec `GET /api/private/cli/volume?volume=<nom du volume>&fields=atime_update,atime_update_period` (ONTAP REST) | La deuxième exécution sélectionne 0 fichier (volume avec `atime_update=true` et `atime_update_period=0`, 3 fois sur 3 ; l'atime des fichiers lus passe à l'heure actuelle). Le nouvel atime n'apparaît dans la liste des fichiers d'ONTAP qu'avec un retard de plus de 7 secondes et d'au plus 28 secondes après la lecture | Pour sélectionner en production les mêmes candidats, utilisez `selection=MTIME`. Juste après avoir ramené l'atime en arrière à la suite d'un dry run, la sélection a parfois donné 0 fichier, et ces 2 observations ne sont pas expliquées (les fichiers ont été sélectionnés 8 secondes et 80 secondes plus tard) |
| Parcours de restauration de bout en bout | Supprimez un petit fichier, puis exécutez `restore`. Faites ensuite, avec des fichiers de test, un témoin où vous écrivez d'abord la même clé sur l'Access Point avec un autre contenu avant de restaurer, et un témoin où vous supprimez la copie du compartiment d'archivage avant de restaurer | `RESTORE_VERIFIED`, et `reapply.sh` et `manifests/<runId>-restore-<restoreRunId>-result.json` sont écrits. La durée est proche des mesures du `tier` et de la classe choisis (section sur la restauration). S'il y a déjà la même clé, l'élément est `EXISTS` et le fichier du volume garde le contenu écrit ; si la copie manque, l'élément est `FAILED` (`S3.NoSuchKeyException`), `outcome` vaut `COMPLETED_WITH_ERRORS` et le registre reste `DELETED` avec `restoreOutcome=FAILED` et `restoreError` (2026-12-08, une fois chacun ; la raison de `EXISTS` ne figurait alors que dans la sortie de l'exécution) | Vérifiez le réglage de l'attente de la restauration dans [Intervalle d'attente de la restauration](#intervalle-dattente-de-la-restauration). Si le fichier de résultat est absent, vérifiez que la pile est une version qui écrit le fichier de résultat |
| Vérification des signatures et conservation de la clé publique | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing` (à exécuter avec un Python où `boto3` est installé), `aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | Tous les enregistrements sont `OK` et la dernière ligne est `OK    chain head matches the last record (<N> records)`. Les itérations de `resume` sont aussi comparées à leur propre manifeste et `OK` (lors de la vérification réelle du 2026-12-08, la version précédente a donné un `BREAK` sur la première itération avant `resume`, et 3 `BREAK` pour des approbations simultanées à quelques millisecondes d'écart ; les deux ont été corrigés, et la version corrigée n'a que des tests unitaires). Le fichier de clé publique est conservé hors de la pile | `BREAK` signifie que le registre ou un enregistrement a été réécrit. Voir « Soupçon de fuite des identifiants d'un approbateur ou d'une personne qui lance » dans [Traitement des incidents](#traitement-des-incidents) |

#### Surveillance et arrêt

| Point | Comment vérifier | Résultat attendu | Que faire en cas d'échec |
|---|---|---|---|
| Acheminement des alarmes | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`, et pour une alarme `aws cloudwatch set-alarm-state --alarm-name <nom de l'alarme> --state-value ALARM --state-reason drill` | Toutes sont `OK` ou `INSUFFICIENT_DATA`. Après `set-alarm-state`, l'e-mail de notification arrive (ce changement d'état dure jusqu'à la prochaine évaluation). Toutefois, tant qu'aucune exécution n'a eu lieu, il n'y a pas de données | Si l'e-mail n'arrive pas, vérifiez l'abonnement de la rubrique, la stratégie de la rubrique et la stratégie de la clé (`cloudwatch.amazonaws.com`) |
| Fonctionnement de `watchdog` | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <UTC d'il y a 3 heures> --end-time <UTC actuel> --period 900 --statistics SampleCount` | Au moins un point de données toutes les 15 minutes | Vérifiez le journal de `/aws/lambda/<stack>-watchdog` et la règle de planification |
| Exercice d'arrêt | Sur un volume de test, exécutez `aws stepfunctions stop-execution` après l'approbation, puis lisez l'état des exécutions enfants avec `aws stepfunctions list-map-runs --execution-arn <ARN de l'exécution parente>` | Consignez ce que deviennent les exécutions enfants quand le parent est arrêté (non mesuré. Raison : temps). Les éléments `APPROVED` restent et ne sont pas supprimés par le `claim` d'une autre exécution (« Journal des mesures ») | Si les exécutions enfants ne s'arrêtent pas, prévoyez une procédure qui y associe `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. Pour lever la limite : `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| Exercice de restauration du registre | Dans un environnement de vérification, contrôlez `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'`, puis exécutez `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time` | `PointInTimeRecoveryStatus` est `ENABLED`. Une table portant un nouveau nom est créée (la restauration produit une nouvelle table) | Cet exercice sert à arrêter la procédure pour réécrire les éléments de la table restaurée vers la table d'origine. Après vérification, supprimez la table de vérification |

#### Capacité, durée et coût

| Point | Comment vérifier | Résultat attendu | Que faire en cas d'échec |
|---|---|---|---|
| Simultanéité de Lambda | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` vaut plusieurs fois `MapConcurrency` | Si `Lambda.TooManyRequestsException` se prolonge, les éléments passent à `FAILED`. Diminuez `MapConcurrency` ou demandez une augmentation via Service Quotas |
| `MapConcurrency` | Déterminez le point de départ avec [Choix du parallélisme](#choix-du-parallélisme), et pendant l'exécution observez `NetworkThroughputUtilization` de FSx for ONTAP et la latence des clients applicatifs | Le maximum d'utilisation est de 58 % ou moins, et le p99 des clients ne dépasse pas le double de sa valeur avant l'exécution | Diminuez `MapConcurrency` de 1 |
| Intervalle d'interrogation de la restauration | Pour `RestoreMaxWaitHours`, un `RestorePollMinutes` égal ou supérieur à la valeur du tableau de [Intervalle d'attente de la restauration](#intervalle-dattente-de-la-restauration) | Supérieur ou égal à la valeur du tableau. Avec une version qui a `Rules`, une combinaison insuffisante (1 minute avec 24 heures ou plus, par exemple) est refusée à la mise à jour (l'évaluation de `Rules` par CloudFormation lui-même n'est pas vérifiée : essayez d'abord, avec un change set, une combinaison refusée `1` et `72` et une combinaison acceptée `4` et `72`). Avec une version sans `Rules`, la mise à jour passe et la première restauration échoue avec `InvalidConfiguration` (2026-12-08, une fois). Lisez le nombre réel d'événements d'une interrogation avec `aws stepfunctions get-execution-history --execution-arn <ARN de l'exécution enfant> --reverse-order --max-items 1 --query 'events[0].id'` après la 1re et la 2e interrogation, et faites la différence | S'il dépasse 14, recalculez la valeur minimale du tableau |
| Attente de la récupération lors de l'ingestion et durée de validité de l'approbation | Quand l'ingestion utilise une récupération S3 Glacier de niveau `Standard` ou plus lent, estimez si (nombre de fichiers ÷ `MapConcurrency`, arrondi au supérieur) × (durée de la récupération + `RestorePollMinutes`) est inférieur à `ApprovalValidityHours`. Avec `MapConcurrency=1`, c'est nombre de fichiers × (durée de la récupération + `RestorePollMinutes`) | L'estimation est inférieure à `ApprovalValidityHours`. À titre indicatif (2026-12-09 au 2026-12-10, une exécution chacune) : avec `Standard` de S3 Glacier Flexible Retrieval et 5 fichiers à `MapConcurrency=5`, la récupération a pris 3 h 1 min à 3 h 11 min et l'exécution entière 3 h 30 min 26 s (`ApprovalValidityHours=1` a donné 5/5 `APPROVAL_EXPIRED`, 24 a donné 5/5 `INGEST_VERIFIED`). La suite avec `MapConcurrency=1` a pris 17 h 31 min 14 s (5/5 `INGEST_VERIFIED` à 24). Avec S3 Glacier Deep Archive et `ApprovalValidityHours=72`, `Standard` a pris 8 h 30 min 35 s et `Bulk` 36 h 31 min 36 s. Ces valeurs viennent d'un seul environnement et ne sont pas une règle générale | Si l'estimation dépasse `ApprovalValidityHours`, augmentez `MapConcurrency` ou allongez `ApprovalValidityHours`. Les fichiers refusés pour cette raison apparaissent dans `approvalExpired` (les frais de la récupération sont déjà payés) |
| Échelle et durée | Avec [Échelle et durée](#échelle-et-durée), estimez à partir du nombre d'éléments la durée et le coût des transitions d'état | Une exécution porte sur un nombre d'éléments que l'approbateur peut examiner, et tient dans la plage horaire prévue | Découpez avec `prefix`, fixez `maxFiles` et répétez |
| Décision sur la durée de conservation | Décidez avec la personne qui gère les enregistrements de la durée de conservation du registre, de `manifests/`, des copies de dry run et des journaux | La durée décidée et la façon de supprimer après l'échéance sont documentées | Tant que ce n'est pas décidé, ne supprimez ni le registre ni `manifests/` |

#### Modification et retrait

| Point | Comment vérifier | Résultat attendu | Que faire en cas d'échec |
|---|---|---|---|
| Vérification du jeu de modifications avant une mise à jour | Dans la confirmation du jeu de modifications de `sam deploy` (`confirm_changeset = true`), lisez `aws cloudformation describe-change-set --change-set-name <nom> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"` | Aucun remplacement du compartiment, de la table du registre ni de la clé KMS | S'il y a un remplacement, n'exécutez pas. Vérifiez [Paramètres à ne pas modifier après le déploiement](#paramètres-à-ne-pas-modifier-après-le-déploiement) |
| Paramètres à ne pas modifier après le déploiement | [Paramètres à ne pas modifier après le déploiement](#paramètres-à-ne-pas-modifier-après-le-déploiement), et l'absence d'exécution en attente d'approbation (`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`) | Aucune exécution en cours | Attendez la fin des exécutions. Pour les arrêter, voir [Traitement des incidents](#traitement-des-incidents) |
| Changement de `ApprovalSigning` | Avant le changement, vérifiez avec `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` et dans le registre qu'il n'y a aucun élément `APPROVED` ni `INGEST_APPROVED` (pour l'ingestion, aussi avec `<IngestStateMachineArn>`) | Aucune exécution en attente d'approbation et aucun élément approuvé non exécuté. Le changement crée une nouvelle clé de signature, et toutes les ingestions approuvées avant le changement sont refusées avec `APPROVAL_SIGNATURE_INVALID` (10 fichiers sur 2 ingestions, 2026-12-08). Pour la suppression d'archivage, c'est une déduction de l'implémentation, non observée sur un environnement réel | Après le changement, refaites l'approbation des ingestions et suppressions approuvées mais non exécutées. Je n'ai pas vérifié si un enregistrement antérieur au changement peut être vérifié avec l'ancienne clé |
| Conservation avant le retrait | La clé publique ([Conservation de la clé de signature](#conservation-de-la-clé-de-signature)), l'export du registre, une copie de `manifests/`, l'export de l'historique des exécutions Step Functions (non récupérable 90 jours après la fin) | Les fichiers exportés se trouvent en dehors de la pile | Conservez-les, puis exécutez `aws cloudformation delete-stack` |
| Échéance du runtime Lambda | La date d'abandon prévue de `python3.13` est le 2029-06-30 ([documentation AWS](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html), vérifié le 2026-12-08. Il s'agit d'une date prévue, qui peut changer) | Un plan de mise à jour existe 6 mois avant l'échéance | Remplacez `Runtime` dans `template.yaml` par une version plus récente et faites passer `tests/` et un dry run |
| Fenêtre de maintenance du système de fichiers | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | Ne chevauche pas la plage horaire d'exécution (le comportement en cas de chevauchement n'a pas été mesuré. Raison : impossible à provoquer volontairement) | Décalez la plage horaire |
| Retrait d'un volume dont l'audit ONTAP est activé | Avant le retrait, supprimez la configuration d'audit avec `curl -sk --user fsxadmin -X DELETE "https://<point de terminaison de gestion>/api/protocols/audit/<UUID du SVM>"` et vérifiez qu'elle est vide avec `GET /api/protocols/audit?svm.name=<nom du SVM>` | La configuration d'audit a disparu et le volume de journaux et le SVM peuvent être supprimés (ONTAP 9.19.1P4D3, 2026-12-09, une fois) | Quand la configuration est restée, la suppression du volume de journaux ne s'est pas terminée après 30 minutes d'attente (`Cannot delete the volume because it is configured to hold audit logs`) et la suppression du SVM s'est arrêtée avec `BadRequest`. Juste après la suppression, un 500 « Final consolidation is in progress » a été renvoyé ; la 2e tentative a réussi |

Quand les lignes de l'archivage sont validées, passez à [Exécution en production](#exécution-en-production).

### Traitement des incidents

Quand vous recevez une notification, restreignez d'abord la cause avec la colonne « Résultat visible », puis passez à la colonne « Que faire ». Une alarme revient à `OK` au bout d'environ 5 minutes à partir des métriques émises à la fin de l'exécution. Même quand elle revient à `OK`, l'état des fichiers n'a pas changé. La liste des alarmes figure dans « Measurement Method » de « Success Metrics ».


| Symptôme ou alarme | Comment vérifier | Résultat visible | Que faire |
|---|---|---|---|
| Notification d'échec d'exécution (`ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm`, e-mail de la règle EventBridge d'échec) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`, `aws stepfunctions get-execution-history --execution-arn <ARN de l'exécution> --reverse-order --max-items 20` | `error` et `cause` de l'`ExecutionFailed` final. Une exécution qui a échoué avant l'approbation n'a rien supprimé | Pour une erreur d'entrée (`runId` déjà utilisé, chaîne dans `dryRun`), corrigez et exécutez avec un nouveau `runId`. Pour une erreur d'autorisation, lisez le journal des fonctions comme `delete`, `/aws/lambda/<stack>-<nom de la fonction>`. Si l'échec a eu lieu après l'approbation, passez à la ligne « Suppression en attente » |
| Alarme d'attente d'approbation (`ApprovalPendingAlarm`, `WatchdogHeartbeatAlarm`) | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`, `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | Le `runId` en attente et le temps écoulé. Si l'abonnement est `PendingConfirmation`, l'e-mail n'est pas arrivé | Prévenez l'approbateur. S'il n'approuve pas, refusez (`aws stepfunctions send-task-failure`) ou attendez la fin par `ApprovalTimeoutHours`. Dans les deux cas, rien n'est supprimé. Pour `WatchdogHeartbeatAlarm`, vérifiez le journal de `/aws/lambda/<stack>-watchdog` et la règle de planification |
| Suppression en attente (`FilesStuckDeletingAlarm`) | Lisez, avec la requête du registre (« Reprise après une suppression interrompue »), les éléments où `DELETING` et `APPROVED` restent | Les clés restantes et `status`. `stuckDeleting` et `notDeleted` du JSON de résultat | Lancez la machine d'état d'archivage avec le même `runId` en ajoutant `"resume": true` (« Reprise après une suppression interrompue »). `reconcile` remet de l'ordre, et pour les fichiers restants une nouvelle approbation est demandée |
| Éléments non copiés par l'ingestion (`IngestFailedAlarm`, `IngestNotCopiedAlarm`) | `approvalExpired` et `notCopied` du JSON de résultat de l'ingestion (`manifests/<runId>-result.json`), et `reason` des éléments `FAILED` du registre | Un élément dont l'approbation a expiré figure dans `approvalExpired` et `notCopiedReason` du registre vaut `APPROVAL_EXPIRED`. Un élément dont la signature ne correspondait pas a pour résultat `NOT_APPROVED` (`reason` : `APPROVAL_SIGNATURE_INVALID`) et figure dans `notCopied` du résultat. Le registre reste `INGEST_APPROVED` et ne reçoit pas de raison. Rien n'est supprimé | Pour une approbation expirée, augmentez `ApprovalValidityHours` ou prenez `Standard` comme `tier` d'ingestion, et relancez l'ingestion (les frais de récupération sont déjà payés). Pour `FAILED`, lisez `reason` du registre et le journal de la fonction `ingest` |
| Discordance de copie (`FilesMismatchAlarm`) | Lisez les éléments `MISMATCH` du registre et lisez la somme de contrôle de la copie avec `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED` | Le fichier d'origine n'est pas supprimé (`MISMATCH` est retiré de l'ensemble à supprimer). La valeur du registre et celle du compartiment diffèrent | Le même `runId` ne peut pas être réutilisé. Recherchez la cause (réécriture, échec du transfert) et recommencez avec un nouveau `runId`. Supprimez la copie discordante après avoir vérifié la durée de stockage minimale |
| Discordance de restauration (`RestoreMismatchAlarm`) | Lisez les éléments `RESTORE_MISMATCH` du registre | La copie présente sur l'Access Point ne correspond pas au registre | Vérifiez que la copie du compartiment d'archivage est correcte, puis exécutez la restauration avec `"retryMismatched": true` (la copie discordante de l'Access Point est écrasée) |
| Élément en échec (`FilesFailedAlarm`) | Lisez les éléments `FAILED` du registre, `reason` du registre et le journal de la fonction concernée | L'étape en échec (copie, calcul de hachage, suppression) et la raison. En cas de limitation, `Lambda.TooManyRequestsException` | Pour une limitation, diminuez `MapConcurrency`. Pour les autorisations, vérifiez le principal et l'opération de `AccessDenied`. Pour recommencer, utilisez un nouveau `runId` |
| La restauration ne se termine pas | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`, `restoreOutcome` du registre | `ongoing-request="true"` signifie que la récupération est en cours. `RESTORE_TIMEOUT` signifie que `RestoreMaxWaitHours` est dépassé | La durée de récupération dépend de la classe et du `tier` (mesures dans la section sur la restauration). Relancez la restauration pour les éléments qui ont dépassé (une demande de récupération en double est traitée comme une récupération en cours) |
| Soupçon d'archivage par erreur (des fichiers non voulus ont été sélectionnés. Pas encore approuvé) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | Une exécution en attente d'approbation. Les fichiers ne sont pas supprimés | N'approuvez pas, refusez (`send-task-failure`). Les copies conservent la facturation de la durée de stockage minimale ; vérifiez avant de les supprimer |
| Soupçon de suppression par erreur (des fichiers ont disparu après l'approbation) | `aws stepfunctions stop-execution --execution-arn <ARN de l'exécution parente> --cause "<motif>"`, `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. Lisez les éléments `DELETED` du registre | Après l'arrêt, les nouveaux appels de suppression sont refusés (la façon dont les exécutions enfants s'arrêtent n'est pas mesurée. Raison : temps. À vérifier avec l'exercice d'arrêt). Les éléments disparus ont une copie dans le compartiment d'archivage | Restaurez avec la machine d'état de restauration. Les durées d'attente, avec une mesure chacune, sont de 3 heures 10 minutes pour `Standard` de S3 Glacier Flexible Retrieval, 5 heures 28 minutes pour `Bulk` et environ 8 heures 21 minutes pour S3 Glacier Deep Archive (premier fichier). Une fois la cause confirmée, levez l'arrêt avec `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| Soupçon de fuite des identifiants d'un approbateur ou d'une personne qui lance | Rapprochez `userIdentity` de `SendTaskSuccess` (événement de gestion) et de `DeleteObject` (événement de données) dans CloudTrail avec `approvedBy` du registre. Exécutez `python3 tools/verify_approval_chain.py ...` | Les enregistrements d'approbation et CloudTrail concordent. `BREAK` signifie que le registre ou un enregistrement a été réécrit | Retirez dans IAM les autorisations du rôle soupçonné et supprimez le jeton en attente d'approbation avec `aws ssm delete-parameter --name /<stack>/approvals/<runId>` (l'exécution se termine par expiration et rien n'est supprimé). Conservez le registre et `manifests/` (ligne suivante) |
| Registre corrompu ou perdu | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED` et la plage restaurable (`EarliestRestorableDateTime`, `LatestRestorableDateTime`). Quand `RecoveryPeriodInDays` n'est pas précisé, la période restaurable est par défaut de 35 jours. Le modèle ne le précise pas ([Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html), vérifié le 2026-12-08) | Avec `aws dynamodb restore-table-to-point-in-time`, restaurez vers une table portant un nouveau nom. Pour la réécriture vers la table d'origine, suivez la procédure arrêtée lors de l'exercice de restauration du registre. Pendant la restauration, ne démarrez pas de nouvelle exécution |
| L'API REST ONTAP est injoignable, ou l'authentification échoue | Journal de `/aws/lambda/<stack>-ontap-rest`, trafic sortant de `OntapRestSecurityGroup` et trafic entrant côté FSx for ONTAP | Quand cela échoue par expiration, la cause est le chemin réseau (groupe de sécurité, routage des sous-réseaux) entre la fonction `ontap_rest` et le point de terminaison de gestion ONTAP. Quand l'authentification échoue, la valeur du secret diffère du mot de passe de l'utilisateur d'administration ONTAP | Ne multipliez pas les échecs d'authentification (un utilisateur d'administration ONTAP peut être configuré pour être verrouillé après des échecs d'authentification répétés ; vérifiez le nombre de tentatives dans la documentation ONTAP). Corrigez la valeur, puis relancez avec `maxFiles` à 1 |
| Une tâche Fargate ne se termine pas ou échoue | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`, journal de `/ecs/<stack>-archive-task` | Quand la tâche dépasse `FargateTimeoutSeconds` (7 200 secondes par défaut), elle s'arrête avec `States.Timeout`, puis, après une nouvelle tentative, l'élément passe à `FAILED` | Vérifiez la récupération de l'image (ECR), le chemin réseau et le manque de mémoire (journal). Après correction, recommencez avec un nouveau `runId` |
| Une opération vers l'Access Point échoue avec `InvalidBucketState` (SVM joint à AD) | Point 8 de [Prérequis de déploiement et d'exploitation](#prérequis-de-déploiement-et-dexploitation) | Absence de joignabilité des contrôleurs de domaine (symptôme mesuré. Dans une mesure unique sur un autre environnement, le début est à 65 secondes et les échecs après le rétablissement des règles ont duré jusqu'à environ 18 minutes) | Rétablissez la règle du groupe de sécurité. Un `HeadBucket` réussi n'est pas une preuve de joignabilité |
| Une copie d'archive (`CopyArchive`, `CopySecond` ou la copie multipart par Fargate) échoue avec `AccessDenied` et rien n'est créé dans le bucket d'archive (observé le 2026-12-21 dans un autre environnement, avec un Access Point comme source de la copie) | Dans les événements de données CloudTrail, vérifiez si un `GetObject` dont `userIdentity.invokedBy` vaut `AWS Internal` et dont le résultat est 403 apparaît à la même seconde que le `CopyObject` en échec. Pour un volume de style NTFS, vérifiez si l'audit ONTAP contient un enregistrement de cette copie. | Si le `GetObject` interne est en 403 et que l'audit ONTAP n'a aucun enregistrement, le refus s'est produit avant que la requête n'atteigne ONTAP. Dans l'observation du 2026-12-21 (`ap-northeast-1`, un système de fichiers de première génération `SINGLE_AZ_1`, ONTAP 9.19.1P4D3, 9 conditions, une fois chacune, toutes en 403), changer le rôle IAM, la politique de l'Access Point ou l'ACL du parent n'a pas modifié le résultat. Une copie d'un bucket vers un Access Point et une copie à l'intérieur du même Access Point ont réussi. Ce dépôt n'a pas essayé de le reproduire avec le `copyObject` de Step Functions. | La cause n'est pas identifiée. Lire avec `GetObject` depuis l'Access Point et écrire dans le bucket avec `PutObject` (multipart pour les gros fichiers) a fonctionné le même jour (SHA-256 identiques, 2 fichiers). Les données transitent par le client ; vérifiez donc la durée d'exécution et la bande passante pour la fonction Lambda ou la tâche Fargate de ce pattern. L'enregistrement détaillé (en japonais) : [Enregistrement de la copie côté serveur depuis un Access Point qui a renvoyé 403](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md). |
| L'ingestion échoue avec `AccessDenied` et rien n'est créé à destination (style NTFS) | Lisez l'ACL du parent de destination avec `icacls` ou l'API REST ONTAP. `errorCode` de `CopyObject` dans CloudTrail | Ni l'utilisateur de l'Access Point ni son groupe ne sont dans l'ACL du parent (6/6 refusés en groupe de travail, 7/7 en joint à AD). Les répertoires créés implicitement ne sont pas créés non plus | Ajoutez l'utilisateur de l'Access Point (ou son groupe) à l'ACL du parent avec le droit Modifier, puis ingérez de nouveau. Procédure dans [Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés) |
| Aucun enregistrement d'ingestion dans l'audit ONTAP (style NTFS) | Relisez la configuration d'audit (`enabled`, `events.file_operations`, `log_path`) et la SACL du parent. Lisez les fichiers de journal après avoir fermé le journal | Sous un parent sans SACL : 0 enregistrement. La voie S3 est consignée avec `Source=HTTP`, par son SID seul, et `CopyObject` et `PutObject` ont la même forme | Posez une SACL sur le parent. Vérifiez le principal IAM appelant dans les événements de données CloudTrail |
| L'Access Point d'un utilisateur UNIX LDAP est en `FAILED` (style UNIX) | `aws fsx describe-s3-access-point-attachments --names <nom> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`, `curl -sk --user fsxadmin "https://<point de terminaison de gestion>/api/svm/svms/<UUID du SVM>?fields=nsswitch"` | Environ 40 secondes après la création, `FAILED`, et `Message` vaut `Failed to lookup the provided user in ONTAP.`. `OntapError` est vide pour tous les `FAILED` | Vérifiez si le nom existe dans LDAP, la configuration LDAP, et `ldap` dans `passwd` et dans `group` du ns-switch. Après correction, supprimez l'Access Point en `FAILED` avec `aws fsx detach-and-delete-s3-access-point --name <nom>` et recréez-le |
| Le serveur LDAP est arrêté (style UNIX) | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`, joignabilité du port 389 du serveur LDAP | L'Access Point d'un utilisateur déjà résolu reste `AVAILABLE`, et `CopyObject` et `PutObject` continuent (96/96 en 32 minutes 25 secondes, 150/150 en 6 heures). La création avec un nom jamais résolu donne `FAILED` | Rétablissez LDAP. Pendant l'arrêt, ne créez pas d'Access Point avec un nouveau nom. `MISCONFIGURED` n'est pas apparu lors d'arrêts de 32 minutes 25 secondes et de 6 heures, et les arrêts plus longs que 6 heures n'ont pas été mesurés |
| Le rôle d'une identité OIDC ne peut pas être assumé, ou l'Access Point donne `AccessDenied` | L'erreur côté client, `aws iam get-role --role-name <nom du rôle> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 chiffres> --name <nom de l'Access Point>`, l'`errorMessage` de CloudTrail | L'échec de la prise du rôle est `Not authorized to perform sts:AssumeRoleWithWebIdentity` (3/3). Le refus de l'Access Point est `with an explicit deny in a resource-based policy` (3/3). La prise du rôle en échec n'est pas apparue dans le trail utilisé | Pour un échec de prise du rôle, comparez `aud` et `sub` de la stratégie d'approbation avec les valeurs du jeton. Pour un refus de l'Access Point, lisez si le rôle figure dans `aws:PrincipalArn` de la stratégie |
| Conservation des traces (après un incident) | Résultat de la requête du registre, copie de `manifests/`, export de `aws stepfunctions get-execution-history`, `aws cloudwatch describe-alarm-history --alarm-name <nom de l'alarme> --history-item-type StateUpdate`, journaux des fonctions | Les fichiers exportés se trouvent en dehors de la pile. L'historique de Step Functions n'est plus récupérable 90 jours après la fin, et l'historique des alarmes 30 jours | À faire avant de supprimer la pile ou de modifier la durée de conservation des journaux |

### Reprise après une suppression interrompue

Il arrive que `DELETING` ou `APPROVED` reste dans le registre, par exemple parce qu'une fonction Lambda s'est arrêtée en cours de suppression ou que les nouvelles tentatives sont épuisées. Même quand l'alarme revient à `OK`, l'état des fichiers ne change pas. Quand vous recevez une notification, vérifiez avec la commande suivante si `DELETING` ou `APPROVED` reste dans le registre pour ce `runId` (`status` et `key` sont des mots réservés de DynamoDB, ils sont donc remplacés par `#s` et `#k` dans l'expression). En changeant les valeurs de `:a` et `:b`, vous pouvez aussi chercher des éléments comme `FAILED`.

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

Vous pouvez aussi savoir s'il en reste par `COMPLETED_WITH_ERRORS`, `stuckDeleting` et `notDeleted` du résultat, et par `FilesStuckDeletingAlarm`. Si vous lancez la machine d'état d'archivage avec le même `runId` en ajoutant `"resume": true`, `reconcile` remet de l'ordre comme suit et demande une nouvelle approbation pour les fichiers restants.

| Registre | Access Point | Résultat du nettoyage |
|---|---|---|
| `DELETING` | Le fichier n'existe pas | `DELETED` (la suppression était faite. `reconciled: true`) |
| `DELETING`, `APPROVED` | Le fichier existe, ETag et taille identiques au registre | Remis à `VERIFIED`. Une nouvelle approbation est nécessaire pour supprimer |
| `DELETING`, `APPROVED` | Le fichier existe, différent du registre | `CHANGED` |
| L'un ou l'autre | L'exécution qui détient l'élément est encore en cours | On n'y touche pas |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

Même avec `ApprovalSigning=true` (par défaut), vous pouvez utiliser `"resume": true` avec le même `runId`. L'approbation de `resume` n'écrase pas le premier enregistrement de signature (`manifests/<runId>-approval-signed.json`) : elle s'ajoute, comme enregistrement de l'itération suivante, à `manifests/<runId>/resume-<n>-approval-signed.json` (`n` à partir de 2). Les enregistrements précédents subsistent et la chaîne de signatures se poursuit. Les approbations d'un même `runId` sont limitées à 50. Si vous la dépassez, refaites la sélection avec un nouveau `runId`.

L'itération reprise est une nouvelle cible d'approbation. Son manifeste n'écrase pas `manifests/<runId>.json` de la première itération : il est écrit dans `manifests/<runId>/resume-<n>.json` (la liste des éléments est dans `resume-<n>-items.json`). Le manifeste signé par la première approbation ne change pas. Pour savoir ce que cible la nouvelle approbation, ouvrez `manifests/<runId>/resume-<n>.json`. La notification de demande d'approbation indique la clé de cette itération par `Manifest: s3://.../<manifestKey>`. `tools/verify_approval_chain.py` compare chaque enregistrement au manifeste que désigne son `manifestKey`. Sans signature d'approbation (`ApprovalSigning=false`), il n'y a pas d'enregistrement à protéger : l'itération reste 1 et le manifeste est écrasé comme avant.

Périmètre vérifié. Un `resume` avec signature (2026-12-08, 15 fichiers, `MapConcurrency=1`) a fonctionné sur un environnement réel. Après la suppression de 2 fichiers, l'exécution a été arrêtée, puis relancée avec le même `runId` et `"resume": true` : `reconcile` a remis les 13 restants à `VERIFIED`, un nouvel enregistrement d'approbation `manifests/a4/resume-2-approval-signed.json` (13 éléments) a été écrit, et les 15 fichiers sont passés à `DELETED` (une fois). Cette version a écrasé `manifests/<runId>.json` par le manifeste de 13 éléments au `resume`, et l'outil d'audit a donc donné un `BREAK` `manifest differs from manifestSha256` sur l'enregistrement de la première itération (code de sortie 1 ; les liens de la chaîne et la tête concordaient). Pour corriger cela, les manifestes ont été séparés par itération. Le changement vers un manifeste par itération n'est vérifié que par des tests unitaires (moto), pas sur un environnement réel.

Si vous devez restaurer un élément resté `DELETING`, la machine d'état de restauration le restaure depuis la copie du compartiment d'archivage.

### Réapplication des attributs

À la fin de la restauration, `manifests/<runId>-reapply.sh` est écrit. Seuls les fichiers `RESTORE_VERIFIED` sont concernés. Les fichiers restaurés ont pour propriétaire 0:1 (vu en NFSv3 ; 0:2 en NFSv4.x), pour mode 644 et pour date de modification l'heure de la restauration : le script réapplique donc les valeurs d'origine. Exécutez le script en tant que root sur un hôte qui monte le volume en NFS.

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

Le script ne contient que `chown`, `chmod` et `touch -d` ; les valeurs du registre sont contrôlées selon un format strict et les clés sont protégées par des guillemets d'interpréteur en un seul mot. Une valeur qui ne respecte pas le format devient un commentaire et n'est pas exécutée. La définition du propriétaire, du groupe, du mode et de la date de modification par l'API REST ONTAP n'a pas été essayée ; ce chemin n'est donc pas inclus.

- Avant d'exécuter, vérifiez `superuser` de la règle de la stratégie d'export qui s'applique à cet hôte. La valeur par défaut de `-superuser` d'une règle de stratégie d'export ONTAP est `none` ; avec `none`, les requêtes uid 0 sont associées à l'utilisateur anonyme et `chown` échoue ([vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html), vérifié le 2026-12-08). Connectez-vous en SSH au point de terminaison de gestion du SVM et exécutez `vserver export-policy rule show -policyname <nom de la stratégie> -fields clientmatch,rorule,rwrule,superuser`. Je n'ai pas consigné les valeurs de la stratégie d'export de l'environnement vérifié
- Sur un volume de style NTFS, les ACL et le propriétaire d'origine ne sont pas restitués. `reapply.sh` ne traite que uid, gid, mode et mtime POSIX. Si vous faites d'un utilisateur Windows l'utilisateur de l'Access Point, le propriétaire du fichier restauré est cet utilisateur, et l'ACL était une seule ligne héritée (Everyone, contrôle total) (mesure avec `PutObject`. ONTAP 9.19.1P4D1, 2026-11-30, [note](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md) du Playbook (JA)). Avec `CopyObject` de l'ingestion, le propriétaire était l'utilisateur de l'Access Point et l'ACL était héritée du parent de destination (ONTAP 9.19.1P4D3, 2026-12-09, groupe de travail et joint à AD, au moins 3 fois chacun ; [Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés)). Je n'ai pas d'enregistrement d'une lecture de l'ACL après une restauration par `CopyObject` de la machine d'état de restauration. Si les droits d'accès d'origine sont une exigence de la migration, il faut un travail séparé pour réappliquer les ACL après la restauration
- Un client NFS qui a recherché une fois le nom d'un fichier avant sa restauration et obtenu « inexistant » peut continuer à ne pas voir ce fichier pendant environ 30 secondes après la restauration (29,6 à 29,9 secondes avec les montages par défaut en NFSv3, v4.0 et v4.1, 5 fois chacun. Note du Playbook)

### Mise à jour, retrait et recréation

| Opération | Ce qui reste | Ce qui disparaît | Procédure |
|---|---|---|---|
| La mise à jour a échoué (`sam deploy`) | L'état avant la mise à jour (la valeur par défaut de `samconfig.toml.example` est `disable_rollback = false`) | Les ressources que la mise à jour avait commencé à créer | Lisez la cause de l'échec avec `aws cloudformation describe-stack-events --stack-name <stack>`, corrigez les paramètres et relancez. Ne mettez pas à jour tant qu'il y a des exécutions en attente d'approbation |
| Suppression de la pile | Le compartiment d'archivage, la table du registre et la clé de signature (tous `Retain`) | Les fonctions Lambda, les machines d'état, les alarmes, la rubrique de notification, les groupes de journaux, les clés KMS de notification et de jeton de tâche (après une attente de suppression de 7 jours), l'alias de la clé de signature | Avant la suppression, conservez la clé publique de la clé de signature, exportez les journaux et le registre, et vérifiez qu'aucune exécution n'est en cours. La conservation avant le retrait figure dans « Modification et retrait » de « Points à vérifier avant la mise en production » |
| Recréation avec le même nom de pile | La table du registre `<stack>-ledger` et le compartiment d'archivage | Aucun | La création devrait échouer parce que le nom de la table du registre entre en conflit avec celle qui reste (d'après le nom fixe et `Retain`, sans avoir vérifié en recréant). Jusqu'à ce que vous décidiez de reprendre le registre, créez avec un autre nom de pile. Conservez l'ancien registre en lecture, pour restaurer les fichiers de l'ancienne pile |

Si des valeurs saisies avec une ancienne version du modèle ne respectent pas les contraintes de la nouvelle version, la mise à jour échoue avant le déploiement. Exemples : `ArchiveBucketKmsKeyArn` qui est l'ARN d'un alias (une valeur dont la déclaration IAM ne correspondait pas à l'exécution et qui était refusée), `ArchivePrefix` qui ne se termine pas par `/`, `VpcId` laissé vide alors que les 3 paramètres de l'API REST ONTAP ou `FargateImageUri` sont renseignés, `SecondCopyBucketName` identique à `ArchiveBucketName`, ainsi que `FargateImageUri` sans étiquette ni condensat, `AuditPrincipalArn` qui est la racine du compte ou l'ARN d'une session, `ArchivePrefix` qui contient des espaces ou des caractères non ASCII comme du japonais, et une combinaison `FargateCpu` et `FargateMemory` qui ne convient pas. Avant la mise à jour, lisez les valeurs actuelles avec `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"` et confrontez-les à la colonne « Contrainte » du tableau des paramètres.

Quand vous montez de version ce pattern, appliquez le modèle et le code des fonctions dans la même mise à jour. Si seul l'un des deux est mis à jour, toutes les suppressions deviennent `NOT_VERIFIED` et toutes les ingestions avec signature deviennent `NOT_APPROVED` (dans les deux cas, cela penche du côté de ne pas supprimer et de ne pas copier). Quand `version` de l'enregistrement de signature est autre que `1`, `delete` et `ingest` refusent avec `unsupported payload version`. Faites la mise à jour quand aucune exécution n'est en cours.

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### Paramètres à ne pas modifier après le déploiement

| Paramètre | Ce qui se passe si vous le modifiez | Conditions où la modification est acceptable |
|---|---|---|
| `ArchiveBucketName`, `ArchivePrefix` | Seul le compartiment ou le préfixe de la nouvelle valeur est autorisé dans l'IAM de la restauration, et les éléments copiés avec l'ancienne valeur ne peuvent plus être restaurés. Si vous modifiez après l'approbation, la suppression des éléments pas encore supprimés est aussi refusée avec `NOT_VERIFIED` (la vérification juste avant la suppression construit le compartiment et la clé à partir du réglage actuel). Si vous changez le nom du compartiment, un nouveau compartiment est créé et le compartiment d'origine reste (`UpdateReplacePolicy: Retain`) | Ne les modifiez pas. Si vous avez besoin d'un autre emplacement, créez une pile sous un autre nom de pile et conservez la pile d'origine pour les restaurations |
| `AccessPointAlias`, `AccessPointArn` | Les variables d'environnement des fonctions et IAM sont remplacés. Une exécution en attente d'approbation tente la suppression sur le nouvel Access Point | Quand aucune exécution n'est en cours ni en attente d'approbation |
| `ApprovalSigning` | `true` → `false` : la vérification de signature avant suppression disparaît. `false` → `true` : un élément `APPROVED` sans enregistrement de signature n'est pas supprimé (`NOT_APPROVED`). La clé de signature subsiste dans les deux cas. Le passage `false` → `true` crée une nouvelle clé, et avec `true` → `false` → `true`, tous les éléments approuvés avant le changement sont refusés avec `APPROVAL_SIGNATURE_INVALID` (observé sur les 10 fichiers de 2 ingestions, 2026-12-08. Pour la suppression d'archivage, c'est une déduction de l'implémentation) | Quand aucune exécution n'est en cours et qu'aucun élément n'est `APPROVED` ni `INGEST_APPROVED`. Après le changement, refaites l'approbation des ingestions et suppressions approuvées mais non exécutées |
| `RequireSeparateApprover` | Avec `false`, la comparaison entre la personne qui lance et l'approbateur disparaît | Quand une autre personne a approuvé la modification |
| `ApprovalTimeoutHours` | `watchdog` supprime les jetons plus anciens que la nouvelle valeur plus 1 heure. Si vous diminuez la valeur, le jeton d'une exécution en attente d'approbation est supprimé plus tôt | Quand aucune exécution n'est en attente d'approbation |
| `ApprovalValidityHours` | À partir de l'appel suivant de `delete`, la décision se fait avec la nouvelle durée de validité | Quand aucun élément `APPROVED` ne subsiste |
| `RestorePollMinutes`, `RestoreMaxWaitHours`, `MapConcurrency` | S'appliquent aux exécutions qui démarrent ensuite (la valeur entre dans le plan au démarrage de l'exécution) | Libre. Toutefois, dans la plage de « Intervalle d'attente de la restauration » |
| `ExcludePatterns`, `ExcludePrefixes` | S'appliquent aux nouvelles exécutions. Si vous les videz, la protection par défaut disparaît | Ne les videz pas |
| `IngestSourceBucketName` | Vide → valeur : les fonctions, la machine d'état et les rôles d'ingestion sont créés. Valeur → vide : ils sont supprimés. Les éléments `direction: INGEST` du registre restent | Quand aucune exécution d'ingestion n'est en cours |
| `VpcId`, `SubnetIds`, `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` | La fonction `ontap_rest` est créée ou supprimée | Quand aucune exécution n'est en cours |
| `FargateImageUri` | Une nouvelle révision de la définition de tâche est créée et la définition de la machine d'état est mise à jour. Les exécutions en cours continuent d'utiliser l'ancienne définition | Quand aucune exécution n'est en cours |

Lisez le jeu de modifications avant la mise à jour. S'il y a un remplacement du compartiment, de la table du registre ou de la clé KMS, n'exécutez pas.

```bash
aws cloudformation describe-change-set --change-set-name <nom> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success Metrics

### Outcome

Déplacer les fichiers peu consultés vers une classe S3 Glacier après vérification et approbation d'une personne, afin de réduire l'utilisation du volume. Les fichiers déplacés se retrouvent dans le registre et peuvent être restaurés.

### Metrics

Les valeurs cibles sont décidées par l'utilisateur. Aucune valeur n'est donnée ici.

| Catégorie | Indicateur | Définition |
|---|---|---|
| Business Outcome | Capacité libérée | Différence d'utilisation du volume avant et après l'exécution (après le nettoyage des snapshots). Notez la valeur d'avant l'exécution, avant de l'exécuter, avec `aws fsx describe-volumes`, par exemple. `bytesDeleted` (`-result.json`) est la somme des tailles des fichiers supprimés, pas la capacité libérée. Tant que des snapshots subsistent, l'utilisation du volume ne baisse pas, et pour des données compressées et dédupliquées, la capacité libérée est inférieure à la taille logique. Le nombre et la taille des fichiers concernés sont connus avant l'exécution par `count` et `totalBytes` du manifeste du dry run |
| Business Outcome | Économie mensuelle estimée sur la facturation du stockage | (Différence de tarif × Go déplacés depuis le pool de capacité) − (stockage de la classe d'archivage, part ajoutée par objet, frais de récupération). Pour les tarifs, voir [Estimation des coûts](#estimation-des-coûts). Seules les données placées dans le pool de capacité relèvent de cette formule. Pour les données placées sur SSD, la capacité SSD allouée ne diminue pas sur un système de fichiers de 1re génération ; les déplacer ne réduit donc pas la facturation du SSD ([Conditions favorables et défavorables](#conditions-favorables-et-défavorables)) |
| Technical KPI | Taux de concordance de la vérification | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Nombre d'éléments non supprimés | Somme de `CHANGED`, `MISMATCH` et `FAILED` |
| Technical KPI | Taux de concordance de la vérification de restauration | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Nombre d'éléments supprimés sans approbation | Doit être 0. Compte les éléments `DELETED` dont `approvedBy` ou `approvedAt` est vide |
| Cost KPI | Coût de chaque exécution : Lambda, Fargate, DynamoDB, requêtes S3, transitions d'état, stockage de la classe d'archivage | Avec la formule de [Estimation des coûts](#estimation-des-coûts), à partir de mesures avec `dryRun=true` et un petit `maxFiles` |
| Go / No-Go | Conditions techniques : lors d'une exécution de bout en bout sur un environnement réel, tous les fichiers copiés sont `VERIFIED`, un `CHANGED` provoqué volontairement n'est pas supprimé, l'auto-approbation par la personne qui lance est refusée, et la restauration aboutit à `RESTORE_VERIFIED`. Conditions métier : l'économie estimée dépasse le coût d'exploitation (temps d'approbation, traitement des demandes de restauration), le point d'entrée des demandes de restauration et le délai de réponse visé (durée de récupération de la classe comprise) sont fixés, l'information des utilisateurs est faite, et l'existence et la durée de conservation des sauvegardes sont conformes à la politique | Tant que ce n'est pas rempli, n'utilisez pas `dryRun=false` sur un volume de production. Décidez d'abord qui juge (propriétaire des données, approbateur, responsable de l'exploitation). Les points à vérifier figurent dans [Points à vérifier avant la mise en production](#points-à-vérifier-avant-la-mise-en-production) |

Le plan de PoC et les points à vérifier avant la production figurent dans la [liste de contrôle de revue avant production](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) (JA) et l'[inventaire avant migration](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) (JA) du FSx for ONTAP Adoption Playbook. Pour le PoC de ce pattern, en augmentant `maxFiles` à 20, 200 puis 2 000 et en notant la durée de l'exécution parente, le nombre de transitions d'état et le nombre de secondes de Fargate, vous obtenez les valeurs par fichier. Le tableau du plan de PoC figure dans [Démarrer dans votre environnement](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#%E8%87%AA%E7%92%B0%E5%A2%83%E3%81%A7%E3%81%AE%E5%A7%8B%E3%82%81%E6%96%B9) (JA) du Playbook.

### Measurement Method

Historique et journaux d'exécution de Step Functions (`/aws/vendedlogs/states/<stack>-archive`, `-restore` ; sans les données d'exécution), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, métriques EMF de CloudWatch (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`) et registre.

Cherchez les alarmes avec `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` (le nom que CloudFormation attribue est `<stack>-<ID logique>-<aléatoire>`). Toutes les notifications arrivent dans la rubrique de notification.

| Alarme | Condition de déclenchement | État après le déclenchement | Où regarder en premier |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | Au moins 1 échec, expiration ou interruption d'exécution en 5 minutes | Revient à `OK` en environ 5 minutes | « Notification d'échec d'exécution » de « Traitement des incidents » |
| `ApprovalPendingAlarm` | Une demande d'approbation attend une réponse depuis plus de `ApprovalAlarmHours` (24 par défaut) | Revient à `OK` quand le jeton disparaît (approbation, refus, expiration) | Idem « Alarme d'attente d'approbation » |
| `WatchdogHeartbeatAlarm` | La fonction `watchdog` n'a pas émis `ApprovalPendingHours` depuis 45 minutes (3 cycles de 15 minutes) | Revient à `OK` dès qu'elle recommence à l'émettre | Idem « Alarme d'attente d'approbation » (journal de `watchdog` et planification) |
| `FilesStuckDeletingAlarm` | `DELETING` ou `APPROVED` subsiste à la fin d'une exécution | Revient à `OK` en environ 5 minutes. Les fichiers restent | Idem « Suppression en attente » |
| `FilesFailedAlarm` | À la fin d'une exécution, il y a des éléments `FAILED` (l'exécution se termine par `COMPLETED_WITH_ERRORS`) | Revient à `OK` en environ 5 minutes | Idem « Élément en échec » |
| `ApprovalSignatureInvalidAlarm` | La signature ne correspond pas et un élément n'a pas été supprimé | Revient à `OK` en environ 5 minutes | `tools/verify_approval_chain.py` (avant `resume`) |
| `FilesMismatchAlarm`, `RestoreMismatchAlarm` | La copie ou le fichier restauré ne correspondait pas au registre | Revient à `OK` en environ 5 minutes. Les éléments discordants restent | Idem « Discordance de copie » et « Discordance de restauration » |
| `IngestMismatchAlarm` (seulement si l'ingestion est déployée) | Le fichier ingéré ne correspondait pas à la source | Revient à `OK` en environ 5 minutes | `filesByStatus` du résultat de l'ingestion |
| `IngestFailedAlarm` (seulement si l'ingestion est déployée) | À la fin d'une exécution d'ingestion, il y a des éléments `FAILED` (une exception s'est produite à l'étape de copie. L'exécution est considérée comme terminée) | Revient à `OK` en environ 5 minutes | Idem « Éléments non copiés par l'ingestion » |
| `IngestNotCopiedAlarm` (seulement si l'ingestion est déployée) | Des éléments listés ou approuvés restent sans avoir été copiés. Y compris les éléments dont l'approbation a expiré pendant l'attente de la récupération (`APPROVAL_EXPIRED`) et ceux dont la signature ne correspondait pas | Revient à `OK` en environ 5 minutes | Idem « Éléments non copiés par l'ingestion » |

Les alarmes ne notifient que lorsque leur état change ([Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html), vérifié le 2026-12-08). Les métriques de `FilesStuckDeletingAlarm`, `FilesFailedAlarm`, `ApprovalSignatureInvalidAlarm`, `FilesMismatchAlarm`, `RestoreMismatchAlarm` et `IngestMismatchAlarm` ne sont émises qu'une fois, à la fin de l'exécution : elles reviennent donc à `OK` en environ 5 minutes. Même quand elles reviennent à `OK`, l'état des fichiers n'a pas changé. Quand vous recevez une notification, vérifiez les éléments de ce `runId` avec la requête du registre de « Reprise après une suppression interrompue ». Si vous configuriez les alarmes pour rester longtemps en `ALARM`, un problème suivant survenant pendant ce temps ne serait pas notifié, car l'état ne changerait pas. Ce pattern privilégie l'acheminement de la notification et laisse l'état au registre.

`outcome` du résultat d'une exécution devient `COMPLETED_WITH_ERRORS` quand `DELETING` ou `APPROVED` subsiste, ou quand `FAILED` ou `MISMATCH` subsiste (si seul `CHANGED` subsiste, c'est `COMPLETED`).

La rubrique de notification est chiffrée avec une clé KMS gérée par le client. La clé gérée par AWS (`alias/aws/sns`) ne permet pas de modifier la stratégie de clé, et pour qu'EventBridge et les alarmes CloudWatch publient dans une rubrique chiffrée, il faut une clé gérée par le client qui autorise `kms:GenerateDataKey*` et `kms:Decrypt` aux principaux de service ([Gestion des clés d'Amazon SNS](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), consulté le 2026-11-26). Lors de l'exécution de bout en bout qui contrôle les exclusions et l'approbation (2026-11-26), j'ai vérifié que la notification d'échec d'EventBridge et la notification d'alarme arrivent.

## Performance Considerations

La valeur par défaut du parallélisme est fixée d'après les trois mesures suivantes (1 000 fichiers de 256 KiB, 1 fichier de 5,3 Go, 4 fichiers de 2 GiB). Le reste relève de facteurs de conception et n'a pas été mesuré.
- Le fichier d'origine est lu deux fois. La première lecture, pour calculer le hachage, se fait depuis l'Access Point ; la seconde est faite côté serveur par `CopyObject`. Les frais de requêtes de lecture s'appliquent et, pour les données du pool de capacité, les frais de lecture du pool de capacité aussi
- Le parallélisme est `MapConcurrency` (1 par défaut, pour l'archivage et la restauration). Dans une mesure, Lambda a lu 5,3 Go (environ 4,94 GiB) depuis l'Access Point en 69,8 secondes. Une lecture atteint environ 76 Mo/s, soit environ 60 % de la capacité de débit de 128 Mo/s de cet environnement. Avec 2 lectures, on obtient environ 152 Mo/s, ce qui dépasse la capacité d'après le calcul ; les fichiers sont lus deux fois et le même volume sert aussi les lectures et écritures de l'activité, d'où la valeur par défaut de 1. Les résultats de la lecture de gros fichiers avec un parallélisme élevé figurent dans l'élément suivant. Avec 1 000 fichiers de 256 KiB, la durée totale avec `MapConcurrency` 10 a été de 7 minutes 7 secondes, plus courte que celle de 69 minutes 10 secondes avec 1. Quand vous l'augmentez, observez `DataReadBytes` du système de fichiers et la latence des clients applicatifs pendant l'exécution
- J'ai mesuré 4 fichiers de 2 GiB (`GLACIER`, dry run jusqu'au calcul du hachage et à la copie) en parallèle d'une sonde NFSv3 sur le même volume (depuis un autre client, une petite opération qui lit 4 KiB en `O_DIRECT` et écrit 4 KiB en `O_DSYNC` toutes les 0,5 seconde et mesure sa latence ; elle n'est pas incluse dans ce dépôt) (2026-12-06 UTC, `SINGLE_AZ_1` de 1re génération à 128 Mo/s, une mesure par réglage). Dans les deux cas, 16 GiB ont été lus, parce que chaque fichier est lu deux fois. Avec `MapConcurrency` 4, le calcul du hachage et la copie se sont terminés en 1 minute 19 secondes ; la lecture du système de fichiers a atteint environ 286 Mo/s pendant la minute la plus chargée, `NetworkThroughputUtilization` au plus 113 % et le CPU au plus 43 %. La latence de lecture de la sonde est montée à p90 6,0 ms, p99 554 ms et maximum 575 ms (p50 au repos : 0,9 ms). L'écriture a été de p99 8,3 ms. Avec `MapConcurrency` 1, la durée a été de 4 minutes 30 secondes, la lecture d'environ 72 Mo/s, l'utilisation d'au plus 58 %, le CPU d'au plus 18 %, et la lecture de la sonde de p99 2,7 ms, maximum 4,3 ms. Si vous lisez de gros fichiers sur un système de fichiers de 128 Mo/s avec un `MapConcurrency` supérieur à 1, la latence de lecture des autres clients peut atteindre plusieurs centaines de ms. Pendant l'exécution, observez `DataReadBytes`, `NetworkThroughputUtilization` et la latence des clients
- La valeur par défaut de 5 GiB pour `LargeFileThresholdBytes` est fixée par la limite d'un seul `CopyObject`. Si une lecture reste constante à environ 76 Mo/s, on peut lire environ 63 GiB en 15 minutes (900 secondes) de Lambda d'après le calcul, mais c'est une mesure en un seul point
- Le listage charge tous les résultats de `ListObjectsV2` dans la mémoire d'une seule Lambda. Au-delà de quelques millions d'éléments, découpez avec `prefix`
- `selection=ATIME` parcourt les répertoires en profondeur d'abord. La limite du parcours est de 200 000 entrées (`ONTAP_SCAN_LIMIT`) ; au-delà, il renvoie le résultat partiel
- La durée d'attente de la restauration dépend de la classe et du `tier`. Pour S3 Glacier Deep Archive, AWS indique jusqu'à 12 heures en standard et jusqu'à 48 heures pour les gros volumes. La valeur par défaut de `RestoreMaxWaitHours` est 72. Pour une classe à longue attente, augmenter `RestorePollMinutes` réduit les transitions d'état de l'interrogation. Dans les restaurations `Standard` et `Bulk` mesurées, le premier fichier est revenu en 3 heures 10 minutes et 5 heures 28 minutes, et avec la valeur par défaut `MapConcurrency` 1, les attentes s'accumulent fichier par fichier (section sur la restauration). Dans la restauration `Standard` mesurée avec ce pattern, le premier fichier de S3 Glacier Deep Archive est revenu en environ 8 heures 21 minutes (`MapConcurrency` 4, section sur la restauration)
- Une tâche Fargate est interrompue à `FargateTimeoutSeconds` (7 200 secondes par défaut). Chaque Task a un `TimeoutSeconds`, et une expiration est reprise par une nouvelle tentative

#### Échelle et durée

| Nombre d'éléments | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1 000 | 69 min 10 s (mesuré) | 7 min 7 s (mesuré) |
| 10 000 | Environ 11,5 heures (extrapolé à 4,15 s par élément) | Environ 1,2 heure (extrapolé à 0,43 s par élément) |
| 100 000 (limite de `maxFiles`) | Environ 4,8 jours | Environ 11,9 heures |

La ligne de 1 000 éléments correspond à des fichiers de 256 KiB, `GLACIER`, 2026-11-29 au 2026-11-30 UTC, une mesure chacune (attente d'approbation comprise). À partir de 10 000 éléments, il s'agit d'un calcul qui prolonge linéairement la valeur de 1 000 éléments, non mesuré (raison : coût et temps). Ces valeurs ne s'appliquent pas si les fichiers sont gros ou si l'attente d'approbation est longue. Pour un grand nombre d'éléments, découpez avec `prefix` et répétez des exécutions avec `maxFiles` fixé. Après l'approbation, limitez la suppression à un nombre d'éléments qui se termine dans `ApprovalValidityHours` (24 heures par défaut).

L'étape de suppression traite un fichier par appel. L'enregistrement de signature (la liste de tous les fichiers approuvés) n'est lu depuis S3 qu'une fois par environnement d'exécution Lambda et vérifié avec KMS. Les fichiers traités ensuite dans le même environnement utilisent l'enregistrement déjà vérifié. La taille de l'enregistrement de signature est proportionnelle au nombre de fichiers approuvés. Si vous augmentez `MapConcurrency`, `kms:Verify` et les lectures de l'enregistrement de signature augmentent aussi du nombre d'environnements d'exécution. Je n'ai pas mesuré la durée de la seule étape de suppression, ni la lecture d'enregistrements de signature pour 10 000 éléments ou plus.

## Estimation des coûts

La facturation a été lue pour 2 exécutions de 1 000 fichiers de 256 KiB (tableau « Types d'utilisation » de cette section). Ce qui suit est la formule pour estimer à partir de l'utilisation mesurée et des tarifs publiés.

Les transitions d'état par fichier, sur deux exécutions de bout en bout, ont été les suivantes (une valeur chacune).

| Exécution | Transitions d'état par fichier | Source |
|---|---|---|
| Dry run d'archivage | 17 (119 ÷ 7), 18 (72 ÷ 4) | Exécution de bout en bout de 7 fichiers dont un de 5,5 GiB, exécution de bout en bout qui contrôle les exclusions et l'approbation |
| Archivage réel (suppression comprise) | 18 (127 ÷ 7), 19,5 (78 ÷ 4) | Exécution de bout en bout de 7 fichiers dont un de 5,5 GiB, exécution de bout en bout qui contrôle les exclusions et l'approbation |
| Restauration (`Expedited`. Pour l'exécution de bout en bout qui contrôle les exclusions et l'approbation, la vérification après restauration est comprise) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Exécution de bout en bout de 7 fichiers dont un de 5,5 GiB, exécution de bout en bout qui contrôle les exclusions et l'approbation |

Pour une classe à longue attente, les transitions d'état augmentent à chaque interrogation.

Le nombre de requêtes d'une exécution de 1 000 fichiers figure dans « Utilisation » du « Journal des mesures ».

Facturation d'une exécution de 1 000 fichiers (une journée, le 2026-11-30 UTC, ap-northeast-1, valeurs au niveau du compte dans Cost Explorer). S3, Lambda et Step Functions n'ont pas de données par ressource : ce ne sont pas des valeurs rattachées aux 2 exécutions. Les autres requêtes S3 du même jour comprennent d'autres travaux et ne sont pas indiquées.

| Type d'utilisation | Quantité | Montant facturé |
|---|---|---|
| Transitions d'état de Step Functions | 32 975 | 0,82 $ |
| Requêtes PUT vers S3 Glacier Flexible Retrieval | 2 031 | 0,07 $ |
| Lambda | Moins de 0,001 $ par type d'utilisation | Moins de 0,001 $ |

Pour 1 000 fichiers, les transitions d'état représentent environ 0,41 $ (environ 16,5 par fichier) et les PUT vers Glacier environ 0,035 $. Le stockage et la durée de stockage minimale ne sont pas inclus. Pour votre propre estimation, prenez sur les pages de tarification le tarif correspondant à la Région et à la date.

Stockage supplémentaire par objet ([Comparaison des classes de stockage Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), consulté le 2026-11-26) :

| Classe | Durée de stockage minimale | Part ajoutée par objet, taille facturable minimale |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 jours | Taille facturable minimale de 128 Ko |
| S3 Glacier Flexible Retrieval | 90 jours | 40 Ko de métadonnées (32 Ko au tarif de cette classe, 8 Ko au tarif de S3 Standard) |
| S3 Glacier Deep Archive | 180 jours | 40 Ko de métadonnées (32 Ko au tarif de cette classe, 8 Ko au tarif de S3 Standard) |

Formule d'estimation : coût mensuel ≈ nombre d'éléments × transitions d'état par fichier × tarif d'une transition d'état + durée d'exécution de Lambda et de Fargate × tarif + nombre d'éléments × (tarif des requêtes comme `CopyObject`, `HeadObject` et `DeleteObject`) + stockage (données + nombre d'éléments × part ajoutée) × tarif de la classe + frais de récupération lors des restaurations. Les tarifs se trouvent sur [Tarification d'Amazon S3](https://aws.amazon.com/s3/pricing/) et [Tarification d'AWS Step Functions](https://aws.amazon.com/step-functions/pricing/) ; saisissez-les après avoir vérifié la Région et la date. Aucun tarif n'est écrit ici.

### Surveillance des coûts et coûts fixes

- La limite d'une exécution est `maxFiles` (1 000 par défaut, 100 000 au maximum). Pour un essai, choisissez entre 5 et 20
- Quand vous créez la pile, les coûts fixes suivants subsistent. Deux clés KMS (notification et jeton de tâche), et, avec `ApprovalSigning=true` (par défaut), la clé de signature est la troisième. Chacune coûte 1 dollar US par mois ([Tarification d'AWS KMS](https://aws.amazon.com/kms/pricing/), vérifié le 2026-12-08). Les alarmes CloudWatch sont au nombre de 12 (les 3 alarmes d'ingestion seulement si l'ingestion est déployée) ; pour le tarif, vérifiez la Région et la date sur [Tarification d'Amazon CloudWatch](https://aws.amazon.com/cloudwatch/pricing/). Si vous utilisez Fargate ou une fonction Lambda dans le VPC, il faut aussi une passerelle NAT (facturée à l'heure et par Go traité). Je n'ai pas mesuré cette valeur
- Cost Explorer ne permet pas d'obtenir le coût de chaque exécution, car S3, Lambda et Step Functions n'ont pas de données par ressource. Si vous exploitez plusieurs piles, étiquetez chaque pile et activez les étiquettes de répartition des coûts. Après activation, leur prise en compte prend du temps. Les budgets (AWS Budgets) et la détection d'anomalies de coûts sont à configurer par l'utilisateur. Cette pile ne les crée pas
- Les transitions d'état de l'attente de restauration augmentent à chaque `RestorePollMinutes`. Une vérification compte 4 états (`WaitRestore`, `HeadRestore`, `CheckRestore`, `RestoreStateChoice`), chacun étant une transition (valeur comptée à partir de la définition de la machine d'état, pas une mesure de facturation). Les transitions d'attente par fichier sont 4 × arrondi supérieur (durée de récupération ÷ `RestorePollMinutes`). Pour S3 Glacier Deep Archive `Standard` (premier fichier mesuré à environ 8 heures 21 minutes), avec l'intervalle par défaut de 30 minutes, il y a environ 17 vérifications et environ 67 transitions ; avec un intervalle de 5 minutes, environ 101 vérifications et environ 401 transitions. Pour un `tier` dont l'attente dure plusieurs heures ou plus, augmentez `RestorePollMinutes`
- Les requêtes de lecture et de copie via l'Access Point sont aussi soumises à la tarification des requêtes S3. Pour les conditions de facturation de S3 Access Points de FSx for ONTAP, voir la [page de tarification de FSx for ONTAP](https://aws.amazon.com/fsx/netapp-ontap/pricing/). Le nombre de requêtes d'une exécution de 1 000 fichiers figure dans « Utilisation »
- Pour une restauration, s'appliquent les frais de récupération S3 Glacier, les frais de demande de récupération, le stockage de la copie temporaire (`days` jours) et les transitions d'état de l'attente. Pour les tarifs par classe et par `tier`, voir [Tarification d'Amazon S3](https://aws.amazon.com/s3/pricing/)
- Les copies d'un dry run sont aussi soumises à la facturation du stockage de la classe d'archivage et à sa durée de stockage minimale ([Nettoyage après un dry run](#nettoyage-après-un-dry-run)). Avec `EnableArchiveVersioning=true`, les versions écrasées et supprimées subsistent indéfiniment (ce modèle n'a pas de règle pour faire expirer les anciennes versions)

## Governance Note

> Ce pattern fournit des orientations d'architecture technique. Il ne constitue pas un avis juridique, de conformité ou réglementaire. Consultez des professionnels qualifiés au sein de votre organisation.
- Les résultats de la vérification et l'approbation sont des signaux auxiliaires qui servent à la décision finale d'une personne. Aucune IA n'est utilisée
- Si vous devez satisfaire une exigence de conservation et d'immuabilité, ce pattern ne la prend pas en charge. Il n'utilise pas Object Lock ni l'équivalent, de sorte qu'une personne autorisée peut supprimer
- Classification de la sortie : le registre et le manifeste contiennent le chemin, la taille, le hachage et les attributs des fichiers. Les chemins peuvent contenir des noms de personnes et des identifiants de patients ou de dossiers ; `data_classification` de la sortie vaut donc `RESTRICTED` par défaut (« accès restreint » de `shared/data_classification.py`). Si la classification des données d'origine est plus stricte, alignez-vous sur elle avec le paramètre `DataClassification`. C'est à l'utilisateur de décider de la classification. Le contenu des fichiers va dans le compartiment d'archivage ; traitez-le avec la même classification que les données d'origine
- Human Review : toute suppression passe par l'approbation d'une personne. Il n'y a pas d'approbation automatique fondée sur un niveau de confiance. L'ingestion ne supprime rien, et la valeur par défaut de `requireApproval` est `true`, mais `"requireApproval": false` permet de l'exécuter sans approbation. Par défaut, le pattern ne supprime pas si le principal qui a lancé l'exécution et celui qui a approuvé sont les mêmes. Cette comparaison porte sur des valeurs déclarées et ne prouve pas l'identité du principal. Le contrôle a posteriori se fait avec `userIdentity` de CloudTrail
- IAM : seul le rôle de la fonction `delete` a `s3:DeleteObject` sur l'Access Point, et seuls la machine d'état de restauration et le rôle de tâche Fargate de restauration ont `s3:PutObject` sur l'Access Point. La tâche Fargate d'archivage ne fait que copier : elle n'a ni l'autorisation de supprimer le fichier d'origine ni celle de l'écraser. Personne n'a l'autorisation de supprimer un élément du registre. Si l'ingestion est déployée, le rôle de la machine d'état d'ingestion s'ajoute aux principaux qui ont `s3:PutObject` sur l'Access Point. L'ingestion ne supprime rien. Aucune fonction de cette pile n'a l'autorisation de supprimer des objets du compartiment d'archivage. Toutefois, d'autres principaux du même compte autorisés à faire `s3:DeleteObject` peuvent supprimer la copie. Juste avant la suppression, la fonction `delete` relit la copie, et si elle est absente ou différente du registre, elle ne supprime pas le fichier du volume (`NOT_VERIFIED`). Les principaux qui peuvent supprimer des objets du compartiment doivent être limités par l'utilisateur avec des stratégies IAM, des stratégies de contrôle de service et la stratégie du compartiment. Le versionnement (`EnableArchiveVersioning`) rend les écrasements et suppressions réversibles, mais ce n'est pas Object Lock, et une personne autorisée peut aussi supprimer les versions.
- Audit : les approbations et suppressions sont consignées dans le registre (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), `manifests/<runId>-approval.json` et l'historique et les journaux d'exécution de Step Functions. Les suppressions ne sont consignées dans CloudTrail que si le journal de suivi active les événements de données S3. Lors de la vérification des chemins d'approbation et de restauration (2026-11-28), le journal de suivi qui avait `AWS::S3::AccessPoint` dans `resources.type` a enregistré 11 `DeleteObject`, tous du rôle de la fonction `delete`
- Nombre de copies : si vous ne configurez pas de seconde copie, après la suppression, l'objet du compartiment d'archivage est l'unique copie. La notification d'approbation l'indique
- Voici où subsistent des informations sur les fichiers quand une demande de suppression (par exemple une demande d'effacement de données personnelles) arrive. Ce pattern ne les supprime pas automatiquement. C'est à l'organisation de l'utilisateur de décider lesquelles supprimer et quand. Ce document n'est pas un avis juridique

  | Emplacement | Informations conservées | Durée de conservation |
  |---|---|---|
  | Compartiment d'archivage (et les anciennes versions avec `EnableArchiveVersioning=true`) | Contenu des fichiers | Jusqu'à suppression par un principal autorisé |
  | Compartiment de la seconde copie | Contenu des fichiers | Jusqu'à suppression par un principal autorisé |
  | Registre (DynamoDB) | Chemin, taille, somme de contrôle, uid, gid, mode, mtime, atime, enregistrement d'approbation | Les éléments n'ont pas d'expiration (TTL) et subsistent après la suppression de la pile |
  | `manifests/` | Liste comprenant les chemins, enregistrements d'approbation, résultats | Jusqu'à suppression par un principal autorisé |
  | Snapshots du volume, destinations SnapMirror, sauvegardes du volume | Contenu des fichiers supprimés | Selon le réglage de conservation de chacun |
  | Événements de données CloudTrail | Noms des clés | Selon la configuration du journal de suivi |
  | Historique des exécutions Step Functions | Peut contenir les clés des fichiers | 90 jours après la clôture de l'exécution |
  | Journaux des fonctions | Peuvent contenir les clés des fichiers (le journal de la fonction `delete` affiche les 12 premiers caractères du SHA-256 à la place de la clé) | `LogRetentionInDays` (90 jours par défaut). Supprimés avec la pile |
  | Historique des alarmes | Nom et état de l'alarme | 30 jours |

- Décidez à l'avance avec la personne qui gère les enregistrements de la durée de conservation du registre, de `manifests/`, des copies de dry run et des journaux. Tant que ce n'est pas décidé, ne supprimez ni le registre ni `manifests/`
- Quand vous éliminez des objets archivés (par exemple en les supprimant avec le cycle de vie S3), ils ne passent pas par le circuit d'approbation de ce pattern. Obtenez l'approbation de l'élimination séparément. Si vous supprimez des objets du compartiment avec le cycle de vie S3, le registre reste `DELETED` et continue de noter qu'une copie existe. Le comportement d'une restauration lancée ensuite n'a pas été mesuré

## Contraintes et points non vérifiés

- La copie directe d'un Access Point vers un compartiment d'une autre Région a donné `AccessDenied` (une fois, avec un Access Point). La seconde copie ne vise que des compartiments de la même Région
- Vérification sur un volume de style UNIX. Une modification du contenu qui ne change ni la taille ni mtime n'est pas détectée par la vérification de l'ETag et de la taille (« Comportements confirmés par les exécutions de bout en bout » du « Journal des mesures »). `chown` et `chmod` n'ont modifié ni l'ETag ni `LastModified` (fichier de 64 KiB, identique 30 secondes plus tard, 2026-12-06 UTC, une fois). Par conséquent, les modifications du propriétaire et du mode ne sont pas non plus détectées par la vérification de l'ETag et de la taille
- La lecture des attributs utilise le listage de répertoire. Pour un seul fichier, tout le répertoire parent est lu ; c'est donc lent pour un grand répertoire
- Le versionnement du compartiment d'archivage n'est pas Object Lock. Les versions subsistent, mais une personne autorisée peut aussi les supprimer
- Les fichiers de plus de 50 GiB ne sont pas sélectionnés par défaut. Si vous les incluez avec `allowOversize: true`, la restauration demande la récupération S3 Glacier mais ne copie pas vers l'Access Point, et le registre passe à `RESTORED_IN_BUCKET`. Vous téléchargez directement depuis la clé du compartiment
- `requestedBy` et `approver` sont des valeurs déclarées. Vérifiez la séparation par principal avec IAM et CloudTrail
- L'ingestion ne vise qu'un seul compartiment source par pile (`IngestSourceBucketName`). Une exécution traite 1 000 éléments au plus, et le `HeadObject` du listage est fait par une seule Lambda. Il n'y a pas de mécanisme pour poursuivre une exécution interrompue ; pour ingérer à nouveau le même contenu, utilisez un nouveau `runId`. Les clés déjà copiées deviennent `EXISTS`
- Ce que l'ingestion n'a pas mesuré. Chaque raison relève d'une catégorie : techniquement difficile, ou hors du périmètre de cette vérification. Les éléments sont les suivants. Le rôle de tâche de Fargate (au-delà de 5 GiB) a-t-il aussi besoin de `kms:Decrypt` (compartiment source SSE-KMS ; raison : hors périmètre). J'ai mesuré le 2026-12-10 S3 Glacier Deep Archive en `Standard` et `Bulk`, l'attente en série de 5 fichiers avec `MapConcurrency=1` et l'ingestion depuis un compartiment source SSE-KMS (« Résultats des vérifications complémentaires »). Je n'ai pas mesuré la copie après une récupération `Bulk` de S3 Glacier Flexible Retrieval (raison : temps). Les 4 éléments suivants, non mesurés lors de la vérification du 2026-12-07, l'ont été le 2026-12-08 (« Vérification de la version modifiée sur un environnement réel ») : `INGEST_MISMATCH` quand le contenu copié diffère de la source (reproduit en exécutant en parallèle un traitement qui réécrit la clé de destination de l'Access Point), une exécution de 1 000 éléments et la modification de `MapConcurrency`, la vérification par `tools/verify_approval_chain.py` des enregistrements d'approbation de l'ingestion, l'ingestion avec `ApprovalSigning=false`
- Ce qui n'a pas été mesuré pour les utilisateurs UNIX LDAP, OIDC et l'audit de style UNIX. La catégorie de raison est le temps, le hors périmètre ou le techniquement difficile. LDAP avec liaison, et le retard des réponses de LDAP (raison : temps ; la mesure a utilisé un accès anonyme et 1 serveur). La transition vers `MISCONFIGURED` (absente lors d'arrêts de 32 minutes 25 secondes et de 6 heures ; un arrêt plus long que 6 heures, raison : temps). Le nom de la couche qui conserve l'ancien uid, et l'exécution de `vserver nfs credentials flush` (raison : temps ; l'appel REST a renvoyé `404`). L'audit ONTAP avec l'Access Point d'un utilisateur LDAP (raison : temps). Les autres formes de désignation d'un Access Point de FSx for ONTAP comme cible de S3 Access Grants (raison : 2 formes ont été refusées et d'autres n'ont pas été essayées). J'ai mesuré LDAPS, STARTTLS, l'utilisation d'un utilisateur AD comme `UnixUser`, le filtrage par groupe OIDC et le comportement après l'expiration du jeton, ainsi que SAML, le 2026-12-10 (« Résultats des vérifications complémentaires »).
- Une fenêtre subsiste entre le contrôle de non-écrasement et l'écriture. S3 Access Points de FSx for ONTAP ne prend pas en charge les écritures conditionnelles (Limitations de « Access point compatibility » du FSx for ONTAP User Guide, vérifié le 2026-12-08) ; si un fichier du même nom est créé entre le contrôle et la fin de l'écriture, il est écrasé. Pour un fichier de taille inférieure ou égale au seuil (5 GiB par défaut), la fenêtre va du contrôle à la fin de `CopyObject`. Pour un fichier plus grand, elle va du contrôle de la tâche Fargate à la fin de la copie multipart. Je n'ai pas mesuré la durée de la fenêtre. Si vous prenez un snapshot du volume avant la restauration, vous pouvez récupérer depuis le snapshot le contenu précédent qui aurait été écrasé
- Fenêtre avant la suppression : `DeleteObject` de l'Access Point ne prend pas en charge la suppression conditionnelle ; si le fichier est modifié entre la vérification par `HeadObject` et la suppression, ce n'est pas détecté. Cette fenêtre correspond à un aller-retour d'appel d'API
- La restauration et l'ingestion ne restituent pas les ACL ni le propriétaire NTFS (« Réapplication des attributs »). L'ACL d'un fichier ingéré est déterminée par l'héritage depuis le parent de destination ([Application des droits d'accès et de l'audit aux fichiers ingérés](#application-des-droits-daccès-et-de-laudit-aux-fichiers-ingérés))
- N'incluez pas de répertoires de données tabulaires dans l'ingestion (il n'y a pas de motifs d'exclusion). La synchronisation continue n'est pas possible (« Choisir l'usage de l'ingestion »)

## Journal des mesures

Le fonctionnement de ce pattern a été vérifié par des tests unitaires et par des vérifications sur un environnement AWS réel. Les vérifications réelles ont eu lieu du 2026-11-24 au 2026-12-10 (UTC) sur FSx for ONTAP à ap-northeast-1 (ONTAP 9.19.1P4D1 ; pour la vérification du 2026-12-08 seulement, la version n'a pas été enregistrée ; les vérifications du 2026-12-09 ont utilisé 9.19.1P4D3). La vérification du 2026-12-09 a été faite au moins 3 fois par élément (sauf ceux dont le nombre est indiqué), les autres éléments une fois chacun. Sauf mention contraire, le système de fichiers est de 1re génération `SINGLE_AZ_1` (128 Mo/s). Le `MULTI_AZ_2` de 2e génération (384 Mo/s) n'a été utilisé qu'une fois. Le SVM joint à AD n'a été utilisé qu'une fois. Il a été créé sur le même système de fichiers (1re génération) que le SVM de comparaison non joint à AD (élément Active Directory de « Comportements confirmés par les exécutions de bout en bout »). Pour la vérification des droits d'accès et de l'audit du 2026-12-09, le SVM à serveur CIFS en groupe de travail et le SVM joint à AD ont été créés sur des systèmes de fichiers différents (tous deux de 1re génération `SINGLE_AZ_1`). Les vérifications de LDAP, d'OIDC, de l'audit UNIX et de l'attente de récupération ont été faites sur un autre système de fichiers (1re génération `SINGLE_AZ_1`, 1 024 GiB, 128 Mo/s). Les conclusions sont : (1) le flux de copie, vérification, approbation, suppression, restauration et ingestion a fonctionné ; (2) une suppression sans approbation, une discordance de vérification des copies et une modification pendant l'attente d'approbation n'ont pas supprimé les fichiers ; (3) ce qui n'a pas été mesuré est écrit dans « Ce qui n'a pas été vérifié » et « Contraintes et points non vérifiés ». Si vous avez besoin des éléments qui fondent les chiffres, ouvrez le volet repliable suivant.

<details>
<summary>Liste des vérifications, résultats par étape, utilisation, comportements confirmés sur un environnement réel, résultats de la vérification des signatures, de l'ingestion, des droits d'accès et de l'audit, ainsi que de LDAP et d'OIDC (environ 440 lignes)</summary>

### Liste des vérifications

Sous le titre de chaque élément figurent l'environnement, les conditions et le contenu vérifié. Sauf mention contraire, l'environnement est le même que celui du premier élément (vérification du comportement d'AWS sur lequel s'appuie le pattern).

#### Vérification du comportement d'AWS sur lequel s'appuie le pattern (2026-11-24, 2026-11-26)

Conditions : le comportement d'AWS sur lequel s'appuie ce pattern a été vérifié une fois chacun sur un environnement réel (consigné dans le document de comparaison cité dans la vue d'ensemble ; 2026-11-24 et 2026-11-26, ap-northeast-1, `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point : root UNIX)

- Avec `ChecksumAlgorithm=SHA256` sur `CopyObject`, `ChecksumSHA256` du compartiment correspondait au SHA-256 du fichier en `FULL_OBJECT` (jusqu'à 8 MiB).
- Pour un multipart de 5,5 GiB, le SHA-256 est `COMPOSITE`, et le CRC64NVME correspondait en `FULL_OBJECT`.
- `--copy-source-if-match` avec un ETag périmé donne `PreconditionFailed`.
- `DeleteObject` de l'Access Point ne prend pas en charge `If-Match`.
- L'intégration SDK de Step Functions a pu passer l'alias de l'Access Point dans `Bucket`

#### Tests unitaires et tests de structure

Conditions : vérifié dans ce dépôt

- Tests unitaires avec moto, et tests de structure de la machine d'état et d'IAM.
- Aucune connexion à AWS.
- Les autorisations et réglages de [Prérequis de déploiement et d'exploitation](#prérequis-de-déploiement-et-dexploitation) sont contrôlés par les tests

#### Exécution de bout en bout de 7 fichiers dont un de 5,5 GiB (2026-11-26)

Conditions : vérifié une fois chacun lors de l'exécution de bout en bout de 7 fichiers dont un de 5,5 GiB (2026-11-26, ap-northeast-1, `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point : root UNIX, `selection=ATIME`, `GLACIER`, 7 fichiers)

- Avec l'API REST ONTAP, la sélection par `accessed_time` et la lecture de uid, gid, mode, mtime et atime ont fonctionné. La racine est la racine du volume, et le chemin ne commence pas par une barre oblique. `unix_permissions` est revenu sous la forme de l'entier `640`
- `ItemReader` et `ResultWriter` du Distributed Map ont fonctionné
- Fargate a fait la copie multipart de 5,5 GiB (avec `CopySourceIfMatch`), et le CRC64NVME correspondait au registre
- Lambda a calculé le hachage de 5,3 Go (environ 4,94 GiB) en 69,8 secondes (mémoire 2048 Mo, 152 Mo utilisés)
- La seconde copie a été créée et a réussi la vérification
- Après l'approbation, les 6 fichiers approuvés sont passés à `DELETED`
- Le fichier modifié par NFS pendant l'attente d'approbation est passé à `CHANGED` et n'a pas été supprimé
- Quand l'approbation a été refusée, rien n'a été supprimé
- La restauration `Expedited` (5,5 GiB compris) a réussi, et le SHA-256 des 6 fichiers restaurés correspondait. Sur les 7 fichiers, le fichier restant avait été modifié et n'a été ni supprimé ni restauré
- Avec `reapply.sh`, uid, gid, mode et mtime sont revenus aux valeurs d'origine

#### Exécution de bout en bout qui contrôle les exclusions et l'approbation (2026-11-26)

Conditions : vérifié une fois chacun lors de l'exécution de bout en bout qui contrôle les exclusions et l'approbation (2026-11-26, ap-northeast-1, `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point : root UNIX, `GLACIER`, avec seconde copie. Le dry run est en `selection=ATIME`, l'exécution réelle en `selection=MTIME` avec lecture des attributs par l'API REST ONTAP. Fichiers de 64 octets à 1 MiB et fichier creux de 51 GiB)

Cette exécution a vérifié des points que l'exécution de bout en bout de 7 fichiers dont un de 5,5 GiB n'avait pas vérifiés.

- Avec la sélection `maxFiles=50`, 3 fichiers de 64 octets et 1 fichier de 131 071 octets ont été écartés par la taille minimale, et 131 073 octets sont restés
- Les fichiers `*.vmdk` et les fichiers du préfixe indiqué pour la conservation légale ont été écartés de la sélection
- Le fichier creux de 51 GiB a été consigné dans le registre comme `SKIPPED_TOO_LARGE` et n'a pas été copié
- Un `runId` déjà utilisé et une entrée d'exécution réelle sans `requestedBy` se sont arrêtés sur une erreur d'entrée
- Une approbation avec le même ARN que le principal qui a lancé l'exécution est devenue `APPROVAL_REFUSED`, et rien n'a été supprimé
- Un appel direct de la fonction `delete` sans approbation a donné `NOT_APPROVED`, sans suppression
- Avec l'approbation d'un autre principal, 3 fichiers ont été supprimés, et le fichier modifié pendant l'attente d'approbation est resté `CHANGED`
- À la vérification après la restauration, 3 fichiers sont passés à `RESTORE_VERIFIED`
- Une alarme a pu publier dans une rubrique chiffrée par KMS

#### Vérification de l'appel direct de la fonction de suppression (2026-11-26)

Conditions : vérifié une fois chacun lors de la vérification de l'appel direct (2026-11-26, même Access Point du même compte, `selection=MTIME`, `GLACIER`, sans Fargate, 8 fichiers de 256 KiB, `MapConcurrency=1`)

- Quand l'exécution a été arrêtée juste après l'approbation, les éléments `APPROVED` sont restés.
- L'appel direct de la fonction `delete` pour ces éléments a donné `NOT_APPROVED` (`approval not current`) avec le `claim` d'une autre exécution, et `NOT_APPROVED` (`claiming execution is not running`) même avec le `claim` portant l'ARN de l'exécution arrêtée elle-même. Rien n'a été supprimé dans les deux cas.
- `reconcile` a remis les éléments restants à `VERIFIED`.
- Lors de la suppression normale d'une exécution en cours, tous les éléments approuvés sont passés à `DELETED`.
- Après l'approbation et après le refus, le paramètre du jeton de tâche avait disparu.
- Le jeton était chiffré avec la clé KMS de la pile

#### Vérification des chemins d'approbation et de restauration (2026-11-28)

Conditions : vérifié une fois chacun lors de la vérification des chemins d'approbation et de restauration (2026-11-28, ap-northeast-1, `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point : root UNIX, `GLACIER`, avec seconde copie, avec Fargate, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`)

- Avec l'approbation par un rôle IAM temporaire réservé à l'approbation, 3 fichiers (dont un de 5,5 GiB) sont passés à `DELETED`.
- L'approbation par le même principal que celui qui a lancé l'exécution a donné `APPROVAL_REFUSED`.
- Dans CloudTrail, `userIdentity` de `SendTaskSuccess` (événement de gestion) était le rôle d'approbation pour l'approbation acceptée, et le principal qui avait lancé l'exécution pour l'approbation refusée.
- Les 11 événements `DeleteObject` (journal de suivi d'événements de données avec `resources.type` égal à `AWS::S3::AccessPoint`) venaient tous du rôle de la fonction `delete`, et `resources` contenait `AWS::FSx::Volume`, `AWS::S3::AccessPoint` et `AWS::S3::Object`.
- Pour la restauration du fichier de 5,5 GiB, la tâche Fargate a fait la copie et la vérification après restauration, et l'élément est passé à `RESTORE_VERIFIED` (le SHA-256 correspondait à la valeur enregistrée au préalable par NFS).
- La nouvelle tentative de suppression avec le `claim` d'une exécution en cours a fait passer à `DELETED` (`already gone on retry`) un fichier déjà supprimé.
- Quand une exécution terminée en `COMPLETED_WITH_ERRORS` a été relancée avec `"resume": true`, `reconcile` a fait passer à `DELETED` l'élément qui avait disparu et à `VERIFIED` l'élément restant, et après l'approbation cet élément a été supprimé.
- Un élément `APPROVED` dont l'approbation datait de plus d'une heure était `NOT_APPROVED` (`approval not current`) même avec le `claim` d'une exécution en cours, alors que le témoin avec l'heure d'approbation juste avant était `DELETED`.
- Quand l'attente d'approbation a duré environ 69 minutes, `ApprovalPendingAlarm` est passée à `ALARM` et la notification est arrivée.
- Quand un autre fichier avait été placé par NFS sur le chemin supprimé avant la restauration, le résultat était `EXISTS`, et le SHA-256 du fichier NFS n'a pas changé.
- Quand la copie du compartiment d'archivage a été remplacée par une version de contenu différent avant la restauration, le résultat était `RESTORE_MISMATCH` et `RestoreMismatchAlarm` est passée à `ALARM`.
- Quand la version d'origine a été remise comme la plus récente et la restauration refaite avec `"retryMismatched": true`, le résultat était `RESTORE_VERIFIED`.
- Les dry runs `selection=ATIME` exécutés 12 secondes et environ 5 minutes après avoir mis atime en 2020 avec `touch -d` ont tous deux sélectionné 2 fichiers

#### Vérification de la signature d'approbation (2026-11-29)

Conditions : vérifié une fois chacun lors de la vérification de la signature d'approbation (2026-11-29, ap-northeast-1, `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point : root UNIX, `selection=MTIME`, `GLACIER`, sans seconde copie, sans Fargate, fichiers de 256 KiB, `ApprovalSigning=true`)

- J'ai vérifié la création de l'enregistrement d'approbation signé, la vérification avant suppression, l'exécution de l'outil d'audit et le rapprochement avec CloudTrail. Les résultats figurent dans « [Résultats de la vérification des signatures d'approbation](#résultats-de-la-vérification-des-signatures-dapprobation) »

#### Vérifications complémentaires (2026-11-29 au 2026-11-30 UTC)

Conditions : vérifié une fois chacun lors des vérifications complémentaires (2026-11-29 au 2026-11-30 UTC, sauf mention contraire ap-northeast-1, `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point : root UNIX, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, sauf mention contraire `MapConcurrency=1`)

- J'ai vérifié qu'une attente d'approbation se termine par `States.Timeout` et que la fonction `watchdog` supprime les jetons de tâche restants
- J'ai mesuré les durées d'attente des restaurations `Standard` et `Bulk`
- J'ai mesuré une exécution de 1 000 fichiers de 256 KiB avec `MapConcurrency` 1 et 10
- J'ai vérifié que les fichiers supprimés peuvent être lus depuis un snapshot du volume, et la capacité qui revient après la suppression
- J'ai exécuté 10 fois un dry run `selection=ATIME` environ 10 secondes après `touch -a` et vérifié s'ils étaient sélectionnés
- J'ai vérifié la détection en remplaçant, restaurant et supprimant l'enregistrement signé et la tête de la chaîne du registre
- J'ai vérifié les résultats de l'archivage, de la suppression et de la restauration sur un Multi-AZ de 2e génération, sur un utilisateur UNIX autre que root, et sur un volume de style NTFS avec un utilisateur Windows local
- J'ai copié un fichier de 51 GiB d'un Access Point vers un compartiment
- Les résultats figurent dans les sections ci-dessous et dans « [Résultats de la vérification des signatures d'approbation](#résultats-de-la-vérification-des-signatures-dapprobation) »

#### Vérification avec des réglages modifiés (2026-12-06 UTC)

Conditions : vérifié une fois chacun (2026-12-06 UTC. L'environnement est celui du premier élément, avec un système de fichiers de 128 Mo/s, et sauf mention contraire `ApprovalSigning=true`)

- Sans stratégie sur l'Access Point, avec seulement les rôles IAM de la pile du même compte, l'exécution est allée de l'approbation à la suppression (2 fichiers de 256 KiB, `DEEP_ARCHIVE`)
- J'ai restauré 2 fichiers de 256 KiB placés dans S3 Glacier Deep Archive en `Standard` avec `MapConcurrency` 4. Les deux étaient `RESTORE_VERIFIED` (le SHA-256 lu par NFS correspondait au registre), avec pour propriétaire 0:1, pour mode 644 et pour résultat `COMPLETED`
- J'ai exécuté un dry run de 4 fichiers de 2 GiB (`GLACIER`) avec `MapConcurrency` 4 puis 1, et mesuré la latence de la sonde NFSv3 sur le même volume
- J'ai vérifié qu'on peut restaurer depuis une destination SnapMirror (dans le même SVM, `MirrorAllSnapshots`) et pendant combien de temps les fichiers supprimés restent sur la destination
- Sur un SVM joint à Active Directory (AWS Managed Microsoft AD, volume de style NTFS), j'ai vérifié que l'archivage et la restauration fonctionnent de bout en bout, et l'erreur quand les contrôleurs de domaine sont injoignables
- Avec `allowOversize: true`, la sélection, le calcul du hachage, la copie et la suppression après approbation d'un fichier de 51 GiB ont réussi
- J'ai lu dans Cost Explorer la facturation des 2 exécutions de 1 000 fichiers du 2026-11-30 UTC
- Les résultats figurent dans les sections ci-dessous

#### Vérification du processus d'ingestion (2026-12-07 UTC)

Conditions : vérifié une fois chacun (2026-12-07 UTC. L'environnement est celui du premier élément, avec un système de fichiers de 128 Mo/s, un nouveau volume de style UNIX créé pour cette vérification, `ApprovalSigning=true`, `RestorePollMinutes=1`)

- J'ai ingéré 64 octets et 1 MiB de S3 Standard, sans approbation puis avec approbation
- Que l'approbation soit refusée, donnée par la personne qui a lancé l'exécution, ou expirée, rien n'a été copié
- J'ai ingéré 256 KiB de S3 Glacier Flexible Retrieval avec `Expedited`
- Quand l'Access Point avait la même clé, le résultat était `EXISTS` et le fichier n'a pas été écrasé
- J'ai ingéré un objet avec des métadonnées POSIX et exécuté `reapply.sh` par NFS
- J'ai ingéré 10 MiB placés avec un SHA-256 en plusieurs parties (inutilisable comme valeur globale)
- J'ai ingéré des objets de plus de 50 GiB (environ 50,8 GiB) et de plus de 5 GiB avec Fargate (environ 5,08 GiB)
- Les résultats figurent dans « [Résultats de la vérification de l'ingestion](#résultats-de-la-vérification-de-lingestion) »

#### Vérification de la version modifiée sur un environnement réel (2026-12-08 UTC)

Conditions : une fois chacune (2026-12-08 UTC, ap-northeast-1, 1re génération `SINGLE_AZ_1` (128 Mo/s), volume de style UNIX, utilisateur de l'Access Point : root UNIX. La version d'ONTAP n'a pas été enregistrée lors de cette vérification. Le rôle de la personne qui lance et le rôle de l'approbateur étaient distincts, assumés dans des sessions séparées, avec `RequireSeparateApprover=true`, `ApprovalSigning=true`, `ApprovalValidityHours=24`. La version déployée est le code d'avant la correction des défauts décrits plus loin)

- Le parcours de l'approbation à la suppression, `NOT_VERIFIED`, `MANIFEST_CHANGED` et un `resume` avec signature ont été vérifiés dans le sens archivage
- `EXISTS` et `FAILED` de la restauration, et le refus de `RestorePollMinutes=1`, ont été vérifiés dans le sens restauration
- L'échec de signature de l'ingestion, l'absence de signature, l'expiration de l'approbation (reproduite en réécrivant l'heure d'approbation), 1 000 éléments et `INGEST_MISMATCH` ont été vérifiés dans le sens ingestion
- L'outil d'audit a été exécuté sur la chaîne entière et sur des approbations parallèles
- La mise à jour d'atime et le retard avant son apparition dans la liste des fichiers d'ONTAP, l'ETag après `chown` et `chmod`, et la classe des anciennes versions dans un compartiment avec versionnement activé ont été vérifiés
- Pour l'ingestion, le temps de fin d'une récupération `Standard` de S3 Glacier Flexible Retrieval a été mesuré avec `MapConcurrency` 1 et 4. 5 fichiers chacun, `ApprovalValidityHours=24`. Dans les deux exécutions, `ApprovalSigning` avait été changé en cours de vérification, si bien que la copie après la récupération a été refusée par la vérification de signature pour tous les fichiers
- Les résultats figurent dans « [Résultats de la vérification de la version modifiée](#résultats-de-la-vérification-de-la-version-modifiée) »

#### Vérification des droits d'accès et de l'audit des fichiers ingérés (2026-12-09 UTC)

Conditions : ap-northeast-1, ONTAP 9.19.1P4D3, 1re génération `SINGLE_AZ_1` (1 024 GiB, 128 Mo/s), volume de style NTFS, utilisateur de l'Access Point de type WINDOWS. Le SVM en groupe de travail et le SVM joint à AD sont sur des systèmes de fichiers différents. Le client Windows est un Windows Server 2022 (t3.large). Au moins 3 fois par élément (sauf indication du nombre de fois)

- Le propriétaire et l'ACL des fichiers ingérés par `CopyObject` (comparés à `PutObject`) ont été lus depuis Windows et par l'API REST ONTAP
- L'ACL a été posée d'abord sur le parent, puis on a ingéré et lu l'ACL des nouveaux fichiers et répertoires. On a aussi ingéré avec un parent dont l'ACL ne contient pas l'utilisateur de l'Access Point (comparaison)
- On a vérifié dans la même exécution si un utilisateur autorisé et un utilisateur non autorisé pouvaient ouvrir le même fichier par SMB
- L'audit ONTAP a été activé et on a lu les enregistrements des voies S3 et SMB sous un parent portant une SACL et sous un parent sans SACL (comparaison)
- Les événements de données CloudTrail ont été lus depuis le S3 de destination
- Des objets avec métadonnées POSIX ont été ingérés
- En groupe de travail, la machine d'état d'ingestion a été exécutée une fois avec 5 fichiers. En SVM joint à AD, une injoignabilité des contrôleurs de domaine a été provoquée une fois
- Les résultats figurent dans « [Résultats de la vérification des droits d'accès et de l'audit](#résultats-de-la-vérification-des-droits-daccès-et-de-laudit) »

### Environnement de l'exécution de bout en bout et résultats par étape

L'environnement est ap-northeast-1, FSx for ONTAP `SINGLE_AZ_1` de 1re génération, ONTAP 9.19.1P4D1, volume de style de sécurité UNIX, et utilisateur du système de fichiers de l'Access Point : root UNIX. La date d'exécution est le 2026-11-26 (heure du Japon), et chaque étape n'a été exécutée qu'une fois. La configuration est `selection=ATIME`, `GLACIER`, avec seconde copie, et Fargate en arm64 avec 2 vCPU et 8 GiB. Les données sont 6 petits fichiers (3 de 64 octets, 3 de 8 MiB ; propriétaire 1234:5678, mode 640, mtime et atime au 2020-01-02) et 1 fichier de 5 905 580 032 octets.

| Étape | Résultat | Durée |
|---|---|---|
| 1. Déploiement | Réussi | |
| 2. dry run (`dryRun=true`) | Réussi. Les 7 fichiers sont `VERIFIED` (SHA-256 concordant : 6, CRC64NVME concordant : 1), et la seconde copie aussi est `VERIFIED`. 0 octet supprimé, et les 7 fichiers sont restés sur NFS | 244 secondes (dont environ 70 secondes d'attente de l'approbation) |
| 3. Modification pendant l'attente d'approbation | Un fichier a été écrasé de 4 KiB par NFS sans changer de taille (mtime mis à jour). Après l'approbation, il est passé à `CHANGED` (ETag ou taille discordants) et n'a pas été supprimé | |
| 4. Exécution réelle (`dryRun=false`) et approbation | 6 fichiers `DELETED`, 1 fichier `CHANGED`. `bytesDeleted` : 5 922 357 440. Sur NFS, 6 fichiers ont disparu et seul le fichier modifié est resté | 310 secondes (172 secondes jusqu'à la demande d'approbation, environ 6 secondes de l'approbation à la fin) |
| 5. Restauration (`tier=Expedited`, `days=1`) | 6 fichiers `RESTORED` (dont 5,5 GiB). Le SHA-256 des 6 fichiers correspond à la valeur enregistrée par NFS avant l'étape 1. Le fichier `CHANGED` est hors du périmètre | 287 secondes (environ 2,5 minutes pour les 5 petits fichiers, 2 minutes 38 secondes pour la copie Fargate de 5,5 GiB) |
| 6. Refus de l'approbation (`send-task-failure`) | L'exécution se termine par `REJECTED_OR_TIMED_OUT`, et les 3 fichiers restent `VERIFIED`. `deletedBy` est vide, et les 3 fichiers sont restés sur NFS | 16 secondes |
| Supplément : hachage de 5,3 Go (environ 4,94 GiB) par Lambda | `VERIFIED` (SHA-256 concordant avec la valeur NFS), la seconde copie aussi `VERIFIED` | Fonction `record` : 69,8 secondes (mémoire réglée à 2048 Mo, 152 Mo utilisés) |
| Supplément : demande de récupération en double | La deuxième donne HTTP 409 `RestoreAlreadyInProgress`. L'intégration SDK de Step Functions la renvoie sous la forme `S3.S3Exception` | |

Le retrait a supprimé toutes les ressources, et je l'ai vérifié en relisant.

### Utilisation (une exécution. Ce n'est pas le montant facturé)

| Exécution | Nombre de fichiers | Durée | Transitions d'état (parent + exécutions Map enfants) | Tâches Fargate |
|---|---|---|---|---|
| dry run | 7 | 244 secondes | 12 + 107 = 119 | 2 (hachage et copie 96 secondes, seconde copie 35 secondes) |
| Exécution réelle | 7 | 310 secondes | 13 + 114 = 127 | 2 (94 secondes, 35 secondes) |
| Restauration | 6 | 287 secondes | 4 + 103 = 107 | 1 (156 secondes) |
| Refus | 3 | 16 secondes | 10 + 45 = 55 | 0 |

- Total de la durée d'exécution de Lambda (CloudWatch ; inclut les exécutions en échec, n'inclut pas l'exécution de 4,94 GiB) : `select` 13 fois, 5,9 secondes ; `ontap_rest` 11 fois, 13,4 secondes (2 échecs) ; `record` 17 fois, 11,7 secondes ; `ledger` 34 fois, 9,1 secondes ; `approval` 6 fois, 4,3 secondes ; `delete` 7 fois, 5,6 secondes ; `summarize` 5 fois, 5,1 secondes ; `restore` 26 fois, 9,2 secondes
- Fargate : 5 tâches pour un total d'environ 416 secondes (2 vCPU, 8 GiB, arm64). DynamoDB (à la demande) : lecture de 68,5 RCU, écriture de 74 WCU (total de toutes les exécutions). Les secondes de Fargate de la restauration dans ce tableau (156 secondes) et la durée de la copie de 5,5 GiB du tableau des étapes (2 minutes 38 secondes) diffèrent de 2 secondes. Je n'ai pas consigné la façon dont chaque valeur a été prise, et je ne peux donc pas décider laquelle est exacte
- Le nombre de requêtes S3 n'a été mesuré que pour les 2 exécutions de 1 000 fichiers ci-dessous. Je n'ai pas mesuré les autres exécutions (les métriques de requêtes n'étaient pas activées)
Les transitions d'état de l'exécution de bout en bout qui contrôle les exclusions et l'approbation (2026-11-26, petits fichiers, avec seconde copie, `MapConcurrency=2`) sont les suivantes. Ce sont des valeurs d'une mesure chacune, qui varient selon la taille des fichiers et le chemin.

| Exécution | Fichiers concernés | Durée | Transitions d'état (parent + exécutions Map enfants) | Par fichier |
|---|---|---|---|---|
| dry run | 4 | 66 s (dont environ 20 s d'attente de l'approbation) | 12 + 60 = 72 | 18 |
| Réelle (3 supprimés, 1 `CHANGED`) | 4 | 45 s (dont l'attente de l'approbation) | 14 + 64 = 78 | 19,5 |
| Restauration (Expedited, avec vérification, 1 `EXISTS`) | 4 | 192 s | 4 + 52 = 56 | 14 |

1 000 fichiers de 256 KiB, exécution réelle avec approbation (2026-11-29 au 2026-11-30 UTC, `selection=MTIME`, `GLACIER`). Une exécution par réglage.

| `MapConcurrency` | Du début à la demande d'approbation | Durée totale |
|---|---|---|
| 1 | 36 min | 69 min 10 s |
| 10 | 3 min 37 s | 7 min 7 s |

Par exécution, les invocations Lambda ont été de 1 000 pour chacune des fonctions `record`, `ledger` et `delete`. Les événements de données CloudTrail de l'Access Point sont : `GetObject` 2 000, `HeadObject` 3 000 (2 997 dans l'exécution avec `MapConcurrency` 10, car certains fichiers journaux n'étaient pas encore arrivés au moment du comptage), `DeleteObject` 1 000, `CopyObject` 1 000 (comme source de copie) et `ListObjects` 2. Les métriques de requêtes du compartiment d'archivage ont été d'environ 1 012 PUT, de 1 010 à 1 142 HEAD et de 1 007 GET. Le montant facturé figure dans « Estimation des coûts ». La mesure avec `MapConcurrency` 10 porte sur des fichiers de 256 KiB. Les résultats de la lecture de gros fichiers avec un parallélisme élevé figurent dans « Performance Considerations ».

### Comportements confirmés par les exécutions de bout en bout

Ce sont les comportements que la conception du pattern suppose.
- Avec `selection=ATIME`, les lectures de ce pattern lui-même mettent à jour `accessed_time` (l'atime lu par NFS après un dry run était l'heure de l'exécution ; 2026-11-26, une fois). Si vous exécutez une fois avec `dryRun=true`, la lecture du calcul de hachage met l'atime du fichier à l'heure de l'exécution, et une exécution avec `dryRun=false` et la même entrée peut ne pas le sélectionner. Il y a eu 0 élément dans 2 exécutions du 2026-11-26 (l'exécution réelle lancée juste après un dry run avec la même entrée, et l'exécution faite environ 10 secondes après avoir remis atime avec `touch -d`). Lors d'une autre exécution de bout en bout de 7 fichiers, sans enregistrement d'une remise d'atime après le dry run, l'exécution réelle immédiate a sélectionné les 7 fichiers. Je n'en ai pas identifié la cause. Si vous lancez une exécution réelle juste après un dry run avec les mêmes candidats, utilisez `selection=MTIME` (`LastModified` ne change pas à la lecture). La vérification qui lance un dry run `selection=ATIME` environ 10 secondes après `touch -a` a sélectionné 2 fichiers 10 fois sur 10 (les 2 cas à 0 élément ne se sont pas reproduits). La copie d'un dry run lit aussi le fichier : l'atime devient donc l'heure de la lecture. La mesure du 2026-12-08 a reproduit 3 fois sur 3 la condition où la resélection après un dry run donne 0 fichier (voir la description de `selection=ATIME` dans « Flux de traitement »). Parmi les 0 fichier du 2026-11-26 ci-dessus, l'exécution réelle juste après un dry run est dans la même condition, mais la différence avec l'exécution réelle de 7 fichiers dans la même condition, qui en a sélectionné 7, n'est pas expliquée
- Pour l'ETag, voici la documentation officielle et la mesure de cet environnement. La page officielle ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), consultée le 2026-11-26) indique "The ETag reflects changes only to the contents of an object, not its metadata". Dans une mesure de cet environnement, 3 fichiers de même taille et de même mtime mais de contenu différent ont renvoyé le même ETag. Ce pattern considère donc qu'une modification de contenu qui ne change ni la taille ni mtime n'est pas détectée par la vérification de l'ETag et de la taille avant suppression. Une modification pendant l'attente d'approbation qui a laissé la taille identique mais mis à jour mtime a été détectée (étape 3 de l'exécution de bout en bout de 7 fichiers dont un de 5,5 GiB, exécution réelle de l'exécution de bout en bout qui contrôle les exclusions et l'approbation)
- Quand vous supprimez le dernier fichier via l'Access Point, le répertoire parent devenu vide disparaît aussi (vérifié dans l'exécution de bout en bout qui contrôle les exclusions et l'approbation). Le `CopyObject` de la restauration recrée le répertoire parent
- Les fichiers restaurés avaient pour propriétaire 0:1, pour mode 644 et pour date de modification l'heure de la restauration. Quand le `reapply.sh` généré a été exécuté en root sur un hôte qui monte le volume en NFS, les valeurs d'origine uid, gid, mode et mtime (1234:5678, 640, 2020-01-02 03:04:05) sont revenues, et le SHA-256 du contenu n'a pas changé
- La machine d'état de restauration sélectionne aussi les fichiers restés `CHANGED` s'ils ont une copie dans le compartiment d'archivage. Si la même clé existe sur l'Access Point, elle reste `EXISTS` sans écrasement (1 élément vérifié lors de la restauration de l'exécution de bout en bout qui contrôle les exclusions et l'approbation)
- Pour les 5,5 GiB de la restauration, la demande `Expedited` a été acceptée et la fin est arrivée en environ 4 minutes ou moins
- Pour l'exécution non approuvée, avec `ApprovalTimeoutHours=1`, l'attente d'approbation s'est terminée par `States.Timeout` au bout de 1 heure 0 minute 11 secondes, est passée au `summarize` de refus et s'est terminée en `SUCCEEDED`. Les éléments sont restés `VERIFIED`, les fichiers sont restés sur le volume, et `summarize` avait supprimé le paramètre du jeton de tâche
- Pour l'exécution arrêtée pendant l'attente d'approbation, le jeton de tâche est resté. La fonction `watchdog` l'a supprimé 2 heures 14 minutes après son enregistrement (le délai d'expiration de l'approbation de 1 heure plus 1 heure, avec une planification toutes les 15 minutes). Je l'ai vérifié avec l'événement `DeleteParameter` de CloudTrail (par le rôle de la fonction `watchdog`)
- Si vous prenez un snapshot du volume avant la suppression, les fichiers supprimés pouvaient être lus par NFS dans `.snapshot/<name>/<path>`, et via l'Access Point avec la clé `.snapshot/<name>/<path>`. Avec `cp -p` par NFS, le propriétaire, le mode et mtime ont été conservés. Avec `CopyObject` depuis la clé `.snapshot/...` via l'Access Point, le propriétaire est devenu l'utilisateur de l'Access Point (0:1, 644) et mtime l'heure de la copie. Le SHA-256 correspondait dans les deux cas.
- Sans snapshot pris après l'écriture du fichier, la suppression d'un fichier de 1 GiB a rendu la capacité en 10 secondes ou moins. Avec ce snapshot, l'utilisation du snapshot était de 1 253 MiB, au-dessus de la réserve de snapshot de 1 024 MiB, et environ 229 MiB empiétaient sur l'utilisation du volume. Cela correspond aux environ 240 MiB d'utilisation qui sont restés
- Quand l'utilisateur du système de fichiers de l'Access Point est un utilisateur UNIX autre que root (`pcuser`, uid 65534), les fichiers des répertoires qu'il possède ont été supprimés. Dans un répertoire 755 appartenant à root, la copie a réussi mais `DeleteObject` a donné `AccessDenied` : l'élément est resté `DELETING`, l'exécution s'est terminée en `SUCCEEDED`, le résultat de `summarize` était `COMPLETED_WITH_ERRORS` et le fichier est resté
- Sur un Multi-AZ de 2e génération (`MULTI_AZ_2`, 1 paire HA, 384 Mo/s, ONTAP 9.19.1P4D1), l'archivage, l'approbation, la suppression et la restauration `Expedited` de 3 fichiers ont réussi et le résultat était `RESTORE_VERIFIED`. Sur un volume de style NTFS (Access Point avec un utilisateur Windows local d'un serveur CIFS en groupe de travail, non joint à Active Directory), l'archivage, la suppression et la restauration `Expedited` de 3 fichiers ont réussi et le SHA-256 correspondait à celui des fichiers d'origine.
- J'ai copié un fichier de 51 GiB (54 760 833 024 octets) d'un Access Point vers un compartiment à usage général avec `aws s3 cp` (copie multipart de 6 528 parties `UploadPartCopy` de 8 MiB). Cela a pris 3 minutes 9 secondes, 25 Mo seulement ont transité par la carte réseau du client, et le SHA-256 de la copie correspondait. Ce n'est pas une vérification qui passe par le pattern. Sans `allowOversize`, le pattern exclut les fichiers de plus de 50 GiB
- Même sans stratégie sur l'Access Point (`NoSuchAccessPointPolicy`), dans le même compte, l'approbation, la sélection, la copie, `HeadObject` et la suppression ont réussi avec seulement les rôles IAM de la pile (2 fichiers de 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, une fois). La stratégie que produit `tools/render_access_point_policy.py` n'est donc pas indispensable dans un même compte : c'est une restriction supplémentaire qui réduit les autorisations
- Destination SnapMirror (dans le même SVM, politique `MirrorAllSnapshots`, volume DP). Même après que le pattern a supprimé 3 fichiers, ces 3 fichiers sont restés sur la destination jusqu'à la mise à jour suivante. Avec `cp -p` par NFS, le propriétaire, le mode et mtime ont été conservés et le SHA-256 correspondait. Après une mise à jour, les fichiers supprimés n'étaient plus dans le système de fichiers actif de la destination. Ils étaient dans le snapshot SnapMirror précédent et pas dans le nouveau. Les observations s'arrêtent à ces deux points (une fois). L'état après 2 mises à jour ou plus et le comportement avec une politique de conservation n'ont pas été mesurés. Je pense que, pour que les fichiers supprimés restent sur la destination, il faut un mécanisme qui conserve les snapshots contenant ces fichiers (par exemple des snapshots conservés côté source) (non vérifié)
- Sur un SVM joint à Active Directory (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` : "Domain Admins", avec OU intermédiaire, volume de style NTFS, utilisateur de l'Access Point : utilisateur de domaine), l'archivage, l'approbation, la suppression et la restauration `Expedited` de 3 fichiers ont réussi, avec `RESTORE_VERIFIED` et un SHA-256 concordant. Quand toutes les règles entrantes du groupe de sécurité des contrôleurs du répertoire ont été révoquées pour rendre les contrôleurs de domaine injoignables, les opérations ont continué à réussir pendant environ 3 à 5 minutes, puis `ListObjectsV2`, `GetObject` et `PutObject` vers cet Access Point ont échoué avec `InvalidBucketState` ("The request is not valid for the current state of the bucket") au lieu de `AccessDenied`, et `HeadBucket` a renvoyé alternativement un succès et `409 Conflict`. L'Access Point d'un SVM non joint à AD sur le même système de fichiers a continué à fonctionner (témoin). Après avoir rétabli les règles, la situation est revenue à la normale en moins de 5 minutes. Observé 2 fois dans une session (ONTAP 9.19.1P4D1)
- Avec `allowOversize: true`, j'ai fait passer un fichier de 51 GiB (54 760 833 024 octets) dans le pattern (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). La sélection, le calcul du hachage et la copie ont été faits par Fargate, et il s'est écoulé 13 minutes entre le début et la demande d'approbation. Le SHA-256 du registre correspondait à la valeur calculée par NFS, l'objet du compartiment d'archivage avait la même longueur et un CRC64NVME, et il est passé à `DELETED` après l'approbation (une fois). La restauration de ce fichier en `Standard` (`GLACIER`) s'est terminée environ 3 heures 5 minutes après la demande (une fois)

#### Vérification des utilisateurs UNIX LDAP, de l'audit des volumes UNIX, de l'attente de récupération et d'OIDC (2026-12-09 UTC)
Conditions : ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1re génération (1 024 GiB, 128 Mo/s), un volume de style UNIX (l'utilisateur par défaut de l'Access Point est root) et un volume de style NTFS (serveur CIFS en groupe de travail). Le client était Amazon Linux 2023 (t3.large). Le serveur LDAP était OpenLDAP 2.6.10 sur Ubuntu 24.04 (t3.small), en clair et anonyme. Le nombre d'essais de chaque élément figure dans les tableaux de résultats
- On a vérifié la création d'un Access Point avec un utilisateur UNIX LDAP comme `UnixUser`, le propriétaire, le mode, l'arrêt du serveur LDAP et la modification du `uidNumber`
- Sur un volume de style UNIX, des ACE d'audit NFSv4 ont été posés, et les enregistrements de l'audit ONTAP des opérations S3 et NFS ont été lus
- Une ingestion qui attend la récupération `Standard` de S3 Glacier Flexible Retrieval a été vérifiée avec 5 fichiers chacune, dans des piles avec `ApprovalValidityHours` à 1 et à 24
- 1 000 objets ont été ingérés dans un volume de style NTFS
- Avec une identité OIDC via Amazon Cognito, on a vérifié la prise du rôle, la stratégie de l'Access Point, CloudTrail et les enregistrements côté fichier. S3 Access Grants a été essayé
- Les résultats figurent sous « [Résultats de la vérification de LDAP, d'OIDC, de l'audit UNIX et de l'attente de récupération](#résultats-de-la-vérification-de-ldap-doidc-de-laudit-unix-et-de-lattente-de-récupération) »

#### Vérifications complémentaires (2026-12-09 au 2026-12-10 UTC)

Conditions : ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1re génération (1 024 GiB, 128 Mo/s). Le nombre d'essais de chaque élément figure dans « [Résultats des vérifications complémentaires](#résultats-des-vérifications-complémentaires) » et dans chaque sous-section. J'ai créé le SVM joint à AD sur un autre système de fichiers de même configuration.

- J'ai vérifié l'ingestion avec attente de la récupération de S3 Glacier Deep Archive en `Standard` et `Bulk` et de S3 Glacier Flexible Retrieval en `Standard` (en série, `MapConcurrency=1`), avec 5 fichiers chacune
- J'ai vérifié l'ingestion depuis un compartiment source SSE-KMS en modifiant les permissions des rôles
- J'ai vérifié la modification d'un `uidNumber` de LDAP et le cache `unix-user` d'ONTAP, LDAPS et STARTTLS, le filtrage par groupe OIDC, l'expiration du jeton et SAML 2.0
- Sur un SVM joint à AD, j'ai vérifié le propriétaire et l'ACL des fichiers ingérés, l'utilisation d'un nom AD pour un Access Point UNIX, NFS Kerberos et 1 000 fichiers sous un parent dont l'héritage est désactivé
- J'ai de nouveau mesuré les 10 cas d'ingestion, 3 essais chacun (sans approbation, approbation, refus, approbation par le même principal, expiration, `Expedited`, clé existante, métadonnées POSIX, plus de 50 GiB, Fargate)

### Ce qui n'a pas été vérifié

- La nouvelle tentative après réception d'un HTTP 503 `SlowDown` de S3 (non survenu sur un environnement réel). Le modèle de service S3 n'a pas de type d'erreur `SlowDown`, et les deux erreurs absentes du modèle observé sur un environnement réel (409 de demande de récupération en double et 412 de condition préalable non satisfaite) ont toutes deux été renvoyées sous la forme `S3.S3Exception`. C'est pourquoi les tâches de l'intégration SDK S3 réessaient `S3.S3Exception` en plus de `S3.SlowDownException` (le 412 est lui aussi retenté jusqu'à 3 fois avant que le fichier passe à `CHANGED`). Catégorie de raison : techniquement difficile (le cas ne se provoque pas volontairement)
- La limitation de débit de `kms:Verify`. Catégorie de raison : techniquement difficile (il faudrait un taux de requêtes dépassant le quota KMS)
- L'usage de SMB par ce pattern lui-même. Catégorie de raison : hors périmètre (ce pattern n'utilise pas SMB). La vérification par SMB depuis Windows de l'ACL des fichiers ingérés a été faite le 2026-12-09 (« Résultats de la vérification des droits d'accès et de l'audit »)
- Les chemins d'approbation autres que SNS et Parameter Store. Catégorie de raison : hors périmètre (le pattern ne les implémente pas)
- Une configuration qui utilise des groupes locaux du groupe de travail dans l'ACL, les journaux d'audit au format EVTX, la pose de la SACL par la CLI ONTAP (`vserver security file-directory ntfs sacl`). Catégorie de raison : hors périmètre (les vérifications NTFS du 2026-12-09 couvrent les utilisateurs locaux, le format XML, l'API REST et SMB)
- L'audit ONTAP avec l'Access Point d'un utilisateur LDAP. Catégorie de raison : temps (l'audit de style UNIX a été mesuré avec des Access Points pour root et pour un utilisateur UNIX local)
- Le comportement d'un volume NTFS quand `reapply.sh` est exécuté sur NFS. Catégorie de raison : hors périmètre (la voie d'écriture est root NFS, et son effet sur le propriétaire NTFS est une autre question)
- La vérification NTFS d'une ingestion avec `RequireSeparateApprover=true`, avec un fichier de plus de 5 GiB et la voie Fargate, et avec des objets de 1 MiB ou plus. Catégorie de raison : temps (la création des rôles de lanceur et d'approbateur a été omise ; l'objet de la vérification en joint à AD faisait 21 octets)
- Autres éléments SAML et OIDC : le renouvellement du certificat dans les métadonnées du fournisseur d'identité, le chiffrement SAML, une session déjà prise après l'invalidation du jeton dans OIDC (`GlobalSignOut`) et une conception qui sépare l'`aud` d'IAM OIDC. Catégorie de raison : hors périmètre. Lequel de `NotOnOrAfter` de `SubjectConfirmationData` de SAML (1 minute) et de `Conditions` (5 minutes) est effectif. Catégorie de raison : temps
- TLS pour LDAP : l'expiration du certificat (catégorie de raison : techniquement difficile ; `x509 -req` d'OpenSSL 3.0 ne peut pas créer un certificat dont la date d'expiration est passée), plusieurs serveurs LDAP et la spécification de la procédure LDAPS (catégorie de raison : temps)
- Ingestion sur un SVM joint à AD : les objets de 1 MiB ou plus, et le retrait ultérieur d'`Everyone` d'un parent dont l'héritage est désactivé (catégorie de raison : hors périmètre). L'attente de l'expiration d'un ticket Kerberos, l'événement d'audit Kerberos NFSv4 (il n'est pas apparu, mais je n'ai pas vérifié si les types d'événements d'audit étaient restreints) et la séparation de la cause de l'échec du montage `sec=sys` (catégorie de raison : temps)
- Ingestion avec attente de récupération : le nombre de minutes de récupération de chaque fichier, l'heure d'achèvement de `Bulk` à la minute près (catégorie de raison : temps ; l'enregistrement du sondage a des trous), la copie après une récupération `Bulk` de S3 Glacier Flexible Retrieval (catégorie de raison : temps), les permissions du rôle de tâche de Fargate pour une source SSE-KMS, et la limite de plusieurs tâches Fargate en parallèle au-delà de 5 GiB (catégorie de raison : hors périmètre)

### Résultats de la vérification de l'ingestion

L'environnement est le 2026-12-07 (UTC), ap-northeast-1, `SINGLE_AZ_1` de 1re génération (128 Mo/s), ONTAP 9.19.1P4D1, un volume de style UNIX créé pour cette vérification (utilisateur de l'Access Point : root UNIX), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1` et `MapConcurrency=1`. Fargate est en arm64 avec 2 vCPU et 8 GiB. Chaque cas n'a été exécuté qu'une fois. Les durées sont celles de l'historique d'exécution de Step Functions.

| Cas | Résultat | Durée |
|---|---|---|
| `requireApproval: false`, 64 octets et 1 MiB de S3 Standard | Les 2 éléments sont `INGEST_VERIFIED`. La valeur attendue est le CRC64NVME de la source. Le SHA-256 lu par NFS correspond à celui du fichier source | Exécution entière 9,3 secondes (1,9 seconde et 2,4 secondes par fichier) |
| Les 2 mêmes éléments en omettant `requireApproval` (par défaut `true`) | Pendant l'attente d'approbation, la destination sur l'Access Point contient 0 élément et le registre est `INGEST_LISTED`. Approuvé 27 secondes après le lancement, les 2 éléments sont `INGEST_VERIFIED` | Exécution entière 38,1 secondes (enregistrement de l'approbation 2,2 secondes, copie et vérification 7,4 secondes) |
| Refus de l'approbation (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. L'Access Point contient 0 élément et le registre reste `INGEST_LISTED` | 0,7 seconde du refus à la fin |
| Approbation par le même principal que celui déclaré comme ayant lancé l'exécution | `APPROVAL_REFUSED`. L'Access Point contient 0 élément et le registre reste `INGEST_LISTED` | 1,7 seconde de l'approbation à la fin |
| Expiration de l'approbation (`ApprovalTimeoutHours=1`) | L'attente d'approbation s'est terminée par `States.Timeout` 1 heure 0 minute 0 seconde après la demande, avec `REJECTED_OR_TIMED_OUT`. L'Access Point contient 0 élément et le registre reste `INGEST_LISTED`. Le paramètre du jeton de tâche avait disparu | 1,6 seconde de l'expiration à la fin (exécution entière 3 602,5 secondes) |
| 256 KiB de S3 Glacier Flexible Retrieval, `tier: Expedited` | `Expedited` a été accepté et il n'a pas fallu passer à `Standard`. La demande de récupération a été faite 0,8 seconde après le début de l'exécution. Avec un intervalle de 1 minute, la 1re vérification (61 secondes après) n'était pas terminée et la 2e (122 secondes après) l'était : `INGEST_VERIFIED` | Exécution entière 128,2 secondes |
| L'Access Point a déjà la même clé (64 octets sur l'Access Point, 128 octets à la source) | `EXISTS`. Le fichier de l'Access Point est resté à 64 octets. Le résultat est `COMPLETED` | Exécution entière 5,0 secondes |
| Avec métadonnées POSIX (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` et `reapply.sh`. Juste après la copie, vu par NFS : 0:1, mode 644. Après l'exécution de `reapply.sh` en root : 1234:5678, mode 640, date de modification 2020-01-02 03:04:05 UTC. Le SHA-256 n'a pas changé | Exécution entière 5,9 secondes |
| 10 MiB placés avec un SHA-256 en plusieurs parties (inutilisable comme valeur globale) | Avant la copie, la fonction `ingest` a lu la source et calculé le SHA-256 et le CRC64NVME (0,6 seconde). `INGEST_VERIFIED`. Le SHA-256 NFS correspond à la source | Exécution entière 6,3 secondes |
| 54 525 952 000 octets (environ 50,8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. L'Access Point contient 0 élément. `s3Uri` figure dans le résultat, et `outcome` est `COMPLETED_WITH_ERRORS` | Exécution entière 5,1 secondes |
| 5 452 595 200 octets (environ 5,08 GiB, S3 Standard, Fargate) | La copie et la relecture se font par Fargate. `INGEST_VERIFIED`. Le SHA-256 NFS correspond à la source. Propriétaire 0:1, mode 644 | Exécution entière 257,8 secondes (tâche de copie 150 secondes, tâche de relecture 102 secondes) |

Dans cette vérification, un nouvel objet placé dans S3 par `PutObject` avait un CRC64NVME même sans somme de contrôle indiquée (`ChecksumType` de `HeadObject` : `FULL_OBJECT`). Le chemin qui lit la source avant la copie pour calculer la somme de contrôle n'a donc été utilisé que pour un seul cas, le SHA-256 en plusieurs parties.

### Résultats de la vérification des signatures d'approbation

Environnement : ap-northeast-1, 2026-11-29 (le 11-30 en heure du Japon), une pile avec `ApprovalSigning=true`, 2 ou 3 fichiers de 256 KiB par exécution, classe de stockage d'archivage S3 Glacier Flexible Retrieval, FSx for ONTAP S3 Access Points sur un volume NFS. Dans les cas où j'ai vérifié le refus, j'ai appelé directement la fonction `delete` alors que l'exécution approuvée était encore en cours.

| Ce qui a été vérifié | Résultat |
|---|---|
| Exécution normale | L'enregistrement signé a été écrit. `aws kms verify --message-type DIGEST` sur son `payloadSha256` a renvoyé `SignatureValid: true`, et avec un condensat entièrement à 0, `KMSInvalidSignatureException` |
| `approvedBy` du registre réécrit après l'approbation | `NOT_APPROVED` (`approval signature invalid`). Le fichier est resté sur le volume |
| Taille d'un élément augmentée de 1 dans l'enregistrement signé | Refus, de même. Le fichier est resté |
| Enregistrement signé supprimé | Refus, de même. Après avoir remis l'enregistrement, le même fichier a été supprimé |
| Outil d'audit (`--key-id` et `--offline-public-key`) | `OK` sur une chaîne de 6 enregistrements. Après réécriture de l'enregistrement du milieu, il a affiché `BREAK` (`payloadSha256 does not match the payload`) et s'est terminé avec le code 1. Les enregistrements avant et après sont `OK` |
| CloudTrail | Les 6 événements `SendTaskSuccess` étaient tous du fait de l'approbateur et correspondaient à `approvedBy`. Les 6 événements `kms:Sign` du rôle de la fonction `approval` correspondaient aux 6 enregistrements signés. Les 8 événements de données `DeleteObject` du rôle de la fonction `delete` correspondaient aux 8 éléments `DELETED`, et il n'y avait aucun événement pour les fichiers refusés. `validate-logs` a indiqué que les fichiers de condensat et les fichiers journaux du journal de suivi des événements de données étaient valides |
| Enregistrement signé d'une exécution remplacé par la copie d'un enregistrement valide d'une autre exécution | L'outil d'audit a signalé `BREAK` (`prevSignature` n'est pas la signature de l'enregistrement précédent ; la tête de la chaîne diffère) avec le code 1. En remettant l'enregistrement de signature à l'objet de la version précédente, il est revenu à `OK`. On ne peut revenir à la version précédente que si le versionnement du compartiment d'archivage est activé ; avec la valeur par défaut (`EnableArchiveVersioning=false`), ce n'est pas possible. Le réglage du versionnement lors de cette vérification n'a pas été consigné |
| Élément en tête de la chaîne du registre supprimé | L'outil d'audit a signalé `BREAK` (l'élément en tête de la chaîne est absent) avec le code 1 |
| Approbation suivante après cette suppression | Acceptée, et le fichier a été supprimé (la fonction `delete` ne vérifie pas la continuité de la chaîne). Le `prevSignature` de cet enregistrement est vide, et l'outil d'audit a signalé `BREAK` pour cet enregistrement |

J'ai lu les événements `kms:Sign` et `SendTaskSuccess` dans l'historique des événements de CloudTrail, parce que le journal de suivi qui enregistre les événements de gestion de ce compte avait la validation de l'intégrité des fichiers journaux désactivée. L'étape 1 du rapprochement exige l'activation de cette validation.

Ce qui n'a été vérifié que par des tests unitaires (moto) : réécriture de `approvedAt`, de la taille, de l'ETag et des sommes de contrôle du registre, signature faite avec une autre clé, échec et injoignabilité de `kms:Verify`, `ApprovalSigning=false`, approbations simultanées, suppression de l'enregistrement du milieu ou du dernier. Ce qui n'a pas été vérifié : la limitation de débit de `kms:Verify`, les exécutions de 4 fichiers ou plus. Les 3 lignes « Enregistrement signé d'une exécution remplacé par la copie d'un enregistrement valide d'une autre exécution », « Élément en tête de la chaîne du registre supprimé » et « Approbation suivante après cette suppression » ont été vérifiées dans le même environnement du 2026-11-29 au 2026-11-30 (UTC).

### Résultats de la vérification de la version modifiée

L'environnement est celui de « Vérification de la version modifiée sur un environnement réel (2026-12-08 UTC) ». Chaque cas a été exécuté une fois (quand un nombre d'exécutions ou de fichiers est indiqué, c'est celui-là). Seule l'ingestion de 1 000 éléments a été mesurée avec `MapConcurrency` à 1 puis à 4, une fois chacun.

| Élément vérifié | Résultat |
|---|---|
| Parcours de l'approbation à la suppression (3 fichiers, `dryRun=false`, la personne qui lance et l'approbateur dans des sessions de rôles distincts) | `COMPLETED`. Les 3 éléments du registre sont `DELETED`, avec `deletedBy` égal à la session de l'approbateur. Les fichiers du volume ont disparu. `tools/verify_approval_chain.py` a donné `OK` (1 enregistrement), conforme à la tête de la chaîne |
| Après l'approbation et avant la suppression, écrasement de la copie du compartiment d'archivage par un autre contenu | `NOT_VERIFIED`. Avec un `put-object` sans somme de contrôle : `ChecksumSHA256 absent on the archived object` ; avec un `put-object` portant le SHA-256 d'un autre contenu : `ChecksumSHA256 differs`. Les fichiers sont restés sur le volume, `outcome` vaut `COMPLETED_WITH_ERRORS` et ils figurent dans `notDeleted`. Le `status` du registre est resté `APPROVED` |
| Avant l'approbation, réécriture de `selectionRule.olderThanDays` du manifeste | L'approbation a enregistré `{approved: false, reason: MANIFEST_CHANGED}` et `outcome` vaut `APPROVAL_REFUSED`. Le registre est resté `VERIFIED`, aucun enregistrement de signature n'a été écrit et les fichiers sont restés |
| `resume` avec signature (15 fichiers, arrêt après la suppression de 2 fichiers) | Un nouvel enregistrement d'approbation a été écrit et les 15 éléments sont passés à `DELETED`. Un `BREAK` sur l'enregistrement de la première itération (écrasement du manifeste). Le flux est décrit dans « Reprise après une suppression interrompue » |
| Restauration quand l'Access Point contient déjà la même clé (`Expedited`, intervalle d'attente de la restauration de 60 secondes, un autre contenu écrit sur l'Access Point avant la fin de la récupération S3 Glacier) | L'élément est `EXISTS`, le fichier du volume garde le contenu écrit, le registre reste `DELETED` et `outcome` vaut `COMPLETED`. La raison ne figurait pas dans le registre, seulement dans la sortie de l'exécution |
| Restauration quand la copie du compartiment d'archivage a été supprimée | L'élément est `FAILED` (`S3.NoSuchKeyException`), `outcome` vaut `COMPLETED_WITH_ERRORS`, et le registre reste `DELETED` avec `restoreOutcome=FAILED` et `restoreError` (chaîne JSON de l'erreur du kit AWS SDK). Rien n'est écrit sur le volume |
| Démarrage d'une restauration avec `RestorePollMinutes=1` et `RestoreMaxWaitHours=72` | CloudFormation a accepté la mise à jour et la restauration a échoué en 1 seconde avec `InvalidConfiguration` (60480 événements) |
| Ingestion : réécriture de `size` dans le registre après l'approbation (avec signature, pendant l'attente d'une récupération `Expedited` de S3 Glacier Flexible Retrieval) | L'élément est `NOT_APPROVED` et n'est pas copié. `outcome` vaut `COMPLETED_WITH_ERRORS` et l'élément figure dans `notCopied` du résultat. Le registre reste `INGEST_APPROVED`, sans raison. L'outil d'audit n'a pas signalé cette réécriture (cette version de l'outil ne comparait pas les valeurs du registre) |
| Ingestion avec `ApprovalSigning=false` (3 fichiers) | Les 3 éléments sont `INGEST_VERIFIED`. Il n'y a pas d'enregistrement de signature, et le registre n'a pas `approvalSigKey` ni `approvalPayloadSha256` |
| Ingestion : heure d'approbation réécrite dans le registre à 2026-12-07T10:00Z (`ApprovalValidityHours=24`. Reproduction par réécriture, non par une attente réelle) | Le registre a `notCopiedReason=APPROVAL_EXPIRED` (`status` vaut `INGEST_APPROVED`). La clé figure dans `approvalExpired` et `notCopied` du résultat, et `outcome` vaut `COMPLETED_WITH_ERRORS`. Je n'ai pas vérifié avec une attente réelle dépassant la durée de validité de l'approbation |
| Ingestion de 1 000 éléments (objets de 1 KiB, S3 Standard, `maxFiles` 1 000) | 37 minutes 46 secondes avec `MapConcurrency=1` et 10 minutes 7 secondes avec 4 (3,7 fois). Dans les deux cas, 1 000 éléments `INGEST_VERIFIED`. L'attente d'approbation de 13 secondes est comprise. Une exécution enfant pour un fichier : 11 transitions d'état et 3 appels Lambda. Le montant n'a pas été estimé (le tarif unitaire n'a pas pu être obtenu) |
| `INGEST_MISMATCH` à l'ingestion (3 objets de 128 MiB. Un traitement exécuté en parallèle les réécrit avec 21 octets dès que la clé apparaît sur l'Access Point) | Les 3 éléments sont `INGEST_MISMATCH`, `outcome` vaut `COMPLETED_WITH_ERRORS` et `mismatches` en contient 3. Les fichiers de 21 octets qui ont écrasé les objets restent sur l'Access Point. L'écrasement a eu lieu 58 à 169 ms après l'apparition de la clé. Non essayé avec de petits objets |
| Ingestion avec la récupération `Standard` de S3 Glacier Flexible Retrieval (`GLACIER`) (4 objets de 256 KiB demandés en même temps avec `MapConcurrency=4`. Le 5e a attendu une place libre) | Entre la demande et la fin de la récupération : 3 h 2 min 23 s, 3 h 4 min 23 s, 3 h 12 min 26 s et 3 h 13 min 27 s (vérification toutes les 60 secondes, 2026-12-08, une fois). AWS indique 3 à 5 heures. Les 4 demandes sont parties en 0,2 seconde mais ne se sont pas terminées en même temps. Dans une autre exécution où un objet a été vérifié toutes les 30 minutes avec `MapConcurrency=1`, la récupération s'est terminée entre 3 h 0 min et 3 h 30 min. Le 5e fichier a commencé après la fin du 1er (3 h 2 min plus tard). Non mesurés : l'effet de la taille des objets (tous de 256 KiB), l'effet de l'heure, une 2e exécution |
| Pour l'ingestion, la copie après la fin de la récupération `Standard` et l'attente de 5 fichiers avec `MapConcurrency=1` | Non observé lors de cette exécution. Lors de 2 exécutions (10 fichiers au total), `ApprovalSigning` ayant été commuté, tous les fichiers ont été refusés en `NOT_APPROVED` avec le motif `APPROVAL_SIGNATURE_INVALID` par la vérification de signature (de l'approbation au dernier refus, 3 h 14 min et 3 h 30 min, à l'intérieur de la durée de validité de 24 heures. Ce n'est pas une expiration). Lors de l'exécution avec `MapConcurrency=1`, les fichiers 2 à 5 ont été refusés 3 h 30 min après l'approbation, avant que la récupération soit demandée. La copie après la fin de la récupération a été observée le 2026-12-09 dans un autre environnement (« Résultats de la vérification de LDAP, d'OIDC, de l'audit UNIX et de l'attente de récupération »). La suite de 5 fichiers avec `MapConcurrency=1` a été mesurée séparément le 2026-12-10 (« Résultats des vérifications complémentaires ») |
| Changement de `ApprovalSigning` de `true` à `false` puis à `true` (2 minutes, 2026-12-08) | À la mise à jour `false`, l'alias a disparu et la clé est restée ; à la mise à jour `true`, une nouvelle clé a été créée. Les 10 fichiers de 2 ingestions approuvées avant le changement ont été refusés avec `APPROVAL_SIGNATURE_INVALID` (`kms:Verify failed: KMSInvalidSignatureException`). Le registre reste `INGEST_APPROVED`, sans raison |
| Outil d'audit sur l'ensemble (15 enregistrements) | Avec des approbations parallèles, deux approbations à 9 ms d'écart ont été rangées dans l'ordre de l'heure, ce qui a donné 3 `BREAK` (`prevSignature is not the signature of the record before it`) alors que la chaîne était correcte. La tête de la chaîne concordait avec le dernier enregistrement. Un `BREAK` de la première itération (écrasement du manifeste par `resume`) à part. Les autres enregistrements, dont celui de 1 000 fichiers, sont `OK` |
| Mise à jour d'atime (3 fichiers à chaque fois, atime ramené 10 jours en arrière, puis `olderThanDays=5`) | Décrite dans « Flux de traitement » (`selection=ATIME`). L'atime est passé à l'heure actuelle 3 fois sur 3 avec la lecture du dry run, et 3 fois sur 3 avec la lecture NFS et `touch -a`. Le retard va de plus de 7 secondes à au plus 28 secondes (3 fois). Les 2 résultats à 0 fichier juste après avoir ramené l'atime en arrière ne sont pas expliqués |
| ETag et heure de modification après `chown` et `chmod` (3 fichiers de 100 000 octets) | Pour les 3, l'ETag et `LastModified` n'ont pas changé. 3 fichiers de même contenu ont eu 3 ETag différents |
| Dans un compartiment avec versionnement activé, remplacement de la même clé par `CopyObject` vers `GLACIER` | La classe de stockage de l'ancienne version est restée `STANDARD`, et la nouvelle version est `GLACIER` |
| Compartiment d'archivage d'une pile avec `EnableArchiveVersioning=false` | `get-bucket-versioning` renvoie `Suspended`. `DeleteObject` a posé un marqueur de suppression `null` |

Les défauts trouvés lors de cette vérification et leur état après correction sont les suivants. Le code corrigé n'est vérifié que par des tests unitaires (moto) et n'a pas été déployé sur un environnement réel.

| Défaut trouvé | État après correction |
|---|---|
| `resume` écrasait `manifests/<runId>.json` et l'outil d'audit donnait un `BREAK` sur la première itération | Manifeste par itération (`manifests/<runId>/resume-<n>.json`). Tests unitaires seulement |
| Avec des approbations parallèles (quelques millisecondes d'écart), l'outil d'audit donnait un `BREAK` sur des enregistrements corrects de la chaîne | Version qui suit l'ordre de la chaîne. Tests unitaires seulement |
| L'outil d'audit ne signalait pas la réécriture de `size` dans le registre après l'approbation | Version qui compare les valeurs du registre. Tests unitaires seulement |
| La restauration n'écrivait pas de fichier de résultat | Version qui l'écrit. Tests unitaires seulement |
| La raison de `EXISTS` à la restauration ne figurait pas dans le registre | Version qui l'écrit dans le registre. Tests unitaires seulement |
| CloudFormation acceptait la combinaison de `RestorePollMinutes` et `RestoreMaxWaitHours` | `Rules` ajoutées au modèle. Vérifié avec `cfn-lint` et la transformation SAM ; l'évaluation par CloudFormation n'est pas vérifiée |
| Le changement de `ApprovalSigning` a créé une nouvelle clé de signature et toutes les approbations antérieures au changement ont été refusées. Avec `MapConcurrency=1`, le refus n'a été trouvé qu'au tour de chaque fichier | Non corrigé. Les conditions du changement sont écrites dans la ligne `ApprovalSigning` de ce README, dans la conservation de la clé de signature et dans les paramètres à ne pas modifier après le déploiement |
| Échec de signature de l'ingestion, `Suspended` avec `EnableArchiveVersioning=false`, mise à jour d'atime du dry run | Code non modifié. Le comportement réel est décrit dans ce README |

### Résultats de la vérification des droits d'accès et de l'audit

L'environnement est celui de « Vérification des droits d'accès et de l'audit des fichiers ingérés (2026-12-09 UTC) ». Les nombres du tableau sont : réussites ou résultats conformes / essais.

| Ce qui a été vérifié | Groupe de travail (utilisateur local) | Joint à AD (utilisateur de domaine) |
|---|---|---|
| Propriétaire et ACL (sous un parent qui n'a que l'héritage d'Everyone) | `CopyObject` 3/3 et `PutObject` (comparaison) 3/3 : propriétaire = utilisateur de l'Access Point, ACL = une ligne héritée Everyone, contrôle total. Le propriétaire des répertoires créés implicitement est identique | `CopyObject` 4/4 et `PutObject` (comparaison) 4/4, résultat identique. Groupe `Domain Users`. L'affichage du propriétaire par l'API REST ONTAP concorde |
| ACL de parent contenant l'utilisateur de l'Access Point (héritage arrêté, ACE explicites) | `CopyObject` 6/6 vers chacun de 2 parents de conditions différentes. Les ACE du parent ont été héritées par les fichiers (`ID`) et les répertoires (`OICIID`) | Vers un parent contenant GrpA : `CopyObject` 8/8 (répertoire existant 4, répertoire créé implicitement 4, dont 2 niveaux) et `PutObject` 6/6. Les 3 lignes du parent ont été héritées ; `apply_to` de l'API REST ONTAP concorde avec l'affichage Windows |
| ACL de parent sans l'utilisateur de l'Access Point | `CopyObject` 6/6 en `AccessDenied`. Ni fichier ni répertoire implicite n'est créé | `CopyObject` 3/3, `PutObject` 4/4 (dont 1 vers un répertoire implicite) et 1/1 listage en `AccessDenied` |
| Autorisations et refus par SMB | Utilisateur autorisé : lecture 9/9, ajout 9/9. Utilisateur non autorisé : lecture 9/9, ajout 9/9 et listage du parent 3/3 refusés. Les 6 fichiers hérités d'Everyone seul (comparaison) : 6/6 pour les deux utilisateurs. Fichiers ingérés par la machine d'état : autorisé 7/7 réussi, non autorisé 7/7 refusé | Utilisateur autorisé : lecture, listage, création et ajout 3/3. Utilisateur non autorisé : 3/3 refusés (listage : 2 refus et 1 « erreur réseau inattendue »). L'administrateur, qui n'est dans aucun des deux groupes, est refusé 3/3 (propriétaire, seule la lecture de l'ACL du parent réussit 3/3). Comparaison avec Everyone : 3/3 pour les 3 utilisateurs |
| Audit ONTAP (voie S3) | Sous un parent portant une SACL : `CopyObject` 3 fois et `PutObject` 3 fois donnent 4656 (Create Object), `GetObject` 3 fois donne 4663 (Read Object). `Source=HTTP`, SID seul, `SubjectUserName` à `Not Present`. Pas de 4663 pour les données écrites. Sous un parent sans SACL : 0 | `CopyObject` 3 fois et `PutObject` 3 fois donnent 4656, `GetObject` 1 fois donne 4663. `Source=HTTP`, SID seul, `Not Present`. Mêmes champs et même forme de `HandleID` pour `CopyObject` et `PutObject`. La lecture de la source de la copie n'apparaît pas. Sous un parent sans SACL : 0 |
| Audit ONTAP (voie SMB) | L'utilisateur autorisé a lu 6 fichiers ; 4656 (Open Object) et 4663 consignés avec `Source=CIFS`, nom d'utilisateur résolu | Lecture par l'utilisateur autorisé 3 fois, par l'utilisateur non autorisé 3 fois et une écriture consignées avec `Source=CIFS`, nom d'utilisateur et de domaine résolus. Ouverture de session : 4624, Kerberos |
| Événements de données CloudTrail | `CopyObject` 36/36 consignés (30 réussis, 6 en `AccessDenied`). `userIdentity`, clé de destination et `x-amz-copy-source` lisibles. Chaque `CopyObject` s'accompagne d'un enregistrement `GetObject` `AWS Internal`. Dépôt du journal 9 à 301 secondes après l'événement (médiane 221 secondes) | `CopyObject` 122/122 consignés (94 réussis, 3 en `AccessDenied`, 25 en `InvalidBucketState`). Mêmes champs lisibles, 122 `GetObject` `AWS Internal` associés. L'utilisateur côté système de fichiers n'apparaît dans aucun événement. Dépôt 10 à 457 secondes (médiane 154 secondes). Dans `resources`, la clé source apparaît sous la forme d'un objet sous l'Access Point (la source est un autre compartiment ; cet ARN n'existe pas) |
| Objet avec métadonnées POSIX | `CopyObject` en COPY 3/3 et en REPLACE 3/3 sans erreur. Propriétaire = utilisateur de l'Access Point, ACL = une ligne héritée Everyone, heure de modification = moment de la copie. `HeadObject` renvoie les valeurs transmises. Avec un Access Point UNIX en comparaison (3/3), propriétaire et autres attributs ne sont pas non plus répercutés | `CopyObject` en COPY 3/3, `PutObject` 3/3 et REPLACE 1/1 : même résultat. La comparaison sans métadonnées (3/3) donne le même propriétaire et la même ACL. Il n'y a pas de flux de données alternatif pour les métadonnées |
| Exécution de la machine d'état d'ingestion (1 fois) | 5 fichiers en `INGEST_VERIFIED`, `bytesCopied` 60, 26 secondes (opération d'approbation comprise ; `RequireSeparateApprover=false`). Propriétaire = utilisateur de l'Access Point, ACL = héritée du parent posé. `reapply.sh` a été généré et n'a pas été exécuté | Non mesuré |
| Injoignabilité des contrôleurs de domaine (1 fois) | Sans objet | Après la suppression de toutes les règles entrantes, `CopyObject` et `PutObject` en `InvalidBucketState` à partir de 65 secondes. Après le rétablissement des règles, dernier échec de `CopyObject` et `PutObject` après 1 076 secondes, de `ListObjectsV2` après 1 350 secondes. Sur 84 appels après le rétablissement, 21 `CopyObject`, 23 `PutObject` et 21 `ListObjectsV2` ont échoué. `HeadBucket` et `ListObjectsV2` ont parfois réussi pendant que `CopyObject` et `PutObject` échouaient |

**Une erreur de mesure s'est produite.** Dans la première vérification en groupe de travail, la lecture de l'utilisateur non autorisé a réussi 6/6. Je pense que la connexion vers l'adresse IP du même serveur, déjà ouverte vers un autre partage (celui du journal d'audit) avec un autre utilisateur, avait été reprise (ou que la connexion avait échoué). Le résultat des connexions était jeté, donc je n'ai pas lu l'erreur. Après suppression de toutes les connexions et nouvelle mesure, 7/7 ont été refusés. Ensuite, la réussite des connexions a été affichée.

Trois points de cette vérification ont différé de l'attente. Dans un SVM joint à AD, je m'attendais à ce que `SubjectUserName` de l'audit ONTAP soit aussi résolu par la voie S3, mais il est resté à `Not Present` (le SID peut être traduit en `<domaine>\<utilisateur>` sous Windows). L'utilisateur administrateur du répertoire, qui n'est pas membre de Domain Admins, n'a pas pu lister le contenu du parent quand il n'avait pas été placé dans l'ACL du parent. Pour l'audit ONTAP, tant que la configuration n'était pas supprimée avant la suppression du volume pour lequel l'audit était activé, la suppression du volume et celle du SVM se sont arrêtées.

### Résultats de la vérification de LDAP, d'OIDC, de l'audit UNIX et de l'attente de récupération

L'environnement est celui de « Vérification des utilisateurs UNIX LDAP, de l'audit des volumes UNIX, de l'attente de récupération et d'OIDC (2026-12-09 UTC) ». Le nombre dans les tableaux est le nombre d'essais au résultat attendu / le nombre d'essais. Les heures sont en UTC.

Résultat de la création d'un Access Point avec un utilisateur UNIX LDAP. L'API de création a renvoyé chaque fois `CREATING`.

| Contenu vérifié | Résultat |
|---|---|
| `ldapuser1`. Avant la configuration de LDAP | `FAILED` 1/1 (44 secondes). `Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`. LDAP et ns-switch configurés | `AVAILABLE` 3/3 |
| `ldapuser2`. Même configuration | `AVAILABLE` 1/1 (24 secondes) |
| Témoin : l'utilisateur UNIX local d'ONTAP `localuser1` | `AVAILABLE` 3/3 (29 à 40 secondes) |
| Témoin : `nosuchuser`, absent de LDAP et du local | `FAILED` 3/3 (45 secondes) |
| UID numérique `20001` donné comme nom | `FAILED` 3/3 (45 secondes) |
| Témoin : `ldapuser5`, avec `ldap` retiré de `passwd` et `group` du ns-switch | `FAILED` 3/3 (39 secondes) |
| Le même `ldapuser5`, 70 secondes après la remise à `files,ldap` | `AVAILABLE` 3/3 (23 secondes) |

`OntapError` de `LifecycleTransitionReason` était vide pour tous les `FAILED`, seul `Message` était renseigné.

Propriétaire et mode lors de l'ingestion et de l'écriture, et lecture en mode 640. Le volume a `t1/` (mode 777), la source est un compartiment à usage général du même compte, et NFSv3 se lit avec `ls -ln`.

| Contenu vérifié | Résultat |
|---|---|
| Propriétaire (NFSv3). 3 `CopyObject` et 3 `PutObject` avec les Access Points de `ldapuser1`, `ldapuser2` et `localuser1` | 6/6 pour chacun : 20001:20100, 20002:20200, 30001:30100. Le mode est 644 partout. Le `memberUid` de `ldapgrp` n'est pas utilisé |
| Propriétaire (NFSv4.1) | 65534:65534 pour les 3 Access Points. L'association du domaine d'ID n'est pas configurée |
| Lecture d'un fichier de mode 640 (uid et gid changés avec `setpriv`) | uid 20001, gid 20100 a lu 3/3 en NFSv3. uid 20002, gid 20200 a reçu 3/3 `Permission denied`. En NFSv4.1, identique (une fois chacun). `GetObject` par S3 a réussi 3/3 avec l'Access Point de `ldapuser1` et a donné `AccessDenied` 3/3 avec celui de `ldapuser2` |

Arrêt du serveur LDAP (`slapd` arrêté, fermeture du port 389 confirmée). La sonde a répété, à intervalles réguliers, `CopyObject`, `PutObject` et `describe-s3-access-point-attachments` comme un ensemble.

| Condition | Résultat |
|---|---|
| `ttl=P1D` par défaut. De 15:26:04 à 15:31:12 (5 minutes 8 secondes). 14 fois, environ toutes les 21 secondes. Access Point de `ldapuser1` | 28/28 réussies (0,30 à 0,67 seconde). Reste `AVAILABLE` |
| `ttl=PT1M`. De 15:32:30 à 16:04:55 (32 minutes 25 secondes). 48 fois (18 à intervalles de 12 secondes, 30 à intervalles de 55 secondes). Access Point de `ldapuser3` | 96/96 réussies (0,28 à 0,79 seconde). Reste `AVAILABLE`. `MISCONFIGURED` n'est pas apparu |
| `ttl=PT1M`. De 2026-12-10 04:39:29 à 10:39:36 (6 heures 0 minute 7 secondes). 25 fois (toutes les 15 minutes). 3 Access Points de l'utilisateur LDAP `ldapuser1` et 3 d'un utilisateur local de la SVM | 150/150 réussies (0,70 à 1,35 seconde, une seule fois 11,21 secondes). Les 6 restent `AVAILABLE`. `MISCONFIGURED` n'est pas apparu. La création pendant l'arrêt a donné `AVAILABLE` 3/3 pour `ldapuser1` et `FAILED` 3/3 pour `ldapuser9`, jamais résolu |
| Création d'un Access Point pendant l'arrêt. Noms déjà résolus (`ldapuser1` environ 3 et 13 minutes après l'arrêt, `ldapuser3` après 13 minutes) | `AVAILABLE` 3/3 (12 à 22 secondes) |
| Création pendant l'arrêt. `ldapuser9`, également absent de LDAP | `FAILED` 1/1 (43 secondes) |
| Modification dans LDAP du `uidNumber` de `ldapuser3` de 20003 à 29003 (16:05:47, LDAP en marche) | 3 `PutObject` par l'Access Point existant (après 5 secondes, environ 1 minute 20 secondes et environ 3 minutes 50 secondes) et 1 `PutObject` par un nouvel Access Point créé environ 4 minutes plus tard avec `ttl=PT1M` ont tous créé des fichiers avec l'uid 20003 d'avant la modification |

ACE d'audit NFSv4 sur un volume UNIX. `v40_features.acl_enabled` et `v41_features.acl_enabled` du SVM ont été mis à `true` (confirmé par relecture, une fois), et `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy` a été posé sur le répertoire parent `t2/audited/`. `t2/plain/` est le témoin sans ACE d'audit. Les opérations étaient S3 `CopyObject`, `PutObject` et `GetObject` (Access Point de root, 3 fois chacune), écriture et lecture NFSv3, écriture et lecture NFSv4.1 (root) et l'écriture NFSv4.1 avec `uid 20001` (une fois).

| Contenu vérifié | Résultat |
|---|---|
| 9 appels S3 (`audited`) | 9/9 réussis. `AccessDenied` n'est pas apparu. 6 enregistrements `4656 Create Object` et 3 enregistrements `4663 Read Object`, `Source=HTTP`, `SubjectUnix Uid=0 Gid=1` |
| Écriture NFS | NFSv3 a `4656 Create Object` et `4663 Write Object` (`Uid=0 Gid=0`). NFSv4.1 a `4656 Open Object`, `4663 Write Object` et `4658 Close Object` (`Uid=0`. `uid 20001` a `Uid=20001 Gid=20100`) |
| Lecture NFS (après avoir vidé le cache) | 6 en NFSv3 et 3 en NFSv4.1 ont donné 9 enregistrements `4663 Read Object`. Avant de vider le cache, 0 |
| Toutes les opérations sous `plain` (sans ACE d'audit) | 0 enregistrement |

Ingestion qui attend la récupération `Standard` de S3 Glacier Flexible Retrieval. Les conditions sont 5 objets de 256 KiB (`GLACIER`, `tier=Standard`, `days=7`), un volume de style UNIX (Access Point de root), `ApprovalSigning=true` (sans commutation), `RequireSeparateApprover=false`, `MapConcurrency=5`, `RestorePollMinutes=30` et `RestoreMaxWaitHours=72`. Deux piles ont été lancées à la même heure, les exécutions ont commencé de 15:22:18 à 15:22:19 et l'approbation a eu lieu à 15:22:28.

| Élément | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| Demandes de récupération | 15:22:32 à 15:22:34 (5) | 15:22:33 à 15:22:34 (5) |
| De la demande à la fin de la récupération (`head-object` toutes les 60 secondes) | 3 h 1 min 32 s à 3 h 11 min | 3 h 3 min 38 s à 3 h 8 min 54 s |
| Heure à laquelle l'exécution s'est aperçue de la fin (7e contrôle à intervalles de 30 minutes) | 18:52:40 à 18:52:41 | 18:52:40 à 18:52:41 |
| Résultat | 5/5 `APPROVAL_EXPIRED` (`COMPLETED_WITH_ERRORS`). Aucune copie, `bytesCopied=0`. Le registre reste à `INGEST_APPROVED` et tous ont `notCopiedReason=APPROVAL_EXPIRED` | 5/5 `INGEST_VERIFIED` (`COMPLETED`). `bytesCopied=1,310,720` |
| Exécution entière | 3 h 30 min 26 s | 3 h 30 min 28 s |

De la fin de la récupération (18:24 à 18:33) jusqu'à ce que l'exécution s'en aperçoive, il s'est écoulé au plus 28 min 34 s. Aucune discordance de signature (`APPROVAL_SIGNATURE_INVALID`) n'est apparue. La récupération de 4 fichiers du 2026-12-08 a duré de 3 h 2 min à 3 h 13 min, soit la même plage que cette fois.

1 000 objets dans un volume de style NTFS. Les conditions sont 1 000 objets de 1 KiB (`t4src/`), `MapConcurrency=4`, un Access Point WINDOWS (utilisateur local du groupe de travail) et un ACE explicite ajouté avec ONTAP REST sur le répertoire parent de destination.

| Contenu vérifié | Résultat |
|---|---|
| 1 ingestion | 1 000/1 000 `INGEST_VERIFIED`. Démarrée 7 secondes après l'approbation. Exécution entière 10 minutes 2 secondes (le Map de l'ingestion 9 minutes 43 secondes). `bytesCopied=1,024,000`. Discordances, échecs et existants : 0 |
| 1 échantillon | Le propriétaire est l'utilisateur de l'Access Point. L'ACL hérite de 3 lignes du parent (Administrators, utilisateur de l'Access Point, Everyone). L'ACE hérité de `Everyone` n'a pas pu être retiré avec REST et est resté |

Les 1 000 fichiers de style UNIX ont pris 10 minutes 7 secondes sur un autre système de fichiers (2026-12-08, `MapConcurrency=4`). Les deux sont des mesures uniques, donc l'écart de 5 secondes n'est pas interprété comme une différence de vitesse.

Identité OIDC et S3 Access Grants. L'IdP est un groupe d'utilisateurs Cognito (utilisateurs `oidc-allowed` et `oidc-denied`, le groupe `ingest-writers` ne contient que `oidc-allowed`, validité du jeton d'ID de 60 minutes), et l'utilisateur de l'Access Point est un utilisateur UNIX local d'ONTAP.

| Contenu vérifié | Résultat |
|---|---|
| Assumer le rôle OIDC avec le jeton de `oidc-allowed` et `CopyObject` | Prise du rôle 3/3, `CopyObject` 3/3 |
| Assumer le même rôle avec le jeton de `oidc-denied` | 3/3 `AccessDenied` (rôle non assumé) |
| Témoin : assumer, avec le jeton de `oidc-allowed`, un rôle dont le `sub` d'approbation est différent | 1/1 `AccessDenied` (rôle non assumé) |
| Témoin : `CopyObject` avec un rôle d'Identity Center | 6/6 réussis (3 avant et 3 après le rattachement de la stratégie de l'Access Point) |
| Stratégie de l'Access Point. Rôle autorisé | 3/3 réussis |
| La même stratégie. Rôle non autorisé (prise du rôle réussie) | 3/3 `AccessDenied`. Le fichier n'a pas été créé |
| La même stratégie. Rôle d'administration d'Identity Center mis en exception | 3/3 réussis |
| CloudTrail | 11 événements de gestion `AssumeRoleWithWebIdentity` (réussis). Les 4 en échec : 0 dans le trail utilisé et 0 aussi avec `lookup-events`. 15 événements de données `CopyObject` (OIDC 6, Identity Center 6, `AccessDenied` 3), chacun accompagné d'1 `GetObject` (`AWS Internal`) |
| Côté fichier | Les 12 fichiers issus de 6 appels OIDC et 6 appels Identity Center ont tous uid 30001, gid 30100 et mode 644. L'audit ONTAP montre 12 enregistrements `4656 Create Object`, `Source=HTTP`, `uid=30001 gid=30100` |
| S3 Access Grants. Grant sur un préfixe d'un compartiment à usage général (témoin) | Création 1/1. `GetDataAccess` a renvoyé `s3://<compartiment>/t5/*` (après ajout de `s3:GetDataAccess` au rôle. Avant, `AccessDenied`) |
| S3 Access Grants. Grant sur un Access Point de FSx for ONTAP | Alias donné comme compartiment : création refusée 1/1 (`InvalidAccessGrant`, un message indiquant que le compartiment S3 demandé est introuvable). Forme de l'ARN de l'Access Point : création refusée 1/1 (`The specified Access Grant is invalid`). `GetDataAccess` avec l'alias comme cible donne `AccessDenied` (aucun grant) |
| Enregistrement de l'emplacement | Sans `aws:SourceArn` dans la stratégie d'approbation, `InvalidIamRole` (une fois). Réussi après ajout de la condition. Lors du nettoyage, le grant, l'emplacement, l'instance et les rôles ont été supprimés |

Les points qui ont différé de l'attendu lors de cette vérification sont les suivants.

- Même avec le serveur LDAP arrêté, aucune opération de données de l'Access Point n'a échoué pendant 32 minutes. Avec `ttl=PT1M`, c'était identique. Lors d'un arrêt de 6 heures (1 fois), `CopyObject` vers les Access Points existants a aussi réussi 150/150. Avec le fait que la modification du `uidNumber` n'a pas été répercutée, cela se lit comme des valeurs déjà résolues conservées quelque part dans ONTAP (le mécanisme n'a pas été vérifié).
- Un échec de résolution de l'utilisateur n'était pas une erreur d'API, mais un `FAILED` environ 40 secondes plus tard.
- En NFSv4.1, dans un environnement sans association du domaine d'ID, l'utilisateur LDAP comme l'utilisateur local sont apparus comme 65534.
- Donner un UID numérique comme nom de `UnixUser` a donné `FAILED`.
- L'audit de la création par le chemin S3 était uniquement `Create Object`, et le `Write Object` qui accompagne la création par NFS n'a pas été ajouté.
- Une clé de condition de groupe n'a pas pu être écrite dans la stratégie d'approbation du rôle OIDC.
- Un `AssumeRoleWithWebIdentity` en échec n'est pas apparu dans le trail utilisé.
- Le `userIdentity.type` des événements de données d'une identité OIDC était `AssumedRole`, et `WebIdentityUser` n'existe que dans les événements de gestion.

### Résultats des vérifications complémentaires

L'environnement est le 2026-12-09 au 2026-12-10 (UTC), ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1re génération (1 024 GiB, 128 Mo/s). Un nombre d'essais est le nombre de fois où j'ai répété la même procédure avec un nouveau nom (utilisateur, Access Point, ID d'exécution). Toutes les heures sont en UTC.

Ingestion avec attente d'une récupération S3 Glacier : 5 objets de 256 KiB, un volume de style UNIX, `RestorePollMinutes=30` et `RestoreMaxWaitHours=72`.

| Classe de stockage et `tier` | `MapConcurrency` | `ApprovalValidityHours` | Exécution entière | De la demande à la fin de la récupération | Résultat |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive, `Standard` | 5 | 72 | 8 h 30 min 35 s | 8 h 10 min à 8 h 25 min | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive, `Bulk` | 5 | 72 | 36 h 31 min 36 s | 36 h 1 min à 36 h 31 min | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval, `Standard` | 1 | 24 | 17 h 31 min 14 s | moins de 3 h 30 min par fichier | 5/5 `INGEST_VERIFIED` |

- Observation : comme dans le tableau ci-dessus (une exécution chacune). Les exécutions enfants de la suite en série se sont déroulées l'une après l'autre (démarrées à 23:35:25, 03:05:38, 06:35:50, 10:06:04 et 13:36:16), d'environ 3 h 30 min 12 s chacune. Les 5 fichiers `Bulk` se sont exécutés en parallèle et ont tous constaté la fin de la récupération au 73e contrôle, qui a lieu toutes les 30 minutes (la récupération était encore en cours au 72e contrôle, 36 h 1 min après la demande)
- Ce que dit la spécification : `Standard` de S3 Glacier Flexible Retrieval prend 3 à 5 heures, `Standard` de S3 Glacier Deep Archive jusqu'à 12 heures (9 à 12 heures par Batch Operations) et `Bulk` jusqu'à 48 heures ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), vérifié le 2026-12-09)
- Jugement : ce que je peux affirmer : les observations sont dans les plages indiquées. En portant 3 h 30 min par fichier dans la formule (nombre de fichiers ÷ `MapConcurrency`, arrondi au supérieur) × (durée de la récupération + `RestorePollMinutes`), on obtient 17 h 30 min, ce qui correspond aux 17 h 31 min 14 s mesurées. La valeur par défaut `ApprovalValidityHours=24` est trop courte pour `Bulk` à 36 h 31 min. Ce que je ne peux pas affirmer : le nombre de minutes de récupération de chaque fichier, et l'heure d'achèvement de `Bulk` à la minute près (raison : temps ; mon enregistrement local du sondage a des trous et je n'ai pas mesuré de nouveau)
- Étape suivante : réglez `ApprovalValidityHours` plus long que votre estimation. Pour `Bulk` de S3 Glacier Deep Archive, 72 convient. Une suite en série de 10 fichiers prendrait 35 heures (un calcul, non mesuré), donc 24 ne suffit pas

Ingestion depuis un compartiment source chiffré avec SSE-KMS : 3 objets de 256 KiB, avec les permissions par défaut que le modèle crée pour les rôles.

| Condition | Essais | Résultat | Étape en échec |
|---|---|---|---|
| Rôles par défaut (sans `kms:Decrypt`) | 3 | `COMPLETED_WITH_ERRORS`, 3 `FAILED`, 0 B copié | `GetObject` dans `HashSource` (`IngestFunctionRole`) a reçu `AccessDenied` pour `kms:Decrypt` (terminé en 16 à 18 secondes) |
| `kms:Decrypt` ajouté à `IngestFunctionRole` seul | 1 | `COMPLETED_WITH_ERRORS`, 3 `FAILED` | Une étape plus loin, dans `IngestCopy` (le `copyObject` S3 de Step Functions, `IngestStateMachineRole`), `S3.AccessDeniedException` |
| Ajouté aux deux rôles | 3 | `COMPLETED`, 3 `INGEST_VERIFIED`, 786 432 B | Aucune |

- Ce que dit la spécification : télécharger un objet SSE-KMS exige `kms:Decrypt` sur la clé ([Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html), vérifié le 2026-12-10). La description du modèle dit aussi qu'il ne l'ajoute pas
- Jugement : deux rôles ont besoin de la permission (la fonction qui lit pour le hachage et la vérification, et la machine d'état qui appelle la copie), et corriger un seul rôle déplace l'échec à l'étape suivante. Je n'ai pas mesuré si le rôle de tâche de Fargate (au-delà de 5 GiB) en a aussi besoin (raison : hors périmètre)
- Étape suivante : si la source est SSE-KMS, ajoutez `kms:Decrypt` sur cette clé à la fois à `IngestFunctionRole` et à `IngestStateMachineRole` avant d'approuver

Nouvelle mesure des 10 cas d'ingestion : `RequireSeparateApprover=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`, 3 essais chacun.

| Cas | Résultat (3 essais chacun) | Durée d'exécution |
|---|---|---|
| Sans approbation (`requireApproval: false`), 64 B et 1 MiB | `COMPLETED`, 2 fichiers `INGEST_VERIFIED` | 8,4 à 9,0 secondes |
| Avec approbation (par défaut), approuvé après environ 30 secondes | `COMPLETED`, 2 fichiers `INGEST_VERIFIED`. 0 fichier avant l'approbation | 35,6, 42,1 et 42,7 secondes |
| Approbation refusée | `REJECTED_OR_TIMED_OUT`, 0 fichier | 4,9 à 5,2 secondes |
| Approbation par le même principal que celui qui lance | `APPROVAL_REFUSED` | 5,0 à 5,1 secondes |
| Expiration de l'approbation (1 heure) | `REJECTED_OR_TIMED_OUT` (`States.Timeout`) | 3 602,2 à 3 603,5 secondes |
| S3 Glacier Flexible Retrieval, 256 KiB, `Expedited` | 1 fichier `INGEST_VERIFIED` | 127,8 à 128,1 secondes |
| L'Access Point a déjà la même clé (64 B ; la source fait 128 B) | 1 fichier `EXISTS`. Le fichier de l'Access Point reste à 64 B | 4,2 à 4,5 secondes |
| Métadonnées POSIX (propriétaire 1234, groupe 5678, mode 0100640, mtime 2020-01-02 03:04:05 UTC) | 0:1 et mode 644 juste après la copie. Après `reapply.sh` : 1234:5678, 640, mtime 2020-01-02 03:04:05 UTC. Le SHA-256 ne change pas | 11,5 à 13,8 secondes |
| 54 525 952 000 B (environ 50,8 GiB) | `COMPLETED_WITH_ERRORS`, 1 fichier `RESTORED_IN_BUCKET`. 0 fichier dans l'Access Point | 4,2 à 5,5 secondes |
| 5 452 595 200 B (environ 5,08 GiB), Fargate, 3 exécutions en même temps | 1 fichier `INGEST_VERIFIED`. Le SHA-256 NFS correspondait à la source dans 3/3 | 409,2 à 410,6 secondes |

- Observation : la catégorie de résultat des 10 cas a correspondu aux mesures du 2026-12-07 au 2026-12-08. Le cas Fargate a pris 409 à 411 secondes, contre 257,8 secondes pour une exécution seule. Dans le cas des métadonnées POSIX, le propriétaire juste après la copie était 0:1, et le gid diffère selon l'environnement (il valait 2 dans la mesure du 2026-12-08)
- Ce que dit la spécification : aucune indication sur le démarrage de Fargate ni sur la durée de transfert (vérifié le 2026-12-10, page parcourue : le README de ce pattern). L'exemple `show-creds` de la page de dépannage d'AWS montre le GID de root comme `daemon` (gid 1)
- Jugement : le cas Fargate diffère par 3 exécutions simultanées, une autre instance de FSx for ONTAP et un sous-réseau passant par NAT, donc je ne l'utilise pas pour comparer des vitesses. Je peux seulement dire que la même implémentation a vérifié 5,08 GiB en environ 410 secondes
- Étape suivante : quand vous écrivez une durée, indiquez les conditions, par exemple « environ 410 secondes avec 3 exécutions en même temps (2026-12-10, 128 Mo/s) ». Quand vous écrivez un gid, joignez la sortie de `show-creds`. Passer un ARN STS (`assumed-role/...`) comme `requestedBy` a été refusé avec `InvalidInput` (8 essais). Passez l'ARN du rôle IAM

</details>

## Structure des répertoires et tests

```
archive-verify-delete/
├── template.yaml                # SAM. Compartiment, registre, 10 fonctions Lambda, 3 machines d'état (archive, restore, ingest), Fargate (facultatif), 12 alarmes
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

La logique métier (sommes de contrôle, contrôle des entrées, registre, vérification après restauration) se trouve dans [`shared/archive_verify/`](../../../shared/archive_verify/) et est testée dans `shared/tests/`. Les lectures et écritures vers l'Access Point passent par `shared/s3ap_helper.py`.

### Tests locaux

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

Pour vérifier que le contrôle de la décision de suppression détecte une rupture, j'ai exécuté une fois `test_does_not_delete_when_etag_changed` et `test_does_not_delete_when_size_differs_but_etag_equal` avec un stub qui supprime la comparaison de l'ETag, et confirmé que les deux échouent avec `assert 'DELETED' == 'CHANGED'`. Pour le contrôle de l'enregistrement d'approbation et l'exclusion des 50 GiB, j'ai écrit les tests d'abord, les ai exécutés sur le code d'avant la modification, et confirmé qu'ils échouent avec `assert 'DELETED' != 'DELETED'` et `KeyError: 'skippedTooLarge'`, avant d'implémenter.

## Documents associés

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i) (anglais)
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m) (anglais)
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo) (anglais)
- [Architecture](docs/architecture.md) (JA)
- [Notes de compatibilité de S3 Access Points](../../../docs/s3ap-compatibility-notes.md)
- [Comparaison de 9 mécanismes de déplacement vers une classe d'archivage](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (JA)
- [Usages et intégrations pour déplacer des fichiers vers S3 Glacier et les retirer du volume (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (JA)
- [Propriétaire, ACL et audit des fichiers importés (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject) (EN)
- [Les deux couches d'autorisation d'un Access Point et les mesures de l'ingestion (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## À lire avant la mise en production

La façon de traduire en décisions de conception les contraintes qui apparaissent après le déploiement est documentée dans le [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). Un même contenu présent à deux endroits laisse survivre la copie qui a cessé d'être mise à jour.

- [Exploitation des données](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — contraintes de l'accès via un access point (tous les patterns)
- [Protection des données](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — là où se concentrent les décisions pour ce pattern
- [Construire](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — à parcourir avant la production (tous les patterns)
<!-- playbook-reading:end -->
