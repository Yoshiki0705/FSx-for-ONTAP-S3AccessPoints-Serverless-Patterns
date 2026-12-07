# archive-verify-delete: Archivierung allein mit S3-API-Aufrufen, kopieren, prüfen, nach Freigabe löschen
🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | Deutsch | [Español](README.es.md)
📚 **Dokumentation**: [Architecture (EN)](docs/architecture.en.md) | [アーキテクチャ (JA)](docs/architecture.md)
## Überblick

![Zweizeiliges Diagramm. Archivierung: Dateien des Amazon-FSx-for-NetApp-ONTAP-Volumes werden über S3 Access Points in einen S3-Bucket kopiert, geprüft und freigegeben, danach werden die Originale gelöscht. Import: Objekte eines S3-Buckets werden über S3 Access Points in das Volume kopiert, nichts wird gelöscht.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Dunkle Version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

Dieses Muster verschiebt selten gelesene Dateien eines Amazon-FSx-for-NetApp-ONTAP-Volumes (FSx for ONTAP) in S3-Glacier-Speicherklassen. Lesen, Schreiben und Löschen von Dateien erfolgen über die S3-API von S3 Access Points; dafür wird kein NFS-Mount verwendet. Zwei Dinge brauchen mehr: Die Auswahl nach dem Zeitpunkt des letzten Zugriffs (`selection=ATIME`) und die Erfassung von Attributen nutzen die ONTAP-REST-API (eine Lambda-Funktion im VPC, ONTAP-Zugangsdaten, der Verwaltungsendpunkt), und das Zurücksetzen von Eigentümer, Modus und Änderungszeit nach einer Wiederherstellung erfordert einen Host, der das Volume per NFS einhängt.
Eine Datei durchläuft die folgenden Schritte. Eine Datei, deren Bedingungen in einem Schritt nicht mehr erfüllt sind, wird vom Löschen ausgenommen.
1. Größe, ETag, SHA-256 und CRC64NVME im Ledger (einer DynamoDB-Tabelle) erfassen
2. Mit `CopyObject` unter Angabe der Speicherklasse in einen Archiv-Bucket kopieren (Schlüssel `<prefix><runId>/<original key>`)
3. Die vom Bucket zurückgegebene Prüfsumme mit dem Wert im Ledger vergleichen
4. Eine Person gibt die Liste der übereinstimmenden Dateien frei. Die Freigabe wird im Ledger als `APPROVED` festgehalten und abgelehnt, wenn der Freigebende derselbe Principal ist, der den Lauf gestartet hat (Standard; verglichen werden angegebene Werte, das ist kein Identitätsnachweis)
5. Nur Dateien, die das Ledger als `APPROVED` ausweist, werden gelöscht, nachdem geprüft wurde, dass ETag und Größe am Access Point noch denen im Ledger entsprechen

Zum Wiederherstellen sucht das Muster die Dateien im Ledger, fordert im Bucket die Wiederherstellung an, wartet auf deren Abschluss, kopiert die Dateien mit `CopyObject` zurück in den Access Point und liest dann jede wiederhergestellte Datei zurück und vergleicht sie mit SHA-256 und CRC64NVME des Ledgers.
Dieses Muster verwendet weder S3 Object Lock noch S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock oder Snapshot-Sperren, und keines davon kommt in der Vorlage vor. Es wird keine Aufbewahrungsfrist gesetzt, daher können Objekte im Archiv-Bucket von jedem mit Berechtigung gelöscht werden.
Die Annahmen dieses Musters und der Vergleich mit anderen Ansätzen stehen in [Vergleich von 9 Mechanismen zum Verschieben von Dateien in Archivklassen](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/comparison/archive-tiering-library-options.md).
## Was gemessen wurde und was nicht
| Kategorie | Inhalt |
|---|---|
| Komponenten, die einzeln je einmal in einer realen Umgebung geprüft wurden (im obigen Vergleich festgehalten; 2026-11-24 und 2026-11-26, ap-northeast-1, erste Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points ist UNIX root) | Mit `ChecksumAlgorithm=SHA256` bei `CopyObject` war `ChecksumSHA256` des Buckets `FULL_OBJECT` und gleich dem SHA-256 der Datei (bis 8 MiB). Bei einer 5,5-GiB-Multipart-Kopie wurde SHA-256 zu `COMPOSITE`, und CRC64NVME war `FULL_OBJECT` und gleich. `--copy-source-if-match` mit einem alten ETag lieferte `PreconditionFailed`. `DeleteObject` des Access Points unterstützt `If-Match` nicht. Eine SDK-Integration von Step Functions akzeptierte den Alias des Access Points als `Bucket` |
| In diesem Repository geprüft | Unit-Tests mit moto sowie Tests der Struktur von State Machine und IAM. Keine Verbindung zu AWS. Die Berechtigungen und Einstellungen im Abschnitt „Voraussetzungen für Bereitstellung und Betrieb“ unten werden durch Tests geprüft |
| Im Lauf mit sieben Dateien einschließlich 5,5 GiB je einmal geprüft (2026-11-26, gleiche Umgebung wie oben, `selection=ATIME`, `GLACIER`, 7 Dateien) | Auswahl nach `accessed_time` und Erfassung von uid, gid, mode, mtime und atime über die ONTAP-REST-API (die Wurzel ist die Volume-Wurzel, der Pfad hat keinen führenden Schrägstrich; `unix_permissions` kommt als ganze Zahl `640` zurück). `ItemReader` und `ResultWriter` der Distributed Map. Eine 5,5-GiB-Multipart-Kopie über Fargate (mit `CopySourceIfMatch`; CRC64NVME gleich dem Ledger). Hash-Berechnung einer 5,3-GB-Datei (rund 4,94 GiB) in Lambda (69,8 s, 2048 MB konfiguriert, 152 MB genutzt). Die zweite Kopie. Löschen nach Freigabe. Eine Datei, die während des Wartens auf die Freigabe über NFS überschrieben wurde, wurde `CHANGED` und nicht gelöscht. Eine abgelehnte Freigabe löschte nichts. Wiederherstellung mit `Expedited` (einschließlich der 5,5-GiB-Datei) und gleiches SHA-256 bei den 6 wiederhergestellten Dateien (die siebte der 7 Dateien war überschrieben worden und wurde weder gelöscht noch wiederhergestellt). Wiederherstellung von uid, gid, mode und mtime mit `reapply.sh` |
| Im Lauf zu Ausschlüssen und Freigabe je einmal geprüft (2026-11-26, gleiche Umgebung, `GLACIER`, zweite Kopie aktiv. Probelauf mit `selection=ATIME`, echter Lauf mit `selection=MTIME` und Attributen aus ONTAP REST. Dateien von 64 B bis 1 MiB und eine 51 GiB große Sparse-Datei) | Punkte, die der Lauf mit sieben Dateien einschließlich 5,5 GiB nicht abdeckte. Mit `maxFiles=50` lagen drei 64-B-Dateien und eine Datei mit 131.071 B unter der Mindestgröße, und eine Datei mit 131.073 B blieb in der Auswahl. `*.vmdk` und ein Legal-Hold-Präfix wurden ausgeschlossen. Die 51 GiB große Sparse-Datei wurde als `SKIPPED_TOO_LARGE` erfasst und nicht kopiert. Eine wiederverwendete `runId` und eine Eingabe für einen echten Lauf ohne `requestedBy` endeten als Eingabefehler. Eine Freigabe mit demselben ARN wie der Starter endete als `APPROVAL_REFUSED`, und nichts wurde gelöscht. Der direkte Aufruf der Funktion `delete` ohne Freigabe lieferte `NOT_APPROVED` und löschte nichts. Mit einem anderen Freigebenden wurden 3 Dateien gelöscht, und die 1 Datei, die während des Wartens neu geschrieben wurde, blieb als `CHANGED`. Nach der Wiederherstellung waren 3 Dateien `RESTORE_VERIFIED`. Alarme wurden in das mit KMS verschlüsselte Topic veröffentlicht |
| In der Prüfung des direkten Aufrufs je einmal geprüft (2026-11-26, gleiches Konto und gleicher Access Point, `selection=MTIME`, `GLACIER`, ohne Fargate, acht Dateien mit 256 KiB, `MapConcurrency=1`) | Das Stoppen der Ausführung direkt nach der Freigabe ließ `APPROVED`-Einträge zurück. Der direkte Aufruf der Funktion `delete` für diese Einträge lieferte `NOT_APPROVED`, sowohl mit dem `claim` einer anderen Ausführung (`approval not current`) als auch mit der ARN der gestoppten Ausführung selbst als `claim` (`claiming execution is not running`), und nichts wurde gelöscht. `reconcile` setzte die übrigen Einträge auf `VERIFIED` zurück. Ein normales Löschen in einer laufenden Ausführung setzte alle freigegebenen Einträge auf `DELETED`. Der Parameter mit dem Task-Token war nach einer Freigabe und nach einer Ablehnung weg. Das Token war mit dem KMS-Schlüssel des Stacks verschlüsselt |
| In der Prüfung des Freigabe- und Wiederherstellungspfads je einmal geprüft (2026-11-28, gleiche Umgebung, `GLACIER`, zweite Kopie aktiv, Fargate aktiv, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`) | Die Freigabe mit einer nur dafür angelegten temporären IAM-Rolle setzte 3 Dateien (darunter die mit 5,5 GiB) auf `DELETED`. Eine Freigabe durch denselben Principal wie den Starter ergab `APPROVAL_REFUSED`. In CloudTrail war die `userIdentity` von `SendTaskSuccess` (einem Verwaltungsereignis) bei der angenommenen Freigabe die Rolle des Freigebenden und bei der abgelehnten der startende Principal. Alle 11 `DeleteObject`-Ereignisse (ein Trail mit Datenereignissen, `resources.type` `AWS::S3::AccessPoint`) stammten von der Rolle der Funktion `delete`, mit `AWS::FSx::Volume`, `AWS::S3::AccessPoint` und `AWS::S3::Object` in `resources`. Beim Wiederherstellen der 5,5-GiB-Datei liefen das Kopieren und die Prüfung nach der Wiederherstellung in Fargate-Tasks und endeten mit `RESTORE_VERIFIED` (SHA-256 gleich dem zuvor über NFS erfassten Wert). Eine Wiederholung des Löschens mit dem `claim` einer laufenden Ausführung setzte eine bereits fehlende Datei auf `DELETED` (`already gone on retry`). Das Starten einer mit `COMPLETED_WITH_ERRORS` beendeten Ausführung mit `"resume": true` ließ `reconcile` den fehlenden Eintrag auf `DELETED` und den noch vorhandenen auf `VERIFIED` setzen, und dieser Eintrag wurde nach der Freigabe gelöscht. Ein `APPROVED`-Eintrag mehr als 1 Stunde nach seiner Freigabe blieb auch mit dem `claim` einer laufenden Ausführung `NOT_APPROVED` (`approval not current`); die Kontrolle mit knapp zuvor gesetzter Freigabezeit ergab `DELETED`. Nach etwa 69 Minuten ausstehender Freigabe wechselte `ApprovalPendingAlarm` auf `ALARM`, und die Benachrichtigung kam an. Die Wiederherstellung, nachdem über NFS eine andere Datei am gelöschten Pfad abgelegt worden war, ergab `EXISTS`, und der SHA-256 der NFS-Datei änderte sich nicht. Die Wiederherstellung, nachdem die Kopie im Archiv-Bucket durch eine Version mit anderem Inhalt ersetzt worden war, ergab `RESTORE_MISMATCH`, und `RestoreMismatchAlarm` wechselte auf `ALARM`. Nachdem die ursprüngliche Version wieder aktuell gemacht worden war, endete eine Wiederherstellung mit `"retryMismatched": true` mit `RESTORE_VERIFIED`. Probeläufe mit `selection=ATIME` 12 Sekunden und etwa 5 Minuten nach dem Setzen der atime auf 2020 mit `touch -d` wählten beide die 2 Dateien aus |
| In der Prüfung der Freigabesignatur je einmal geprüft (2026-11-29, gleiche Umgebung, `selection=MTIME`, `GLACIER`, keine zweite Kopie, ohne Fargate, Dateien mit 256 KiB, `ApprovalSigning=true`) | Signierte Freigabedatensätze, Prüfung vor dem Löschen, das Audit-Werkzeug und der Abgleich mit CloudTrail. Einzelheiten unter [Ergebnisse auf AWS](#ergebnisse-auf-aws) |
| In den ergänzenden Prüfungen je einmal geprüft (2026-11-29 bis 2026-11-30 UTC, gleiche Umgebung, sofern nicht anders angegeben, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `MapConcurrency=1`, sofern nicht anders angegeben) | Das Ende des Wartens auf die Freigabe mit `States.Timeout` und das Löschen eines übrig gebliebenen Task-Tokens durch den Watchdog. Wiederherstellungen mit `Standard` und `Bulk`. 1.000 Dateien mit 256 KiB bei `MapConcurrency` 1 und 10. Lesen gelöschter Dateien aus einem Volume-Snapshot und der nach dem Löschen zurückgegebene Speicherplatz. 10 Läufe mit `selection=ATIME` etwa 10 Sekunden nach `touch -a`. Austauschen, Wiederherstellen und Löschen signierter Datensätze und des Ketten-Kopfs im Ledger. Ein Multi-AZ-Dateisystem der zweiten Generation, ein Nicht-root-UNIX-Benutzer und ein Volume im NTFS-Stil mit lokalem Windows-Benutzer. Eine Kopie von 51 GiB vom Access Point in einen Bucket. Einzelheiten in den folgenden Abschnitten und unter [Ergebnisse auf AWS](#ergebnisse-auf-aws) |
| In den Konfigurationsprüfungen je einmal geprüft (2026-12-06 UTC, ap-northeast-1, dasselbe `SINGLE_AZ_1`-Dateisystem der ersten Generation, 128 MBps, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Access-Point-Benutzer UNIX-root, sofern nicht anders angegeben, `ApprovalSigning=true`) | Ein Durchlauf ohne Access-Point-Richtlinie (dasselbe Konto, 2 Dateien von 256 KiB, `DEEP_ARCHIVE`). Wiederherstellung von 2 Dateien mit 256 KiB in S3 Glacier Deep Archive durch das Muster mit `Standard` und `MapConcurrency` 4 (einmal): beide `RESTORE_VERIFIED` (über NFS gelesener SHA-256 gleich dem Ledger), Eigentümer 0:1, Modus 644, Ergebnis `COMPLETED`. Ein Dry-Run mit 4 Dateien von 2 GiB (`GLACIER`) bei `MapConcurrency` 4 und 1, mit einer NFSv3-Sonde auf demselben Volume zur Latenzmessung. Wiederherstellung von einem SnapMirror-Ziel (innerhalb einer SVM, `MirrorAllSnapshots`) und die Zeit, die gelöschte Dateien auf dem Ziel bleiben. Ein Durchlauf auf einer in Active Directory eingebundenen SVM (AWS Managed Microsoft AD, Volume im NTFS-Stil) und der Fehler, wenn die Domänencontroller nicht erreichbar sind. Eine Datei von 51 GiB, mit `allowOversize: true` ausgewählt, gehasht, kopiert und nach der Genehmigung gelöscht. Die Rechnung der beiden Läufe mit 1.000 Dateien vom 2026-11-30 UTC (Cost Explorer). Details in den folgenden Abschnitten |
| In der Prüfung der Ingest-Richtung je einmal geprüft (2026-12-07 UTC, ap-northeast-1, dasselbe `SINGLE_AZ_1`-Dateisystem der ersten Generation, 128 MBps, ONTAP 9.19.1P4D1, neues Volume im UNIX-Stil, Access-Point-Benutzer UNIX root, `ApprovalSigning=true`, `RestorePollMinutes=1`) | Ingest von S3-Standard-Objekten mit 64 B und 1 MiB ohne und mit Freigabe. Nach einer Ablehnung, einer Freigabe durch den startenden Principal und nach Ablauf der Freigabefrist wird nichts kopiert. Ein S3-Glacier-Flexible-Retrieval-Objekt mit 256 KiB und `Expedited`. `EXISTS`, wenn der Access Point den Schlüssel schon hat. Ein Objekt mit POSIX-Metadaten und `reapply.sh` über NFS. Ein Objekt mit 10 MiB und Multipart-SHA-256 (nicht als Wert des ganzen Objekts verwendbar). Ein Objekt über 50 GiB (etwa 50,8 GiB) und eines über 5 GiB über Fargate (etwa 5,08 GiB). Einzelheiten unter „[Ingest-Messergebnisse](#ingest-messergebnisse)“ |
### Umgebung und Ergebnis je Schritt
Die Umgebung ist ap-northeast-1, FSx for ONTAP der ersten Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, ein Volume mit UNIX-Sicherheitsstil und ein Access Point, dessen Dateisystembenutzer UNIX root ist. Das Datum ist der 2026-11-26 (Zeiten in japanischer Normalzeit), und jeder Schritt wurde einmal ausgeführt. Die Konfiguration war `selection=ATIME`, `GLACIER`, eine zweite Kopie sowie Fargate auf arm64 mit 2 vCPU und 8 GiB. Die Daten waren 6 kleine Dateien (je drei mit 64 B und 8 MiB, Eigentümer 1234:5678, Modus 640, mtime und atime am 2020-01-02) und eine Datei mit 5.905.580.032 B.
| Schritt | Ergebnis | Dauer |
|---|---|---|
| 1. Bereitstellen | Erfolgreich | |
| 2. Probelauf (`dryRun=true`) | Erfolgreich. Alle 7 Dateien `VERIFIED` (SHA-256 gleich bei 6, CRC64NVME gleich bei 1), auch die zweite Kopie `VERIFIED`. 0 Byte gelöscht, alle 7 Dateien blieben über NFS erhalten | 244 s (einschließlich rund 70 s Warten auf die Freigabe) |
| 3. Überschreiben während des Wartens auf die Freigabe | Eine Datei wurde über NFS mit 4 KiB gleicher Größe überschrieben (mtime aktualisiert). Nach der Freigabe wurde sie `CHANGED` (ETag oder Größe weicht ab) und nicht gelöscht | |
| 4. Echter Lauf (`dryRun=false`) und Freigabe | 6 Dateien `DELETED`, 1 Datei `CHANGED`. `bytesDeleted` war 5.922.357.440. Über NFS waren die 6 Dateien weg, nur die überschriebene blieb | 310 s (172 s bis zur Freigabeanforderung, rund 6 s von der Freigabe bis zum Ende) |
| 5. Wiederherstellung (`tier=Expedited`, `days=1`) | 6 Dateien `RESTORED` (einschließlich der 5,5-GiB-Datei). SHA-256 bei allen 6 gleich dem vor Schritt 1 über NFS erfassten Wert. Die `CHANGED`-Datei war kein Ziel | 287 s (die 5 kleinen Dateien in rund 2,5 Minuten; die Fargate-Kopie der 5,5 GiB dauerte 2 Min. 38 s) |
| 6. Freigabe abgelehnt (`send-task-failure`) | Die Ausführung endete als `REJECTED_OR_TIMED_OUT`, 3 Dateien blieben `VERIFIED`, `deletedBy` war leer, und alle 3 Dateien blieben über NFS erhalten | 16 s |
| Zusätzlich: Hash von 5,3 GB (rund 4,94 GiB) in Lambda | `VERIFIED` (SHA-256 gleich dem NFS-Wert), auch die zweite Kopie `VERIFIED` | Funktion `record` 69,8 s (2048 MB konfiguriert, 152 MB genutzt) |
| Zusätzlich: doppelte Wiederherstellungsanforderung | Die zweite Anforderung lieferte HTTP 409 `RestoreAlreadyInProgress`. Die SDK-Integration von Step Functions gibt sie als `S3.S3Exception` zurück | |
Danach wurden alle Ressourcen entfernt, und die Entfernung wurde durch erneutes Lesen bestätigt.
### Verbrauch (je ein Lauf, keine Rechnung)
| Lauf | Dateien | Dauer | Zustandsübergänge (übergeordnet + untergeordnete Map-Ausführungen) | Fargate-Tasks |
|---|---|---|---|---|
| Probelauf | 7 | 244 s | 12 + 107 = 119 | 2 (Hash und Kopie 96 s, zweite Kopie 35 s) |
| Echter Lauf | 7 | 310 s | 13 + 114 = 127 | 2 (94 s, 35 s) |
| Wiederherstellung | 6 | 287 s | 4 + 103 = 107 | 1 (156 s) |
| Ablehnung | 3 | 16 s | 10 + 45 = 55 | 0 |
- Summe der Lambda-Laufzeiten (CloudWatch; einschließlich fehlgeschlagener Aufrufe, ohne den 4,94-GiB-Lauf): `select` 13 Aufrufe 5,9 s, `ontap_rest` 11 Aufrufe 13,4 s (2 fehlgeschlagen), `record` 17 Aufrufe 11,7 s, `ledger` 34 Aufrufe 9,1 s, `approval` 6 Aufrufe 4,3 s, `delete` 7 Aufrufe 5,6 s, `summarize` 5 Aufrufe 5,1 s, `restore` 26 Aufrufe 9,2 s
- Fargate: 5 Tasks, insgesamt rund 416 s (2 vCPU, 8 GiB, arm64). DynamoDB (On-Demand): 68,5 RCU gelesen und 74 WCU geschrieben, summiert über alle Läufe. Die Fargate-Sekunden der Wiederherstellung in dieser Tabelle (156 s) und die Kopierdauer der 5,5-GiB-Datei in der Schritttabelle (2 min 38 s) weichen um 2 s ab; wie die Werte jeweils gewonnen wurden, ist nicht festgehalten, daher lässt sich nicht entscheiden, welcher stimmt
- Die Anzahl der S3-Anfragen wurde nur in den beiden unten beschriebenen Läufen mit 1.000 Dateien gemessen. Die übrigen Läufe wurden nicht gemessen (die Anfragemetriken waren nicht aktiviert)
Zustandsübergänge im Lauf zu Ausschlüssen und Freigabe (2026-11-26, kleine Dateien, zweite Kopie aktiv, `MapConcurrency=2`), je ein Lauf; sie hängen von Dateigröße und Pfad ab.

| Ausführung | Dateien | Dauer | Zustandsübergänge (übergeordnet + untergeordnete Map-Ausführungen) | Je Datei |
|---|---|---|---|---|
| Probelauf | 4 | 66 s (einschließlich rund 20 s Warten auf die Freigabe) | 12 + 60 = 72 | 18 |
| echter Lauf (3 gelöscht, 1 `CHANGED`) | 4 | 45 s (einschließlich des Wartens auf die Freigabe) | 14 + 64 = 78 | 19,5 |
| Wiederherstellung (Expedited, mit Prüfung, 1 `EXISTS`) | 4 | 192 s | 4 + 52 = 56 | 14 |

1.000 Dateien mit 256 KiB, echter Lauf mit Freigabe (2026-11-29 bis 2026-11-30 UTC, `selection=MTIME`, `GLACIER`), ein Lauf je Einstellung.

| `MapConcurrency` | Start bis Freigabeanforderung | Gesamtdauer |
|---|---|---|
| 1 | 36 Min. | 69 Min. 10 s |
| 10 | 3 Min. 37 s | 7 Min. 7 s |

Je Lauf gab es je 1.000 Lambda-Aufrufe für `record`, `ledger` und `delete`. Die CloudTrail-Datenereignisse des Access Points zeigten `GetObject` 2.000, `HeadObject` 3.000 (2.997 im Lauf mit `MapConcurrency` 10, weil beim Zählen einige Logdateien noch nicht zugestellt waren), `DeleteObject` 1.000, `CopyObject` 1.000 (als Kopierquelle) und `ListObjects` 2. Die Anfragemetriken des Archiv-Buckets zeigten etwa 1.012 PUT, 1.010 bis 1.142 HEAD und 1.007 GET. Die Rechnung steht in „Kostenabschätzung“. `MapConcurrency` 10 wurde mit Dateien von 256 KiB gemessen. Ergebnisse mit großen Dateien bei höherer Nebenläufigkeit stehen in „Performance Considerations“.
### Voraussetzungen für Bereitstellung und Betrieb
Die Vorlage und das Skript, das die Richtlinien erzeugt, sind so geschrieben, dass sie diese Bedingungen erfüllen. Prüfen Sie sie, wenn Sie die Vorlage ändern oder den Entwurf auf einen anderen Mechanismus übertragen.
| # | Bedingung | Symptom, wenn sie nicht erfüllt ist | Umgang des Musters damit |
|---|---|---|---|
| 1 | Mit `selection=ATIME` kann die Rolle der Archiv-State-Machine die ONTAP-REST-Funktion aufrufen | Der Auswahlschritt schlägt fehl | Die Rolle hat `lambda:InvokeFunction` |
| 2 | Die ONTAP-REST-Funktion kann mit dem Zertifikat des Verwaltungsendpunkts von FSx for ONTAP umgehen, das nicht von einer öffentlichen CA signiert ist | Immer TLS zu prüfen scheitert mit `CERTIFICATE_VERIFY_FAILED` | Parameter `OntapVerifySsl` (Standard `false`). Solange er `false` ist, werden die ONTAP-Zugangsdaten über eine Verbindung gesendet, die die Gegenseite nicht authentifiziert (der Pfad bleibt innerhalb des VPC) |
| 3 | Eine doppelte Wiederherstellungsanforderung wird als laufende Wiederherstellung behandelt. Sie liefert HTTP 409 `RestoreAlreadyInProgress`, und die SDK-Integration von Step Functions gibt dies als `S3.S3Exception` zurück | Ein `Catch` für `S3.RestoreAlreadyInProgressException` greift nicht, und die Datei schlägt fehl | `S3.S3Exception` wird abgefangen und in die Warteschleife geleitet |
| 4 | Die Rollen der State Machines können das Ziel für die Logs konfigurieren | Die Bereitstellung schlägt mit `The state machine IAM Role is not authorized to access the Log Destination` fehl | Die Rollen haben `logs:CreateLogDelivery` und die zugehörigen Berechtigungen |
| 5 | Die Funktionen `delete` und `restore` haben `s3:ListBucket`. Für einen Aufrufer ohne diese Berechtigung liefert `HeadObject` bei einem fehlenden Schlüssel 403 statt 404 | Eine Wiederholung nach dem Löschen und `reconcile` scheitern mit 403 | `s3:ListBucket` ist sowohl in IAM als auch in der Access-Point-Richtlinie erlaubt |
| 6 | CloudWatch-Alarme können in das mit KMS verschlüsselte Topic veröffentlichen. Sowohl die Schlüsselrichtlinie als auch die Topic-Richtlinie müssen `cloudwatch.amazonaws.com` erlauben | Alarmbenachrichtigungen scheitern mit `CloudWatch Alarms is not authorized to perform: SNS:Publish` | Beide Richtlinien enthalten die Anweisung |
| 7 | Die Rolle der State Machine hat `events:PutRule` und die zugehörigen Berechtigungen, die `ecs:runTask.sync`-Zustände brauchen. Ohne Fargate (`FargateImageUri` leer) enthalten die Definitionen diese Zustände trotzdem, sie werden also beim Erstellen geprüft | Die Bereitstellung schlägt mit `is not authorized to create managed-rule` fehl | Die Berechtigungen liegen außerhalb der Bedingung `UseFargate` |
| 8 | Bei einem Access Point einer in Active Directory eingebundenen SVM sind die AD-Domänencontroller für Datenoperationen erreichbar | Sind die Domänencontroller nicht erreichbar, schlagen ab etwa 3 bis 5 Minuten später `ListObjectsV2`, `GetObject` und `PutObject` am Access Point mit `InvalidBucketState` ("The request is not valid for the current state of the bucket") fehl, nicht mit `AccessDenied`, und `HeadBucket` wechselt zwischen Erfolg und `409 Conflict` (ONTAP 9.19.1P4D1, zweimal beobachtet). Nach dem Wiederherstellen der Regeln liefen die Operationen innerhalb von 5 Minuten wieder | Das Muster hat keine eigene Behandlung. Halte den Pfad zu den Domänencontrollern (die Sicherheitsgruppe) offen. Ein erfolgreiches `HeadBucket` belegt nicht, dass sie erreichbar sind |
### In den End-to-End-Läufen bestätigtes Verhalten
Der Entwurf des Musters stützt sich auf dieses Verhalten.
- Mit `selection=ATIME` aktualisieren die eigenen Lesezugriffe des Musters `accessed_time`. Nach einem Lauf mit `dryRun=true` setzen die Lesezugriffe der Hash-Berechnung die atime jeder Datei auf die Laufzeit, sodass dieselbe Eingabe mit `dryRun=false` möglicherweise nichts auswählt. Einmal endete der Lauf mit 0 Dateien. In einem anderen Lauf mit sieben Dateien wählte der echte Lauf direkt nach dem Probelauf 7 Dateien aus; ein Zurücksetzen der atime dazwischen ist nicht aufgezeichnet. Die Ursache ist nicht bekannt. Verwende `selection=MTIME`, um direkt nach einem Probelauf den echten Lauf auf denselben Kandidaten auszuführen (`LastModified` ändert sich beim Lesen nicht). Läufe mit `selection=ATIME` etwa 10 Sekunden nach `touch -a` wählten in 10 von 10 Versuchen beide Dateien aus (der einzelne Lauf ohne Kandidaten trat nicht erneut auf). Die Kopie im Probelauf liest die Datei ebenfalls, daher wird ihre atime zur Kopierzeit
- Zum ETag lauten die offizielle Formulierung und die Messung hier so. Die offizielle Seite ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), gelesen am 2026-11-26) sagt "The ETag reflects changes only to the contents of an object, not its metadata". In einer Messung in dieser Umgebung lieferten drei Dateien mit gleicher Größe und gleicher mtime, aber verschiedenem Inhalt denselben ETag. Das Muster geht daher davon aus, dass die Prüfung von ETag und Größe vor dem Löschen eine Inhaltsänderung nicht erkennt, die Größe und mtime beibehält. Ein Überschreiben gleicher Größe, das die mtime während des Wartens auf die Freigabe aktualisierte, wurde erkannt (Schritt 3 des Laufs mit sieben Dateien einschließlich 5,5 GiB und der echte Lauf im Lauf zu Ausschlüssen und Freigabe) [E-023]
- Wird die letzte Datei eines Verzeichnisses über den Access Point gelöscht, verschwindet auch das nun leere übergeordnete Verzeichnis (beobachtet im Lauf zu Ausschlüssen und Freigabe). Das `CopyObject` der Wiederherstellung legt es neu an
- Wiederhergestellte Dateien hatten den Eigentümer 0:1, den Modus 644 und als mtime den Zeitpunkt der Wiederherstellung. Das als root auf einem Host, der das Volume per NFS einhängt, ausgeführte erzeugte `reapply.sh` stellte uid, gid, mode und mtime wieder her (1234:5678, 640, 2020-01-02 03:04:05), ohne das SHA-256 des Inhalts zu ändern
- Die State Machine für die Wiederherstellung wählt auch eine als `CHANGED` zurückgebliebene Datei aus, wenn der Archiv-Bucket ihre Kopie enthält. Hat der Access Point den Schlüssel bereits, bleibt er als `EXISTS` und wird nicht überschrieben (einmal bei der Wiederherstellung im Lauf zu Ausschlüssen und Freigabe beobachtet)
- Die `Expedited`-Wiederherstellungsanforderung für die 5,5-GiB-Datei wurde angenommen und war nach rund 4 Minuten abgeschlossen
- Eine nicht freigegebene Ausführung beendete das Warten auf die Freigabe nach 1 h 0 min 11 s mit `States.Timeout` (`ApprovalTimeoutHours=1`), ging in die Zusammenfassung für abgelehnte Läufe und endete mit `SUCCEEDED`. Die Einträge blieben `VERIFIED`, die Dateien blieben auf dem Volume, und die Funktion `summarize` hatte den Parameter mit dem Task-Token gelöscht
- Eine Ausführung, die beim Warten auf die Freigabe gestoppt wurde, ließ ihr Task-Token zurück. Die Funktion `watchdog` löschte es 2 h 14 min nach dem Speichern (Freigabe-Timeout 1 h plus 1 h, Zeitplan alle 15 Minuten); bestätigt durch das CloudTrail-Ereignis `DeleteParameter` der Rolle der Watchdog-Funktion
- Mit einem Volume-Snapshot, der vor `DeleteObject` erstellt wurde, blieben die gelöschten Dateien über NFS unter `.snapshot/<name>/<path>` und über den Access Point unter dem Schlüssel `.snapshot/<name>/<path>` lesbar. Die Wiederherstellung über NFS mit `cp -p` behielt Eigentümer, Modus und mtime. Die Wiederherstellung mit `CopyObject` über den Access Point aus dem Schlüssel `.snapshot/...` ergab den Eigentümer des Access-Point-Benutzers (0:1, 644) und die Kopierzeit als mtime. Der SHA-256 war in beiden Fällen gleich.
- Ohne einen nach dem Schreiben der Datei erstellten Snapshot gab das Löschen einer 1-GiB-Datei den Speicherplatz innerhalb von 10 Sekunden zurück. Mit einem solchen Snapshot belegte der Snapshot 1.253 MiB bei einer Snapshot-Reserve von 1.024 MiB, sodass etwa 229 MiB in den belegten Speicher des Volumes überliefen. Das passt zu den rund 240 MiB, die belegt blieben
- Bei einem Access Point, dessen Dateisystembenutzer ein UNIX-Benutzer ohne root-Rechte ist (`pcuser`, uid 65534), wurden Dateien in einem Verzeichnis gelöscht, das diesem Benutzer gehört. In einem Verzeichnis 755 mit Eigentümer root wurden die Kopien angelegt, aber `DeleteObject` lieferte `AccessDenied`, die Einträge blieben `DELETING`, die Ausführung endete mit `SUCCEEDED` und dem Ergebnis `COMPLETED_WITH_ERRORS` in der Zusammenfassung, und die Dateien blieben
- Auf einem Multi-AZ-Dateisystem der zweiten Generation (`MULTI_AZ_2`, 1 HA-Paar, 384 MBps, ONTAP 9.19.1P4D1) funktionierten Archivierung, Freigabe, Löschen und eine `Expedited`-Wiederherstellung von 3 Dateien und endeten mit `RESTORE_VERIFIED`. Auf einem Volume im NTFS-Stil (ein Access Point mit einem lokalen Windows-Benutzer eines Workgroup-CIFS-Servers, der nicht in Active Directory eingebunden ist) funktionierten Archivierung, Löschen und eine `Expedited`-Wiederherstellung von 3 Dateien, mit SHA-256 gleich den Originalen.
- Eine Datei von 51 GiB (54.760.833.024 B) wurde mit `aws s3 cp` vom Access Point in einen Allzweck-Bucket kopiert (Multipart-Kopie mit 6.528 `UploadPartCopy`-Teilen von 8 MiB), in 3 min 9 s, mit 25 MB über die Netzwerkschnittstelle des Clients; der SHA-256 der Kopie stimmte überein. Das lief nicht durch das Muster, das Dateien über 50 GiB ausschließt, sofern `allowOversize` nicht gesetzt ist
- Ohne Access-Point-Richtlinie (`NoSuchAccessPointPolicy`) funktionierten Genehmigung, Auswahl, Kopie, `HeadObject` und Löschen im selben Konto allein mit den IAM-Rollen des Stacks (2 Dateien von 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, einmal). Die von `tools/render_access_point_policy.py` erzeugte Richtlinie ist daher innerhalb eines Kontos keine Voraussetzung, sondern eine zusätzliche Einschränkung
- Ein SnapMirror-Ziel (innerhalb einer SVM, Richtlinie `MirrorAllSnapshots`, DP-Volume). Nachdem das Muster 3 Dateien gelöscht hatte, hatte das Ziel sie bis zum nächsten Update noch. Das Zurückkopieren mit `cp -p` über NFS behielt Eigentümer, Modus und mtime, und der SHA-256 war gleich. Nach einem Update hatte das aktive Dateisystem des Ziels eine gelöschte Datei nicht mehr; der vorherige SnapMirror-Snapshot hatte sie noch, der neuere nicht. Mit `MirrorAllSnapshots` bleibt eine gelöschte Datei daher nur bis zum übernächsten Update auf dem Ziel, solange kein Snapshot aufbewahrt wird, der sie enthält (ein Vault oder ein auf der Quelle aufbewahrter Snapshot). Aufbewahrungsrichtlinien wurden nicht ausprobiert (einmal)
- Eine in Active Directory eingebundene SVM (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` auf "Domain Admins", mit der mittleren OU, Volume im NTFS-Stil, Access-Point-Benutzer ein Domänenbenutzer): Archivierung, Genehmigung, Löschen und eine `Expedited`-Wiederherstellung von 3 Dateien funktionierten und endeten mit `RESTORE_VERIFIED`, SHA-256 gleich. Wurden die Domänencontroller unerreichbar gemacht (alle eingehenden Regeln der Sicherheitsgruppe der Verzeichnis-Controller entzogen), funktionierten die Operationen noch etwa 3 bis 5 Minuten. Danach schlugen `ListObjectsV2`, `GetObject` und `PutObject` an diesem Access Point mit `InvalidBucketState` ("The request is not valid for the current state of the bucket") fehl, nicht mit `AccessDenied`, und `HeadBucket` wechselte zwischen Erfolg und `409 Conflict`. Ein Access Point einer nicht in AD eingebundenen SVM desselben Dateisystems funktionierte weiter (Kontrolle). Nach dem Wiederherstellen der Regeln liefen die Operationen innerhalb von 5 Minuten wieder. In einer Sitzung zweimal beobachtet (ONTAP 9.19.1P4D1)
- Mit `allowOversize: true` lief eine Datei von 51 GiB (54.760.833.024 B) durch das Muster (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). Fargate wählte sie aus, hashte und kopierte sie; vom Start bis zur Genehmigungsanfrage vergingen 13 Minuten. Der SHA-256 im Ledger war gleich dem über NFS berechneten SHA-256, das Archivobjekt hatte dieselbe Länge und eine CRC64NVME, und nach der Genehmigung war es `DELETED` (einmal). Die Wiederherstellung dieser Datei mit `Standard` (`GLACIER`) dauerte von der Anforderung bis zur Fertigstellung etwa 3 h 5 min (einmal)
### Nicht geprüft
- Wiederholung bei einem HTTP-503 `SlowDown` von S3 (in den Läufen nicht aufgetreten). `SlowDown` ist im S3-Dienstmodell kein Fehlertyp, und die beiden nicht modellierten Fehler aus echten Läufen (409 bei einer wiederholten Wiederherstellungsanfrage, 412 bei einer nicht erfüllten Vorbedingung) kamen beide als `S3.S3Exception` an. Die S3-SDK-Tasks wiederholen deshalb `S3.S3Exception` neben `S3.SlowDownException` (auch ein 412 wird bis zu 3-mal wiederholt, bevor die Datei `CHANGED` wird). Grund (Kategorie): technisch schwierig (er lässt sich nicht gezielt auslösen)
- Drosselung von `kms:Verify`. Grund (Kategorie): technisch schwierig (es braucht eine Anfragerate über dem KMS-Kontingent)
- Windows-Clients über SMB. Grund (Kategorie): außerhalb des Umfangs (dieses Muster verwendet kein SMB)
- Genehmigungskanäle außer SNS und Parameter Store. Grund (Kategorie): außerhalb des Umfangs (das Muster implementiert sie nicht)
### Verbleibendes Schreibfenster vor dem Löschen
Bei der Prüfung vor dem Löschen bleibt ein Schreibfenster. Das `DeleteObject` des Access Points unterstützt kein bedingtes Löschen, daher wird ein Schreibzugriff zwischen der Prüfung mit `HeadObject` und dem Löschen nicht erkannt. Das Fenster entspricht einem API-Hin-und-Rück-Aufruf.
## Ablauf
### Archivierung

![Diagramm. AWS Step Functions ruft AWS Lambda, AWS Fargate und Amazon DynamoDB auf und fordert eine Freigabe an. Dateien gehen vom Volume über S3 Access Points in einen S3-Glacier-Bucket; ein zweiter Bucket ist optional.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[Dunkle Version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

`olderThanDays` ist erforderlich. `dryRun` ist standardmäßig `true`. Ein Lauf mit `dryRun=false` braucht den ARN des startenden Principals in `requestedBy`, wenn `RequireSeparateApprover=true` gilt (Standard).
| Schritt | Verarbeitung | Umsetzung |
|---|---|---|
| 1. Auswählen | `MTIME`: `LastModified` aus `ListObjectsV2` des Access Points. `ATIME`: `accessed_time` aus der ONTAP-REST-API (Lambda im VPC). Die Ausschlüsse anwenden (Tabelle unten) | `select`, `ontap_rest` |
| 2. Erfassen | Größe, ETag, SHA-256, CRC64NVME und, falls verfügbar, uid, gid, mode, mtime, atime im Ledger. Lambda bis 5 GiB, darüber Fargate | `record`, Fargate-Task |
| 3. Kopieren | Bis 5 GiB: `copyObject` per SDK-Integration (`SHA256`, der ETag aus dem Ledger als `CopySourceIfMatch`). Darüber: Multipart-Kopie durch Fargate (`CRC64NVME`) | Step Functions, Fargate |
| 4. Prüfen | Größe und Prüfsumme aus `HeadObject` des Buckets (`ChecksumMode=ENABLED`) mit dem Ledger vergleichen. Eine Abweichung bleibt als `MISMATCH` und die Datei wird vom Löschen ausgenommen | `ledger` |
| 5. Zweite Kopie (optional) | Vom Access Point in einen anderen Bucket derselben Region kopieren und ebenso prüfen. Bei Abweichung wird die Datei vom Löschen ausgenommen | Step Functions, `ledger` |
| 6. Freigeben | Die Liste der Übereinstimmungen nach `manifests/<runId>.json` schreiben, per SNS benachrichtigen und mit `waitForTaskToken` warten. Die Benachrichtigung weist darauf hin, wenn es nur eine Kopie gibt und wenn Dateien nicht wiederhergestellt werden können | `approval` |
| 7. Freigabe erfassen | Nur bei `dryRun=false`. Ablehnen, wenn der Freigebende der Starter ist. Andernfalls jede aufgeführte Datei im Ledger von `VERIFIED` auf `APPROVED` setzen und `manifests/<runId>-approval.json` schreiben | `approval` |
| 8. Löschen | Nur Dateien, die das Ledger als `APPROVED` ausweist. ETag und Größe je Datei prüfen; bei Gleichheit `DeleteObject`, sonst als `CHANGED` behalten | `delete` |
| 9. Erfassen | `manifests/<runId>-result.json` und EMF-Metriken (Anzahlen, Bytes, Ausschlüsse). `COMPLETED_WITH_ERRORS`, wenn `DELETING`- oder `APPROVED`-Einträge übrig bleiben | `summarize` |
Auch mit `dryRun=true` läuft die Ausführung bis Schritt 6. Es werden Kopien angelegt, und der Speicher in der Archivklasse wird berechnet (mit einer Mindestspeicherdauer). Halte `maxFiles` beim Ausprobieren klein. Es wird nichts gelöscht.
Die Status im Ledger durchlaufen `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED`, mit den Ausgängen `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH` und `RESTORED_IN_BUCKET`. Nur `APPROVED`-Dateien (und, wenn eine zweite Kopie verlangt wird, deren zweite Kopie ebenfalls geprüft ist) können gelöscht werden.

Eine bereits verwendete `runId` ist ein Eingabefehler. Um einen unterbrochenen Lauf fortzusetzen, übergib dieselbe `runId` mit `"resume": true` (siehe "Wiederaufnahme nach einem unterbrochenen Löschvorgang" unten). Der Archivschlüssel enthält die `runId`, sodass sich ein Probelauf und ein echter Lauf oder eine erneute Archivierung nach einer Änderung gegenseitig keine Objekte überschreiben. Ohne Versionierung löscht ein Überschreiben das frühere Objekt, was in Klassen mit Mindestspeicherdauer eine Gebühr für vorzeitiges Löschen bedeuten kann.

Was die Auswahl auslässt:

| Bedingung | Standard | Grund |
|---|---|---|
| Über 50 GiB | Ausgelassen und im Ledger als `SKIPPED_TOO_LARGE` erfasst. `allowOversize: true` nimmt sie auf | Die offizielle Seite ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), gelesen am 2026-11-26) sagt "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". Eine Wiederherstellung schreibt über den Access Point, daher wird eine größere Datei dort nicht hin kopiert. Die S3-Glacier-Wiederherstellung wird angefordert, das Ledger vermerkt `RESTORED_IN_BUCKET`, und der Betreiber lädt die Datei über den Schlüssel im Bucket herunter [E-021] |
| Unter `MinFileSizeBytes` | 131.072 Bytes (128 KiB). `minSizeBytes` in der Eingabe ändert den Wert | Laut [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (gelesen am 2026-11-26) berechnen Standard-IA und Glacier Instant Retrieval mindestens 128 KB je Objekt, und Glacier Flexible Retrieval und Deep Archive fügen je Objekt 40 KB Metadaten hinzu (32 KB zum Preis dieser Klasse, 8 KB zum Preis von Standard). Bei kleinen Dateien ist das mehr als die Daten selbst |
| `ExcludePatterns` (Globs), `ExcludePrefixes` | `ExcludePatterns`: die Liste unten; `ExcludePrefixes`: leer | Die Werte des Stacks gelten immer; `excludePatterns` und `excludePrefixes` in der Eingabe können nur ergänzen. Trage hier Legal-Hold-Präfixe ein |

Schließe Datendateien von Iceberg-, Delta- oder Hive-Tabellen, Dateien einer laufenden Datenbank und VM-Disk-Images (`*.vmdk`, `*.vhd`, `*.qcow2` und ähnliche) stets aus. Das Muster verschiebt Dateien einzeln und weiß nichts von Tabellenmetadaten oder dem Prozess, der eine Datei geöffnet hält. Räume eine Tabelle mit deren eigenen Funktionen auf (Partitionen lösen, Snapshots ablaufen lassen) und wähle nur die danach verbleibenden Pfade aus. Ob etwas einem Legal Hold unterliegt, entscheidet deine Rechtsabteilung; das Muster trifft diese Entscheidung nicht.
Der Standardwert von `ExcludePatterns` ist ein Ausgangspunkt und keine vollständige Liste; er nennt Dateitypen, an denen häufig echter Schaden entsteht. VM-Disk-Images (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) werden fortlaufend beschrieben, solange die VM läuft, eine Kopie Datei für Datei ist daher eine kaputte Kopie. Daten- und Logdateien von Datenbanken (`*.mdf`, `*.ndf`, `*.ldf` bei SQL Server; `*.ibd` bei MySQL InnoDB; `*.dbf` bei Oracle) hält die Datenbank geöffnet und beschreibt sie. Metadatenverzeichnisse von Tabellenformaten (`_delta_log/` bei Delta, `.hoodie/` bei Hudi, `metadata/` bei Iceberg) führen die Datendateien auf; werden nur die Datendateien verschoben, ist die Tabelle kaputt. Der Vergleich unterscheidet Groß- und Kleinschreibung (`*.VMDK` passt nicht). Ein Verzeichnis namens `metadata/`, das keine Iceberg-Tabelle ist, wird ebenfalls ausgeschlossen. Datendateien von Tabellen wie `*.parquet` stehen nicht im Standardwert; ergänze die Muster, die zu deinem Volume passen. Setze den Parameter nur auf leer, wenn das Volume nichts davon enthält.
### Wiederherstellung
Die Eingabe besteht aus `runId` und genau einem von `keys` oder `prefix`. `tier` (Standard `Bulk`) und `days` (Standard 7) sind optional.
1. `DELETED`-Dateien aus dem Ledger auswählen. `DELETING`- und `CHANGED`-Dateien werden ebenfalls ausgewählt, wenn der Archiv-Bucket ihre Kopie enthält (damit sich von einem unterbrochenen Löschvorgang zurückgebliebene Einträge wiederherstellen lassen)
2. Hat der Access Point den Schlüssel bereits, ihn als `EXISTS` belassen und nicht überschreiben
3. `RestoreObject` für Objekte in S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive anfordern (bei S3 Glacier Instant Retrieval nicht nötig)
4. Das Warten erfolgt per Polling (alle `RestorePollMinutes` den Header `Restore` aus `HeadObject` lesen, nach `RestoreMaxWaitHours` aufgeben). EventBridge `Object Restore Completed` wird nicht verwendet; die EventBridge-Benachrichtigungen des Buckets sind aktiv, sodass sich dies später umstellen lässt
5. `CopyObject` vom Bucket zurück in den Access Point (Fargate ab 5 GiB). Das Ledger zeigt `RESTORED`
6. Die wiederhergestellte Datei über den Access Point zurücklesen, hashen und mit SHA-256, CRC64NVME und Größe im Ledger vergleichen (Fargate ab 5 GiB). Eine Übereinstimmung ist `RESTORE_VERIFIED`, eine Abweichung `RESTORE_MISMATCH`
7. Das Skript zum erneuten Setzen der Attribute `manifests/<runId>-reapply.sh` schreiben, nur für `RESTORE_VERIFIED`-Dateien

Für eine Datei über 50 GiB (das Upload-Limit des Access Points) fordert das Muster die S3-Glacier-Wiederherstellung an und kopiert die Datei nach deren Abschluss nicht in den Access Point. Das Ledger wechselt zu `RESTORED_IN_BUCKET`, der Grund steht in `restoreNote`. Die wiederhergestellte Datei liegt im Archiv-Bucket unter ihrem `archiveKey`; lade sie mit `aws s3 cp s3://<Archiv-Bucket>/<archiveKey> <Ziel>` herunter (die temporäre Kopie läuft nach der in `days` angegebenen Zahl von Tagen ab). Im Ergebnis des letzten Schritts (`reapply`) ist `outcome` `COMPLETED_WITH_ERRORS`, wenn es eine `RESTORE_MISMATCH`-Datei gibt, eine Datei, die ungeprüft `RESTORED` blieb, eine fehlgeschlagene oder über das Warte-Limit hinausgegangene Datei (`failed`) oder eine nur im Bucket wiederhergestellte Datei (`restoredInBucketOnly`: Bucket, `archiveKey`, `s3Uri`); sonst ist es `COMPLETED`. Einmal auf AWS geprüft (2026-12-06, ap-northeast-1, eine 51-GiB-Datei, `Standard`). Eine Wiederherstellung des bereits wiederhergestellten Objekts endete innerhalb einer Minute mit `RESTORED_IN_BUCKET`; das Ergebnis war `COMPLETED_WITH_ERRORS` mit der S3-URI in `restoredInBucketOnly`. Das Kopieren dieses Objekts mit `aws s3 cp` auf das per NFS eingehängte Volume dauerte 420 Sekunden, und der SHA-256 stimmte mit der Originaldatei überein.

Wiederhergestellte Dateien hatten den Eigentümer 0:1, den Modus 644 und als mtime den Zeitpunkt der Wiederherstellung (in der oben genannten Umgebung geprüft). `CopyObject` stellt die ursprünglichen Werte nicht wieder her.
Eine `RESTORE_MISMATCH`-Datei wird standardmäßig nicht für die Wiederherstellung ausgewählt: Ihre Kopie auf dem Access Point passte nicht zum Ledger, und eine Auswahl würde sie als `EXISTS` stehen lassen. Zum Wiederholen füge der Eingabe der Wiederherstellung `"retryMismatched": true` (JSON-Boolean) hinzu. Nur dann werden die Einträge ausgewählt, die das Ledger dieser `runId` aktuell als `RESTORE_MISMATCH` führt, und die abweichende Kopie auf dem Access Point wird durch die Kopie im Bucket überschrieben. Einträge in jedem anderen Status überschreiben nie eine vorhandene Datei, mit oder ohne Flag. Nach dem Überschreiben endet dasselbe Zurücklesen in `RESTORE_VERIFIED` oder `RESTORE_MISMATCH`.

Wartezeiten der Wiederherstellung je Stufe (S3 Glacier Flexible Retrieval, je Lauf 2 Dateien mit 256 KiB, `MapConcurrency=1`): Mit `Standard` war die erste Datei 3 h 10 min nach der Anforderung wiederhergestellt, die zweite nach 6 h 17 min. Mit `Bulk` war die erste Datei 5 h 28 min nach der Anforderung wiederhergestellt; die zweite 10 h 54 min danach. Die Wiederherstellungs-Zustandsmaschine fordert die Wiederherstellung jeder Datei innerhalb der Map mit `MaxConcurrency` = `MapConcurrency` an und wartet darauf. Beim Standardwert 1 wird die Anforderung für die zweite Datei erst gesendet, nachdem die erste wiederhergestellt ist; ein Lauf mit N Dateien dauert daher etwa das N-Fache der Wiederherstellungszeit. Bis sich das ändert, erhöhe `MapConcurrency` für Wiederherstellungen langsamer Stufen. Der Wert legt auch die Nebenläufigkeit des Kopierens beim Archivieren fest. Bei einer Datei von 51 GiB (54.760.833.024 B) war eine `Standard`-Wiederherstellung (`GLACIER`) etwa 3 h 5 min nach der Anforderung abgeschlossen (einmal). Bei zwei Dateien mit 256 KiB in S3 Glacier Deep Archive, die mit `Standard` und `MapConcurrency=4` wiederhergestellt wurden (einmal), war die erste Datei etwa 8 h 21 min nach der Anforderung wiederhergestellt und die zweite 5 Minuten später (das Abfrageintervall `RestorePollMinutes=5`); beide waren `RESTORE_VERIFIED`. Bei `MapConcurrency` 4 wurden beide Wiederherstellungsanforderungen zu Beginn gesendet, die Dateien warteten also nicht aufeinander.
### Ingest

![Diagramm. AWS Step Functions fordert eine Freigabe an. Objekte im Quell-S3-Bucket werden bei S3 Glacier zuerst wiederhergestellt, über S3 Access Points in das Volume kopiert und zurückgelesen. Ein vorhandener Schlüssel wird nicht überschrieben.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[Dunkle Version](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/24a63d0cbcf47d1cf2eed6858162f5fcadd7174c/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

Ingest kopiert Objekte, die bereits in einem allgemeinen Bucket liegen, über den Access Point auf das FSx-for-ONTAP-Volume. Die Richtung ist die Umkehr der Archivierung, und es wird nichts gelöscht: weder die Objekte im Quell-Bucket noch die Dateien auf dem Access Point. Die Objekte werden aus der Liste des Quell-Buckets (`prefix`) oder aus den angegebenen Schlüsseln (`keys`) gewählt, nicht aus dem Ledger. Es ist eine eigene State Machine neben Archivierung und Wiederherstellung (Stack-Ausgabe `IngestStateMachineArn`), die nur angelegt wird, wenn der Parameter `IngestSourceBucketName` bei der Bereitstellung den Quell-Bucket nennt. Die Eingabe `sourceBucket` muss diesem einen Bucket entsprechen, und IAM ist auf dessen Lesen beschränkt. Der Archiv-Bucket kann keine Quelle sein.

| Eingabe | Pflicht | Standard | Bedeutung |
|---|---|---|---|
| `runId` | ja | | Partitionsschlüssel des Ledgers. Eine bereits verwendete `runId` ist ein Eingabefehler |
| `sourceBucket` | ja | | Der durch `IngestSourceBucketName` benannte Bucket |
| `prefix` oder `keys` | genau eines | | Präfix für die Liste des Quell-Buckets oder ein Array von Schlüsseln. Schlüssel, die auf `/` enden (Ordnermarker), werden ausgelassen |
| `targetPrefix` | nein | leer | Ziel auf dem Access Point. Der Schlüssel lautet `<targetPrefix><Quellschlüssel>` (`prefix` wird nicht entfernt) |
| `tier`, `days` | nein | `Bulk`, 7 | Wiederherstellung von S3-Glacier-Flexible-Retrieval- und S3-Glacier-Deep-Archive-Objekten. Wie bei der Wiederherstellung |
| `requireApproval` | nein | `true` | Ein JSON-Boolean. Die Zeichenkette `"false"` ist ein Eingabefehler |
| `requestedBy` | mit Freigabe und `RequireSeparateApprover=true` | | ARN des Principals, der den Lauf startet (angegeben) |
| `maxFiles` | nein | 100 | Obergrenze eines Laufs. Höchstens 1.000 |

Der Standard von `requireApproval` ist `true`. Lassen Sie ihn weg, schreibt der Lauf die Liste nach `manifests/<runId>.json`, wartet auf die Freigabe durch eine Person und kopiert vorher nichts. Um die Freigabe zu überspringen, übergeben Sie `"requireApproval": false` als JSON-Boolean.

1. Den Quell-Bucket auflisten (`HeadObject` bei `keys`) und je Objekt Größe, ETag, Speicherklasse, Prüfsumme des ganzen Objekts sowie die Metadaten `file-owner`, `file-group`, `file-permissions` und `file-mtime` als `INGEST_LISTED` im Ledger erfassen. Der Eintrag trägt `direction: INGEST`
2. Mit `requireApproval: true` die Freigabe über dieselbe `approval`-Funktion, dasselbe Task-Token, dieselbe SNS-Benachrichtigung, `ApprovalValidityHours` und `ApprovalSigning` wie bei der Archivierung anfordern. Eine Freigabe durch den Principal, der den Lauf gestartet hat, ergibt `APPROVAL_REFUSED`. Freigegebene Einträge werden zu `INGEST_APPROVED`; Ablehnung und Zeitüberschreitung enden mit `REJECTED_OR_TIMED_OUT`. Keiner dieser Fälle kopiert etwas. Mit `false` geht der Lauf ohne Warten zu Schritt 3
3. Je Objekt prüfen, ob bei einer Freigabe diese Ausführung `INGEST_APPROVED` gesetzt hat und die Freigabe im Gültigkeitsfenster liegt. Hat der Access Point den Schlüssel bereits, `EXISTS` erfassen und nicht überschreiben
4. Für S3-Glacier-Flexible-Retrieval- und S3-Glacier-Deep-Archive-Objekte `RestoreObject` anfordern und alle `RestorePollMinutes` auf Abschluss prüfen, wie bei der Wiederherstellung
5. Ein Objekt über 50 GiB wird nicht auf den Access Point kopiert; das Ledger erhält `RESTORED_IN_BUCKET` (mit `restoreNote` und `s3Uri`). Kopieren Sie es mit `aws s3 cp s3://<Quell-Bucket>/<Schlüssel> <NFS-Einhängepfad>` aus dem Bucket
6. Trägt das Quellobjekt eine Prüfsumme des ganzen Objekts (CRC64NVME oder das SHA-256 eines Single-Part-Uploads), gilt dieser Wert als Erwartungswert. Andernfalls (ein Multipart-SHA-256 kombiniert Teilwerte und ist mit dem SHA-256 der Datei nicht vergleichbar) liest die Funktion `ingest` die Quelle vor dem Kopieren und berechnet SHA-256 und CRC64NVME
7. Mit `CopyObject` auf den Access Point kopieren. Der ETag aus der Liste wird als `CopySourceIfMatch` übergeben; eine nach der Liste geänderte Quelle lässt das Kopieren scheitern. Objekte über 5 GiB nutzen die Multipart-Kopie von Fargate. Das Ledger wird zu `INGESTED`
8. Die Datei über den Access Point zurücklesen, SHA-256 und CRC64NVME berechnen und mit den Erwartungswerten und der Größe vergleichen. Eine Übereinstimmung ist `INGEST_VERIFIED`, eine Abweichung `INGEST_MISMATCH`. Objekte über 5 GiB liest Fargate zurück

Am Ende schreibt der Lauf `manifests/<runId>-result.json`, gibt EMF-Metriken aus (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestBytesCopied`), sendet eine Benachrichtigung und löscht ein noch gespeichertes Task-Token. Das `outcome` ist `COMPLETED`, wenn jedes Objekt `INGEST_VERIFIED` oder `EXISTS` ist, und `COMPLETED_WITH_ERRORS`, wenn etwas anderes übrig bleibt. Eine Datei in `INGEST_MISMATCH` bleibt auf dem Access Point. Diese Richtung löscht nichts; entscheiden Sie anhand des Ergebnisses, ob sie entfernt wird.

Ingest-Einträge vermischen sich nicht mit Archiv-Einträgen. Ein Eintrag trägt `direction: INGEST`, seine Statusnamen (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`) überschneiden sich nicht mit denen der Archivierung, und er wird nie `APPROVED`; die `delete`-Funktion kann ihn also nicht auswählen. Als zweite Sicherung weist die `delete`-Funktion einen Eintrag mit `direction` gleich `INGEST` mit `NOT_APPROVED` ab, und die Auswahl der Wiederherstellung lässt solche Einträge aus.

Trägt ein Quellobjekt POSIX-Metadaten (`file-owner`, `file-group`, `file-permissions`, `file-mtime`, im Format der Leitfäden zu [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) und [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html)), schreibt der Lauf für die `INGEST_VERIFIED`-Dateien ein `manifests/<runId>-reapply.sh` in derselben Form wie bei der Wiederherstellung. Verwenden Sie es wie unter „Attribute erneut setzen“ beschrieben. Vom Modus werden nur die unteren neun Bits genutzt; setuid und ähnliche Bits werden nicht übernommen. Ohne Metadaten ist der Eigentümer der Dateisystem-Benutzer des Access Points (in dieser Umgebung 0:1, Modus 644 und die Kopierzeit als mtime).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```
### Ingest-Messergebnisse
Umgebung: 2026-12-07 (UTC), ap-northeast-1, `SINGLE_AZ_1` der ersten Generation (128 MBps), ONTAP 9.19.1P4D1, ein für diese Prüfung angelegtes Volume im UNIX-Stil (Access-Point-Benutzer UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`. Fargate lief mit arm64, 2 vCPU und 8 GiB. Jeder Fall wurde einmal ausgeführt. Die Dauern sind die Zeiten aus dem Ausführungsverlauf von Step Functions.

| Fall | Ergebnis | Dauer |
|---|---|---|
| `requireApproval: false`, S3 Standard 64 B und 1 MiB | Beide `INGEST_VERIFIED`. Der Erwartungswert war der CRC64NVME der Quelle. Das über NFS gelesene SHA-256 entspricht dem der Quelldatei | 9,3 s für die Ausführung (1,9 s und 2,4 s je Datei) |
| Dieselben zwei Objekte mit weggelassenem `requireApproval` (Standard `true`) | Während des Wartens hatte das Ziel auf dem Access Point 0 Objekte, das Ledger zeigte `INGEST_LISTED`. 27 s nach dem Start freigegeben; beide `INGEST_VERIFIED` | 38,1 s für die Ausführung (2,2 s für den Freigabeeintrag, 7,4 s für Kopie und Prüfung) |
| Ablehnung (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. 0 Objekte auf dem Access Point; das Ledger blieb `INGEST_LISTED` | 0,7 s von der Ablehnung bis zum Ende |
| Freigabe durch den als Starter angegebenen Principal | `APPROVAL_REFUSED`. 0 Objekte auf dem Access Point; das Ledger blieb `INGEST_LISTED` | 1,7 s von der Freigabe bis zum Ende |
| Ablauf der Freigabefrist (`ApprovalTimeoutHours=1`) | Das Warten auf die Freigabe endete 1 h 0 min 0 s nach der Anforderung mit `States.Timeout`, danach `REJECTED_OR_TIMED_OUT`. 0 Objekte auf dem Access Point; das Ledger blieb `INGEST_LISTED`. Der Parameter mit dem Task-Token war gelöscht | 1,6 s vom Ablauf bis zum Ende (3.602,5 s für die Ausführung) |
| S3 Glacier Flexible Retrieval 256 KiB, `tier: Expedited` | `Expedited` wurde akzeptiert, ein Wechsel zu `Standard` war nicht nötig. Die Wiederherstellung wurde 0,8 s nach Laufbeginn angefordert. Die erste Prüfung (61 s, Intervall eine Minute) fand sie nicht fertig, die zweite (122 s) fertig, und das Objekt endete als `INGEST_VERIFIED` | 128,2 s für die Ausführung |
| Der Access Point hat den Schlüssel bereits (dort 64 B, an der Quelle 128 B) | `EXISTS`. Die Datei auf dem Access Point blieb bei 64 B. Das Ergebnis war `COMPLETED` | 5,0 s für die Ausführung |
| Mit POSIX-Metadaten (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` und ein `reapply.sh`. Direkt nach dem Kopieren zeigte NFS 0:1 und Modus 644. Nach `reapply.sh` als root: 1234:5678, Modus 640, mtime 2020-01-02 03:04:05 UTC; das SHA-256 blieb unverändert | 5,9 s für die Ausführung |
| 10 MiB mit Multipart-SHA-256 gespeichert (nicht als Wert des ganzen Objekts verwendbar) | Vor dem Kopieren las die Funktion `ingest` die Quelle und berechnete SHA-256 und CRC64NVME (0,6 s). `INGEST_VERIFIED`. Das SHA-256 über NFS entspricht dem der Quelle | 6,3 s für die Ausführung |
| 54.525.952.000 B (etwa 50,8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. 0 Objekte auf dem Access Point. Der `s3Uri` steht im Ergebnis, das `outcome` ist `COMPLETED_WITH_ERRORS` | 5,1 s für die Ausführung |
| 5.452.595.200 B (etwa 5,08 GiB, S3 Standard, Fargate) | Fargate führte Kopie und Rücklesen aus. `INGEST_VERIFIED`. Das SHA-256 über NFS entspricht dem der Quelle. Eigentümer 0:1, Modus 644 | 257,8 s für die Ausführung (Kopier-Task 150 s, Rücklese-Task 102 s) |

In dieser Prüfung trug jedes neue, per `PutObject` in S3 abgelegte Objekt einen CRC64NVME, obwohl keine Prüfsumme angefordert wurde (`ChecksumType` von `HeadObject` war `FULL_OBJECT`). Der Pfad, der die Quelle liest und den Wert vor dem Kopieren berechnet, lief deshalb nur für ein Objekt, das mit Multipart-SHA-256.
### Wiederaufnahme nach einem unterbrochenen Löschvorgang
Eine Lambda-Funktion, die mitten im Löschen stehen bleibt oder ihre Wiederholungen aufgebraucht hat, kann Einträge im Ledger als `DELETING` oder `APPROVED` zurücklassen. Das Ergebnis zeigt dies als `COMPLETED_WITH_ERRORS`, `stuckDeleting` und `notDeleted`, und `FilesStuckDeletingAlarm` schlägt an. Wird die Archiv-State-Machine mit derselben `runId` und `"resume": true` gestartet, führt sie `reconcile` aus, das die Einträge wie unten beschrieben abschließt, und fordert dann für die verbleibenden Dateien eine neue Freigabe an.
| Ledger | Access Point | Ergebnis |
|---|---|---|
| `DELETING` | Keine Datei | `DELETED` (das Löschen war erfolgt; `reconciled: true`) |
| `DELETING`, `APPROVED` | Datei vorhanden, ETag und Größe gleich dem Ledger | Zurück zu `VERIFIED`; das Löschen braucht eine neue Freigabe |
| `DELETING`, `APPROVED` | Datei vorhanden, weicht vom Ledger ab | `CHANGED` |
| Beide | Die Ausführung, die den Eintrag hält, läuft noch | Unberührt |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
Muss ein als `DELETING` zurückgebliebener Eintrag zurückgeholt werden, stellt ihn die State Machine für die Wiederherstellung aus der Kopie im Archiv-Bucket wieder her.
## Freigabe
Die Benachrichtigung enthält das Task-Token nicht. Das Token liegt in einem SecureString im Systems Manager Parameter Store (`/<stack>/approvals/<runId>`). Freigebender ist, wer diesen Parameter lesen und `states:SendTaskSuccess` aufrufen darf.
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# Reject:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
Nach der Freigabe vergleicht die Funktion `approval` `approver` mit `requestedBy` der Start-Eingabe (`RequireSeparateApprover=true`, Standard). Derselbe Principal beendet den Lauf als `APPROVAL_REFUSED`, ohne etwas als `APPROVED` zu markieren. Ein Rollen-ARN und der ARN einer Sitzung dieser Rolle gelten als derselbe Principal. Andernfalls wird jede aufgeführte Datei im Ledger zu `APPROVED` mit `approvedBy`, `approvedAt` und dem Ausführungs-ARN. Die Funktion `delete` löscht nur Dateien mit diesem Eintrag; ein direkter Aufruf löscht nichts, was ihn nicht hat.

`approver` und `requestedBy` werden beide von den Aufrufern angegeben. `deletedBy` im Ledger wird aus `approvedBy` übernommen. Die Principals, die tatsächlich gestartet und freigegeben haben, stehen in den CloudTrail-Ereignissen `StartExecution` und `SendTaskSuccess`. Um die Funktionstrennung je Principal zu gewährleisten, trenne die startenden und die freigebenden Rollen in IAM. Der Vergleich von Starter und Freigebendem vergleicht zwei angegebene Werte. Er erzwingt nicht, dass ein anderer Principal freigegeben hat, und dieses Dokument behauptet das nicht. Die nachträgliche Kontrolle ist `userIdentity` in CloudTrail: gleiche die Principals ab, die `StartExecution` und `SendTaskSuccess` ausgeführt haben.
### Gültigkeit der Freigabe und Task-Token
Die Funktion `delete` löscht nur Einträge, deren Ledger-Status `APPROVED` ist, deren `approvalExecutionArn` der aktuellen Ausführung entspricht und deren `approvedAt` höchstens `ApprovalValidityHours` (Standard 24 Stunden) zurückliegt. Wird eine Ausführung nach der Freigabe gestoppt, bleiben die `APPROVED`-Einträge zwar stehen, passen aber nicht zum `claim` einer anderen Ausführung; ein direkter Aufruf der Funktion `delete` liefert daher `NOT_APPROVED`. Eine ältere Freigabe wird ebenso abgelehnt. `reconcile` setzt die übrigen Einträge auf `VERIFIED` zurück. Auch ein `claim`, der die ARN der gestoppten Ausführung selbst ist (das Ledger zeigt sie), wird abgelehnt, sofern diese Ausführung nicht `RUNNING` ist. Der Aufruf wird ebenfalls abgelehnt, wenn der Zustand der Ausführung nicht gelesen werden kann.

Das Task-Token wird gelöscht, wenn die Freigabe angenommen wird (Funktion `approval`), wenn die Freigabe durch denselben Principal wie den Starter abgelehnt wird, und nach einer Ablehnung, einem Timeout oder einer fehlgeschlagenen Ausführung (`summarize`). Ein Token, das eine Ausführung ohne Erreichen von `summarize` hinterlassen hat, löscht `watchdog`, sobald es älter ist als das Freigabe-Timeout plus eine Stunde. Das Token ist mit dem kundenverwalteten KMS-Schlüssel des Stacks verschlüsselt (Ausgabe `ApprovalTokenKeyArn`); zum Lesen braucht man `ssm:GetParameter` und `kms:Decrypt` auf diesen Schlüssel.

Beispiel einer IAM-Richtlinie für die Freigaberolle. IAM kann `states:SendTaskSuccess` und `states:SendTaskFailure` nicht auf eine Ressource begrenzen ([Step-Functions-Autorisierungsreferenz](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), abgerufen am 2026-11-26) [E-024]; sie lassen sich also nicht auf die Ausführungen dieser State Machine beschränken. Wer das Token hält, kann diese Ausführung beantworten, einschränken lässt sich daher der Weg zum Token. Vergib `StartExecution` nicht an diese Rolle.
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
## Manipulationserkennung für Freigabeaufzeichnungen
Das Ledger und die Manifeste sind einfache Daten: Wer in die Tabelle oder den Bucket schreiben darf, kann ändern, wer einen Lauf freigegeben hat oder welche Prüfsumme eine Datei hat, und die `delete`-Funktion folgt der Änderung. Mit `ApprovalSigning=true` (Standard) wird jede angenommene Freigabe mit einem asymmetrischen AWS-KMS-Schlüssel signiert und mit der vorherigen Signatur verkettet; `delete` prüft die Signatur, bevor es löscht. Der Entwurf erweitert zwei veröffentlichte Mechanismen: Die [CloudTrail-Protokolldatei-Integritätsprüfung](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) signiert stündlich eine Digest-Datei, deren Signatur die Signatur des vorherigen Digests abdeckt ([eigene Prüfung](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)); bei der [asymmetrischen Signatur mit AWS KMS](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/) bestimmt die Schlüsselrichtlinie, wer signieren darf, und jeder [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html)-Aufruf wird in CloudTrail protokolliert. Das Verfahren erkennt eine Änderung, es verhindert sie nicht; das Muster verwendet weder S3 Object Lock noch eine andere Aufbewahrungseinstellung.
### Was signiert wird, wer signiert und wer prüft
Nimmt die Funktion `approval` eine Freigabe an (nach der Prüfung des Freigebenden, bevor ein Eintrag `APPROVED` wird), erzeugt sie eine kanonische JSON-Nutzlast (sortierte Schlüssel, keine Leerzeichen, UTF-8, keine Gleitkommazahlen) und signiert deren SHA-256 mit dem Schlüssel des Stacks (`ECC_NIST_P256`, `ECDSA_SHA_256`). Die Nutzlast enthält `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (derselbe Wert wie im Ledger), `manifestKey`, `manifestSha256` (SHA-256 des gespeicherten Manifest-Objekts), `items` (key, size, ETag, sha256 und crc64nvme wie im Ledger, nach key sortiert) und `prevSignature`. Der Datensatz `manifests/<runId>-approval-signed.json` enthält die Nutzlast, `payloadSha256`, die Base64-`signature`, `keyId` und `signingAlgorithm`. Jeder freigegebene Ledger-Eintrag erhält `approvalSigKey` und `approvalPayloadSha256`.
`prevSignature` ist die Signatur des Kettenkopfs, des Ledger-Eintrags `#CHAIN`/`head`. Der Kopf wird mit einem bedingten Schreibvorgang weitergesetzt, der die vorherige Signatur verlangt; zwei gleichzeitige Freigaben können so nicht denselben Vorgänger fortsetzen. Die unterlegene liest den neuen Kopf und signiert erneut, bis zu 10-mal, danach schlägt die Freigabe fehl und nichts wird `APPROVED`. Eine Wiederholung derselben Freigabe (Step Functions wiederholt die Aufgabe) verwendet den Datensatz des ersten Versuchs weiter. Ein `runId`, für den bereits ein Datensatz einer anderen Ausführung oder eines anderen Freigebenden existiert, wird abgelehnt.
| Operation | Wer | Durchsetzung |
|---|---|---|
| `kms:Sign` | Nur die Rolle der Funktion `approval` | Schlüsselrichtlinie. Die Anweisung für das Konto-Root nennt nur Verwaltungsaktionen und nicht `kms:Sign`; eine IAM-Richtlinie kann das Signieren daher niemand anderem gewähren |
| `kms:Verify`, `kms:GetPublicKey` | Die Rolle der Funktion `delete` und, wenn gesetzt, `AuditPrincipalArn` | Schlüsselrichtlinie und dieselben Berechtigungen in den IAM-Richtlinien der Rollen |
| Schlüsselverwaltung | Das Konto-Root (Änderung der Schlüsselrichtlinie, Löschplanung) | CloudTrail protokolliert `PutKeyPolicy` und `ScheduleKeyDeletion` |
Vor `DeleteObject` (nach den Prüfungen von Claim und Gültigkeit) liest die Funktion `delete` den Datensatz, den der Eintrag nennt, berechnet den Digest aus `payload` neu, ruft `kms:Verify` mit der Schlüssel-ID des Stacks auf (nicht mit der `keyId` aus der Datei, die änderbar ist) und vergleicht den Ledger-Eintrag mit dem signierten Eintrag: `approvedBy`, `approvedAt`, Execution-ARN, `requestedBy`, Größe, ETag und Prüfsumme. Ein fehlender Datensatz, ein fehlgeschlagenes oder nicht erreichbares `kms:Verify` oder jede Abweichung ergibt `NOT_APPROVED` mit dem Status `approval signature invalid`; nichts wird gelöscht. Mit `ApprovalSigning=false` wird kein Schlüssel erstellt und beide Funktionen verhalten sich wie zuvor.
Kosten: ein asymmetrischer KMS-Schlüssel, eine `Sign`-Anfrage pro Freigabe und eine `Verify`-Anfrage pro Datei, die `delete` löschen soll (der geprüfte Datensatz wird innerhalb eines Aufrufs zwischengespeichert, und ein Aufruf behandelt eine Datei). Einen Preis nennt dieses Dokument nicht; nehmen Sie ihn für Ihre Region und das Datum von der [AWS-KMS-Preisseite](https://aws.amazon.com/kms/pricing/). Was auf AWS bestätigt wurde, steht unter [Ergebnisse auf AWS](#ergebnisse-auf-aws).
### Das Audit-Werkzeug ausführen
`tools/verify_approval_chain.py` listet alle `*-approval-signed.json` auf, ordnet sie nach `approvedAt`, prüft jede Signatur, prüft, dass jede `prevSignature` der Signatur des vorherigen Datensatzes entspricht und dass die letzte Signatur dem Kettenkopf im Ledger entspricht, und berechnet `manifestSha256` aus dem aktuell gespeicherten Manifest neu. Es gibt pro Datensatz eine Zeile `OK` oder `BREAK` aus und endet bei jedem Bruch mit Exit-Code 1. Es braucht `s3:GetObject` und `s3:ListBucket` auf dem Archiv-Bucket, `dynamodb:GetItem` auf dem Ledger und `kms:Verify` (mit `--offline-public-key` entfällt dies).
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### Abgleich mit CloudTrail
Die Signatur deckt Ledger und Manifest ab, nicht die handelnden Personen. Diese Prüfungen verbinden die Datensätze mit dem, was CloudTrail gesehen hat:
1. Verwenden Sie einen Trail, der das Verwaltungsereignis `SendTaskSuccess` und die S3-Datenereignisse des Access Points aufzeichnet, mit aktivierter Protokolldatei-Integritätsprüfung.
2. Führen Sie regelmäßig `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>` aus.
3. Vergleichen Sie `approvedBy` im Ledger mit der `userIdentity` des `SendTaskSuccess`-Ereignisses derselben Ausführung.
4. Vergleichen Sie die Zahl der `DELETED`-Einträge mit den `DeleteObject`-Ereignissen der Rolle der Funktion `delete`, und die `kms:Sign`-Ereignisse der Rolle der Funktion `approval` mit der Zahl der signierten Datensätze.
### Nicht erkannte Fälle
- Ein Prinzipal, der die Rolle der Funktion `approval` annehmen kann, kann `kms:Sign` aufrufen und einen neuen gültigen Datensatz signieren.
- Wird das gesamte Konto gelöscht, verschwinden Datensätze, Ledger und Schlüssel zusammen.
- Eine Änderung wird beim nächsten `delete`-Aufruf für diese Datei oder beim nächsten Audit-Lauf gefunden, nicht im Moment der Änderung.
- `approver` und `requestedBy` sind von den Aufrufern angegebene Werte; die Signatur legt sie fest, beweist sie aber nicht.
- Wird der Ketten-Kopf-Eintrag im Ledger gelöscht, wird die nächste Freigabe akzeptiert und ihre Dateien werden gelöscht, weil die Funktion `delete` nicht prüft, ob die Kette lückenlos ist. Dieser Datensatz hat ein leeres `prevSignature`, und nur das Audit-Werkzeug meldet `BREAK`
### Ergebnisse auf AWS
Umgebung: ap-northeast-1, 2026-11-29, ein Stack mit `ApprovalSigning=true`, Läufe mit 2 oder 3 Dateien zu je 256 KiB, Archivklasse S3 Glacier Flexible Retrieval, FSx for ONTAP S3 Access Points auf einem NFS-Volume. Für die abgelehnten Fälle wurde die Funktion `delete` direkt aufgerufen, während die freigebende Ausführung noch lief.
| Prüfung | Ergebnis |
|---|---|
| Normaler Lauf | Signierter Datensatz geschrieben. `aws kms verify --message-type DIGEST` auf seinen `payloadSha256` gab `SignatureValid: true` zurück; ein Digest aus lauter Nullen ergab `KMSInvalidSignatureException` |
| `approvedBy` im Ledger nach der Freigabe geändert | `NOT_APPROVED` (`approval signature invalid`); die Datei blieb auf dem Volume |
| Größe eines Eintrags im signierten Datensatz um 1 erhöht | Gleiche Ablehnung; die Datei blieb |
| Signierter Datensatz gelöscht | Gleiche Ablehnung. Nachdem der Datensatz zurückgelegt war, wurde dieselbe Datei gelöscht |
| Audit-Werkzeug, `--key-id` und `--offline-public-key` | `OK` für eine Kette aus 6 Datensätzen. Mit geändertem mittlerem Datensatz: `BREAK` (`payloadSha256 does not match the payload`) und Exit-Code 1; die Nachbarn `OK` |
| CloudTrail | 6 `SendTaskSuccess`-Ereignisse, alle von der freigebenden Rolle, passend zu `approvedBy`. 6 `kms:Sign`-Ereignisse der Rolle der Funktion `approval` für 6 signierte Datensätze. 8 `DeleteObject`-Datenereignisse der Rolle der Funktion `delete` für die 8 `DELETED`-Einträge, keine für die abgelehnten Dateien. `validate-logs` meldete Digest- und Protokolldateien des Datenereignis-Trails als gültig |
| Signierter Datensatz eines Laufs durch eine Kopie des gültigen Datensatzes eines anderen Laufs ersetzt | Das Audit-Werkzeug meldete `BREAK` (`prevSignature` ist nicht die Signatur des vorherigen Datensatzes; der Ketten-Kopf weicht ab) und Exit-Code 1. Nach dem Zurückholen der früheren Objektversion war es wieder `OK` |
| Ketten-Kopf-Eintrag im Ledger gelöscht | Das Audit-Werkzeug meldete `BREAK` (kein Ketten-Kopf-Eintrag) und Exit-Code 1 |
| Nächste Freigabe nach diesem Löschen | Akzeptiert, und ihre Dateien wurden gelöscht (die Funktion `delete` prüft die Kontinuität der Kette nicht). Der Datensatz hatte ein leeres `prevSignature`, und das Audit-Werkzeug meldete dafür `BREAK` |
Die Ereignisse `kms:Sign` und `SendTaskSuccess` wurden aus dem CloudTrail-Ereignisverlauf gelesen, weil der Trail für Verwaltungsereignisse in diesem Konto die Protokolldatei-Integritätsprüfung ausgeschaltet hatte. Schritt 1 des Abgleichs setzt sie voraus.
Nur durch die Unit-Tests (moto) abgedeckt: Änderungen an `approvedAt`, Größe, ETag oder Prüfsumme im Ledger, eine Signatur mit einem anderen Schlüssel, fehlschlagendes oder nicht erreichbares `kms:Verify`, `ApprovalSigning=false`, gleichzeitige Freigaben sowie ein entfernter mittlerer oder letzter Datensatz. Nicht getestet: Drosselung von `kms:Verify` und Läufe mit mehr als 3 Dateien. Die letzten drei Zeilen der Tabelle oben wurden vom 2026-11-29 bis 2026-11-30 (UTC) in derselben Umgebung geprüft.
## Attribute erneut setzen
Am Ende einer Wiederherstellung wird `manifests/<runId>-reapply.sh` geschrieben. Führen Sie es als root auf einem Host aus, der das Volume über NFS einhängt.
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
Das Skript enthält nur `chown`, `chmod` und `touch -d`. Werte aus dem Ledger werden gegen strenge Formate geprüft, und jeder Schlüssel wird durch Quoting zu genau einem Shell-Wort. Ein Wert, der nicht passt, wird zu einem Kommentar und nicht ausgeführt. Ob die ONTAP-REST-API Eigentümer, Gruppe, Modus und Änderungszeit setzen kann, wurde nicht geprüft; dieser Weg ist daher nicht implementiert.
## Bereitstellung
### Voraussetzungen
- Sowohl der Alias als auch der ARN des Access Points (IAM braucht beide Formen; eine Richtlinie nur mit dem Alias wird bereitgestellt, aber zur Laufzeit abgelehnt)
- Eine Access-Point-Richtlinie. Dieser Stack erstellt den Access Point nicht (er erhält einen vorhandenen als Parameter) und verwaltet seine Richtlinie nicht; hänge sie nach dem Deployment wie unten gezeigt an. Auch ohne sie funktionierte es im selben Konto allein mit den IAM-Rollen des Stacks (siehe „In den End-to-End-Läufen bestätigtes Verhalten“). Die Richtlinie ist eine zusätzliche Einschränkung; hänge sie für minimale Rechte an
- Ein Name für den Archiv-Bucket (der Stack legt ihn an: `DeletionPolicy: Retain`, Block Public Access, standardmäßig SSE-S3, optional KMS, EventBridge-Benachrichtigungen aktiv, TLS erforderlich)
- Nur für `selection=ATIME` und die Erfassung von Attributen: VPC, Subnetze, ein Secret mit den ONTAP-Zugangsdaten, der Verwaltungsendpunkt, die Volume-UUID, `OntapVerifySsl`. Das Zertifikat des Verwaltungsendpunkts von FSx for ONTAP ist nicht von einer öffentlichen CA signiert, daher ist der Standard `false` (keine Prüfung). In diesem Modus werden die ONTAP-Zugangsdaten über eine Verbindung gesendet, deren Gegenstelle nicht authentifiziert wird (der Pfad bleibt im VPC). Mit `true` schlägt die Prüfung fehl, und der Lauf stoppt bei der Auswahl (an einem realen System beobachtet). Die Lambda-Funktion im VPC braucht eine Route zu Secrets Manager und S3 (VPC-Endpunkte oder NAT)
- Nur für Dateien über 5 GiB: ein Image in ECR. Der Access Point hat den Ursprung Internet, daher brauchen die Fargate-Subnetze ein NAT-Gateway oder eine öffentliche IP
- Ein bestätigtes Benachrichtigungsabonnement. Ein SNS-E-Mail-Abonnement bewirkt nichts, bis der Empfänger den Bestätigungslink anklickt; ohne Bestätigung sieht niemand die Freigabeanforderung
- Nur für Ingest: der Name des allgemeinen Quell-Buckets (Parameter `IngestSourceBucketName`). Das IAM des Stacks ist auf Lesen und Wiederherstellungsanforderungen für diesen Bucket beschränkt. Ein Quell-Bucket mit SSE-KMS braucht zusätzlich `kms:Decrypt` für die Ingest-Rollen; diese Vorlage fügt es nicht hinzu
### Schritte
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # replace every <PLACEHOLDER>
sam build && sam deploy
```
Hänge nach der Bereitstellung die Access-Point-Richtlinie an. Das Skript erzeugt aus den Rollen-ARNs in den Stack-Ausgaben eine Richtlinie, die `s3:DeleteObject` nur der Rolle der Funktion `delete` und `s3:PutObject` nur den Rollen für die Wiederherstellung gewährt. Ist Ingest bereitgestellt, sind auch die beiden Ingest-Rollen aus den Ausgaben enthalten (die Funktion liest und listet, die State Machine schreibt).
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # no PendingConfirmation left
```
Hat der Access Point bereits eine Richtlinie, ersetzt dies sie; führe die vorhandenen Anweisungen zuvor zusammen.
Für Fargate baue das Image aus dem Repository-Stamm, übertrage es in dein eigenes ECR-Repository und setze `FargateImageUri`.
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
Führe zuerst einen Lauf ohne `dryRun` aus (das heißt `true`).
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
Zum Löschen übergib `"dryRun": false` als JSON-Boolean und trage den startenden Principal in `requestedBy` ein. Der String `"false"` ist ein Eingabefehler, und es wird nichts gelöscht.
## Verzeichnisstruktur
```
archive-verify-delete/
├── template.yaml                # SAM: bucket, ledger, 9 Lambda functions, 2 state machines, Fargate (optional), alarms
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```
Die Fachlogik (Prüfsummen, Eingabeprüfung, Ledger, Prüfung nach der Wiederherstellung) liegt in [`shared/archive_verify/`](../../../shared/archive_verify/) und wird in `shared/tests/` getestet. Lese- und Schreibzugriffe auf den Access Point laufen über `shared/s3ap_helper.py`.
## Lokale Tests
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
Um zu bestätigen, dass eine defekte Löschentscheidung erkannt wird, wurden `test_does_not_delete_when_etag_changed` und `test_does_not_delete_when_size_differs_but_etag_equal` einmal gegen einen Stub ohne ETag-Vergleich ausgeführt; beide schlugen mit `assert 'DELETED' == 'CHANGED'` fehl. Die Prüfung des Freigabeeintrags und der Ausschluss ab 50 GiB wurden testgetrieben geschrieben und einmal gegen den früheren Code ausgeführt, wobei sie mit `assert 'DELETED' != 'DELETED'` und `KeyError: 'skippedTooLarge'` fehlschlugen, bevor sie implementiert wurden.
## Success Metrics
### Outcome
Selten gelesene Dateien nach Prüfung und menschlicher Freigabe in S3-Glacier-Speicherklassen verschieben, die Belegung des Volumes senken und verschobene Dateien über das Ledger finden und wiederherstellen können.
### Metrics
Zielwerte legst du selbst fest; hier werden keine genannt.
| Kategorie | Metrik | Definition |
|---|---|---|
| Business Outcome | Freigegebene Kapazität | Differenz des belegten Speichers des Volumes vor und nach dem Lauf (nach dem Aufräumen der Snapshots). `bytesDeleted` (`-result.json`) ist die Gesamtgröße der gelöschten Dateien, nicht der freigewordene Speicher: Solange Snapshots bestehen, sinkt die Belegung des Volumes nicht, und bei komprimierten oder deduplizierten Daten wird weniger Speicher frei als die logische Größe |
| Business Outcome | Erwartete monatliche Speicherersparnis | (GB, die aus dem Kapazitätspool verschoben wurden × Preisdifferenz) − (Speicher der Archivklasse, Overhead je Objekt, Abrufgebühren). Preise: siehe "Kostenabschätzung" unten |
| Technical KPI | Trefferquote der Prüfung | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Nicht gelöschte Dateien | Summe aus `CHANGED`, `MISMATCH` und `FAILED` |
| Technical KPI | Trefferquote der Wiederherstellungsprüfung | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Ohne Freigabe gelöschte Dateien | Muss 0 sein. `DELETED`-Einträge mit leerem `approvedBy` oder `approvedAt` zählen |
| Cost KPI | Lambda, Fargate, DynamoDB, S3-Anfragen, Zustandsübergänge und Speicher der Archivklasse je Lauf | Mit der Formel unter "Kostenabschätzung" aus einem gemessenen Lauf mit `dryRun=true` und kleinem `maxFiles` schätzen |
| Go / No-Go | Technisch: In einem Lauf in der realen Umgebung ist jede kopierte Datei `VERIFIED`, eine absichtlich erzeugte `CHANGED`-Datei wird nicht gelöscht, eine Selbstfreigabe durch den Starter wird abgelehnt, und wiederhergestellte Dateien sind `RESTORE_VERIFIED`. Geschäftlich: Die erwartete Ersparnis übersteigt den Betriebsaufwand (Freigabeaufwand, Bearbeitung von Wiederherstellungsanfragen); der Einstiegspunkt und die Zielreaktionszeit für Wiederherstellungsanfragen (einschließlich der Wiederherstellungszeit der Klasse) sind festgelegt; die Nutzer sind informiert | Verwende `dryRun=false` auf einem Produktiv-Volume erst, wenn alles erfüllt ist. Lege zuvor fest, wer jeweils entscheidet (Dateneigentümer, Freigebender, Betriebsverantwortlicher) |

Die PoC-Planung und die Prüfungen vor dem Produktivbetrieb stehen in der [Checkliste zur Prüfung vor dem Produktivbetrieb](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) und im [Inventar vor der Migration](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) des FSx for ONTAP Adoption Playbook (beide auf Japanisch). Für den PoC dieses Musters ergeben sich Werte je Datei, wenn `maxFiles` schrittweise auf 20, 200 und 2.000 erhöht und dabei die Dauer der übergeordneten Ausführung, die Zustandsübergänge und die Fargate-Sekunden erfasst werden. Eine PoC-Planungstabelle steht im Playbook unter [Einstieg in der eigenen Umgebung](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方) (auf Japanisch).
### Measurement Method
Verlauf und Logs der Step-Functions-Ausführungen (`/aws/vendedlogs/states/<stack>-archive` und `-restore`, ohne Ausführungsdaten), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, CloudWatch-EMF-Metriken (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`) und das Ledger.

Alarme (alle an das Benachrichtigungs-Topic):

| Alarm | Bedingung |
|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | Eine oder mehr fehlgeschlagene, abgelaufene oder abgebrochene Ausführungen in 5 Minuten |
| `ApprovalPendingAlarm` | Eine Freigabeanforderung wartet länger als `ApprovalAlarmHours` (Standard 24) |
| `FilesStuckDeletingAlarm` | Ein Lauf endete mit `DELETING`- oder `APPROVED`-Einträgen |
| `FilesMismatchAlarm` | Eine archivierte Kopie stimmte nicht überein (`MISMATCH`) |
| `RestoreMismatchAlarm` | Eine wiederhergestellte Datei stimmte nicht mit dem Ledger überein |
Das Benachrichtigungs-Topic wird mit einem vom Kunden verwalteten KMS-Schlüssel verschlüsselt. Der AWS-verwaltete Schlüssel (`alias/aws/sns`) hat eine Schlüsselrichtlinie, die nicht bearbeitet werden kann, und EventBridge und CloudWatch-Alarme können nur dann in ein verschlüsseltes Topic veröffentlichen, wenn ein vom Kunden verwalteter Schlüssel den Service-Principals `kms:GenerateDataKey*` und `kms:Decrypt` erlaubt ([Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), gelesen am 2026-11-26). Der zweite Lauf bestätigte, dass die EventBridge-Fehlerbenachrichtigungen und die Alarmbenachrichtigungen ankommen. [E-022]
## Performance Considerations
Die Standard-Nebenläufigkeit beruht auf der einen Messung unten. Das Übrige sind Entwurfsfaktoren und wurde nicht gemessen.
- Jede Quelldatei wird zweimal gelesen: einmal über den Access Point zum Hashen und einmal serverseitig durch `CopyObject`. Leseanfragen werden berechnet, und bei Daten im Kapazitätspool fallen zusätzlich Gebühren für das Lesen aus dem Kapazitätspool an
- Die Nebenläufigkeit ist `MapConcurrency` (Standard 1, für Archivierung und Wiederherstellung). In einer Messung las eine Lambda-Funktion 5,3 GB (rund 4,94 GiB) in 69,8 Sekunden über den Access Point, rund 76 MB/s in einem Strom, was rund 60 % des Durchsatzes von 128 MBps dieser Umgebung entspricht. Zwei Ströme wären rund 152 MB/s und lägen über dieser Kapazität. Jede Datei wird zweimal gelesen, und dasselbe Volume bedient deine Nutzer, daher ist der Standard 1. Große Dateien bei höherer Nebenläufigkeit stehen im nächsten Punkt. Mit 1.000 Dateien von 256 KiB dauerte `MapConcurrency` 10 insgesamt 7 min 7 s gegenüber 69 min 10 s bei 1. Beobachte vor einer Erhöhung `DataReadBytes` des Dateisystems und die Latenz der Clients während eines Laufs
- 4 Dateien von 2 GiB (`GLACIER`, ein Dry-Run, der hasht und kopiert) wurden zusammen mit einer NFSv3-Sonde auf demselben Volume gemessen, die alle 0,5 Sekunden 4 KiB mit `O_DIRECT` las und 4 KiB mit `O_DSYNC` schrieb (2026-12-06 UTC, `SINGLE_AZ_1` der ersten Generation, 128 MBps, ein Lauf je Einstellung). Beide Läufe lasen 16 GiB, weil jede Datei zweimal gelesen wird. Bei `MapConcurrency` 4 war die Phase aus Hash und Kopie nach 1 min 19 s fertig, die Lesevorgänge des Dateisystems erreichten in der ausgelastetsten Minute etwa 286 MB/s, `NetworkThroughputUtilization` stieg auf 113 % und die CPU auf 43 %. Die Leselatenz der Sonde stieg auf p90 6,0 ms, p99 554 ms und ein Maximum von 575 ms (p50 im Leerlauf 0,9 ms); der Schreib-p99 lag bei 8,3 ms. Bei `MapConcurrency` 1 dauerte die Phase 4 min 30 s, die Lesevorgänge lagen bei etwa 72 MB/s, die Auslastung erreichte 58 % und die CPU 18 %; der Lese-p99 der Sonde war 2,7 ms bei einem Maximum von 4,3 ms. Mit großen Dateien auf einem Dateisystem mit 128 MBps kann ein `MapConcurrency` über 1 dazu führen, dass andere Clients Leselatenzen von Hunderten Millisekunden sehen. Beobachte während eines Laufs `DataReadBytes`, `NetworkThroughputUtilization` und die Latenz der Clients
- Der Standard von 5 GiB für `LargeFileThresholdBytes` folgt aus der Grenze von `CopyObject` mit einer einzelnen Anfrage. Bei der obigen Geschwindigkeit würden die 15 Minuten von Lambda rund 63 GiB abdecken, doch das ist ein einzelner Datenpunkt
- Die Auflistung lädt jedes Ergebnis von `ListObjectsV2` in den Speicher einer einzelnen Lambda-Funktion. Teile ab einigen Millionen Objekten mit `prefix` auf
- `selection=ATIME` durchläuft Verzeichnisse in die Tiefe. Die Scan-Grenze liegt bei 200.000 Einträgen (`ONTAP_SCAN_LIMIT`); darüber hinaus werden Teilergebnisse zurückgegeben
- Die Wartezeit der Wiederherstellung hängt von der Klasse und `tier` ab. AWS dokumentiert für S3 Glacier Deep Archive innerhalb von 12 Stunden bei Standard und 48 Stunden bei Bulk. `RestoreMaxWaitHours` ist standardmäßig 72. Bei Klassen mit langen Wartezeiten bedeutet ein größeres `RestorePollMinutes` weniger Zustandsübergänge durch Polling. Bei den gemessenen Wiederherstellungen mit `Standard` und `Bulk` dauerte die erste Datei 3 h 10 min bzw. 5 h 28 min, und beim Standardwert 1 von `MapConcurrency` addiert sich die Wartezeit jeder Datei (siehe den Abschnitt zur Wiederherstellung). Bei einer `Standard`-Wiederherstellung durch das Muster dauerte die erste Datei in S3 Glacier Deep Archive etwa 8 h 21 min (`MapConcurrency` 4, siehe den Abschnitt zur Wiederherstellung)
- Fargate-Tasks sind durch `FargateTimeoutSeconds` begrenzt (Standard 7200 s). Jeder Task hat ein `TimeoutSeconds`, und ein Timeout wird wiederholt
## Kostenabschätzung
Die Rechnung wurde für die beiden Läufe mit 1.000 Dateien von 256 KiB gelesen (die Tabelle unten). Unten stehen gemessene Verbrauchswerte und veröffentlichte Bedingungen je Objekt, aus denen sich schätzen lässt.
Zustandsübergänge je Datei in den beiden Läufen (je ein Lauf):

| Ausführung | Zustandsübergänge je Datei | Quelle |
|---|---|---|
| Archivierung, Probelauf | 17 (119 ÷ 7), 18 (72 ÷ 4) | Lauf mit sieben Dateien einschließlich 5,5 GiB; Lauf zu Ausschlüssen und Freigabe |
| Archivierung, echter Lauf (einschließlich Löschen) | 18 (127 ÷ 7), 19,5 (78 ÷ 4) | Gleiche |
| Wiederherstellung (`Expedited`; der Lauf zu Ausschlüssen und Freigabe mit Prüfung) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Gleiche |
Klassen mit langen Wartezeiten fügen bei jedem Poll Übergänge hinzu.
Die Anfragezahlen der Läufe mit 1.000 Dateien stehen im Abschnitt zum Verbrauch oben.

Rechnung der Läufe mit 1.000 Dateien (der ganze Tag 2026-11-30 UTC, ap-northeast-1, Werte auf Kontoebene aus Cost Explorer). Für S3, Lambda und Step Functions lagen keine Daten auf Ressourcenebene vor, daher sind die Werte nicht den beiden Läufen zugeordnet. Weitere S3-Anfragen dieses Tages enthalten Arbeit aus anderen Sitzungen und sind nicht aufgeführt.

| Nutzungsart | Menge | Kosten |
|---|---|---|
| Step-Functions-Zustandsübergänge | 32.975 | 0,82 USD |
| PUT-Anfragen in S3 Glacier Flexible Retrieval | 2.031 | 0,07 USD |
| Lambda | unter 0,001 USD je Nutzungsart | unter 0,001 USD |

Je 1.000 Dateien sind das etwa 0,41 USD für Zustandsübergänge (etwa 16,5 je Datei) und etwa 0,035 USD für PUT-Anfragen in Glacier. Speicher und die Mindestspeicherdauer kommen hinzu. Nimm für die eigene Schätzung die Preise von den Preisseiten für deine Region und dein Datum.
Speicherbedingungen je Objekt ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), gelesen am 2026-11-26):

| Klasse | Mindestspeicherdauer | Overhead je Objekt, Mindestgröße der Abrechnung |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 Tage | Mindestgröße der Abrechnung je Objekt 128 KB |
| S3 Glacier Flexible Retrieval | 90 Tage | 40 KB Metadaten (32 KB zum Preis dieser Klasse, 8 KB zum Preis von S3 Standard) |
| S3 Glacier Deep Archive | 180 Tage | 40 KB Metadaten (gleiche Aufteilung) |
Formel: Monatskosten ≈ Dateien × Übergänge je Datei × Preis je Übergang + Dauer von Lambda und Fargate × Preis + Dateien × (Anfragepreise für `CopyObject`, `HeadObject`, `DeleteObject` und Ähnliches) + Speicher (Daten + Dateien × Overhead) × Preis der Klasse + Abrufgebühren bei der Wiederherstellung. Entnimm die Preise für deine Region und das Datum aus [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) und [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/); hier werden keine genannt.
## Governance Note
> Dieses Muster bietet technische Architekturhinweise. Es ist keine Rechts-, Compliance- oder Regulierungsberatung. Ziehe qualifizierte Fachleute hinzu.
- Prüfergebnisse und Freigabe sind unterstützende Signale für die endgültige Entscheidung einer Person. Es wird keine KI verwendet
- Das Muster erfüllt keine Anforderungen an Aufbewahrung oder Unveränderlichkeit. Object Lock und ähnliche Funktionen werden nicht verwendet, daher kann jeder mit Berechtigung löschen
- Klassifizierung der Ausgaben: Ledger und Manifeste enthalten Dateipfade, Größen, Hashes und Attribute. Ein Pfad kann den Namen einer Person oder eine Patienten- oder Fallkennung enthalten, daher tragen die Ausgaben standardmäßig `data_classification` `RESTRICTED` ("Restricted — Limited access" in `shared/data_classification.py`). Ist die Klassifizierung der Daten selbst strenger, setze den Parameter `DataClassification` darauf. Die Klassifizierung legst du fest. Dateiinhalte gehen in den Archiv-Bucket; behandle sie so, wie die Originaldaten klassifiziert sind
- Human Review: Für jeden Lauf ist eine Freigabe erforderlich. Es gibt keine konfidenzbasierte automatische Freigabe. Standardmäßig wird nichts gelöscht, wenn Starter und Freigebender derselbe Principal sind. Verglichen werden angegebene Werte; das ist kein Identitätsnachweis. Die nachgelagerte Kontrolle ist `userIdentity` in CloudTrail
- IAM: Nur die Rolle der Funktion `delete` hat `s3:DeleteObject` am Access Point, und nur die State Machine für die Wiederherstellung und die Fargate-Task-Rolle der Wiederherstellung haben dort `s3:PutObject`. Der Archiv-Fargate-Task kopiert nur und kann Quelldateien weder löschen noch überschreiben. Kein Principal kann Ledger-Einträge löschen Ist Ingest bereitgestellt, hält auch die Rolle der Ingest-State-Machine `s3:PutObject` auf dem Access Point. Ingest löscht nichts.
- Audit: Freigaben und Löschungen werden im Ledger (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), in `manifests/<runId>-approval.json` sowie im Verlauf und in den Logs von Step Functions festgehalten. CloudTrail erfasst die Löschungen nur, wenn für einen Trail S3-Datenereignisse aktiviert sind. In der Prüfung des Freigabe- und Wiederherstellungspfads (2026-11-28) erfasste ein Trail mit `resources.type` `AWS::S3::AccessPoint` 11 `DeleteObject`-Ereignisse, alle aus der Rolle der `delete`-Funktion
- Anzahl der Kopien: Ohne zweite Kopie ist das Objekt im Archiv-Bucket nach dem Löschen die einzige Kopie. Die Freigabebenachrichtigung weist darauf hin
## Einschränkungen und ungeprüfte Punkte
- Ein direktes Kopieren vom Access Point in einen Bucket in einer anderen Region lieferte `AccessDenied` (ein Access Point, einmal). Die zweite Kopie zielt nur auf Buckets in derselben Region
- Auf einem Volume im UNIX-Stil geprüft. Eine Inhaltsänderung, die Größe und mtime beibehält, wird von der Prüfung von ETag und Größe nicht erkannt (siehe "In den End-to-End-Läufen bestätigtes Verhalten"). Ob `chown` den ETag ändert, wurde nicht geprüft
- Die Erfassung von Attributen nutzt Verzeichnislisten und liest für eine Datei das gesamte übergeordnete Verzeichnis; große Verzeichnisse sind langsam
- Versionierung im Archiv-Bucket ist kein Object Lock. Versionen bleiben erhalten, aber jeder mit Berechtigung kann sie löschen
- Dateien über 50 GiB werden standardmäßig nicht ausgewählt. Mit `allowOversize: true` aufgenommen, fordert eine Wiederherstellung die S3-Glacier-Wiederherstellung an, kopiert sie aber nicht in den Access Point, und das Ledger vermerkt `RESTORED_IN_BUCKET`; lade sie über den Schlüssel im Bucket herunter
- `requestedBy` und `approver` sind angegebene Werte. Prüfe die Trennung je Principal mit IAM und CloudTrail
- Ingest liest pro Stack einen Quell-Bucket (`IngestSourceBucketName`). Ein Lauf nimmt höchstens 1.000 Objekte, und eine einzige Lambda-Funktion führt die `HeadObject`-Aufrufe der Liste aus. Einen unterbrochenen Lauf kann man nicht fortsetzen; für denselben Inhalt verwenden Sie eine neue `runId`. Bereits kopierte Schlüssel kommen als `EXISTS` zurück
- Für Ingest nicht gemessen (Grund: technisch schwierig oder außerhalb dieser Prüfung): `INGEST_MISMATCH`, wenn die Kopie von der Quelle abweicht (nur Unit-Tests; es gibt keine Möglichkeit, eine Kopie absichtlich zu beschädigen), ein Quell-Bucket mit SSE-KMS, S3 Glacier Deep Archive sowie die Stufen `Standard` und `Bulk`, ein Lauf mit 1.000 Objekten und ein geändertes `MapConcurrency`, die Signaturprüfung eines Ingest-Freigabeeintrags mit `tools/verify_approval_chain.py` (der verwendete Principal war nicht `AuditPrincipalArn`; der Kettenkopf stimmte überein) und Ingest mit `ApprovalSigning=false`
## Zugehörige Dokumente
- [Architecture (EN)](docs/architecture.en.md)
- [Hinweise zur Kompatibilität von S3 Access Points](../../../docs/s3ap-compatibility-notes.md)
- [Vergleich von 9 Mechanismen zum Verschieben von Dateien in Archivklassen](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (auf Japanisch)

---

<!-- playbook-reading:start -->
## Vor dem Produktivbetrieb lesen

Wie sich die nach der Bereitstellung auftretenden Einschränkungen in Entwurfsentscheidungen übersetzen, steht im [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) beschrieben. Liegt derselbe Inhalt an zwei Stellen, überlebt die nicht mehr gepflegte Kopie die korrigierte.

- [Datennutzung](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — Einschränkungen des Zugriffs über einen Access Point (alle Patterns)
- [Datensicherung](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — wo sich die Entscheidungen für dieses Pattern häufen
- [Aufbauen](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — vor dem Produktivbetrieb durchgehen (alle Patterns)
<!-- playbook-reading:end -->
