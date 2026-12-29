# archive-verify-delete: flujos de trabajo «archiveless» de archivado e ingesta, con verificación y aprobación

🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | Español

📚 **Documentación**: [Arquitectura (JA)](docs/architecture.md) | [Architecture (EN)](docs/architecture.en.md)

## Descripción general

![Diagrama de dos filas. Archivado: los archivos del volumen de Amazon FSx for NetApp ONTAP se copian a un bucket de S3 a través de S3 Access Points; tras la comprobación de consistencia y la aprobación, se borran los originales. Ingesta: los objetos de un bucket de S3 se copian al volumen a través de S3 Access Points y no se borra nada.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Versión con fondo oscuro](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

En un volumen (el lugar donde se guardan los archivos) de Amazon FSx for NetApp ONTAP (FSx for ONTAP, un servicio de almacenamiento de archivos administrado de AWS), los archivos de un proyecto terminado, por ejemplo, se conservan durante años casi sin abrirse y siguen ocupando capacidad. A la inversa, a veces se quieren usar datos que están en S3 bajo permisos de acceso a archivos y los registros de auditoría de ONTAP.

Archiveless es la idea de que los usuarios (las personas que usan los archivos) no tengan que preocuparse de dónde se guardan los datos archivados ni de qué recursos los contienen, igual que serverless les ahorra pensar dónde están los servidores y qué recursos los ejecutan. El « less » significa lo mismo que en serverless: los servidores no desaparecen, sino que los usuarios dejan de tener que pensar dónde están. El archivo también sigue existiendo; los usuarios solo dejan de gestionar dónde se conserva.

archive-verify-delete (este código) aplica la idea entre FSx for ONTAP y Amazon S3. Tiene dos procesos, el proceso de archivado (del volumen a S3 Glacier) y el proceso de ingesta (de S3 al volumen), y el nombre archiveless abarca ambos.

- **Archivado**: Los archivos de acceso poco frecuente del volumen se copian a un bucket con una clase de almacenamiento S3 Glacier (una clase de bajo coste para conservación a largo plazo). Una comprobación de integridad confirma que cada copia coincide con su original y, cuando una persona aprueba, los archivos originales se retiran del volumen, lo que libera capacidad.
- **Ingesta**: Los datos de S3 se copian al volumen de FSx for ONTAP como archivos. Los archivos quedan entonces bajo permisos de acceso a archivos (ACL de Windows, propietario UNIX) y los registros de auditoría de ONTAP. No se retira nada.

El « delete » del nombre archive-verify-delete designa el paso que retira los archivos originales en el proceso de archivado. La ingesta no retira nada.

Ambos procesos son flujos de trabajo sin servidor, con verificación y aprobación, basados en AWS Step Functions (un servicio de flujos de trabajo) y AWS Lambda (un servicio de ejecución de funciones). Los archivos del volumen se leen y se escriben mediante S3 Access Points (una entrada que expone un volumen a través de la API de S3).

**Alcance de archiveless.** No equivale a un acceso transparente. Un archivo archivado y retirado no se puede abrir en su ruta original.

**La espera para recuperar un archivo.** Para recuperarlo se inicia una restauración y se espera la recuperación (retrieval) del objeto de S3 Glacier. La espera va de minutos a 48 horas, según la clase de almacenamiento y el `tier` (el ajuste de S3 Glacier para la velocidad de recuperación). Los usuarios deben aceptar esa espera.

**Lo que evita seguir las ubicaciones.** Un ledger (una tabla de DynamoDB) registra adónde fue cada archivo. Las máquinas de estados (flujos de trabajo de Step Functions) copian, comprueban la integridad, retiran, restauran e ingieren. Durante la operación, las personas inician ejecuciones y las aprueban. Las personas también hacen la configuración inicial (la política del Access Point y, antes de una ingesta, la ACL de la carpeta superior) y, tras una restauración, reaplican el propietario, el modo y la hora de modificación en un host que monta el volumen por NFS. En este documento, las personas que inician y aprueban las ejecuciones son los « operadores » ([Términos usados en este documento](#términos-usados-en-este-documento)).

**Qué obtiene.** Código reutilizable. Una plantilla de AWS SAM crea 2 máquinas de estados (`archive` y `restore`), más `ingest` solo cuando se define `IngestSourceBucketName`. Crea hasta 10 funciones de Lambda; las de ingesta y de ONTAP REST existen solo con sus parámetros. El código está en el repositorio FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns (el repositorio de patrones), en `solutions/data-lifecycle/archive-verify-delete/`.

**A quién va dirigido.**

- Quienes deciden si les concierne a su organización (administradores de TI, planificadores, responsables): esta visión general permite saber si tiene el problema « liberar capacidad en un volumen » o « manejar datos de S3 bajo permisos y auditoría de archivos ». Siempre hay una aprobación humana antes de retirar un archivo.
- Ingenieros que lo despliegan: pueden usar la AWS CLI y la AWS SAM CLI y asociar S3 Access Points a un volumen de FSx for ONTAP.

**Cómo empezar.** Empiece por uno de estos dos. Los requisitos previos (herramientas, permisos, condiciones del Access Point) están en [Qué necesita](#qué-necesita).

- Archivado: empiece con un dry run de 5 archivos como máximo. No retira ningún original y solo hay que decidir 4 valores. [Primer dry run](#primer-dry-run)
- Ingesta: ingiera unos pocos objetos esperando antes la aprobación de un operador. No se copia nada antes de la aprobación. [Primera ejecución de la ingesta](#primera-ejecución-de-la-ingesta)

### Alcance verificado y límites que influyen en la decisión

**Alcance verificado.** Pruebas unitarias y ejecuciones en recursos reales de AWS en la región de Tokio (ap-northeast-1). Lo que se verificó y lo que no figura en [Registro de mediciones](#registro-de-mediciones) y [Restricciones y puntos sin comprobar](#restricciones-y-puntos-sin-comprobar).

**Límites que influyen en la decisión.**

- Un archivo archivado y retirado no se puede abrir en su ruta original. Al recuperarlo, la espera de la recuperación va de minutos a 48 horas. Las 48 horas son el tiempo habitual de S3 Glacier Deep Archive `Bulk` en la documentación de AWS, no un límite superior garantizado (véase `ApprovalValidityHours` y `RestorePollMinutes` en [Seleccionar los parámetros](#seleccionar-los-parámetros)). La espera es por archivo. El `tier` predeterminado de `restore` es `Bulk` y el `MapConcurrency` predeterminado es 1, de modo que las esperas de varios archivos se suman, aproximadamente el número de archivos por la espera de uno. La fórmula para estimarla está en la fila « Espera de la restauración en la ingesta y vigencia de la aprobación » de [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción).
- No es una copia de seguridad. Hay una copia (dos si configura un segundo bucket) y ningún punto de recuperación en un momento dado ([Reparto de funciones con la copia de seguridad](#reparto-de-funciones-con-la-copia-de-seguridad)).
- Este código no configura ninguna función de inmutabilidad en el bucket de archivado ([Periodo de retención e inmutabilidad](#periodo-de-retención-e-inmutabilidad)).
- Las condiciones en que este código encaja y en que no encaja están en la tabla de [Cuándo encaja este patrón y cuándo no](#cuándo-encaja-este-patrón-y-cuándo-no).

### Orden de lectura

Para desplegar este código, lea en este orden.

| Etapa | Dónde | Qué obtiene |
|---|---|---|
| 1. Comprobar los requisitos | [Qué necesita](#qué-necesita) | Herramientas, permisos y condiciones del Access Point |
| 2a. Primera ejecución (archivado) | [Primer dry run](#primer-dry-run) | Copiar y comprobar hasta 5 archivos sin retirar los originales. Solo hay que decidir 4 valores |
| 2b. Primera retirada (archivado) | [Primera retirada de prueba](#primera-retirada-de-prueba) | Retirar de verdad de 1 a 3 archivos de prueba tras la aprobación y comprobar el resultado |
| 2c. Primera restauración (archivado) | [Primera restauración](#primera-restauración) | Restaurar un archivo de prueba retirado y comprobar la espera y el resultado |
| 2d. Primera ejecución (ingesta) | [Primera ejecución de la ingesta](#primera-ejecución-de-la-ingesta) | Añadir `IngestSourceBucketName`, desplegar e ingerir unos pocos objetos tras la aprobación. No se retira nada |
| 3. Valores para su entorno | [Seleccionar los parámetros](#seleccionar-los-parámetros) | El orden y la justificación de los 37 parámetros |
| 4. Cómo funciona | [Flujo de procesamiento](#flujo-de-procesamiento), [Operaciones de aprobación](#operaciones-de-aprobación) | Transiciones de estado, aprobar y rechazar |
| 5. Antes de producción | [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción), [Ejecución en producción](#ejecución-en-producción) | Comprobaciones antes de permitir retirar archivos en un volumen de producción. Cada fila indica si se aplica al archivado, a la ingesta o a ambos. Después, la ejecución en producción del archivado |
| 6. Referencia | [Registro de mediciones](#registro-de-mediciones), [Restricciones y puntos sin comprobar](#restricciones-y-puntos-sin-comprobar) | Lo que se verificó y lo que no |
| Si algo falla | [Problemas en la primera ejecución](#problemas-en-la-primera-ejecución) | Fallos que dependen del entorno: Python, SSO, un `samconfig.toml` existente, etc. |

### Funcionamiento en pocas palabras

**Cómo se leen y se escriben los archivos.** Copiar, comprobar la integridad, retirar y restaurar usan la API de S3 de S3 Access Points. Estas tareas no necesitan montaje NFS ni recurso compartido SMB. Hay dos excepciones. La selección por último momento de acceso (`selection=ATIME`) y la lectura de atributos usan la API REST de ONTAP, que requiere una función Lambda en su VPC, las credenciales de ONTAP y el punto de conexión de administración. Volver a aplicar el propietario, el modo y la hora de modificación tras una restauración se hace en un host que monta el volumen por NFS.

1. Registrar en el ledger (una tabla de DynamoDB) el tamaño, el ETag, el SHA-256 y el CRC64NVME del archivo original
2. Copiar con `CopyObject` al bucket de archivado indicando la clase de almacenamiento (la clave es `<ArchivePrefix><runId>/<clave original>`)
3. Comparar la suma de comprobación que devuelve el bucket con el valor del ledger
4. Una persona aprueba la lista de archivos que coinciden. La aprobación se registra en el ledger como `APPROVED`. Si quien aprueba es la misma identidad que inició la ejecución, se rechaza la aprobación (valor predeterminado; se comparan valores declarados, no es una prueba de identidad)
5. Solo para los archivos que están en `APPROVED` en el ledger, comprobar que el ETag y el tamaño del archivo original en el Access Point coinciden con el ledger y, después, borrar el original

Al restaurar, el patrón busca en el ledger los archivos de destino, solicita la recuperación de los objetos del bucket, espera a que termine y devuelve los archivos al Access Point con `CopyObject`. El archivo restaurado se vuelve a leer y se coteja con el SHA-256 y el CRC64NVME del ledger.

### Periodo de retención e inmutabilidad
Este patrón no usa S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock ni el bloqueo de snapshots, y tampoco aparecen en la plantilla. No fija ningún período de retención, por lo que los objetos del bucket de archivado se pueden borrar con el permiso adecuado. Las premisas de este patrón y la comparación con otros métodos están en la [comparación de 9 mecanismos para mover a clases de archivado](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (en japonés).
### Cuándo encaja este patrón y cuándo no

| Condiciones en las que encaja | Condiciones en las que no encaja (elija otro método) |
|---|---|
| Los archivos de acceso poco frecuente ocupan capacidad de SSD, y la capacidad de SSD del sistema de archivos se puede reducir | En los sistemas de archivos de 1.ª generación, la capacidad de SSD aprovisionada solo se puede aumentar, no reducir (lo dice la documentación de AWS); por eso considero que mover archivos no baja el precio del SSD (juicio que saco de esa indicación; no medí el precio). En la 2.ª y la 3.ª generación se puede reducir, pero tarda de horas a semanas y se detiene si el uso del SSD supera el 80 % ([File system storage capacity and IOPS](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/storage-capacity-and-IOPS.html), comprobado el 2026-12-08). Compruebe antes si basta con la clasificación en niveles del pool de capacidad |
| Cada archivo tiene al menos 128 KiB (el mínimo predeterminado) y se puede leer de forma independiente | Volúmenes en los que la mayoría de los archivos son pequeños. S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive añaden 40 KB de metadatos por objeto, y S3 Glacier Instant Retrieval factura cada objeto como mínimo como 128 KB ([Comparación de clases de almacenamiento de Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), comprobado el 2026-11-26). Con archivos pequeños, el añadido es mayor que los datos |
| Una persona puede revisar la lista antes de mover, y se admite la espera de la aprobación | Operaciones que quieren borrar automáticamente sin aprobación. El borrado de este patrón no se realiza sin aprobación |
| La restauración puede tardar de minutos a decenas de horas (según la clase y el `tier`) | Archivos que permanecen abiertos y se siguen escribiendo (bases de datos, imágenes de disco de VM) y usos en los que solo se mueve una parte de datos tabulares |
| No hay requisitos de período de retención ni de inmutabilidad, o los cumple otro mecanismo | Usos en los que solo este patrón debe cumplir retención e inmutabilidad (WORM). Este patrón no usa Object Lock ni similares |
| No hace falta que un servicio de análisis lea directamente los objetos del bucket de destino | Usos en los que se quiere consultar directamente con Amazon Athena los archivos archivados. Athena omite los objetos de S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive salvo que `read_restored_glacier_objects` esté en `true` en cada tabla. Aun con `true`, solo lee objetos ya restaurados y no restaura nada por sí misma. El ajuste solo se aplica a tablas de Apache Hive ([Query restored Amazon Glacier objects](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html), comprobado el 2026-12-08). Esta fila trata de Athena; no cubre otros servicios de análisis |

### Reparto de funciones con la copia de seguridad

El archivado de este patrón no es una copia de seguridad. Hay una sola copia en el bucket de archivado (dos si configura un segundo bucket), no tiene puntos de recuperación en momentos concretos y tampoco sirve para restaurar el volumen entero. Elija el medio según lo que quiera proteger.

| Qué se quiere proteger | Medio adecuado | Condiciones del medio (según la documentación, comprobado el 2026-12-08) |
|---|---|---|
| Volver a un volumen en un momento dado tras un borrado accidental o una corrupción | Copias de seguridad de volúmenes de FSx for ONTAP (copias diarias automáticas, AWS Backup) | El destino es un volumen nuevo en un sistema de archivos de FSx for ONTAP de la misma región. Si el uso del SSD del volumen supera el 98 % al crear el snapshot de la copia, la copia falla ([Protecting your data with volume backups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/using-backups.html)) |
| Recuperar archivos sueltos tras un borrado accidental reciente | Snapshots del volumen | Usan capacidad del mismo volumen. Mientras un snapshot conserva el archivo retirado, no se libera toda la capacidad del archivo. En una medición, retirar un archivo de 1 GiB del que se había hecho un snapshot tras escribirlo redujo el uso del volumen en unos 800 MiB (volumen con eficiencia de almacenamiento, una ejecución; el snapshot usó más que la reserva para snapshots y el exceso se comió parte del uso del volumen). Sin snapshot, la capacidad volvió en menos de 10 segundos |
| Replicar en otro sistema de archivos | SnapMirror | El destino también necesita capacidad |
| Conservar a largo plazo archivos de acceso poco frecuente y recuperarlos archivo a archivo | Este patrón | No cumple retención ni inmutabilidad. La espera de la restauración va de minutos a decenas de horas |

Las copias diarias automáticas de un volumen de FSx for ONTAP están activadas de forma predeterminada al crear el sistema de archivos, y el período de retención predeterminado es de 30 días (máximo 90 días) (misma página). Los archivos que archivó y borró siguen en la copia de seguridad durante ese período. El período de retención se lee con `aws fsx describe-file-systems --query "FileSystems[].[FileSystemId,OntapConfiguration.AutomaticBackupRetentionDays]"`. Antes de aprobar un borrado, compruebe que la existencia de copias de seguridad y su período de retención se ajustan a la política de su organización.

En el repositorio FSx-for-ONTAP-Cyber-Resilience-Patterns, [Solicitudes de borrado y copias que permanecen tras el borrado](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/data-protection/deletion-requests-and-retained-copies.md) enumera en qué copias (instantáneas, destinos de SnapMirror, copias de seguridad) permanecen los archivos que archivó y retiró, y hasta cuándo, y explica cómo cerrar la ruta que lee instantáneas a través de S3 Access Points. El procedimiento y las restricciones para conservar un punto de recuperación que no se pueda borrar hasta su vencimiento están en [Tamperproof Snapshot](https://github.com/Yoshiki0705/FSx-for-ONTAP-Cyber-Resilience-Patterns/blob/main/docs/ontap-native/tamperproof-snapshot.md), en el mismo repositorio. Este patrón no configura ninguno de los dos bloqueos.

### Términos usados en este documento

| Término | Significado |
|---|---|
| Usuario | Persona que usa los archivos. Para recuperar un archivo, el usuario debe aceptar la espera de la recuperación |
| Operador | Persona que inicia una ejecución y la aprueba. Esas son las tareas diarias de las personas durante la operación. La configuración inicial y la reaplicación de atributos tras una restauración también las hacen personas |
| Principal | El que llama a una API, por ejemplo un usuario o un rol de IAM. « La misma persona inició y aprobó » significa el mismo principal |
| Access Point | Una de las entradas de S3 Access Points que asocia a un volumen. Como a un bucket de S3, se le llama mediante un alias (un nombre que se usa en lugar del nombre del bucket). El nombre de la funcionalidad es «S3 Access Points» |
| Ledger | Una tabla de DynamoDB con el estado de cada archivo (`SELECTED`, `VERIFIED`, `APPROVED`, `DELETED`, entre otros), sus sumas de comprobación y atributos, y el registro de aprobaciones. La clave es `(runId, key)` |
| `runId` | El identificador de una ejecución. Forma parte de la clave del bucket de archivado y de la clave del ledger. Si la entrada no lo indica, se usa el nombre de la ejecución de Step Functions |
| Copia | El objeto creado en el bucket de archivado. La segunda copia es otro objeto en un bucket distinto de la misma región |
| dry run | Una ejecución con `dryRun=true`. Crea y coteja las copias, pero no borra los archivos originales. También espera una aprobación |
| Restauración | El proceso que devuelve archivos desde las copias al Access Point del volumen (máquina de estados `restore`). Hacer legible un objeto de S3 Glacier se llama aquí «recuperación» (retrieval) y es una parte de la restauración |
| ETag | El valor que S3 devuelve para cada objeto. En FSx for ONTAP S3 Access Points no es un hash del contenido. En este entorno (una medición cada una) cambió cuando `touch` solo modificaba la hora de modificación, fue igual para 3 archivos con el mismo tamaño y la misma hora de modificación pero distinto contenido, y no cambió con `chown` ni `chmod`. Este código compara el ETag con el ledger como señal de que cambió el tamaño o la hora de modificación, y confirma el contenido con SHA-256 y CRC64NVME |
| SHA-256, CRC64NVME | Sumas de comprobación de todo el contenido del archivo |
| Token de tarea | La cadena que emite `waitForTaskToken` de Step Functions para que quien aprueba devuelva una aprobación o un rechazo |
| `claim` | El ARN de la ejecución que llama, que se pasa al invocar la función `delete`. Solo se borran los elementos cuyo `approvalExecutionArn` en el ledger coincide con él |
| `reconcile` | Una acción de la función `delete` (no es una función Lambda aparte). Ordena los elementos `DELETING` y `APPROVED` que dejó un borrado interrumpido para que coincidan con el estado del Access Point. Se ejecuta al iniciar el mismo `runId` con `"resume": true` |
| EMF | El formato Embedded Metric Format de CloudWatch. Un formato que genera métricas a partir de los registros de las funciones |

## Primer dry run

Un dry run (`dryRun=true`) copia los archivos seleccionados al bucket de archivado, los coteja y espera la aprobación. No borra los archivos originales. Sin embargo, las copias quedan en la clase de archivado, así que se generan el precio de almacenamiento de esa clase y su período mínimo de almacenamiento (`GLACIER` 90 días, `DEEP_ARCHIVE` 180 días). Para probar, use 5 archivos o menos. Un dry run de 7 archivos, uno de ellos de 5,5 GiB, tardó 244 segundos (incluye unos 70 segundos de espera de la aprobación; 2026-11-26, 1 ejecución).

### Qué necesita

- Herramientas: AWS CLI, AWS SAM CLI y Python 3 (para `tools/render_access_point_policy.py` y `tools/verify_approval_chain.py`). `tools/verify_approval_chain.py` importa `boto3`, así que instálelo en el Python que lo ejecute con `python3 -m pip install boto3`. El Python de Homebrew rechaza `pip install` por PEP 668, por lo que debe crear un entorno virtual (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) y ejecutar `.venv/bin/python tools/verify_approval_chain.py ...` (el 2026-12-08 se comprobó, con el Python 3.15 de Homebrew, que sin `boto3` aparece `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` solo importa los módulos estándar `argparse`, `json` y `sys`. El runtime de las funciones Lambda es `python3.13` (`Globals` de `template.yaml`). No se ha comprobado si la versión local de Python sirve para `sam build`. Si no tiene Python 3.13 en local, puede compilar dentro de un contenedor con `sam build --use-container` (requiere Docker; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), comprobado el 2026-12-08). También necesita Docker para procesar con Fargate archivos de más de 5 GiB
- Permisos de la cuenta donde despliega: poder crear la pila de CloudFormation y los roles de IAM, claves de KMS, funciones Lambda, máquinas de estados de Step Functions, tablas de DynamoDB, temas de SNS, buckets de S3, alarmas de CloudWatch y reglas de EventBridge que crea la pila. El primer despliegue de SAM también crea el bucket de S3 donde se guardan los artefactos (`resolve_s3 = true` en `samconfig.toml`). `capabilities = "CAPABILITY_IAM"` es necesario porque la pila crea roles de IAM
- Un Access Point asociado a un volumen de FSx for ONTAP. Debe cumplir estas 3 condiciones
  - El estado es `AVAILABLE`
  - El origen de red es `Internet`. La mayoría de las funciones Lambda y Step Functions llaman al Access Point desde fuera de la VPC. Un Access Point con origen en una VPC no se puede usar tal cual. El origen de red no se puede cambiar después de crearlo; si no se puede usar, vuelva a crear un Access Point con origen en Internet (la comprobación y la forma del fallo con origen en una VPC están en la lista de comprobación antes de producción. La ejecución de este patrón con origen en una VPC no se midió)
  - El usuario del sistema de archivos del Access Point puede leer los archivos de destino. En las ejecuciones que borran, ese usuario también debe poder escribir en el directorio padre
- Si todavía no hay un Access Point: en un volumen existente, asócielo con `aws fsx create-and-attach-s3-access-point` o desde la consola de FSx. La condición es que el volumen esté montado (tenga una ruta de unión) ([Creating access points](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/create-access-points.html), comprobado el 2026-12-08). Si también quiere preparar el sistema de archivos para probar, el [entorno de pruebas de copia con S3 Access Points](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/examples/s3-access-points-copy) (en inglés), del repositorio FSx for ONTAP Adoption Playbook (en adelante, Playbook), que contiene el entorno de verificación de este patrón, crea y elimina un entorno desechable con una plantilla y scripts. Los pasos en japonés están en la [nota de reconstrucción](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3ap-copy-test-environment.md). En la tabla «Using this environment with archive-verify-delete» de esa README se indica de qué valor de ese entorno se toman `AccessPointAlias`, `AccessPointArn`, `VolumeUuid`, `OntapManagementIp`, `OntapSecretArn`, `VpcId` y `SubnetIds` de este patrón. Lea antes «Cost» y «Teardown» de la misma README para conocer el coste y la limpieza. No es un diseño de producción
- Archivos de prueba: 5 archivos o menos de al menos 128 KiB. Los archivos más pequeños no se seleccionan de forma predeterminada (`MinFileSizeBytes`)
- El nombre del bucket de archivado (lo crea la pila) y una dirección de correo para recibir las solicitudes de aprobación

El alias, el ARN, el estado, el volumen asociado, el usuario del sistema de archivos y el origen de red del Access Point se obtienen con los comandos siguientes. El `Type` de `Identity` es `UNIX` o `WINDOWS`, y el nombre de usuario está en `Name` de `UnixUser` o `WindowsUser` (según `FileSystemIdentity` del modelo de la AWS CLI. La salida en un sistema real no se comprobó en esta README).

```bash
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
aws s3control get-access-point --account-id <ID de cuenta de 12 dígitos> --name <nombre del Access Point> --query NetworkOrigin
```

### Pasos

1. En la raíz del repositorio, entre en el directorio del patrón y cree `samconfig.toml`.

   ```bash
   cd solutions/data-lifecycle/archive-verify-delete
   cp samconfig.toml.example samconfig.toml
   ```

2. En `samconfig.toml`, sustituya por sus valores solo los 4 siguientes. El resto funciona con los valores predeterminados. En `AccessPointArn`, sustituya también el ID de cuenta y la región del ejemplo.

   | Parámetro | Valor |
   |---|---|
   | `AccessPointAlias` | El `Alias` del comando que consulta el Access Point, completo hasta el `-ext-s3alias` final |
   | `AccessPointArn` | El `Arn` del comando que consulta el Access Point |
   | `ArchiveBucketName` | El nombre del bucket nuevo que crea la pila. Debe ser único en todas las cuentas de S3 |
   | `NotificationEmail` | La dirección que recibe las solicitudes de aprobación. Si solo prueba, funciona aunque no pueda recibir el correo (nota del paso 4) |

   `<stack>` es el `stack_name` de `samconfig.toml` (el valor del ejemplo es `fsxn-s3ap-archive-verify-delete`). En los comandos siguientes, sustituya `<stack>` por ese valor. Si prueba en una región distinta de Tokio (`ap-northeast-1`), ponga el mismo valor en `region` de `samconfig.toml` y en la región de `AccessPointArn`.

3. Compile y despliegue. En la confirmación del conjunto de cambios (`confirm_changeset = true`), responda `y`.

   ```bash
   sam build && sam deploy
   ```

   Si el estado de la pila llega a `CREATE_COMPLETE`, ha salido bien. Si termina en `ROLLBACK_COMPLETE`, lea el motivo con `aws cloudformation describe-stack-events --stack-name <stack>`, elimine la pila, corrija la causa y vuelva a ejecutar. La política del Access Point no hace falta para el dry run (en la misma cuenta pasó sin política; véase «Comportamiento confirmado en ejecuciones reales de extremo a extremo»). Se asocia antes de producción ([Política del Access Point tras el despliegue](#política-del-access-point-tras-el-despliegue)).
   Si ejecuta `sam deploy` con un perfil de IAM Identity Center (SSO), puede terminar con `Error when retrieving token from sso: Token has expired and refresh failed` (SAM CLI 1.169.0, 1 vez; `aws sts get-caller-identity` funcionó al mismo tiempo). Funcionó después de exportar credenciales de corta duración a variables de entorno y volver a ejecutar el comando.

   ```bash
   eval "$(aws configure export-credentials --format env)"
   sam deploy
   ```

   El `cp` del paso 1 sobrescribe un `samconfig.toml` existente. Si el directorio del patrón ya contiene un `samconfig.toml` y un `.aws-sam/` de una prueba anterior y no quiere reutilizarlos, indique otras ubicaciones con `sam build --build-dir <directorio> --cache-dir <directorio>` y `sam deploy --config-file <archivo>` (2026-12-09; funcionó sin editar ningún archivo del repositorio, 1 vez; no se comprobó qué ruta de plantilla hay que dar a `sam deploy` después de cambiar el directorio de salida de `sam build`).


4. Confirme la suscripción de SNS. Pulse el enlace de confirmación del correo enviado a `NotificationEmail`. Si no lo pulsa, no llegan los correos de solicitud de aprobación y la ejecución se queda esperando la aprobación.

   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
     --query 'Subscriptions[].SubscriptionArn'   # No debe quedar ningún PendingConfirmation
   ```
   Si `NotificationEmail` no puede recibir correo, el dry run también llega hasta el final. El token de tarea de aprobación está en Parameter Store, en `/<stack>/approvals/<runId>`, y como el `runId` lo elige usted en el paso 5, el paso 6 no necesita el correo. En ese caso no llegan los correos de solicitud ni de resultado de la aprobación, y la suscripción queda en `PendingConfirmation`. El 2026-12-08 se desplegó con una dirección `example.com` que no recibe correo y se comprobó que la ejecución pasa de la aprobación al borrado (1 vez). En `NotificationEmail`, ponga un valor que cumpla el `AllowedPattern` del parámetro.

5. Inicie el dry run. `<ArchiveStateMachineArn>` está en `outputs.json`. El `runId` lo elige usted (si lo omite, se usa el nombre de la ejecución de Step Functions). La restauración y la limpieza tras una interrupción usan el mismo `runId`, así que anótelo.

   `prefix` es el prefijo de clave visto desde el Access Point. Es una ruta relativa a la raíz del volumen y termina en `/`. Con los comandos siguientes se consultan las carpetas del primer nivel y, dentro de ellas, los archivos de 128 KiB o más, y se elige una carpeta con 5 coincidencias o menos (estos dos comandos no se ejecutaron para esta README).

   ```bash
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --delimiter / --max-items 20 \
     --query 'CommonPrefixes[].Prefix'
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <carpeta>/ --max-items 50 \
     --query 'Contents[?Size>=`131072`].[Key,Size]'
   ```

   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-001", "olderThanDays": 0, "prefix": "<carpeta con los archivos de prueba>/", "maxFiles": 5, "storageClass": "GLACIER"}'
   ```

   Si omite `storageClass`, la copia va a `DEEP_ARCHIVE` (período mínimo de almacenamiento de 180 días). El ejemplo indica `GLACIER` (90 días) de forma explícita para reducir el coste de la prueba. Como `olderThanDays` es 0, se incluyen todos los archivos de 128 KiB o más bajo `prefix`. En producción, ponga el número de días que quiera seleccionar.

6. Espere el correo de solicitud de aprobación (asunto `Approval needed: archive run trial-001`) y apruebe. Si no puede recibir correo, puede aprobar con el siguiente comando sin esperar la solicitud (nota del paso 4). Un dry run también espera la aprobación. Si no aprueba, termina tras `ApprovalTimeoutHours` (72 horas por defecto) con el resultado `REJECTED_OR_TIMED_OUT`. En un dry run no se ejecuta la comprobación que separa a quien inicia de quien aprueba (la etapa 7 del flujo solo se aplica con `dryRun=false`), así que para probar puede aprobar con su propia identidad. Los permisos necesarios son `ssm:GetParameter` para leer el token, el descifrado de KMS y `states:SendTaskSuccess`.

   ```bash
   TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/trial-001 --with-decryption --query Parameter.Value --output text)
   aws stepfunctions send-task-success --task-token "$TOKEN" \
     --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
   ```

   Cómo decidir las aprobaciones en producción, los roles de quien aprueba y la operación de rechazo están en [Operaciones de aprobación](#operaciones-de-aprobación).

7. Compruebe el resultado. Ha salido bien si la ejecución está en `SUCCEEDED` y `outcome` en el archivo de resultado es `DRY_RUN_COMPLETED`. Los archivos originales siguen en el volumen.

   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-001-result.json -
   ```

   | `outcome` | Significado |
   |---|---|
   | `DRY_RUN_COMPLETED` | Se copió, se cotejó, se aprobó y terminó. No se borró nada |
   | `NO_FILES` | Ningún archivo cumplió las condiciones. Revise `prefix`, `olderThanDays`, `MinFileSizeBytes` y las exclusiones |
   | `NO_VERIFIED_FILES` | Se seleccionaron archivos, pero ninguna copia superó el cotejo. Mire los elementos `MISMATCH` y `FAILED` del ledger |
   | `REJECTED_OR_TIMED_OUT` | Se rechazó la aprobación o pasó `ApprovalTimeoutHours`. No se borró nada |
   | `COMPLETED_WITH_ERRORS` | Quedaron borrados pendientes, fallos o discrepancias (en un dry run, `FAILED` y `MISMATCH`). Pase a [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo) |

   Si la ejecución falla, abra el historial de la ejecución en la consola de Step Functions y lea `error` y `cause` del estado que falló. El registro está en `/aws/vendedlogs/states/<stack>-archive`. Las claves de los archivos no aparecen en el registro.

### Limpieza tras un dry run

Las copias del dry run quedan en el bucket de archivado bajo `<ArchivePrefix>trial-001/`. Cada dry run con otro `runId` añade copias, y cada copia genera el precio de su período mínimo de almacenamiento. Las funciones de esta pila no tienen permiso para borrar, así que las copias que sobren las borra una identidad con permiso. Si borra antes de que termine el período mínimo de almacenamiento, se factura igualmente el resto de los días.

```bash
aws s3 rm s3://<ArchiveBucketName>/<ArchivePrefix>trial-001/ --recursive
```

Con `EnableArchiveVersioning=true`, quedan marcadores de borrado y versiones antiguas. El procedimiento para retirar la pila de prueba está en [Actualizar, retirar y recrear](#actualizar-retirar-y-recrear).

A continuación, [Primera retirada de prueba](#primera-retirada-de-prueba).

### Primera retirada de prueba
Después del dry run, retire de verdad unos pocos archivos de prueba y compruebe la aprobación, las condiciones de retirada y el registro del ledger. Los archivos que retira esta ejecución son la entrada de [Primera restauración](#primera-restauración). Un archivo retirado ya no se abre en su ruta original, así que use solo de 1 a 3 archivos de prueba que pueda permitirse retirar.
Los pasos de esta sección proceden de la tabla de la [entrada de inicio](#archivado-máquina-de-estados-archive) de este README, del código (`functions/delete/handler.py`, `functions/approval/handler.py`, `shared/archive_verify/plan.py`) y de `template.yaml`. No he ejecutado esta combinación de entradas para este README. Confirmé una vez, con otras entradas, una ejecución desde la aprobación hasta el borrado (2026-12-08; vea la nota del paso 4 en [Primer dry run](#primer-dry-run)).
Antes de empezar:

- Ponga de 1 a 3 archivos de prueba (de 128 KiB o más) que pueda retirar en una carpeta que no sea de producción. Los archivos de menos de 128 KiB no se seleccionan por defecto (`MinFileSizeBytes`).
- Compruebe que el usuario del Access Point puede escribir en el directorio padre de esos archivos. Si no puede, la copia se hace, pero `DeleteObject` falla con `AccessDenied`, el elemento queda en `DELETING` y el archivo se conserva ([Usuario del sistema de archivos del Access Point](#usuario-del-sistema-de-archivos-del-access-point)).
- Tras la retirada, la copia del bucket de archivo es la única copia del archivo (si no configuró una segunda copia). No borre esa copia hasta terminar la primera restauración. Igual que en el dry run, se aplican el cargo de almacenamiento y la duración mínima de almacenamiento (90 días para `GLACIER`, 180 días para `DEEP_ARCHIVE`).

Pasos:

1. Decida quién aprueba.
   - Para probar entre dos personas: use roles de IAM distintos para quien inicia y quien aprueba. Deje `RequireSeparateApprover` en `true` (el valor por defecto) ([Ejemplo de roles de quien aprueba y de quien inicia](#ejemplo-de-roles-de-quien-aprueba-y-de-quien-inicia)).
   - Para probar a solas: solo en la pila de prueba, cambie `"RequireSeparateApprover=true"` por `"RequireSeparateApprover=false"` en `samconfig.toml` y actualice con `sam build && sam deploy`. Hágalo mientras ninguna ejecución espere una aprobación ([Actualizar, retirar y recrear](#actualizar-retirar-y-recrear)). A cambio, quien inicia una ejecución puede aprobarla, así que la comprobación que separa iniciar de aprobar no funciona. Este ajuste es para pruebas; en producción déjelo en `true` ([Su propia aprobación termina en `APPROVAL_REFUSED`](#su-propia-aprobación-termina-en-approval_refused)).
2. Inicie la ejecución de retirada. Use un `runId` distinto del del dry run (un `runId` ya usado es un error de entrada). `prefix` es la carpeta con los archivos de prueba que preparó y termina en `/`. `dryRun` es el booleano JSON `false`; la cadena `"false"` es un error de entrada.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
     --input '{"runId": "trial-002", "olderThanDays": 0, "prefix": "<folder that holds the test files>/", "maxFiles": 3, "storageClass": "GLACIER", "dryRun": false}'
   ```
   Con `RequireSeparateApprover=true`, añada `requestedBy` a la entrada, con el ARN del principal que inicia la ejecución (la salida de `aws sts get-caller-identity --query Arn --output text`). Con `false` puede omitirlo.
3. Apruebe. Cuando llegue el correo de solicitud de aprobación (asunto `Approval needed: archive run trial-002`), lea antes de aprobar la lista de retirada y compruebe que solo contiene archivos que puede retirar ([Cómo decidir una aprobación](#cómo-decidir-una-aprobación)).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002.json -
   ```
   Los comandos para aprobar y rechazar están en [Comandos de aprobación](#comandos-de-aprobación). El token está en `/<stack>/approvals/trial-002`. Si nadie aprueba, la ejecución termina tras `ApprovalTimeoutHours` (72 horas por defecto) y no se retira nada.
4. Compruebe el resultado. El archivo está retirado cuando se cumplen las tres condiciones siguientes.
   - La ejecución está en `SUCCEEDED` y el `outcome` del archivo de resultado es `COMPLETED`.
     ```bash
     aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-result.json -
     ```
   - El `status` del elemento del ledger es `DELETED`.
     ```bash
     aws dynamodb get-item --table-name <stack>-ledger \
       --key '{"runId":{"S":"trial-002"},"key":{"S":"<key>"}}' \
       --projection-expression '#s' --expression-attribute-names '{"#s":"status"}'
     ```
   - El Access Point ya no tiene la clave.
     ```bash
     aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
     ```
   Con `COMPLETED_WITH_ERRORS`, vaya a [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo). El significado de los demás valores de `outcome` está en la tabla del paso 7 de [Primer dry run](#primer-dry-run).
5. Lo siguiente es [Primera restauración](#primera-restauración). Use `trial-002` como `runId` y la clave del archivo retirado como `keys`.
6. Si puso `RequireSeparateApprover=false` para probar a solas, vuelva a ponerlo en `true` y actualice la pila, o cree la pila de nuevo.

### Primera restauración
Restaure un archivo de prueba que una ejecución de archivado retiró, y compruebe la espera y el resultado. Hágalo después de una ejecución que retira los originales (`dryRun=false`; [Primera retirada de prueba](#primera-retirada-de-prueba)). Un dry run no retira nada, así que no deja nada que restaurar. Un archivo retirado no se puede abrir en su ruta original; recuperarlo requiere una solicitud de restauración y una espera. La espera va de minutos a 48 horas, según la clase de almacenamiento y el `tier`.
1. Elija el archivo. `runId` es el de la ejecución de archivado que lo retiró (`trial-002` en el ejemplo). `keys` contiene la clave que tenía el archivo cuando la entrada del archivado lo seleccionó. Sirven los archivos que están `DELETED` en el ledger.
2. Inicie la máquina de estados `restore` (salida de la pila `RestoreStateMachineArn`). Usted elige `restoreRunId`; pasa a formar parte del nombre del archivo de resultado. `tier` es `Expedited`, `Standard` o `Bulk`; si lo omite, se aplica `Bulk`.
   ```bash
   aws stepfunctions start-execution --state-machine-arn <RestoreStateMachineArn> \
     --input '{"runId": "trial-002", "keys": ["<key>"], "tier": "Standard", "restoreRunId": "restore-001"}'
   ```
3. Espere. La ejecución comprueba cada `RestorePollMinutes` (30 minutos por defecto) si la recuperación terminó. Con S3 Glacier Flexible Retrieval y `Standard`, el primer archivo de 256 KiB volvió 3 horas y 10 minutos después de la solicitud (una observación; [Restauración](#restauración)). Si restaura varios archivos y `MapConcurrency` es 1, las esperas se suman según el número de archivos.
4. Compruebe el resultado. Si la ejecución es `SUCCEEDED` y `reapply.outcome` en la salida es `COMPLETED`, el archivo está de vuelta en el Access Point y coincide con el SHA-256, el CRC64NVME y el tamaño del ledger (el elemento del ledger es `RESTORE_VERIFIED`). Con `COMPLETED_WITH_ERRORS`, lea las cuatro condiciones en [Restauración](#restauración). Puede leer el archivo de resultado con los comandos siguientes. En las dos restauraciones reales del 2026-12-08, el archivo de resultado no se escribió y el resultado solo apareció en la salida de la ejecución; si falta, lea la salida. Estos dos comandos no se ejecutaron para este README.
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/trial-002-restore-restore-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix <key>
   ```
5. El propietario, el modo y la hora de modificación del archivo restaurado difieren del original. Los pasos para volver a aplicarlos están en [Volver a fijar los atributos](#volver-a-fijar-los-atributos).

Todos los campos de entrada están en [Restauración (máquina de estados `restore`)](#restauración-máquina-de-estados-restore).

A continuación, recorra las filas de [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción) cuyo destino sea « archivado » o « común » y después haga [Ejecución en producción](#ejecución-en-producción).

### Ejecución en producción

Haga primero [Primera retirada de prueba](#primera-retirada-de-prueba) y [Primera restauración](#primera-restauración). Antes de permitir el borrado en el volumen de producción, recorra las filas de [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción) cuyo destino sea « archivado » o « común ». Una ejecución que también borra se inicia pasando `"dryRun": false` como booleano JSON y poniendo en `requestedBy` el ARN de la identidad que inicia. La cadena `"false"` es un error de entrada y no se borra nada.

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input "{\"runId\": \"prod-001\", \"olderThanDays\": 365, \"prefix\": \"projects/\", \"maxFiles\": 20, \"storageClass\": \"GLACIER\", \"dryRun\": false, \"requestedBy\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
```

Aprueba un principal distinto del que inició la ejecución ([Operaciones de aprobación](#operaciones-de-aprobación)). Si la ejecución está en `SUCCEEDED` y el `outcome` del archivo de resultado es `COMPLETED`, el elemento del ledger está en `DELETED` y el archivo original ya no está en el Access Point. Los comandos de comprobación son los mismos que en el paso 4 de [Primera retirada de prueba](#primera-retirada-de-prueba) (cambie el `runId`). Con `COMPLETED_WITH_ERRORS`, vaya a [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo).

## Primera ejecución de la ingesta

La ingesta copia objetos de un bucket de S3 a un volumen de FSx for ONTAP como archivos, a través del Access Point. No retira nada. A diferencia del archivado, la entrada de la ingesta no tiene `dryRun`. En su lugar, el valor predeterminado `requireApproval=true` es la protección de la primera ejecución. La ejecución escribe la lista de objetos que se van a ingerir en `manifests/<runId>.json`, espera la aprobación y no copia nada antes de ella. Si rechaza la aprobación, la ejecución termina sin copiar nada. El proceso completo se describe en [Ingesta](#ingesta), dentro de [Flujo de procesamiento](#flujo-de-procesamiento).

### Requisitos previos de la ingesta

- Las herramientas, los permisos de despliegue y las condiciones del Access Point son los mismos que para el archivado ([Qué necesita](#qué-necesita)).
- Un bucket de origen. Es un bucket de uso general de la misma región que el Access Point y no es el bucket de archivado. La pila no lo crea. Si el bucket está cifrado con SSE-KMS, añada tras el despliegue `kms:Decrypt` sobre esa clave tanto a `IngestFunctionRole` como a `IngestStateMachineRole`. Sin ello, todos los archivos fallan.
- El destino. El usuario del sistema de archivos del Access Point puede escribir en el directorio de destino. En un volumen de estilo NTFS, añada primero este usuario (o su grupo) a la ACL del directorio padre del destino ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)).
- Los objetos de prueba. Elija unos pocos objetos de una clase que no necesite recuperación, como S3 Standard. Solo se hace una solicitud de recuperación para objetos de S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive, y añade una espera y un cargo de recuperación ([Ingesta](#ingesta)).
- Quién inicia y quién aprueba. `RequireSeparateApprover` es `true` por defecto, y una aprobación del mismo principal que inició la ejecución pasa a `APPROVAL_REFUSED`. Si una sola persona prueba, ponga `RequireSeparateApprover=false` solo en la pila de prueba (es para pruebas; en producción déjelo en `true`).

### Pasos de la primera ejecución de la ingesta

1. Indique el nombre del bucket de origen y despliegue. Los valores que hay que decidir son los mismos 4 que en el archivado (`AccessPointAlias`, `AccessPointArn`, `ArchiveBucketName`, `NotificationEmail`) más `IngestSourceBucketName` para la ingesta. La ingesta también usa el bucket `ArchiveBucketName` y escribe en `manifests/` la lista de lo que se va a ingerir y el archivo de resultado. En `samconfig.toml`, cambie la línea `"IngestSourceBucketName=\"\""` por `"IngestSourceBucketName=<nombre del bucket de origen>"`.
   - Si todavía no ha creado la pila: siga los pasos 1 a 4 de [Primer dry run](#primer-dry-run).
   - Si ya desplegó para el archivado: compruebe que no hay ninguna ingesta en ejecución y ejecute `sam build && sam deploy`. En el conjunto de cambios, compruebe que no se sustituye ningún bucket, tabla del ledger ni clave de KMS ([Parámetros que no se cambian tras el despliegue](#parámetros-que-no-se-cambian-tras-el-despliegue)).
   Tras el despliegue, anote `IngestStateMachineArn` de las salidas de la pila.
   ```bash
   aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
   ```

2. Si asoció una política al Access Point, vuelva a generarla y asóciela para que incluya los roles de la ingesta ([Política del Access Point tras el despliegue](#política-del-access-point-tras-el-despliegue)). Los registros de este README no permiten saber si la ingesta funciona sin política.
3. Inicie la ingesta. Usted elige `runId`; un valor ya usado es un error de entrada. Ponga `maxFiles` en 5 (100 por defecto). `prefix` es el prefijo de clave en el bucket de origen y `targetPrefix` el destino en el Access Point. La clave de destino es `<targetPrefix><clave original>`. `requestedBy` es obligatorio cuando `RequireSeparateApprover=true` (opcional con `false`).
   ```bash
   aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
     --input '{"runId": "ingest-trial-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "<folder with the objects to try>/", "targetPrefix": "ingest-trial/", "maxFiles": 5, "requestedBy": "<ARN of the principal that starts the run>"}'
   ```

4. Apruebe. El asunto del correo de solicitud de aprobación es `Approval needed: ingest run ingest-trial-001`. Antes de aprobar, puede leer la lista que se va a ingerir (`manifests/ingest-trial-001.json`) en el bucket de archivado. Las operaciones de aprobar y rechazar son las mismas que en el archivado ([Comandos de aprobación](#comandos-de-aprobación); el token está en `/<stack>/approvals/ingest-trial-001`). Si solo quiere ver la lista sin copiar nada, rechace.
5. Compruebe el resultado. Si la ejecución es `SUCCEEDED` y `outcome` del archivo de resultado es `COMPLETED`, todos los elementos son `INGEST_VERIFIED` (se releyó el destino y la comprobación de integridad pasó) o `EXISTS` (la misma clave ya estaba en el Access Point y no se sobrescribió).
   ```bash
   aws s3 cp s3://<ArchiveBucketName>/manifests/ingest-trial-001-result.json -
   aws s3api list-objects-v2 --bucket <AccessPointAlias> --prefix ingest-trial/
   ```
   | `outcome` | Significado |
   |---|---|
   | `COMPLETED` | Todos los elementos son `INGEST_VERIFIED` o `EXISTS` |
   | `COMPLETED_WITH_ERRORS` | Quedaron elementos sin copiar o que no coinciden (`INGEST_MISMATCH`, `FAILED`, aprobación caducada, etc.). Los archivos `INGEST_MISMATCH` permanecen en el Access Point. Lea el estado y el motivo en el ledger |
   | `REJECTED_OR_TIMED_OUT` | La aprobación se rechazó o caducó. No se copió nada |
   No ejecuté el segundo comando (`list-objects-v2`) para este README.

### Limpieza tras la primera ejecución de la ingesta

Los archivos ingeridos permanecen en el volumen. Este código no retira nada en la ingesta. Si no los necesita, retírelos con sus operaciones de archivos habituales. La lista, el resultado y los elementos del ledger (`direction: INGEST`) permanecen en el bucket de archivado y en el ledger. Decida cuánto tiempo conservarlos en la fila « decisión de retención » de [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción).

### Ingesta en producción

Cuando la primera ejecución haya funcionado, repase las filas de [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción) cuyo destino sea « ingesta » o « común » antes de ingerir en un volumen de producción. La entrada tiene la misma forma que en la primera ejecución (paso 3), con un `runId` nuevo. Esto cambia respecto a la primera ejecución:

- Separe a quien inicia de quien aprueba. Deje `RequireSeparateApprover` en `true` (valor predeterminado).
- Configure primero los permisos (la ACL en un volumen de estilo NTFS, el propietario en uno de estilo UNIX) y la auditoría del directorio padre del destino ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)). Si la ACL del directorio padre no incluye al usuario del Access Point, la ingesta termina con `AccessDenied` y no crea nada.
- Al ingerir objetos de S3 Glacier Flexible Retrieval o S3 Glacier Deep Archive, ponga `ApprovalValidityHours` (24 por defecto) por encima de la espera de la recuperación. Si la espera es larga, la aprobación caduca y este código no copia el archivo (`NOT_APPROVED`, motivo `APPROVAL_EXPIRED`). Cómo elegir el valor está en [Fundamentos y advertencias de las opciones](#fundamentos-y-advertencias-de-las-opciones).
- Cambie `maxFiles` de 5 en la primera ejecución al número de archivos que quiera ingerir (100 por defecto).

## Problemas en la primera ejecución

Son los problemas que surgieron en el primer dry run y en la primera ejecución de la ingesta. Unos dependen del entorno (los 5 primeros apartados), otros son propios de la ingesta (2 apartados) y uno vale tanto para la retirada del archivado como para la ingesta (el último). Los fallos que no están aquí se encuentran en [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo).

### Instalar Python y `boto3`

`tools/verify_approval_chain.py` importa `boto3`; instálelo con `python3 -m pip install boto3` en el Python que ejecuta la herramienta. En macOS con el Python de Homebrew, `pip install` se rechaza por PEP 668 (la regla que marca el Python del sistema como gestionado externamente). Cree un entorno virtual (`python3 -m venv .venv && .venv/bin/python -m pip install boto3`) y ejecute `.venv/bin/python tools/verify_approval_chain.py ...` (2026-12-08: con el Python 3.15 de Homebrew, sin `boto3` aparece `ModuleNotFoundError: No module named 'boto3'`). `tools/render_access_point_policy.py` solo importa `argparse`, `json` y `sys` de la biblioteca estándar.

### Versión de Python y `sam build`

El runtime de Lambda es `python3.13` (`Globals` en `template.yaml`). No comprobé qué versiones locales de Python sirven para `sam build`. Si no tiene Python 3.13, ejecute `sam build --use-container` para compilar en un contenedor (requiere Docker; [Building applications with sam build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/using-sam-cli-build.html), comprobado el 2026-12-08).

### Una pila que terminó en `ROLLBACK_COMPLETE`

Lea el motivo del fallo con `aws cloudformation describe-stack-events --stack-name <stack>`, elimine la pila, corrija la causa y repita los pasos.

### Token de SSO caducado durante `sam deploy`

Con un perfil de IAM Identity Center (SSO), `sam deploy` puede terminar con `Error when retrieving token from sso: Token has expired and refresh failed` (SAM CLI 1.169.0, una vez; `aws sts get-caller-identity` funcionaba a la misma hora). Funcionó después de exportar credenciales de corta duración a variables de entorno.

```bash
eval "$(aws configure export-credentials --format env)"
sam deploy
```

### Ejecutar de nuevo sin reutilizar la configuración de una prueba anterior

El `cp` del paso 1 sobrescribe un `samconfig.toml` existente. Si el directorio del código ya tiene un `samconfig.toml` y un `.aws-sam/` de una prueba anterior y no quiere reutilizarlos, indique otras ubicaciones con `sam build --build-dir <directorio> --cache-dir <directorio>` y `sam deploy --config-file <archivo>` (2026-12-09, funcionó sin editar los archivos del repositorio, una vez; no comprobé cómo indicar la plantilla a `sam deploy` cuando cambia la salida de `sam build`).

### La ingesta termina con `AccessDenied` y no crea nada

En un volumen de estilo NTFS, si la ACL del directorio padre del destino no incluye al usuario del Access Point (ni a su grupo), `CopyObject` se rechaza con `AccessDenied` y no crea archivos ni directorios (rechazado 6/6 en una SVM de grupo de trabajo y 7/7 en una SVM unida a AD). Lea la ACL del padre con `icacls` o la API REST de ONTAP, añada un ACE con el permiso de modificación e ingiera de nuevo ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos), [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo)).

### La ingesta desde un bucket SSE-KMS falla para todos los archivos

Añada `kms:Decrypt` sobre esa clave tanto a `IngestFunctionRole` como a `IngestStateMachineRole` ([Requisitos previos de la ingesta](#requisitos-previos-de-la-ingesta)).

### Su propia aprobación termina en `APPROVAL_REFUSED`

`RequireSeparateApprover` es `true` por defecto, y se rechaza una aprobación del mismo principal que inició la ejecución. Esto también vale para una ejecución de archivado que retira originales (`dryRun=false`); un dry run no hace esta comprobación. Si una sola persona prueba, ponga `RequireSeparateApprover=false` solo en la pila de prueba (es para pruebas; en producción déjelo en `true`).
## Seleccionar los parámetros

`template.yaml` tiene 37 parámetros. Decídalos en este orden.

1. Los 4 obligatorios (categoría «Obligatorio», grupo 1). La plantilla no les da valor predeterminado
2. Elija las funcionalidades que va a usar (véase «Parámetros según la funcionalidad» más abajo). Los parámetros de las funcionalidades que no use quedan en el valor predeterminado (vacío)
3. Compruebe si basta con el valor predeterminado (los 17 parámetros de la categoría «Predeterminado válido»; «Cuándo no dejar el valor predeterminado»)

| Categoría | Cantidad | Significado |
|---|---|---|
| Obligatorio | 4 | Sin valor predeterminado. Debe poner siempre valores de su entorno |
| Predeterminado válido | 17 | Se puede desplegar con el valor predeterminado y funciona. Las condiciones para revisarlo están en la columna «Cómo elegir» |
| Condicional | 16 | Solo se deciden si usa esa funcionalidad. Si no la usa, déjelos vacíos (o con el valor predeterminado) |

Los valores se escriben en `parameter_overrides` de `samconfig.toml` ([Cómo escribir `samconfig.toml`](#cómo-escribir-samconfigtoml)). La referencia definitiva del tipo, el valor predeterminado y las restricciones de cada parámetro es `Parameters` en `template.yaml`. Las tablas de esta README ordenan ese contenido según el orden en que se decide.

Cómo consultar y elegir cada parámetro está en las tablas de los grupos 1 a 10 de «Tablas por grupo». Si despliega desde la consola de CloudFormation, se muestran los mismos grupos con los mismos números y en el mismo orden (los nombres de los grupos están en inglés). La AWS CLI y `sam deploy` no muestran los grupos; en su lugar sirven las tablas por grupo de esta README (`AWS::CloudFormation::Interface` es una clave que solo usa la consola; [documentación de AWS](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html), comprobado el 2026-12-08).

### Parámetros según la funcionalidad

| Lo que quiere usar | Parámetros que hay que decidir | Si no lo usa |
|---|---|---|
| Seleccionar por hora del último acceso (`selection=ATIME`). Registrar en el ledger el propietario, el grupo, el modo y la hora de modificación | `VpcId` y `SubnetIds` del grupo 8, y `OntapSecretArn`, `OntapManagementIp` y `VolumeUuid` del grupo 9 (estos 3 juntos). Si hace falta, `OntapVerifySsl` y `OntapPathPrefix` | Déjelos todos vacíos. La selección se hace por hora de modificación (`MTIME`) y no se registran atributos |
| Procesar archivos que superan `LargeFileThresholdBytes` (5 GiB por defecto) | `FargateImageUri` del grupo 10, y `VpcId` y `SubnetIds` del grupo 8. Si hace falta, `FargateAssignPublicIp`, `FargateCpu`, `FargateMemory` y `FargateTimeoutSeconds` | Deje `FargateImageUri` vacío. Los archivos que superan el umbral quedan fuera y se cuentan en `skipped` del resultado |
| Ingerir desde un bucket de S3 al volumen | `IngestSourceBucketName` del grupo 7 | Déjelo vacío. No se crea la máquina de estados de ingesta |
| Hacer dos copias | `SecondCopyBucketName` del grupo 2 | Déjelo vacío. Tras el borrado, el objeto del bucket de archivado es la única copia |
| Cifrar el bucket de archivado con KMS | `ArchiveBucketKmsKeyArn` del grupo 2 | Déjelo vacío. Se usa SSE-S3 |
| Que una identidad distinta de la función `delete` verifique los registros de aprobación firmados | `AuditPrincipalArn` del grupo 4 (con `ApprovalSigning=true`) | Déjelo vacío |

### Tablas por grupo

La columna «Cómo consultarlo» indica la ruta de la consola o los comandos de `aws` y de ONTAP. «Quién decide» son roles; según la organización, una misma persona puede reunir varios.

#### Grupo 1: 4 valores obligatorios (Access Point y destino de las notificaciones)

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `AccessPointAlias` | Obligatorio | String, ninguno | AllowedPattern: `^[a-z0-9-]+-ext-s3alias$` | Consola: en la pantalla de FSx for ONTAP, abra el volumen de ONTAP en «Volúmenes», elija «S3» y abra el Access Point ([Viewing access point details](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-details.html), consultado el 2026-12-08). CLI: `aws fsx describe-s3-access-point-attachments --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId}"` | No es un valor que se elija. Pegue completo el alias (`<nombre>-<aleatorio>-ext-s3alias`) del Access Point asociado al volumen de origen del archivado. Hay 3 condiciones. `State` es `AVAILABLE`. El origen de red es `Internet`. El usuario del sistema de archivos puede leer y borrar los archivos de destino (no se puede cambiar tras la creación). Al ingerir en un Access Point con usuario WINDOWS, ponga a ese usuario (o a su grupo) en la ACL del directorio padre de destino ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)). El comando de comprobación y los fundamentos están en `AccessPointAlias` de «Fundamentos y advertencias de las opciones» | Administración de almacenamiento. `AccessPointArn` (otra forma de escribir el mismo Access Point), `ArchiveBucketName` (misma región) |
| `AccessPointArn` | Obligatorio | String, ninguno | AllowedPattern: `^arn:aws[a-z-]*:s3:[a-z0-9-]+:[0-9]{12}:accesspoint/[a-z0-9-]+$` | El `Arn` (`S3AccessPoint.ResourceARN`) del comando de la fila `AccessPointAlias` | El ARN del mismo Access Point (`arn:aws:s3:<región>:<12 dígitos>:accesspoint/<nombre>`). IAM necesita ambas formas; si solo pasa el alias, el despliegue se completa pero la ejecución es rechazada | Administración de almacenamiento. `AccessPointAlias` |
| `ArchiveBucketName` | Obligatorio | String, ninguno | AllowedPattern: `^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | No es un valor que se consulte, sino un nombre nuevo. Compruebe que está libre con `aws s3api head-bucket --bucket <nombre>` (si devuelve 404, el nombre no se usa; 403 significa que existe un bucket con ese nombre y usted no tiene permiso). Reglas de nombres: [General purpose bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html) (consultado el 2026-12-08) | El nombre del bucket nuevo que crea la pila (con un nombre existente, el despliegue falla). El nombre es único en todas las cuentas y regiones de la misma partición. Admite de 3 a 63 caracteres entre minúsculas, dígitos, puntos y guiones; los nombres que terminan en `-s3alias` están reservados para alias de Access Point y no se pueden usar. Se crea en la misma región que el Access Point. El bucket permanece aunque elimine la pila (`DeletionPolicy: Retain`), así que decida antes la regla de nombres de su organización y cuánto tiempo se conserva | Administración de infraestructura. `AccessPointArn`, `ArchivePrefix`, `SecondCopyBucketName`, `IngestSourceBucketName` |
| `NotificationEmail` | Obligatorio | String, ninguno | AllowedPattern: `^[^@\s]+@[^@\s]+\.[^@\s]+$`; MaxLength 254 | No es un valor que se consulte. Use un destino que puedan recibir todas las personas que aprueban (una lista de distribución) | El destino de las solicitudes de aprobación y de los resultados de las ejecuciones. Una suscripción de correo de SNS no se activa hasta que el destinatario pulsa el enlace de confirmación, y las suscripciones sin confirmar se eliminan a las 48 horas ([Amazon SNS email subscription setup](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html), consultado el 2026-12-08). La pila crea una suscripción. Para enviar a varias personas, añada suscripciones después del despliegue. Con una dirección personal, nadie se entera de la solicitud de aprobación cuando esa persona está ausente | Organización de quienes aprueban. `ApprovalTimeoutHours`, `ApprovalAlarmHours` |

#### Grupo 2: Bucket de archivado y segunda copia

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `ArchivePrefix` | Predeterminado válido | String, `data/` | AllowedPattern: `^([A-Za-z0-9_-][A-Za-z0-9._-]*/)+$` | No es un valor que se consulte | La ubicación dentro del bucket. Use una o más rutas que terminen en `/` (por ejemplo `data/`, `archive/2026/`). No lo deje vacío. IAM permite leer `<ArchivePrefix>*`; vacío se extiende a todo el bucket, incluidos los manifiestos, y sin `/`, `data` también coincide con `database/`. La clave guardada es `<ArchivePrefix><runId>/<clave original>` | Administración de infraestructura. `ArchiveBucketName` |
| `EnableArchiveVersioning` | Predeterminado válido | String, `false` | AllowedValues: true, false | No es un valor que se consulte | Con `false`, sobrescribir la misma clave equivale a borrar el objeto anterior, y en clases con período mínimo de almacenamiento puede generar el cargo por borrado anticipado. Como la clave incluye `runId`, las ejecuciones normales no sobrescriben ninguna clave. Ponga `true` si quiere conservar versiones para deshacer una sobrescritura accidental. Aumenta el volumen almacenado y las versiones también se pueden borrar con permiso, así que no sustituye a Object Lock. Con `false`, la plantilla deja el versionado en `Suspended` (suspendido) en lugar de «nunca habilitado» (`aws s3api get-bucket-versioning` devuelve `Suspended`). Si en ese estado se llama a `DeleteObject`, se añade un marcador de borrado con ID de versión `null` y la clave deja de poder leerse. A diferencia del marcador de borrado con `true`, la versión anterior no se conserva (2026-12-08, 1 vez. Se comprobó la respuesta `Suspended` y que el listado posterior al borrado solo mostraba el marcador de borrado `null`. No se probó con una sobrescritura). Para conservar versiones, use `true` | Responsables de seguridad y administración de infraestructura. `ArchiveBucketKmsKeyArn` |
| `ArchiveBucketKmsKeyArn` | Condicional | String, vacío (SSE-S3) | AllowedPattern: `^$\|^arn:aws[a-z-]*:kms:[a-z0-9-]+:[0-9]{12}:key/(mrk-[0-9a-f]{32}\|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$` | `aws kms describe-key --key-id alias/<alias> --query KeyMetadata.Arn --output text` ([KeyMetadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html), consultado el 2026-12-08). Una clave de la misma región que el bucket | Vacío es SSE-S3 y con valor es SSE-KMS. Indíquelo si quiere auditar el uso de la clave, impedir la lectura desactivando la clave, o si una norma de su organización exige KMS. Pase el ARN de la clave (`key/<ID>`) y no un alias (la instrucción de IAM señala la clave por ARN). Se cobran la cuota mensual de la clave y las solicitudes a KMS. El precio por región y fecha se consulta en [Precios de AWS KMS](https://aws.amazon.com/kms/pricing/) | Responsables de seguridad. `EnableArchiveVersioning`, `IngestSourceBucketName` (distinto del KMS del bucket de origen de la ingesta) |
| `SecondCopyBucketName` | Condicional | String, vacío (no se crea) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`; la región con `aws s3api get-bucket-location --bucket <nombre>` | Vacío, tras el borrado queda una sola copia en el bucket de archivado (así se indica en la notificación de aprobación). Con un valor, también se copia a otro bucket existente de la misma región y se hace el mismo cotejo. No se puede usar otra región (la copia directa del Access Point a un bucket de otra región dio `AccessDenied`; «Restricciones y puntos sin comprobar»). Indíquelo solo si necesita dos copias ante fallos o borrados accidentales. Cree el bucket antes (la pila no lo crea) | Propietarios de los datos y responsables de seguridad. `ArchiveBucketName` (use un bucket distinto) |

#### Grupo 3: Condiciones para seleccionar archivos

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `MinFileSizeBytes` | Predeterminado válido | Number, `131072` (128 KiB) | 0 o más | No es un valor que se consulte. Si el volumen tiene archivos pequeños se ve, en un host con el volumen montado, por ejemplo con `find <punto de montaje> -type f -size -128k -print -quit` | No se seleccionan archivos menores que este tamaño. S3 Standard-IA, S3 One Zone-IA y S3 Glacier Instant Retrieval facturan cada objeto como mínimo como 128 KB, y S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive añaden 40 KB de metadatos por objeto ([Comparación de clases de almacenamiento de S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare)). En volúmenes con muchos archivos pequeños, número de archivos × 40 KB puede superar los datos. En cada ejecución se puede bajar con el parámetro de inicio `minSizeBytes` | Propietario de los datos. `storageClass` (parámetro de inicio) |
| `ExcludePatterns` | Predeterminado válido | CommaDelimitedList, 16 patrones para imágenes de disco de VM, datos y registros de bases de datos y metadatos de formatos tabulares (el texto completo está en `template.yaml`) | Ninguna | En un host con el volumen montado, compruebe por extensión qué tipos de archivo hay (por ejemplo `find <punto de montaje> -type f -name '*.parquet' -print -quit`). Qué aplicación mantiene abierto qué directorio, pregúntelo a los responsables de la aplicación | El valor predeterminado es un punto de partida, no una lista completa. Añada, según su entorno, los tipos de archivos que permanecen abiertos y se siguen escribiendo, y los que solo tienen sentido junto con otros archivos (por ejemplo `*.parquet`). **Si escribe un valor en el parámetro de la pila, sustituye a la lista predeterminada** (no la amplía). Solo puede dejarlo vacío si el volumen no tiene ningún archivo de este tipo. Cómo añadir está en `ExcludePatterns` de «Fundamentos y advertencias de las opciones» | Propietarios de los datos y responsables de las aplicaciones. `ExcludePrefixes` |
| `ExcludePrefixes` | Predeterminado válido | CommaDelimitedList, vacío | Ninguna | Los directorios que no se deben tocar por conservación (retención legal), auditoría o litigios en curso, haga una lista tras consultar a los propietarios de los datos y a asuntos jurídicos | Los prefijos de los directorios que no se deben tocar (por ejemplo `legal-hold/`), separados por comas. El valor de la pila se aplica siempre, y el parámetro de inicio solo puede añadir, no quitar. Si algo está sujeto a conservación lo juzga el área jurídica del usuario; este patrón no la sustituye. Si hay algo afectado, no lo deje vacío | Propietarios de los datos. `ExcludePatterns` |
| `LargeFileThresholdBytes` | Predeterminado válido | Number, `5368709120` (5 GiB) | 1048576 a 5368709120 | No es un valor que se consulte. La velocidad de lectura de Lambda se estima ejecutando una vez un `dryRun=true` con un `maxFiles` pequeño y viendo la duración de la función `record` | Los archivos que superan este valor los procesa Fargate. Si `FargateImageUri` está vacío, quedan fuera y se cuentan en `skipped`. El valor predeterminado es el límite de un solo `CopyObject`. Lambda se corta a los 15 minutos; baje el valor si la velocidad de lectura de un flujo × 900 segundos es menor (una medición: 5,3 GB en 69,8 segundos, unos 76 MB/s). El intervalo va de 1 MiB a 5 GiB | Administración de infraestructura. `FargateImageUri`, `FargateCpu`, `FargateMemory` |

#### Grupo 4: Aprobación y separación de funciones

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `RequireSeparateApprover` | Predeterminado válido | String, `true` | AllowedValues: true, false | No es un valor que se consulte | Con `true`, una ejecución que borra necesita el ARN de quien la inicia (`requestedBy`) y rechaza la aprobación si es la misma identidad. En producción déjelo en `true`. `false` es para pruebas y permite la autoaprobación de quien inicia. El valor es una declaración de quien llama; la identidad real se comprueba en CloudTrail. La separación de funciones solo existe si los roles de IAM de inicio y de aprobación son distintos | Responsables de seguridad. `ApprovalSigning`, `requestedBy` (parámetro de inicio) |
| `ApprovalSigning` | Predeterminado válido | String, `true` | AllowedValues: true, false | No es un valor que se consulte | Con `true`, cada aprobación se firma con una clave asimétrica de KMS y se verifica antes de borrar. La reescritura del ledger o del manifiesto se detecta antes del borrado. El coste es una clave y las solicitudes `Sign` y `Verify` (compruebe los precios en [Precios de AWS KMS](https://aws.amazon.com/kms/pricing/)). `false` no crea la clave y no detecta la manipulación de los registros de aprobación. Si usar `false` en producción lo decide su organización. La clave de firma permanece aunque elimine la pila, y la cuota mensual continúa ([Guardar la clave de firma](#guardar-la-clave-de-firma)). Si cambia `true` → `false` → `true`, se crea una clave de firma nueva y todas las ingestas aprobadas antes del cambio se rechazaron con `APPROVAL_SIGNATURE_INVALID` (2026-12-08, los 10 archivos de 2 ejecuciones). Haga el cambio cuando no haya ejecuciones esperando aprobación, y para las ingestas y los borrados aprobados pero aún no ejecutados, vuelva a empezar desde la aprobación ([Guardar la clave de firma](#guardar-la-clave-de-firma)) | Responsables de seguridad. `AuditPrincipalArn`, `RequireSeparateApprover` |
| `AuditPrincipalArn` | Condicional | String, vacío (solo puede verificar el rol de la función delete) | AllowedPattern: `^$\|^arn:aws[a-z-]*:iam::[0-9]{12}:(role\|user)/[A-Za-z0-9+=,.@_/-]+$` | `aws iam get-role --role-name <nombre> --query Role.Arn --output text` | El ARN del rol de IAM (o usuario) de auditoría que ejecuta `tools/verify_approval_chain.py`. Solo se permiten `kms:Verify` y `kms:GetPublicKey`; no se concede `kms:Sign`. No pase el ARN de sesión de un rol asumido (assumed-role). La política de la clave nombra este ARN, así que cree el rol antes del despliegue ([Ejemplo de roles de quien aprueba y de quien inicia](#ejemplo-de-roles-de-quien-aprueba-y-de-quien-inicia)). Con `ApprovalSigning=false` se ignora | Responsables de auditoría. `ApprovalSigning` |
| `ApprovalTimeoutHours` | Predeterminado válido | Number, `72` | 1 a 720 | Pregunte a quienes aprueban hasta cuándo pueden responder | El intervalo es de 1 a 720. Si la espera de la aprobación supera este tiempo, la ejecución termina con `States.Timeout` y no se borra nada (confirmado con 1 hora). Para operaciones con varios días festivos, elija un valor largo; para decisiones el mismo día, uno corto | Organización de quienes aprueban. `ApprovalAlarmHours` (elija un valor menor), `NotificationEmail` |
| `ApprovalValidityHours` | Predeterminado válido | Number, `24` | 1 a 720 | Estime la duración del borrado tras la aprobación a partir del número de archivos y de `MapConcurrency` (una ejecución de 1.000 archivos de 256 KiB tardó 69 minutos 10 segundos en total con `MapConcurrency=1` y 7 minutos 7 segundos con 10, incluida la espera de la aprobación, 1 medición de cada una) | El intervalo es de 1 a 720. El tiempo permitido desde la aprobación hasta que termina el borrado. Si es corto, la aprobación caduca antes de que acabe el borrado, el resto vuelve a `VERIFIED` y requiere nueva aprobación. Si es largo, los elementos aprobados siguen siendo válidos más tiempo si detiene la ejecución tras la aprobación. En la ingesta, la espera de la restauración de S3 Glacier también cuenta en este tiempo. El valor predeterminado 24 no basta para `Bulk` en S3 Glacier Deep Archive. Con `Standard` de S3 Glacier Flexible Retrieval, 5 archivos ingeridos con `MapConcurrency=5` terminaron la restauración en 3 horas 1 minuto a 3 horas 11 minutos, y la ejecución completa tardó 3 horas 30 minutos 26 segundos. Con `ApprovalValidityHours=1`, 5/5 quedaron en `APPROVAL_EXPIRED`, y con 24, 5/5 quedaron en `INGEST_VERIFIED` (2026-12-09, 1 vez cada uno). Con `Bulk` de S3 Glacier Deep Archive, `ApprovalValidityHours=72` y `MapConcurrency=5`, la ejecución tardó 36 horas 31 minutos 36 segundos y terminó con 5/5 `INGEST_VERIFIED`. Una secuencia de 5 archivos con `Standard` de S3 Glacier Flexible Retrieval tardó 17 horas 31 minutos 14 segundos con `MapConcurrency=1` y 24 (2026-12-10, 1 ejecución cada una; [Resultados de las comprobaciones adicionales](#resultados-de-las-comprobaciones-adicionales)). Si ingiere con una recuperación `Standard` o más lenta, ponga un valor mayor que la duración de la restauración más el retraso de `RestorePollMinutes`. La base son observaciones de 1 vez cada una en un único entorno, y no una regla general ([Ingesta](#ingesta)). El fundamento está en `ApprovalValidityHours` de «Fundamentos y advertencias de las opciones» | Responsables de seguridad y de operación. `MapConcurrency`, `ApprovalTimeoutHours` |
| `ApprovalAlarmHours` | Predeterminado válido | Number, `24` | 1 a 720 | No es un valor que se consulte | El intervalo es de 1 a 720. Si una solicitud de aprobación espera respuesta más de este tiempo, suena `ApprovalPendingAlarm`. Elija un valor menor que `ApprovalTimeoutHours` (con uno mayor, la ejecución termina por tiempo antes de la alarma). Se mide cada 15 minutos, así que aun con menos de 1 hora solo reacciona en pasos de 15 minutos | Responsables de operación. `ApprovalTimeoutHours`, `NotificationEmail` |

#### Grupo 5: Concurrencia y espera de la restauración

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `MapConcurrency` | Predeterminado válido | Number, `1` | 1 a 1000 | Durante una ejecución, observe las métricas de sistema de archivos de CloudWatch `DataReadBytes` y `NetworkThroughputUtilization` y la latencia de los clientes de las cargas de negocio | El número de archivos que se procesan a la vez, y se aplica tanto al archivado como a la restauración. Cada archivo se lee 2 veces y el mismo volumen atiende también las lecturas y escrituras del negocio, por eso el valor predeterminado es 1. Mida el efecto sobre el negocio antes de subirlo. Los valores medidos y el comportamiento al alcanzar el límite de ejecuciones simultáneas de Lambda están en `MapConcurrency` de «Fundamentos y advertencias de las opciones» y en [Cómo decidir la concurrencia](#cómo-decidir-la-concurrencia). Cuando la ingesta usa una restauración de S3 Glacier `Standard` o más lenta, con 1 se espera cada restauración archivo por archivo (una secuencia de 5 archivos tardó 17 horas 31 minutos 14 segundos; véase [Ingesta](#ingesta)). Al subirlo, las solicitudes de restauración se envían a la vez (con `MapConcurrency=5`, 5 solicitudes salieron en 2 segundos y terminaron entre 3 horas 1 minuto y 3 horas 11 minutos. 2026-12-09, 1 vez en cada una de 2 pilas). La relación con la validez de la aprobación está en la fila de `ApprovalValidityHours` | Responsables de operación y administración de almacenamiento. `ApprovalValidityHours`, `RestorePollMinutes` |
| `RestorePollMinutes` | Predeterminado válido | Number, `30` | 1 a 720 | Datos de AWS: S3 Glacier Flexible Retrieval tarda de 1 a 5 minutos con `Expedited`, de 3 a 5 horas con `Standard` y de 5 a 12 horas con `Bulk`. S3 Glacier Deep Archive tarda hasta 12 horas con `Standard` y hasta 48 horas con `Bulk` ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consultado el 2026-12-08) | El intervalo es de 1 a 720. El intervalo con el que se comprueba si terminó la recuperación. Si es corto, hay más transiciones de estado; si es largo, se tarda más en notar que terminó. Para `Expedited`, que termina en minutos, elija un valor corto; para `Standard`, `Bulk` y S3 Glacier Deep Archive, que tardan horas, el valor predeterminado o mayor. Un valor demasiado corto en relación con `RestoreMaxWaitHours` se rechaza al crear o actualizar la pila (de `RestorePollMinutes1FitsRestoreMaxWaitHours` a `RestorePollMinutes7FitsRestoreMaxWaitHours` en `Rules` de la plantilla. Todavía no se ha comprobado su evaluación en el propio CloudFormation). Las combinaciones rechazadas son: con `1` minuto, `RestoreMaxWaitHours` de 24 o más; con `2`, 48 o más; con `3`, 72 o más; con `4`, 96 o más; con `5`, 120 o más; con `6`, 143 o más; con `7`, 167 o más. Con `8` minutos o más se acepta hasta 168 horas. Si usa un intervalo corto con `Expedited`, baje también `RestoreMaxWaitHours` (ejemplo: `RestorePollMinutes=1` y `RestoreMaxWaitHours=6`). En una pila de una versión sin `Rules`, la actualización se acepta y la primera restauración (`select` de `restore`) falla con `InvalidConfiguration`. El 2026-12-08 se comprobó 1 vez con `RestorePollMinutes=1` y `RestoreMaxWaitHours=72`, y la ejecución falló 1 segundo después de empezar (`RestorePollMinutes=1 is too short for RestoreMaxWaitHours=72: the wait would add up to 60480 events`). El rechazo en tiempo de ejecución (`select` de `restore` y `ingest`) sigue existiendo aparte de `Rules` ([valor mínimo que cabe en el límite del historial](#intervalo-de-espera-de-la-restauración)). Las esperas medidas están en `RestorePollMinutes` de «Fundamentos y advertencias de las opciones» | Responsables de operación. `RestoreMaxWaitHours`, `tier` (entrada de la restauración) |
| `RestoreMaxWaitHours` | Predeterminado válido | Number, `72` | 1 a 168 | Compruebe el tiempo de recuperación de la clase de almacenamiento y del `tier` en [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html) (consultado el 2026-12-08) | El intervalo es de 1 a 168. El límite de la espera; los elementos que lo superan se notifican como `RESTORE_TIMEOUT`. Según AWS, `Standard` de S3 Glacier Deep Archive tarda hasta 12 horas y `Bulk` hasta 48 horas; 72 equivale a esas 48 horas más un margen. Si no usa `Bulk` en Deep Archive, puede bajarlo | Responsables de operación. `RestorePollMinutes`, `storageClass` (parámetro de inicio) |

#### Grupo 6: Registros y clasificación de los datos

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `DataClassification` | Predeterminado válido | String, `RESTRICTED` | AllowedValues: INTERNAL, RESTRICTED, HIGHLY_RESTRICTED, CUI, CONFIDENTIAL | La clasificación de los datos de origen se comprueba en la tabla de clasificación de datos de su organización | La etiqueta de clasificación que se escribe en los manifiestos, los resultados y los registros de aprobación. El ledger y los manifiestos contienen rutas de archivos, y las rutas pueden incluir nombres de personas o identificadores de proyectos, por eso el valor predeterminado es `RESTRICTED`. Si la clasificación de los datos de origen es distinta, siga esa. Se puede elegir `INTERNAL`, `RESTRICTED`, `HIGHLY_RESTRICTED` (empresas), `CUI` y `CONFIDENTIAL` (sector público) (la definición está en `shared/data_classification.py`). La clasificación la decide el usuario | Propietarios de los datos. `ArchiveBucketKmsKeyArn` |
| `LogRetentionInDays` | Predeterminado válido | Number, `90` | AllowedValues: 1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653 | Compruebe la norma de retención de registros de su organización | Los días de retención de todos los grupos de registros que crea la pila. Solo se pueden indicar los valores que acepta CloudWatch Logs (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653; [PutRetentionPolicy](https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_PutRetentionPolicy.html), consultado el 2026-12-08) | Responsables de operación. `StateMachineLogLevel` |
| `StateMachineLogLevel` | Predeterminado válido | String, `ERROR` | AllowedValues: ALL, ERROR, FATAL, OFF | No es un valor que se consulte | Elija entre `ERROR` (solo fallos), `ALL` (todo), `FATAL` y `OFF`. Los datos de la ejecución (las claves de los archivos) no entran en el registro con ningún nivel. Ponga `ALL` solo mientras investiga y sopese el volumen de registros con `LogRetentionInDays` | Responsables de operación. `LogRetentionInDays` |

#### Grupo 7: Proceso de ingesta (opcional)

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `IngestSourceBucketName` | Condicional | String, vacío (no se crea la ingesta) | AllowedPattern: `^$\|^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$` | `aws s3api list-buckets --query "Buckets[].Name"`; la región con `aws s3api get-bucket-location --bucket <nombre>`; el cifrado con `aws s3api get-bucket-encryption --bucket <nombre>` | Vacío, no se crea la máquina de estados de ingesta. Con un valor, solo se permiten la lectura y las solicitudes de restauración de ese bucket. `CopyObject` hacia un Access Point solo funciona dentro de la misma región, así que el bucket de origen también está en la misma región ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), consultado el 2026-12-08). No se puede indicar el bucket de archivado (la máquina de estados lo rechaza). Con un bucket SSE-KMS, después del despliegue añada `kms:Decrypt` sobre esa clave tanto a `IngestFunctionRole` como a `IngestStateMachineRole`. Corregir solo un rol traslada el fallo a la etapa siguiente (2026-12-10, [Resultados de las comprobaciones adicionales](#resultados-de-las-comprobaciones-adicionales)). Después del despliegue, regenere la política del Access Point para que incluya el rol de la ingesta. Al ingerir en un volumen de estilo NTFS, el propietario de cada archivo es el usuario WINDOWS del Access Point, y la ACL se hereda del directorio padre de destino. Los metadatos del objeto de origen, como `file-owner`, no cambian el propietario ni la ACL. `reapply.sh` es para NFS (no se midió qué ocurre al ejecutarlo en un volumen NTFS). El procedimiento y los resultados medidos están en [Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos) | Propietarios de los datos y administración de almacenamiento. `ArchiveBucketName` (use uno distinto), política del Access Point (regenerarla) |

#### Grupo 8: Red compartida por ONTAP REST y Fargate (opcional)

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `VpcId` | Condicional | String, vacío (no se crean ONTAP REST ni Fargate) | AllowedPattern: `^$\|^vpc-[0-9a-f]{8,}$` | `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].VpcId"` | Indíquelo si usa ONTAP REST o Fargate. Es un único valor que usan ambos. El endpoint de administración de ONTAP se alcanza desde la VPC del sistema de archivos, así que indique esa VPC | Administración de infraestructura. `SubnetIds`, `OntapSecretArn`, `FargateImageUri` |
| `SubnetIds` | Condicional | CommaDelimitedList, vacío | AllowedPattern: `^$\|^subnet-[0-9a-f]{8,}$` | Vea las subredes del sistema de archivos con `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].SubnetIds"` y los destinos de las rutas con `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` | Escriba una o más subredes de `VpcId`, separadas por comas. La función de ONTAP REST y la tarea de Fargate usan las mismas subredes. La función de ONTAP REST necesita, además del endpoint de administración, una ruta hacia Secrets Manager y S3 (una puerta de enlace NAT o endpoints de VPC). La ruta de Fargate se ve en la fila `FargateAssignPublicIp`. Si usa ambos, elija una subred privada con NAT. Los motivos están en `SubnetIds` de «Fundamentos y advertencias de las opciones» y en [Requisitos de red](#requisitos-de-red) | Administración de infraestructura. `VpcId`, `FargateAssignPublicIp` |

#### Grupo 9: API REST de ONTAP (opcional; los 3 valores se deciden juntos)

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `OntapSecretArn` | Condicional | String, vacío | AllowedPattern: `^$\|^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+$` | `aws secretsmanager describe-secret --secret-id <nombre> --query ARN --output text`. Use el ARN completo, incluido el `-XXXXXX` final ([describe-secret](https://docs.aws.amazon.com/cli/latest/reference/secretsmanager/describe-secret.html), consultado el 2026-12-08) | El valor es JSON de la forma `{"username": "...", "password": "..."}`. La comprobación se hizo con el administrador de todo el sistema de archivos de ONTAP, `fsxadmin`. No se midió si basta un rol REST de solo lectura. Si pone un usuario administrador, explique a quienes aprueban el motivo y el alcance. Cree un secreto por sistema de archivos e indique en la etiqueta (`FileSystemId`) a qué sistema de archivos corresponde. No envíe repetidamente valores con los que falla la autenticación. Los motivos y la forma de pasar la contraseña están en `OntapSecretArn` de «Fundamentos y advertencias de las opciones» | Administración de almacenamiento. `OntapManagementIp`, `VolumeUuid`, `VpcId` |
| `OntapManagementIp` | Condicional | String, vacío | AllowedPattern: `^$\|^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$` | Consola: en la pestaña «Administration» de los detalles del sistema de archivos están el nombre DNS y la dirección IP del endpoint de administración ([Using the NetApp ONTAP CLI](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html), consultado el 2026-12-08). CLI: `aws fsx describe-file-systems --file-system-ids <fs-ID> --query "FileSystems[0].OntapConfiguration.Endpoints.Management.[IpAddresses[0],DNSName]"` | La dirección IPv4 o el nombre DNS del endpoint de administración del sistema de archivos (no el de una SVM). En el grupo de seguridad de las ENI del sistema de archivos, permita TCP 443 desde el grupo de seguridad de la función de ONTAP REST (la API REST de ONTAP usa TCP 443; [Amazon VPC security groups](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/limit-access-security-groups.html), consultado el 2026-12-08). El ID del grupo de seguridad que crea la pila está en la salida `OntapRestSecurityGroupId`. El trabajo con la auditoría de ONTAP o con la lectura de ACL de un Access Point con usuario WINDOWS usa el mismo endpoint de administración, pero es independiente de las funciones de la pila ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)) | Administración de almacenamiento. `OntapSecretArn`, `VolumeUuid`, `OntapVerifySsl` |
| `VolumeUuid` | Condicional | String, vacío | AllowedPattern: `^$\|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` | `aws fsx describe-volumes --volume-ids <fsvol-ID> --query "Volumes[0].OntapConfiguration.UUID" --output text`. El `fsvol-ID` es el `Volume` del comando de la fila `AccessPointAlias`. Desde un host dentro de la VPC también se obtiene con ONTAP REST: `GET /api/storage/volumes?name=<nombre del volumen>&fields=uuid` (referencia: [NetApp ONTAP REST API Online Reference](https://library.netapp.com/ecmdocs/ECMLP2882307/html/index.html)) | El UUID del volumen al que está asociado el Access Point. No es el ID que empieza por `fsvol-`, sino un valor hexadecimal con el patrón 8-4-4-4-12. Si pone el UUID de otro volumen, el resultado de la selección queda vacío y la causa es difícil de ver | Administración de almacenamiento. `AccessPointAlias`, `OntapManagementIp` |
| `OntapPathPrefix` | Condicional | String, vacío | Ninguna | No es un valor que se consulte | La ruta dentro del volumen a la que corresponde la raíz del Access Point. Vacío es la raíz del volumen; en todas las configuraciones comprobadas estaba vacío. Los valores no vacíos no se midieron | Administración de almacenamiento. `VolumeUuid` |
| `OntapVerifySsl` | Condicional | String, `false` | AllowedValues: true, false | Dato de AWS: la API REST de ONTAP exige desactivar la verificación de TLS o confiar en el paquete de certificados de la CA de AWS (`https://fsx-aws-certificates.s3.amazonaws.com/bundle-<región>.pem`) ([Using the ONTAP REST API](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/managing-resources-ontap-apps.html#netapp-ontap-api), consultado el 2026-12-08) | Con `false`, las credenciales de ONTAP se envían por una conexión que no autentica al otro extremo (la ruta está dentro de la VPC). `true` no se puede usar con el despliegue actual (la plantilla no pasa ningún certificado a la función). Deje `false` y restrinja los destinos de `OntapRestSecurityGroup` y los permisos del secreto. Cuál elegir en producción es una decisión de seguridad de su organización. Por qué no se puede usar `true` está en `OntapVerifySsl` de «Fundamentos y advertencias de las opciones» | Responsables de seguridad. `OntapManagementIp` |

#### Grupo 10: Fargate (opcional)

| Nombre | Categoría | Tipo y valor predeterminado | Restricción | Cómo consultarlo | Cómo elegir | Quién decide y qué se decide junto |
|---|---|---|---|---|---|---|
| `FargateImageUri` | Condicional | String, vacío (no se crea Fargate) | AllowedPattern: `^$\|^[A-Za-z0-9.-]+(:[0-9]+)?/[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?\|@sha256:[0-9a-f]{64})$` | La imagen que subió: `aws ecr describe-images --repository-name <nombre del repositorio> --query "imageDetails[].[imageTags,imageDigest]"`. La URI es `<cuenta>.dkr.ecr.<región>.amazonaws.com/<repositorio>:<etiqueta>` o `...@sha256:<digest>` | Vacío, no se crea Fargate y los archivos que superan `LargeFileThresholdBytes` quedan fuera. Con un valor, Fargate procesa esos archivos. En lugar de la etiqueta, recomendamos la forma `<URI del repositorio>@sha256:<digest>`. Compile la imagen para arm64 ([Imagen de Fargate](#imagen-de-fargate)). Los motivos de la recomendación y cómo obtener el digest están en `FargateImageUri` de «Fundamentos y advertencias de las opciones» | Administración de infraestructura. `VpcId`, `SubnetIds`, `LargeFileThresholdBytes`, `FargateCpu`, `FargateMemory` |
| `FargateAssignPublicIp` | Condicional | String, `DISABLED` | AllowedValues: ENABLED, DISABLED | Destinos de las rutas de la subred: `aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=<subnet-ID> --query "RouteTables[].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]"` (si el destino de `0.0.0.0/0` es `igw-`, es una subred pública; si es `nat-`, sale por NAT) | La tarea necesita una ruta por la que pueda obtener la imagen y llamar a S3 y DynamoDB (dato de AWS: para obtener la imagen hace falta una ruta a Internet o un endpoint de VPC de ECR; [task networking options for Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html), consultado el 2026-12-08). `ENABLED` asigna IP pública en una subred pública. `DISABLED` pasa por una puerta de enlace NAT en una subred privada. Una configuración que se cierre solo con endpoints de VPC no se comprobó en este patrón | Administración de infraestructura y responsables de seguridad. `SubnetIds`, `FargateImageUri` |
| `FargateCpu` | Condicional | String, `2048` | AllowedValues: 1024, 2048, 4096, 8192, 16384 | No es un valor que se consulte | Elija entre `1024`, `2048`, `4096`, `8192` y `16384`. La configuración medida fue 2048 (2 vCPU) con `FargateMemory=8192` (arm64), con archivos de 5,5 GiB y 51 GiB. No hay ninguna medición que justifique cambiarlo | Administración de infraestructura. `FargateMemory` |
| `FargateMemory` | Condicional | String, `8192` | AllowedPattern: `^[0-9]{4,6}$` | No es un valor que se consulte | Un entero en MiB. La combinación con `FargateCpu` la fija la tabla de ECS: 1024 admite de 2048 a 8192 (en pasos de 1024), 2048 admite de 4096 a 16384 (en pasos de 1024), 4096 admite de 8192 a 30720 (en pasos de 1024), 8192 admite de 16384 a 61440 (en pasos de 4096), 16384 admite de 32768 a 122880 (en pasos de 8192). Si la combinación no es válida, se rechaza la creación de la TaskDefinition ([Task definition parameters](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html), consultado el 2026-12-08) | Administración de infraestructura. `FargateCpu` |
| `FargateTimeoutSeconds` | Condicional | Number, `7200` | 300 a 86400 | Mida la duración del archivo más grande (el cálculo del hash y la copia de un archivo de 51 GiB tardaron 13 minutos desde el inicio hasta la solicitud de aprobación en Fargate con 2 vCPU y 8 GiB) | El intervalo es de 300 a 86400. El límite de una tarea de Fargate (calcular el hash y copiar un archivo, o restaurar y cotejar). Elija varias veces la duración del archivo más grande. Un tiempo agotado se reintenta | Responsables de operación. `LargeFileThresholdBytes`, `FargateCpu` |

### Fundamentos y advertencias de las opciones

Fundamentos y advertencias que no caben en la columna «Cómo elegir» de las tablas por grupo. Se escriben por elementos con el mismo nombre que la fila de la tabla.

- `AccessPointAlias`: el origen de red se comprueba con `aws s3control get-access-point --account-id <12 dígitos> --name <nombre> --query NetworkOrigin`. Un Access Point con origen en una VPC rechaza las solicitudes que no pasan por el endpoint de VPC de esa VPC, así que las funciones que se ejecutan fuera de la VPC no pasan ([Configuring network access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/configuring-network-access-for-s3-access-points.html), consultado el 2026-12-08). El usuario del sistema de archivos no se puede cambiar tras la creación. Cómo elegirlo está en [Usuario del sistema de archivos del Access Point](#usuario-del-sistema-de-archivos-del-access-point)
- `ExcludePatterns`: si escribe un solo patrón, desaparece la protección de las imágenes de disco de VM y de los archivos de bases de datos. Para añadir, escriba a continuación de toda la lista predeterminada de `template.yaml` o use el parámetro de inicio `excludePatterns` (que solo puede añadir). El separador es la coma y no se pueden escribir nombres que contengan comas
- `ApprovalValidityHours`: la ingesta vuelve a comprobar la aprobación cuando termina la restauración. Si la espera de la restauración es larga, la aprobación caduca y el archivo no se copia (`NOT_APPROVED`, motivo `APPROVAL_EXPIRED`). Según AWS, `Bulk` de S3 Glacier Deep Archive tarda hasta 48 horas y `Standard` hasta 12 horas ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consultado el 2026-12-08). El `tier` predeterminado de la ingesta es `Bulk`, así que ponga `ApprovalValidityHours` en un valor mayor que 48 (por ejemplo 72) o ponga el `tier` de la ingesta en `Standard`. Los datos de AWS son duraciones habituales (`Bulk` habitualmente hasta 48 horas, `Standard` habitualmente hasta 12 horas), no un límite garantizado. El valor es un parámetro compartido que también fija la vigencia del borrado en el archivado; si lo sube, los elementos aprobados también siguen siendo válidos más tiempo si detiene una ejecución tras la aprobación. Los elementos rechazados quedan en `approvalExpired` del JSON de resultado y en `notCopiedReason=APPROVAL_EXPIRED` del ledger. El cargo de la restauración ya está pagado, así que suba `ApprovalValidityHours` y repita la ingesta. Con `Standard` de S3 Glacier Flexible Retrieval, 5 objetos de 256 KiB ingeridos con `MapConcurrency=5` y `RestorePollMinutes=30` tardaron de 3 horas 1 minuto a 3 horas 11 minutos desde la solicitud de restauración hasta terminar (2026-12-09, ap-northeast-1, 1 vez en cada una de 2 pilas. AWS indica de 3 a 5 horas. [Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consultado el 2026-12-08). La ejecución se da cuenta de que ha terminado en la comprobación cada 30 minutos, como máximo 28 minutos 34 segundos después de terminar la restauración. Desde la aprobación hasta el final de la ejecución pasaron 3 horas 30 minutos 26 segundos, y con `ApprovalValidityHours=1` fueron 5/5 `APPROVAL_EXPIRED`, y con 24 fueron 5/5 `INGEST_VERIFIED`. El cargo de la restauración ya está pagado también cuando caduca. Si ingiere con una recuperación `Standard` o más lenta, ponga `ApprovalValidityHours` más largo que la duración de la restauración más el retraso de `RestorePollMinutes`. Una secuencia de 5 archivos con `MapConcurrency=1` tardó 17 horas 31 minutos 14 segundos en total, cupo en `ApprovalValidityHours=24` y terminó con 5/5 `INGEST_VERIFIED`. Con S3 Glacier Deep Archive, `MapConcurrency=5` y `ApprovalValidityHours=72`, `Standard` tardó 8 horas 30 minutos 35 segundos y `Bulk` 36 horas 31 minutos 36 segundos, ambos con 5/5 `INGEST_VERIFIED` (2026-12-10, 1 ejecución cada una; [Resultados de las comprobaciones adicionales](#resultados-de-las-comprobaciones-adicionales)). La base de los valores es 1 observación cada una en un único entorno, y no una regla general
- `MapConcurrency`: en un sistema de archivos de 128 MBps que procesa 4 archivos de 2 GiB mientras otro cliente NFS lee 4 KiB del mismo volumen, la latencia de este fue p99 554 ms con `MapConcurrency=4` y p99 2,7 ms con 1 (1 medición de cada una). Con muchos archivos de 256 KiB, con 10 la duración total bajó de 69 minutos a 7 minutos. Si se alcanza el límite de ejecuciones simultáneas de Lambda de la cuenta, se reintenta `Lambda.TooManyRequestsException` hasta 3 veces y los elementos agotados pasan a `FAILED`. En la ingesta, al esperar una restauración de S3 Glacier, `MapConcurrency=1` espera archivo por archivo, así que la duración total es aproximadamente el número de archivos por el tiempo de restauración. Con `MapConcurrency=4`, las solicitudes de 4 restauraciones salieron en 0,2 segundos y el quinto archivo esperó un hueco libre (2026-12-08, `Standard` de S3 Glacier Flexible Retrieval, 1 vez)
- `RestorePollMinutes`: esperas medidas (cada una, 1 medición): con S3 Glacier Flexible Retrieval `Standard`, 3 horas 10 minutos para el primer objeto; con `Bulk`, 5 horas 28 minutos; con S3 Glacier Deep Archive `Standard`, unas 8 horas 21 minutos. Datos de AWS: S3 Glacier Flexible Retrieval `Expedited` de 1 a 5 minutos, `Standard` de 3 a 5 horas, `Bulk` de 5 a 12 horas, S3 Glacier Deep Archive `Standard` hasta 12 horas, `Bulk` hasta 48 horas ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consultado el 2026-12-08)
- `SubnetIds`: aunque conecte Lambda a una subred pública, no sale a Internet ([Enable internet access for VPC-connected Lambda functions](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), consultado el 2026-12-08). Si elige una subred pública para Fargate (`FargateAssignPublicIp=ENABLED`), la función de ONTAP REST de la misma subred no llega a Secrets Manager ni a S3, porque la ENI de una Lambda conectada a una subred pública no recibe IP pública
- `OntapSecretArn`: la API REST de ONTAP que usa este patrón solo sirve para leer la lista de archivos y los atributos de un volumen (`/api/storage/volumes/{uuid}/files`). Un usuario administrador de ONTAP puede quedar bloqueado por fallos repetidos de autenticación. Compruebe el número de intentos en la documentación de ONTAP. Pase la contraseña desde un archivo (permiso 600) para que no quede en el historial de comandos (n.º 5 de [Comandos para reunir los valores antes del despliegue](#comandos-para-reunir-los-valores-antes-del-despliegue))
- `OntapVerifySsl`: con `true`, la verificación falla porque el certificado del endpoint de administración no está firmado por una CA pública, y la ejecución se detiene en la selección (confirmado en un sistema real). La función puede leer un certificado de la variable de entorno `ONTAP_CA_CERT_PATH`, pero esta plantilla no tiene ningún ajuste que pase un certificado a la función
- `FargateImageUri`: la tarea con esta imagen escribe en el ledger las sumas de comprobación de los archivos de más de 5 GiB, y esos valores son el fundamento del borrado. Una etiqueta se puede reasignar a otra imagen. El digest se obtiene con `aws ecr describe-images --repository-name <repositorio> --image-ids imageTag=<etiqueta> --query 'imageDetails[0].imageDigest' --output text`. Si indica una etiqueta, haga inmutables (immutable) las etiquetas del repositorio de ECR. La plantilla solo acepta referencias con etiqueta o con digest

### Valores que se deciden juntos

Las combinaciones siguientes están definidas en `Rules` de la plantilla para que CloudFormation las rechace antes del despliegue. La evaluación de `Rules` se comprobó con cfn-lint y con la transformación de SAM; no se confirmó la evaluación por parte del propio CloudFormation.

| Combinación | Comprobación | Mensaje de CloudFormation cuando falla (en inglés) |
|---|---|---|
| Usar ONTAP REST o Fargate | Si se define alguno de `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` o `FargateImageUri`, `VpcId` no está vacío | `VpcId is required when any ONTAP REST parameter or FargateImageUri is set. Without it both features are silently left out. Set SubnetIds together with VpcId.` |
| Los 3 valores de ONTAP REST | Si se define alguno de `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid`, se definen los tres | `OntapSecretArn, OntapManagementIp and VolumeUuid must be set together. With only some of them the ONTAP REST function is not created and selection=ATIME fails at run time.` |
| Segunda copia | `SecondCopyBucketName` es distinto de `ArchiveBucketName` | `SecondCopyBucketName must be a different bucket from ArchiveBucketName.` |
| Origen de la ingesta | `IngestSourceBucketName` es distinto de `ArchiveBucketName` | `IngestSourceBucketName must not be the archive bucket.` |
| Prefijo | `ArchivePrefix` no es `manifests/` | `ArchivePrefix must not be manifests/, which holds the run manifests.` |
| CPU y memoria de Fargate | `FargateMemory` (MiB) para cada `FargateCpu`. 1024 admite de 2048 a 8192, 2048 admite de 4096 a 16384 (hasta aquí en pasos de 1024), 4096 admite de 8192 a 30720 (en pasos de 1024), 8192 admite de 16384 a 61440 (en pasos de 4096), 16384 admite de 32768 a 122880 (en pasos de 8192) ([Task CPU and memory de Amazon ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html), comprobado el 2026-12-08) | `For FargateCpu <n>, FargateMemory must be one of: … (MiB).` |
| Intervalo de espera de la restauración | Con `RestorePollMinutes` de 1 a 7, `RestoreMaxWaitHours` está dentro del rango que cabe en el límite del historial con ese intervalo (con 1 minuto, 23 o menos; con 2, 47 o menos; con 3, 71 o menos; con 4, 95 o menos; con 5, 119 o menos; con 6, 142 o menos; con 7, 166 o menos. Con 8 minutos o más, hasta 168) | `RestorePollMinutes=<n> is too short for this RestoreMaxWaitHours (the wait would overrun the 25,000-event execution history). Lower RestoreMaxWaitHours to <m> or less, or raise RestorePollMinutes.` |

Las combinaciones que `Rules` no puede comprobar se verifican con la columna «Cómo elegir» de las tablas.

| Combinación | Qué hay que comprobar |
|---|---|
| `ApprovalAlarmHours` y `ApprovalTimeoutHours` | `ApprovalAlarmHours` debe ser menor que `ApprovalTimeoutHours` (si es igual o mayor, la ejecución termina por tiempo antes de la alarma) |
| `SubnetIds` y `VpcId` | `SubnetIds` deben ser subredes de `VpcId`. Si define `VpcId`, defina también al menos una subred en `SubnetIds`. Vacío, no hay subred donde poner la función de ONTAP REST y la tarea de Fargate (`cfn-lint` avisa de los valores vacíos; no se comprobó el resultado en el despliegue) |
| `ApprovalValidityHours` y la duración del borrado | Elija un valor mayor que lo que tarda el borrado en terminar tras la aprobación |
| `FargateAssignPublicIp` y la subred | Que coincida con el tipo de subred (pública o con salida por NAT) |
| `AccessPointAlias` y `AccessPointArn` | Dos formas de escribir el mismo Access Point. IAM necesita ambas; con una sola, el despliegue se completa pero la ejecución es rechazada |

### Cuándo no dejar el valor predeterminado

- `ExcludePatterns`: cuando el volumen tiene «archivos que permanecen abiertos y se siguen escribiendo» o «archivos que solo tienen sentido junto con otros» que no están entre los 16 patrones predeterminados (por ejemplo `*.parquet`)
- `ExcludePrefixes`: cuando hay directorios sujetos a conservación (retención legal)
- `DataClassification`: cuando la clasificación de los datos de origen no es `RESTRICTED`
- `MapConcurrency`: mientras el volumen también atienda lecturas y escrituras del negocio, déjelo en 1
- `RequireSeparateApprover` y `ApprovalSigning`: en producción déjelos en `true`
- `ApprovalTimeoutHours`: confirme con quienes aprueban si el valor coincide con el tiempo en que pueden responder
- `EnableArchiveVersioning`: póngalo en `true` si quiere poder recuperar los registros de aprobación y las copias tras una sobrescritura o un borrado accidental

### Comandos para reunir los valores antes del despliegue

```bash
# 1. Access Point: alias, ARN, estado, volumen asociado, usuario del sistema de archivos
aws fsx describe-s3-access-point-attachments \
  --query "S3AccessPointAttachments[].{Name:Name,State:Lifecycle,Alias:S3AccessPoint.Alias,Arn:S3AccessPoint.ResourceARN,Volume:OntapConfiguration.VolumeId,Identity:OntapConfiguration.FileSystemIdentity}"
# 2. Origen de red (debe ser Internet)
aws s3control get-access-point --account-id <ID de cuenta de 12 dígitos> --name <nombre del Access Point> --query NetworkOrigin
# 3. Volumen: UUID, estilo de seguridad, ajustes de snapshots y de niveles, ruta de unión, sistema de archivos
aws fsx describe-volumes --volume-ids <fsvol-ID> \
  --query "Volumes[0].{Uuid:OntapConfiguration.UUID,Style:OntapConfiguration.SecurityStyle,Snapshot:OntapConfiguration.SnapshotPolicy,Tiering:OntapConfiguration.TieringPolicy.Name,Junction:OntapConfiguration.JunctionPath,FileSystem:FileSystemId}"
# 4. Sistema de archivos: VPC, subredes, endpoint de administración
aws fsx describe-file-systems --file-system-ids <fs-ID> \
  --query "FileSystems[0].{Vpc:VpcId,Subnets:SubnetIds,MgmtIp:OntapConfiguration.Endpoints.Management.IpAddresses,MgmtDns:OntapConfiguration.Endpoints.Management.DNSName}"
# 5. Credenciales de ONTAP REST (pase la contraseña desde un archivo. creds.json es {"username":"<nombre de usuario>","password":"<contraseña>"}, permiso 600)
aws secretsmanager create-secret --name <nombre> --secret-string file://creds.json --tags Key=FileSystemId,Value=<fs-ID>
aws secretsmanager describe-secret --secret-id <nombre> --query ARN --output text
```

### Cómo escribir `samconfig.toml`

- Un valor vacío se escribe como `"Name=\"\""`. Una línea solo con `"Name="` la rechaza la SAM CLI (comprobado con 1.169.0) con `is not a valid format` y el despliegue no empieza. En los parámetros cuyo valor predeterminado es vacío, también puede quitar la línea
- Una lista es un único elemento separado por comas y sin espacios (`"SubnetIds=subnet-0123456789abcdef0,subnet-0123456789abcdef1"`)
- La línea de `ExcludePatterns` no está en el ejemplo. Si escribe un valor, sustituye a la lista predeterminada. Si lo deja vacío, se quitan todas las protecciones predeterminadas
- El orden de los parámetros del ejemplo es el mismo que el de los grupos de la consola de CloudFormation

### Usuario del sistema de archivos del Access Point

El usuario del sistema de archivos del Access Point no se puede cambiar después de crearlo. Si quiere elegir otro, vuelva a crear el Access Point y sustituya `AccessPointAlias` y `AccessPointArn`.

| Usuario | Comportamiento en este patrón (el entorno está en el «Registro de mediciones») | Restricción |
|---|---|---|
| UNIX root | Se pudieron leer, copiar y borrar archivos con propietario 1234:5678 y modo 640 | No se produce rechazo por propietario ni por modo. El límite de permisos queda únicamente del lado de AWS (IAM y la política del Access Point) |
| Usuario UNIX distinto de root (`pcuser`, uid 65534, 1 medición) | Los archivos de un directorio propio se borraron. En un directorio 755 propiedad de root, la copia se hizo, pero `DeleteObject` dio `AccessDenied`, el elemento quedó en `DELETING`, el resultado fue `COMPLETED_WITH_ERRORS` y el archivo permaneció | Elija un usuario que pueda escribir en el directorio de destino. Los archivos que no se pueden borrar permanecen |
| Usuario UNIX de LDAP (estilo UNIX. El nombre se resuelve con LDAP y el ns-switch) | Con `ldapuser1` y `ldapuser2`, la creación del Access Point dio `AVAILABLE` 3/3 y 1/1. El propietario de los archivos ingeridos es el `uidNumber` y el `gidNumber` del grupo principal de LDAP (con NFSv3, 20001:20100 y 20002:20200) | Hacen falta la configuración LDAP de la SVM y `passwd` y `group` del ns-switch. Si no se puede resolver, pasa a `FAILED` a los 40 segundos aproximadamente. Aun con LDAP detenido, las operaciones de datos de un usuario ya resuelto continuaron durante 32 minutos 25 segundos. El procedimiento está en [Pasos para usar un usuario UNIX de LDAP como usuario del sistema de archivos del Access Point](#pasos-para-usar-un-usuario-unix-de-ldap-como-usuario-del-sistema-de-archivos-del-access-point) |
| Usar el nombre de un usuario de dominio de AD como `UnixUser` (estilo UNIX) | Si la SVM no tiene un usuario UNIX con el mismo nombre, la creación termina en `FAILED` (`Failed to lookup the provided user in ONTAP.`), tanto con la forma `AVDGOVK\authorized` como con el nombre solo. Al añadir un usuario UNIX a los archivos de la SVM pasa a `AVAILABLE`. No se consultó la asignación de nombres `win_unix` (2026-12-10, 7 `FAILED`, 2 `AVAILABLE`) | Cree primero el usuario UNIX en los archivos de la SVM o en LDAP y decida el uid y el gid. Si necesita la correspondencia con el SID de AD, use un volumen de estilo NTFS y un Access Point WINDOWS. Para la decisión, véase [Decisiones para la ingesta en una SVM unida a AD](#decisiones-para-la-ingesta-en-una-svm-unida-a-ad) |
| Usuario de Windows (estilo NTFS. Usuario local de un servidor CIFS sin unir a AD y usuario de dominio de una SVM unida a AD) | El archivado, el borrado y la restauración con `Expedited` de 3 archivos funcionaron | Una SVM unida a AD necesita alcanzar los controladores de dominio (n.º 8 de [Requisitos para el despliegue y la operación](#requisitos-para-el-despliegue-y-la-operación)). El propietario y las ACL de NTFS no se restauran ([Volver a fijar los atributos](#volver-a-fijar-los-atributos)). Para una ingesta, fije primero en el directorio padre de destino una ACL que incluya al usuario del Access Point ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)) |

### Requisitos de red

Use un Access Point con origen de red `Internet`. Las 9 funciones Lambda distintas de `ontap_rest` se ejecutan fuera de la VPC, y la integración con el SDK de Step Functions también llama al Access Point desde fuera de la VPC. El origen de red no se puede cambiar después de crearlo.

| Componente | Dónde se ejecuta | A qué llega | Opciones de ruta |
|---|---|---|---|
| Las funciones `select`, `record`, `ledger`, `approval`, `delete`, `summarize`, `restore`, `ingest` y `watchdog` | Fuera de la VPC | Access Point, bucket de archivado, DynamoDB y otros | Endpoints públicos de AWS (no requiere configuración) |
| La función `ontap_rest` | Dentro de la VPC de `SubnetIds` | TCP 443 del endpoint de administración de ONTAP, Secrets Manager, S3 | Puerta de enlace NAT, o un endpoint de interfaz de Secrets Manager y un endpoint de puerta de enlace de S3. Aunque la ponga en una subred pública, la ENI de Lambda no tiene IP pública y no sale al exterior ([documentación de AWS](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc-internet.html), comprobado el 2026-12-08) |
| Tarea de Fargate (archivos de más de 5 GiB) | Dentro de la VPC de `SubnetIds` | Access Point, bucket de archivado, DynamoDB, ECR, CloudWatch Logs | Puerta de enlace NAT, o una subred pública con `FargateAssignPublicIp=ENABLED`. Una configuración que se cierre solo con endpoints de VPC no se midió en este patrón |

Para que la función de ONTAP REST llegue al endpoint de administración, en el grupo de seguridad de las interfaces de red del sistema de archivos permita TCP 443 desde `OntapRestSecurityGroup`. El ID de ese grupo de seguridad está en la salida de la pila `OntapRestSecurityGroupId`.

```bash
aws cloudformation describe-stacks --stack-name <stack> \
  --query "Stacks[0].Outputs[?OutputKey=='OntapRestSecurityGroupId'].OutputValue" --output text
```

### Cómo decidir la concurrencia

`MapConcurrency` es el número de archivos que se procesan a la vez. En un sistema de archivos de 1.ª generación `SINGLE_AZ_1` de 128 MBps, con `MapConcurrency=1`, `NetworkThroughputUtilization` del sistema de archivos llegó como máximo al 58 % y la lectura de una sonda NFS sobre el mismo volumen tuvo p99 2,7 ms. Con 4, el uso llegó como máximo al 113 % y p99 fue 554 ms (4 archivos de 2 GiB, 1 medición de cada una; «Performance Considerations»). En configuraciones que no se midieron, parta del valor inicial siguiente, súbalo de 1 en 1 y observe estos dos valores en cada paso.

| Capacidad de rendimiento | `MapConcurrency` inicial | Fundamento |
|---|---|---|
| 128 MBps (1.ª generación `SINGLE_AZ_1`) | 1 | Medido |
| 384 MBps | 3 | Cálculo `0.58 × 384 ÷ 72` (suponiendo unos 72 MB/s por flujo de lectura). No medido |

La condición para volver atrás es que el máximo de `NetworkThroughputUtilization` durante la ejecución supere el 58 %, o que p99 de los clientes del negocio supere el doble del valor previo a la ejecución. Baje `MapConcurrency` en 1 (surte efecto en las ejecuciones nuevas). Compruebe también que las ejecuciones simultáneas de Lambda de la cuenta (`UnreservedConcurrentExecutions` en `aws lambda get-account-settings --query 'AccountLimit'`) son varias veces `MapConcurrency`.

### Intervalo de espera de la restauración

La espera de la restauración en la restauración y la ingesta se repite, dentro de la ejecución de cada archivo, cada `RestorePollMinutes`. El historial de una ejecución admite hasta 25.000 eventos. Se contó que una repetición son 14 eventos (Wait 2, Task 5, Task 5, Choice 2; contado a partir de los tipos de evento, no medido en el historial de una ejecución). Un `RestorePollMinutes` que no cabe en el 80 % del límite lo rechazan, al crear o actualizar la pila, las `Rules` de la plantilla (todavía no se ha comprobado su evaluación en el propio CloudFormation). Un valor que pasa `Rules` también lo rechaza `select` de `restore` y de `ingest` con `InvalidConfiguration`. En la comprobación real del 2026-12-08, una pila de una versión sin `Rules` aceptó la actualización con `RestorePollMinutes=1` y `RestoreMaxWaitHours=72`, y la primera restauración terminó en 1 segundo con `InvalidConfiguration`. Con `RestorePollMinutes=1`, `RestoreMaxWaitHours` acepta 23 o menos (`floor(24 × 60 ÷ 1) × 14` es 20.160 y supera 20.000, el 80 % del límite).

| `RestoreMaxWaitHours` | Repeticiones máximas (con `RestorePollMinutes=1`) | Valor mínimo de `RestorePollMinutes` que se acepta |
|---|---|---|
| 6 | 360 | 1 |
| 24 | 1.440 | 2 |
| 48 | 2.880 | 3 |
| 72 (predeterminado) | 4.320 | 4 |
| 168 (máximo) | 10.080 | 8 |

### Entradas de inicio

Es la entrada (JSON) con la que se inicia una ejecución. No son parámetros de la plantilla. La implementación está en `shared/archive_verify/plan.py`. Los valores booleanos se pasan como `true` / `false` de JSON. La cadena `"false"` es un error de entrada (los parámetros de CloudFormation, en cambio, son las cadenas `"true"` / `"false"`).

#### Archivado (máquina de estados `archive`)

| Nombre | Tipo | Obligatorio | Valor predeterminado | Intervalo y contenido |
|---|---|---|---|---|
| `olderThanDays` | Entero | Obligatorio | Ninguno | 0 o más. Con `selection=MTIME` se seleccionan los archivos cuya última modificación tiene al menos esos días, y con `ATIME` los de último acceso |
| `runId` | Cadena | Opcional | Nombre de la ejecución de Step Functions | De 1 a 64 caracteres de `[A-Za-z0-9._-]`. Los valores que terminan en `-items`, `-selection`, `-candidates`, `-approval`, `-approval-signed`, `-result`, `-reapply`, `-map-results`, `-delete-results` o `-ingest-results`, y los que contienen `-restore-`, son un error de entrada (porque las claves bajo `manifests/` coincidirían con las de otra ejecución) |
| `dryRun` | Booleano | Opcional | `true` | Con `false` también se borra. Con `true` también se crean copias |
| `storageClass` | Cadena | Opcional | `DEEP_ARCHIVE` | `GLACIER_IR`, `GLACIER`, `DEEP_ARCHIVE`. El período mínimo de almacenamiento es de 90 días en `GLACIER_IR` y `GLACIER`, y de 180 días en `DEEP_ARCHIVE`. Con `dryRun=true` también se escribe en esta clase, así que en las ejecuciones de prueba indique la clase de forma explícita |
| `selection` | Cadena | Opcional | `MTIME` | `MTIME`, `ATIME`. `ATIME` necesita los parámetros de ONTAP REST |
| `maxFiles` | Entero | Opcional | `1000` | De 1 a 100.000. El límite de una ejecución. En ejecuciones de prueba use de 5 a 20 |
| `prefix` | Cadena | Opcional | Vacío | El prefijo de las claves de destino. Un comienzo con `/` y los separadores con `..` son un error de entrada |
| `requestedBy` | Cadena | Obligatorio con `dryRun=false` y `RequireSeparateApprover=true` | Ninguno | El ARN de la identidad que inicia (`aws sts get-caller-identity --query Arn --output text`). Hasta 2.048 caracteres |
| `captureAttributes` | Cadena | Opcional | `ONTAP_REST` si `selection=ATIME`, `NONE` en los demás casos | `NONE`, `ONTAP_REST`. `ONTAP_REST` necesita los parámetros de ONTAP REST |
| `minSizeBytes` | Entero | Opcional | `MinFileSizeBytes` (131.072) | 0 o más. No se seleccionan archivos menores que este tamaño |
| `excludePatterns`, `excludePrefixes` | Matriz de cadenas | Opcional | Vacío | Hasta 50 elementos de hasta 512 caracteres cada uno. Se añaden a los valores de la pila (no se pueden quitar) |
| `allowOversize` | Booleano | Opcional | `false` | Con `true` también se seleccionan archivos de más de 50 GiB. En la restauración no se copian al Access Point (`RESTORED_IN_BUCKET`) |
| `resume` | Booleano | Opcional | `false` | Con `true`, para el `runId` de una ejecución interrumpida se hace el ordenamiento del borrado (`reconcile`) y una nueva aprobación |

#### Restauración (máquina de estados `restore`)

| Nombre | Tipo | Obligatorio | Valor predeterminado | Intervalo y contenido |
|---|---|---|---|---|
| `runId` | Cadena | Obligatorio | Ninguno | El `runId` del ledger de los archivos que se van a restaurar (el de la ejecución de archivado) |
| `keys` o `prefix` | Matriz de cadenas o cadena | Exactamente uno de los dos | Ninguno | La lista de claves que se van a restaurar o un prefijo. Una entrada con ambos o con ninguno es un error de entrada |
| `tier` | Cadena | Opcional | `Bulk` | `Expedited`, `Standard`, `Bulk`. El nivel de la recuperación de S3 Glacier |
| `days` | Entero | Opcional | `7` | De 1 a 365. Los días que se conserva la copia temporal recuperada |
| `retryMismatched` | Booleano | Opcional | `false` | Con `true`, solo se restauran de nuevo los elementos con `RESTORE_MISMATCH`, sobrescribiéndolos con la copia del bucket |
| `restoreRunId` | Cadena | Opcional | Nombre de la ejecución de Step Functions | El identificador de la ejecución de restauración. Las reglas son las mismas que las de `runId` |

#### Ingesta (máquina de estados `ingest`)

Está en la tabla «Ingesta» de «Flujo de procesamiento» (solo se puede usar si ha definido `IngestSourceBucketName`).

## Flujo de procesamiento

### Archivado

![Diagrama de arquitectura. AWS Step Functions llama a AWS Lambda, AWS Fargate y Amazon DynamoDB y solicita una aprobación. Los archivos se copian del volumen al bucket de S3 Glacier a través de S3 Access Points; el segundo bucket es opcional.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow@2x.png)

[Versión con fondo oscuro](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/archive-direction-flow-dark@2x.png)

Las entradas de inicio están en las [Entradas de inicio](#archivado-máquina-de-estados-archive) de «Seleccionar los parámetros». `olderThanDays` es obligatorio y el valor predeterminado de `dryRun` es `true`. Una ejecución con `dryRun=false` debe incluir en `requestedBy` el ARN de la identidad que inicia cuando `RequireSeparateApprover=true` (valor predeterminado).

| Etapa | Procesamiento | Implementación |
|---|---|---|
| 1. Seleccionar | `MTIME`: `LastModified` de `ListObjectsV2` del Access Point. `ATIME`: `accessed_time` de la API REST de ONTAP (Lambda dentro de la VPC). Se aplican las exclusiones (tabla «Qué se deja fuera de la selección») | `select`, `ontap_rest` |
| 2. Registrar | Tamaño, ETag, SHA-256, CRC64NVME y, si se pueden obtener, uid, gid, mode, mtime y atime en el ledger. Hasta 5 GiB con Lambda, por encima con Fargate | `record`, tarea de Fargate |
| 3. Copiar | Hasta 5 GiB con `copyObject` de la integración con el SDK (`SHA256`, el ETag del ledger como `CopySourceIfMatch`). Por encima, una copia multiparte con Fargate (`CRC64NVME`) | Step Functions, Fargate |
| 4. Cotejar | Comparar con el ledger el tamaño y la suma de comprobación de `HeadObject` (`ChecksumMode=ENABLED`) del bucket. Si no coinciden, el elemento queda como `MISMATCH` y se excluye del borrado | `ledger` |
| 5. Segunda copia (opcional) | Copiar desde el Access Point a otro bucket de la misma región y hacer el mismo cotejo. Si no coincide, se excluye del borrado | Step Functions, `ledger` |
| 6. Solicitar la aprobación | Escribir la lista de archivos coincidentes en `manifests/<runId>.json`, notificar por SNS y esperar con `waitForTaskToken`. El contenido del manifiesto y de la notificación se enumera debajo de esta tabla | `approval` |
| 7. Registrar la aprobación | Solo con `dryRun=false`. Si quien aprueba es la misma identidad que inició, se rechaza. Si no, cada archivo de la lista pasa en el ledger de `VERIFIED` a `APPROVED` y se escribe `manifests/<runId>-approval.json` | `approval` |
| 8. Borrar | Solo los archivos que están en `APPROVED` en el ledger. Para cada archivo se comprueban el Access Point y la copia, y solo si todas las comprobaciones pasan se llama a `DeleteObject`. El contenido de las comprobaciones y el tratamiento de los resultados se enumeran debajo de esta tabla | `delete` |
| 9. Registrar | `manifests/<runId>-result.json` y métricas EMF (cantidades, bytes, cantidad de exclusiones). Si queda algún `DELETING` o `APPROVED`, el resultado es `COMPLETED_WITH_ERRORS` | `summarize` |

El manifiesto y la notificación de la etapa 6 incluyen lo siguiente.

- El manifiesto incluye la condición de selección (`selectionRule`) y la hora de modificación de cada archivo (la hora del último acceso, si ONTAP la devuelve).
- La notificación incluye la condición de selección, la clase de almacenamiento y el período mínimo de almacenamiento, los tamaños y el SHA-256 del manifiesto.
- Si hay archivos con una sola copia, la notificación también incluye esa advertencia.
- Si hay archivos de más de 50 GiB que no se pueden restaurar al Access Point, la notificación también incluye esa advertencia (quedan como copia en el bucket de archivado).
- En la aprobación de un borrado, la notificación también incluye una frase que pide comprobar el período de retención de las copias de seguridad.

La etapa 8 se ejecuta para cada archivo en este orden.

1. Comparar con el ledger el ETag y el tamaño en el Access Point.
2. Hacer `HeadObject` (con suma de comprobación) sobre la copia del bucket de archivado (y, si ha definido `SecondCopyBucketName`, también sobre la segunda copia) y compararlo con la suma de comprobación del ledger.
3. Si todo coincide, llamar a `DeleteObject`.
4. Si el ETag o el tamaño difieren, el elemento queda como `CHANGED`.
5. Si falta la copia, la suma de comprobación difiere, falta o no se puede leer, el elemento pasa a `NOT_VERIFIED` (status `archive copy missing or changed: …`) y el archivo no se borra.
6. Los fallos transitorios (limitación de peticiones, 5xx) se reintentan.

`selection=ATIME` depende del ajuste del volumen que actualiza atime (la hora del último acceso). Antes de usarlo, lea en ONTAP los dos ajustes siguientes. Puede leerlos con la lectura de la CLI privada de la API REST de ONTAP `GET /api/private/cli/volume?volume=<nombre del volumen>&fields=atime_update,atime_update_period` (no hace falta ssh). Para leerlos con comandos de ONTAP, conéctese con `ssh fsxadmin@<nombre DNS del endpoint de administración del sistema de archivos>`, ejecute `set -privilege advanced` y después `volume show -vserver <nombre de la SVM> -volume <nombre del volumen> -fields atime-update,atime-update-period`. (Esta ruta por ssh no se ejecutó para esta README.) La referencia de comandos de ONTAP describe `-atime-update` como el ajuste que indica si se actualiza la hora del último acceso del inodo al leer el archivo, con valor predeterminado `true`. `-atime-update-period` es el número mínimo de segundos entre dos actualizaciones y solo se usa cuando `-atime-update` está activo. Esa página no indica un valor predeterminado ([volume modify](https://docs.netapp.com/us-en/ontap-cli/volume-modify.html), consultado el 2026-12-08). El 2026-12-08, al leer con REST un volumen de la primera generación `SINGLE_AZ_1` (128 MBps), `atime_update` era `true` y `atime_update_period` era `0` (1 vez. No se midieron los demás ajustes).

Las lecturas de este patrón actualizan el atime de los archivos leídos. El dry run (cálculo del hash y lectura para la copia), cualquier otra lectura a través del Access Point, las lecturas por NFS y `touch -a` ponen el atime en la hora actual. Por eso, si justo después de un dry run con `selection=ATIME` ejecuta con la misma entrada un `selection=ATIME` con `olderThanDays` de 1 o más, el resultado es 0 archivos. Mediciones (2026-12-08, 3 archivos cada una): al seleccionar con un dry run con `olderThanDays=5` 3 archivos cuyo atime se había devuelto a 10 días antes, en 3 de 3 veces el atime pasó a la hora actual justo después de la lectura, y la ejecución siguiente con la misma entrada seleccionó 0 archivos. Con lecturas por NFS y con `touch -a`, el atime también pasó a la hora actual (3 archivos cada vez, 3 de 3 veces). Hay un retraso hasta que la actualización aparece en el listado de archivos de ONTAP: tras una lectura por el Access Point, más de 7 segundos y como máximo 28 segundos (3 veces. No se veía a los 7, 20 y 21 segundos después de la lectura y sí a los 14, 27 y 28 segundos). La lectura de la restauración también lee el mismo volumen, pero no se midió su efecto sobre el atime. No lea antes de otra ejecución los archivos que quiera como objetivo de `selection=ATIME`. Si después de un dry run quiere seleccionar los mismos candidatos en producción, use `selection=MTIME`.

Hay un resultado de 0 archivos que no se explica. En 2 de 6 comprobaciones, la selección justo después de devolver el atime fue de 0 archivos, y a los 8 y 80 segundos se seleccionaron los mismos archivos. No se registró la respuesta de ONTAP en ese momento, así que no se ha comprobado si el retraso anterior lo explica. No se midió qué ocurre si se cambian `atime_update` y `atime_update_period`.

Con `dryRun=true` el flujo también llega hasta la etapa 6. Es decir, se copia y se genera el precio de almacenamiento de la clase de archivado (con período mínimo de almacenamiento). Al probar, ponga `maxFiles` pequeño. No se borra nada. El significado de `outcome` en el resultado está en la tabla de «Primer dry run». La comprobación justo antes del borrado evita que, entre el cotejo inmediatamente posterior a la copia (`VERIFIED`) y el borrado (incluida la espera de la aprobación), la copia desaparezca o sea sustituida y se borre solo el archivo del volumen.

El estado del ledger avanza por `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED` y `RESTORE_VERIFIED`, y las salidas intermedias son `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH` y `RESTORED_IN_BUCKET`. Solo se puede borrar lo que está en `APPROVED` (si definió `SecondCopyBucketName`, solo tras terminar el cotejo de la segunda copia).

Un `runId` ya usado es un error de entrada. Es igual cuando otra ejecución acaba de empezar con el mismo `runId` y el ledger todavía no tiene ningún elemento (`already used by another execution`). Tampoco se puede volver a usar el `runId` de una ejecución que falló antes de terminar el listado, así que use un `runId` nuevo. Solo para continuar una ejecución interrumpida se añade `"resume": true` al mismo `runId` ([Recuperación de un borrado interrumpido](#recuperación-de-un-borrado-interrumpido)). Un `runId` con una terminación que coincide con las claves bajo `manifests/` también es un error de entrada (la lista de terminaciones está en la fila `runId` de las [Entradas de inicio](#archivado-máquina-de-estados-archive)).

Como el `runId` forma parte de la clave del bucket de archivado, un dry run, una ejecución de producción y un nuevo archivado tras modificar los archivos no se sobrescriben entre sí. Sin versionado, sobrescribir equivale a borrar el objeto anterior, y en clases con período mínimo de almacenamiento puede generarse el cargo por borrado anticipado. Una ejecución que se detuvo a mitad de la copia (elementos que quedaron en `SELECTED`, `RECORDED` o `COPIED`) no se puede continuar con `resume`. Si vuelve a seleccionar con un `runId` nuevo, las copias del `runId` antiguo permanecen en el bucket de archivado aunque el ledger no esté en `VERIFIED`. En clases con período mínimo de almacenamiento están sujetas al cargo por borrado anticipado, así que coteje las copias antiguas con los elementos del ledger antes de que una identidad con permiso las borre.

Qué se deja fuera de la selección:

| Condición | Valor predeterminado | Motivo |
|---|---|---|
| Mayor de 50 GiB | Se deja fuera y se registra `SKIPPED_TOO_LARGE` en el ledger. Con `allowOversize: true` se puede incluir | La página oficial ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), consultada el 2026-11-26) dice "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". La restauración escribe en el Access Point, así que los archivos mayores no se copian al Access Point. Se solicita la recuperación de S3 Glacier, se registra `RESTORED_IN_BUCKET` en el ledger y el usuario los descarga directamente desde la clave del bucket |
| Menor que `MinFileSizeBytes` | 131.072 bytes (128 KiB). Se puede cambiar con la entrada `minSizeBytes` | Según la [Comparación de clases de almacenamiento de Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (consultada el 2026-11-26), Standard-IA y Glacier Instant Retrieval facturan cada objeto como mínimo como 128 KB, y Glacier Flexible Retrieval y Deep Archive añaden por objeto 40 KB de metadatos (32 KB al precio de esa clase y 8 KB al precio de Standard). En archivos pequeños, esa parte es mayor que los datos |
| `ExcludePatterns` (glob), `ExcludePrefixes` | `ExcludePatterns` tiene el valor predeterminado de la tabla de «Seleccionar los parámetros» y `ExcludePrefixes` está vacío | Los valores de la pila se aplican siempre, y las entradas `excludePatterns` y `excludePrefixes` solo pueden añadir. Ponga aquí los prefijos sujetos a conservación (retención legal) |

Excluya siempre los archivos de datos de tablas en formato Iceberg, Delta o Hive, los archivos de bases de datos en uso y las imágenes de disco de VM (`*.vmdk`, `*.vhd`, `*.qcow2` y similares). Este patrón mueve los archivos uno a uno y no conoce los metadatos de las tablas ni los procesos que tienen un archivo abierto. Ordene las tablas con las funciones de la propia tabla (separar particiones, caducar snapshots) y después incluya como destino solo las rutas ya separadas. Si algo está sujeto a conservación lo juzga el área jurídica del usuario; este patrón no la sustituye.

El valor predeterminado de `ExcludePatterns` es un punto de partida que enumera tipos de archivo en los que es fácil que ocurra un accidente; no es una lista completa. Las imágenes de disco de VM (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) las mantiene abiertas y las sigue escribiendo la VM, así que moverlas una a una produce una copia dañada. Los archivos de datos y registros de bases de datos (`*.mdf`, `*.ndf`, `*.ldf` de SQL Server, `*.ibd` de MySQL InnoDB, `*.dbf` de Oracle) los abre y los escribe la base de datos. Los directorios de metadatos tabulares (`_delta_log/` de Delta, `.hoodie/` de Hudi, `metadata/` de Iceberg) contienen la lista de archivos de datos; si mueve solo los archivos de datos, la tabla queda dañada. La coincidencia distingue mayúsculas de minúsculas (`*.VMDK` no coincide). También se excluyen los directorios llamados `metadata/` que no son de Iceberg. Los archivos de datos de tablas como `*.parquet` no están en el valor predeterminado. Añada patrones de exclusión para su entorno. Solo puede dejarlo vacío si el volumen no tiene ningún archivo de este tipo.

### Restauración

La entrada es `runId` y exactamente uno de `keys` o `prefix`. Puede indicar `tier` (`Bulk` por defecto) y `days` (7 por defecto).
1. Seleccionar en el ledger los archivos con `DELETED`. También se seleccionan los archivos con `DELETING` y `CHANGED` si hay una copia en el bucket de archivado (para poder restaurar los elementos que dejó un borrado interrumpido)
2. Si en el Access Point ya existe la misma clave, queda como `EXISTS` y no se sobrescribe. El elemento del ledger sigue en `DELETED` y recibe `restoreRunId`, `restoreOutcome=EXISTS` y `restoreNote` (que indica que el Access Point ya tenía el archivo y no se escribió nada). El cambio que escribe este registro en el ledger solo se ha comprobado con pruebas unitarias, no en un entorno real (en la comprobación real del 2026-12-08, el resultado `EXISTS` solo estaba en la salida de la ejecución y el ledger seguía en `DELETED`). Aunque mire el `status` del ledger, el archivo que ya está en el volumen no es necesariamente igual al original. Si hace falta, compare el SHA-256 de ese archivo con el de la copia del bucket de archivado. Esta comprobación se hace 2 veces. La primera, antes de la solicitud de recuperación; la segunda, justo después de terminar la espera de la recuperación de S3 Glacier y justo antes de copiar. En los archivos de más de 5 GiB se comprueba otra vez justo antes de que la tarea de Fargate empiece a escribir; si existe, no escribe y registra el elemento como fallo (aparece en `failed` del resultado). La ventana entre la comprobación y la escritura está en «Restricciones y puntos sin comprobar»
3. Para los objetos de S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive, solicitar `RestoreObject` (no hace falta en S3 Glacier Instant Retrieval)
4. La espera de la finalización es por sondeo (cada `RestorePollMinutes` se lee la cabecera `Restore` de `HeadObject`, y se corta en `RestoreMaxWaitHours`). No se usa `Object Restore Completed` de EventBridge. La notificación de EventBridge del bucket está activada, de modo que se puede cambiar más adelante
5. Copiar del bucket al Access Point con `CopyObject` (por encima de 5 GiB, con Fargate). El ledger queda en `RESTORED`
6. Volver a leer el archivo restaurado desde el Access Point, calcular el hash y compararlo con el SHA-256, el CRC64NVME y el tamaño del ledger (por encima de 5 GiB, con Fargate). Si coincide, `RESTORE_VERIFIED`; si no, `RESTORE_MISMATCH`
7. Escribir el script para volver a fijar los atributos, `manifests/<runId>-reapply.sh`, y el resultado de esta restauración, `manifests/<runId>-restore-<restoreRunId>-result.json`. El script es solo para los archivos con `RESTORE_VERIFIED`. El archivo de resultado tiene el mismo contenido que `reapply` de la salida de la ejecución (`outcome`, `files`, `restoreMismatch`, `restoredNotVerified`, `restoredInBucketOnly`, `failed`) más `runId`, `restoreRunId`, `resultKey` y otros. El cambio que escribe el archivo de resultado solo se ha comprobado con pruebas unitarias, no en un entorno real. En las 2 restauraciones reales del 2026-12-08 no se escribió, y el resultado estaba solo en la salida de la ejecución (`reapply.outcome`, `reapply.failed`)

Si la copia del bucket de archivado ha desaparecido, el resultado del elemento es `FAILED` y el ledger recibe `restoreOutcome=FAILED` y `restoreError` (`status` sigue en `DELETED` y no se escribe nada en el volumen). `restoreError` es una cadena JSON con el error del AWS SDK (`S3.NoSuchKeyException`) tal cual, y no un texto explicativo legible. Aparece en `failed` del resultado y `outcome` es `COMPLETED_WITH_ERRORS` (2026-12-08, 1 vez. En un bucket con `EnableArchiveVersioning=false`, se restauró con `Expedited` después de ejecutar `DeleteObject` sobre la copia).

Los archivos de más de 50 GiB (el límite de subida del Access Point) solicitan la recuperación de S3 Glacier y, cuando esta termina, no se copian al Access Point. El ledger queda en `RESTORED_IN_BUCKET` y el motivo queda en `restoreNote` del ledger. El archivo restaurado está en `archiveKey` del bucket de archivado, así que descárguelo con `aws s3 cp s3://<bucket de archivado>/<archiveKey> <destino>` (la copia temporal desaparece al cabo de los días indicados en `days`).

El `outcome` del resultado de la restauración (el resultado que escribe la ejecución de restauración, como `manifests/<runId>-restore-<restoreRunId>-result.json`) es `COMPLETED_WITH_ERRORS` si se da alguno de estos 4 casos, y `COMPLETED` si no se da ninguno.

- Elementos con `RESTORE_MISMATCH`
- Elementos que se quedaron en `RESTORED` sin cotejar
- Elementos fallidos o elementos cuya espera de la recuperación superó `RestoreMaxWaitHours` (`failed` del resultado)
- Elementos que solo se restauraron en el bucket de archivado (`restoredInBucketOnly` del resultado; incluye el bucket, `archiveKey` y `s3Uri`)

La restauración de un archivo de más de 50 GiB se comprobó una vez en AWS (2026-12-06, ap-northeast-1, archivo de 51 GiB, `Standard`). La restauración de un objeto ya recuperado terminó en menos de 1 minuto con `RESTORED_IN_BUCKET`, y el resultado fue `COMPLETED_WITH_ERRORS` con la URI de S3 en `restoredInBucketOnly`. Copiar desde esa URI con `aws s3 cp` al volumen NFS tardó 420 segundos, y el SHA-256 coincidió con el del archivo original.

El archivo restaurado tenía propietario 0:1, modo 644 y, como hora de modificación, el momento de la restauración (comprobación del entorno en el «Registro de mediciones»). Los valores originales no se recuperan con `CopyObject`.

`RESTORE_MISMATCH` es un elemento cuyo archivo restaurado en el Access Point no coincidió con los valores del ledger. De forma predeterminada, la restauración no lo selecciona. Si se seleccionara tal cual, quedaría como `EXISTS`, porque en el Access Point ya hay un archivo con la misma clave. Para repetirlo, ponga `"retryMismatched": true` (booleano JSON) en la entrada de la restauración. Con esa indicación solo se afectan los elementos que en el ledger de ese `runId` están ahora en `RESTORE_MISMATCH`, y el archivo discrepante del Access Point se sobrescribe con la copia del bucket de archivado. Los elementos con otros estados no sobrescriben un archivo existente ni con esa indicación. Tras sobrescribir, se vuelve a leer como hasta ahora y el elemento pasa a `RESTORE_VERIFIED` o `RESTORE_MISMATCH`.

Esperas de la restauración por nivel (S3 Glacier Flexible Retrieval, 2 archivos de 256 KiB, `MapConcurrency=1`): con `Standard`, el primer archivo volvió 3 horas 10 minutos después de la solicitud y el segundo a las 6 horas 17 minutos. Con `Bulk`, el primer archivo volvió 5 horas 28 minutos después de la solicitud y el segundo a las 10 horas 54 minutos. La máquina de estados de la restauración solicita la recuperación de cada archivo y espera su finalización dentro del Map con `MaxConcurrency` = `MapConcurrency`. Con el valor predeterminado 1, la solicitud de recuperación del segundo archivo se envía cuando ya ha vuelto el primero, así que una ejecución de N archivos tarda aproximadamente N veces el tiempo de recuperación. Si restaura con un nivel de espera larga, suba `MapConcurrency`. Este valor también fija el paralelismo de la copia en el archivado ([Cómo decidir la concurrencia](#cómo-decidir-la-concurrencia)). La restricción del intervalo de espera está en [Intervalo de espera de la restauración](#intervalo-de-espera-de-la-restauración). La restauración `Standard` (`GLACIER`) de un único archivo de 51 GiB (54.760.833.024 B) terminó unas 3 horas 5 minutos después de la solicitud (1 medición). En S3 Glacier Deep Archive `Standard`, al restaurar 2 archivos de 256 KiB con `MapConcurrency=4` (1 medición), el primero volvió unas 8 horas 21 minutos después de la solicitud y el segundo 5 minutos después (intervalo de sondeo `RestorePollMinutes=5`), y ambos quedaron en `RESTORE_VERIFIED`. Como `MapConcurrency` es 4, las dos solicitudes de recuperación se enviaron juntas al empezar y los archivos no se esperaron entre sí.

### Ingesta

![Diagrama de arquitectura. AWS Step Functions solicita una aprobación, recupera primero los objetos del bucket de S3 de origen si están en S3 Glacier, los copia al volumen a través de S3 Access Points y los vuelve a leer. No sobrescribe las claves que ya existen.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket@2x.png)

[Versión con fondo oscuro](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/12ba10ff95a062bda3ec88981a0a73da7b2b1488/docs/_assets/images/png/ingest-from-bucket-dark@2x.png)

Es la dirección en la que se copian objetos de un bucket al volumen de FSx for ONTAP a través del Access Point. Es la inversa del archivado y no borra ni los objetos del bucket de origen ni los archivos del Access Point. A diferencia del archivado, no hay patrones de exclusión. Si indica en `prefix` un directorio de datos tabulares (Iceberg, Delta, Hudi), los archivos de datos y de metadatos se copian uno a uno (hasta 1.000 por ejecución), por lo que la tabla puede quedar copiada solo en parte. No incluya directorios de tablas en la ingesta. Los objetos que se copian no se eligen del ledger, sino del listado del bucket de origen (`prefix`) o de las claves indicadas (`keys`). Es una máquina de estados distinta de las del archivado y la restauración (salida de la pila `IngestStateMachineArn`), y solo se crea si, al desplegar, pone el nombre del bucket de origen en el parámetro `IngestSourceBucketName`. La entrada `sourceBucket` debe ser igual a ese único bucket, y IAM también limita el permiso a leer ese bucket. Si indica el bucket de archivado como origen, la máquina de estados lo rechaza.

| Entrada | Obligatoria | Valor predeterminado | Contenido |
|---|---|---|---|
| `runId` | Obligatoria | | La clave de clasificación del ledger. Un `runId` ya usado es un error de entrada |
| `sourceBucket` | Obligatoria | | El mismo bucket que `IngestSourceBucketName` |
| `prefix` o `keys` | Exactamente una de las dos | | El prefijo para listar el bucket de origen o una matriz de claves. Se descartan las claves que terminan en `/` (marcadores de carpeta) |
| `targetPrefix` | Opcional | Vacío | El destino en el Access Point. La clave es `<targetPrefix><clave original>` (`prefix` no se recorta). En un volumen de estilo NTFS, fije primero en este directorio de destino una ACL que incluya al usuario del Access Point ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)) |
| `tier`, `days` | Opcionales | `Bulk`, 7 | La recuperación de S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive. Igual que en la restauración |
| `requireApproval` | Opcional | `true` | Booleano JSON. La cadena `"false"` es un error de entrada |
| `requestedBy` | Obligatorio con aprobación y `RequireSeparateApprover=true` | | El ARN de la identidad que inicia (declarado) |
| `maxFiles` | Opcional | 100 | El límite de una ejecución. Máximo 1.000. Es un valor distinto de `maxFiles` del archivado (1.000 por defecto, máximo 100.000) |

El valor predeterminado de `requireApproval` es `true`. Si lo omite, la ejecución escribe la lista en `manifests/<runId>.json`, espera la aprobación de una persona y no copia nada antes de la aprobación. Para omitir la aprobación, pase `"requireApproval": false` como booleano JSON.

1. Listar el bucket de origen (con `HeadObject` para `keys`) y registrar en el ledger, para cada archivo, el tamaño, el ETag, la clase de almacenamiento, la suma de comprobación completa y los metadatos `file-owner`, `file-group`, `file-permissions` y `file-mtime` como `INGEST_LISTED`. A los elementos se les añade `direction: INGEST`
2. Con `requireApproval: true`, se solicita la aprobación con la misma función `approval`, el mismo token de tarea y la misma notificación de SNS que en el archivado. La vigencia de la aprobación es `ApprovalValidityHours` y la firma es `ApprovalSigning`, ambos con los mismos parámetros de la pila que el archivado (no hay valores solo para la ingesta). Con `ApprovalSigning=true`, cada archivo de la ingesta pasa, antes de copiarse, la misma verificación que la función `delete` (que el registro de firma cubra el elemento del ledger). Un archivo que no coincide no se copia y el resultado de su elemento es `outcome: NOT_APPROVED`, `reason: APPROVAL_SIGNATURE_INVALID` (`status` es `approval signature invalid`). Este motivo queda en la salida del elemento de Step Functions y en `notCopied` del archivo de resultado. El elemento del ledger sigue en `INGEST_APPROVED` y no recibe ningún atributo de motivo (solo la caducidad de la aprobación escribe `notCopiedReason` en el ledger). Se comprobó 1 vez el 2026-12-08, reescribiendo `size` en el ledger después de la aprobación. Una aprobación de la misma identidad que inició es `APPROVAL_REFUSED`. Los elementos aprobados pasan a `INGEST_APPROVED`. Si se rechaza la aprobación o se agota el tiempo, termina con `REJECTED_OR_TIMED_OUT` y no se copia nada. Con `false`, pasa directamente al paso 3 sin esperar
3. Para cada archivo, si hay aprobación, comprobar que el elemento lo puso en `INGEST_APPROVED` la ejecución actual y que la aprobación está dentro de su período de vigencia. Si en el Access Point ya existe la misma clave, se registra `EXISTS` y no se sobrescribe. En los archivos con espera de la recuperación de S3 Glacier, esos dos puntos se vuelven a comprobar tras la espera, antes de copiar. Si la espera de la recuperación supera `ApprovalValidityHours`, la aprobación caduca y el archivo no se copia (`NOT_APPROVED`). En los archivos de más de 5 GiB, justo antes de que la tarea de Fargate empiece a escribir, se vuelve a comprobar si existe la misma clave; si existe, no escribe y pone el elemento en `FAILED`
4. Para los objetos de S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive, solicitar `RestoreObject` y comprobar la finalización cada `RestorePollMinutes` (igual que en la restauración)
5. Los objetos de más de 50 GiB no se copian al Access Point, sino que se registran como `RESTORED_IN_BUCKET` (quedan `restoreNote` y `s3Uri`). El usuario los copia desde el bucket con `aws s3 cp s3://<bucket de origen>/<clave> <punto de montaje NFS>`
6. Si el objeto de origen tiene una suma de comprobación completa (CRC64NVME, o SHA-256 de una sola parte), ese valor es el valor esperado. Si no la tiene (el SHA-256 de varias partes es una composición de valores parciales y no se puede comparar con el valor completo), la función `ingest` lee el origen antes de copiar y calcula SHA-256 y CRC64NVME
7. Copiar al Access Point con `CopyObject`. El ETag del listado se pasa como `CopySourceIfMatch`, así que falla si el origen cambia después del listado. Lo que supera 5 GiB lo copia Fargate por partes. El ledger queda en `INGESTED`
8. Volver a leer desde el Access Point, calcular SHA-256 y CRC64NVME y compararlos con el valor esperado y el tamaño. Si coinciden, `INGEST_VERIFIED`; si no, `INGEST_MISMATCH`. Lo que supera 5 GiB lo vuelve a leer Fargate

Al final de la ejecución se escribe `manifests/<runId>-result.json`, se emiten métricas EMF (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestFailed`, `IngestNotCopied`, `IngestBytesCopied`), se envía una notificación y se borran los tokens de tarea que queden. `outcome` es `COMPLETED` si todos los elementos están en `INGEST_VERIFIED` o `EXISTS`, y `COMPLETED_WITH_ERRORS` si queda algo distinto. Los archivos con `INGEST_MISMATCH` permanecen en el Access Point. Esta dirección no borra nada, así que decida si los elimina según el resultado.

Los elementos de la ingesta no se mezclan con los del archivado. A los elementos se les añade `direction: INGEST`, los nombres de estado (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`) no se solapan y nunca pasan a `APPROVED`, de modo que la función `delete` nunca los selecciona. Por precaución, la función `delete` rechaza con `NOT_APPROVED` los elementos con `direction` igual a `INGEST`, y la selección de la restauración también los excluye.

Si ingiere con una recuperación de S3 Glacier `Standard` o más lenta, decida la relación entre la espera de la restauración y la vigencia de la aprobación. Con `Standard` de S3 Glacier Flexible Retrieval se ingirieron 5 objetos de 256 KiB con `MapConcurrency=5` y `RestorePollMinutes=30`. Las 5 solicitudes de restauración salieron en 2 segundos, y desde la solicitud hasta terminar la restauración pasaron de 3 horas 1 minuto a 3 horas 11 minutos (2026-12-09, ap-northeast-1, 1 vez en cada una de 2 pilas. AWS indica de 3 a 5 horas). La ejecución se da cuenta de que ha terminado en la comprobación cada 30 minutos, así que tardó como máximo 28 minutos 34 segundos tras terminar la restauración. Desde la aprobación hasta el final de la ejecución pasaron 3 horas 30 minutos 26 segundos. Los mismos 5 archivos, con `ApprovalValidityHours=1`, no se copiaron en 5/5 por `APPROVAL_EXPIRED` (`COMPLETED_WITH_ERRORS`), y con 24 fueron 5/5 `INGEST_VERIFIED` (`COMPLETED`). Con 1, aunque la restauración había terminado, la nueva comprobación llegó 3 horas 30 minutos después de la aprobación, fuera de la vigencia. El cargo de la restauración ya está pagado también cuando caduca. Ponga `ApprovalValidityHours` más largo que la duración de la restauración más el retraso de `RestorePollMinutes` (el máximo hasta darse cuenta de que terminó). Con `MapConcurrency=1`, la solicitud de restauración del siguiente archivo sale después de que termine la ejecución del anterior, así que la espera se acumula con el número de archivos. Una secuencia de 5 archivos tardó 17 horas 31 minutos 14 segundos en total con `Standard` de S3 Glacier Flexible Retrieval, `MapConcurrency=1` y `ApprovalValidityHours=24` (2026-12-10, 1 ejecución). Las ejecuciones hijas se ejecutaron una a una, de unas 3 horas 30 minutos cada una, lo que concuerda con 5 × 3,5 horas = 17 horas 30 minutos. Con S3 Glacier Deep Archive, `MapConcurrency=5` y `ApprovalValidityHours=72`, `Standard` tardó 8 horas 30 minutos 35 segundos y `Bulk` 36 horas 31 minutos 36 segundos, con 5/5 `INGEST_VERIFIED` (1 ejecución cada una; las restauraciones terminaron entre 8 horas 10 minutos y 8 horas 25 minutos después de la solicitud con `Standard` y entre 36 horas 1 minuto y 36 horas 31 minutos con `Bulk`, dentro de las cifras de AWS de 12 horas y 48 horas). La fórmula de estimación es (número de archivos ÷ `MapConcurrency`, redondeado hacia arriba) × (duración de la restauración + `RestorePollMinutes`). Los valores son 1 observación por configuración en un único entorno, y no una regla general. La copia tras una restauración `Expedited` funcionó (2026-12-08, 1 vez).

Si el objeto de origen tiene metadatos POSIX (`file-owner`, `file-group`, `file-permissions`, `file-mtime`; el formato está en las guías de [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) y de [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html)), para los archivos con `INGEST_VERIFIED` la ejecución escribe un `manifests/<runId>-reapply.sh` con la misma forma que el de la restauración. El uso es el mismo que en «Volver a fijar los atributos». Del modo solo se usan los 9 bits inferiores y no se heredan setuid y similares. Sin metadatos, el propietario es el usuario del sistema de archivos del Access Point (en este entorno, 0:1, modo 644 y hora de modificación igual a la hora de la copia).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```

### Cómo elegir entre métodos de ingesta

| Situación | Medio adecuado | Condiciones del medio |
|---|---|---|
| Una sola vez, hasta 1.000 archivos, y se quiere conservar la aprobación y el cotejo | La ingesta de este patrón | Solo un bucket de origen por pila. Si la clave ya existe, queda como `EXISTS` y no se sobrescribe. Si el objeto de origen se actualiza después, no se refleja en ejecuciones posteriores (no se usa para una sincronización continua). La duración de una ejecución de 1.000 objetos de 1 KiB (S3 Standard, `ApprovalSigning=true`, con una espera de aprobación de 13 segundos incluida) fue de 37 minutos 46 segundos con `MapConcurrency=1` y de 10 minutos 7 segundos con 4 (2026-12-08, 1 medición de cada una. En un volumen de estilo NTFS (servidor CIFS de grupo de trabajo, Access Point WINDOWS, ACE explícito en el directorio padre), los mismos 1.000 objetos de 1 KiB con `MapConcurrency=4` se ingirieron en 10 minutos 2 segundos (2026-12-09, 1 vez). Es otro sistema de archivos que el de la medición de estilo UNIX, así que la diferencia no se interpreta como una diferencia de velocidad. No se midió con otros tamaños de objeto ni con restauración. En el lado del archivado, 1.000 archivos de 256 KiB con `MapConcurrency=1` tardaron 69 minutos 10 segundos) |
| Se quieren aplicar ACL de NTFS y la auditoría de ONTAP a los archivos ingeridos (volumen de estilo NTFS) | La ingesta de este patrón. Fije primero una ACL en el directorio padre de destino | Los permisos y los metadatos de los objetos de origen no se trasladan. El procedimiento y los resultados medidos están en [Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos) |
| Se quiere que el propietario de los archivos ingeridos sea un usuario UNIX de LDAP y auditar con ACE de auditoría NFSv4 (volumen de estilo UNIX). Se quiere que quien llama sea una identidad OIDC | La ingesta de este patrón. El usuario del sistema de archivos del Access Point es un nombre de LDAP, y quien llama se restringe con un rol de IAM | Hacen falta la configuración de LDAP y del ns-switch. La identidad de quien llama no aparece ni como propietario del archivo ni en la auditoría de ONTAP. El procedimiento y los resultados medidos están en los apartados de LDAP, OIDC y NFSv4 de [Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos) |
| Se quiere ingerir desde S3 Glacier y esperar la restauración (S3 Glacier Deep Archive, S3 Glacier Flexible Retrieval) | La ingesta de este patrón. Ponga la vigencia de la aprobación por encima de su estimación de la espera de la restauración | La espera de la restauración cuenta en la vigencia de la aprobación. Con `MapConcurrency=1`, las esperas se suman por archivo. Los valores medidos y la fórmula de estimación están en [Ingesta](#ingesta) y [Resultados de las comprobaciones adicionales](#resultados-de-las-comprobaciones-adicionales) |
| El bucket de origen está cifrado con SSE-KMS | La ingesta de este patrón. Después del despliegue, añada `kms:Decrypt` sobre esa clave tanto a `IngestFunctionRole` como a `IngestStateMachineRole` | La plantilla no añade `kms:Decrypt`. Sin él, todos los archivos fallan en la etapa `HashSource`, y añadirlo solo a `IngestFunctionRole` traslada el fallo a la etapa `IngestCopy` (2026-12-10, 3 archivos cada vez; [Resultados de las comprobaciones adicionales](#resultados-de-las-comprobaciones-adicionales)) |
| Sincronización continua, migración de más de 1.000 archivos o traspaso completo de metadatos (incluidas ACL) | Servicios de AWS de migración y replicación, o funciones de ONTAP | Compruebe en la documentación de cada uno la compatibilidad con S3 Access Points de FSx for ONTAP y los metadatos que se pueden traspasar antes de elegir |
| Basta con hacerlo a mano, pocos archivos | Copiar directamente con `aws s3 cp` o similar | El cotejo y el registro de aprobación los conserva usted |

### Aplicar permisos y auditoría a los archivos ingeridos

Cuando se ingieren objetos desde un bucket, pasan a ser archivos del volumen y quedan sujetos a las ACL de NTFS (en un volumen de estilo UNIX, al modo y a la ACL de NFSv4) y a la auditoría de ONTAP. Este apartado describe cómo fijar los permisos y la auditoría para una ingesta, los resultados esperados, cómo interpretar los fallos y las pautas de diseño. Cubre dos casos. Los volúmenes con estilo de seguridad NTFS y los Access Points cuyo usuario del sistema de archivos es WINDOWS están en los apartados desde «Pasos para fijar las ACL y la auditoría». Los volúmenes con estilo de seguridad UNIX y los Access Points cuyo usuario del sistema de archivos es UNIX están en los apartados de LDAP, OIDC y ACE de auditoría NFSv4. Este apartado son pautas técnicas de diseño y no juzga el cumplimiento de leyes ni normativa.

#### Requisitos que la ingesta puede cubrir y medios adecuados

La fecha de comprobación es 2026-12-09. La columna de la derecha indica las condiciones en las que otra opción encaja con el mismo requisito. No clasifica las opciones por rango.

| Requisito | Qué cubre la ingesta de este patrón | Condiciones en las que encaja otro medio |
|---|---|---|
| Limitar por departamento quién puede ver los archivos ingeridos | Los archivos ingeridos heredan la ACL de NTFS que usted fija de antemano en el directorio de destino. | Se quiere fijar un permiso distinto por objeto solo con la API de S3. La tabla de compatibilidad de los S3 Access Points para FSx for ONTAP indica `PutObjectAcl` como «Not supported» ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). Para esa necesidad encajan las políticas de bucket de S3 o las etiquetas. |
| Dar a los usuarios de SMB (Windows) los datos del bucket por grupo de AD | En una SVM unida a AD, se pone el grupo de AD en la ACL del directorio padre. | Se necesita una migración de más de 1.000 archivos o una sincronización continua. Al copiar de S3 a una ubicación SMB, AWS DataSync fija como propietario al usuario indicado y hereda los permisos del directorio padre de destino ([Understanding how DataSync handles file and object metadata](https://docs.aws.amazon.com/datasync/latest/userguide/metadata-copied.html)). |
| Dejar constancia en el registro de auditoría del lado de los archivos de quién abrió qué archivo y cuándo | Bajo un directorio padre con SACL, la creación y la lectura de los archivos ingeridos aparecen en la auditoría de ONTAP. | Se quiere filtrar por el principal de IAM que llama o por la dirección IP. La auditoría de ONTAP no muestra ninguno de los dos, y para eso encajan los eventos de datos de CloudTrail. |
| Proteger los datos ingeridos con snapshots, SnapMirror, copias de seguridad o Autonomous Ransomware Protection (ARP) | Son funciones del volumen, y la ingesta no cambia su configuración. Las mediciones de este apartado no las configuraron. | Basta con la protección del lado del bucket (versionado, replicación, ciclo de vida). Son funciones del bucket. |
| Ingerir una sola vez los datos antiguos de un bucket en el volumen | Se ingiere desde un bucket, con listado, aprobación y registro de cotejo. | Se necesita una sincronización continua, una migración de más de 1.000 archivos o el traspaso completo de los metadatos. Véase la fila «Sincronización continua» de la tabla de «Cómo elegir entre métodos de ingesta». |
| Leer el bucket como fuente de verdad, como archivos NFS o SMB | No se aplica. La ingesta hace una copia, así que los datos están en 2 sitios, el bucket y el volumen. | Amazon S3 Files guarda el propietario y los permisos POSIX en los metadatos definidos por el usuario de los objetos ([POSIX permissions in S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html)). El S3 File Gateway de AWS Storage Gateway guarda ACL de SMB de hasta 10 entradas y no trata las SACL ([Using Windows ACLs to limit SMB file share access](https://docs.aws.amazon.com/filegateway/latest/files3/smb-acl.html)). |

#### Requisitos previos de este apartado

- Los pasos de NTFS suponen que el volumen tiene el estilo de seguridad NTFS y que el usuario del sistema de archivos del Access Point es WINDOWS. En un volumen de estilo UNIX, los permisos de un usuario UNIX los deciden los bits de modo o una ACL de NFSv4 ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html)). El procedimiento y las mediciones del estilo UNIX están en los apartados de LDAP, OIDC y ACE de auditoría NFSv4
- El servidor CIFS de la SVM es un servidor de grupo de trabajo o está unido a AD. La tabla siguiente indica las diferencias.
- Dispone de un cliente Windows para fijar las ACL por SMB y comprobar lo permitido y lo denegado. En las mediciones se manejó una instancia de Windows Server 2022 (t3.large) mediante una sesión de SSM.
- Dispone de un lugar que alcance el endpoint de administración de ONTAP por HTTPS (dentro de la VPC del sistema de archivos) y de las credenciales del administrador del sistema de archivos. Con ellas se configura la auditoría y se leen las ACL. Este trabajo es independiente del `OntapSecretArn` de la pila, y no es un motivo para poner credenciales de administrador en el secreto de la pila.

| Punto | Servidor CIFS de grupo de trabajo (usuarios locales) | SVM unida a AD (usuarios de dominio) |
|---|---|---|
| Cómo se escribe el usuario WINDOWS del Access Point | `<nombre del servidor CIFS>\<nombre de usuario>` | `<dominio>\<nombre de usuario>` |
| Propietario que se muestra para un archivo ingerido | `<nombre del servidor CIFS>\<nombre de usuario>`; el grupo es `<nombre del servidor CIFS>\None`. | `<dominio>\<nombre de usuario>`; el grupo es `Domain Users`. |
| Añadir un usuario o un grupo a una ACL | `icacls /grant` y `Set-Acl` en el cliente Windows fallaron con un error de traducción en las 5 variantes. Pasar una SID directamente a `SetAccessControl` de .NET funcionó. | `icacls` funcionó con el nombre de un grupo de dominio. |
| Permisos por departamento | Solo se midió el caso en que cada usuario local figura uno por uno en la ACL. No se midieron los grupos locales. | Se pusieron grupos de AD (GrpA y GrpB en las mediciones) en la ACL. |
| `SubjectUserName` en la auditoría de ONTAP (ruta S3) | `Not Present` (solo SID) | `Not Present` (solo SID) |
| `SubjectUserName` en la auditoría de ONTAP (ruta SMB) | Resuelto | Resuelto |
| Alcance del controlador de dominio | No hace falta | Hace falta. Si no se alcanza el controlador de dominio, las operaciones fallan con `InvalidBucketState` (n.º 8 de [Requisitos para el despliegue y la operación](#requisitos-para-el-despliegue-y-la-operación)). |

#### Pasos para fijar las ACL y la auditoría

Estos son los comandos que se usaron en las mediciones. Sustituya cada `<...>` por un valor de su entorno, y sustituya el dominio de ejemplo `EXAMPLE` y el nombre de la SVM por los suyos.

1. Cree un Access Point cuyo usuario sea un usuario WINDOWS (omita este paso si ya tiene uno para la ingesta). El usuario del sistema de archivos no se puede cambiar tras la creación. En el mismo volumen se pudo crear un segundo Access Point.

   ```bash
   echo '{"VolumeId": "<ID fsvol>", "FileSystemIdentity": {"Type": "WINDOWS", "WindowsUser": {"Name": "EXAMPLE\\<nombre de usuario>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <nombre del Access Point> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <nombre del Access Point> --query 'S3AccessPointAttachments[0].[Lifecycle,S3AccessPoint.Alias]'
   ```

   Cuando `Lifecycle` sea `AVAILABLE`, use el alias como `AccessPointAlias`.

2. Cree por SMB el directorio padre de destino y fije primero su ACL. **Ponga en esta ACL al usuario del Access Point (o a un grupo que lo contenga).** Si no lo hace, la ingesta falla con `AccessDenied` y no crea nada.

   En una SVM unida a AD, pase el nombre del grupo a `icacls`. Ponga también en la ACL al usuario con el que administra. Si no, ese usuario ya no puede listar el contenido del directorio padre.

   ```powershell
   net use \\<nombre DNS de la SVM>\<nombre del recurso compartido> * /user:EXAMPLE\<usuario de administración>
   mkdir \\<nombre DNS de la SVM>\<nombre del recurso compartido>\<directorio padre>
   icacls \\<nombre DNS de la SVM>\<nombre del recurso compartido>\<directorio padre> /inheritance:r /grant:r "EXAMPLE\GrpA:(OI)(CI)M" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
   ```

   En un servidor de grupo de trabajo, `icacls` y `Set-Acl` fallaron con un error de traducción para el usuario local. Por eso se escribió solo la DACL a partir de SID en Windows PowerShell 5.1. Lea la SID del usuario local con el endpoint de ONTAP REST `/api/protocols/cifs/local-users`. Detenga la herencia con `SetAccessRuleProtection` y añada los ACE inmediatamente después.

   ```powershell
   $di  = New-Object System.IO.DirectoryInfo '\\<nombre DNS de la SVM>\<nombre del recurso compartido>\<directorio padre>'
   $sec = $di.GetAccessControl([System.Security.AccessControl.AccessControlSections]::Access)
   $sec.SetAccessRuleProtection($true, $false)
   foreach ($r in @($sec.Access)) { [void]$sec.RemoveAccessRuleSpecific($r) }
   foreach ($g in @(@('<SID del usuario del Access Point>', 'Modify'), @('S-1-5-32-544', 'FullControl'))) {
     $sid = New-Object System.Security.Principal.SecurityIdentifier($g[0])
     $sec.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($sid, $g[1], 'ContainerInherit,ObjectInherit', 'None', 'Allow')))
   }
   $di.SetAccessControl($sec)
   ```

3. Ingiera los objetos. Tanto si llama a `CopyObject` directamente como si pasa `targetPrefix` a la máquina de estados `ingest`, la clave de destino debe empezar por `<directorio padre>/`.

   ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <directorio padre>/<clave> --copy-source <bucket de origen>/<clave>
   ```

   Con la máquina de estados, ponga `"targetPrefix": "<directorio padre>/"` en la entrada. El destino es `<targetPrefix><clave original>`.

4. Compruebe por SMB si un usuario permitido y un usuario no permitido pueden abrir el mismo archivo. **Cree las 2 conexiones con nombres de servidor distintos.** Si cambia solo las credenciales con el mismo nombre de servidor, la conexión nueva reutiliza la anterior. Después de cada conexión, compruebe el código de salida.

   ```powershell
   net use * /delete /y
   net use \\<nombre DNS de la SVM>\<nombre del recurso compartido> * /user:EXAMPLE\<usuario permitido>
   net use \\<dirección IP de la SVM>\<nombre del recurso compartido> * /user:EXAMPLE\<usuario no permitido>
   Get-Content \\<nombre DNS de la SVM>\<nombre del recurso compartido>\<directorio padre>\<clave>
   Get-Content \\<dirección IP de la SVM>\<nombre del recurso compartido>\<directorio padre>\<clave>
   ```

5. Active la auditoría de ONTAP y fije una SACL en el directorio padre. Guarde los registros de auditoría en un volumen aparte que cree con la API de FSx (5 GiB en las mediciones, ruta de unión `/audit_logs`). El cuerpo de solicitud siguiente se reconstruyó a partir de la configuración leída de vuelta, y no se conservó el cuerpo completo que se envió en la medición.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<endpoint de administración>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nombre de la SVM>"}, "enabled": true, "log_path": "/audit_logs", "log": {"format": "xml"}, "events": {"file_operations": true, "cifs_logon_logoff": true}}'
   curl -sk --user fsxadmin "https://<endpoint de administración>/api/protocols/audit?svm.name=<nombre de la SVM>&fields=*"
   ```

   En la lectura de vuelta, compruebe `enabled`, `events.file_operations` y `log_path`. ONTAP rechazó con `Unexpected argument` una solicitud que ponía `authorization_policy_change` en `events`.

   Fije la SACL en el directorio padre como auditoría de éxito para Everyone (lectura y escritura), con `ContainerInherit` y `ObjectInherit`. En las mediciones, la SACL se escribió por SMB en el servidor de grupo de trabajo y con ONTAP REST en la SVM unida a AD. Antes de escribir una SACL por SMB, conceda `SeSecurityPrivilege` al usuario que la escribe.

   ```bash
   curl -sk --user fsxadmin -X POST "https://<endpoint de administración>/api/protocols/cifs/users-and-groups/privileges" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nombre de la SVM>"}, "name": "<nombre del servidor CIFS>\\<nombre de usuario>", "privileges": ["sesecurityprivilege"]}'
   ```

   Para leer de vuelta la SACL, use `/api/protocols/file-security/permissions/<UUID de la SVM>/<ruta codificada como URL que empieza en la ruta de unión>`. No se midió cómo fijar una SACL con la CLI de ONTAP (`vserver security file-directory ntfs sacl`).

6. Active en CloudTrail los eventos de datos del Access Point. El comando siguiente se armó a partir del valor de `resources.type` (`AWS::S3::AccessPoint`) de la documentación de CloudTrail, y no se ejecutó en estas mediciones. En las mediciones se usó un trail existente que cubre todos los Access Points y un trail que cubre los Access Points cuyo nombre empieza por un prefijo fijo.

   ```bash
   aws cloudtrail put-event-selectors --trail-name <nombre del trail> \
     --advanced-event-selectors '[{"Name": "Access Point data events", "FieldSelectors": [{"Field": "eventCategory", "Equals": ["Data"]}, {"Field": "resources.type", "Equals": ["AWS::S3::AccessPoint"]}]}]'
   ```

7. Lea los archivos de auditoría de ONTAP y los registros de CloudTrail, y cótejelos por clave y hora. El registro de ONTAP se puede leer después de una operación que cierra el archivo (la operación equivalente a `rotate-log` en ONTAP). Los eventos de datos de CloudTrail se leen de los archivos de registro del bucket de S3 de entrega.

#### Resultados esperados

Condiciones: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps), volúmenes con estilo NTFS. La SVM con servidor de grupo de trabajo y la SVM unida a AD están en sistemas de archivos distintos. Cada punto se ejecutó 3 veces o más (la ejecución de extremo a extremo de la máquina de estados y el controlador de dominio inalcanzable, 1 vez cada uno). Los recuentos y el resultado de cada entorno están en [Resultado de la comprobación de permisos y auditoría](#resultado-de-la-comprobación-de-permisos-y-auditoría).

| Punto que se comprueba | Resultado esperado |
|---|---|
| Propietario y ACL de un archivo ingerido | El propietario es el usuario WINDOWS del Access Point. La ACL se hereda del directorio padre. Es igual que con `PutObject`, y también para un directorio creado implícitamente. |
| La ACL del directorio padre no contiene al usuario del Access Point | `CopyObject` falla con `AccessDenied`, y no se crea ningún archivo ni directorio. |
| Permitir y denegar por SMB | El usuario permitido puede leer y añadir datos. Al usuario no permitido se le deniega leer, añadir datos y listar. |
| Auditoría de ONTAP (ruta S3) | Bajo un directorio padre con SACL, `CopyObject` se registra como 4656 (Create Object) con `Source=HTTP`, y el usuario aparece solo como SID (el nombre es `Not Present`). `GetObject` se registra como 4663 (Read Object). Ningún campo distingue `CopyObject` de `PutObject`. Bajo un directorio padre sin SACL, hay 0 registros. |
| Auditoría de ONTAP (ruta SMB) | `Source=CIFS`, y el nombre de usuario aparece resuelto. |
| Eventos de datos de CloudTrail | Se puede leer quién llama a `CopyObject` (`userIdentity`), la clave de destino y el bucket y la clave de origen (`x-amz-copy-source`). El usuario del sistema de archivos no aparece. |
| Un objeto con metadatos POSIX (como `file-owner`) | Sin error. Los metadatos no se reflejan en el propietario, la ACL ni la hora de modificación. `HeadObject` devuelve los valores que se pasaron. |

#### Cómo interpretar los fallos

| Síntoma | Qué se comprobó | Cómo interpretarlo y qué hacer |
|---|---|---|
| `CopyObject` falla con `AccessDenied`, y no se crea nada en el destino | Con una ACL del directorio padre que no contiene al usuario del Access Point, se denegaron 6 de 6 ejecuciones en el servidor de grupo de trabajo y 7 de 7 en la SVM unida a AD. | Lea la DACL del directorio padre con `icacls` o ONTAP REST, y compruebe si hay un ACE para el usuario del Access Point o su grupo. Añada el ACE y vuelva a ingerir. |
| Una operación sobre el Access Point falla con `InvalidBucketState` (unida a AD) | En una medición en la que se borraron todas las reglas de entrada del grupo de seguridad del controlador de dominio, `CopyObject` y `PutObject` empezaron a fallar 65 segundos después. | Restablezca la ruta al controlador de dominio (el grupo de seguridad). Un `HeadBucket` correcto no es prueba de alcance. Tras restablecer las reglas, los fallos continuaron de forma intermitente hasta unos 18 minutos (1 observación). |
| `icacls /grant` o `Set-Acl` falla con «No mapping between account names and security IDs» o «Some or all identity references could not be translated» (grupo de trabajo) | Es de suponer que el cliente no pudo traducir la SID del usuario local (no confirmado). Escribir la SID directamente dio el mismo resultado. | Escriba solo la DACL con `SetAccessControl` de .NET, como en el paso 2. |
| Tras `icacls /inheritance:r`, ni el propietario puede crear elementos hijos | Reproducido en 3 directorios padre. | En la misma operación que detiene la herencia, añada su propio ACE. |
| La lectura de un usuario no permitido parece tener éxito | Quedaba una conexión anterior al mismo nombre de servidor, o no se comprobó el fallo de una conexión (1 vez). | Ejecute `net use * /delete /y`, use por separado el nombre DNS y la dirección IP del servidor, compruebe el código de salida de cada conexión y mida de nuevo. |
| El usuario con el que administra falla al listar el directorio padre y al ejecutar `icacls` (unida a AD) | Un usuario administrador que no estaba en la ACL del directorio no era miembro de Domain Admins, y ONTAP no lo trató como administrador de almacenamiento de la SVM. | Ponga también en la ACL del directorio padre al usuario con el que administra. |
| Un listado por SMB devuelve «An unexpected network error» en lugar de una denegación (unida a AD) | Ocurrió en 1 de 3 listados de un usuario no permitido. | No se confirmó la causa. Como con una denegación, lea la ACL del directorio padre para comprobarlo. |
| La auditoría de ONTAP no tiene ningún registro | Bajo un directorio padre sin SACL, hubo 0 registros. Un registro solo se puede leer después de cerrarlo. | Compruebe si el directorio padre tiene una SACL y si la auditoría está `enabled`, cierre el registro y léalo después. |

#### Pasos para usar un usuario UNIX de LDAP como usuario del sistema de archivos del Access Point

En un volumen con estilo de seguridad UNIX, el Access Point recibe el usuario del sistema de archivos (UNIX) como un nombre, y ONTAP resuelve ese nombre a UID y GID. La resolución depende de la configuración del name service switch (ns-switch) de la SVM. Tanto `passwd` como `group` necesitan una fuente válida, como `files` (los usuarios y grupos UNIX locales de ONTAP) o `ldap` ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), consultado el 2026-12-09). El campo `UnixUser` es solo un nombre, y no existe un campo para pasar UID y GID ([OntapUnixFileSystemUser](https://docs.aws.amazon.com/fsx/latest/APIReference/API_OntapUnixFileSystemUser.html), consultado el 2026-12-09). Con un usuario UNIX de LDAP, el propietario de los archivos ingeridos pasa a ser el `uidNumber` y el `gidNumber` de LDAP.

Los comandos siguientes son los que se usaron en las mediciones. Sustituya `<...>` por valores de su entorno. ONTAP REST se llama con `fsxadmin` al endpoint de administración del sistema de archivos. Los cuerpos de las solicitudes se han reconstruido a partir de la configuración leída de vuelta, y no se conserva el texto completo de los cuerpos enviados en la medición. El servidor LDAP era OpenLDAP 2.6.10 (Ubuntu 24.04) en el mismo VPC, puerto 389, sin cifrar y con lectura anónima. El puerto 389 se permite desde el grupo de seguridad de FSx for ONTAP. No se midieron LDAPS, STARTTLS ni el enlace con credenciales (motivo: tiempo).

1. Cree la configuración de cliente LDAP de la SVM con el esquema RFC 2307. Pase `schema` con el nombre de esquema predeterminado de ONTAP, `RFC-2307` (mayúsculas y guion). ONTAP no aceptó `rfc_2307` como nombre de esquema y lo rechazó con el código 4915203 (1 vez).

      ```bash
   curl -sk --user fsxadmin -X POST "https://<endpoint de administración>/api/name-services/ldap" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nombre de la SVM>"}, "servers": ["<dirección IP del servidor LDAP>"], "schema": "RFC-2307", "base_dn": "<DN base>", "port": 389, "min_bind_level": "anonymous"}'
   curl -sk --user fsxadmin "https://<endpoint de administración>/api/name-services/ldap?svm.name=<nombre de la SVM>&fields=*"
   ```

2. Ponga `passwd` y `group` del ns-switch en `files,ldap`. El PATCH devuelve un trabajo asíncrono, así que confirme leyendo la configuración de vuelta.

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<endpoint de administración>/api/svm/svms/<UUID de la SVM>" \
     -H 'Content-Type: application/json' \
     -d '{"nsswitch": {"passwd": ["files", "ldap"], "group": ["files", "ldap"]}}'
   curl -sk --user fsxadmin "https://<endpoint de administración>/api/svm/svms/<UUID de la SVM>?fields=nsswitch"
   ```

3. Cree el Access Point indicando en `UnixUser` un nombre que exista en LDAP. La API de creación devuelve `CREATING` tanto si el usuario se pudo resolver como si no. Espere con `describe-s3-access-point-attachments` hasta que pase a `AVAILABLE` o `FAILED`. En las mediciones tardó de 12 a 45 segundos.

      ```bash
   echo '{"VolumeId": "<fsvol-ID>", "FileSystemIdentity": {"Type": "UNIX", "UnixUser": {"Name": "<nombre de usuario existente en LDAP>"}}}' > ap-config.json
   aws fsx create-and-attach-s3-access-point --name <nombre del Access Point> --type ONTAP --ontap-configuration file://ap-config.json
   aws fsx describe-s3-access-point-attachments --names <nombre del Access Point> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'
   ```

4. Ingiera (`CopyObject` o `targetPrefix` de la máquina de estados). El propietario del archivo se lee como número montando por NFS y ejecutando `ls -ln`. En un entorno sin asignación del dominio de ID, NFSv4.1 mostró 65534 como propietario para cualquier usuario, así que el propietario se comprueba con NFSv3 (tabla siguiente).

      ```bash
   aws s3api copy-object --bucket <AccessPointAlias> --key <clave> --copy-source <bucket de origen>/<clave>
   sudo mount -t nfs -o vers=3 <endpoint NFS de la SVM>:/<ruta de unión> /mnt/v3
   ls -ln /mnt/v3/<clave>
   ```

   La configuración de la caché unix-user de la SVM se lee con el comando siguiente. En las mediciones se probaron dos valores de `ttl`, el predeterminado `P1D` y `PT1M` (al leer de vuelta con `PT1M`, `ttl` y `negative_ttl` eran ambos `PT1M`).

      ```bash
   curl -sk --user fsxadmin "https://<endpoint de administración>/api/name-services/cache/unix-user/settings/<UUID de la SVM>"
   ```

#### Resultados esperados con usuarios de LDAP

Condiciones: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps), volumen con estilo de seguridad UNIX. Los usuarios de LDAP son `ldapuser1` (uid 20001, grupo principal gid 20100) y `ldapuser2` (uid 20002, grupo principal gid 20200). El grupo `ldapgrp` (gid 20100) tiene como único miembro a `ldapuser1`. El número de repeticiones y las condiciones de cada una están en [Resultado de la comprobación de LDAP, OIDC, auditoría UNIX y espera de restauración](#resultado-de-la-comprobación-de-ldap-oidc-auditoría-unix-y-espera-de-restauración).

| Qué se comprueba | Resultado esperado |
|---|---|
| Crear un Access Point con un usuario que solo existe en LDAP | `AVAILABLE` (3/3). Pasa a `FAILED` antes de configurar LDAP (1/1), con `ldap` quitado del ns-switch (3/3), con un nombre que no existe ni en LDAP ni en local (3/3) y al indicar un UID numérico como nombre (3/3). La llamada a la API se completa, y a los 39 a 45 segundos pasa a `FAILED` |
| Propietario del archivo ingerido (NFSv3) | uid es el `uidNumber` de LDAP, gid es el `gidNumber` de LDAP (el grupo principal del usuario), modo 644. `ldapuser1` es 20001:20100 y `ldapuser2` es 20002:20200. Igual con `CopyObject` y `PutObject` (3 veces cada uno por Access Point). No se usa `memberUid` del grupo |
| Propietario del mismo archivo (NFSv4.1) | Tanto el usuario de LDAP como el usuario UNIX local (control) aparecen con uid 65534 y gid 65534 (`nobody`). Con NFSv3 se puede leer el valor numérico. No se midió con la asignación del dominio de ID configurada |
| Lectura de un archivo con modo 640 (propietario 20001, grupo 20100) | uid 20001, gid 20100 (el lado con propietario y grupo coincidentes) lee 3/3 con NFSv3. uid 20002, gid 20200 recibe 3/3 `Permission denied`. Con NFSv4.1 es igual (1 vez cada uno). Por S3, `GetObject` con el Access Point de `ldapuser1` tiene éxito 3/3 y con el de `ldapuser2` da `AccessDenied` 3/3 |
| Servidor LDAP detenido (se detuvo `slapd` y se cerró el puerto 389) | El Access Point de un usuario ya resuelto sigue `AVAILABLE`, y `CopyObject` y `PutObject` siguen funcionando. Con `ttl=P1D`, 28/28 en 5 minutos 8 segundos, y con `ttl=PT1M`, 96/96 en 32 minutos 25 segundos. Durante la parada, un Access Point con un nombre ya resuelto queda `AVAILABLE` (3/3) y con un nombre nunca resuelto queda `FAILED` (1/1). En una parada de 6 horas 0 minutos 7 segundos (`ttl=PT1M`, 1 vez), `CopyObject` a través de los 6 Access Points existentes tuvo éxito 150/150 y no apareció `MISCONFIGURED`. La creación durante la parada dio `AVAILABLE` 3/3 para `ldapuser1` (resuelto) y `FAILED` 3/3 para `ldapuser9` (nunca resuelto) |
| Cambiar el `uidNumber` en LDAP | No se refleja. Un `PutObject` por un Access Point existente, por un Access Point nuevo y por un Access Point creado tras vaciar la caché `unix-user` de ONTAP crearon archivos con el uid anterior, con el `ttl` predeterminado (`P1D`) y con `PT1M`, 3/3 cada uno. Al eliminar todos los Access Points de ese nombre de usuario y crear uno nuevo, se obtuvo el uid nuevo (1/1). Al eliminar solo el primero y conservar los demás, se obtuvo el uid anterior (1/1) |

De estos resultados se parte de lo siguiente.

- El usuario se pasa por nombre. Qué ocurre al pasar un UID numérico en el campo de nombre no aparece en la documentación consultada (referencia de la API y guía del usuario), y en el sistema real fue `FAILED` 3/3.
- El UID y el GID resueltos no se consultan en LDAP en cada solicitud. Observación: tras cambiar el `uidNumber` de LDAP, tanto el Access Point existente como un Access Point nuevo creado después de vaciar la caché conservaron el uid anterior (3/3 cada uno). La consulta LDAP propia de ONTAP (el equivalente de `getpwbyname`) devolvió el uid nuevo. Qué dice la especificación: la caché `unix-user` tiene un `ttl` predeterminado de 24 horas y se vacía eliminando `user-by-name` ([settings modify](https://docs.netapp.com/us-en/ontap-cli/vserver-services-name-service-cache-unix-user-settings-modify.html), consultado el 2026-12-09). Las páginas de AWS no dicen cuándo se decide el uid, si al crear o en cada solicitud (no se encontró ninguna indicación; consultado el 2026-12-10, páginas buscadas: Troubleshooting S3 access point issues y OntapFileSystemIdentity). Juicio: la capa que conserva el uid anterior está fuera de la caché `unix-user`, y no se conoce su nombre. Una hipótesis es que «mientras quede aunque sea un Access Point con el mismo nombre de usuario, se usa el uid resuelto primero». Procede de 1 observación en cada caso, y no se confirmó el mecanismo. Siguiente paso: si cambia un `uidNumber`, elimine todos los Access Points de ese usuario y vuelva a crearlos, y compruebe tanto `ls -ln` (el archivo real) como `vserver services access-check authentication show-creds -node <node> -vserver <SVM> -unix-user-name <name> -show-partial-unix-creds true` (la resolución de ONTAP). No documente que vaciar la caché o acortar el `ttl` haga que se refleje. Los detalles están en la [nota del Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)
- No se midió el comportamiento con una parada de más de 6 horas. En una parada de 6 horas 0 minutos 7 segundos (`ttl=PT1M`, 1 vez), los Access Points existentes tampoco pasaron a `MISCONFIGURED`. Lea con regularidad `Lifecycle` y `LifecycleTransitionReason` con `aws fsx describe-s3-access-point-attachments`.

#### Cómo interpretar un Access Point de LDAP en estado FAILED

| Síntoma | Qué se comprobó | Cómo interpretarlo y qué hacer |
|---|---|---|
| Unos 40 segundos después de crear, `Lifecycle=FAILED` y `LifecycleTransitionReason.Message` es `Failed to lookup the provided user in ONTAP.` | Antes de configurar LDAP, con un nombre que no existe ni en LDAP ni en local, con un UID numérico y con `ldap` quitado del ns-switch, 10 ejecuciones en total, todas con esta forma | Compruebe por orden: (1) si el nombre existe en LDAP (`ldapsearch`), (2) lea la configuración LDAP de la SVM (la lectura de vuelta del paso 1), (3) si `ldap` está tanto en `passwd` como en `group` del ns-switch, (4) si pasa el nombre como cadena. Tras corregirlo, elimine el Access Point en `FAILED` con `aws fsx detach-and-delete-s3-access-point --name <nombre>` y créelo de nuevo (el Access Point en `FAILED` queda en la lista) |
| `OntapError` de `LifecycleTransitionReason` está vacío | Estaba vacío en todos los `FAILED`, y solo tenía valor `Message` | El campo `OntapError` que aparece en la referencia de la API estaba vacío en este fallo. Lea `Message` |
| Se quiere comprobar la resolución de nombres en ONTAP, pero `show-creds` devuelve `405 invalid operation` | `private/cli/vserver/services/access-check/authentication/show-creds` devuelve `405` y `cluster/nodes` devuelve 0 elementos (REST de `fsxadmin`, 1 vez) | La primera llamada devolvió `405`, así que no se pudo comprobar por REST. En la medición del 2026-12-10, `show-creds` con `-node`, `-vserver` y `-unix-user-name` devolvió `200` por la CLI privada de REST (1 llamada cada una; no se confirmó si la diferencia en la forma de la llamada fue la causa). El éxito o el fallo de la creación del Access Point también lo indica |
| Justo después de volver a poner el ns-switch en `files,ldap` | La creación 70 segundos después fue `AVAILABLE` 3/3 | Después de restaurarlo, se pudo crear sin esperar |
| Creación mientras LDAP está detenido | Un nombre ya resuelto quedó `AVAILABLE` (3/3) y un nombre nunca resuelto quedó `FAILED` (1/1) | Cree el Access Point después de restablecer LDAP |

#### Configuración y comprobación de TLS para LDAP

Esta es la decisión para usar TLS entre ONTAP y el servidor LDAP. Resume la medición del 2026-12-10 (ONTAP 9.19.1P4D3, ap-northeast-1, `SINGLE_AZ_1` de 1.ª generación, un servidor OpenLDAP 2.6.10, una CA autofirmada, 3 ejecuciones por caso, acceso de lectura anónimo a LDAP). Los registros del servidor y los ajustes de cada caso están en la [nota del Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

| Caso | Ajuste LDAP de ONTAP y certificado del servidor | Creación del Access Point (3 ejecuciones) |
|---|---|---|
| Texto sin cifrar (control) | Puerto 389, sin TLS | 3/3 `AVAILABLE` |
| STARTTLS | Puerto 389. La CA del servidor está instalada en la SVM y el SAN del certificado contiene la IP del servidor | 3/3 `AVAILABLE` (`STARTTLS` y `TLS established` en el registro del servidor) |
| LDAPS | Puerto 636 (`ldaps_enabled`), mismo certificado | 3/3 `AVAILABLE` |
| Certificado firmado por una CA no instalada en la SVM (3 ejecuciones cada una con STARTTLS y LDAPS) | Igual que lo anterior | 6/6 `FAILED` |
| El CN y el SAN del certificado no coinciden con la IP del servidor (3 ejecuciones cada una con STARTTLS y LDAPS) | Igual que lo anterior | 6/6 `FAILED` |
| El servidor no tiene TLS (STARTTLS) | `slapd` responde a STARTTLS con `Protocol error (2)` | 3/3 `FAILED` |

- Observación: el mensaje de `FAILED` fue siempre `Failed to lookup the provided user in ONTAP`, sea cual fuera la causa (15/15). La causa está en el estado LDAP de ONTAP (`GET /api/name-services/ldap/{svm.uuid}?fields=status`): una CA que no coincide muestra `certificate verify failed (unable to get local issuer certificate)` y una dirección que no coincide muestra `hostname (<IP>) does not match CN`. ONTAP verifica la conexión al hacer `PATCH` de la configuración LDAP y rechazó un certificado no válido con `400` (`Certificate verification failed`). Con `skip_config_validation=true` se aceptó la configuración y el estado pasó a `down`. ONTAP no volvió al texto sin cifrar ante un certificado no válido. Un `PATCH` que fija el puerto 636 para STARTTLS se rechazó con `400` (`Cannot use port "636" when "ldaps_enabled" is "false"`)
- Qué dice la especificación: STARTTLS requiere instalar el certificado de la CA raíz autofirmada del servidor LDAP, y el puerto sigue siendo el predeterminado 389 ([Create an LDAP client configuration](https://docs.netapp.com/us-en/ontap/nfs-config/create-ldap-client-config-task.html), consultado el 2026-12-10). Los campos de REST están en [name-services/ldap](https://docs.netapp.com/us-en/ontap-restapi/name-services_ldap_endpoint_overview.html) (consultado el 2026-12-10). No se leyó la página del procedimiento de LDAPS
- Juicio: lo que se puede decir: STARTTLS y LDAPS funcionan cuando se instala la CA autofirmada en la SVM, el certificado del servidor está firmado por esa CA y la dirección del servidor coincide con el CN o el SAN. Una CA que no coincide, una dirección que no coincide o un servidor sin TLS impiden crear el Access Point. Lo que no se puede decir: la caducidad del certificado (motivo: técnicamente difícil; `x509 -req` de OpenSSL 3.0 no puede crear un certificado con una fecha de caducidad pasada), varios servidores LDAP y la especificación del procedimiento de LDAPS (motivo: tiempo)
- Siguiente paso: si `servers` contiene una dirección IP, ponga la misma IP en el SAN del certificado. Después de cambiar la configuración LDAP, lea `GET /api/name-services/ldap/{svm.uuid}?fields=status` antes de crear un Access Point y compruebe que el estado no se queda en `down`. No cambie el puerto para STARTTLS

#### Decisiones para la ingesta en una SVM unida a AD

Esta es la medición del 2026-12-09 al 2026-12-10 (UTC): ONTAP 9.19.1P4D3, ap-northeast-1, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps), una SVM unida a AWS Managed Microsoft AD (NFS v4.1 y auditoría habilitados), ingesta con `MapConcurrency=4` y `ApprovalSigning`. Los detalles están en la [nota del Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Propietario, ACL y auditoría (volumen de estilo NTFS, Access Point WINDOWS): se ejecutó una ingesta de 5 archivos 3 veces, y 3/3 terminaron con `INGEST_VERIFIED`. En los 15 archivos ingeridos, el propietario fue el usuario de dominio del Access Point y la ACL se heredó del directorio padre. Permitir y denegar por SMB coincidió con lo esperado en 9 de 9 comprobaciones (`authorized`, el mismo usuario que el de la ingesta, tuvo acceso; `denied` y `Admin`, que no está en Administrators, fueron denegados). La auditoría de ONTAP registró 4656 y 4663 con `Source=HTTP` y solo un SID como sujeto (`SubjectUserName` era `Not Present`)
- Usar el nombre de un usuario de dominio de AD como usuario de un Access Point UNIX
  - Observación: la creación terminó en `FAILED` con `AVDGOVK\authorized` y con `authorized`, incluso con una asignación `win_unix`. Después de añadir a los archivos de la SVM un usuario UNIX con el mismo nombre, pasó a `AVAILABLE`, y REST de ONTAP mostró propietario uid 21001, gid 1000 y modo 644 (los mismos valores en 2 de 4 archivos cada uno)
  - Qué dice la especificación: `UnixUser` debe resolverse a un uid y un gid mediante passwd y group del ns-switch de ONTAP (files, ldap). No se menciona la asignación de nombres ([Troubleshooting S3 access point issues](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/troubleshooting-access-points-for-fsxn.html), consultado el 2026-12-10; páginas buscadas: la misma página, `create-access-points.html`, `s3-ap-manage-access-fsxn.html`)
  - Juicio: `UnixUser` se resuelve solo por passwd y group, y `win_unix` no se usa. Para usar un usuario de AD con un Access Point UNIX, los archivos de la SVM o LDAP necesitan un usuario UNIX. Los recuentos son 1 ejecución cada una para `AVDGOVK\authorized` y `authorized`, 3 ejecuciones para `denied` y 1 Access Point creado después de añadir el usuario UNIX
  - Siguiente paso: para un Access Point sobre un volumen de estilo UNIX, decida primero el uid y el gid con `vserver services name-service unix-user create` (o LDAP) y después créelo. Si necesita la correspondencia con el SID de AD, use un volumen de estilo NTFS y un Access Point WINDOWS
- El cliente NFS muestra el propietario como `65534`
  - Observación: REST de ONTAP devolvió uid 20001 (el control) y 21001, pero el cliente NFSv4 mostró `65534 65534` para el control y `21001 65534` para `authorized`. El cliente no tiene un usuario ni un grupo con el mismo nombre
  - Qué dice la especificación: ONTAP pasa el propietario de NFSv4 por nombre, y el dominio de ID es el dominio NIS, o el dominio DNS si no hay ninguno ([Specify the user ID domain for NFSv4](https://docs.netapp.com/us-en/ontap/nfs-admin/specify-user-id-domain-nfsv4-task.html), consultado el 2026-12-10)
  - Juicio: la diferencia en la visualización procede probablemente de un fallo en la resolución de nombres de NFSv4 en el cliente (suposición). El valor en ONTAP es el propietario correcto. Sin embargo, `Domain` en `idmapd.conf` no estaba configurado, y no se comprobó que los dominios coincidan
  - Siguiente paso: compare los uid por REST de ONTAP o por NFSv3 con `sec=sys`. Para que los nombres coincidan en NFSv4, cree en el cliente usuarios y grupos con el mismo nombre
- Con NFS Kerberos (`krb5`, `krb5i`, `krb5p`), el montaje sigue funcionando después de destruir el ticket
  - Observación: en los archivos ingeridos, `authorized` pudo leer, listar y crear con los tres modos, y `denied` recibió `Permission denied` al crear con `krb5` (3/3). Un montaje nuevo sin ticket recibió `Permission denied` incluso con `authorized` (3/3). Al ejecutar `kdestroy` y mantener el montaje, las lecturas y las creaciones siguieron teniendo éxito (3 ejecuciones). La ingesta (`Source=HTTP`) no viene con un inicio de sesión Kerberos (4624). El inicio de sesión Kerberos de NFSv4 no apareció en la auditoría
  - Qué dice la especificación: el contexto de seguridad de RPCSEC_GSS es un estado compartido por ambos extremos y establecido con las credenciales ([rpc.gssd(8)](https://man7.org/linux/man-pages/man8/rpc.gssd.8.html), consultado el 2026-12-10). La página del manual no describe la relación entre la duración del contexto y la eliminación del ticket
  - Juicio: se considera que se siguió usando el contexto ya establecido (no confirmado; no se esperó hasta que el contexto caducara). Un ticket caducado o eliminado no detiene necesariamente el acceso a través de un montaje que ya está en uso
  - Siguiente paso: para cortar el acceso, desmonte. No se midió esperar hasta que pase la duración del ticket (10 horas de forma predeterminada) (motivo: tiempo)
- Montar un volumen de estilo NTFS por NFS con `sec=sys` puede fallar con `access denied by server`
  - Observación: el montaje con `sec=sys` falló 2 veces y tuvo éxito la tercera. Entre medias se cambiaron, una tras otra, la regla de la política de exportación, la caché de credenciales NFS y la asignación `unix_win` de root (`root` a la cuenta de máquina)
  - Qué dice la especificación: la página de requisitos de NFS Kerberos (consultada el 2026-12-10) no dice que un volumen de estilo NTFS necesite una asignación de usuarios UNIX a usuarios de Windows
  - Juicio: la causa es una de estas: el `unix_win` de root, la regla de la política de exportación o la caché, y no se pudieron separar porque se cambiaron tres condiciones. Se considera que la causa es el `unix_win` de root (no confirmado)
  - Siguiente paso: al usar un volumen de estilo NTFS por NFS, cree primero las asignaciones `unix_win` para root y para cada usuario UNIX. Para separar la causa, quite solo el `unix_win` de root y mida 3 veces si el montaje vuelve a fallar (no se hizo en esta medición)
- 1.000 archivos bajo un directorio padre con la herencia desactivada
  - Observación: se ingirieron 1.000 objetos de 1 KiB bajo un directorio padre con la herencia desactivada con `icacls /inheritance:r` (solo `authorized`, `GrpA`, Administrators y SYSTEM). Las 4 ejecuciones terminaron con 1.000/1.000 `INGEST_VERIFIED`, y la ACL de cada archivo tenía solo los 4 principales y no Everyone (con el directorio padre de control, que hereda el valor predeterminado del volumen, los 1.000 archivos tenían control total para Everyone). La duración fue de 705,5 segundos y 669,0 segundos en las 2 ejecuciones individuales, y de 642,5 segundos, 1.027,1 segundos y 637,4 segundos (directorio padre de control) en las 3 ejecuciones iniciadas junto con otras. Los fallos y las limitaciones de Lambda fueron 0
  - Qué dice la especificación: la concurrencia de la ingesta es `MapConcurrency` (4 aquí). La documentación pública de AWS no garantiza el tiempo por archivo (páginas buscadas: solo el README de este patrón; no se buscó en la documentación de AWS)
  - Juicio: de las 3 ejecuciones simultáneas, solo la de 1.027,1 segundos fue lenta, y no se pudo identificar la causa. No generalice una sola duración
  - Siguiente paso: base la estimación del tiempo en las ejecuciones individuales (de 669 a 705 segundos para 1.000 archivos con `MapConcurrency=4`) y mida aparte las ejecuciones en paralelo

#### Configuración con una identidad OIDC como quien llama

Es una configuración en la que quien llama (el que invoca `CopyObject` y similares) es la identidad de un IdP OIDC externo, y no un usuario o rol de IAM. En las mediciones el IdP fue un grupo de usuarios de Amazon Cognito. Se registra un proveedor OIDC en IAM y la política de confianza del rol permite `sts:AssumeRoleWithWebIdentity`. El rol asumido se autoriza con la política del Access Point y la política de IAM. La autorización en el lado del sistema de archivos no depende de la identidad OIDC, sino del usuario del sistema de archivos del Access Point.

1. Registre el proveedor OIDC en IAM. El emisor (issuer) es `https://cognito-idp.<región>.amazonaws.com/<ID del grupo de usuarios>`, y el ID de cliente es el ID del cliente de la aplicación de Cognito. El comando siguiente está escrito con la forma de la documentación de IAM, y no se conserva el texto completo de los argumentos ejecutados en la medición.

      ```bash
   aws iam create-open-id-connect-provider \
     --url https://cognito-idp.<región>.amazonaws.com/<ID del grupo de usuarios> \
     --client-id-list <ID del cliente de la aplicación>
   ```

2. En la política de confianza del rol, escriba condiciones sobre `aud` y `sub`. `<ISS>` es el emisor sin `https://`, es decir, `cognito-idp.<región>.amazonaws.com/<ID del grupo de usuarios>`.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"Federated": "arn:aws:iam::<ID de cuenta>:oidc-provider/<ISS>"},
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {"StringEquals": {"<ISS>:aud": "<ID del cliente de la aplicación>", "<ISS>:sub": "<sub del usuario permitido>"}}
     }]
   }
   ```

   Las claves de condición predeterminadas de IAM para OIDC son `amr`, `aud`, `email`, `oaud` y `sub` ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), consultado el 2026-12-09). Si para restringir por grupos se escribe `<ISS>:cognito:groups` o `<ISS>:groups` como condición, `create-role` lo rechaza con `MalformedPolicyDocument: Conditions must be prefaced by a vendor.` (2 veces). En las mediciones se restringió por `sub`. La configuración que filtra por grupo (una Lambda Pre token generation de Cognito pone el nombre del grupo en `principal_tags`) está en «[Filtrado por grupos de OIDC, caducidad del token y SAML](#filtrado-por-grupos-de-oidc-caducidad-del-token-y-saml)». No se midió un diseño que separe por grupos los clientes de la aplicación (`aud`) en el grupo de usuarios (motivo: fuera del alcance).

3. En la política del Access Point, permita el rol por su nombre y deniegue a todos los demás. El rol de administración se incluye en la excepción. La política se adjunta con `aws s3control put-access-point-policy --account-id <12 dígitos> --name <nombre del Access Point> --policy file://ap-policy.json`.

      ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Sid": "AllowOidcRole", "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::<ID de cuenta>:role/<rol para OIDC>"},
        "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
        "Resource": ["arn:aws:s3:<región>:<ID de cuenta>:accesspoint/<nombre del Access Point>", "arn:aws:s3:<región>:<ID de cuenta>:accesspoint/<nombre del Access Point>/object/*"]},
       {"Sid": "DenyEveryoneElse", "Effect": "Deny", "Principal": {"AWS": "*"}, "Action": "s3:*",
        "Resource": ["arn:aws:s3:<región>:<ID de cuenta>:accesspoint/<nombre del Access Point>", "arn:aws:s3:<región>:<ID de cuenta>:accesspoint/<nombre del Access Point>/object/*"],
        "Condition": {"ArnNotLike": {"aws:PrincipalArn": ["arn:aws:iam::<ID de cuenta>:role/<rol para OIDC>", "arn:aws:iam::<ID de cuenta>:role/<rol de administración>"]}}}
     ]
   }
   ```

4. Asuma el rol con el token de ID que emitió el IdP y llame. No guarde el token en un archivo, o bórrelo después de usarlo.

      ```bash
   aws sts assume-role-with-web-identity --role-arn <ARN del rol para OIDC> --role-session-name <nombre por usuario> --web-identity-token file://<archivo del token>
   ```

   Con las credenciales temporales devueltas, llame a `aws s3api copy-object`. Para distinguir a los usuarios, no use el rol sino el nombre de sesión (`roleSessionName`) y `sub`.

Resultado de la medición. Condiciones: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, volumen con estilo UNIX. El usuario del Access Point es un usuario UNIX local de ONTAP (uid 30001, gid 30100).

| Qué se comprueba | Resultado esperado |
|---|---|
| Asumir el rol con el token de un usuario permitido y ejecutar `CopyObject` | Asunción correcta 3/3, `CopyObject` correcto 3/3 |
| Asumir el rol con el token de un usuario no permitido | 3/3 `AccessDenied` (`Not authorized to perform sts:AssumeRoleWithWebIdentity`). El control en que el usuario permitido asume un rol cuyo `sub` de confianza es distinto también dio `AccessDenied` (1/1) |
| Denegar otro rol con la política del Access Point | El rol permitido tuvo éxito 3/3. Un rol que se puede asumir pero que la política no permite dio `AccessDenied` 3/3 (el `errorMessage` de CloudTrail es `with an explicit deny in a resource-based policy`) y no se creó el archivo. El rol SSO de administración puesto como excepción tuvo éxito 3/3 |
| Evento de administración de CloudTrail (`AssumeRoleWithWebIdentity`) | `userIdentity.type` es `WebIdentityUser`. La identidad OIDC queda en `identityProvider` (issuer), `userName` (`sub`), `principalId`, `subjectFromWebIdentityToken`, `provider` y `audience` de `responseElements`, y en `requestParameters.roleArn` y `roleSessionName` (11 correctos) |
| Eventos de datos de CloudTrail (`CopyObject`, `GetObject`) | `userIdentity.type` es `AssumedRole` (no `WebIdentityUser`). El ARN del rol lleva el nombre de sesión, y la identidad OIDC queda en `federatedProvider` y `attributes` (`<ISS>:amr`, `:aud`, `:sub`) de `sessionContext.webIdFederationData`. Cada `CopyObject` va acompañado de 1 `GetObject` de `AWS Internal` |
| `AssumeRoleWithWebIdentity` fallido | 0 en el trail usado (0 también con `lookup-events`). Fallaron 4. No se comprobó por qué no aparecen en el trail |
| Lado del archivo (propietario y auditoría de ONTAP) | Todos los archivos de 6 creaciones OIDC y 6 SSO tienen uid 30001 y gid 30100, y la auditoría de ONTAP muestra 12 registros con `Source=HTTP` y `uid=30001 gid=30100`. El `sub` OIDC, el rol y el nombre de sesión no aparecen ni en el archivo ni en la auditoría |

«Quién» llamó queda en CloudTrail, y «con qué identidad de archivo» se creó queda en la auditoría de ONTAP, así que se cotejan por clave y hora. El trail usado para el registro de CloudTrail era un trail existente que no creó esta sesión.

También se probó una configuración en la que S3 Access Grants concede permisos a una identidad OIDC. La documentación de S3 Access Grants da como ubicaciones el valor predeterminado `s3://`, un bucket y un prefijo dentro de un bucket ([concepts](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-concepts.html), [locations](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants-location.html), consultado el 2026-12-09). La documentación de FSx for ONTAP da como autorización de un Access Point la política de IAM de quien llama, la política del Access Point, la política del endpoint de VPC, las SCP y el usuario del sistema de archivos ([Managing access point access](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/s3-ap-manage-access-fsxn.html), consultado el 2026-12-09). En la medición se pudo crear un grant sobre un prefijo de un bucket de uso general, y `GetDataAccess` devolvió `s3://<bucket>/t5/*` (control). No se pudo crear un grant sobre un Access Point de FSx for ONTAP: indicando el alias como bucket dio `InvalidAccessGrant` (un mensaje de que no se encuentra el bucket de S3 solicitado), y con la forma del ARN del Access Point dio `InvalidAccessGrant: The specified Access Grant is invalid` (1 vez cada uno). Por eso, la restricción de quien llama se hace con la política del Access Point y el rol de IAM. La política de confianza del rol que registra la ubicación necesitó condiciones de `aws:SourceArn` y `aws:SourceAccount` (antes de añadirlas, `InvalidIamRole`, 1 vez).

#### Filtrado por grupos de OIDC, caducidad del token y SAML

Esta es la medición del 2026-12-10. El IdP fue un grupo de usuarios de Amazon Cognito (Essentials, Lambda Pre token generation `V2_0`) para OIDC y Keycloak 26.8.2 (`start-dev`) en EC2 para SAML. El usuario del Access Point fue un usuario UNIX local de ONTAP (uid 30001, gid 30100). Los detalles están en las notas del Adoption Playbook sobre [OIDC](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md) y [SAML](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md).

- Filtrado por grupo (OIDC)
  - Observación: la Lambda puso el nombre del grupo en `principal_tags.group` bajo `https://aws.amazon.com/tags` en el token de ID. Se probaron `oidc-allowed` (en el grupo `ingest-writers`) y `oidc-denied` (en ningún grupo) con 3 formas de filtrar, 6 ejecuciones cada una. Con `aws:RequestTag/group` en la política de confianza, la asunción de `oidc-denied` dio `AccessDenied` 6/6. Con `aws:PrincipalTag/group` en la política de identidad del rol, o con un `Deny` sobre `aws:PrincipalTag/group` en la política del Access Point, la asunción tuvo éxito 6/6 y `CopyObject` dio `AccessDenied` 6/6. `oidc-allowed` tuvo éxito 6/6 con todas las formas. Sin `sts:TagSession` en la política de confianza, incluso el usuario permitido recibió `AccessDenied` 6/6 (control). Los 42 archivos creados tenían uid 30001 y gid 30100, y el `sub` y el grupo de OIDC no aparecieron como propietario del archivo
  - Qué dice la especificación: las claves de condición de IAM para OIDC son `amr`, `aud`, `email`, `oaud` y `sub`, y no se puede usar un grupo ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), consultado el 2026-12-10)
  - Juicio: para filtrar por grupo, el IdP debe pasar el grupo como etiqueta de sesión (`principal_tags`) y la política de confianza debe permitir `sts:TagSession`. Los 3 lugares de filtrado funcionaron
  - Siguiente paso: elija un solo lugar para filtrar y, al comprobar una denegación, distinga una asunción fallida (política de confianza) de un `CopyObject` fallido (política de identidad, política del Access Point)
- Caducidad del token
  - Observación: después de `exp`, `AssumeRoleWithWebIdentity` siguió teniendo éxito hasta 288 segundos y devolvió `ExpiredTokenException` a los 308 segundos (el mismo límite en 3 de 3 tokens, comprobado a intervalos de 20 segundos). Una sesión ya asumida (`DurationSeconds=900`) siguió teniendo éxito con `CopyObject` 3/3 después de que caducara el token, y devolvió `ExpiredToken` 3/3 una vez transcurridos 900 segundos desde la asunción
  - Qué dice la especificación: IAM admite un período de gracia de 5 minutos después de `exp` por la desviación del reloj ([OIDC federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc.html), consultado el 2026-12-10)
  - Juicio: el límite observado (de 288 a 308 segundos) coincide con los 5 minutos especificados. Después de que caduque un token todavía se puede asumir el rol durante 5 minutos, y una sesión asumida funciona hasta que caduca la sesión. No se sabe si una sesión asumida se detiene al invalidar el token (por ejemplo, `GlobalSignOut` de Cognito; motivo: fuera del alcance)
  - Siguiente paso: para cortar a quien llama, no dependa de la caducidad del token. Acorte la sesión del rol (`DurationSeconds`) o deniegue en la política del Access Point (un `Deny` funcionó 6/6; no se midió cambiar la política durante una sesión)
- Una asunción fallida no aparece en CloudTrail
  - Observación: los 101 eventos `AssumeRoleWithWebIdentity` con éxito tenían `userIdentity.type=WebIdentityUser`, y `requestParameters.principalTags` contenía `{"group":"ingest-writers"}` (87 eventos) o `{"group":"none"}` (14 eventos). Los fallos (al menos 18 `AccessDenied` y al menos 20 `ExpiredTokenException`) dieron 0 eventos en `lookup-events` de ap-northeast-1 y us-east-1. El `userIdentity.type` de los eventos de datos fue `AssumedRole`, el `sub` de OIDC y similares quedaron en `sessionContext.webIdFederationData`, y `principal_tags` no apareció
  - Qué dice la especificación: CloudTrail registra las solicitudes `AssumeRoleWithWebIdentity` no autenticadas, pero las solicitudes que no cumplen las condiciones para considerarse legítimas pueden no registrarse ([Logging IAM and AWS STS API calls](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html), consultado el 2026-12-10)
  - Juicio: la observación no contradice la descripción, que es condicional. No se sabe bajo qué condición no se registra un fallo
  - Siguiente paso: no supervise los fallos solo con los eventos de administración de CloudTrail. Use también los registros de Cognito y los del IdP
- Quien llama usa SAML 2.0
  - Observación (3 ejecuciones cada una): `assume-role-with-saml` con una SAMLResponse que tiene el atributo Role tuvo éxito 3/3 y `CopyObject` tuvo éxito 3/3. Usar una vez más la misma SAMLResponse dentro de su vigencia también tuvo éxito 3/3. Una SAMLResponse sin el atributo Role devolvió `InvalidIdentityToken` (`Invalid base64 SAMLResponse`) 3/3. A los 330 segundos de la emisión devolvió `ExpiredTokenException` (`Token must be redeemed within 5 minutes of issuance`) 3/3, mientras que la sesión ya asumida seguía teniendo éxito con `CopyObject` 3/3 después de 330 segundos. Los 9 archivos creados tenían uid 30001 y gid 30100, y el NameID de SAML no apareció en los archivos
  - Qué dice la especificación: el atributo Role debe contener uno o más pares de un rol y un proveedor ([Configure SAML assertions](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_saml_assertions.html), consultado el 2026-12-10). No se describen el mensaje de error ni la reutilización de una SAMLResponse (no se encontró ninguna indicación; páginas buscadas: la misma página y `troubleshoot_saml.html`)
  - Juicio: el rechazo sigue la especificación, pero `Invalid base64 SAMLResponse` no apunta a la causa (la falta del atributo Role). Leerlo como «el base64 está roto» y sospechar de la codificación del IdP es un rodeo. Una SAMLResponse se puede reutilizar dentro de 5 minutos. Con la respuesta sin el atributo Role, no se separó si la causa era la firma ausente, un valor de Role que no es un ARN o que los ajustes tardaran en aplicarse, porque se corrigieron los 3 a la vez
  - Siguiente paso: cuando reciba este error, decodifique la SAMLResponse y busque primero el atributo Role. Como una SAMLResponse se puede reutilizar, no la guarde en los registros. No se midió cuál de `NotOnOrAfter` de `SubjectConfirmationData` (1 minuto) y de `Conditions` (5 minutos) es el efectivo (motivo: tiempo)
  - Registro de quien llama: el evento de administración de CloudTrail `AssumeRoleWithSAML` apareció 6 veces (coincide con los 6 éxitos), con `userIdentity.type=SAMLUser`, el NameID en `userName`, y `sAMLAssertionID` y `roleSessionName` en `requestParameters`. Los 6 fallos dieron 0 eventos. Los eventos de datos son `AssumedRole`, y el nombre de la sesión del rol es el único lugar que muestra al usuario

#### Pasos para auditar con ACE de auditoría NFSv4 en un volumen UNIX

En un volumen con estilo de seguridad UNIX, lo que audita ONTAP se decide con ACE de auditoría de la ACL NFSv4, en lugar de la SACL de SMB. Condiciones de la medición: ONTAP 9.19.1P4D3, 2026-12-09 UTC, ap-northeast-1, volumen con estilo UNIX (el usuario del Access Point es root).

1. Active la ACL NFSv4 de la SVM. Por omisión, `v40_features.acl_enabled` y `v41_features.acl_enabled` son ambos `false`. `nfs4_setfacl` no se puede usar antes de activarla (instale `nfs4-acl-tools` en el cliente).

      ```bash
   curl -sk --user fsxadmin -X PATCH "https://<endpoint de administración>/api/protocols/nfs/services/<UUID de la SVM>" \
     -H 'Content-Type: application/json' \
     -d '{"protocol": {"v40_features": {"acl_enabled": true}, "v41_features": {"acl_enabled": true}}}'
   curl -sk --user fsxadmin "https://<endpoint de administración>/api/protocols/nfs/services/<UUID de la SVM>?fields=protocol"
   ```

2. Active la auditoría de ONTAP. El volumen para los registros se crea aparte con la API de FSx, igual que en el paso 5 de NTFS (la ruta de unión de esta medición es `/audit_log`). El cuerpo se ha reconstruido a partir de la configuración leída de vuelta.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<endpoint de administración>/api/protocols/audit" \
     -H 'Content-Type: application/json' \
     -d '{"svm": {"name": "<nombre de la SVM>"}, "enabled": true, "log_path": "/audit_log", "log": {"format": "xml"}, "events": {"file_operations": true}}'
   ```

3. Monte por NFSv4.1 y ponga un ACE de auditoría en el directorio padre de destino. `U` es un ACE de auditoría, `f` y `d` son la herencia a archivos y directorios, y `S` y `F` registran éxito y fallo. Al leer de vuelta se comprobó el ACE del padre y el ACE heredado por un archivo nuevo creado debajo (`U:SF:EVERYONE@:rwadxtTnNcCoy`).

      ```bash
   sudo mount -t nfs -o vers=4.1 <endpoint NFS de la SVM>:/<ruta de unión> /mnt/v4
   sudo nfs4_setfacl -a U:fdSF:EVERYONE@:rwaDdxtTnNcCoy /mnt/v4/<directorio padre>
   sudo nfs4_getfacl /mnt/v4/<directorio padre>
   ```

4. Ejecute `CopyObject`, `PutObject` y `GetObject`, cierre el registro y léalo. El archivo de registro (`audit_<nombre de la SVM>_D….xml`) tardó de 20 a 60 segundos en verse tras cerrarlo. Las lecturas NFS aparecieron con 0 registros en la auditoría hasta que se descartó la caché de páginas del cliente (`echo 3 > /proc/sys/vm/drop_caches`), porque una lectura justo después de escribir se atiende desde la caché.

      ```bash
   curl -sk --user fsxadmin -X POST "https://<endpoint de administración>/api/private/cli/vserver/audit/rotate-log" \
     -H 'Content-Type: application/json' -d '{"vserver": "<nombre de la SVM>"}'
   ```

Resultado del registro (bajo un directorio padre con ACE de auditoría NFSv4, 3 veces cada uno, y 1 vez la escritura NFSv4.1 con `uid 20001`).

| Operación | Registro de auditoría | `Source` | Sujeto |
|---|---|---|---|
| S3 `CopyObject`, `PutObject` | `4656 Create Object` (igual para `CopyObject` y `PutObject`, sin ningún campo que los distinga, y no se añade `4663 Write Object`) | HTTP | `SubjectUnix Uid=0 Gid=1` (root del Access Point, numérico) |
| S3 `GetObject` | `4663 Read Object` | HTTP | igual |
| Escritura NFSv3 | `4656 Create Object` y `4663 Write Object` | NFSv3 | `Uid=0 Gid=0` |
| Escritura NFSv4.1 | `4656 Open Object`, `4663 Write Object`, `4658 Close Object` | NFSv4 | `Uid=0`, y en la escritura con `uid 20001`, `Uid=20001 Gid=20100` (número, no nombre) |
| Lectura NFS (tras descartar la caché. NFSv3 6 veces, NFSv4.1 3 veces) | `4663 Read Object` (en NFSv4 también `4656` y `4658`) | NFSv3, NFSv4 | `Uid=0 Gid=0` |
| Todas las operaciones bajo un directorio padre sin ACE de auditoría (S3 y NFS, 3 veces cada una) | 0 registros | | |

Aun con el ACE de auditoría NFSv4, `CopyObject`, `PutObject` y `GetObject` (9/9) del Access Point no dieron `AccessDenied`. En el estilo UNIX, a diferencia del registro SMB de NTFS, `SubjectUnix` lleva uid y gid numéricos y no incluye el nombre de usuario. El sujeto de IAM no aparece en la auditoría. Para retirar el volumen de registros, como en NTFS, se elimina primero la configuración de auditoría ([Qué hacer ante un fallo](#qué-hacer-ante-un-fallo)).

#### Pautas de diseño

| Qué quiere saber | Dónde mirar | Qué no muestra ese registro |
|---|---|---|
| Qué principal de IAM copió de qué clave de qué bucket a qué clave | Eventos de datos de CloudTrail (`userIdentity`, `x-amz-copy-source`, `key`) | El usuario del sistema de archivos (ni siquiera su SID) |
| Qué identidad de archivo (SID) creó y leyó qué ruta | La auditoría de ONTAP (`Source=HTTP`), solo bajo un directorio padre con SACL | El principal de IAM, la dirección IP de quien llama (`SubjectIP` es una dirección del lado de AWS), que la operación fue una copia y la lectura del origen de la copia |
| Quién abrió un archivo por SMB | La auditoría de ONTAP (`Source=CIFS`) | Las operaciones de la ruta S3 |

Las dos tablas siguientes resumen, para cada tipo de identidad, qué aparece en el archivo y en los registros. La primera es el tipo de usuario del sistema de archivos del Access Point, y la segunda es el tipo de identidad de quien llama.

| Usuario del sistema de archivos del Access Point | Propietario del archivo ingerido | Sujeto en la auditoría de ONTAP (vía S3) |
|---|---|---|
| Usuario local del servidor CIFS de grupo de trabajo (WINDOWS) | `<nombre del servidor CIFS>\<nombre de usuario>`, y el grupo es `<nombre del servidor CIFS>\None` | Solo el SID. `SubjectUserName` es `Not Present` |
| Usuario de dominio de AD (WINDOWS) | `<dominio>\<nombre de usuario>`, y el grupo es `Domain Users` | Solo el SID. `SubjectUserName` es `Not Present` |
| Usuario UNIX de LDAP (UNIX) | uid es el `uidNumber` de LDAP y gid es el `gidNumber` de LDAP (los números leídos con NFSv3) | No se midió la auditoría con un usuario de LDAP (motivo: tiempo). Con un usuario UNIX local, uid y gid numéricos |
| Usuario UNIX local de ONTAP (UNIX) | uid y gid del unix-user de ONTAP (`localuser1` de la medición es 30001:30100) | uid y gid numéricos en `SubjectUnix` (`uid=30001 gid=30100`). root es `Uid=0 Gid=1`. No aparece el nombre |

| Identidad de quien llama | Sujeto en CloudTrail | ¿Aparece en el propietario del archivo y en la auditoría de ONTAP? |
|---|---|---|
| Rol de IAM (incluidos los roles de Identity Center) | `userIdentity.type` del evento de datos es `AssumedRole`. Aparecen el ARN del rol y el nombre de sesión. Un usuario de Identity Center aparece en `onBehalfOf` | No. El propietario y el sujeto de la auditoría son el usuario del sistema de archivos del Access Point |
| Identidad OIDC (`AssumeRoleWithWebIdentity`) | El evento de administración es `WebIdentityUser` (`identityProvider`, y `userName` es `sub`). El evento de datos es `AssumedRole`, y la identidad OIDC queda en `sessionContext.webIdFederationData` | No. El propietario y el sujeto de la auditoría son el usuario del sistema de archivos del Access Point |

- Los dos registros de auditoría cumplen funciones distintas, así que cótejelos por clave y hora. CloudTrail dejó los archivos de registro en S3 entre 9 y 457 segundos después de los eventos (entre 9 y 301 segundos con 36 eventos en el servidor de grupo de trabajo, entre 10 y 457 segundos con 122 eventos en la SVM unida a AD). El registro de ONTAP solo se puede leer después de cerrarlo. Cada `CopyObject` añade un registro `GetObject` (`AWS Internal`) por la lectura del origen, así que excluya esos registros al contar.
- La tabla de compatibilidad de los S3 Access Points para FSx for ONTAP indica `PutObjectAcl` como «Not supported» ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html)). Por tanto, la ACL de un archivo ingerido procede solo de la herencia del directorio padre de destino. Fije la ACL en el directorio padre antes de ingerir. No se midió si un cambio posterior de la ACL del directorio padre llega a los archivos ya ingeridos (motivo: fuera del alcance).
- El propietario de un archivo ingerido y de un directorio creado implícitamente es siempre el usuario del Access Point. La persona que ejecutó la ingesta no aparece como propietaria, así que sígala en CloudTrail. Para la visibilidad por departamento, ponga en la ACL del directorio padre el grupo que debe ver los archivos y dé al usuario del Access Point solo el alcance que necesita la ingesta. Se midió el permiso Modify. No se midió si basta un permiso menor para una ingesta (motivo: tiempo).
- Los metadatos POSIX (`file-owner`, `file-group`, `file-permissions`, `file-mtime`) no se reflejan en el propietario, la ACL ni la hora de modificación en un volumen NTFS. La respuesta de `HeadObject` devuelve los metadatos que se pasaron y no el propietario real del archivo, así que no la use para comprobar permisos. `reapply.sh` restaura atributos POSIX por NFS y no restaura las ACL ni los propietarios de NTFS ([Volver a fijar los atributos](#volver-a-fijar-los-atributos)).
- Antes de retirar un volumen con la auditoría de ONTAP activada y su volumen de registros, borre la configuración de auditoría. Cuando la configuración permaneció, el borrado del volumen de registros no terminó y el borrado de la SVM se detuvo con `BadRequest` ([Qué hacer ante un fallo](#qué-hacer-ante-un-fallo)).
- Los snapshots, SnapMirror y ARP son ajustes del volumen de destino. Las mediciones de este apartado no los configuraron. Sobre el comportamiento de los snapshots y de SnapMirror con este patrón, véase «Comportamiento confirmado en ejecuciones reales de extremo a extremo».

## Operaciones de aprobación

### Cómo decidir una aprobación

La aprobación es la decisión de una persona sobre si se puede borrar. La coincidencia en el cotejo de las copias es una señal de apoyo y no sustituye a la decisión. Las normas de retención y eliminación, las leyes y si algo está sujeto a conservación (retención legal) quedan fuera de este patrón y las decide la organización del usuario.

| Rol | Qué decide | Acción en este patrón |
|---|---|---|
| Propietario de los datos | Carpeta de destino y días, que se hayan excluido los casos sujetos a conservación, los requisitos de restauración tras mover | Decidir las entradas de inicio (`prefix`, `olderThanDays`, `excludePrefixes`). Decidir la aprobación |
| Persona que inicia | Poner correctamente la entrada | `start-execution`. Poner su propio ARN en `requestedBy` |
| Persona que aprueba | Si la lista se puede aprobar tal como está | `send-task-success` o `send-task-failure`. Con un rol de IAM distinto del de quien inicia |
| Responsable de operación | Destino de las notificaciones, respuesta a las alarmas, entrada de las solicitudes de restauración | Suscribirse al tema de notificaciones, responder a las alarmas |
| Responsable de auditoría | Comprobar los registros de aprobación y de borrado | Ejecutar `tools/verify_approval_chain.py` con el rol indicado en `AuditPrincipalArn` |

La persona que aprueba comprueba los siguientes puntos con la notificación y el manifiesto (`manifests/<runId>.json`). El manifiesto incluye la condición de selección (`selectionRule`) y la hora de modificación de cada archivo (la hora del último acceso, si ONTAP la devuelve).

| Qué mirar | Decisión |
|---|---|
| Cantidad y tamaño total | ¿Está dentro de lo esperado? Si el orden de magnitud es otro, rechazar |
| Prefijo de las claves | ¿Son solo las carpetas de destino? ¿Hay carpetas sujetas a conservación? |
| Fecha de última modificación o de último acceso | ¿Coincide con la condición de selección (`olderThanDays`)? |
| Clase de almacenamiento y período mínimo de almacenamiento | ¿Se puede aceptar la clase elegida y su período mínimo de almacenamiento (90 o 180 días)? |
| Existencia de una segunda copia | Si no la hay, tras el borrado el objeto del bucket de archivado es la única copia. ¿Se puede aceptar? |
| Archivos de más de 50 GiB | Si los hay, no se pueden restaurar al Access Point. ¿Basta con recuperarlos del bucket? |
| Período de retención de las copias de seguridad | En la aprobación de un borrado, la notificación incluye una frase que pide comprobar el período de retención de las copias de seguridad. Antes de borrar, compruebe si existen copias de seguridad |

La aprobación es una operación de la CLI. Si el propietario de los datos no usa la CLI, revisa la lista, aprueba por ejemplo mediante un ticket, y el responsable de operación que tiene el rol de IAM de aprobación ejecuta `send-task-success`. En ese caso, `approver` es el ARN del responsable de operación que lo ejecutó, así que conserve la decisión del propietario de los datos en otro lugar, como el ticket. En `reference` puede poner, por ejemplo, el número de ese ticket (`send-task-success` en «Comandos de aprobación», más abajo).

### Comandos de aprobación

La notificación de aprobación no incluye el token. El token está en un SecureString de Systems Manager Parameter Store (`/<stack>/approvals/<runId>`). El `<runId>` está en el asunto de la notificación (`Approval needed: archive run <runId>`). Quien aprueba es quien puede leer ese parámetro y tiene el permiso `states:SendTaskSuccess`.

La notificación incluye la condición de selección, la clase de almacenamiento y el período mínimo de almacenamiento, los tamaños legibles y el SHA-256 del manifiesto. La ejecución guarda en su estado el digest del manifiesto en el momento de escribirlo, y si el manifiesto guardado en el momento de registrar la aprobación difiere de ese digest, no aprueba nada y devuelve `MANIFEST_CHANGED`. El SHA-256 de la notificación sirve para cotejarlo con el digest de un manifiesto que quien aprueba haya obtenido, por ejemplo, con `aws s3api get-object`.

```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\", \"reference\": \"<número de ticket u otro: constancia de la conformidad del propietario de los datos>\"}"
# Rechazar:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<motivo>"
```

`reference` es opcional y es una cadena de hasta 256 caracteres. Entra en el ledger (`approvalReference`), en `manifests/<runId>-approval.json` y, con `ApprovalSigning=true`, en el registro de firma. Un `reference` incluido en el registro de firma hace fallar la verificación si se reescribe el valor del ledger. Un valor que no es una cadena o que supera los 256 caracteres da `INVALID_REFERENCE` y no se aprueba nada.

Tras la aprobación, la función `approval` compara `approver` con el `requestedBy` del inicio (`RequireSeparateApprover=true`, valor predeterminado). Si es la misma identidad, no pone nada en `APPROVED` y termina con `APPROVAL_REFUSED`. El ARN de un rol y el ARN de una sesión de ese rol se tratan como la misma identidad. Si es distinta, pone en `APPROVED` en el ledger cada archivo de la lista y registra `approvedBy`, `approvedAt` y el ARN de la ejecución. La función `delete` solo borra los archivos que tienen este registro. Aunque se invoque la función directamente, no se borra ningún archivo sin registro de aprobación.

`approver` y `requestedBy` son declaraciones de quien llama. La comparación entre quien inicia y quien aprueba es una comparación de dos valores declarados; no es un mecanismo que obligue a que apruebe otra identidad, y no se afirma que lo imponga. `deletedBy` del ledger se toma de `approvedBy` del ledger. Quién inició y quién aprobó realmente lo muestra `userIdentity` en los eventos `StartExecution` y `SendTaskSuccess` de CloudTrail. Para garantizar la separación de funciones por identidad, separe los roles de IAM de inicio y de aprobación. El control posterior se hace cotejando con CloudTrail («Cotejo con CloudTrail»).

### Alcance de una aprobación y manejo del token de tarea

La función `delete` solo borra los elementos que cumplen estas 3 condiciones. El ledger está en `APPROVED`. `approvalExecutionArn` es igual al ARN de la ejecución que llama (`claim`). `approvedAt` está dentro de `ApprovalValidityHours` (24 horas por defecto). Si detiene la ejecución después de la aprobación, quedan elementos en `APPROVED`. Su `approvalExecutionArn` no coincide con el `claim` de otra ejecución, así que incluso una llamada directa a la función `delete` da `NOT_APPROVED`. Lo mismo ocurre con una aprobación vencida. Los elementos que quedan los devuelve `reconcile` a `VERIFIED`. Si pasa como `claim` el ARN de la propia ejecución detenida (figura en el ledger), se rechaza cuando esa ejecución no está en `RUNNING`. También se rechaza cuando no se puede leer el estado de la ejecución.

El token de tarea se borra en estos casos. Cuando la aprobación se cumple y cuando se rechaza la aprobación de la misma identidad que inició (ambos por la función `approval`). Después de que se rechace la aprobación, se agote el tiempo o falle la ejecución (en el archivado, la función `summarize`; en la ingesta, la función `ingest`). Los tokens que quedan porque la ejecución no llegó hasta ahí los borra la función `watchdog` cuando ha pasado el tiempo del límite de la aprobación más 1 hora. El parámetro de Parameter Store que contiene el token está cifrado con la clave de KMS administrada por el cliente de la pila (salida `ApprovalTokenKeyArn`).

Además de en Parameter Store, el token está en la entrada de la ejecución de Step Functions (la carga que `RequestApproval` pasa a la función Lambda). No se ha comprobado si el token permanece en el historial de la ejecución (`GetExecutionHistory`). Si permanece, una identidad con el permiso `states:GetExecutionHistory` puede leer el token sin permisos de Parameter Store ni de KMS. `states:SendTaskSuccess` y `states:SendTaskFailure` no se pueden limitar a un recurso en IAM ([referencia de autorización de Step Functions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), comprobada el 2026-11-26) y, por tanto, no se pueden restringir a las ejecuciones de esta máquina de estados. Quien tenga el token puede aprobar esa ejecución. Por eso, a un rol que no deba aprobar no le permita `states:GetExecutionHistory`, además de `states:SendTaskSuccess` y `states:SendTaskFailure`.

### Ejemplo de roles de quien aprueba y de quien inicia
Hay un orden para crearlos. El rol de auditoría se crea antes del despliegue, porque se pasa su ARN en `AuditPrincipalArn` y la política de la clave lo nombra. La instrucción de `kms:Decrypt` del rol de quien aprueba se crea después del despliegue, porque el `ApprovalTokenKeyArn` de `Resource` está en las salidas de la pila ya desplegada. La primera versión de la instrucción puede poner `Resource` como `key/*` (todas las claves de KMS de la cuenta) y acotarla con la condición `kms:ViaService`. Cuando tenga la salida, sustitúyalo por `ApprovalTokenKeyArn`. En la comprobación del 2026-12-08, los roles de quien aprueba y de quien inicia se crearon por separado y se asumieron en sesiones distintas de la misma cuenta, y funcionó.

Un ejemplo de política de IAM para el rol de quien aprueba. No conceda `StartExecution` a este rol.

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

Un ejemplo para el rol de quien inicia. Deniega de forma explícita la aprobación y la lectura del token.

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

No asigne a la vez a la misma persona el rol de quien aprueba y el de quien inicia. En una organización donde una misma persona puede usar ambos roles, esta separación solo se puede mantener con las normas de operación de la organización (separar la solicitud de la aprobación).

## Detección de manipulación de los registros de aprobación

El ledger y los manifiestos son datos que puede reescribir cualquier identidad con permiso para escribir en la tabla o en el bucket. Si se puede reescribir quién aprobó o cuál es la suma de comprobación de un archivo, la función `delete` sigue esa reescritura. Con `ApprovalSigning=true` (valor predeterminado), cada aprobación aceptada se firma con una clave asimétrica de AWS KMS y se encadena con la firma anterior, y la función `delete` verifica esa firma antes de borrar. El diseño amplía dos mecanismos publicados. La [validación de integridad de los archivos de registro de CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) firma archivos digest cada hora, y esa firma incluye la firma del digest anterior ([validación propia](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)). En la [firma asimétrica de AWS KMS](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/), la política de la clave decide quién puede firmar, y las llamadas a [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) se registran en CloudTrail. El método detecta cambios, no los impide. Este patrón no usa ajustes de retención como S3 Object Lock.

### Contenido de la firma, quién firma y quién verifica

Cuando la función `approval` acepta una aprobación (tras comprobar a quien aprueba y antes de poner ningún elemento en `APPROVED`), crea una carga JSON normalizada (claves en orden ascendente, sin espacios, UTF-8, sin números de coma flotante) y firma su SHA-256 con la clave de la pila (`ECC_NIST_P256`, `ECDSA_SHA_256`). La carga consta de `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (el mismo valor que se escribe en el ledger), `manifestKey`, `manifestSha256` (SHA-256 de los bytes del manifiesto guardado), `items` (ordenados por clave, con key, size, ETag, sha256 y crc64nvme tal como están en el ledger) y `prevSignature`. El registro `manifests/<runId>-approval-signed.json` contiene la carga, `payloadSha256`, la `signature` en base64, `keyId` y `signingAlgorithm`. Cada elemento aprobado del ledger recibe `approvalSigKey` y `approvalPayloadSha256`.

`prevSignature` es la firma del comienzo de la cadena, es decir, la del elemento `#CHAIN`/`head` del ledger. El comienzo se mueve con una actualización condicionada a la firma anterior, de modo que dos aprobaciones simultáneas nunca apuntan a la misma firma anterior. La parte que pierde lee el nuevo comienzo y vuelve a firmar, hasta 10 veces; si se agotan, la aprobación falla y nada pasa a `APPROVED`. El reintento de la misma aprobación (Step Functions reintenta la tarea) reutiliza, como el que escribió el primer intento, solo el registro de la misma ejecución y del mismo aprobador. La aprobación de una ejecución que continúa el mismo `runId` con `resume` no reescribe el registro anterior, sino que se añade a la misma cadena como el registro de la ronda siguiente, `manifests/<runId>/resume-<n>-approval-signed.json` (`n` desde 2; el límite está en «Recuperación de un borrado interrumpido»). El manifiesto de esa ronda tampoco sobrescribe `manifests/<runId>.json` de la primera ronda, sino que se escribe en `manifests/<runId>/resume-<n>.json` (la lista de elementos, en `resume-<n>-items.json` en el mismo lugar), y el `manifestKey` del registro lo señala. En `runId` no se admite `/`, así que ninguna otra ejecución escribe en esta clave.

| Operación | Identidad | Mecanismo que lo impone |
|---|---|---|
| `kms:Sign` | Solo el rol de la función `approval` | La política de la clave. La instrucción de la raíz de la cuenta no incluye `kms:Sign` ni `kms:CreateGrant`. Sin embargo, una identidad con permiso para `kms:PutKeyPolicy` puede reescribir la política de la clave y permitir firmar (la fila «Administración de la clave» de esta tabla) |
| `kms:Verify`, `kms:GetPublicKey` | El rol de la función `delete`, el rol de la función `ingest` si se desplegó la ingesta (sin `kms:Sign`) y `AuditPrincipalArn`, si se definió | La política de la clave y los mismos permisos en la política de IAM del rol |
| Administración de la clave | La raíz de la cuenta (incluidos el cambio de la política de la clave `kms:PutKeyPolicy` y la programación del borrado `kms:ScheduleKeyDeletion`) | CloudTrail registra `PutKeyPolicy` y `ScheduleKeyDeletion` |

Antes de `DeleteObject` (después de comprobar el claim y el período de vigencia), la función `delete` lee el registro al que apunta el elemento, recalcula el digest a partir de `payload`, llama a `kms:Verify` con el ID de la clave de la pila (el `keyId` del archivo se puede reescribir y no se usa) y coteja el elemento del ledger con el elemento firmado. Se comparan `approvedBy`, `approvedAt`, el ARN de la ejecución, `requestedBy`, size, ETag y las sumas de comprobación. Si falta el registro, `kms:Verify` falla (o no se alcanza) o algo difiere, en todos los casos devuelve `NOT_APPROVED` (status `approval signature invalid`) y no borra nada. Con `ApprovalSigning=false` no se crea la clave y las funciones `delete` e `ingest` no verifican ninguna firma.

Coste: una clave asimétrica de KMS, un `Sign` por aprobación y un `Verify` por cada archivo cuyo borrado solicita la función `delete` (los registros verificados se guardan en caché dentro de una llamada, y una llamada trata un archivo). Aquí no se escriben precios. Compruebe la región y la fecha y tómelos de [Precios de AWS KMS](https://aws.amazon.com/kms/pricing/). Lo que se comprobó en AWS está en «Resultado de la comprobación de la firma de aprobación» del «Registro de mediciones».

### Guardar la clave de firma

La clave de firma permanece aunque elimine la pila (`DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`). El motivo: si la clave desaparece, los registros de firma del bucket de archivado que queda ya no se pueden verificar con `kms:Verify`. Tenga en cuenta estos 5 puntos.

- La cuota mensual de la clave continúa. El precio de AWS KMS es de 1 dólar estadounidense al mes por clave (prorrateado por horas; las claves asimétricas cuestan lo mismo). Las solicitudes de firma y verificación se facturan aparte ([Precios de AWS KMS](https://aws.amazon.com/kms/pricing/), comprobado el 2026-12-08. Los precios cambian, compruebe la región y la fecha). No se factura por las claves cuyo borrado está programado (la misma página)
- El alias (`alias/<stack>-approval-signing`) desaparece junto con la pila. Antes de eliminar la pila, anote el ID de la clave de la salida `ApprovalSigningKeyArn`. Después de eliminarla, busque en la lista de `aws kms list-keys` la clave con la descripción `Signs the <stack> approval records`
- Una actualización que pone `ApprovalSigning` en `false` también deja la clave. Según AWS, `Retain` también se aplica cuando una actualización de la pila saca el recurso de la pila ([DeletionPolicy attribute](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-attribute-deletionpolicy.html), comprobado el 2026-12-08). En un sistema real, la actualización de `true` a `false` eliminó el alias y dejó la clave, y la de `false` a `true` creó una clave nueva (2026-12-08, 1 vez. Se comprobó en los eventos de la pila)
- Si cambia `ApprovalSigning` de `true` a `false` y otra vez a `true`, se rechazan todas las ingestas aprobadas antes del cambio. Las funciones `delete` e `ingest` llaman a `kms:Verify` con la clave de la variable de entorno de la función (la clave actual de la pila), y no con el `keyId` del registro de firma (se comprobó leyendo la implementación). En un sistema real, los 10 archivos de 2 ingestas aprobadas antes del cambio se rechazaron con `NOT_APPROVED`, motivo `APPROVAL_SIGNATURE_INVALID` (`kms:Verify failed: KMSInvalidSignatureException`) (2026-12-08). El rechazo de `delete` en el archivado se dedujo leyendo el código de la misma verificación y no se observó en un sistema real. Haga el cambio cuando no haya ejecuciones esperando aprobación. Después del cambio, para las ingestas y los borrados aprobados pero aún no ejecutados, vuelva a empezar desde la aprobación (en el archivado, `reconcile` y `resume`; en la ingesta, un `runId` nuevo). No se ha comprobado si los registros anteriores al cambio se pueden verificar con la clave antigua
- Cuando ya no haga falta, programe su borrado con `aws kms schedule-key-deletion --key-id <ID de la clave>` después de que termine el período de conservación de los registros de aprobación

Justo después del despliegue, obtenga la clave pública y guárdela en un lugar distinto del bucket de archivado (por ejemplo, una cuenta de auditoría). Con la clave pública se puede verificar con `tools/verify_approval_chain.py --offline-public-key` incluso después de que la clave haya desaparecido.

```bash
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
```

### Ejecutar la herramienta de auditoría

`tools/verify_approval_chain.py` enumera todos los `*-approval-signed.json` y las claves de las rondas de `resume` (`<runId>/resume-<n>-approval-signed.json`) y los recorre en el orden de la cadena (el orden en que cada registro tiene en `prevSignature` la firma del anterior; el primero es el registro con `prevSignature` vacío). No los ordena por `approvedAt`. En las aprobaciones simultáneas, `approvedAt` se toma antes de actualizar con condición el comienzo de la cadena, así que dos aprobaciones con unos milisegundos de diferencia pueden quedar encadenadas en orden inverso al de la hora. Los registros que no se pueden recorrer (bifurcación, hueco, `prevSignature` reescrito) se añaden al final por orden de hora y se informa de un `BREAK` de `prevSignature`. Para cada registro se comprueba lo siguiente.

- Que la firma se puede verificar
- Que `prevSignature` es igual a la firma del registro anterior
- Que la última firma es igual al comienzo de la cadena del ledger
- Que el valor de `manifestSha256` recalculado a partir del manifiesto al que apunta el `manifestKey` del registro es igual al del registro. La primera ronda es `manifests/<runId>.json` y las rondas de `resume` son `manifests/<runId>/resume-<n>.json`. Como cada ronda se coteja con su propio manifiesto, `resume` no produce un `BREAK` de la ronda anterior
- Que, para los archivos que enumera el registro, el tamaño, la ETag y la suma de comprobación de los elementos del ledger son iguales a los valores del momento de la firma. Es `BREAK` que falte el elemento del ledger, que falte el tamaño o la ETag, o que un valor sea distinto. Los elementos que se volvieron a aprobar en una ronda posterior se comparan con el registro de la ronda posterior. Un elemento que no pertenece a ningún registro también es `BREAK`. La herramienta de auditoría no compara `approvedBy`, `approvedAt`, el ARN de la ejecución, `requestedBy` ni `reference` (la función `delete` sí los compara)

Muestra una línea `OK` o `BREAK` por registro, y si uno solo está roto termina con código de salida 1. Hacen falta `s3:GetObject` y `s3:ListBucket` del bucket de archivado, `dynamodb:GetItem` del ledger (1 vez por cada archivo que enumera el registro; 1.000 veces para 1.000 archivos) y `kms:Verify` (no hace falta con `--offline-public-key`).

Cómo leer la salida (el texto de la salida es el de `tools/verify_approval_chain.py`).

| Salida | Significado | Qué mirar |
|---|---|---|
| `OK    <runId> <hora de aprobación> approver=... files=<número>` (por registro) y, al final, `OK    chain head matches the last record (<N> records)` | Coinciden las firmas, la cadena, los manifiestos y los valores del ledger de todos los registros, y la última firma es igual al comienzo de la cadena | Nada |
| `BREAK <runId> ...: manifest differs from manifestSha256` | El manifiesto al que apunta el registro es distinto del de la aprobación | Reescritura o sustitución de ese manifiesto. Sin embargo, en una ejecución que hizo `resume` antes de introducir el cambio que separa los manifiestos por ronda, el registro de la primera ronda apunta al manifiesto ya sobrescrito y da este `BREAK`. Ese registro no se puede reparar, porque no se puede restaurar el manifiesto sobrescrito de la primera ronda |
| `BREAK <runId> ...: prevSignature is not the signature of the record before it` | En el orden de la cadena, no señala la firma del registro anterior | Falta de un registro, sustitución o bifurcación. En la versión que recorre la cadena en orden, no aparece solo por aprobaciones paralelas con unos milisegundos de diferencia |
| `BREAK` de un valor del ledger (falta el elemento, falta el tamaño o la ETag, valor distinto, elemento que no pertenece a ningún registro) | Se reescribió un elemento del ledger después de la aprobación | El elemento del ledger y el registro firmado |

```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```

### Cotejo con CloudTrail

La firma protege el ledger y los manifiestos, no a las personas. Con el cotejo siguiente se enlazan los registros con lo que vio CloudTrail.
1. Use un trail que registre los eventos de administración de `SendTaskSuccess` y los eventos de datos de S3 del Access Point, y active la validación de integridad de los archivos de registro.
2. Ejecute `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>` periódicamente.
3. Compare `approvedBy` del ledger con `userIdentity` del evento `SendTaskSuccess` de la misma ejecución.
4. Compare cada uno de estos 2 pares. El número de elementos con `DELETED` en el ledger con el número de eventos `DeleteObject` del rol de la función `delete`. El número de registros firmados con el número de eventos `kms:Sign` del rol de la función `approval`

### Cuando falla la verificación de la firma

Cuando `kms:Verify`, la lectura del registro de firma o `states:DescribeExecution` fallan de forma transitoria (limitación de peticiones, 5xx), no se intenta borrar y se reintenta (desde 10 segundos, duplicando cada vez, hasta 5 veces). Los archivos cuyos reintentos se agotan permanecen en `APPROVED` y suena `FilesStuckDeletingAlarm`. Esto se distingue de `NOT_APPROVED` (status `approval signature invalid`), que ocurre cuando la firma no coincide (falta el registro o fue reescrito). En el segundo caso, el elemento recibe la marca `approvalCheck=INVALID`, se cuenta en `approvalSignatureInvalid` del archivo de resultado y en la métrica `ApprovalSignatureInvalid`, y suena `ApprovalSignatureInvalidAlarm`. Cuando suene esta alarma, ejecute `tools/verify_approval_chain.py` antes de un `resume`. En los elementos de la ingesta no se pone la marca `approvalCheck=INVALID` (solo la pone `delete`). Un elemento de la ingesta cuya firma no coincide no hace sonar `ApprovalSignatureInvalidAlarm` (descripción deducida de la implementación; no se observó en un sistema real que la alarma no suene). Los fallos de la ingesta se ven en `notCopied` del resultado y en `IngestNotCopiedAlarm`. Después de cambiar `ApprovalSigning`, todos los elementos aprobados antes del cambio se rechazan de esta forma ([Guardar la clave de firma](#guardar-la-clave-de-firma)). El elemento del ledger sigue en `INGEST_APPROVED` y no recibe motivo, así que lea la causa en la salida de la ejecución y en el registro de la función `ingest` (`kms:Verify failed`).

### Lo que no se puede detectar

- Una identidad que pueda actuar como el rol de la función `approval` puede llamar a `kms:Sign` y firmar un registro nuevo válido.
- Si se elimina la cuenta entera, desaparecen juntos los registros, el ledger y la clave.
- Un cambio se descubre en la siguiente llamada a `delete` para ese archivo o en la siguiente auditoría, no en el momento del cambio.
- `approver` y `requestedBy` son valores declarados por quien llama. La firma fija esos valores, pero no demuestra que sean correctos.
- Si se borra el elemento del comienzo de la cadena del ledger, la siguiente aprobación se acepta y se borra el archivo, porque la función `delete` no comprueba que la cadena continúe. El `prevSignature` de ese registro está vacío y solo la herramienta de auditoría informa de `BREAK`
- La firma de la aprobación no fija la existencia de la copia. La existencia y el cotejo de la copia los ve la comprobación justo antes del borrado (etapa 8 de «Flujo de procesamiento»)
- Con `EnableArchiveVersioning=false` (valor predeterminado), un registro de firma sobrescrito o borrado no se puede recuperar del bucket de archivado. Si necesita recuperar los registros tras una detección por la firma, active el versionado

## Operación y puesta en producción

### Política del Access Point tras el despliegue

Esta pila no crea un Access Point (recibe uno existente por parámetro) y tampoco administra su política. La política se asocia después del despliegue. El script genera, a partir de los ARN de rol de las salidas de la pila, una política que permite `s3:DeleteObject` solo al rol de la función `delete` y `s3:PutObject` solo a los roles de la restauración. Si se desplegó la ingesta, también se incluyen los 2 roles de la ingesta que figuran en las salidas (la función para leer y listar, la máquina de estados para escribir).

En la misma cuenta, el flujo funcionó incluso sin política, solo con los roles de IAM de la pila (véase «Comportamiento confirmado en ejecuciones reales de extremo a extremo»). Por tanto, la política no es un requisito para que funcione, sino una restricción adicional de permisos. Sin embargo, una política con solo Allow no deniega acciones de otras identidades que no figuran en la política (y que IAM permite). No se midió si otro rol de la misma cuenta (por ejemplo, uno con `s3:*`) puede ejecutar `DeleteObject` a través del Access Point. En producción, limite las identidades que pueden usar el Access Point con políticas de IAM, políticas de control de servicios y la política del Access Point.

```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
```

Si el Access Point ya tiene una política, se sobrescribe. Combínela antes con las instrucciones existentes. Cuando empiece a usar la ingesta (cuando defina `IngestSourceBucketName`), vuelva a generar la política y asóciela para que incluya los roles de la ingesta.

### Imagen de Fargate

Compile la imagen de Fargate solo si procesa archivos de más de 5 GiB. Se compila en la raíz del repositorio, se sube a su propio repositorio de ECR y se indica en `FargateImageUri`. Si está en el directorio del patrón (donde lo dejó el `cd` del paso 1), vuelva primero a la raíz.

```bash
cd <raíz del repositorio>
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
aws ecr describe-images --repository-name <repositorio> --image-ids imageTag=<tag> \
  --query 'imageDetails[0].imageDigest' --output text   # Obtenga el digest después del push
```

La tarea con esta imagen escribe en el ledger las sumas de comprobación de los archivos de más de 5 GiB, y los valores escritos son el fundamento del borrado. Tenga en cuenta lo siguiente.

- Para `FargateImageUri` recomendamos la forma `<URI del repositorio>@sha256:<digest>`. Una etiqueta se puede reasignar a otra imagen. Si indica una etiqueta, haga inmutables (immutable) las etiquetas del repositorio de ECR. La plantilla solo acepta referencias con etiqueta o con digest
- La imagen base del Dockerfile está fijada por digest, y las dependencias de Python están fijadas, incluidas las transitivas, por versión y hash (`pip install --require-hashes --no-deps`). El procedimiento de actualización está en los comentarios del comienzo de `fargate/Dockerfile` y `fargate/requirements.txt`
- Cuando actualice la imagen base, actualice las dependencias o cambie `shared/archive_verify/`, vuelva a compilar la imagen, súbala y actualice `FargateImageUri`

### Requisitos para el despliegue y la operación

La tabla siguiente recoge las condiciones del lado de AWS que deben cumplirse para que este patrón funcione. También sirve como lista de comprobación cuando cambie la plantilla o lo traslade a otro mecanismo. La columna «Tratamiento en el patrón» indica cómo cumple el patrón cada condición.

| # | Condición | Síntoma si no se cumple | Tratamiento en el patrón |
|---|---|---|---|
| 1 | Con `selection=ATIME`, el rol de la máquina de estados de archivado puede invocar la función de ONTAP REST | Falla en la etapa de selección | Se concede `lambda:InvokeFunction` al rol |
| 2 | La función de ONTAP REST puede manejar el certificado del endpoint de administración de FSx for ONTAP. Este certificado no está firmado por una CA pública | Si siempre se verifica TLS, falla con `CERTIFICATE_VERIFY_FAILED` | El parámetro `OntapVerifySsl` (`false` por defecto). Mientras sea `false`, las credenciales de ONTAP se envían por una conexión que no autentica al otro extremo (la ruta está dentro de la VPC) |
| 3 | Una solicitud de recuperación duplicada se trata como una recuperación en curso. La solicitud duplicada da HTTP 409 `RestoreAlreadyInProgress`, y la integración con el SDK de Step Functions la devuelve como `S3.S3Exception` | Un `Catch` con `S3.RestoreAlreadyInProgressException` no coincide y el archivo falla | Se captura `S3.S3Exception` y se dirige a la espera de la finalización |
| 4 | El rol de la máquina de estados puede configurar el destino de entrega de los registros | El despliegue falla con `The state machine IAM Role is not authorized to access the Log Destination` | Se conceden al rol `logs:CreateLogDelivery` y otros |
| 5 | Las funciones `delete` y `restore` tienen `s3:ListBucket`. A las identidades que no lo tienen, `HeadObject` sobre una clave inexistente les devuelve 403 en lugar de 404 | Los reintentos tras el borrado y `reconcile` fallan con 403 | Se permite `s3:ListBucket` tanto en IAM como en la política del Access Point |
| 6 | Una alarma de CloudWatch puede publicar en un tema cifrado con KMS. Hace falta un permiso para `cloudwatch.amazonaws.com` tanto en la política de la clave como en la del tema | La notificación de la alarma falla con `CloudWatch Alarms is not authorized to perform: SNS:Publish` | Hay una instrucción en las políticas de la clave y del tema |
| 7 | El rol de la máquina de estados tiene `events:PutRule` y otros que necesita el estado `ecs:runTask.sync`. Aunque no se use Fargate (`FargateImageUri` vacío), se comprueba al crearla porque la definición contiene este estado | El despliegue falla con `is not authorized to create managed-rule` | El permiso está fuera de la condición `UseFargate` |
| 8 | En el Access Point de una SVM unida a Active Directory, para las operaciones de datos se alcanza el controlador de dominio de AD | Si no se alcanza el controlador de dominio, desde unos 3 a 5 minutos después `ListObjectsV2`, `GetObject` y `PutObject` sobre el Access Point fallan no con `AccessDenied` sino con `InvalidBucketState` ("The request is not valid for the current state of the bucket"), y `HeadBucket` devuelve alternativamente éxito y `409 Conflict` (ONTAP 9.19.1P4D1, 2 observaciones). Al restablecer la regla, se recuperó en menos de 5 minutos. En otro sistema de archivos (ONTAP 9.19.1P4D3, 2026-12-09, 1 vez), los fallos empezaron 65 segundos después de borrar la regla, y tras restablecerla `CopyObject` y `PutObject` siguieron fallando de forma intermitente hasta unos 18 minutos | El patrón no tiene un tratamiento específico. Mantenga la ruta al controlador de dominio (grupo de seguridad). Un `HeadBucket` correcto no es prueba de alcance |

### Lista de comprobación antes de producción

La tabla siguiente reúne los puntos que se comprueban en orden antes de usar `dryRun=false` en un volumen de producción. Sustituya los nombres de parámetros, `<stack>`, `<runId>` y similares de los comandos por los valores de su entorno. Los valores esperados que dicen «no medido» no se midieron en este patrón. Compruébelos antes de seguir.

#### Conexión y permisos

| Punto | Cómo comprobarlo | Resultado esperado | Qué hacer si falla |
|---|---|---|---|
| `NetworkOrigin` y estado del Access Point | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Lifecycle:Lifecycle,Vpc:S3AccessPoint.VpcConfiguration.VpcId}'` | `Lifecycle` del Access Point de destino es `AVAILABLE` y `Vpc` es `null` (origen en Internet). Con origen en una VPC no lo alcanzan las funciones Lambda ni Step Functions que llaman desde fuera de la VPC (según la documentación de AWS. Ejecución en este patrón no medida; motivo: fuera del alcance) | `NetworkOrigin` no se puede cambiar tras la creación. Cree un Access Point con origen en Internet y sustituya `AccessPointAlias` y `AccessPointArn` |
| Usuario del sistema de archivos del Access Point | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].{Name:Name,Identity:OntapConfiguration.FileSystemIdentity}'`. Lea `Type` de `Identity` (`UNIX` o `WINDOWS`) y `Name` de `UnixUser` o `WindowsUser` | Si se usa UNIX root, un usuario distinto de root o un usuario de Windows está decidido en [Usuario del sistema de archivos del Access Point](#usuario-del-sistema-de-archivos-del-access-point). Con un usuario distinto de root, los archivos que no se pueden borrar quedan en `DELETING` (la medición con `pcuser` está en el «Registro de mediciones») | El usuario no se puede cambiar tras la creación. Vuelva a crear el Access Point |
| Si la política del Access Point detiene a otras identidades | Después de asociar la política, con un rol de la misma cuenta ajeno a esta pila (uno con `s3:*`), ejecute con un solo archivo de prueba `aws s3api delete-object --bucket <AccessPointAlias> --key <clave de prueba>` (no con un archivo de producción) | `AccessDenied` (no medido; motivo: tiempo. El «Registro de mediciones» solo llega hasta «funciona sin política») | Si tiene éxito, la política con solo Allow no detiene a otras identidades. Añada una instrucción `Deny` (`aws:PrincipalArn` con `ArnNotEquals`) y compruebe de nuevo que con el rol de la pila funciona y con otro rol da `AccessDenied` |
| Los roles de quien aprueba y de quien inicia están separados en IAM | `aws iam simulate-principal-policy --policy-source-arn <rol de quien inicia> --action-names states:SendTaskSuccess ssm:GetParameter --resource-arns '*'`, y de la misma forma para el rol de quien aprueba con `states:StartExecution` | Al rol de quien inicia no se le permite `states:SendTaskSuccess`. Al rol de quien aprueba no se le permite `states:StartExecution` | Separe los permisos. Si no se pueden separar, informe a quien aprueba de que `approver` y `requestedBy` son valores declarados y cotéjelos después con `userIdentity` de CloudTrail |
| Permisos de las credenciales de ONTAP | Que el usuario del secreto no sea un administrador sino un usuario con un rol REST que solo permita leer los archivos del volumen de destino (`security login rest-role create -role <rol> -api "/api/storage/volumes/<volume-uuid>/files" -access readonly -vserver <svm>`) | Un dry run con `selection=ATIME` y `maxFiles` 1 pasa (el funcionamiento con este rol no se midió; motivo: tiempo) | Si no pasa, lea en el registro de `ontap_rest` la API rechazada y decida el alcance mínimo que añadir al rol. Si decide usar un usuario administrador, explique a quienes aprueban el motivo y el alcance |
| Verificación del certificado del endpoint de administración de ONTAP | Lea el valor de `OntapVerifySsl`. Con `false`, compruebe los destinos de `OntapRestSecurityGroup` | Mientras sea `false`, el tráfico saliente va solo al puerto 443 del endpoint de administración de ONTAP y a las rutas hacia servicios de AWS. La configuración que verifica el certificado (`true`) no se puede usar con el despliegue actual (la función lee un certificado de la variable de entorno `ONTAP_CA_CERT_PATH`, pero la plantilla no tiene ningún ajuste que pase un certificado. No medido; motivo: no se ha empezado técnicamente) | Restrinja el tráfico saliente. Si hace falta verificar, incorpore un cambio que pase el certificado a la función y compruebe antes si funciona con el certificado de FSx for ONTAP |
| Tráfico entrante permitido hacia el endpoint de administración de ONTAP | Obtenga el ID con `aws cloudformation describe-stack-resources --stack-name <stack> --logical-resource-id OntapRestSecurityGroup --query 'StackResources[0].PhysicalResourceId'` y compruebe que la regla de entrada del grupo de seguridad de las interfaces de red de FSx for ONTAP tiene el 443 desde ese ID | La regla de entrada existe. Un dry run con `selection=ATIME` (`maxFiles` 1) pasa | Añada la regla. Mientras falle por tiempo agotado, no siga repitiendo (no aumente los fallos de autenticación en ONTAP) |
| Ruta de red | Compruebe a qué llegan `ontap_rest` y Fargate, como en [Requisitos de red](#requisitos-de-red). `ontap_rest` no debe estar en una subred pública | Un dry run con `selection=ATIME` y `maxFiles` 1 y un dry run con un archivo de más de 5 GiB pasan | Añada la ruta (NAT o endpoint de VPC). Una Lambda en una subred pública no sale al exterior |
| Versionado del bucket de archivado | `aws s3api get-bucket-versioning --bucket <ArchiveBucketName>` | Con `EnableArchiveVersioning=true`, `Enabled`; con `false` (predeterminado), `Suspended` (2026-12-08, 1 vez con `false`). En un bucket `Suspended`, `DeleteObject` añade un marcador de borrado `null` que no conserva la versión anterior | Si quiere poder deshacer sobrescrituras y borrados de los registros de firma y de las copias, actualice con `EnableArchiveVersioning=true` |
| ACL del directorio padre para la ingesta (estilo NTFS) | Lea `icacls \\<nombre DNS de la SVM>\<nombre del recurso compartido>\<directorio padre>` desde Windows, o el endpoint de ONTAP REST `/api/protocols/file-security/permissions/<UUID de la SVM>/<ruta codificada como URL>`. | El usuario del Access Point (o su grupo) tiene un ACE con el permiso Modify y herencia (`(OI)(CI)`). El propietario de un archivo ingerido es el usuario del Access Point, y la ACL se hereda del directorio padre (ONTAP 9.19.1P4D3, 2026-12-09, grupo de trabajo y unida a AD, 3 veces o más cada uno). | Si una ingesta falla con `AccessDenied` y no crea nada, ponga al usuario del Access Point en la ACL del directorio padre. En un servidor de grupo de trabajo donde `icacls /grant` falla con un error de traducción, escriba la DACL pasando la SID directamente ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)). |
| Auditoría de ONTAP (estilo NTFS) | Lea `curl -sk --user fsxadmin "https://<endpoint de administración>/api/protocols/audit?svm.name=<nombre de la SVM>&fields=*"` y la SACL del directorio padre con ONTAP REST. | `enabled` es `true`, `events.file_operations` es `true`, y `log_path` es un volumen de registros en una ruta de unión. Bajo un directorio padre con SACL, `CopyObject` se registra como 4656 (Create Object) con `Source=HTTP` y solo una SID. Bajo un directorio padre sin SACL, hay 0 registros (ONTAP 9.19.1P4D3, 2026-12-09, 3 veces o más cada uno). | Si no hay registro, compruebe la SACL del directorio padre, si la auditoría está `enabled` y si cerró el registro. Cree el volumen de registros por separado ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)). |
| Usuario UNIX de LDAP (estilo UNIX. ns-switch y caché) | `curl -sk --user fsxadmin "https://<endpoint de administración>/api/name-services/ldap?svm.name=<nombre de la SVM>&fields=*"`, `curl -sk --user fsxadmin "https://<endpoint de administración>/api/svm/svms/<UUID de la SVM>?fields=nsswitch"`, `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle,LifecycleTransitionReason.Message]'` | `schema` de la configuración LDAP es `RFC-2307`, `servers` y `base_dn` apuntan a su LDAP, y `passwd` y `group` del ns-switch contienen ambos `ldap`. El Access Point con el nombre indicado está `AVAILABLE`. El propietario del archivo ingerido es el `uidNumber` y el `gidNumber` de LDAP (ONTAP 9.19.1P4D3, 2026-12-09, 3 veces o más). Aun con LDAP detenido, las operaciones de datos de un usuario ya resuelto continuaron durante 32 minutos 25 segundos (96/96), pero el cambio de `uidNumber` no se reflejó | Si está en `FAILED`, lea por orden el nombre, la configuración LDAP y el ns-switch ([Cómo interpretar un Access Point de LDAP en estado FAILED](#cómo-interpretar-un-access-point-de-ldap-en-estado-failed)). Si en su operación cambia `uidNumber`, compruebe que se refleje por el propietario del archivo. No se midió cómo forzar que se refleje |
| Política de confianza con una identidad OIDC como quien llama | `aws iam get-role --role-name <nombre del rol> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 dígitos> --name <nombre del Access Point>` | Las condiciones de la política de confianza son solo las claves de condición predeterminadas de IAM para OIDC, como `aud` y `sub`. Con el token de un usuario no permitido, la asunción es `AccessDenied` (3/3). La política del Access Point permite el rol por su nombre y deniega a todos los demás (2026-12-09, 3 veces cada una) | Si se escriben grupos (como `cognito:groups`) en la condición, `create-role` lo rechaza con `MalformedPolicyDocument` (2 veces). Restrinja con `sub` o separe los clientes de la aplicación (lo segundo no se midió. Motivo: tiempo). Una asunción fallida no quedó en el trail usado, así que distinga la causa por el error del lado del cliente |
| ACE de auditoría NFSv4 (estilo UNIX) | `curl -sk --user fsxadmin "https://<endpoint de administración>/api/protocols/nfs/services/<UUID de la SVM>?fields=protocol"`, `nfs4_getfacl <ruta del directorio padre>`, `curl -sk --user fsxadmin "https://<endpoint de administración>/api/protocols/audit?svm.name=<nombre de la SVM>&fields=*"` | `v40_features.acl_enabled` y `v41_features.acl_enabled` son `true`, el padre tiene el ACE de auditoría `U:fdSF:EVERYONE@` y la auditoría está `enabled`. La vía S3 se registra como `4656` (Create Object) y `4663` (Read Object), con `Source=HTTP` y uid y gid numéricos. Bajo un padre sin ACE de auditoría hay 0 registros (ONTAP 9.19.1P4D3, 2026-12-09, 3 veces cada una) | Active la ACL NFSv4 antes de usar `nfs4_setfacl` (por omisión es `false`). Si la lectura NFS da 0 registros, descarte la caché de páginas del cliente y vuelva a leer. Lea después de cerrar el registro ([Pasos para auditar con ACE de auditoría NFSv4 en un volumen UNIX](#pasos-para-auditar-con-ace-de-auditoría-nfsv4-en-un-volumen-unix)) |
| Eventos de datos de CloudTrail (registro de quien llama a la ingesta) | Ejecute `aws cloudtrail get-event-selectors --trail-name <nombre del trail>` y compruebe que se cubre `AWS::S3::AccessPoint`. | Los registros del bucket de S3 de entrega conservan `userIdentity` de `CopyObject`, la clave de destino y `x-amz-copy-source`. El retraso desde el evento hasta el archivo de registro fue de 457 segundos como máximo (122 eventos, unida a AD) y de 301 segundos como máximo (36 eventos, grupo de trabajo). El usuario del sistema de archivos no aparece. | CloudTrail registra estos eventos solo después de activarlos, así que actívelos antes de la ingesta. Durante el retraso, un registro que aún no ha llegado no significa que la ingesta haya fallado. |

#### Aprobación, borrado y restauración

| Punto | Cómo comprobarlo | Resultado esperado | Qué hacer si falla |
|---|---|---|---|
| Entrada de la primera ejecución | Escriba `storageClass` en la entrada. Ponga `maxFiles` en 20. No escriba `dryRun` | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query StorageClass` del objeto de `archiveKey` del ledger coincide con la clase elegida | Si se copió con otra clase, esa copia genera el precio del período mínimo de almacenamiento. Bórrela y repita con un `runId` nuevo |
| Suscripción de los correos de notificación | `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> --query 'Subscriptions[].SubscriptionArn'` | Sin `PendingConfirmation`. Llega el correo de solicitud de aprobación del dry run. En una pila de prueba que no puede recibir correo, `PendingConfirmation` permanece y la aprobación pasa con el token de Parameter Store (2026-12-08, 1 vez) | Pulse el enlace de confirmación de la suscripción. Si no llega, compruebe el filtro de correo no deseado y que el destino es un destino compartido. En producción, use un destino compartido que pueda recibir correo |
| Configuración de la alarma de aprobaciones en espera | `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters[?starts_with(ParameterKey, 'Approval')].[ParameterKey,ParameterValue]"` | `ApprovalAlarmHours` es menor que `ApprovalTimeoutHours` (por defecto 24 y 72) | Si `ApprovalAlarmHours` es igual o mayor que `ApprovalTimeoutHours`, la alarma no suena hasta que la espera de la aprobación termina por tiempo. Reduzca `ApprovalAlarmHours` y actualice |
| Rechazo de la autoaprobación | Apruebe con la misma identidad que inició (`send-task-success`) | `APPROVAL_REFUSED` y nada pasa a `DELETED` | Compruebe que `RequireSeparateApprover` es `true` |
| Cambio durante la espera de la aprobación | No en un dry run, sino en un volumen de prueba, reescriba un archivo por NFS antes de la aprobación | Tras la aprobación, ese archivo queda como `CHANGED` | Compruebe `etag` y `size` en el ledger y lea el registro de la función `delete` |
| `selection=ATIME` después de un dry run | Después de un dry run con `selection=ATIME` (`olderThanDays` de 1 o más), ejecute otra vez `selection=ATIME` con la misma entrada. Lea el ajuste del volumen con `GET /api/private/cli/volume?volume=<nombre del volumen>&fields=atime_update,atime_update_period` (ONTAP REST) | La segunda vez son 0 archivos (en un volumen con `atime_update=true` y `atime_update_period=0`, 3 de 3 veces. El atime de los archivos leídos pasa a la hora actual). Hay un retraso de más de 7 segundos y como máximo 28 segundos entre la lectura y la aparición del nuevo atime en el listado de archivos de ONTAP | Si quiere seleccionar los mismos candidatos en producción, use `selection=MTIME`. A veces la selección es de 0 archivos justo después de devolver el atime tras un dry run, y las 2 observaciones no se explican (se seleccionaron a los 8 y 80 segundos) |
| Pasada completa de la restauración | Borre un archivo pequeño y ejecute `restore`. A continuación, con archivos de prueba, haga un contraste en el que escribe en el Access Point la misma clave con otro contenido y luego restaura, y otro en el que borra la copia del bucket de archivado y luego restaura | `RESTORE_VERIFIED`, y se escriben `reapply.sh` y `manifests/<runId>-restore-<restoreRunId>-result.json`. La duración se acerca a la medición de la clase y el `tier` elegidos (sección de restauración). Si ya existe la misma clave, el elemento es `EXISTS` y el archivo del volumen conserva el contenido escrito. Si falta la copia, el elemento es `FAILED` (`S3.NoSuchKeyException`), `outcome` es `COMPLETED_WITH_ERRORS` y el ledger sigue en `DELETED` con `restoreOutcome=FAILED` y `restoreError` (2026-12-08, 1 vez cada uno. El motivo de `EXISTS` solo estaba en la salida de la ejecución) | Compruebe la configuración de la espera de la restauración en [Intervalo de espera de la restauración](#intervalo-de-espera-de-la-restauración). Si falta el archivo de resultado, compruebe si la pila es de una versión que lo escribe |
| Verificación de la firma y conservación de la clave pública | `python3 tools/verify_approval_chain.py --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing` (ejecútelo con un Python que tenga `boto3`), `aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64` | Todos los registros están en `OK` y la última línea es `OK    chain head matches the last record (<N> records)`. Las rondas de `resume` también se cotejan con el manifiesto de su ronda y salen `OK` (en la comprobación real del 2026-12-08, en la versión anterior a `resume` la primera ronda dio `BREAK`, y las aprobaciones paralelas con unos milisegundos de diferencia dieron 3 `BREAK`; ambos se corrigieron. La versión corregida solo se probó con pruebas unitarias). El archivo de la clave pública se guardó fuera de la pila | `BREAK` significa que se reescribió el ledger o un registro. Pase a «Sospecha de filtración de las credenciales de quien aprueba o de quien inicia» en [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo) |

#### Supervisión y parada

| Punto | Cómo comprobarlo | Resultado esperado | Qué hacer si falla |
|---|---|---|---|
| Funcionamiento de las alarmas | `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table`; para una alarma, `aws cloudwatch set-alarm-state --alarm-name <nombre de la alarma> --state-value ALARM --state-reason drill` | Todas están en `OK` o `INSUFFICIENT_DATA`. Tras `set-alarm-state` llega el correo de notificación (este cambio de estado dura hasta la siguiente evaluación). Sin embargo, mientras no haya habido ninguna ejecución, no hay datos | Si no llega el correo, compruebe la suscripción del tema, la política del tema y la política de la clave (`cloudwatch.amazonaws.com`) |
| Funcionamiento de `watchdog` | `aws cloudwatch get-metric-statistics --namespace FSxN-S3AP-Patterns --metric-name ApprovalPendingHours --dimensions Name=FunctionName,Value=archive-verify-delete Name=Environment,Value=<stack> Name=UseCase,Value=archive-verify-delete --start-time <hace 3 horas, UTC> --end-time <ahora, UTC> --period 900 --statistics SampleCount` | Cada 15 minutos hay al menos un dato | Compruebe el registro `/aws/lambda/<stack>-watchdog` y la regla de programación |
| Ejercicio de parada | En un volumen de prueba, ejecute `aws stepfunctions stop-execution` después de la aprobación y lea el estado de las ejecuciones hijas con `aws stepfunctions list-map-runs --execution-arn <ARN de la ejecución padre>` | Registre qué ocurre con las ejecuciones hijas al detener la padre (no medido; motivo: tiempo). Los elementos con `APPROVED` permanecen y no se borran con el `claim` de otra ejecución («Registro de mediciones») | Si las ejecuciones hijas no se detienen, incluya en el procedimiento `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. Se levanta con `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| Ejercicio de recuperación del ledger | En un entorno de verificación, compruebe `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` y ejecute `aws dynamodb restore-table-to-point-in-time --source-table-name <stack>-ledger --target-table-name <stack>-ledger-restore-check --use-latest-restorable-time` | `PointInTimeRecoveryStatus` es `ENABLED`. Se crea una tabla con el nombre nuevo (una recuperación crea una tabla nueva) | El procedimiento para devolver los elementos de la tabla recuperada a la original se decide en este ejercicio. Tras comprobarlo, borre la tabla del entorno de verificación |

#### Capacidad, tiempo y costes

| Punto | Cómo comprobarlo | Resultado esperado | Qué hacer si falla |
|---|---|---|---|
| Ejecuciones simultáneas de Lambda | `aws lambda get-account-settings --query 'AccountLimit'` | `UnreservedConcurrentExecutions` es varias veces `MapConcurrency` | Si `Lambda.TooManyRequestsException` continúa, los elementos pasan a `FAILED`. Baje `MapConcurrency` o pida un aumento en Service Quotas |
| `MapConcurrency` | Decida el valor inicial como en [Cómo decidir la concurrencia](#cómo-decidir-la-concurrencia) y, durante la ejecución, observe `NetworkThroughputUtilization` de FSx for ONTAP y la latencia de los clientes del negocio | Uso máximo del 58 % o menos y p99 de los clientes no superior al doble del valor previo a la ejecución | Baje `MapConcurrency` en 1 |
| Intervalo de sondeo de la restauración | Para `RestoreMaxWaitHours`, un `RestorePollMinutes` igual o mayor que el valor de la tabla de [Intervalo de espera de la restauración](#intervalo-de-espera-de-la-restauración) | Igual o mayor que el valor de la tabla. Con la versión que tiene `Rules`, las combinaciones insuficientes (1 minuto con 24 horas o más, por ejemplo) se rechazan al actualizar (la evaluación de `Rules` en el propio CloudFormation no se ha comprobado; pruebe primero con un conjunto de cambios la combinación que se rechaza, `1` y `72`, y la que se acepta, `4` y `72`, 1 vez cada una). Con la versión sin `Rules`, la actualización pasa y la primera restauración falla con `InvalidConfiguration` (2026-12-08, 1 vez). El número real de eventos de un sondeo se obtiene leyendo, después del 1.º y del 2.º sondeo, `aws stepfunctions get-execution-history --execution-arn <ARN de la ejecución hija> --reverse-order --max-items 1 --query 'events[0].id'` y calculando la diferencia | Si es mayor que 14, recalcule el valor mínimo de la tabla |
| Espera de la restauración en la ingesta y vigencia de la aprobación | Cuando la ingesta use una recuperación de S3 Glacier `Standard` o más lenta, estime si (número de archivos ÷ `MapConcurrency`, redondeado hacia arriba) × (duración de la restauración + `RestorePollMinutes`) es menor que `ApprovalValidityHours`. Con `MapConcurrency=1`, es número de archivos × (duración de la restauración + `RestorePollMinutes`) | La estimación es menor que `ApprovalValidityHours`. Como referencia (2026-12-09 a 2026-12-10, 1 ejecución cada una): con `Standard` de S3 Glacier Flexible Retrieval y 5 archivos con `MapConcurrency=5`, la restauración tardó de 3 horas 1 minuto a 3 horas 11 minutos y la ejecución completa 3 horas 30 minutos 26 segundos (`ApprovalValidityHours=1` dio 5/5 `APPROVAL_EXPIRED` y 24 dio 5/5 `INGEST_VERIFIED`). La secuencia con `MapConcurrency=1` tardó 17 horas 31 minutos 14 segundos (5/5 `INGEST_VERIFIED` con 24). Con S3 Glacier Deep Archive y `ApprovalValidityHours=72`, `Standard` tardó 8 horas 30 minutos 35 segundos y `Bulk` 36 horas 31 minutos 36 segundos. Son de un único entorno y no una regla general | Si la estimación supera `ApprovalValidityHours`, suba `MapConcurrency` o aumente `ApprovalValidityHours`. Los archivos rechazados por este motivo aparecen en `approvalExpired` (el cargo de la restauración ya está pagado) |
| Escala y duración | Estime en [Escala y duración](#escala-y-duración), a partir del número de archivos, la duración y el coste de las transiciones de estado | Una ejecución tiene un número de archivos que quien aprueba puede revisar y cabe en la franja horaria prevista | Divida con `prefix`, fije `maxFiles` y repita |
| Decisión del período de conservación | Decida con quienes administran los registros el período de conservación del ledger, de `manifests/`, de las copias de los dry run y de los registros | El período decidido y la forma de borrar al vencer están documentados | Hasta que se decida, no borre el ledger ni `manifests/` |

#### Cambios y retirada

| Punto | Cómo comprobarlo | Resultado esperado | Qué hacer si falla |
|---|---|---|---|
| Comprobar el conjunto de cambios antes de actualizar | En la confirmación del conjunto de cambios de `sam deploy` (`confirm_changeset = true`), lea `aws cloudformation describe-change-set --change-set-name <nombre> --stack-name <stack> --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"` | No hay sustitución del bucket, de la tabla del ledger ni de la clave de KMS | Si hay sustitución, no lo ejecute. Compruebe [Parámetros que no se cambian tras el despliegue](#parámetros-que-no-se-cambian-tras-el-despliegue) |
| Parámetros que no se cambian tras el despliegue | [Parámetros que no se cambian tras el despliegue](#parámetros-que-no-se-cambian-tras-el-despliegue) y que no haya ninguna ejecución esperando una aprobación (`aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING`) | No hay ejecuciones en curso | Espere a que terminen las ejecuciones. Si quiere detenerlas, pase a [Qué hacer ante un fallo](#qué-hacer-ante-un-fallo) |
| Cambio de `ApprovalSigning` | Antes del cambio, compruebe con `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` y en el ledger que no hay elementos en `APPROVED` ni `INGEST_APPROVED` (en la ingesta, también con `<IngestStateMachineArn>`) | No hay ejecuciones esperando aprobación ni elementos aprobados sin ejecutar. Al cambiar se crea una clave de firma nueva y todas las ingestas aprobadas antes del cambio se rechazan con `APPROVAL_SIGNATURE_INVALID` (los 10 archivos de 2 ingestas, 2026-12-08). El rechazo del borrado del archivado se deduce de la implementación y no se observó en un sistema real | Tras el cambio, vuelva a empezar desde la aprobación para las ingestas y los borrados aprobados pero no ejecutados. No se ha comprobado si los registros anteriores al cambio se pueden verificar con la clave antigua |
| Guardar antes de retirar | La clave pública ([Guardar la clave de firma](#guardar-la-clave-de-firma)), una exportación del ledger, una copia de `manifests/`, una exportación del historial de ejecuciones de Step Functions (no se puede obtener 90 días después de terminar) | Los archivos exportados están fuera de la pila | Guarde primero y después ejecute `aws cloudformation delete-stack` |
| Fecha límite del runtime de Lambda | La fecha prevista de obsolescencia de `python3.13` es el 2029-06-30 ([dato de AWS](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.html), comprobado el 2026-12-08. Es una fecha prevista y puede cambiar) | 6 meses antes de la fecha límite hay un plan de actualización | Sustituya `Runtime` en `template.yaml` por uno más nuevo y pase `tests/` y un dry run |
| Ventana de mantenimiento del sistema de archivos | `aws fsx describe-file-systems --query 'FileSystems[].[FileSystemId,OntapConfiguration.WeeklyMaintenanceStartTime]'` | No se solapa con la franja horaria de la ejecución (no se midió el comportamiento cuando se solapa; motivo: no se puede provocar a propósito) | Desplace la franja horaria |
| Retirada de un volumen con la auditoría de ONTAP activada | Antes de retirarlo, borre la configuración de auditoría con `curl -sk --user fsxadmin -X DELETE "https://<endpoint de administración>/api/protocols/audit/<UUID de la SVM>"` y compruebe que `GET /api/protocols/audit?svm.name=<nombre de la SVM>` no devuelve nada. | La configuración de auditoría ya no existe, y se pueden borrar el volumen de registros y la SVM (ONTAP 9.19.1P4D3, 2026-12-09, 1 vez). | Cuando la configuración permaneció, el borrado del volumen de registros no terminó tras esperar 30 minutos (`Cannot delete the volume because it is configured to hold audit logs`), y el borrado de la SVM se detuvo con `BadRequest`. Justo después del borrado, ONTAP devolvió 500 con «Final consolidation is in progress», y el segundo intento funcionó. |

Cuando las filas de archivado estén superadas, pase a [Ejecución en producción](#ejecución-en-producción).

### Qué hacer ante un fallo

Cuando llegue una notificación, acote primero la causa con la columna «Resultado que debería verse» y pase después a la columna «Qué hacer». Una alarma vuelve a `OK` al cabo de unos 5 minutos, a partir de las métricas que se emiten al final de una ejecución. Aunque vuelva a `OK`, el estado de los archivos no ha cambiado. La lista de alarmas está en «Measurement Method» de «Success Metrics».

| Síntoma o alarma | Cómo comprobarlo | Resultado que debería verse | Qué hacer |
|---|---|---|---|
| Notificación de una ejecución fallida (`ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm`, correo de la regla de EventBridge de fallos) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter FAILED --max-items 5`, `aws stepfunctions get-execution-history --execution-arn <ARN de la ejecución> --reverse-order --max-items 20` | `error` y `cause` del `ExecutionFailed` final. En una ejecución que falló antes de la aprobación, no se borró nada | Corrija los errores de entrada (`runId` ya usado, `dryRun` como cadena) y ejecute con un `runId` nuevo. Con errores de permisos, lea el registro `/aws/lambda/<stack>-<nombre de la función>` de `delete` y otras funciones. Si falló después de la aprobación, pase a la fila «Borrado atascado» |
| Alarma de aprobaciones en espera (`ApprovalPendingAlarm`, `WatchdogHeartbeatAlarm`) | `aws ssm describe-parameters --parameter-filters Key=Path,Option=Recursive,Values=/<stack>/approvals --query 'Parameters[].[Name,LastModifiedDate]'`, `aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn>` | El `runId` que espera y el tiempo transcurrido. Si la suscripción está en `PendingConfirmation`, el correo no ha llegado | Avise a quien aprueba. Si no se aprueba, rechace (`aws stepfunctions send-task-failure`) o espere a que termine por `ApprovalTimeoutHours`. En ambos casos no se borra nada. En `WatchdogHeartbeatAlarm`, compruebe el registro `/aws/lambda/<stack>-watchdog` y la regla de programación |
| Borrado atascado (`FilesStuckDeletingAlarm`) | Con la consulta al ledger (la consulta al ledger de «Recuperación de un borrado interrumpido), lea los elementos que quedan con `DELETING` y `APPROVED` | Las claves que quedan y `status`. `stuckDeleting` y `notDeleted` del JSON de resultado | Inicie la máquina de estados de archivado con el mismo `runId` y `"resume": true` («Recuperación de un borrado interrumpido»). `reconcile` lo ordena y, para los archivos que quedan, se vuelve a pedir aprobación |
| Elementos no copiados en la ingesta (`IngestFailedAlarm`, `IngestNotCopiedAlarm`) | `approvalExpired` y `notCopied` del JSON de resultado de la ingesta (`manifests/<runId>-result.json`) y `reason` de los elementos con `FAILED` en el ledger | Los elementos con la aprobación vencida aparecen en `approvalExpired` y `notCopiedReason` del ledger es `APPROVAL_EXPIRED`. El resultado del elemento cuya firma no coincidió es `NOT_APPROVED` (`reason` es `APPROVAL_SIGNATURE_INVALID`) y aparece en `notCopied` del resultado. El ledger sigue en `INGEST_APPROVED` y no recibe motivo. No se borró nada | Si la aprobación venció, suba `ApprovalValidityHours` o ponga el `tier` de la ingesta en `Standard` y repita la ingesta (el cargo de la recuperación ya está pagado). Con `FAILED`, lea `reason` del ledger y el registro de la función `ingest` |
| Copia discrepante (`FilesMismatchAlarm`) | Lea en el ledger los elementos con `MISMATCH` y lea la suma de comprobación de la copia con `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --checksum-mode ENABLED` | El archivo original no está borrado (`MISMATCH` se excluye del borrado). El valor del ledger y el del bucket difieren | No se puede usar el mismo `runId`. Investigue la causa (reescritura, fallo de transferencia) y repita con un `runId` nuevo. La copia discrepante bórrela después de comprobar el período mínimo de almacenamiento |
| Discrepancia en la restauración (`RestoreMismatchAlarm`) | Lea en el ledger los elementos con `RESTORE_MISMATCH` | La copia del Access Point no coincide con el ledger | Compruebe que la copia del bucket de archivado es correcta y ejecute la restauración con `"retryMismatched": true` (se sobrescribe la copia discrepante del Access Point) |
| Elementos fallidos (`FilesFailedAlarm`) | Lea en el ledger los elementos con `FAILED`, `reason` del ledger y el registro de la función correspondiente | La etapa que falló (copia, cálculo del hash, borrado) y el motivo. Si es limitación, `Lambda.TooManyRequestsException` | En limitación, baje `MapConcurrency`. En permisos, compruebe la identidad y la acción del `AccessDenied`. Repita con un `runId` nuevo |
| La restauración no termina | `aws s3api head-object --bucket <ArchiveBucketName> --key <archiveKey> --query Restore`, `restoreOutcome` del ledger | `ongoing-request="true"` significa que se está recuperando. `RESTORE_TIMEOUT` significa que se superó `RestoreMaxWaitHours` | La espera de la recuperación depende de la clase y del `tier` (mediciones en la sección de restauración). Los elementos que superaron el límite se restauran ejecutando de nuevo la restauración (una solicitud de recuperación duplicada se trata como en curso) |
| Sospecha de archivado erróneo (se seleccionaron archivos no deseados; aún no aprobado) | `aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING` | Una ejecución espera la aprobación. Los archivos no están borrados | No apruebe y rechace (`send-task-failure`). De las copias sigue pendiente el precio del período mínimo de almacenamiento, así que compruébelas antes de borrarlas |
| Sospecha de borrado erróneo (tras la aprobación faltan archivos) | `aws stepfunctions stop-execution --execution-arn <ARN de la ejecución padre> --cause "<motivo>"`, `aws lambda put-function-concurrency --function-name <stack>-delete --reserved-concurrent-executions 0`. Lea en el ledger los elementos con `DELETED` | Tras detenerla, se rechazan las nuevas llamadas de borrado (no se midió cómo se detienen las ejecuciones hijas; motivo: tiempo. Compruébelo en el ejercicio de parada). Para los elementos que faltan hay una copia en el bucket de archivado | Restaure con la máquina de estados «restore». Las esperas son valores de 1 medición cada una: S3 Glacier Flexible Retrieval `Standard` 3 horas 10 minutos, `Bulk` 5 horas 28 minutos, S3 Glacier Deep Archive unas 8 horas 21 minutos (primer archivo). Cuando confirme la causa, levante la parada con `aws lambda delete-function-concurrency --function-name <stack>-delete` |
| Sospecha de filtración de las credenciales de quien aprueba o de quien inicia | Coteje `userIdentity` de `SendTaskSuccess` (evento de administración) y `DeleteObject` (evento de datos) de CloudTrail con `approvedBy` del ledger. Ejecute `python3 tools/verify_approval_chain.py ...` | Los registros de aprobación y CloudTrail coinciden. `BREAK` significa que se reescribió el ledger o un registro | Retire en IAM los permisos del rol sospechoso y borre el token que espera con `aws ssm delete-parameter --name /<stack>/approvals/<runId>` (la ejecución termina por tiempo y no se borra nada). Conserve el ledger y `manifests/` (fila siguiente) |
| Corrupción o pérdida del ledger | `aws dynamodb describe-continuous-backups --table-name <stack>-ledger --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription'` | `ENABLED` y el intervalo recuperable (`EarliestRestorableDateTime`, `LatestRestorableDateTime`). Si no se indica `RecoveryPeriodInDays`, el período recuperable es por defecto los últimos 35 días. La plantilla no lo indica ([Point-in-time backups for DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Point-in-time-recovery.html), comprobado el 2026-12-08) | Recupere con `aws dynamodb restore-table-to-point-in-time` en una tabla con un nombre nuevo. La devolución a la tabla original sigue el procedimiento decidido en el ejercicio de recuperación del ledger. No inicie ejecuciones nuevas durante la recuperación |
| No se alcanza ONTAP REST o falla la autenticación | Registro `/aws/lambda/<stack>-ontap-rest`, tráfico saliente de `OntapRestSecurityGroup` y tráfico entrante en el lado de FSx for ONTAP | Si falla por tiempo agotado, la causa es la ruta de red desde la función `ontap_rest` hasta el endpoint de administración de ONTAP (grupo de seguridad, rutas de la subred). Si falla la autenticación, el valor del secreto difiere de la contraseña del usuario de administración de ONTAP | No acumule fallos de autenticación (un usuario de administración de ONTAP puede quedar bloqueado por fallos repetidos; compruebe el número en la documentación de ONTAP). Corrija el valor y vuelva a ejecutar con `maxFiles` 1 |
| Una tarea de Fargate no termina o falla | `aws ecs list-tasks --cluster <stack>-archive --desired-status RUNNING`, registro `/ecs/<stack>-archive-task` | Si la tarea supera `FargateTimeoutSeconds` (7.200 segundos por defecto), se detiene con `States.Timeout` y, tras un reintento, el elemento pasa a `FAILED` | Compruebe la obtención de la imagen (ECR), la ruta de red y la falta de memoria (registro). Tras corregir, repita con un `runId` nuevo |
| Las operaciones sobre el Access Point fallan con `InvalidBucketState` (SVM unida a AD) | N.º 8 de [Requisitos para el despliegue y la operación](#requisitos-para-el-despliegue-y-la-operación) | Falta de alcance a los controladores de dominio (síntoma medido). En una medición en otro sistema de archivos, los fallos empezaron 65 segundos después de borrar la regla y continuaron hasta unos 18 minutos después de restablecerla | Restablezca las reglas del grupo de seguridad. Un `HeadBucket` correcto no es prueba de alcance |
| Una copia de archivo (`CopyArchive`, `CopySecond` o la copia multiparte de Fargate) falla con `AccessDenied` y no se crea nada en el bucket de archivo (observado el 2026-12-21 en otro entorno, con un Access Point como origen de la copia) | En los eventos de datos de CloudTrail, compruebe si en el mismo segundo que el `CopyObject` fallido hay un `GetObject` con `userIdentity.invokedBy` igual a `AWS Internal` y resultado 403. En un volumen de estilo NTFS, compruebe si la auditoría de ONTAP tiene un registro de esa copia. | Si el `GetObject` interno es 403 y la auditoría de ONTAP no tiene registro, la denegación ocurrió antes de que la solicitud llegara a ONTAP. En la observación del 2026-12-21 (`ap-northeast-1`, un sistema de archivos de primera generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D3, 9 condiciones, una vez cada una, todas 403), cambiar el rol de IAM, la política del Access Point o la ACL del directorio padre no modificó el resultado. Una copia de un bucket a un Access Point y una copia dentro del mismo Access Point funcionaron. En este repositorio no se intentó reproducirlo con el `copyObject` de Step Functions. | No se ha identificado la causa. Leer con `GetObject` desde el Access Point y escribir en el bucket con `PutObject` (multiparte para archivos grandes) funcionó el mismo día (el SHA-256 coincidió, 2 archivos). Los datos pasan por el cliente, así que compruebe el tiempo de ejecución y el ancho de banda de la función Lambda o la tarea de Fargate de este patrón. El registro detallado (en japonés): [Registro de la copia del lado del servidor desde un Access Point que devolvió 403](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/access-point-to-bucket-copy-denied.md). |
| Una ingesta falla con `AccessDenied` y no se crea nada en el destino (estilo NTFS) | Lea la ACL del directorio padre de destino con `icacls` o ONTAP REST. Lea el `errorCode` de `CopyObject` en CloudTrail. | La ACL del directorio padre no contiene ni al usuario del Access Point ni a su grupo (se denegaron 6 de 6 ejecuciones en el servidor de grupo de trabajo y 7 de 7 en la SVM unida a AD). Tampoco se crean los directorios creados implícitamente. | Añada al usuario del Access Point (o a su grupo) a la ACL del directorio padre con el permiso Modify y vuelva a ingerir. El procedimiento está en [Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos). |
| La auditoría de ONTAP no tiene ningún registro de la ingesta (estilo NTFS) | Lea de vuelta la configuración de auditoría (`enabled`, `events.file_operations`, `log_path`) y lea la SACL del directorio padre. Cierre el registro y lea después el archivo de registro. | Bajo un directorio padre sin SACL, hubo 0 registros. La ruta S3 se registra con `Source=HTTP` y solo una SID, y `CopyObject` y `PutObject` tienen la misma forma. | Fije una SACL en el directorio padre. Para comprobar el principal de IAM que llama, use los eventos de datos de CloudTrail. |
| El Access Point con un usuario UNIX de LDAP está en `FAILED` (estilo UNIX) | `aws fsx describe-s3-access-point-attachments --names <nombre> --query 'S3AccessPointAttachments[0].[Lifecycle,LifecycleTransitionReason.Message]'`, `curl -sk --user fsxadmin "https://<endpoint de administración>/api/svm/svms/<UUID de la SVM>?fields=nsswitch"` | Unos 40 segundos después de crear, `FAILED`, y `Message` es `Failed to lookup the provided user in ONTAP.`. `OntapError` está vacío en todos los `FAILED` | Compruebe si el nombre existe en LDAP, la configuración LDAP y `ldap` en `passwd` y en `group` del ns-switch. Tras corregirlo, elimine el Access Point en `FAILED` con `aws fsx detach-and-delete-s3-access-point --name <nombre>` y créelo de nuevo |
| El servidor LDAP se detuvo (estilo UNIX) | `aws fsx describe-s3-access-point-attachments --query 'S3AccessPointAttachments[].[Name,Lifecycle]'`, conectividad al puerto 389 del servidor LDAP | El Access Point de un usuario ya resuelto sigue `AVAILABLE`, y `CopyObject` y `PutObject` continúan (96/96 en 32 minutos 25 segundos, 150/150 en 6 horas). La creación con un nombre nunca resuelto da `FAILED` | Restablezca LDAP. Mientras esté detenido, no cree un Access Point con un nombre nuevo. `MISCONFIGURED` no apareció en paradas de 32 minutos 25 segundos y de 6 horas, y no se midieron paradas de más de 6 horas |
| No se puede asumir el rol de una identidad OIDC, o el Access Point da `AccessDenied` | El error del lado del cliente, `aws iam get-role --role-name <nombre del rol> --query Role.AssumeRolePolicyDocument`, `aws s3control get-access-point-policy --account-id <12 dígitos> --name <nombre del Access Point>`, el `errorMessage` de CloudTrail | El fallo de asunción es `Not authorized to perform sts:AssumeRoleWithWebIdentity` (3/3). La denegación en el Access Point es `with an explicit deny in a resource-based policy` (3/3). La asunción fallida no apareció en el trail usado | En un fallo de asunción, compare `aud` y `sub` de la política de confianza con los valores del token. En una denegación del Access Point, lea si el rol está en `aws:PrincipalArn` de la política |
| Conservación de las pruebas (tras un incidente) | El resultado de la consulta al ledger, una copia de `manifests/`, una exportación de `aws stepfunctions get-execution-history`, `aws cloudwatch describe-alarm-history --alarm-name <nombre de la alarma> --history-item-type StateUpdate`, los registros de las funciones | Los archivos exportados están fuera de la pila. El historial de Step Functions no se puede obtener 90 días después de terminar, y el de las alarmas, 30 días después | Antes de eliminar la pila o de cambiar el período de conservación de los registros |

### Recuperación de un borrado interrumpido

A mitad de un borrado, una función Lambda puede detenerse o agotarse los reintentos, y en el ledger pueden quedar `DELETING` o `APPROVED`. Aunque la alarma vuelva a `OK`, el estado de los archivos no cambia. Tras recibir una notificación, compruebe con el comando siguiente si en el ledger de ese `runId` quedan `DELETING` o `APPROVED` (`status` y `key` son palabras reservadas de DynamoDB, así que en la expresión se sustituyen por `#s` y `#k`). Cambiando los valores de `:a` y `:b` también puede buscar elementos como `FAILED`.

```bash
aws dynamodb query --table-name <stack>-ledger \
  --key-condition-expression 'runId = :r' \
  --filter-expression '#s IN (:a, :b)' \
  --expression-attribute-names '{"#s":"status","#k":"key"}' \
  --expression-attribute-values '{":r":{"S":"<runId>"},":a":{"S":"DELETING"},":b":{"S":"APPROVED"}}' \
  --projection-expression '#k, #s'
```

Si queda algo también se ve en `COMPLETED_WITH_ERRORS`, `stuckDeleting` y `notDeleted` del resultado y en `FilesStuckDeletingAlarm`. Si inicia la máquina de estados de archivado con el mismo `runId` y `"resume": true`, `reconcile` ordena como sigue y vuelve a pedir aprobación para los archivos que quedan.

| Ledger | Access Point | Resultado del ordenamiento |
|---|---|---|
| `DELETING` | El archivo no existe | `DELETED` (el borrado ya se había hecho. `reconciled: true`) |
| `DELETING`, `APPROVED` | El archivo existe y el ETag y el tamaño coinciden con el ledger | Vuelve a `VERIFIED`. Para borrar hace falta una aprobación nueva |
| `DELETING`, `APPROVED` | El archivo existe y difiere del ledger | `CHANGED` |
| Cualquiera de los dos | La ejecución a la que pertenece el elemento sigue en marcha | No se toca |

```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```

Con `ApprovalSigning=true` (valor predeterminado) también se puede usar `"resume": true` con el mismo `runId`. La aprobación de un `resume` no reescribe el primer registro de firma (`manifests/<runId>-approval-signed.json`), sino que se añade como registro de la ronda siguiente en `manifests/<runId>/resume-<n>-approval-signed.json` (`n` desde 2). Los registros anteriores se conservan y continúan la misma cadena de firmas. Para un mismo `runId` se admiten hasta 50 aprobaciones. Si se supera, vuelva a seleccionar con un `runId` nuevo.

La ronda reanudada es un nuevo objeto de aprobación. El manifiesto de esa ronda no sobrescribe `manifests/<runId>.json` de la primera ronda, sino que se escribe en `manifests/<runId>/resume-<n>.json` (la lista de elementos, en `resume-<n>-items.json`). El manifiesto que firmó la primera aprobación no cambia. Para saber qué cubre la nueva aprobación, abra `manifests/<runId>/resume-<n>.json`. La notificación de la solicitud de aprobación indica la clave de esta ronda con `Manifest: s3://.../<manifestKey>`. `tools/verify_approval_chain.py` coteja cada registro con el manifiesto al que apunta su `manifestKey`. Cuando no se usa la firma de aprobación (`ApprovalSigning=false`), no hay registros que proteger, así que la ronda se queda en 1 y el manifiesto se sobrescribe como antes.

Lo que se ha comprobado. `resume` con firma (2026-12-08, 15 archivos, `MapConcurrency=1`) funcionó en un sistema real. Tras borrar 2 archivos se detuvo la ejecución y se inició con el mismo `runId` y `"resume": true`; `reconcile` devolvió los 13 restantes a `VERIFIED`, se escribió el nuevo registro de aprobación `manifests/a4/resume-2-approval-signed.json` (13 elementos) y los 15 archivos quedaron en `DELETED` (1 vez). En esa versión, `resume` sobrescribió `manifests/<runId>.json` con el manifiesto de 13 elementos, por lo que la herramienta de auditoría dio un `BREAK` de `manifest differs from manifestSha256` en el registro de la primera ronda (código de salida 1. El encadenamiento y el comienzo de la cadena coincidían), y para corregirlo se separaron los manifiestos por ronda. El cambio a manifiestos por ronda solo se ha comprobado con pruebas unitarias (moto), no en un sistema real.

Si necesita restaurar algo que quedó en `DELETING`, la máquina de estados de restauración lo restaura desde la copia del bucket de archivado.

### Volver a fijar los atributos

Al final de la restauración se escribe `manifests/<runId>-reapply.sh`. Solo incluye los archivos con `RESTORE_VERIFIED`. El archivo restaurado tiene propietario 0:1 (visto por NFSv3; en NFSv4.x, 0:2), modo 644 y, como hora de modificación, el momento de la restauración, así que se vuelven a fijar los valores originales. El script se ejecuta como root en un host que tenga el volumen montado por NFS.

```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```

El script solo contiene `chown`, `chmod` y `touch -d`, valida los valores del ledger con un formato estricto y convierte las claves en una sola palabra con el entrecomillado del shell. Los valores que no cumplen el formato pasan a ser comentarios y no se ejecutan. No se probó fijar propietario, grupo, modo y hora de modificación con la API REST de ONTAP, por lo que esa vía no está incluida.

- Antes de ejecutarlo, compruebe `superuser` en la regla de la política de exportación que corresponde a ese host. El valor predeterminado de `-superuser` en una regla de política de exportación de ONTAP es `none`, y con `none` una petición con uid 0 se asigna al usuario anónimo, por lo que `chown` falla ([vserver export-policy rule create](https://docs.netapp.com/us-en/ontap-cli/vserver-export-policy-rule-create.html), comprobado el 2026-12-08). Conéctese por SSH al endpoint de administración de la SVM y ejecute `vserver export-policy rule show -policyname <nombre de la política> -fields clientmatch,rorule,rwrule,superuser`. Los valores de la política de exportación del entorno comprobado no están registrados
- En un volumen de estilo NTFS no se recuperan las ACL ni el propietario originales. `reapply.sh` solo trata uid, gid, mode y mtime de POSIX. Si hace que un usuario de Windows sea el usuario del Access Point, ese usuario es el propietario del archivo restaurado y la ACL era una sola línea heredada (Everyone, control total) (medición con `PutObject`. ONTAP 9.19.1P4D1, 2026-11-30, [nota](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/s3-access-points-write-read-over-nfs-versions.md) del Playbook). Con el `CopyObject` de una ingesta, el propietario fue el usuario del Access Point y la ACL se heredó del directorio padre de destino (ONTAP 9.19.1P4D3, 2026-12-09, grupo de trabajo y unida a AD, 3 veces o más cada uno; [Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos)). No hay ningún registro de lectura de la ACL tras una restauración con el `CopyObject` de la máquina de estados `restore`. Si el acceso original es un requisito de la migración, hace falta un trabajo aparte para volver a fijar las ACL tras la restauración
- Un cliente NFS que consultó una vez el nombre de un archivo antes de restaurarlo y obtuvo «no existe» puede seguir sin ver ese archivo unos 30 segundos después de la restauración (29,6 a 29,9 segundos con los montajes predeterminados de NFSv3, v4.0 y v4.1, 5 mediciones cada uno. Nota del Playbook)

### Actualizar, retirar y recrear

| Operación | Qué permanece | Qué desaparece | Procedimiento |
|---|---|---|---|
| Falló una actualización (`sam deploy`) | El estado anterior a la actualización (el valor predeterminado de `samconfig.toml.example` es `disable_rollback = false`) | Los recursos que la actualización había empezado a crear | Lea el motivo con `aws cloudformation describe-stack-events --stack-name <stack>`, corrija los parámetros y vuelva a ejecutar. No actualice mientras haya una ejecución esperando una aprobación |
| Eliminar la pila | El bucket de archivado, la tabla del ledger y la clave de firma (todos `Retain`) | Las funciones Lambda, las máquinas de estados, las alarmas, el tema de notificaciones, los grupos de registros, las claves de KMS de las notificaciones y de los tokens de tarea (tras 7 días de espera para el borrado) y el alias de la clave de firma | Antes de eliminarla, guarde la clave pública de la clave de firma, exporte los registros y el ledger y compruebe que no hay ejecuciones en curso. Guardar antes de retirar está en «Cambios y retirada» de la «Lista de comprobación antes de producción» |
| Recrear con el mismo nombre de pila | La tabla del ledger `<stack>-ledger` y el bucket de archivado | Nada | El nombre de la tabla del ledger choca con la que quedó, así que la creación debería fallar (deducido del nombre fijo y de `Retain`; no se comprobó recreándola). Hasta que decida conservar el ledger, cree con otro nombre de pila. El ledger antiguo déjelo para lectura, para restaurar archivos de la pila antigua |

Si un valor puesto con una versión antigua de la plantilla no cumple las restricciones de la versión nueva, la actualización falla antes del despliegue. Ejemplos: `ArchiveBucketKmsKeyArn` es el ARN de un alias (un valor que en la ejecución no coincidía con la instrucción de IAM y era rechazado), `ArchivePrefix` no termina en `/`, `VpcId` está vacío mientras se definen los 3 valores de ONTAP REST o `FargateImageUri`, `SecondCopyBucketName` es igual a `ArchiveBucketName`, y además: `FargateImageUri` es una referencia sin etiqueta ni digest, `AuditPrincipalArn` es el ARN de la raíz de la cuenta o de una sesión, `ArchivePrefix` usa espacios o caracteres no ASCII como el japonés, y la combinación de `FargateCpu` y `FargateMemory` no es válida. Antes de actualizar, lea los valores actuales con `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Parameters"` y cotéjelos con la columna «Restricción» de las tablas de parámetros.

Cuando suba la versión de este patrón, aplique la plantilla y el código de las funciones en la misma actualización. Si solo se aplica uno, en el borrado todos los elementos pasan a `NOT_VERIFIED` y en la ingesta con firma todos pasan a `NOT_APPROVED` (ambos casos caen del lado de no borrar y no copiar). Si `version` del registro de firma no es `1`, `delete` e `ingest` rechazan con `unsupported payload version`. Actualice cuando no haya ejecuciones en curso.

```bash
aws stepfunctions list-executions --state-machine-arn <ArchiveStateMachineArn> --status-filter RUNNING
```

#### Parámetros que no se cambian tras el despliegue

| Parámetro | Qué ocurre si se cambia | Cuándo se puede cambiar |
|---|---|---|
| `ArchiveBucketName`, `ArchivePrefix` | Solo el bucket o el prefijo con el valor nuevo queda permitido en el IAM de la restauración, y los elementos copiados con el valor antiguo ya no se pueden restaurar. Si se cambia después de la aprobación, también se rechaza con `NOT_VERIFIED` el borrado de los elementos aún no borrados (porque la comprobación justo antes del borrado construye el bucket y la clave a partir de la configuración actual). Si se cambia el nombre del bucket, se crea un bucket nuevo y el original permanece (`UpdateReplacePolicy: Retain`) | No lo cambie. Si necesita otro lugar, cree una pila con otro nombre de pila y deje la pila original para la restauración |
| `AccessPointAlias`, `AccessPointArn` | Se sustituyen las variables de entorno de las funciones y el IAM. Una ejecución que espera una aprobación intenta borrar en el Access Point nuevo | Cuando no hay ejecuciones en curso ni aprobaciones esperando |
| `ApprovalSigning` | `true` → `false`: desaparece la verificación de la firma antes del borrado. `false` → `true`: los elementos con `APPROVED` sin registro de firma no se borran (`NOT_APPROVED`). La clave de firma permanece en ambos casos. Con `false` → `true` se crea una clave nueva, y si cambia `true` → `false` → `true`, todos los elementos aprobados antes del cambio se rechazan con `APPROVAL_SIGNATURE_INVALID` (observado en los 10 archivos de 2 ingestas, 2026-12-08. El borrado del archivado se deduce de la implementación) | Cuando no hay ejecuciones en curso ni elementos con `APPROVED` ni `INGEST_APPROVED`. Tras el cambio, vuelva a empezar desde la aprobación para las ingestas y los borrados aprobados pero no ejecutados |
| `RequireSeparateApprover` | Con `false`, desaparece la comparación entre quien inicia y quien aprueba | Cuando otra persona ha aprobado el cambio |
| `ApprovalTimeoutHours` | `watchdog` borra los tokens más antiguos que el valor nuevo más 1 hora. Si baja el valor, primero desaparecen los tokens de las ejecuciones que esperan aprobación | Cuando no hay ejecuciones esperando una aprobación |
| `ApprovalValidityHours` | Desde la siguiente llamada a `delete`, se juzga con la nueva vigencia | Cuando no quedan elementos con `APPROVED` |
| `RestorePollMinutes`, `RestoreMaxWaitHours`, `MapConcurrency` | Surte efecto en las ejecuciones que se inicien después (los valores entran en el plan al iniciar la ejecución) | Libremente. Pero dentro del intervalo de «Intervalo de espera de la restauración» |
| `ExcludePatterns`, `ExcludePrefixes` | Surte efecto en las ejecuciones nuevas. Dejarlo vacío quita la protección predeterminada | No lo deje vacío |
| `IngestSourceBucketName` | Vacío → valor: se crean las funciones, la máquina de estados y los roles de la ingesta. Valor → vacío: se eliminan. Los elementos con `direction: INGEST` del ledger permanecen | Cuando no hay ninguna ingesta en curso |
| `VpcId`, `SubnetIds`, `OntapSecretArn`, `OntapManagementIp`, `VolumeUuid` | Se crea o se elimina la función `ontap_rest` | Cuando no hay ejecuciones en curso |
| `FargateImageUri` | Se crea una revisión nueva de la definición de tarea y se actualiza la definición de la máquina de estados. Las ejecuciones en curso siguen usando la definición antigua | Cuando no hay ejecuciones en curso |

Lea el conjunto de cambios antes de actualizar. Si hay sustitución del bucket, de la tabla del ledger o de la clave de KMS, no lo ejecute.

```bash
aws cloudformation describe-change-set --change-set-name <nombre> --stack-name <stack> \
  --query "Changes[?ResourceChange.Replacement=='True'].ResourceChange.[LogicalResourceId,ResourceType]"
```

## Success Metrics

### Outcome

Los archivos de acceso poco frecuente se mueven, tras el cotejo y la aprobación de una persona, a una clase de la familia S3 Glacier, y baja el uso del volumen. Los archivos movidos se pueden encontrar en el ledger y restaurar.

### Metrics

Los valores objetivo los decide el usuario. Aquí no se ponen cifras.

| Categoría | Indicador | Definición |
|---|---|---|
| Business Outcome | Capacidad liberada | La diferencia del uso del volumen antes y después de la ejecución (tras ordenar los snapshots). El valor previo a la ejecución se anota antes, por ejemplo con `aws fsx describe-volumes`. `bytesDeleted` (`-result.json`) es la suma de los tamaños de los archivos borrados, no la capacidad liberada. Mientras haya snapshots, el uso del volumen no baja, y con datos con compresión y deduplicación la cantidad que se libera es menor que el tamaño lógico. El número y el tamaño de los archivos de destino se conocen antes de la ejecución por `count` y `totalBytes` del manifiesto del dry run |
| Business Outcome | Diferencia prevista de coste mensual de almacenamiento | (GB movidos desde el pool de capacidad × diferencia de precio) − (almacenamiento en la clase de archivado, añadido por objeto, cargos de recuperación). Los precios están en [Estimación de costes](#estimación-de-costes). Solo los datos que están en el pool de capacidad entran en esta fórmula. En los datos en SSD, en los sistemas de archivos de 1.ª generación la capacidad de SSD aprovisionada no baja, así que moverlos no reduce el precio del SSD ([Cuándo encaja este patrón y cuándo no](#cuándo-encaja-este-patrón-y-cuándo-no)) |
| Technical KPI | Tasa de coincidencia del cotejo | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Número de archivos no borrados | La suma de `CHANGED`, `MISMATCH` y `FAILED` |
| Technical KPI | Tasa de coincidencia del cotejo de la restauración | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Número de archivos borrados sin aprobación | Debe ser 0. Se cuentan los elementos con `DELETED` en los que `approvedBy` o `approvedAt` están vacíos |
| Cost KPI | Coste por ejecución de Lambda, Fargate, DynamoDB, solicitudes de S3, transiciones de estado y almacenamiento en la clase de archivado | Con la fórmula de [Estimación de costes](#estimación-de-costes), obtenido de mediciones con `dryRun=true` y un `maxFiles` pequeño |
| Go / No-Go | Condiciones técnicas: en la pasada completa en el entorno real, todos los archivos copiados quedan en `VERIFIED`, un `CHANGED` provocado a propósito no se borra, se rechaza la autoaprobación de quien inicia y, tras restaurar, se llega a `RESTORE_VERIFIED`. Condiciones de negocio: el ahorro previsto supera el coste de operación (esfuerzo de aprobación, atención de las solicitudes de restauración), están decididos la entrada de las solicitudes de restauración y el tiempo objetivo de respuesta (incluido el tiempo de recuperación de la clase), los usuarios están informados y la existencia de copias de seguridad y su período de retención se ajustan a la política | Hasta entonces, no use `dryRun=false` en un volumen de producción. Decida antes quién decide (propietario de los datos, quien aprueba, responsable de operación). Los puntos de comprobación están en la [Lista de comprobación antes de producción](#lista-de-comprobación-antes-de-producción) |

La planificación de una PoC y los puntos de comprobación antes de producción están en FSx for ONTAP Adoption Playbook, en la [lista de comprobación de la revisión previa a producción](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) y en el [inventario previo a la migración](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md). En una PoC de este patrón, suba `maxFiles` a 20, 200 y 2.000 y anote la duración de la ejecución padre, el número de transiciones de estado y los segundos de Fargate; con ello se obtienen valores por archivo. La tabla de planificación de una PoC está en el Playbook, en [Cómo empezar en su propio entorno](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#%E8%87%AA%E7%92%B0%E5%A2%83%E3%81%A7%E3%81%AE%E5%A7%8B%E3%82%81%E6%96%B9).

### Measurement Method

El historial y los registros de Step Functions (`/aws/vendedlogs/states/<stack>-archive`, `-restore`; sin los datos de la ejecución), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, las métricas EMF de CloudWatch (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`) y el ledger.

Las alarmas se buscan con `aws cloudwatch describe-alarms --alarm-name-prefix <stack>- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table` (CloudFormation pone nombres con la forma `<stack>-<ID lógico>-<aleatorio>`). Todas las notificaciones van al tema de notificaciones.

| Alarma | Cuándo suena | Estado tras sonar | Dónde mirar primero |
|---|---|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | Al menos 1 ejecución fallida, con tiempo agotado o abortada en 5 minutos | Vuelve a `OK` al cabo de unos 5 minutos | «Notificación de una ejecución fallida» de «Qué hacer ante un fallo» |
| `ApprovalPendingAlarm` | Una solicitud de aprobación espera respuesta más de `ApprovalAlarmHours` (24 por defecto) | Cuando desaparece el token (aprobación, rechazo, tiempo agotado), vuelve a `OK` | Allí, «Alarma de aprobaciones en espera» |
| `WatchdogHeartbeatAlarm` | La función `watchdog` no ha emitido `ApprovalPendingHours` durante 45 minutos (3 ciclos de 15 minutos) | Cuando vuelve a emitir, vuelve a `OK` | Allí, «Alarma de aprobaciones en espera» (registro de `watchdog` y programación) |
| `FilesStuckDeletingAlarm` | Al final de una ejecución quedaron `DELETING` o `APPROVED` | Vuelve a `OK` al cabo de unos 5 minutos. Los archivos siguen ahí | Allí, «Borrado atascado» |
| `FilesFailedAlarm` | Al final de una ejecución hay elementos con `FAILED` (la ejecución termina con `COMPLETED_WITH_ERRORS`) | Vuelve a `OK` al cabo de unos 5 minutos | Allí, «Elementos fallidos» |
| `ApprovalSignatureInvalidAlarm` | Hay elementos que no se borraron porque la firma no coincidía | Vuelve a `OK` al cabo de unos 5 minutos | `tools/verify_approval_chain.py` (antes de un `resume`) |
| `FilesMismatchAlarm`, `RestoreMismatchAlarm` | Una copia o un archivo restaurado no coincidió con el ledger | Vuelve a `OK` al cabo de unos 5 minutos. Los elementos discrepantes permanecen | Allí, «Copia discrepante» y «Discrepancia en la restauración» |
| `IngestMismatchAlarm` (solo si se desplegó la ingesta) | Un archivo ingerido no coincidió con el origen | Vuelve a `OK` al cabo de unos 5 minutos | `filesByStatus` del resultado de la ingesta |
| `IngestFailedAlarm` (solo si se desplegó la ingesta) | Al final de una ejecución de la ingesta hay elementos con `FAILED` (en la etapa de copia se produjo una excepción. La ejecución se da por terminada) | Vuelve a `OK` al cabo de unos 5 minutos | Allí, «Elementos no copiados en la ingesta» |
| `IngestNotCopiedAlarm` (solo si se desplegó la ingesta) | Elementos listados o aprobados quedaron sin copiar. Incluye los elementos cuya aprobación caducó durante la espera de la recuperación (`APPROVAL_EXPIRED`) y los elementos cuya firma no coincidió | Vuelve a `OK` al cabo de unos 5 minutos | Allí, «Elementos no copiados en la ingesta» |

Las alarmas solo notifican cuando cambia el estado ([Using Amazon CloudWatch alarms](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/AlarmThatSendsEmail.html), comprobado el 2026-12-08). Las métricas de `FilesStuckDeletingAlarm`, `FilesFailedAlarm`, `ApprovalSignatureInvalidAlarm`, `FilesMismatchAlarm`, `RestoreMismatchAlarm` e `IngestMismatchAlarm` se emiten una sola vez al final de una ejecución, así que vuelven a `OK` al cabo de unos 5 minutos. Aunque vuelvan a `OK`, el estado de los archivos no cambia. Tras recibir una notificación, compruebe los elementos de ese `runId` con la consulta al ledger de «Recuperación de un borrado interrumpido». Si configura una alarma para que se mantenga mucho tiempo en `ALARM`, el siguiente problema que ocurra durante ese tiempo no se notifica, porque el estado no cambia. Este patrón da prioridad a entregar la notificación y deja que el estado lo lleve el ledger.

`outcome` en el resultado de una ejecución es `COMPLETED_WITH_ERRORS` cuando quedaron `DELETING` o `APPROVED`, o cuando quedaron `FAILED` o `MISMATCH` (si solo queda `CHANGED`, es `COMPLETED`).

El tema de notificaciones está cifrado con una clave de KMS administrada por el cliente. La clave administrada por AWS (`alias/aws/sns`) no permite editar la política de la clave, y para que EventBridge y las alarmas de CloudWatch publiquen en un tema cifrado hace falta una clave administrada por el cliente que permita a los principales de servicio `kms:GenerateDataKey*` y `kms:Decrypt` ([Gestión de claves de Amazon SNS](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), consultado el 2026-11-26). En la pasada completa que comprueba exclusiones y aprobación (2026-11-26) se confirmó que llegan la notificación de fallo de EventBridge y la notificación de las alarmas.

## Performance Considerations

Los valores predeterminados de concurrencia salen de estas 3 mediciones (1.000 archivos de 256 KiB, 1 archivo de 5,3 GB, 4 archivos de 2 GiB). Lo demás son factores de diseño y no se midió.
- Los archivos originales se leen 2 veces. La primera se lee desde el Access Point para calcular el hash, y la segunda la lee `CopyObject` en el lado del servidor. Se cobran las solicitudes de lectura y, para los datos que están en el pool de capacidad, también el cargo de lectura del pool de capacidad
- La concurrencia es `MapConcurrency` (1 por defecto, tanto en el archivado como en la restauración). En una medición, Lambda leyó 5,3 GB (unos 4,94 GiB) del Access Point en 69,8 segundos. Son unos 76 MB/s para un flujo de lectura, cerca de 6 décimas de la capacidad de rendimiento de 128 MBps de este entorno. Con 2 flujos saldrían unos 152 MB/s, por encima de la capacidad; como los archivos se leen 2 veces y el mismo volumen atiende también las lecturas y escrituras del negocio, el valor predeterminado es 1. El resultado de leer archivos grandes con alta concurrencia está en el punto siguiente. Con 1.000 archivos de 256 KiB, la duración total con `MapConcurrency` 10 fue de 7 minutos 7 segundos, menor que los 69 minutos 10 segundos con 1. Si lo sube, observe durante la ejecución `DataReadBytes` del sistema de archivos y la latencia de los clientes del negocio
- 4 archivos de 2 GiB (`GLACIER`, dry run hasta el cálculo del hash y la copia) se midieron en paralelo con una sonda NFSv3 sobre el mismo volumen (desde otro cliente, una operación pequeña que cada 0,5 segundos lee 4 KiB con `O_DIRECT` y escribe 4 KiB con `O_DSYNC` y mide su latencia. No forma parte de este repositorio) (2026-12-06 UTC, 1.ª generación `SINGLE_AZ_1` de 128 MBps, 1 medición por configuración). En ambos casos se leyeron 16 GiB, porque cada archivo se lee 2 veces. Con `MapConcurrency` 4, el cálculo del hash y la copia terminaron en 1 minuto 19 segundos, la lectura del sistema de archivos fue de unos 286 MB/s en el minuto más activo, `NetworkThroughputUtilization` llegó como máximo al 113 % y la CPU como máximo al 43 %. La latencia de lectura de la sonda subió a p90 6,0 ms, p99 554 ms y máximo 575 ms (p50 en reposo 0,9 ms). En la escritura, p99 fue 8,3 ms. Con `MapConcurrency` 1 tardó 4 minutos 30 segundos, la lectura fue de unos 72 MB/s, el uso máximo del 58 %, la CPU máxima del 18 %, y la lectura de la sonda tuvo p99 2,7 ms y un máximo de 4,3 ms. Al leer archivos grandes en un sistema de archivos de 128 MBps, con un `MapConcurrency` superior a 1 la latencia de lectura de otros clientes puede llegar a varios cientos de ms. Durante la ejecución, observe `DataReadBytes`, `NetworkThroughputUtilization` y la latencia de los clientes
- El valor predeterminado de 5 GiB de `LargeFileThresholdBytes` se decide por el límite de un solo `CopyObject`. Si un flujo de lectura es constante a unos 76 MB/s, en los 15 minutos (900 segundos) de Lambda se pueden leer, por cálculo, unos 63 GiB, pero es una medición en un solo punto
- El listado carga todos los resultados de `ListObjectsV2` en la memoria de una función Lambda. Si supera algunos millones de archivos, divida con `prefix`
- `selection=ATIME` recorre los directorios en profundidad. El límite del recorrido es de 200.000 entradas (`ONTAP_SCAN_LIMIT`), y si se supera se devuelve el resultado obtenido hasta ese punto
- La espera de la restauración depende de la clase y del `tier`. Según AWS, S3 Glacier Deep Archive tarda por lo general hasta 12 horas y, para volúmenes grandes, hasta 48 horas. El valor predeterminado de `RestoreMaxWaitHours` es 72. En clases con espera larga, un `RestorePollMinutes` mayor reduce las transiciones de estado del sondeo. En las restauraciones medidas con `Standard` y `Bulk`, el primer archivo volvió a las 3 horas 10 minutos y a las 5 horas 28 minutos, y con el `MapConcurrency` 1 predeterminado las esperas de cada archivo se acumulan (sección de restauración). En la restauración `Standard` medida en este patrón, el primer archivo de S3 Glacier Deep Archive llegó en unas 8 horas 21 minutos (`MapConcurrency` 4, sección de restauración)
- Una tarea de Fargate se corta a los `FargateTimeoutSeconds` (7200 segundos por defecto). Cada Task tiene `TimeoutSeconds`, y un tiempo agotado se reintenta

#### Escala y duración

| Número | `MapConcurrency` 1 | `MapConcurrency` 10 |
|---|---|---|
| 1.000 | 69 minutos 10 segundos (medido) | 7 minutos 7 segundos (medido) |
| 10.000 | unas 11,5 horas (extrapolado con 4,15 segundos por archivo) | unas 1,2 horas (extrapolado con 0,43 segundos por archivo) |
| 100.000 (límite de `maxFiles`) | unos 4,8 días | unas 11,9 horas |

La fila de 1.000 archivos corresponde a archivos de 256 KiB, `GLACIER`, 2026-11-29 a 2026-11-30 UTC, 1 medición cada una (incluida la espera de la aprobación). Los valores desde 10.000 archivos son una extensión lineal del valor de 1.000 archivos y no se midieron (motivo: coste y tiempo). Con archivos grandes o una espera larga de la aprobación, estos valores no se aplican. Con muchos archivos, divida con `prefix` y repita ejecuciones con `maxFiles` fijado. El borrado tras la aprobación debe abarcar un número de archivos que termine dentro de `ApprovalValidityHours` (24 horas por defecto).

La etapa de borrado trata un archivo por llamada. El registro de firma (la lista de todos los archivos aprobados) se lee de S3 una sola vez por entorno de ejecución de Lambda y se verifica con KMS. Los archivos que ese entorno procesa a continuación usan el registro ya verificado. El tamaño del registro de firma es proporcional al número de archivos aprobados. Si sube `MapConcurrency`, también aumentan `kms:Verify` y la lectura del registro de firma, según el número de entornos de ejecución. No se midió la duración de la etapa de borrado por sí sola ni la lectura de registros de firma con 10.000 archivos o más.

## Estimación de costes

La factura se leyó para 2 ejecuciones de 1.000 archivos de 256 KiB (tabla «Tipo de uso» de esta sección). A continuación están el uso medido y una fórmula para estimar a partir de los precios publicados.

Las transiciones de estado por archivo fueron las siguientes en 2 pasadas completas (cada una, el valor de 1 medición).

| Ejecución | Transiciones de estado por archivo | Fuente |
|---|---|---|
| Dry run del archivado | 17 (119 ÷ 7), 18 (72 ÷ 4) | Pasada completa con 7 archivos, uno de 5,5 GiB; pasada completa que comprueba exclusiones y aprobación |
| Archivado de producción (con borrado) | 18 (127 ÷ 7), 19,5 (78 ÷ 4) | Pasada completa con 7 archivos, uno de 5,5 GiB; pasada completa que comprueba exclusiones y aprobación |
| Restauración (`Expedited`. La pasada completa que comprueba exclusiones y aprobación incluye el cotejo tras restaurar) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Pasada completa con 7 archivos, uno de 5,5 GiB; pasada completa que comprueba exclusiones y aprobación |

En las clases con espera larga, las transiciones de estado aumentan con cada sondeo.

El número de solicitudes de una ejecución de 1.000 archivos está en «Uso» del «Registro de mediciones».

La factura de una ejecución de 1.000 archivos (un día, 2026-11-30 UTC, ap-northeast-1, valores por cuenta de Cost Explorer). Para S3, Lambda y Step Functions no hay datos por recurso, y los valores no están asociados a las 2 ejecuciones. Las demás solicitudes de S3 del mismo día incluyen partes de otros trabajos, por lo que no se incluyen.

| Tipo de uso | Cantidad | Importe facturado |
|---|---|---|
| Transiciones de estado de Step Functions | 32.975 | $0.82 |
| Solicitudes PUT a S3 Glacier Flexible Retrieval | 2.031 | $0.07 |
| Lambda | Menos de $0.001 por tipo de uso | Menos de $0.001 |

Por cada 1.000 archivos, las transiciones de estado son unos $0.41 (unas 16,5 por archivo) y los PUT a Glacier unos $0.035. No incluye el precio de almacenamiento ni el período mínimo de almacenamiento. Para su propia estimación, tome de las páginas de precios los precios que correspondan a la región y la fecha.

Almacenamiento adicional por objeto ([Comparación de clases de almacenamiento de Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), consultado el 2026-11-26):

| Clase | Período mínimo de almacenamiento | Añadido por objeto, tamaño mínimo facturado |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 días | Tamaño mínimo facturado de 128 KB |
| S3 Glacier Flexible Retrieval | 90 días | 40 KB de metadatos (32 KB al precio de esta clase, 8 KB al precio de S3 Standard) |
| S3 Glacier Deep Archive | 180 días | 40 KB de metadatos (32 KB al precio de esta clase, 8 KB al precio de S3 Standard) |

Fórmula de estimación: coste mensual ≒ número × transiciones de estado por archivo × precio por transición + tiempo de ejecución de Lambda y Fargate × precio + número × (precio de las solicitudes como `CopyObject`, `HeadObject` y `DeleteObject`) + almacenamiento (datos + número × añadido) × precio de la clase + cargos de recuperación al restaurar. Los precios están en [Precios de Amazon S3](https://aws.amazon.com/s3/pricing/) y [Precios de AWS Step Functions](https://aws.amazon.com/step-functions/pricing/); póngalos tras comprobar la región y la fecha. Aquí no se escriben precios.

### Control del coste y costes fijos

- El límite de una ejecución es `maxFiles` (1.000 por defecto, máximo 100.000). En ejecuciones de prueba use de 5 a 20
- Al crear la pila quedan estos costes fijos. Dos claves de KMS (de las notificaciones y de los tokens de tarea) y, con `ApprovalSigning=true` (valor predeterminado), la clave de firma como tercera. A 1 dólar estadounidense al mes cada una ([Precios de AWS KMS](https://aws.amazon.com/kms/pricing/), comprobado el 2026-12-08). 12 alarmas de CloudWatch (las 3 alarmas de la ingesta solo si se despliega la ingesta); compruebe el precio según la región y la fecha en [Precios de Amazon CloudWatch](https://aws.amazon.com/cloudwatch/pricing/). Si usa Fargate o una función Lambda dentro de la VPC, también hace falta una puerta de enlace NAT (facturada por horas y por GB procesados). Este valor no se midió
- En Cost Explorer no se puede obtener el coste por ejecución, porque para S3, Lambda y Step Functions no hay datos por recurso. Si opera varias pilas, ponga una etiqueta por pila y active las etiquetas de asignación de costes. Después de activarlas, tardan en tener efecto. Los presupuestos (AWS Budgets) y la detección de anomalías de coste los configura el usuario. Esta pila no los crea
- Las transiciones de estado de la espera de la restauración aumentan con cada `RestorePollMinutes`. Una comprobación son 4 estados (`WaitRestore`, `HeadRestore`, `CheckRestore`, `RestoreStateChoice`) y cada estado es 1 transición (contado a partir de la definición de la máquina de estados, no es una medición de la factura). Las transiciones de la espera por archivo son 4 × redondeo hacia arriba (duración de la recuperación ÷ `RestorePollMinutes`). Si se espera S3 Glacier Deep Archive `Standard` (medido: primer archivo a las 8 horas 21 minutos aproximadamente) con el intervalo predeterminado de 30 minutos, son unas 17 comprobaciones y unas 67 transiciones; con 5 minutos, unas 101 comprobaciones y unas 401 transiciones. En un `tier` con esperas de varias horas o más, suba `RestorePollMinutes`
- Las solicitudes de lectura y de copia a través del Access Point también están sujetas a los precios de solicitudes de S3. Las condiciones de facturación de S3 Access Points de FSx for ONTAP se comprueban en la [página de precios de FSx for ONTAP](https://aws.amazon.com/fsx/netapp-ontap/pricing/). El número de una ejecución de 1.000 archivos está en «Uso»
- Al restaurar se aplican los cargos de recuperación de S3 Glacier, el cargo de la solicitud de recuperación, el almacenamiento de la copia temporal (`days` días) y las transiciones de estado de la espera. Los precios por clase y `tier` se comprueban en [Precios de Amazon S3](https://aws.amazon.com/s3/pricing/)
- Las copias de un dry run también están sujetas al precio de almacenamiento de la clase de archivado y al período mínimo de almacenamiento ([Limpieza tras un dry run](#limpieza-tras-un-dry-run)). Con `EnableArchiveVersioning=true`, las versiones de sobrescrituras y borrados siguen acumulándose (esta plantilla no tiene una regla que haga caducar las versiones antiguas)

## Governance Note

> Este patrón ofrece orientación técnica de arquitectura. No es asesoramiento legal, de cumplimiento ni regulatorio. Las organizaciones deben consultar a profesionales cualificados.
- El resultado del cotejo y la aprobación son señales de apoyo para la decisión final de una persona. No se usa IA
- Si hay que cumplir períodos de retención e inmutabilidad, este patrón no lo admite. No usa Object Lock ni similares, por lo que se puede borrar con el permiso adecuado
- Clasificación de la salida: el ledger y los manifiestos contienen rutas de archivos, tamaños, hashes y atributos. Las rutas pueden incluir nombres de personas o identificadores de pacientes o de casos, por lo que `data_classification` de la salida es por defecto `RESTRICTED` («acceso restringido» en `shared/data_classification.py`). Si la clasificación de los datos de origen es más estricta, ajústela con el parámetro `DataClassification`. La clasificación la decide el usuario. El contenido de los archivos entra en el bucket de archivado, así que trátelo con la misma clasificación que los datos de origen
- Human Review: todo borrado pasa por la aprobación de una persona. No hay aprobación automática por nivel de confianza. La ingesta no borra nada, y el valor predeterminado de `requireApproval` es `true`, pero con `"requireApproval": false` se puede ejecutar sin aprobación. De forma predeterminada, no se borra si la identidad que inició y la que aprobó son la misma. Esa comparación es entre valores declarados y no es una prueba de identidad. El control posterior es `userIdentity` de CloudTrail
- IAM: `s3:DeleteObject` sobre el Access Point solo lo tiene el rol de la función `delete`, y `s3:PutObject` sobre el Access Point solo lo tienen la máquina de estados de la restauración y el rol de la tarea de Fargate de la restauración. La tarea de Fargate del archivado solo copia y no tiene permiso ni para borrar ni para sobrescribir los archivos originales. Nadie tiene permiso para borrar elementos del ledger. Si se desplegó la ingesta, a las identidades con `s3:PutObject` sobre el Access Point se suma el rol de la máquina de estados de la ingesta. La ingesta no borra nada. Ninguna función de esta pila tiene permiso para borrar objetos del bucket de archivado. Sin embargo, otras identidades de la misma cuenta a las que se permita `s3:DeleteObject` pueden borrar copias. Justo antes del borrado, la función `delete` vuelve a leer la copia y, si falta o difiere del ledger, no borra el archivo del volumen (`NOT_VERIFIED`). Las identidades que pueden borrar objetos del bucket las limita el usuario con políticas de IAM, políticas de control de servicios y la política del bucket. El versionado (`EnableArchiveVersioning`) permite deshacer sobrescrituras y borrados, pero no es Object Lock, y con permiso también se pueden borrar las versiones.
- Auditoría: la aprobación y el borrado quedan en el ledger (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), en `manifests/<runId>-approval.json` y en el historial de ejecuciones y los registros de Step Functions. El borrado queda en CloudTrail solo si activó los eventos de datos de S3 en el trail. En la comprobación de la ruta de aprobación y restauración (2026-11-28), en un trail con `AWS::S3::AccessPoint` como `resources.type` quedaron 11 eventos `DeleteObject`, todos del rol de la función `delete`
- Número de copias: si no configura una segunda copia, tras el borrado el objeto del bucket de archivado es la única copia. La notificación de aprobación lo indica
- Lugares donde queda información de los archivos cuando llega una solicitud de eliminación (por ejemplo, una solicitud de borrado de datos personales). Este patrón no los borra automáticamente. Cuáles se borran y cuándo lo decide la organización del usuario. Este documento no es un juicio jurídico

  | Lugar | Qué información queda | Cuánto tiempo queda |
  |---|---|---|
  | Bucket de archivado (con `EnableArchiveVersioning=true`, también las versiones antiguas) | El contenido de los archivos | Hasta que una identidad con permiso lo borre |
  | Bucket de la segunda copia | El contenido de los archivos | Hasta que una identidad con permiso lo borre |
  | Ledger (DynamoDB) | Ruta, tamaño, suma de comprobación, uid, gid, mode, mtime, atime, registro de aprobación | Los elementos no tienen caducidad (TTL) y permanecen aunque se elimine la pila |
  | `manifests/` | La lista con rutas, registros de aprobación, resultados | Hasta que una identidad con permiso lo borre |
  | Snapshots de volumen, destinos de SnapMirror, copias de seguridad de volumen | El contenido de los archivos borrados | Según el ajuste de conservación de cada uno |
  | Eventos de datos de CloudTrail | Nombres de clave | Según la configuración del trail |
  | Historial de ejecuciones de Step Functions | Puede incluir claves de archivos | 90 días después de cerrarse la ejecución |
  | Registros de las funciones | Pueden incluir claves de archivos (el registro de la función `delete` muestra los primeros 12 caracteres del SHA-256 en lugar de la clave) | `LogRetentionInDays` (90 días por defecto). Desaparecen al eliminar la pila |
  | Historial de las alarmas | Nombre y estado de la alarma | 30 días |

- Decida antes, con quienes administran los registros, el período de conservación del ledger, de `manifests/`, de las copias de los dry run y de los registros. Hasta que se decida, no borre el ledger ni `manifests/`
- Cuando elimine objetos archivados (por ejemplo, con el ciclo de vida de S3), no pasan por el flujo de aprobación de este patrón. Obtenga aparte la aprobación de la eliminación. Si borra objetos del bucket con el ciclo de vida de S3, el ledger sigue en `DELETED` y mantiene el registro de que existe una copia. No se midió el comportamiento si después se inicia una restauración

## Restricciones y puntos sin comprobar

- La copia directa del Access Point a un bucket de otra región dio `AccessDenied` (1 Access Point, 1 vez). La segunda copia se limita a buckets de la misma región
- La comprobación es en un volumen de estilo UNIX. Un cambio de contenido que no cambia el tamaño ni mtime no se detecta con la comprobación de ETag y tamaño («Comportamiento confirmado en ejecuciones reales de extremo a extremo» en el «Registro de mediciones»). `chown` y `chmod` no cambiaron ni el ETag ni `LastModified` (archivo de 64 KiB, igual tras 30 segundos, 2026-12-06 UTC, 1 medición). Por tanto, un cambio de propietario y modo tampoco se detecta con la comprobación de ETag y tamaño
- Los atributos se obtienen con el listado de directorios. Para un archivo se lee todo el directorio padre, así que es lento en directorios grandes
- El versionado del bucket de archivado no es Object Lock. Las versiones permanecen, pero con permiso también se pueden borrar
- Los archivos de más de 50 GiB no se seleccionan de forma predeterminada. Si los incluye con `allowOversize: true`, la restauración solicita la recuperación de S3 Glacier pero no copia al Access Point, y el ledger queda en `RESTORED_IN_BUCKET`. Se descargan directamente desde la clave del bucket
- `requestedBy` y `approver` son declaraciones. La separación por identidad se comprueba con IAM y CloudTrail
- La ingesta solo trata un bucket de origen por pila (`IngestSourceBucketName`). Una ejecución llega a 1.000 archivos como máximo, y el `HeadObject` del listado lo hace una única Lambda. No hay un mecanismo para continuar una ejecución interrumpida; para ingerir de nuevo el mismo contenido, use un `runId` nuevo. Las claves ya copiadas pasan a `EXISTS`
- Lo que no se midió en la ingesta. Clasificación de los motivos: técnicamente difícil o fuera del alcance de esta comprobación. Los puntos son los siguientes. Si el rol de tarea de Fargate (más de 5 GiB) también necesita `kms:Decrypt` (bucket de origen con SSE-KMS; motivo: fuera del alcance). El 2026-12-10 se midieron `Standard` y `Bulk` de S3 Glacier Deep Archive, la espera secuencial de 5 archivos con `MapConcurrency=1` y la ingesta desde un bucket de origen con SSE-KMS («Resultados de las comprobaciones adicionales»). No se midió la copia tras una restauración `Bulk` de S3 Glacier Flexible Retrieval (motivo: tiempo). Los siguientes 4 puntos, que no se habían medido en la comprobación del 2026-12-07, se midieron el 2026-12-08 («Comprobación real de la versión modificada (2026-12-08 UTC)»): `INGEST_MISMATCH` cuando el contenido copiado difiere del origen (se reprodujo con un proceso paralelo que reescribe la clave del Access Point de destino), una ejecución de 1.000 archivos y el cambio de `MapConcurrency`, la verificación con `tools/verify_approval_chain.py` sobre el registro de aprobación de la ingesta, e ingesta con `ApprovalSigning=false`.
- Lo que no se midió con usuarios UNIX de LDAP, OIDC y la auditoría de estilo UNIX. La clasificación del motivo es tiempo, fuera del alcance o técnicamente difícil. LDAP con enlace y el retraso en las respuestas de LDAP (motivo: tiempo; se midió con acceso anónimo y 1 servidor). La transición a `MISCONFIGURED` (no apareció durante paradas de 32 minutos 25 segundos y de 6 horas; una parada de más de 6 horas, motivo: tiempo). El nombre de la capa que conserva el uid anterior, y ejecutar `vserver nfs credentials flush` (motivo: tiempo; la llamada REST devolvió `404`). La auditoría de ONTAP para un Access Point de un usuario de LDAP (motivo: tiempo). Otras formas de indicar un Access Point de FSx for ONTAP como destino de S3 Access Grants (motivo: se rechazaron 2 formas y no se probaron más). El 2026-12-10 se midieron LDAPS, STARTTLS, el uso de un usuario de AD como `UnixUser`, el filtrado por grupos de OIDC y el comportamiento tras la caducidad del token, y SAML («Resultados de las comprobaciones adicionales»).
- Entre la comprobación de que no se sobrescribe y la escritura queda una ventana. S3 Access Points de FSx for ONTAP no admiten escritura condicional (Limitations de «Access point compatibility» en la FSx for ONTAP User Guide, comprobado el 2026-12-08), así que si se crea un archivo con el mismo nombre después de la comprobación y antes de terminar la escritura, se sobrescribe. En los archivos hasta el umbral (5 GiB por defecto), la ventana va desde la comprobación hasta el fin de `CopyObject`. En los que lo superan, va desde la comprobación de la tarea de Fargate hasta el fin de la copia por partes. No se midió la duración de la ventana. Si crea un snapshot del volumen antes de restaurar, puede recuperar del snapshot el contenido anterior que se sobrescribió
- Ventana antes del borrado: `DeleteObject` del Access Point no admite el borrado condicional, así que si se reescribe el archivo entre la comprobación con `HeadObject` y el borrado, no se detecta. Esta ventana equivale a un viaje de ida y vuelta de la API
- La restauración y la ingesta no restauran las ACL ni el propietario de NTFS («Volver a fijar los atributos»). La ACL de un archivo ingerido procede de la herencia del directorio padre de destino ([Aplicar permisos y auditoría a los archivos ingeridos](#aplicar-permisos-y-auditoría-a-los-archivos-ingeridos))
- No incluya en la ingesta directorios de datos tabulares (no hay patrón de exclusión). No es posible una sincronización continua («Cómo elegir entre métodos de ingesta»)

## Registro de mediciones

El comportamiento de este patrón se comprobó con pruebas unitarias y con comprobaciones en un sistema real en AWS. Las comprobaciones en el sistema real se hicieron del 2026-11-24 al 2026-12-10 (UTC) en FSx for ONTAP (ONTAP 9.19.1P4D1; solo en la comprobación del 2026-12-08 no se registró la versión, y las comprobaciones del 2026-12-09 usaron 9.19.1P4D3) en ap-northeast-1. Cada punto del 2026-12-09 se ejecutó 3 veces o más (salvo los que indican otro número), y cada uno de los demás 1 vez. Salvo que se indique otra cosa, el sistema de archivos era de 1.ª generación `SINGLE_AZ_1` (128 MBps). Un sistema de archivos de 2.ª generación, `MULTI_AZ_2` (384 MBps), se usó solo 1 vez. Una SVM unida a AD también se usó solo 1 vez. Se creó como control en el mismo sistema de archivos (de 1.ª generación) que la SVM no unida a AD (punto Active Directory de «Comportamiento confirmado en ejecuciones reales de extremo a extremo»). Para las comprobaciones de permisos y auditoría del 2026-12-09, la SVM con servidor CIFS de grupo de trabajo y la SVM unida a AD se crearon en sistemas de archivos distintos (ambos `SINGLE_AZ_1` de 1.ª generación). Las comprobaciones de LDAP, OIDC, auditoría UNIX y espera de restauración se hicieron en otro sistema de archivos más (`SINGLE_AZ_1` de 1.ª generación, 1.024 GiB, 128 MBps). Las conclusiones: (1) el flujo de copiar, cotejar, aprobar, borrar, restaurar e ingerir funcionó, (2) un borrado sin aprobación, una discrepancia en el cotejo de la copia y un cambio durante la espera de la aprobación no llevaron a borrar archivos, (3) lo que no se midió está escrito en «Lo que no se ha comprobado» y en «Restricciones y puntos sin comprobar». Si necesita el fundamento de las cifras, abra el apartado desplegable siguiente.

<details>
<summary>Lista de comprobaciones, resultados por paso, uso, comportamiento confirmado en el sistema real, resultados de la firma, de la ingesta, de los permisos y la auditoría, y de LDAP y OIDC (unas 440 líneas)</summary>

### Lista de comprobaciones

Bajo el título de cada punto se escriben el entorno, las condiciones y lo comprobado. Salvo que se indique otra cosa, el entorno es el del primer punto (comprobación del comportamiento de AWS que se da por supuesto).

#### Comprobación del comportamiento de AWS que se da por supuesto (2026-11-24, 2026-11-26)

Condiciones: se comprobó 1 vez en un sistema real el comportamiento de AWS que este patrón da por supuesto (registrado en el material de comparación citado en la descripción general, 2026-11-24 y 2026-11-26, ap-northeast-1, 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root)

- Con `ChecksumAlgorithm=SHA256` en `CopyObject`, `ChecksumSHA256` del bucket coincidió como `FULL_OBJECT` con el SHA-256 del archivo (hasta 8 MiB).
- En la copia multiparte de 5,5 GiB, el SHA-256 fue `COMPOSITE` y el CRC64NVME coincidió como `FULL_OBJECT`.
- Con un ETag antiguo, `--copy-source-if-match` da `PreconditionFailed`.
- `DeleteObject` del Access Point no admite `If-Match`.
- En la integración con el SDK de Step Functions se pudo pasar el alias del Access Point como `Bucket`

#### Pruebas unitarias y pruebas de estructura

Condiciones: comprobado en este repositorio

- Pruebas unitarias con moto y pruebas de estructura de las máquinas de estados y de IAM.
- No hay conexión con AWS.
- Los permisos y ajustes de los [Requisitos para el despliegue y la operación](#requisitos-para-el-despliegue-y-la-operación) se comprueban con las pruebas

#### Pasada completa con 7 archivos, uno de 5,5 GiB (2026-11-26)

Condiciones: se comprobó 1 vez en la pasada completa con 7 archivos, uno de 5,5 GiB (2026-11-26, ap-northeast-1, 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root, `selection=ATIME`, `GLACIER`, 7 archivos)

- Con la API REST de ONTAP se pudo hacer la selección por `accessed_time` y obtener uid, gid, mode, mtime y atime. La raíz es la raíz del volumen, y a la ruta no se le antepone barra. `unix_permissions` se devolvió como el entero `640`
- `ItemReader` y `ResultWriter` del Distributed Map funcionaron
- Fargate hizo la copia multiparte de 5,5 GiB (con `CopySourceIfMatch`) y el CRC64NVME coincidió con el ledger
- Lambda calculó el hash de 5,3 GB (unos 4,94 GiB) en 69,8 segundos (memoria 2048 MB, uso 152 MB)
- Se creó la segunda copia y superó el cotejo
- Tras la aprobación, los 6 archivos aprobados pasaron a `DELETED`
- Un archivo reescrito por NFS durante la espera de la aprobación pasó a `CHANGED` y no se borró
- Al rechazar la aprobación, no se borró nada
- La restauración con `Expedited` (incluido el archivo de 5,5 GiB) funcionó y coincidió el SHA-256 de los 6 archivos restaurados. El 1 archivo restante de los 7 ya estaba reescrito y no se borró ni se restauró
- Con `reapply.sh`, uid, gid, mode y mtime volvieron a los valores originales

#### Pasada completa que comprueba exclusiones y aprobación (2026-11-26)

Condiciones: se comprobó 1 vez cada punto en la pasada completa que comprueba exclusiones y aprobación (2026-11-26, ap-northeast-1, 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root, `GLACIER`, con segunda copia. El dry run con `selection=ATIME`, el de producción con `selection=MTIME` y obtención de atributos con ONTAP REST. Archivos de 64 B a 1 MiB y un archivo disperso de 51 GiB)

Esta pasada completa comprobó puntos que no había comprobado la pasada con 7 archivos, uno de 5,5 GiB.

- En la selección con `maxFiles=50`, 3 archivos de 64 B y 1 archivo de 131.071 B quedaron fuera por el tamaño mínimo, y el de 131.073 B se mantuvo
- Los archivos `*.vmdk` y los archivos con el prefijo indicado para conservación quedaron fuera de la selección
- El archivo disperso de 51 GiB figuró en el ledger como `SKIPPED_TOO_LARGE` y no se copió
- Un `runId` ya usado y una entrada de producción sin `requestedBy` se detuvieron con un error de entrada
- La aprobación con el mismo ARN que la identidad que inició dio `APPROVAL_REFUSED` y no se borró nada
- Una llamada directa a la función `delete` sin aprobación dio `NOT_APPROVED` y no se borró nada
- Con la aprobación de otra identidad se borraron 3 archivos, y 1 archivo reescrito durante la espera de la aprobación quedó como `CHANGED`
- En el cotejo posterior a la restauración, 3 archivos pasaron a `RESTORE_VERIFIED`
- La alarma pudo publicar en un tema cifrado con KMS

#### Comprobación de la llamada directa a la función de borrado (2026-11-26)

Condiciones: se comprobó 1 vez cada punto en la comprobación de las llamadas directas (2026-11-26, el mismo Access Point de la misma cuenta, `selection=MTIME`, `GLACIER`, sin Fargate, 8 archivos de 256 KiB, `MapConcurrency=1`)

- Si se detenía la ejecución justo después de la aprobación, quedaban elementos con `APPROVED`.
- Una llamada directa de la función `delete` sobre esos elementos dio `NOT_APPROVED` (`approval not current`) con el `claim` de otra ejecución, y también `NOT_APPROVED` (`claiming execution is not running`) con el `claim` con el ARN de la propia ejecución detenida, y en ambos casos no se borró nada.
- `reconcile` devolvió los elementos que quedaban a `VERIFIED`.
- En el borrado normal de una ejecución en curso, todos los elementos aprobados pasaron a `DELETED`.
- Tras la aprobación y tras el rechazo, el parámetro del token de tarea había desaparecido.
- El token estaba cifrado con la clave de KMS de la pila

#### Comprobación de la ruta de aprobación y restauración (2026-11-28)

Condiciones: se comprobó 1 vez cada punto en la comprobación de la ruta de aprobación y restauración (2026-11-28, ap-northeast-1, 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root, `GLACIER`, con segunda copia, con Fargate, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`)

- Al aprobar con un rol de IAM temporal creado solo para aprobar, 3 archivos (uno de 5,5 GiB) pasaron a `DELETED`.
- La aprobación de la misma identidad que inició fue `APPROVAL_REFUSED`.
- En CloudTrail, `userIdentity` de `SendTaskSuccess` (evento de administración) era el rol de aprobación en la aprobación aceptada y la identidad que inició en la aprobación rechazada.
- Los 11 eventos `DeleteObject` (eventos de datos de un trail con `resources.type` igual a `AWS::S3::AccessPoint`) eran todos del rol de la función `delete`, y `resources` incluía `AWS::FSx::Volume`, `AWS::S3::AccessPoint` y `AWS::S3::Object`.
- En la restauración del archivo de 5,5 GiB, la tarea de Fargate hizo la copia y el cotejo posterior a la restauración, y quedó en `RESTORE_VERIFIED` (el SHA-256 coincidió con el valor registrado antes por NFS).
- Un reintento de borrado con el `claim` de una ejecución en curso dejó en `DELETED` un archivo ya borrado (`already gone on retry`).
- Al iniciar con `"resume": true` una ejecución que terminó con `COMPLETED_WITH_ERRORS`, `reconcile` puso en `DELETED` 1 elemento ya borrado y en `VERIFIED` 1 que quedaba, y tras la aprobación ese 1 elemento se borró.
- Un elemento con `APPROVED` cuya aprobación tenía más de 1 hora dio `NOT_APPROVED` (`approval not current`) incluso con el `claim` de una ejecución en curso, y el control con una hora de aprobación inmediatamente anterior fue `DELETED`.
- Cuando la espera de la aprobación duró unos 69 minutos, `ApprovalPendingAlarm` pasó a `ALARM` y llegó la notificación.
- Al colocar por NFS otro archivo en una ruta borrada y luego restaurar, dio `EXISTS` y el SHA-256 del archivo de NFS no cambió.
- Al sustituir la copia del bucket de archivado por una versión con otro contenido y restaurar, dio `RESTORE_MISMATCH` y `RestoreMismatchAlarm` pasó a `ALARM`.
- Al devolver la versión original a la más reciente y restaurar con `"retryMismatched": true`, dio `RESTORE_VERIFIED`.
- Un dry run con `selection=ATIME` 12 segundos y unos 5 minutos después de poner atime en 2020 con `touch -d` seleccionó 2 archivos en ambos casos

#### Comprobación de la firma de aprobación (2026-11-29)

Condiciones: se comprobó 1 vez cada punto en la comprobación de la firma de aprobación (2026-11-29, ap-northeast-1, 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root, `selection=MTIME`, `GLACIER`, sin segunda copia, sin Fargate, archivos de 256 KiB, `ApprovalSigning=true`)

- Se comprobaron la creación de un registro de aprobación firmado, la verificación antes del borrado, la ejecución de la herramienta de auditoría y el cotejo con CloudTrail. El resultado está en «[Resultado de la comprobación de la firma de aprobación](#resultado-de-la-comprobación-de-la-firma-de-aprobación)»

#### Comprobaciones adicionales (2026-11-29 a 2026-11-30 UTC)

Condiciones: comprobaciones adicionales, 1 vez cada una (2026-11-29 a 2026-11-30 UTC, salvo indicación contraria ap-northeast-1, 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, salvo indicación contraria `MapConcurrency=1`)

- Se comprobó que la espera de la aprobación termina con `States.Timeout` y que la función `watchdog` borra los tokens de tarea que quedan
- Se midieron las esperas de la restauración con `Standard` y `Bulk`
- Se midieron ejecuciones de 1.000 archivos de 256 KiB con `MapConcurrency` 1 y 10
- A partir de un snapshot del volumen, se comprobó que se pueden leer los archivos borrados y cuánta capacidad se recupera tras el borrado
- Unos 10 segundos después de `touch -a`, se ejecutó 10 veces un dry run con `selection=ATIME` y se comprobó si se seleccionaba el archivo
- Se sustituyeron, se restauraron y se borraron registros firmados y el comienzo de la cadena del ledger para comprobar la detección
- En Multi-AZ de 2.ª generación, con un usuario UNIX distinto de root y en un volumen de estilo NTFS con un usuario local de Windows, se comprobaron los resultados del archivado, el borrado y la restauración
- Se copió un archivo de 51 GiB del Access Point al bucket
- Los resultados están en las secciones siguientes y en «[Resultado de la comprobación de la firma de aprobación](#resultado-de-la-comprobación-de-la-firma-de-aprobación)»

#### Comprobaciones con ajustes cambiados (2026-12-06 UTC)

Condiciones: 1 vez cada una (2026-12-06 UTC. El entorno es el del primer punto, el sistema de archivos es de 128 MBps, salvo indicación contraria `ApprovalSigning=true`)

- Sin política en el Access Point, el flujo funcionó desde la aprobación hasta el borrado solo con los roles de IAM de la pila de la misma cuenta (2 archivos de 256 KiB, `DEEP_ARCHIVE`)
- Se restauraron 2 archivos de 256 KiB de S3 Glacier Deep Archive con `Standard` y `MapConcurrency` 4. Ambos quedaron en `RESTORE_VERIFIED` (el SHA-256 leído por NFS coincidió con el ledger), con propietario 0:1, modo 644 y resultado `COMPLETED`
- Se ejecutó un dry run de 4 archivos de 2 GiB (`GLACIER`) con `MapConcurrency` 4 y 1, y se midió la latencia de una sonda NFSv3 sobre el mismo volumen
- Se comprobó que se puede restaurar desde un destino de SnapMirror (dentro de la misma SVM, `MirrorAllSnapshots`) y cuánto tiempo permanecen en el destino los archivos borrados
- En una SVM unida a Active Directory (AWS Managed Microsoft AD, volumen de estilo NTFS), se comprobó que funciona desde el archivado hasta la restauración y el error cuando no se alcanza el controlador de dominio
- Con `allowOversize: true`, funcionaron la selección, el cálculo del hash, la copia y el borrado tras la aprobación de un archivo de 51 GiB
- La factura de las 2 ejecuciones de 1.000 archivos del 2026-11-30 UTC se leyó en Cost Explorer
- Los resultados están en las secciones siguientes

#### Comprobación del proceso de ingesta (2026-12-07 UTC)

Condiciones: 1 vez cada una (2026-12-07 UTC. El entorno es el del primer punto, el sistema de archivos es de 128 MBps, un volumen nuevo de estilo UNIX creado para esta comprobación, `ApprovalSigning=true`, `RestorePollMinutes=1`)

- Se ingirieron 64 B y 1 MiB de S3 Standard sin aprobación y con aprobación
- Ni con rechazo de la aprobación, ni con aprobación de quien inició, ni con tiempo agotado de la aprobación se copió nada
- Se ingirieron 256 KiB de S3 Glacier Flexible Retrieval con `Expedited`
- Cuando en el Access Point había la misma clave, se registró `EXISTS` y no se sobrescribió
- Se ingirió un objeto con metadatos POSIX y se ejecutó `reapply.sh` por NFS
- Se ingirieron 10 MiB colocados con un SHA-256 multiparte (no utilizable como valor completo)
- Se ingirieron objetos de más de 50 GiB (unos 50,8 GiB) y de más de 5 GiB con Fargate (unos 5,08 GiB)
- El resultado está en «[Resultado de la comprobación de la ingesta](#resultado-de-la-comprobación-de-la-ingesta)»

#### Comprobación real de la versión modificada (2026-12-08 UTC)

Condiciones: 1 vez cada una (2026-12-08 UTC, ap-northeast-1, 1.ª generación `SINGLE_AZ_1` (128 MBps), volumen de estilo UNIX, usuario del Access Point UNIX root. En esta comprobación no se registró la versión de ONTAP. Se separaron el rol de quien inicia y el rol de quien aprueba, se asumieron en sesiones distintas, y se usó `RequireSeparateApprover=true`, `ApprovalSigning=true` y `ApprovalValidityHours=24`. La versión desplegada es el código anterior a la corrección de los defectos que se describen más abajo)

- Se comprobó, en el sentido del archivado, la pasada completa desde la aprobación hasta el borrado, `NOT_VERIFIED`, `MANIFEST_CHANGED` y `resume` con firma
- Se comprobó, en el sentido de la restauración, `EXISTS` y `FAILED` de la restauración y el rechazo de `RestorePollMinutes=1`
- Se comprobó, en el sentido de la ingesta, el fallo de la firma, sin firma, la caducidad de la aprobación (reproducida reescribiendo la hora de aprobación), 1.000 archivos e `INGEST_MISMATCH`
- Se ejecutó la herramienta de auditoría sobre la cadena completa y sobre aprobaciones paralelas
- Se comprobaron la actualización de ATIME y el retraso hasta que aparece en el listado de archivos de ONTAP, la ETag después de `chown` y `chmod`, y la clase de las versiones antiguas en un bucket con el versionado habilitado
- En la ingesta, se midió con `MapConcurrency` 1 y 4 el tiempo hasta terminar la restauración `Standard` de S3 Glacier Flexible Retrieval. 5 archivos cada vez, `ApprovalValidityHours=24`. En ambas ejecuciones se había cambiado `ApprovalSigning` durante la comprobación, por lo que, tras la restauración, todos los archivos se rechazaron en la verificación de la firma sin copiarse
- El resultado está en «[Resultado de la comprobación de la versión modificada](#resultado-de-la-comprobación-de-la-versión-modificada)»

#### Comprobación de permisos y auditoría en los archivos ingeridos (2026-12-09 UTC)

Condiciones: ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps), volúmenes con estilo NTFS y un usuario WINDOWS como usuario del Access Point. La SVM con servidor CIFS de grupo de trabajo y la SVM unida a AD están en sistemas de archivos distintos. El cliente Windows es Windows Server 2022 (t3.large). Cada punto se ejecutó 3 veces o más (salvo donde se indica el recuento).

- Con Windows y ONTAP REST se leyeron el propietario y la ACL de archivos ingeridos con `CopyObject` (el control es `PutObject`).
- Primero se fijó una ACL en el directorio padre, se ingirió y se leyó la ACL de los archivos y directorios nuevos. También se ingirió en un directorio padre de control cuya ACL no contenía al usuario del Access Point.
- En la misma ejecución se comprobó por SMB si un usuario permitido y un usuario no permitido pueden abrir el mismo archivo.
- Se activó la auditoría de ONTAP y se leyeron los registros de la ruta S3 y de la ruta SMB bajo un directorio padre con SACL y bajo uno sin SACL (el control).
- Se leyeron los eventos de datos de CloudTrail del bucket de S3 de entrega.
- Se ingirieron objetos con metadatos POSIX.
- En el servidor de grupo de trabajo se ejecutó 1 vez la máquina de estados `ingest` con 5 archivos. En la SVM unida a AD se hizo inalcanzable 1 vez el controlador de dominio.
- Los resultados están en «[Resultado de la comprobación de permisos y auditoría](#resultado-de-la-comprobación-de-permisos-y-auditoría)».

### Entorno de la pasada completa y resultados por paso

El entorno es ap-northeast-1, un sistema de archivos de FSx for ONTAP de 1.ª generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, un volumen con estilo de seguridad UNIX, y el usuario del sistema de archivos del Access Point es UNIX root. Se ejecutó el 2026-11-26 (las horas son hora de Japón), cada paso solo 1 vez. La configuración fue `selection=ATIME`, `GLACIER`, con segunda copia, Fargate con arm64, 2 vCPU y 8 GiB. Los datos fueron 6 archivos pequeños (3 de 64 B, 3 de 8 MiB. Propietario 1234:5678, modo 640, mtime y atime 2020-01-02) y 1 archivo de 5.905.580.032 B.

| Paso | Resultado | Duración |
|---|---|---|
| 1. Despliegue | Correcto | |
| 2. Dry run (`dryRun=true`) | Correcto. Los 7 archivos en `VERIFIED` (SHA-256 coincide en 6, CRC64NVME en 1), la segunda copia también en `VERIFIED`. 0 bytes borrados, y por NFS permanecieron los 7 archivos | 244 segundos (incluye unos 70 segundos de espera de la aprobación) |
| 3. Reescritura durante la espera de la aprobación | Por NFS se sobrescribieron 4 KiB de 1 archivo manteniendo el tamaño (mtime se actualizó). Tras la aprobación pasó a `CHANGED` (el ETag o el tamaño no coincidían) y no se borró | |
| 4. Producción (`dryRun=false`) y aprobación | 6 archivos en `DELETED`, 1 archivo en `CHANGED`. `bytesDeleted` es 5.922.357.440. Por NFS desaparecieron 6 archivos y solo quedó el 1 archivo reescrito | 310 segundos (172 segundos hasta la solicitud de aprobación, unos 6 segundos desde la aprobación hasta terminar) |
| 5. Restauración (`tier=Expedited`, `days=1`) | 6 archivos en `RESTORED` (incluido el de 5,5 GiB). El SHA-256 coincidió en los 6 archivos con el valor registrado por NFS antes del paso 1. El 1 archivo con `CHANGED` no está incluido | 287 segundos (los 5 archivos pequeños unos 2,5 minutos, la copia por Fargate de los 5,5 GiB 2 minutos 38 segundos) |
| 6. Rechazo de la aprobación (`send-task-failure`) | La ejecución terminó con `REJECTED_OR_TIMED_OUT` y 3 archivos permanecieron en `VERIFIED`. `deletedBy` está vacío y por NFS permanecieron los 3 archivos | 16 segundos |
| Adicional: hash de 5,3 GB (unos 4,94 GiB) con Lambda | `VERIFIED` (el SHA-256 coincide con el valor de NFS), la segunda copia también `VERIFIED` | Función `record` 69,8 segundos (memoria configurada 2048 MB, uso 152 MB) |
| Adicional: solicitud de recuperación duplicada | La segunda dio HTTP 409 `RestoreAlreadyInProgress`. La integración con el SDK de Step Functions la devuelve como `S3.S3Exception` | |

La retirada eliminó todos los recursos, y se comprobó volviendo a leerlos.

### Uso (una ejecución. No es la factura)

| Ejecución | Número de archivos | Duración | Transiciones de estado (padre + ejecución hija de Map) | Tarea de Fargate |
|---|---|---|---|---|
| Dry run | 7 | 244 segundos | 12 + 107 = 119 | 2 veces (hash y copia 96 segundos, segunda copia 35 segundos) |
| Producción | 7 | 310 segundos | 13 + 114 = 127 | 2 veces (94 segundos, 35 segundos) |
| Restauración | 6 | 287 segundos | 4 + 103 = 107 | 1 vez (156 segundos) |
| Rechazo | 3 | 16 segundos | 10 + 45 = 55 | 0 veces |

- Tiempo de ejecución total de Lambda (CloudWatch. Incluye ejecuciones fallidas y no incluye la ejecución de 4,94 GiB): `select` 13 veces 5,9 segundos, `ontap_rest` 11 veces 13,4 segundos (2 fallidas), `record` 17 veces 11,7 segundos, `ledger` 34 veces 9,1 segundos, `approval` 6 veces 4,3 segundos, `delete` 7 veces 5,6 segundos, `summarize` 5 veces 5,1 segundos, `restore` 26 veces 9,2 segundos
- Fargate: 5 tareas con un total de unos 416 segundos (2 vCPU, 8 GiB, arm64). DynamoDB (bajo demanda) 68,5 RCU de lectura y 74 WCU de escritura (suma de todas las ejecuciones). Los segundos de Fargate de la restauración de esta tabla (156 segundos) y la duración de la copia de 5,5 GiB de la tabla de pasos (2 minutos 38 segundos) difieren en 2 segundos. No se registró cómo se obtuvo cada valor, por lo que no se puede decidir cuál es el correcto
- El número de solicitudes de S3 solo se midió en las 2 ejecuciones de 1.000 archivos que aparecen más abajo. En las demás ejecuciones no se midió (no estaban activadas las métricas de solicitudes)
Las transiciones de estado de la pasada completa que comprueba exclusiones y aprobación (2026-11-26, archivos pequeños, con segunda copia, `MapConcurrency=2`) son las siguientes. Son 1 medición cada una y varían según el tamaño de los archivos y la ruta.

| Ejecución | Archivos de destino | Duración | Transiciones de estado (padre + ejecución hija de Map) | Por archivo |
|---|---|---|---|---|
| Dry run | 4 | 66 segundos (incluye unos 20 segundos de espera de la aprobación) | 12 + 60 = 72 | 18 |
| Producción (3 borrados, 1 `CHANGED`) | 4 | 45 segundos (incluye la espera de la aprobación) | 14 + 64 = 78 | 19,5 |
| Restauración (Expedited, con cotejo, 1 `EXISTS`) | 4 | 192 segundos | 4 + 52 = 56 | 14 |

1.000 archivos de 256 KiB, ejecución de producción con aprobación (2026-11-29 a 2026-11-30 UTC, `selection=MTIME`, `GLACIER`). 1 medición por configuración.

| `MapConcurrency` | Desde el inicio hasta la solicitud de aprobación | Duración total |
|---|---|---|
| 1 | 36 minutos | 69 minutos 10 segundos |
| 10 | 3 minutos 37 segundos | 7 minutos 7 segundos |

Por ejecución, las llamadas a Lambda fueron 1.000 para cada una de `record`, `ledger` y `delete`. Los eventos de datos de CloudTrail del Access Point fueron `GetObject` 2.000, `HeadObject` 3.000 (en la ejecución con `MapConcurrency` 10 fueron 2.997. En el momento del recuento había archivos de registro que aún no habían llegado), `DeleteObject` 1.000, `CopyObject` 1.000 (como origen) y `ListObjects` 2. Las métricas de solicitudes del bucket de archivado fueron PUT unas 1.012, HEAD de 1.010 a 1.142 y GET 1.007. La factura está en «Estimación de costes». La medición con `MapConcurrency` 10 es con archivos de 256 KiB. El resultado de leer archivos grandes con alta concurrencia está en «Performance Considerations».

### Comportamiento confirmado en ejecuciones reales de extremo a extremo

Es comportamiento que el diseño del patrón da por supuesto.
- Con `selection=ATIME`, la propia lectura del patrón actualiza `accessed_time` (el atime leído por NFS tras un dry run era la hora de la ejecución. 2026-11-26, 1 medición). Si se ejecuta una vez con `dryRun=true`, la lectura del cálculo del hash pone el atime del archivo a la hora de la ejecución, y una ejecución con `dryRun=false` con la misma entrada puede no seleccionarlo. Terminaron con 0 archivos las 2 ejecuciones del 2026-11-26 (una ejecución de producción con la misma entrada justo después del dry run y una ejecución unos 10 segundos después de restablecer el atime con `touch -d`). En otra pasada con 7 archivos, la ejecución de producción justo después del dry run seleccionó 7 archivos sin que conste que se restableciera el atime. No se ha identificado la causa. Si va a lanzar una ejecución de producción con los mismos candidatos justo después del dry run, use `selection=MTIME` (`LastModified` no cambia con la lectura). La comprobación de ejecutar un dry run con `selection=ATIME` unos 10 segundos después de `touch -a` seleccionó 2 archivos en 10 de 10 casos (los 2 casos con 0 archivos no se reprodujeron). La copia del dry run también lee el archivo, así que atime es la hora en que se leyó. En la medición del 2026-12-08, la condición en que la nueva selección tras un dry run da 0 archivos se reprodujo 3 de 3 veces (explicación de `selection=ATIME` de «Flujo de procesamiento»). De los 0 archivos del 2026-11-26, el de la ejecución de producción justo después del dry run corresponde a la misma condición, pero no se explica la diferencia con la pasada de 7 archivos, en la que una ejecución de producción en la misma condición seleccionó 7 archivos
- Sobre el ETag: el dato oficial y la medición en este entorno son los siguientes. La página oficial ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), consultada el 2026-11-26) escribe "The ETag reflects changes only to the contents of an object, not its metadata". En una medición en este entorno, 3 archivos con el mismo tamaño y el mismo mtime pero contenido distinto devolvieron el mismo ETag. Por tanto, el patrón trata un cambio de contenido que no cambia el tamaño ni mtime como algo que la comprobación de ETag y tamaño previa al borrado no encuentra. Se detectó una reescritura en la que el tamaño siguió igual y mtime se actualizó durante la espera de la aprobación (paso 3 de la pasada completa con 7 archivos, uno de 5,5 GiB, y la ejecución de producción de la pasada completa que comprueba exclusiones y aprobación)
- Si se borra el último archivo a través del Access Point, también desaparece el directorio padre que queda vacío (confirmado en la pasada completa que comprueba exclusiones y aprobación). El `CopyObject` de la restauración vuelve a crear el directorio padre
- El archivo restaurado tenía propietario 0:1, modo 644 y, como hora de modificación, el momento de la restauración. Al ejecutar el `reapply.sh` generado como root en un host con el volumen montado por NFS, volvieron los uid, gid, mode y mtime originales (1234:5678, 640, 2020-01-02 03:04:05), y el SHA-256 del contenido no cambió
- La máquina de estados de restauración también selecciona los archivos que quedaron como `CHANGED` si hay una copia en el bucket de archivado. Si en el Access Point existe la misma clave, queda como `EXISTS` y no se sobrescribe (se confirmó 1 elemento en la restauración de la pasada completa que comprueba exclusiones y aprobación)
- En la restauración de los 5,5 GiB, la solicitud con `Expedited` se aceptó y la finalización llegó en unos 4 minutos o menos
- Una ejecución no aprobada, con `ApprovalTimeoutHours=1`, terminó con `States.Timeout` tras esperar la aprobación 1 hora 0 minutos 11 segundos, pasó al rechazo de `summarize` y terminó en `SUCCEEDED`. Los elementos quedaron en `VERIFIED`, los archivos permanecieron en el volumen, y el parámetro del token de tarea lo había borrado `summarize`
- Una ejecución detenida durante la espera de la aprobación dejó el token de tarea. La función `watchdog` lo borró 2 horas 14 minutos después de guardarlo (tiempo límite de la aprobación de 1 hora más 1 hora, programación cada 15 minutos). Se confirmó con el evento `DeleteParameter` de CloudTrail (del rol de la función `watchdog`)
- Si antes de borrar se había creado un snapshot del volumen, el archivo borrado se podía leer por NFS en `.snapshot/<name>/<path>` y en el Access Point con la clave `.snapshot/<name>/<path>`. Al restaurar por NFS con `cp -p` se conservaron propietario, modo y mtime. Al restaurar con `CopyObject` desde la clave `.snapshot/...` a través del Access Point, el propietario fue el usuario del Access Point (0:1, 644) y mtime fue la hora de la copia. El SHA-256 coincidió en ambos casos.
- Si no había un snapshot creado después de escribir el archivo, al borrar un archivo de 1 GiB la capacidad volvió en menos de 10 segundos. Con ese snapshot, el uso del snapshot fue de 1.253 MiB, superó los 1.024 MiB de reserva para snapshots y unos 229 MiB pasaron a contar en el uso del volumen. Concuerda con que quedaran unos 240 MiB de uso
- Si el usuario del sistema de archivos del Access Point es un usuario UNIX distinto de root (`pcuser`, uid 65534), los archivos de los directorios de ese usuario se borraron. En un directorio 755 propiedad de root, la copia se hizo, pero `DeleteObject` dio `AccessDenied`, el elemento quedó en `DELETING`, la ejecución terminó en `SUCCEEDED`, el resultado de `summarize` fue `COMPLETED_WITH_ERRORS` y el archivo permaneció
- En Multi-AZ de 2.ª generación (`MULTI_AZ_2`, 1 par de HA, 384 MBps, ONTAP 9.19.1P4D1), funcionaron el archivado, la aprobación, el borrado y la restauración con `Expedited` de 3 archivos, y quedaron en `RESTORE_VERIFIED`. En un volumen de estilo NTFS (un Access Point con un usuario local de Windows de un servidor CIFS de grupo de trabajo sin unir a Active Directory), funcionaron el archivado, el borrado y la restauración con `Expedited` de 3 archivos, y el SHA-256 coincidió con el del archivo original.
- Un archivo de 51 GiB (54.760.833.024 B) se copió del Access Point a un bucket de uso general con `aws s3 cp` (copia multiparte de 6.528 partes de `UploadPartCopy` de 8 MiB). Tardó 3 minutos 9 segundos, por la NIC del cliente pasaron 25 MB y el SHA-256 de la copia coincidió. No es una comprobación pasando por el propio patrón. El patrón excluye los archivos de más de 50 GiB si no está `allowOversize`
- Aunque el Access Point no tuviera política (`NoSuchAccessPointPolicy`), en la misma cuenta funcionaron la aprobación, la selección, la copia, `HeadObject` y el borrado solo con los roles de IAM de la pila (2 archivos de 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, 1 medición). Por tanto, la política que genera `tools/render_access_point_policy.py` no es un requisito dentro de la misma cuenta, sino una restricción adicional de permisos
- Un destino de SnapMirror (dentro de la misma SVM, política `MirrorAllSnapshots`, volumen DP). Aunque el patrón borró 3 archivos, esos 3 archivos permanecieron en el destino hasta la siguiente actualización. Al restaurar por NFS con `cp -p`, se conservaron propietario, modo y mtime y el SHA-256 coincidió. Tras una actualización, los archivos borrados ya no estaban en el sistema de archivos activo del destino. Estaban en el snapshot de SnapMirror anterior y no en el nuevo. Lo observado hasta ahora son estos 2 casos (1 vez). No se midió el estado tras 2 o más actualizaciones ni el comportamiento con una política que conserve snapshots. Consideramos que, para que los archivos borrados permanezcan de forma continua en el destino, hace falta un mecanismo que conserve snapshots que contengan esos archivos (por ejemplo, snapshots que se conserven en el origen) (no comprobado)
- En una SVM unida a Active Directory (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` es "Domain Admins", con OU intermedia, volumen de estilo NTFS, el usuario del Access Point es un usuario de dominio), funcionaron el archivado, la aprobación, el borrado y la restauración con `Expedited` de 3 archivos, que quedaron en `RESTORE_VERIFIED` con el SHA-256 coincidente. Al retirar todas las reglas de entrada del grupo de seguridad del controlador de directorio, de modo que no se alcanzaba el controlador de dominio, las operaciones siguieron funcionando unos 3 a 5 minutos, y después `ListObjectsV2`, `GetObject` y `PutObject` sobre ese Access Point fallaron no con `AccessDenied` sino con `InvalidBucketState` ("The request is not valid for the current state of the bucket"), y `HeadBucket` devolvió alternativamente éxito y `409 Conflict`. El Access Point de la SVM no unida a AD del mismo sistema de archivos siguió funcionando (control). Al restablecer las reglas, se recuperó en menos de 5 minutos. Se observó 2 veces en una sesión (ONTAP 9.19.1P4D1)
- Con `allowOversize: true`, un archivo de 51 GiB (54.760.833.024 B) pasó por el patrón (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). La selección, el cálculo del hash y la copia se hicieron en Fargate, y desde el inicio hasta la solicitud de aprobación pasaron 13 minutos. El SHA-256 del ledger coincidió con el valor calculado por NFS, el objeto del bucket de archivado tenía la misma longitud y un CRC64NVME, y tras la aprobación pasó a `DELETED` (1 medición). La restauración de este archivo con `Standard` (`GLACIER`) terminó unas 3 horas 5 minutos después de la solicitud (1 medición)

#### Comprobación de usuarios UNIX de LDAP, auditoría de volúmenes UNIX, espera de restauración y OIDC (2026-12-09 UTC)
Condiciones: ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps), un volumen de estilo UNIX (el usuario predeterminado del Access Point es root) y un volumen de estilo NTFS (servidor CIFS de grupo de trabajo). El cliente era Amazon Linux 2023 (t3.large). El servidor LDAP era OpenLDAP 2.6.10 en Ubuntu 24.04 (t3.small), sin cifrar y anónimo. El número de repeticiones de cada punto está en las tablas de resultados
- Se comprobaron la creación de un Access Point con un usuario UNIX de LDAP como `UnixUser`, el propietario, el modo, la parada del servidor LDAP y el cambio de `uidNumber`
- En un volumen de estilo UNIX se pusieron ACE de auditoría NFSv4 y se leyeron los registros de la auditoría de ONTAP de las operaciones S3 y NFS
- Se comprobó una ingesta que espera la restauración de `Standard` de S3 Glacier Flexible Retrieval con 5 archivos cada una, en pilas con `ApprovalValidityHours` 1 y 24
- Se ingirieron 1.000 objetos en un volumen de estilo NTFS
- Con una identidad OIDC mediante Amazon Cognito se comprobaron la asunción del rol, la política del Access Point, CloudTrail y los registros del lado del archivo. Se probó S3 Access Grants
- Los resultados están en «[Resultado de la comprobación de LDAP, OIDC, auditoría UNIX y espera de restauración](#resultado-de-la-comprobación-de-ldap-oidc-auditoría-unix-y-espera-de-restauración)»

#### Comprobaciones adicionales (2026-12-09 a 2026-12-10 UTC)

Condiciones: ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps). El número de ejecuciones de cada punto está en «[Resultados de las comprobaciones adicionales](#resultados-de-las-comprobaciones-adicionales)» y en cada subapartado. La SVM unida a AD se creó en un sistema de archivos aparte con la misma configuración.

- Se comprobó la ingesta que espera la restauración de `Standard` y `Bulk` de S3 Glacier Deep Archive y de `Standard` de S3 Glacier Flexible Retrieval (secuencial, `MapConcurrency=1`), con 5 archivos cada una
- Se comprobó la ingesta desde un bucket de origen con SSE-KMS cambiando los permisos de los roles
- Se comprobaron el cambio de un `uidNumber` de LDAP y la caché `unix-user` de ONTAP, LDAPS y STARTTLS, el filtrado por grupos de OIDC, la caducidad del token y SAML 2.0
- En una SVM unida a AD, se comprobaron el propietario y la ACL de los archivos ingeridos, el uso de un nombre de AD para un Access Point UNIX, NFS Kerberos y 1.000 archivos bajo un directorio padre con la herencia desactivada
- Se volvieron a medir los 10 casos de ingesta, 3 ejecuciones cada uno (sin aprobación, aprobación, rechazo, aprobación por la misma entidad, tiempo de espera agotado, `Expedited`, clave existente, metadatos POSIX, más de 50 GiB, Fargate)

### Lo que no se ha comprobado

- El reintento ante HTTP 503 `SlowDown` de S3 (no ocurrió en el sistema real). En el modelo de servicio de S3 no existe un tipo de error `SlowDown`, y los 2 errores que no estaban en el modelo visto en el sistema real (409 de recuperación duplicada y 412 de precondición no coincidente) se devolvieron ambos como `S3.S3Exception`. Por eso las tareas de la integración con el SDK de S3 reintentan `S3.S3Exception` además de `S3.SlowDownException` (el 412 también se reintenta hasta 3 veces antes de que el archivo pase a `CHANGED`). Clasificación del motivo: técnicamente difícil (no se puede provocar a propósito)
- La limitación de peticiones de `kms:Verify`. Clasificación del motivo: técnicamente difícil (hace falta una tasa de solicitudes superior a la cuota de KMS)
- El uso de SMB por parte del propio patrón. Clasificación del motivo: fuera del alcance (este patrón no usa SMB). El 2026-12-09 sí se abrieron archivos ingeridos por SMB desde Windows para comprobar sus ACL («Resultado de la comprobación de permisos y auditoría»)
- Vías de aprobación distintas de SNS y Parameter Store. Clasificación del motivo: fuera del alcance (el patrón no las implementa)
- Una configuración que use un grupo local de un servidor de grupo de trabajo en la ACL, los registros de auditoría en formato EVTX y fijar una SACL con la CLI de ONTAP (`vserver security file-directory ntfs sacl`). Clasificación del motivo: fuera del alcance (las comprobaciones de NTFS del 2026-12-09 cubrieron usuarios locales, el formato XML, REST y SMB)
- La auditoría de ONTAP con el Access Point de un usuario de LDAP. Clasificación del motivo: tiempo (la auditoría de estilo UNIX se midió con Access Points de root y de un usuario UNIX local)
- El comportamiento de un volumen NTFS al ejecutar `reapply.sh` por NFS. Clasificación del motivo: fuera del alcance (la vía de escritura es NFS root, y su efecto sobre los propietarios de NTFS es una cuestión aparte)
- Las comprobaciones NTFS de una ingesta con `RequireSeparateApprover=true`, de archivos de más de 5 GiB y de la vía de Fargate, y de objetos de 1 MiB o más. Clasificación del motivo: tiempo (se omitió crear los roles del iniciador y del aprobador; los objetos de las comprobaciones unidas a AD eran de 21 bytes)
- Otros puntos de SAML y OIDC: renovar el certificado en los metadatos del IdP, el cifrado de SAML, una sesión asumida tras invalidar el token en OIDC (`GlobalSignOut`) y un diseño que separe el `aud` de OIDC de IAM. Clasificación del motivo: fuera del alcance. Cuál de `NotOnOrAfter` de `SubjectConfirmationData` (1 minuto) de SAML y de `Conditions` (5 minutos) es el efectivo. Clasificación del motivo: tiempo
- TLS para LDAP: la caducidad del certificado (clasificación del motivo: técnicamente difícil; `x509 -req` de OpenSSL 3.0 no puede crear un certificado con una fecha de caducidad pasada), varios servidores LDAP y la especificación del procedimiento de LDAPS (clasificación del motivo: tiempo)
- Ingesta en una SVM unida a AD: objetos de 1 MiB o más, y quitar `Everyone` más tarde de un directorio padre con la herencia desactivada (clasificación del motivo: fuera del alcance). Esperar hasta que caduque un ticket Kerberos, el evento de auditoría de Kerberos de NFSv4 (no apareció, pero no se comprobó si se habían limitado los tipos de evento de auditoría) y separar la causa del montaje `sec=sys` fallido (clasificación del motivo: tiempo)
- Ingesta que espera una restauración: cuántos minutos tardó la restauración de cada archivo y la hora de finalización de `Bulk` a nivel de minutos (clasificación del motivo: tiempo; el registro del sondeo tiene huecos), la copia tras una restauración `Bulk` de S3 Glacier Flexible Retrieval (clasificación del motivo: tiempo), los permisos del rol de tarea de Fargate para un origen con SSE-KMS y el límite de varias tareas de Fargate en paralelo con más de 5 GiB (clasificación del motivo: fuera del alcance)

### Resultado de la comprobación de la ingesta

El entorno es 2026-12-07 (UTC), ap-northeast-1, 1.ª generación `SINGLE_AZ_1` (128 MBps), ONTAP 9.19.1P4D1, un volumen de estilo UNIX creado para esta comprobación (usuario del Access Point UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`. Fargate es arm64 con 2 vCPU y 8 GiB. Cada caso se ejecutó solo 1 vez. La duración procede de las horas del historial de ejecuciones de Step Functions.

| Caso | Resultado | Duración |
|---|---|---|
| `requireApproval: false`, 64 B y 1 MiB de S3 Standard | Ambos `INGEST_VERIFIED`. El valor esperado fue el CRC64NVME del origen. El SHA-256 leído por NFS coincidió con el del origen | Ejecución completa 9,3 segundos (1,9 segundos y 2,4 segundos por archivo) |
| Los mismos 2 archivos omitiendo `requireApproval` (valor predeterminado `true`) | Durante la espera de la aprobación, en el destino del Access Point había 0 archivos y el ledger estaba en `INGEST_LISTED`. Se aprobó 27 segundos después de iniciar y ambos quedaron en `INGEST_VERIFIED` | Ejecución completa 38,1 segundos (registro de aprobación 2,2 segundos, copia y cotejo 7,4 segundos) |
| Rechazo de la aprobación (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. En el Access Point 0 archivos, el ledger siguió en `INGEST_LISTED` | Del rechazo al final 0,7 segundos |
| Aprobación de la misma identidad que la declarada como quien inicia | `APPROVAL_REFUSED`. En el Access Point 0 archivos, el ledger siguió en `INGEST_LISTED` | De la aprobación al final 1,7 segundos |
| Tiempo agotado de la aprobación (`ApprovalTimeoutHours=1`) | La espera de la aprobación terminó con `States.Timeout` 1 hora 0 minutos 0 segundos después de la solicitud, y el resultado fue `REJECTED_OR_TIMED_OUT`. En el Access Point 0 archivos, el ledger siguió en `INGEST_LISTED`. El parámetro del token de tarea había desaparecido | Del tiempo agotado al final 1,6 segundos (ejecución completa 3.602,5 segundos) |
| 256 KiB de S3 Glacier Flexible Retrieval, `tier: Expedited` | Se aceptó `Expedited` y no hizo falta pasar a `Standard`. La solicitud de recuperación llegó 0,8 segundos después del inicio. La 1.ª comprobación con intervalo de 1 minuto (a los 61 segundos) no había terminado, en la 2.ª (a los 122 segundos) había terminado y el resultado fue `INGEST_VERIFIED` | Ejecución completa 128,2 segundos |
| En el Access Point existe la misma clave (Access Point 64 B, origen 128 B) | `EXISTS`. El archivo del Access Point siguió en 64 B. El resultado fue `COMPLETED` | Ejecución completa 5,0 segundos |
| Con metadatos POSIX (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` y `reapply.sh`. Justo tras la copia por NFS, 0:1, modo 644. Tras ejecutar `reapply.sh` como root, 1234:5678, modo 640, hora de modificación 2020-01-02 03:04:05 UTC. SHA-256 sin cambios | Ejecución completa 5,9 segundos |
| 10 MiB colocados con un SHA-256 multiparte (no utilizable como valor completo) | Antes de copiar, la función `ingest` leyó el origen y calculó SHA-256 y CRC64NVME (0,6 segundos). `INGEST_VERIFIED`. El SHA-256 por NFS coincide con el del origen | Ejecución completa 6,3 segundos |
| 54.525.952.000 B (unos 50,8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. En el Access Point 0 archivos. `s3Uri` queda en el resultado y `outcome` es `COMPLETED_WITH_ERRORS` | Ejecución completa 5,1 segundos |
| 5.452.595.200 B (unos 5,08 GiB, S3 Standard, Fargate) | Tanto la copia como la nueva lectura se hicieron con Fargate. `INGEST_VERIFIED`. El SHA-256 por NFS coincide con el del origen. Propietario 0:1, modo 644 | Ejecución completa 257,8 segundos (tarea de copia 150 segundos, tarea de nueva lectura 102 segundos) |

En esta comprobación, los objetos nuevos colocados en S3 con `PutObject` tenían un CRC64NVME aunque no se indicara ninguna suma de comprobación (`ChecksumType` de `HeadObject` era `FULL_OBJECT`). Por eso, la vía de leer el origen y calcular antes de copiar solo se ejecutó en el 1 caso del SHA-256 multiparte.

### Resultado de la comprobación de la firma de aprobación

Entorno: ap-northeast-1, 2026-11-29 (en hora de Japón 11-30), 1 pila con `ApprovalSigning=true`, 2 o 3 archivos de 256 KiB por ejecución, clase de almacenamiento del archivado S3 Glacier Flexible Retrieval, S3 Access Points de FSx for ONTAP sobre un volumen NFS. En los casos en que se comprobó el rechazo, se llamó directamente a la función `delete` mientras la ejecución que había aprobado seguía en marcha.

| Qué se comprobó | Resultado |
|---|---|
| Ejecución normal | Se escribió un registro firmado. `aws kms verify --message-type DIGEST` sobre su `payloadSha256` devolvió `SignatureValid: true`, y con un digest de todo ceros devolvió `KMSInvalidSignatureException` |
| Se reescribió `approvedBy` del ledger tras la aprobación | `NOT_APPROVED` (`approval signature invalid`). El archivo permaneció en el volumen |
| Dentro del registro firmado se aumentó en 1 el size de un elemento | También rechazado. El archivo permaneció |
| Se borró el registro firmado | También rechazado. Tras devolver el registro, se borró ese mismo archivo |
| Herramienta de auditoría (tanto con `--key-id` como con `--offline-public-key`) | `OK` en una cadena de 6 registros. Al reescribir el registro central, `BREAK` (`payloadSha256 does not match the payload`) y código de salida 1. Los registros anterior y posterior estaban `OK` |
| CloudTrail | Los 6 eventos `SendTaskSuccess` fueron todos de quien aprobó y coincidieron con `approvedBy`. Los 6 eventos `kms:Sign` del rol de la función `approval` correspondieron a los 6 registros firmados. Los 8 eventos de datos `DeleteObject` del rol de la función `delete` correspondieron a los 8 elementos con `DELETED`, y no hubo eventos para los archivos rechazados. `validate-logs` informó de que los archivos digest y los archivos de registro del trail con eventos de datos eran válidos |
| Se sustituyó el registro firmado de una ejecución por una copia del registro válido de otra ejecución | La herramienta de auditoría informó de `BREAK` (`prevSignature` no es la firma del registro anterior. El comienzo de la cadena es distinto) con código de salida 1. Al devolver el registro de firma al objeto de la versión anterior, volvió a `OK`. Solo se puede volver a la versión anterior si el versionado del bucket de archivado está activo; con el valor predeterminado (`EnableArchiveVersioning=false`) no es posible. El ajuste del versionado en esta comprobación no consta en los registros |
| Se borró el elemento del comienzo de la cadena del ledger | La herramienta de auditoría informó de `BREAK` (falta el elemento del comienzo de la cadena) con código de salida 1 |
| La siguiente aprobación tras ese borrado | Se aceptó y el archivo se borró (la función `delete` no comprueba que la cadena continúe). El `prevSignature` de ese registro estaba vacío y la herramienta de auditoría informó de `BREAK` para ese registro |

Los eventos `kms:Sign` y `SendTaskSuccess` se leyeron del historial de eventos de CloudTrail. El trail que registra eventos de administración en esa cuenta tenía desactivada la validación de integridad de los archivos de registro. Para el paso 1 del cotejo hace falta activar esa validación.

Comprobado solo con pruebas unitarias (moto): la reescritura de `approvedAt`, size, ETag y sumas de comprobación del ledger, una firma creada con otra clave, el fallo y la inaccesibilidad de `kms:Verify`, `ApprovalSigning=false`, aprobaciones simultáneas, el borrado del registro central o del último. No comprobado: la limitación de peticiones de `kms:Verify`, ejecuciones de 4 o más archivos. Las 3 filas «Se sustituyó el registro firmado de una ejecución por una copia del registro válido de otra ejecución», «Se borró el elemento del comienzo de la cadena del ledger» y «La siguiente aprobación tras ese borrado» se comprobaron del 2026-11-29 al 2026-11-30 (UTC) en el mismo entorno.


### Resultado de la comprobación de la versión modificada

El entorno es el de «Comprobación real de la versión modificada (2026-12-08 UTC)». Cada caso se hizo 1 vez (donde se indica un número de veces o de archivos, es el indicado). Solo la ingesta de 1.000 archivos se midió 1 vez con `MapConcurrency` 1 y 4.

| Qué se comprobó | Resultado |
|---|---|
| Pasada completa desde la aprobación hasta el borrado (3 archivos, `dryRun=false`, sesiones de roles distintos para quien inicia y quien aprueba) | `COMPLETED`. El ledger tiene los 3 en `DELETED` y `deletedBy` es la sesión de quien aprueba. Los archivos del volumen se borraron. `tools/verify_approval_chain.py` dio `OK` (1 registro) y coincide con el comienzo de la cadena |
| Después de la aprobación y antes del borrado, se sobrescribió la copia del bucket de archivado con otro contenido | `NOT_VERIFIED`. Con un `put-object` sin suma de comprobación, `ChecksumSHA256 absent on the archived object`; con un `put-object` con el SHA-256 de otro contenido, `ChecksumSHA256 differs`. Los archivos siguieron en el volumen, `outcome` fue `COMPLETED_WITH_ERRORS` y aparecieron en `notDeleted`. El `status` del ledger siguió en `APPROVED` |
| Antes de la aprobación, se reescribió `selectionRule.olderThanDays` del manifiesto | La aprobación registró `{approved: false, reason: MANIFEST_CHANGED}` y `outcome` fue `APPROVAL_REFUSED`. El ledger siguió en `VERIFIED`, no se escribió ningún registro de firma y los archivos se quedaron |
| `resume` con firma (15 archivos, detenido después de borrar 2) | Se escribió un nuevo registro de aprobación y los 15 quedaron en `DELETED`. `BREAK` en el registro de la primera ronda (sobrescritura del manifiesto). El flujo está en «Recuperación de un borrado interrumpido» |
| En la restauración, cuando el Access Point ya tiene la misma clave (`Expedited`, intervalo de espera de la restauración de 60 segundos, y se escribió otro contenido en el Access Point antes de que terminara la restauración de S3 Glacier) | El elemento fue `EXISTS`, el archivo del volumen conservó el contenido escrito, el ledger siguió en `DELETED` y `outcome` fue `COMPLETED`. El motivo no estaba en el ledger, solo en la salida de la ejecución |
| En la restauración, cuando se borró la copia del bucket de archivado | El elemento fue `FAILED` (`S3.NoSuchKeyException`), `outcome` fue `COMPLETED_WITH_ERRORS`, y el ledger siguió en `DELETED` con `restoreOutcome=FAILED` y `restoreError` (una cadena JSON del error del AWS SDK). No se escribió nada en el volumen |
| Inicio de una restauración con `RestorePollMinutes=1` y `RestoreMaxWaitHours=72` | CloudFormation aceptó la actualización y la restauración falló en 1 segundo con `InvalidConfiguration` (60480 eventos) |
| En la ingesta, se reescribió `size` del ledger después de la aprobación (con firma, durante la espera de la restauración `Expedited` de S3 Glacier Flexible Retrieval) | El elemento fue `NOT_APPROVED` y no se copió. `outcome` fue `COMPLETED_WITH_ERRORS` y aparece en `notCopied` del resultado. El ledger siguió en `INGEST_APPROVED` sin motivo. La herramienta de auditoría no informó de esta reescritura (esa versión de la herramienta no comparaba los valores del ledger) |
| En la ingesta, con `ApprovalSigning=false` (3 archivos) | Los 3 quedaron en `INGEST_VERIFIED`. No hay registro de firma y el ledger no tiene `approvalSigKey` ni `approvalPayloadSha256` |
| En la ingesta, se reescribió en el ledger la hora de aprobación a 2026-12-07T10:00Z (`ApprovalValidityHours=24`. Se reprodujo reescribiendo, no con una espera real) | El ledger tiene `notCopiedReason=APPROVAL_EXPIRED` (`status` es `INGEST_APPROVED`). La clave aparece en `approvalExpired` y `notCopied` del resultado y `outcome` es `COMPLETED_WITH_ERRORS`. No se ha comprobado con una espera real que supere la vigencia de la aprobación |
| Ingesta de 1.000 archivos (objetos de 1 KiB, S3 Standard, `maxFiles` 1.000) | `MapConcurrency=1` tardó 37 minutos 46 segundos y 4 tardó 10 minutos 7 segundos (3,7 veces). En ambos, los 1.000 quedaron en `INGEST_VERIFIED`. Incluye 13 segundos de espera de la aprobación. La ejecución hija de un archivo tuvo 11 transiciones de estado y 3 invocaciones de Lambda. No se estimó el importe (no se pudo obtener el precio unitario) |
| `INGEST_MISMATCH` de la ingesta (3 objetos de 128 MiB. Un proceso paralelo los sobrescribía con 21 bytes justo después de aparecer la clave en el Access Point) | Los 3 fueron `INGEST_MISMATCH`, `outcome` fue `COMPLETED_WITH_ERRORS` y `mismatches` tuvo 3 elementos. Los archivos de 21 bytes sobrescritos quedaron en el Access Point. La sobrescritura se hizo de 58 a 169 ms después de que la clave fuera visible. No se probó con objetos pequeños |
| En la ingesta, restauración `Standard` de S3 Glacier Flexible Retrieval (`GLACIER`) (4 objetos de 256 KiB solicitados a la vez con `MapConcurrency=4`. El quinto esperó un hueco libre) | Desde la solicitud hasta terminar la restauración: 3 horas 2 minutos 23 segundos, 3 horas 4 minutos 23 segundos, 3 horas 12 minutos 26 segundos y 3 horas 13 minutos 27 segundos (comprobación cada 60 segundos, 2026-12-08, 1 vez). AWS indica de 3 a 5 horas. Las 4 solicitudes salieron en 0,2 segundos, pero no terminaron a la vez. En otra ejecución que comprobaba cada 30 minutos un solo objeto con `MapConcurrency=1`, terminó entre 3 horas 0 minutos y 3 horas 30 minutos. El quinto archivo empezó cuando terminó el primero (a las 3 horas 2 minutos). No se midieron la diferencia según el tamaño del objeto (todos de 256 KiB), la diferencia según la franja horaria ni una segunda ejecución |
| En la ingesta, la copia tras terminar la restauración `Standard` y la espera de 5 archivos con `MapConcurrency=1` | No se observó en esta ejecución. En 2 ejecuciones (10 archivos en total), por haber conmutado `ApprovalSigning`, todos los archivos se rechazaron como `NOT_APPROVED` con el motivo `APPROVAL_SIGNATURE_INVALID` en la verificación de la firma (desde la aprobación hasta el último rechazo pasaron 3 horas 14 minutos y 3 horas 30 minutos, dentro de las 24 horas de vigencia. No fue caducidad). En la ejecución con `MapConcurrency=1`, los archivos 2.º a 5.º se rechazaron 3 horas 30 minutos después de la aprobación, antes de solicitar la restauración. La copia tras terminar la restauración se observó el 2026-12-09 en otro entorno («Resultado de la comprobación de LDAP, OIDC, auditoría UNIX y espera de restauración»). La secuencia de 5 archivos con `MapConcurrency=1` se midió aparte el 2026-12-10 («Resultados de las comprobaciones adicionales») |
| `ApprovalSigning` cambiado `true` → `false` → `true` (2 minutos, 2026-12-08) | Con la actualización a `false`, el alias desapareció y la clave permaneció; con la actualización a `true`, se creó una clave nueva. Los 10 archivos de las 2 ingestas aprobadas antes del cambio fueron `APPROVAL_SIGNATURE_INVALID` con `kms:Verify failed: KMSInvalidSignatureException`. El ledger siguió en `INGEST_APPROVED` sin motivo |
| Herramienta de auditoría sobre el conjunto (15 registros) | Con aprobaciones paralelas, al ordenar por hora 2 aprobaciones con 9 ms de diferencia, hubo 3 `BREAK` (`prevSignature is not the signature of the record before it`) aunque la cadena era correcta. El comienzo de la cadena coincidía con el último registro. Aparte, 1 `BREAK` en la primera ronda (sobrescritura del manifiesto de `resume`). El resto, incluido el registro de 1.000 archivos, fue `OK` |
| Actualización de ATIME (3 archivos cada vez, con atime 10 días antes y `olderThanDays=5`) | Está en la explicación de `selection=ATIME` de «Flujo de procesamiento». Con la lectura de un dry run, 3 de 3 veces; con una lectura por NFS y con `touch -a`, 3 de 3 veces, el atime pasó a la hora actual. El retraso fue de más de 7 segundos y como máximo 28 segundos (3 veces). No se explican las 2 veces en que la selección justo después de devolver el atime fue de 0 archivos |
| ETag y hora de modificación después de `chown` y `chmod` (3 archivos de 100.000 bytes) | En los 3, la ETag y `LastModified` no cambiaron. Tres archivos con el mismo contenido tuvieron 3 ETag distintas |
| En un bucket con el versionado habilitado, se sustituyó la misma clave con `CopyObject` a `GLACIER` | La clase de la versión antigua siguió en `STANDARD` y la versión nueva fue `GLACIER` |
| Bucket de archivado de una pila con `EnableArchiveVersioning=false` | `get-bucket-versioning` devolvió `Suspended`. `DeleteObject` añadió un marcador de borrado `null` |

Los defectos que se encontraron en esta comprobación y su estado tras la corrección son los siguientes. El código de la versión corregida solo se ha comprobado con pruebas unitarias (moto) y no se ha desplegado en un sistema real.

| Defecto encontrado | Estado tras la corrección |
|---|---|
| `resume` sobrescribía `manifests/<runId>.json` y la herramienta de auditoría daba `BREAK` en la primera ronda | Se separó en manifiestos por ronda (`manifests/<runId>/resume-<n>.json`). Solo pruebas unitarias |
| Con aprobaciones paralelas (unos milisegundos de diferencia), la herramienta de auditoría daba `BREAK` en registros correctos de la cadena | Ahora recorre la cadena en orden. Solo pruebas unitarias |
| La herramienta de auditoría no informaba de la reescritura de `size` en el ledger después de la aprobación | Ahora compara los valores del ledger. Solo pruebas unitarias |
| La restauración no escribía el archivo de resultado | Ahora lo escribe. Solo pruebas unitarias |
| El motivo de `EXISTS` de la restauración no estaba en el ledger | Ahora lo escribe en el ledger. Solo pruebas unitarias |
| CloudFormation aceptaba la combinación de `RestorePollMinutes` y `RestoreMaxWaitHours` | Se añadió `Rules` a la plantilla. Se comprobó con `cfn-lint` y la transformación de SAM; no se ha comprobado la evaluación en CloudFormation |
| Al cambiar `ApprovalSigning`, la clave de firma se renovó y se rechazaron todas las aprobaciones anteriores al cambio. Con `MapConcurrency=1`, el rechazo no se encontró hasta el turno de cada archivo | No se ha corregido. Las condiciones del cambio están escritas en la fila de `ApprovalSigning` de esta README, en «Guardar la clave de firma» y en «Parámetros que no se cambian tras el despliegue» |
| Fallo de firma en la ingesta, `Suspended` con `EnableArchiveVersioning=false` y actualización del atime en el dry run | No se cambió el código. Se escribió en esta README el comportamiento real |

### Resultado de la comprobación de permisos y auditoría

El entorno es el de «Comprobación de permisos y auditoría en los archivos ingeridos (2026-12-09 UTC)». Cada recuento de la tabla es el número de éxitos o de resultados esperados sobre el número de intentos.

| Qué se comprobó | Grupo de trabajo (usuarios locales) | Unida a AD (usuarios de dominio) |
|---|---|---|
| Propietario y ACL (bajo un directorio padre que solo hereda Everyone) | `CopyObject` 3/3 y `PutObject` (control) 3/3: el propietario es el usuario del Access Point, y la ACL es una entrada heredada (Everyone, control total). El propietario de un directorio creado implícitamente es el mismo. | `CopyObject` 4/4 y `PutObject` (control) 4/4: lo mismo. El grupo es `Domain Users`. El propietario que muestra ONTAP REST también coincidió. |
| Una ACL del directorio padre que contiene al usuario del Access Point (herencia detenida, ACE escritos de forma explícita) | `CopyObject` funcionó 6/6 con cada uno de 2 directorios padre con condiciones distintas. El ACE del directorio padre se heredó en los archivos (`ID`) y en los directorios (`OICIID`). | `CopyObject` 8/8 (4 en directorios existentes y 4 en directorios creados implícitamente, incluidos 2 niveles) y `PutObject` 6/6 funcionaron bajo un directorio padre que contiene a GrpA. Las 3 entradas del directorio padre se heredaron, y `apply_to` en ONTAP REST coincidió con lo que muestra Windows. |
| Una ACL del directorio padre que no contiene al usuario del Access Point | `CopyObject` falló 6/6 con `AccessDenied`. No se creó ni el archivo ni el directorio implícito. | `CopyObject` 3/3, `PutObject` 4/4 (incluido 1 en un directorio implícito) y un listado 1/1 fallaron con `AccessDenied`. |
| Permitir y denegar por SMB | El usuario permitido leyó 9/9 y añadió datos 9/9. Al usuario no permitido se le denegó leer 9/9, añadir datos 9/9 y listar el directorio padre 3/3. Con los 6 archivos de control que solo heredan Everyone, ambos usuarios tuvieron éxito 6/6. Con los archivos ingeridos por la máquina de estados, el usuario permitido tuvo éxito 7/7 y al no permitido se le denegó 7/7. | El usuario permitido tuvo éxito al leer, listar, crear y añadir datos, 3/3 en cada caso. Al usuario no permitido se le denegó 3/3 (2 denegaciones y 1 «An unexpected network error» en el listado). También se denegó 3/3 al usuario administrador, que no pertenece a ninguno de los 2 grupos (solo la lectura de la ACL del directorio padre tuvo éxito 3/3, porque ese usuario es el propietario). En el control con Everyone, los 3 usuarios tuvieron éxito 3/3. |
| Auditoría de ONTAP (ruta S3) | Bajo un directorio padre con SACL, 3 llamadas `CopyObject` y 3 `PutObject` se registraron como 4656 (Create Object), y 3 llamadas `GetObject` como 4663 (Read Object). Todas tienen `Source=HTTP`, solo una SID, y `SubjectUserName` es `Not Present`. No apareció ningún 4663 por los datos escritos. Bajo un directorio padre sin SACL, hubo 0 registros. | 3 llamadas `CopyObject` y 3 `PutObject` se registraron como 4656, y 1 llamada `GetObject` como 4663. Todas tienen `Source=HTTP` y solo una SID (`Not Present`). `CopyObject` y `PutObject` tienen los mismos campos y la misma forma de `HandleID`. La lectura del origen de la copia no aparece. Bajo un directorio padre sin SACL, hubo 0 registros. |
| Auditoría de ONTAP (ruta SMB) | El usuario permitido leyó 6 archivos. Se registraron 4656 (Open Object) y 4663 con `Source=CIFS`, y el nombre de usuario aparecía resuelto. | Se registraron con `Source=CIFS` 3 lecturas del usuario permitido, 3 lecturas del usuario no permitido y 1 escritura, y el nombre de usuario y el de dominio aparecían resueltos. El inicio de sesión es 4624, Kerberos. |
| Eventos de datos de CloudTrail | Se registraron 36/36 llamadas `CopyObject` (30 éxitos y 6 `AccessDenied`). Se pudieron leer `userIdentity`, la clave de destino y `x-amz-copy-source`. Cada `CopyObject` añadió un registro `GetObject` (`AWS Internal`). Los registros llegaron entre 9 y 301 segundos después de los eventos (mediana 221 segundos). | Se registraron 122/122 llamadas `CopyObject` (94 éxitos, 3 `AccessDenied` y 25 `InvalidBucketState`). Se pudieron leer los mismos campos, y se añadieron 122 registros `GetObject` (`AWS Internal`). El usuario del sistema de archivos no aparece en ningún evento. Los registros llegaron entre 10 y 457 segundos después de los eventos (mediana 154 segundos). `resources` muestra la clave de origen con la forma de un objeto bajo el Access Point (el origen es otro bucket, así que ningún recurso tiene ese ARN). |
| Un objeto con metadatos POSIX | `CopyObject` COPY 3/3 y REPLACE 3/3 no devolvieron error. El propietario es el usuario del Access Point, la ACL es una entrada heredada de Everyone, y la hora de modificación es la de la copia. `HeadObject` devolvió los valores que se pasaron. En el Access Point UNIX de control (3/3), tampoco se reflejaron el propietario ni los demás atributos. | `CopyObject` COPY 3/3, `PutObject` 3/3 y REPLACE 1/1 dieron el mismo resultado. El control sin metadatos (3/3) tuvo el mismo propietario y la misma ACL. No hay flujo de datos alternativo para los metadatos. |
| Una ejecución de la máquina de estados `ingest` (1 vez) | 5 archivos llegaron a `INGEST_VERIFIED`, `bytesCopied` fue 60, y la ejecución tardó 26 segundos (incluida la operación de aprobación, con `RequireSeparateApprover=false`). El propietario es el usuario del Access Point, y la ACL se heredó del directorio padre que se fijó. Se generó `reapply.sh` y no se ejecutó. | No se midió. |
| Un controlador de dominio inalcanzable (1 vez) | No aplica. | Tras borrar todas las reglas de entrada, `CopyObject` y `PutObject` fallaron con `InvalidBucketState` a partir de 65 segundos después. Tras restablecer las reglas, el último fallo de `CopyObject` y `PutObject` llegó 1.076 segundos después, y el de `ListObjectsV2` 1.350 segundos después. De 84 llamadas después de restablecer, fallaron 21 `CopyObject`, 23 `PutObject` y 21 `ListObjectsV2`. `HeadBucket` y `ListObjectsV2` tuvieron éxito a veces mientras `CopyObject` y `PutObject` fallaban. |

**Una medición fue errónea.** En la primera comprobación con el servidor de grupo de trabajo, la lectura del usuario no permitido tuvo éxito 6 de 6 veces. Es de suponer que la conexión reutilizó una conexión anterior a la misma dirección IP del servidor (otro recurso compartido, el de los registros de auditoría, con otro usuario), o que la conexión había fallado. Se había descartado el resultado de cada conexión, así que no se leyó el error. Tras borrar todas las conexiones y medir de nuevo, se denegaron 7 de 7 lecturas. Desde entonces se mostró el éxito o el fallo de cada conexión.

Tres resultados difirieron de lo esperado. En la SVM unida a AD, se esperaba que `SubjectUserName` de la auditoría de ONTAP se resolviera también en la ruta S3, pero siguió en `Not Present` (Windows puede traducir la SID a `<dominio>\<nombre de usuario>`). El usuario administrador del directorio no era miembro de Domain Admins, y cuando no estaba en la ACL del directorio padre, el listado bajo el directorio padre falló. Cuando no se borró la configuración de auditoría antes de borrar un volumen con la auditoría activada, el borrado del volumen y de la SVM se detuvo.

### Resultado de la comprobación de LDAP, OIDC, auditoría UNIX y espera de restauración

El entorno es el de «Comprobación de usuarios UNIX de LDAP, auditoría de volúmenes UNIX, espera de restauración y OIDC (2026-12-09 UTC)». El número de las tablas es el de ejecuciones con el resultado esperado / el de intentos. Las horas son UTC.

Resultado de crear un Access Point con un usuario UNIX de LDAP. La API de creación devolvió siempre `CREATING`.

| Qué se comprobó | Resultado |
|---|---|
| `ldapuser1`. Antes de configurar LDAP | `FAILED` 1/1 (44 segundos). `Failed to lookup the provided user in ONTAP.` |
| `ldapuser1`. Con LDAP y el ns-switch configurados | `AVAILABLE` 3/3 |
| `ldapuser2`. Misma configuración | `AVAILABLE` 1/1 (24 segundos) |
| Control: el usuario UNIX local de ONTAP `localuser1` | `AVAILABLE` 3/3 (29 a 40 segundos) |
| Control: `nosuchuser`, que no existe ni en LDAP ni en local | `FAILED` 3/3 (45 segundos) |
| Indicar el UID numérico `20001` como nombre | `FAILED` 3/3 (45 segundos) |
| Control: `ldapuser5`, quitando `ldap` de `passwd` y `group` del ns-switch | `FAILED` 3/3 (39 segundos) |
| El mismo `ldapuser5`, 70 segundos después de volver a poner `files,ldap` | `AVAILABLE` 3/3 (23 segundos) |

`OntapError` de `LifecycleTransitionReason` estaba vacío en todos los `FAILED`, y solo tenía valor `Message`.

Propietario y modo al ingerir y escribir, y lectura con modo 640. En el volumen, `t1/` (modo 777), el origen es un bucket de uso general de la misma cuenta, y NFSv3 se lee con `ls -ln`.

| Qué se comprobó | Resultado |
|---|---|
| Propietario (NFSv3). 3 `CopyObject` y 3 `PutObject` con los Access Points de `ldapuser1`, `ldapuser2` y `localuser1` | 6/6 en cada uno: 20001:20100, 20002:20200, 30001:30100. El modo es 644 en todos. No se usa `memberUid` de `ldapgrp` |
| Propietario (NFSv4.1) | 65534:65534 en los 3 Access Points. No se configuró la asignación del dominio de ID |
| Lectura de un archivo con modo 640 (uid y gid cambiados con `setpriv`) | uid 20001, gid 20100 leyó 3/3 con NFSv3. uid 20002, gid 20200 recibió 3/3 `Permission denied`. Con NFSv4.1 fue igual (1 vez cada uno). `GetObject` por S3 tuvo éxito 3/3 con el Access Point de `ldapuser1` y dio `AccessDenied` 3/3 con el de `ldapuser2` |

Parada del servidor LDAP (se detuvo `slapd` y se confirmó que el puerto 389 estaba cerrado). La sonda repitió a intervalos fijos, como un conjunto, `CopyObject`, `PutObject` y `describe-s3-access-point-attachments`.

| Condición | Resultado |
|---|---|
| `ttl=P1D` predeterminado. De 15:26:04 a 15:31:12 (5 minutos 8 segundos). 14 veces, cada unos 21 segundos. Access Point de `ldapuser1` | 28/28 correctas (0,30 a 0,67 segundos). Sigue `AVAILABLE` |
| `ttl=PT1M`. De 15:32:30 a 16:04:55 (32 minutos 25 segundos). 48 veces (18 a intervalos de 12 segundos, 30 a intervalos de 55 segundos). Access Point de `ldapuser3` | 96/96 correctas (0,28 a 0,79 segundos). Sigue `AVAILABLE`. No apareció `MISCONFIGURED` |
| `ttl=PT1M`. De 2026-12-10 04:39:29 a 10:39:36 (6 horas 0 minutos 7 segundos). 25 veces (cada 15 minutos). 3 Access Points del usuario LDAP `ldapuser1` y 3 de un usuario local de la SVM | 150/150 correctas (0,70 a 1,35 segundos, una sola vez 11,21 segundos). Los 6 siguen `AVAILABLE`. No apareció `MISCONFIGURED`. La creación durante la parada dio `AVAILABLE` 3/3 para `ldapuser1` y `FAILED` 3/3 para `ldapuser9`, nunca resuelto |
| Crear un Access Point durante la parada. Nombres ya resueltos (`ldapuser1` unos 3 y 13 minutos después de la parada, `ldapuser3` a los 13 minutos) | `AVAILABLE` 3/3 (12 a 22 segundos) |
| Crear durante la parada. `ldapuser9`, que tampoco existe en LDAP | `FAILED` 1/1 (43 segundos) |
| Cambiar en LDAP el `uidNumber` de `ldapuser3` de 20003 a 29003 (16:05:47, con LDAP en marcha) | 3 `PutObject` por el Access Point existente (a los 5 segundos, a 1 minuto 20 segundos aproximadamente y a 3 minutos 50 segundos aproximadamente) y 1 `PutObject` por un Access Point nuevo creado unos 4 minutos después con `ttl=PT1M` crearon todos archivos con el uid 20003 anterior al cambio |

ACE de auditoría NFSv4 en un volumen UNIX. Se puso `v40_features.acl_enabled` y `v41_features.acl_enabled` de la SVM en `true` (confirmado al leer de vuelta, 1 vez) y se puso `U:fdSF:EVERYONE@:rwaDdxtTnNcCoy` en el directorio padre `t2/audited/`. `t2/plain/` es el control sin ACE de auditoría. Las operaciones fueron S3 `CopyObject`, `PutObject` y `GetObject` (Access Point de root, 3 veces cada una), escritura y lectura NFSv3, escritura y lectura NFSv4.1 (root) y la escritura NFSv4.1 con `uid 20001` (1 vez).

| Qué se comprobó | Resultado |
|---|---|
| 9 llamadas S3 (`audited`) | 9/9 correctas. No apareció `AccessDenied`. 6 registros `4656 Create Object` y 3 registros `4663 Read Object`, `Source=HTTP`, `SubjectUnix Uid=0 Gid=1` |
| Escritura NFS | NFSv3 tiene `4656 Create Object` y `4663 Write Object` (`Uid=0 Gid=0`). NFSv4.1 tiene `4656 Open Object`, `4663 Write Object` y `4658 Close Object` (`Uid=0`. `uid 20001` tiene `Uid=20001 Gid=20100`) |
| Lectura NFS (tras descartar la caché) | 6 de NFSv3 y 3 de NFSv4.1 dieron 9 registros `4663 Read Object`. Antes de descartar la caché, 0 |
| Todas las operaciones bajo `plain` (sin ACE de auditoría) | 0 registros |

Ingesta que espera la restauración de `Standard` de S3 Glacier Flexible Retrieval. Las condiciones son 5 objetos de 256 KiB (`GLACIER`, `tier=Standard`, `days=7`), un volumen de estilo UNIX (Access Point de root), `ApprovalSigning=true` (sin conmutar), `RequireSeparateApprover=false`, `MapConcurrency=5`, `RestorePollMinutes=30` y `RestoreMaxWaitHours=72`. Se iniciaron 2 pilas a la misma hora, las ejecuciones empezaron de 15:22:18 a 15:22:19 y la aprobación fue a las 15:22:28.

| Punto | `ApprovalValidityHours=1` | `ApprovalValidityHours=24` |
|---|---|---|
| Solicitudes de restauración | 15:22:32 a 15:22:34 (5) | 15:22:33 a 15:22:34 (5) |
| De la solicitud al fin de la restauración (`head-object` cada 60 segundos) | 3 horas 1 minuto 32 segundos a 3 horas 11 minutos | 3 horas 3 minutos 38 segundos a 3 horas 8 minutos 54 segundos |
| Hora en que la ejecución se dio cuenta de que había terminado (7.ª comprobación a intervalos de 30 minutos) | 18:52:40 a 18:52:41 | 18:52:40 a 18:52:41 |
| Resultado | 5/5 `APPROVAL_EXPIRED` (`COMPLETED_WITH_ERRORS`). Sin copia, `bytesCopied=0`. El ledger sigue en `INGEST_APPROVED` y todos tienen `notCopiedReason=APPROVAL_EXPIRED` | 5/5 `INGEST_VERIFIED` (`COMPLETED`). `bytesCopied=1,310,720` |
| Ejecución completa | 3 horas 30 minutos 26 segundos | 3 horas 30 minutos 28 segundos |

Desde que terminó la restauración (18:24 a 18:33) hasta que la ejecución se dio cuenta pasaron como máximo 28 minutos 34 segundos. No apareció discrepancia de firma (`APPROVAL_SIGNATURE_INVALID`). La restauración de 4 archivos del 2026-12-08 tardó de 3 horas 2 minutos a 3 horas 13 minutos, el mismo rango que esta vez.

1.000 objetos en un volumen de estilo NTFS. Las condiciones son 1.000 objetos de 1 KiB (`t4src/`), `MapConcurrency=4`, un Access Point WINDOWS (usuario local del grupo de trabajo) y un ACE explícito añadido con ONTAP REST en el directorio padre de destino.

| Qué se comprobó | Resultado |
|---|---|
| 1 ingesta | 1.000/1.000 `INGEST_VERIFIED`. Empezó 7 segundos después de la aprobación. Ejecución completa 10 minutos 2 segundos (el Map de la ingesta 9 minutos 43 segundos). `bytesCopied=1,024,000`. Discrepancias, fallos y existentes: 0 |
| 1 muestra | El propietario es el usuario del Access Point. La ACL hereda 3 líneas del padre (Administrators, usuario del Access Point, Everyone). El ACE heredado de `Everyone` no se pudo quitar con REST y se quedó |

Los 1.000 archivos de estilo UNIX tardaron 10 minutos 7 segundos en otro sistema de archivos (2026-12-08, `MapConcurrency=4`). Ambos son mediciones únicas, así que la diferencia de 5 segundos no se interpreta como una diferencia de velocidad.

Identidad OIDC y S3 Access Grants. El IdP es un grupo de usuarios de Cognito (usuarios `oidc-allowed` y `oidc-denied`, el grupo `ingest-writers` solo contiene a `oidc-allowed`, validez del token de ID de 60 minutos), y el usuario del Access Point es un usuario UNIX local de ONTAP.

| Qué se comprobó | Resultado |
|---|---|
| Asumir el rol de OIDC con el token de `oidc-allowed` y `CopyObject` | Asunción 3/3, `CopyObject` 3/3 |
| Asumir el mismo rol con el token de `oidc-denied` | 3/3 `AccessDenied` (no se pudo asumir) |
| Control: asumir con el token de `oidc-allowed` un rol cuyo `sub` de confianza es distinto | 1/1 `AccessDenied` (no se pudo asumir) |
| Control: `CopyObject` con un rol de Identity Center | 6/6 correctas (3 antes y 3 después de adjuntar la política del Access Point) |
| Política del Access Point. Rol permitido | 3/3 correctas |
| La misma política. Rol no permitido (la asunción tuvo éxito) | 3/3 `AccessDenied`. No se creó el archivo |
| La misma política. Rol de administración de Identity Center puesto como excepción | 3/3 correctas |
| CloudTrail | 11 eventos de administración `AssumeRoleWithWebIdentity` (correctos). Las 4 que fallaron: 0 en el trail usado y 0 también con `lookup-events`. 15 eventos de datos `CopyObject` (OIDC 6, Identity Center 6, `AccessDenied` 3), y a cada uno le acompaña 1 `GetObject` (`AWS Internal`) |
| Lado del archivo | Los 12 archivos de 6 de OIDC y 6 de Identity Center tienen uid 30001, gid 30100 y modo 644. La auditoría de ONTAP muestra 12 registros `4656 Create Object`, `Source=HTTP`, `uid=30001 gid=30100` |
| S3 Access Grants. Grant sobre un prefijo de un bucket de uso general (control) | Creación 1/1. `GetDataAccess` devolvió `s3://<bucket>/t5/*` (tras añadir `s3:GetDataAccess` al rol. Antes, `AccessDenied`) |
| S3 Access Grants. Grant sobre un Access Point de FSx for ONTAP | Alias como bucket: no se pudo crear 1/1 (`InvalidAccessGrant`, un mensaje de que no se encuentra el bucket de S3 solicitado). Forma del ARN del Access Point: no se pudo crear 1/1 (`The specified Access Grant is invalid`). `GetDataAccess` con el alias como destino da `AccessDenied` (no hay grant) |
| Registro de la ubicación | Sin `aws:SourceArn` en la política de confianza, `InvalidIamRole` (1 vez). Añadida la condición, tuvo éxito. En la limpieza se eliminaron el grant, la ubicación, la instancia y los roles |

Los puntos que no coincidieron con lo esperado en esta comprobación son los siguientes.

- Aun con el servidor LDAP detenido, ninguna operación de datos del Access Point falló durante 32 minutos. Con `ttl=PT1M` fue igual. En una parada de 6 horas (1 vez), `CopyObject` a través de los Access Points existentes también tuvo éxito 150/150. Junto con que el cambio de `uidNumber` no se reflejó, se puede leer que en algún punto de ONTAP se conservan los valores ya resueltos (no se comprobó el mecanismo).
- Un fallo al resolver el usuario no fue un error de la API, sino `FAILED` a los 40 segundos aproximadamente.
- Con NFSv4.1, en un entorno sin asignación del dominio de ID, tanto el usuario de LDAP como el usuario local aparecieron como 65534.
- Pasar un UID numérico como nombre de `UnixUser` dio `FAILED`.
- La auditoría de la creación por la vía S3 fue solo `Create Object`, y no se añadió el `Write Object` que acompaña a la creación por NFS.
- En la política de confianza del rol OIDC no se pudo escribir una clave de condición de grupos.
- Un `AssumeRoleWithWebIdentity` fallido no apareció en el trail usado.
- El `userIdentity.type` de los eventos de datos de una identidad OIDC fue `AssumedRole`, y `WebIdentityUser` solo aparece en los eventos de administración.

### Resultados de las comprobaciones adicionales

El entorno es el del 2026-12-09 al 2026-12-10 (UTC), ap-northeast-1, ONTAP 9.19.1P4D3, `SINGLE_AZ_1` de 1.ª generación (1.024 GiB, 128 MBps). El número de ejecuciones es el de veces que se repitió el mismo procedimiento con un nombre nuevo (usuario, Access Point, ID de ejecución). Todas las horas son UTC.

Ingesta que espera la restauración de S3 Glacier: 5 objetos de 256 KiB, un volumen de estilo UNIX, `RestorePollMinutes=30` y `RestoreMaxWaitHours=72`.

| Clase de almacenamiento y `tier` | `MapConcurrency` | `ApprovalValidityHours` | Ejecución completa | De la solicitud a la restauración completa | Resultado |
|---|---|---|---|---|---|
| S3 Glacier Deep Archive, `Standard` | 5 | 72 | 8 horas 30 minutos 35 segundos | 8 horas 10 minutos a 8 horas 25 minutos | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Deep Archive, `Bulk` | 5 | 72 | 36 horas 31 minutos 36 segundos | 36 horas 1 minuto a 36 horas 31 minutos | 5/5 `INGEST_VERIFIED` |
| S3 Glacier Flexible Retrieval, `Standard` | 1 | 24 | 17 horas 31 minutos 14 segundos | dentro de 3 horas 30 minutos por archivo | 5/5 `INGEST_VERIFIED` |

- Observación: como en la tabla anterior (1 ejecución cada una). Las ejecuciones hijas de la secuencia se ejecutaron una a una (iniciadas a las 23:35:25, 03:05:38, 06:35:50, 10:06:04 y 13:36:16), de unos 3 horas 30 minutos 12 segundos cada una. Los 5 archivos de `Bulk` se ejecutaron en paralelo y todos detectaron la restauración completa en la comprobación número 73, que se hace cada 30 minutos (la restauración seguía en curso en la comprobación número 72, 36 horas 1 minuto después de la solicitud)
- Qué dice la especificación: `Standard` de S3 Glacier Flexible Retrieval tarda de 3 a 5 horas, `Standard` de S3 Glacier Deep Archive hasta 12 horas (de 9 a 12 horas con Batch Operations) y `Bulk` hasta 48 horas ([Understanding archive retrieval options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects-retrieval-options.html), consultado el 2026-12-09)
- Juicio: lo que se puede decir: las observaciones están dentro de los intervalos especificados. Al poner 3 horas 30 minutos por archivo en la fórmula (número de archivos ÷ `MapConcurrency`, redondeado hacia arriba) × (duración de la restauración + `RestorePollMinutes`), resultan 17 horas 30 minutos, que coincide con las 17 horas 31 minutos 14 segundos medidas. El valor predeterminado `ApprovalValidityHours=24` es demasiado corto para `Bulk`, con 36 horas 31 minutos. Lo que no se puede decir: cuántos minutos tardó la restauración de cada archivo y la hora de finalización de `Bulk` a nivel de minutos (motivo: tiempo; el registro local del sondeo tiene huecos y no se midió de nuevo)
- Siguiente paso: ponga `ApprovalValidityHours` por encima de su estimación. Para `Bulk` de S3 Glacier Deep Archive, 72 funciona. Una secuencia de 10 archivos tardaría 35 horas (un cálculo, no una medición), así que 24 no basta

Ingesta desde un bucket de origen cifrado con SSE-KMS: 3 objetos de 256 KiB, con los permisos predeterminados que crea la plantilla para los roles.

| Condición | Ejecuciones | Resultado | Etapa que falla |
|---|---|---|---|
| Roles predeterminados (sin `kms:Decrypt`) | 3 | `COMPLETED_WITH_ERRORS`, 3 `FAILED`, 0 B copiados | `GetObject` en `HashSource` (`IngestFunctionRole`) recibió `AccessDenied` por `kms:Decrypt` (terminó en 16 a 18 segundos) |
| `kms:Decrypt` añadido solo a `IngestFunctionRole` | 1 | `COMPLETED_WITH_ERRORS`, 3 `FAILED` | Una etapa después, en `IngestCopy` (el `copyObject` de S3 de Step Functions, `IngestStateMachineRole`), `S3.AccessDeniedException` |
| Añadido a ambos roles | 3 | `COMPLETED`, 3 `INGEST_VERIFIED`, 786.432 B | Ninguna |

- Qué dice la especificación: descargar un objeto SSE-KMS requiere `kms:Decrypt` sobre la clave ([Using server-side encryption with AWS KMS keys](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html), consultado el 2026-12-10). La descripción de la plantilla también dice que no lo añade
- Juicio: dos roles necesitan el permiso (la función que lee para el hash y la verificación, y la máquina de estados que llama a la copia), y corregir solo uno traslada el fallo a la etapa siguiente. No se midió si el rol de tarea de Fargate (más de 5 GiB) también lo necesita (motivo: fuera del alcance)
- Siguiente paso: si el origen es SSE-KMS, añada `kms:Decrypt` sobre esa clave tanto a `IngestFunctionRole` como a `IngestStateMachineRole` antes de aprobar

Nueva medición de los 10 casos de ingesta: `RequireSeparateApprover=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`, 3 ejecuciones cada uno.

| Caso | Resultado (3 ejecuciones cada uno) | Tiempo de ejecución |
|---|---|---|
| Sin aprobación (`requireApproval: false`), 64 B y 1 MiB | `COMPLETED`, 2 archivos `INGEST_VERIFIED` | 8,4 a 9,0 segundos |
| Con aprobación (predeterminado), aprobada tras unos 30 segundos | `COMPLETED`, 2 archivos `INGEST_VERIFIED`. 0 archivos antes de la aprobación | 35,6, 42,1 y 42,7 segundos |
| Aprobación rechazada | `REJECTED_OR_TIMED_OUT`, 0 archivos | 4,9 a 5,2 segundos |
| Aprobación por la misma entidad que inició | `APPROVAL_REFUSED` | 5,0 a 5,1 segundos |
| Tiempo de espera de la aprobación (1 hora) | `REJECTED_OR_TIMED_OUT` (`States.Timeout`) | 3.602,2 a 3.603,5 segundos |
| S3 Glacier Flexible Retrieval, 256 KiB, `Expedited` | 1 archivo `INGEST_VERIFIED` | 127,8 a 128,1 segundos |
| El Access Point ya tiene la misma clave (64 B; el origen es de 128 B) | 1 archivo `EXISTS`. El archivo del Access Point sigue en 64 B | 4,2 a 4,5 segundos |
| Metadatos POSIX (propietario 1234, grupo 5678, modo 0100640, mtime 2020-01-02 03:04:05 UTC) | 0:1 y modo 644 justo después de la copia. Tras `reapply.sh`: 1234:5678, 640, mtime 2020-01-02 03:04:05 UTC. El SHA-256 no cambia | 11,5 a 13,8 segundos |
| 54.525.952.000 B (unos 50,8 GiB) | `COMPLETED_WITH_ERRORS`, 1 archivo `RESTORED_IN_BUCKET`. 0 archivos en el Access Point | 4,2 a 5,5 segundos |
| 5.452.595.200 B (unos 5,08 GiB), Fargate, 3 ejecuciones a la vez | 1 archivo `INGEST_VERIFIED`. El SHA-256 por NFS coincidió con el origen en 3/3 | 409,2 a 410,6 segundos |

- Observación: la categoría del resultado de los 10 casos coincidió con las mediciones del 2026-12-07 al 2026-12-08. El caso de Fargate tardó de 409 a 411 segundos, frente a 257,8 segundos de una sola ejecución. En el caso de los metadatos POSIX, el propietario justo después de la copia fue 0:1, y el gid difiere según el entorno (fue 2 en la medición del 2026-12-08)
- Qué dice la especificación: no hay ninguna indicación sobre el arranque de Fargate ni el tiempo de transferencia (consultado el 2026-12-10, página buscada: el README de este patrón). El ejemplo de `show-creds` de la página de solución de problemas de AWS muestra el GID de root como `daemon` (gid 1)
- Juicio: el caso de Fargate difiere en 3 ejecuciones simultáneas, otra instancia de FSx for ONTAP y una subred a través de NAT, así que no se usa para comparar la velocidad. Solo se puede decir que la misma implementación verificó 5,08 GiB en unos 410 segundos
- Siguiente paso: al escribir un tiempo, indique las condiciones, por ejemplo «unos 410 segundos con 3 ejecuciones a la vez (2026-12-10, 128 MBps)». Al escribir un gid, adjunte la salida de `show-creds`. Pasar un ARN de STS (`assumed-role/...`) como `requestedBy` se rechazó con `InvalidInput` (8 ejecuciones). Pase el ARN del rol de IAM

</details>

## Estructura de directorios y pruebas

```
archive-verify-delete/
├── template.yaml                # SAM. Bucket, ledger, 10 funciones Lambda, 3 máquinas de estados (archive, restore, ingest), Fargate (opcional), 12 alarmas
├── functions/{select,ontap_rest,record,ledger,approval,delete,summarize,restore,watchdog,ingest}/handler.py
├── statemachine/{archive,restore,ingest}.asl.json
├── fargate/{Dockerfile,entrypoint.py,requirements.txt}
├── tools/{render_access_point_policy,verify_approval_chain}.py
├── tests/
├── docs/architecture.md, architecture.en.md
└── samconfig.toml.example
```

La lógica de dominio (sumas de comprobación, validación de entradas, ledger, cotejo tras la restauración) está en [`shared/archive_verify/`](../../../shared/archive_verify/) y se prueba con `shared/tests/`. La lectura y la escritura en el Access Point pasan por `shared/s3ap_helper.py`.

### Pruebas locales

```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```

Para confirmar que se detecta una decisión de borrado defectuosa, `test_does_not_delete_when_etag_changed` y `test_does_not_delete_when_size_differs_but_etag_equal` se ejecutaron una vez con un stub sin la comparación del ETag, y las dos pruebas fallaron con `assert 'DELETED' == 'CHANGED'`. La comprobación del registro de aprobación y la exclusión de 50 GiB se implementaron así: primero se escribieron las pruebas y se ejecutaron con el código anterior al cambio, y se confirmó que fallan con `assert 'DELETED' != 'DELETED'` y `KeyError: 'skippedTooLarge'`.

## Documentos relacionados

- [Archiveless: Archive and Ingest Between FSx for ONTAP and S3 With Checks and Approval, as Reusable Serverless Code](https://dev.to/aws-builders/archiveless-archive-and-ingest-between-fsx-for-ontap-and-s3-with-checks-and-approval-as-reusable-3n2i) (Inglés)
- [Free Up FSx for ONTAP Capacity Without Tracking Archived Files: Reusable Code to Archive to S3 Glacier With Approval](https://dev.to/aws-builders/free-up-fsx-for-ontap-capacity-without-tracking-archived-files-reusable-code-to-archive-to-s3-3j2m) (Inglés)
- [Use S3 Data as Files Under Access Permissions and Audit Logs on FSx for ONTAP: Reusable Serverless Ingest Code](https://dev.to/aws-builders/use-s3-data-as-files-under-access-permissions-and-audit-logs-on-fsx-for-ontap-reusable-serverless-5aoo) (Inglés)
- [Arquitectura](docs/architecture.md)
- [Notas de compatibilidad de S3 Access Points](../../../docs/s3ap-compatibility-notes.md)
- [Comparación de 9 mecanismos para mover a clases de archivado](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md)
- [Usos e integraciones al mover archivos a S3 Glacier y retirarlos del volumen (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md) (JA)
- [Propietario, ACL y auditoría de los archivos ingeridos (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md#owner-acl-and-audit-for-files-created-by-ingest-copyobject) (EN)
- [Dos capas de autorización de un Access Point y las mediciones de la ingesta (Adoption Playbook)](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/domains/security-governance/notes/access-point-authorization-layers.md)

---

<!-- playbook-reading:start -->
## Lectura previa al paso a producción

Cómo se traducen en decisiones de diseño las restricciones que aparecen después del despliegue está documentado en el [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). El mismo contenido en dos lugares hace que la copia que deja de actualizarse sobreviva a la corregida.

- [Aprovechamiento de datos](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — restricciones del acceso a través de un access point (todos los patrones)
- [Protección de datos](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — donde se concentran las decisiones de este patrón
- [Construir](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — revisar antes de producción (todos los patrones)
<!-- playbook-reading:end -->
