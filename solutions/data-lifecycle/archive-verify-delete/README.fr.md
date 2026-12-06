# archive-verify-delete : archivage avec les seuls appels d'API S3, copie, vérification, puis suppression après approbation
🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | Français | [Deutsch](README.de.md) | [Español](README.es.md)
📚 **Documentation** : [Architecture (EN)](docs/architecture.en.md) | [アーキテクチャ (JA)](docs/architecture.md)
## Vue d'ensemble
Ce modèle déplace vers des classes de stockage S3 Glacier les fichiers rarement lus d'un volume Amazon FSx for NetApp ONTAP (FSx for ONTAP). La lecture, l'écriture et la suppression des fichiers passent par l'API S3 de S3 Access Points ; aucun montage NFS n'est utilisé pour cela. Deux opérations demandent davantage : la sélection par date de dernier accès (`selection=ATIME`) et la capture des attributs utilisent l'API REST d'ONTAP (une fonction Lambda dans le VPC, des identifiants ONTAP, le point de terminaison de gestion), et rétablir le propriétaire, le mode et la date de modification après une restauration demande un hôte qui monte le volume en NFS.
Un fichier suit les étapes ci-dessous, et un fichier dont les conditions cessent d'être remplies à l'une des étapes est exclu de la suppression.
1. Enregistrer sa taille, son ETag, son SHA-256 et son CRC64NVME dans le registre (une table DynamoDB)
2. Le copier dans le compartiment d'archive avec `CopyObject`, en indiquant la classe de stockage (clé `<prefix><runId>/<original key>`)
3. Comparer la somme de contrôle renvoyée par le compartiment avec la valeur du registre
4. Une personne approuve la liste des fichiers concordants. L'approbation est consignée dans le registre comme `APPROVED`, et elle est refusée lorsque la personne qui approuve est le principal qui a lancé l'exécution (par défaut ; la comparaison porte sur des valeurs déclarées et ne prouve pas l'identité)
5. Seuls les fichiers que le registre indique comme `APPROVED` sont supprimés, après vérification que l'ETag et la taille côté Access Point sont toujours identiques à ceux du registre

Pour restaurer, le modèle retrouve les fichiers dans le registre, demande la restauration dans le compartiment, attend qu'elle se termine, recopie les fichiers vers l'Access Point avec `CopyObject`, puis relit chaque fichier restauré et le compare avec le SHA-256 et le CRC64NVME du registre.
Ce modèle n'utilise ni S3 Object Lock, ni S3 Glacier Vault Lock, ni AWS Backup Vault Lock, ni SnapLock, ni le verrouillage de snapshots, et le modèle de déploiement n'en contient aucun. Aucune durée de conservation n'est définie : les objets du compartiment d'archive peuvent être supprimés par toute personne qui en a l'autorisation.
Les hypothèses de ce modèle et sa comparaison avec d'autres approches se trouvent dans [Comparaison de 9 mécanismes de déplacement de fichiers vers des classes d'archive](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/comparison/archive-tiering-library-options.md).
## Ce qui a été mesuré et ce qui ne l'a pas été
| Catégorie | Contenu |
|---|---|
| Composants vérifiés une fois chacun sur un environnement réel (consignés dans la comparaison ci-dessus ; 2026-11-24 et 2026-11-26, ap-northeast-1, première génération `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volume de style UNIX, l'utilisateur de l'Access Point est UNIX root) | Avec `ChecksumAlgorithm=SHA256` sur `CopyObject`, le `ChecksumSHA256` du compartiment était `FULL_OBJECT` et égal au SHA-256 du fichier (jusqu'à 8 MiB). Pour une copie multipart de 5,5 GiB, le SHA-256 est devenu `COMPOSITE` et le CRC64NVME était `FULL_OBJECT` et égal. `--copy-source-if-match` avec un ancien ETag a renvoyé `PreconditionFailed`. Le `DeleteObject` de l'Access Point ne prend pas en charge `If-Match`. Une intégration SDK de Step Functions a accepté l'alias de l'Access Point comme `Bucket` |
| Vérifié dans ce dépôt | Tests unitaires avec moto, et tests de la structure de la machine d'états et d'IAM. Aucune connexion à AWS. Les autorisations et les réglages de la section « Prérequis de déploiement et d'exploitation » ci-dessous sont vérifiés par des tests |
| Vérifié une fois chacun lors de l'exécution de sept fichiers incluant 5,5 GiB (2026-11-26, même environnement que ci-dessus, `selection=ATIME`, `GLACIER`, 7 fichiers) | Sélection par `accessed_time` et lecture de uid, gid, mode, mtime et atime par l'API REST d'ONTAP (la racine est la racine du volume et le chemin n'a pas de barre oblique initiale ; `unix_permissions` revient sous la forme de l'entier `640`). Le `ItemReader` et le `ResultWriter` de Distributed Map. Une copie multipart de 5,5 GiB par Fargate (avec `CopySourceIfMatch` ; CRC64NVME égal à celui du registre). Le calcul du hachage d'un fichier de 5,3 Go (environ 4,94 GiB) dans Lambda (69,8 s, 2048 Mo configurés, 152 Mo utilisés). La deuxième copie. La suppression après approbation. Un fichier réécrit par NFS pendant l'attente de l'approbation est passé à `CHANGED` et n'a pas été supprimé. Une approbation refusée n'a rien supprimé. Une restauration en `Expedited` (y compris le fichier de 5,5 GiB) et un SHA-256 identique pour les 6 fichiers restaurés (le septième des 7 fichiers avait été réécrit, il n'a donc été ni supprimé ni restauré). Le rétablissement de uid, gid, mode et mtime par `reapply.sh` |
| Vérifié une fois chacun lors de l'exécution sur les exclusions et l'approbation (2026-11-26, même environnement, `GLACIER`, deuxième copie activée. Exécution à blanc avec `selection=ATIME`, exécution réelle avec `selection=MTIME` et attributs issus de l'API REST d'ONTAP. Fichiers de 64 o à 1 MiB et un fichier creux de 51 GiB) | Éléments absents de l'exécution de sept fichiers incluant 5,5 GiB. Avec `maxFiles=50`, trois fichiers de 64 o et un fichier de 131 071 o sont passés sous la taille minimale et un fichier de 131 073 o est resté. `*.vmdk` et un préfixe de conservation légale ont été exclus. Le fichier creux de 51 GiB a été consigné comme `SKIPPED_TOO_LARGE` et n'a pas été copié. Un `runId` réutilisé et une entrée d'exécution réelle sans `requestedBy` se sont arrêtés comme erreurs d'entrée. Une approbation avec le même ARN que celui qui a lancé l'exécution s'est terminée en `APPROVAL_REFUSED` et rien n'a été supprimé. L'appel direct de la fonction `delete` sans approbation a renvoyé `NOT_APPROVED` et n'a rien supprimé. Avec un autre approbateur, 3 fichiers ont été supprimés et le fichier réécrit pendant l'attente est resté `CHANGED`. Après la restauration, 3 fichiers étaient `RESTORE_VERIFIED`. Les alarmes ont été publiées sur la rubrique chiffrée par KMS |
| Vérifié une fois chacun lors de la vérification de l'appel direct (2026-11-26, même compte et même Access Point, `selection=MTIME`, `GLACIER`, sans Fargate, huit fichiers de 256 KiB, `MapConcurrency=1`) | Arrêter l'exécution juste après l'approbation a laissé des éléments `APPROVED`. Appeler directement la fonction `delete` sur ces éléments a renvoyé `NOT_APPROVED`, aussi bien avec le `claim` d'une autre exécution (`approval not current`) qu'avec l'ARN de l'exécution arrêtée elle-même comme `claim` (`claiming execution is not running`), et rien n'a été supprimé. `reconcile` a remis les éléments restants à `VERIFIED`. Une suppression normale dans une exécution en cours a mis en `DELETED` tous les éléments approuvés. Le paramètre du jeton de tâche avait disparu après une approbation et après un rejet. Le jeton était chiffré avec la clé KMS de la pile |
| Vérifié une fois chacun lors de la vérification du chemin d'approbation et de restauration (2026-11-28, même environnement, `GLACIER`, deuxième copie activée, Fargate activé, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`) | Approuver avec un rôle IAM temporaire créé uniquement pour l'approbation a mis 3 fichiers (dont celui de 5,5 GiB) en `DELETED`. Une approbation par le même principal que celui qui a lancé l'exécution a donné `APPROVAL_REFUSED`. Dans CloudTrail, le `userIdentity` de `SendTaskSuccess` (un événement de gestion) était le rôle d'approbateur pour l'approbation acceptée et le principal de lancement pour l'approbation refusée. Les 11 événements `DeleteObject` (un journal de suivi d'événements de données avec `resources.type` égal à `AWS::S3::AccessPoint`) provenaient tous du rôle de la fonction `delete`, avec `AWS::FSx::Volume`, `AWS::S3::AccessPoint` et `AWS::S3::Object` dans `resources`. La restauration du fichier de 5,5 GiB a exécuté la copie et la vérification après restauration dans des tâches Fargate et s'est terminée en `RESTORE_VERIFIED` (SHA-256 identique à la valeur enregistrée au préalable sur NFS). Une nouvelle tentative de suppression avec le `claim` d'une exécution en cours a mis en `DELETED` un fichier déjà absent (`already gone on retry`). Lancer avec `"resume": true` une exécution terminée en `COMPLETED_WITH_ERRORS` a conduit `reconcile` à mettre en `DELETED` l'élément déjà absent et en `VERIFIED` l'élément encore présent, et cet élément a été supprimé après l'approbation. Un élément `APPROVED` plus d'une heure après son approbation est resté `NOT_APPROVED` (`approval not current`) même avec le `claim` d'une exécution en cours ; le témoin, avec l'heure d'approbation fixée juste avant, a été mis en `DELETED`. Après environ 69 minutes d'approbation en attente, `ApprovalPendingAlarm` est passé à `ALARM` et la notification est arrivée. Restaurer après avoir placé un autre fichier au chemin supprimé via NFS a donné `EXISTS`, et le SHA-256 du fichier NFS n'a pas changé. Restaurer après avoir remplacé la copie du compartiment d'archive par une version de contenu différent a donné `RESTORE_MISMATCH`, et `RestoreMismatchAlarm` est passé à `ALARM`. Après avoir rétabli la version d'origine comme version courante, une restauration avec `"retryMismatched": true` s'est terminée en `RESTORE_VERIFIED`. Des exécutions à blanc avec `selection=ATIME`, 12 secondes et environ 5 minutes après avoir fixé l'atime à 2020 avec `touch -d`, ont toutes deux sélectionné les 2 fichiers |
| Vérifié une fois chacun lors de la vérification de la signature d'approbation (2026-11-29, même environnement, `selection=MTIME`, `GLACIER`, sans deuxième copie, sans Fargate, fichiers de 256 KiB, `ApprovalSigning=true`) | Enregistrements d'approbation signés, vérification avant suppression, l'outil d'audit et le rapprochement avec CloudTrail. Détails dans [Résultats sur AWS](#résultats-sur-aws) |
| Vérifié une fois chacun lors des vérifications complémentaires (2026-11-29 au 2026-11-30 UTC, même environnement sauf mention contraire, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `MapConcurrency=1` sauf mention contraire) | La fin de l'attente d'approbation par `States.Timeout` et le watchdog qui supprime un jeton de tâche restant. Restaurations `Standard` et `Bulk`. 1 000 fichiers de 256 KiB avec `MapConcurrency` 1 et 10. Lecture de fichiers supprimés depuis un instantané du volume et espace rendu après une suppression. 10 exécutions de `selection=ATIME` environ 10 secondes après `touch -a`. Remplacement, restauration et suppression d'enregistrements signés et de l'élément de tête de la chaîne du registre. Un système de fichiers Multi-AZ de deuxième génération, un utilisateur UNIX autre que root et un volume de style NTFS avec un utilisateur Windows local. Une copie de 51 GiB depuis l'Access Point vers un compartiment. Détails dans les sections suivantes et dans [Résultats sur AWS](#résultats-sur-aws) |
| Vérifié une fois chacun lors des vérifications de configuration (2026-12-06 UTC, ap-northeast-1, le même système de fichiers `SINGLE_AZ_1` de première génération, 128 MBps, ONTAP 9.19.1P4D1, volume de style UNIX, utilisateur de l'Access Point UNIX root sauf indication contraire, `ApprovalSigning=true`) | Une exécution sans politique d'Access Point (même compte, 2 fichiers de 256 KiB, `DEEP_ARCHIVE`). Un essai à blanc (dry run) de 4 fichiers de 2 GiB (`GLACIER`) avec `MapConcurrency` 4 et 1, avec une sonde NFSv3 sur le même volume qui mesure la latence. Restauration depuis une destination SnapMirror (au sein d'une SVM, `MirrorAllSnapshots`) et durée pendant laquelle les fichiers supprimés restent sur la destination. Une exécution sur une SVM jointe à Active Directory (AWS Managed Microsoft AD, volume de style NTFS) et l'erreur quand les contrôleurs de domaine sont injoignables. Un fichier de 51 GiB sélectionné, haché, copié et supprimé après approbation avec `allowOversize: true`. La facture des deux exécutions de 1 000 fichiers du 2026-11-30 UTC (Cost Explorer). Détails dans les sections suivantes |
### Environnement et résultat de chaque étape
L'environnement est ap-northeast-1, FSx for ONTAP de première génération `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, un volume de style de sécurité UNIX, et un Access Point dont l'utilisateur du système de fichiers est UNIX root. La date est le 2026-11-26 (heures en heure normale du Japon) et chaque étape a été exécutée une seule fois. La configuration était `selection=ATIME`, `GLACIER`, une deuxième copie, et Fargate en arm64 avec 2 vCPU et 8 GiB. Les données étaient 6 petits fichiers (trois de 64 o et trois de 8 MiB, propriétaire 1234:5678, mode 640, mtime et atime au 2020-01-02) et un fichier de 5 905 580 032 o.
| Étape | Résultat | Durée |
|---|---|---|
| 1. Déploiement | Réussi | |
| 2. Exécution à blanc (`dryRun=true`) | Réussie. Les 7 fichiers en `VERIFIED` (SHA-256 identique pour 6, CRC64NVME identique pour 1), la deuxième copie aussi en `VERIFIED`. 0 octet supprimé, et les 7 fichiers sont restés visibles par NFS | 244 s (dont environ 70 s d'attente de l'approbation) |
| 3. Réécriture pendant l'attente de l'approbation | Un fichier a été écrasé par NFS avec 4 KiB de même taille (mtime mis à jour). Après l'approbation il est passé à `CHANGED` (ETag ou taille différents) et n'a pas été supprimé | |
| 4. Exécution réelle (`dryRun=false`) et approbation | 6 fichiers en `DELETED`, 1 en `CHANGED`. `bytesDeleted` valait 5 922 357 440. Par NFS, les 6 fichiers avaient disparu et seul le fichier réécrit restait | 310 s (172 s jusqu'à la demande d'approbation, environ 6 s de l'approbation à la fin) |
| 5. Restauration (`tier=Expedited`, `days=1`) | 6 fichiers en `RESTORED` (y compris celui de 5,5 GiB). SHA-256 identique pour les 6 à la valeur relevée par NFS avant l'étape 1. Le fichier `CHANGED` n'était pas visé | 287 s (les 5 petits fichiers en environ 2,5 minutes ; la copie Fargate de 5,5 GiB a pris 2 min 38 s) |
| 6. Approbation refusée (`send-task-failure`) | L'exécution s'est terminée en `REJECTED_OR_TIMED_OUT`, 3 fichiers sont restés `VERIFIED`, `deletedBy` était vide et les 3 fichiers sont restés visibles par NFS | 16 s |
| En plus : hachage de 5,3 Go (environ 4,94 GiB) dans Lambda | `VERIFIED` (SHA-256 identique à la valeur NFS), la deuxième copie aussi `VERIFIED` | Fonction `record` : 69,8 s (2048 Mo configurés, 152 Mo utilisés) |
| En plus : demande de restauration en double | La deuxième demande a renvoyé HTTP 409 `RestoreAlreadyInProgress`. L'intégration SDK de Step Functions la renvoie sous la forme `S3.S3Exception` | |
Toutes les ressources ont ensuite été supprimées, et la suppression a été confirmée par relecture.
### Consommation (une exécution chacune, pas une facture)
| Exécution | Fichiers | Durée | Transitions d'état (parent + exécutions enfants du Map) | Tâches Fargate |
|---|---|---|---|---|
| À blanc | 7 | 244 s | 12 + 107 = 119 | 2 (hachage et copie 96 s, deuxième copie 35 s) |
| Réelle | 7 | 310 s | 13 + 114 = 127 | 2 (94 s, 35 s) |
| Restauration | 6 | 287 s | 4 + 103 = 107 | 1 (156 s) |
| Refus | 3 | 16 s | 10 + 45 = 55 | 0 |
- Durée totale des fonctions Lambda (CloudWatch ; inclut les invocations en échec, exclut l'exécution de 4,94 GiB) : `select` 13 invocations 5,9 s, `ontap_rest` 11 invocations 13,4 s (2 échecs), `record` 17 invocations 11,7 s, `ledger` 34 invocations 9,1 s, `approval` 6 invocations 4,3 s, `delete` 7 invocations 5,6 s, `summarize` 5 invocations 5,1 s, `restore` 26 invocations 9,2 s
- Fargate : 5 tâches, environ 416 s au total (2 vCPU, 8 GiB, arm64). DynamoDB (à la demande) : 68,5 RCU en lecture et 74 WCU en écriture, cumulés sur toutes les exécutions; les secondes Fargate de la restauration dans ce tableau (156 s) et la durée de copie des 5,5 GiB dans le tableau des étapes (2 min 38 s) diffèrent de 2 s ; la façon dont chaque valeur a été obtenue n'a pas été notée, on ne peut donc pas dire laquelle est juste
- Le nombre de requêtes S3 n'a été mesuré que dans les deux exécutions de 1 000 fichiers décrites ci-dessous. Les autres exécutions n'ont pas été mesurées (les métriques de requêtes n'étaient pas activées)
Transitions d'état de l'exécution sur les exclusions et l'approbation (2026-11-26, petits fichiers, deuxième copie activée, `MapConcurrency=2`), une exécution chacune ; elles varient selon la taille des fichiers et le chemin.

| Exécution | Fichiers | Durée | Transitions d'état (parent + exécutions enfants du Map) | Par fichier |
|---|---|---|---|---|
| À blanc | 4 | 66 s (dont environ 20 s d'attente de l'approbation) | 12 + 60 = 72 | 18 |
| Réelle (3 supprimés, 1 `CHANGED`) | 4 | 45 s (dont l'attente de l'approbation) | 14 + 64 = 78 | 19,5 |
| Restauration (Expedited, avec vérification, 1 `EXISTS`) | 4 | 192 s | 4 + 52 = 56 | 14 |

1 000 fichiers de 256 KiB, exécution réelle avec approbation (2026-11-29 au 2026-11-30 UTC, `selection=MTIME`, `GLACIER`), une exécution par réglage.

| `MapConcurrency` | Du début à la demande d'approbation | Total |
|---|---|---|
| 1 | 36 min | 69 min 10 s |
| 10 | 3 min 37 s | 7 min 7 s |

Par exécution, les invocations Lambda ont été de 1 000 pour chacune des fonctions `record`, `ledger` et `delete`. Les événements de données CloudTrail de l'Access Point montrent `GetObject` 2 000, `HeadObject` 3 000 (2 997 dans l'exécution avec `MapConcurrency` 10, car certains fichiers journaux n'étaient pas encore livrés au moment du comptage), `DeleteObject` 1 000, `CopyObject` 1 000 (comme source de copie) et `ListObjects` 2. Les métriques de requêtes du compartiment d'archive montrent environ 1 012 PUT, de 1 010 à 1 142 HEAD et 1 007 GET. La facture figure dans « Estimation des coûts ». `MapConcurrency` 10 a été mesuré avec des fichiers de 256 KiB. Les résultats avec de gros fichiers et un parallélisme plus élevé figurent dans « Performance Considerations ».
### Prérequis de déploiement et d'exploitation
Le modèle et le script qui construit les politiques sont écrits pour satisfaire ces conditions. Vérifiez-les lorsque vous modifiez le modèle ou que vous reportez la conception sur un autre mécanisme.
| # | Condition | Symptôme si elle n'est pas remplie | Traitement dans le modèle |
|---|---|---|---|
| 1 | Avec `selection=ATIME`, le rôle de la machine d'états d'archivage peut appeler la fonction API REST d'ONTAP | L'étape de sélection échoue | Le rôle a `lambda:InvokeFunction` |
| 2 | La fonction API REST d'ONTAP peut traiter le certificat du point de terminaison de gestion de FSx for ONTAP, qui n'est pas signé par une autorité publique | Vérifier toujours TLS échoue avec `CERTIFICATE_VERIFY_FAILED` | Paramètre `OntapVerifySsl` (par défaut `false`). Tant qu'il vaut `false`, les identifiants ONTAP sont envoyés sur une connexion qui n'authentifie pas l'interlocuteur (le chemin reste dans le VPC) |
| 3 | Une demande de restauration en double est traitée comme une restauration en cours. Elle renvoie HTTP 409 `RestoreAlreadyInProgress`, et l'intégration SDK de Step Functions le renvoie sous la forme `S3.S3Exception` | Un `Catch` sur `S3.RestoreAlreadyInProgressException` ne correspond pas, et le fichier échoue | `S3.S3Exception` est interceptée et dirigée vers la boucle d'attente |
| 4 | Les rôles des machines d'états peuvent configurer la destination des journaux | Le déploiement échoue avec `The state machine IAM Role is not authorized to access the Log Destination` | Les rôles ont `logs:CreateLogDelivery` et les autorisations associées |
| 5 | Les fonctions `delete` et `restore` ont `s3:ListBucket`. Pour un appelant sans cette autorisation, `HeadObject` sur une clé absente renvoie 403 et non 404 | Une nouvelle tentative après suppression et `reconcile` échouent avec 403 | `s3:ListBucket` est autorisé dans IAM et dans la politique de l'Access Point |
| 6 | Les alarmes CloudWatch peuvent publier sur la rubrique chiffrée par KMS. La politique de clé et la politique de la rubrique doivent toutes deux autoriser `cloudwatch.amazonaws.com` | Les notifications des alarmes échouent avec `CloudWatch Alarms is not authorized to perform: SNS:Publish` | Les deux politiques portent l'instruction |
| 7 | Le rôle de la machine d'états a `events:PutRule` et les autorisations associées dont les états `ecs:runTask.sync` ont besoin. Sans Fargate (`FargateImageUri` vide), les définitions contiennent quand même ces états, qui sont donc vérifiés à la création | Le déploiement échoue avec `is not authorized to create managed-rule` | Les autorisations se trouvent en dehors de la condition `UseFargate` |
| 8 | Pour un Access Point d'une SVM jointe à Active Directory, les contrôleurs de domaine AD sont joignables pour les opérations de données | Si les contrôleurs de domaine sont injoignables, environ 3 à 5 minutes plus tard `ListObjectsV2`, `GetObject` et `PutObject` sur l'Access Point échouent avec `InvalidBucketState` ("The request is not valid for the current state of the bucket"), et non `AccessDenied`, et `HeadBucket` alterne entre succès et `409 Conflict` (ONTAP 9.19.1P4D1, observé deux fois). Après le rétablissement des règles, les opérations ont repris en 5 minutes | Le modèle n'a pas de traitement dédié. Gardez ouvert le chemin vers les contrôleurs de domaine (le groupe de sécurité). Un `HeadBucket` réussi ne prouve pas qu'ils sont joignables |
### Comportements confirmés lors des exécutions de bout en bout
La conception du modèle repose sur ces comportements.
- Avec `selection=ATIME`, les lectures du modèle lui-même mettent à jour `accessed_time`. Après une exécution avec `dryRun=true`, les lectures du calcul de hachage placent l'atime de chaque fichier à l'heure d'exécution, si bien que la même entrée avec `dryRun=false` peut ne rien sélectionner. Elle s'est terminée avec 0 fichier une seule fois. Dans une autre exécution de sept fichiers, l'exécution réelle lancée juste après l'exécution à blanc a sélectionné 7 fichiers, sans qu'aucune réinitialisation de l'atime entre les deux soit consignée. La cause n'a pas été identifiée. Pour lancer l'exécution réelle sur les mêmes candidats juste après une exécution à blanc, utilisez `selection=MTIME` (`LastModified` ne change pas à la lecture). Les exécutions de `selection=ATIME` environ 10 secondes après `touch -a` ont sélectionné les deux fichiers dans 10 essais sur 10 (l'unique exécution sans candidat ne s'est pas reproduite). La copie d'une exécution à blanc lit aussi le fichier : son atime devient l'heure de la copie
- Sur l'ETag, voici la formulation officielle et la mesure faite ici. La page officielle ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), lue le 2026-11-26) indique "The ETag reflects changes only to the contents of an object, not its metadata". Dans une mesure faite dans cet environnement, trois fichiers de même taille et de même mtime mais de contenus différents ont renvoyé le même ETag. Le modèle considère donc que la vérification de l'ETag et de la taille avant suppression ne peut pas détecter une modification du contenu qui conserve la taille et le mtime. Une réécriture de même taille qui a mis à jour le mtime pendant l'attente de l'approbation a été détectée (étape 3 de l'exécution de sept fichiers incluant 5,5 GiB, et exécution réelle de l'exécution sur les exclusions et l'approbation) [E-023]
- Supprimer le dernier fichier d'un répertoire par l'Access Point supprime aussi le répertoire parent devenu vide (observé lors de l'exécution sur les exclusions et l'approbation). Le `CopyObject` de la restauration le recrée
- Un fichier restauré avait pour propriétaire 0:1, pour mode 644 et pour date de modification l'heure de la restauration. L'exécution du `reapply.sh` généré, en root sur un hôte qui monte le volume par NFS, a rétabli les uid, gid, mode et mtime d'origine (1234:5678, 640, 2020-01-02 03:04:05) sans changer le SHA-256 du contenu
- La machine d'états de restauration sélectionne aussi un fichier resté `CHANGED` lorsque le compartiment d'archive en contient la copie. Si l'Access Point contient déjà la clé, elle reste `EXISTS` et n'est pas écrasée (constaté une fois lors de la restauration de l'exécution sur les exclusions et l'approbation)
- Une demande de restauration `Expedited` du fichier de 5,5 GiB a été acceptée et s'est terminée en 4 minutes environ
- Une exécution non approuvée a terminé l'attente d'approbation par `States.Timeout` au bout de 1 h 0 min 11 s (`ApprovalTimeoutHours=1`), est passée au résumé de rejet et s'est terminée en `SUCCEEDED`. Les éléments sont restés `VERIFIED`, les fichiers sont restés sur le volume et la fonction `summarize` avait supprimé le paramètre du jeton de tâche
- Une exécution arrêtée pendant l'attente d'approbation a laissé son jeton de tâche. La fonction `watchdog` l'a supprimé 2 h 14 min après son enregistrement (délai d'approbation de 1 h plus 1 h, planification toutes les 15 minutes), ce que confirme l'événement CloudTrail `DeleteParameter` émis par le rôle de la fonction watchdog
- Avec un instantané du volume pris avant `DeleteObject`, les fichiers supprimés sont restés lisibles par NFS sous `.snapshot/<name>/<path>` et par l'Access Point sous la clé `.snapshot/<name>/<path>`. La restauration par NFS avec `cp -p` a conservé propriétaire, mode et mtime. La restauration par `CopyObject` via l'Access Point depuis la clé `.snapshot/...` a donné le propriétaire de l'utilisateur de l'Access Point (0:1, 644) et l'heure de la copie comme mtime. Le SHA-256 était identique dans les deux cas.
- Sans instantané pris après l'écriture du fichier, la suppression d'un fichier de 1 GiB a rendu son espace en 10 secondes. Avec un tel instantané, celui-ci occupait 1 253 MiB pour une réserve d'instantanés de 1 024 MiB : environ 229 MiB ont donc débordé dans l'espace utilisé du volume. Cela correspond aux quelque 240 MiB restés utilisés
- Avec un Access Point dont l'utilisateur du système de fichiers est un utilisateur UNIX autre que root (`pcuser`, uid 65534), les fichiers d'un répertoire appartenant à cet utilisateur ont été supprimés. Dans un répertoire 755 appartenant à root, les copies ont été faites, mais `DeleteObject` a renvoyé `AccessDenied`, les éléments sont restés `DELETING`, l'exécution s'est terminée en `SUCCEEDED` avec le résultat `COMPLETED_WITH_ERRORS` dans le résumé, et les fichiers sont restés
- Sur un système de fichiers Multi-AZ de deuxième génération (`MULTI_AZ_2`, 1 paire HA, 384 MBps, ONTAP 9.19.1P4D1), l'archivage, l'approbation, la suppression et une restauration `Expedited` de 3 fichiers ont fonctionné et se sont terminés en `RESTORE_VERIFIED`. Sur un volume de style NTFS (un Access Point avec un utilisateur Windows local d'un serveur CIFS en groupe de travail non joint à Active Directory), l'archivage, la suppression et une restauration `Expedited` de 3 fichiers ont fonctionné, avec un SHA-256 identique aux originaux.
- Un fichier de 51 GiB (54 760 833 024 B) a été copié de l'Access Point vers un compartiment à usage général avec `aws s3 cp` (copie multipart de 6 528 parties `UploadPartCopy` de 8 MiB) en 3 min 9 s, avec 25 Mo par l'interface réseau du client, et le SHA-256 de la copie correspondait. Cela n'est pas passé par le modèle, qui exclut les fichiers de plus de 50 GiB sauf si `allowOversize` est activé
- Sans politique d'Access Point (`NoSuchAccessPointPolicy`), l'approbation, la sélection, la copie, `HeadObject` et la suppression ont fonctionné dans le même compte avec les seuls rôles IAM de la pile (2 fichiers de 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, une fois). La politique produite par `tools/render_access_point_policy.py` n'est donc pas une exigence au sein d'un même compte, mais une restriction supplémentaire
- Une destination SnapMirror (au sein d'une SVM, politique `MirrorAllSnapshots`, volume DP). Après la suppression de 3 fichiers par le modèle, la destination les avait encore jusqu'à la mise à jour suivante. Les recopier avec `cp -p` via NFS a conservé le propriétaire, le mode et le mtime, avec un SHA-256 identique. Après une mise à jour, le système de fichiers actif de la destination n'avait plus un fichier supprimé ; l'instantané SnapMirror précédent l'avait encore et le plus récent non. Avec `MirrorAllSnapshots`, un fichier supprimé ne reste donc sur la destination que jusqu'à la mise à jour d'après la prochaine, sauf si un instantané qui le contient est conservé (un vault ou un instantané conservé sur la source). Les politiques de rétention n'ont pas été essayées (une fois)
- Une SVM jointe à Active Directory (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` sur "Domain Admins", avec l'unité d'organisation intermédiaire, volume de style NTFS, utilisateur de l'Access Point un utilisateur de domaine) : l'archivage, l'approbation, la suppression et une restauration `Expedited` de 3 fichiers ont fonctionné et se sont terminés en `RESTORE_VERIFIED`, avec un SHA-256 identique. Les contrôleurs de domaine rendus injoignables (toutes les règles entrantes du groupe de sécurité des contrôleurs de l'annuaire révoquées), les opérations ont continué à fonctionner environ 3 à 5 minutes. Ensuite, `ListObjectsV2`, `GetObject` et `PutObject` sur cet Access Point ont échoué avec `InvalidBucketState` ("The request is not valid for the current state of the bucket"), et non `AccessDenied`, et `HeadBucket` a alterné entre succès et `409 Conflict`. Un Access Point d'une SVM du même système de fichiers non jointe à AD a continué à fonctionner (témoin). Après le rétablissement des règles, les opérations ont repris en 5 minutes. Observé deux fois dans une session (ONTAP 9.19.1P4D1)
- Avec `allowOversize: true`, un fichier de 51 GiB (54 760 833 024 B) est passé par le modèle (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). Fargate l'a sélectionné, haché et copié, et 13 minutes se sont écoulées entre le début et la demande d'approbation. Le SHA-256 du registre était identique au SHA-256 calculé via NFS, l'objet d'archive avait la même longueur et un CRC64NVME, et après approbation il était `DELETED` (une fois). La restauration de ce fichier est encore en cours de mesure et n'a pas encore de résultat
### Points non vérifiés
- Nouvelle tentative sur un HTTP 503 `SlowDown` de S3 (aucun dans les exécutions). `SlowDown` n'est pas un type d'erreur du modèle de service S3, et les deux erreurs non modélisées vues en exécution réelle (409 pour une demande de restauration répétée, 412 pour une précondition non remplie) sont toutes deux arrivées en `S3.S3Exception`. Les tâches SDK S3 réessaient donc `S3.S3Exception` à côté de `S3.SlowDownException` (un 412 est aussi réessayé jusqu'à 3 fois avant que le fichier passe à `CHANGED`). Catégorie du motif : techniquement difficile (on ne peut pas le provoquer volontairement)
- Limitation de débit de `kms:Verify`. Catégorie du motif : techniquement difficile (il faut un débit de requêtes supérieur au quota KMS)
- Restauration d'objets S3 Glacier Deep Archive par le modèle et restauration de fichiers de plus de 50 GiB par le modèle. Catégorie du motif : temps (la mesure est en cours)
- Clients Windows via SMB. Catégorie du motif : hors périmètre (ce modèle n'utilise pas SMB)
- Canaux d'approbation autres que SNS et Parameter Store. Catégorie du motif : hors périmètre (le modèle ne les implémente pas)
### Fenêtre d'écriture restante avant la suppression
Une fenêtre d'écriture subsiste dans la vérification avant suppression. Le `DeleteObject` de l'Access Point ne prend pas en charge la suppression conditionnelle : une écriture survenue entre la vérification par `HeadObject` et la suppression n'est donc pas détectée. La fenêtre correspond à un aller-retour d'appel d'API.
## Déroulement
### Archivage
`olderThanDays` est obligatoire. `dryRun` vaut `true` par défaut. Une exécution avec `dryRun=false` demande l'ARN du principal qui lance l'exécution dans `requestedBy` lorsque `RequireSeparateApprover=true` (par défaut).
| Étape | Traitement | Implémentation |
|---|---|---|
| 1. Sélectionner | `MTIME` : `LastModified` du `ListObjectsV2` de l'Access Point. `ATIME` : `accessed_time` de l'API REST d'ONTAP (Lambda dans le VPC). Appliquer les exclusions (tableau ci-dessous) | `select`, `ontap_rest` |
| 2. Enregistrer | Taille, ETag, SHA-256, CRC64NVME et, si disponibles, uid, gid, mode, mtime, atime, dans le registre. Lambda jusqu'à 5 GiB, Fargate au-delà | `record`, tâche Fargate |
| 3. Copier | Jusqu'à 5 GiB : `copyObject` par intégration SDK (`SHA256`, l'ETag du registre comme `CopySourceIfMatch`). Au-delà : copie multipart par Fargate (`CRC64NVME`) | Step Functions, Fargate |
| 4. Vérifier | Comparer la taille et la somme de contrôle du `HeadObject` du compartiment (`ChecksumMode=ENABLED`) avec le registre. Une différence reste `MISMATCH` et le fichier est exclu de la suppression | `ledger` |
| 5. Deuxième copie (facultative) | Copier de l'Access Point vers un autre compartiment de la même région et vérifier de la même façon. Une différence retire le fichier de la suppression | Step Functions, `ledger` |
| 6. Approuver | Écrire la liste des fichiers concordants dans `manifests/<runId>.json`, notifier par SNS et attendre avec `waitForTaskToken`. La notification le précise lorsqu'il n'existe qu'une seule copie et lorsque des fichiers ne peuvent pas être restaurés | `approval` |
| 7. Consigner l'approbation | Seulement si `dryRun=false`. Refuser lorsque la personne qui approuve est celle qui a lancé l'exécution. Sinon, faire passer chaque fichier de la liste de `VERIFIED` à `APPROVED` dans le registre et écrire `manifests/<runId>-approval.json` | `approval` |
| 8. Supprimer | Seulement les fichiers que le registre indique comme `APPROVED`. Vérifier l'ETag et la taille pour chaque fichier ; `DeleteObject` s'ils sont identiques, sinon conserver comme `CHANGED` | `delete` |
| 9. Consigner | `manifests/<runId>-result.json` et métriques EMF (nombres, octets, exclusions). `COMPLETED_WITH_ERRORS` lorsqu'il reste des éléments `DELETING` ou `APPROVED` | `summarize` |
Avec `dryRun=true`, l'exécution va quand même jusqu'à l'étape 6. Les copies sont faites et le stockage de la classe d'archive est facturé (avec une durée de stockage minimale). Pour un essai, utilisez un `maxFiles` faible. Rien n'est supprimé.
Les statuts du registre progressent dans l'ordre `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED`, avec les sorties latérales `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE` et `RESTORE_MISMATCH`. Seuls les fichiers `APPROVED` (et, lorsqu'une deuxième copie est exigée, dont la deuxième copie est aussi vérifiée) peuvent être supprimés.

Un `runId` déjà utilisé est une erreur d'entrée. Pour poursuivre une exécution interrompue, indiquez le même `runId` avec `"resume": true` (voir « Reprise après une suppression interrompue » plus bas). La clé d'archive contient le `runId` : une exécution à blanc et une exécution réelle, ou un nouvel archivage après une réécriture, n'écrasent donc pas les objets les uns des autres. Sans versionnement, un écrasement supprime l'objet précédent, ce qui peut entraîner des frais de suppression anticipée dans les classes à durée de stockage minimale.

Ce que la sélection laisse de côté :

| Condition | Par défaut | Raison |
|---|---|---|
| Au-delà de 50 GiB | Exclu et consigné comme `SKIPPED_TOO_LARGE` dans le registre. `allowOversize: true` les inclut | La page officielle ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), lue le 2026-11-26) indique "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". Une restauration écrit par l'Access Point : ce modèle ne peut donc pas y restaurer un fichier plus grand (il peut être téléchargé directement depuis le compartiment) [E-021] |
| En dessous de `MinFileSizeBytes` | 131 072 octets (128 KiB). Le `minSizeBytes` de l'entrée le modifie | Selon [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (lu le 2026-11-26), S3 Standard-IA et S3 Glacier Instant Retrieval facturent au moins 128 KB par objet, et S3 Glacier Flexible Retrieval et S3 Glacier Deep Archive ajoutent 40 KB de métadonnées par objet (32 KB au tarif de cette classe, 8 KB au tarif de S3 Standard). Pour de petits fichiers, cela dépasse les données elles-mêmes |
| `ExcludePatterns` (globs), `ExcludePrefixes` | `ExcludePatterns` : la liste ci-dessous ; `ExcludePrefixes` : vide | Les valeurs de la pile s'appliquent toujours ; `excludePatterns` et `excludePrefixes` de l'entrée ne peuvent qu'en ajouter. Placez-y les préfixes sous conservation légale |

Excluez toujours les fichiers de données des tables Iceberg, Delta ou Hive, les fichiers d'une base de données en fonctionnement et les images disque de machines virtuelles (`*.vmdk`, `*.vhd`, `*.qcow2` et similaires). Le modèle déplace les fichiers un par un et ne sait rien des métadonnées de table ni du processus qui tient un fichier ouvert. Nettoyez une table avec ses propres fonctions (détacher des partitions, faire expirer des snapshots) et ne visez que les chemins restants. Savoir si des données sont sous conservation légale est une décision de votre service juridique ; le modèle ne la prend pas.
La valeur par défaut de `ExcludePatterns` est un point de départ, pas une liste complète ; elle nomme des types de fichiers qui causent couramment des dégâts réels. Les images disque de machines virtuelles (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) sont écrites en continu tant que la machine est ouverte : une copie fichier par fichier est une copie cassée. Les fichiers de données et de journal des bases (`*.mdf`, `*.ndf`, `*.ldf` de SQL Server ; `*.ibd` de MySQL InnoDB ; `*.dbf` d'Oracle) sont ouverts et écrits par la base. Les répertoires de métadonnées des formats de table (`_delta_log/` de Delta, `.hoodie/` de Hudi, `metadata/` d'Iceberg) listent les fichiers de données : ne déplacer que les fichiers de données casse la table. La comparaison est sensible à la casse (`*.VMDK` ne correspond pas). Un répertoire nommé `metadata/` qui n'est pas une table Iceberg est aussi exclu. Les fichiers de données de table comme `*.parquet` ne sont pas dans la valeur par défaut ; ajoutez les motifs adaptés à votre volume. Ne mettez le paramètre à vide que si le volume ne contient rien de tel.
### Restauration
L'entrée est `runId` et exactement l'un de `keys` ou `prefix`. On peut indiquer `tier` (`Bulk` par défaut) et `days` (7 par défaut).
1. Sélectionner dans le registre les fichiers `DELETED`. Les fichiers `DELETING` et `CHANGED` sont aussi sélectionnés lorsque le compartiment d'archive en contient la copie (ce qui permet de restaurer les éléments laissés par une suppression interrompue)
2. Si l'Access Point contient déjà la même clé, la consigner comme `EXISTS` et ne pas écraser
3. Demander `RestoreObject` pour les objets de S3 Glacier Flexible Retrieval et de S3 Glacier Deep Archive (inutile pour S3 Glacier Instant Retrieval)
4. L'achèvement est interrogé par sondage : toutes les `RestorePollMinutes`, l'en-tête `Restore` de `HeadObject` est lu, et l'attente s'arrête à `RestoreMaxWaitHours`. L'événement EventBridge `Object Restore Completed` n'est pas utilisé ; les notifications EventBridge sont activées sur le compartiment, ce qui permet de changer plus tard
5. `CopyObject` du compartiment vers l'Access Point (Fargate au-delà de 5 GiB). Le registre indique `RESTORED`
6. Relire le fichier restauré par l'Access Point, calculer son hachage et le comparer avec le SHA-256, le CRC64NVME et la taille du registre (Fargate au-delà de 5 GiB). Une concordance donne `RESTORE_VERIFIED`, une différence `RESTORE_MISMATCH`
7. Écrire le script de réapplication des attributs `manifests/<runId>-reapply.sh`, uniquement pour les fichiers `RESTORE_VERIFIED`

Un fichier restauré avait pour propriétaire 0:1, pour mode 644, et une date de modification égale à l'heure de la restauration (vérifié dans l'environnement ci-dessus). Les valeurs d'origine ne sont pas restaurées par `CopyObject`.
Un fichier `RESTORE_MISMATCH` n'est pas sélectionné par défaut pour la restauration : sa copie sur l'Access Point ne correspondait pas au registre, et la sélectionner la laisserait en `EXISTS`. Pour le refaire, ajoutez `"retryMismatched": true` (booléen JSON) à l'entrée de restauration. Seuls alors les éléments que le registre de ce `runId` indique actuellement en `RESTORE_MISMATCH` sont sélectionnés, et la copie non conforme de l'Access Point est écrasée par celle du compartiment. Les éléments d'un autre statut n'écrasent jamais un fichier existant, avec ou sans l'option. Après l'écrasement, la même relecture aboutit à `RESTORE_VERIFIED` ou `RESTORE_MISMATCH`.

Attentes de restauration par niveau (S3 Glacier Flexible Retrieval, 2 fichiers de 256 KiB par exécution, `MapConcurrency=1`) : avec `Standard`, le premier fichier a été restauré 3 h 10 min après la demande et le second 6 h 17 min après. Avec `Bulk`, le premier fichier a été restauré 5 h 28 min après la demande et le second 10 h 54 min après. La machine d'états de restauration demande et attend la restauration de chaque fichier dans le Map avec `MaxConcurrency` = `MapConcurrency`. Avec la valeur par défaut 1, la demande du second fichier n'est envoyée qu'une fois le premier restauré : une exécution de N fichiers dure environ N fois le temps de restauration. Tant que cela ne change pas, augmentez `MapConcurrency` pour les restaurations de niveaux lents. Cette valeur fixe aussi le parallélisme de la copie lors de l'archivage.
### Reprise après une suppression interrompue
Une fonction Lambda qui s'arrête en pleine suppression ou qui a épuisé ses nouvelles tentatives peut laisser des éléments `DELETING` ou `APPROVED` dans le registre. Le résultat l'indique par `COMPLETED_WITH_ERRORS`, `stuckDeleting` et `notDeleted`, et `FilesStuckDeletingAlarm` se déclenche. Démarrer la machine d'états d'archivage avec le même `runId` et `"resume": true` exécute `reconcile`, qui règle les éléments comme ci-dessous, puis demande une nouvelle approbation pour les fichiers restants.
| Registre | Access Point | Résultat |
|---|---|---|
| `DELETING` | Pas de fichier | `DELETED` (la suppression avait eu lieu ; `reconciled: true`) |
| `DELETING`, `APPROVED` | Fichier présent, ETag et taille identiques au registre | Retour à `VERIFIED` ; la suppression demande une nouvelle approbation |
| `DELETING`, `APPROVED` | Fichier présent, différent du registre | `CHANGED` |
| L'un ou l'autre | L'exécution qui détient l'élément est encore en cours | Laissé tel quel |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
Lorsqu'un élément resté `DELETING` doit être récupéré, la machine d'états de restauration le restaure à partir de la copie du compartiment d'archive.
## Approbation
La notification d'approbation ne contient pas le jeton. Le jeton se trouve dans un SecureString d'AWS Systems Manager Parameter Store (`/<stack>/approvals/<runId>`). La personne qui approuve doit avoir l'autorisation de lire ce paramètre ainsi que d'appeler `states:SendTaskSuccess`.
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# Reject:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
Après l'approbation, la fonction `approval` compare `approver` avec le `requestedBy` de l'entrée de démarrage (`RequireSeparateApprover=true`, par défaut). Le même principal termine l'exécution en `APPROVAL_REFUSED`, sans rien marquer `APPROVED`. L'ARN d'un rôle et l'ARN d'une session de ce rôle comptent comme le même principal. Sinon, chaque fichier de la liste passe à `APPROVED` dans le registre avec `approvedBy`, `approvedAt` et l'ARN de l'exécution. La fonction `delete` ne supprime que les fichiers qui portent cet enregistrement ; l'appeler directement ne supprime rien de ce qui n'en a pas.

`approver` et `requestedBy` sont tous deux déclarés par les appelants. Le `deletedBy` du registre est repris de son `approvedBy`. Les principaux qui ont réellement lancé et approuvé figurent dans les événements `StartExecution` et `SendTaskSuccess` de CloudTrail. Pour garantir la séparation des tâches par principal, séparez dans IAM les rôles qui lancent et ceux qui approuvent. La comparaison entre celui qui lance et celui qui approuve compare deux valeurs déclarées. Elle n'impose pas qu'un autre principal ait approuvé, et ce document ne prétend pas qu'elle l'impose. Le contrôle a posteriori est le `userIdentity` de CloudTrail : rapprochez les principaux qui ont exécuté `StartExecution` et `SendTaskSuccess`.
### Validité de l'approbation et jeton de tâche
La fonction `delete` ne supprime que les éléments dont le statut du registre est `APPROVED`, dont `approvalExecutionArn` est celui de l'exécution en cours et dont `approvedAt` date de moins de `ApprovalValidityHours` (24 heures par défaut). Si une exécution est arrêtée après l'approbation, les éléments `APPROVED` restent, mais ils ne correspondent pas au `claim` d'une autre exécution : appeler directement la fonction `delete` renvoie `NOT_APPROVED`. Une approbation plus ancienne que la fenêtre est refusée de la même façon. `reconcile` remet les éléments restants à `VERIFIED`. Un `claim` qui est l'ARN de l'exécution arrêtée elle-même (le registre le montre) est refusé aussi, sauf si cette exécution est `RUNNING`. L'appel est aussi refusé lorsque l'état de l'exécution ne peut pas être lu.

Le jeton de tâche est supprimé quand l'approbation est acceptée (fonction `approval`), quand l'approbation par le même principal que celui qui a lancé est refusée, et après un rejet, un délai dépassé ou une exécution en échec (`summarize`). Un jeton laissé par une exécution qui n'a pas atteint `summarize` est supprimé par `watchdog` une fois plus ancien que le délai d'approbation plus une heure. Le jeton est chiffré avec la clé KMS gérée par le client de la pile (sortie `ApprovalTokenKeyArn`) : le lire exige `ssm:GetParameter` et `kms:Decrypt` sur cette clé.

Exemple de politique IAM pour le rôle d'approbation. IAM ne permet pas de limiter `states:SendTaskSuccess` et `states:SendTaskFailure` à une ressource ([référence d'autorisation Step Functions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), consultée le 2026-11-26) [E-024] ; on ne peut donc pas les restreindre aux exécutions de cette machine d'états. Qui détient le jeton peut répondre à cette exécution : ce que l'on peut restreindre, c'est le chemin qui mène au jeton. N'accordez pas `StartExecution` à ce rôle.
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
## Détection de falsification des enregistrements d'approbation
Le ledger et les manifestes sont des données ordinaires : une entité qui peut écrire dans la table ou le bucket peut modifier qui a approuvé une exécution ou quelle somme de contrôle porte un fichier, et la fonction `delete` agirait selon la modification. Avec `ApprovalSigning=true` (valeur par défaut), chaque approbation acceptée est signée avec une clé asymétrique AWS KMS et chaînée à la signature précédente, et `delete` vérifie la signature avant de supprimer. La conception prolonge deux mécanismes publiés : la [validation de l'intégrité des fichiers journaux CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) signe un fichier de condensé horaire dont la signature couvre celle du condensé précédent ([validation personnalisée](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)), et, avec la [signature asymétrique AWS KMS](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/), la politique de clé décide qui peut signer et chaque appel à [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) est journalisé dans CloudTrail. Le dispositif détecte une modification sans l'empêcher, et le modèle n'utilise ni S3 Object Lock ni aucun autre paramètre de rétention.
### Ce qui est signé, qui signe et qui vérifie
Quand la fonction `approval` accepte une approbation (après le contrôle de l'approbateur, avant qu'un élément passe à `APPROVED`), elle construit une charge JSON canonique (clés triées, sans espaces, UTF-8, sans nombres à virgule flottante) et signe son SHA-256 avec la clé de la pile (`ECC_NIST_P256`, `ECDSA_SHA_256`). La charge contient `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (la valeur écrite dans le ledger), `manifestKey`, `manifestSha256` (SHA-256 de l'objet manifeste tel que stocké), `items` (key, size, ETag, sha256 et crc64nvme tels que le ledger les contient, triés par key) et `prevSignature`. L'enregistrement `manifests/<runId>-approval-signed.json` contient la charge, `payloadSha256`, la `signature` en base64, `keyId` et `signingAlgorithm`. Chaque élément approuvé du ledger reçoit `approvalSigKey` et `approvalPayloadSha256`.
`prevSignature` est la signature de la tête de chaîne, l'élément `#CHAIN`/`head` du ledger. La tête avance par une écriture conditionnelle qui exige la signature précédente : deux approbations simultanées ne peuvent donc pas prolonger le même prédécesseur. La perdante lit la nouvelle tête et signe de nouveau, jusqu'à 10 fois, puis l'approbation échoue et rien ne passe à `APPROVED`. Une nouvelle tentative de la même approbation (Step Functions relance la tâche) réutilise l'enregistrement écrit par la première. Un `runId` qui a déjà un enregistrement d'une autre exécution ou d'un autre approbateur est refusé.
| Opération | Qui | Application |
|---|---|---|
| `kms:Sign` | Le rôle de la fonction `approval` uniquement | Politique de clé. L'instruction de la racine du compte énumère uniquement des actions d'administration et pas `kms:Sign` : une politique IAM ne peut donc accorder la signature à personne d'autre |
| `kms:Verify`, `kms:GetPublicKey` | Le rôle de la fonction `delete` et, si défini, `AuditPrincipalArn` | Politique de clé et mêmes autorisations dans les politiques IAM des rôles |
| Administration de la clé | La racine du compte (modification de la politique de clé, planification de la suppression) | CloudTrail journalise `PutKeyPolicy` et `ScheduleKeyDeletion` |
Avant `DeleteObject` (après les contrôles de claim et de validité), la fonction `delete` lit l'enregistrement que nomme l'élément, recalcule le condensé à partir de `payload`, appelle `kms:Verify` avec l'identifiant de clé de la pile (et non le `keyId` du fichier, qui peut être modifié), puis compare l'élément du ledger avec l'entrée signée : `approvedBy`, `approvedAt`, l'ARN de l'exécution, `requestedBy`, taille, ETag et somme de contrôle. Un enregistrement absent, un `kms:Verify` en échec ou injoignable, ou toute différence renvoie `NOT_APPROVED` avec le statut `approval signature invalid`, et rien n'est supprimé. Avec `ApprovalSigning=false`, aucune clé n'est créée et les deux fonctions se comportent comme avant.
Coût : une clé KMS asymétrique, une requête `Sign` par approbation et une requête `Verify` par fichier que `delete` doit supprimer (l'enregistrement vérifié est mis en cache au sein d'une invocation, et une invocation traite un fichier). Aucun prix n'est donné ici ; prenez-le sur la [page de tarification d'AWS KMS](https://aws.amazon.com/kms/pricing/) pour votre région et la date. Ce qui a été confirmé sur AWS figure dans [Résultats sur AWS](#résultats-sur-aws).
### Exécution de l'outil d'audit
`tools/verify_approval_chain.py` liste tous les `*-approval-signed.json`, les trie par `approvedAt`, vérifie chaque signature, contrôle que chaque `prevSignature` est égale à la signature de l'enregistrement précédent et que la dernière signature est égale à la tête de chaîne du ledger, puis recalcule `manifestSha256` à partir du manifeste stocké actuellement. Il affiche une ligne `OK` ou `BREAK` par enregistrement et se termine avec le code 1 en cas de rupture. Il exige `s3:GetObject` et `s3:ListBucket` sur le bucket d'archive, `dynamodb:GetItem` sur le ledger et `kms:Verify` (inutile avec `--offline-public-key`).
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### Rapprochement avec CloudTrail
La signature couvre le ledger et le manifeste, pas les personnes. Ces contrôles relient les enregistrements à ce que CloudTrail a vu :
1. Utilisez un trail qui journalise l'événement de gestion `SendTaskSuccess` et les événements de données S3 de l'Access Point, avec la validation de l'intégrité des fichiers journaux activée.
2. Exécutez régulièrement `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`.
3. Comparez `approvedBy` du ledger à la `userIdentity` de l'événement `SendTaskSuccess` de la même exécution.
4. Comparez le nombre d'éléments `DELETED` aux événements `DeleteObject` du rôle de la fonction `delete`, et les événements `kms:Sign` du rôle de la fonction `approval` au nombre d'enregistrements signés.
### Ce qui reste non détecté
- Une entité qui peut endosser le rôle de la fonction `approval` peut appeler `kms:Sign` et signer un nouvel enregistrement valide.
- La suppression du compte entier retire ensemble les enregistrements, le ledger et la clé.
- Une modification est trouvée à l'appel suivant de `delete` pour ce fichier ou à l'audit suivant, pas au moment où elle a lieu.
- `approver` et `requestedBy` sont des valeurs déclarées par les appelants ; la signature les fige sans les prouver.
- Si l'élément de tête de la chaîne du registre est supprimé, l'approbation suivante est acceptée et ses fichiers sont supprimés, car la fonction `delete` ne vérifie pas la continuité de la chaîne. Cet enregistrement a un `prevSignature` vide, et seul l'outil d'audit signale `BREAK`
### Résultats sur AWS
Environnement : ap-northeast-1, 2026-11-29, une pile avec `ApprovalSigning=true`, exécutions de 2 ou 3 fichiers de 256 KiB chacun, classe d'archivage S3 Glacier Flexible Retrieval, FSx for ONTAP S3 Access Points sur un volume NFS. Pour les cas refusés, la fonction `delete` a été appelée directement pendant que l'exécution qui avait approuvé tournait encore.
| Vérification | Résultat |
|---|---|
| Exécution normale | Enregistrement signé écrit. `aws kms verify --message-type DIGEST` sur son `payloadSha256` a renvoyé `SignatureValid: true` ; un condensé entièrement nul a renvoyé `KMSInvalidSignatureException` |
| `approvedBy` du registre modifié après l'approbation | `NOT_APPROVED` (`approval signature invalid`) ; le fichier est resté sur le volume |
| Taille d'un élément de l'enregistrement signé augmentée de 1 | Même refus ; le fichier est resté |
| Enregistrement signé supprimé | Même refus. Après remise en place de l'enregistrement, le même fichier a été supprimé |
| Outil d'audit, `--key-id` et `--offline-public-key` | `OK` pour une chaîne de 6 enregistrements. Avec l'enregistrement du milieu modifié : `BREAK` (`payloadSha256 does not match the payload`) et code de sortie 1 ; les voisins `OK` |
| CloudTrail | 6 événements `SendTaskSuccess`, tous de l'approbateur, concordant avec `approvedBy`. 6 événements `kms:Sign` du rôle de la fonction `approval` pour 6 enregistrements signés. 8 événements de données `DeleteObject` du rôle de la fonction `delete` pour les 8 éléments `DELETED`, aucun pour les fichiers refusés. `validate-logs` a déclaré valides les fichiers de condensé et de journal du journal de suivi des événements de données |
| Enregistrement signé d'une exécution remplacé par une copie de l'enregistrement valide d'une autre exécution | L'outil d'audit a signalé `BREAK` (`prevSignature` n'est pas la signature de l'enregistrement précédent ; la tête de chaîne diffère) et le code de sortie 1. La restauration de la version précédente de l'objet l'a ramené à `OK` |
| Élément de tête de la chaîne du registre supprimé | L'outil d'audit a signalé `BREAK` (pas d'élément de tête de chaîne) et le code de sortie 1 |
| Approbation suivante après cette suppression | Acceptée, et ses fichiers ont été supprimés (la fonction `delete` ne vérifie pas la continuité de la chaîne). L'enregistrement avait un `prevSignature` vide et l'outil d'audit a signalé `BREAK` pour lui |
Les événements `kms:Sign` et `SendTaskSuccess` ont été lus dans l'historique des événements CloudTrail, car le journal de suivi des événements de gestion de ce compte avait la validation d'intégrité des fichiers journaux désactivée. L'étape 1 du rapprochement exige qu'elle soit activée.
Couvert seulement par les tests unitaires (moto) : modifications de `approvedAt`, de la taille, de l'ETag ou de la somme de contrôle dans le registre, une signature faite avec une autre clé, `kms:Verify` en échec ou injoignable, `ApprovalSigning=false`, des approbations simultanées et un enregistrement du milieu ou le dernier retiré. Non testé : la limitation de `kms:Verify` et les exécutions de plus de 3 fichiers. Les trois dernières lignes du tableau ci-dessus ont été vérifiées du 2026-11-29 au 2026-11-30 (UTC) dans le même environnement.
## Réapplication des attributs
À la fin d'une restauration, `manifests/<runId>-reapply.sh` est écrit. Exécutez-le en tant que root sur un hôte qui monte le volume en NFS.
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
Le script ne contient que `chown`, `chmod` et `touch -d`. Les valeurs du registre sont contrôlées selon des formats stricts, et chaque clé devient un seul mot du shell grâce au guillemetage. Une valeur qui ne correspond pas devient un commentaire et n'est pas exécutée. On n'a pas vérifié si l'API REST d'ONTAP peut définir le propriétaire, le groupe, le mode et la date de modification ; cette voie n'est donc pas implémentée.
## Déploiement
### Prérequis
- L'alias et l'ARN de l'Access Point (IAM exige les deux formes ; une politique avec l'alias seul peut se déployer et être refusée à l'exécution)
- Une politique d'Access Point. Cette pile ne crée pas l'Access Point (elle reçoit un Access Point existant en paramètre) et ne gère pas sa politique ; attachez-la après le déploiement comme indiqué ci-dessous. Même sans elle, cela a fonctionné dans le même compte avec les seuls rôles IAM de la pile (voir « Comportements confirmés lors des exécutions de bout en bout »). La politique est une restriction supplémentaire ; attachez-la pour appliquer le moindre privilège
- Un nom pour le compartiment d'archive (la pile le crée : `DeletionPolicy: Retain`, Block Public Access, SSE-S3 par défaut, KMS facultatif, notifications EventBridge activées, TLS obligatoire)
- Seulement pour `selection=ATIME` et la capture des attributs : un VPC, des sous-réseaux, le secret contenant les identifiants ONTAP, le point de terminaison de gestion, l'UUID du volume et `OntapVerifySsl`. Le certificat du point de terminaison de gestion de FSx for ONTAP n'est pas signé par une autorité publique ; la valeur par défaut est donc `false` (pas de vérification). Dans ce mode, les identifiants ONTAP sont envoyés sur une connexion dont l'homologue n'est pas authentifié (le chemin reste dans le VPC). Avec `true`, la vérification échoue et l'exécution s'arrête à la sélection (observé sur un système réel). La fonction Lambda du VPC a besoin d'une route vers Secrets Manager et S3 (points de terminaison de VPC ou NAT)
- Seulement pour les fichiers de plus de 5 GiB : une image dans ECR. L'Access Point est d'origine Internet : les sous-réseaux de Fargate ont donc besoin d'une passerelle NAT ou d'une adresse IP publique
- Un abonnement de notification confirmé. Un abonnement e-mail SNS ne fait rien tant que le destinataire n'a pas cliqué sur le lien de confirmation ; sans cela, personne ne voit la demande d'approbation
### Étapes
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # replace every <PLACEHOLDER>
sam build && sam deploy
```
Après le déploiement, attachez la politique de l'Access Point. Le script génère, à partir des ARN de rôles des sorties de la pile, une politique qui accorde `s3:DeleteObject` au seul rôle de la fonction `delete` et `s3:PutObject` aux seuls rôles de restauration.
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # no PendingConfirmation left
```
Si l'Access Point a déjà une politique, cette commande la remplace ; fusionnez d'abord les instructions existantes.
Pour utiliser Fargate, construisez l'image depuis la racine du dépôt, poussez-la dans votre propre dépôt ECR et indiquez-la dans `FargateImageUri`.
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
Lancez d'abord avec une entrée qui omet `dryRun` (donc `true`).
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
Pour supprimer, passez `"dryRun": false` sous forme de booléen JSON et indiquez le principal qui lance l'exécution dans `requestedBy`. La chaîne `"false"` est une erreur d'entrée et rien n'est supprimé.
## Structure du répertoire
```
archive-verify-delete/
├── template.yaml                # SAM: bucket, ledger, 9 Lambda functions, 2 state machines, Fargate (optional), alarms
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog}/handler.py
├── statemachine/{archive,restore}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```
La logique métier (sommes de contrôle, validation des entrées, registre, vérification après restauration) se trouve dans [`shared/archive_verify/`](../../../shared/archive_verify/) et est testée dans `shared/tests/`. Les lectures et écritures vers l'Access Point passent par `shared/s3ap_helper.py`.
## Tests locaux
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
Pour confirmer qu'une décision de suppression défaillante est détectée, `test_does_not_delete_when_etag_changed` et `test_does_not_delete_when_size_differs_but_etag_equal` ont été exécutés une fois contre un bouchon dont la comparaison d'ETag était retirée ; les deux ont échoué avec `assert 'DELETED' == 'CHANGED'`. Le contrôle de l'enregistrement d'approbation et l'exclusion à 50 GiB ont été écrits en commençant par les tests et exécutés une fois contre le code précédent, avec les échecs `assert 'DELETED' != 'DELETED'` et `KeyError: 'skippedTooLarge'`, avant d'être implémentés.
## Success Metrics
### Outcome
Déplacer les fichiers rarement lus vers des classes de stockage S3 Glacier après vérification et approbation humaine, réduire l'occupation du volume, et pouvoir retrouver et restaurer les fichiers déplacés à partir du registre.
### Metrics
Les cibles sont fixées par l'exploitant. Aucun chiffre n'est donné ici.
| Catégorie | Indicateur | Définition |
|---|---|---|
| Business Outcome | Capacité libérée | Différence d'occupation du volume avant et après l'exécution (une fois les snapshots nettoyés). `bytesDeleted` (`-result.json`) est la taille totale des fichiers supprimés, pas l'espace libéré : tant que des snapshots subsistent, l'occupation du volume ne baisse pas, et pour des données compressées ou dédupliquées l'espace libéré est inférieur à la taille logique |
| Business Outcome | Économie mensuelle de stockage attendue | (Go déplacés hors du pool de capacité × écart de prix) − (stockage de la classe d'archive, surcoût par objet, frais de récupération). Prix : voir « Estimation des coûts » ci-dessous |
| Technical KPI | Taux de concordance de la vérification | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Fichiers non supprimés | Total de `CHANGED`, `MISMATCH` et `FAILED` |
| Technical KPI | Taux de concordance de la vérification après restauration | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Fichiers supprimés sans approbation | Doit être 0. Compter les `DELETED` dont `approvedBy` ou `approvedAt` est vide |
| Cost KPI | Par exécution : Lambda, Fargate, DynamoDB, requêtes S3, transitions d'état et stockage de la classe d'archive | Estimer avec la formule de « Estimation des coûts » à partir d'une exécution `dryRun=true` mesurée avec un `maxFiles` faible |
| Go / No-Go | Technique : dans une exécution sur un environnement réel, tous les fichiers copiés passent à `VERIFIED`, un `CHANGED` créé volontairement n'est pas supprimé, une auto-approbation par la personne qui a lancé l'exécution est refusée, les fichiers restaurés sont `RESTORE_VERIFIED`. Métier : l'économie attendue dépasse le coût d'exploitation (effort d'approbation, traitement des demandes de restauration) ; le point d'entrée et le délai de réponse visé pour les demandes de restauration (y compris le temps de restauration de la classe) sont décidés ; les utilisateurs ont été informés | Ne pas utiliser `dryRun=false` sur un volume de production tant que tout cela n'est pas rempli. Désignez d'abord qui décide de chaque point (propriétaire des données, approbateur, responsable de l'exploitation) |

La préparation d'un PoC et les vérifications avant la production se trouvent dans la [liste de vérification avant mise en production](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) et dans l'[inventaire avant migration](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) du FSx for ONTAP Adoption Playbook (tous deux en japonais). Pour le PoC de ce modèle, augmenter `maxFiles` à 20, 200 puis 2 000 en relevant la durée de l'exécution parente, les transitions d'état et les secondes Fargate donne des valeurs par fichier. Un tableau de plan de PoC se trouve dans [Démarrer dans votre propre environnement](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方) du Playbook (en japonais).
### Measurement Method
Historique d'exécution et journaux de Step Functions (`/aws/vendedlogs/states/<stack>-archive` et `-restore`, sans les données d'exécution), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, métriques EMF de CloudWatch (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`), et registre.

Alarmes (toutes vers la rubrique de notification) :

| Alarme | Condition |
|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | Une exécution ou plus en échec, expirée ou interrompue en 5 minutes |
| `ApprovalPendingAlarm` | Une demande d'approbation attend depuis plus de `ApprovalAlarmHours` (24 par défaut) |
| `FilesStuckDeletingAlarm` | Une exécution s'est terminée avec des éléments `DELETING` ou `APPROVED` |
| `FilesMismatchAlarm` | Une copie archivée ne concordait pas (`MISMATCH`) |
| `RestoreMismatchAlarm` | Un fichier restauré ne concordait pas avec le registre |
La rubrique de notification est chiffrée avec une clé KMS gérée par le client. La clé gérée par AWS (`alias/aws/sns`) a une politique de clé non modifiable, et EventBridge et les alarmes CloudWatch ne peuvent publier sur une rubrique chiffrée qu'avec une clé gérée par le client qui autorise les principaux de service pour `kms:GenerateDataKey*` et `kms:Decrypt` ([Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), lu le 2026-11-26). La deuxième exécution a confirmé que les notifications d'échec d'EventBridge et les notifications d'alarme arrivent. [E-022]
## Performance Considerations
Le parallélisme par défaut s'appuie sur la seule mesure ci-dessous. Le reste relève de facteurs de conception et n'a pas été mesuré.
- Le fichier source est lu deux fois : une fois par l'Access Point pour calculer le hachage, et une fois côté serveur par `CopyObject`. Les requêtes de lecture sont facturées, et pour les données situées dans le pool de capacité, la lecture du pool de capacité l'est aussi
- Le parallélisme est `MapConcurrency` (1 par défaut, pour l'archivage et la restauration). Dans une mesure, une fonction Lambda a lu 5,3 Go (environ 4,94 GiB) par l'Access Point en 69,8 secondes, soit environ 76 Mo/s sur un seul flux, ce qui représente environ 60 % de la capacité de débit de 128 Mo/s de cet environnement. Deux flux feraient environ 152 Mo/s, au-delà de cette capacité. Chaque fichier est lu deux fois et le même volume sert vos utilisateurs : la valeur par défaut est donc 1. Les gros fichiers avec un parallélisme plus élevé sont dans le point suivant. Avec 1 000 fichiers de 256 KiB, `MapConcurrency` 10 a pris 7 min 7 s au total contre 69 min 10 s avec 1. Avant de l'augmenter, surveillez `DataReadBytes` du système de fichiers et la latence des clients pendant une exécution
- 4 fichiers de 2 GiB (`GLACIER`, un essai à blanc qui hache et copie) ont été mesurés avec une sonde NFSv3 sur le même volume qui lisait 4 KiB avec `O_DIRECT` et écrivait 4 KiB avec `O_DSYNC` toutes les 0,5 secondes (2026-12-06 UTC, `SINGLE_AZ_1` de première génération, 128 MBps, une exécution par réglage). Les deux exécutions ont lu 16 GiB, car chaque fichier est lu deux fois. Avec `MapConcurrency` 4, la phase de hachage et de copie s'est terminée en 1 min 19 s, les lectures du système de fichiers ont atteint environ 286 MB/s pendant la minute la plus chargée, `NetworkThroughputUtilization` est montée à 113 % et le CPU à 43 %. La latence de lecture de la sonde est montée à p90 6,0 ms, p99 554 ms et un maximum de 575 ms (p50 au repos 0,9 ms) ; le p99 d'écriture était de 8,3 ms. Avec `MapConcurrency` 1, la phase a pris 4 min 30 s, les lectures étaient d'environ 72 MB/s, l'utilisation a atteint 58 % et le CPU 18 %, et le p99 de lecture de la sonde était de 2,7 ms pour un maximum de 4,3 ms. Avec de gros fichiers sur un système de fichiers de 128 MBps, passer `MapConcurrency` au-dessus de 1 peut donner aux autres clients des latences de lecture de plusieurs centaines de millisecondes. Surveillez `DataReadBytes`, `NetworkThroughputUtilization` et la latence des clients pendant une exécution
- La valeur par défaut de 5 GiB pour `LargeFileThresholdBytes` découle de la limite de `CopyObject` en une seule requête. À la vitesse ci-dessus, les 15 minutes de Lambda couvriraient environ 63 GiB, mais ce n'est qu'un point de mesure
- Le listage charge tous les résultats de `ListObjectsV2` dans la mémoire d'une seule fonction Lambda. Au-delà de quelques millions d'objets, répartissez le travail avec `prefix`
- `selection=ATIME` parcourt les répertoires en profondeur d'abord. La limite d'analyse est de 200 000 entrées (`ONTAP_SCAN_LIMIT`) ; au-delà, le résultat partiel est renvoyé
- Le temps d'attente d'une restauration dépend de la classe et de `tier`. AWS indique pour S3 Glacier Deep Archive moins de 12 heures en Standard et moins de 48 heures en Bulk. La valeur par défaut de `RestoreMaxWaitHours` est 72. Pour les classes à longue attente, un `RestorePollMinutes` plus grand réduit le nombre de transitions d'interrogation. Dans les restaurations `Standard` et `Bulk` mesurées, le premier fichier a pris 3 h 10 min et 5 h 28 min, et avec la valeur par défaut 1 de `MapConcurrency` l'attente de chaque fichier s'additionne (voir la section sur la restauration)
- Les tâches Fargate sont bornées par `FargateTimeoutSeconds` (7200 s par défaut). Chaque Task a un `TimeoutSeconds`, et une expiration est relancée
## Estimation des coûts
La facture a été lue pour les deux exécutions de 1 000 fichiers de 256 KiB (le tableau ci-dessous). Voici des valeurs d'utilisation mesurées et les conditions publiées par objet pour estimer.
Transitions d'état par fichier dans les deux exécutions (une exécution chacune) :

| Exécution | Transitions d'état par fichier | Source |
|---|---|---|
| Archivage à blanc | 17 (119 ÷ 7), 18 (72 ÷ 4) | Exécution de sept fichiers incluant 5,5 GiB ; exécution sur les exclusions et l'approbation |
| Archivage réel (suppressions comprises) | 18 (127 ÷ 7), 19,5 (78 ÷ 4) | Idem |
| Restauration (`Expedited` ; l'exécution sur les exclusions et l'approbation avec vérification) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Idem |
Les classes à longue attente ajoutent des transitions à chaque sondage.
Le nombre de requêtes des exécutions de 1 000 fichiers figure dans la section sur la consommation ci-dessus.

Facture des exécutions de 1 000 fichiers (toute la journée du 2026-11-30 UTC, ap-northeast-1, valeurs au niveau du compte issues de Cost Explorer). Il n'y avait pas de données au niveau des ressources pour S3, Lambda ni Step Functions ; ces valeurs ne sont donc pas rattachées aux deux exécutions. Les autres requêtes S3 de ce jour incluent le travail d'autres sessions et ne sont pas listées.

| Type d'utilisation | Quantité | Coût |
|---|---|---|
| Transitions d'état Step Functions | 32 975 | 0,82 USD |
| Requêtes PUT vers S3 Glacier Flexible Retrieval | 2 031 | 0,07 USD |
| Lambda | moins de 0,001 USD par type d'utilisation | moins de 0,001 USD |

Pour 1 000 fichiers, cela fait environ 0,41 USD de transitions d'état (environ 16,5 par fichier) et environ 0,035 USD de requêtes PUT vers Glacier. Le stockage et la durée minimale de stockage s'y ajoutent. Pour votre propre estimation, prenez les prix sur les pages de tarification pour votre région et votre date.
Conditions de stockage par objet ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), lu le 2026-11-26) :

| Classe | Durée de stockage minimale | Surcoût par objet, taille facturable minimale |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 jours | Taille d'objet facturable minimale de 128 KB |
| S3 Glacier Flexible Retrieval | 90 jours | 40 KB de métadonnées (32 KB au tarif de cette classe, 8 KB au tarif de S3 Standard) |
| S3 Glacier Deep Archive | 180 jours | 40 KB de métadonnées (même répartition) |
Formule : coût mensuel ≈ fichiers × transitions par fichier × prix par transition + durée de Lambda et de Fargate × prix + fichiers × (prix des requêtes `CopyObject`, `HeadObject`, `DeleteObject` et similaires) + stockage (données + fichiers × surcoût) × prix de la classe + frais de récupération lors d'une restauration. Reprenez les prix de [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) et de [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/) pour votre région et la date voulue ; aucun n'est inscrit ici.
## Governance Note
> Ce modèle fournit des orientations d'architecture technique. Il ne constitue pas un avis juridique, de conformité ou réglementaire. Consultez des professionnels qualifiés au sein de votre organisation.
- Le résultat de la vérification et l'approbation sont des signaux d'aide à la décision finale d'une personne. Aucune IA n'est utilisée
- Ce modèle ne répond pas à des exigences de conservation ou d'immutabilité. Il n'utilise ni Object Lock ni équivalent : toute personne autorisée peut supprimer
- Classification des sorties : le registre et les manifestes contiennent des chemins de fichiers, des tailles, des hachages et des attributs. Un chemin peut contenir le nom d'une personne ou un identifiant de patient ou de dossier ; les sorties portent donc par défaut `data_classification` `RESTRICTED` (« Restricted — Limited access » dans `shared/data_classification.py`). Lorsque la classification propre aux données est plus stricte, indiquez-la dans le paramètre `DataClassification`. C'est vous qui décidez de la classification. Le contenu des fichiers va dans le compartiment d'archive ; traitez-le avec la même classification que les données d'origine
- Human Review : l'approbation est exigée pour chaque exécution. Il n'y a pas d'approbation automatique fondée sur un niveau de confiance. Par défaut, rien n'est supprimé lorsque la personne qui lance l'exécution et celle qui approuve sont le même principal. La comparaison porte sur des valeurs déclarées et ne prouve pas l'identité ; le contrôle a posteriori est `userIdentity` dans CloudTrail
- IAM : seul le rôle de la fonction `delete` détient `s3:DeleteObject` sur l'Access Point, et seuls la machine d'états de restauration et le rôle de la tâche Fargate de restauration y détiennent `s3:PutObject`. La tâche Fargate d'archivage ne fait que copier et ne peut ni supprimer ni écraser les fichiers sources. Aucun principal ne peut supprimer des éléments du registre
- Audit : les approbations et les suppressions sont consignées dans le registre (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), dans `manifests/<runId>-approval.json` et dans l'historique et les journaux de Step Functions. CloudTrail n'enregistre les suppressions que si un journal de suivi a les événements de données S3 activés. Lors de la vérification du chemin d'approbation et de restauration (2026-11-28), un journal de suivi avec `resources.type` `AWS::S3::AccessPoint` a enregistré 11 événements `DeleteObject`, tous issus du rôle de la fonction `delete`
- Nombre de copies : sans deuxième copie, l'objet du compartiment d'archive est la seule copie après la suppression. La notification d'approbation le précise
## Contraintes et points non vérifiés
- Une copie directe d'un Access Point vers un compartiment d'une autre région a renvoyé `AccessDenied` (un Access Point, une fois). La deuxième copie ne vise que des compartiments de la même région
- Vérifié sur un volume de style UNIX. Une modification du contenu qui conserve la taille et le mtime n'est pas détectée par la vérification de l'ETag et de la taille (voir « Comportements confirmés lors des exécutions de bout en bout »). On n'a pas vérifié si `chown` modifie l'ETag
- La capture des attributs passe par le listage des répertoires : lire tout le répertoire parent pour un seul fichier est lent pour les grands répertoires
- Le versionnement du compartiment d'archive n'est pas Object Lock. Les versions sont conservées, mais toute personne autorisée peut aussi les supprimer
- Les fichiers de plus de 50 GiB ne sont pas sélectionnés par défaut. S'ils sont inclus avec `allowOversize: true`, ils ne peuvent pas être restaurés vers l'Access Point ; téléchargez-les depuis le compartiment
- `requestedBy` et `approver` sont des valeurs déclarées. Vérifiez la séparation par principal avec IAM et CloudTrail
## Documents associés
- [Architecture (EN)](docs/architecture.en.md)
- [Notes de compatibilité de S3 Access Points](../../../docs/s3ap-compatibility-notes.md)
- [Comparaison de 9 mécanismes de déplacement de fichiers vers des classes d'archive](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (en japonais)

---

<!-- playbook-reading:start -->
## À lire avant la mise en production

La façon de traduire en décisions de conception les contraintes qui apparaissent après le déploiement est documentée dans le [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). Un même contenu présent à deux endroits laisse survivre la copie qui a cessé d'être mise à jour.

- [Exploitation des données](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — contraintes de l'accès via un access point (tous les patterns)
- [Protection des données](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — là où se concentrent les décisions pour ce pattern
- [Construire](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — à parcourir avant la production (tous les patterns)
<!-- playbook-reading:end -->
