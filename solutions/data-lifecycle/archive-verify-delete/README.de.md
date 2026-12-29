# archive-verify-delete: Archiveless-Workflows für Archivierung und Ingest mit Prüfung und Freigabe

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | Deutsch | [Español](README.es.md)

📚 **Dokumentation**: [Architektur (JA)](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## Überblick

![Zweizeiliges Diagramm. Archivierung: Dateien eines Amazon-FSx-for-NetApp-ONTAP-Volumes werden über S3 Access Points in einen S3-Bucket kopiert; nach Konsistenzprüfung und Freigabe werden die Originale gelöscht. Ingest: Objekte eines S3-Buckets werden über S3 Access Points in das Volume kopiert, es wird nichts gelöscht.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Version mit dunklem Hintergrund](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

Auf einem Volume (dem Ort, an dem die Dateien liegen) von Amazon FSx for NetApp ONTAP (FSx for ONTAP, ein verwalteter Dateispeicherdienst von AWS) bleiben zum Beispiel Dateien abgeschlossener Projekte jahrelang liegen, obwohl sie kaum jemand öffnet, und belegen weiter Kapazität. Umgekehrt möchte man manchmal Daten aus S3 unter Dateizugriffsrechten und den ONTAP-Auditprotokollen nutzen.

Archiveless ist die Idee, dass Nutzer (die Menschen, die die Dateien verwenden) sich nicht darum kümmern müssen, wo archivierte Daten liegen und welche Ressourcen sie halten, so wie Serverless sie davon entlastet, wo Server stehen und welche Ressourcen sie betreiben. Das „less“ hat dieselbe Bedeutung wie bei Serverless: Die Server verschwinden nicht, Nutzer müssen sich nur nicht mehr um ihren Standort kümmern. Das Archiv bleibt ebenfalls bestehen; Nutzer müssen nur nicht mehr verwalten, wo es liegt.

archive-verify-delete (dieser Code) setzt die Idee zwischen FSx for ONTAP und Amazon S3 um. Er hat zwei Prozesse, den Archivierungsprozess (Volume nach S3 Glacier) und den Ingest-Prozess (S3 nach Volume); der Name Archiveless steht für beide.

- **Archivierung**: Selten genutzte Dateien des Volumes werden in einen Bucket mit einer S3-Glacier-Speicherklasse (eine günstige Klasse für die Langzeitaufbewahrung) kopiert. Eine Integritätsprüfung bestätigt, dass jede Kopie ihrem Original entspricht; nachdem eine Person freigegeben hat, werden die Originaldateien vom Volume entfernt, wodurch Kapazität frei wird.
- **Ingest**: Daten aus S3 werden als Dateien auf das FSx-for-ONTAP-Volume kopiert. Die Dateien stehen dann unter Dateizugriffsrechten (Windows-ACL, UNIX-Eigentümer) und den ONTAP-Auditprotokollen. Es wird nichts entfernt.

Das „delete“ im Namen archive-verify-delete bezeichnet den Schritt, der in der Archivierung die Originaldateien entfernt. Der Ingest entfernt nichts.

Beide Prozesse sind serverlose Workflows mit Prüfung und Freigabe auf Basis von AWS Step Functions (ein Workflow-Dienst) und AWS Lambda (ein Dienst zur Ausführung von Funktionen). Die Dateien des Volumes werden über S3 Access Points (ein Zugang, der ein Volume über die S3-API bereitstellt) gelesen und geschrieben.

**Was Archiveless abdeckt.** Das bedeutet keinen transparenten Zugriff. Eine archivierte und entfernte Datei lässt sich unter dem ursprünglichen Pfad nicht öffnen.

**Die Wartezeit beim Zurückholen.** Zum Zurückholen starten Sie eine Wiederherstellung und warten auf die Abrufphase (Retrieval) des S3-Glacier-Objekts. Die Wartezeit beträgt Minuten bis 48 Stunden, je nach Speicherklasse und `tier` (der S3-Glacier-Einstellung für die Abrufgeschwindigkeit). Nutzer müssen diese Wartezeit akzeptieren.

**Was das Nachverfolgen des Speicherorts erspart.** Ein Ledger (eine DynamoDB-Tabelle) hält fest, wohin jede Datei gegangen ist. State Machines (Step-Functions-Workflows) kopieren, prüfen die Integrität, entfernen, stellen wieder her und nehmen Daten auf. Im Betrieb starten Menschen Läufe und geben sie frei. Hinzu kommen die Einrichtung (die Richtlinie des Access Points und, vor einem Ingest, die ACL des übergeordneten Ordners) und nach einer Wiederherstellung das erneute Setzen von Eigentümer, Modus und Änderungszeit auf einem Host, der das Volume per NFS einbindet. In diesem Dokument heißen die Personen, die Läufe starten und freigeben, „Betreiber“ ([In diesem Dokument verwendete Begriffe](#in-diesem-dokument-verwendete-begriffe)).

**Was Sie bekommen.** Wiederverwendbaren Code. Eine AWS-SAM-Vorlage legt 2 State Machines (`archive` und `restore`) an, dazu `ingest` nur, wenn `IngestSourceBucketName` gesetzt ist. Es entstehen bis zu 10 Lambda-Funktionen; die Funktionen für Ingest und ONTAP REST gibt es nur mit den zugehörigen Parametern. Der Code liegt im Repository FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns (dem Pattern-Repository) unter `solutions/data-lifecycle/archive-verify-delete/`.

**Für wen.**

- Leserinnen und Leser, die entscheiden, ob es ihre Organisation betrifft (IT-Administratoren, Planer, Führungskräfte): Dieser Überblick zeigt, ob Sie das Problem „Kapazität auf einem Volume freigeben“ oder „S3-Daten unter Dateirechten und Audit nutzen“ haben. Vor dem Entfernen einer Datei steht immer die Freigabe durch einen Menschen.
- Ingenieure, die es einsetzen: Sie können die AWS CLI und die AWS SAM CLI nutzen und S3 Access Points an ein FSx-for-ONTAP-Volume anhängen.

**So fangen Sie an.** Beginnen Sie mit einem der beiden Wege. Die Voraussetzungen (Werkzeuge, Berechtigungen, Bedingungen des Access Points) stehen in [Voraussetzungen](#voraussetzungen).

- Archivierung: Beginnen Sie mit einem Dry Run von höchstens 5 Dateien. Er entfernt keine Originaldatei, und Sie legen nur 4 Werte fest. [Der erste Dry Run](#der-erste-dry-run)
- Ingest: Nehmen Sie ein paar Objekte auf und warten Sie zuerst auf die Freigabe eines Betreibers. Vor der Freigabe wird nichts kopiert. [Erster Ingest-Lauf](#erster-ingest-lauf)

### Geprüfter Umfang und Grenzen, die die Entscheidung beeinflussen

**Geprüfter Umfang.** Unit-Tests und Läufe auf echten AWS-Ressourcen in der Region Tokio (ap-northeast-1). Was geprüft wurde und was nicht, steht in [Messprotokoll](#messprotokoll) und [Einschränkungen und ungeprüfte Punkte](#einschränkungen-und-ungeprüfte-punkte).

**Grenzen, die die Entscheidung beeinflussen.**

- Eine archivierte und entfernte Datei lässt sich unter dem ursprünglichen Pfad nicht öffnen. Beim Zurückholen dauert das Warten auf den Abruf Minuten bis 48 Stunden. Die 48 Stunden sind die übliche Dauer von S3 Glacier Deep Archive `Bulk` in der AWS-Dokumentation, keine garantierte Obergrenze (siehe `ApprovalValidityHours` und `RestorePollMinutes` in [Parameter auswählen](#parameter-auswählen)). Die Wartezeit gilt je Datei. Der Standard-`tier` von `restore` ist `Bulk` und der Standardwert von `MapConcurrency` ist 1; deshalb addieren sich die Wartezeiten mehrerer Dateien ungefähr zur Dateizahl mal der Wartezeit einer Datei. Die Formel für die Schätzung steht in der Zeile „Wartezeit der Wiederherstellung beim Ingest und Gültigkeitsdauer der Freigabe“ der [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb).
- Es ist kein Backup. Es gibt eine Kopie (zwei, wenn Sie einen zweiten Bucket festlegen) und keinen Wiederherstellungspunkt zu einem bestimmten Zeitpunkt ([Aufgabenteilung mit dem Backup](#aufgabenteilung-mit-dem-backup)).
- Dieser Code richtet auf dem Archiv-Bucket keine Unveränderlichkeitsfunktion ein ([Aufbewahrungsdauer und Unveränderlichkeit](#aufbewahrungsdauer-und-unveränderlichkeit)).
- Die Bedingungen, unter denen dieser Code passt oder nicht passt, stehen in der Tabelle in [Wann dieses Pattern passt und wann nicht](#wann-dieses-pattern-passt-und-wann-nicht).

### Lesereihenfolge

Wenn Sie den Code einsetzen, lesen Sie in dieser Reihenfolge.

| Phase | Wo | Was Sie bekommen |
|---|---|---|
| 1. Voraussetzungen prüfen | [Voraussetzungen](#voraussetzungen) | Werkzeuge, Berechtigungen und Bedingungen des Access Points |
| 2a. Erster Lauf (Archivierung) | [Der erste Dry Run](#der-erste-dry-run) | Bis zu 5 Dateien kopieren und prüfen, ohne die Originale zu entfernen. Sie legen nur 4 Werte fest |
| 2b. Erste Entfernung (Archivierung) | [Die erste Entfernung (Test)](#die-erste-entfernung-test) | 1 bis 3 Testdateien nach der Freigabe tatsächlich entfernen und das Ergebnis prüfen |
| 2c. Die erste Wiederherstellung (Archiv) | [Die erste Wiederherstellung](#die-erste-wiederherstellung) | Eine entfernte Testdatei wiederherstellen und Wartezeit und Ergebnis prüfen |
| 2d. Erster Lauf (Ingest) | [Erster Ingest-Lauf](#erster-ingest-lauf) | `IngestSourceBucketName` ergänzen, bereitstellen und nach der Freigabe ein paar Objekte aufnehmen. Es wird nichts entfernt |
| 3. Werte für Ihre Umgebung | [Parameter auswählen](#parameter-auswählen) | Reihenfolge und Begründung der 37 Parameter |
| 4. Funktionsweise | [Ablauf der Verarbeitung](#ablauf-der-verarbeitung), [Freigaben bearbeiten](#freigaben-bearbeiten) | Zustandsübergänge sowie Freigeben und Ablehnen |
| 5. Vor der Produktion | [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb), [Produktiver Lauf](#produktiver-lauf) | Prüfungen, bevor Sie auf einem Produktions-Volume das Entfernen erlauben. Jede Zeile nennt, ob sie für Archivierung, Ingest oder beides gilt. Danach folgt der produktive Lauf der Archivierung |
| 6. Nachschlagen | [Messprotokoll](#messprotokoll), [Einschränkungen und ungeprüfte Punkte](#einschränkungen-und-ungeprüfte-punkte) | Was geprüft wurde und was nicht |
| Bei Problemen | [Probleme beim ersten Lauf](#probleme-beim-ersten-lauf) | Umgebungsabhängige Fehler: Python, SSO, vorhandene `samconfig.toml` u. a. |

### Funktionsweise im Überblick

**Wie Dateien gelesen und geschrieben werden.** Kopieren, Integritätsprüfung, Entfernen und Wiederherstellen nutzen die S3-API der S3 Access Points. Diese Aufgaben brauchen weder einen NFS-Mount noch eine SMB-Freigabe. Es gibt zwei Ausnahmen. Die Auswahl nach dem letzten Zugriffszeitpunkt (`selection=ATIME`) und das Lesen von Dateiattributen nutzen die ONTAP-REST-API; dafür sind eine Lambda-Funktion in Ihrer VPC, ONTAP-Zugangsdaten und der Management-Endpunkt nötig. Das erneute Setzen von Eigentümer, Modus und Änderungszeit nach einer Wiederherstellung läuft auf einem Host, der das Volume per NFS einbindet.

1. Größe, ETag, SHA-256 und CRC64NVME der Originaldatei im Ledger (einer DynamoDB-Tabelle) erfassen
2. Mit `CopyObject` und angegebener Speicherklasse in den Archiv-Bucket kopieren (der Schlüssel lautet `<ArchivePrefix><runId>/<Originalschlüssel>`)
3. Die vom Bucket zurückgegebene Prüfsumme mit dem Wert im Ledger vergleichen
4. Die Liste der übereinstimmenden Dateien wird von einem Menschen freigegeben. Die Freigabe wird im Ledger als `APPROVED` festgehalten. Ist der Freigebende dieselbe Person wie der Starter, wird die Freigabe abgelehnt (Standard; verglichen werden angegebene Werte, es ist kein Identitätsnachweis)
5. Nur für Dateien, die im Ledger `APPROVED` sind, prüfen, dass ETag und Größe der Originaldatei auf dem Access Point mit dem Ledger übereinstimmen, und erst dann die Originaldatei löschen

Beim Zurückholen sucht das Pattern die Zieldateien im Ledger, fordert die Wiederherstellung der Bucket-Objekte an, wartet auf deren Abschluss und kopiert die Dateien mit `CopyObject` zurück auf den Access Point. Die zurückgeholte Datei wird erneut gelesen und mit SHA-256 und CRC64NVME im Ledger abgeglichen.

### Aufbewahrungsdauer und Unveränderlichkeit
Dieses Pattern verwendet weder S3 Object Lock noch S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock oder Snapshot-Sperren. Auch in der Vorlage kommen sie nicht vor. Es wird keine Aufbewahrungsfrist gesetzt, daher können Objekte im Archiv-Bucket mit entsprechender Berechtigung gelöscht werden. Die Voraussetzungen dieses Patterns und der Vergleich mit anderen Verfahren stehen im [Vergleich von 9 Mechanismen zum Verschieben in Archivklassen](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (auf Japanisch).
### Wann dieses Pattern passt und wann nicht

| Passende Bedingungen | Unpassende Bedingungen (ein anderes Verfahren wählen) |
|---|---|
| Selten genutzte Dateien belegen SSD-Kapazität, und die SSD-Kapazität des Dateisystems lässt sich verkleinern | Bei Dateisystemen der 1. Generation lässt sich die bereitgestellte SSD-Kapazität nur erhöhen, nicht verringern (so steht es in der AWS-Dokumentation). Ich gehe daher davon aus, dass das Verschieben von Dateien den SSD-Preis nicht senkt (meine Folgerung aus dieser Aussage; den Preis habe ich nicht gemessen). Bei der 2. und 3. Generation lässt sich die Kapazität verkleinern, das dauert aber Stunden bis Wochen und pausiert, wenn die SSD-Auslastung 80 % übersteigt ([File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html), geprüft am 2026-12-08). Prüfen Sie zuerst, ob das Tiering über den Kapazitätspool genügt |
| Die Dateigröße beträgt mindestens 128 KiB (die Standard-Untergrenze), und jede Datei ist für sich lesbar | Volumes, die überwiegend kleine Dateien enthalten. S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive fügen je Objekt 40 KB Metadaten hinzu, und S3 Glacier Instant Retrieval berechnet je Objekt mindestens 128 KB ([Vergleich der Amazon-S3-Speicherklassen](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), geprüft am 2026-11-26). Bei kleinen Dateien ist der Zuschlag größer als die Nutzdaten |
| Ein Mensch kann die Liste vor dem Verschieben prüfen, und die Wartezeit auf die Freigabe ist zulässig | Betrieb, der ohne Freigabe automatisch löschen soll. Das Löschen dieses Patterns findet ohne Freigabe nicht statt |
| Das Zurückholen darf Minuten bis Dutzende Stunden dauern (je nach Klasse und `tier`) | Dateien, die offen bleiben und weiter beschrieben werden (Datenbanken, VM-Disk-Images), und Anwendungen, bei denen nur ein Teil tabellarischer Daten verschoben wird |
| Es gibt keine Anforderung an Aufbewahrungsfristen oder Unveränderbarkeit, oder ein anderer Mechanismus erfüllt sie | Anwendungen, bei denen allein dieses Pattern Aufbewahrungsfristen und Unveränderbarkeit (WORM) erfüllen soll. Dieses Pattern verwendet Object Lock und Ähnliches nicht |
| Ein Analysedienst muss die Objekte im Ziel-Bucket nicht direkt lesen | Anwendungen, bei denen archivierte Dateien direkt mit Amazon Athena abgefragt werden sollen. Athena überspringt Objekte der Klassen S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive, solange `read_restored_glacier_objects` nicht je Tabelle auf `true` steht. Auch mit `true` liest Athena nur bereits wiederhergestellte Objekte und stellt nichts selbst wieder her. Die Einstellung gilt nur für Apache-Hive-Tabellen ([Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html), geprüft am 2026-12-08). Diese Zeile gilt für Athena; andere Analysedienste sind nicht behandelt |

### Aufgabenteilung mit dem Backup

Das Archiv dieses Patterns ist kein Backup. Die Kopie liegt einmal im Archiv-Bucket (zweimal, wenn Sie einen zweiten Bucket einrichten), hat keinen Wiederherstellungspunkt zu einem bestimmten Zeitpunkt und ist auch kein Mittel, das ganze Volume zurückzuholen. Wählen Sie das Mittel danach, was Sie schützen wollen.

| Was geschützt werden soll | Passendes Mittel | Bedingungen auf Seiten des Mittels (laut Dokumentation, geprüft am 2026-12-08) |
|---|---|---|
| Rückkehr zu einem Volume-Stand zu einem bestimmten Zeitpunkt nach versehentlichem Löschen oder Beschädigung | Volume-Backups von FSx for ONTAP (automatische tägliche Backups, AWS Backup) | Das Ziel ist ein neues Volume auf einem FSx-for-ONTAP-Dateisystem in derselben Region. Wenn die SSD-Auslastung des Volumes beim Erstellen des Backup-Snapshots über 98 % liegt, schlägt das Backup fehl ([Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)) |
| Einzelne Dateien nach einem kürzlichen versehentlichen Löschen zurückholen | Volume-Snapshots | Sie belegen Kapazität desselben Volumes. Solange ein Snapshot die entfernte Datei festhält, wird nicht die gesamte Größe der Datei frei. In einer Messung senkte das Entfernen einer 1-GiB-Datei, von der nach dem Schreiben ein Snapshot gemacht worden war, die genutzte Kapazität des Volumes um etwa 800 MiB (Volume mit Speichereffizienz, ein Lauf; der Snapshot belegte mehr als die für Snapshots reservierte Kapazität, und der Überschuss ging in die genutzte Kapazität des Volumes). Ohne Snapshot kam die Kapazität innerhalb von 10 Sekunden zurück |
| Replikation auf ein anderes Dateisystem | SnapMirror | Auch das Ziel braucht Kapazität |
| Langzeitaufbewahrung selten genutzter Dateien und Abruf einzelner Dateien | Dieses Pattern | Es erfüllt keine Aufbewahrungsfrist und keine Unveränderbarkeit. Die Wartezeit beim Zurückholen beträgt Minuten bis Dutzende Stunden |

Die automatischen täglichen Backups eines FSx-for-ONTAP-Volumes sind beim Erstellen des Dateisystems standardmäßig aktiviert, die Standard-Aufbewahrungsdauer beträgt 30 Tage (höchstens 90 Tage) (dieselbe Seite). Dateien, die Sie archiviert und gelöscht haben, bleiben in dieser Zeit auch im Backup erhalten. Die Aufbewahrungsdauer lesen Sie mit `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"`. Prüfen Sie vor der Freigabe einer Löschung, ob Vorhandensein und Aufbewahrungsdauer der Backups zur Richtlinie Ihrer Organisation passen.

Eine Übersicht, in welchen Kopien (Snapshots, SnapMirror-Ziele, Backups) die archivierten und entfernten Dateien wie lange erhalten bleiben, und wie sich der Weg schließen lässt, auf dem Snapshots über S3 Access Points gelesen werden, steht im Repository FSx-for-ONTAP-Cyber-Resilience-Patterns unter [Löschanfragen und Kopien, die nach dem Löschen bleiben](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md). Das Vorgehen und die Einschränkungen, wenn ein Wiederherstellungspunkt bis zu seinem Ablauf nicht löschbar bleiben soll, stehen im selben Repository unter [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md). Dieses Muster selbst richtet keine der beiden Sperren ein.

### In diesem Dokument verwendete Begriffe

| Begriff | Bedeutung |
|---|---|
| Nutzer | Eine Person, die die Dateien verwendet. Will sie eine Datei zurück, muss sie die Wartezeit des Abrufs akzeptieren |
| Betreiber | Eine Person, die einen Lauf startet und freigibt. Das sind die täglichen Aufgaben im Betrieb. Die Einrichtung und das erneute Setzen der Attribute nach einer Wiederherstellung erledigen ebenfalls Menschen |
| Principal | Der Aufrufer einer API, etwa ein IAM-Benutzer oder eine IAM-Rolle. „Dieselbe Person hat gestartet und freigegeben“ heißt: derselbe Principal |
| Access Point | Ein Eingang von S3 Access Points, den Sie an ein Volume anhängen. Wie einen S3-Bucket sprechen Sie ihn über einen Alias an (einen Namen, den Sie anstelle des Bucket-Namens verwenden). Der Name des Features lautet „S3 Access Points“ |
| Ledger | Eine DynamoDB-Tabelle mit dem Zustand jeder Datei (`SELECTED`, `VERIFIED`, `APPROVED`, `DELETED` und weitere) sowie Prüfsummen, Attributen und Freigabeprotokoll. Der Schlüssel ist `(runId, key)` |
| `runId` | Die Kennung eines Laufs. Sie ist Teil des Schlüssels im Archiv-Bucket und des Schlüssels im Ledger. Wenn die Eingabe sie nicht angibt, wird der Name der Step-Functions-Ausführung verwendet |
| Kopie | Das im Archiv-Bucket erzeugte Objekt. Die zweite Kopie ist ein weiteres Objekt in einem anderen Bucket derselben Region |
| Dry Run | Ein Lauf mit `dryRun=true`. Er erstellt und gleicht die Kopien ab, löscht die Originaldateien aber nicht. Er wartet ebenfalls auf eine Freigabe |
| Rückholung | Der Vorgang, der Dateien aus den Kopien auf den Access Point des Volumes zurückbringt (Zustandsautomat `restore`). Das Lesbarmachen eines S3-Glacier-Objekts heißt hier „Retrieval“ und ist ein Teil der Rückholung |
| ETag | Der Wert, den S3 für jedes Objekt zurückgibt. Auf FSx for ONTAP S3 Access Points ist er kein Hash des Inhalts. In dieser Umgebung (je eine Messung) änderte er sich, wenn `touch` nur die Änderungszeit änderte; er war für 3 Dateien mit gleicher Größe und gleicher Änderungszeit, aber unterschiedlichem Inhalt identisch; und er änderte sich weder durch `chown` noch durch `chmod`. Dieser Code vergleicht den ETag mit dem Ledger als Signal für eine Änderung von Größe oder Änderungszeit und bestätigt den Inhalt mit SHA-256 und CRC64NVME |
| SHA-256, CRC64NVME | Prüfsummen über den gesamten Dateiinhalt |
| Task-Token | Die Zeichenfolge, die `waitForTaskToken` von Step Functions ausgibt, damit die freigebende Person eine Freigabe oder Ablehnung zurückmelden kann |
| `claim` | Der ARN der aufrufenden Ausführung, den Sie beim Aufruf der Funktion `delete` übergeben. Es werden nur Einträge gelöscht, deren `approvalExecutionArn` im Ledger damit übereinstimmt |
| `reconcile` | Eine Aktion der Funktion `delete` (keine eigene Lambda-Funktion). Sie bringt die nach einer unterbrochenen Löschung übrig gebliebenen Einträge `DELETING` und `APPROVED` in Einklang mit dem Zustand des Access Points. Sie läuft, wenn Sie denselben `runId` mit `"resume": true` starten |
| EMF | Das CloudWatch Embedded Metric Format. Ein Format, das aus Funktionsprotokollen Metriken erzeugt |

## Der erste Dry Run

Ein Dry Run (`dryRun=true`) kopiert die ausgewählten Dateien in den Archiv-Bucket, gleicht sie ab und wartet auf die Freigabe. Die Originaldateien werden nicht gelöscht. Die Kopien liegen jedoch in der Archivklasse, daher fallen deren Speicherpreis und die Mindestspeicherdauer an (`GLACIER` 90 Tage, `DEEP_ARCHIVE` 180 Tage). Verwenden Sie zum Ausprobieren höchstens 5 Dateien. Ein Dry Run mit 7 Dateien, darunter eine mit 5,5 GiB, dauerte 244 Sekunden (einschließlich etwa 70 Sekunden Wartezeit auf die Freigabe; 2026-11-26, 1 Lauf).

### Voraussetzungen

- Werkzeuge: AWS CLI, AWS SAM CLI und Python 3 (für `tools/render_access_point_policy.py` und `tools/verify_approval_chain.py`). `tools/verify_approval_chain.py` importiert `boto3`; installieren Sie es mit `python3 -m pip install boto3` in dem Python, das Sie ausführen. Bei einem Python von Homebrew lehnt PEP 668 `pip install` ab. Legen Sie daher eine virtuelle Umgebung an (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) und führen Sie `.venv/bin/python tools/verify_approval_chain.py ...` aus (am 2026-12-08 mit dem Python 3.15 von Homebrew bestätigt: ohne `boto3` entsteht `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` importiert nur die Standardbibliotheken `argparse`, `json` und `sys`. Die Laufzeit der Lambda-Funktionen ist `python3.13` (`Globals` in `template.yaml`). Ob die lokale Python-Version für `sam build` passt, wurde nicht geprüft. Ohne lokales Python 3.13 können Sie mit `sam build --use-container` im Container bauen (Docker ist nötig; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), geprüft am 2026-12-08). Docker brauchen Sie auch, wenn Sie Dateien über 5 GiB mit Fargate verarbeiten
- Berechtigungen im Bereitstellungskonto: Sie müssen den CloudFormation-Stack sowie die vom Stack angelegten IAM-Rollen, KMS-Schlüssel, Lambda-Funktionen, Step-Functions-Zustandsautomaten, DynamoDB-Tabellen, SNS-Themen, S3-Buckets, CloudWatch-Alarme und EventBridge-Regeln anlegen können. Die erste SAM-Bereitstellung legt auch den S3-Bucket für die Artefakte an (`resolve_s3 = true` in `samconfig.toml`). `capabilities = "CAPABILITY_IAM"` ist nötig, weil der Stack IAM-Rollen anlegt
- Ein Access Point am FSx-for-ONTAP-Volume. Er muss die folgenden 3 Bedingungen erfüllen
  - Der Zustand ist `AVAILABLE`
  - Der Netzwerkursprung ist `Internet`. Die meisten Lambda-Funktionen und Step Functions rufen den Access Point von außerhalb des VPC auf. Ein Access Point mit VPC-Ursprung ist so nicht nutzbar. Der Netzwerkursprung lässt sich nach dem Anlegen nicht ändern; ist er nicht nutzbar, legen Sie einen Access Point mit Internet-Ursprung neu an (die Prüfung und die Form des Fehlers bei VPC-Ursprung stehen in den Prüfpunkten vor dem Produktivbetrieb. Der Lauf dieses Patterns mit VPC-Ursprung wurde nicht gemessen)
  - Der Dateisystembenutzer des Access Points kann die Zieldateien lesen. Bei Läufen, die löschen, muss dieser Benutzer außerdem in das übergeordnete Verzeichnis schreiben können
- Wenn es noch keinen Access Point gibt: An ein bestehendes Volume hängen Sie ihn mit `aws fsx create-and-attach-s3-access-point` oder über die FSx-Konsole an. Voraussetzung ist, dass das Volume eingehängt ist (einen Junction-Pfad hat) ([Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html), geprüft am 2026-12-08). Wenn Sie auch das Dateisystem zum Ausprobieren bereitstellen wollen, erzeugt und löscht die [Testumgebung für das Kopieren über S3 Access Points](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy) (englisch) im Repository FSx for ONTAP Adoption Playbook (im Folgenden Playbook), das die Prüfumgebung dieses Patterns enthält, eine Wegwerf-Umgebung mit einer Vorlage und Skripten. Die Schritte auf Japanisch stehen in der [Notiz zum Neuaufbau](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md). In der Tabelle „Using this environment with archive-verify-delete“ der dortigen README steht, aus welchem Wert dieser Umgebung Sie `AccessPointAlias`, `AccessPointArn`, `VolumeUuid`, `OntapManagementIp`, `OntapSecretArn`, `VpcId` und `SubnetIds` dieses Patterns übernehmen. Lesen Sie zu Kosten und Aufräumen zuerst „Cost“ und „Teardown“ derselben README. Das ist kein Produktiv-Entwurf
- Dateien zum Ausprobieren: höchstens 5 Dateien ab 128 KiB. Kleinere Dateien werden standardmäßig nicht ausgewählt (`MinFileSizeBytes`)
- Den Namen des Archiv-Buckets (der Stack legt ihn neu an) und eine E-Mail-Adresse für Freigabeanfragen

Alias, ARN, Zustand, zugehöriges Volume, Dateisystembenutzer und Netzwerkursprung des Access Points ermitteln Sie mit den folgenden Befehlen. `Type` unter `Identity` ist `UNIX` oder `WINDOWS`, der Benutzername steht unter `Name` von `UnixUser` oder `WindowsUser` (laut `FileSystemIdentity` im Modell der AWS CLI. Eine Ausgabe vom realen System wurde in dieser README nicht geprüft).

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <12-stellige Konto-ID> --name <Name des Access Points> --query NetworkOrigin
```

### Schritte

1. Wechseln Sie im Stammverzeichnis des Repositorys in das Verzeichnis des Patterns und legen Sie `samconfig.toml` an.

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. Ersetzen Sie in `samconfig.toml` nur die folgenden 4 Werte durch Ihre eigenen. Der Rest funktioniert mit den Standardwerten. Bei `AccessPointArn` ersetzen Sie auch die Konto-ID und die Region aus dem Beispiel.

   | Parameter | Wert |
   |---|---|
   | `AccessPointAlias` | Der `Alias` aus dem Befehl zur Abfrage des Access Points, vollständig bis einschließlich `-ext-s3alias` am Ende |
   | `AccessPointArn` | Der `Arn` aus dem Befehl zur Abfrage des Access Points |
   | `ArchiveBucketName` | Der Name des neuen Buckets, den der Stack anlegt. Er muss über alle S3-Konten hinweg eindeutig sein |
   | `NotificationEmail` | Die Adresse, die Freigabeanfragen erhält. Zum bloßen Ausprobieren genügt auch eine Adresse, die nichts empfangen kann (Ergänzung zu Schritt 4) |

   `<stack>` ist der `stack_name` in `samconfig.toml` (im Beispiel `fsxn-s3ap-archive-verify-delete`). In den folgenden Befehlen ersetzen Sie `<stack>` durch diesen Wert. Wenn Sie in einer anderen Region als Tokio (`ap-northeast-1`) testen, setzen Sie `region` in `samconfig.toml` und die Region in `AccessPointArn` auf denselben Wert.

3. Bauen und bereitstellen. Bei der Bestätigung des Change Sets (`confirm_changeset = true`) antworten Sie mit `y`.

   ```bash
   sam build && sam deploy
   ```

   Der Vorgang ist erfolgreich, wenn der Stack-Zustand `CREATE_COMPLETE` erreicht. Endet er mit `ROLLBACK_COMPLETE`, lesen Sie den Grund mit `aws cloudformation describe-stack-events --stack-name <stack>`, löschen den Stack, beheben die Ursache und führen den Vorgang erneut aus. Die Richtlinie des Access Points ist für den Dry Run nicht nötig (im selben Konto gelang er ohne Richtlinie; siehe „Am realen System bestätigtes Verhalten“). Vor dem Produktivbetrieb hängen Sie sie an ([Access-Point-Richtlinie nach der Bereitstellung anhängen](#access-point-richtlinie-nach-der-bereitstellung-anhängen)).
   Wenn Sie `sam deploy` mit einem Profil von IAM Identity Center (SSO) ausführen, kann es mit `Error when retrieving token from sso: Token has expired and refresh failed` enden (SAM CLI 1.169.0, 1 Mal; `aws sts get-caller-identity` gelang zur selben Zeit). Es gelang, nachdem kurzlebige Zugangsdaten in Umgebungsvariablen exportiert worden waren und der Befehl erneut lief.

   ```bash
   eval "$(aws configure export-credentials --format env)"
   sam deploy
   ```

   Das `cp` in Schritt 1 überschreibt eine vorhandene `samconfig.toml`. Enthält das Pattern-Verzeichnis bereits eine `samconfig.toml` und ein `.aws-sam/` aus einem früheren Test und wollen Sie diese nicht weiterverwenden, geben Sie mit `sam build --build-dir <Verzeichnis> --cache-dir <Verzeichnis>` und `sam deploy --config-file <Datei>` andere Orte an (2026-12-09; es gelang, ohne eine Datei im Repository zu ändern, 1 Mal; nicht geprüft wurde, welchen Vorlagenpfad Sie `sam deploy` nach dem Ändern des Ausgabeverzeichnisses von `sam build` geben müssen).


4. Bestätigen Sie das SNS-Abonnement. Klicken Sie in der an `NotificationEmail` gesendeten E-Mail auf den Bestätigungslink. Ohne diesen Klick kommen die E-Mails mit den Freigabeanfragen nicht an, und der Lauf bleibt in der Freigabe-Wartezeit stehen.

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # Es darf kein PendingConfirmation übrig sein
   ```
   Kann `NotificationEmail` keine E-Mails empfangen, läuft auch der Probelauf bis zum Ende durch. Das Task-Token der Freigabe liegt im Parameter Store unter `/<stack>/approvals/<runId>`, und `runId` legen Sie in Schritt 5 selbst fest, daher braucht Schritt 6 keine E-Mail. In diesem Fall kommen weder die Freigabeanfrage noch die E-Mail zum Ergebnis an. Das Abonnement bleibt `PendingConfirmation`. Am 2026-12-08 wurde mit einer nicht empfangsfähigen Adresse unter `example.com` bereitgestellt und bestätigt, dass der Lauf von der Freigabe bis zur Löschung durchläuft (1 Mal). Geben Sie in `NotificationEmail` einen Wert an, der zum `AllowedPattern` des Parameters passt.


5. Starten Sie den Dry Run. `<ArchiveStateMachineArn>` steht in `outputs.json`. `runId` wählen Sie selbst (wenn Sie ihn weglassen, wird der Name der Step-Functions-Ausführung verwendet). Rückholung und Bereinigung nach Unterbrechung verwenden denselben `runId`, notieren Sie ihn also.

   `prefix` ist das Schlüsselpräfix aus Sicht des Access Points. Er ist ein relativer Pfad ab dem Stamm des Volumes und endet mit `/`. Mit den folgenden Befehlen sehen Sie die obersten Ordner und darunter die Dateien ab 128 KiB und wählen einen Ordner mit höchstens 5 Treffern (diese beiden Befehle wurden für diese README nicht ausgeführt).

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <Ordner>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<Ordner mit den Testdateien>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   Ohne `storageClass` wird nach `DEEP_ARCHIVE` kopiert (Mindestspeicherdauer 180 Tage). Das Beispiel gibt `GLACIER` (90 Tage) ausdrücklich an, um die Kosten des Tests niedrig zu halten. Da `olderThanDays` 0 ist, sind alle Dateien ab 128 KiB unter `prefix` betroffen. Im Produktivbetrieb tragen Sie die gewünschte Zahl von Tagen ein.

6. Warten Sie auf die E-Mail mit der Freigabeanfrage (Betreff `Approval needed: archive run trial-001`) und geben Sie frei. Können Sie keine E-Mails empfangen, geben Sie mit dem folgenden Befehl frei, ohne auf die Anfrage zu warten (Ergänzung zu Schritt 4). Auch ein Dry Run wartet auf die Freigabe. Ohne Freigabe endet er nach `ApprovalTimeoutHours` (Standard 72 Stunden) mit dem Ergebnis `REJECTED_OR_TIMED_OUT`. Beim Dry Run läuft die Prüfung, die Starter und Freigebenden trennt, nicht (Stufe 7 des Ablaufs gilt nur bei `dryRun=false`); zum Ausprobieren können Sie also mit Ihrer eigenen Identität freigeben. Erforderlich sind `ssm:GetParameter` zum Lesen des Tokens, die KMS-Entschlüsselung und `states:SendTaskSuccess`.

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   Wie Sie im Produktivbetrieb über Freigaben entscheiden, welche Rollen Freigebende haben und wie Sie ablehnen, steht unter [Freigaben bearbeiten](#freigaben-bearbeiten).

7. Prüfen Sie das Ergebnis. Der Lauf war erfolgreich, wenn die Ausführung `SUCCEEDED` ist und `outcome` in der Ergebnisdatei `DRY_RUN_COMPLETED` lautet. Die Originaldateien liegen weiterhin auf dem Volume.

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | Bedeutung |
   |---|---|
   | `DRY_RUN_COMPLETED` | Kopiert, abgeglichen, freigegeben und beendet. Es wurde nichts gelöscht |
   | `NO_FILES` | Keine Datei erfüllte die Bedingungen. `prefix`, `olderThanDays`, `MinFileSizeBytes` und die Ausschlüsse überprüfen |
   | `NO_VERIFIED_FILES` | Dateien wurden ausgewählt, aber keine Kopie bestand den Abgleich. Die Einträge `MISMATCH` und `FAILED` im Ledger ansehen |
   | `REJECTED_OR_TIMED_OUT` | Die Freigabe wurde abgelehnt, oder `ApprovalTimeoutHours` ist abgelaufen. Es wurde nichts gelöscht |
   | `COMPLETED_WITH_ERRORS` | Hängende Löschungen, Fehler oder Abweichungen sind übrig (beim Dry Run `FAILED` und `MISMATCH`). Weiter bei [Vorgehen bei Störungen](#vorgehen-bei-störungen) |

   Wenn die Ausführung fehlschlägt, öffnen Sie in der Step-Functions-Konsole den Ausführungsverlauf und lesen `error` und `cause` des fehlgeschlagenen Zustands. Das Protokoll liegt unter `/aws/vendedlogs/states/<stack>-archive`. Die Dateischlüssel erscheinen nicht im Protokoll.

### Aufräumen nach einem Dry Run

Die Kopien des Dry Runs bleiben im Archiv-Bucket unter `<ArchivePrefix>trial-001/` liegen. Jeder Dry Run mit einem anderen `runId` erzeugt weitere Kopien, und für jede Kopie fällt der Preis der Mindestspeicherdauer an. Die Funktionen dieses Stacks dürfen nichts löschen, überflüssige Kopien löscht also eine Identität mit entsprechender Berechtigung. Wer vor Ablauf der Mindestspeicherdauer löscht, zahlt die restlichen Tage trotzdem.

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

Bei `EnableArchiveVersioning=true` bleiben Löschmarkierungen und alte Versionen zurück. Wie Sie den Test-Stack abbauen, steht unter [Aktualisieren, Abbauen, Neu aufbauen](#aktualisieren-abbauen-neu-aufbauen).

Weiter geht es mit [Die erste Entfernung (Test)](#die-erste-entfernung-test).

### Die erste Entfernung (Test)
Entfernen Sie nach dem Dry Run einige Testdateien tatsächlich und prüfen Sie Freigabe, Entfernungsbedingungen und Ledger-Eintrag. Die Dateien, die dieser Lauf entfernt, sind die Eingabe für [Die erste Wiederherstellung](#die-erste-wiederherstellung). Eine entfernte Datei lässt sich am ursprünglichen Pfad nicht mehr öffnen; verwenden Sie daher nur 1 bis 3 Testdateien, die Sie entfernen dürfen.
Die Schritte dieses Abschnitts stammen aus der Tabelle der [Startparameter](#archivierung-zustandsautomat-archive) in diesem README, aus dem Code (`functions/delete/handler.py`, `functions/approval/handler.py`, `shared/archive_verify/plan.py`) und aus `template.yaml`. Diese Kombination von Eingaben habe ich für dieses README nicht ausgeführt. Einen Lauf von der Freigabe bis zum Löschen habe ich einmal mit anderen Eingaben bestätigt (2026-12-08; siehe den Hinweis zu Schritt 4 unter [Der erste Dry Run](#der-erste-dry-run)).
Bevor Sie beginnen:

- Legen Sie 1 bis 3 Testdateien (mindestens 128 KiB), die Sie entfernen dürfen, in einen Ordner, der nicht produktiv ist. Dateien unter 128 KiB werden standardmäßig nicht ausgewählt (`MinFileSizeBytes`).
- Stellen Sie sicher, dass der Access-Point-Benutzer in das übergeordnete Verzeichnis dieser Dateien schreiben darf. Sonst gelingt das Kopieren, aber `DeleteObject` endet mit `AccessDenied`, der Eintrag bleibt `DELETING` und die Datei bleibt erhalten ([Dateisystembenutzer des Access Points](#dateisystembenutzer-des-access-points)).
- Nach dem Entfernen ist die Kopie im Archiv-Bucket die einzige Kopie der Datei (wenn Sie keine zweite Kopie eingerichtet haben). Löschen Sie diese Kopie erst nach der ersten Wiederherstellung. Wie beim Dry Run fallen die Speichergebühr und die Mindestspeicherdauer an (90 Tage für `GLACIER`, 180 Tage für `DEEP_ARCHIVE`).

Schritte:

1. Legen Sie fest, wer freigibt.
   - Test mit zwei Personen: Verwenden Sie für die startende und die freigebende Person getrennte IAM-Rollen. `RequireSeparateApprover` bleibt `true` (Standard) ([Beispiel für Rollen von Freigebenden und Startern](#beispiel-für-rollen-von-freigebenden-und-startern)).
   - Test allein: Ändern Sie nur auf dem Test-Stack in `samconfig.toml` `"RequireSeparateApprover=true"` in `"RequireSeparateApprover=false"` und aktualisieren Sie mit `sam build && sam deploy`. Tun Sie das, solange kein Lauf auf eine Freigabe wartet ([Aktualisieren, Abbauen, Neu aufbauen](#aktualisieren-abbauen-neu-aufbauen)). Der Preis: Wer einen Lauf startet, kann ihn selbst freigeben, daher wirkt die Prüfung nicht, die Start und Freigabe trennt. Diese Einstellung ist für Tests; in der Produktion bleibt `true` ([Ihre eigene Freigabe endet mit `APPROVAL_REFUSED`](#ihre-eigene-freigabe-endet-mit-approval_refused)).
2. Starten Sie den Entfernungslauf. Verwenden Sie eine andere `runId` als beim Dry Run (eine bereits verwendete `runId` ist ein Eingabefehler). `prefix` ist der Ordner mit den vorbereiteten Testdateien und endet auf `/`. `dryRun` ist der JSON-Boolean `false`; die Zeichenfolge `"false"` ist ein Eingabefehler.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   Bei `RequireSeparateApprover=true` ergänzen Sie `requestedBy` in der Eingabe, mit dem ARN der startenden Identität (die Ausgabe von `aws sts get-caller-identity --query Arn --output text`). Bei `false` können Sie es weglassen.
3. Geben Sie frei. Wenn die E-Mail mit der Freigabeanfrage (Betreff `Approval needed: archive run trial-002`) eintrifft, lesen Sie vor der Freigabe die Entfernungsliste und prüfen Sie, dass sie nur Dateien enthält, die Sie entfernen dürfen ([Wie über eine Freigabe entschieden wird](#wie-über-eine-freigabe-entschieden-wird)).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   Die Befehle zum Freigeben und Ablehnen stehen unter [Freigabebefehle](#freigabebefehle). Das Token liegt unter `/<stack>/approvals/trial-002`. Gibt niemand frei, endet der Lauf nach `ApprovalTimeoutHours` (Standard 72 Stunden), und nichts wird entfernt.
4. Prüfen Sie das Ergebnis. Die Datei ist entfernt, wenn alle drei Punkte zutreffen.
   - Der Lauf ist `SUCCEEDED`, und `outcome` in der Ergebnisdatei ist `COMPLETED`.
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - Der `status` des Ledger-Eintrags ist `DELETED`.
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - Der Access Point enthält den Schlüssel nicht mehr.
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   Bei `COMPLETED_WITH_ERRORS` lesen Sie [Vorgehen bei Störungen](#vorgehen-bei-störungen). Die Bedeutung der übrigen `outcome`-Werte steht in der Tabelle in Schritt 7 unter [Der erste Dry Run](#der-erste-dry-run).
5. Weiter geht es mit [Die erste Wiederherstellung](#die-erste-wiederherstellung). Verwenden Sie `trial-002` als `runId` und den Schlüssel der entfernten Datei als `keys`.
6. Wenn Sie zum Testen allein `RequireSeparateApprover=false` gesetzt haben, setzen Sie den Wert auf `true` zurück und aktualisieren Sie den Stack, oder bauen Sie den Stack neu auf.

### Die erste Wiederherstellung
Stellen Sie eine Testdatei wieder her, die ein Archivlauf entfernt hat, und prüfen Sie Wartezeit und Ergebnis. Das geht nach einem Lauf, der Originale entfernt (`dryRun=false`; [Die erste Entfernung (Test)](#die-erste-entfernung-test)). Ein Dry Run entfernt nichts, daher gibt es dort nichts wiederherzustellen. Eine entfernte Datei lässt sich am ursprünglichen Pfad nicht öffnen; um sie zurückzuholen, brauchen Sie eine Wiederherstellungsanforderung und Wartezeit. Die Wartezeit liegt je nach Speicherklasse und `tier` zwischen Minuten und 48 Stunden.
1. Wählen Sie die Datei. `runId` ist der Archivlauf, der sie entfernt hat (im Beispiel `trial-002`). `keys` enthält den Schlüssel, unter dem die Eingabe des Archivlaufs die Datei ausgewählt hat. Infrage kommen Dateien, die im Ledger `DELETED` sind.
2. Starten Sie die `restore`-State-Machine (Stack-Ausgabe `RestoreStateMachineArn`). `restoreRunId` wählen Sie selbst; er wird Teil des Namens der Ergebnisdatei. `tier` ist `Expedited`, `Standard` oder `Bulk`; ohne Angabe gilt `Bulk`.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. Warten Sie. Der Lauf prüft alle `RestorePollMinutes` (Standard 30 Minuten), ob die Wiederherstellung abgeschlossen ist. Bei S3 Glacier Flexible Retrieval mit `Standard` kam die erste Datei mit 256 KiB 3 Stunden 10 Minuten nach der Anforderung zurück (eine Beobachtung; [Rückholung](#rückholung)). Bei mehreren Dateien und `MapConcurrency` 1 addieren sich die Wartezeiten nach Dateianzahl.
4. Prüfen Sie das Ergebnis. Ist der Lauf `SUCCEEDED` und `reapply.outcome` in der Ausgabe `COMPLETED`, ist die Datei am Access Point zurück und stimmt in SHA-256, CRC64NVME und Größe mit dem Ledger überein (Ledger-Eintrag `RESTORE_VERIFIED`). Bei `COMPLETED_WITH_ERRORS` lesen Sie die vier Bedingungen unter [Rückholung](#rückholung). Die Ergebnisdatei lesen Sie mit den folgenden Befehlen. Bei den zwei echten Wiederherstellungen vom 2026-12-08 wurde die Ergebnisdatei nicht geschrieben; das Ergebnis stand nur in der Ausgabe des Laufs. Fehlt die Datei, lesen Sie die Ausgabe. Diese zwei Befehle wurden für dieses README nicht ausgeführt.
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. Eigentümer, Modus und Änderungszeit der wiederhergestellten Datei weichen vom Original ab. Wie Sie sie zurücksetzen, steht unter [Attribute neu setzen](#attribute-neu-setzen).

Alle Eingabefelder stehen unter [Rückholung (Zustandsautomat `restore`)](#rückholung-zustandsautomat-restore).

Als Nächstes gehen Sie die Zeilen der [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb) durch, die für die Archivierung oder für beides gelten, und führen danach [Produktiver Lauf](#produktiver-lauf) aus.

### Produktiver Lauf

Führen Sie zuerst [Die erste Entfernung (Test)](#die-erste-entfernung-test) und [Die erste Wiederherstellung](#die-erste-wiederherstellung) aus. Bevor Sie auf dem Produktiv-Volume das Löschen erlauben, gehen Sie die Zeilen der [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb) durch, die für die Archivierung oder für beides gelten. Einen Lauf, der auch löscht, starten Sie mit `"dryRun": false` als JSON-Boolean und tragen den ARN der startenden Identität in `requestedBy` ein. Die Zeichenfolge `"false"` ist ein Eingabefehler, und es wird nichts gelöscht.

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

Die Freigabe erteilt eine andere Identität als die, die den Lauf gestartet hat ([Freigaben bearbeiten](#freigaben-bearbeiten)). Ist der Lauf `SUCCEEDED` und `outcome` in der Ergebnisdatei `COMPLETED`, ist der Ledger-Eintrag `DELETED`, und die Originaldatei ist vom Access Point verschwunden. Die Prüfbefehle sind dieselben wie in Schritt 4 unter [Die erste Entfernung (Test)](#die-erste-entfernung-test) (ändern Sie die `runId`). Bei `COMPLETED_WITH_ERRORS` lesen Sie [Vorgehen bei Störungen](#vorgehen-bei-störungen).

## Erster Ingest-Lauf

Der Ingest kopiert Objekte aus einem S3-Bucket über den Access Point als Dateien auf ein FSx-for-ONTAP-Volume. Er entfernt nichts. Anders als die Archivierung hat die Eingabe des Ingest kein `dryRun`. Stattdessen ist der Standardwert `requireApproval=true` die Sicherung für den ersten Lauf. Der Lauf schreibt die Liste der aufzunehmenden Objekte nach `manifests/<runId>.json`, wartet auf die Freigabe und kopiert vorher nichts. Lehnen Sie die Freigabe ab, endet der Lauf, ohne etwas zu kopieren. Den gesamten Ablauf beschreibt [Ingest](#ingest) unter [Ablauf der Verarbeitung](#ablauf-der-verarbeitung).

### Voraussetzungen für den Ingest

- Werkzeuge, Berechtigungen zum Bereitstellen und Bedingungen des Access Points entsprechen denen der Archivierung ([Voraussetzungen](#voraussetzungen)).
- Ein Quell-Bucket. Es ist ein Allzweck-Bucket in derselben Region wie der Access Point und nicht der Archiv-Bucket. Der Stack legt ihn nicht an. Ist der Bucket mit SSE-KMS verschlüsselt, fügen Sie nach der Bereitstellung `kms:Decrypt` für diesen Schlüssel sowohl zu `IngestFunctionRole` als auch zu `IngestStateMachineRole` hinzu. Ohne das schlägt jede Datei fehl.
- Das Ziel. Der Dateisystembenutzer des Access Points kann in das Zielverzeichnis schreiben. Auf einem Volume im NTFS-Stil nehmen Sie diesen Benutzer (oder seine Gruppe) zuerst in die ACL des übergeordneten Verzeichnisses des Ziels auf ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)).
- Die Testobjekte. Wählen Sie ein paar Objekte in einer Klasse, die keinen Abruf braucht, etwa S3 Standard. Eine Abrufanforderung gibt es nur für Objekte in S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive; sie bringt eine Wartezeit und Abrufkosten mit ([Ingest](#ingest)).
- Wer startet und wer gibt frei. `RequireSeparateApprover` ist standardmäßig `true`, und eine Freigabe durch denselben Principal, der den Lauf gestartet hat, wird zu `APPROVAL_REFUSED`. Wenn eine Person allein testet, setzen Sie `RequireSeparateApprover=false` nur auf dem Test-Stack (nur zum Testen; in der Produktion bleibt `true`).

### Schritte des ersten Ingest-Laufs

1. Tragen Sie den Namen des Quell-Buckets ein und stellen Sie bereit. Festzulegen sind dieselben 4 Werte wie bei der Archivierung (`AccessPointAlias`, `AccessPointArn`, `ArchiveBucketName`, `NotificationEmail`) und zusätzlich `IngestSourceBucketName` für den Ingest. Der Ingest nutzt ebenfalls den Bucket `ArchiveBucketName` und schreibt die Liste der aufzunehmenden Objekte und die Ergebnisdatei unter `manifests/`. Ersetzen Sie in `samconfig.toml` die Zeile `"IngestSourceBucketName=\"\""` durch `"IngestSourceBucketName=<Name des Quell-Buckets>"`.
   - Wenn der Stack noch nicht existiert: Führen Sie die Schritte 1 bis 4 aus [Der erste Dry Run](#der-erste-dry-run) aus.
   - Wenn Sie bereits für die Archivierung bereitgestellt haben: Stellen Sie sicher, dass kein Ingest läuft, und führen Sie `sam build && sam deploy` aus. Prüfen Sie im Change Set, dass kein Bucket, keine Ledger-Tabelle und kein KMS-Schlüssel ersetzt wird ([Parameter, die sich nach der Bereitstellung nicht ändern](#parameter-die-sich-nach-der-bereitstellung-nicht-ändern)).
   Notieren Sie nach der Bereitstellung `IngestStateMachineArn` aus den Stack-Ausgaben.
   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. Wenn Sie dem Access Point eine Richtlinie angehängt haben, erzeugen Sie sie neu und hängen Sie sie an, sodass die Ingest-Rollen enthalten sind ([Access-Point-Richtlinie nach der Bereitstellung anhängen](#access-point-richtlinie-nach-der-bereitstellung-anhängen)). Aus den Aufzeichnungen dieses README geht nicht hervor, ob der Ingest ohne Richtlinie gelingt.
3. Starten Sie den Ingest. `runId` legen Sie selbst fest; ein bereits verwendeter Wert ist ein Eingabefehler. Setzen Sie `maxFiles` auf 5 (Standard 100). `prefix` ist das Schlüsselpräfix im Quell-Bucket, `targetPrefix` das Ziel auf dem Access Point. Der Zielschlüssel lautet `<targetPrefix><ursprünglicher Schlüssel>`. `requestedBy` ist bei `RequireSeparateApprover=true` Pflicht (bei `false` optional).
   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder with the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. Geben Sie frei. Der Betreff der E-Mail mit der Freigabeanforderung lautet `Approval needed: ingest run ingest-trial-001`. Vor der Freigabe können Sie die aufzunehmende Liste (`manifests/ingest-trial-001.json`) aus dem Archiv-Bucket lesen. Freigeben und Ablehnen funktionieren wie bei der Archivierung ([Freigabebefehle](#freigabebefehle); das Token liegt unter `/<stack>/approvals/ingest-trial-001`). Wenn Sie nur die Liste ansehen und nichts kopieren wollen, lehnen Sie ab.
5. Prüfen Sie das Ergebnis. Ist der Lauf `SUCCEEDED` und `outcome` der Ergebnisdatei `COMPLETED`, ist jedes Element `INGEST_VERIFIED` (das Ziel wurde erneut gelesen und die Integritätsprüfung bestanden) oder `EXISTS` (derselbe Schlüssel war auf dem Access Point schon vorhanden und wurde nicht überschrieben).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```
   | `outcome` | Bedeutung |
   |---|---|
   | `COMPLETED` | Jedes Element ist `INGEST_VERIFIED` oder `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | Es blieben Elemente, die nicht kopiert wurden oder nicht übereinstimmen (`INGEST_MISMATCH`, `FAILED`, abgelaufene Freigabe usw.). Dateien mit `INGEST_MISMATCH` bleiben auf dem Access Point. Lesen Sie Status und Grund im Ledger |
   | `REJECTED_OR_TIMED_OUT` | Die Freigabe wurde abgelehnt oder ist abgelaufen. Es wurde nichts kopiert |
   Den zweiten Befehl (`list-objects-v2`) habe ich für dieses README nicht ausgeführt.

### Aufräumen nach dem ersten Ingest-Lauf

Die aufgenommenen Dateien bleiben auf dem Volume. Dieser Code entfernt beim Ingest nichts. Wenn Sie sie nicht brauchen, entfernen Sie sie mit den üblichen Dateioperationen. Die Liste, das Ergebnis und die Ledger-Elemente (`direction: INGEST`) bleiben im Archiv-Bucket und im Ledger. Die Aufbewahrungsdauer legen Sie bei „Entscheidung zur Aufbewahrung“ in [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb) fest.

### Ingest in der Produktion

Wenn der erste Ingest-Lauf gelungen ist, gehen Sie vor dem Ingest in ein Produktions-Volume die Zeilen von [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb) durch, deren Ziel „Ingest“ oder „Gemeinsam“ ist. Die Eingabe hat dieselbe Form wie im ersten Lauf (Schritt 3), mit einer neuen `runId`. Das ändert sich gegenüber dem ersten Lauf:

- Trennen Sie die Person, die startet, von der Person, die freigibt. Lassen Sie `RequireSeparateApprover` auf `true` (Standard).
- Richten Sie zuerst Berechtigungen (ACL auf einem Volume im NTFS-Stil, Eigentümer auf einem Volume im UNIX-Stil) und Audit auf dem übergeordneten Verzeichnis des Ziels ein ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)). Enthält die ACL des übergeordneten Verzeichnisses den Access-Point-Benutzer nicht, endet der Ingest mit `AccessDenied` und legt nichts an.
- Wenn Sie Objekte aus S3 Glacier Flexible Retrieval oder S3 Glacier Deep Archive aufnehmen, setzen Sie `ApprovalValidityHours` (Standard 24) über die Wartezeit des Abrufs. Ist die Wartezeit lang, läuft die Freigabe ab, und dieser Code kopiert die Datei nicht (`NOT_APPROVED`, Grund `APPROVAL_EXPIRED`). Wie Sie den Wert wählen, steht in [Begründungen und Warnungen zur Auswahl](#begründungen-und-warnungen-zur-auswahl).
- Ändern Sie `maxFiles` von 5 im ersten Lauf auf die Anzahl der Dateien, die Sie aufnehmen wollen (Standard 100).

## Probleme beim ersten Lauf

Das sind Probleme, die beim ersten Dry Run und beim ersten Ingest-Lauf aufgetreten sind. Manche hängen von der Umgebung ab (die ersten 5 Punkte), manche sind spezifisch für den Ingest (2 Punkte), und einer gilt für das Entfernen bei der Archivierung wie für den Ingest (der letzte Punkt). Fehler, die hier fehlen, stehen in [Vorgehen bei Störungen](#vorgehen-bei-störungen).

### Python und `boto3` installieren

`tools/verify_approval_chain.py` importiert `boto3`; installieren Sie es mit `python3 -m pip install boto3` in dem Python, das das Werkzeug ausführt. Unter macOS mit dem Homebrew-Python wird `pip install` wegen PEP 668 (die Regel, die das System-Python als extern verwaltet kennzeichnet) abgelehnt. Legen Sie eine virtuelle Umgebung an (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) und führen Sie `.venv/bin/python tools/verify_approval_chain.py ...` aus (2026-12-08: Mit Homebrew-Python 3.15 führt ein fehlendes `boto3` zu `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` importiert nur `argparse`, `json` und `sys` aus der Standardbibliothek.

### Python-Version und `sam build`

Die Lambda-Laufzeit ist `python3.13` (`Globals` in `template.yaml`). Ich habe nicht geprüft, welche lokalen Python-Versionen zu `sam build` passen. Haben Sie kein Python 3.13, bauen Sie mit `sam build --use-container` in einem Container (Docker erforderlich; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), geprüft am 2026-12-08).

### Ein Stack, der in `ROLLBACK_COMPLETE` endete

Lesen Sie den Fehlergrund mit `aws cloudformation describe-stack-events --stack-name <stack>`, löschen Sie den Stack, beheben Sie die Ursache und führen Sie die Schritte erneut aus.

### Abgelaufenes SSO-Token bei `sam deploy`

Mit einem IAM-Identity-Center-Profil (SSO) kann `sam deploy` mit `Error when retrieving token from sso: Token has expired and refresh failed` enden (SAM CLI 1.169.0, einmal; `aws sts get-caller-identity` war zur gleichen Zeit erfolgreich). Es gelang, nachdem ich kurzlebige Zugangsdaten in Umgebungsvariablen exportiert hatte.

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### Erneut ausführen, ohne die Einstellungen eines früheren Tests zu übernehmen

Das `cp` in Schritt 1 überschreibt eine vorhandene `samconfig.toml`. Enthält das Code-Verzeichnis bereits eine `samconfig.toml` und ein `.aws-sam/` aus einem früheren Test und wollen Sie diese nicht übernehmen, geben Sie andere Orte an mit `sam build --build-dir <Verzeichnis> --cache-dir <Verzeichnis>` und `sam deploy --config-file <Datei>` (2026-12-09, ohne Änderung der Repository-Dateien gelungen, einmal; wie die Vorlage an `sam deploy` zu übergeben ist, wenn sich die Ausgabe von `sam build` ändert, habe ich nicht geprüft).

### Der Ingest endet mit `AccessDenied` und legt nichts an

Enthält auf einem Volume im NTFS-Stil die ACL des übergeordneten Verzeichnisses des Ziels den Access-Point-Benutzer (oder seine Gruppe) nicht, wird `CopyObject` mit `AccessDenied` abgelehnt und legt weder Dateien noch Verzeichnisse an (abgelehnt 6/6 auf einer SVM in einer Arbeitsgruppe und 7/7 auf einer SVM mit AD-Beitritt). Lesen Sie die ACL des übergeordneten Verzeichnisses mit `icacls` oder der ONTAP-REST-API, fügen Sie einen ACE mit der Berechtigung „Ändern“ hinzu und nehmen Sie erneut auf ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden), [Vorgehen bei Störungen](#vorgehen-bei-störungen)).

### Der Ingest aus einem SSE-KMS-Bucket schlägt für jede Datei fehl

Fügen Sie `kms:Decrypt` für diesen Schlüssel sowohl zu `IngestFunctionRole` als auch zu `IngestStateMachineRole` hinzu ([Voraussetzungen für den Ingest](#voraussetzungen-für-den-ingest)).

### Ihre eigene Freigabe endet mit `APPROVAL_REFUSED`

`RequireSeparateApprover` ist standardmäßig `true`, und eine Freigabe durch denselben Principal, der den Lauf gestartet hat, wird abgelehnt. Das gilt auch für einen Archivlauf, der Originale entfernt (`dryRun=false`); ein Dry Run führt diese Prüfung nicht aus. Wenn eine Person allein testet, setzen Sie `RequireSeparateApprover=false` nur auf dem Test-Stack (nur zum Testen; in der Produktion bleibt `true`).
## Parameter auswählen

`template.yaml` hat 37 Parameter. Legen Sie sie in dieser Reihenfolge fest.

1. Die 4 Pflichtwerte (Kategorie „Pflicht“, Gruppe 1). Die Vorlage hat dafür keinen Standardwert
2. Die Funktionen auswählen, die Sie nutzen (siehe „Parameter je Funktion“ weiter unten). Die Parameter nicht genutzter Funktionen bleiben auf dem Standardwert (leer)
3. Prüfen, ob der Standardwert genügt (die 17 Parameter der Kategorie „Standard möglich“; „Wann der Standard nicht beibehalten werden sollte“)

| Kategorie | Anzahl | Bedeutung |
|---|---|---|
| Pflicht | 4 | Kein Standardwert. Sie müssen Werte Ihrer Umgebung eintragen |
| Standard möglich | 17 | Lässt sich mit dem Standardwert bereitstellen und läuft. Die Bedingungen für eine Überprüfung stehen in der Spalte „Auswahl“ |
| Bedingt | 16 | Nur festlegen, wenn Sie die Funktion nutzen. Wenn nicht, bleibt der Wert leer (oder auf dem Standard) |

Die Werte schreiben Sie in `parameter_overrides` von `samconfig.toml` ([`samconfig.toml` schreiben](#samconfigtoml-schreiben)). Maßgeblich für Typ, Standardwert und Einschränkung jedes Parameters ist `Parameters` in `template.yaml`. Die Tabellen in dieser README ordnen diesen Inhalt in der Reihenfolge, in der Sie entscheiden.

Wie Sie jeden Parameter ermitteln und auswählen, steht in den Tabellen der Gruppen 1 bis 10 unter „Tabellen nach Gruppen“. Bei der Bereitstellung über die CloudFormation-Konsole werden dieselben Gruppen mit denselben Nummern in derselben Reihenfolge angezeigt (die Gruppennamen sind englisch). Die AWS CLI und `sam deploy` zeigen keine Gruppen an; an ihre Stelle treten die Tabellen nach Gruppen in dieser README (`AWS::CloudFormation::Interface` ist ein Schlüssel, den nur die Konsole verwendet; [AWS-Dokumentation](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html), geprüft am 2026-12-08).

### Parameter je Funktion

| Was Sie nutzen wollen | Zu entscheidende Parameter | Wenn Sie es nicht nutzen |
|---|---|---|
| Auswahl nach dem Zeitpunkt des letzten Zugriffs (`selection=ATIME`). Eigentümer, Gruppe, Modus und Änderungszeit im Ledger festhalten | `VpcId` und `SubnetIds` aus Gruppe 8 sowie `OntapSecretArn`, `OntapManagementIp` und `VolumeUuid` aus Gruppe 9 (diese 3 gemeinsam). Bei Bedarf `OntapVerifySsl` und `OntapPathPrefix` | Alle leer lassen. Die Auswahl erfolgt nach Änderungszeit (`MTIME`), Attribute werden nicht erfasst |
| Dateien über `LargeFileThresholdBytes` (Standard 5 GiB) verarbeiten | `FargateImageUri` aus Gruppe 10 sowie `VpcId` und `SubnetIds` aus Gruppe 8. Bei Bedarf `FargateAssignPublicIp`, `FargateCpu`, `FargateMemory` und `FargateTimeoutSeconds` | `FargateImageUri` leer lassen. Dateien über dem Schwellenwert werden ausgenommen und im `skipped` des Ergebnisses gezählt |
| Aus einem S3-Bucket auf das Volume importieren | `IngestSourceBucketName` aus Gruppe 7 | Leer lassen. Der Zustandsautomat für den Ingest wird nicht angelegt |
| Zwei Kopien anlegen | `SecondCopyBucketName` aus Gruppe 2 | Leer lassen. Nach dem Löschen ist das Objekt im Archiv-Bucket die einzige Kopie |
| Den Archiv-Bucket mit KMS verschlüsseln | `ArchiveBucketKmsKeyArn` aus Gruppe 2 | Leer lassen. Es gilt SSE-S3 |
| Signierte Freigabeprotokolle von einer anderen Identität als der Funktion `delete` prüfen lassen | `AuditPrincipalArn` aus Gruppe 4 (bei `ApprovalSigning=true`) | Leer lassen |

### Tabellen nach Gruppen

Die Spalte „So ermitteln“ nennt den Konsolenpfad oder `aws`- und ONTAP-Befehle. „Verantwortlich“ sind Rollen; je nach Organisation übernimmt dieselbe Person mehrere.

#### Gruppe 1: 4 Pflichtwerte (Access Point und Benachrichtigungsziel)

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | Pflicht | String, keiner | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | Konsole: Im FSx-for-ONTAP-Bereich unter „Volumes“ das ONTAP-Volume öffnen, „S3“ wählen und den Access Point öffnen ([Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html), abgerufen am 2026-12-08). CLI: `aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | Das ist kein Wert zum Auswählen. Fügen Sie den vollständigen Alias (`<Name>-<Zufallszeichen>-ext-s3alias`) des Access Points ein, der am Quell-Volume des Archivs hängt. Es gelten 3 Bedingungen. `State` ist `AVAILABLE`. Der Netzwerkursprung ist `Internet`. Der Dateisystembenutzer kann die Zieldateien lesen und löschen (nach dem Anlegen nicht änderbar). Bei einem Ingest in einen Access Point mit WINDOWS-Benutzer tragen Sie diesen Benutzer (oder seine Gruppe) in die ACL des Ziel-Elternverzeichnisses ein ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)). Befehl zur Prüfung und Begründung stehen unter `AccessPointAlias` in „Begründungen und Warnungen zur Auswahl“ | Storage-Administration. `AccessPointArn` (eine andere Schreibweise desselben Access Points), `ArchiveBucketName` (dieselbe Region) |
| `AccessPointArn` | Pflicht | String, keiner | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | Das `Arn` (`S3AccessPoint.ResourceARN`) aus dem Befehl in der Zeile `AccessPointAlias` | Der ARN desselben Access Points (`arn:aws:s3:<Region>:<12 Ziffern>:accesspoint/<Name>`). IAM braucht beide Formen; übergeben Sie nur den Alias, gelingt die Bereitstellung, doch die Laufzeit lehnt ab | Storage-Administration. `AccessPointAlias` |
| `ArchiveBucketName` | Pflicht | String, keiner | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | Das ist kein zu ermittelnder Wert, sondern ein neuer Name. Mit `aws s3api head-bucket --bucket <Name>` prüfen Sie, dass er frei ist (bei 404 ist der Name unbenutzt; 403 heißt, ein Bucket mit diesem Namen existiert und Sie haben keine Berechtigung). Namensregeln: [General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html) (abgerufen am 2026-12-08) | Der Name des neuen Buckets, den der Stack anlegt (bei einem bestehenden Namen schlägt die Bereitstellung fehl). Der Name ist über alle Konten und Regionen derselben Partition eindeutig. Erlaubt sind 3 bis 63 Zeichen aus Kleinbuchstaben, Ziffern, Punkten und Bindestrichen; Namen, die auf `-s3alias` enden, sind für Access-Point-Aliasse reserviert und nicht nutzbar. Der Bucket entsteht in derselben Region wie der Access Point. Der Bucket bleibt auch nach dem Löschen des Stacks erhalten (`DeletionPolicy: Retain`); legen Sie daher Namensregel und Aufbewahrungsdauer Ihrer Organisation fest, bevor Sie den Namen vergeben | Infrastruktur-Administration. `AccessPointArn`, `ArchivePrefix`, `SecondCopyBucketName`, `IngestSourceBucketName` |
| `NotificationEmail` | Pflicht | String, keiner | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`; MaxLength 254 | Kein zu ermittelnder Wert. Verwenden Sie ein Ziel, das alle Freigebenden empfangen können (einen Verteiler) | Das Ziel für Freigabeanfragen und Ergebnisse von Läufen. Ein SNS-E-Mail-Abonnement wird erst wirksam, wenn der Empfänger den Bestätigungslink anklickt, und unbestätigte Abonnements werden nach 48 Stunden gelöscht ([Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html), abgerufen am 2026-12-08). Der Stack legt ein Abonnement an. Soll an mehrere Personen gesendet werden, fügen Sie nach der Bereitstellung Abonnements hinzu. Bei einer persönlichen Adresse bemerkt niemand die Freigabeanfrage, wenn diese Person abwesend ist | Organisation der Freigebenden. `ApprovalTimeoutHours`, `ApprovalAlarmHours` |

#### Gruppe 2: Archiv-Bucket und zweite Kopie

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | Standard möglich | String, `data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | Kein zu ermittelnder Wert | Der Speicherort im Bucket. Verwenden Sie einen oder mehrere Pfade, die mit `/` enden (z. B. `data/`, `archive/2026/`). Nicht leer lassen. IAM erlaubt das Lesen von `<ArchivePrefix>*`; leer erstreckt sich das auf den ganzen Bucket einschließlich der Manifeste, und ohne `/` passt `data` auch auf `database/`. Der gespeicherte Schlüssel lautet `<ArchivePrefix><runId>/<Originalschlüssel>` | Infrastruktur-Administration. `ArchiveBucketName` |
| `EnableArchiveVersioning` | Standard möglich | String, `false` | AllowedValues: true, false | Kein zu ermittelnder Wert | Bei `false` ist das Überschreiben desselben Schlüssels ein Löschen des vorherigen Objekts, und bei Klassen mit Mindestspeicherdauer kann das die Gebühr für vorzeitiges Löschen auslösen. Da der Schlüssel `runId` enthält, überschreiben normale Läufe keinen Schlüssel. Setzen Sie `true`, wenn Sie Versionen behalten wollen, um ein versehentliches Überschreiben rückgängig zu machen. Das Speichervolumen wächst, und Versionen lassen sich mit Berechtigung ebenfalls löschen, daher ersetzt das Object Lock nicht. Bei `false` setzt die Vorlage die Versionierung nicht auf „nie aktiviert“, sondern auf `Suspended` (angehalten); `aws s3api get-bucket-versioning` liefert `Suspended`. Ruft man in diesem Zustand `DeleteObject` auf, entsteht eine Löschmarkierung mit der Versions-ID `null`, und der Schlüssel ist nicht mehr lesbar. Anders als bei `true` bleibt die frühere Version nicht erhalten (2026-12-08, 1 Mal. Bestätigt wurden die Antwort `Suspended` und dass die Liste nach dem Löschen nur die Löschmarkierung `null` zeigte. Mit einem Überschreiben wurde es nicht geprüft). Um Versionen zu behalten, setzen Sie `true` | Sicherheitsverantwortliche und Infrastruktur-Administration. `ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | Bedingt | String, leer (SSE-S3) | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<Alias> --query KeyMetadata.Arn --output text` ([KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html), abgerufen am 2026-12-08). Ein Schlüssel in derselben Region wie der Bucket | Leer bedeutet SSE-S3, ein Wert bedeutet SSE-KMS. Geben Sie ihn an, wenn Sie die Schlüsselnutzung prüfen, durch das Deaktivieren des Schlüssels das Lesen verhindern wollen oder eine Vorgabe Ihrer Organisation KMS verlangt. Übergeben Sie den Schlüssel-ARN (`key/<ID>`) statt eines Alias (die IAM-Anweisung verweist per ARN auf den Schlüssel). Es fallen die Monatsgebühr des Schlüssels und die KMS-Anfragegebühren an. Den Preis je Region und Datum prüfen Sie unter [AWS-KMS-Preise](https://aws.amazon.com/kms/pricing/) | Sicherheitsverantwortliche. `EnableArchiveVersioning`, `IngestSourceBucketName` (getrennt vom KMS des Quell-Buckets beim Ingest) |
| `SecondCopyBucketName` | Bedingt | String, leer (wird nicht angelegt) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`; die Region mit `aws s3api get-bucket-location --bucket <Name>` | Leer bleibt nach dem Löschen nur eine Kopie im Archiv-Bucket (so steht es in der Freigabe-Benachrichtigung). Mit einem Wert wird zusätzlich in einen anderen bestehenden Bucket derselben Region kopiert und gleich abgeglichen. Eine andere Region ist nicht nutzbar (das direkte Kopieren vom Access Point in einen Bucket einer anderen Region ergab `AccessDenied`; „Einschränkungen und ungeprüfte Punkte“). Geben Sie ihn nur an, wenn Sie wegen Ausfällen oder versehentlichen Löschens zwei Kopien verlangen. Legen Sie den Bucket vorher an (der Stack legt ihn nicht an) | Dateneigentümer und Sicherheitsverantwortliche. `ArchiveBucketName` (einen anderen Bucket wählen) |

#### Gruppe 3: Bedingungen für die Dateiauswahl

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | Standard möglich | Number, `131072` (128 KiB) | 0 oder mehr | Kein zu ermittelnder Wert. Ob das Volume kleine Dateien enthält, sehen Sie auf einem Host mit eingehängtem Volume z. B. mit `find <Mountpunkt> -type f -size -128k -print -quit` | Dateien unter dieser Größe werden nicht ausgewählt. S3 Standard-IA, S3 One Zone-IA und S3 Glacier Instant Retrieval berechnen je Objekt mindestens 128 KB, und S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive fügen je Objekt 40 KB Metadaten hinzu ([Vergleich der S3-Speicherklassen](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)). Bei Volumes mit vielen kleinen Dateien kann Anzahl × 40 KB größer sein als die Nutzdaten. Je Lauf lässt sich der Wert über den Startparameter `minSizeBytes` senken | Dateneigentümer. `storageClass` (Startparameter) |
| `ExcludePatterns` | Standard möglich | CommaDelimitedList, 16 Muster für VM-Disk-Images, DB-Daten und -Protokolle sowie Metadaten tabellarischer Formate (vollständig in `template.yaml`) | Keine | Mit der Dateiendung auf einem Host mit eingehängtem Volume prüfen, welche Dateiarten es gibt (z. B. `find <Mountpunkt> -type f -name '*.parquet' -print -quit`). Welche Anwendung welches Verzeichnis offen hält, fragen Sie die Verantwortlichen der Anwendung | Der Standard ist ein Ausgangspunkt, keine vollständige Liste. Ergänzen Sie die Typen von Dateien, die offen bleiben und weiter beschrieben werden, und von Dateien, die nur zusammen mit anderen Dateien Sinn ergeben (z. B. `*.parquet`), passend zu Ihrer Umgebung. **Wenn Sie einen Stack-Parameter setzen, ersetzt er die Standardliste** (er ergänzt sie nicht). Leer lassen dürfen Sie ihn nur, wenn das Volume keine einzige Datei dieser Art enthält. Wie Sie ergänzen, steht unter `ExcludePatterns` in „Begründungen und Warnungen zur Auswahl“ | Dateneigentümer und Anwendungsverantwortliche. `ExcludePrefixes` |
| `ExcludePrefixes` | Standard möglich | CommaDelimitedList, leer | Keine | Ordner, die wegen Sicherung (Legal Hold), Audit oder laufender Streitfälle nicht angefasst werden dürfen, listen Sie nach Rückfrage bei Dateneigentümern und Rechtsabteilung auf | Die Präfixe der Ordner, die nicht angefasst werden dürfen (z. B. `legal-hold/`), durch Kommas getrennt. Der Wert des Stacks gilt immer, und der Startparameter kann nur ergänzen, nicht entfernen. Ob etwas der Sicherung unterliegt, beurteilt die Rechtsabteilung der Anwender; dieses Pattern ersetzt das nicht. Gibt es Betroffenes, lassen Sie den Wert nicht leer | Dateneigentümer. `ExcludePatterns` |
| `LargeFileThresholdBytes` | Standard möglich | Number, `5368709120` (5 GiB) | 1048576 bis 5368709120 | Kein zu ermittelnder Wert. Die Lesegeschwindigkeit von Lambda schätzen Sie, indem Sie einmal einen `dryRun=true` mit kleinem `maxFiles` ausführen und die Laufzeit der Funktion `record` auswerten | Dateien über diesem Wert verarbeitet Fargate. Ist `FargateImageUri` leer, werden sie ausgenommen und in `skipped` gezählt. Der Standard ist die Obergrenze eines einzelnen `CopyObject`. Lambda wird nach 15 Minuten abgebrochen; senken Sie den Wert, wenn Lesegeschwindigkeit eines Datenstroms × 900 Sekunden kleiner ist (eine Messung: 5,3 GB in 69,8 Sekunden, etwa 76 MB/s). Der Bereich reicht von 1 MiB bis 5 GiB | Infrastruktur-Administration. `FargateImageUri`, `FargateCpu`, `FargateMemory` |

#### Gruppe 4: Freigabe und Funktionstrennung

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | Standard möglich | String, `true` | AllowedValues: true, false | Kein zu ermittelnder Wert | Bei `true` braucht ein löschender Lauf den ARN des Starters (`requestedBy`) und lehnt eine Freigabe durch dieselbe Identität ab. Im Produktivbetrieb bleibt es `true`. `false` ist für Prüfungen und erlaubt dem Starter die Selbstfreigabe. Der Wert ist eine Angabe des Aufrufers; die tatsächliche Identität prüfen Sie in CloudTrail. Erst getrennte IAM-Rollen für Start und Freigabe ergeben eine Funktionstrennung | Sicherheitsverantwortliche. `ApprovalSigning`, `requestedBy` (Startparameter) |
| `ApprovalSigning` | Standard möglich | String, `true` | AllowedValues: true, false | Kein zu ermittelnder Wert | Bei `true` wird jede Freigabe mit einem asymmetrischen KMS-Schlüssel signiert und vor dem Löschen geprüft. Das Umschreiben von Ledger oder Manifest erkennt der Lauf vor dem Löschen. Kosten sind ein Schlüssel sowie die Anfragen `Sign` und `Verify` (Preise unter [AWS-KMS-Preise](https://aws.amazon.com/kms/pricing/) prüfen). `false` legt keinen Schlüssel an und erkennt keine Manipulation der Freigabeprotokolle. Ob Sie im Produktivbetrieb `false` setzen, entscheidet Ihre Organisation. Der Signaturschlüssel bleibt auch nach dem Löschen des Stacks erhalten, und die Monatsgebühr läuft weiter ([Signaturschlüssel speichern](#signaturschlüssel-speichern)). Wechselt man von `true` zu `false` und wieder zu `true`, wird ein neuer Signaturschlüssel erzeugt, und alle Ingest-Läufe, die vor dem Wechsel freigegeben wurden, wurden mit `APPROVAL_SIGNATURE_INVALID` abgelehnt (2026-12-08, alle 10 Dateien aus 2 Läufen). Wechseln Sie, wenn keine Ausführung auf Freigabe wartet, und beginnen Sie bei freigegebenen, noch nicht ausgeführten Ingest- und Löschvorgängen wieder mit der Freigabe ([Signaturschlüssel speichern](#signaturschlüssel-speichern)) | Sicherheitsverantwortliche. `AuditPrincipalArn`, `RequireSeparateApprover` |
| `AuditPrincipalArn` | Bedingt | String, leer (prüfen kann nur die Rolle der Funktion delete) | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <Name> --query Role.Arn --output text` | Der ARN der IAM-Rolle (oder des Benutzers) für Audits, die `tools/verify_approval_chain.py` ausführt. Erlaubt sind nur `kms:Verify` und `kms:GetPublicKey`, `kms:Sign` wird nicht vergeben. Übergeben Sie keine Sitzungs-ARN einer angenommenen Rolle (assumed-role). Die Key-Policy nennt diese ARN, daher legen Sie die Rolle vor der Bereitstellung an ([Beispiel für Rollen von Freigebenden und Startern](#beispiel-für-rollen-von-freigebenden-und-startern)). Bei `ApprovalSigning=false` wird der Wert ignoriert | Audit-Verantwortliche. `ApprovalSigning` |
| `ApprovalTimeoutHours` | Standard möglich | Number, `72` | 1 bis 720 | Fragen Sie die Freigebenden, bis wann sie antworten können | Der Bereich ist 1 bis 720. Überschreitet das Warten auf die Freigabe diese Zeit, endet der Lauf mit `States.Timeout`, und nichts wird gelöscht (mit 1 Stunde bestätigt). Bei Betrieb über mehrere Feiertage wählen Sie einen langen Wert, bei Entscheidungen am selben Tag einen kurzen | Organisation der Freigebenden. `ApprovalAlarmHours` (kleiner wählen), `NotificationEmail` |
| `ApprovalValidityHours` | Standard möglich | Number, `24` | 1 bis 720 | Schätzen Sie die Dauer des Löschens nach der Freigabe aus Dateianzahl und `MapConcurrency` (ein Lauf mit 1.000 Dateien zu je 256 KiB dauerte bei `MapConcurrency=1` insgesamt 69 Minuten 10 Sekunden, bei 10 insgesamt 7 Minuten 7 Sekunden, einschließlich Wartezeit auf die Freigabe, je 1 Messung) | Der Bereich ist 1 bis 720. Die Zeit, die nach der Freigabe bis zum Ende des Löschens zulässig ist. Ist sie kurz, läuft die Freigabe ab, bevor das Löschen fertig ist, der Rest wird auf `VERIFIED` zurückgesetzt und braucht eine erneute Freigabe. Ist sie lang, bleiben freigegebene Einträge länger gültig, wenn Sie einen Lauf nach der Freigabe stoppen. Beim Ingest zählt auch die Wartezeit der S3-Glacier-Wiederherstellung zu dieser Zeit. Der Standard 24 genügt für `Bulk` bei S3 Glacier Deep Archive nicht. S3 Glacier Flexible Retrieval `Standard` war bei 5 Dateien mit `MapConcurrency=5` nach 3 Stunden 1 Minute bis 3 Stunden 11 Minuten wiederhergestellt, und der Lauf dauerte insgesamt 3 Stunden 30 Minuten 26 Sekunden. Dabei ergab `ApprovalValidityHours=1` bei 5 von 5 `APPROVAL_EXPIRED` und 24 bei 5 von 5 `INGEST_VERIFIED` (2026-12-09, je 1 Mal). Bei S3 Glacier Deep Archive `Bulk` mit `ApprovalValidityHours=72` und `MapConcurrency=5` dauerte der Lauf 36 Stunden 31 Minuten 36 Sekunden und endete mit 5/5 `INGEST_VERIFIED`. Ein serieller Lauf mit 5 Dateien bei S3 Glacier Flexible Retrieval `Standard` dauerte mit `MapConcurrency=1` und 24 insgesamt 17 Stunden 31 Minuten 14 Sekunden (2026-12-10, je 1 Lauf; [Ergebnisse der zusätzlichen Prüfungen](#ergebnisse-der-zusätzlichen-prüfungen)). Wenn Sie beim Ingest `Standard` oder langsamer verwenden, wählen Sie einen Wert, der größer ist als die Dauer der Wiederherstellung plus die Verzögerung von `RestorePollMinutes`. Die Grundlage ist je 1 Beobachtung in 1 Umgebung, keine allgemeine Regel ([Ingest](#ingest)). Die Begründung steht unter `ApprovalValidityHours` in „Begründungen und Warnungen zur Auswahl“ | Sicherheits- und Betriebsverantwortliche. `MapConcurrency`, `ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | Standard möglich | Number, `24` | 1 bis 720 | Kein zu ermittelnder Wert | Der Bereich ist 1 bis 720. Wartet eine Freigabeanfrage länger als diese Zeit auf eine Antwort, schlägt `ApprovalPendingAlarm` an. Wählen Sie den Wert kleiner als `ApprovalTimeoutHours` (bei einem größeren Wert endet der Lauf per Zeitüberschreitung vor dem Alarm). Gemessen wird alle 15 Minuten, daher reagiert er auch bei Werten unter 1 Stunde nur in 15-Minuten-Schritten | Betriebsverantwortliche. `ApprovalTimeoutHours`, `NotificationEmail` |

#### Gruppe 5: Parallelität und Wartezeit der Rückholung

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `MapConcurrency` | Standard möglich | Number, `1` | 1 bis 1000 | Beobachten Sie während eines Laufs die CloudWatch-Dateisystemmetriken `DataReadBytes` und `NetworkThroughputUtilization` sowie die Latenz der Fachanwendungs-Clients | Die Anzahl der gleichzeitig verarbeiteten Dateien, die bei Archivierung und Rückholung gilt. Jede Datei wird zweimal gelesen, und dasselbe Volume bedient auch Lese- und Schreibzugriffe der Fachanwendungen, daher ist der Standard 1. Messen Sie die Auswirkung auf die Fachanwendungen, bevor Sie den Wert erhöhen. Messwerte und das Verhalten beim Erreichen der Obergrenze gleichzeitiger Lambda-Ausführungen stehen unter `MapConcurrency` in „Begründungen und Warnungen zur Auswahl“ und unter [Parallelität festlegen](#parallelität-festlegen). Nutzt der Ingest eine S3-Glacier-Wiederherstellung mit `Standard` oder langsamer, wartet der Lauf bei 1 Datei für Datei (ein serieller Lauf mit 5 Dateien dauerte 17 Stunden 31 Minuten 14 Sekunden; siehe [Ingest](#ingest)). Erhöhen Sie den Wert, werden die Wiederherstellungsanfragen gleichzeitig gesendet (bei `MapConcurrency=5` gingen 5 Anfragen innerhalb von 2 Sekunden hinaus und waren nach 3 Stunden 1 Minute bis 3 Stunden 11 Minuten abgeschlossen. 2026-12-09, je 1 Mal in 2 Stacks). Der Zusammenhang mit der Gültigkeitsdauer der Freigabe steht in der Zeile `ApprovalValidityHours` | Betriebsverantwortliche und Storage-Administration. `ApprovalValidityHours`, `RestorePollMinutes` |
| `RestorePollMinutes` | Standard möglich | Number, `30` | 1 bis 720 | Angaben von AWS: S3 Glacier Flexible Retrieval braucht bei `Expedited` 1 bis 5 Minuten, bei `Standard` 3 bis 5 Stunden, bei `Bulk` 5 bis 12 Stunden. S3 Glacier Deep Archive braucht bei `Standard` bis zu 12 Stunden, bei `Bulk` bis zu 48 Stunden ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), abgerufen am 2026-12-08) | Der Bereich ist 1 bis 720. Das Intervall, in dem geprüft wird, ob die Wiederherstellung fertig ist. Kurz erzeugt mehr Zustandsübergänge, lang bemerkt das Ende später. Für `Expedited`, das in Minuten fertig ist, wählen Sie kurz; für `Standard`, `Bulk` und S3 Glacier Deep Archive, die Stunden brauchen, den Standard oder mehr. Ein im Verhältnis zu `RestoreMaxWaitHours` zu kleiner Wert wird bereits beim Anlegen und Aktualisieren des Stacks abgelehnt (`Rules` der Vorlage, `RestorePollMinutes1FitsRestoreMaxWaitHours` bis `RestorePollMinutes7FitsRestoreMaxWaitHours`. Die Auswertung durch CloudFormation selbst wurde noch nicht geprüft). Abgelehnt werden diese Paarungen: bei `1` Minute `RestoreMaxWaitHours` ab 24, bei `2` Minuten ab 48, bei `3` Minuten ab 72, bei `4` Minuten ab 96, bei `5` Minuten ab 120, bei `6` Minuten ab 143, bei `7` Minuten ab 167. Ab `8` Minuten werden bis zu 168 Stunden akzeptiert. Bei einem kurzen Intervall mit `Expedited` senken Sie auch `RestoreMaxWaitHours` (Beispiel: `RestorePollMinutes=1` und `RestoreMaxWaitHours=6`). Bei einem Stack ohne `Rules` gelingt die Aktualisierung, und die erste Rückholung (`select` von `restore`) scheitert mit `InvalidConfiguration`. Am 2026-12-08 wurde das mit `RestorePollMinutes=1` und `RestoreMaxWaitHours=72` 1 Mal bestätigt, und die Ausführung scheiterte 1 Sekunde nach dem Start (`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`). Die Ablehnung zur Laufzeit (`select` von `restore` und `ingest`) bleibt unabhängig von `Rules` bestehen ([kleinster Wert innerhalb der Verlaufsgrenze](#abfrageintervall-der-wiederherstellung)). Gemessene Wartezeiten stehen unter `RestorePollMinutes` in „Begründungen und Warnungen zur Auswahl“ | Betriebsverantwortliche. `RestoreMaxWaitHours`, `tier` (Eingabe der Rückholung) |
| `RestoreMaxWaitHours` | Standard möglich | Number, `72` | 1 bis 168 | Prüfen Sie die Wiederherstellungsdauer von Speicherklasse und `tier` in [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html) (abgerufen am 2026-12-08) | Der Bereich ist 1 bis 168. Die Obergrenze der Wartezeit; Einträge darüber werden als `RESTORE_TIMEOUT` gemeldet. Laut AWS dauert `Standard` bei S3 Glacier Deep Archive bis zu 12 Stunden und `Bulk` bis zu 48 Stunden; 72 entspricht diesen 48 Stunden plus Puffer. Wenn Sie `Bulk` bei Deep Archive nicht nutzen, können Sie den Wert senken | Betriebsverantwortliche. `RestorePollMinutes`, `storageClass` (Startparameter) |

#### Gruppe 6: Protokolle und Datenklassifizierung

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `DataClassification` | Standard möglich | String, `RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | Die Klassifizierung der Quelldaten prüfen Sie in der Datenklassifizierungstabelle Ihrer Organisation | Das Klassifizierungslabel, das in Manifeste, Ergebnisse und Freigabeprotokolle geschrieben wird. Ledger und Manifeste enthalten Dateipfade, und Pfade können Personennamen oder Projektkennungen enthalten, daher ist der Standard `RESTRICTED`. Weicht die Klassifizierung der Quelldaten ab, richten Sie sich nach ihr. Wählbar sind `INTERNAL`, `RESTRICTED`, `HIGHLY_RESTRICTED` (Unternehmen) sowie `CUI` und `CONFIDENTIAL` (öffentlicher Sektor) (Definition in `shared/data_classification.py`). Die Klassifizierung legt der Anwender fest | Dateneigentümer. `ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | Standard möglich | Number, `90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | Prüfen Sie die Vorgabe Ihrer Organisation zur Protokollaufbewahrung | Die Aufbewahrungstage aller Protokollgruppen, die der Stack anlegt. Angeben lassen sich nur Werte, die CloudWatch Logs akzeptiert (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653; [PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html), abgerufen am 2026-12-08) | Betriebsverantwortliche. `StateMachineLogLevel` |
| `StateMachineLogLevel` | Standard möglich | String, `ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | Kein zu ermittelnder Wert | Wählen Sie zwischen `ERROR` (nur Fehler), `ALL` (alles), `FATAL` und `OFF`. Die Ausführungsdaten (Dateischlüssel) gelangen auf keiner Stufe ins Protokoll. Setzen Sie `ALL` nur für die Dauer einer Untersuchung und wägen Sie Protokollmenge und `LogRetentionInDays` ab | Betriebsverantwortliche. `LogRetentionInDays` |

#### Gruppe 7: Ingest-Prozess (optional)

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | Bedingt | String, leer (kein Ingest wird angelegt) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`; die Region mit `aws s3api get-bucket-location --bucket <Name>`; die Verschlüsselung mit `aws s3api get-bucket-encryption --bucket <Name>` | Leer legt keinen Zustandsautomaten für den Ingest an. Mit einem Wert sind nur Lesen und Wiederherstellungsanfragen für genau diesen einen Bucket erlaubt. `CopyObject` auf einen Access Point funktioniert nur innerhalb derselben Region, daher liegt auch der Quell-Bucket in derselben Region ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), abgerufen am 2026-12-08). Der Archiv-Bucket darf nicht angegeben werden (der Zustandsautomat lehnt ihn ab). Bei einem SSE-KMS-Bucket fügen Sie nach der Bereitstellung `kms:Decrypt` für diesen Schlüssel sowohl `IngestFunctionRole` als auch `IngestStateMachineRole` hinzu. Wird nur eine Rolle korrigiert, verschiebt sich der Fehler lediglich auf die nächste Stufe (2026-12-10, [Ergebnisse der zusätzlichen Prüfungen](#ergebnisse-der-zusätzlichen-prüfungen)). Nach der Bereitstellung erzeugen Sie die Access-Point-Richtlinie neu, sodass sie die Rolle des Ingest enthält. Bei einem Ingest in ein Volume im NTFS-Stil ist der Eigentümer jeder Datei der WINDOWS-Benutzer des Access Points, und die ACL wird vom Ziel-Elternverzeichnis geerbt. Metadaten des Quellobjekts wie `file-owner` ändern weder Eigentümer noch ACL. `reapply.sh` ist für NFS gedacht (was bei der Ausführung auf einem NTFS-Volume geschieht, wurde nicht gemessen). Verfahren und Messergebnisse stehen unter [Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden) | Dateneigentümer und Storage-Administration. `ArchiveBucketName` (einen anderen wählen), Access-Point-Richtlinie (neu erzeugen) |

#### Gruppe 8: Netzwerk, das ONTAP REST und Fargate gemeinsam nutzen (optional)

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `VpcId` | Bedingt | String, leer (ONTAP REST und Fargate werden nicht angelegt) | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | Geben Sie ihn an, wenn Sie ONTAP REST oder Fargate nutzen. Es ist ein einziger Wert, den beide verwenden. Den Verwaltungsendpunkt von ONTAP erreichen Sie aus dem VPC des Dateisystems, geben Sie also diesen VPC an | Infrastruktur-Administration. `SubnetIds`, `OntapSecretArn`, `FargateImageUri` |
| `SubnetIds` | Bedingt | CommaDelimitedList, leer | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | Mit `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"` die Subnetze des Dateisystems ansehen und mit `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` die Ziele der Routen prüfen | Schreiben Sie mindestens ein Subnetz aus `VpcId`, durch Kommas getrennt. Die ONTAP-REST-Funktion und die Fargate-Aufgabe verwenden dieselben Subnetze. Die ONTAP-REST-Funktion braucht außer dem Verwaltungsendpunkt einen Weg zu Secrets Manager und S3 (NAT-Gateway oder VPC-Endpunkte). Den Weg für Fargate sehen Sie in der Zeile `FargateAssignPublicIp`. Nutzen Sie beides, wählen Sie ein privates Subnetz mit NAT. Die Gründe stehen unter `SubnetIds` in „Begründungen und Warnungen zur Auswahl“ und unter [Netzwerk-Voraussetzungen](#netzwerk-voraussetzungen) | Infrastruktur-Administration. `VpcId`, `FargateAssignPublicIp` |

#### Gruppe 9: ONTAP-REST-API (optional; die 3 Werte gemeinsam festlegen)

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | Bedingt | String, leer | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <Name> --query ARN --output text`. Verwenden Sie den vollständigen ARN einschließlich des abschließenden `-XXXXXX` ([describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html), abgerufen am 2026-12-08) | Der Wert ist JSON der Form `{"username": "...", "password": "..."}`. Die Prüfung erfolgte mit dem Administrator des gesamten ONTAP-Dateisystems, `fsxadmin`. Ob eine schreibgeschützte REST-Rolle genügt, wurde nicht gemessen. Wenn Sie einen Administrator-Benutzer eintragen, legen Sie den Freigebenden Grund und Umfang dar. Legen Sie je Dateisystem ein Secret an und vermerken Sie im Tag (`FileSystemId`), für welches Dateisystem es gilt. Senden Sie keine Werte wiederholt, mit denen die Authentifizierung fehlschlägt. Gründe und die Übergabe des Passworts stehen unter `OntapSecretArn` in „Begründungen und Warnungen zur Auswahl“ | Storage-Administration. `OntapManagementIp`, `VolumeUuid`, `VpcId` |
| `OntapManagementIp` | Bedingt | String, leer | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | Konsole: Auf dem Tab „Administration“ der Dateisystemdetails stehen DNS-Name und IP-Adresse des Verwaltungsendpunkts ([Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html), abgerufen am 2026-12-08). CLI: `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | Die IPv4-Adresse oder der DNS-Name des Verwaltungsendpunkts des Dateisystems (nicht der einer SVM). In der Sicherheitsgruppe an den ENIs des Dateisystems erlauben Sie TCP 443 aus der Sicherheitsgruppe der ONTAP-REST-Funktion (die ONTAP-REST-API nutzt TCP 443; [Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html), abgerufen am 2026-12-08). Die ID der vom Stack angelegten Sicherheitsgruppe steht in der Ausgabe `OntapRestSecurityGroupId`. Die Arbeit am ONTAP-Audit oder das Zurücklesen von ACLs für einen Access Point mit WINDOWS-Benutzer nutzt denselben Verwaltungsendpunkt, ist aber von den Funktionen des Stacks getrennt ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)) | Storage-Administration. `OntapSecretArn`, `VolumeUuid`, `OntapVerifySsl` |
| `VolumeUuid` | Bedingt | String, leer | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`. Die `fsvol-ID` ist das `Volume` aus dem Befehl in der Zeile `AccessPointAlias`. Von einem Host im VPC geht es auch über ONTAP REST: `GET /api/storage/volumes?name=<Volume-Name>&fields=uuid` (Referenz: [NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)) | Die UUID des Volumes, an dem der Access Point hängt. Das ist nicht die ID, die mit `fsvol-` beginnt, sondern ein Hexwert im Muster 8-4-4-4-12. Tragen Sie die UUID eines anderen Volumes ein, ist das Ergebnis der Auswahl leer, und die Ursache ist schwer zu erkennen | Storage-Administration. `AccessPointAlias`, `OntapManagementIp` |
| `OntapPathPrefix` | Bedingt | String, leer | Keine | Kein zu ermittelnder Wert | Der Pfad im Volume, dem die Wurzel des Access Points entspricht. Leer ist die Wurzel des Volumes; bei allen geprüften Konfigurationen war der Wert leer. Nicht leere Werte wurden nicht gemessen | Storage-Administration. `VolumeUuid` |
| `OntapVerifySsl` | Bedingt | String, `false` | AllowedValues: true, false | Angabe von AWS: Die ONTAP-REST-API verlangt entweder, die TLS-Prüfung zu deaktivieren, oder dem Zertifikatspaket der AWS-CA zu vertrauen (`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<Region>.pem`) ([Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api), abgerufen am 2026-12-08) | Bei `false` werden die ONTAP-Zugangsdaten über eine Verbindung gesendet, die die Gegenseite nicht authentifiziert (der Weg liegt im VPC). `true` ist bei der jetzigen Bereitstellung nicht nutzbar (die Vorlage übergibt der Funktion kein Zertifikat). Lassen Sie `false` und schränken Sie Ziele von `OntapRestSecurityGroup` und Berechtigungen des Secrets ein. Welchen Wert Sie im Produktivbetrieb wählen, ist eine Sicherheitsentscheidung Ihrer Organisation. Warum `true` nicht nutzbar ist, steht unter `OntapVerifySsl` in „Begründungen und Warnungen zur Auswahl“ | Sicherheitsverantwortliche. `OntapManagementIp` |

#### Gruppe 10: Fargate (optional)

| Name | Kategorie | Typ und Standard | Einschränkung | So ermitteln | Auswahl | Verantwortlich und gemeinsam zu entscheiden |
|---|---|---|---|---|---|---|
| `FargateImageUri` | Bedingt | String, leer (Fargate wird nicht angelegt) | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | Das gepushte Image: `aws ecr describe-images --repository-name <Repository-Name> --query "imageDetails[].[imageTags,imageDigest]"`. Die URI lautet `<Konto>.dkr.ecr.<Region>.amazonaws.com/<Repository>:<Tag>` oder `...@sha256:<Digest>` | Leer legt kein Fargate an, und Dateien über `LargeFileThresholdBytes` werden ausgenommen. Mit einem Wert verarbeitet Fargate diese Dateien. Statt des Tags empfehlen wir die Form `<Repository-URI>@sha256:<Digest>`. Bauen Sie das Image für arm64 ([Fargate-Image](#fargate-image)). Die Gründe der Empfehlung und das Ermitteln des Digests stehen unter `FargateImageUri` in „Begründungen und Warnungen zur Auswahl“ | Infrastruktur-Administration. `VpcId`, `SubnetIds`, `LargeFileThresholdBytes`, `FargateCpu`, `FargateMemory` |
| `FargateAssignPublicIp` | Bedingt | String, `DISABLED` | AllowedValues: ENABLED, DISABLED | Ziele der Routen des Subnetzes: `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` (zeigt das Ziel von `0.0.0.0/0` auf `igw-`, ist es ein öffentliches Subnetz, bei `nat-` läuft es über NAT) | Die Aufgabe braucht einen Weg, über den sie das Image abrufen und S3 sowie DynamoDB aufrufen kann (Angabe von AWS: Zum Abrufen des Images ist ein Weg ins Internet oder ein VPC-Endpunkt für ECR nötig; [task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html), abgerufen am 2026-12-08). `ENABLED` vergibt in einem öffentlichen Subnetz eine öffentliche IP. `DISABLED` läuft in einem privaten Subnetz über ein NAT-Gateway. Eine Konfiguration, die nur mit VPC-Endpunkten auskommt, wurde bei diesem Pattern nicht geprüft | Infrastruktur-Administration und Sicherheitsverantwortliche. `SubnetIds`, `FargateImageUri` |
| `FargateCpu` | Bedingt | String, `2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | Kein zu ermittelnder Wert | Wählen Sie aus `1024`, `2048`, `4096`, `8192`, `16384`. Gemessen wurde die Konfiguration 2048 (2 vCPU) mit `FargateMemory=8192` (arm64) an Dateien von 5,5 GiB und 51 GiB. Eine Messung, die eine Änderung begründen würde, gibt es nicht | Infrastruktur-Administration. `FargateMemory` |
| `FargateMemory` | Bedingt | String, `8192` | AllowedPattern: `^[0-9]{4,6}$` | Kein zu ermittelnder Wert | Eine ganze Zahl in MiB. Die Kombination mit `FargateCpu` legt die ECS-Tabelle fest: 1024 erlaubt 2048 bis 8192 (in 1024er-Schritten), 2048 erlaubt 4096 bis 16384 (in 1024er-Schritten), 4096 erlaubt 8192 bis 30720 (in 1024er-Schritten), 8192 erlaubt 16384 bis 61440 (in 4096er-Schritten), 16384 erlaubt 32768 bis 122880 (in 8192er-Schritten). Passt die Kombination nicht, wird das Anlegen der TaskDefinition abgelehnt ([Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html), abgerufen am 2026-12-08) | Infrastruktur-Administration. `FargateCpu` |
| `FargateTimeoutSeconds` | Bedingt | Number, `7200` | 300 bis 86400 | Messen Sie die Dauer für die größte Datei (Hash-Berechnung und Kopieren einer 51-GiB-Datei dauerten auf Fargate mit 2 vCPU und 8 GiB 13 Minuten vom Start bis zur Freigabeanfrage) | Der Bereich ist 300 bis 86400. Die Obergrenze einer Fargate-Aufgabe (Hash-Berechnung und Kopieren einer Datei oder Rückholung und Abgleich). Wählen Sie ein Mehrfaches der Dauer für die größte Datei. Eine Zeitüberschreitung wird wiederholt | Betriebsverantwortliche. `LargeFileThresholdBytes`, `FargateCpu` |

### Begründungen und Warnungen zur Auswahl

Begründungen und Warnungen, die nicht in die Spalte „Auswahl“ der Tabellen nach Gruppen passen. Sie stehen je Eintrag mit demselben Namen wie die Tabellenzeile.

- `AccessPointAlias`: Den Netzwerkursprung prüfen Sie mit `aws s3control get-access-point --account-id <12 Ziffern> --name <Name> --query NetworkOrigin`. Ein Access Point mit VPC-Ursprung lehnt Anfragen ab, die nicht über den VPC-Endpunkt dieses VPC kommen, daher kommen Funktionen außerhalb des VPC nicht durch ([Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html), abgerufen am 2026-12-08). Der Dateisystembenutzer lässt sich nach dem Anlegen nicht ändern. Die Auswahl steht unter [Dateisystembenutzer des Access Points](#dateisystembenutzer-des-access-points)
- `ExcludePatterns`: Wenn Sie nur ein Muster schreiben, entfällt der Schutz für VM-Disk-Images und Datenbankdateien. Zum Ergänzen schreiben Sie hinter die gesamte Standardliste in `template.yaml` oder verwenden den Startparameter `excludePatterns` (der nur ergänzen kann). Trennzeichen ist das Komma, Namen mit Komma lassen sich nicht schreiben
- `ApprovalValidityHours`: Der Ingest prüft die Freigabe erneut, wenn die Wiederherstellung abgeschlossen ist. Dauert das Warten auf die Wiederherstellung lange, läuft die Freigabe ab, und die Datei wird nicht kopiert (`NOT_APPROVED`, Grund `APPROVAL_EXPIRED`). Laut AWS dauert `Bulk` bei S3 Glacier Deep Archive bis zu 48 Stunden und `Standard` bis zu 12 Stunden ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), abgerufen am 2026-12-08). Der Standard-`tier` des Ingest ist `Bulk`; setzen Sie daher `ApprovalValidityHours` auf mehr als 48 (z. B. 72) oder den `tier` des Ingest auf `Standard`. Die Angaben von AWS sind die üblichen Dauern (`Bulk` üblicherweise bis zu 48 Stunden, `Standard` üblicherweise bis zu 12 Stunden), keine garantierte Obergrenze. Der Wert ist ein gemeinsamer Parameter, der auch die Gültigkeit des Löschens bei der Archivierung bestimmt; erhöhen Sie ihn, bleiben freigegebene Einträge auch länger gültig, wenn Sie einen Lauf nach der Freigabe stoppen. Abgelehnte Einträge bleiben in `approvalExpired` des Ergebnis-JSON und in `notCopiedReason=APPROVAL_EXPIRED` im Ledger. Die Gebühr der Wiederherstellung ist dann bereits bezahlt; erhöhen Sie `ApprovalValidityHours` und wiederholen Sie den Ingest. S3 Glacier Flexible Retrieval `Standard` war bei 5 Objekten zu je 256 KiB, aufgenommen mit `MapConcurrency=5` und `RestorePollMinutes=30`, von der Wiederherstellungsanfrage bis zum Ende nach 3 Stunden 1 Minute bis 3 Stunden 11 Minuten abgeschlossen (2026-12-09, ap-northeast-1, je 1 Mal in 2 Stacks. AWS nennt 3 bis 5 Stunden; [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), abgerufen am 2026-12-08). Der Lauf bemerkt das Ende bei der Prüfung alle 30 Minuten, höchstens 28 Minuten 34 Sekunden nach dem Ende der Wiederherstellung. Von der Freigabe bis zum Ende des Laufs vergingen 3 Stunden 30 Minuten 26 Sekunden, und bei `ApprovalValidityHours=1` waren 5/5 `APPROVAL_EXPIRED`, bei 24 waren 5/5 `INGEST_VERIFIED`. Die Gebühr der Wiederherstellung ist auch bei Ablauf bereits bezahlt. Wenn Sie beim Ingest `Standard` oder langsamer verwenden, setzen Sie `ApprovalValidityHours` länger als die Dauer der Wiederherstellung plus die Verzögerung von `RestorePollMinutes`. Ein serieller Lauf mit 5 Dateien und `MapConcurrency=1` dauerte insgesamt 17 Stunden 31 Minuten 14 Sekunden, passte in `ApprovalValidityHours=24` und endete mit 5/5 `INGEST_VERIFIED`. Bei S3 Glacier Deep Archive, `MapConcurrency=5` und `ApprovalValidityHours=72` dauerte `Standard` 8 Stunden 30 Minuten 35 Sekunden und `Bulk` 36 Stunden 31 Minuten 36 Sekunden, beide mit 5/5 `INGEST_VERIFIED` (2026-12-10, je 1 Lauf; [Ergebnisse der zusätzlichen Prüfungen](#ergebnisse-der-zusätzlichen-prüfungen)). Die Grundlage der Werte ist je 1 Beobachtung in 1 Umgebung, keine allgemeine Regel
- `MapConcurrency`: Bei einem Dateisystem mit 128 MBps, das 4 Dateien zu je 2 GiB verarbeitet, während ein anderer NFS-Client vom selben Volume 4 KiB liest, betrug dessen Latenz bei `MapConcurrency=4` p99 554 ms und bei 1 p99 2,7 ms (je 1 Messung). Bei vielen Dateien zu je 256 KiB verkürzte sich die Gesamtdauer mit 10 von 69 Minuten auf 7 Minuten. Erreicht der Lauf die Obergrenze gleichzeitiger Lambda-Ausführungen des Kontos, wiederholt er `Lambda.TooManyRequestsException` bis zu 3 Mal, und erschöpfte Einträge werden `FAILED`. Wartet der Ingest auf eine S3-Glacier-Wiederherstellung, wartet `MapConcurrency=1` Datei für Datei nacheinander, die Gesamtdauer beträgt also etwa die Zahl der Dateien mal die Wiederherstellungsdauer. Bei `MapConcurrency=4` gingen 4 Wiederherstellungsanfragen innerhalb von 0,2 Sekunden hinaus, und die 5. Datei wartete auf einen freien Platz (2026-12-08, S3 Glacier Flexible Retrieval `Standard`, 1 Mal)
- `RestorePollMinutes`: Gemessene Wartezeiten (jeweils 1 Messung): bei S3 Glacier Flexible Retrieval `Standard` beim ersten Objekt 3 Stunden 10 Minuten, bei `Bulk` 5 Stunden 28 Minuten, bei S3 Glacier Deep Archive `Standard` etwa 8 Stunden 21 Minuten. Die Angaben von AWS: S3 Glacier Flexible Retrieval `Expedited` 1 bis 5 Minuten, `Standard` 3 bis 5 Stunden, `Bulk` 5 bis 12 Stunden, S3 Glacier Deep Archive `Standard` bis zu 12 Stunden, `Bulk` bis zu 48 Stunden ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), abgerufen am 2026-12-08)
- `SubnetIds`: Auch wenn Sie Lambda an ein öffentliches Subnetz anbinden, kommt es nicht ins Internet ([Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), abgerufen am 2026-12-08). Wählen Sie für Fargate ein öffentliches Subnetz (`FargateAssignPublicIp=ENABLED`), erreicht die ONTAP-REST-Funktion im selben Subnetz Secrets Manager und S3 nicht, weil das ENI einer an ein öffentliches Subnetz angebundenen Lambda keine öffentliche IP erhält
- `OntapSecretArn`: Die ONTAP-REST-API nutzt dieses Pattern nur zum Lesen der Dateiliste und der Attribute eines Volumes (`/api/storage/volumes/{uuid}/files`). Ein ONTAP-Administrator kann nach wiederholten fehlgeschlagenen Authentifizierungen gesperrt werden. Die Anzahl prüfen Sie in der ONTAP-Dokumentation. Übergeben Sie das Passwort aus einer Datei (Berechtigung 600), damit es nicht im Befehlsverlauf bleibt (Nr. 5 unter [Befehle zum Sammeln der Werte vor der Bereitstellung](#befehle-zum-sammeln-der-werte-vor-der-bereitstellung))
- `OntapVerifySsl`: Bei `true` scheitert die Prüfung, weil das Zertifikat des Verwaltungsendpunkts nicht von einer öffentlichen CA signiert ist, und der Lauf bleibt in der Auswahl stehen (am realen System bestätigt). Die Funktion kann ein Zertifikat aus der Umgebungsvariablen `ONTAP_CA_CERT_PATH` lesen, aber diese Vorlage enthält keine Einstellung, die der Funktion ein Zertifikat übergibt
- `FargateImageUri`: Die Aufgabe mit diesem Image schreibt die Prüfsummen von Dateien über 5 GiB ins Ledger, und diese Werte begründen das Löschen. Ein Tag lässt sich auf ein anderes Image umsetzen. Den Digest ermitteln Sie mit `aws ecr describe-images --repository-name <Repository> --image-ids imageTag=<Tag> --query 'imageDetails[0].imageDigest' --output text`. Geben Sie ein Tag an, machen Sie die Tags des ECR-Repositorys unveränderlich (immutable). Die Vorlage akzeptiert nur Referenzen mit Tag oder Digest

### Werte, die gemeinsam festzulegen sind

Die folgenden Kombinationen sind in `Rules` der Vorlage so festgelegt, dass CloudFormation sie vor der Bereitstellung ablehnt. Die Auswertung von `Rules` wurde mit cfn-lint und der SAM-Transformation geprüft; die Auswertung durch CloudFormation selbst wurde nicht bestätigt.

| Kombination | Prüfung | Anzeige von CloudFormation bei Fehlschlag (englisch) |
|---|---|---|
| ONTAP REST oder Fargate nutzen | Ist einer der Parameter `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` oder `FargateImageUri` gesetzt, ist `VpcId` nicht leer | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| Die 3 Werte für ONTAP REST | Ist einer der Parameter `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` gesetzt, sind alle drei gesetzt | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| Zweite Kopie | `SecondCopyBucketName` ist nicht `ArchiveBucketName` | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| Quelle des Ingest | `IngestSourceBucketName` ist nicht `ArchiveBucketName` | `IngestSourceBucketName must not be the archive bucket.` |
| Präfix | `ArchivePrefix` ist nicht `manifests/` | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| Abfrageintervall der Wiederherstellung | Bei `RestorePollMinutes` von 1 bis 7 liegt `RestoreMaxWaitHours` in dem Bereich, der mit diesem Intervall in die Obergrenze des Verlaufs passt (bei 1 Minute höchstens 23, bei 2 Minuten höchstens 47, bei 3 Minuten höchstens 71, bei 4 Minuten höchstens 95, bei 5 Minuten höchstens 119, bei 6 Minuten höchstens 142, bei 7 Minuten höchstens 166. Ab 8 Minuten bis 168) | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |
| CPU und Speicher von Fargate | `FargateMemory` (MiB) je `FargateCpu`. 1024 erlaubt 2048 bis 8192, 2048 erlaubt 4096 bis 16384 (bis hierhin in 1024er-Schritten), 4096 erlaubt 8192 bis 30720 (in 1024er-Schritten), 8192 erlaubt 16384 bis 61440 (in 4096er-Schritten), 16384 erlaubt 32768 bis 122880 (in 8192er-Schritten) ([Task CPU and memory bei Amazon ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html), geprüft am 2026-12-08) | `For FargateCpu <n>, FargateMemory must be one of: … (MiB).` |

Kombinationen, die `Rules` nicht prüfen kann, prüfen Sie anhand der Spalte „Auswahl“ der Tabellen.

| Kombination | Was zu prüfen ist |
|---|---|
| `ApprovalAlarmHours` und `ApprovalTimeoutHours` | `ApprovalAlarmHours` muss kleiner als `ApprovalTimeoutHours` sein (bei Gleichheit oder mehr endet der Lauf per Zeitüberschreitung vor dem Alarm) |
| `SubnetIds` und `VpcId` | `SubnetIds` müssen Subnetze aus `VpcId` sein. Setzen Sie `VpcId`, setzen Sie auch mindestens ein Subnetz in `SubnetIds`. Bleibt es leer, gibt es kein Subnetz für die ONTAP-REST-Funktion und die Fargate-Aufgabe (`cfn-lint` warnt vor leeren Werten; das Ergebnis bei der Bereitstellung wurde nicht geprüft) |
| `ApprovalValidityHours` und Dauer des Löschens | Länger wählen als die Dauer bis zum Ende des Löschens nach der Freigabe |
| `FargateAssignPublicIp` und Subnetz | Passend zur Art des Subnetzes (öffentlich oder über NAT) |
| `AccessPointAlias` und `AccessPointArn` | Zwei Schreibweisen desselben Access Points. IAM braucht beide; bei nur einer gelingt die Bereitstellung, doch die Laufzeit lehnt ab |

### Wann der Standard nicht beibehalten werden sollte

- `ExcludePatterns`: Wenn das Volume „Dateien, die offen bleiben und weiter beschrieben werden“ oder „Dateien, die nur zusammen mit anderen Sinn ergeben“ enthält, die nicht zu den 16 Standardmustern gehören (z. B. `*.parquet`)
- `ExcludePrefixes`: Wenn es Ordner gibt, die einer Sicherung (Legal Hold) unterliegen
- `DataClassification`: Wenn die Klassifizierung der Quelldaten nicht `RESTRICTED` ist
- `MapConcurrency`: Solange das Volume auch Lese- und Schreibzugriffe der Fachanwendungen bedient, bleibt der Wert 1
- `RequireSeparateApprover` und `ApprovalSigning`: Im Produktivbetrieb bleiben beide `true`
- `ApprovalTimeoutHours`: Klären Sie mit den Freigebenden, ob der Wert zu der Zeit passt, in der sie antworten können
- `EnableArchiveVersioning`: Setzen Sie `true`, wenn sich Freigabeprotokolle und Kopien nach Überschreiben oder versehentlichem Löschen wiederherstellen lassen sollen

### Befehle zum Sammeln der Werte vor der Bereitstellung

```bash
# 1. Access Point: Alias, ARN, Zustand, zugehöriges Volume, Dateisystembenutzer
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. Netzwerkursprung (muss Internet sein)
aws s3control get-access-point --account-id <12-stellige Konto-ID> --name <Name des Access Points> --query NetworkOrigin
# 3. Volume: UUID, Sicherheitsstil, Snapshot- und Tiering-Einstellungen, Junction-Pfad, Dateisystem
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. Dateisystem: VPC, Subnetze, Verwaltungsendpunkt
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. ONTAP-REST-Zugangsdaten (das Passwort aus einer Datei übergeben. creds.json ist {"username":"<Benutzername>","password":"<Passwort>"}, Berechtigung 600)
aws secretsmanager create-secret --name <Name> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <Name> --query ARN --output text
```

### `samconfig.toml` schreiben

- Einen leeren Wert schreiben Sie als `"Name=\"\""`. Eine Zeile nur mit `"Name="` lehnt die SAM CLI (mit 1.169.0 geprüft) mit `is not a valid format` ab, und die Bereitstellung beginnt nicht. Bei Parametern, deren Standard leer ist, dürfen Sie die Zeile auch weglassen
- Eine Liste ist ein einziges, durch Kommas getrenntes Element ohne Leerzeichen (`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`)
- Eine Zeile für `ExcludePatterns` steht nicht im Beispiel. Schreiben Sie einen Wert, ersetzt er die Standardliste. Lassen Sie ihn leer, entfallen alle Standardschutzmaßnahmen
- Die Reihenfolge der Parameter im Beispiel entspricht den Gruppen der CloudFormation-Konsole

### Dateisystembenutzer des Access Points

Der Dateisystembenutzer des Access Points lässt sich nach dem Anlegen nicht ändern. Wollen Sie neu wählen, legen Sie den Access Point neu an und ersetzen `AccessPointAlias` und `AccessPointArn`.

| Benutzer | Verhalten bei diesem Pattern (die Umgebung steht im „Messprotokoll“) | Einschränkung |
|---|---|---|
| UNIX root | Dateien mit Eigentümer 1234:5678 und Modus 640 ließen sich lesen, kopieren und löschen | Eine Ablehnung nach Eigentümer und Modus tritt nicht auf. Die Berechtigungsgrenze liegt allein auf AWS-Seite (IAM und Access-Point-Richtlinie) |
| UNIX-Benutzer außer root (`pcuser`, uid 65534, 1 Messung) | Dateien in einem eigenen Verzeichnis wurden gelöscht. In einem Verzeichnis 755 mit Eigentümer root gelang die Kopie, aber `DeleteObject` ergab `AccessDenied`, der Eintrag blieb `DELETING`, das Ergebnis war `COMPLETED_WITH_ERRORS`, und die Datei blieb erhalten | Wählen Sie einen Benutzer, der in das Zielverzeichnis schreiben kann. Dateien, die sich nicht löschen lassen, bleiben erhalten |
| LDAP-UNIX-Benutzer (Stil UNIX. Der Name wird über LDAP und ns-switch aufgelöst) | Mit `ldapuser1` und `ldapuser2` wurde der Access Point mit 3/3 und 1/1 `AVAILABLE` angelegt. Eigentümer der aufgenommenen Dateien sind `uidNumber` und die `gidNumber` der primären Gruppe aus LDAP (bei NFSv3 20001:20100 und 20002:20200) | Die LDAP-Konfiguration der SVM sowie `passwd` und `group` im ns-switch sind nötig. Lässt sich der Name nicht auflösen, folgt nach etwa 40 Sekunden `FAILED`. Auch bei angehaltenem LDAP liefen die Datenoperationen eines bereits aufgelösten Benutzers 32 Minuten 25 Sekunden weiter. Das Verfahren steht unter [Schritte: LDAP-UNIX-Benutzer als Dateisystembenutzer des Access Points festlegen](#schritte-ldap-unix-benutzer-als-dateisystembenutzer-des-access-points-festlegen) |
| Name eines AD-Domänenbenutzers als `UnixUser` (Stil UNIX) | Hat die SVM keinen UNIX-Benutzer desselben Namens, endet das Anlegen in `FAILED` (`Failed to lookup the provided user in ONTAP.`), sowohl in der Form `AVDGOVK\authorized` als auch mit dem bloßen Benutzernamen. Mit einem UNIX-Benutzer in den SVM-Dateien wird der Access Point `AVAILABLE`. Die Zuordnung `win_unix` wurde nicht herangezogen (2026-12-10, 7 `FAILED`, 2 `AVAILABLE`) | Legen Sie den UNIX-Benutzer zuerst in den SVM-Dateien oder in LDAP an und bestimmen Sie uid und gid. Brauchen Sie die Entsprechung zur AD-SID, verwenden Sie ein Volume im NTFS-Stil und einen Access Point vom Typ WINDOWS. Zur Entscheidung siehe [Entscheidungen zum Ingest bei einer SVM mit AD-Beitritt](#entscheidungen-zum-ingest-bei-einer-svm-mit-ad-beitritt) |
| Windows-Benutzer (NTFS-Stil. Lokaler Benutzer eines CIFS-Servers ohne AD-Beitritt und Domänenbenutzer einer SVM mit AD-Beitritt) | Archivierung, Löschung und Rückholung mit `Expedited` von 3 Dateien liefen durch | Eine SVM mit AD-Beitritt braucht Erreichbarkeit der Domänencontroller (Nr. 8 unter [Voraussetzungen für Bereitstellung und Betrieb](#voraussetzungen-für-bereitstellung-und-betrieb)). NTFS-Eigentümer und -ACLs werden nicht zurückgeholt ([Attribute neu setzen](#attribute-neu-setzen)). Setzen Sie bei einem Ingest zuerst eine ACL auf das Ziel-Elternverzeichnis, die den Benutzer des Access Points enthält ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)) |

### Netzwerk-Voraussetzungen

Verwenden Sie einen Access Point mit dem Netzwerkursprung `Internet`. Die 9 Lambda-Funktionen außer `ontap_rest` laufen außerhalb des VPC, und auch die SDK-Integration von Step Functions ruft den Access Point von außerhalb des VPC auf. Der Netzwerkursprung lässt sich nach dem Anlegen nicht ändern.

| Komponente | Wo sie läuft | Was sie erreicht | Möglichkeiten für den Weg |
|---|---|---|---|
| Die Funktionen `select`, `record`, `ledger`, `approval`, `delete`, `summarize`, `restore`, `ingest` und `watchdog` | Außerhalb des VPC | Access Point, Archiv-Bucket, DynamoDB und weitere | Öffentliche AWS-Endpunkte (keine Einstellung nötig) |
| Die Funktion `ontap_rest` | Im VPC von `SubnetIds` | TCP 443 des ONTAP-Verwaltungsendpunkts, Secrets Manager, S3 | NAT-Gateway oder ein Interface-Endpunkt für Secrets Manager und ein Gateway-Endpunkt für S3. Auch in einem öffentlichen Subnetz hat das ENI der Lambda keine öffentliche IP und kommt nicht nach außen ([AWS-Dokumentation](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), geprüft am 2026-12-08) |
| Fargate-Aufgabe (Dateien über 5 GiB) | Im VPC von `SubnetIds` | Access Point, Archiv-Bucket, DynamoDB, ECR, CloudWatch Logs | NAT-Gateway, oder ein öffentliches Subnetz mit `FargateAssignPublicIp=ENABLED`. Eine Konfiguration, die nur mit VPC-Endpunkten auskommt, wurde bei diesem Pattern nicht gemessen |

Damit die ONTAP-REST-Funktion den Verwaltungsendpunkt erreicht, erlauben Sie in der Sicherheitsgruppe der Netzwerkschnittstellen des Dateisystems TCP 443 aus `OntapRestSecurityGroup`. Die ID dieser Sicherheitsgruppe steht in der Stack-Ausgabe `OntapRestSecurityGroupId`.

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### Parallelität festlegen

`MapConcurrency` ist die Anzahl der gleichzeitig verarbeiteten Dateien. Bei einem Dateisystem der 1. Generation `SINGLE_AZ_1` mit 128 MBps und `MapConcurrency=1` lag `NetworkThroughputUtilization` des Dateisystems höchstens bei 58 %, und das Lesen eines NFS-Probes auf demselben Volume hatte p99 2,7 ms. Bei 4 betrug die Auslastung höchstens 113 % und p99 554 ms (4 Dateien zu je 2 GiB, je 1 Messung; „Performance Considerations“). Bei nicht gemessenen Konfigurationen erhöhen Sie den Wert, ausgehend vom folgenden Startwert, jeweils um 1 und beobachten auf jeder Stufe diese beiden Werte.

| Durchsatzkapazität | `MapConcurrency` als Startwert | Begründung |
|---|---|---|
| 128 MBps (1. Generation `SINGLE_AZ_1`) | 1 | Gemessen |
| 384 MBps | 3 | Rechnung `0.58 × 384 ÷ 72` (das Lesen eines Datenstroms mit etwa 72 MB/s angenommen). Nicht gemessen |

Gehen Sie zurück, wenn das Maximum von `NetworkThroughputUtilization` während des Laufs 58 % übersteigt oder p99 der Fachanwendungs-Clients mehr als das Doppelte des Werts vor dem Lauf beträgt. Senken Sie `MapConcurrency` um 1 (wirksam ab neuen Läufen). Prüfen Sie außerdem, dass die gleichzeitigen Lambda-Ausführungen des Kontos (`UnreservedConcurrentExecutions` in `aws lambda get-account-settings --query 'AccountLimit'`) ein Mehrfaches von `MapConcurrency` betragen.

### Abfrageintervall der Wiederherstellung

Das Warten auf die Wiederherstellung bei Rückholung und Ingest wiederholt sich innerhalb der Ausführung je Datei im Abstand von `RestorePollMinutes`. Der Verlauf einer Ausführung umfasst höchstens 25.000 Ereignisse. Eine Wiederholung wurde mit 14 Ereignissen gezählt (Wait 2, Task 5, Task 5, Choice 2; aus den Ereignisarten gezählt, im Ausführungsverlauf nicht gemessen). Ein `RestorePollMinutes`, das nicht innerhalb von 80 % der Obergrenze bleibt, lehnt beim Anlegen und Aktualisieren des Stacks die `Rules` der Vorlage ab (die Auswertung durch CloudFormation selbst wurde noch nicht geprüft). Auch einen Wert, der die `Rules` passiert, lehnt `select` von `restore` und `ingest` mit `InvalidConfiguration` ab. Bei der Prüfung am realen System am 2026-12-08 nahm ein Stack ohne `Rules` die Aktualisierung auf `RestorePollMinutes=1` und `RestoreMaxWaitHours=72` an, und die erste Rückholung endete nach 1 Sekunde mit `InvalidConfiguration`. Bei `RestorePollMinutes=1` werden für `RestoreMaxWaitHours` höchstens 23 akzeptiert (`floor(24 × 60 ÷ 1) × 14` ergibt 20.160 und liegt damit über 20.000, also 80 % der Obergrenze).

| `RestoreMaxWaitHours` | Maximale Wiederholungen (bei `RestorePollMinutes=1`) | Kleinster akzeptierter Wert von `RestorePollMinutes` |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1.440 | 2 |
| 48 | 2.880 | 3 |
| 72 (Standard) | 4.320 | 4 |
| 168 (Maximum) | 10.080 | 8 |

### Startparameter

Das ist die Eingabe (JSON) beim Start einer Ausführung. Es sind keine Parameter der Vorlage. Die Implementierung steht in `shared/archive_verify/plan.py`. Boolesche Werte übergeben Sie als JSON-`true` / `false`. Die Zeichenfolge `"false"` ist ein Eingabefehler (CloudFormation-Parameter sind dagegen die Zeichenfolgen `"true"` / `"false"`).

#### Archivierung (Zustandsautomat `archive`)

| Name | Typ | Pflicht | Standard | Bereich und Inhalt |
|---|---|---|---|---|
| `olderThanDays` | Ganzzahl | Pflicht | Keiner | 0 oder mehr. Bei `selection=MTIME` werden Dateien gewählt, deren letzte Änderung mindestens so viele Tage zurückliegt, bei `ATIME` deren letzter Zugriff |
| `runId` | Zeichenfolge | Optional | Name der Step-Functions-Ausführung | 1 bis 64 Zeichen aus `[A-Za-z0-9._-]`. Werte, die auf `-items`, `-selection`, `-candidates`, `-approval`, `-approval-signed`, `-result`, `-reapply`, `-map-results`, `-delete-results` oder `-ingest-results` enden, und Werte, die `-restore-` enthalten, sind ein Eingabefehler (weil Schlüssel unter `manifests/` sonst mit denen einer anderen Ausführung übereinstimmen würden) |
| `dryRun` | Boolean | Optional | `true` | Mit `false` wird auch gelöscht. Auch bei `true` werden Kopien angelegt |
| `storageClass` | Zeichenfolge | Optional | `DEEP_ARCHIVE` | `GLACIER_IR`, `GLACIER`, `DEEP_ARCHIVE`. Die Mindestspeicherdauer beträgt bei `GLACIER_IR` und `GLACIER` 90 Tage, bei `DEEP_ARCHIVE` 180 Tage. Auch bei `dryRun=true` wird in diese Klasse geschrieben, geben Sie sie bei Testläufen also ausdrücklich an |
| `selection` | Zeichenfolge | Optional | `MTIME` | `MTIME`, `ATIME`. `ATIME` braucht die ONTAP-REST-Parameter |
| `maxFiles` | Ganzzahl | Optional | `1000` | 1 bis 100.000. Die Obergrenze für einen Lauf. Bei Testläufen nehmen Sie 5 bis 20 |
| `prefix` | Zeichenfolge | Optional | Leer | Das Präfix der Zielschlüssel. Ein Anfang mit `/` und Trennzeichen mit `..` sind ein Eingabefehler |
| `requestedBy` | Zeichenfolge | Pflicht bei `dryRun=false` und `RequireSeparateApprover=true` | Keiner | Der ARN der startenden Identität (`aws sts get-caller-identity --query Arn --output text`). Höchstens 2.048 Zeichen |
| `captureAttributes` | Zeichenfolge | Optional | `ONTAP_REST` bei `selection=ATIME`, sonst `NONE` | `NONE`, `ONTAP_REST`. `ONTAP_REST` braucht die ONTAP-REST-Parameter |
| `minSizeBytes` | Ganzzahl | Optional | `MinFileSizeBytes` (131.072) | 0 oder mehr. Dateien unter dieser Größe werden nicht gewählt |
| `excludePatterns`, `excludePrefixes` | Array von Zeichenfolgen | Optional | Leer | Höchstens 50 Einträge mit je höchstens 512 Zeichen. Sie werden zu den Werten des Stacks hinzugefügt (nicht entfernbar) |
| `allowOversize` | Boolean | Optional | `false` | Mit `true` werden auch Dateien über 50 GiB gewählt. Bei der Rückholung werden sie nicht auf den Access Point kopiert (`RESTORED_IN_BUCKET`) |
| `resume` | Boolean | Optional | `false` | Mit `true` werden für den `runId` einer unterbrochenen Ausführung die Bereinigung des Löschens (`reconcile`) und eine erneute Freigabe ausgeführt |

#### Rückholung (Zustandsautomat `restore`)

| Name | Typ | Pflicht | Standard | Bereich und Inhalt |
|---|---|---|---|---|
| `runId` | Zeichenfolge | Pflicht | Keiner | Der `runId` im Ledger der zurückzuholenden Dateien (der der Archivierungsausführung) |
| `keys` oder `prefix` | Array von Zeichenfolgen oder Zeichenfolge | Genau eines von beiden | Keiner | Die Liste der zurückzuholenden Schlüssel oder ein Präfix. Eine Eingabe mit beiden oder mit keinem ist ein Eingabefehler |
| `tier` | Zeichenfolge | Optional | `Bulk` | `Expedited`, `Standard`, `Bulk`. Die Stufe der S3-Glacier-Wiederherstellung |
| `days` | Ganzzahl | Optional | `7` | 1 bis 365. Die Anzahl der Tage, die die wiederhergestellte temporäre Kopie erhalten bleibt |
| `retryMismatched` | Boolean | Optional | `false` | Mit `true` werden nur Einträge mit `RESTORE_MISMATCH` erneut zurückgeholt, wobei sie mit der Kopie im Bucket überschrieben werden |
| `restoreRunId` | Zeichenfolge | Optional | Name der Step-Functions-Ausführung | Die Kennung der Rückholungsausführung. Es gelten dieselben Regeln wie für `runId` |

#### Ingest (Zustandsautomat `ingest`)

Er steht in der Tabelle „Ingest“ unter „Ablauf der Verarbeitung“ (nur nutzbar, wenn Sie `IngestSourceBucketName` gesetzt haben).

## Ablauf der Verarbeitung

### Archivierung

![Architekturdiagramm. AWS Step Functions ruft AWS Lambda, AWS Fargate und Amazon DynamoDB auf und fordert eine Freigabe an. Die Dateien werden vom Volume über S3 Access Points in den S3-Glacier-Bucket kopiert; der zweite Bucket ist optional.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[Version mit dunklem Hintergrund](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

Die Startparameter stehen unter „Parameter auswählen“ in den [Startparametern](#archivierung-zustandsautomat-archive). `olderThanDays` ist Pflicht, und der Standard von `dryRun` ist `true`. Ein Lauf mit `dryRun=false` muss bei `RequireSeparateApprover=true` (Standard) den ARN der startenden Identität in `requestedBy` enthalten.

| Stufe | Verarbeitung | Umsetzung |
|---|---|---|
| 1. Auswählen | `MTIME`: `LastModified` aus `ListObjectsV2` des Access Points. `ATIME`: `accessed_time` der ONTAP-REST-API (Lambda im VPC). Die Ausschlüsse (Tabelle „Was von der Auswahl ausgenommen wird“) werden angewendet | `select`, `ontap_rest` |
| 2. Festhalten | Größe, ETag, SHA-256, CRC64NVME und, falls erhältlich, uid, gid, mode, mtime und atime im Ledger. Bis 5 GiB mit Lambda, darüber mit Fargate | `record`, Fargate-Aufgabe |
| 3. Kopieren | Bis 5 GiB mit `copyObject` der SDK-Integration (`SHA256`, das ETag aus dem Ledger als `CopySourceIfMatch`). Darüber ein mehrteiliges Kopieren mit Fargate (`CRC64NVME`) | Step Functions, Fargate |
| 4. Abgleichen | Größe und Prüfsumme aus `HeadObject` (`ChecksumMode=ENABLED`) des Buckets mit dem Ledger vergleichen. Stimmen sie nicht überein, bleibt der Eintrag als `MISMATCH` und wird vom Löschen ausgenommen | `ledger` |
| 5. Zweite Kopie (optional) | Vom Access Point in einen anderen Bucket derselben Region kopieren und gleich abgleichen. Bei Abweichung wird er vom Löschen ausgenommen | Step Functions, `ledger` |
| 6. Freigabe anfordern | Die Liste der übereinstimmenden Dateien nach `manifests/<runId>.json` schreiben, per SNS benachrichtigen und mit `waitForTaskToken` warten. Was in Manifest und Benachrichtigung steht, ist unter dieser Tabelle aufgelistet | `approval` |
| 7. Freigabe festhalten | Nur bei `dryRun=false`. Ist der Freigebende derselbe wie der Starter, wird abgelehnt. Andernfalls setzt es jede Datei der Liste im Ledger von `VERIFIED` auf `APPROVED` und schreibt `manifests/<runId>-approval.json` | `approval` |
| 8. Löschen | Nur Dateien, die im Ledger `APPROVED` sind. Je Datei werden Access Point und Kopie geprüft, und nur wenn alle Prüfungen bestehen, wird `DeleteObject` aufgerufen. Inhalt der Prüfungen und Behandlung der Ergebnisse stehen unter dieser Tabelle | `delete` |
| 9. Festhalten | `manifests/<runId>-result.json` und EMF-Metriken (Anzahlen, Bytes, Anzahl der Ausschlüsse). Bleibt `DELETING` oder `APPROVED` übrig, ist das Ergebnis `COMPLETED_WITH_ERRORS` | `summarize` |

Manifest und Benachrichtigung von Stufe 6 enthalten Folgendes.

- Das Manifest enthält die Auswahlbedingung (`selectionRule`) und die Änderungszeit jeder Datei (wenn ONTAP sie liefert, die letzte Zugriffszeit).
- Die Benachrichtigung enthält die Auswahlbedingung, Speicherklasse und Mindestspeicherdauer, Größen und das SHA-256 des Manifests.
- Gibt es Dateien mit nur einer Kopie, enthält die Benachrichtigung auch diese Warnung.
- Gibt es Dateien über 50 GiB, die sich nicht auf den Access Point zurückholen lassen, enthält die Benachrichtigung auch diese Warnung (sie bleiben als Kopie im Archiv-Bucket).
- Bei der Freigabe einer Löschung enthält die Benachrichtigung auch einen Satz, der dazu auffordert, die Aufbewahrungsdauer der Backups zu prüfen.

Stufe 8 läuft je Datei in dieser Reihenfolge.

1. ETag und Größe auf dem Access Point mit dem Ledger vergleichen.
2. Auf der Kopie im Archiv-Bucket (und, falls `SecondCopyBucketName` gesetzt ist, auch auf der zweiten Kopie) `HeadObject` (mit Prüfsumme) ausführen und mit der Prüfsumme im Ledger vergleichen.
3. Stimmt alles überein, `DeleteObject` aufrufen.
4. Weichen ETag oder Größe ab, bleibt der Eintrag als `CHANGED`.
5. Fehlt die Kopie, weicht die Prüfsumme ab, fehlt sie oder ist sie nicht lesbar, wird der Eintrag `NOT_VERIFIED` (Status `archive copy missing or changed: …`), und die Datei wird nicht gelöscht.
6. Vorübergehende Fehler (Drosselung, 5xx) werden wiederholt.

`selection=ATIME` hängt von der Einstellung des Volumes ab, ob atime (die letzte Zugriffszeit) aktualisiert wird. Lesen Sie vor der Nutzung die folgenden zwei Einstellungen in ONTAP. Sie lassen sich über den nicht dokumentierten CLI-Durchgriff der ONTAP-REST-API lesen: `GET /api/private/cli/volume?volume=<Volume-Name>&fields=atime_update,atime_update_period` (ssh ist nicht nötig). Um sie mit ONTAP-Befehlen zu lesen, verbinden Sie sich mit `ssh fsxadmin@<DNS-Name des Verwaltungsendpunkts des Dateisystems>`, führen Sie `set -privilege advanced` aus und danach `volume show -vserver <SVM-Name> -volume <Volume-Name> -fields atime-update,atime-update-period` (diesen ssh-Weg hat diese README nicht ausgeführt). Die ONTAP-Befehlsreferenz beschreibt `-atime-update` als Einstellung, ob die letzte Zugriffszeit des Inodes beim Lesen der Datei aktualisiert wird, mit dem Standard `true`. `-atime-update-period` ist die Mindestzahl von Sekunden zwischen zwei Aktualisierungen und wird nur verwendet, wenn `-atime-update` aktiv ist. Einen Standardwert nennt diese Seite nicht ([volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html), abgerufen am 2026-12-08). Am 2026-12-08 ergab das Lesen per REST auf einem Volume eines Dateisystems der 1. Generation `SINGLE_AZ_1` (128 MBps) `atime_update` = `true` und `atime_update_period` = `0` (1 Mal. Andere Einstellungen wurden nicht gemessen).

Das Lesen durch dieses Pattern aktualisiert die atime der gelesenen Datei. Ein Dry Run (Hash-Berechnung und Lesen beim Kopieren), andere Lesezugriffe über den Access Point, Lesen per NFS und `touch -a` setzen die atime alle auf die aktuelle Zeit. Startet man deshalb direkt nach einem Dry Run mit `selection=ATIME` mit derselben Eingabe einen `selection=ATIME`-Lauf mit `olderThanDays` von 1 oder mehr, werden 0 Dateien gewählt. Die Messung (2026-12-08, je 3 Dateien) ergab: Wählte ein Dry Run mit `olderThanDays=5` 3 Dateien, deren atime auf 10 Tage zuvor zurückgesetzt war, wurde die atime in 3 von 3 Fällen unmittelbar nach dem Lesen die aktuelle Zeit, und ein anschließender Lauf mit derselben Eingabe wählte 0 Dateien. Auch Lesen per NFS und `touch -a` setzten die atime auf die aktuelle Zeit (je 3 Dateien, 3 von 3 Fällen). Bis die Aktualisierung in der Dateiliste von ONTAP erscheint, vergeht eine Verzögerung. Nach einem Lesen über den Access Point war sie länger als 7 Sekunden und höchstens 28 Sekunden (3 Mal. Nach 7, 20 und 21 Sekunden nicht sichtbar, nach 14, 27 und 28 Sekunden sichtbar). Auch die Rückholung liest dasselbe Volume, wie sich ihr Lesen auf die atime auswirkt, wurde nicht gemessen. Lesen Sie Dateien, die Sie mit `selection=ATIME` auswählen wollen, nicht vor einem anderen Lauf. Wollen Sie nach einem Dry Run dieselben Kandidaten im Produktivlauf wählen, verwenden Sie `selection=MTIME`.

Es gibt 0-Dateien-Ergebnisse, die nicht erklärt sind. Bei 2 von 6 Prüfungen wurden unmittelbar nach dem Zurücksetzen der atime 0 Dateien gewählt, und 8 und 80 Sekunden später wurden dieselben Dateien gewählt. Die ONTAP-Antwort dazu wurde nicht festgehalten, daher ist nicht geprüft, ob sich das mit der obigen Verzögerung erklären lässt. Eine Änderung von `atime_update` und `atime_update_period` wurde nicht gemessen.

Auch bei `dryRun=true` läuft der Ablauf bis Stufe 6. Das heißt, es wird kopiert, und der Speicherpreis der Archivklasse (mit Mindestspeicherdauer) fällt an. Setzen Sie beim Ausprobieren `maxFiles` klein. Gelöscht wird nichts. Die Bedeutung von `outcome` im Ergebnis steht in der Tabelle unter „Der erste Dry Run“. Die Prüfung unmittelbar vor dem Löschen verhindert, dass in der Zeit zwischen dem Abgleich direkt nach dem Kopieren (`VERIFIED`) und dem Löschen (einschließlich der Wartezeit auf die Freigabe) die Kopie verschwindet oder ausgetauscht wird und nur noch die Datei auf dem Volume gelöscht wird.

Der Status im Ledger geht über `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED` und `RESTORE_VERIFIED` voran, und die Zwischenausgänge sind `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH` und `RESTORED_IN_BUCKET`. Gelöscht werden kann nur, was `APPROVED` ist (wenn Sie `SecondCopyBucketName` gesetzt haben, nur nach dem abgeschlossenen Abgleich der zweiten Kopie).

Ein bereits verwendeter `runId` ist ein Eingabefehler. Das gilt auch, wenn eine andere Ausführung gerade mit demselben `runId` begonnen hat und das Ledger noch keinen Eintrag hat (`already used by another execution`). Auch der `runId` einer Ausführung, die vor dem Ende der Auflistung fehlschlug, ist nicht mehr verwendbar; nehmen Sie also einen neuen `runId`. Nur um eine unterbrochene Ausführung fortzusetzen, hängen Sie an denselben `runId` `"resume": true` an ([Wiederaufnahme einer unterbrochenen Löschung](#wiederaufnahme-einer-unterbrochenen-löschung)). Ein `runId` mit einer Endung, die mit Schlüsseln unter `manifests/` kollidiert, ist ebenfalls ein Eingabefehler (die Liste der Endungen steht in der Zeile `runId` der [Startparameter](#archivierung-zustandsautomat-archive)).

Da der `runId` im Schlüssel des Archiv-Buckets steckt, überschreiben sich Dry Run, Produktivlauf und eine erneute Archivierung nach einer Änderung nicht gegenseitig. Ohne Versionierung ist ein Überschreiben ein Löschen des vorherigen Objekts, und bei Klassen mit Mindestspeicherdauer kann die Gebühr für vorzeitiges Löschen anfallen. Eine Ausführung, die mitten im Kopieren stehen blieb (Einträge, die auf `SELECTED`, `RECORDED` oder `COPIED` blieben), lässt sich mit `resume` nicht fortsetzen. Wählen Sie mit einem neuen `runId` neu aus, bleiben die Kopien des alten `runId` im Archiv-Bucket, obwohl das Ledger nicht `VERIFIED` ist. Bei Klassen mit Mindestspeicherdauer unterliegen sie der Gebühr für vorzeitiges Löschen, daher gleichen Sie alte Kopien mit den Ledger-Einträgen ab, bevor eine berechtigte Identität sie löscht.

Was von der Auswahl ausgenommen wird:

| Bedingung | Standard | Grund |
|---|---|---|
| Größer als 50 GiB | Wird ausgenommen, und im Ledger wird `SKIPPED_TOO_LARGE` festgehalten. Mit `allowOversize: true` lässt es sich einbeziehen | Die offizielle Seite ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), abgerufen am 2026-11-26) schreibt "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". Die Rückholung schreibt auf den Access Point, daher werden größere Dateien nicht auf den Access Point kopiert. Die S3-Glacier-Wiederherstellung wird angefordert, im Ledger wird `RESTORED_IN_BUCKET` festgehalten, und der Anwender lädt direkt über den Bucket-Schlüssel herunter |
| Kleiner als `MinFileSizeBytes` | 131.072 Bytes (128 KiB). Über die Eingabe `minSizeBytes` änderbar | Laut [Vergleich der Amazon-S3-Speicherklassen](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (abgerufen am 2026-11-26) berechnen Standard-IA und Glacier Instant Retrieval je Objekt mindestens 128 KB, und Glacier Flexible Retrieval und Deep Archive fügen je Objekt 40 KB Metadaten hinzu (32 KB zum Preis der jeweiligen Klasse, 8 KB zum Preis von Standard). Bei kleinen Dateien ist dieser Anteil größer als die Nutzdaten |
| `ExcludePatterns` (glob), `ExcludePrefixes` | `ExcludePatterns` hat den Standardwert aus der Tabelle unter „Parameter auswählen“, `ExcludePrefixes` ist leer | Die Werte des Stacks gelten immer, und die Eingaben `excludePatterns` und `excludePrefixes` können nur ergänzen. Tragen Sie hier die Präfixe ein, die einer Sicherung (Legal Hold) unterliegen |

Datendateien von Tabellen im Iceberg-, Delta- oder Hive-Format, Dateien von laufenden Datenbanken und VM-Disk-Images (`*.vmdk`, `*.vhd`, `*.qcow2` und ähnliche) schließen Sie unbedingt aus. Dieses Pattern verschiebt Dateien einzeln und kennt weder Tabellen-Metadaten noch Prozesse, die eine Datei geöffnet haben. Räumen Sie Tabellen mit den Mitteln der Tabelle selbst auf (Partitionen abtrennen, Snapshots ablaufen lassen) und nehmen Sie danach nur die abgetrennten Pfade ins Ziel. Ob etwas einer Sicherung unterliegt, beurteilt die Rechtsabteilung der Anwender; dieses Pattern ersetzt das nicht.

Der Standardwert von `ExcludePatterns` ist ein Ausgangspunkt, der Dateitypen aufführt, bei denen sich Unfälle leicht ereignen; er ist keine vollständige Liste. VM-Disk-Images (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) werden von der VM offen gehalten und weiter beschrieben, daher entsteht beim einzelnen Verschieben eine defekte Kopie. Datenbankdateien für Daten und Protokolle (`*.mdf`, `*.ndf`, `*.ldf` von SQL Server, `*.ibd` von MySQL InnoDB, `*.dbf` von Oracle) werden von der Datenbank geöffnet und beschrieben. Verzeichnisse mit tabellarischen Metadaten (`_delta_log/` von Delta, `.hoodie/` von Hudi, `metadata/` von Iceberg) enthalten die Liste der Datendateien; verschieben Sie nur die Datendateien, wird die Tabelle defekt. Der Abgleich unterscheidet Groß- und Kleinschreibung (`*.VMDK` passt nicht). Auch Verzeichnisse namens `metadata/`, die nicht von Iceberg stammen, werden ausgeschlossen. Datendateien von Tabellen wie `*.parquet` stehen nicht im Standard. Ergänzen Sie Ausschlussmuster für Ihre Umgebung. Leer lassen dürfen Sie den Wert nur, wenn das Volume keine einzige Datei dieser Art enthält.

### Rückholung

Die Eingabe besteht aus `runId` und genau einem von `keys` oder `prefix`. Sie können `tier` (Standard `Bulk`) und `days` (Standard 7) angeben.
1. Im Ledger die Dateien mit `DELETED` auswählen. Auch Dateien mit `DELETING` und `CHANGED` werden gewählt, wenn eine Kopie im Archiv-Bucket vorhanden ist (damit sich Einträge zurückholen lassen, die eine unterbrochene Löschung hinterließ)
2. Gibt es auf dem Access Point bereits denselben Schlüssel, bleibt er als `EXISTS` bestehen und wird nicht überschrieben. Der Ledger-Eintrag bleibt `DELETED` und erhält `restoreRunId`, `restoreOutcome=EXISTS` und `restoreNote` (Hinweis, dass auf dem Access Point bereits eine Datei vorhanden war und nichts geschrieben wurde). Diese Änderung, die den Vermerk ins Ledger schreibt, ist nur mit Unit-Tests geprüft, nicht am realen System (bei der Prüfung am realen System am 2026-12-08 stand das Ergebnis `EXISTS` nur in der Ausgabe der Ausführung, und das Ledger blieb `DELETED`). Auch aus dem `status` im Ledger folgt nicht, dass die vorhandene Datei auf dem Volume mit der ursprünglichen übereinstimmt. Vergleichen Sie bei Bedarf das SHA-256 dieser Datei mit der Kopie im Archiv-Bucket. Diese Prüfung läuft zweimal. Das erste Mal vor der Wiederherstellungsanfrage, das zweite Mal unmittelbar nach dem Ende der Wartezeit der S3-Glacier-Wiederherstellung, direkt vor dem Kopieren. Bei Dateien über 5 GiB wird noch einmal unmittelbar vor dem Schreibbeginn der Fargate-Aufgabe geprüft; ist der Schlüssel da, wird nicht geschrieben und der Eintrag als Fehler festgehalten (er erscheint in `failed` des Ergebnisses). Das Zeitfenster zwischen Prüfung und Schreiben steht unter „Einschränkungen und ungeprüfte Punkte“
3. Für Objekte in S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive `RestoreObject` anfordern (bei S3 Glacier Instant Retrieval nicht nötig)
4. Das Warten auf den Abschluss geschieht per Polling (alle `RestorePollMinutes` wird der `Restore`-Header von `HeadObject` gelesen, und bei `RestoreMaxWaitHours` wird abgebrochen). `Object Restore Completed` von EventBridge wird nicht verwendet. Die EventBridge-Benachrichtigung des Buckets ist aktiviert, sodass sich später umstellen lässt
5. Vom Bucket mit `CopyObject` auf den Access Point kopieren (über 5 GiB mit Fargate). Das Ledger steht auf `RESTORED`
6. Die zurückgeholte Datei vom Access Point erneut lesen, den Hash berechnen und mit SHA-256, CRC64NVME und Größe im Ledger vergleichen (über 5 GiB mit Fargate). Bei Übereinstimmung `RESTORE_VERIFIED`, sonst `RESTORE_MISMATCH`
7. Das Skript zum erneuten Setzen der Attribute `manifests/<runId>-reapply.sh` und das Ergebnis dieser Rückholung `manifests/<runId>-restore-<restoreRunId>-result.json` schreiben. Ziel des Skripts sind nur Dateien mit `RESTORE_VERIFIED`. Die Ergebnisdatei hat denselben Inhalt wie `reapply` in der Ausgabe der Ausführung (`outcome`, `files`, `restoreMismatch`, `restoredNotVerified`, `restoredInBucketOnly`, `failed`), ergänzt um `runId`, `restoreRunId`, `resultKey` u. a. Diese Änderung, die die Ergebnisdatei schreibt, ist nur mit Unit-Tests geprüft, nicht am realen System. Bei den 2 Rückholungen am realen System am 2026-12-08 wurde sie nicht geschrieben, und das Ergebnis stand nur in der Ausgabe der Ausführung (`reapply.outcome`, `reapply.failed`)

Dateien über 50 GiB (der Upload-Grenze des Access Points) fordern die S3-Glacier-Wiederherstellung an und werden nach deren Ende nicht auf den Access Point kopiert. Das Ledger steht auf `RESTORED_IN_BUCKET`, und der Grund bleibt in `restoreNote` im Ledger. Die zurückgeholte Datei liegt unter `archiveKey` im Archiv-Bucket, laden Sie sie also mit `aws s3 cp s3://<Archiv-Bucket>/<archiveKey> <Ziel>` herunter (die temporäre Kopie verschwindet nach den mit `days` angegebenen Tagen).

Das `outcome` des Rückholungsergebnisses (das Ergebnis, das die Rückholungsausführung schreibt, z. B. `manifests/<runId>-restore-<restoreRunId>-result.json`) ist `COMPLETED_WITH_ERRORS`, wenn einer der folgenden 4 Fälle vorliegt, und sonst `COMPLETED`.

- Einträge mit `RESTORE_MISMATCH`
- Einträge, die auf `RESTORED` stehen geblieben und nicht abgeglichen sind
- Fehlgeschlagene Einträge oder Einträge, deren Wartezeit auf die Wiederherstellung `RestoreMaxWaitHours` überschritt (`failed` im Ergebnis)
- Einträge, die nur in den Archiv-Bucket zurückgeholt wurden (`restoredInBucketOnly` im Ergebnis; enthält Bucket, `archiveKey` und `s3Uri`)

Ist die Kopie im Archiv-Bucket verschwunden, wird das Ergebnis des Eintrags `FAILED`, und das Ledger erhält `restoreOutcome=FAILED` und `restoreError` (`status` bleibt `DELETED`, und auf das Volume wird nichts geschrieben). `restoreError` ist der AWS-SDK-Fehler (`S3.NoSuchKeyException`) unverändert als JSON-Zeichenfolge, keine lesbare Erklärung. Der Eintrag erscheint in `failed` des Ergebnisses, und `outcome` ist `COMPLETED_WITH_ERRORS` (2026-12-08, 1 Mal. Bei einem Bucket mit `EnableArchiveVersioning=false` wurde die Kopie mit `DeleteObject` entfernt und danach mit `Expedited` zurückgeholt).

Die Rückholung einer Datei über 50 GiB wurde einmal in AWS geprüft (2026-12-06, ap-northeast-1, Datei mit 51 GiB, `Standard`). Die Rückholung eines bereits wiederhergestellten Objekts endete innerhalb von 1 Minute mit `RESTORED_IN_BUCKET`, das Ergebnis war `COMPLETED_WITH_ERRORS` mit der S3-URI in `restoredInBucketOnly`. Das Kopieren von dieser URI per `aws s3 cp` auf das NFS-Volume dauerte 420 Sekunden, und das SHA-256 stimmte mit der Originaldatei überein.

Die zurückgeholte Datei hatte Eigentümer 0:1, Modus 644 und als Änderungszeit den Zeitpunkt der Rückholung (Prüfung der Umgebung im „Messprotokoll“). Die ursprünglichen Werte kommen bei `CopyObject` nicht zurück.

`RESTORE_MISMATCH` ist ein Eintrag, bei dem die auf den Access Point zurückgeholte Datei nicht mit den Werten im Ledger übereinstimmte. Standardmäßig wählt die Rückholung ihn nicht aus. Würde man ihn unverändert auswählen, bliebe er als `EXISTS` bestehen, weil auf dem Access Point bereits eine Datei mit demselben Schlüssel liegt. Zum Wiederholen setzen Sie in der Eingabe der Rückholung `"retryMismatched": true` (JSON-Boolean). Mit dieser Angabe sind nur Einträge im Ledger dieses `runId` betroffen, die gerade `RESTORE_MISMATCH` sind, und die abweichende Datei auf dem Access Point wird mit der Kopie im Archiv-Bucket überschrieben. Einträge mit anderem Status überschreiben auch mit dieser Angabe keine bestehende Datei. Nach dem Überschreiben wird wie bisher erneut gelesen, und der Eintrag wird `RESTORE_VERIFIED` oder `RESTORE_MISMATCH`.

Wartezeiten der Rückholung je Stufe (S3 Glacier Flexible Retrieval, 2 Dateien zu je 256 KiB, `MapConcurrency=1`): Bei `Standard` kam die erste Datei 3 Stunden 10 Minuten nach der Anfrage zurück, die zweite nach 6 Stunden 17 Minuten. Bei `Bulk` kam die erste Datei 5 Stunden 28 Minuten nach der Anfrage zurück, die zweite nach 10 Stunden 54 Minuten. Der Zustandsautomat der Rückholung fordert in der Map mit `MaxConcurrency` = `MapConcurrency` je Datei die Wiederherstellung an und wartet auf den Abschluss. Beim Standard 1 wird die Wiederherstellungsanfrage der zweiten Datei erst gesendet, nachdem die erste zurück ist, sodass eine Ausführung mit N Dateien etwa das N-Fache der Wiederherstellungsdauer braucht. Erhöhen Sie `MapConcurrency`, wenn Sie über eine Stufe mit langer Wartezeit zurückholen. Dieser Wert bestimmt auch die Kopier-Parallelität bei der Archivierung ([Parallelität festlegen](#parallelität-festlegen)). Die Einschränkung des Abfrageintervalls steht unter [Abfrageintervall der Wiederherstellung](#abfrageintervall-der-wiederherstellung). Die `Standard`-Rückholung (`GLACIER`) einer einzelnen Datei mit 51 GiB (54.760.833.024 B) war etwa 3 Stunden 5 Minuten nach der Anfrage abgeschlossen (1 Messung). Bei S3 Glacier Deep Archive `Standard` kam bei der Rückholung von 2 Dateien zu je 256 KiB mit `MapConcurrency=4` (1 Messung) die erste etwa 8 Stunden 21 Minuten nach der Anfrage und die zweite 5 Minuten danach (Abfrageintervall `RestorePollMinutes=5`) zurück, und beide waren `RESTORE_VERIFIED`. Da `MapConcurrency` 4 beträgt, wurden die beiden Wiederherstellungsanfragen gleich zu Beginn gemeinsam gesendet, und die Dateien warteten nicht aufeinander.

### Ingest

![Architekturdiagramm. AWS Step Functions fordert eine Freigabe an, stellt Objekte des Quell-S3-Buckets bei S3 Glacier zuerst wieder her, kopiert sie über S3 Access Points auf das Volume und liest sie zurück. Bereits vorhandene Schlüssel werden nicht überschrieben.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[Version mit dunklem Hintergrund](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

Das ist die Richtung, in der Objekte aus einem Bucket über den Access Point auf das FSx-for-ONTAP-Volume kopiert werden. Sie ist die Umkehrung der Archivierung, und weder Objekte im Quell-Bucket noch Dateien auf dem Access Point werden gelöscht. Anders als bei der Archivierung gibt es keine Ausschlussmuster. Geben Sie in `prefix` ein Verzeichnis tabellarischer Daten (Iceberg, Delta, Hudi) an, werden Datendateien und Metadatendateien einzeln kopiert (höchstens 1.000 pro Lauf), sodass nur ein Teil der Tabelle kopiert sein kann. Nehmen Sie Tabellenverzeichnisse nicht in den Ingest auf. Die zu kopierenden Objekte wählt der Lauf nicht aus dem Ledger, sondern aus der Auflistung des Quell-Buckets (`prefix`) oder den angegebenen Schlüsseln (`keys`). Er ist ein eigener Zustandsautomat, getrennt von Archivierung und Rückholung (Stack-Ausgabe `IngestStateMachineArn`), und wird nur angelegt, wenn Sie bei der Bereitstellung den Namen des Quell-Buckets in den Parameter `IngestSourceBucketName` eintragen. Die Eingabe `sourceBucket` muss mit diesem einen Bucket übereinstimmen, und auch IAM erlaubt nur das Lesen dieses Buckets. Geben Sie den Archiv-Bucket als Quelle an, lehnt der Zustandsautomat ab.

| Eingabe | Pflicht | Standard | Inhalt |
|---|---|---|---|
| `runId` | Pflicht | | Der Gruppierungsschlüssel im Ledger. Ein bereits verwendeter `runId` ist ein Eingabefehler |
| `sourceBucket` | Pflicht | | Derselbe Bucket wie `IngestSourceBucketName` |
| `prefix` oder `keys` | Genau eines von beiden | | Das Präfix für die Auflistung des Quell-Buckets oder ein Array von Schlüsseln. Schlüssel, die auf `/` enden (Ordnermarker), werden ausgenommen |
| `targetPrefix` | Optional | Leer | Das Ziel auf dem Access Point. Der Schlüssel lautet `<targetPrefix><Originalschlüssel>` (`prefix` wird nicht abgeschnitten). Bei einem Volume im NTFS-Stil setzen Sie zuerst auf diesem Zielverzeichnis eine ACL, die den Benutzer des Access Points enthält ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)) |
| `tier`, `days` | Optional | `Bulk`, 7 | Die Wiederherstellung bei S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive. Wie bei der Rückholung |
| `requireApproval` | Optional | `true` | JSON-Boolean. Die Zeichenfolge `"false"` ist ein Eingabefehler |
| `requestedBy` | Pflicht bei Freigabe und `RequireSeparateApprover=true` | | Der ARN der startenden Identität (Angabe) |
| `maxFiles` | Optional | 100 | Die Obergrenze für einen Lauf. Höchstens 1.000. Ein anderer Wert als `maxFiles` der Archivierung (Standard 1.000, höchstens 100.000) |

Der Standard von `requireApproval` ist `true`. Wird er weggelassen, schreibt der Lauf die Liste nach `manifests/<runId>.json`, wartet auf die Freigabe eines Menschen und kopiert vor der Freigabe nichts. Um die Freigabe auszulassen, übergeben Sie `"requireApproval": false` als JSON-Boolean.

1. Den Quell-Bucket auflisten (bei `keys` mit `HeadObject`) und je Datei Größe, ETag, Speicherklasse, die Gesamtprüfsumme sowie die Metadaten `file-owner`, `file-group`, `file-permissions` und `file-mtime` als `INGEST_LISTED` ins Ledger schreiben. Die Einträge erhalten `direction: INGEST`
2. Bei `requireApproval: true` wird die Freigabe über dieselbe Funktion `approval`, dasselbe Task-Token und dieselbe SNS-Benachrichtigung wie bei der Archivierung angefordert. Die Gültigkeitsdauer der Freigabe ist `ApprovalValidityHours`, die Signatur `ApprovalSigning`, beide mit denselben Stack-Parametern wie bei der Archivierung (es gibt keine Werte nur für den Ingest). Bei `ApprovalSigning=true` durchläuft jede Datei des Ingest vor dem Kopieren dieselbe Prüfung wie die Funktion `delete` (der Signatureintrag deckt den Ledger-Eintrag ab). Eine nicht passende Datei wird nicht kopiert, und das Ergebnis des Eintrags ist `outcome: NOT_APPROVED` mit `reason: APPROVAL_SIGNATURE_INVALID` (`status` ist `approval signature invalid`). Dieser Grund bleibt in der Ausgabe des Eintrags in Step Functions und in `notCopied` der Ergebnisdatei. Der Ledger-Eintrag bleibt `INGEST_APPROVED`, und ein Grund-Attribut wird nicht angefügt (nur eine abgelaufene Freigabe schreibt `notCopiedReason` ins Ledger). Das wurde am 2026-12-08 1 Mal geprüft, indem nach der Freigabe `size` im Ledger umgeschrieben wurde. Eine Freigabe durch dieselbe Identität wie den Starter ergibt `APPROVAL_REFUSED`. Freigegebene Einträge werden `INGEST_APPROVED`. Bei Ablehnung der Freigabe und bei Zeitüberschreitung endet der Lauf mit `REJECTED_OR_TIMED_OUT`, und es wird nichts kopiert. Mit `false` geht es ohne Warten direkt zu Schritt 3
3. Je Datei prüfen Sie bei einer Freigabe, dass der Eintrag vom aktuellen Lauf auf `INGEST_APPROVED` gesetzt wurde und die Freigabe innerhalb der Gültigkeitsdauer liegt. Gibt es auf dem Access Point bereits denselben Schlüssel, wird `EXISTS` festgehalten und nicht überschrieben. Bei Dateien mit Wartezeit der S3-Glacier-Wiederherstellung werden diese beiden Punkte nach der Wartezeit erneut geprüft, bevor kopiert wird. Überschreitet die Wartezeit der Wiederherstellung `ApprovalValidityHours`, läuft die Freigabe ab, und die Datei wird nicht kopiert (`NOT_APPROVED`). Bei Dateien über 5 GiB prüft die Fargate-Aufgabe unmittelbar vor dem Schreibbeginn noch einmal, ob der Schlüssel existiert; falls ja, schreibt sie nicht und setzt den Eintrag auf `FAILED`
4. Für Objekte in S3 Glacier Flexible Retrieval und S3 Glacier Deep Archive `RestoreObject` anfordern und alle `RestorePollMinutes` den Abschluss prüfen (wie bei der Rückholung)
5. Objekte über 50 GiB werden nicht auf den Access Point kopiert, sondern als `RESTORED_IN_BUCKET` festgehalten (`restoreNote` und `s3Uri` bleiben). Der Anwender kopiert sie aus dem Bucket mit `aws s3 cp s3://<Quell-Bucket>/<Schlüssel> <NFS-Mountpunkt>`
6. Hat das Quellobjekt eine Gesamtprüfsumme (CRC64NVME oder SHA-256 mit einem Teil), dient dieser Wert als Erwartungswert. Hat es keine (SHA-256 mit mehreren Teilen ist eine Zusammensetzung aus Teilwerten und lässt sich nicht mit dem Gesamtwert vergleichen), liest die Funktion `ingest` vor dem Kopieren die Quelle und berechnet SHA-256 und CRC64NVME
7. Mit `CopyObject` auf den Access Point kopieren. Das ETag aus der Auflistung wird als `CopySourceIfMatch` mitgegeben, sodass es fehlschlägt, wenn sich die Quelle nach der Auflistung ändert. Was 5 GiB übersteigt, kopiert Fargate mehrteilig. Das Ledger steht auf `INGESTED`
8. Vom Access Point erneut lesen, SHA-256 und CRC64NVME berechnen und mit dem Erwartungswert und der Größe vergleichen. Bei Übereinstimmung `INGEST_VERIFIED`, sonst `INGEST_MISMATCH`. Was 5 GiB übersteigt, liest Fargate erneut

Am Ende des Laufs schreibt er `manifests/<runId>-result.json`, gibt EMF-Metriken aus (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestFailed`, `IngestNotCopied`, `IngestBytesCopied`), sendet eine Benachrichtigung und löscht übrig gebliebene Task-Token. `outcome` ist `COMPLETED`, wenn alle Einträge `INGEST_VERIFIED` oder `EXISTS` sind, und `COMPLETED_WITH_ERRORS`, wenn etwas anderes übrig bleibt. Dateien mit `INGEST_MISMATCH` bleiben auf dem Access Point. Diese Richtung löscht nichts, also entscheiden Sie anhand des Ergebnisses, ob Sie sie entfernen.

Einträge des Ingest vermischen sich nicht mit denen der Archivierung. Die Einträge tragen `direction: INGEST`, die Statusnamen (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`) überschneiden sich nicht, und sie werden nie `APPROVED`, sodass die Funktion `delete` sie nie auswählt. Vorsorglich lehnt die Funktion `delete` Einträge mit `direction` gleich `INGEST` mit `NOT_APPROVED` ab, und die Auswahl der Rückholung schließt sie aus.

Nutzen Sie beim Ingest S3 Glacier mit `Standard` oder langsamer, legen Sie das Verhältnis zwischen der Wartezeit der Wiederherstellung und der Gültigkeitsdauer der Freigabe fest. Bei S3 Glacier Flexible Retrieval `Standard` wurden 5 Objekte zu je 256 KiB mit `MapConcurrency=5` und `RestorePollMinutes=30` aufgenommen. Die 5 Wiederherstellungsanfragen gingen innerhalb von 2 Sekunden hinaus, und von der Anfrage bis zum Ende der Wiederherstellung vergingen 3 Stunden 1 Minute bis 3 Stunden 11 Minuten (2026-12-09, ap-northeast-1, je 1 Mal in 2 Stacks. AWS nennt 3 bis 5 Stunden). Dass der Lauf das Ende bemerkt, hängt an der Prüfung alle 30 Minuten, also höchstens 28 Minuten 34 Sekunden nach dem Ende der Wiederherstellung. Von der Freigabe bis zum Ende des Laufs vergingen 3 Stunden 30 Minuten 26 Sekunden. Dieselben 5 Dateien wurden mit `ApprovalValidityHours=1` bei 5/5 mit `APPROVAL_EXPIRED` nicht kopiert (`COMPLETED_WITH_ERRORS`), und mit 24 waren es 5/5 `INGEST_VERIFIED` (`COMPLETED`). Bei 1 lag die erneute Prüfung 3 Stunden 30 Minuten nach der Freigabe, also außerhalb der Gültigkeitsdauer, obwohl die Wiederherstellung beendet war. Die Gebühr der Wiederherstellung ist auch bei Ablauf bereits bezahlt. Wählen Sie `ApprovalValidityHours` länger als die Dauer der Wiederherstellung plus die Verzögerung von `RestorePollMinutes` (das Maximum, bis das Ende bemerkt wird). Bei `MapConcurrency=1` geht die Wiederherstellungsanfrage der nächsten Datei erst hinaus, nachdem der Lauf der vorigen beendet ist, sodass sich die Wartezeit mit der Zahl der Dateien aufsummiert. Ein serieller Lauf mit 5 Dateien dauerte bei S3 Glacier Flexible Retrieval `Standard`, `MapConcurrency=1` und `ApprovalValidityHours=24` insgesamt 17 Stunden 31 Minuten 14 Sekunden (2026-12-10, 1 Lauf). Die untergeordneten Ausführungen liefen nacheinander und dauerten je etwa 3 Stunden 30 Minuten, was 5 × 3,5 Stunden = 17 Stunden 30 Minuten entspricht. Bei S3 Glacier Deep Archive, `MapConcurrency=5` und `ApprovalValidityHours=72` dauerte `Standard` 8 Stunden 30 Minuten 35 Sekunden und `Bulk` 36 Stunden 31 Minuten 36 Sekunden, jeweils mit 5/5 `INGEST_VERIFIED` (je 1 Lauf; die Wiederherstellung war bei `Standard` 8 Stunden 10 Minuten bis 8 Stunden 25 Minuten nach der Anfrage abgeschlossen und bei `Bulk` 36 Stunden 1 Minute bis 36 Stunden 31 Minuten danach, also innerhalb der AWS-Angaben von 12 und 48 Stunden). Die Schätzformel lautet (Dateianzahl ÷ `MapConcurrency`, aufgerundet) × (Dauer der Wiederherstellung + `RestorePollMinutes`). Die Werte stammen aus 1 Beobachtung je Einstellung in 1 Umgebung und sind keine allgemeine Regel. Das Kopieren nach einer `Expedited`-Wiederherstellung gelang (2026-12-08, 1 Mal).

Hat das Quellobjekt POSIX-Metadaten (`file-owner`, `file-group`, `file-permissions`, `file-mtime`; das Format steht in den Leitfäden zu [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) und [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html)), schreibt der Lauf für Dateien mit `INGEST_VERIFIED` ein `manifests/<runId>-reapply.sh` in derselben Form wie bei der Rückholung. Die Anwendung ist dieselbe wie unter „Attribute neu setzen“. Vom Modus werden nur die unteren 9 Bits verwendet, setuid und Ähnliches werden nicht übernommen. Ohne Metadaten ist der Eigentümer der Dateisystembenutzer des Access Points (in dieser Umgebung 0:1, Modus 644, Änderungszeit ist der Zeitpunkt des Kopierens).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### Ingest-Verfahren auswählen

| Situation | Passendes Mittel | Bedingungen auf Seiten des Mittels |
|---|---|---|
| Einmalig, bis zu 1.000 Dateien, Freigabe und Abgleich sollen festgehalten werden | Der Ingest dieses Patterns | Nur ein Quell-Bucket je Stack. Ist der Schlüssel schon vorhanden, bleibt es bei `EXISTS`, und es wird nicht überschrieben. Wird das Quellobjekt später aktualisiert, wird das bei späteren Läufen nicht übernommen (für eine laufende Synchronisation ist es nicht geeignet). Die Dauer eines Laufs mit 1.000 Dateien betrug bei 1.000 Objekten zu je 1 KiB (S3 Standard, `ApprovalSigning=true`, einschließlich 13 Sekunden Wartezeit auf die Freigabe) bei `MapConcurrency=1` 37 Minuten 46 Sekunden und bei 4 10 Minuten 7 Sekunden (2026-12-08, je 1 Mal. Auf ein Volume im NTFS-Stil (CIFS-Server in einer Arbeitsgruppe, WINDOWS-Access-Point, ausdrücklicher ACE am Elternverzeichnis) wurden dieselben 1.000 Objekte zu je 1 KiB mit `MapConcurrency=4` in 10 Minuten 2 Sekunden aufgenommen (2026-12-09, 1 Mal). Das ist ein anderes Dateisystem als bei der Messung im UNIX-Stil, daher wird der Unterschied nicht als Geschwindigkeitsunterschied gelesen. Andere Objektgrößen und Läufe mit Wiederherstellung wurden nicht gemessen. Auf der Archivierungsseite waren es bei 1.000 Dateien zu je 256 KiB und `MapConcurrency=1` 69 Minuten 10 Sekunden) |
| Auf die aufgenommenen Dateien sollen NTFS-ACLs und das ONTAP-Audit angewendet werden (Volume im NTFS-Stil) | Der Ingest dieses Patterns. Setzen Sie zuerst eine ACL auf das Ziel-Elternverzeichnis | Berechtigungen und Metadaten der Quellobjekte werden nicht übernommen. Verfahren und Messergebnisse stehen unter [Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden) |
| Der Eigentümer der aufgenommenen Dateien soll ein LDAP-UNIX-Benutzer sein, und es soll mit einem NFSv4-Audit-ACE auditiert werden (Volume im UNIX-Stil). Der Aufrufer soll eine OIDC-Identität sein | Der Ingest dieses Patterns. Der Dateisystembenutzer des Access Points ist ein LDAP-Name, den Aufrufer schränken Sie mit der IAM-Rolle ein | LDAP und ns-switch müssen eingerichtet sein. Die Identität des Aufrufers erscheint weder als Eigentümer der Datei noch im ONTAP-Audit. Verfahren und Messergebnisse stehen in den Abschnitten zu LDAP, OIDC und NFSv4 unter [Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden) |
| Ich will aus S3 Glacier aufnehmen und auf die Wiederherstellung warten (S3 Glacier Deep Archive, S3 Glacier Flexible Retrieval) | Der Ingest dieses Patterns. Wählen Sie die Gültigkeitsdauer der Freigabe länger als Ihre Schätzung der Wartezeit der Wiederherstellung | Die Wartezeit der Wiederherstellung zählt zur Gültigkeitsdauer der Freigabe. Bei `MapConcurrency=1` summieren sich die Wartezeiten je Datei. Messwerte und Schätzformel stehen unter [Ingest](#ingest) und [Ergebnisse der zusätzlichen Prüfungen](#ergebnisse-der-zusätzlichen-prüfungen) |
| Der Quell-Bucket ist mit SSE-KMS verschlüsselt | Der Ingest dieses Patterns. Fügen Sie nach der Bereitstellung `kms:Decrypt` für diesen Schlüssel sowohl `IngestFunctionRole` als auch `IngestStateMachineRole` hinzu | Die Vorlage fügt `kms:Decrypt` nicht hinzu. Ohne es scheitert jede Datei in der Stufe `HashSource`, und fügen Sie es nur `IngestFunctionRole` hinzu, verschiebt sich der Fehler lediglich auf die Stufe `IngestCopy` (2026-12-10, je 3 Dateien; [Ergebnisse der zusätzlichen Prüfungen](#ergebnisse-der-zusätzlichen-prüfungen)) |
| Laufende Synchronisation, Migration von mehr als 1.000 Dateien oder vollständige Übernahme der Metadaten (einschließlich ACLs) | AWS-Dienste für Migration und Replikation oder Funktionen von ONTAP | Prüfen Sie in der jeweiligen Dokumentation die Unterstützung von S3 Access Points für FSx for ONTAP und die übernehmbaren Metadaten, bevor Sie wählen |
| Von Hand genügt, wenige Dateien | Direkt mit `aws s3 cp` o. Ä. kopieren | Abgleich und Freigabeprotokoll halten Sie selbst fest |

### Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden

Objekte aus einem Bucket werden per Ingest zu Dateien auf dem Volume und unterliegen dann NTFS-ACLs (bei einem Volume im UNIX-Stil Modus und NFSv4-ACL) und dem ONTAP-Audit. Dieser Abschnitt beschreibt, wie sich Berechtigungen und Audit für einen Ingest einrichten lassen, welche Ergebnisse zu erwarten sind, wie Fehler zu lesen sind und welche Hinweise für den Entwurf gelten. Er behandelt zwei Fälle. Volumes mit dem Sicherheitsstil NTFS und Access Points mit einem WINDOWS-Dateisystembenutzer stehen in den Abschnitten ab „Schritte zum Setzen von ACLs und Auditierung“. Volumes mit dem Sicherheitsstil UNIX und Access Points mit einem UNIX-Dateisystembenutzer stehen in den Abschnitten zu LDAP, OIDC und NFSv4-Audit-ACE. Dieser Abschnitt ist ein technischer Entwurfshinweis und beurteilt nicht die Übereinstimmung mit Gesetzen oder Vorschriften.

#### Anforderungen, die der Ingest erfüllen kann, und passende Mittel

Prüfdatum ist der 2026-12-09. Die rechte Spalte nennt Bedingungen, unter denen eine andere Möglichkeit für dieselbe Anforderung passt. Sie ordnet die Möglichkeiten nicht nach Rang.

| Anforderung | Was der Ingest dieses Patterns abdeckt | Bedingungen, unter denen eine andere Möglichkeit passt |
|---|---|---|
| Wer die aufgenommenen Dateien sehen darf, nach Abteilung begrenzen | Die aufgenommenen Dateien erben die NTFS-ACL, die Sie vorher auf dem Zielverzeichnis setzen. | Sie wollen allein mit der S3-API je Objekt eine andere Berechtigung setzen. Die Kompatibilitätstabelle der S3 Access Points für FSx for ONTAP führt `PutObjectAcl` als „Not supported“ ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). Dafür eignen sich S3-Bucket-Richtlinien oder Tags. |
| SMB-Benutzern (Windows) die Daten des Buckets nach AD-Gruppe geben | Auf einer SVM mit AD-Beitritt tragen Sie die AD-Gruppe in die ACL des übergeordneten Verzeichnisses ein. | Sie brauchen eine Migration von mehr als 1.000 Dateien oder eine laufende Synchronisation. Beim Kopieren von S3 an einen SMB-Speicherort setzt AWS DataSync den Eigentümer auf den angegebenen Benutzer und erbt die Berechtigungen vom Ziel-Elternverzeichnis ([Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)). |
| Im dateiseitigen Audit-Protokoll festhalten, wer wann welche Datei geöffnet hat | Unter einem übergeordneten Verzeichnis mit SACL erscheinen das Anlegen und das Lesen aufgenommener Dateien im ONTAP-Audit. | Sie wollen nach dem aufrufenden IAM-Principal oder der IP-Adresse filtern. Das ONTAP-Audit zeigt beides nicht, dafür eignen sich CloudTrail-Datenereignisse. |
| Die aufgenommenen Daten mit Snapshots, SnapMirror, Backups oder Autonomous Ransomware Protection (ARP) schützen | Das sind Funktionen des Volumes, und der Ingest ändert ihre Einstellungen nicht. Die Messungen in diesem Abschnitt haben sie nicht eingerichtet. | Der Schutz auf Seiten des Buckets (Versionierung, Replikation, Lifecycle) genügt. Das sind Funktionen des Buckets. |
| Die früheren Daten eines Buckets einmalig in das Volume aufnehmen | Sie nehmen aus einem Bucket auf, mit Auflistung, Freigabe und Abgleichprotokoll. | Sie brauchen eine laufende Synchronisation, eine Migration von mehr als 1.000 Dateien oder die vollständige Übernahme der Metadaten. Siehe die Zeile „Laufende Synchronisation“ der Tabelle unter „Ingest-Verfahren auswählen“. |
| Den Bucket als maßgebliche Quelle lesen, als NFS- oder SMB-Dateien | Das trifft nicht zu. Der Ingest erstellt eine Kopie, die Daten liegen also an 2 Orten, im Bucket und auf dem Volume. | Amazon S3 Files speichert POSIX-Eigentümer und -Berechtigungen in den benutzerdefinierten Metadaten der Objekte ([POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)). Das S3 File Gateway von AWS Storage Gateway speichert SMB-ACLs mit bis zu 10 Einträgen und verarbeitet keine SACLs ([Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)). |

#### Voraussetzungen für diesen Abschnitt

- Die NTFS-Schritte setzen voraus, dass das Volume den Sicherheitsstil NTFS hat und der Dateisystembenutzer des Access Points WINDOWS ist. Bei einem Volume im UNIX-Stil bestimmen Modus-Bits oder eine NFSv4-ACL die Berechtigungen eines UNIX-Benutzers ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)). Verfahren und Messungen für den UNIX-Stil stehen in den Abschnitten zu LDAP, OIDC und NFSv4-Audit-ACE
- Der CIFS-Server der SVM ist entweder ein Arbeitsgruppen-Server oder in AD eingebunden. Die folgende Tabelle nennt die Unterschiede.
- Sie haben einen Windows-Client, um ACLs über SMB zu setzen und Erlauben und Ablehnen zu prüfen. In den Messungen wurde eine Windows-Server-2022-Instanz (t3.large) über eine SSM-Sitzung bedient.
- Sie haben einen Ort, der den Verwaltungsendpunkt von ONTAP über HTTPS erreicht (innerhalb der VPC des Dateisystems), und die Zugangsdaten des Dateisystemadministrators. Damit konfigurieren Sie das Audit und lesen ACLs zurück. Diese Arbeit ist vom `OntapSecretArn` des Stacks getrennt, und sie ist kein Grund, Administrator-Zugangsdaten in das Secret des Stacks zu legen.

| Punkt | CIFS-Server einer Arbeitsgruppe (lokale Benutzer) | SVM mit AD-Beitritt (Domänenbenutzer) |
|---|---|---|
| Schreibweise des WINDOWS-Benutzers des Access Points | `<Name des CIFS-Servers>\<Benutzername>` | `<Domäne>\<Benutzername>` |
| Angezeigter Eigentümer einer aufgenommenen Datei | `<Name des CIFS-Servers>\<Benutzername>`; die Gruppe ist `<Name des CIFS-Servers>\None`. | `<Domäne>\<Benutzername>`; die Gruppe ist `Domain Users`. |
| Benutzer oder Gruppe in eine ACL aufnehmen | `icacls /grant` und `Set-Acl` auf dem Windows-Client scheiterten in allen 5 Varianten mit einem Übersetzungsfehler. Die direkte Übergabe einer SID an .NET `SetAccessControl` gelang. | `icacls` gelang mit dem Namen einer Domänengruppe. |
| Berechtigungen je Abteilung | Gemessen wurde nur der Fall, dass jeder lokale Benutzer einzeln in der ACL steht. Lokale Gruppen wurden nicht gemessen. | AD-Gruppen (GrpA und GrpB in den Messungen) wurden in die ACL eingetragen. |
| `SubjectUserName` im ONTAP-Audit (S3-Pfad) | `Not Present` (nur SID) | `Not Present` (nur SID) |
| `SubjectUserName` im ONTAP-Audit (SMB-Pfad) | Aufgelöst | Aufgelöst |
| Erreichbarkeit des Domänencontrollers | Nicht nötig | Nötig. Ist der Domänencontroller nicht erreichbar, scheitern Operationen mit `InvalidBucketState` (Nr. 8 unter [Voraussetzungen für Bereitstellung und Betrieb](#voraussetzungen-für-bereitstellung-und-betrieb)). |

#### Schritte zum Setzen von ACLs und Auditierung

Dies sind die Befehle, die in den Messungen verwendet wurden. Ersetzen Sie jedes `<...>` durch einen Wert Ihrer Umgebung, und ersetzen Sie die Beispieldomäne `EXAMPLE` und den SVM-Namen durch Ihre eigenen.

1. Legen Sie einen Access Point an, dessen Benutzer ein WINDOWS-Benutzer ist (überspringen Sie das, wenn Sie schon einen für den Ingest haben). Der Dateisystembenutzer lässt sich nach dem Anlegen nicht ändern. Auf demselben Volume ließ sich ein zweiter Access Point anlegen.

   ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<Benutzername>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Name des Access Points> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Name des Access Points> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   Ist `Lifecycle` gleich `AVAILABLE`, verwenden Sie den Alias als `AccessPointAlias`.

2. Legen Sie das Ziel-Elternverzeichnis über SMB an, und setzen Sie zuerst seine ACL. **Tragen Sie den Benutzer des Access Points (oder eine Gruppe, die diesen Benutzer enthält) in diese ACL ein.** Tun Sie das nicht, scheitert der Ingest mit `AccessDenied` und legt nichts an.

   Auf einer SVM mit AD-Beitritt übergeben Sie `icacls` den Gruppennamen. Tragen Sie auch den Benutzer, mit dem Sie verwalten, in die ACL ein. Sonst kann dieser Benutzer den Inhalt des Elternverzeichnisses nicht mehr auflisten.

   ```powershell
   net use \\<DNS-Name der SVM>\<Freigabename> * /user:EXAMPLE\<Verwaltungsbenutzer>
   mkdir \\<DNS-Name der SVM>\<Freigabename>\<Elternverzeichnis>
   icacls \\<DNS-Name der SVM>\<Freigabename>\<Elternverzeichnis> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   Auf einem Arbeitsgruppen-Server scheiterten `icacls` und `Set-Acl` für den lokalen Benutzer mit einem Übersetzungsfehler. Daher wurde in Windows PowerShell 5.1 nur die DACL aus SIDs geschrieben. Die SID des lokalen Benutzers lesen Sie mit dem ONTAP-REST-Endpunkt `/api/protocols/cifs/local-users`. Beenden Sie die Vererbung mit `SetAccessRuleProtection`, und fügen Sie unmittelbar danach die ACEs hinzu.

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<DNS-Name der SVM>\<Freigabename>\<Elternverzeichnis>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<SID des Benutzers des Access Points>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. Nehmen Sie die Objekte auf. Ob Sie `CopyObject` direkt aufrufen oder `targetPrefix` an den Zustandsautomaten `ingest` übergeben: Der Zielschlüssel muss mit `<Elternverzeichnis>/` beginnen.

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <Elternverzeichnis>/<Schlüssel> --copy-source <Quell-Bucket>/<Schlüssel>
   ```

   Beim Zustandsautomaten geben Sie `"targetPrefix": "<Elternverzeichnis>/"` in der Eingabe an. Das Ziel ist `<targetPrefix><Originalschlüssel>`.

4. Prüfen Sie über SMB, ob ein erlaubter Benutzer und ein nicht erlaubter Benutzer dieselbe Datei öffnen können. **Legen Sie die beiden Verbindungen mit verschiedenen Servernamen an.** Ändern Sie bei demselben Servernamen nur die Zugangsdaten, verwendet die neue Verbindung die frühere weiter. Prüfen Sie nach jeder Verbindung den Exit-Code.

   ```powershell
   net use * /delete /y
   net use \\<DNS-Name der SVM>\<Freigabename> * /user:EXAMPLE\<erlaubter Benutzer>
   net use \\<IP-Adresse der SVM>\<Freigabename> * /user:EXAMPLE\<nicht erlaubter Benutzer>
   Get-Content \\<DNS-Name der SVM>\<Freigabename>\<Elternverzeichnis>\<Schlüssel>
   Get-Content \\<IP-Adresse der SVM>\<Freigabename>\<Elternverzeichnis>\<Schlüssel>
   ```

5. Aktivieren Sie das ONTAP-Audit, und setzen Sie eine SACL auf das Elternverzeichnis. Halten Sie die Audit-Protokolle auf einem eigenen Volume, das Sie mit der FSx-API anlegen (in den Messungen 5 GiB, Junction-Pfad `/audit_logs`). Der folgende Request-Body wurde aus den zurückgelesenen Einstellungen rekonstruiert, der vollständige Body der Messung wurde nicht aufbewahrt.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<Verwaltungsendpunkt>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM-Name>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/protocols/audit?svm.name=<SVM-Name>&fields=*"
   ```

   Prüfen Sie beim Zurücklesen `enabled`, `events.file_operations` und `log_path`. ONTAP wies eine Anfrage, die `authorization_policy_change` in `events` enthielt, mit `Unexpected argument` ab.

   Setzen Sie die SACL auf dem Elternverzeichnis als Erfolgsaudit für Everyone (Lesen und Schreiben), mit `ContainerInherit` und `ObjectInherit`. In den Messungen wurde die SACL auf dem Arbeitsgruppen-Server über SMB und auf der SVM mit AD-Beitritt mit ONTAP REST geschrieben. Bevor Sie eine SACL über SMB schreiben, gewähren Sie dem schreibenden Benutzer `SeSecurityPrivilege`.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<Verwaltungsendpunkt>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM-Name>"}, "name": "<Name des CIFS-Servers>\\<Benutzername>", "privileges": ["sesecurityprivilege"]}'
   ```

   Zum Zurücklesen der SACL verwenden Sie `/api/protocols/file-security/permissions/<SVM-UUID>/<URL-kodierter Pfad, der am Junction-Pfad beginnt>`. Das Setzen einer SACL mit der ONTAP-CLI (`vserver security file-directory ntfs sacl`) wurde nicht gemessen.

6. Aktivieren Sie in CloudTrail die Datenereignisse für den Access Point. Der folgende Befehl wurde aus dem Wert von `resources.type` (`AWS::S3::AccessPoint`) in der CloudTrail-Dokumentation zusammengesetzt und in diesen Messungen nicht ausgeführt. In den Messungen wurde ein vorhandener Trail verwendet, der alle Access Points abdeckt, und ein Trail, der die Access Points abdeckt, deren Name mit einem festen Präfix beginnt.

   ```bash
   aws cloudtrail put-event-selectors --trail-name <Name des Trails> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. Lesen Sie die ONTAP-Audit-Dateien und die CloudTrail-Protokolle, und gleichen Sie sie nach Schlüssel und Zeit ab. Das ONTAP-Protokoll lässt sich nach einer Operation lesen, die die Datei schließt (die Operation, die in ONTAP `rotate-log` entspricht). CloudTrail-Datenereignisse lesen Sie aus den Protokolldateien im S3-Bucket der Zustellung.

#### Erwartete Ergebnisse

Bedingungen: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps), Volumes mit dem Stil NTFS. Die SVM mit Arbeitsgruppen-Server und die SVM mit AD-Beitritt liegen auf getrennten Dateisystemen. Jeder Punkt wurde 3 Mal oder öfter ausgeführt (der Durchlauf des Zustandsautomaten und der nicht erreichbare Domänencontroller je 1 Mal). Die Anzahlen und das Ergebnis je Umgebung stehen unter [Ergebnis der Prüfung von Berechtigungen und Auditierung](#ergebnis-der-prüfung-von-berechtigungen-und-auditierung).

| Zu prüfender Punkt | Erwartetes Ergebnis |
|---|---|
| Eigentümer und ACL einer aufgenommenen Datei | Der Eigentümer ist der WINDOWS-Benutzer des Access Points. Die ACL wird vom Elternverzeichnis geerbt. Das gilt wie bei `PutObject` auch für ein implizit angelegtes Verzeichnis. |
| Die ACL des Elternverzeichnisses enthält den Benutzer des Access Points nicht | `CopyObject` scheitert mit `AccessDenied`, und es wird weder eine Datei noch ein Verzeichnis angelegt. |
| Erlauben und Ablehnen über SMB | Der erlaubte Benutzer kann lesen und anhängen. Dem nicht erlaubten Benutzer werden Lesen, Anhängen und Auflisten verweigert. |
| ONTAP-Audit (S3-Pfad) | Unter einem Elternverzeichnis mit SACL wird `CopyObject` als 4656 (Create Object) mit `Source=HTTP` aufgezeichnet, und der Benutzer erscheint nur als SID (der Name ist `Not Present`). `GetObject` wird als 4663 (Read Object) aufgezeichnet. Kein Feld unterscheidet `CopyObject` von `PutObject`. Unter einem Elternverzeichnis ohne SACL gibt es 0 Einträge. |
| ONTAP-Audit (SMB-Pfad) | `Source=CIFS`, und der Benutzername ist aufgelöst. |
| CloudTrail-Datenereignisse | Sie können den Aufrufer von `CopyObject` (`userIdentity`), den Zielschlüssel sowie den Quell-Bucket und -Schlüssel (`x-amz-copy-source`) lesen. Der Dateisystembenutzer erscheint nicht. |
| Ein Objekt mit POSIX-Metadaten (etwa `file-owner`) | Kein Fehler. Die Metadaten wirken sich nicht auf Eigentümer, ACL oder Änderungszeit aus. `HeadObject` liefert die übergebenen Werte zurück. |

#### Fehlerbilder lesen

| Symptom | Was geprüft wurde | Wie es zu lesen ist und was zu tun ist |
|---|---|---|
| `CopyObject` scheitert mit `AccessDenied`, und am Ziel wird nichts angelegt | Bei einer ACL des Elternverzeichnisses ohne den Benutzer des Access Points wurden 6 von 6 Läufen auf dem Arbeitsgruppen-Server und 7 von 7 auf der SVM mit AD-Beitritt abgelehnt. | Lesen Sie die DACL des Elternverzeichnisses mit `icacls` oder ONTAP REST, und prüfen Sie, ob ein ACE für den Benutzer des Access Points oder seine Gruppe vorhanden ist. Fügen Sie den ACE hinzu, und nehmen Sie erneut auf. |
| Eine Operation auf den Access Point scheitert mit `InvalidBucketState` (mit AD-Beitritt) | In einer Messung, in der alle eingehenden Regeln der Sicherheitsgruppe des Domänencontrollers gelöscht wurden, scheiterten `CopyObject` und `PutObject` ab 65 Sekunden später. | Stellen Sie den Weg zum Domänencontroller (die Sicherheitsgruppe) wieder her. Ein erfolgreiches `HeadBucket` ist kein Nachweis der Erreichbarkeit. Nach dem Zurücksetzen der Regeln hielten die Fehler bis zu etwa 18 Minuten zeitweise an (1 Beobachtung). |
| `icacls /grant` oder `Set-Acl` scheitert mit „No mapping between account names and security IDs“ oder „Some or all identity references could not be translated“ (Arbeitsgruppe) | Vermutlich konnte der Client die SID des lokalen Benutzers nicht übersetzen (nicht bestätigt). Die direkte Angabe der SID führte zum selben Ergebnis. | Schreiben Sie nur die DACL mit .NET `SetAccessControl`, wie in Schritt 2. |
| Nach `icacls /inheritance:r` kann nicht einmal der Eigentümer Unterobjekte anlegen | Auf 3 Elternverzeichnissen reproduziert. | Fügen Sie in derselben Operation, die die Vererbung beendet, den eigenen ACE hinzu. |
| Das Lesen durch einen nicht erlaubten Benutzer scheint zu gelingen | Eine frühere Verbindung zum selben Servernamen war noch vorhanden, oder der Fehler einer Verbindung wurde nicht geprüft (1 Mal). | Führen Sie `net use * /delete /y` aus, verwenden Sie DNS-Name und IP-Adresse des Servers getrennt, prüfen Sie den Exit-Code jeder Verbindung, und messen Sie erneut. |
| Der Benutzer, mit dem Sie verwalten, kann das Elternverzeichnis nicht auflisten und `icacls` nicht ausführen (mit AD-Beitritt) | Ein Administrator, der nicht in der ACL des Verzeichnisses stand, war kein Mitglied von Domain Admins, und ONTAP behandelte ihn nicht als Speicheradministrator der SVM. | Tragen Sie auch den Benutzer, mit dem Sie verwalten, in die ACL des Elternverzeichnisses ein. |
| Eine SMB-Auflistung liefert „An unexpected network error“ statt einer Ablehnung (mit AD-Beitritt) | Das trat bei 1 von 3 Auflistungen durch einen nicht erlaubten Benutzer auf. | Die Ursache wurde nicht bestätigt. Lesen Sie wie bei einer Ablehnung die ACL des Elternverzeichnisses. |
| Das ONTAP-Audit enthält keinen Eintrag | Unter einem Elternverzeichnis ohne SACL gab es 0 Einträge. Ein Protokoll lässt sich erst lesen, nachdem es geschlossen wurde. | Lesen Sie zurück, ob das Elternverzeichnis eine SACL hat und das Audit `enabled` ist, schließen Sie das Protokoll, und lesen Sie es dann. |

#### Schritte: LDAP-UNIX-Benutzer als Dateisystembenutzer des Access Points festlegen

Bei einem Volume mit dem Sicherheitsstil UNIX nimmt der Access Point den Dateisystembenutzer (UNIX) als Namen entgegen, und ONTAP löst diesen Namen in UID und GID auf. Die Auflösung folgt der Konfiguration des Name-Service-Switch (ns-switch) der SVM. `passwd` und `group` brauchen beide eine gültige Quelle wie `files` (lokale UNIX-Benutzer und UNIX-Gruppen von ONTAP) oder `ldap` ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), geprüft am 2026-12-09). Das Feld `UnixUser` enthält nur einen Namen, ein Feld für UID und GID gibt es nicht ([OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html), geprüft am 2026-12-09). Mit einem LDAP-UNIX-Benutzer können Sie den Eigentümer der aufgenommenen Dateien auf `uidNumber` und `gidNumber` aus LDAP setzen.

Die folgenden Befehle wurden in den Messungen verwendet. Ersetzen Sie `<...>` durch Werte aus Ihrer Umgebung. ONTAP REST wird mit `fsxadmin` am Verwaltungsendpunkt des Dateisystems aufgerufen. Die Anfragekörper sind aus den zurückgelesenen Einstellungen zusammengesetzt, der vollständige Wortlaut der in der Messung gesendeten Körper wurde nicht aufbewahrt. Der LDAP-Server war OpenLDAP 2.6.10 (Ubuntu 24.04) im selben VPC, Port 389, unverschlüsselt, mit anonymem Lesen. Port 389 wird von der Sicherheitsgruppe von FSx for ONTAP aus freigegeben. LDAPS, STARTTLS und Bind mit Anmeldedaten wurden nicht gemessen (Grund: Zeit).

1. Legen Sie die LDAP-Client-Konfiguration der SVM mit dem Schema RFC 2307 an. Übergeben Sie `schema` mit dem Standard-Schemanamen von ONTAP `RFC-2307` (Großbuchstaben, Bindestrich). `rfc_2307` nahm ONTAP nicht als Schemanamen an und lehnte es mit dem Code 4915203 ab (1 Mal).

      ```bash
   curl -sk --user fsxadmin -X POST "https://<Verwaltungsendpunkt>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM-Name>"}, "servers": ["<IP-Adresse des LDAP-Servers>"], "schema": "RFC-2307", "base_dn": "<Basis-DN>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/name-services/ldap?svm.name=<SVM-Name>&fields=*"
   ```

2. Setzen Sie `passwd` und `group` im ns-switch auf `files,ldap`. Das PATCH liefert einen asynchronen Job, lesen Sie die Einstellung daher zurück.

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<Verwaltungsendpunkt>/api/svm/svms/<SVM-UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/svm/svms/<SVM-UUID>?fields=nsswitch"
   ```

3. Legen Sie den Access Point an, und geben Sie einen in LDAP vorhandenen Namen als `UnixUser` an. Die Anlege-API liefert `CREATING`, unabhängig davon, ob der Benutzer aufgelöst werden konnte. Warten Sie mit `describe-s3-access-point-attachments`, bis `AVAILABLE` oder `FAILED` erreicht ist. In den Messungen waren das 12 bis 45 Sekunden.

      ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<in LDAP vorhandener Benutzername>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <Name des Access Points> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <Name des Access Points> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. Nehmen Sie auf (`CopyObject` oder `targetPrefix` des Zustandsautomaten). Den Eigentümer der Datei lesen Sie als Zahl, indem Sie per NFS einbinden und `ls -ln` ausführen. In einer Umgebung ohne Zuordnung der ID-Domäne zeigte NFSv4.1 für jeden Benutzer 65534 als Eigentümer an, prüfen Sie den Eigentümer daher mit NFSv3 (Tabelle unten).

      ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <Schlüssel> --copy-source <Quell-Bucket>/<Schlüssel>
   sudo mount -t nfs -o vers=3 <NFS-Endpunkt der SVM>:/<Junction-Pfad> /mnt/v3
   ls -ln /mnt/v3/<Schlüssel>
   ```

   Die Einstellungen des unix-user-Caches der SVM lesen Sie mit dem folgenden Befehl. In den Messungen wurde `ttl` auf zwei Werte gesetzt, den Standard `P1D` und `PT1M` (beim Zurücklesen mit `PT1M` waren `ttl` und `negative_ttl` beide `PT1M`).

      ```bash
   curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/name-services/cache/unix-user/settings/<SVM-UUID>"
   ```

#### Erwartete Ergebnisse bei LDAP-Benutzern

Bedingungen: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps), Volume mit dem Sicherheitsstil UNIX. Die LDAP-Benutzer sind `ldapuser1` (uid 20001, primäre Gruppe gid 20100) und `ldapuser2` (uid 20002, primäre Gruppe gid 20200). Die Gruppe `ldapgrp` (gid 20100) hat nur `ldapuser1` als Mitglied. Anzahlen und Einzelbedingungen stehen unter [Ergebnis der Prüfung von LDAP, OIDC, UNIX-Auditierung und Wiederherstellungswartezeit](#ergebnis-der-prüfung-von-ldap-oidc-unix-auditierung-und-wiederherstellungswartezeit).

| Zu prüfender Punkt | Erwartetes Ergebnis |
|---|---|
| Access Point mit einem Benutzer anlegen, der nur in LDAP existiert | `AVAILABLE` (3/3). `FAILED` vor der LDAP-Einrichtung (1/1), mit `ldap` aus dem ns-switch entfernt (3/3), bei einem Namen, der weder in LDAP noch lokal existiert (3/3), und wenn eine numerische UID als Name angegeben wird (3/3). Der API-Aufruf gelingt, und nach 39 bis 45 Sekunden wird der Zustand `FAILED` |
| Eigentümer einer aufgenommenen Datei (NFSv3) | uid ist `uidNumber` aus LDAP, gid ist `gidNumber` aus LDAP (die primäre Gruppe des Benutzers), Modus 644. `ldapuser1` hat 20001:20100, `ldapuser2` hat 20002:20200. Bei `CopyObject` und `PutObject` gleich (je 3 Mal pro Access Point). `memberUid` der Gruppe wird nicht verwendet |
| Eigentümer derselben Datei (NFSv4.1) | Sowohl der LDAP-Benutzer als auch der lokale UNIX-Benutzer (Kontrolle) haben uid 65534 und gid 65534 (`nobody`). Mit NFSv3 lässt sich der Wert als Zahl lesen. Mit eingerichteter Zuordnung der ID-Domäne wurde nicht gemessen |
| Lesen einer Datei mit Modus 640 (Eigentümer 20001, Gruppe 20100) | uid 20001, gid 20100 (die Seite mit passendem Eigentümer und passender Gruppe) kann mit NFSv3 3/3 lesen. uid 20002, gid 20200 erhält 3/3 `Permission denied`. Bei NFSv4.1 genauso (je 1 Mal). Über S3 gelingt `GetObject` mit dem Access Point von `ldapuser1` 3/3, mit dem Access Point von `ldapuser2` 3/3 `AccessDenied` |
| LDAP-Server angehalten (`slapd` gestoppt, Port 389 geschlossen) | Der Access Point eines bereits aufgelösten Benutzers bleibt `AVAILABLE`, und `CopyObject` und `PutObject` gelingen weiter. Mit `ttl=P1D` 28/28 in 5 Minuten 8 Sekunden, mit `ttl=PT1M` 96/96 in 32 Minuten 25 Sekunden. Während des Stopps wird ein Access Point mit einem bereits aufgelösten Namen `AVAILABLE` (3/3), mit einem nie aufgelösten Namen `FAILED` (1/1). Bei 6 Stunden 0 Minuten 7 Sekunden Stopp (`ttl=PT1M`, 1 Mal) gelang `CopyObject` über die 6 vorhandenen Access Points 150/150, und `MISCONFIGURED` trat nicht auf. Das Anlegen während des Stopps ergab `AVAILABLE` 3/3 für den aufgelösten `ldapuser1` und `FAILED` 3/3 für den nie aufgelösten `ldapuser9` |
| Änderung von `uidNumber` in LDAP | Wird nicht übernommen. Ein `PutObject` über einen vorhandenen Access Point, über einen neuen Access Point und über einen Access Point, der nach dem Löschen des ONTAP-Caches `unix-user` angelegt wurde, erzeugte jeweils Dateien mit der alten uid, sowohl mit dem Standard-`ttl` (`P1D`) als auch mit `PT1M`, je 3/3. Nach dem Löschen aller Access Points dieses Benutzernamens und dem Neuanlegen eines Access Points ergab sich die neue uid (1/1). Wurde nur der erste gelöscht und blieben die anderen bestehen, ergab sich die alte uid (1/1) |

Aus diesen Ergebnissen gelten folgende Annahmen.

- Der Benutzer wird als Name übergeben. Wie eine numerische UID im Namensfeld behandelt wird, ist in der geprüften Dokumentation (API-Referenz und Benutzerhandbuch) nicht zu finden, und auf dem realen System waren es 3/3 `FAILED`.
- Aufgelöste UID und GID werden nicht bei jeder Anfrage aus LDAP gelesen. Beobachtung: Nach der Änderung von `uidNumber` in LDAP behielten sowohl der vorhandene Access Point als auch ein neuer Access Point, der nach dem Löschen des Caches angelegt wurde, die alte uid (je 3/3). Die eigene LDAP-Abfrage von ONTAP (das Gegenstück zu `getpwbyname`) lieferte die neue uid. Was die Spezifikation sagt: Der Cache `unix-user` hat einen Standard-`ttl` von 24 Stunden und wird durch Löschen von `user-by-name` geleert ([settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html), geprüft am 2026-12-09). Die AWS-Seiten sagen nicht, wann die uid festgelegt wird, beim Anlegen oder bei jeder Anfrage (keine Angabe gefunden; geprüft am 2026-12-10, durchsuchte Seiten: Troubleshooting S3 access point issues und OntapFileSystemIdentity). Beurteilung: Die Schicht, die die alte uid hält, liegt außerhalb des Caches `unix-user`, und ihr Name ist nicht bekannt. Die Hypothese lautet: „Solange auch nur 1 Access Point desselben Benutzernamens besteht, wird die zuerst aufgelöste uid verwendet.“ Sie stützt sich auf je 1 Beobachtung, und der Mechanismus wurde nicht bestätigt. Nächster Schritt: Ändern Sie eine `uidNumber`, löschen Sie alle Access Points dieses Benutzers und legen Sie sie neu an. Prüfen Sie danach sowohl `ls -ln` (die tatsächliche Datei) als auch `vserver services access-check authentication show-creds -node <node> -vserver <SVM> -unix-user-name <name> -show-partial-unix-creds true` (die Auflösung in ONTAP). Dokumentieren Sie nicht, dass das Löschen des Caches oder ein kürzerer `ttl` die Änderung wirksam macht. Einzelheiten stehen in der [Notiz des Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)
- Das Verhalten bei einem Stopp von mehr als 6 Stunden wurde nicht gemessen. Auch bei 6 Stunden 0 Minuten 7 Sekunden Stopp (`ttl=PT1M`, 1 Mal) wurden die vorhandenen Access Points nicht `MISCONFIGURED`. Lesen Sie `Lifecycle` und `LifecycleTransitionReason` regelmäßig mit `aws fsx describe-s3-access-point-attachments`.

#### Fehlerbilder lesen, wenn ein LDAP-Access-Point FAILED wird

| Symptom | Was geprüft wurde | Wie es zu lesen ist und was zu tun ist |
|---|---|---|
| Etwa 40 Sekunden nach dem Anlegen `Lifecycle=FAILED`, `LifecycleTransitionReason.Message` ist `Failed to lookup the provided user in ONTAP.` | Vor der LDAP-Einrichtung, bei einem Namen, der weder in LDAP noch lokal existiert, bei einer numerischen UID und mit `ldap` aus dem ns-switch entfernt, zusammen 10 Läufe, alle in dieser Form | Prüfen Sie der Reihe nach: (1) Existiert der Name in LDAP (`ldapsearch`)? (2) Lesen Sie die LDAP-Konfiguration der SVM (Zurücklesen in Schritt 1). (3) Steht `ldap` sowohl in `passwd` als auch in `group` des ns-switch? (4) Übergeben Sie den Namen als Zeichenfolge? Nach der Korrektur löschen Sie den `FAILED`-Access-Point mit `aws fsx detach-and-delete-s3-access-point --name <Name>` und legen ihn neu an (ein `FAILED`-Access-Point bleibt in der Liste) |
| `OntapError` in `LifecycleTransitionReason` ist leer | Bei jedem `FAILED` leer, nur `Message` war gefüllt | Das in der API-Referenz genannte Feld `OntapError` war bei diesem Fehler leer. Lesen Sie `Message` |
| Die Namensauflösung soll in ONTAP geprüft werden, aber `show-creds` liefert `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` liefert `405`, `cluster/nodes` liefert 0 Einträge (REST von `fsxadmin`, 1 Mal) | Der erste Aufruf lieferte `405`, daher ließ sich die Auflösung nicht über REST prüfen. Bei der Messung vom 2026-12-10 lieferte `show-creds` mit `-node`, `-vserver` und `-unix-user-name` über das private CLI von REST `200` (je 1 Aufruf; ob der Unterschied in der Aufrufform die Ursache war, wurde nicht bestätigt). Auch Erfolg oder Misserfolg beim Anlegen des Access Points zeigt es |
| Unmittelbar nachdem der ns-switch auf `files,ldap` zurückgesetzt wurde | Das Anlegen 70 Sekunden später war 3/3 `AVAILABLE` | Nach dem Zurücksetzen ließ sich ohne Warten anlegen |
| Anlegen, während LDAP angehalten ist | Ein aufgelöster Name wurde `AVAILABLE` (3/3), ein nie aufgelöster Name `FAILED` (1/1) | Legen Sie an, nachdem LDAP wieder läuft |

#### TLS für LDAP einrichten und prüfen

Dies ist die Entscheidung für TLS zwischen ONTAP und dem LDAP-Server. Sie fasst die Messung vom 2026-12-10 zusammen (ONTAP 9.19.1P4D3, ap-northeast-1, `SINGLE_AZ_1` der 1. Generation, 1 OpenLDAP-2.6.10-Server, selbstsignierte CA, 3 Läufe je Fall, anonymer Lesezugriff auf LDAP). Die Serverprotokolle und Einstellungen je Fall stehen in der [Notiz des Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

| Fall | ONTAP-LDAP-Einstellung und Serverzertifikat | Anlegen des Access Points (3 Läufe) |
|---|---|---|
| Klartext (Kontrolle) | Port 389, kein TLS | 3/3 `AVAILABLE` |
| STARTTLS | Port 389. Die CA des Servers ist in der SVM installiert, und die SAN des Zertifikats enthält die IP des Servers | 3/3 `AVAILABLE` (`STARTTLS` und `TLS established` im Serverprotokoll) |
| LDAPS | Port 636 (`ldaps_enabled`), dasselbe Zertifikat | 3/3 `AVAILABLE` |
| Zertifikat von einer CA, die nicht in der SVM installiert ist (je 3 Läufe für STARTTLS und LDAPS) | Wie oben | 6/6 `FAILED` |
| CN und SAN des Zertifikats passen nicht zur IP des Servers (je 3 Läufe für STARTTLS und LDAPS) | Wie oben | 6/6 `FAILED` |
| Der Server hat kein TLS (STARTTLS) | `slapd` antwortet auf STARTTLS mit `Protocol error (2)` | 3/3 `FAILED` |

- Beobachtung: Die Meldung bei `FAILED` war unabhängig von der Ursache immer `Failed to lookup the provided user in ONTAP` (15/15). Die Ursache steht im LDAP-Status von ONTAP (`GET /api/name-services/ldap/{svm.uuid}?fields=status`): Eine nicht passende CA zeigt `certificate verify failed (unable to get local issuer certificate)`, eine nicht passende Adresse `hostname (<IP>) does not match CN`. ONTAP prüft die Verbindung, wenn die LDAP-Konfiguration mit `PATCH` geändert wird, und wies ein ungültiges Zertifikat mit `400` zurück (`Certificate verification failed`). Mit `skip_config_validation=true` wurde die Konfiguration angenommen, und der Status wurde `down`. ONTAP fiel bei einem ungültigen Zertifikat nicht auf Klartext zurück. Ein `PATCH`, der für STARTTLS den Port 636 setzt, wurde mit `400` abgelehnt (`Cannot use port "636" when "ldaps_enabled" is "false"`)
- Was die Spezifikation sagt: STARTTLS braucht das installierte selbstsignierte Root-CA-Zertifikat des LDAP-Servers, und der Port bleibt beim Standard 389 ([Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html), geprüft am 2026-12-10). Die REST-Felder stehen unter [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html) (geprüft am 2026-12-10). Die Seite zum Verfahren für LDAPS wurde nicht gelesen
- Beurteilung: Was sich sagen lässt: STARTTLS und LDAPS funktionieren, wenn die selbstsignierte CA in der SVM installiert ist, das Serverzertifikat von dieser CA signiert ist und die Serveradresse zu CN oder SAN passt. Eine nicht passende CA, eine nicht passende Adresse oder ein Server ohne TLS verhindert das Anlegen des Access Points. Was sich nicht sagen lässt: der Ablauf eines Zertifikats (Grund: technisch schwierig; mit OpenSSL 3.0 `x509 -req` lässt sich kein Zertifikat mit einem Ablaufdatum in der Vergangenheit erzeugen), mehrere LDAP-Server und die Spezifikation des Verfahrens für LDAPS (Grund: Zeit)
- Nächster Schritt: Enthält `servers` eine IP-Adresse, tragen Sie dieselbe IP in die SAN des Zertifikats ein. Lesen Sie nach einer Änderung der LDAP-Konfiguration `GET /api/name-services/ldap/{svm.uuid}?fields=status`, bevor Sie einen Access Point anlegen, und prüfen Sie, dass der Status nicht bei `down` bleibt. Ändern Sie bei STARTTLS den Port nicht

#### Entscheidungen zum Ingest bei einer SVM mit AD-Beitritt

Dies ist die Messung vom 2026-12-09 bis 2026-12-10 (UTC): ONTAP 9.19.1P4D3, ap-northeast-1, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps), eine SVM mit Beitritt zu AWS Managed Microsoft AD (NFS v4.1 und Auditierung aktiviert), Ingest mit `MapConcurrency=4` und `ApprovalSigning`. Einzelheiten stehen in der [Notiz des Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Eigentümer, ACL und Audit (Volume im NTFS-Stil, WINDOWS-Access-Point): Ein Ingest mit 5 Dateien wurde 3 Mal ausgeführt, und 3/3 endeten mit `INGEST_VERIFIED`. Bei allen 15 aufgenommenen Dateien war der Eigentümer der Domänenbenutzer des Access Points, und die ACL wurde vom Elternverzeichnis geerbt. SMB-Erlauben und -Verweigern entsprachen in 9 von 9 Prüfungen der Erwartung (`authorized`, derselbe Benutzer wie beim Ingest, wurde zugelassen; `denied` und `Admin`, der nicht in Administrators ist, wurden verweigert). Das ONTAP-Audit zeichnete 4656 und 4663 mit `Source=HTTP` und als Subjekt nur eine SID auf (`SubjectUserName` war `Not Present`)
- Name eines AD-Domänenbenutzers als Benutzer eines UNIX-Access-Points
  - Beobachtung: Das Anlegen endete mit `AVDGOVK\authorized` und mit `authorized` in `FAILED`, auch mit einer Zuordnung `win_unix`. Nachdem ein UNIX-Benutzer desselben Namens in den SVM-Dateien angelegt war, wurde der Access Point `AVAILABLE`, und ONTAP REST zeigte den Eigentümer uid 21001, gid 1000 und Modus 644 (bei je 2 von 4 Dateien dieselben Werte)
  - Was die Spezifikation sagt: `UnixUser` muss über passwd und group des ONTAP-ns-switch (files, ldap) zu einer uid und gid aufgelöst werden. Die Namenszuordnung wird nicht erwähnt ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), geprüft am 2026-12-10; durchsuchte Seiten: dieselbe Seite, `create-access-points.html`, `s3-ap-manage-access-fsxn.html`)
  - Beurteilung: `UnixUser` wird nur über passwd und group aufgelöst, und `win_unix` wird nicht verwendet. Soll ein AD-Benutzer mit einem UNIX-Access-Point arbeiten, braucht es einen UNIX-Benutzer in den SVM-Dateien oder in LDAP. Die Anzahlen: je 1 Lauf für `AVDGOVK\authorized` und `authorized`, 3 Läufe für `denied` und 1 Access Point, der nach dem Anlegen des UNIX-Benutzers erzeugt wurde
  - Nächster Schritt: Legen Sie bei einem Access Point auf einem Volume im UNIX-Stil uid und gid zuerst mit `vserver services name-service unix-user create` (oder in LDAP) fest und legen Sie ihn danach an. Brauchen Sie die Entsprechung zur AD-SID, verwenden Sie ein Volume im NTFS-Stil und einen WINDOWS-Access-Point
- Der NFS-Client zeigt den Eigentümer als `65534`
  - Beobachtung: ONTAP REST lieferte uid 20001 (die Kontrolle) und 21001, aber der NFSv4-Client zeigte `65534 65534` für die Kontrolle und `21001 65534` für `authorized`. Auf dem Client gibt es keinen Benutzer und keine Gruppe desselben Namens
  - Was die Spezifikation sagt: ONTAP übergibt den NFSv4-Eigentümer als Namen, und die ID-Domäne ist die NIS-Domäne, oder ohne sie die DNS-Domäne ([Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html), geprüft am 2026-12-10)
  - Beurteilung: Der Unterschied in der Anzeige entsteht vermutlich, weil die Auflösung der NFSv4-Namen auf dem Client fehlschlug (Vermutung). Der Wert in ONTAP ist der richtige Eigentümer. `Domain` in `idmapd.conf` war jedoch nicht gesetzt, und ob die Domänen übereinstimmen, wurde nicht geprüft
  - Nächster Schritt: Vergleichen Sie uids über ONTAP REST oder über NFSv3 mit `sec=sys`. Damit die Namen bei NFSv4 übereinstimmen, legen Sie auf dem Client Benutzer und Gruppen desselben Namens an
- Bei Kerberos-NFS (`krb5`, `krb5i`, `krb5p`) bleibt der Mount nutzbar, nachdem das Ticket gelöscht wurde
  - Beobachtung: Bei den aufgenommenen Dateien konnte `authorized` in allen 3 Modi lesen, auflisten und anlegen, und `denied` erhielt bei `krb5` beim Anlegen `Permission denied` (3/3). Ein neuer Mount ohne Ticket erhielt auch für `authorized` `Permission denied` (3/3). Wurde `kdestroy` ausgeführt und der Mount beibehalten, gelangen Lesen und Anlegen weiterhin (3 Läufe). Der Ingest (`Source=HTTP`) kommt ohne Kerberos-Anmeldung aus (4624). Die Kerberos-Anmeldung bei NFSv4 erschien nicht im Audit
  - Was die Spezifikation sagt: Der RPCSEC_GSS-Sicherheitskontext ist ein von beiden Seiten geteilter Zustand, der mit den Anmeldedaten hergestellt wird ([rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html), geprüft am 2026-12-10). Die Handbuchseite beschreibt nicht, wie die Lebensdauer des Kontexts mit dem Löschen des Tickets zusammenhängt
  - Beurteilung: Vermutlich wurde der hergestellte Kontext weiterverwendet (nicht bestätigt; es wurde nicht gewartet, bis der Kontext abläuft). Ein abgelaufenes oder gelöschtes Ticket beendet den Zugriff über einen bereits genutzten Mount nicht unbedingt
  - Nächster Schritt: Um den Zugriff zu beenden, hängen Sie den Mount aus. Das Warten, bis die Lebensdauer des Tickets (standardmäßig 10 Stunden) abgelaufen ist, wurde nicht gemessen (Grund: Zeit)
- Das Mounten eines Volumes im NTFS-Stil per NFS mit `sec=sys` kann mit `access denied by server` scheitern
  - Beobachtung: Der Mount mit `sec=sys` scheiterte 2 Mal und gelang beim 3. Mal. Dazwischen wurden nacheinander die Regel der Export-Richtlinie, der NFS-Anmeldedaten-Cache und die Zuordnung `unix_win` von root (`root` auf das Computerkonto) geändert
  - Was die Spezifikation sagt: Die Seite zu den Kerberos-Anforderungen für NFS (geprüft am 2026-12-10) sagt nicht, dass ein Volume im NTFS-Stil eine Zuordnung von UNIX-Benutzern zu Windows-Benutzern braucht
  - Beurteilung: Die Ursache ist `unix_win` von root, die Regel der Export-Richtlinie oder der Cache. Weil 3 Bedingungen geändert wurden, ließen sie sich nicht trennen. Vermutlich ist `unix_win` von root die Ursache (nicht bestätigt)
  - Nächster Schritt: Verwenden Sie ein Volume im NTFS-Stil über NFS, legen Sie zuerst die Zuordnungen `unix_win` für root und für jeden UNIX-Benutzer an. Um die Ursache zu trennen, entfernen Sie nur `unix_win` von root und messen Sie 3 Mal, ob der Mount erneut scheitert (das wurde in dieser Messung nicht ausgeführt)
- 1.000 Dateien unter einem Elternverzeichnis mit ausgeschalteter Vererbung
  - Beobachtung: 1.000 Objekte zu je 1 KiB wurden unter einem Elternverzeichnis aufgenommen, dessen Vererbung mit `icacls /inheritance:r` ausgeschaltet war (nur `authorized`, `GrpA`, Administrators und SYSTEM). Alle 4 Läufe endeten mit 1.000/1.000 `INGEST_VERIFIED`, und die ACL jeder Datei enthielt nur die 4 Prinzipale und kein Everyone (beim Kontrollverzeichnis, das den Standard des Volumes erbt, hatten alle 1.000 Dateien Everyone mit Vollzugriff). Die Dauer betrug bei den 2 Einzelläufen 705,5 Sekunden und 669,0 Sekunden und bei den 3 zusammen mit anderen Läufen gestarteten Läufen 642,5 Sekunden, 1.027,1 Sekunden und 637,4 Sekunden (Kontrollverzeichnis). Fehler und Drosselungen von Lambda: 0
  - Was die Spezifikation sagt: Die Parallelität des Ingest ist `MapConcurrency` (hier 4). Die öffentliche AWS-Dokumentation garantiert keine Zeit je Datei (durchsuchte Seiten: nur die README dieses Patterns; die AWS-Dokumentation wurde nicht durchsucht)
  - Beurteilung: Von den 3 gleichzeitigen Läufen war nur der mit 1.027,1 Sekunden langsam, und die Ursache ließ sich nicht bestimmen. Verallgemeinern Sie eine einzelne Dauer nicht
  - Nächster Schritt: Stützen Sie eine Zeitschätzung auf die Einzelläufe (669 bis 705 Sekunden für 1.000 Dateien bei `MapConcurrency=4`) und messen Sie parallele Läufe getrennt

#### Aufrufer als OIDC-Identität festlegen

Bei dieser Konfiguration ist der Aufrufer (der Akteur, der `CopyObject` und Ähnliches aufruft) die Identität eines externen OIDC-IdP statt eines IAM-Benutzers oder einer IAM-Rolle. In den Messungen war ein Amazon-Cognito-User-Pool der IdP. Sie registrieren in IAM einen OIDC-Anbieter und erlauben in der Vertrauensrichtlinie der Rolle `sts:AssumeRoleWithWebIdentity`. Die übernommene Rolle wird durch die Access-Point-Richtlinie und die IAM-Richtlinie autorisiert. Die Autorisierung auf Dateisystemseite richtet sich nicht nach der OIDC-Identität, sondern nach dem Dateisystembenutzer des Access Points.

1. Registrieren Sie in IAM den OIDC-Anbieter. Der Issuer ist `https://cognito-idp.<Region>.amazonaws.com/<ID des User Pools>`, die Client-ID ist die ID des App-Clients von Cognito. Der folgende Befehl ist in der Form der IAM-Dokumentation geschrieben, der vollständige Wortlaut der in der Messung ausgeführten Argumente wurde nicht aufbewahrt.

      ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<Region>.amazonaws.com/<ID des User Pools> \
     --client-id-list <ID des App-Clients>
   ```

2. Schreiben Sie in die Vertrauensrichtlinie der Rolle Bedingungen für `aud` und `sub`. `<ISS>` ist der Issuer ohne `https://`, also `cognito-idp.<Region>.amazonaws.com/<ID des User Pools>`.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<Konto-ID>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<ID des App-Clients>", "<ISS>:sub": "<sub des erlaubten Benutzers>"}}
     }]
   }
   ```

   Die Standard-Bedingungsschlüssel von IAM für OIDC sind `amr`, `aud`, `email`, `oaud` und `sub` ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), geprüft am 2026-12-09). Wenn Sie nach Gruppen einschränken und `<ISS>:cognito:groups` oder `<ISS>:groups` als Bedingung schreiben, lehnt `create-role` mit `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` ab (2 Mal). In den Messungen wurde mit `sub` eingeschränkt. Die Konfiguration, die nach Gruppen filtert (eine Lambda-Funktion von Cognito für Pre token generation legt den Gruppennamen in `principal_tags`), steht unter „[OIDC-Gruppenfilter, Ablauf des Tokens und SAML](#oidc-gruppenfilter-ablauf-des-tokens-und-saml)“. Einen Entwurf, bei dem auf Seiten des User Pools die App-Clients (`aud`) je Gruppe getrennt werden, wurde nicht gemessen (Grund: außerhalb des Umfangs).

3. Erlauben Sie in der Access-Point-Richtlinie die Rolle namentlich, und verweigern Sie alle anderen. Die Rolle für die Verwaltung nehmen Sie in die Ausnahme auf. Die Richtlinie hängen Sie mit `aws s3control put-access-point-policy --account-id <12 Ziffern> --name <Name des Access Points> --policy file://ap-policy.json` an.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<Konto-ID>:role/<Rolle für OIDC>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<Region>:<Konto-ID>:accesspoint/<Name des Access Points>", "arn:aws:s3:<Region>:<Konto-ID>:accesspoint/<Name des Access Points>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<Region>:<Konto-ID>:accesspoint/<Name des Access Points>", "arn:aws:s3:<Region>:<Konto-ID>:accesspoint/<Name des Access Points>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<Konto-ID>:role/<Rolle für OIDC>", "arn:aws:iam::<Konto-ID>:role/<Rolle für die Verwaltung>"]}}}
     ]
   }
   ```

4. Übernehmen Sie die Rolle mit dem ID-Token, das der IdP ausgestellt hat, und rufen Sie damit auf. Speichern Sie das Token nicht in einer Datei, oder löschen Sie es nach der Verwendung.

      ```bash
   aws sts assume-role-with-web-identity --role-arn <ARN der Rolle für OIDC> --role-session-name <Name je Benutzer> --web-identity-token file://<Token-Datei>
   ```

   Mit den zurückgegebenen temporären Anmeldedaten rufen Sie `aws s3api copy-object` auf. Benutzer unterscheiden Sie nicht an der Rolle, sondern am Sitzungsnamen (`roleSessionName`) und an `sub`.

Das Ergebnis der Messung. Bedingungen: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, Volume mit dem Sicherheitsstil UNIX. Der Benutzer des Access Points ist ein lokaler UNIX-Benutzer von ONTAP (uid 30001, gid 30100).

| Zu prüfender Punkt | Erwartetes Ergebnis |
|---|---|
| Rolle mit dem Token eines erlaubten Benutzers übernehmen und `CopyObject` ausführen | Übernahme 3/3 erfolgreich, `CopyObject` 3/3 erfolgreich |
| Rolle mit dem Token eines nicht erlaubten Benutzers übernehmen | 3/3 `AccessDenied` (`Not authorized to perform sts:AssumeRoleWithWebIdentity`). Auch die Kontrolle, in der der erlaubte Benutzer eine Rolle mit abweichendem `sub` in der Vertrauensstellung übernehmen will, war `AccessDenied` (1/1) |
| Eine andere Rolle mit der Access-Point-Richtlinie verweigern | Die erlaubte Rolle war 3/3 erfolgreich. Eine Rolle, die sich übernehmen lässt, die die Richtlinie aber nicht erlaubt, war 3/3 `AccessDenied` (`errorMessage` in CloudTrail: `with an explicit deny in a resource-based policy`), und es wurde keine Datei angelegt. Die als Ausnahme eingetragene SSO-Rolle für die Verwaltung war 3/3 erfolgreich |
| CloudTrail-Verwaltungsereignis (`AssumeRoleWithWebIdentity`) | `userIdentity.type` ist `WebIdentityUser`. Die OIDC-Identität bleibt in `identityProvider` (Issuer), `userName` (`sub`), `principalId`, `subjectFromWebIdentityToken`, `provider` und `audience` in `responseElements` sowie in `requestParameters.roleArn` und `roleSessionName` erhalten (11 erfolgreiche Ereignisse) |
| CloudTrail-Datenereignisse (`CopyObject`, `GetObject`) | `userIdentity.type` ist `AssumedRole` (nicht `WebIdentityUser`). Der Rollen-ARN trägt den Sitzungsnamen, die OIDC-Identität bleibt in `federatedProvider` und `attributes` (`<ISS>:amr`, `:aud`, `:sub`) von `sessionContext.webIdFederationData`. Zu jedem `CopyObject` kommt 1 `GetObject` von `AWS Internal` |
| Fehlgeschlagenes `AssumeRoleWithWebIdentity` | 0 Ereignisse im verwendeten Trail (auch mit `lookup-events` 0). Es gab 4 Fehlschläge. Warum sie nicht im Trail erscheinen, wurde nicht geprüft |
| Dateiseite (Eigentümer und ONTAP-Audit) | Alle Dateien aus 6 OIDC-Aufrufen und 6 SSO-Aufrufen haben uid 30001 und gid 30100, und das ONTAP-Audit zeigt 12 Einträge mit `Source=HTTP` und `uid=30001 gid=30100`. `sub` der OIDC-Identität, Rolle und Sitzungsname erscheinen weder in der Datei noch im Audit |

„Wer“ aufgerufen hat, steht in CloudTrail, und „mit welcher Datei-Identität“ angelegt wurde, steht im ONTAP-Audit. Gleichen Sie beides nach Schlüssel und Zeit ab. Der für die CloudTrail-Aufzeichnung verwendete Trail war ein vorhandener Trail, den diese Sitzung nicht angelegt hat.

Auch eine Konfiguration, bei der S3 Access Grants einer OIDC-Identität Berechtigungen erteilt, wurde ausprobiert. Die Dokumentation von S3 Access Grants nennt als Standorte den Standard `s3://`, einen Bucket und ein Präfix in einem Bucket ([concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html), [locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html), geprüft am 2026-12-09). Die Dokumentation zu FSx for ONTAP nennt als Autorisierung eines Access Points die IAM-Richtlinie des Aufrufers, die Access-Point-Richtlinie, die VPC-Endpunkt-Richtlinie, SCPs und den Dateisystembenutzer ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html), geprüft am 2026-12-09). In der Messung ließ sich ein Grant auf ein Präfix eines Allzweck-Buckets anlegen, und `GetDataAccess` lieferte `s3://<Bucket>/t5/*` (Kontrolle). Ein Grant auf einen Access Point von FSx for ONTAP ließ sich nicht anlegen: Mit dem Alias als Bucket kam `InvalidAccessGrant` (eine Meldung, dass der angeforderte S3-Bucket nicht gefunden wurde), in der Form des Access-Point-ARN `InvalidAccessGrant: The specified Access Grant is invalid` (je 1 Mal). Die Einschränkung des Aufrufers erfolgt daher mit der Access-Point-Richtlinie und der IAM-Rolle. Die Vertrauensrichtlinie der Rolle, die den Standort registriert, brauchte Bedingungen für `aws:SourceArn` und `aws:SourceAccount` (vor dem Hinzufügen `InvalidIamRole`, 1 Mal).

#### OIDC-Gruppenfilter, Ablauf des Tokens und SAML

Dies ist die Messung vom 2026-12-10. Der IdP war für OIDC ein Amazon-Cognito-User-Pool (Essentials, Lambda-Funktion für Pre token generation `V2_0`) und für SAML Keycloak 26.8.2 (`start-dev`) auf EC2. Der Benutzer des Access Points war ein lokaler ONTAP-UNIX-Benutzer (uid 30001, gid 30100). Einzelheiten stehen in den Notizen des Adoption Playbook zu [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) und [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Filtern nach Gruppe (OIDC)
  - Beobachtung: Die Lambda-Funktion legte den Gruppennamen in `principal_tags.group` unter `https://aws.amazon.com/tags` im ID-Token ab. Mit `oidc-allowed` (in der Gruppe `ingest-writers`) und `oidc-denied` (in keiner Gruppe) wurden 3 Arten des Filterns mit je 6 Läufen geprüft. Mit `aws:RequestTag/group` in der Vertrauensrichtlinie war die Rollenübernahme von `oidc-denied` 6/6 `AccessDenied`. Mit `aws:PrincipalTag/group` in der Identitätsrichtlinie der Rolle oder mit einem `Deny` auf `aws:PrincipalTag/group` in der Access-Point-Richtlinie gelang die Rollenübernahme 6/6, und `CopyObject` war 6/6 `AccessDenied`. `oidc-allowed` gelang bei jeder Art 6/6. Ohne `sts:TagSession` in der Vertrauensrichtlinie erhielt auch der erlaubte Benutzer 6/6 `AccessDenied` (Kontrolle). Alle 42 angelegten Dateien hatten uid 30001 und gid 30100, und `sub` und Gruppe von OIDC erschienen nicht als Eigentümer der Datei
  - Was die Spezifikation sagt: Die Bedingungsschlüssel von IAM für OIDC sind `amr`, `aud`, `email`, `oaud` und `sub`, und eine Gruppe lässt sich nicht verwenden ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), geprüft am 2026-12-10)
  - Beurteilung: Um nach Gruppe zu filtern, muss der IdP die Gruppe als Sitzungs-Tag (`principal_tags`) übergeben, und die Vertrauensrichtlinie muss `sts:TagSession` erlauben. Alle 3 Stellen zum Filtern funktionierten
  - Nächster Schritt: Wählen Sie 1 Stelle zum Filtern, und unterscheiden Sie bei der Prüfung einer Ablehnung eine gescheiterte Rollenübernahme (Vertrauensrichtlinie) von einem gescheiterten `CopyObject` (Identitätsrichtlinie, Access-Point-Richtlinie)
- Ablauf des Tokens
  - Beobachtung: Nach `exp` gelang `AssumeRoleWithWebIdentity` noch bis 288 Sekunden und lieferte bei 308 Sekunden `ExpiredTokenException` (dieselbe Grenze bei 3 von 3 Tokens, im Abstand von 20 Sekunden geprüft). Eine bereits übernommene Sitzung (`DurationSeconds=900`) gelang nach dem Ablauf des Tokens bei `CopyObject` weiterhin 3/3 und lieferte 3/3 `ExpiredToken`, sobald seit der Übernahme 900 Sekunden vergangen waren
  - Was die Spezifikation sagt: IAM gewährt nach `exp` eine Karenzzeit von 5 Minuten wegen Abweichungen der Uhren ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), geprüft am 2026-12-10)
  - Beurteilung: Die beobachtete Grenze (288 bis 308 Sekunden) passt zu den angegebenen 5 Minuten. Nach dem Ablauf eines Tokens lässt sich die Rolle noch 5 Minuten übernehmen, und eine übernommene Sitzung funktioniert, bis die Sitzung abläuft. Ob eine übernommene Sitzung endet, wenn das Token ungültig gemacht wird (zum Beispiel Cognito `GlobalSignOut`), ist nicht bekannt (Grund: außerhalb des Umfangs)
  - Nächster Schritt: Um einen Aufrufer auszuschließen, verlassen Sie sich nicht auf den Ablauf des Tokens. Verkürzen Sie die Sitzung der Rolle (`DurationSeconds`) oder verweigern Sie in der Access-Point-Richtlinie (ein `Deny` wirkte 6/6; die Änderung der Richtlinie während einer Sitzung wurde nicht gemessen)
- Eine gescheiterte Rollenübernahme erscheint nicht in CloudTrail
  - Beobachtung: Alle 101 erfolgreichen Ereignisse `AssumeRoleWithWebIdentity` hatten `userIdentity.type=WebIdentityUser`, und `requestParameters.principalTags` enthielt `{"group":"ingest-writers"}` (87 Ereignisse) oder `{"group":"none"}` (14 Ereignisse). Die Fehlschläge (mindestens 18 `AccessDenied` und mindestens 20 `ExpiredTokenException`) ergaben in `lookup-events` für ap-northeast-1 und us-east-1 0 Ereignisse. `userIdentity.type` der Datenereignisse war `AssumedRole`, `sub` von OIDC und weitere Angaben blieben in `sessionContext.webIdFederationData`, und `principal_tags` erschien nicht
  - Was die Spezifikation sagt: CloudTrail zeichnet nicht authentifizierte Anfragen `AssumeRoleWithWebIdentity` auf, Anfragen, die die Bedingungen für eine als rechtmäßig geltende Anfrage nicht erfüllen, werden aber möglicherweise nicht aufgezeichnet ([Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html), geprüft am 2026-12-10)
  - Beurteilung: Die Beobachtung widerspricht der Beschreibung nicht, die an eine Bedingung geknüpft ist. Unter welcher Bedingung ein Fehlschlag nicht aufgezeichnet wird, ist nicht bekannt
  - Nächster Schritt: Überwachen Sie Fehlschläge nicht allein mit Verwaltungsereignissen von CloudTrail. Nutzen Sie zusätzlich die Protokolle von Cognito und des IdP
- Aufrufer mit SAML 2.0
  - Beobachtung (je 3 Läufe): `assume-role-with-saml` mit einer SAMLResponse, die das Attribut Role enthält, gelang 3/3, und `CopyObject` gelang 3/3. Auch die erneute Verwendung derselben SAMLResponse innerhalb ihrer Gültigkeit gelang 3/3. Eine SAMLResponse ohne das Attribut Role lieferte 3/3 `InvalidIdentityToken` (`Invalid base64 SAMLResponse`). 330 Sekunden nach der Ausstellung lieferte sie 3/3 `ExpiredTokenException` (`Token must be redeemed within 5 minutes of issuance`), während die bereits übernommene Sitzung nach 330 Sekunden bei `CopyObject` weiterhin 3/3 gelang. Alle 9 angelegten Dateien hatten uid 30001 und gid 30100, und die NameID von SAML erschien nicht in den Dateien
  - Was die Spezifikation sagt: Das Attribut Role muss mindestens ein Paar aus einer Rolle und einem Anbieter enthalten ([Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html), geprüft am 2026-12-10). Die Fehlermeldung und die erneute Verwendung einer SAMLResponse sind nicht beschrieben (keine Angabe gefunden; durchsuchte Seiten: dieselbe Seite und `troubleshoot_saml.html`)
  - Beurteilung: Die Ablehnung folgt der Spezifikation, aber `Invalid base64 SAMLResponse` weist nicht auf die Ursache hin (das fehlende Attribut Role). Wer es als „das Base64 ist fehlerhaft“ liest und die Kodierung des IdP verdächtigt, geht einen Umweg. Eine SAMLResponse lässt sich innerhalb von 5 Minuten wiederverwenden. Bei der Antwort ohne das Attribut Role wurde nicht getrennt, ob die Ursache die fehlende Signatur, ein Wert von Role, der kein ARN ist, oder das Wirksamwerden der Einstellungen war, weil alle 3 gleichzeitig korrigiert wurden
  - Nächster Schritt: Erhalten Sie diesen Fehler, dekodieren Sie die SAMLResponse und suchen Sie zuerst das Attribut Role. Weil sich eine SAMLResponse wiederverwenden lässt, bewahren Sie sie nicht in Aufzeichnungen auf. Welches von `NotOnOrAfter` bei `SubjectConfirmationData` (1 Minute) und bei `Conditions` (5 Minuten) wirksam ist, wurde nicht gemessen (Grund: Zeit)
  - Aufzeichnung des Aufrufers: Das Verwaltungsereignis `AssumeRoleWithSAML` in CloudTrail erschien 6 Mal (passend zu den 6 Erfolgen), mit `userIdentity.type=SAMLUser`, der NameID in `userName` sowie `sAMLAssertionID` und `roleSessionName` in `requestParameters`. Die 6 Fehlschläge ergaben 0 Ereignisse. Die Datenereignisse sind `AssumedRole`, und der Name der Rollensitzung ist die einzige Stelle, die den Benutzer zeigt

#### Schritte: UNIX-Volume mit NFSv4-Audit-ACE auditieren

Bei einem Volume mit dem Sicherheitsstil UNIX bestimmen NFSv4-Audit-ACEs anstelle der SMB-SACL, was das ONTAP-Audit erfasst. Bedingungen der Messung: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, Volume mit dem Sicherheitsstil UNIX (der Benutzer des Access Points ist root).

1. Aktivieren Sie die NFSv4-ACL der SVM. Standardmäßig sind `v40_features.acl_enabled` und `v41_features.acl_enabled` beide `false`. `nfs4_setfacl` lässt sich vor dem Aktivieren nicht verwenden (installieren Sie auf dem Client `nfs4-acl-tools`).

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<Verwaltungsendpunkt>/api/protocols/nfs/services/<SVM-UUID>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/protocols/nfs/services/<SVM-UUID>?fields=protocol"
   ```

2. Aktivieren Sie das ONTAP-Audit. Das Volume für die Protokolle legen Sie wie in Schritt 5 der NTFS-Schritte separat über die FSx-API an (der Junction-Pfad in dieser Messung ist `/audit_log`). Der Körper ist aus der zurückgelesenen Einstellung zusammengesetzt.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<Verwaltungsendpunkt>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<SVM-Name>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. Binden Sie per NFSv4.1 ein, und setzen Sie am Elternverzeichnis des Ziels einen Audit-ACE. `U` ist ein Audit-ACE, `f` und `d` sind die Vererbung an Dateien und Verzeichnisse, `S` und `F` sind die Aufzeichnung von Erfolg und Misserfolg. Beim Zurücklesen wurde der ACE des Elternverzeichnisses und der darunter an eine neu angelegte Datei vererbte ACE (`U:SF:EVERYONE@:rwadxtTnNcCoy`) geprüft.

      ```bash
   sudo mount -t nfs -o vers=4.1 <NFS-Endpunkt der SVM>:/<Junction-Pfad> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<Elternverzeichnis>
   sudo nfs4_getfacl /mnt/v4/<Elternverzeichnis>
   ```

4. Führen Sie `CopyObject`, `PutObject` und `GetObject` aus, schließen Sie das Protokoll, und lesen Sie es. Bis die Protokolldatei (`audit_<SVM-Name>_D….xml`) nach dem Schließen sichtbar war, vergingen 20 bis 60 Sekunden. NFS-Lesevorgänge erschienen im Audit mit 0 Einträgen, bis der Seitencache des Clients verworfen wurde (`echo 3 > /proc/sys/vm/drop_caches`), weil ein Lesen direkt nach dem Schreiben aus dem Cache bedient wird.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<Verwaltungsendpunkt>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<SVM-Name>"}'
   ```

Das Ergebnis der Aufzeichnung (unter einem Elternverzeichnis mit NFSv4-Audit-ACE, je 3 Mal, die NFSv4.1-Schreiboperation mit `uid 20001` 1 Mal).

| Operation | Audit-Eintrag | `Source` | Akteur |
|---|---|---|---|
| S3 `CopyObject`, `PutObject` | `4656 Create Object` (bei `CopyObject` und `PutObject` gleich, kein Feld unterscheidet sie, `4663 Write Object` kommt nicht hinzu) | HTTP | `SubjectUnix Uid=0 Gid=1` (root des Access Points, numerisch) |
| S3 `GetObject` | `4663 Read Object` | HTTP | gleich |
| NFSv3-Schreiben | `4656 Create Object` und `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| NFSv4.1-Schreiben | `4656 Open Object`, `4663 Write Object`, `4658 Close Object` | NFSv4 | `Uid=0`, beim Schreiben mit `uid 20001` `Uid=20001 Gid=20100` (Zahl, kein Name) |
| NFS-Lesen (nach Verwerfen des Caches. NFSv3 6 Mal, NFSv4.1 3 Mal) | `4663 Read Object` (bei NFSv4 kommen auch `4656` und `4658` hinzu) | NFSv3, NFSv4 | `Uid=0 Gid=0` |
| Alle Operationen (S3 und NFS, je 3 Mal) unter einem Elternverzeichnis ohne Audit-ACE | 0 Einträge | | |

Auch mit NFSv4-Audit-ACE wurden `CopyObject`, `PutObject` und `GetObject` (9/9) des Access Points nicht mit `AccessDenied` abgelehnt. Anders als beim SMB-Eintrag unter NTFS enthält `SubjectUnix` bei UNIX den numerischen uid und gid, aber keinen Benutzernamen. Der IAM-Akteur erscheint nicht im Audit. Das Volume für die Protokolle entfernen Sie wie bei NTFS, indem Sie zuerst die Audit-Einstellung löschen ([Vorgehen bei Störungen](#vorgehen-bei-störungen)).

#### Hinweise zum Entwurf

| Was Sie wissen wollen | Wo Sie nachsehen | Was dieser Eintrag nicht zeigt |
|---|---|---|
| Welcher IAM-Principal aus welchem Schlüssel welches Buckets in welchen Schlüssel kopiert hat | CloudTrail-Datenereignisse (`userIdentity`, `x-amz-copy-source`, `key`) | Den Dateisystembenutzer (nicht einmal seine SID) |
| Welche Dateiidentität (SID) welchen Pfad angelegt und gelesen hat | Das ONTAP-Audit (`Source=HTTP`), nur unter einem Elternverzeichnis mit SACL | Den IAM-Principal, die IP-Adresse des Aufrufers (`SubjectIP` ist eine Adresse auf AWS-Seite), dass die Operation ein Kopieren war, und das Lesen der Kopierquelle |
| Wer eine Datei über SMB geöffnet hat | Das ONTAP-Audit (`Source=CIFS`) | Operationen auf dem S3-Pfad |

Die folgenden zwei Tabellen fassen je Art der Identität zusammen, was in der Datei und in den Aufzeichnungen erscheint. Die erste betrifft die Art des Dateisystembenutzers des Access Points, die zweite die Art der Identität des Aufrufers.

| Dateisystembenutzer des Access Points | Eigentümer der aufgenommenen Datei | Akteur im ONTAP-Audit (S3-Pfad) |
|---|---|---|
| Lokaler Benutzer des CIFS-Servers in einer Arbeitsgruppe (WINDOWS) | `<Name des CIFS-Servers>\<Benutzername>`, Gruppe `<Name des CIFS-Servers>\None` | Nur die SID. `SubjectUserName` ist `Not Present` |
| Domänenbenutzer in AD (WINDOWS) | `<Domäne>\<Benutzername>`, Gruppe `Domain Users` | Nur die SID. `SubjectUserName` ist `Not Present` |
| LDAP-UNIX-Benutzer (UNIX) | uid ist `uidNumber` aus LDAP, gid ist `gidNumber` aus LDAP (die mit NFSv3 gelesenen Zahlen) | Audit mit einem LDAP-Benutzer nicht gemessen (Grund: Zeit). Bei einem lokalen UNIX-Benutzer numerische uid und gid |
| Lokaler UNIX-Benutzer von ONTAP (UNIX) | uid und gid des unix-user in ONTAP (`localuser1` in der Messung hat 30001:30100) | Numerische uid und gid in `SubjectUnix` (`uid=30001 gid=30100`). root ist `Uid=0 Gid=1`. Ein Name erscheint nicht |

| Identität des Aufrufers | Akteur in CloudTrail | Erscheint sie als Eigentümer der Datei und im ONTAP-Audit? |
|---|---|---|
| IAM-Rolle (einschließlich Rollen von Identity Center) | `userIdentity.type` des Datenereignisses ist `AssumedRole`. Rollen-ARN und Sitzungsname erscheinen. Ein Identity-Center-Benutzer steht in `onBehalfOf` | Nein. Eigentümer und Akteur im Audit sind der Dateisystembenutzer des Access Points |
| OIDC-Identität (`AssumeRoleWithWebIdentity`) | Das Verwaltungsereignis ist `WebIdentityUser` (`identityProvider`, `userName` ist `sub`). Das Datenereignis ist `AssumedRole`, die OIDC-Identität bleibt in `sessionContext.webIdFederationData` | Nein. Eigentümer und Akteur im Audit sind der Dateisystembenutzer des Access Points |

- Die beiden Audit-Aufzeichnungen haben verschiedene Aufgaben, gleichen Sie sie daher nach Schlüssel und Zeit ab. CloudTrail legte die Protokolldateien 9 bis 457 Sekunden nach den Ereignissen in S3 ab (9 bis 301 Sekunden bei 36 Ereignissen auf dem Arbeitsgruppen-Server, 10 bis 457 Sekunden bei 122 Ereignissen auf der SVM mit AD-Beitritt). Das ONTAP-Protokoll lässt sich erst lesen, nachdem es geschlossen wurde. Jedes `CopyObject` fügt einen `GetObject`-Eintrag (`AWS Internal`) für das Lesen der Quelle hinzu, schließen Sie diese Einträge daher beim Zählen aus.
- Die Kompatibilitätstabelle der S3 Access Points für FSx for ONTAP führt `PutObjectAcl` als „Not supported“ ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). Die ACL einer aufgenommenen Datei stammt also allein aus der Vererbung vom Ziel-Elternverzeichnis. Setzen Sie die ACL auf dem Elternverzeichnis vor dem Ingest. Nicht gemessen wurde, ob eine spätere Änderung der ACL des Elternverzeichnisses bereits aufgenommene Dateien erreicht (Grund: außerhalb des Umfangs).
- Der Eigentümer einer aufgenommenen Datei und eines implizit angelegten Verzeichnisses ist immer der Benutzer des Access Points. Die Person, die den Ingest ausgeführt hat, erscheint nicht als Eigentümer, verfolgen Sie sie also in CloudTrail. Für die Sicht je Abteilung tragen Sie die Gruppe mit Leserecht in die ACL des Elternverzeichnisses ein und geben dem Benutzer des Access Points nur den Umfang, den der Ingest braucht. Gemessen wurde die Berechtigung Modify. Nicht gemessen wurde, ob für einen Ingest eine kleinere Berechtigung genügt (Grund: Zeit).
- POSIX-Metadaten (`file-owner`, `file-group`, `file-permissions`, `file-mtime`) wirken sich auf einem NTFS-Volume nicht auf Eigentümer, ACL oder Änderungszeit aus. Die Antwort von `HeadObject` liefert die übergebenen Metadaten und nicht den tatsächlichen Eigentümer der Datei, prüfen Sie damit also keine Berechtigungen. `reapply.sh` stellt POSIX-Attribute über NFS wieder her und stellt NTFS-ACLs und -Eigentümer nicht wieder her ([Attribute neu setzen](#attribute-neu-setzen)).
- Löschen Sie die Audit-Konfiguration, bevor Sie ein Volume mit aktiviertem ONTAP-Audit und sein Protokoll-Volume entfernen. Blieb die Konfiguration bestehen, wurde das Löschen des Protokoll-Volumes nicht abgeschlossen, und das Löschen der SVM stoppte mit `BadRequest` ([Vorgehen bei Störungen](#vorgehen-bei-störungen)).
- Snapshots, SnapMirror und ARP sind Einstellungen des Ziel-Volumes. Die Messungen in diesem Abschnitt haben sie nicht eingerichtet. Zum Verhalten von Snapshots und SnapMirror bei diesem Pattern siehe „Am realen System bestätigtes Verhalten“.

## Freigaben bearbeiten

### Wie über eine Freigabe entschieden wird

Die Freigabe ist die Entscheidung eines Menschen, ob gelöscht werden darf. Die Übereinstimmung beim Abgleich der Kopien ist ein unterstützendes Signal und ersetzt die Entscheidung nicht. Aufbewahrungs- und Löschregeln, Gesetze und die Frage, ob etwas einer Sicherung (Legal Hold) unterliegt, liegen außerhalb dieses Patterns und werden von der Organisation des Anwenders entschieden.

| Rolle | Was sie entscheidet | Aktion bei diesem Pattern |
|---|---|---|
| Dateneigentümer | Zielordner und Tage, dass Sicherungsfälle ausgenommen sind, Anforderungen an die Wiederherstellung nach dem Verschieben | Die Startparameter (`prefix`, `olderThanDays`, `excludePrefixes`) festlegen. Über die Freigabe entscheiden |
| Startende Person | Die Eingabe richtig setzen | `start-execution`. Den eigenen ARN in `requestedBy` eintragen |
| Freigebende Person | Ob die Liste so freigegeben werden darf | `send-task-success` oder `send-task-failure`. Mit einer anderen IAM-Rolle als der der startenden Person |
| Betriebsverantwortliche | Benachrichtigungsziel, Reaktion auf Alarme, Eingang für Rückholungsanfragen | Das Benachrichtigungsthema abonnieren, auf Alarme reagieren |
| Audit-Verantwortliche | Freigabe- und Löschprotokolle prüfen | `tools/verify_approval_chain.py` mit der in `AuditPrincipalArn` angegebenen Rolle ausführen |

Die freigebende Person prüft anhand der Benachrichtigung und des Manifests (`manifests/<runId>.json`) die folgenden Punkte. Das Manifest enthält die Auswahlbedingung (`selectionRule`) und die Änderungszeit jeder Datei (wenn ONTAP sie liefert, die letzte Zugriffszeit).

| Was zu prüfen ist | Entscheidung |
|---|---|
| Anzahl und Gesamtgröße | Liegt sie im erwarteten Bereich? Bei einer anderen Größenordnung ablehnen |
| Schlüsselpräfix | Sind es nur die Zielordner? Sind Ordner enthalten, die einer Sicherung unterliegen? |
| Datum der letzten Änderung oder des letzten Zugriffs | Entspricht es der Auswahlbedingung (`olderThanDays`)? |
| Speicherklasse und Mindestspeicherdauer | Lassen sich die gewählte Klasse und ihre Mindestspeicherdauer (90 oder 180 Tage) akzeptieren? |
| Vorhandensein einer zweiten Kopie | Ohne sie ist das Objekt im Archiv-Bucket nach dem Löschen die einzige Kopie. Lässt sich das akzeptieren? |
| Dateien über 50 GiB | Falls vorhanden, lassen sie sich nicht auf den Access Point zurückholen. Genügt das Abrufen aus dem Bucket? |
| Aufbewahrungsdauer der Backups | Bei der Freigabe einer Löschung enthält die Benachrichtigung einen Satz, der dazu auffordert, die Aufbewahrungsdauer der Backups zu prüfen. Prüfen Sie vor dem Löschen, ob es Backups gibt |

Die Freigabe ist eine CLI-Aktion. Nutzt der Dateneigentümer die CLI nicht, prüft er die Liste, gibt sie z. B. per Ticket frei, und die Betriebsverantwortlichen, die die freigebende IAM-Rolle haben, führen `send-task-success` aus. In diesem Fall ist `approver` der ARN der ausführenden Betriebsverantwortlichen, halten Sie die Entscheidung des Dateneigentümers also an anderer Stelle fest, etwa im Ticket. In `reference` können Sie z. B. die Ticketnummer angeben (`send-task-success` unter „Freigabebefehle“ weiter unten).

### Freigabebefehle

Die Benachrichtigung enthält das Token nicht. Das Token liegt als SecureString im Systems Manager Parameter Store (`/<stack>/approvals/<runId>`). Den `<runId>` finden Sie im Betreff der Benachrichtigung (`Approval needed: archive run <runId>`). Freigeben darf, wer diesen Parameter lesen kann und die Berechtigung `states:SendTaskSuccess` hat.

Die Benachrichtigung enthält die Auswahlbedingung, Speicherklasse und Mindestspeicherdauer, lesbare Größen und das SHA-256 des Manifests. Den Digest des Manifests zum Zeitpunkt des Schreibens hält der Lauf im Ausführungszustand, und weicht das gespeicherte Manifest beim Festhalten der Freigabe von diesem Digest ab, wird mit `MANIFEST_CHANGED` nichts freigegeben. Das SHA-256 in der Benachrichtigung dient dazu, es mit dem Digest eines Manifests abzugleichen, das die freigebende Person z. B. mit `aws s3api get-object` abgerufen hat.

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<Ticketnummer o. Ä.: Nachweis der Zustimmung des Dateneigentümers>\"}"
# Ablehnen:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<Grund>"
```

`reference` ist optional und eine Zeichenfolge mit höchstens 256 Zeichen. Sie gelangt in das Ledger (`approvalReference`), in `manifests/<runId>-approval.json` und, bei `ApprovalSigning=true`, in den Signatureintrag. Ein `reference` im Signatureintrag führt zu einer fehlgeschlagenen Prüfung, wenn Sie den Wert im Ledger umschreiben. Ein Wert, der keine Zeichenfolge ist oder 256 Zeichen übersteigt, ergibt `INVALID_REFERENCE`, und nichts wird freigegeben.

Nach der Freigabe vergleicht die Funktion `approval` `approver` mit `requestedBy` beim Start (`RequireSeparateApprover=true`, Standard). Bei derselben Identität setzt sie nichts auf `APPROVED` und endet mit `APPROVAL_REFUSED`. Der ARN einer Rolle und der ARN einer Sitzung dieser Rolle gelten als dieselbe Identität. Bei einer anderen Identität setzt sie jede Datei der Liste im Ledger auf `APPROVED` und hält `approvedBy`, `approvedAt` und den ARN der Ausführung fest. Die Funktion `delete` löscht nur Dateien mit diesem Eintrag. Auch bei einem direkten Aufruf der Funktion wird keine Datei ohne Freigabeeintrag gelöscht.

`approver` und `requestedBy` sind beide Angaben des Aufrufers. Der Vergleich von Starter und Freigebendem ist ein Vergleich zweier angegebener Werte, kein Mechanismus, der erzwingt, dass eine andere Identität freigibt, und es wird nicht behauptet, dass er das erzwingt. `deletedBy` im Ledger wird aus `approvedBy` im Ledger übernommen. Die tatsächlich startende und freigebende Identität zeigt `userIdentity` in den CloudTrail-Ereignissen `StartExecution` und `SendTaskSuccess`. Um die Funktionstrennung je Identität zu gewährleisten, trennen Sie die IAM-Rollen für Start und Freigabe. Die nachträgliche Kontrolle erfolgt durch den Abgleich mit CloudTrail („CloudTrail-Abgleich“).

### Gültigkeitsbereich einer Freigabe und Umgang mit dem Task-Token

Die Funktion `delete` löscht nur Einträge, die diese 3 Bedingungen erfüllen. Das Ledger steht auf `APPROVED`. `approvalExecutionArn` ist derselbe wie der ARN der aufrufenden Ausführung (`claim`). `approvedAt` liegt innerhalb von `ApprovalValidityHours` (Standard 24 Stunden). Stoppen Sie die Ausführung nach der Freigabe, bleiben Einträge mit `APPROVED` übrig. Ihr `approvalExecutionArn` stimmt nicht mit dem `claim` einer anderen Ausführung überein, daher ergibt auch ein direkter Aufruf der Funktion `delete` `NOT_APPROVED`. Dasselbe gilt für eine abgelaufene Freigabe. Die übrig gebliebenen Einträge setzt `reconcile` auf `VERIFIED` zurück. Übergeben Sie als `claim` den ARN der gestoppten Ausführung selbst (er steht im Ledger), wird er abgelehnt, wenn diese Ausführung nicht `RUNNING` ist. Auch wenn sich der Zustand der Ausführung nicht lesen lässt, wird abgelehnt.

Das Task-Token wird in diesen Fällen gelöscht. Wenn die Freigabe zustande kam und wenn die Freigabe durch dieselbe Identität wie den Starter abgelehnt wurde (beide durch die Funktion `approval`). Nachdem die Freigabe abgelehnt wurde, eine Zeitüberschreitung eintrat oder die Ausführung fehlschlug (bei der Archivierung durch die Funktion `summarize`, beim Ingest durch die Funktion `ingest`). Token, die übrig bleiben, weil die Ausführung nicht so weit kam, löscht die Funktion `watchdog`, sobald die Zeit des Freigabe-Timeouts plus 1 Stunde vergangen ist. Der Parameter im Parameter Store mit dem Token ist mit dem vom Kunden verwalteten KMS-Schlüssel des Stacks (Ausgabe `ApprovalTokenKeyArn`) verschlüsselt.

Das Token steckt außer im Parameter Store auch in der Eingabe der Step-Functions-Ausführung (der Nutzlast, die `RequestApproval` an die Lambda-Funktion übergibt). Ob das Token im Ausführungsverlauf (`GetExecutionHistory`) erhalten bleibt, wurde nicht geprüft. Bleibt es erhalten, kann eine Identität mit der Berechtigung `states:GetExecutionHistory` das Token ohne Berechtigungen für Parameter Store und KMS lesen. `states:SendTaskSuccess` und `states:SendTaskFailure` lassen sich in IAM nicht auf eine Ressource einschränken ([Autorisierungsreferenz von Step Functions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), geprüft am 2026-11-26) und daher nicht auf Ausführungen dieses Zustandsautomaten beschränken. Wer das Token hat, kann diese Ausführung freigeben. Erlauben Sie daher einer Rolle, die nicht freigeben soll, neben `states:SendTaskSuccess` und `states:SendTaskFailure` auch `states:GetExecutionHistory` nicht.

### Beispiel für Rollen von Freigebenden und Startern

Es gibt eine Reihenfolge beim Anlegen. Die Rolle für Audits legen Sie vor der Bereitstellung an. Sie übergeben ihre ARN an `AuditPrincipalArn`, und die Key-Policy nennt sie. Die `kms:Decrypt`-Anweisung der Rolle der Freigebenden legen Sie nach der Bereitstellung an, weil `ApprovalTokenKeyArn` in `Resource` in der Ausgabe des bereitgestellten Stacks steht. Die erste Fassung der Anweisung kann `Resource` auf `key/*` (alle KMS-Schlüssel des Kontos) setzen und mit der Bedingung `kms:ViaService` einschränken. Liegt die Ausgabe vor, ersetzen Sie es durch `ApprovalTokenKeyArn`. Bei der Prüfung am 2026-12-08 wurden die Rollen der Freigebenden und der Starter getrennt angelegt und in getrennten Sitzungen desselben Kontos angenommen und durchlaufen.

Ein Beispiel für die IAM-Richtlinie der Rolle der freigebenden Person. Vergeben Sie `StartExecution` nicht an diese Rolle.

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

Ein Beispiel für die Rolle der startenden Person. Es verbietet ausdrücklich die Freigabe und das Lesen des Tokens.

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

Weisen Sie die Rolle der freigebenden Person und die Rolle der startenden Person nicht gleichzeitig derselben Person zu. In einer Organisation, in der dieselbe Person beide Rollen nutzen kann, lässt sich diese Trennung nur durch organisatorische Abläufe (Trennung von Antrag und Freigabe) einhalten.

## Manipulationserkennung bei Freigabeprotokollen

Ledger und Manifeste sind Daten, die jede Identität umschreiben kann, die in die Tabelle oder den Bucket schreiben darf. Lässt sich umschreiben, wer freigegeben hat oder wie die Prüfsumme einer Datei lautet, folgt die Funktion `delete` dieser Änderung. Bei `ApprovalSigning=true` (Standard) wird jede akzeptierte Freigabe mit einem asymmetrischen AWS-KMS-Schlüssel signiert und mit der vorherigen Signatur verkettet, und die Funktion `delete` prüft diese Signatur, bevor sie löscht. Der Entwurf erweitert zwei veröffentlichte Mechanismen. Die [Integritätsprüfung der CloudTrail-Protokolldateien](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) signiert stündliche Digest-Dateien, und diese Signatur enthält die Signatur des vorherigen Digests ([eigene Prüfung](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)). Bei der [asymmetrischen Signatur von AWS KMS](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/) bestimmt die Schlüsselrichtlinie, wer signieren darf, und Aufrufe von [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) werden in CloudTrail aufgezeichnet. Das Verfahren erkennt Änderungen, es verhindert sie nicht. Dieses Pattern verwendet keine Aufbewahrungseinstellungen wie S3 Object Lock.

### Inhalt der Signatur, signierende und prüfende Identität

Wenn die Funktion `approval` eine Freigabe akzeptiert (nach der Prüfung der freigebenden Person und bevor ein Eintrag auf `APPROVED` gesetzt wird), erzeugt sie eine normalisierte JSON-Nutzlast (Schlüssel aufsteigend, keine Leerzeichen, UTF-8, keine Gleitkommazahlen) und signiert deren SHA-256 mit dem Schlüssel des Stacks (`ECC_NIST_P256`, `ECDSA_SHA_256`). Die Nutzlast besteht aus `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (derselbe Wert, der ins Ledger geschrieben wird), `manifestKey`, `manifestSha256` (SHA-256 der Bytes des gespeicherten Manifests), `items` (nach Schlüssel sortiert, key, size, ETag, sha256 und crc64nvme genau wie im Ledger) und `prevSignature`. Der Eintrag `manifests/<runId>-approval-signed.json` enthält die Nutzlast, `payloadSha256`, die `signature` in Base64, `keyId` und `signingAlgorithm`. Jeder freigegebene Ledger-Eintrag erhält `approvalSigKey` und `approvalPayloadSha256`.

`prevSignature` ist die Signatur am Anfang der Kette, also die des Ledger-Eintrags `#CHAIN`/`head`. Der Anfang wird mit einer bedingten Aktualisierung bewegt, die an die vorherige Signatur geknüpft ist, sodass zwei gleichzeitige Freigaben nie auf dieselbe vorherige Signatur zeigen. Die unterlegene Seite liest den neuen Anfang und signiert erneut, höchstens 10 Mal; sind die Versuche erschöpft, scheitert die Freigabe, und nichts wird `APPROVED`. Eine Wiederholung derselben Freigabe (Step Functions wiederholt die Aufgabe) verwendet nur den Eintrag derselben Ausführung und desselben Freigebenden als den wieder, den der erste Versuch geschrieben hat. Die Freigabe einer Ausführung, die denselben `runId` mit `resume` fortsetzt, überschreibt den vorherigen Eintrag nicht, sondern wird als Eintrag der nächsten Runde `manifests/<runId>/resume-<n>-approval-signed.json` (`n` ab 2; die Obergrenze steht unter „Wiederaufnahme einer unterbrochenen Löschung“) an dieselbe Kette angehängt. Auch das Manifest dieser Runde überschreibt das `manifests/<runId>.json` der ersten Runde nicht, sondern wird unter `manifests/<runId>/resume-<n>.json` geschrieben (die Liste der Einträge steht am selben Ort in `resume-<n>-items.json`), und `manifestKey` im Eintrag zeigt darauf. In `runId` ist `/` nicht erlaubt, daher schreibt keine andere Ausführung auf diesen Schlüssel.

| Operation | Identität | Mechanismus der Durchsetzung |
|---|---|---|
| `kms:Sign` | Nur die Rolle der Funktion `approval` | Schlüsselrichtlinie. Die Anweisung für den Konto-Root enthält weder `kms:Sign` noch `kms:CreateGrant`. Wer jedoch `kms:PutKeyPolicy` darf, kann die Schlüsselrichtlinie umschreiben und das Signieren erlauben (die Zeile „Schlüsselverwaltung“ dieser Tabelle) |
| `kms:Verify`, `kms:GetPublicKey` | Die Rolle der Funktion `delete`, die Rolle der Funktion `ingest`, wenn der Ingest bereitgestellt wurde (ohne `kms:Sign`), und `AuditPrincipalArn`, falls gesetzt | Schlüsselrichtlinie und dieselben Berechtigungen in der IAM-Richtlinie der Rolle |
| Schlüsselverwaltung | Das Konto-Root (einschließlich der Änderung der Schlüsselrichtlinie `kms:PutKeyPolicy` und der Löschplanung `kms:ScheduleKeyDeletion`) | CloudTrail zeichnet `PutKeyPolicy` und `ScheduleKeyDeletion` auf |

Vor `DeleteObject` (nach der Prüfung von Claim und Gültigkeitsdauer) liest die Funktion `delete` den Eintrag, auf den der Ledger-Eintrag zeigt, berechnet den Digest aus `payload` neu, ruft `kms:Verify` mit der Schlüssel-ID des Stacks auf (das `keyId` in der Datei lässt sich umschreiben und wird nicht verwendet) und gleicht den Ledger-Eintrag mit dem signierten Eintrag ab. Verglichen werden `approvedBy`, `approvedAt`, der ARN der Ausführung, `requestedBy`, size, ETag und Prüfsummen. Fehlt der Eintrag, schlägt `kms:Verify` fehl (oder ist nicht erreichbar) oder weicht etwas ab, liefert sie in jedem Fall `NOT_APPROVED` (status `approval signature invalid`) und löscht nichts. Bei `ApprovalSigning=false` wird kein Schlüssel angelegt, und die Funktionen `delete` und `ingest` prüfen keine Signatur.

Kosten: ein asymmetrischer KMS-Schlüssel, ein `Sign` je Freigabe und ein `Verify` je Datei, deren Löschung die Funktion `delete` verlangt (geprüfte Einträge werden innerhalb eines Aufrufs zwischengespeichert, und ein Aufruf behandelt eine Datei). Preise nennen wir hier nicht. Prüfen Sie Region und Datum und entnehmen Sie sie den [AWS-KMS-Preisen](https://aws.amazon.com/kms/pricing/). Was in AWS geprüft wurde, steht unter „Ergebnis der Prüfung der Freigabesignatur“ im „Messprotokoll“.

### Signaturschlüssel speichern

Der Signaturschlüssel bleibt auch nach dem Löschen des Stacks erhalten (`DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`). Der Grund: Ist der Schlüssel weg, lassen sich die Signatureinträge im verbliebenen Archiv-Bucket nicht mehr mit `kms:Verify` prüfen. Beachten Sie diese 5 Punkte.

- Die Monatsgebühr des Schlüssels läuft weiter. Die AWS-KMS-Preise betragen 1 US-Dollar pro Schlüssel und Monat (anteilig nach Stunden; asymmetrische Schlüssel kosten dasselbe). Signier- und Prüfanfragen werden gesondert berechnet ([AWS-KMS-Preise](https://aws.amazon.com/kms/pricing/), geprüft am 2026-12-08. Preise ändern sich, prüfen Sie Region und Datum). Für Schlüssel, deren Löschung eingeplant ist, wird nichts berechnet (dieselbe Seite)
- Der Alias (`alias/<stack>-approval-signing`) verschwindet mit dem Stack. Notieren Sie vor dem Löschen des Stacks die Schlüssel-ID aus der Ausgabe `ApprovalSigningKeyArn`. Nach dem Löschen suchen Sie in der Liste von `aws kms list-keys` den Schlüssel mit der Beschreibung `Signs the <stack> approval records`
- Auch eine Aktualisierung, die `ApprovalSigning` auf `false` setzt, lässt den Schlüssel bestehen. Laut AWS gilt `Retain` auch, wenn ein Stack-Update die Ressource aus dem Stack herausnimmt ([DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html), geprüft am 2026-12-08). Am realen System wurde beim Wechsel von `true` zu `false` der Alias entfernt und der Schlüssel blieb bestehen, und beim Wechsel von `false` zu `true` wurde ein neuer Schlüssel angelegt (2026-12-08, 1 Mal. Anhand der Stack-Ereignisse bestätigt)
- Wechselt man `ApprovalSigning` von `true` zu `false` und wieder zu `true`, werden alle Ingest-Läufe abgelehnt, die vor dem Wechsel freigegeben wurden. Die Funktionen `delete` und `ingest` rufen `kms:Verify` nicht mit dem `keyId` des Signatureintrags auf, sondern mit dem Schlüssel aus der Umgebungsvariablen der Funktion (dem aktuellen Schlüssel des Stacks) (durch Lesen der Implementierung bestätigt). Am realen System wurden alle 10 Dateien aus 2 Ingest-Läufen, die vor dem Wechsel freigegeben worden waren, mit `NOT_APPROVED` und dem Grund `APPROVAL_SIGNATURE_INVALID` (`kms:Verify failed: KMSInvalidSignatureException`) abgelehnt (2026-12-08). Die Ablehnung der Löschung bei der Archivierung wurde aus dem Lesen desselben Prüfcodes abgeleitet und am realen System nicht beobachtet. Wechseln Sie, wenn keine Ausführung auf Freigabe wartet. Nach dem Wechsel beginnen Sie bei freigegebenen, noch nicht ausgeführten Ingest- und Löschvorgängen wieder mit der Freigabe (bei der Archivierung `reconcile` und `resume`, beim Ingest ein neuer `runId`). Ob sich Einträge von vor dem Wechsel mit dem alten Schlüssel prüfen lassen, wurde nicht geprüft
- Wird er nicht mehr gebraucht, planen Sie die Löschung nach Ablauf der Aufbewahrungsdauer der Freigabeprotokolle mit `aws kms schedule-key-deletion --key-id <Schlüssel-ID>` ein

Holen Sie direkt nach der Bereitstellung den öffentlichen Schlüssel und legen Sie ihn getrennt vom Archiv-Bucket ab (z. B. in einem Audit-Konto). Mit dem öffentlichen Schlüssel lässt sich auch nach dem Verschwinden des Schlüssels mit `tools/verify_approval_chain.py --offline-public-key` prüfen.

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### Audit-Werkzeug ausführen

`tools/verify_approval_chain.py` listet alle `*-approval-signed.json` und die Schlüssel der `resume`-Runden (`<runId>/resume-<n>-approval-signed.json`) auf und folgt ihnen in der Reihenfolge der Kette (jeder Eintrag hat die Signatur des vorherigen in `prevSignature`; am Anfang steht der Eintrag mit leerem `prevSignature`). Nach `approvedAt` sortiert wird nicht. Gleichzeitige Freigaben holen `approvedAt` zuerst und bewegen danach den Anfang der Kette mit einer bedingten Aktualisierung, daher können sich 2 Freigaben mit einem Abstand von wenigen Millisekunden in der Gegenrichtung der Zeit verketten. Einträge, denen man nicht folgen konnte (Verzweigung, Lücke, umgeschriebenes `prevSignature`), werden nach Zeit sortiert am Ende angefügt und mit einem `BREAK` für `prevSignature` gemeldet. Je Eintrag wird Folgendes geprüft:

- Die Signatur lässt sich verifizieren.
- `prevSignature` entspricht der Signatur des vorherigen Eintrags.
- Die letzte Signatur entspricht dem Anfang der Kette im Ledger.
- `manifestSha256`, neu berechnet aus dem Manifest, auf das `manifestKey` des Eintrags zeigt, entspricht dem Wert im Eintrag. Bei der ersten Runde ist das `manifests/<runId>.json`, bei einer `resume`-Runde `manifests/<runId>/resume-<n>.json`. Da jede Runde mit ihrem eigenen Manifest verglichen wird, entsteht nach einem `resume` kein `BREAK` für die vorige Runde.
- Bei den Dateien, die der Eintrag auflistet, entsprechen Größe, ETag und Prüfsumme der Ledger-Einträge den Werten zur Zeit der Signatur. Ein fehlender Ledger-Eintrag, eine fehlende Größe oder ein fehlendes ETag und ein abweichender Wert sind jeweils ein `BREAK`. Einträge, die in einer späteren Runde erneut freigegeben wurden, werden mit dem Eintrag der späteren Runde verglichen. Ein Eintrag, der zu keinem Eintrag gehört, ist ebenfalls ein `BREAK`. `approvedBy`, `approvedAt`, den ARN der Ausführung, `requestedBy` und `reference` vergleicht dieses Audit-Werkzeug nicht (die Funktion `delete` tut es).

Je Eintrag gibt es eine Zeile `OK` oder `BREAK`, und ist auch nur einer defekt, endet es mit dem Exit-Code 1. Nötig sind `s3:GetObject` und `s3:ListBucket` für den Archiv-Bucket, `dynamodb:GetItem` für das Ledger (1 Mal je Datei, die der Eintrag auflistet. Bei 1.000 Dateien 1.000 Mal) und `kms:Verify` (mit `--offline-public-key` entfällt es).

So lesen Sie die Ausgabe (der Wortlaut der Ausgabe stammt aus `tools/verify_approval_chain.py`):

| Ausgabe | Bedeutung | Was zu prüfen ist |
|---|---|---|
| `OK    <runId> <Freigabezeit> approver=... files=<Anzahl>` (je Eintrag) und am Ende `OK    chain head matches the last record (<N> records)` | Signatur, Kette, Manifest und Ledger-Werte aller Einträge stimmen überein, und die letzte Signatur entspricht dem Anfang der Kette | Nichts |
| `BREAK <runId> ...: manifest differs from manifestSha256` | Das Manifest, auf das der Eintrag zeigt, weicht von dem zur Zeit der Freigabe ab | Umschreiben oder Austauschen dieses Manifests. Hat man jedoch vor der Änderung, die Manifeste je Runde trennt, ein `resume` ausgeführt, zeigt der Eintrag der ersten Runde auf das überschriebene Manifest und führt zu diesem `BREAK`. Dieser Eintrag lässt sich nicht beheben, weil sich das überschriebene Manifest der ersten Runde nicht wiederherstellen lässt |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | In der Reihenfolge der Kette zeigt der Eintrag nicht auf die Signatur des vorherigen | Lücke, Austausch oder Verzweigung der Einträge. In der Fassung, die der Kette folgt, entsteht es nicht allein durch parallele Freigaben mit wenigen Millisekunden Abstand |
| `BREAK` bei Ledger-Werten (fehlender Eintrag, fehlende Größe oder ETag, abweichender Wert, Eintrag ohne Zuordnung) | Nach der Freigabe wurde ein Ledger-Eintrag umgeschrieben | Der Ledger-Eintrag und der signierte Eintrag |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### CloudTrail-Abgleich

Die Signatur schützt Ledger und Manifeste, nicht Menschen. Mit dem folgenden Abgleich verknüpfen Sie die Einträge mit dem, was CloudTrail gesehen hat.
1. Verwenden Sie einen Trail, der die Verwaltungsereignisse von `SendTaskSuccess` und die S3-Datenereignisse des Access Points aufzeichnet, und aktivieren Sie die Integritätsprüfung der Protokolldateien.
2. Führen Sie `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>` regelmäßig aus.
3. Vergleichen Sie `approvedBy` im Ledger mit `userIdentity` des Ereignisses `SendTaskSuccess` derselben Ausführung.
4. Vergleichen Sie die folgenden 2 Paare jeweils. Die Anzahl der Ledger-Einträge mit `DELETED` mit der Anzahl der `DeleteObject`-Ereignisse der Rolle der Funktion `delete`. Die Anzahl der signierten Einträge mit der Anzahl der `kms:Sign`-Ereignisse der Rolle der Funktion `approval`

### Wenn die Signaturprüfung fehlschlägt

Schlagen `kms:Verify`, das Lesen des Signatureintrags oder `states:DescribeExecution` vorübergehend fehl (Drosselung, 5xx), wird nicht versucht zu löschen, sondern wiederholt (ab 10 Sekunden jeweils verdoppelt, höchstens 5 Mal). Dateien, deren Wiederholungen erschöpft sind, bleiben `APPROVED`, und `FilesStuckDeletingAlarm` schlägt an. Das ist zu unterscheiden von `NOT_APPROVED` (status `approval signature invalid`), das eintritt, wenn die Signatur nicht passt (Eintrag fehlt oder wurde umgeschrieben). Bei Letzterem erhält der Eintrag die Markierung `approvalCheck=INVALID`, wird in `approvalSignatureInvalid` der Ergebnisdatei und in der Metrik `ApprovalSignatureInvalid` gezählt, und `ApprovalSignatureInvalidAlarm` schlägt an. Schlägt dieser Alarm an, führen Sie vor einem `resume` `tools/verify_approval_chain.py` aus. Bei Einträgen des Ingest wird die Markierung `approvalCheck=INVALID` nicht gesetzt (nur `delete` setzt sie). Ein Eintrag des Ingest mit nicht passender Signatur löst `ApprovalSignatureInvalidAlarm` nicht aus (aus der Implementierung abgeleitet. Dass der Alarm nicht anschlägt, wurde am realen System nicht beobachtet). Fehler beim Ingest sehen Sie in `notCopied` des Ergebnisses und über `IngestNotCopiedAlarm`. Nach einem Wechsel von `ApprovalSigning` werden alle vor dem Wechsel freigegebenen Einträge auf diese Weise abgelehnt ([Signaturschlüssel speichern](#signaturschlüssel-speichern)). Der Ledger-Eintrag bleibt `INGEST_APPROVED`, und es wird kein Grund angefügt, die Ursache lesen Sie daher in der Ausgabe der Ausführung und im Protokoll der Funktion `ingest` (`kms:Verify failed`).

### Was sich nicht erkennen lässt

- Eine Identität, die als Rolle der Funktion `approval` handeln kann, kann `kms:Sign` aufrufen und einen neuen gültigen Eintrag signieren.
- Wird das ganze Konto gelöscht, verschwinden Einträge, Ledger und Schlüssel gemeinsam.
- Eine Änderung fällt erst beim nächsten Aufruf von `delete` für diese Datei oder bei der nächsten Prüfung auf, nicht zum Zeitpunkt der Änderung.
- `approver` und `requestedBy` sind vom Aufrufer angegebene Werte. Die Signatur fixiert diese Werte, beweist aber nicht, dass sie stimmen.
- Wird der Eintrag am Anfang der Kette im Ledger gelöscht, wird die nächste Freigabe akzeptiert, und die Datei wird gelöscht, weil die Funktion `delete` nicht prüft, ob die Kette fortgesetzt wird. Das `prevSignature` dieses Eintrags ist leer, und nur das Audit-Werkzeug meldet `BREAK`
- Die Signatur der Freigabe fixiert nicht, dass eine Kopie existiert. Existenz und Abgleich der Kopie prüft die Kontrolle unmittelbar vor dem Löschen (Stufe 8 unter „Ablauf der Verarbeitung“)
- Bei `EnableArchiveVersioning=false` (Standard) lässt sich ein überschriebener oder gelöschter Signatureintrag nicht aus dem Archiv-Bucket zurückholen. Müssen Sie nach einer Erkennung durch die Signatur die Einträge wiederherstellen, aktivieren Sie die Versionierung

## Betrieb und Produktivbetrieb

### Access-Point-Richtlinie nach der Bereitstellung anhängen

Dieser Stack legt keinen Access Point an (er nimmt einen bestehenden per Parameter entgegen) und verwaltet auch dessen Richtlinie nicht. Die Richtlinie hängen Sie nach der Bereitstellung an. Das Skript erzeugt aus den Rollen-ARNs in den Stack-Ausgaben eine Richtlinie, die `s3:DeleteObject` nur der Rolle der Funktion `delete` und `s3:PutObject` nur den Rollen der Rückholung erlaubt. Wurde der Ingest bereitgestellt, kommen auch die beiden Rollen des Ingest aus den Ausgaben hinzu (die Funktion zum Lesen und Auflisten, der Zustandsautomat zum Schreiben).

Im selben Konto lief der Ablauf auch ohne Richtlinie allein mit den IAM-Rollen des Stacks durch (siehe „Am realen System bestätigtes Verhalten“). Die Richtlinie ist daher keine Voraussetzung für den Betrieb, sondern eine zusätzliche Einschränkung der Berechtigungen. Eine Richtlinie mit nur Allow lehnt jedoch Aktionen anderer Identitäten, die in der Richtlinie nicht genannt sind (und von IAM-Seite erlaubt werden), nicht ab. Ob eine andere Rolle desselben Kontos (etwa mit `s3:*`) über den Access Point `DeleteObject` ausführen kann, wurde nicht gemessen. Beschränken Sie im Produktivbetrieb die Identitäten, die den Access Point nutzen dürfen, mit IAM-Richtlinien, Service Control Policies und der Access-Point-Richtlinie.

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Hat der Access Point bereits eine Richtlinie, wird sie überschrieben. Führen Sie sie vorher mit den bestehenden Anweisungen zusammen. Wenn Sie den Ingest zu nutzen beginnen (wenn Sie `IngestSourceBucketName` setzen), erzeugen Sie die Richtlinie neu und hängen sie an, sodass sie die Rollen des Ingest enthält.

### Fargate-Image

Nur wenn Sie Dateien über 5 GiB verarbeiten, bauen Sie das Fargate-Image. Bauen Sie es im Stammverzeichnis des Repositorys, pushen Sie es in Ihr eigenes ECR-Repository und geben Sie es in `FargateImageUri` an. Befinden Sie sich im Verzeichnis des Patterns (wohin das `cd` aus Schritt 1 geführt hat), wechseln Sie zuerst zurück in das Stammverzeichnis.

```bash
cd <Stammverzeichnis des Repositorys>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <Repository> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # Nach dem Push den Digest ermitteln
```

Die Aufgabe mit diesem Image schreibt die Prüfsummen von Dateien über 5 GiB ins Ledger, und die geschriebenen Werte sind die Grundlage des Löschens. Beachten Sie Folgendes.

- Für `FargateImageUri` empfehlen wir die Form `<Repository-URI>@sha256:<Digest>`. Ein Tag lässt sich auf ein anderes Image umsetzen. Geben Sie ein Tag an, machen Sie die Tags des ECR-Repositorys unveränderlich (immutable). Die Vorlage akzeptiert nur Referenzen mit Tag oder Digest
- Das Basis-Image des Dockerfile ist per Digest festgelegt, und die Python-Abhängigkeiten sind bis zu den transitiven mit Version und Hash festgelegt (`pip install --require-hashes --no-deps`). Das Vorgehen beim Aktualisieren steht in den Kommentaren am Anfang von `fargate/Dockerfile` und `fargate/requirements.txt`
- Bei einer Aktualisierung des Basis-Images, einer Aktualisierung der Abhängigkeiten oder einer Änderung an `shared/archive_verify/` bauen Sie das Image neu, pushen es und aktualisieren `FargateImageUri`

### Voraussetzungen für Bereitstellung und Betrieb

Die folgende Tabelle nennt die Bedingungen auf AWS-Seite, die erfüllt sein müssen, damit dieses Pattern funktioniert. Sie dient auch als Prüfliste, wenn Sie die Vorlage ändern oder auf einen anderen Mechanismus umziehen. In der Spalte „Behandlung im Pattern“ steht, wie das Pattern die jeweilige Bedingung erfüllt.

| # | Bedingung | Symptom, wenn sie nicht erfüllt ist | Behandlung im Pattern |
|---|---|---|---|
| 1 | Bei `selection=ATIME` kann die Rolle des Archivierungs-Zustandsautomaten die ONTAP-REST-Funktion aufrufen | Schlägt in der Auswahlstufe fehl | Der Rolle wird `lambda:InvokeFunction` zugewiesen |
| 2 | Die ONTAP-REST-Funktion kann mit dem Zertifikat des FSx-for-ONTAP-Verwaltungsendpunkts umgehen. Dieses Zertifikat ist nicht von einer öffentlichen CA signiert | Wird immer die TLS-Prüfung durchgeführt, schlägt es mit `CERTIFICATE_VERIFY_FAILED` fehl | Der Parameter `OntapVerifySsl` (Standard `false`). Solange er `false` ist, werden die ONTAP-Zugangsdaten über eine Verbindung gesendet, die die Gegenseite nicht authentifiziert (der Weg liegt im VPC) |
| 3 | Eine doppelte Wiederherstellungsanfrage wird als laufende Wiederherstellung behandelt. Die doppelte Anfrage ergibt HTTP 409 `RestoreAlreadyInProgress`, und die SDK-Integration von Step Functions gibt sie als `S3.S3Exception` zurück | Ein `Catch` mit `S3.RestoreAlreadyInProgressException` passt nicht, und die Datei schlägt fehl | `S3.S3Exception` wird abgefangen und zum Warten auf den Abschluss geleitet |
| 4 | Die Rolle des Zustandsautomaten kann das Ziel der Protokollzustellung einrichten | Die Bereitstellung scheitert mit `The state machine IAM Role is not authorized to access the Log Destination` | Der Rolle werden `logs:CreateLogDelivery` und weitere zugewiesen |
| 5 | Die Funktionen `delete` und `restore` haben `s3:ListBucket`. Identitäten ohne diese Berechtigung erhalten für `HeadObject` auf einen nicht vorhandenen Schlüssel 403 statt 404 | Wiederholungen nach dem Löschen und `reconcile` scheitern mit 403 | `s3:ListBucket` wird sowohl in IAM als auch in der Access-Point-Richtlinie erlaubt |
| 6 | Ein CloudWatch-Alarm kann an ein mit KMS verschlüsseltes Thema veröffentlichen. Sowohl in der Schlüsselrichtlinie als auch in der Themenrichtlinie ist eine Erlaubnis für `cloudwatch.amazonaws.com` nötig | Die Alarmbenachrichtigung scheitert mit `CloudWatch Alarms is not authorized to perform: SNS:Publish` | In beiden Richtlinien, für den Schlüssel und für das Thema, steht eine Anweisung |
| 7 | Die Rolle des Zustandsautomaten hat `events:PutRule` und weitere, die der Zustand `ecs:runTask.sync` braucht. Auch wenn Fargate nicht genutzt wird (`FargateImageUri` ist leer), wird dies beim Anlegen geprüft, weil die Definition diesen Zustand enthält | Die Bereitstellung scheitert mit `is not authorized to create managed-rule` | Die Berechtigung steht außerhalb der Bedingung `UseFargate` |
| 8 | Beim Access Point einer SVM mit Active-Directory-Beitritt wird für Datenoperationen der AD-Domänencontroller erreicht | Wird der Domänencontroller nicht erreicht, schlagen ab etwa 3 bis 5 Minuten später `ListObjectsV2`, `GetObject` und `PutObject` auf den Access Point nicht mit `AccessDenied`, sondern mit `InvalidBucketState` ("The request is not valid for the current state of the bucket") fehl, und `HeadBucket` liefert abwechselnd Erfolg und `409 Conflict` (ONTAP 9.19.1P4D1, 2 Beobachtungen). Nach dem Zurücksetzen der Regel erholte es sich innerhalb von 5 Minuten. Auf einem anderen Dateisystem (ONTAP 9.19.1P4D3, 2026-12-09, 1 Mal) begannen die Fehler 65 Sekunden nach dem Löschen der Regel, und nach dem Zurücksetzen scheiterten `CopyObject` und `PutObject` noch bis zu etwa 18 Minuten zeitweise | Das Pattern hat dafür keine eigene Behandlung. Erhalten Sie den Weg zum Domänencontroller (Sicherheitsgruppe). Ein erfolgreiches `HeadBucket` ist kein Nachweis der Erreichbarkeit |

### Prüfpunkte vor dem Produktivbetrieb

Die folgende Tabelle enthält die Punkte, die Sie der Reihe nach prüfen, bevor Sie `dryRun=false` auf einem Produktiv-Volume verwenden. Ersetzen Sie Parameternamen, `<stack>`, `<runId>` und Ähnliches in den Befehlen durch die Werte Ihrer Umgebung. Erwartete Werte, bei denen „nicht gemessen“ steht, hat dieses Pattern nicht gemessen. Prüfen Sie sie, bevor Sie fortfahren.

#### Verbindung und Berechtigungen

| Punkt | So prüfen Sie | Erwartetes Ergebnis | Maßnahme bei Fehlschlag |
|---|---|---|---|
| `NetworkOrigin` und Zustand des Access Points | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | `Lifecycle` des Ziel-Access-Points ist `AVAILABLE`, `Vpc` ist `null` (Internet-Ursprung). Bei VPC-Ursprung erreichen die von außerhalb des VPC aufrufenden Lambda-Funktionen und Step Functions ihn nicht (laut AWS-Dokumentation. Ausführung bei diesem Pattern nicht gemessen; Grund: außerhalb des Umfangs) | `NetworkOrigin` lässt sich nach dem Anlegen nicht ändern. Legen Sie einen Access Point mit Internet-Ursprung an und ersetzen Sie `AccessPointAlias` und `AccessPointArn` |
| Dateisystembenutzer des Access Points | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`. `Type` unter `Identity` (`UNIX` oder `WINDOWS`) sowie `Name` unter `UnixUser` oder `WindowsUser` lesen | Ob UNIX root, ein Benutzer außer root oder ein Windows-Benutzer verwendet wird, ist unter [Dateisystembenutzer des Access Points](#dateisystembenutzer-des-access-points) festgelegt. Bei einem Benutzer außer root bleiben nicht löschbare Dateien auf `DELETING` stehen (die Messung mit `pcuser` steht im „Messprotokoll“) | Der Benutzer lässt sich nach dem Anlegen nicht ändern. Den Access Point neu anlegen |
| Ob die Access-Point-Richtlinie andere Identitäten aufhält | Nach dem Anhängen der Richtlinie führen Sie mit einer Rolle desselben Kontos außerhalb dieses Stacks (einer mit `s3:*`) für eine einzelne Testdatei `aws s3api delete-object --bucket <AccessPointAlias> --key <Testschlüssel>` aus (nicht an einer Produktivdatei) | `AccessDenied` (nicht gemessen; Grund: Zeit. Das „Messprotokoll“ reicht nur bis „läuft ohne Richtlinie durch“) | Gelingt es, hält die Richtlinie mit nur Allow andere Identitäten nicht auf. Ergänzen Sie eine `Deny`-Anweisung (`aws:PrincipalArn` mit `ArnNotEquals`) und prüfen Sie erneut, dass es mit der Rolle des Stacks durchläuft und mit einer anderen Rolle `AccessDenied` ergibt |
| Rollen von Freigebenden und Startern sind in IAM getrennt | `aws iam simulate-principal-policy --policy-source-arn <Rolle des Starters> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`, in derselben Form für die Rolle der Freigebenden mit `states:StartExecution` | Der Rolle des Starters wird `states:SendTaskSuccess` nicht erlaubt. Der Rolle der Freigebenden wird `states:StartExecution` nicht erlaubt | Berechtigungen trennen. Lässt es sich nicht trennen, sagen Sie den Freigebenden, dass `approver` und `requestedBy` angegebene Werte sind, und gleichen Sie nachträglich mit `userIdentity` in CloudTrail ab |
| Berechtigung der ONTAP-Zugangsdaten | Der Benutzer im Secret ist kein Administrator, sondern ein Benutzer mit einer REST-Rolle, die nur das Lesen der Dateien des Ziel-Volumes erlaubt (`security login rest-role create -role <Rolle> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`) | Ein Dry Run mit `selection=ATIME` und `maxFiles` 1 läuft durch (das Verhalten mit dieser Rolle wurde nicht gemessen; Grund: Zeit) | Läuft es nicht durch, lesen Sie die abgelehnte API im Protokoll von `ontap_rest` und legen den kleinsten Umfang fest, den Sie der Rolle hinzufügen. Entscheiden Sie sich für einen Administrator-Benutzer, legen Sie den Freigebenden Grund und Umfang dar |
| Zertifikatsprüfung des ONTAP-Verwaltungsendpunkts | Den Wert von `OntapVerifySsl` lesen. Bei `false` die Ziele von `OntapRestSecurityGroup` prüfen | Solange `false` gilt, geht der ausgehende Verkehr nur an Port 443 des ONTAP-Verwaltungsendpunkts und auf Wegen zu AWS-Diensten. Die Konfiguration mit Zertifikatsprüfung (`true`) ist bei der jetzigen Bereitstellung nicht nutzbar (die Funktion liest ein Zertifikat aus der Umgebungsvariablen `ONTAP_CA_CERT_PATH`, aber die Vorlage hat keine Einstellung, die ein Zertifikat übergibt. Nicht gemessen; Grund: technisch nicht begonnen) | Den ausgehenden Verkehr einschränken. Wird die Prüfung gebraucht, bauen Sie eine Änderung ein, die der Funktion das Zertifikat übergibt, und prüfen zuerst, ob es mit dem Zertifikat von FSx for ONTAP durchläuft |
| Erlaubter eingehender Verkehr zum ONTAP-Verwaltungsendpunkt | Mit `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'` die ID ermitteln und prüfen, dass die eingehende Regel der Sicherheitsgruppe der Netzwerkschnittstellen von FSx for ONTAP 443 aus dieser ID enthält | Die eingehende Regel ist vorhanden. Ein Dry Run mit `selection=ATIME` (`maxFiles` 1) läuft durch | Die Regel ergänzen. Solange es mit einer Zeitüberschreitung scheitert, wiederholen Sie nicht weiter (erhöhen Sie nicht die Zahl fehlgeschlagener Authentifizierungen auf ONTAP-Seite) |
| Netzwerkweg | Prüfen Sie wie unter [Netzwerk-Voraussetzungen](#netzwerk-voraussetzungen), was `ontap_rest` und Fargate erreichen. `ontap_rest` darf nicht in einem öffentlichen Subnetz liegen | Ein Dry Run mit `selection=ATIME` und `maxFiles` 1 sowie ein Dry Run mit einer Datei über 5 GiB laufen durch | Den Weg ergänzen (NAT oder VPC-Endpunkt). Eine Lambda in einem öffentlichen Subnetz kommt nicht nach außen |
| Versionierung des Archiv-Buckets | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | Bei `EnableArchiveVersioning=true` `Enabled`, bei `false` (Standard) `Suspended` (2026-12-08, 1 Mal mit `false`). In einem Bucket mit `Suspended` setzt `DeleteObject` eine Löschmarkierung `null`, die keine frühere Version erhält | Sollen sich Signatureinträge und Kopien nach einem Überschreiben oder Löschen wiederherstellen lassen, aktualisieren Sie mit `EnableArchiveVersioning=true` |
| ACL des Elternverzeichnisses für den Ingest (Stil NTFS) | Lesen Sie `icacls \\<DNS-Name der SVM>\<Freigabename>\<Elternverzeichnis>` von Windows aus oder den ONTAP-REST-Endpunkt `/api/protocols/file-security/permissions/<SVM-UUID>/<URL-kodierter Pfad>`. | Der Benutzer des Access Points (oder seine Gruppe) hat einen ACE mit der Berechtigung Modify und Vererbung (`(OI)(CI)`). Der Eigentümer einer aufgenommenen Datei ist der Benutzer des Access Points, und die ACL wird vom Elternverzeichnis geerbt (ONTAP 9.19.1P4D3, 2026-12-09, Arbeitsgruppe und mit AD-Beitritt, je 3 Mal oder öfter). | Scheitert ein Ingest mit `AccessDenied` und legt nichts an, tragen Sie den Benutzer des Access Points in die ACL des Elternverzeichnisses ein. Auf einem Arbeitsgruppen-Server, auf dem `icacls /grant` mit einem Übersetzungsfehler scheitert, schreiben Sie die DACL durch direkte Übergabe der SID ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)). |
| ONTAP-Audit (Stil NTFS) | Lesen Sie `curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/protocols/audit?svm.name=<SVM-Name>&fields=*"` und die SACL des Elternverzeichnisses mit ONTAP REST. | `enabled` ist `true`, `events.file_operations` ist `true`, und `log_path` ist ein Protokoll-Volume an einem Junction-Pfad. Unter einem Elternverzeichnis mit SACL wird `CopyObject` als 4656 (Create Object) mit `Source=HTTP` und nur einer SID aufgezeichnet. Unter einem Elternverzeichnis ohne SACL gibt es 0 Einträge (ONTAP 9.19.1P4D3, 2026-12-09, je 3 Mal oder öfter). | Gibt es keinen Eintrag, prüfen Sie die SACL des Elternverzeichnisses, ob das Audit `enabled` ist und ob das Protokoll geschlossen wurde. Legen Sie das Protokoll-Volume getrennt an ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)). |
| LDAP-UNIX-Benutzer (Stil UNIX. ns-switch und Cache) | `curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/name-services/ldap?svm.name=<SVM-Name>&fields=*"`, `curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/svm/svms/<SVM-UUID>?fields=nsswitch"`, `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | `schema` der LDAP-Konfiguration ist `RFC-2307`, `servers` und `base_dn` zeigen auf Ihren LDAP-Server, und `passwd` und `group` im ns-switch enthalten beide `ldap`. Der Access Point mit dem angegebenen Namen ist `AVAILABLE`. Eigentümer der aufgenommenen Datei sind `uidNumber` und `gidNumber` aus LDAP (ONTAP 9.19.1P4D3, 2026-12-09, 3 Mal oder öfter). Auch bei angehaltenem LDAP liefen die Datenoperationen eines bereits aufgelösten Benutzers 32 Minuten 25 Sekunden weiter (96/96), aber eine Änderung von `uidNumber` wurde nicht übernommen | Bei `FAILED` lesen Sie der Reihe nach Name, LDAP-Konfiguration und ns-switch ([Fehlerbilder lesen, wenn ein LDAP-Access-Point FAILED wird](#fehlerbilder-lesen-wenn-ein-ldap-access-point-failed-wird)). Wenn Sie `uidNumber` ändern, prüfen Sie die Übernahme am Eigentümer der Datei. Mittel, sie zu erzwingen, wurden nicht gemessen |
| Vertrauensrichtlinie bei einer OIDC-Identität als Aufrufer | `aws iam get-role --role-name <Rollenname> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 Ziffern> --name <Name des Access Points>` | Die Bedingungen der Vertrauensrichtlinie sind nur die Standard-Bedingungsschlüssel von IAM für OIDC, etwa `aud` und `sub`. Beim Token eines nicht erlaubten Benutzers ist die Übernahme `AccessDenied` (3/3). Die Access-Point-Richtlinie erlaubt die Rolle namentlich und verweigert alle anderen (2026-12-09, je 3 Mal) | Schreiben Sie Gruppen (etwa `cognito:groups`) in die Bedingung, lehnt `create-role` mit `MalformedPolicyDocument` ab (2 Mal). Schränken Sie mit `sub` ein, oder trennen Sie die App-Clients (Letzteres nicht gemessen. Grund: Zeit). Eine fehlgeschlagene Übernahme blieb im verwendeten Trail aus, trennen Sie daher anhand des Fehlers auf Clientseite |
| NFSv4-Audit-ACE (Stil UNIX) | `curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/protocols/nfs/services/<SVM-UUID>?fields=protocol"`, `nfs4_getfacl <Pfad des Elternverzeichnisses>`, `curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/protocols/audit?svm.name=<SVM-Name>&fields=*"` | `v40_features.acl_enabled` und `v41_features.acl_enabled` sind `true`, das Elternverzeichnis hat den Audit-ACE `U:fdSF:EVERYONE@`, und das Audit ist `enabled`. Der S3-Pfad wird als `4656` (Create Object) und `4663` (Read Object) mit `Source=HTTP` und numerischer uid und gid aufgezeichnet. Unter einem Elternverzeichnis ohne Audit-ACE gibt es 0 Einträge (ONTAP 9.19.1P4D3, 2026-12-09, je 3 Mal) | Aktivieren Sie die NFSv4-ACL, bevor Sie `nfs4_setfacl` verwenden (Standard ist `false`). Bei 0 Einträgen für NFS-Lesen verwerfen Sie zuerst den Seitencache des Clients und lesen dann. Lesen Sie erst, nachdem Sie das Protokoll geschlossen haben ([Schritte: UNIX-Volume mit NFSv4-Audit-ACE auditieren](#schritte-unix-volume-mit-nfsv4-audit-ace-auditieren)) |
| CloudTrail-Datenereignisse (Aufzeichnung des Aufrufers des Ingest) | Führen Sie `aws cloudtrail get-event-selectors --trail-name <Name des Trails>` aus, und prüfen Sie, ob `AWS::S3::AccessPoint` abgedeckt ist. | Die Protokolle im S3-Bucket der Zustellung enthalten `userIdentity` von `CopyObject`, den Zielschlüssel und `x-amz-copy-source`. Die Verzögerung vom Ereignis bis zur Protokolldatei betrug höchstens 457 Sekunden (122 Ereignisse, mit AD-Beitritt) und höchstens 301 Sekunden (36 Ereignisse, Arbeitsgruppe). Der Dateisystembenutzer erscheint nicht. | CloudTrail zeichnet diese Ereignisse erst auf, nachdem Sie sie aktiviert haben, aktivieren Sie sie also vor dem Ingest. Während der Verzögerung bedeutet ein noch nicht eingetroffener Eintrag nicht, dass der Ingest gescheitert ist. |

#### Freigabe, Löschung, Rückholung

| Punkt | So prüfen Sie | Erwartetes Ergebnis | Maßnahme bei Fehlschlag |
|---|---|---|---|
| Eingabe des ersten Laufs | `storageClass` in die Eingabe schreiben. `maxFiles` auf 20 setzen. `dryRun` nicht angeben | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` für das Objekt unter `archiveKey` im Ledger stimmt mit der gewählten Klasse überein | Wurde in eine andere Klasse kopiert, fällt für diese Kopie der Preis der Mindestspeicherdauer an. Löschen Sie sie und wiederholen Sie mit einem neuen `runId` |
| Abonnement der Benachrichtigungs-E-Mails | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | Kein `PendingConfirmation`. Die E-Mail mit der Freigabeanfrage des Dry Runs kommt an. Bei einem Probe-Stack, der keine E-Mails empfangen kann, bleibt `PendingConfirmation` bestehen, und die Freigabe geht mit dem Token im Parameter Store durch (2026-12-08, 1 Mal) | Den Bestätigungslink des Abonnements anklicken. Kommt nichts an, prüfen Sie die Spam-Zuordnung und ob das Ziel ein gemeinsames Ziel ist. Im Produktivbetrieb verwenden Sie ein gemeinsames Ziel, das empfangen kann |
| Einstellung des Alarms für wartende Freigaben | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` ist kleiner als `ApprovalTimeoutHours` (Standard 24 und 72) | Ist `ApprovalAlarmHours` gleich oder größer als `ApprovalTimeoutHours`, schlägt der Alarm nicht an, bis das Warten auf die Freigabe per Zeitüberschreitung endet. Verkleinern Sie `ApprovalAlarmHours` und aktualisieren Sie |
| Ablehnung der Selbstfreigabe | Mit derselben Identität wie der Starter freigeben (`send-task-success`) | `APPROVAL_REFUSED`, und nichts wird `DELETED` | Prüfen, ob `RequireSeparateApprover` `true` ist |
| Änderung während des Wartens auf die Freigabe | Nicht als Dry Run, sondern auf einem Test-Volume eine einzelne Datei vor der Freigabe per NFS umschreiben | Nach der Freigabe bleibt diese Datei als `CHANGED` stehen | `etag` und `size` im Ledger prüfen und das Protokoll der Funktion `delete` lesen |
| `selection=ATIME` nach einem Dry Run | Nach einem Dry Run mit `selection=ATIME` (`olderThanDays` 1 oder mehr) mit derselben Eingabe erneut `selection=ATIME` ausführen. Die Einstellung des Volumes lesen Sie mit `GET /api/private/cli/volume?volume=<Volume-Name>&fields=atime_update,atime_update_period` (ONTAP REST) | Der 2. Lauf wählt 0 Dateien (bei einem Volume mit `atime_update=true` und `atime_update_period=0` in 3 von 3 Fällen. Die atime der gelesenen Dateien wird die aktuelle Zeit). Bis die neue atime in der Dateiliste von ONTAP erscheint, vergeht nach dem Lesen mehr als 7 Sekunden und höchstens 28 Sekunden | Wollen Sie dieselben Kandidaten im Produktivlauf wählen, verwenden Sie `selection=MTIME`. Nach einem Dry Run kann die Auswahl unmittelbar nach dem Zurücksetzen der atime 0 Dateien ergeben, und 2 Beobachtungen sind nicht erklärt (nach 8 und 80 Sekunden wurde gewählt) |
| Durchlauf der Rückholung | Eine kleine Datei löschen und `restore` ausführen. Danach als Kontrolle mit einer Testdatei zurückholen, nachdem derselbe Schlüssel mit anderem Inhalt auf den Access Point geschrieben wurde, und mit einer Testdatei, nachdem die Kopie im Archiv-Bucket gelöscht wurde | `RESTORE_VERIFIED`, und `reapply.sh` sowie `manifests/<runId>-restore-<restoreRunId>-result.json` werden geschrieben. Die Dauer liegt nahe an der Messung für die gewählte Klasse und den `tier` (Abschnitt Rückholung). Gibt es denselben Schlüssel schon, ist der Eintrag `EXISTS`, und die Datei auf dem Volume behält den geschriebenen Inhalt. Fehlt die Kopie, ist der Eintrag `FAILED` (`S3.NoSuchKeyException`), `outcome` ist `COMPLETED_WITH_ERRORS`, und das Ledger bleibt `DELETED` und hat `restoreOutcome=FAILED` und `restoreError` (2026-12-08, je 1 Mal. Der Grund von `EXISTS` stand dabei nur in der Ausgabe der Ausführung) | Die Einstellung der Wartezeit der Rückholung unter [Abfrageintervall der Wiederherstellung](#abfrageintervall-der-wiederherstellung) prüfen. Fehlt die Ergebnisdatei, prüfen Sie, ob der Stack eine Fassung ist, die die Ergebnisdatei schreibt |
| Signaturprüfung und Aufbewahrung des öffentlichen Schlüssels | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing` (in einem Python mit installiertem `boto3` ausführen), `aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | Alle Einträge sind `OK`, und die letzte Zeile lautet `OK    chain head matches the last record (<N> records)`. Auch die `resume`-Runden werden mit ihrem eigenen Manifest verglichen und sind `OK` (am realen System am 2026-12-08 ergab die Fassung vor dem `resume`-Fix für die erste Runde ein `BREAK`, und bei parallelen Freigaben mit wenigen Millisekunden Abstand ergaben sich 3 `BREAK`. Beides wurde behoben. Die behobene Fassung ist nur mit Unit-Tests geprüft). Die Datei mit dem öffentlichen Schlüssel liegt außerhalb des Stacks | `BREAK` bedeutet, dass Ledger oder Eintrag umgeschrieben wurden. Weiter bei „Verdacht auf Offenlegung der Zugangsdaten von Freigebenden oder Startern“ unter [Vorgehen bei Störungen](#vorgehen-bei-störungen) |

#### Überwachung und Stopp

| Punkt | So prüfen Sie | Erwartetes Ergebnis | Maßnahme bei Fehlschlag |
|---|---|---|---|
| Funktionsfähigkeit der Alarme | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`; für einen Alarm `aws cloudwatch set-alarm-state --alarm-name <Alarmname> --state-value ALARM --state-reason drill` | Alle sind `OK` oder `INSUFFICIENT_DATA`. Nach `set-alarm-state` kommt die Benachrichtigungs-E-Mail an (diese Zustandsänderung gilt bis zur nächsten Auswertung). Solange es noch keinen Lauf gab, gibt es allerdings keine Daten | Kommt keine E-Mail an, prüfen Sie das Abonnement des Themas, die Themenrichtlinie und die Schlüsselrichtlinie (`cloudwatch.amazonaws.com`) |
| Funktion von `watchdog` | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <vor 3 Stunden, UTC> --end-time <jetzt, UTC> --period 900 --statistics SampleCount` | Alle 15 Minuten gibt es mindestens einen Datenpunkt | Das Protokoll `/aws/lambda/<stack>-watchdog` und die Zeitplanregel prüfen |
| Übung zum Stoppen | Auf einem Test-Volume nach der Freigabe `aws stepfunctions stop-execution` ausführen und mit `aws stepfunctions list-map-runs --execution-arn <ARN der übergeordneten Ausführung>` den Zustand der untergeordneten Ausführungen lesen | Festhalten, was mit den untergeordneten Ausführungen beim Stoppen der übergeordneten geschieht (nicht gemessen; Grund: Zeit). Einträge mit `APPROVED` bleiben bestehen und werden mit dem `claim` einer anderen Ausführung nicht gelöscht („Messprotokoll“) | Halten die untergeordneten Ausführungen nicht an, nehmen Sie in den Ablauf zusätzlich `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0` auf. Aufheben mit `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| Übung zur Wiederherstellung des Ledgers | In einer Prüfumgebung `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` prüfen und `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time` ausführen | `PointInTimeRecoveryStatus` ist `ENABLED`. Eine Tabelle mit dem neuen Namen entsteht (eine Wiederherstellung ergibt eine neue Tabelle) | Das Vorgehen, die Einträge aus der wiederhergestellten Tabelle in die ursprüngliche zurückzuschreiben, legen Sie in dieser Übung fest. Nach der Prüfung löschen Sie die Tabelle der Prüfumgebung |

#### Kapazität, Zeit, Kosten

| Punkt | So prüfen Sie | Erwartetes Ergebnis | Maßnahme bei Fehlschlag |
|---|---|---|---|
| Gleichzeitige Lambda-Ausführungen | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` beträgt ein Mehrfaches von `MapConcurrency` | Hält `Lambda.TooManyRequestsException` an, werden Einträge `FAILED`. `MapConcurrency` senken oder über Service Quotas eine Erhöhung beantragen |
| `MapConcurrency` | Den Startwert wie unter [Parallelität festlegen](#parallelität-festlegen) bestimmen und während des Laufs `NetworkThroughputUtilization` von FSx for ONTAP sowie die Latenz der Fachanwendungs-Clients beobachten | Maximale Auslastung höchstens 58 %, p99 der Clients höchstens das Doppelte des Werts vor dem Lauf | `MapConcurrency` um 1 senken |
| Abfrageintervall der Rückholung | Zu `RestoreMaxWaitHours` ein `RestorePollMinutes`, das mindestens dem Wert in der Tabelle unter [Abfrageintervall der Wiederherstellung](#abfrageintervall-der-wiederherstellung) entspricht | Mindestens der Wert der Tabelle. Bei einer Fassung mit `Rules` werden unzureichende Paarungen (z. B. 1 Minute und 24 Stunden oder mehr) bereits bei der Aktualisierung abgelehnt (die Auswertung der `Rules` durch CloudFormation selbst ist nicht geprüft. Probieren Sie zuerst die abgelehnte Paarung `1` und `72` und die akzeptierte Paarung `4` und `72` je 1 Mal mit einem Change Set aus). Bei einer Fassung ohne `Rules` gelingt die Aktualisierung, und die erste Rückholung scheitert mit `InvalidConfiguration` (2026-12-08, 1 Mal). Die tatsächliche Zahl der Ereignisse einer Abfrage lesen Sie mit `aws stepfunctions get-execution-history --execution-arn <ARN der untergeordneten Ausführung> --reverse-order --max-items 1 --query 'events[0].id'` nach der 1. und der 2. Abfrage und bilden die Differenz | Ist sie größer als 14, berechnen Sie den kleinsten Wert der Tabelle neu |
| Wartezeit der Wiederherstellung beim Ingest und Gültigkeitsdauer der Freigabe | Nutzt der Ingest eine Wiederherstellung aus S3 Glacier mit `Standard` oder langsamer, schätzen Sie, ob (Dateianzahl ÷ `MapConcurrency`, aufgerundet) × (Dauer der Wiederherstellung + `RestorePollMinutes`) kleiner als `ApprovalValidityHours` ist. Bei `MapConcurrency=1` ist es Dateianzahl × (Dauer der Wiederherstellung + `RestorePollMinutes`) | Die Schätzung ist kürzer als `ApprovalValidityHours`. Zum Vergleich (2026-12-09 bis 2026-12-10, je 1 Lauf): Mit S3 Glacier Flexible Retrieval `Standard` und 5 Dateien bei `MapConcurrency=5` dauerte die Wiederherstellung 3 Stunden 1 Minute bis 3 Stunden 11 Minuten und der gesamte Lauf 3 Stunden 30 Minuten 26 Sekunden (`ApprovalValidityHours=1` ergab 5/5 `APPROVAL_EXPIRED`, 24 ergab 5/5 `INGEST_VERIFIED`). Der serielle Lauf mit `MapConcurrency=1` dauerte 17 Stunden 31 Minuten 14 Sekunden (5/5 `INGEST_VERIFIED` bei 24). Mit S3 Glacier Deep Archive und `ApprovalValidityHours=72` dauerte `Standard` 8 Stunden 30 Minuten 35 Sekunden und `Bulk` 36 Stunden 31 Minuten 36 Sekunden. Die Werte stammen aus 1 Umgebung und sind keine allgemeine Regel | Überschreitet die Schätzung `ApprovalValidityHours`, erhöhen Sie `MapConcurrency` oder verlängern Sie `ApprovalValidityHours`. Aus diesem Grund abgelehnte Dateien erscheinen in `approvalExpired` (die Gebühr der Wiederherstellung ist bereits bezahlt) |
| Umfang und Dauer | Schätzen Sie unter [Umfang und Dauer](#umfang-und-dauer) aus der Dateianzahl die Dauer und die Kosten der Zustandsübergänge | Ein Lauf hat eine Dateianzahl, die die Freigebenden prüfen können, und passt in das vorgesehene Zeitfenster | Mit `prefix` aufteilen, `maxFiles` festlegen und wiederholen |
| Festlegung der Aufbewahrungsdauer | Legen Sie mit den Verantwortlichen für die Aufzeichnungen die Aufbewahrungsdauer für Ledger, `manifests/`, Kopien des Dry Runs und Protokolle fest | Die festgelegte Dauer und die Art des Löschens nach Ablauf sind dokumentiert | Bis zur Festlegung löschen Sie Ledger und `manifests/` nicht |

#### Änderung und Rückbau

| Punkt | So prüfen Sie | Erwartetes Ergebnis | Maßnahme bei Fehlschlag |
|---|---|---|---|
| Change Set vor einer Aktualisierung prüfen | Lesen Sie bei der Bestätigung des Change Sets von `sam deploy` (`confirm_changeset = true`) `aws cloudformation describe-change-set --change-set-name <Name> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"` | Keine Ersetzung von Bucket, Ledger-Tabelle oder KMS-Schlüssel | Bei einer Ersetzung führen Sie es nicht aus. Prüfen Sie [Parameter, die sich nach der Bereitstellung nicht ändern](#parameter-die-sich-nach-der-bereitstellung-nicht-ändern) |
| Parameter, die sich nach der Bereitstellung nicht ändern | [Parameter, die sich nach der Bereitstellung nicht ändern](#parameter-die-sich-nach-der-bereitstellung-nicht-ändern), und keine Ausführung wartet auf eine Freigabe (`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`) | Keine laufenden Ausführungen | Warten Sie das Ende der Ausführungen ab. Wollen Sie stoppen, weiter bei [Vorgehen bei Störungen](#vorgehen-bei-störungen) |
| Wechsel von `ApprovalSigning` | Prüfen Sie vor dem Wechsel mit `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` und im Ledger, dass es keine Einträge mit `APPROVED` oder `INGEST_APPROVED` gibt (beim Ingest auch mit `<IngestStateMachineArn>`) | Keine Ausführung wartet auf Freigabe, und es gibt keine freigegebenen, noch nicht ausgeführten Einträge. Beim Wechsel wird ein neuer Signaturschlüssel angelegt, und alle vor dem Wechsel freigegebenen Ingest-Läufe werden mit `APPROVAL_SIGNATURE_INVALID` abgelehnt (alle 10 Dateien aus 2 Ingest-Läufen, 2026-12-08). Die Ablehnung der Löschung bei der Archivierung ist aus der Implementierung abgeleitet und am realen System nicht beobachtet | Nach dem Wechsel beginnen Sie bei freigegebenen, noch nicht ausgeführten Ingest- und Löschvorgängen wieder mit der Freigabe. Ob sich Einträge von vor dem Wechsel mit dem alten Schlüssel prüfen lassen, wurde nicht geprüft |
| Sichern vor dem Rückbau | Öffentlicher Schlüssel ([Signaturschlüssel speichern](#signaturschlüssel-speichern)), Export des Ledgers, Kopie von `manifests/`, Export des Ausführungsverlaufs von Step Functions (90 Tage nach dem Ende nicht mehr abrufbar) | Die exportierten Dateien liegen außerhalb des Stacks | Sichern Sie zuerst und führen Sie danach `aws cloudformation delete-stack` aus |
| Frist der Lambda-Laufzeit | Die geplante Abkündigung von `python3.13` ist der 2029-06-30 ([Angabe von AWS](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html), geprüft am 2026-12-08. Ein geplanter Termin, der sich ändern kann) | 6 Monate vor der Frist gibt es einen Plan für die Aktualisierung | `Runtime` in `template.yaml` durch eine neuere ersetzen und `tests/` sowie einen Dry Run durchlaufen lassen |
| Wartungsfenster des Dateisystems | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | Es überschneidet sich nicht mit dem Zeitfenster des Laufs (das Verhalten bei einer Überschneidung wurde nicht gemessen; Grund: lässt sich nicht gezielt herbeiführen) | Das Zeitfenster verschieben |
| Entfernen eines Volumes mit aktiviertem ONTAP-Audit | Löschen Sie vor dem Entfernen die Audit-Konfiguration mit `curl -sk --user fsxadmin -X DELETE "https://<Verwaltungsendpunkt>/api/protocols/audit/<SVM-UUID>"`, und prüfen Sie, dass `GET /api/protocols/audit?svm.name=<SVM-Name>` nichts zurückgibt. | Die Audit-Konfiguration ist weg, und Sie können das Protokoll-Volume und die SVM löschen (ONTAP 9.19.1P4D3, 2026-12-09, 1 Mal). | Blieb die Konfiguration bestehen, wurde das Löschen des Protokoll-Volumes nach 30 Minuten Wartezeit nicht abgeschlossen (`Cannot delete the volume because it is configured to hold audit logs`), und das Löschen der SVM stoppte mit `BadRequest`. Unmittelbar nach dem Löschen lieferte ONTAP 500 mit „Final consolidation is in progress“, und der zweite Versuch gelang. |

Wenn die Zeilen für die Archivierung bestanden sind, gehen Sie zu [Produktiver Lauf](#produktiver-lauf).

### Vorgehen bei Störungen

Wenn eine Benachrichtigung eintrifft, grenzen Sie zuerst anhand der Spalte „Erwartbares Ergebnis“ die Ursache ein und gehen dann zur Spalte „Maßnahme“. Ein Alarm kehrt nach etwa 5 Minuten wieder auf `OK` zurück, nach den Metriken, die am Ende eines Laufs ausgegeben werden. Auch wenn er wieder `OK` ist, hat sich der Zustand der Dateien nicht geändert. Die Liste der Alarme steht unter „Measurement Method“ in „Success Metrics“.

| Symptom oder Alarm | So prüfen Sie | Erwartbares Ergebnis | Maßnahme |
|---|---|---|---|
| Benachrichtigung über einen fehlgeschlagenen Lauf (`ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm`, E-Mail der EventBridge-Regel für Fehlschläge) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`, `aws stepfunctions get-execution-history --execution-arn <ARN der Ausführung> --reverse-order --max-items 20` | `error` und `cause` des abschließenden `ExecutionFailed`. Bei einem Lauf, der vor der Freigabe fehlschlug, wurde nichts gelöscht | Eingabefehler (bereits verwendeter `runId`, `dryRun` als Zeichenfolge) korrigieren und mit einem neuen `runId` ausführen. Bei Berechtigungsfehlern das Protokoll `/aws/lambda/<stack>-<Funktionsname>` von `delete` und anderen Funktionen lesen. Ist er nach der Freigabe fehlgeschlagen, weiter bei der Zeile „Hängende Löschung“ |
| Alarm für wartende Freigaben (`ApprovalPendingAlarm`, `WatchdogHeartbeatAlarm`) | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`, `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | Der wartende `runId` und seine verstrichene Zeit. Steht das Abonnement auf `PendingConfirmation`, ist die E-Mail nicht angekommen | Den Freigebenden informieren. Wird nicht freigegeben, ablehnen (`aws stepfunctions send-task-failure`) oder das Ende per `ApprovalTimeoutHours` abwarten. In beiden Fällen wird nichts gelöscht. Bei `WatchdogHeartbeatAlarm` das Protokoll `/aws/lambda/<stack>-watchdog` und die Zeitplanregel prüfen |
| Hängende Löschung (`FilesStuckDeletingAlarm`) | Mit der Ledger-Abfrage (die Ledger-Abfrage unter „Wiederaufnahme einer unterbrochenen Löschung“) die übrig gebliebenen Einträge mit `DELETING` und `APPROVED` lesen | Die übrig gebliebenen Schlüssel und `status`. `stuckDeleting` und `notDeleted` im Ergebnis-JSON | Starten Sie den Zustandsautomaten der Archivierung mit demselben `runId` und `"resume": true` („Wiederaufnahme einer unterbrochenen Löschung“). `reconcile` räumt auf, und für die übrig gebliebenen Dateien wird erneut eine Freigabe verlangt |
| Beim Ingest nicht kopierte Einträge (`IngestFailedAlarm`, `IngestNotCopiedAlarm`) | `approvalExpired` und `notCopied` im Ergebnis-JSON des Ingest (`manifests/<runId>-result.json`) sowie `reason` der Einträge mit `FAILED` im Ledger | Einträge mit abgelaufener Freigabe erscheinen in `approvalExpired`, und `notCopiedReason` im Ledger ist `APPROVAL_EXPIRED`. Einträge mit nicht passender Signatur haben das Ergebnis `NOT_APPROVED` (`reason` ist `APPROVAL_SIGNATURE_INVALID`) und stehen in `notCopied` des Ergebnisses. Das Ledger bleibt `INGEST_APPROVED`, und es wird kein Grund angefügt. Es wurde nichts gelöscht | Bei abgelaufener Freigabe `ApprovalValidityHours` erhöhen oder den `tier` des Ingest auf `Standard` setzen und den Ingest wiederholen (die Gebühr der Wiederherstellung ist bereits bezahlt). Bei `FAILED` `reason` im Ledger und das Protokoll der Funktion `ingest` lesen |
| Abweichende Kopie (`FilesMismatchAlarm`) | Im Ledger die Einträge mit `MISMATCH` lesen und mit `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED` die Prüfsumme der Kopie lesen | Die Originaldatei ist nicht gelöscht (`MISMATCH` wird vom Löschen ausgenommen). Der Wert im Ledger und der im Bucket unterscheiden sich | Derselbe `runId` lässt sich nicht verwenden. Ursache (Umschreiben, fehlgeschlagene Übertragung) untersuchen und mit einem neuen `runId` wiederholen. Eine abweichende Kopie löschen Sie erst nach Prüfung der Mindestspeicherdauer |
| Abweichung bei der Rückholung (`RestoreMismatchAlarm`) | Im Ledger die Einträge mit `RESTORE_MISMATCH` lesen | Die Kopie auf dem Access Point stimmt nicht mit dem Ledger überein | Prüfen, dass die Kopie im Archiv-Bucket korrekt ist, und die Rückholung mit `"retryMismatched": true` ausführen (die abweichende Kopie auf dem Access Point wird überschrieben) |
| Fehlgeschlagene Einträge (`FilesFailedAlarm`) | Im Ledger die Einträge mit `FAILED` lesen sowie `reason` im Ledger und das Protokoll der betreffenden Funktion | Die fehlgeschlagene Stufe (Kopieren, Hash-Berechnung, Löschen) und der Grund. Bei Drosselung `Lambda.TooManyRequestsException` | Bei Drosselung `MapConcurrency` senken. Bei Berechtigungen Identität und Aktion des `AccessDenied` prüfen. Wiederholen mit einem neuen `runId` |
| Die Rückholung endet nicht | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`, `restoreOutcome` im Ledger | `ongoing-request="true"` heißt, die Wiederherstellung läuft. `RESTORE_TIMEOUT` heißt, `RestoreMaxWaitHours` wurde überschritten | Die Wartezeit der Wiederherstellung hängt von Klasse und `tier` ab (Messungen im Abschnitt Rückholung). Überschrittene Einträge holen Sie durch erneutes Ausführen der Rückholung zurück (eine doppelte Wiederherstellungsanfrage wird als laufend behandelt) |
| Verdacht auf fehlerhafte Archivierung (unbeabsichtigte Dateien gewählt; noch nicht freigegeben) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | Eine Ausführung wartet auf die Freigabe. Die Dateien sind nicht gelöscht | Nicht freigeben, sondern ablehnen (`send-task-failure`). Für die Kopien fällt der Preis der Mindestspeicherdauer weiter an, prüfen Sie sie also vor dem Löschen |
| Verdacht auf fehlerhafte Löschung (nach der Freigabe fehlen Dateien) | `aws stepfunctions stop-execution --execution-arn <ARN der übergeordneten Ausführung> --cause "<Grund>"`, `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. Im Ledger die Einträge mit `DELETED` lesen | Nach dem Stoppen werden neue Aufrufe der Löschung abgelehnt (wie die untergeordneten Ausführungen anhalten, wurde nicht gemessen; Grund: Zeit. Prüfen Sie es in der Übung zum Stoppen). Für die fehlenden Einträge gibt es eine Kopie im Archiv-Bucket | Mit dem Zustandsautomaten „restore“ zurückholen. Die Wartezeiten sind Werte aus je 1 Messung: bei S3 Glacier Flexible Retrieval `Standard` 3 Stunden 10 Minuten, `Bulk` 5 Stunden 28 Minuten, bei S3 Glacier Deep Archive etwa 8 Stunden 21 Minuten (erste Datei). Ist die Ursache bestätigt, heben Sie den Stopp mit `aws lambda delete-function-concurrency --function-name <stack>-delete` auf |
| Verdacht auf Offenlegung der Zugangsdaten von Freigebenden oder Startern | `userIdentity` von `SendTaskSuccess` (Verwaltungsereignis) und `DeleteObject` (Datenereignis) in CloudTrail mit `approvedBy` im Ledger abgleichen. `python3 tools/verify_approval_chain.py ...` ausführen | Die Freigabeeinträge und CloudTrail stimmen überein. `BREAK` bedeutet, dass Ledger oder Eintrag umgeschrieben wurden | Der verdächtigen Rolle in IAM die Berechtigungen entziehen und mit `aws ssm delete-parameter --name /<stack>/approvals/<runId>` das wartende Token löschen (der Lauf endet per Zeitüberschreitung, und nichts wird gelöscht). Ledger und `manifests/` sichern (siehe nächste Zeile) |
| Beschädigung oder Verlust des Ledgers | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED` und der wiederherstellbare Bereich (`EarliestRestorableDateTime`, `LatestRestorableDateTime`). Ohne Angabe von `RecoveryPeriodInDays` ist der wiederherstellbare Zeitraum standardmäßig die letzten 35 Tage. Die Vorlage gibt ihn nicht an ([Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html), geprüft am 2026-12-08) | Mit `aws dynamodb restore-table-to-point-in-time` in eine Tabelle mit neuem Namen wiederherstellen. Das Zurückschreiben in die ursprüngliche Tabelle folgt dem in der Übung zur Wiederherstellung des Ledgers festgelegten Vorgehen. Starten Sie während der Wiederherstellung keine neuen Läufe |
| ONTAP REST ist nicht erreichbar, die Authentifizierung schlägt fehl | Protokoll `/aws/lambda/<stack>-ontap-rest`, ausgehender Verkehr von `OntapRestSecurityGroup` und eingehender Verkehr auf FSx-for-ONTAP-Seite | Scheitert es mit einer Zeitüberschreitung, liegt die Ursache im Netzwerkweg von der Funktion `ontap_rest` zum ONTAP-Verwaltungsendpunkt (Sicherheitsgruppe, Routen des Subnetzes). Schlägt die Authentifizierung fehl, weicht der Wert im Secret vom Passwort des ONTAP-Verwaltungsbenutzers ab | Häufen Sie keine fehlgeschlagenen Authentifizierungen an (ein ONTAP-Verwaltungsbenutzer kann nach wiederholten Fehlschlägen gesperrt werden; die Anzahl prüfen Sie in der ONTAP-Dokumentation). Korrigieren Sie den Wert und führen Sie danach mit `maxFiles` 1 erneut aus |
| Eine Fargate-Aufgabe endet nicht oder schlägt fehl | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`, Protokoll `/ecs/<stack>-archive-task` | Überschreitet die Aufgabe `FargateTimeoutSeconds` (Standard 7.200 Sekunden), stoppt sie mit `States.Timeout`, und nach einer Wiederholung wird der Eintrag `FAILED` | Abruf des Images (ECR), Netzwerkweg und Speichermangel (Protokoll) prüfen. Nach der Korrektur mit einem neuen `runId` wiederholen |
| Operationen auf den Access Point scheitern mit `InvalidBucketState` (SVM mit AD-Beitritt) | Nr. 8 unter [Voraussetzungen für Bereitstellung und Betrieb](#voraussetzungen-für-bereitstellung-und-betrieb) | Fehlende Erreichbarkeit der Domänencontroller (gemessenes Symptom). In einer Messung auf einem anderen Dateisystem begannen die Fehler 65 Sekunden nach dem Löschen der Regel und hielten bis etwa 18 Minuten nach dem Zurücksetzen an | Die Regeln der Sicherheitsgruppe zurücksetzen. Ein erfolgreiches `HeadBucket` ist kein Nachweis der Erreichbarkeit |
| Eine Archivkopie (`CopyArchive`, `CopySecond` oder die mehrteilige Kopie über Fargate) scheitert mit `AccessDenied`, und im Archiv-Bucket wird nichts angelegt (am 2026-12-21 in einer anderen Umgebung beobachtet, mit einem Access Point als Kopierquelle) | Prüfen Sie in den CloudTrail-Datenereignissen, ob in derselben Sekunde wie das fehlgeschlagene `CopyObject` ein `GetObject` mit `userIdentity.invokedBy` von `AWS Internal` und dem Ergebnis 403 vorliegt. Prüfen Sie bei einem Volume im Stil NTFS, ob das ONTAP-Audit einen Eintrag zu dieser Kopie enthält. | Ist das interne `GetObject` 403 und enthält das ONTAP-Audit keinen Eintrag, erfolgte die Ablehnung, bevor die Anfrage ONTAP erreichte. In der Beobachtung vom 2026-12-21 (`ap-northeast-1`, ein Dateisystem der ersten Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D3, 9 Bedingungen, je 1 Mal, alle 403) änderte der Wechsel der IAM-Rolle, der Access-Point-Richtlinie oder der ACL des Elternverzeichnisses das Ergebnis nicht. Eine Kopie von einem Bucket auf einen Access Point und eine Kopie innerhalb desselben Access Points gelangen. In diesem Repository wurde es mit dem `copyObject` von Step Functions nicht nachgestellt. | Die Ursache ist nicht ermittelt. Das Lesen mit `GetObject` vom Access Point und das Schreiben mit `PutObject` in den Bucket (bei großen Dateien mehrteilig) gelang am selben Tag (SHA-256 stimmte überein, 2 Dateien). Die Daten laufen über den Client, prüfen Sie daher Laufzeit und Bandbreite für die Lambda-Funktion oder Fargate-Aufgabe dieses Patterns. Die ausführliche Aufzeichnung (auf Japanisch): [Aufzeichnung zur serverseitigen Kopie von einem Access Point, die 403 lieferte](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md). |
| Ein Ingest scheitert mit `AccessDenied`, und am Ziel wird nichts angelegt (Stil NTFS) | Lesen Sie die ACL des Ziel-Elternverzeichnisses mit `icacls` oder ONTAP REST. Lesen Sie den `errorCode` von `CopyObject` in CloudTrail. | Die ACL des Elternverzeichnisses enthält weder den Benutzer des Access Points noch seine Gruppe (6 von 6 Läufen auf dem Arbeitsgruppen-Server und 7 von 7 auf der SVM mit AD-Beitritt wurden abgelehnt). Die implizit angelegten Verzeichnisse werden ebenfalls nicht angelegt. | Fügen Sie den Benutzer des Access Points (oder seine Gruppe) mit der Berechtigung Modify zur ACL des Elternverzeichnisses hinzu, und nehmen Sie erneut auf. Das Verfahren steht unter [Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden). |
| Das ONTAP-Audit enthält keinen Eintrag zum Ingest (Stil NTFS) | Lesen Sie die Audit-Einstellungen (`enabled`, `events.file_operations`, `log_path`) zurück, und lesen Sie die SACL des Elternverzeichnisses. Schließen Sie das Protokoll, und lesen Sie dann die Protokolldatei. | Unter einem Elternverzeichnis ohne SACL gab es 0 Einträge. Der S3-Pfad wird mit `Source=HTTP` und nur einer SID aufgezeichnet, und `CopyObject` und `PutObject` haben dieselbe Form. | Setzen Sie eine SACL auf das Elternverzeichnis. Den aufrufenden IAM-Principal prüfen Sie mit CloudTrail-Datenereignissen. |
| Access Point mit einem LDAP-UNIX-Benutzer ist `FAILED` (Stil UNIX) | `aws fsx describe-s3-access-point-attachments --names <Name> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`, `curl -sk --user fsxadmin "https://<Verwaltungsendpunkt>/api/svm/svms/<SVM-UUID>?fields=nsswitch"` | Etwa 40 Sekunden nach dem Anlegen `FAILED`, `Message` ist `Failed to lookup the provided user in ONTAP.`. `OntapError` ist bei jedem `FAILED` leer | Prüfen Sie, ob der Name in LDAP existiert, die LDAP-Konfiguration und `ldap` in `passwd` und `group` des ns-switch. Nach der Korrektur löschen Sie den `FAILED`-Access-Point mit `aws fsx detach-and-delete-s3-access-point --name <Name>` und legen ihn neu an |
| LDAP-Server angehalten (Stil UNIX) | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`, Erreichbarkeit von Port 389 des LDAP-Servers | Der Access Point eines bereits aufgelösten Benutzers bleibt `AVAILABLE`, und `CopyObject` und `PutObject` laufen weiter (96/96 in 32 Minuten 25 Sekunden, 150/150 in 6 Stunden). Das Anlegen mit einem nie aufgelösten Namen ist `FAILED` | Stellen Sie LDAP wieder her. Legen Sie während des Stopps keinen Access Point mit einem neuen Namen an. `MISCONFIGURED` trat bei Stopps von 32 Minuten 25 Sekunden und 6 Stunden nicht auf, Ausfälle über 6 Stunden wurden nicht gemessen |
| Die Rolle einer OIDC-Identität lässt sich nicht übernehmen, oder der Access Point liefert `AccessDenied` | Fehler auf Clientseite, `aws iam get-role --role-name <Rollenname> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 Ziffern> --name <Name des Access Points>`, `errorMessage` in CloudTrail | Eine fehlgeschlagene Übernahme ist `Not authorized to perform sts:AssumeRoleWithWebIdentity` (3/3). Die Ablehnung am Access Point ist `with an explicit deny in a resource-based policy` (3/3). Die fehlgeschlagene Übernahme erschien nicht im verwendeten Trail | Bei einer fehlgeschlagenen Übernahme vergleichen Sie `aud` und `sub` der Vertrauensrichtlinie mit den Werten des Tokens. Bei einer Ablehnung am Access Point lesen Sie, ob die Rolle in `aws:PrincipalArn` der Richtlinie steht |
| Sicherung der Nachweise (nach einem Vorfall) | Ergebnis der Ledger-Abfrage, Kopie von `manifests/`, Export von `aws stepfunctions get-execution-history`, `aws cloudwatch describe-alarm-history --alarm-name <Alarmname> --history-item-type StateUpdate`, Protokolle der Funktionen | Die exportierten Dateien liegen außerhalb des Stacks. Der Verlauf von Step Functions ist 90 Tage nach dem Ende nicht mehr abrufbar, der Verlauf der Alarme nach 30 Tagen | Vor dem Löschen des Stacks oder einer Änderung der Aufbewahrungsdauer der Protokolle |

### Wiederaufnahme einer unterbrochenen Löschung

Mitten in einer Löschung kann eine Lambda-Funktion anhalten oder die Wiederholungen können erschöpft sein, sodass im Ledger `DELETING` oder `APPROVED` übrig bleibt. Auch wenn der Alarm wieder auf `OK` steht, ändert sich der Zustand der Dateien nicht. Nach einer Benachrichtigung prüfen Sie mit dem folgenden Befehl, ob im Ledger dieses `runId` noch `DELETING` oder `APPROVED` stehen (`status` und `key` sind reservierte Wörter von DynamoDB und werden im Ausdruck durch `#s` und `#k` ersetzt). Ersetzen Sie die Werte von `:a` und `:b`, können Sie auch Einträge wie `FAILED` suchen.

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

Ob etwas übrig ist, erkennen Sie auch an `COMPLETED_WITH_ERRORS`, `stuckDeleting` und `notDeleted` im Ergebnis sowie an `FilesStuckDeletingAlarm`. Starten Sie den Zustandsautomaten der Archivierung mit demselben `runId` und `"resume": true`, räumt `reconcile` wie folgt auf und verlangt für die übrig gebliebenen Dateien erneut eine Freigabe.

| Ledger | Access Point | Ergebnis der Bereinigung |
|---|---|---|
| `DELETING` | Die Datei ist nicht vorhanden | `DELETED` (die Löschung war bereits erfolgt. `reconciled: true`) |
| `DELETING`, `APPROVED` | Die Datei ist vorhanden, und ETag und Größe stimmen mit dem Ledger überein | Zurück auf `VERIFIED`. Zum Löschen ist eine neue Freigabe nötig |
| `DELETING`, `APPROVED` | Die Datei ist vorhanden und weicht vom Ledger ab | `CHANGED` |
| Beide | Die Ausführung, zu der der Eintrag gehört, läuft noch | Nicht anfassen |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

Auch bei `ApprovalSigning=true` (Standard) können Sie mit demselben `runId` `"resume": true` verwenden. Die Freigabe eines `resume` überschreibt den ersten Signatureintrag (`manifests/<runId>-approval-signed.json`) nicht, sondern wird als Eintrag der nächsten Runde unter `manifests/<runId>/resume-<n>-approval-signed.json` (`n` ab 2) angehängt. Die früheren Einträge bleiben erhalten und setzen dieselbe Signaturkette fort. Für denselben `runId` sind bis zu 50 Freigaben möglich. Wird das überschritten, wählen Sie mit einem neuen `runId` neu aus.

Die wieder aufgenommene Runde ist Gegenstand einer neuen Freigabe. Ihr Manifest überschreibt das `manifests/<runId>.json` der ersten Runde nicht, sondern wird unter `manifests/<runId>/resume-<n>.json` geschrieben (die Liste der Einträge steht in `resume-<n>-items.json`). Das Manifest, das die erste Freigabe signiert hat, ändert sich nicht. Was die neue Freigabe betrifft, prüfen Sie, indem Sie `manifests/<runId>/resume-<n>.json` öffnen. Die Benachrichtigung zur Freigabeanfrage nennt mit `Manifest: s3://.../<manifestKey>` den Schlüssel dieser Runde. `tools/verify_approval_chain.py` vergleicht jeden Eintrag mit dem Manifest, auf das sein `manifestKey` zeigt. Ohne Signatur der Freigabe (`ApprovalSigning=false`) gibt es keinen zu schützenden Eintrag, die Runde bleibt 1, und das Manifest wird wie bisher überschrieben.

Der geprüfte Umfang: Ein `resume` mit Signatur (2026-12-08, 15 Dateien, `MapConcurrency=1`) lief am realen System durch. Nachdem 2 Dateien gelöscht waren, wurde die Ausführung gestoppt und mit demselben `runId` und `"resume": true` gestartet. Dabei setzte `reconcile` die übrigen 13 Einträge auf `VERIFIED` zurück, der neue Freigabeeintrag `manifests/a4/resume-2-approval-signed.json` (13 Einträge) wurde geschrieben, und alle 15 Einträge wurden `DELETED` (1 Mal). Diese Fassung überschrieb `manifests/<runId>.json` mit dem Manifest der 13 Einträge, daher meldete das Audit-Werkzeug für den Eintrag der ersten Runde ein `BREAK` mit `manifest differs from manifestSha256` (Exit-Code 1. Die Verkettung und der Anfang der Kette stimmten überein). Um das zu beheben, wurden die Manifeste je Runde getrennt. Die Änderung zu Manifesten je Runde ist nur mit Unit-Tests (moto) geprüft, nicht am realen System.

Müssen Sie etwas zurückholen, das auf `DELETING` stehen geblieben ist, holt der Zustandsautomat der Rückholung es aus der Kopie im Archiv-Bucket zurück.

### Attribute neu setzen

Am Ende der Rückholung wird `manifests/<runId>-reapply.sh` geschrieben. Ziel sind nur Dateien mit `RESTORE_VERIFIED`. Die zurückgeholte Datei hat den Eigentümer 0:1 (bei NFSv3 gesehen; bei NFSv4.x 0:2), den Modus 644 und als Änderungszeit den Zeitpunkt der Rückholung; die ursprünglichen Werte setzen Sie daher neu. Das Skript führen Sie als root auf einem Host aus, der das Volume per NFS eingehängt hat.

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

Das Skript enthält nur `chown`, `chmod` und `touch -d`, prüft die Werte aus dem Ledger auf ein strenges Format, und die Schlüssel werden per Shell-Quoting zu einem Wort. Werte, die nicht zum Format passen, werden zu Kommentaren und nicht ausgeführt. Das Setzen von Eigentümer, Gruppe, Modus und Änderungszeit über die ONTAP-REST-API wurde nicht ausprobiert und ist daher nicht enthalten.

- Prüfen Sie vor der Ausführung `superuser` in der Regel der Export-Richtlinie, die auf diesen Host passt. Der Standard von `-superuser` in einer ONTAP-Export-Richtlinienregel ist `none`, und bei `none` wird eine Anfrage mit uid 0 dem anonymen Benutzer zugeordnet, sodass `chown` fehlschlägt ([vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html), geprüft am 2026-12-08). Verbinden Sie sich per SSH mit dem Verwaltungsendpunkt der SVM und führen Sie `vserver export-policy rule show -policyname <Richtlinienname> -fields clientmatch,rorule,rwrule,superuser` aus. Die Werte der Export-Richtlinie in der geprüften Umgebung sind nicht festgehalten
- Bei einem Volume im NTFS-Stil kommen die ursprünglichen ACLs und der Eigentümer nicht zurück. `reapply.sh` behandelt nur POSIX uid, gid, mode und mtime. Machen Sie einen Windows-Benutzer zum Benutzer des Access Points, ist dieser Benutzer der Eigentümer der zurückgeholten Datei, und die ACL bestand aus einer einzigen geerbten Zeile (Everyone, Vollzugriff) (Messung mit `PutObject`. ONTAP 9.19.1P4D1, 2026-11-30, [Notiz](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md) des Playbooks). Beim `CopyObject` eines Ingest war der Eigentümer der Benutzer des Access Points, und die ACL wurde vom Ziel-Elternverzeichnis geerbt (ONTAP 9.19.1P4D3, 2026-12-09, Arbeitsgruppe und mit AD-Beitritt, je 3 Mal oder öfter; [Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden)). Es gibt keine Aufzeichnung, bei der die ACL nach einer Rückholung mit dem `CopyObject` des Zustandsautomaten `restore` gelesen wurde. Ist der ursprüngliche Zugriff eine Anforderung der Migration, braucht es nach der Rückholung eine eigene Arbeit zum erneuten Setzen der ACLs
- Ein NFS-Client, der den Namen einer Datei vor der Rückholung einmal nachgeschlagen und „nicht vorhanden“ erhalten hat, sieht diese Datei nach der Rückholung noch etwa 30 Sekunden lang möglicherweise nicht (29,6 bis 29,9 Sekunden bei NFSv3, v4.0 und v4.1 mit Standard-Mount, je 5 Messungen. Notiz des Playbooks)

### Aktualisieren, Abbauen, Neu aufbauen

| Vorgang | Was bleibt | Was verschwindet | Vorgehen |
|---|---|---|---|
| Eine Aktualisierung ist fehlgeschlagen (`sam deploy`) | Der Zustand vor der Aktualisierung (der Standard in `samconfig.toml.example` ist `disable_rollback = false`) | Ressourcen, die die Aktualisierung begonnen hatte anzulegen | Lesen Sie mit `aws cloudformation describe-stack-events --stack-name <stack>` den Grund, korrigieren Sie die Parameter und führen Sie es erneut aus. Aktualisieren Sie nicht, solange eine Ausführung auf eine Freigabe wartet |
| Den Stack löschen | Archiv-Bucket, Ledger-Tabelle und Signaturschlüssel (alle `Retain`) | Lambda-Funktionen, Zustandsautomaten, Alarme, Benachrichtigungsthema, Protokollgruppen, die KMS-Schlüssel für Benachrichtigungen und für Task-Token (nach 7 Tagen Wartezeit auf die Löschung) und der Alias des Signaturschlüssels | Sichern Sie vor dem Löschen den öffentlichen Schlüssel des Signaturschlüssels, exportieren Sie Protokolle und Ledger und prüfen Sie, dass keine Ausführung läuft. Das Sichern vor dem Rückbau steht unter „Änderung und Rückbau“ in „Prüfpunkte vor dem Produktivbetrieb“ |
| Mit demselben Stack-Namen neu aufbauen | Die Ledger-Tabelle `<stack>-ledger` und der Archiv-Bucket | Nichts | Der Name der Ledger-Tabelle kollidiert mit der verbliebenen, sodass das Anlegen fehlschlagen dürfte (aus dem festen Namen und `Retain` gelesen, nicht durch Neuaufbau geprüft). Bis Sie entscheiden, das Ledger zu übernehmen, bauen Sie mit einem anderen Stack-Namen auf. Das alte Ledger lassen Sie zum Lesen bestehen, um Dateien des alten Stacks zurückzuholen |

Passt ein mit einer älteren Version der Vorlage eingetragener Wert nicht zu den Einschränkungen der neuen Version, scheitert die Aktualisierung vor der Bereitstellung. Beispiele: `ArchiveBucketKmsKeyArn` ist der ARN eines Alias (ein Wert, der zur Laufzeit nicht zur IAM-Anweisung passte und abgelehnt wurde), `ArchivePrefix` endet nicht auf `/`, `VpcId` ist leer, während die 3 ONTAP-REST-Werte oder `FargateImageUri` gesetzt sind, `SecondCopyBucketName` ist derselbe wie `ArchiveBucketName`, und außerdem: `FargateImageUri` ist eine Referenz ohne Tag und Digest, `AuditPrincipalArn` ist der ARN des Konto-Roots oder einer Sitzung, `ArchivePrefix` enthält Leerzeichen oder Nicht-ASCII-Zeichen wie Japanisch, und die Kombination von `FargateCpu` und `FargateMemory` passt nicht. Lesen Sie vor der Aktualisierung mit `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"` die aktuellen Werte und gleichen Sie sie mit der Spalte „Einschränkung“ der Parametertabellen ab.

Wenn Sie die Version dieses Patterns erhöhen, spielen Sie Vorlage und Funktionscode in derselben Aktualisierung ein. Nur eines von beiden führt dazu, dass beim Löschen alle Einträge `NOT_VERIFIED` werden und beim signierten Ingest alle `NOT_APPROVED` (beides fällt auf die Seite „nicht löschen, nicht kopieren“). Ist `version` im Signatureintrag nicht `1`, lehnen `delete` und `ingest` mit `unsupported payload version` ab. Aktualisieren Sie, wenn keine Ausführung läuft.

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### Parameter, die sich nach der Bereitstellung nicht ändern

| Parameter | Was bei einer Änderung geschieht | Wann eine Änderung zulässig ist |
|---|---|---|
| `ArchiveBucketName`, `ArchivePrefix` | Nur der Bucket oder das Präfix mit dem neuen Wert wird in der IAM der Rückholung erlaubt, und mit dem alten Wert kopierte Einträge lassen sich nicht mehr zurückholen. Ändern Sie nach der Freigabe, wird auch das Löschen noch nicht gelöschter Einträge mit `NOT_VERIFIED` abgelehnt (weil die Prüfung unmittelbar vor dem Löschen Bucket und Schlüssel aus der aktuellen Einstellung zusammensetzt). Ändern Sie den Bucket-Namen, wird ein neuer Bucket angelegt, und der ursprüngliche bleibt bestehen (`UpdateReplacePolicy: Retain`) | Nicht ändern. Brauchen Sie einen anderen Ort, legen Sie einen Stack mit anderem Stack-Namen an und lassen den ursprünglichen Stack für die Rückholung bestehen |
| `AccessPointAlias`, `AccessPointArn` | Umgebungsvariablen der Funktionen und IAM werden ersetzt. Eine auf Freigabe wartende Ausführung versucht, auf dem neuen Access Point zu löschen | Wenn keine Ausführung läuft und keine Freigabe wartet |
| `ApprovalSigning` | `true` → `false`: Die Signaturprüfung vor dem Löschen entfällt. `false` → `true`: Einträge mit `APPROVED` ohne Signatureintrag werden nicht gelöscht (`NOT_APPROVED`). Der Signaturschlüssel bleibt in beiden Fällen bestehen. Bei `false` → `true` wird ein neuer Schlüssel angelegt, und beim Wechsel `true` → `false` → `true` werden alle vor dem Wechsel freigegebenen Einträge mit `APPROVAL_SIGNATURE_INVALID` abgelehnt (beobachtet bei allen 10 Dateien aus 2 Ingest-Läufen, 2026-12-08. Die Löschung bei der Archivierung ist aus der Implementierung abgeleitet) | Wenn keine Ausführung läuft und keine Einträge mit `APPROVED` und `INGEST_APPROVED` vorhanden sind. Nach dem Wechsel beginnen Sie bei freigegebenen, noch nicht ausgeführten Ingest- und Löschvorgängen wieder mit der Freigabe |
| `RequireSeparateApprover` | Mit `false` entfällt der Vergleich von Starter und Freigebendem | Wenn die Änderung von einer anderen Person freigegeben wurde |
| `ApprovalTimeoutHours` | `watchdog` löscht Token, die älter sind als der neue Wert plus 1 Stunde. Senken Sie den Wert, verschwinden die Token wartender Ausführungen zuerst | Wenn keine Ausführung auf eine Freigabe wartet |
| `ApprovalValidityHours` | Ab dem nächsten Aufruf von `delete` wird mit der neuen Gültigkeitsdauer beurteilt | Wenn keine Einträge mit `APPROVED` übrig sind |
| `RestorePollMinutes`, `RestoreMaxWaitHours`, `MapConcurrency` | Wirkt ab neu gestarteten Ausführungen (die Werte gehen beim Start der Ausführung in den Plan ein) | Frei. Jedoch im Bereich unter „Abfrageintervall der Wiederherstellung“ |
| `ExcludePatterns`, `ExcludePrefixes` | Wirkt ab neuen Ausführungen. Leer lassen entfernt den Standardschutz | Nicht leer lassen |
| `IngestSourceBucketName` | Leer → Wert: Funktionen, Zustandsautomat und Rollen des Ingest werden angelegt. Wert → leer: Sie werden gelöscht. Einträge mit `direction: INGEST` im Ledger bleiben bestehen | Wenn kein Ingest läuft |
| `VpcId`, `SubnetIds`, `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` | Die Funktion `ontap_rest` wird angelegt oder gelöscht | Wenn keine Ausführung läuft |
| `FargateImageUri` | Eine neue Revision der Task-Definition wird angelegt und die Definition des Zustandsautomaten aktualisiert. Laufende Ausführungen verwenden weiter die alte Definition | Wenn keine Ausführung läuft |

Lesen Sie das Change Set vor der Aktualisierung. Gibt es eine Ersetzung von Bucket, Ledger-Tabelle oder KMS-Schlüssel, führen Sie es nicht aus.

```bash
aws cloudformation describe-change-set --change-set-name <Name> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success Metrics

### Outcome

Selten genutzte Dateien werden nach Abgleich und Freigabe durch einen Menschen in eine Klasse der S3-Glacier-Familie verschoben, und die Auslastung des Volumes sinkt. Verschobene Dateien lassen sich im Ledger finden und zurückholen.

### Metrics

Die Zielwerte legt der Anwender fest. Hier stehen keine Zahlen.

| Kategorie | Kennzahl | Definition |
|---|---|---|
| Business Outcome | Freigegebene Kapazität | Die Differenz der Auslastung des Volumes vor und nach dem Lauf (nach dem Bereinigen der Snapshots). Den Wert vor dem Lauf notieren Sie vorher z. B. mit `aws fsx describe-volumes`. `bytesDeleted` (`-result.json`) ist die Summe der Größen der gelöschten Dateien, nicht die frei gewordene Kapazität. Solange Snapshots bestehen, sinkt die Auslastung des Volumes nicht, und bei Daten mit Komprimierung und Deduplizierung ist die frei werdende Menge kleiner als die logische Größe. Anzahl und Größe der Zieldateien sind schon vor dem Lauf aus `count` und `totalBytes` im Manifest des Dry Runs bekannt |
| Business Outcome | Erwartete Differenz der monatlichen Speicherkosten | (Aus dem Kapazitätspool verschobene GB × Preisdifferenz) − (Speicherung in der Archivklasse, Zuschlag je Objekt, Abrufgebühren). Die Preise stehen unter [Kostenschätzung](#kostenschätzung). Nur Daten, die im Kapazitätspool liegen, fallen unter diese Formel. Bei Daten auf SSD sinkt bei Dateisystemen der 1. Generation die bereitgestellte SSD-Kapazität nicht, daher fällt der SSD-Preis durch das Verschieben nicht ([Wann dieses Pattern passt und wann nicht](#wann-dieses-pattern-passt-und-wann-nicht)) |
| Technical KPI | Übereinstimmungsquote beim Abgleich | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Anzahl nicht gelöschter Dateien | Summe aus `CHANGED`, `MISMATCH` und `FAILED` |
| Technical KPI | Übereinstimmungsquote beim Abgleich der Rückholung | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Anzahl ohne Freigabe gelöschter Dateien | Muss 0 sein. Gezählt werden Einträge mit `DELETED`, bei denen `approvedBy` oder `approvedAt` leer ist |
| Cost KPI | Kosten je Lauf für Lambda, Fargate, DynamoDB, S3-Anfragen, Zustandsübergänge und die Speicherung in der Archivklasse | Nach der Formel unter [Kostenschätzung](#kostenschätzung), abgeleitet aus Messungen mit `dryRun=true` und kleinem `maxFiles` |
| Go / No-Go | Technische Bedingungen: Im Durchlauf in der realen Umgebung sind alle kopierten Dateien `VERIFIED`, ein absichtlich erzeugtes `CHANGED` wird nicht gelöscht, die Selbstfreigabe des Starters wird abgelehnt, und nach der Rückholung ist `RESTORE_VERIFIED` erreicht. Geschäftliche Bedingungen: Die erwartete Einsparung übersteigt den Betriebsaufwand (Aufwand für Freigaben, Bearbeitung von Rückholungsanfragen), der Eingang für Rückholungsanfragen und die Zielzeit für die Antwort (einschließlich der Wiederherstellungszeit der Klasse) sind festgelegt, die Anwender sind informiert, und Vorhandensein und Aufbewahrungsdauer der Backups passen zur Richtlinie | Bis dahin verwenden Sie `dryRun=false` nicht auf einem Produktiv-Volume. Legen Sie vorher fest, wer entscheidet (Dateneigentümer, Freigebende, Betriebsverantwortliche). Die Prüfpunkte stehen unter [Prüfpunkte vor dem Produktivbetrieb](#prüfpunkte-vor-dem-produktivbetrieb) |

Die Planung eines PoC und die Prüfpunkte vor dem Produktivbetrieb stehen im FSx for ONTAP Adoption Playbook in der [Checkliste für die Prüfung vor dem Produktivbetrieb](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) und in der [Bestandsaufnahme vor der Migration](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md). Bei einem PoC dieses Patterns erhöhen Sie `maxFiles` auf 20, 200 und 2.000 und halten die Dauer der übergeordneten Ausführung, die Zahl der Zustandsübergänge und die Fargate-Sekunden fest, woraus sich Werte je Datei ableiten lassen. Die Planungstabelle für einen PoC steht im Playbook unter [Erste Schritte in der eigenen Umgebung](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#%E8%87%AA%E7%92%B0%E5%A2%83%E3%81%A7%E3%81%AE%E5%A7%8B%E3%82%81%E6%96%B9).

### Measurement Method

Verlauf und Protokolle von Step Functions (`/aws/vendedlogs/states/<stack>-archive`, `-restore`; ohne Ausführungsdaten), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, EMF-Metriken in CloudWatch (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`) und das Ledger.

Alarme suchen Sie mit `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` (CloudFormation vergibt Namen der Form `<stack>-<logische ID>-<Zufallszeichen>`). Alle Benachrichtigungen gehen an das Benachrichtigungsthema.

| Alarm | Wann er anschlägt | Zustand nach dem Anschlagen | Wo Sie zuerst nachsehen |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | Mindestens 1 fehlgeschlagene, mit Zeitüberschreitung beendete oder abgebrochene Ausführung innerhalb von 5 Minuten | Nach etwa 5 Minuten wieder `OK` | „Benachrichtigung über einen fehlgeschlagenen Lauf“ unter „Vorgehen bei Störungen“ |
| `ApprovalPendingAlarm` | Eine Freigabeanfrage wartet länger als `ApprovalAlarmHours` (Standard 24) auf eine Antwort | Wenn das Token verschwindet (Freigabe, Ablehnung, Zeitüberschreitung), wieder `OK` | Dort „Alarm für wartende Freigaben“ |
| `WatchdogHeartbeatAlarm` | Die Funktion `watchdog` hat 45 Minuten lang (3 Zyklen zu 15 Minuten) kein `ApprovalPendingHours` ausgegeben | Sobald sie wieder ausgibt, wieder `OK` | Dort „Alarm für wartende Freigaben“ (Protokoll von `watchdog` und Zeitplan) |
| `FilesStuckDeletingAlarm` | Am Ende eines Laufs sind `DELETING` oder `APPROVED` übrig | Nach etwa 5 Minuten wieder `OK`. Die Dateien bleiben bestehen | Dort „Hängende Löschung“ |
| `FilesFailedAlarm` | Am Ende eines Laufs gibt es Einträge mit `FAILED` (der Lauf endet mit `COMPLETED_WITH_ERRORS`) | Nach etwa 5 Minuten wieder `OK` | Dort „Fehlgeschlagene Einträge“ |
| `ApprovalSignatureInvalidAlarm` | Es gibt Einträge, die wegen nicht passender Signatur nicht gelöscht wurden | Nach etwa 5 Minuten wieder `OK` | `tools/verify_approval_chain.py` (vor einem `resume`) |
| `FilesMismatchAlarm`, `RestoreMismatchAlarm` | Eine Kopie oder eine zurückgeholte Datei stimmte nicht mit dem Ledger überein | Nach etwa 5 Minuten wieder `OK`. Die abweichenden Einträge bleiben | Dort „Abweichende Kopie“ und „Abweichung bei der Rückholung“ |
| `IngestMismatchAlarm` (nur bei bereitgestelltem Ingest) | Eine importierte Datei stimmte nicht mit der Quelle überein | Nach etwa 5 Minuten wieder `OK` | `filesByStatus` im Ergebnis des Ingest |
| `IngestFailedAlarm` (nur bei bereitgestelltem Ingest) | Am Ende eines Ingest-Laufs gibt es Einträge mit `FAILED` (in der Kopierstufe trat eine Ausnahme auf. Der Lauf gilt als beendet) | Nach etwa 5 Minuten wieder `OK` | Dort „Beim Ingest nicht kopierte Einträge“ |
| `IngestNotCopiedAlarm` (nur bei bereitgestelltem Ingest) | Aufgelistete oder freigegebene Einträge blieben ungenutzt und wurden nicht kopiert. Dazu zählen Einträge, deren Freigabe während der Wartezeit der Wiederherstellung ablief (`APPROVAL_EXPIRED`), und Einträge mit nicht passender Signatur | Nach etwa 5 Minuten wieder `OK` | Dort „Beim Ingest nicht kopierte Einträge“ |

Alarme benachrichtigen nur, wenn sich der Zustand ändert ([Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html), geprüft am 2026-12-08). Die Metriken für `FilesStuckDeletingAlarm`, `FilesFailedAlarm`, `ApprovalSignatureInvalidAlarm`, `FilesMismatchAlarm`, `RestoreMismatchAlarm` und `IngestMismatchAlarm` werden nur einmal am Ende eines Laufs ausgegeben und kehren daher nach etwa 5 Minuten auf `OK` zurück. Auch bei `OK` hat sich der Zustand der Dateien nicht geändert. Prüfen Sie nach einer Benachrichtigung mit der Ledger-Abfrage unter „Wiederaufnahme einer unterbrochenen Löschung“ die Einträge dieses `runId`. Wenn Sie einen Alarm so einstellen, dass er lange auf `ALARM` bleibt, wird das nächste Problem, das in dieser Zeit auftritt, nicht gemeldet, weil sich der Zustand nicht ändert. Dieses Pattern räumt der Zustellung von Benachrichtigungen den Vorrang ein und lässt den Zustand im Ledger führen.

`outcome` im Ergebnis eines Laufs ist `COMPLETED_WITH_ERRORS`, wenn `DELETING` oder `APPROVED` übrig blieben oder `FAILED` oder `MISMATCH` übrig blieben (bleibt nur `CHANGED` übrig, ist es `COMPLETED`).

Das Benachrichtigungsthema ist mit einem vom Kunden verwalteten KMS-Schlüssel verschlüsselt. Der AWS-verwaltete Schlüssel (`alias/aws/sns`) erlaubt keine Bearbeitung der Schlüsselrichtlinie, und damit EventBridge und CloudWatch-Alarme in ein verschlüsseltes Thema veröffentlichen können, braucht es einen vom Kunden verwalteten Schlüssel, der den Service-Prinzipalen `kms:GenerateDataKey*` und `kms:Decrypt` erlaubt ([Amazon-SNS-Schlüsselverwaltung](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), abgerufen am 2026-11-26). Im Durchlauf zur Prüfung von Ausschlüssen und Freigabe (2026-11-26) wurde bestätigt, dass die Fehlerbenachrichtigung von EventBridge und die Benachrichtigung der Alarme ankommen.

## Performance Considerations

Die Standardwerte der Parallelität stammen aus den folgenden 3 Messungen (1.000 Dateien zu je 256 KiB, 1 Datei mit 5,3 GB, 4 Dateien zu je 2 GiB). Alles Übrige sind Entwurfsfaktoren und wurde nicht gemessen.
- Die Originaldateien werden 2 Mal gelesen. Das erste Mal wird vom Access Point für die Hash-Berechnung gelesen, das zweite Mal liest `CopyObject` serverseitig. Es fallen Lesegebühren für Anfragen an, und für Daten im Kapazitätspool kommen die Lesegebühren des Kapazitätspools hinzu
- Die Parallelität ist `MapConcurrency` (Standard 1, für Archivierung und Rückholung). In einer Messung las Lambda 5,3 GB (etwa 4,94 GiB) in 69,8 Sekunden vom Access Point. Das sind etwa 76 MB/s für einen Lesestrom, etwa 6 Zehntel der Durchsatzkapazität von 128 MBps dieser Umgebung. Mit 2 Strömen wären es rechnerisch etwa 152 MB/s und damit über der Kapazität; da Dateien 2 Mal gelesen werden und dasselbe Volume auch Lese- und Schreibzugriffe der Fachanwendungen bedient, ist der Standard 1. Das Ergebnis beim Lesen großer Dateien mit hoher Parallelität steht im nächsten Punkt. Bei 1.000 Dateien zu je 256 KiB war die Gesamtdauer mit `MapConcurrency` 10 mit 7 Minuten 7 Sekunden kürzer als die 69 Minuten 10 Sekunden bei 1. Wenn Sie erhöhen, beobachten Sie während des Laufs `DataReadBytes` des Dateisystems und die Latenz der Fachanwendungs-Clients
- 4 Dateien zu je 2 GiB (`GLACIER`, Dry Run bis zur Hash-Berechnung und zum Kopieren) wurden parallel zu einem NFSv3-Probe auf demselben Volume gemessen (von einem anderen Client eine kleine Operation, die alle 0,5 Sekunden 4 KiB mit `O_DIRECT` liest und 4 KiB mit `O_DSYNC` schreibt und deren Latenz misst. Er gehört nicht zu diesem Repository) (2026-12-06 UTC, 1. Generation `SINGLE_AZ_1` mit 128 MBps, je Einstellung 1 Messung). In beiden Fällen wurden 16 GiB gelesen, weil jede Datei 2 Mal gelesen wird. Bei `MapConcurrency` 4 endeten Hash-Berechnung und Kopieren nach 1 Minute 19 Sekunden, das Lesen des Dateisystems lag in der geschäftigsten Minute bei etwa 286 MB/s, `NetworkThroughputUtilization` bei höchstens 113 % und die CPU bei höchstens 43 %. Die Leselatenz des Probes stieg auf p90 6,0 ms, p99 554 ms und maximal 575 ms (p50 im Leerlauf 0,9 ms). Beim Schreiben war p99 8,3 ms. Bei `MapConcurrency` 1 dauerte es 4 Minuten 30 Sekunden, das Lesen lag bei etwa 72 MB/s, die Auslastung bei höchstens 58 %, die CPU bei höchstens 18 %, und das Lesen des Probes hatte p99 2,7 ms und höchstens 4,3 ms. Beim Lesen großer Dateien auf einem Dateisystem mit 128 MBps kann die Leselatenz anderer Clients bei einem `MapConcurrency` über 1 einige Hundert ms erreichen. Beobachten Sie während des Laufs `DataReadBytes`, `NetworkThroughputUtilization` und die Latenz der Clients
- Der Standard 5 GiB von `LargeFileThresholdBytes` ergibt sich aus der Obergrenze eines einzelnen `CopyObject`. Bei einem konstanten Lesestrom von etwa 76 MB/s lassen sich in den 15 Minuten (900 Sekunden) von Lambda rechnerisch etwa 63 GiB lesen, doch das ist eine Messung an einem Punkt
- Die Auflistung lädt alle Ergebnisse von `ListObjectsV2` in den Speicher einer Lambda-Funktion. Bei über einigen Millionen Dateien teilen Sie mit `prefix` auf
- `selection=ATIME` durchläuft Verzeichnisse in die Tiefe. Die Obergrenze des Durchlaufs beträgt 200.000 Einträge (`ONTAP_SCAN_LIMIT`), und darüber hinaus wird das bis dahin erhaltene Ergebnis zurückgegeben
- Die Wartezeit der Rückholung hängt von Klasse und `tier` ab. Laut AWS dauert S3 Glacier Deep Archive standardmäßig bis zu 12 Stunden und bei großen Mengen bis zu 48 Stunden. Der Standard von `RestoreMaxWaitHours` ist 72. Bei Klassen mit langer Wartezeit verringert ein größeres `RestorePollMinutes` die Zustandsübergänge des Pollings. Bei den gemessenen Rückholungen mit `Standard` und `Bulk` kam die erste Datei nach 3 Stunden 10 Minuten und 5 Stunden 28 Minuten zurück, und mit dem Standard `MapConcurrency` 1 summieren sich die Wartezeiten je Datei (Abschnitt Rückholung). Bei der in diesem Pattern gemessenen `Standard`-Rückholung war die erste Datei bei S3 Glacier Deep Archive nach etwa 8 Stunden 21 Minuten da (`MapConcurrency` 4, Abschnitt Rückholung)
- Eine Fargate-Aufgabe wird nach `FargateTimeoutSeconds` (Standard 7200 Sekunden) abgebrochen. Jede Task hat `TimeoutSeconds`, und eine Zeitüberschreitung wird wiederholt

#### Umfang und Dauer

| Anzahl | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1.000 | 69 Minuten 10 Sekunden (gemessen) | 7 Minuten 7 Sekunden (gemessen) |
| 10.000 | etwa 11,5 Stunden (extrapoliert mit 4,15 Sekunden je Datei) | etwa 1,2 Stunden (extrapoliert mit 0,43 Sekunden je Datei) |
| 100.000 (Obergrenze von `maxFiles`) | etwa 4,8 Tage | etwa 11,9 Stunden |

Die Zeile mit 1.000 Dateien gilt für Dateien zu 256 KiB, `GLACIER`, 2026-11-29 bis 2026-11-30 UTC, je 1 Messung (einschließlich Wartezeit auf die Freigabe). Die Werte ab 10.000 Dateien sind eine lineare Hochrechnung des Wertes für 1.000 Dateien und nicht gemessen (Grund: Kosten und Zeit). Bei großen Dateien oder langer Wartezeit auf die Freigabe gelten die Werte nicht. Bei großen Dateizahlen teilen Sie mit `prefix` auf und wiederholen Läufe mit festgelegtem `maxFiles`. Das Löschen nach der Freigabe sollte eine Anzahl umfassen, die innerhalb von `ApprovalValidityHours` (Standard 24 Stunden) fertig wird.

Die Löschstufe behandelt je Aufruf eine Datei. Den Signatureintrag (die Liste aller freigegebenen Dateien) liest sie je Lambda-Ausführungsumgebung nur einmal aus S3 und prüft ihn mit KMS. Dateien, die diese Umgebung anschließend verarbeitet, verwenden den geprüften Eintrag. Die Größe des Signatureintrags ist proportional zur Zahl der freigegebenen Dateien. Erhöhen Sie `MapConcurrency`, steigen auch `kms:Verify` und das Lesen des Signatureintrags mit der Zahl der Ausführungsumgebungen. Die Dauer allein der Löschstufe und das Lesen von Signatureinträgen bei 10.000 Dateien und mehr wurden nicht gemessen.

## Kostenschätzung

Die Abrechnung wurde für 2 Läufe mit 1.000 Dateien zu je 256 KiB gelesen (Tabelle „Art der Nutzung“ in diesem Abschnitt). Es folgen die gemessene Nutzung und eine Formel zum Schätzen anhand der veröffentlichten Preisangaben.

Die Zustandsübergänge je Datei betrugen in 2 Durchläufen Folgendes (jeweils der Wert einer Messung).

| Lauf | Zustandsübergänge je Datei | Quelle |
|---|---|---|
| Dry Run der Archivierung | 17 (119 ÷ 7), 18 (72 ÷ 4) | Durchlauf mit 7 Dateien, darunter 5,5 GiB; Durchlauf zur Prüfung von Ausschlüssen und Freigabe |
| Produktivlauf der Archivierung (einschließlich Löschen) | 18 (127 ÷ 7), 19,5 (78 ÷ 4) | Durchlauf mit 7 Dateien, darunter 5,5 GiB; Durchlauf zur Prüfung von Ausschlüssen und Freigabe |
| Rückholung (`Expedited`. Der Durchlauf zur Prüfung von Ausschlüssen und Freigabe enthält den Abgleich nach der Rückholung) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Durchlauf mit 7 Dateien, darunter 5,5 GiB; Durchlauf zur Prüfung von Ausschlüssen und Freigabe |

Bei Klassen mit langer Wartezeit nehmen die Zustandsübergänge mit jedem Polling zu.

Die Zahl der Anfragen eines Laufs mit 1.000 Dateien steht unter „Nutzung“ im „Messprotokoll“.

Die Abrechnung eines Laufs mit 1.000 Dateien (ein Tag, 2026-11-30 UTC, ap-northeast-1, Werte auf Kontoebene aus Cost Explorer). Für S3, Lambda und Step Functions gibt es keine Daten je Ressource, und die Werte sind nicht den 2 Läufen zugeordnet. Weitere S3-Anfragen desselben Tages enthalten Anteile anderer Arbeiten und sind daher nicht aufgeführt.

| Art der Nutzung | Menge | Abgerechneter Betrag |
|---|---|---|
| Zustandsübergänge von Step Functions | 32.975 | $0.82 |
| PUT-Anfragen an S3 Glacier Flexible Retrieval | 2.031 | $0.07 |
| Lambda | Unter $0.001 je Art der Nutzung | Unter $0.001 |

Je 1.000 Dateien sind es bei den Zustandsübergängen etwa $0.41 (etwa 16,5 je Datei) und bei den PUT-Anfragen an Glacier etwa $0.035. Speicherpreis und Mindestspeicherdauer sind nicht enthalten. Für Ihre eigene Schätzung entnehmen Sie die Preise für Region und Datum den Preisseiten.

Zusätzlicher Speicher je Objekt ([Vergleich der Amazon-S3-Speicherklassen](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), abgerufen am 2026-11-26):

| Klasse | Mindestspeicherdauer | Zuschlag je Objekt, kleinste abgerechnete Größe |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 Tage | Kleinste abgerechnete Größe 128 KB |
| S3 Glacier Flexible Retrieval | 90 Tage | 40 KB Metadaten (32 KB zum Preis dieser Klasse, 8 KB zum Preis von S3 Standard) |
| S3 Glacier Deep Archive | 180 Tage | 40 KB Metadaten (32 KB zum Preis dieser Klasse, 8 KB zum Preis von S3 Standard) |

Formel für die Schätzung: Monatliche Kosten ≒ Anzahl × Zustandsübergänge je Datei × Preis je Zustandsübergang + Laufzeit von Lambda und Fargate × Preis + Anzahl × (Preis der Anfragen wie `CopyObject`, `HeadObject` und `DeleteObject`) + Speicher (Daten + Anzahl × Zuschlag) × Preis der Klasse + Abrufgebühren bei der Rückholung. Die Preise stehen unter [Amazon S3 – Preise](https://aws.amazon.com/s3/pricing/) und [AWS Step Functions – Preise](https://aws.amazon.com/step-functions/pricing/); setzen Sie sie nach Prüfung von Region und Datum ein. Preise schreiben wir hier nicht.

### Kosten überwachen und Fixkosten

- Die Obergrenze eines Laufs ist `maxFiles` (Standard 1.000, höchstens 100.000). Bei Testläufen nehmen Sie 5 bis 20
- Nach dem Anlegen des Stacks bleiben diese Fixkosten bestehen. Zwei KMS-Schlüssel (für Benachrichtigungen und für Task-Token) und, bei `ApprovalSigning=true` (Standard), als dritter der Signaturschlüssel. Je 1 US-Dollar pro Monat ([AWS-KMS-Preise](https://aws.amazon.com/kms/pricing/), geprüft am 2026-12-08). 12 CloudWatch-Alarme (die 3 Alarme des Ingest nur, wenn der Ingest bereitgestellt wird); den Preis prüfen Sie nach Region und Datum unter [Amazon CloudWatch – Preise](https://aws.amazon.com/cloudwatch/pricing/). Nutzen Sie Fargate oder eine Lambda-Funktion im VPC, brauchen Sie außerdem ein NAT-Gateway (abgerechnet nach Stunden und verarbeiteten GB). Dieser Wert wurde nicht gemessen
- In Cost Explorer lassen sich Kosten je Lauf nicht ermitteln, weil es für S3, Lambda und Step Functions keine Daten je Ressource gibt. Betreiben Sie mehrere Stacks, vergeben Sie je Stack ein Tag und aktivieren die Kostenzuordnungs-Tags. Nach dem Aktivieren dauert es, bis sie wirksam werden. Budgets (AWS Budgets) und die Erkennung von Kostenanomalien richtet der Anwender ein. Dieser Stack legt sie nicht an
- Die Zustandsübergänge beim Warten der Rückholung nehmen mit jedem `RestorePollMinutes` zu. Eine Prüfung besteht aus 4 Zuständen (`WaitRestore`, `HeadRestore`, `CheckRestore`, `RestoreStateChoice`), und jeder Zustand ist 1 Übergang (aus der Definition des Zustandsautomaten gezählt, keine Messung der Abrechnung). Die Übergänge des Wartens je Datei betragen 4 × aufgerundet (Wiederherstellungsdauer ÷ `RestorePollMinutes`). Wartet man bei S3 Glacier Deep Archive `Standard` (gemessen: erste Datei nach etwa 8 Stunden 21 Minuten) im Standardintervall von 30 Minuten, sind es etwa 17 Prüfungen und damit etwa 67 Übergänge, bei 5 Minuten etwa 101 Prüfungen und etwa 401 Übergänge. Bei einem `tier` mit Wartezeiten von mehreren Stunden und mehr erhöhen Sie `RestorePollMinutes`
- Auch Lese- und Kopieranfragen über den Access Point unterliegen den S3-Anfragegebühren. Die Abrechnungsbedingungen von S3 Access Points für FSx for ONTAP prüfen Sie auf der [Preisseite von FSx for ONTAP](https://aws.amazon.com/fsx/netapp-ontap/pricing/). Die Anzahl für einen Lauf mit 1.000 Dateien steht unter „Nutzung“
- Bei der Rückholung fallen die Abrufgebühren von S3 Glacier, die Gebühr für die Wiederherstellungsanfrage, die Speicherung der temporären Kopie (`days` Tage) und die Zustandsübergänge des Wartens an. Die Preise je Klasse und `tier` prüfen Sie unter [Amazon S3 – Preise](https://aws.amazon.com/s3/pricing/)
- Auch die Kopien eines Dry Runs unterliegen dem Speicherpreis der Archivklasse und der Mindestspeicherdauer ([Aufräumen nach einem Dry Run](#aufräumen-nach-einem-dry-run)). Bei `EnableArchiveVersioning=true` bleiben die Versionen von Überschreibungen und Löschungen bestehen (eine Regel, die alte Versionen ablaufen lässt, enthält diese Vorlage nicht)

## Governance Note

> Dieses Pattern bietet technische Architekturhinweise. Es ist keine rechtliche, Compliance- oder regulatorische Beratung. Organisationen sollten sich von qualifizierten Fachleuten beraten lassen.
- Das Ergebnis des Abgleichs und die Freigabe sind unterstützende Signale für die endgültige Entscheidung eines Menschen. KI wird nicht verwendet
- Müssen Aufbewahrungsfristen und Unveränderbarkeit erfüllt werden, unterstützt dieses Pattern das nicht. Es verwendet kein Object Lock oder Ähnliches, daher lässt sich mit entsprechender Berechtigung löschen
- Klassifizierung der Ausgabe: Ledger und Manifeste enthalten Dateipfade, Größen, Hashes und Attribute. Pfade können Personennamen sowie Kennungen von Patienten oder Fällen enthalten, daher ist `data_classification` der Ausgabe standardmäßig `RESTRICTED` („eingeschränkter Zugriff“ in `shared/data_classification.py`). Ist die Klassifizierung der Quelldaten strenger, passen Sie sie mit dem Parameter `DataClassification` an. Die Klassifizierung legt der Anwender fest. Der Dateiinhalt gelangt in den Archiv-Bucket, behandeln Sie ihn daher in derselben Klassifizierung wie die Quelldaten
- Human Review: Jede Löschung läuft über die Freigabe eines Menschen. Es gibt keine automatische Freigabe nach Konfidenz. Der Ingest löscht nichts, und der Standard von `requireApproval` ist `true`; mit `"requireApproval": false` lässt er sich jedoch ohne Freigabe ausführen. Standardmäßig wird nicht gelöscht, wenn die startende und die freigebende Identität dieselbe ist. Dieser Vergleich betrifft angegebene Werte und ist kein Identitätsnachweis. Die nachträgliche Kontrolle erfolgt über `userIdentity` in CloudTrail
- IAM: `s3:DeleteObject` auf dem Access Point hat nur die Rolle der Funktion `delete`, und `s3:PutObject` auf dem Access Point haben nur der Zustandsautomat der Rückholung und die Task-Rolle von Fargate für die Rückholung. Die Fargate-Aufgabe der Archivierung kopiert nur und hat weder die Berechtigung, Originaldateien zu löschen, noch sie zu überschreiben. Die Berechtigung, Ledger-Einträge zu löschen, hat niemand. Wurde der Ingest bereitgestellt, kommt zu den Identitäten mit `s3:PutObject` auf den Access Point die Rolle des Zustandsautomaten des Ingest hinzu. Der Ingest löscht nichts. Keine Funktion dieses Stacks hat die Berechtigung, Objekte im Archiv-Bucket zu löschen. Andere Identitäten desselben Kontos mit erlaubtem `s3:DeleteObject` können jedoch Kopien löschen. Unmittelbar vor dem Löschen liest die Funktion `delete` die Kopie erneut und löscht die Datei auf dem Volume nicht, wenn sie fehlt oder vom Ledger abweicht (`NOT_VERIFIED`). Die Identitäten, die Objekte im Bucket löschen dürfen, beschränkt der Anwender mit IAM-Richtlinien, Service Control Policies und der Bucket-Richtlinie. Die Versionierung (`EnableArchiveVersioning`) macht Überschreiben und Löschen rückgängig machbar, ist aber kein Object Lock, und mit Berechtigung lassen sich auch Versionen löschen.
- Audit: Freigabe und Löschung bleiben im Ledger (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), in `manifests/<runId>-approval.json` sowie im Ausführungsverlauf und in den Protokollen von Step Functions. Die Löschung bleibt in CloudTrail nur erhalten, wenn Sie im Trail S3-Datenereignisse aktiviert haben. Bei der Prüfung des Weges von Freigabe und Rückholung (2026-11-28) blieben in einem Trail mit `AWS::S3::AccessPoint` als `resources.type` 11 `DeleteObject`-Ereignisse erhalten, alle von der Rolle der Funktion `delete`
- Anzahl der Kopien: Ohne zweite Kopie ist das Objekt im Archiv-Bucket nach dem Löschen die einzige Kopie. Die Freigabe-Benachrichtigung weist darauf hin
- Orte, an denen Dateiinformationen bleiben, wenn ein Löschverlangen eintrifft (z. B. die Anforderung, personenbezogene Daten zu löschen). Dieses Pattern löscht sie nicht automatisch. Welche Sie wann löschen, entscheidet die Organisation des Anwenders. Dieses Dokument ist keine rechtliche Beurteilung

  | Ort | Was bleibt | Wie lange |
  |---|---|---|
  | Archiv-Bucket (bei `EnableArchiveVersioning=true` auch alte Versionen) | Der Dateiinhalt | Bis eine berechtigte Identität ihn löscht |
  | Bucket der zweiten Kopie | Der Dateiinhalt | Bis eine berechtigte Identität ihn löscht |
  | Ledger (DynamoDB) | Pfad, Größe, Prüfsumme, uid, gid, mode, mtime, atime, Freigabeprotokoll | Die Einträge haben keine Frist (TTL) und bleiben auch nach dem Löschen des Stacks bestehen |
  | `manifests/` | Die Liste mit Pfaden, Freigabeprotokolle, Ergebnisse | Bis eine berechtigte Identität sie löscht |
  | Volume-Snapshots, Ziele von SnapMirror, Volume-Backups | Der Inhalt gelöschter Dateien | Je nach der jeweiligen Aufbewahrungseinstellung |
  | CloudTrail-Datenereignisse | Schlüsselnamen | Je nach Einstellung des Trails |
  | Ausführungsverlauf von Step Functions | Kann Dateischlüssel enthalten | 90 Tage nach dem Ende der Ausführung |
  | Funktionsprotokolle | Können Dateischlüssel enthalten (das Protokoll der Funktion `delete` gibt statt des Schlüssels die ersten 12 Stellen des SHA-256 aus) | `LogRetentionInDays` (Standard 90 Tage). Verschwinden mit dem Löschen des Stacks |
  | Verlauf der Alarme | Alarmname und Zustand | 30 Tage |

- Die Aufbewahrungsdauer von Ledger, `manifests/`, Kopien des Dry Runs und Protokollen legen Sie vorher mit den Verantwortlichen für die Aufzeichnungen fest. Bis zur Festlegung löschen Sie Ledger und `manifests/` nicht
- Wenn Sie archivierte Objekte entsorgen (etwa per S3-Lifecycle löschen), durchlaufen sie nicht den Freigabeablauf dieses Patterns. Holen Sie die Freigabe für die Entsorgung gesondert ein. Löschen Sie Objekte des Buckets per S3-Lifecycle, bleibt das Ledger auf `DELETED` und führt weiter den Eintrag, dass eine Kopie existiert. Das Verhalten, wenn danach eine Rückholung gestartet wird, wurde nicht gemessen

## Einschränkungen und ungeprüfte Punkte

- Das direkte Kopieren vom Access Point in einen Bucket einer anderen Region ergab `AccessDenied` (bei 1 Access Point, 1 Mal). Die zweite Kopie bezieht sich nur auf Buckets derselben Region
- Die Prüfung gilt für ein Volume im UNIX-Stil. Eine inhaltliche Änderung, die Größe und mtime nicht ändert, lässt sich mit der Prüfung von ETag und Größe nicht erkennen („Am realen System bestätigtes Verhalten“ im „Messprotokoll“). `chown` und `chmod` änderten weder das ETag noch `LastModified` (Datei mit 64 KiB, auch nach 30 Sekunden gleich, 2026-12-06 UTC, 1 Messung). Daher lässt sich auch eine Änderung von Eigentümer und Modus mit der Prüfung von ETag und Größe nicht erkennen
- Die Attribute werden über die Verzeichnisauflistung erfasst. Für eine einzelne Datei wird das ganze übergeordnete Verzeichnis gelesen, bei großen Verzeichnissen ist es daher langsam
- Die Versionierung des Archiv-Buckets ist kein Object Lock. Versionen bleiben erhalten, lassen sich mit Berechtigung aber ebenfalls löschen
- Dateien über 50 GiB werden standardmäßig nicht gewählt. Beziehen Sie sie mit `allowOversize: true` ein, fordert die Rückholung die S3-Glacier-Wiederherstellung an, kopiert aber nicht auf den Access Point, und das Ledger steht auf `RESTORED_IN_BUCKET`. Sie laden direkt über den Bucket-Schlüssel herunter
- `requestedBy` und `approver` sind Angaben. Die Trennung je Identität prüfen Sie mit IAM und CloudTrail
- Der Ingest bezieht sich je Stack auf nur einen Quell-Bucket (`IngestSourceBucketName`). Ein Lauf umfasst höchstens 1.000 Dateien, und `HeadObject` der Auflistung führt eine einzige Lambda aus. Es gibt keinen Mechanismus, eine unterbrochene Ausführung fortzusetzen; um denselben Inhalt erneut zu importieren, verwenden Sie einen neuen `runId`. Bereits kopierte Schlüssel werden `EXISTS`
- Beim Ingest nicht gemessen. Einteilung der Gründe: technisch schwierig oder außerhalb des Umfangs dieser Prüfung. Die Punkte: Ob die Task-Rolle von Fargate (über 5 GiB) ebenfalls `kms:Decrypt` braucht (Quell-Bucket mit SSE-KMS; Grund: außerhalb des Umfangs). S3 Glacier Deep Archive mit `Standard` und `Bulk`, die serielle Wartezeit von 5 Dateien mit `MapConcurrency=1` und den Ingest aus einem Quell-Bucket mit SSE-KMS wurden am 2026-12-10 gemessen („Ergebnisse der zusätzlichen Prüfungen“). Das Kopieren nach einer Wiederherstellung mit S3 Glacier Flexible Retrieval `Bulk` wurde nicht gemessen (Grund: Zeit). Die folgenden 4 Punkte, die bei der Prüfung am 2026-12-07 nicht gemessen worden waren, wurden am 2026-12-08 gemessen („Prüfung der geänderten Version am realen System“): `INGEST_MISMATCH`, wenn der kopierte Inhalt von der Quelle abweicht (nachgestellt mit einem parallelen Vorgang, der den Schlüssel auf dem Ziel-Access-Point überschreibt), ein Lauf mit 1.000 Dateien und eine Änderung von `MapConcurrency`, die Prüfung mit `tools/verify_approval_chain.py` für das Freigabeprotokoll des Ingest, Ingest mit `ApprovalSigning=false`
- Bei LDAP-UNIX-Benutzern, OIDC und der UNIX-Auditierung nicht gemessen. Einteilung der Gründe: Zeit, außerhalb des Umfangs oder technisch schwierig. LDAP mit Bind und verzögerte LDAP-Antworten (Grund: Zeit; gemessen wurde mit anonymem Zugriff und 1 Server). Der Übergang zu `MISCONFIGURED` (bei Stopps von 32 Minuten 25 Sekunden und 6 Stunden trat er nicht auf; Stopps über 6 Stunden: Grund Zeit). Der Name der Schicht, die die alte uid hält, und die Ausführung von `vserver nfs credentials flush` (Grund: Zeit; der REST-Aufruf lieferte `404`). Das ONTAP-Audit bei einem Access Point mit LDAP-Benutzer (Grund: Zeit). Andere Angabeformen, mit denen S3 Access Grants einen Access Point von FSx for ONTAP als Ziel hat (Grund: 2 Formen wurden abgelehnt, weitere wurden nicht versucht). LDAPS, STARTTLS, die Verwendung eines AD-Benutzers als `UnixUser`, der OIDC-Gruppenfilter und das Verhalten nach Ablauf des Tokens sowie SAML wurden am 2026-12-10 gemessen („Ergebnisse der zusätzlichen Prüfungen“)
- Zwischen der Prüfung, nichts zu überschreiben, und dem Schreiben bleibt ein Zeitfenster. S3 Access Points für FSx for ONTAP unterstützen kein bedingtes Schreiben (Limitations unter „Access point compatibility“ im FSx for ONTAP User Guide, geprüft am 2026-12-08). Entsteht nach der Prüfung bis zum Ende des Schreibens eine gleichnamige Datei, wird sie überschrieben. Bei Dateien bis zum Schwellenwert (Standard 5 GiB) reicht das Zeitfenster von der Prüfung bis zum Ende von `CopyObject`. Bei größeren Dateien reicht es von der Prüfung der Fargate-Aufgabe bis zum Ende des mehrteiligen Kopierens. Die Länge des Zeitfensters wurde nicht gemessen. Wenn Sie vor der Rückholung einen Volume-Snapshot erstellen, lässt sich der überschriebene frühere Inhalt aus dem Snapshot zurückholen
- Zeitfenster vor dem Löschen: `DeleteObject` des Access Points unterstützt kein bedingtes Löschen. Wird die Datei zwischen der Prüfung mit `HeadObject` und dem Löschen umgeschrieben, lässt sich das nicht erkennen. Dieses Zeitfenster entspricht einer API-Hin-und-zurück-Runde
- Die Rückholung und der Ingest stellen NTFS-ACLs und Eigentümer nicht wieder her („Attribute neu setzen“). Die ACL einer aufgenommenen Datei stammt aus der Vererbung vom Ziel-Elternverzeichnis ([Berechtigungen und Auditierung auf per Ingest übernommene Dateien anwenden](#berechtigungen-und-auditierung-auf-per-ingest-übernommene-dateien-anwenden))
- Nehmen Sie Verzeichnisse mit tabellarischen Daten nicht in den Ingest auf (es gibt kein Ausschlussmuster). Eine laufende Synchronisation ist nicht möglich („Ingest-Verfahren auswählen“)

## Messprotokoll

Das Verhalten dieses Patterns wurde mit Unit-Tests und mit Prüfungen am realen System in AWS bestätigt. Die Prüfungen am realen System liefen vom 2026-11-24 bis 2026-12-10 (UTC) auf FSx for ONTAP (ONTAP 9.19.1P4D1; nur bei den Prüfungen vom 2026-12-08 wurde die Version nicht festgehalten, und die Prüfungen vom 2026-12-09 verwendeten 9.19.1P4D3) in ap-northeast-1. Jeder Punkt vom 2026-12-09 wurde 3 Mal oder öfter ausgeführt (außer den Punkten mit angegebener Anzahl), jeder andere Punkt 1 Mal. Sofern nicht anders angegeben, war das Dateisystem ein Dateisystem der 1. Generation `SINGLE_AZ_1` (128 MBps). Ein Dateisystem der 2. Generation, `MULTI_AZ_2` (384 MBps), wurde nur 1 Mal verwendet. Auch eine SVM mit AD-Beitritt wurde nur 1 Mal verwendet. Sie wurde als Kontrolle auf demselben Dateisystem (1. Generation) wie die SVM ohne AD-Beitritt angelegt (Punkt Active Directory unter „Am realen System bestätigtes Verhalten“). Für die Prüfungen von Berechtigungen und Audit vom 2026-12-09 wurden die SVM mit Arbeitsgruppen-CIFS-Server und die SVM mit AD-Beitritt auf getrennten Dateisystemen angelegt (beide `SINGLE_AZ_1` der 1. Generation). Die Prüfungen zu LDAP, OIDC, UNIX-Audit und Wiederherstellungswartezeit wurden auf einem weiteren Dateisystem angelegt (`SINGLE_AZ_1` der 1. Generation, 1.024 GiB, 128 MBps). Die Schlussfolgerungen: (1) Der Ablauf aus Kopieren, Abgleich, Freigabe, Löschen, Rückholung und Ingest lief durch, (2) Eine Löschung ohne Freigabe, eine Abweichung beim Abgleich der Kopie und eine Änderung während des Wartens auf die Freigabe führten nicht dazu, dass Dateien gelöscht wurden, (3) Was nicht gemessen wurde, steht unter „Nicht Geprüftes“ und „Einschränkungen und ungeprüfte Punkte“. Brauchen Sie die Grundlage der Zahlen, öffnen Sie den folgenden einklappbaren Bereich.

<details>
<summary>Übersicht der Prüfungen, Ergebnisse je Schritt, Nutzung, am realen System bestätigtes Verhalten, Ergebnisse zu Signatur, Ingest, Berechtigungen und Audit sowie zu LDAP und OIDC (ca. 440 Zeilen)</summary>

### Übersicht der Prüfungen

Unter der Überschrift jedes Punktes stehen Umgebung, Bedingungen und das Geprüfte. Sofern nicht anders angegeben, entspricht die Umgebung der des ersten Punktes (Prüfung des vorausgesetzten AWS-Verhaltens).

#### Prüfung des vorausgesetzten AWS-Verhaltens (2026-11-24, 2026-11-26)

Bedingungen: Das von diesem Pattern vorausgesetzte AWS-Verhalten wurde am realen System je 1 Mal geprüft (in dem in der Übersicht genannten Vergleichsmaterial festgehalten, 2026-11-24 und 2026-11-26, ap-northeast-1, 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points UNIX root)

- Mit `ChecksumAlgorithm=SHA256` bei `CopyObject` stimmte `ChecksumSHA256` des Buckets als `FULL_OBJECT` mit dem SHA-256 der Datei überein (bis 8 MiB).
- Beim mehrteiligen Kopieren von 5,5 GiB war SHA-256 `COMPOSITE`, und CRC64NVME stimmte als `FULL_OBJECT` überein.
- Mit einem alten ETag ergibt `--copy-source-if-match` `PreconditionFailed`.
- `DeleteObject` des Access Points unterstützt `If-Match` nicht.
- Bei der SDK-Integration von Step Functions ließ sich der Alias des Access Points als `Bucket` übergeben

#### Unit-Tests und Struktur-Tests

Bedingungen: In diesem Repository geprüft

- Unit-Tests mit moto sowie Struktur-Tests für Zustandsautomaten und IAM.
- Es besteht keine Verbindung zu AWS.
- Berechtigungen und Einstellungen aus den [Voraussetzungen für Bereitstellung und Betrieb](#voraussetzungen-für-bereitstellung-und-betrieb) werden durch die Tests geprüft

#### Durchlauf mit 7 Dateien, darunter 5,5 GiB (2026-11-26)

Bedingungen: Im Durchlauf mit 7 Dateien, darunter 5,5 GiB, je 1 Mal geprüft (2026-11-26, ap-northeast-1, 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points UNIX root, `selection=ATIME`, `GLACIER`, 7 Dateien)

- Mit der ONTAP-REST-API ließen sich die Auswahl nach `accessed_time` und das Erfassen von uid, gid, mode, mtime und atime durchführen. Die Wurzel ist die Wurzel des Volumes, und dem Pfad wird kein Schrägstrich vorangestellt. `unix_permissions` kam als Ganzzahl `640` zurück
- `ItemReader` und `ResultWriter` der Distributed Map funktionierten
- Fargate führte das mehrteilige Kopieren von 5,5 GiB (mit `CopySourceIfMatch`) aus, und CRC64NVME stimmte mit dem Ledger überein
- Lambda berechnete den Hash von 5,3 GB (etwa 4,94 GiB) in 69,8 Sekunden (Speicher 2048 MB, genutzt 152 MB)
- Die zweite Kopie wurde angelegt und bestand den Abgleich
- Nach der Freigabe wurden die 6 freigegebenen Dateien `DELETED`
- Eine Datei, die während des Wartens auf die Freigabe per NFS umgeschrieben wurde, wurde `CHANGED` und nicht gelöscht
- Bei Ablehnung der Freigabe wurde nichts gelöscht
- Die Rückholung mit `Expedited` (einschließlich der Datei mit 5,5 GiB) lief durch, und die SHA-256 der 6 zurückgeholten Dateien stimmten überein. Die übrige 1 der 7 Dateien war bereits umgeschrieben und wurde weder gelöscht noch zurückgeholt
- Mit `reapply.sh` kamen uid, gid, mode und mtime auf die ursprünglichen Werte zurück

#### Durchlauf zur Prüfung von Ausschlüssen und Freigabe (2026-11-26)

Bedingungen: Im Durchlauf zur Prüfung von Ausschlüssen und Freigabe je 1 Mal geprüft (2026-11-26, ap-northeast-1, 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points UNIX root, `GLACIER`, mit zweiter Kopie. Der Dry Run mit `selection=ATIME`, der Produktivlauf mit `selection=MTIME` und dem Erfassen von Attributen über ONTAP REST. Dateien von 64 B bis 1 MiB und eine Sparse-Datei mit 51 GiB)

Dieser Durchlauf prüfte Punkte, die der Durchlauf mit 7 Dateien, darunter 5,5 GiB, nicht geprüft hatte.

- Bei der Auswahl mit `maxFiles=50` wurden 3 Dateien mit 64 B und 1 Datei mit 131.071 B wegen der Mindestgröße ausgenommen, und 131.073 B blieb erhalten
- Dateien mit `*.vmdk` und Dateien mit dem für die Sicherung angegebenen Präfix wurden von der Auswahl ausgenommen
- Die Sparse-Datei mit 51 GiB erschien im Ledger als `SKIPPED_TOO_LARGE` und wurde nicht kopiert
- Ein bereits verwendeter `runId` und eine Produktiveingabe ohne `requestedBy` stoppten mit einem Eingabefehler
- Die Freigabe mit demselben ARN wie die startende Identität ergab `APPROVAL_REFUSED`, und nichts wurde gelöscht
- Ein direkter Aufruf der Funktion `delete` ohne Freigabe ergab `NOT_APPROVED`, und nichts wurde gelöscht
- Mit der Freigabe durch eine andere Identität wurden 3 Dateien gelöscht, und 1 Datei, die während des Wartens auf die Freigabe umgeschrieben wurde, blieb als `CHANGED` stehen
- Beim Abgleich nach der Rückholung wurden 3 Dateien `RESTORE_VERIFIED`
- Der Alarm konnte in ein mit KMS verschlüsseltes Thema veröffentlichen

#### Prüfung des direkten Aufrufs der Löschfunktion (2026-11-26)

Bedingungen: Bei der Prüfung der direkten Aufrufe je 1 Mal geprüft (2026-11-26, derselbe Access Point desselben Kontos, `selection=MTIME`, `GLACIER`, ohne Fargate, 8 Dateien zu je 256 KiB, `MapConcurrency=1`)

- Stoppte man die Ausführung unmittelbar nach der Freigabe, blieben Einträge mit `APPROVED` übrig.
- Ein direkter Aufruf der Funktion `delete` für diese Einträge ergab mit dem `claim` einer anderen Ausführung `NOT_APPROVED` (`approval not current`) und auch mit dem `claim` mit dem ARN der gestoppten Ausführung selbst `NOT_APPROVED` (`claiming execution is not running`), und in beiden Fällen wurde nichts gelöscht.
- `reconcile` setzte die übrig gebliebenen Einträge auf `VERIFIED` zurück.
- Bei der normalen Löschung einer laufenden Ausführung wurden alle freigegebenen Einträge `DELETED`.
- Nach der Freigabe und nach der Ablehnung war der Parameter mit dem Task-Token verschwunden.
- Das Token war mit dem KMS-Schlüssel des Stacks verschlüsselt

#### Prüfung des Weges von Freigabe und Rückholung (2026-11-28)

Bedingungen: Bei der Prüfung des Weges von Freigabe und Rückholung je 1 Mal geprüft (2026-11-28, ap-northeast-1, 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points UNIX root, `GLACIER`, mit zweiter Kopie, mit Fargate, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`)

- Bei der Freigabe mit einer eigens dafür angelegten temporären IAM-Rolle wurden 3 Dateien (darunter 5,5 GiB) `DELETED`.
- Die Freigabe durch dieselbe Identität wie die startende war `APPROVAL_REFUSED`.
- In CloudTrail war `userIdentity` von `SendTaskSuccess` (Verwaltungsereignis) bei der akzeptierten Freigabe die Freigaberolle und bei der abgelehnten Freigabe die startende Identität.
- Die 11 `DeleteObject`-Ereignisse (Datenereignisse eines Trails mit `resources.type` gleich `AWS::S3::AccessPoint`) stammten alle von der Rolle der Funktion `delete`, und `resources` enthielt `AWS::FSx::Volume`, `AWS::S3::AccessPoint` und `AWS::S3::Object`.
- Bei der Rückholung der Datei mit 5,5 GiB führte die Fargate-Aufgabe das Kopieren und den Abgleich nach der Rückholung aus, und es ergab sich `RESTORE_VERIFIED` (SHA-256 stimmte mit dem vorher per NFS festgehaltenen Wert überein).
- Eine Wiederholung der Löschung mit dem `claim` einer laufenden Ausführung setzte eine bereits gelöschte Datei auf `DELETED` (`already gone on retry`).
- Startete man eine mit `COMPLETED_WITH_ERRORS` beendete Ausführung mit `"resume": true`, setzte `reconcile` 1 bereits gelöschten Eintrag auf `DELETED` und 1 übrig gebliebenen auf `VERIFIED`, und nach der Freigabe wurde dieser 1 Eintrag gelöscht.
- Ein Eintrag mit `APPROVED`, dessen Freigabe über 1 Stunde zurücklag, ergab auch mit dem `claim` einer laufenden Ausführung `NOT_APPROVED` (`approval not current`), und die Kontrolle mit einer Freigabezeit unmittelbar davor war `DELETED`.
- Wartete die Freigabe etwa 69 Minuten, ging `ApprovalPendingAlarm` auf `ALARM`, und die Benachrichtigung kam an.
- Wurde an einem gelöschten Pfad per NFS eine andere Datei angelegt und dann zurückgeholt, ergab das `EXISTS`, und das SHA-256 der NFS-Datei änderte sich nicht.
- Wurde die Kopie im Archiv-Bucket durch eine Version mit anderem Inhalt ersetzt und dann zurückgeholt, ergab das `RESTORE_MISMATCH`, und `RestoreMismatchAlarm` ging auf `ALARM`.
- Wurde die ursprüngliche Version wieder zur neuesten gemacht und mit `"retryMismatched": true` zurückgeholt, ergab das `RESTORE_VERIFIED`.
- Ein Dry Run mit `selection=ATIME` 12 Sekunden und etwa 5 Minuten, nachdem atime per `touch -d` auf das Jahr 2020 gesetzt worden war, wählte beide Male 2 Dateien

#### Prüfung der Freigabesignatur (2026-11-29)

Bedingungen: Bei der Prüfung der Freigabesignatur je 1 Mal geprüft (2026-11-29, ap-northeast-1, 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points UNIX root, `selection=MTIME`, `GLACIER`, ohne zweite Kopie, ohne Fargate, Dateien zu 256 KiB, `ApprovalSigning=true`)

- Geprüft wurden das Erzeugen eines signierten Freigabeeintrags, die Prüfung vor dem Löschen, die Ausführung des Audit-Werkzeugs und der Abgleich mit CloudTrail. Das Ergebnis steht unter „[Ergebnis der Prüfung der Freigabesignatur](#ergebnis-der-prüfung-der-freigabesignatur)“

#### Zusätzliche Prüfungen (2026-11-29 bis 2026-11-30 UTC)

Bedingungen: Zusätzliche Prüfungen je 1 Mal (2026-11-29 bis 2026-11-30 UTC, sofern nicht anders angegeben ap-northeast-1, 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, Volume im UNIX-Stil, Benutzer des Access Points UNIX root, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, sofern nicht anders angegeben `MapConcurrency=1`)

- Geprüft wurde, dass das Warten auf die Freigabe mit `States.Timeout` endet und dass die Funktion `watchdog` übrig gebliebene Task-Token löscht
- Die Wartezeiten der Rückholung mit `Standard` und `Bulk` wurden gemessen
- Läufe mit 1.000 Dateien zu je 256 KiB wurden mit `MapConcurrency` 1 und 10 gemessen
- Aus einem Volume-Snapshot wurde geprüft, dass sich gelöschte Dateien lesen lassen und wie viel Kapazität nach dem Löschen zurückkommt
- Etwa 10 Sekunden nach `touch -a` wurde 10 Mal ein Dry Run mit `selection=ATIME` ausgeführt und geprüft, ob die Datei gewählt wird
- Signierte Einträge und der Anfang der Kette im Ledger wurden ersetzt, wiederhergestellt und gelöscht, um die Erkennung zu prüfen
- Auf Multi-AZ der 2. Generation, mit einem UNIX-Benutzer außer root und auf einem Volume im NTFS-Stil mit einem lokalen Windows-Benutzer wurden die Ergebnisse von Archivierung, Löschung und Rückholung geprüft
- Eine Datei mit 51 GiB wurde vom Access Point in den Bucket kopiert
- Die Ergebnisse stehen in den folgenden Abschnitten und unter „[Ergebnis der Prüfung der Freigabesignatur](#ergebnis-der-prüfung-der-freigabesignatur)“

#### Prüfungen mit geänderten Einstellungen (2026-12-06 UTC)

Bedingungen: Je 1 Mal geprüft (2026-12-06 UTC. Die Umgebung entspricht dem ersten Punkt, das Dateisystem hat 128 MBps, sofern nicht anders angegeben `ApprovalSigning=true`)

- Ohne Richtlinie am Access Point lief der Ablauf von der Freigabe bis zum Löschen allein mit den IAM-Rollen des Stacks im selben Konto durch (2 Dateien zu je 256 KiB, `DEEP_ARCHIVE`)
- 2 Dateien zu je 256 KiB in S3 Glacier Deep Archive wurden mit `Standard` und `MapConcurrency` 4 zurückgeholt. Beide waren `RESTORE_VERIFIED` (das per NFS gelesene SHA-256 stimmte mit dem Ledger überein), mit Eigentümer 0:1, Modus 644 und dem Ergebnis `COMPLETED`
- Ein Dry Run mit 4 Dateien zu je 2 GiB (`GLACIER`) wurde mit `MapConcurrency` 4 und 1 ausgeführt, und die Latenz eines NFSv3-Probes auf demselben Volume wurde gemessen
- Geprüft wurde, dass sich aus einem SnapMirror-Ziel (innerhalb derselben SVM, `MirrorAllSnapshots`) zurückholen lässt und wie lange gelöschte Dateien im Ziel bleiben
- Auf einer SVM mit Active-Directory-Beitritt (AWS Managed Microsoft AD, Volume im NTFS-Stil) wurde geprüft, dass es von der Archivierung bis zur Rückholung durchläuft, und der Fehler, wenn der Domänencontroller nicht erreicht wird
- Mit `allowOversize: true` liefen Auswahl, Hash-Berechnung, Kopieren und Löschung nach der Freigabe einer Datei mit 51 GiB durch
- Die Abrechnung der 2 Läufe mit 1.000 Dateien vom 2026-11-30 UTC wurde in Cost Explorer gelesen
- Die Ergebnisse stehen in den folgenden Abschnitten

#### Prüfung des Ingest-Prozesses (2026-12-07 UTC)

Bedingungen: Je 1 Mal geprüft (2026-12-07 UTC. Die Umgebung entspricht dem ersten Punkt, das Dateisystem hat 128 MBps, ein für diese Prüfung angelegtes neues Volume im UNIX-Stil, `ApprovalSigning=true`, `RestorePollMinutes=1`)

- 64 B und 1 MiB aus S3 Standard wurden ohne Freigabe und mit Freigabe importiert
- Weder bei Ablehnung der Freigabe noch bei Freigabe durch den Starter selbst noch bei Zeitüberschreitung der Freigabe wurde etwas kopiert
- 256 KiB aus S3 Glacier Flexible Retrieval wurden mit `Expedited` importiert
- Gab es auf dem Access Point denselben Schlüssel, wurde `EXISTS` festgehalten und nicht überschrieben
- Ein Objekt mit POSIX-Metadaten wurde importiert und `reapply.sh` per NFS ausgeführt
- 10 MiB, die mit einem mehrteiligen SHA-256 abgelegt waren (nicht als Gesamtwert verwendbar), wurden importiert
- Objekte über 50 GiB (etwa 50,8 GiB) und über 5 GiB mit Fargate (etwa 5,08 GiB) wurden importiert
- Das Ergebnis steht unter „[Ergebnis der Prüfung des Ingest](#ergebnis-der-prüfung-des-ingest)“

#### Prüfung der geänderten Version am realen System (2026-12-08 UTC)

Bedingungen: Je 1 Mal geprüft (2026-12-08 UTC, ap-northeast-1, 1. Generation `SINGLE_AZ_1` (128 MBps), Volume im UNIX-Stil, Benutzer des Access Points UNIX root. Die ONTAP-Version wurde bei dieser Prüfung nicht festgehalten. Die Rollen der startenden und der freigebenden Person waren getrennt und wurden in getrennten Sitzungen angenommen, `RequireSeparateApprover=true`, `ApprovalSigning=true`, `ApprovalValidityHours=24`. Bereitgestellt war die Fassung vor der Behebung der unten genannten Mängel)

- Vom Freigeben bis zum Löschen, `NOT_VERIFIED`, `MANIFEST_CHANGED` und ein `resume` mit Signatur wurden in der Richtung der Archivierung geprüft
- `EXISTS` und `FAILED` der Rückholung und die Ablehnung von `RestorePollMinutes=1` wurden in der Richtung der Rückholung geprüft
- Fehlgeschlagene Signatur beim Ingest, Ingest ohne Signatur, abgelaufene Freigabe (nachgestellt durch Umschreiben der Freigabezeit), 1.000 Dateien und `INGEST_MISMATCH` wurden in der Richtung des Ingest geprüft
- Das Audit-Werkzeug wurde für die gesamte Kette und für parallele Freigaben ausgeführt
- Geprüft wurden die Aktualisierung von ATIME und die Verzögerung, bis sie in der Dateiliste von ONTAP erscheint, das ETag nach `chown` und `chmod` und die Klasse alter Versionen in einem Bucket mit aktivierter Versionierung
- Beim Ingest wurde die Zeit bis zum Ende der Wiederherstellung bei S3 Glacier Flexible Retrieval `Standard` mit `MapConcurrency` 1 und 4 gemessen. Je 5 Dateien, `ApprovalValidityHours=24`. Bei beiden Läufen war `ApprovalSigning` während der Prüfung umgeschaltet worden, daher wurden alle Dateien nach der Wiederherstellung von der Signaturprüfung abgelehnt
- Das Ergebnis steht unter „[Ergebnis der Prüfung der geänderten Version](#ergebnis-der-prüfung-der-geänderten-version)“

#### Prüfung von Berechtigungen und Auditierung bei aufgenommenen Dateien (2026-12-09 UTC)

Bedingungen: ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps), Volumes mit dem Stil NTFS und ein WINDOWS-Benutzer als Benutzer des Access Points. Die SVM mit Arbeitsgruppen-CIFS-Server und die SVM mit AD-Beitritt liegen auf getrennten Dateisystemen. Der Windows-Client ist Windows Server 2022 (t3.large). Jeder Punkt wurde 3 Mal oder öfter ausgeführt (außer wo die Anzahl angegeben ist).

- Mit Windows und ONTAP REST wurden Eigentümer und ACL von Dateien gelesen, die per `CopyObject` aufgenommen wurden (Kontrolle: `PutObject`).
- Zuerst wurde eine ACL auf dem Elternverzeichnis gesetzt, dann aufgenommen, und die ACL der neuen Dateien und Verzeichnisse gelesen. Zusätzlich wurde in ein Kontroll-Elternverzeichnis aufgenommen, dessen ACL den Benutzer des Access Points nicht enthielt.
- Im selben Lauf wurde über SMB geprüft, ob ein erlaubter und ein nicht erlaubter Benutzer dieselbe Datei öffnen können.
- Das ONTAP-Audit wurde aktiviert, und die Einträge des S3-Pfads und des SMB-Pfads wurden unter einem Elternverzeichnis mit SACL und unter einem ohne SACL (Kontrolle) gelesen.
- Die CloudTrail-Datenereignisse wurden aus dem S3-Bucket der Zustellung gelesen.
- Es wurden Objekte mit POSIX-Metadaten aufgenommen.
- Auf dem Arbeitsgruppen-Server wurde der Zustandsautomat `ingest` 1 Mal mit 5 Dateien ausgeführt. Auf der SVM mit AD-Beitritt wurde der Domänencontroller 1 Mal unerreichbar gemacht.
- Die Ergebnisse stehen unter „[Ergebnis der Prüfung von Berechtigungen und Auditierung](#ergebnis-der-prüfung-von-berechtigungen-und-auditierung)“.

### Umgebung des Durchlaufs und Ergebnisse je Schritt

Die Umgebung ist ap-northeast-1, ein FSx-for-ONTAP-Dateisystem der 1. Generation `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, ein Volume mit UNIX-Sicherheitsstil, und der Dateisystembenutzer des Access Points ist UNIX root. Ausgeführt wurde am 2026-11-26 (Uhrzeiten in japanischer Zeit), jeder Schritt nur 1 Mal. Die Konfiguration war `selection=ATIME`, `GLACIER`, mit zweiter Kopie, Fargate mit arm64, 2 vCPU und 8 GiB. Die Daten waren 6 kleine Dateien (3 mit 64 B, 3 mit 8 MiB. Eigentümer 1234:5678, Modus 640, mtime und atime 2020-01-02) und 1 Datei mit 5.905.580.032 B.

| Schritt | Ergebnis | Dauer |
|---|---|---|
| 1. Bereitstellung | Erfolgreich | |
| 2. Dry Run (`dryRun=true`) | Erfolgreich. Alle 7 Dateien `VERIFIED` (SHA-256 stimmt bei 6 überein, CRC64NVME bei 1), auch die zweite Kopie `VERIFIED`. 0 Bytes gelöscht, und per NFS blieben alle 7 Dateien erhalten | 244 Sekunden (einschließlich etwa 70 Sekunden Wartezeit auf die Freigabe) |
| 3. Umschreiben während des Wartens auf die Freigabe | Per NFS wurden bei 1 Datei 4 KiB bei gleicher Größe überschrieben (mtime wurde aktualisiert). Nach der Freigabe wurde sie `CHANGED` (ETag oder Größe passten nicht) und nicht gelöscht | |
| 4. Produktivlauf (`dryRun=false`) und Freigabe | 6 Dateien `DELETED`, 1 Datei `CHANGED`. `bytesDeleted` ist 5.922.357.440. Per NFS verschwanden 6 Dateien, und nur die umgeschriebene 1 Datei blieb | 310 Sekunden (172 Sekunden bis zur Freigabeanfrage, etwa 6 Sekunden von der Freigabe bis zum Abschluss) |
| 5. Rückholung (`tier=Expedited`, `days=1`) | 6 Dateien `RESTORED` (darunter 5,5 GiB). SHA-256 stimmte bei allen 6 Dateien mit dem Wert überein, der vor Schritt 1 per NFS festgehalten worden war. Die 1 Datei mit `CHANGED` ist nicht betroffen | 287 Sekunden (die 5 kleinen Dateien etwa 2,5 Minuten, das Fargate-Kopieren der 5,5 GiB 2 Minuten 38 Sekunden) |
| 6. Ablehnung der Freigabe (`send-task-failure`) | Die Ausführung endete mit `REJECTED_OR_TIMED_OUT`, und 3 Dateien blieben `VERIFIED`. `deletedBy` ist leer, und per NFS blieben alle 3 Dateien erhalten | 16 Sekunden |
| Zusatz: Hash von 5,3 GB (etwa 4,94 GiB) mit Lambda | `VERIFIED` (SHA-256 stimmt mit dem NFS-Wert überein), auch die zweite Kopie `VERIFIED` | Funktion `record` 69,8 Sekunden (Speicher auf 2048 MB eingestellt, genutzt 152 MB) |
| Zusatz: Doppelte Wiederherstellungsanfrage | Die zweite ergab HTTP 409 `RestoreAlreadyInProgress`. Die SDK-Integration von Step Functions gibt sie als `S3.S3Exception` zurück | |

Der Rückbau löschte alle Ressourcen, und das wurde durch Zurücklesen geprüft.

### Nutzung (eine Ausführung. Keine Abrechnung)

| Lauf | Anzahl Dateien | Dauer | Zustandsübergänge (übergeordnet + untergeordnete Map-Ausführung) | Fargate-Aufgabe |
|---|---|---|---|---|
| Dry Run | 7 | 244 Sekunden | 12 + 107 = 119 | 2 Mal (Hash und Kopieren 96 Sekunden, zweite Kopie 35 Sekunden) |
| Produktivlauf | 7 | 310 Sekunden | 13 + 114 = 127 | 2 Mal (94 Sekunden, 35 Sekunden) |
| Rückholung | 6 | 287 Sekunden | 4 + 103 = 107 | 1 Mal (156 Sekunden) |
| Ablehnung | 3 | 16 Sekunden | 10 + 45 = 55 | 0 Mal |

- Gesamte Laufzeit von Lambda (CloudWatch. Einschließlich fehlgeschlagener Ausführungen, ohne die Ausführung mit 4,94 GiB): `select` 13 Mal 5,9 Sekunden, `ontap_rest` 11 Mal 13,4 Sekunden (2 Mal fehlgeschlagen), `record` 17 Mal 11,7 Sekunden, `ledger` 34 Mal 9,1 Sekunden, `approval` 6 Mal 4,3 Sekunden, `delete` 7 Mal 5,6 Sekunden, `summarize` 5 Mal 5,1 Sekunden, `restore` 26 Mal 9,2 Sekunden
- Fargate: 5 Aufgaben mit insgesamt etwa 416 Sekunden (2 vCPU, 8 GiB, arm64). DynamoDB (On-Demand) 68,5 RCU beim Lesen und 74 WCU beim Schreiben (Summe aller Läufe). Die Fargate-Sekunden der Rückholung in dieser Tabelle (156 Sekunden) und die Dauer des Kopierens der 5,5 GiB in der Schritttabelle (2 Minuten 38 Sekunden) weichen um 2 Sekunden voneinander ab. Wie jeder Wert erhoben wurde, ist nicht festgehalten, daher lässt sich nicht entscheiden, welcher stimmt
- Die Zahl der S3-Anfragen wurde nur bei den 2 Läufen mit 1.000 Dateien weiter unten gemessen. Bei den übrigen Läufen wurde nicht gemessen (die Anfragemetriken waren nicht aktiviert)
Die Zustandsübergänge des Durchlaufs zur Prüfung von Ausschlüssen und Freigabe (2026-11-26, kleine Dateien, mit zweiter Kopie, `MapConcurrency=2`) sind die folgenden. Es sind je 1 Messung, und sie hängen von Dateigröße und Weg ab.

| Lauf | Zieldateien | Dauer | Zustandsübergänge (übergeordnet + untergeordnete Map-Ausführung) | Je Datei |
|---|---|---|---|---|
| Dry Run | 4 | 66 Sekunden (einschließlich etwa 20 Sekunden Wartezeit auf die Freigabe) | 12 + 60 = 72 | 18 |
| Produktivlauf (3 gelöscht, 1 `CHANGED`) | 4 | 45 Sekunden (einschließlich Wartezeit auf die Freigabe) | 14 + 64 = 78 | 19,5 |
| Rückholung (Expedited, mit Abgleich, 1 `EXISTS`) | 4 | 192 Sekunden | 4 + 52 = 56 | 14 |

1.000 Dateien zu je 256 KiB, Produktivlauf einschließlich Freigabe (2026-11-29 bis 2026-11-30 UTC, `selection=MTIME`, `GLACIER`). Je Einstellung 1 Messung.

| `MapConcurrency` | Vom Start bis zur Freigabeanfrage | Gesamtdauer |
|---|---|---|
| 1 | 36 Minuten | 69 Minuten 10 Sekunden |
| 10 | 3 Minuten 37 Sekunden | 7 Minuten 7 Sekunden |

Je Lauf gab es bei `record`, `ledger` und `delete` je 1.000 Lambda-Aufrufe. Die CloudTrail-Datenereignisse des Access Points waren `GetObject` 2.000, `HeadObject` 3.000 (beim Lauf mit `MapConcurrency` 10 waren es 2.997. Zum Zeitpunkt der Zählung waren einige Protokolldateien noch nicht eingetroffen), `DeleteObject` 1.000, `CopyObject` 1.000 (als Quelle) und `ListObjects` 2. Die Anfragemetriken des Archiv-Buckets waren PUT etwa 1.012, HEAD 1.010 bis 1.142 und GET 1.007. Die Abrechnung steht unter „Kostenschätzung“. Die Messung mit `MapConcurrency` 10 betrifft Dateien zu 256 KiB. Das Ergebnis beim Lesen großer Dateien mit hoher Parallelität steht unter „Performance Considerations“.

### Am realen System bestätigtes Verhalten

Das ist Verhalten, das der Entwurf des Patterns voraussetzt.
- Bei `selection=ATIME` aktualisiert das Lesen des Patterns selbst `accessed_time` (das nach einem Dry Run per NFS gelesene atime war der Ausführungszeitpunkt. 2026-11-26, 1 Messung). Führen Sie einmal einen Lauf mit `dryRun=true` aus, wird durch das Lesen bei der Hash-Berechnung das atime der Datei auf den Ausführungszeitpunkt gesetzt, und ein Lauf mit `dryRun=false` mit derselben Eingabe wählt sie möglicherweise nicht mehr. Mit 0 Dateien endeten die 2 Läufe am 2026-11-26 (ein Produktivlauf mit derselben Eingabe unmittelbar nach dem Dry Run und ein Lauf etwa 10 Sekunden, nachdem das atime mit `touch -d` zurückgesetzt worden war). In einem anderen Durchlauf mit 7 Dateien wählte der Produktivlauf unmittelbar nach dem Dry Run 7 Dateien, ohne dass festgehalten ist, dass das atime zurückgesetzt wurde. Die Ursache wurde nicht ermittelt. Wenn Sie unmittelbar nach dem Dry Run mit denselben Kandidaten einen Produktivlauf starten, verwenden Sie `selection=MTIME` (`LastModified` ändert sich durch Lesen nicht). Die Prüfung, einen Dry Run mit `selection=ATIME` etwa 10 Sekunden nach `touch -a` auszuführen, wählte in 10 von 10 Fällen 2 Dateien (die 2 Fälle mit 0 Dateien ließen sich nicht reproduzieren). Auch das Kopieren des Dry Runs liest die Datei, daher ist atime der Zeitpunkt des Lesens. Bei der Messung am 2026-12-08 wurde die Bedingung, unter der die erneute Auswahl nach einem Dry Run 0 Dateien ergibt, in 3 von 3 Fällen reproduziert (Beschreibung von `selection=ATIME` unter „Ablauf der Verarbeitung“). Von den 0-Dateien-Ergebnissen vom 2026-11-26 liegt der Produktivlauf unmittelbar nach dem Dry Run unter derselben Bedingung, dass aber der Produktivlauf unter derselben Bedingung im Durchlauf mit 7 Dateien 7 Dateien wählte, ist nicht erklärt
- Zum ETag: Die offizielle Angabe und die Messung in dieser Umgebung lauten wie folgt. Die offizielle Seite ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), abgerufen am 2026-11-26) schreibt "The ETag reflects changes only to the contents of an object, not its metadata". In einer Messung in dieser Umgebung lieferten 3 Dateien mit gleicher Größe und gleichem mtime, aber unterschiedlichem Inhalt, dasselbe ETag. Das Pattern behandelt daher eine inhaltliche Änderung, die Größe und mtime nicht ändert, als etwas, das die Prüfung von ETag und Größe vor dem Löschen nicht findet. Ein Umschreiben, bei dem die Größe gleich blieb und mtime während des Wartens auf die Freigabe aktualisiert wurde, wurde erkannt (Schritt 3 im Durchlauf mit 7 Dateien, darunter 5,5 GiB, und der Produktivlauf im Durchlauf zur Prüfung von Ausschlüssen und Freigabe)
- Löscht man über den Access Point die letzte Datei, verschwindet auch das leer gewordene übergeordnete Verzeichnis (im Durchlauf zur Prüfung von Ausschlüssen und Freigabe bestätigt). `CopyObject` der Rückholung legt das übergeordnete Verzeichnis neu an
- Die zurückgeholte Datei hatte den Eigentümer 0:1, den Modus 644 und als Änderungszeit den Zeitpunkt der Rückholung. Führte man das erzeugte `reapply.sh` als root auf einem Host mit per NFS eingehängtem Volume aus, kamen die ursprünglichen uid, gid, mode und mtime (1234:5678, 640, 2020-01-02 03:04:05) zurück, und das SHA-256 des Inhalts änderte sich nicht
- Der Zustandsautomat der Rückholung wählt auch Dateien, die als `CHANGED` stehen geblieben sind, wenn es eine Kopie im Archiv-Bucket gibt. Gibt es auf dem Access Point denselben Schlüssel, bleibt es bei `EXISTS`, und es wird nicht überschrieben (1 Eintrag bei der Rückholung im Durchlauf zur Prüfung von Ausschlüssen und Freigabe bestätigt)
- Bei der Rückholung der 5,5 GiB wurde die Anfrage mit `Expedited` angenommen, und der Abschluss kam nach etwa 4 Minuten oder früher
- Eine nicht freigegebene Ausführung endete mit `ApprovalTimeoutHours=1` nach 1 Stunde 0 Minuten 11 Sekunden Warten auf die Freigabe mit `States.Timeout`, ging zur Ablehnung durch `summarize` weiter und endete mit `SUCCEEDED`. Die Einträge blieben `VERIFIED`, die Dateien blieben auf dem Volume, und den Parameter mit dem Task-Token hatte `summarize` gelöscht
- Eine Ausführung, die während des Wartens auf die Freigabe gestoppt wurde, ließ das Task-Token zurück. Die Funktion `watchdog` löschte es 2 Stunden 14 Minuten nach dem Speichern (Freigabe-Timeout von 1 Stunde plus 1 Stunde, Zeitplan alle 15 Minuten). Das wurde am CloudTrail-Ereignis `DeleteParameter` (von der Rolle der Funktion `watchdog`) bestätigt
- Hatte man vor dem Löschen einen Snapshot des Volumes erstellt, ließ sich die gelöschte Datei per NFS unter `.snapshot/<name>/<path>` und auf dem Access Point mit dem Schlüssel `.snapshot/<name>/<path>` lesen. Beim Zurückholen per NFS mit `cp -p` blieben Eigentümer, Modus und mtime erhalten. Beim Zurückholen mit `CopyObject` vom Schlüssel `.snapshot/...` über den Access Point waren der Eigentümer der Benutzer des Access Points (0:1, 644) und mtime der Zeitpunkt des Kopierens. Das SHA-256 stimmte in beiden Fällen überein.
- Gab es keinen Snapshot, der nach dem Schreiben der Datei erstellt wurde, kam beim Löschen einer Datei mit 1 GiB die Kapazität innerhalb von 10 Sekunden zurück. Mit diesem Snapshot betrug die Nutzung durch den Snapshot 1.253 MiB und überschritt die 1.024 MiB Snapshot-Reserve, und etwa 229 MiB gingen in die Auslastung des Volumes ein. Das passt dazu, dass etwa 240 MiB Auslastung übrig blieben
- Ist der Dateisystembenutzer des Access Points ein UNIX-Benutzer außer root (`pcuser`, uid 65534), wurden Dateien in den Verzeichnissen dieses Benutzers gelöscht. In einem Verzeichnis 755 mit Eigentümer root gelang das Kopieren, aber `DeleteObject` ergab `AccessDenied`, der Eintrag blieb `DELETING`, die Ausführung endete mit `SUCCEEDED`, das Ergebnis von `summarize` war `COMPLETED_WITH_ERRORS`, und die Datei blieb erhalten
- Auf Multi-AZ der 2. Generation (`MULTI_AZ_2`, 1 HA-Paar, 384 MBps, ONTAP 9.19.1P4D1) liefen Archivierung, Freigabe, Löschung und Rückholung mit `Expedited` von 3 Dateien durch und ergaben `RESTORE_VERIFIED`. Auf einem Volume im NTFS-Stil (ein Access Point mit einem lokalen Windows-Benutzer eines CIFS-Servers in einer Arbeitsgruppe ohne Active-Directory-Beitritt) liefen Archivierung, Löschung und Rückholung mit `Expedited` von 3 Dateien durch, und das SHA-256 stimmte mit der Originaldatei überein.
- Eine Datei mit 51 GiB (54.760.833.024 B) wurde mit `aws s3 cp` vom Access Point in einen Allzweck-Bucket kopiert (mehrteiliges Kopieren mit 6.528 Teilen von `UploadPartCopy` zu je 8 MiB). Es dauerte 3 Minuten 9 Sekunden, über die NIC des Clients liefen 25 MB, und das SHA-256 der Kopie stimmte überein. Das ist keine Prüfung durch das Pattern selbst. Das Pattern schließt Dateien über 50 GiB ohne `allowOversize` aus
- Auch ohne Richtlinie am Access Point (`NoSuchAccessPointPolicy`) liefen im selben Konto Freigabe, Auswahl, Kopieren, `HeadObject` und Löschen allein mit den IAM-Rollen des Stacks durch (2 Dateien zu je 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, 1 Messung). Die von `tools/render_access_point_policy.py` erzeugte Richtlinie ist daher innerhalb desselben Kontos keine Voraussetzung, sondern eine zusätzliche Einschränkung der Berechtigungen
- Ein SnapMirror-Ziel (innerhalb derselben SVM, Richtlinie `MirrorAllSnapshots`, DP-Volume). Auch nachdem das Pattern 3 Dateien gelöscht hatte, blieben diese 3 Dateien bis zur nächsten Aktualisierung im Ziel. Beim Zurückholen per NFS mit `cp -p` blieben Eigentümer, Modus und mtime erhalten, und das SHA-256 stimmte überein. Nach einer Aktualisierung waren die gelöschten Dateien nicht mehr im aktiven Dateisystem des Ziels. Im vorherigen SnapMirror-Snapshot waren sie, im neuen Snapshot nicht. Beobachtet wurden bisher diese 2 Fälle (1 Mal). Der Zustand nach 2 oder mehr Aktualisierungen und das Verhalten mit einer Richtlinie, die Snapshots aufbewahrt, wurden nicht gemessen. Wir gehen davon aus, dass gelöschte Dateien nur dann dauerhaft im Ziel bleiben, wenn ein Mechanismus Snapshots aufbewahrt, die diese Dateien enthalten (etwa Snapshots, die auf der Quellseite aufbewahrt werden) (nicht geprüft)
- Auf einer SVM mit Active-Directory-Beitritt (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` ist "Domain Admins", mit Zwischen-OU, Volume im NTFS-Stil, Benutzer des Access Points ist ein Domänenbenutzer) liefen Archivierung, Freigabe, Löschung und Rückholung mit `Expedited` von 3 Dateien durch und ergaben `RESTORE_VERIFIED`, mit übereinstimmendem SHA-256. Nahm man alle eingehenden Regeln der Sicherheitsgruppe des Directory-Controllers zurück, sodass der Domänencontroller nicht mehr erreichbar war, liefen Operationen etwa 3 bis 5 Minuten weiter durch, danach scheiterten `ListObjectsV2`, `GetObject` und `PutObject` auf diesen Access Point nicht mit `AccessDenied`, sondern mit `InvalidBucketState` ("The request is not valid for the current state of the bucket"), und `HeadBucket` lieferte abwechselnd Erfolg und `409 Conflict`. Der Access Point der SVM ohne AD-Beitritt auf demselben Dateisystem lief weiter (Kontrolle). Nach dem Zurücksetzen der Regeln erholte es sich innerhalb von 5 Minuten. In einer Sitzung 2 Mal beobachtet (ONTAP 9.19.1P4D1)
- Mit `allowOversize: true` wurde eine Datei mit 51 GiB (54.760.833.024 B) durch das Pattern geführt (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). Auswahl, Hash-Berechnung und Kopieren liefen auf Fargate, und vom Start bis zur Freigabeanfrage vergingen 13 Minuten. Das SHA-256 im Ledger stimmte mit dem per NFS berechneten Wert überein, das Objekt im Archiv-Bucket hatte dieselbe Länge und ein CRC64NVME, und nach der Freigabe wurde es `DELETED` (1 Messung). Die Rückholung dieser Datei mit `Standard` (`GLACIER`) war etwa 3 Stunden 5 Minuten nach der Anfrage abgeschlossen (1 Messung)

#### Prüfung von LDAP-UNIX-Benutzern, Auditierung von UNIX-Volumes, Wiederherstellungswartezeit und OIDC (2026-12-09 UTC)
Bedingungen: ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps), ein Volume im UNIX-Stil (Standardbenutzer des Access Points ist root) und ein Volume im NTFS-Stil (CIFS-Server in einer Arbeitsgruppe). Der Client war Amazon Linux 2023 (t3.large). Der LDAP-Server war OpenLDAP 2.6.10 auf Ubuntu 24.04 (t3.small), unverschlüsselt, anonym. Die Anzahl je Punkt steht in den Ergebnistabellen
- Es wurden das Anlegen eines Access Points mit einem LDAP-UNIX-Benutzer als `UnixUser`, Eigentümer, Modus, das Anhalten des LDAP-Servers und die Änderung von `uidNumber` geprüft
- Auf einem Volume im UNIX-Stil wurden NFSv4-Audit-ACEs gesetzt, und die ONTAP-Audit-Einträge für S3- und NFS-Operationen wurden gelesen
- Ein Ingest, der auf die Wiederherstellung mit S3 Glacier Flexible Retrieval `Standard` wartet, wurde mit je 5 Dateien in Stacks mit `ApprovalValidityHours` 1 und 24 geprüft
- 1.000 Objekte wurden in ein Volume im NTFS-Stil aufgenommen
- Mit einer OIDC-Identität über Amazon Cognito wurden Rollenübernahme, Access-Point-Richtlinie, CloudTrail und die Aufzeichnungen auf Dateiseite geprüft. S3 Access Grants wurde ausprobiert
- Die Ergebnisse stehen unter „[Ergebnis der Prüfung von LDAP, OIDC, UNIX-Auditierung und Wiederherstellungswartezeit](#ergebnis-der-prüfung-von-ldap-oidc-unix-auditierung-und-wiederherstellungswartezeit)“

#### Zusätzliche Prüfungen (2026-12-09 bis 2026-12-10 UTC)

Bedingungen: ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps). Die Anzahl der Läufe je Punkt steht unter „[Ergebnisse der zusätzlichen Prüfungen](#ergebnisse-der-zusätzlichen-prüfungen)“ und in den jeweiligen Unterabschnitten. Die SVM mit AD-Beitritt wurde auf einem getrennten Dateisystem derselben Konfiguration angelegt.

- Es wurde der Ingest geprüft, der auf die Wiederherstellung von S3 Glacier Deep Archive `Standard` und `Bulk` und von S3 Glacier Flexible Retrieval `Standard` (seriell, `MapConcurrency=1`) wartet, mit je 5 Dateien
- Es wurde der Ingest aus einem Quell-Bucket mit SSE-KMS geprüft, während die Berechtigungen der Rollen geändert wurden
- Es wurden die Änderung von `uidNumber` in LDAP und der ONTAP-Cache `unix-user`, LDAPS und STARTTLS, der OIDC-Gruppenfilter, der Ablauf des Tokens und SAML 2.0 geprüft
- Auf einer SVM mit AD-Beitritt wurden Eigentümer und ACL aufgenommener Dateien, die Verwendung eines AD-Namens für einen UNIX-Access-Point, Kerberos-NFS und 1.000 Dateien unter einem Elternverzeichnis mit ausgeschalteter Vererbung geprüft
- Die 10 Fälle des Ingest wurden erneut mit je 3 Läufen gemessen (ohne Freigabe, Freigabe, Ablehnung, Freigabe durch denselben Prinzipal, Timeout, `Expedited`, vorhandener Schlüssel, POSIX-Metadaten, über 50 GiB, Fargate)


### Nicht Geprüftes

- Die Wiederholung bei HTTP 503 `SlowDown` von S3 (am realen System nicht aufgetreten). Im Servicemodell von S3 gibt es keinen Fehlertyp `SlowDown`, und die 2 Fehler, die im am realen System gesehenen Modell nicht vorkamen (409 bei doppelter Wiederherstellung und 412 bei nicht passender Vorbedingung), kamen beide als `S3.S3Exception` zurück. Daher wiederholen die Tasks der SDK-Integration von S3 neben `S3.SlowDownException` auch `S3.S3Exception` (auch 412 wird bis zu 3 Mal wiederholt, bevor die Datei `CHANGED` wird). Einteilung des Grundes: technisch schwierig (lässt sich nicht gezielt herbeiführen)
- Die Drosselung von `kms:Verify`. Einteilung des Grundes: technisch schwierig (es braucht eine Anfragerate über dem KMS-Kontingent)
- Die Verwendung von SMB durch das Pattern selbst. Einteilung des Grundes: außerhalb des Umfangs (dieses Pattern verwendet kein SMB). Am 2026-12-09 wurden aufgenommene Dateien von Windows aus über SMB geöffnet, um ihre ACLs zu prüfen („Ergebnis der Prüfung von Berechtigungen und Auditierung“)
- Freigabewege außer SNS und Parameter Store. Einteilung des Grundes: außerhalb des Umfangs (das Pattern setzt sie nicht um)
- Eine Konfiguration mit einer lokalen Gruppe eines Arbeitsgruppen-Servers in der ACL, Audit-Protokolle im Format EVTX und das Setzen einer SACL mit der ONTAP-CLI (`vserver security file-directory ntfs sacl`). Einteilung des Grundes: außerhalb des Umfangs (die NTFS-Prüfungen vom 2026-12-09 deckten lokale Benutzer, das Format XML, REST und SMB ab)
- Das ONTAP-Audit bei einem Access Point mit LDAP-Benutzer. Einteilung des Grundes: Zeit (das Audit im Stil UNIX wurde mit Access Points für root und für einen lokalen UNIX-Benutzer gemessen)
- Das Verhalten eines NTFS-Volumes, wenn `reapply.sh` über NFS ausgeführt wird. Einteilung des Grundes: außerhalb des Umfangs (der Schreibweg ist NFS root, und die Wirkung auf NTFS-Eigentümer ist eine eigene Frage)
- NTFS-Prüfungen eines Ingest mit `RequireSeparateApprover=true`, von Dateien über 5 GiB und des Fargate-Weges sowie von Objekten ab 1 MiB. Einteilung des Grundes: Zeit (das Anlegen der Rollen für Starter und Freigebenden wurde übersprungen; die Objekte in den Prüfungen mit AD-Beitritt waren 21 Byte groß)

- Weitere Punkte zu SAML und OIDC: die Erneuerung des Zertifikats in den Metadaten des IdP, die Verschlüsselung bei SAML, eine übernommene Sitzung nach dem Ungültigmachen des Tokens bei OIDC (`GlobalSignOut`) und ein Entwurf, der `aud` von IAM OIDC trennt. Einteilung des Grundes: außerhalb des Umfangs. Welches von `NotOnOrAfter` bei `SubjectConfirmationData` von SAML (1 Minute) und bei `Conditions` (5 Minuten) wirksam ist. Einteilung des Grundes: Zeit
- TLS für LDAP: der Ablauf eines Zertifikats (Einteilung des Grundes: technisch schwierig; mit OpenSSL 3.0 `x509 -req` lässt sich kein Zertifikat mit einem Ablaufdatum in der Vergangenheit erzeugen), mehrere LDAP-Server und die Spezifikation des Verfahrens für LDAPS (Einteilung des Grundes: Zeit)
- Ingest auf einer SVM mit AD-Beitritt: Objekte ab 1 MiB und das spätere Entfernen von `Everyone` aus einem Elternverzeichnis mit ausgeschalteter Vererbung (Einteilung des Grundes: außerhalb des Umfangs). Das Warten, bis ein Kerberos-Ticket abläuft, das Audit-Ereignis von NFSv4-Kerberos (es erschien nicht, aber es wurde nicht geprüft, ob die Ereignistypen des Audits eingeschränkt waren) und das Trennen der Ursache des gescheiterten Mounts mit `sec=sys` (Einteilung des Grundes: Zeit)
- Ingest mit Wartezeit auf eine Wiederherstellung: wie viele Minuten die Wiederherstellung jeder einzelnen Datei dauerte, die minutengenaue Abschlusszeit von `Bulk` (Einteilung des Grundes: Zeit; die Aufzeichnung der Abfragen hat Lücken), das Kopieren nach einer Wiederherstellung mit S3 Glacier Flexible Retrieval `Bulk` (Einteilung des Grundes: Zeit), die Berechtigungen der Task-Rolle von Fargate für eine Quelle mit SSE-KMS und die Grenze mehrerer paralleler Fargate-Tasks über 5 GiB (Einteilung des Grundes: außerhalb des Umfangs)
### Ergebnis der Prüfung des Ingest

Die Umgebung ist 2026-12-07 (UTC), ap-northeast-1, 1. Generation `SINGLE_AZ_1` (128 MBps), ONTAP 9.19.1P4D1, ein für diese Prüfung angelegtes Volume im UNIX-Stil (Benutzer des Access Points UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`. Fargate ist arm64 mit 2 vCPU und 8 GiB. Jeder Fall wurde nur 1 Mal ausgeführt. Die Dauer stammt aus den Zeitstempeln im Ausführungsverlauf von Step Functions.

| Fall | Ergebnis | Dauer |
|---|---|---|
| `requireApproval: false`, 64 B und 1 MiB aus S3 Standard | Beide `INGEST_VERIFIED`. Der Erwartungswert war das CRC64NVME der Quelle. Das per NFS gelesene SHA-256 stimmte mit der Quelle überein | Ganze Ausführung 9,3 Sekunden (je Datei 1,9 Sekunden und 2,4 Sekunden) |
| Dieselben 2 Dateien mit weggelassenem `requireApproval` (Standard `true`) | Während des Wartens auf die Freigabe gab es am Ziel auf dem Access Point 0 Dateien, und das Ledger war `INGEST_LISTED`. 27 Sekunden nach dem Start freigegeben, beide `INGEST_VERIFIED` | Ganze Ausführung 38,1 Sekunden (Freigabeeintrag 2,2 Sekunden, Kopieren und Abgleich 7,4 Sekunden) |
| Ablehnung der Freigabe (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. Auf dem Access Point 0 Dateien, das Ledger blieb `INGEST_LISTED` | Von der Ablehnung bis zum Ende 0,7 Sekunden |
| Freigabe durch dieselbe Identität wie die als Starter angegebene | `APPROVAL_REFUSED`. Auf dem Access Point 0 Dateien, das Ledger blieb `INGEST_LISTED` | Von der Freigabe bis zum Ende 1,7 Sekunden |
| Zeitüberschreitung der Freigabe (`ApprovalTimeoutHours=1`) | Das Warten auf die Freigabe endete mit `States.Timeout` 1 Stunde 0 Minuten 0 Sekunden nach der Anfrage, und das Ergebnis war `REJECTED_OR_TIMED_OUT`. Auf dem Access Point 0 Dateien, das Ledger blieb `INGEST_LISTED`. Der Parameter mit dem Task-Token war verschwunden | Von der Zeitüberschreitung bis zum Ende 1,6 Sekunden (ganze Ausführung 3.602,5 Sekunden) |
| 256 KiB aus S3 Glacier Flexible Retrieval, `tier: Expedited` | `Expedited` wurde angenommen, ein Wechsel auf `Standard` war nicht nötig. Die Wiederherstellungsanfrage kam 0,8 Sekunden nach dem Start. Die 1. Prüfung im 1-Minuten-Intervall (nach 61 Sekunden) war noch nicht fertig, bei der 2. (nach 122 Sekunden) war es fertig, und das Ergebnis war `INGEST_VERIFIED` | Ganze Ausführung 128,2 Sekunden |
| Auf dem Access Point gibt es denselben Schlüssel (Access Point 64 B, Quelle 128 B) | `EXISTS`. Die Datei auf dem Access Point blieb 64 B. Das Ergebnis war `COMPLETED` | Ganze Ausführung 5,0 Sekunden |
| Mit POSIX-Metadaten (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` und `reapply.sh`. Unmittelbar nach dem Kopieren per NFS 0:1, Modus 644. Nach dem Ausführen von `reapply.sh` als root 1234:5678, Modus 640, Änderungszeit 2020-01-02 03:04:05 UTC. SHA-256 unverändert | Ganze Ausführung 5,9 Sekunden |
| 10 MiB, abgelegt mit einem mehrteiligen SHA-256 (nicht als Gesamtwert verwendbar) | Vor dem Kopieren las die Funktion `ingest` die Quelle und berechnete SHA-256 und CRC64NVME (0,6 Sekunden). `INGEST_VERIFIED`. Das SHA-256 per NFS stimmt mit der Quelle überein | Ganze Ausführung 6,3 Sekunden |
| 54.525.952.000 B (etwa 50,8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. Auf dem Access Point 0 Dateien. `s3Uri` bleibt im Ergebnis, und `outcome` ist `COMPLETED_WITH_ERRORS` | Ganze Ausführung 5,1 Sekunden |
| 5.452.595.200 B (etwa 5,08 GiB, S3 Standard, Fargate) | Sowohl das Kopieren als auch das erneute Lesen liefen auf Fargate. `INGEST_VERIFIED`. Das SHA-256 per NFS stimmt mit der Quelle überein. Eigentümer 0:1, Modus 644 | Ganze Ausführung 257,8 Sekunden (Kopier-Task 150 Sekunden, Task zum erneuten Lesen 102 Sekunden) |

In dieser Prüfung hatten neue Objekte, die mit `PutObject` in S3 abgelegt wurden, auch ohne Angabe einer Prüfsumme ein CRC64NVME (`ChecksumType` von `HeadObject` war `FULL_OBJECT`). Deshalb lief der Weg, vor dem Kopieren die Quelle zu lesen und zu berechnen, nur bei dem 1 Fall mit dem mehrteiligen SHA-256.

### Ergebnis der Prüfung der Freigabesignatur

Umgebung: ap-northeast-1, 2026-11-29 (in japanischer Zeit 11-30), 1 Stack mit `ApprovalSigning=true`, je Lauf 2 oder 3 Dateien zu je 256 KiB, Speicherklasse des Archivs S3 Glacier Flexible Retrieval, S3 Access Points von FSx for ONTAP auf einem NFS-Volume. In den Fällen, in denen die Ablehnung geprüft wurde, wurde die Funktion `delete` direkt aufgerufen, solange die Ausführung, die freigegeben hatte, noch lief.

| Was geprüft wurde | Ergebnis |
|---|---|
| Normaler Lauf | Ein signierter Eintrag wurde geschrieben. `aws kms verify --message-type DIGEST` für dessen `payloadSha256` ergab `SignatureValid: true`, und mit einem Digest aus lauter Nullen ergab es `KMSInvalidSignatureException` |
| `approvedBy` im Ledger wurde nach der Freigabe umgeschrieben | `NOT_APPROVED` (`approval signature invalid`). Die Datei blieb auf dem Volume |
| Im signierten Eintrag wurde die size eines Eintrags um 1 erhöht | Ebenfalls abgelehnt. Die Datei blieb erhalten |
| Der signierte Eintrag wurde gelöscht | Ebenfalls abgelehnt. Nachdem der Eintrag zurückgelegt wurde, wurde dieselbe Datei gelöscht |
| Audit-Werkzeug (sowohl mit `--key-id` als auch mit `--offline-public-key`) | `OK` bei einer Kette aus 6 Einträgen. Nach dem Umschreiben des mittleren Eintrags `BREAK` (`payloadSha256 does not match the payload`) und Exit-Code 1. Die Einträge davor und danach waren `OK` |
| CloudTrail | Die 6 Ereignisse `SendTaskSuccess` stammten alle von der freigebenden Person und stimmten mit `approvedBy` überein. Die 6 Ereignisse `kms:Sign` der Rolle der Funktion `approval` entsprachen den 6 signierten Einträgen. Die 8 Datenereignisse `DeleteObject` der Rolle der Funktion `delete` entsprachen den 8 Einträgen mit `DELETED`, und für die abgelehnten Dateien gab es keine Ereignisse. `validate-logs` meldete die Digest-Dateien und Protokolldateien des Trails mit Datenereignissen als gültig |
| Der signierte Eintrag einer Ausführung wurde durch die Kopie eines gültigen Eintrags einer anderen Ausführung ersetzt | Das Audit-Werkzeug meldete `BREAK` (`prevSignature` ist nicht die Signatur des vorherigen Eintrags. Der Anfang der Kette ist ein anderer) mit Exit-Code 1. Wurde der Signatureintrag auf das Objekt der früheren Version zurückgesetzt, war es wieder `OK`. Auf die frühere Version lässt sich nur zurücksetzen, wenn die Versionierung des Archiv-Buckets aktiv ist; beim Standard (`EnableArchiveVersioning=false`) ist das nicht möglich. Die Einstellung der Versionierung bei dieser Prüfung ist nicht festgehalten |
| Der Eintrag am Anfang der Kette im Ledger wurde gelöscht | Das Audit-Werkzeug meldete `BREAK` (der Eintrag am Anfang der Kette fehlt) mit Exit-Code 1 |
| Die nächste Freigabe nach dieser Löschung | Sie wurde akzeptiert, und die Datei wurde gelöscht (die Funktion `delete` prüft nicht, ob die Kette fortgesetzt wird). Das `prevSignature` dieses Eintrags war leer, und das Audit-Werkzeug meldete für diesen Eintrag `BREAK` |

Die Ereignisse `kms:Sign` und `SendTaskSuccess` wurden aus dem CloudTrail-Ereignisverlauf gelesen. Der Trail, der in diesem Konto Verwaltungsereignisse aufzeichnet, hatte die Integritätsprüfung der Protokolldateien deaktiviert. Für Schritt 1 des Abgleichs muss diese Prüfung aktiviert sein.

Nur mit Unit-Tests (moto) geprüft: das Umschreiben von `approvedAt`, size, ETag und Prüfsummen im Ledger, eine mit einem anderen Schlüssel erzeugte Signatur, Fehlschlag und Nichterreichbarkeit von `kms:Verify`, `ApprovalSigning=false`, gleichzeitige Freigaben, das Löschen des mittleren oder des letzten Eintrags. Nicht geprüft: Drosselung von `kms:Verify`, Läufe mit 4 oder mehr Dateien. Die 3 Zeilen „Der signierte Eintrag einer Ausführung wurde durch die Kopie eines gültigen Eintrags einer anderen Ausführung ersetzt“, „Der Eintrag am Anfang der Kette im Ledger wurde gelöscht“ und „Die nächste Freigabe nach dieser Löschung“ wurden vom 2026-11-29 bis 2026-11-30 (UTC) in derselben Umgebung geprüft.

### Ergebnis der Prüfung der geänderten Version

Die Umgebung ist wie unter „Prüfung der geänderten Version am realen System (2026-12-08 UTC)“ beschrieben. Jeder Fall wurde 1 Mal ausgeführt (wo Anzahlen genannt sind, gelten sie so). Nur den Ingest mit 1.000 Dateien habe ich mit `MapConcurrency` 1 und 4 je 1 Mal gemessen.

| Geprüfter Inhalt | Ergebnis |
|---|---|
| Vom Freigeben bis zum Löschen (3 Dateien, `dryRun=false`, die startende und die freigebende Person in Sitzungen getrennter Rollen) | `COMPLETED`. Das Ledger zeigt alle 3 Einträge als `DELETED`, und `deletedBy` ist die Sitzung der freigebenden Person. Die Dateien auf dem Volume wurden gelöscht. `tools/verify_approval_chain.py` meldete `OK` (1 Eintrag) und Übereinstimmung mit dem Anfang der Kette |
| Nach der Freigabe und vor dem Löschen wurde die Kopie im Archiv-Bucket mit anderem Inhalt überschrieben | `NOT_VERIFIED`. Bei `put-object` ohne Prüfsumme `ChecksumSHA256 absent on the archived object`, bei `put-object` mit dem SHA-256 eines anderen Inhalts `ChecksumSHA256 differs`. Die Datei blieb auf dem Volume, `outcome` war `COMPLETED_WITH_ERRORS`, und sie stand in `notDeleted`. Der `status` im Ledger blieb `APPROVED` |
| Vor der Freigabe wurde `selectionRule.olderThanDays` im Manifest umgeschrieben | Die Freigabe schrieb `{approved: false, reason: MANIFEST_CHANGED}`, und `outcome` war `APPROVAL_REFUSED`. Das Ledger blieb `VERIFIED`, ein Signatureintrag wurde nicht geschrieben, und die Dateien blieben |
| `resume` mit Signatur (15 Dateien, Stopp nach dem Löschen von 2 Dateien) | Ein neuer Freigabeeintrag wurde geschrieben, und alle 15 Einträge wurden `DELETED`. Beim Eintrag der ersten Runde entstand ein `BREAK` (Überschreiben des Manifests). Der Ablauf steht unter „Wiederaufnahme einer unterbrochenen Löschung“ |
| Rückholung, wenn auf dem Access Point derselbe Schlüssel vorhanden ist (`Expedited`, Abfrageintervall der Wiederherstellung 60 Sekunden, vor dem Ende der S3-Glacier-Wiederherstellung wurde anderer Inhalt auf den Access Point geschrieben) | Der Eintrag war `EXISTS`, die Datei auf dem Volume behielt den geschriebenen Inhalt, das Ledger blieb `DELETED`, und `outcome` war `COMPLETED`. Der Grund stand nicht im Ledger, sondern nur in der Ausgabe der Ausführung |
| Rückholung, wenn die Kopie im Archiv-Bucket gelöscht wurde | Der Eintrag war `FAILED` (`S3.NoSuchKeyException`), `outcome` war `COMPLETED_WITH_ERRORS`, und das Ledger blieb `DELETED` und erhielt `restoreOutcome=FAILED` und `restoreError` (AWS-SDK-Fehler als JSON-Zeichenfolge). Auf das Volume wurde nichts geschrieben |
| Start einer Rückholung mit `RestorePollMinutes=1` und `RestoreMaxWaitHours=72` | Die Aktualisierung nahm CloudFormation an, und die Rückholung scheiterte nach 1 Sekunde mit `InvalidConfiguration` (60480 Ereignisse) |
| Ingest, `size` im Ledger nach der Freigabe umgeschrieben (mit Signatur, während der Wartezeit einer Wiederherstellung bei S3 Glacier Flexible Retrieval `Expedited`) | Der Eintrag war `NOT_APPROVED` und wurde nicht kopiert. `outcome` war `COMPLETED_WITH_ERRORS`, und er stand in `notCopied` des Ergebnisses. Das Ledger blieb `INGEST_APPROVED`, ohne Grund. Das Audit-Werkzeug meldete dieses Umschreiben nicht (diese Fassung des Audit-Werkzeugs verglich die Ledger-Werte nicht) |
| Ingest mit `ApprovalSigning=false` (3 Dateien) | Alle 3 Einträge waren `INGEST_VERIFIED`. Es gab keinen Signatureintrag, und im Ledger fehlten `approvalSigKey` und `approvalPayloadSha256` |
| Ingest, Freigabezeit im Ledger auf 2026-12-07T10:00Z umgeschrieben (`ApprovalValidityHours=24`. Nachgestellt durch Umschreiben, keine tatsächliche Wartezeit) | Im Ledger `notCopiedReason=APPROVAL_EXPIRED` (`status` ist `INGEST_APPROVED`). Der Schlüssel steht in `approvalExpired` und `notCopied` des Ergebnisses, `outcome` ist `COMPLETED_WITH_ERRORS`. Bei einer tatsächlichen Wartezeit über die Gültigkeitsdauer wurde es nicht geprüft |
| Ingest mit 1.000 Dateien (Objekte zu je 1 KiB, S3 Standard, `maxFiles` 1.000) | `MapConcurrency=1` 37 Minuten 46 Sekunden, 4 10 Minuten 7 Sekunden (3,7-fach). In beiden Fällen waren 1.000 Einträge `INGEST_VERIFIED`. Einschließlich 13 Sekunden Wartezeit auf die Freigabe. Die untergeordnete Ausführung je Datei hatte 11 Zustandsübergänge und 3 Lambda-Aufrufe. Ein Betrag wurde nicht geschätzt (der Preis ließ sich nicht abrufen) |
| `INGEST_MISMATCH` beim Ingest (3 Objekte zu je 128 MiB. Ein paralleler Vorgang überschrieb den Schlüssel unmittelbar nach seinem Erscheinen auf dem Access Point mit 21 Bytes) | Alle 3 Einträge waren `INGEST_MISMATCH`, `outcome` war `COMPLETED_WITH_ERRORS`, und `mismatches` enthielt 3 Einträge. Die mit 21 Bytes überschriebene Datei blieb auf dem Access Point. Das Überschreiben erfolgte 58 bis 169 ms nach dem Erscheinen des Schlüssels. Mit kleinen Objekten wurde es nicht geprüft |
| Ingest, S3-Glacier-Flexible-Retrieval-Wiederherstellung (`GLACIER`) mit `Standard` (4 Objekte zu je 256 KiB gleichzeitig mit `MapConcurrency=4` angefordert, das 5. wartete auf einen freien Platz) | Von der Anfrage bis zum Ende der Wiederherstellung vergingen 3 Stunden 2 Minuten 23 Sekunden, 3 Stunden 4 Minuten 23 Sekunden, 3 Stunden 12 Minuten 26 Sekunden und 3 Stunden 13 Minuten 27 Sekunden (Prüfung im Abstand von 60 Sekunden, 2026-12-08, 1 Mal). AWS nennt 3 bis 5 Stunden. Die 4 Anfragen gingen innerhalb von 0,2 Sekunden hinaus, endeten aber nicht gleichzeitig. Bei einem anderen Lauf, in dem 1 Objekt mit `MapConcurrency=1` alle 30 Minuten geprüft wurde, endete es nach 3 Stunden 0 Minuten bis 3 Stunden 30 Minuten. Die 5. Datei begann, nachdem die 1. abgeschlossen war (nach 3 Stunden 2 Minuten). Nicht gemessen wurden der Einfluss der Objektgröße (alle 256 KiB), der Einfluss der Tageszeit und ein 2. Lauf |
| Ingest, Kopieren nach dem Ende der `Standard`-Wiederherstellung, Wartezeit von 5 Dateien mit `MapConcurrency=1` | In diesem Lauf nicht beobachtet. In 2 Läufen (zusammen 10 Dateien) wurden alle Dateien als `NOT_APPROVED` mit dem Grund `APPROVAL_SIGNATURE_INVALID` bei der Signaturprüfung abgelehnt, weil `ApprovalSigning` umgeschaltet worden war (von der Freigabe bis zur letzten Ablehnung 3 Stunden 14 Minuten und 3 Stunden 30 Minuten, also innerhalb der Gültigkeitsdauer von 24 Stunden. Kein Ablauf). Im Lauf mit `MapConcurrency=1` wurden die Dateien 2 bis 5 3 Stunden 30 Minuten nach der Freigabe abgelehnt, bevor die Wiederherstellung angefordert wurde. Das Kopieren nach dem Ende der Wiederherstellung wurde am 2026-12-09 in einer anderen Umgebung beobachtet („Ergebnis der Prüfung von LDAP, OIDC, UNIX-Auditierung und Wiederherstellungswartezeit“). Die serielle Ausführung von 5 Dateien mit `MapConcurrency=1` wurde am 2026-12-10 getrennt gemessen („Ergebnisse der zusätzlichen Prüfungen“) |
| Wechsel von `ApprovalSigning` von `true` zu `false` und wieder zu `true` (2 Minuten, 2026-12-08) | Mit dem Update auf `false` verschwand der Alias, und der Schlüssel blieb. Mit dem Update auf `true` wurde ein neuer Schlüssel angelegt. Alle 10 Dateien aus 2 Ingest-Läufen, die vor dem Wechsel freigegeben worden waren, wurden mit `kms:Verify failed: KMSInvalidSignatureException` als `APPROVAL_SIGNATURE_INVALID` abgelehnt. Das Ledger blieb `INGEST_APPROVED`, ohne Grund |
| Audit-Werkzeug für die gesamte Kette (15 Einträge) | Bei der parallelen Freigabe wurden 2 Freigaben mit einem Abstand von 9 ms nach Zeit sortiert, daher ergaben sich trotz korrekter Kette 3 `BREAK` (`prevSignature is not the signature of the record before it`). Der Anfang der Kette entsprach dem letzten Eintrag. Das `BREAK` der ersten Runde (Überschreiben des Manifests durch `resume`) kam separat hinzu. Alle übrigen Einträge, darunter der Eintrag mit 1.000 Dateien, waren `OK` |
| Aktualisierung von ATIME (je 3 Dateien, atime auf 10 Tage zuvor gesetzt, danach `olderThanDays=5`) | Beschrieben unter `selection=ATIME` in „Ablauf der Verarbeitung“. Durch das Lesen eines Dry Runs wurde die atime in 3 von 3 Fällen die aktuelle Zeit, durch Lesen per NFS und `touch -a` in 3 von 3 Fällen. Die Verzögerung betrug mehr als 7 Sekunden und höchstens 28 Sekunden (3 Mal). Die 2 Fälle mit 0 Dateien unmittelbar nach dem Zurücksetzen der atime sind nicht erklärt |
| ETag und Änderungszeit nach `chown` und `chmod` (3 Dateien zu je 100.000 Bytes) | Bei allen 3 änderten sich ETag und `LastModified` nicht. 3 Dateien mit demselben Inhalt hatten 3 verschiedene ETags |
| In einem Bucket mit aktivierter Versionierung wurde derselbe Schlüssel mit `CopyObject` nach `GLACIER` ersetzt | Die Klasse der alten Version blieb `STANDARD`, die neue Version war `GLACIER` |
| Archiv-Bucket eines Stacks mit `EnableArchiveVersioning=false` | `get-bucket-versioning` lieferte `Suspended`. `DeleteObject` setzte eine Löschmarkierung `null` |

Die bei dieser Prüfung gefundenen Mängel und der Stand der Behebung:

| Gefundener Mangel | Stand der Behebung |
|---|---|
| `resume` überschrieb `manifests/<runId>.json`, und das Audit-Werkzeug meldete für die erste Runde ein `BREAK` | Auf Manifeste je Runde (`manifests/<runId>/resume-<n>.json`) umgestellt. Nur Unit-Tests |
| Bei parallelen Freigaben (wenige Millisekunden Abstand) meldete das Audit-Werkzeug für korrekte Einträge der Kette ein `BREAK` | Auf eine Fassung umgestellt, die der Reihenfolge der Kette folgt. Nur Unit-Tests |
| Das Audit-Werkzeug meldete das Umschreiben von `size` im Ledger nach der Freigabe nicht | Auf eine Fassung umgestellt, die die Ledger-Werte vergleicht. Nur Unit-Tests |
| Die Rückholung schrieb keine Ergebnisdatei | Auf eine Fassung umgestellt, die sie schreibt. Nur Unit-Tests |
| Der Grund von `EXISTS` bei der Rückholung stand nicht im Ledger | Auf eine Fassung umgestellt, die ihn ins Ledger schreibt. Nur Unit-Tests |
| CloudFormation nahm eine Paarung von `RestorePollMinutes` und `RestoreMaxWaitHours` an | `Rules` der Vorlage ergänzt. Mit `cfn-lint` und der SAM-Transformation geprüft, die Auswertung durch CloudFormation selbst ist nicht geprüft |
| Durch den Wechsel von `ApprovalSigning` wurde der Signaturschlüssel erneuert, und alle vor dem Wechsel erteilten Freigaben wurden abgelehnt. Bei `MapConcurrency=1` wurde die Ablehnung der Dateien erst bei ihrer Reihenfolge entdeckt | Nicht behoben. Die Bedingungen des Wechsels stehen in der Zeile `ApprovalSigning` dieser README, unter „Signaturschlüssel speichern“ und unter „Parameter, die sich nach der Bereitstellung nicht ändern“ |
| Fehlgeschlagene Signatur beim Ingest, `Suspended` bei `EnableArchiveVersioning=false`, Aktualisierung der atime durch einen Dry Run | Der Code wurde nicht geändert. Das tatsächliche Verhalten steht in dieser README |

### Ergebnis der Prüfung von Berechtigungen und Auditierung

Die Umgebung ist die unter „Prüfung von Berechtigungen und Auditierung bei aufgenommenen Dateien (2026-12-09 UTC)“. Jede Anzahl in der Tabelle ist die Zahl der Erfolge oder erwarteten Ergebnisse im Verhältnis zur Zahl der Versuche.

| Was geprüft wurde | Arbeitsgruppe (lokale Benutzer) | Mit AD-Beitritt (Domänenbenutzer) |
|---|---|---|
| Eigentümer und ACL (unter einem Elternverzeichnis, das nur Everyone erbt) | `CopyObject` 3/3 und `PutObject` (Kontrolle) 3/3: Der Eigentümer ist der Benutzer des Access Points, und die ACL ist ein geerbter Eintrag (Everyone, Vollzugriff). Der Eigentümer eines implizit angelegten Verzeichnisses ist derselbe. | `CopyObject` 4/4 und `PutObject` (Kontrolle) 4/4: dasselbe. Die Gruppe ist `Domain Users`. Auch der von ONTAP REST angezeigte Eigentümer stimmte überein. |
| Eine ACL des Elternverzeichnisses, die den Benutzer des Access Points enthält (Vererbung beendet, ACEs ausdrücklich geschrieben) | `CopyObject` gelang 6/6 für jedes von 2 Elternverzeichnissen mit unterschiedlichen Bedingungen. Der ACE des Elternverzeichnisses wurde an die Dateien (`ID`) und die Verzeichnisse (`OICIID`) vererbt. | `CopyObject` 8/8 (4 in vorhandene Verzeichnisse und 4 in implizit angelegte Verzeichnisse, darunter 2 Ebenen) und `PutObject` 6/6 gelangen unter einem Elternverzeichnis, das GrpA enthält. Die 3 Einträge des Elternverzeichnisses wurden vererbt, und `apply_to` in ONTAP REST stimmte mit der Anzeige in Windows überein. |
| Eine ACL des Elternverzeichnisses, die den Benutzer des Access Points nicht enthält | `CopyObject` scheiterte 6/6 mit `AccessDenied`. Weder die Datei noch das implizite Verzeichnis wurde angelegt. | `CopyObject` 3/3, `PutObject` 4/4 (darunter 1 in ein implizites Verzeichnis) und eine Auflistung 1/1 scheiterten mit `AccessDenied`. |
| Erlauben und Ablehnen über SMB | Der erlaubte Benutzer las 9/9 und hängte 9/9 an. Der nicht erlaubte Benutzer wurde beim Lesen 9/9, beim Anhängen 9/9 und beim Auflisten des Elternverzeichnisses 3/3 abgelehnt. Bei den 6 Kontrolldateien, die nur Everyone erben, gelang beiden Benutzern alles 6/6. Bei den vom Zustandsautomaten aufgenommenen Dateien gelang es dem erlaubten Benutzer 7/7, und der nicht erlaubte wurde 7/7 abgelehnt. | Der erlaubte Benutzer las, listete auf, legte an und hängte an, jeweils 3/3. Der nicht erlaubte Benutzer wurde 3/3 abgelehnt (2 Ablehnungen und 1 „An unexpected network error“ bei der Auflistung). Auch der Verwaltungsbenutzer, der keiner der beiden Gruppen angehört, wurde 3/3 abgelehnt (nur das Lesen der ACL des Elternverzeichnisses gelang 3/3, weil dieser Benutzer der Eigentümer ist). In der Everyone-Kontrolle gelang allen 3 Benutzern alles 3/3. |
| ONTAP-Audit (S3-Pfad) | Unter einem Elternverzeichnis mit SACL wurden 3 `CopyObject`- und 3 `PutObject`-Aufrufe als 4656 (Create Object) und 3 `GetObject`-Aufrufe als 4663 (Read Object) aufgezeichnet. Alle haben `Source=HTTP`, nur eine SID, und `SubjectUserName` ist `Not Present`. Für die geschriebenen Daten erschien kein 4663. Unter einem Elternverzeichnis ohne SACL gab es 0 Einträge. | 3 `CopyObject`- und 3 `PutObject`-Aufrufe wurden als 4656 und 1 `GetObject`-Aufruf als 4663 aufgezeichnet. Alle haben `Source=HTTP` und nur eine SID (`Not Present`). `CopyObject` und `PutObject` haben dieselben Felder und dieselbe Form von `HandleID`. Das Lesen der Kopierquelle erscheint nicht. Unter einem Elternverzeichnis ohne SACL gab es 0 Einträge. |
| ONTAP-Audit (SMB-Pfad) | Der erlaubte Benutzer las 6 Dateien. 4656 (Open Object) und 4663 wurden mit `Source=CIFS` aufgezeichnet, und der Benutzername war aufgelöst. | 3 Lesevorgänge des erlaubten Benutzers, 3 Lesevorgänge des nicht erlaubten Benutzers und 1 Schreibvorgang wurden mit `Source=CIFS` aufgezeichnet, und Benutzer- und Domänenname waren aufgelöst. Die Anmeldung ist 4624, Kerberos. |
| CloudTrail-Datenereignisse | 36/36 `CopyObject`-Aufrufe wurden aufgezeichnet (30 Erfolge und 6 `AccessDenied`). `userIdentity`, der Zielschlüssel und `x-amz-copy-source` waren lesbar. Jedes `CopyObject` fügte einen `GetObject`-Eintrag (`AWS Internal`) hinzu. Die Protokolle trafen 9 bis 301 Sekunden nach den Ereignissen ein (Median 221 Sekunden). | 122/122 `CopyObject`-Aufrufe wurden aufgezeichnet (94 Erfolge, 3 `AccessDenied` und 25 `InvalidBucketState`). Dieselben Felder waren lesbar, und 122 `GetObject`-Einträge (`AWS Internal`) kamen hinzu. Der Dateisystembenutzer erscheint in keinem Ereignis. Die Protokolle trafen 10 bis 457 Sekunden nach den Ereignissen ein (Median 154 Sekunden). `resources` zeigt den Quellschlüssel in der Form eines Objekts unter dem Access Point (die Quelle ist ein anderer Bucket, daher hat keine Ressource diesen ARN). |
| Ein Objekt mit POSIX-Metadaten | `CopyObject` COPY 3/3 und REPLACE 3/3 lieferten keinen Fehler. Der Eigentümer ist der Benutzer des Access Points, die ACL ist ein geerbter Everyone-Eintrag, und die Änderungszeit ist der Zeitpunkt der Kopie. `HeadObject` lieferte die übergebenen Werte. Auch beim UNIX-Access-Point der Kontrolle (3/3) wurden Eigentümer und die übrigen Attribute nicht übernommen. | `CopyObject` COPY 3/3, `PutObject` 3/3 und REPLACE 1/1 ergaben dasselbe. Die Kontrolle ohne Metadaten (3/3) hatte denselben Eigentümer und dieselbe ACL. Für die Metadaten gibt es keinen alternativen Datenstrom. |
| Ein Durchlauf des Zustandsautomaten `ingest` (1 Mal) | 5 Dateien erreichten `INGEST_VERIFIED`, `bytesCopied` war 60, und der Lauf dauerte 26 Sekunden (einschließlich der Freigabeoperation, mit `RequireSeparateApprover=false`). Der Eigentümer ist der Benutzer des Access Points, und die ACL wurde vom gesetzten Elternverzeichnis geerbt. `reapply.sh` wurde erzeugt und nicht ausgeführt. | Nicht gemessen. |
| Ein nicht erreichbarer Domänencontroller (1 Mal) | Nicht zutreffend. | Nach dem Löschen aller eingehenden Regeln scheiterten `CopyObject` und `PutObject` ab 65 Sekunden später mit `InvalidBucketState`. Nach dem Zurücksetzen der Regeln kam der letzte Fehler von `CopyObject` und `PutObject` 1.076 Sekunden später und der von `ListObjectsV2` 1.350 Sekunden später. Von 84 Aufrufen nach dem Zurücksetzen scheiterten 21 `CopyObject`-, 23 `PutObject`- und 21 `ListObjectsV2`-Aufrufe. `HeadBucket` und `ListObjectsV2` gelangen zeitweise, während `CopyObject` und `PutObject` scheiterten. |

**Eine Messung war falsch.** Bei der ersten Prüfung auf dem Arbeitsgruppen-Server gelang das Lesen durch den nicht erlaubten Benutzer 6 von 6 Mal. Vermutlich verwendete die Verbindung eine frühere Verbindung zur selben Server-IP-Adresse weiter (eine andere Freigabe, für die Audit-Protokolle, unter einem anderen Benutzer), oder die Verbindung war fehlgeschlagen. Das Ergebnis jeder Verbindung war verworfen worden, daher wurde der Fehler nicht gelesen. Nachdem alle Verbindungen gelöscht und erneut gemessen worden war, wurden 7 von 7 Lesevorgänge abgelehnt. Seitdem wurde Erfolg oder Misserfolg jeder Verbindung angezeigt.

Drei Ergebnisse wichen von der Erwartung ab. Auf der SVM mit AD-Beitritt war erwartet worden, dass sich `SubjectUserName` im ONTAP-Audit auch auf dem S3-Pfad auflöst, es blieb aber `Not Present` (Windows kann die SID in `<Domäne>\<Benutzername>` übersetzen). Der Administrator des Verzeichnisses war kein Mitglied von Domain Admins, und als er nicht in der ACL des Elternverzeichnisses stand, scheiterte das Auflisten unter dem Elternverzeichnis. Als die Audit-Konfiguration vor dem Löschen eines Volumes mit aktiviertem Audit nicht gelöscht worden war, stoppte das Löschen des Volumes und der SVM.

### Ergebnis der Prüfung von LDAP, OIDC, UNIX-Auditierung und Wiederherstellungswartezeit

Die Umgebung steht unter „Prüfung von LDAP-UNIX-Benutzern, Auditierung von UNIX-Volumes, Wiederherstellungswartezeit und OIDC (2026-12-09 UTC)“. Die Anzahl in den Tabellen ist die Zahl der Läufe mit erwartetem Ergebnis / die Zahl der Versuche. Die Uhrzeiten sind UTC.

Das Ergebnis beim Anlegen eines Access Points mit einem LDAP-UNIX-Benutzer. Die Anlege-API lieferte jedes Mal `CREATING`.

| Geprüfter Inhalt | Ergebnis |
|---|---|
| `ldapuser1`. Vor der LDAP-Einrichtung | `FAILED` 1/1 (44 Sekunden). `Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`. LDAP und ns-switch eingerichtet | `AVAILABLE` 3/3 |
| `ldapuser2`. Gleiche Einrichtung | `AVAILABLE` 1/1 (24 Sekunden) |
| Kontrolle: lokaler UNIX-Benutzer `localuser1` von ONTAP | `AVAILABLE` 3/3 (29 bis 40 Sekunden) |
| Kontrolle: `nosuchuser`, weder in LDAP noch lokal vorhanden | `FAILED` 3/3 (45 Sekunden) |
| Numerische UID `20001` als Name angegeben | `FAILED` 3/3 (45 Sekunden) |
| Kontrolle: `ldapuser5` mit `ldap` aus `passwd` und `group` des ns-switch entfernt | `FAILED` 3/3 (39 Sekunden) |
| Derselbe `ldapuser5`. 70 Sekunden nach dem Zurücksetzen auf `files,ldap` | `AVAILABLE` 3/3 (23 Sekunden) |

`OntapError` in `LifecycleTransitionReason` war bei jedem `FAILED` leer, nur `Message` war gefüllt.

Eigentümer und Modus beim Ingest und Schreiben sowie das Lesen mit Modus 640. Das Volume hat `t1/` (Modus 777), die Quelle ist ein Allzweck-Bucket im selben Konto, NFSv3 wird mit `ls -ln` gelesen.

| Geprüfter Inhalt | Ergebnis |
|---|---|
| Eigentümer (NFSv3). Je 3 `CopyObject` und 3 `PutObject` mit den Access Points von `ldapuser1`, `ldapuser2` und `localuser1` | Je 6/6: 20001:20100, 20002:20200, 30001:30100. Der Modus ist überall 644. `memberUid` von `ldapgrp` wird nicht verwendet |
| Eigentümer (NFSv4.1) | Bei allen 3 Access Points 65534:65534. Die Zuordnung der ID-Domäne ist nicht eingerichtet |
| Lesen einer Datei mit Modus 640 (uid und gid mit `setpriv` gewechselt) | uid 20001, gid 20100 konnte mit NFSv3 3/3 lesen. uid 20002, gid 20200 erhielt 3/3 `Permission denied`. Bei NFSv4.1 je 1 Mal genauso. `GetObject` über S3 war mit dem Access Point von `ldapuser1` 3/3 erfolgreich, mit dem Access Point von `ldapuser2` 3/3 `AccessDenied` |

Das Anhalten des LDAP-Servers (`slapd` gestoppt, Port 389 als geschlossen bestätigt). Der Test wiederholte `CopyObject`, `PutObject` und `describe-s3-access-point-attachments` als 1 Satz in festen Abständen.

| Bedingung | Ergebnis |
|---|---|
| Standard `ttl=P1D`. 15:26:04 bis 15:31:12 (5 Minuten 8 Sekunden). 14 Mal, etwa alle 21 Sekunden. Access Point von `ldapuser1` | 28/28 erfolgreich (0,30 bis 0,67 Sekunden). Bleibt `AVAILABLE` |
| `ttl=PT1M`. 15:32:30 bis 16:04:55 (32 Minuten 25 Sekunden). 48 Mal (18 Mal im Abstand von 12 Sekunden, 30 Mal im Abstand von 55 Sekunden). Access Point von `ldapuser3` | 96/96 erfolgreich (0,28 bis 0,79 Sekunden). Bleibt `AVAILABLE`. `MISCONFIGURED` trat nicht auf |
| `ttl=PT1M`. 2026-12-10 04:39:29 bis 10:39:36 (6 Stunden 0 Minuten 7 Sekunden). 25 Mal (alle 15 Minuten). 3 Access Points des LDAP-Benutzers `ldapuser1` und 3 eines SVM-lokalen Benutzers | 150/150 erfolgreich (0,70 bis 1,35 Sekunden, einmal 11,21 Sekunden). Alle 6 bleiben `AVAILABLE`. `MISCONFIGURED` trat nicht auf. Das Anlegen während des Stopps ergab `AVAILABLE` 3/3 für `ldapuser1` und `FAILED` 3/3 für den nie aufgelösten `ldapuser9` |
| Access Point anlegen während des Stopps. Aufgelöste Namen (`ldapuser1` etwa 3 und 13 Minuten nach dem Stopp, `ldapuser3` nach 13 Minuten) | `AVAILABLE` 3/3 (12 bis 22 Sekunden) |
| Anlegen während des Stopps. `ldapuser9`, auch in LDAP nicht vorhanden | `FAILED` 1/1 (43 Sekunden) |
| `uidNumber` von `ldapuser3` in LDAP von 20003 auf 29003 geändert (16:05:47, LDAP läuft) | 3 `PutObject` über den vorhandenen Access Point (nach 5 Sekunden, etwa 1 Minute 20 Sekunden und etwa 3 Minuten 50 Sekunden) und 1 `PutObject` über einen neuen Access Point, der etwa 4 Minuten später mit `ttl=PT1M` angelegt wurde, erzeugten alle Dateien mit der uid 20003 vor der Änderung |

NFSv4-Audit-ACE auf einem UNIX-Volume. `v40_features.acl_enabled` und `v41_features.acl_enabled` der SVM wurden auf `true` gesetzt (beim Zurücklesen bestätigt, 1 Mal), und am Elternverzeichnis `t2/audited/` wurde `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy` gesetzt. `t2/plain/` ist die Kontrolle ohne Audit-ACE. Die Operationen waren S3 `CopyObject`, `PutObject` und `GetObject` (Access Point von root, je 3 Mal), NFSv3-Schreiben und -Lesen, NFSv4.1-Schreiben und -Lesen (root) und NFSv4.1-Schreiben mit `uid 20001` (1 Mal).

| Geprüfter Inhalt | Ergebnis |
|---|---|
| 9 S3-Aufrufe (`audited`) | 9/9 erfolgreich. `AccessDenied` trat nicht auf. 6 Einträge `4656 Create Object` und 3 Einträge `4663 Read Object`, `Source=HTTP`, `SubjectUnix Uid=0 Gid=1` |
| NFS-Schreiben | NFSv3 hat `4656 Create Object` und `4663 Write Object` (`Uid=0 Gid=0`). NFSv4.1 hat `4656 Open Object`, `4663 Write Object` und `4658 Close Object` (`Uid=0`. `uid 20001` hat `Uid=20001 Gid=20100`) |
| NFS-Lesen (nach Verwerfen des Caches) | Bei 6 NFSv3- und 3 NFSv4.1-Aufrufen 9 Einträge `4663 Read Object`. Vor dem Verwerfen des Caches 0 Einträge |
| Alle Operationen unter `plain` (ohne Audit-ACE) | 0 Einträge |

Der Ingest, der auf die Wiederherstellung mit S3 Glacier Flexible Retrieval `Standard` wartet. Die Bedingungen sind 5 Objekte zu je 256 KiB (`GLACIER`, `tier=Standard`, `days=7`), ein Volume im UNIX-Stil (Access Point von root), `ApprovalSigning=true` (nicht umgeschaltet), `RequireSeparateApprover=false`, `MapConcurrency=5`, `RestorePollMinutes=30` und `RestoreMaxWaitHours=72`. Zwei Stacks wurden zur selben Zeit gestartet, die Läufe begannen zwischen 15:22:18 und 15:22:19, die Freigabe war um 15:22:28.

| Punkt | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| Wiederherstellungsanfragen | 15:22:32 bis 15:22:34 (5 Anfragen) | 15:22:33 bis 15:22:34 (5 Anfragen) |
| Von der Anfrage bis zum Ende der Wiederherstellung (`head-object` alle 60 Sekunden) | 3 Stunden 1 Minute 32 Sekunden bis 3 Stunden 11 Minuten | 3 Stunden 3 Minuten 38 Sekunden bis 3 Stunden 8 Minuten 54 Sekunden |
| Zeitpunkt, zu dem der Lauf das Ende bemerkte (7. Prüfung im Abstand von 30 Minuten) | 18:52:40 bis 18:52:41 | 18:52:40 bis 18:52:41 |
| Ergebnis | 5/5 `APPROVAL_EXPIRED` (`COMPLETED_WITH_ERRORS`). Nicht kopiert, `bytesCopied=0`. Das Ledger bleibt `INGEST_APPROVED`, bei allen `notCopiedReason=APPROVAL_EXPIRED` | 5/5 `INGEST_VERIFIED` (`COMPLETED`). `bytesCopied=1,310,720` |
| Gesamter Lauf | 3 Stunden 30 Minuten 26 Sekunden | 3 Stunden 30 Minuten 28 Sekunden |

Vom Ende der Wiederherstellung (18:24 bis 18:33) bis zum Bemerken durch den Lauf vergingen höchstens 28 Minuten 34 Sekunden. Eine Abweichung der Signatur (`APPROVAL_SIGNATURE_INVALID`) trat nicht auf. Die Wiederherstellung von 4 Dateien am 2026-12-08 dauerte 3 Stunden 2 Minuten bis 3 Stunden 13 Minuten, also im selben Bereich wie diesmal.

1.000 Objekte in ein Volume im NTFS-Stil. Die Bedingungen sind 1.000 Objekte zu je 1 KiB (`t4src/`), `MapConcurrency=4`, ein WINDOWS-Access-Point (lokaler Benutzer der Arbeitsgruppe) und am Ziel-Elternverzeichnis ein mit ONTAP REST ausdrücklich ergänzter ACE.

| Geprüfter Inhalt | Ergebnis |
|---|---|
| 1 Ingest | 1.000/1.000 `INGEST_VERIFIED`. Start 7 Sekunden nach der Freigabe. Gesamter Lauf 10 Minuten 2 Sekunden (Map des Ingest 9 Minuten 43 Sekunden). `bytesCopied=1,024,000`. Abweichungen, Fehler und vorhandene Einträge: 0 |
| 1 Stichprobe | Der Eigentümer ist der Benutzer des Access Points. Die ACL erbt 3 Zeilen des Elternverzeichnisses (Administrators, Benutzer des Access Points, Everyone). Der vererbte ACE für `Everyone` ließ sich mit REST nicht entfernen und blieb |

Die 1.000 Dateien im UNIX-Stil dauerten auf einem anderen Dateisystem 10 Minuten 7 Sekunden (2026-12-08, `MapConcurrency=4`). Beides sind Einzelmessungen, daher wird der Unterschied von 5 Sekunden nicht als Unterschied der Geschwindigkeit gelesen.

OIDC-Identität und S3 Access Grants. Der IdP ist ein Cognito-User-Pool (Benutzer `oidc-allowed` und `oidc-denied`, die Gruppe `ingest-writers` enthält nur `oidc-allowed`, Gültigkeit des ID-Tokens 60 Minuten), der Benutzer des Access Points ist ein lokaler UNIX-Benutzer von ONTAP.

| Geprüfter Inhalt | Ergebnis |
|---|---|
| Rolle für OIDC mit dem Token von `oidc-allowed` übernehmen, `CopyObject` | Übernahme 3/3, `CopyObject` 3/3 |
| Dieselbe Rolle mit dem Token von `oidc-denied` übernehmen | 3/3 `AccessDenied` (nicht übernommen) |
| Kontrolle: Mit dem Token von `oidc-allowed` eine Rolle mit abweichendem `sub` in der Vertrauensstellung übernehmen | 1/1 `AccessDenied` (nicht übernommen) |
| Kontrolle: `CopyObject` mit einer Rolle von Identity Center | 6/6 erfolgreich (3 vor und 3 nach dem Anhängen der Access-Point-Richtlinie) |
| Access-Point-Richtlinie. Erlaubte Rolle | 3/3 erfolgreich |
| Dieselbe Richtlinie. Nicht erlaubte Rolle (Übernahme erfolgreich) | 3/3 `AccessDenied`. Es wurde keine Datei angelegt |
| Dieselbe Richtlinie. Als Ausnahme eingetragene Verwaltungsrolle von Identity Center | 3/3 erfolgreich |
| CloudTrail | 11 Verwaltungsereignisse `AssumeRoleWithWebIdentity` (erfolgreich). Die 4 fehlgeschlagenen Aufrufe: 0 Ereignisse im verwendeten Trail und auch mit `lookup-events` 0. 15 Datenereignisse `CopyObject` (OIDC 6, Identity Center 6, `AccessDenied` 3), zu jedem 1 `GetObject` (`AWS Internal`) |
| Dateiseite | Die 12 Dateien aus 6 OIDC- und 6 Identity-Center-Aufrufen haben alle uid 30001, gid 30100 und Modus 644. Das ONTAP-Audit zeigt 12 Einträge `4656 Create Object`, `Source=HTTP`, `uid=30001 gid=30100` |
| S3 Access Grants. Grant auf ein Präfix eines Allzweck-Buckets (Kontrolle) | Anlegen 1/1. `GetDataAccess` lieferte `s3://<Bucket>/t5/*` (nachdem `s3:GetDataAccess` zur Rolle hinzugefügt wurde. Davor `AccessDenied`) |
| S3 Access Grants. Grant auf einen Access Point von FSx for ONTAP | Alias als Bucket: nicht anlegbar 1/1 (`InvalidAccessGrant`, eine Meldung, dass der angeforderte S3-Bucket nicht gefunden wurde). Form des Access-Point-ARN: nicht anlegbar 1/1 (`The specified Access Grant is invalid`). `GetDataAccess` mit dem Alias als Ziel liefert `AccessDenied` (kein Grant) |
| Registrierung des Standorts | Ohne `aws:SourceArn` in der Vertrauensrichtlinie `InvalidIamRole` (1 Mal). Mit ergänzter Bedingung erfolgreich. Beim Aufräumen wurden Grant, Standort, Instanz und Rollen gelöscht |

Abweichend von der Erwartung waren in dieser Prüfung folgende Punkte.

- Auch bei angehaltenem LDAP-Server schlug keine Datenoperation des Access Points 32 Minuten lang fehl. Mit `ttl=PT1M` war es genauso. Auch bei einem Stopp von 6 Stunden (1 Mal) gelang `CopyObject` über die vorhandenen Access Points 150/150. Zusammen damit, dass die Änderung von `uidNumber` nicht übernommen wurde, lässt sich das so lesen, dass aufgelöste Werte irgendwo in ONTAP erhalten bleiben (der Mechanismus wurde nicht geprüft).
- Ein Fehler bei der Auflösung des Benutzers war kein API-Fehler, sondern nach etwa 40 Sekunden `FAILED`.
- Bei NFSv4.1 wurden in einer Umgebung ohne Zuordnung der ID-Domäne sowohl LDAP-Benutzer als auch lokale Benutzer als 65534 angezeigt.
- Eine numerische UID als Name für `UnixUser` führte zu `FAILED`.
- Das Audit beim Anlegen über den S3-Pfad war nur `Create Object`, das `Write Object` des Anlegens über NFS kam nicht hinzu.
- In die Vertrauensrichtlinie der OIDC-Rolle ließ sich kein Bedingungsschlüssel für Gruppen schreiben.
- Ein fehlgeschlagenes `AssumeRoleWithWebIdentity` erschien nicht im verwendeten Trail.
- `userIdentity.type` der Datenereignisse einer OIDC-Identität war `AssumedRole`, `WebIdentityUser` gab es nur bei Verwaltungsereignissen.

### Ergebnisse der zusätzlichen Prüfungen

Die Umgebung ist 2026-12-09 bis 2026-12-10 (UTC), ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` der 1. Generation (1.024 GiB, 128 MBps). Die Anzahl der Läufe ist die Zahl der Wiederholungen desselben Verfahrens mit neuem Namen (Benutzer, Access Point, Ausführungs-ID). Alle Zeiten sind UTC.

Ingest mit Wartezeit auf eine S3-Glacier-Wiederherstellung: 5 Objekte zu je 256 KiB, Volume im UNIX-Stil, `RestorePollMinutes=30` und `RestoreMaxWaitHours=72`.

| Speicherklasse und `tier` | `MapConcurrency` | `ApprovalValidityHours` | Gesamter Lauf | Anfrage bis Ende der Wiederherstellung | Ergebnis |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive, `Standard` | 5 | 72 | 8 Stunden 30 Minuten 35 Sekunden | 8 Stunden 10 Minuten bis 8 Stunden 25 Minuten | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive, `Bulk` | 5 | 72 | 36 Stunden 31 Minuten 36 Sekunden | 36 Stunden 1 Minute bis 36 Stunden 31 Minuten | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval, `Standard` | 1 | 24 | 17 Stunden 31 Minuten 14 Sekunden | innerhalb von 3 Stunden 30 Minuten je Datei | 5/5 `INGEST_VERIFIED` |

- Beobachtung: Wie in der Tabelle oben (je 1 Lauf). Die untergeordneten Ausführungen des seriellen Laufs liefen nacheinander (gestartet um 23:35:25, 03:05:38, 06:35:50, 10:06:04 und 13:36:16), je etwa 3 Stunden 30 Minuten 12 Sekunden. Die 5 Dateien von `Bulk` liefen parallel und bemerkten alle bei der 73. Prüfung, die alle 30 Minuten läuft, die abgeschlossene Wiederherstellung (bei der 72. Prüfung, 36 Stunden 1 Minute nach der Anfrage, lief sie noch)
- Was die Spezifikation sagt: S3 Glacier Flexible Retrieval `Standard` dauert 3 bis 5 Stunden, S3 Glacier Deep Archive `Standard` bis zu 12 Stunden (9 bis 12 Stunden über Batch Operations) und `Bulk` bis zu 48 Stunden ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), geprüft am 2026-12-09)
- Beurteilung: Was sich sagen lässt: Die Beobachtungen liegen innerhalb der angegebenen Bereiche. Setzt man 3 Stunden 30 Minuten je Datei in die Formel (Dateianzahl ÷ `MapConcurrency`, aufgerundet) × (Dauer der Wiederherstellung + `RestorePollMinutes`) ein, ergeben sich 17 Stunden 30 Minuten, was zu den gemessenen 17 Stunden 31 Minuten 14 Sekunden passt. Der Standard `ApprovalValidityHours=24` ist für `Bulk` mit 36 Stunden 31 Minuten zu kurz. Was sich nicht sagen lässt: wie viele Minuten die Wiederherstellung jeder einzelnen Datei dauerte und die minutengenaue Abschlusszeit von `Bulk` (Grund: Zeit; die lokale Aufzeichnung der Abfragen hat Lücken, und es wurde nicht erneut gemessen)
- Nächster Schritt: Wählen Sie `ApprovalValidityHours` länger als Ihre Schätzung. Für S3 Glacier Deep Archive `Bulk` genügt 72. Ein serieller Lauf mit 10 Dateien würde 35 Stunden dauern (gerechnet, nicht gemessen), daher genügt 24 nicht

Ingest aus einem mit SSE-KMS verschlüsselten Quell-Bucket: 3 Objekte zu je 256 KiB, mit den Standardberechtigungen, die die Vorlage für die Rollen anlegt.

| Bedingung | Läufe | Ergebnis | Fehlerstufe |
|---|---|---|---|
| Standardrollen (ohne `kms:Decrypt`) | 3 | `COMPLETED_WITH_ERRORS`, 3 `FAILED`, 0 B kopiert | `GetObject` in `HashSource` (`IngestFunctionRole`) erhielt `AccessDenied` für `kms:Decrypt` (beendet nach 16 bis 18 Sekunden) |
| `kms:Decrypt` nur zu `IngestFunctionRole` hinzugefügt | 1 | `COMPLETED_WITH_ERRORS`, 3 `FAILED` | Eine Stufe später in `IngestCopy` (das S3-`copyObject` von Step Functions, `IngestStateMachineRole`), `S3.AccessDeniedException` |
| Zu beiden Rollen hinzugefügt | 3 | `COMPLETED`, 3 `INGEST_VERIFIED`, 786.432 B | Keine |

- Was die Spezifikation sagt: Zum Herunterladen eines SSE-KMS-Objekts braucht es `kms:Decrypt` für den Schlüssel ([Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html), geprüft am 2026-12-10). Auch die Beschreibung der Vorlage sagt, dass sie es nicht hinzufügt
- Beurteilung: Die Berechtigung brauchen 2 Rollen (die Funktion, die für Hash und Abgleich liest, und der Zustandsautomat, der das Kopieren aufruft), und wird nur eine korrigiert, verschiebt sich der Fehler auf die nächste Stufe. Ob auch die Task-Rolle von Fargate (über 5 GiB) sie braucht, wurde nicht gemessen (Grund: außerhalb des Umfangs)
- Nächster Schritt: Ist die Quelle SSE-KMS, fügen Sie `kms:Decrypt` für diesen Schlüssel sowohl `IngestFunctionRole` als auch `IngestStateMachineRole` hinzu, bevor Sie freigeben

Erneute Messung der 10 Fälle des Ingest: `RequireSeparateApprover=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`, je 3 Läufe.

| Fall | Ergebnis (je 3 Läufe) | Laufzeit |
|---|---|---|
| Ohne Freigabe (`requireApproval: false`), 64 B und 1 MiB | `COMPLETED`, 2 Dateien `INGEST_VERIFIED` | 8,4 bis 9,0 Sekunden |
| Mit Freigabe (Standard), nach etwa 30 Sekunden freigegeben | `COMPLETED`, 2 Dateien `INGEST_VERIFIED`. 0 Dateien vor der Freigabe | 35,6, 42,1 und 42,7 Sekunden |
| Freigabe abgelehnt | `REJECTED_OR_TIMED_OUT`, 0 Dateien | 4,9 bis 5,2 Sekunden |
| Freigabe durch denselben Prinzipal wie den Starter | `APPROVAL_REFUSED` | 5,0 bis 5,1 Sekunden |
| Timeout der Freigabe (1 Stunde) | `REJECTED_OR_TIMED_OUT` (`States.Timeout`) | 3.602,2 bis 3.603,5 Sekunden |
| S3 Glacier Flexible Retrieval, 256 KiB, `Expedited` | 1 Datei `INGEST_VERIFIED` | 127,8 bis 128,1 Sekunden |
| Der Access Point hat denselben Schlüssel bereits (64 B; die Quelle hat 128 B) | 1 Datei `EXISTS`. Die Datei im Access Point bleibt 64 B | 4,2 bis 4,5 Sekunden |
| POSIX-Metadaten (Eigentümer 1234, Gruppe 5678, Modus 0100640, mtime 2020-01-02 03:04:05 UTC) | Direkt nach dem Kopieren 0:1 und Modus 644. Nach `reapply.sh`: 1234:5678, 640, mtime 2020-01-02 03:04:05 UTC. Das SHA-256 ändert sich nicht | 11,5 bis 13,8 Sekunden |
| 54.525.952.000 B (etwa 50,8 GiB) | `COMPLETED_WITH_ERRORS`, 1 Datei `RESTORED_IN_BUCKET`. 0 Dateien im Access Point | 4,2 bis 5,5 Sekunden |
| 5.452.595.200 B (etwa 5,08 GiB), Fargate, 3 Läufe gleichzeitig | 1 Datei `INGEST_VERIFIED`. Das SHA-256 per NFS stimmte bei 3/3 mit der Quelle überein | 409,2 bis 410,6 Sekunden |

- Beobachtung: Die Ergebniskategorie aller 10 Fälle entsprach den Messungen vom 2026-12-07 bis 2026-12-08. Der Fall mit Fargate dauerte 409 bis 411 Sekunden, gegenüber 257,8 Sekunden bei einem Einzellauf. Bei den POSIX-Metadaten war der Eigentümer direkt nach dem Kopieren 0:1, und die gid unterscheidet sich je nach Umgebung (bei der Messung vom 2026-12-08 war sie 2)
- Was die Spezifikation sagt: Keine Angabe zu Startzeit und Übertragungszeit von Fargate (geprüft am 2026-12-10, durchsuchte Seite: die README dieses Patterns). Das Beispiel für `show-creds` auf der Seite zur Fehlersuche von AWS zeigt die GID von root als `daemon` (gid 1)
- Beurteilung: Der Fall mit Fargate unterscheidet sich durch 3 gleichzeitige Läufe, eine andere Instanz von FSx for ONTAP und ein Subnetz über NAT, daher dient er nicht dem Vergleich der Geschwindigkeit. Sagen lässt sich nur, dass dieselbe Implementierung 5,08 GiB in etwa 410 Sekunden abgeglichen hat
- Nächster Schritt: Geben Sie bei einer Zeitangabe die Bedingungen an, etwa „etwa 410 Sekunden bei 3 gleichzeitigen Läufen (2026-12-10, 128 MBps)“. Fügen Sie bei einer gid die Ausgabe von `show-creds` bei. Die Übergabe eines STS-ARN (`assumed-role/...`) als `requestedBy` wurde mit `InvalidInput` abgelehnt (8 Läufe). Übergeben Sie den ARN der IAM-Rolle

</details>

## Verzeichnisstruktur und Tests

```
archive-verify-delete/
├── template.yaml                # SAM. Bucket, Ledger, 10 Lambda-Funktionen, 3 Zustandsautomaten (archive, restore, ingest), Fargate (optional), 12 Alarme
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

Die Domänenlogik (Prüfsummen, Eingabeprüfung, Ledger, Abgleich nach der Rückholung) liegt in [`shared/archive_verify/`](../../../shared/archive_verify/) und wird mit `shared/tests/` getestet. Das Lesen und Schreiben auf den Access Point läuft über `shared/s3ap_helper.py`.

### Lokale Tests

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

Um zu bestätigen, dass eine defekte Löschentscheidung erkannt wird, wurden `test_does_not_delete_when_etag_changed` und `test_does_not_delete_when_size_differs_but_etag_equal` einmal mit einem Stub ohne den ETag-Vergleich ausgeführt, und beide Tests scheiterten mit `assert 'DELETED' == 'CHANGED'`. Die Prüfung des Freigabeeintrags und der Ausschluss von 50 GiB wurden so umgesetzt: Zuerst wurden die Tests geschrieben und mit dem Code vor der Änderung ausgeführt, und es wurde bestätigt, dass sie mit `assert 'DELETED' != 'DELETED'` und `KeyError: 'skippedTooLarge'` scheitern.

## Weiterführende Dokumente

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i) (Englisch)
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m) (Englisch)
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo) (Englisch)
- [Architektur](docs/architecture.md)
- [Kompatibilitätshinweise zu S3 Access Points](../../../docs/s3ap-compatibility-notes.md)
- [Vergleich von 9 Mechanismen zum Verschieben in Archivklassen](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)
- [Einsatzzwecke und Integrationen: Dateien nach S3 Glacier verschieben und aus dem Volume entfernen (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (JA)
- [Besitzer, ACL und Audit übernommener Dateien (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject) (EN)
- [Zwei Autorisierungsebenen eines Access Points und die Messungen zum Ingest (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## Vor dem Produktivbetrieb lesen

Wie sich die nach der Bereitstellung auftretenden Einschränkungen in Entwurfsentscheidungen übersetzen, steht im [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook) beschrieben. Liegt derselbe Inhalt an zwei Stellen, überlebt die nicht mehr gepflegte Kopie die korrigierte.

- [Datennutzung](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — Einschränkungen des Zugriffs über einen Access Point (alle Patterns)
- [Datensicherung](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — wo sich die Entscheidungen für dieses Pattern häufen
- [Aufbauen](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — vor dem Produktivbetrieb durchgehen (alle Patterns)
<!-- playbook-reading:end -->
