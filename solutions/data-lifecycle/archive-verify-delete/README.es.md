# archive-verify-delete: archivado solo con llamadas a la API de S3, copia, verificación y borrado tras la aprobación
🌐 **Language / 言語**: [日本語](README.md) | [English](README.en.md) | [한국어](README.ko.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | Español
📚 **Documentación**: [Architecture (EN)](docs/architecture.en.md) | [アーキテクチャ (JA)](docs/architecture.md)
## Descripción general

![Diagrama de dos filas. Archivado: los archivos del volumen de Amazon FSx for NetApp ONTAP se copian mediante S3 Access Points a un bucket de S3, se verifican y aprueban, y luego se eliminan los originales. Ingesta: los objetos de un bucket de S3 se copian mediante S3 Access Points al volumen, sin eliminar nada.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-ingest-overview-en@2x.png)

[Versión oscura](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-ingest-overview-en-dark@2x.png)

Este patrón mueve a clases de almacenamiento S3 Glacier los archivos que se leen pocas veces de un volumen de Amazon FSx for NetApp ONTAP (FSx for ONTAP). La lectura, la escritura y el borrado de archivos usan la API de S3 de S3 Access Points; para eso no se monta NFS. Dos cosas sí necesitan algo más: seleccionar por hora del último acceso (`selection=ATIME`) y capturar atributos usan la API REST de ONTAP (una función Lambda dentro de la VPC, credenciales de ONTAP, el punto de enlace de administración), y devolver propietario, modo y hora de modificación después de una restauración requiere un host que monte el volumen por NFS.
Cada archivo sigue los pasos siguientes. Un archivo cuyas condiciones dejan de cumplirse en cualquier paso sale del conjunto que se va a borrar.
1. Registrar su tamaño, ETag, SHA-256 y CRC64NVME en el libro de registro (una tabla de DynamoDB)
2. Copiarlo al bucket de archivo con `CopyObject`, indicando la clase de almacenamiento (clave `<prefix><runId>/<original key>`)
3. Comparar la suma de comprobación que devuelve el bucket con el libro de registro
4. Una persona aprueba la lista de archivos que coinciden. La aprobación se registra en el libro de registro como `APPROVED` y se rechaza cuando quien aprueba es la misma entidad principal que inició la ejecución (valor por defecto; se comparan valores declarados y no es una prueba de identidad)
5. Solo se borran los archivos que el libro de registro muestra como `APPROVED`, tras comprobar que el ETag y el tamaño en el Access Point siguen siendo iguales a los del libro de registro

Para restaurar, el patrón busca los archivos en el libro de registro, solicita la restauración en el bucket, espera a que termine, copia los archivos de vuelta al Access Point con `CopyObject` y después lee cada archivo restaurado y lo compara con el SHA-256 y el CRC64NVME del libro de registro.
Este patrón no usa S3 Object Lock, S3 Glacier Vault Lock, AWS Backup Vault Lock, SnapLock ni el bloqueo de instantáneas, y la plantilla no contiene ninguno. No se establece ningún período de retención, de modo que los objetos del bucket de archivo pueden ser borrados por quien tenga permiso.
Las premisas de este patrón y su comparación con otros enfoques están en [Comparación de 9 mecanismos para mover archivos a clases de archivo](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/en/reference/comparison/archive-tiering-library-options.md).
## Qué se midió y qué no
| Categoría | Contenido |
|---|---|
| Componentes comprobados una vez cada uno en un entorno real (registrados en la comparación anterior; 2026-11-24 y 2026-11-26, ap-northeast-1, primera generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, volumen de estilo UNIX, el usuario del Access Point es UNIX root) | Con `ChecksumAlgorithm=SHA256` en `CopyObject`, el `ChecksumSHA256` del bucket fue `FULL_OBJECT` e igual al SHA-256 del archivo (hasta 8 MiB). En una copia multiparte de 5,5 GiB, el SHA-256 pasó a ser `COMPOSITE` y el CRC64NVME fue `FULL_OBJECT` e igual. `--copy-source-if-match` con un ETag antiguo devolvió `PreconditionFailed`. El `DeleteObject` del Access Point no admite `If-Match`. Una integración SDK de Step Functions aceptó el alias del Access Point como `Bucket` |
| Comprobado en este repositorio | Pruebas unitarias con moto y pruebas de la estructura de la máquina de estados y de IAM. Sin conexión a AWS. Los permisos y ajustes de la sección «Requisitos previos de despliegue y operación» de más abajo se comprueban con pruebas |
| Comprobado una vez cada uno en la ejecución de siete archivos que incluye 5,5 GiB (2026-11-26, mismo entorno que arriba, `selection=ATIME`, `GLACIER`, 7 archivos) | Selección por `accessed_time` y captura de uid, gid, mode, mtime y atime mediante la API REST de ONTAP (la raíz es la raíz del volumen y la ruta no lleva barra inicial; `unix_permissions` vuelve como el entero `640`). El `ItemReader` y el `ResultWriter` de Distributed Map. Una copia multiparte de 5,5 GiB con Fargate (con `CopySourceIfMatch`; CRC64NVME igual al del libro de registro). El cálculo del hash de un archivo de 5,3 GB (unos 4,94 GiB) en Lambda (69,8 s, 2048 MB configurados, 152 MB usados). La segunda copia. El borrado tras la aprobación. Un archivo reescrito por NFS mientras la ejecución esperaba la aprobación pasó a `CHANGED` y no se borró. Una aprobación rechazada no borró nada. La restauración con `Expedited` (incluido el archivo de 5,5 GiB) y un SHA-256 igual en los 6 archivos restaurados (el séptimo de los 7 archivos se había reescrito, así que no se borró ni se restauró). La recuperación de uid, gid, mode y mtime con `reapply.sh` |
| Comprobado una vez cada uno en la ejecución de exclusiones y aprobación (2026-11-26, mismo entorno, `GLACIER`, segunda copia activada. Ejecución de prueba con `selection=ATIME`, ejecución real con `selection=MTIME` y atributos de la API REST de ONTAP. Archivos de 64 B a 1 MiB y un archivo disperso de 51 GiB) | Elementos que la ejecución de siete archivos que incluye 5,5 GiB no cubría. Con `maxFiles=50`, tres archivos de 64 B y uno de 131.071 B quedaron por debajo del tamaño mínimo y uno de 131.073 B se mantuvo. Se excluyeron `*.vmdk` y un prefijo de retención legal. El archivo disperso de 51 GiB se registró como `SKIPPED_TOO_LARGE` y no se copió. Un `runId` reutilizado y una entrada de ejecución real sin `requestedBy` se detuvieron como errores de entrada. Una aprobación con el mismo ARN que quien inició la ejecución terminó como `APPROVAL_REFUSED` y no se borró nada. Invocar directamente la función `delete` sin aprobación devolvió `NOT_APPROVED` y no borró nada. Con otro aprobador se borraron 3 archivos y el archivo reescrito durante la espera quedó como `CHANGED`. Tras la restauración, 3 archivos quedaron como `RESTORE_VERIFIED`. Las alarmas se publicaron en el tema cifrado con KMS |
| Comprobado una vez cada uno en la comprobación de la invocación directa (2026-11-26, misma cuenta y mismo Access Point, `selection=MTIME`, `GLACIER`, sin Fargate, ocho archivos de 256 KiB, `MapConcurrency=1`) | Detener la ejecución justo después de la aprobación dejó elementos `APPROVED`. Llamar directamente a la función `delete` sobre ellos devolvió `NOT_APPROVED`, tanto con el `claim` de otra ejecución (`approval not current`) como con el ARN de la propia ejecución detenida como `claim` (`claiming execution is not running`), y no se borró nada. `reconcile` devolvió los elementos restantes a `VERIFIED`. Un borrado normal en una ejecución en curso dejó en `DELETED` todos los elementos aprobados. El parámetro del token de la tarea había desaparecido tras una aprobación y tras un rechazo. El token estaba cifrado con la clave KMS de la pila |
| Comprobado una vez cada uno en la comprobación de la ruta de aprobación y restauración (2026-11-28, mismo entorno, `GLACIER`, segunda copia activada, Fargate activado, `ApprovalTimeoutHours=1`, `ApprovalValidityHours=1`, `ApprovalAlarmHours=1`) | Aprobar con un rol de IAM temporal creado solo para la aprobación dejó 3 archivos (incluido el de 5,5 GiB) en `DELETED`. Una aprobación de la misma entidad principal que inició la ejecución terminó en `APPROVAL_REFUSED`. En CloudTrail, el `userIdentity` de `SendTaskSuccess` (un evento de administración) fue el rol aprobador en la aprobación aceptada y la entidad principal que inició la ejecución en la rechazada. Los 11 eventos `DeleteObject` (un trail de eventos de datos con `resources.type` igual a `AWS::S3::AccessPoint`) procedían del rol de la función `delete`, con `AWS::FSx::Volume`, `AWS::S3::AccessPoint` y `AWS::S3::Object` en `resources`. La restauración del archivo de 5,5 GiB ejecutó la copia y la verificación posterior a la restauración en tareas de Fargate y terminó en `RESTORE_VERIFIED` (SHA-256 igual al valor registrado antes por NFS). Un reintento de borrado con el `claim` de una ejecución en curso dejó en `DELETED` un archivo que ya no estaba (`already gone on retry`). Iniciar con `"resume": true` una ejecución terminada en `COMPLETED_WITH_ERRORS` hizo que `reconcile` dejara en `DELETED` el elemento que ya no estaba y en `VERIFIED` el que seguía presente, y ese elemento se borró tras la aprobación. Un elemento `APPROVED` pasada más de 1 hora desde su aprobación quedó en `NOT_APPROVED` (`approval not current`) incluso con el `claim` de una ejecución en curso; el control con la hora de aprobación fijada justo antes quedó en `DELETED`. Tras unos 69 minutos de aprobación pendiente, `ApprovalPendingAlarm` pasó a `ALARM` y llegó la notificación. Restaurar después de colocar por NFS otro archivo en la ruta borrada dio `EXISTS`, y el SHA-256 del archivo NFS no cambió. Restaurar después de reemplazar la copia del bucket de archivo por una versión de contenido distinto dio `RESTORE_MISMATCH`, y `RestoreMismatchAlarm` pasó a `ALARM`. Tras volver a dejar la versión original como actual, una restauración con `"retryMismatched": true` terminó en `RESTORE_VERIFIED`. Las ejecuciones de prueba con `selection=ATIME` 12 segundos y unos 5 minutos después de fijar el atime en 2020 con `touch -d` seleccionaron ambas los 2 archivos |
| Comprobado una vez cada uno en la comprobación de la firma de aprobación (2026-11-29, mismo entorno, `selection=MTIME`, `GLACIER`, sin segunda copia, sin Fargate, archivos de 256 KiB, `ApprovalSigning=true`) | Registros de aprobación firmados, verificación antes del borrado, la herramienta de auditoría y la conciliación con CloudTrail. Detalles en [Resultados en AWS](#resultados-en-aws) |
| Comprobado una vez cada uno en las comprobaciones complementarias (2026-11-29 a 2026-11-30 UTC, mismo entorno salvo indicación, `GLACIER`, `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `MapConcurrency=1` salvo indicación) | La espera de la aprobación que termina con `States.Timeout` y el watchdog que borra un token de tarea sobrante. Restauraciones `Standard` y `Bulk`. 1.000 archivos de 256 KiB con `MapConcurrency` 1 y 10. Lectura de archivos borrados desde una instantánea del volumen y el espacio que se devuelve tras un borrado. 10 ejecuciones de `selection=ATIME` unos 10 segundos después de `touch -a`. Sustitución, restauración y borrado de registros firmados y del elemento de cabecera de la cadena del libro de registro. Un sistema de archivos Multi-AZ de segunda generación, un usuario UNIX distinto de root y un volumen de estilo NTFS con un usuario local de Windows. Una copia de 51 GiB desde el Access Point a un bucket. Detalles en las secciones siguientes y en [Resultados en AWS](#resultados-en-aws) |
| Comprobado una vez cada uno en las comprobaciones de configuración (2026-12-06 UTC, ap-northeast-1, el mismo sistema de archivos `SINGLE_AZ_1` de primera generación, 128 MBps, ONTAP 9.19.1P4D1, volumen de estilo UNIX, usuario del Access Point UNIX root salvo indicación contraria, `ApprovalSigning=true`) | Una ejecución sin política del Access Point (la misma cuenta, 2 archivos de 256 KiB, `DEEP_ARCHIVE`). Restauración de 2 archivos de 256 KiB en S3 Glacier Deep Archive a través del patrón con `Standard` y `MapConcurrency` 4 (una vez): ambos `RESTORE_VERIFIED` (SHA-256 leído por NFS igual al del registro), propietario 0:1, modo 644, resultado `COMPLETED`. Una ejecución de prueba (dry run) con 4 archivos de 2 GiB (`GLACIER`) con `MapConcurrency` 4 y 1, con una sonda NFSv3 en el mismo volumen que mide la latencia. Restauración desde un destino de SnapMirror (dentro de una SVM, `MirrorAllSnapshots`) y cuánto tiempo permanecen en el destino los archivos eliminados. Una ejecución en una SVM unida a Active Directory (AWS Managed Microsoft AD, volumen de estilo NTFS) y el error cuando los controladores de dominio no son alcanzables. Un archivo de 51 GiB seleccionado, calculado su hash, copiado y eliminado tras la aprobación con `allowOversize: true`. La factura de las dos ejecuciones de 1.000 archivos del 2026-11-30 UTC (Cost Explorer). Detalles en las secciones siguientes |
| Comprobado una vez cada uno en la verificación del sentido de ingesta (2026-12-07 UTC, ap-northeast-1, el mismo sistema de archivos `SINGLE_AZ_1` de primera generación, 128 MBps, ONTAP 9.19.1P4D1, un volumen nuevo de estilo UNIX, usuario del Access Point UNIX root, `ApprovalSigning` en `true`, `RestorePollMinutes=1`) | Ingesta de objetos S3 Standard de 64 B y 1 MiB sin aprobación y con aprobación. No se copia nada tras un rechazo, tras una aprobación del principal que inició la ejecución ni tras caducar la aprobación. Un objeto S3 Glacier Flexible Retrieval de 256 KiB con `Expedited`. `EXISTS` cuando el Access Point ya tiene la clave. Un objeto con metadatos POSIX y `reapply.sh` ejecutado por NFS. Un objeto de 10 MiB con SHA-256 multiparte (no utilizable como valor del objeto completo). Un objeto de más de 50 GiB (unos 50,8 GiB) y uno de más de 5 GiB mediante Fargate (unos 5,08 GiB). Detalles en «[Resultados de la ingesta](#resultados-de-la-ingesta)» |
### Entorno y resultado de cada paso
El entorno es ap-northeast-1, FSx for ONTAP de primera generación `SINGLE_AZ_1`, ONTAP 9.19.1P4D1, un volumen con estilo de seguridad UNIX y un Access Point cuyo usuario del sistema de archivos es UNIX root. La fecha es 2026-11-26 (horas en hora estándar de Japón) y cada paso se ejecutó una sola vez. La configuración fue `selection=ATIME`, `GLACIER`, una segunda copia y Fargate en arm64 con 2 vCPU y 8 GiB. Los datos fueron 6 archivos pequeños (tres de 64 B y tres de 8 MiB, propietario 1234:5678, modo 640, mtime y atime del 2020-01-02) y un archivo de 5.905.580.032 B.
| Paso | Resultado | Duración |
|---|---|---|
| 1. Desplegar | Correcto | |
| 2. Ejecución de prueba (`dryRun=true`) | Correcta. Los 7 archivos en `VERIFIED` (SHA-256 igual en 6, CRC64NVME igual en 1) y la segunda copia también en `VERIFIED`. 0 bytes borrados y los 7 archivos siguieron presentes por NFS | 244 s (incluidos unos 70 s de espera de la aprobación) |
| 3. Reescritura durante la espera de la aprobación | Un archivo se sobrescribió por NFS con 4 KiB del mismo tamaño (mtime actualizado). Tras la aprobación pasó a `CHANGED` (el ETag o el tamaño difieren) y no se borró | |
| 4. Ejecución real (`dryRun=false`) y aprobación | 6 archivos en `DELETED` y 1 en `CHANGED`. `bytesDeleted` fue 5.922.357.440. Por NFS desaparecieron los 6 archivos y solo quedó el reescrito | 310 s (172 s hasta la solicitud de aprobación, unos 6 s de la aprobación al final) |
| 5. Restauración (`tier=Expedited`, `days=1`) | 6 archivos en `RESTORED` (incluido el de 5,5 GiB). SHA-256 igual en los 6 al valor registrado por NFS antes del paso 1. El archivo `CHANGED` no era destino | 287 s (los 5 archivos pequeños en unos 2,5 minutos; la copia de 5,5 GiB con Fargate tardó 2 min 38 s) |
| 6. Aprobación rechazada (`send-task-failure`) | La ejecución terminó como `REJECTED_OR_TIMED_OUT`, 3 archivos siguieron en `VERIFIED`, `deletedBy` estaba vacío y los 3 archivos siguieron presentes por NFS | 16 s |
| Adicional: hash de 5,3 GB (unos 4,94 GiB) en Lambda | `VERIFIED` (SHA-256 igual al valor de NFS) y la segunda copia también `VERIFIED` | Función `record` 69,8 s (2048 MB configurados, 152 MB usados) |
| Adicional: solicitud de restauración duplicada | La segunda solicitud devolvió HTTP 409 `RestoreAlreadyInProgress`. La integración SDK de Step Functions lo devuelve como `S3.S3Exception` | |
Después se eliminaron todos los recursos y la eliminación se confirmó leyéndolos de nuevo.
### Consumo (una ejecución de cada tipo, no es una factura)
| Ejecución | Archivos | Duración | Transiciones de estado (padre + ejecuciones hijas del Map) | Tareas de Fargate |
|---|---|---|---|---|
| De prueba | 7 | 244 s | 12 + 107 = 119 | 2 (hash y copia 96 s, segunda copia 35 s) |
| Real | 7 | 310 s | 13 + 114 = 127 | 2 (94 s, 35 s) |
| Restauración | 6 | 287 s | 4 + 103 = 107 | 1 (156 s) |
| Rechazo | 3 | 16 s | 10 + 45 = 55 | 0 |
- Duración total de las funciones Lambda (CloudWatch; incluye las invocaciones fallidas y excluye la ejecución de 4,94 GiB): `select` 13 invocaciones 5,9 s, `ontap_rest` 11 invocaciones 13,4 s (2 fallidas), `record` 17 invocaciones 11,7 s, `ledger` 34 invocaciones 9,1 s, `approval` 6 invocaciones 4,3 s, `delete` 7 invocaciones 5,6 s, `summarize` 5 invocaciones 5,1 s, `restore` 26 invocaciones 9,2 s
- Fargate: 5 tareas, unos 416 s en total (2 vCPU, 8 GiB, arm64). DynamoDB (bajo demanda): 68,5 RCU leídas y 74 WCU escritas, sumadas en todas las ejecuciones; los segundos de Fargate de la restauración en esta tabla (156 s) y la duración de la copia de 5,5 GiB en la tabla de pasos (2 min 38 s) difieren en 2 s; no se registró cómo se obtuvo cada valor, así que no se puede decidir cuál es el correcto
- El número de solicitudes a S3 solo se midió en las dos ejecuciones de 1.000 archivos descritas abajo. Las demás ejecuciones no se midieron (las métricas de solicitudes no estaban activadas)
Transiciones de estado en la ejecución de exclusiones y aprobación (2026-11-26, archivos pequeños, segunda copia activada, `MapConcurrency=2`), una ejecución de cada tipo; varían con el tamaño de los archivos y la ruta.

| Ejecución | Archivos | Duración | Transiciones de estado (padre + ejecuciones hijas del Map) | Por archivo |
|---|---|---|---|---|
| de prueba | 4 | 66 s (incluidos unos 20 s de espera de la aprobación) | 12 + 60 = 72 | 18 |
| real (3 borrados, 1 `CHANGED`) | 4 | 45 s (incluida la espera de la aprobación) | 14 + 64 = 78 | 19,5 |
| restauración (Expedited, con verificación, 1 `EXISTS`) | 4 | 192 s | 4 + 52 = 56 | 14 |

1.000 archivos de 256 KiB, ejecución real con aprobación (2026-11-29 a 2026-11-30 UTC, `selection=MTIME`, `GLACIER`), una ejecución por ajuste.

| `MapConcurrency` | Del inicio a la solicitud de aprobación | Total |
|---|---|---|
| 1 | 36 min | 69 min 10 s |
| 10 | 3 min 37 s | 7 min 7 s |

Por ejecución, las invocaciones de Lambda fueron 1.000 para cada una de `record`, `ledger` y `delete`. Los eventos de datos de CloudTrail del Access Point mostraron `GetObject` 2.000, `HeadObject` 3.000 (2.997 en la ejecución con `MapConcurrency` 10, porque algunos archivos de registro aún no se habían entregado al contarlos), `DeleteObject` 1.000, `CopyObject` 1.000 (como origen de la copia) y `ListObjects` 2. Las métricas de solicitudes del bucket de archivo mostraron unos 1.012 PUT, de 1.010 a 1.142 HEAD y 1.007 GET. La factura está en «Estimación de costes». `MapConcurrency` 10 se midió con archivos de 256 KiB. Los resultados con archivos grandes y mayor concurrencia están en «Performance Considerations».
### Requisitos previos de despliegue y operación
La plantilla y el script que construye las políticas están escritos para cumplir estas condiciones. Compruébalas al cambiar la plantilla o al trasladar el diseño a otro mecanismo.
| # | Condición | Síntoma cuando no se cumple | Cómo lo trata el patrón |
|---|---|---|---|
| 1 | Con `selection=ATIME`, el rol de la máquina de estados de archivo puede invocar la función de la API REST de ONTAP | El paso de selección falla | El rol tiene `lambda:InvokeFunction` |
| 2 | La función de la API REST de ONTAP puede manejar el certificado del punto de enlace de administración de FSx for ONTAP, que no está firmado por una CA pública | Verificar siempre TLS falla con `CERTIFICATE_VERIFY_FAILED` | Parámetro `OntapVerifySsl` (por defecto `false`). Mientras es `false`, las credenciales de ONTAP se envían por una conexión que no autentica al otro extremo (la ruta permanece dentro de la VPC) |
| 3 | Una solicitud de restauración duplicada se trata como una restauración en curso. Devuelve HTTP 409 `RestoreAlreadyInProgress`, y la integración SDK de Step Functions lo devuelve como `S3.S3Exception` | Un `Catch` de `S3.RestoreAlreadyInProgressException` no coincide y el archivo falla | Se captura `S3.S3Exception` y se dirige al bucle de espera |
| 4 | Los roles de las máquinas de estados pueden configurar el destino de los registros | El despliegue falla con `The state machine IAM Role is not authorized to access the Log Destination` | Los roles tienen `logs:CreateLogDelivery` y los permisos relacionados |
| 5 | Las funciones `delete` y `restore` tienen `s3:ListBucket`. Para quien llama sin él, `HeadObject` sobre una clave inexistente devuelve 403 y no 404 | Un reintento tras el borrado y `reconcile` fallan con 403 | `s3:ListBucket` está permitido tanto en IAM como en la política del Access Point |
| 6 | Las alarmas de CloudWatch pueden publicar en el tema cifrado con KMS. Tanto la política de la clave como la del tema deben permitir `cloudwatch.amazonaws.com` | Las notificaciones de las alarmas fallan con `CloudWatch Alarms is not authorized to perform: SNS:Publish` | Ambas políticas llevan la instrucción |
| 7 | El rol de la máquina de estados tiene `events:PutRule` y los permisos relacionados que necesitan los estados `ecs:runTask.sync`. Sin Fargate (`FargateImageUri` vacío), las definiciones siguen conteniendo esos estados, por lo que se comprueban al crear | El despliegue falla con `is not authorized to create managed-rule` | Los permisos están fuera de la condición `UseFargate` |
| 8 | En un Access Point de una SVM unida a Active Directory, los controladores de dominio de AD son alcanzables para las operaciones de datos | Si los controladores de dominio no son alcanzables, desde unos 3 a 5 minutos después `ListObjectsV2`, `GetObject` y `PutObject` en el Access Point fallan con `InvalidBucketState` ("The request is not valid for the current state of the bucket"), no con `AccessDenied`, y `HeadBucket` alterna entre éxito y `409 Conflict` (ONTAP 9.19.1P4D1, observado dos veces). Tras restaurar las reglas, las operaciones se recuperaron en 5 minutos | El patrón no tiene un tratamiento propio. Mantenga abierta la ruta a los controladores de dominio (el grupo de seguridad). Un `HeadBucket` correcto no demuestra que sean alcanzables |
### Comportamientos confirmados en las ejecuciones de extremo a extremo
El diseño del patrón se apoya en estos comportamientos.
- Con `selection=ATIME`, las propias lecturas del patrón actualizan `accessed_time`. Tras una ejecución con `dryRun=true`, la lectura del cálculo del hash deja el atime de cada archivo en la hora de ejecución, así que la misma entrada con `dryRun=false` puede no seleccionar nada. Terminó con 0 archivos una vez. En otra ejecución de siete archivos, la ejecución real justo después de la de prueba seleccionó 7 archivos, sin que conste ningún restablecimiento del atime entre ambas. La causa no se ha determinado. Para ejecutar la pasada real sobre los mismos candidatos justo después de una ejecución de prueba, use `selection=MTIME` (`LastModified` no cambia al leer). Las ejecuciones de `selection=ATIME` unos 10 segundos después de `touch -a` seleccionaron ambos archivos en 10 de 10 intentos (la única ejecución sin candidatos no se repitió). La copia en una ejecución de prueba también lee el archivo, así que su atime pasa a ser la hora de la copia
- Sobre el ETag, la redacción oficial y la medición de aquí son las siguientes. La página oficial ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), leída el 2026-11-26) dice "The ETag reflects changes only to the contents of an object, not its metadata". En una medición en este entorno, tres archivos con el mismo tamaño y el mismo mtime y contenidos distintos devolvieron el mismo ETag. Por eso el patrón considera que la comprobación de ETag y tamaño antes del borrado no detecta un cambio de contenido que conserve el tamaño y el mtime. Una reescritura del mismo tamaño que actualizó el mtime durante la espera de la aprobación sí se detectó (paso 3 de la ejecución de siete archivos que incluye 5,5 GiB y la ejecución real de la ejecución de exclusiones y aprobación) [E-023]
- Al borrar por el Access Point el último archivo de un directorio, también desaparece el directorio padre que queda vacío (visto en la ejecución de exclusiones y aprobación). El `CopyObject` de la restauración lo vuelve a crear
- Los archivos restaurados tenían propietario 0:1, modo 644 y, como mtime, la hora de la restauración. Al ejecutar como root el `reapply.sh` generado, en un host que monta el volumen por NFS, se recuperaron los uid, gid, mode y mtime originales (1234:5678, 640, 2020-01-02 03:04:05) sin cambiar el SHA-256 del contenido
- La máquina de estados de restauración también selecciona un archivo que quedó como `CHANGED` cuando el bucket de archivo conserva su copia. Si el Access Point ya tiene la clave, queda como `EXISTS` y no se sobrescribe (visto una vez en la restauración de la ejecución de exclusiones y aprobación)
- La solicitud de restauración `Expedited` del archivo de 5,5 GiB fue aceptada y terminó en unos 4 minutos o menos
- Una ejecución que no se aprobó terminó la espera de aprobación con `States.Timeout` a las 1 h 0 min 11 s (`ApprovalTimeoutHours=1`), pasó al resumen de rechazo y terminó en `SUCCEEDED`. Los elementos siguieron en `VERIFIED`, los archivos siguieron en el volumen y la función `summarize` había borrado el parámetro del token de tarea
- Una ejecución detenida mientras esperaba la aprobación dejó su token de tarea. La función `watchdog` lo borró 2 h 14 min después de guardarlo (tiempo de espera de la aprobación de 1 h más 1 h, programación cada 15 minutos), confirmado por el evento `DeleteParameter` de CloudTrail hecho por el rol de la función watchdog
- Con una instantánea del volumen tomada antes de `DeleteObject`, los archivos borrados siguieron siendo legibles por NFS en `.snapshot/<name>/<path>` y a través del Access Point con la clave `.snapshot/<name>/<path>`. Restaurar por NFS con `cp -p` conservó propietario, modo y mtime. Restaurar con `CopyObject` a través del Access Point desde la clave `.snapshot/...` dio el propietario del usuario del Access Point (0:1, 644) y la hora de la copia como mtime. El SHA-256 fue igual en ambos casos.
- Sin una instantánea tomada después de escribir el archivo, borrar un archivo de 1 GiB devolvió su espacio en 10 segundos. Con esa instantánea, esta ocupó 1.253 MiB frente a una reserva de instantáneas de 1.024 MiB, de modo que unos 229 MiB pasaron al espacio usado del volumen. Coincide con los unos 240 MiB que siguieron usados
- Con un Access Point cuyo usuario del sistema de archivos es un usuario UNIX distinto de root (`pcuser`, uid 65534), se borraron los archivos de un directorio propiedad de ese usuario. En un directorio 755 propiedad de root se hicieron las copias, pero `DeleteObject` devolvió `AccessDenied`, los elementos siguieron en `DELETING`, la ejecución terminó en `SUCCEEDED` con el resultado `COMPLETED_WITH_ERRORS` en el resumen y los archivos siguieron allí
- En un sistema de archivos Multi-AZ de segunda generación (`MULTI_AZ_2`, 1 par HA, 384 MBps, ONTAP 9.19.1P4D1), el archivado, la aprobación, el borrado y una restauración `Expedited` de 3 archivos funcionaron y terminaron en `RESTORE_VERIFIED`. En un volumen de estilo NTFS (un Access Point con un usuario local de Windows de un servidor CIFS de grupo de trabajo que no está unido a Active Directory), el archivado, el borrado y una restauración `Expedited` de 3 archivos funcionaron, con SHA-256 igual al de los originales.
- Un archivo de 51 GiB (54.760.833.024 B) se copió del Access Point a un bucket de uso general con `aws s3 cp` (copia multiparte de 6.528 partes `UploadPartCopy` de 8 MiB) en 3 min 9 s, con 25 MB por la interfaz de red del cliente, y el SHA-256 de la copia coincidió. No pasó por el patrón, que excluye los archivos de más de 50 GiB salvo que se indique `allowOversize`
- Sin política del Access Point (`NoSuchAccessPointPolicy`), la aprobación, la selección, la copia, `HeadObject` y la eliminación funcionaron en la misma cuenta solo con los roles de IAM de la pila (2 archivos de 256 KiB, `DEEP_ARCHIVE`, 2026-12-06 UTC, una vez). Por tanto, la política generada por `tools/render_access_point_policy.py` no es un requisito dentro de una misma cuenta, sino una restricción adicional
- Un destino de SnapMirror (dentro de una SVM, política `MirrorAllSnapshots`, volumen DP). Después de que el patrón eliminara 3 archivos, el destino los conservó hasta la siguiente actualización. Copiarlos de vuelta con `cp -p` por NFS conservó propietario, modo y mtime, y el SHA-256 fue igual. Tras una actualización, el sistema de archivos activo del destino ya no tenía un archivo eliminado; la instantánea anterior de SnapMirror aún lo tenía y la más reciente no. Por tanto, con `MirrorAllSnapshots` un archivo eliminado permanece en el destino solo hasta la actualización siguiente a la próxima, salvo que se conserve una instantánea que lo contenga (un vault o una instantánea conservada en el origen). No se probaron políticas de retención (una vez)
- Una SVM unida a Active Directory (AWS Managed Microsoft AD, `FileSystemAdministratorsGroup` con "Domain Admins", con la OU intermedia, volumen de estilo NTFS, usuario del Access Point un usuario de dominio): el archivo, la aprobación, la eliminación y una restauración `Expedited` de 3 archivos funcionaron y terminaron en `RESTORE_VERIFIED`, con SHA-256 igual. Con los controladores de dominio inalcanzables (se revocaron todas las reglas de entrada del grupo de seguridad de los controladores del directorio), las operaciones siguieron funcionando unos 3 a 5 minutos. Después, `ListObjectsV2`, `GetObject` y `PutObject` en ese Access Point fallaron con `InvalidBucketState` ("The request is not valid for the current state of the bucket"), no con `AccessDenied`, y `HeadBucket` alternó entre éxito y `409 Conflict`. Un Access Point de una SVM del mismo sistema de archivos no unida a AD siguió funcionando (control). Tras restaurar las reglas, las operaciones se recuperaron en 5 minutos. Observado dos veces en una sesión (ONTAP 9.19.1P4D1)
- Con `allowOversize: true`, un archivo de 51 GiB (54.760.833.024 B) pasó por el patrón (Fargate arm64, 2 vCPU, 8 GiB, `GLACIER`). Fargate lo seleccionó, calculó su hash y lo copió, y pasaron 13 minutos desde el inicio hasta la solicitud de aprobación. El SHA-256 del libro mayor fue igual al SHA-256 calculado por NFS, el objeto de archivo tenía la misma longitud y un CRC64NVME, y tras la aprobación quedó `DELETED` (una vez). La restauración de este archivo con `Standard` (`GLACIER`) tardó unas 3 h 5 min desde la solicitud hasta quedar lista (una vez)
### Puntos no comprobados
- Reintento ante un HTTP 503 `SlowDown` de S3 (no ocurrió en las ejecuciones). `SlowDown` no es un tipo de error del modelo de servicio de S3, y los dos errores no modelados vistos en ejecuciones reales (409 de una solicitud de restauración repetida y 412 de una condición previa no cumplida) llegaron ambos como `S3.S3Exception`. Por eso las tareas SDK de S3 reintentan `S3.S3Exception` junto a `S3.SlowDownException` (un 412 también se reintenta hasta 3 veces antes de que el archivo pase a `CHANGED`). Categoría del motivo: técnicamente difícil (no se puede provocar a propósito)
- Limitación de `kms:Verify`. Categoría del motivo: técnicamente difícil (requiere una tasa de solicitudes superior a la cuota de KMS)
- Clientes Windows por SMB. Categoría del motivo: fuera de alcance (este patrón no usa SMB)
- Canales de aprobación distintos de SNS y Parameter Store. Categoría del motivo: fuera de alcance (el patrón no los implementa)
### Ventana de escritura que queda antes del borrado
En la comprobación previa al borrado queda una ventana de escritura. El `DeleteObject` del Access Point no admite el borrado condicional, por lo que una escritura entre la comprobación con `HeadObject` y el borrado no se detecta. La ventana equivale a una ida y vuelta de llamada a la API.
## Flujo
### Archivado

![Diagrama. AWS Step Functions invoca AWS Lambda, AWS Fargate y Amazon DynamoDB y solicita una aprobación. Los archivos van del volumen a un bucket de S3 Glacier mediante S3 Access Points; un segundo bucket es opcional.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-direction-flow-en@2x.png)

[Versión oscura](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/archive-direction-flow-en-dark@2x.png)

`olderThanDays` es obligatorio. `dryRun` es `true` por defecto. Una ejecución con `dryRun=false` necesita el ARN de la entidad principal que la inicia en `requestedBy` cuando `RequireSeparateApprover=true` (valor por defecto).
| Paso | Procesamiento | Implementación |
|---|---|---|
| 1. Seleccionar | `MTIME`: `LastModified` del `ListObjectsV2` del Access Point. `ATIME`: `accessed_time` de la API REST de ONTAP (Lambda dentro de la VPC). Aplicar las exclusiones (tabla siguiente) | `select`, `ontap_rest` |
| 2. Registrar | Tamaño, ETag, SHA-256, CRC64NVME y, si están disponibles, uid, gid, mode, mtime, atime, en el libro de registro. Lambda hasta 5 GiB, Fargate por encima | `record`, tarea de Fargate |
| 3. Copiar | Hasta 5 GiB: `copyObject` de la integración SDK (`SHA256`, el ETag del libro de registro como `CopySourceIfMatch`). Por encima: copia multiparte con Fargate (`CRC64NVME`) | Step Functions, Fargate |
| 4. Verificar | Comparar el tamaño y la suma de comprobación del `HeadObject` del bucket (`ChecksumMode=ENABLED`) con el libro de registro. Una diferencia queda como `MISMATCH` y el archivo sale del conjunto que se va a borrar | `ledger` |
| 5. Segunda copia (opcional) | Copiar desde el Access Point a otro bucket de la misma región y verificar de la misma forma. Una diferencia saca el archivo del conjunto que se va a borrar | Step Functions, `ledger` |
| 6. Aprobar | Escribir la lista de coincidencias en `manifests/<runId>.json`, notificar por SNS y esperar con `waitForTaskToken`. La notificación indica cuándo solo hay una copia y cuándo los archivos no se pueden restaurar | `approval` |
| 7. Registrar la aprobación | Solo con `dryRun=false`. Rechazar cuando quien aprueba es quien inició la ejecución. En caso contrario, pasar cada archivo de la lista de `VERIFIED` a `APPROVED` en el libro de registro y escribir `manifests/<runId>-approval.json` | `approval` |
| 8. Borrar | Solo los archivos que el libro de registro muestra como `APPROVED`. Comprobar ETag y tamaño por archivo; `DeleteObject` si no han cambiado y, si no, mantener como `CHANGED` | `delete` |
| 9. Registrar | `manifests/<runId>-result.json` y métricas EMF (recuentos, bytes, exclusiones). `COMPLETED_WITH_ERRORS` cuando quedan elementos `DELETING` o `APPROVED` | `summarize` |
Con `dryRun=true` la ejecución llega igualmente hasta el paso 6. Se realizan las copias y se factura el almacenamiento de la clase de archivo (con una duración mínima de almacenamiento). Para probar, use un `maxFiles` pequeño. No se borra nada.
Los estados del libro de registro avanzan en el orden `SELECTED`, `RECORDED`, `COPIED`, `VERIFIED`, `APPROVED`, `DELETING`, `DELETED`, `RESTORED`, `RESTORE_VERIFIED`, con las salidas laterales `CHANGED`, `MISMATCH`, `FAILED`, `SKIPPED_TOO_LARGE`, `RESTORE_MISMATCH` y `RESTORED_IN_BUCKET`. Solo se pueden borrar los archivos `APPROVED` (y, cuando se exige una segunda copia, aquellos cuya segunda copia también está verificada).

Un `runId` que ya se usó es un error de entrada. Para continuar una ejecución interrumpida, indique el mismo `runId` con `"resume": true` (véase «Recuperación tras un borrado interrumpido» más abajo). La clave de archivo lleva el `runId`, de modo que una ejecución de prueba y una real, o un nuevo archivado tras una reescritura, no se sobrescriben entre sí. Sin control de versiones, una sobrescritura borra el objeto anterior, lo que puede suponer un cargo por borrado anticipado en las clases con duración mínima de almacenamiento.

Lo que la selección deja fuera:

| Condición | Valor por defecto | Motivo |
|---|---|---|
| Más de 50 GiB | Se deja fuera y se registra como `SKIPPED_TOO_LARGE` en el libro de registro. `allowOversize: true` los incluye | La página oficial ([Access point compatibility](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/access-points-for-fsxn-object-api-support.html), leída el 2026-11-26) dice "Maximum object size is 50 GiB for uploads, but you can download objects larger than that". Una restauración escribe a través del Access Point, por lo que un archivo mayor no se copia allí. Se solicita la restauración de S3 Glacier, el libro de registro anota `RESTORED_IN_BUCKET` y el operador descarga el archivo desde la clave del bucket [E-021] |
| Menos de `MinFileSizeBytes` | 131.072 bytes (128 KiB). El `minSizeBytes` de la entrada lo cambia | Según [Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare) (leída el 2026-11-26), Standard-IA y Glacier Instant Retrieval facturan al menos 128 KB por objeto, y Glacier Flexible Retrieval y Deep Archive añaden 40 KB de metadatos por objeto (32 KB a la tarifa de esa clase y 8 KB a la tarifa de Standard). En archivos pequeños eso supera a los propios datos |
| `ExcludePatterns` (globs), `ExcludePrefixes` | `ExcludePatterns`: la lista siguiente; `ExcludePrefixes`: vacío | Los valores de la pila siempre se aplican; `excludePatterns` y `excludePrefixes` de la entrada solo pueden añadir. Ponga aquí los prefijos con retención legal |

Excluya siempre los archivos de datos de tablas Iceberg, Delta o Hive, los archivos de una base de datos en ejecución y las imágenes de disco de máquinas virtuales (`*.vmdk`, `*.vhd`, `*.qcow2` y similares). El patrón mueve los archivos uno a uno y no sabe nada de los metadatos de las tablas ni del proceso que mantiene abierto un archivo. Ordene una tabla con las funciones propias de la tabla (desasociar particiones, expirar instantáneas) y tome como destino solo las rutas que queden después. Si algo está bajo retención legal lo decide su equipo jurídico; el patrón no lo decide.
El valor por defecto de `ExcludePatterns` es un punto de partida, no una lista completa; nombra tipos de archivo que suelen causar daño real. Las imágenes de disco de máquinas virtuales (`*.vmdk`, `*.vhd`, `*.vhdx`, `*.vdi`, `*.qcow2`) se escriben de forma continua mientras la máquina está abierta, así que una copia archivo a archivo es una copia rota. Los archivos de datos y de registro de bases de datos (`*.mdf`, `*.ndf`, `*.ldf` de SQL Server; `*.ibd` de MySQL InnoDB; `*.dbf` de Oracle) los mantiene abiertos y los escribe la base de datos. Los directorios de metadatos de los formatos de tabla (`_delta_log/` de Delta, `.hoodie/` de Hudi, `metadata/` de Iceberg) enumeran los archivos de datos; mover solo los archivos de datos rompe la tabla. La comparación distingue mayúsculas de minúsculas (`*.VMDK` no coincide). También se excluye un directorio llamado `metadata/` que no sea una tabla Iceberg. Los archivos de datos de tablas como `*.parquet` no están en el valor por defecto; añada los patrones que encajen con su volumen. Deje el parámetro vacío solo si el volumen no contiene nada de esto.
### Restauración
La entrada es `runId` y exactamente uno de `keys` o `prefix`. `tier` (`Bulk` por defecto) y `days` (7 por defecto) son opcionales.
1. Seleccionar en el libro de registro los archivos `DELETED`. También se seleccionan los archivos `DELETING` y `CHANGED` cuando el bucket de archivo conserva su copia (así se pueden restaurar los elementos que dejó un borrado interrumpido)
2. Si el Access Point ya tiene la misma clave, dejarla como `EXISTS` y no sobrescribir
3. Solicitar `RestoreObject` para los objetos de S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive (no es necesario para S3 Glacier Instant Retrieval)
4. La espera se hace por sondeo (cada `RestorePollMinutes` se lee el encabezado `Restore` de `HeadObject`, y se abandona tras `RestoreMaxWaitHours`). No se usa el evento `Object Restore Completed` de EventBridge; las notificaciones de EventBridge del bucket están activadas, por lo que se puede cambiar más adelante
5. `CopyObject` del bucket de vuelta al Access Point (Fargate por encima de 5 GiB). El libro de registro pasa a `RESTORED`
6. Leer el archivo restaurado a través del Access Point, calcular su hash y compararlo con el SHA-256, el CRC64NVME y el tamaño del libro de registro (Fargate por encima de 5 GiB). Si coincide, `RESTORE_VERIFIED`; si difiere, `RESTORE_MISMATCH`
7. Escribir el script para reaplicar atributos `manifests/<runId>-reapply.sh`, solo para los archivos `RESTORE_VERIFIED`

Para un archivo de más de 50 GiB (el límite de subida del Access Point), el patrón solicita la restauración de S3 Glacier y, cuando termina, no copia el archivo al Access Point. El libro de registro pasa a `RESTORED_IN_BUCKET`, con el motivo en `restoreNote`. El archivo restaurado está en el bucket de archivo, en su `archiveKey`; descárguelo con `aws s3 cp s3://<bucket de archivo>/<archiveKey> <destino>` (la copia temporal caduca tras el número de días indicado en `days`). En el resultado del último paso (`reapply`), `outcome` es `COMPLETED_WITH_ERRORS` si hay algún archivo `RESTORE_MISMATCH`, algún archivo que sigue `RESTORED` sin verificar, algún archivo que falló o superó el límite de espera (`failed`) o algún archivo restaurado solo en el bucket (`restoredInBucketOnly`: bucket, `archiveKey`, `s3Uri`); si no, es `COMPLETED`. Se comprobó una vez en AWS (2026-12-06, ap-northeast-1, un archivo de 51 GiB, `Standard`). Una restauración del objeto ya restaurado terminó en menos de un minuto con `RESTORED_IN_BUCKET`, y el resultado fue `COMPLETED_WITH_ERRORS` con el URI de S3 en `restoredInBucketOnly`. Copiar ese objeto con `aws s3 cp` al volumen montado por NFS tardó 420 segundos y su SHA-256 coincidió con el del archivo original.

Los archivos restaurados tenían propietario 0:1, modo 644 y, como mtime, la hora de la restauración (comprobado en el entorno anterior). `CopyObject` no restaura los valores originales.
Un archivo `RESTORE_MISMATCH` no se selecciona por defecto para la restauración: su copia en el Access Point no coincidía con el libro de registro, y seleccionarla la dejaría como `EXISTS`. Para repetirla, añada `"retryMismatched": true` (booleano JSON) a la entrada de restauración. Solo entonces se seleccionan los elementos que el libro de registro de ese `runId` muestra ahora como `RESTORE_MISMATCH`, y la copia discordante del Access Point se sobrescribe con la del bucket. Los elementos de cualquier otro estado nunca sobrescriben un archivo existente, con o sin la opción. Tras la sobrescritura, la misma relectura termina en `RESTORE_VERIFIED` o `RESTORE_MISMATCH`.

Esperas de restauración por nivel (S3 Glacier Flexible Retrieval, 2 archivos de 256 KiB por ejecución, `MapConcurrency=1`): con `Standard`, el primer archivo se restauró 3 h 10 min después de la solicitud y el segundo a las 6 h 17 min. Con `Bulk`, el primer archivo se restauró 5 h 28 min después de la solicitud y el segundo 10 h 54 min después. La máquina de estados de restauración solicita y espera la restauración de cada archivo dentro del Map con `MaxConcurrency` = `MapConcurrency`. Con el valor predeterminado 1, la solicitud del segundo archivo se envía solo cuando el primero está restaurado, por lo que una ejecución de N archivos tarda unas N veces el tiempo de restauración. Mientras esto no cambie, sube `MapConcurrency` para restaurar niveles lentos. El valor también fija la concurrencia de la copia al archivar. Para un archivo de 51 GiB (54 760 833 024 B), una restauración `Standard` (`GLACIER`) quedó lista unas 3 h 5 min después de la solicitud (una vez). Con dos archivos de 256 KiB en S3 Glacier Deep Archive restaurados con `Standard` y `MapConcurrency=4` (una vez), el primer archivo se restauró unas 8 h 21 min después de la solicitud y el segundo 5 minutos más tarde (el intervalo de sondeo `RestorePollMinutes=5`); ambos quedaron en `RESTORE_VERIFIED`. Con `MapConcurrency` 4 las dos solicitudes de restauración se enviaron al inicio, así que los archivos no esperaron uno al otro.
### Ingesta

![Diagrama. AWS Step Functions solicita una aprobación. Los objetos del bucket de S3 de origen se restauran si están en S3 Glacier, se copian mediante S3 Access Points al volumen y se vuelven a leer. Una clave existente no se sobrescribe.](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/ingest-from-bucket-en@2x.png)

[Versión oscura](https://raw.githubusercontent.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/f33cd7bcc1e8579e376de6ff3fd0d7ea045e1050/docs/_assets/images/png/ingest-from-bucket-en-dark@2x.png)

La ingesta copia al volumen de FSx for ONTAP, a través del Access Point, objetos que ya están en un bucket de uso general. Va en sentido contrario al archivado y no borra nada: ni los objetos del bucket de origen ni los archivos del Access Point. Los objetos se eligen a partir del listado del bucket de origen (`prefix`) o de las claves indicadas (`keys`), no a partir del registro. Es una máquina de estados distinta del archivado y de la restauración (salida de la pila `IngestStateMachineArn`) y solo se crea cuando el parámetro `IngestSourceBucketName` nombra el bucket de origen en el despliegue. La entrada `sourceBucket` debe ser igual a ese bucket, e IAM se limita a su lectura. El bucket de archivado no puede ser un origen.

| Entrada | Obligatoria | Valor por defecto | Significado |
|---|---|---|---|
| `runId` | sí | | Clave de partición del registro. Un `runId` ya usado es un error de entrada |
| `sourceBucket` | sí | | El bucket nombrado en `IngestSourceBucketName` |
| `prefix` o `keys` | exactamente uno | | Prefijo para listar el bucket de origen, o una matriz de claves. Se omiten las claves que terminan en `/` (marcadores de carpeta) |
| `targetPrefix` | no | vacío | Destino en el Access Point. La clave es `<targetPrefix><clave de origen>` (`prefix` no se elimina) |
| `tier`, `days` | no | `Bulk`, 7 | Restauración de objetos S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive. Igual que en la restauración |
| `requireApproval` | no | `true` | Un booleano JSON. La cadena `"false"` es un error de entrada |
| `requestedBy` | con aprobación y `RequireSeparateApprover=true` | | ARN del principal que inicia la ejecución (declarado) |
| `maxFiles` | no | 100 | Límite de una ejecución. Como máximo 1.000 |

El valor por defecto de `requireApproval` es `true`. Si se omite, la ejecución escribe el listado en `manifests/<runId>.json`, espera a que una persona lo apruebe y no copia nada antes. Para omitir la aprobación, pase `"requireApproval": false` como booleano JSON.

1. Listar el bucket de origen (`HeadObject` para `keys`) y registrar en el registro, por objeto, el tamaño, el ETag, la clase de almacenamiento, la suma de comprobación del objeto completo y los metadatos `file-owner`, `file-group`, `file-permissions` y `file-mtime`, con el estado `INGEST_LISTED`. El elemento lleva `direction: INGEST`
2. Con `requireApproval: true`, pedir la aprobación con la misma función `approval`, el mismo token de tarea, la misma notificación SNS, `ApprovalValidityHours` y `ApprovalSigning` que el archivado. Una aprobación del principal que inició la ejecución da `APPROVAL_REFUSED`. Los elementos aprobados pasan a `INGEST_APPROVED`; un rechazo y una caducidad terminan en `REJECTED_OR_TIMED_OUT`. Ninguno copia nada. Con `false`, la ejecución pasa al paso 3 sin esperar
3. Por objeto, con aprobación, comprobar que esta ejecución estableció `INGEST_APPROVED` y que la aprobación está dentro de su ventana de validez. Si el Access Point ya tiene la clave, registrar `EXISTS` y no sobrescribir
4. Para los objetos S3 Glacier Flexible Retrieval y S3 Glacier Deep Archive, solicitar `RestoreObject` y comprobar su finalización cada `RestorePollMinutes`, como hace la restauración
5. Un objeto de más de 50 GiB no se copia al Access Point; el registro recibe `RESTORED_IN_BUCKET` (con `restoreNote` y `s3Uri`). Cópielo desde el bucket con `aws s3 cp s3://<bucket de origen>/<clave> <ruta de montaje NFS>`
6. Si el objeto de origen lleva una suma de comprobación del objeto completo (CRC64NVME, o el SHA-256 de una subida de una sola parte), ese valor es el esperado. Si no (un SHA-256 multiparte combina valores de las partes y no es comparable con el SHA-256 del archivo), la función `ingest` lee el origen antes de la copia y calcula SHA-256 y CRC64NVME
7. Copiar al Access Point con `CopyObject`. El ETag del listado se pasa como `CopySourceIfMatch`, de modo que un origen modificado tras el listado hace fallar la copia. Los objetos de más de 5 GiB usan la copia multiparte de Fargate. El registro pasa a `INGESTED`
8. Releer el archivo a través del Access Point, calcular SHA-256 y CRC64NVME y compararlos, junto con el tamaño, con los valores esperados. Una coincidencia es `INGEST_VERIFIED`; una diferencia, `INGEST_MISMATCH`. Los objetos de más de 5 GiB los relee Fargate

Al final, la ejecución escribe `manifests/<runId>-result.json`, emite métricas EMF (`IngestVerified`, `IngestMismatch`, `IngestExists`, `IngestBytesCopied`), envía una notificación y borra un token de tarea que siga almacenado. El `outcome` es `COMPLETED` cuando todos los objetos son `INGEST_VERIFIED` o `EXISTS`, y `COMPLETED_WITH_ERRORS` si queda cualquier otra cosa. Un archivo en `INGEST_MISMATCH` permanece en el Access Point. Este sentido no borra nada: decida según el resultado si lo retira.

Los elementos de ingesta no se mezclan con los de archivado. Un elemento lleva `direction: INGEST`, sus nombres de estado (`INGEST_LISTED`, `INGEST_APPROVED`, `INGESTED`, `INGEST_VERIFIED`, `INGEST_MISMATCH`, `EXISTS`) no coinciden con los del archivado y nunca pasa a `APPROVED`, por lo que la función `delete` no puede seleccionarlo. Como segunda protección, la función `delete` rechaza con `NOT_APPROVED` un elemento cuyo `direction` es `INGEST`, y la selección de la restauración también lo deja fuera.

Si un objeto de origen lleva metadatos POSIX (`file-owner`, `file-group`, `file-permissions`, `file-mtime`, con el formato de las guías de [Amazon S3 Files](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-posix-permissions.html) y de [FSx for Lustre](https://docs.aws.amazon.com/fsx/latest/LustreGuide/posix-metadata-support.html)), la ejecución escribe `manifests/<runId>-reapply.sh`, con la misma forma que en la restauración, para los archivos `INGEST_VERIFIED`. Úselo como se describe en «Reaplicación de atributos». Del modo solo se usan los nueve bits inferiores; setuid y bits similares no se trasladan. Sin metadatos, el propietario es el usuario del sistema de archivos del Access Point (0:1, modo 644 y la hora de la copia como mtime en este entorno).

```bash
aws stepfunctions start-execution --state-machine-arn <IngestStateMachineArn> \
  --input '{"runId": "ingest-001", "sourceBucket": "<IngestSourceBucketName>", "prefix": "incoming/", "targetPrefix": "imported/", "requestedBy": "<your IAM principal ARN>"}'
```
### Resultados de la ingesta
Entorno: 2026-12-07 (UTC), ap-northeast-1, `SINGLE_AZ_1` de primera generación (128 MBps), ONTAP 9.19.1P4D1, un volumen de estilo UNIX creado para esta verificación (usuario del Access Point UNIX root), `ApprovalSigning=true`, `ApprovalTimeoutHours=1`, `RestorePollMinutes=1`, `MapConcurrency=1`. Fargate fue arm64 con 2 vCPU y 8 GiB. Cada caso se ejecutó una vez. Las duraciones son las horas del historial de ejecución de Step Functions.

| Caso | Resultado | Duración |
|---|---|---|
| `requireApproval: false`, S3 Standard de 64 B y 1 MiB | Ambos `INGEST_VERIFIED`. El valor esperado fue el CRC64NVME del origen. El SHA-256 leído por NFS coincide con el del archivo de origen | 9,3 s la ejecución (1,9 s y 2,4 s por archivo) |
| Los mismos dos objetos con `requireApproval` omitido (`true` por defecto) | Durante la espera, el destino en el Access Point tenía 0 objetos y el registro decía `INGEST_LISTED`. Aprobado 27 s después del inicio; ambos `INGEST_VERIFIED` | 38,1 s la ejecución (2,2 s para registrar la aprobación, 7,4 s para copia y comprobación) |
| Rechazo (`send-task-failure`) | `REJECTED_OR_TIMED_OUT`. 0 objetos en el Access Point; el registro siguió en `INGEST_LISTED` | 0,7 s desde el rechazo hasta el final |
| Aprobación por el principal declarado como iniciador | `APPROVAL_REFUSED`. 0 objetos en el Access Point; el registro siguió en `INGEST_LISTED` | 1,7 s desde la aprobación hasta el final |
| Caducidad de la aprobación (`ApprovalTimeoutHours=1`) | La espera de la aprobación terminó con `States.Timeout` 1 h 0 min 0 s después de la solicitud, y luego `REJECTED_OR_TIMED_OUT`. 0 objetos en el Access Point; el registro siguió en `INGEST_LISTED`. El parámetro del token de tarea ya no existía | 1,6 s desde la caducidad hasta el final (3.602,5 s la ejecución) |
| S3 Glacier Flexible Retrieval de 256 KiB, `tier: Expedited` | Se aceptó `Expedited`, así que no hizo falta pasar a `Standard`. La restauración se solicitó 0,8 s después del inicio. La primera comprobación (61 s, intervalo de un minuto) la encontró sin terminar, la segunda (122 s) terminada, y el objeto acabó en `INGEST_VERIFIED` | 128,2 s la ejecución |
| El Access Point ya tiene la clave (64 B allí, 128 B en el origen) | `EXISTS`. El archivo del Access Point siguió en 64 B. El resultado fue `COMPLETED` | 5,0 s la ejecución |
| Con metadatos POSIX (`file-owner` 1234, `file-group` 5678, `file-permissions` 0100640, `file-mtime` 2020-01-02 03:04:05 UTC) | `INGEST_VERIFIED` y un `reapply.sh`. Justo tras la copia, NFS mostraba 0:1 y modo 644. Tras ejecutar `reapply.sh` como root: 1234:5678, modo 640, mtime 2020-01-02 03:04:05 UTC; el SHA-256 no cambió | 5,9 s la ejecución |
| 10 MiB guardados con SHA-256 multiparte (no utilizable como valor del objeto completo) | Antes de la copia, la función `ingest` leyó el origen y calculó SHA-256 y CRC64NVME (0,6 s). `INGEST_VERIFIED`. El SHA-256 por NFS coincide con el del origen | 6,3 s la ejecución |
| 54.525.952.000 B (unos 50,8 GiB, S3 Standard) | `RESTORED_IN_BUCKET`. 0 objetos en el Access Point. El `s3Uri` está en el resultado y el `outcome` es `COMPLETED_WITH_ERRORS` | 5,1 s la ejecución |
| 5.452.595.200 B (unos 5,08 GiB, S3 Standard, Fargate) | Fargate hizo la copia y la relectura. `INGEST_VERIFIED`. El SHA-256 por NFS coincide con el del origen. Propietario 0:1, modo 644 | 257,8 s la ejecución (tarea de copia 150 s, tarea de relectura 102 s) |

En esta verificación, cada objeto nuevo puesto en S3 con `PutObject` llevaba un CRC64NVME aunque no se hubiera pedido ninguna suma de comprobación (`ChecksumType` de `HeadObject` era `FULL_OBJECT`). Por eso, el camino que lee el origen y calcula el valor antes de la copia solo se ejecutó para un objeto, el del SHA-256 multiparte.
### Recuperación tras un borrado interrumpido
Una función Lambda que se detiene a mitad de un borrado o agota los reintentos puede dejar elementos como `DELETING` o `APPROVED` en el libro de registro. El resultado lo muestra como `COMPLETED_WITH_ERRORS`, `stuckDeleting` y `notDeleted`, y se activa `FilesStuckDeletingAlarm`. Al iniciar la máquina de estados de archivo con el mismo `runId` y `"resume": true`, se ejecuta `reconcile`, que resuelve los elementos como se indica abajo y después pide una nueva aprobación para los archivos que quedan.
| Libro de registro | Access Point | Resultado |
|---|---|---|
| `DELETING` | Sin archivo | `DELETED` (el borrado se había realizado; `reconciled: true`) |
| `DELETING`, `APPROVED` | Archivo presente, ETag y tamaño iguales a los del libro de registro | De vuelta a `VERIFIED`; para borrar hace falta una nueva aprobación |
| `DELETING`, `APPROVED` | Archivo presente, distinto del libro de registro | `CHANGED` |
| Cualquiera | La ejecución que tiene el elemento sigue en curso | No se toca |
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"runId": "<runId>", "olderThanDays": 0, "resume": true, "dryRun": false, "requestedBy": "<your IAM principal ARN>"}'
```
Cuando hay que recuperar un elemento que quedó como `DELETING`, la máquina de estados de restauración lo restaura desde la copia del bucket de archivo.
## Aprobación
La notificación no contiene el token de la tarea. El token está en un SecureString de AWS Systems Manager Parameter Store (`/<stack>/approvals/<runId>`). Quien aprueba es alguien con permiso para leer ese parámetro y para llamar a `states:SendTaskSuccess`.
```bash
TOKEN=$(aws ssm get-parameter --name /<stack>/approvals/<runId> --with-decryption --query Parameter.Value --output text)
aws stepfunctions send-task-success --task-token "$TOKEN" \
  --task-output "{\"approved\": true, \"approver\": \"$(aws sts get-caller-identity --query Arn --output text)\"}"
# Reject:
aws stepfunctions send-task-failure --task-token "$TOKEN" --error Rejected --cause "<reason>"
```
Tras la aprobación, la función `approval` compara `approver` con el `requestedBy` de la entrada de inicio (`RequireSeparateApprover=true`, valor por defecto). Si es la misma entidad principal, la ejecución termina como `APPROVAL_REFUSED` sin marcar nada como `APPROVED`. El ARN de un rol y el ARN de una sesión de ese rol cuentan como la misma entidad principal. En caso contrario, cada archivo de la lista pasa a `APPROVED` en el libro de registro con `approvedBy`, `approvedAt` y el ARN de la ejecución. La función `delete` borra solo los archivos con este registro; invocarla directamente no borra nada que carezca de él.

`approver` y `requestedBy` son valores que declaran quienes llaman. El `deletedBy` del libro de registro se toma de su `approvedBy`. Las entidades principales que realmente iniciaron y aprobaron figuran en los eventos `StartExecution` y `SendTaskSuccess` de CloudTrail. Para garantizar la separación de funciones por entidad principal, separe en IAM los roles que inician y los que aprueban. La comparación entre quien inicia y quien aprueba compara dos valores declarados. No obliga a que haya aprobado otra entidad principal, y este documento no afirma que lo haga. El control posterior es el `userIdentity` de CloudTrail: contraste las entidades principales que ejecutaron `StartExecution` y `SendTaskSuccess`.
### Validez de la aprobación y token de la tarea
La función `delete` solo borra los elementos cuyo estado en el libro de registro es `APPROVED`, cuyo `approvalExecutionArn` es el de la ejecución actual y cuyo `approvedAt` no supera `ApprovalValidityHours` (24 horas por defecto). Si se detiene una ejecución tras la aprobación, los elementos `APPROVED` permanecen, pero no coinciden con el `claim` de otra ejecución: llamar directamente a la función `delete` devuelve `NOT_APPROVED`. Una aprobación más antigua que la ventana se rechaza igual. `reconcile` devuelve los elementos restantes a `VERIFIED`. Un `claim` que sea el ARN de la propia ejecución detenida (el libro de registro lo muestra) también se rechaza, salvo que esa ejecución esté `RUNNING`. La llamada también se rechaza cuando no se puede leer el estado de la ejecución.

El token de la tarea se borra cuando se acepta la aprobación (función `approval`), cuando se rechaza la aprobación de la misma entidad principal que inició la ejecución, y tras un rechazo, un tiempo de espera agotado o una ejecución fallida (`summarize`). Un token que dejó una ejecución que no llegó a `summarize` lo borra `watchdog` cuando supera el tiempo de espera de la aprobación más una hora. El token se cifra con la clave KMS administrada por el cliente de la pila (salida `ApprovalTokenKeyArn`), de modo que leerlo exige `ssm:GetParameter` y `kms:Decrypt` sobre esa clave.

Ejemplo de política IAM para el rol aprobador. IAM no permite limitar `states:SendTaskSuccess` y `states:SendTaskFailure` a un recurso ([referencia de autorización de Step Functions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsstepfunctions.html), consultada el 2026-11-26) [E-024], así que no se pueden restringir a las ejecuciones de esta máquina de estados. Quien tiene el token puede responder a esa ejecución, de modo que lo que se puede acotar es el camino hacia el token. No conceda `StartExecution` a este rol.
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
## Detección de manipulación de los registros de aprobación
El ledger y los manifiestos son datos sin protección propia: una entidad que pueda escribir en la tabla o en el bucket puede cambiar quién aprobó una ejecución o qué suma de comprobación tiene un archivo, y la función `delete` actuaría según el cambio. Con `ApprovalSigning=true` (valor predeterminado), cada aprobación aceptada se firma con una clave asimétrica de AWS KMS y se encadena con la firma anterior, y `delete` verifica la firma antes de borrar. El diseño amplía dos mecanismos publicados: la [validación de integridad de los archivos de registro de CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) firma un archivo de resumen por hora cuya firma cubre la firma del resumen anterior ([validación personalizada](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-custom-validation.html)), y en la [firma asimétrica de AWS KMS](https://aws.amazon.com/blogs/security/digital-signing-asymmetric-keys-aws-kms/) la política de la clave decide quién puede firmar y cada llamada a [Verify](https://docs.aws.amazon.com/kms/latest/APIReference/API_Verify.html) queda registrada en CloudTrail. Detecta un cambio; no lo impide, y el patrón no usa S3 Object Lock ni ningún otro ajuste de retención.
### Qué se firma, quién firma y quién verifica
Cuando la función `approval` acepta una aprobación (después de comprobar al aprobador y antes de que ningún elemento pase a `APPROVED`), construye una carga JSON canónica (claves ordenadas, sin espacios, UTF-8, sin números de coma flotante) y firma su SHA-256 con la clave de la pila (`ECC_NIST_P256`, `ECDSA_SHA_256`). La carga contiene `version`, `runId`, `executionArn`, `approver`, `requestedBy`, `approvedAt` (el mismo valor que se escribe en el ledger), `manifestKey`, `manifestSha256` (SHA-256 del objeto de manifiesto tal como está almacenado), `items` (key, size, ETag, sha256 y crc64nvme tal como los tiene el ledger, ordenados por key) y `prevSignature`. El registro `manifests/<runId>-approval-signed.json` contiene la carga, `payloadSha256`, la `signature` en base64, `keyId` y `signingAlgorithm`. Cada elemento aprobado del ledger recibe `approvalSigKey` y `approvalPayloadSha256`.
`prevSignature` es la firma de la cabecera de la cadena, el elemento `#CHAIN`/`head` del ledger. La cabecera avanza con una escritura condicional que exige la firma anterior, de modo que dos aprobaciones simultáneas no pueden continuar el mismo predecesor; la que pierde lee la nueva cabecera y firma de nuevo, hasta 10 veces, y después la aprobación falla y nada pasa a `APPROVED`. Un reintento de la misma aprobación (Step Functions reintenta la tarea) reutiliza el registro que escribió el primer intento. Se rechaza un `runId` que ya tenga un registro de otra ejecución o de otro aprobador.
| Operación | Quién | Cómo se aplica |
|---|---|---|
| `kms:Sign` | Solo el rol de la función `approval` | Política de la clave. La instrucción de la raíz de la cuenta enumera solo acciones administrativas y no `kms:Sign`, por lo que una política de IAM no puede conceder la firma a nadie más |
| `kms:Verify`, `kms:GetPublicKey` | El rol de la función `delete` y, si se indica, `AuditPrincipalArn` | Política de la clave y los mismos permisos en las políticas de IAM de los roles |
| Administración de la clave | La raíz de la cuenta (cambios en la política de la clave, programar su eliminación) | CloudTrail registra `PutKeyPolicy` y `ScheduleKeyDeletion` |
Antes de `DeleteObject` (después de las comprobaciones de claim y de vigencia), la función `delete` lee el registro que nombra el elemento, recalcula el resumen a partir de `payload`, llama a `kms:Verify` con el identificador de clave de la pila (no con el `keyId` del archivo, que se puede editar) y compara el elemento del ledger con el elemento firmado: `approvedBy`, `approvedAt`, el ARN de la ejecución, `requestedBy`, tamaño, ETag y suma de comprobación. Un registro ausente, un `kms:Verify` fallido o inalcanzable, o cualquier diferencia devuelve `NOT_APPROVED` con el estado `approval signature invalid`, y no se borra nada. Con `ApprovalSigning=false` no se crea ninguna clave y ambas funciones se comportan como antes.
Coste: una clave asimétrica de KMS, una solicitud `Sign` por aprobación y una solicitud `Verify` por cada archivo que se pide borrar a `delete` (el registro verificado se guarda en caché dentro de una invocación, y cada invocación trata un archivo). Aquí no se da ningún precio; tómelo de la [página de precios de AWS KMS](https://aws.amazon.com/kms/pricing/) para su región y fecha. Lo comprobado en AWS figura en [Resultados en AWS](#resultados-en-aws).
### Ejecución de la herramienta de auditoría
`tools/verify_approval_chain.py` lista todos los `*-approval-signed.json`, los ordena por `approvedAt`, verifica cada firma, comprueba que cada `prevSignature` es igual a la firma del registro anterior y que la última firma es igual a la cabecera de la cadena en el ledger, y recalcula `manifestSha256` a partir del manifiesto almacenado ahora. Imprime una línea `OK` o `BREAK` por registro y termina con código 1 si hay alguna ruptura. Necesita `s3:GetObject` y `s3:ListBucket` en el bucket de archivo, `dynamodb:GetItem` en el ledger y `kms:Verify` (con `--offline-public-key` no hace falta).
```bash
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --key-id alias/<stack>-approval-signing
# without a kms:Verify call, from the public key:
aws kms get-public-key --key-id alias/<stack>-approval-signing --query PublicKey --output text > approval-key.b64
python3 tools/verify_approval_chain.py \
  --bucket <ArchiveBucketName> --table <LedgerTableName> --offline-public-key approval-key.b64
```
### Conciliación con CloudTrail
La firma cubre el ledger y el manifiesto, no a las personas. Estas comprobaciones enlazan los registros con lo que vio CloudTrail:
1. Use un trail que registre el evento de administración `SendTaskSuccess` y los eventos de datos de S3 del Access Point, con la validación de integridad de los archivos de registro habilitada.
2. Ejecute periódicamente `aws cloudtrail validate-logs --trail-arn <trail> --start-time <t>`.
3. Compare `approvedBy` del ledger con la `userIdentity` del evento `SendTaskSuccess` de la misma ejecución.
4. Compare el número de elementos `DELETED` con los eventos `DeleteObject` del rol de la función `delete`, y los eventos `kms:Sign` del rol de la función `approval` con el número de registros firmados.
### Lo que no se detecta
- Una entidad que pueda asumir el rol de la función `approval` puede llamar a `kms:Sign` y firmar un registro nuevo y válido.
- Si se elimina toda la cuenta, desaparecen juntos los registros, el ledger y la clave.
- Un cambio se encuentra en la siguiente llamada a `delete` para ese archivo o en la siguiente auditoría, no en el momento en que ocurre.
- `approver` y `requestedBy` son valores declarados por quien llama; la firma los fija, pero no los demuestra.
- Si se elimina el elemento de cabecera de la cadena del libro de registro, la siguiente aprobación se acepta y sus archivos se borran, porque la función `delete` no comprueba que la cadena sea continua. Ese registro tiene un `prevSignature` vacío y solo la herramienta de auditoría informa de `BREAK`
### Resultados en AWS
Entorno: ap-northeast-1, 2026-11-29, una pila con `ApprovalSigning=true`, ejecuciones de 2 o 3 archivos de 256 KiB cada uno, clase de archivo S3 Glacier Flexible Retrieval, FSx for ONTAP S3 Access Points sobre un volumen NFS. En los casos rechazados se invocó la función `delete` directamente mientras la ejecución que aprobó seguía en marcha.
| Comprobación | Resultado |
|---|---|
| Ejecución normal | Se escribió el registro firmado. `aws kms verify --message-type DIGEST` sobre su `payloadSha256` devolvió `SignatureValid: true`; un resumen todo a ceros devolvió `KMSInvalidSignatureException` |
| `approvedBy` del libro de registro cambiado tras la aprobación | `NOT_APPROVED` (`approval signature invalid`); el archivo siguió en el volumen |
| Tamaño de un elemento del registro firmado aumentado en 1 | Mismo rechazo; el archivo siguió |
| Registro firmado borrado | Mismo rechazo. Tras reponer el registro, se borró el mismo archivo |
| Herramienta de auditoría, `--key-id` y `--offline-public-key` | `OK` para una cadena de 6 registros. Con el registro central editado: `BREAK` (`payloadSha256 does not match the payload`) y código de salida 1; los vecinos `OK` |
| CloudTrail | 6 eventos `SendTaskSuccess`, todos del aprobador, coincidentes con `approvedBy`. 6 eventos `kms:Sign` del rol de la función `approval` para 6 registros firmados. 8 eventos de datos `DeleteObject` del rol de la función `delete` para los 8 elementos `DELETED`, ninguno para los archivos rechazados. `validate-logs` dio por válidos los archivos de resumen y de registro del registro de seguimiento de eventos de datos |
| Registro firmado de una ejecución sustituido por una copia del registro válido de otra ejecución | La herramienta de auditoría informó de `BREAK` (`prevSignature` no es la firma del registro anterior; la cabecera de la cadena difiere) y código de salida 1. Al restaurar la versión anterior del objeto volvió a `OK` |
| Elemento de cabecera de la cadena del libro de registro eliminado | La herramienta de auditoría informó de `BREAK` (no hay elemento de cabecera de la cadena) y código de salida 1 |
| Siguiente aprobación tras esa eliminación | Se aceptó y sus archivos se borraron (la función `delete` no comprueba la continuidad de la cadena). El registro tenía un `prevSignature` vacío y la herramienta de auditoría informó de `BREAK` para él |
Los eventos `kms:Sign` y `SendTaskSuccess` se leyeron del historial de eventos de CloudTrail, porque el registro de seguimiento de eventos de administración de esa cuenta tenía desactivada la validación de integridad de archivos de registro. El paso 1 de la conciliación la necesita activada.
Cubierto solo por las pruebas unitarias (moto): cambios de `approvedAt`, tamaño, ETag o suma de comprobación en el libro de registro, una firma hecha con otra clave, `kms:Verify` con fallo o inaccesible, `ApprovalSigning=false`, aprobaciones simultáneas y un registro central o último eliminado. Sin probar: la limitación de `kms:Verify` y ejecuciones de más de 3 archivos. Las tres últimas filas de la tabla anterior se comprobaron del 2026-11-29 al 2026-11-30 (UTC) en el mismo entorno.
## Reaplicación de atributos
Al final de una restauración se escribe `manifests/<runId>-reapply.sh`. Ejecútelo como root en un host que monte el volumen por NFS.
```bash
MOUNT_ROOT=/mnt/<volume> sh reapply.sh
```
El script contiene solo `chown`, `chmod` y `touch -d`. Los valores del libro de registro se comprueban con formatos estrictos, y cada clave se convierte en una sola palabra de shell mediante comillas. Un valor que no coincide pasa a ser un comentario y no se ejecuta. No se ha verificado si la API REST de ONTAP puede establecer propietario, grupo, modo y hora de modificación, por lo que esa vía no está implementada.
## Despliegue
### Requisitos previos
- El alias y el ARN del Access Point (IAM necesita ambas formas; una política solo con el alias puede desplegarse y, aun así, ser denegada en tiempo de ejecución)
- Una política del Access Point. Esta pila no crea el Access Point (recibe uno existente como parámetro) ni gestiona su política, así que adjúntela después del despliegue como se muestra abajo. Aun sin ella, en la misma cuenta funcionó solo con los roles de IAM de la pila (véase «Comportamientos confirmados en las ejecuciones de extremo a extremo»). La política es una restricción adicional; adjúntela para aplicar el mínimo privilegio
- Un nombre para el bucket de archivo (la pila lo crea con `DeletionPolicy: Retain`, Block Public Access, SSE-S3 por defecto, KMS opcional, notificaciones de EventBridge habilitadas y TLS obligatorio)
- Solo para `selection=ATIME` y la captura de atributos: una VPC, subredes, un secreto con las credenciales de ONTAP, el punto de enlace de administración, el UUID del volumen y `OntapVerifySsl`. El certificado del punto de enlace de administración de FSx for ONTAP no está firmado por una CA pública, por lo que el valor por defecto es `false` (sin verificación). En ese modo las credenciales de ONTAP viajan por una conexión cuyo extremo no se autentica (la ruta queda dentro de la VPC). Con `true` la verificación falla y la ejecución se detiene en la selección (observado en un sistema real). La función Lambda de la VPC necesita una ruta a Secrets Manager y S3 (puntos de enlace de VPC o NAT)
- Solo para archivos de más de 5 GiB: una imagen en ECR. El Access Point tiene origen en Internet, por lo que las subredes de Fargate necesitan una puerta de enlace NAT o una IP pública
- Una suscripción de notificaciones confirmada. Una suscripción de correo de SNS no hace nada hasta que el destinatario hace clic en el enlace de confirmación; sin ella, nadie ve la solicitud de aprobación
- Solo para la ingesta: el nombre del bucket de uso general de origen (parámetro `IngestSourceBucketName`). El IAM de la pila se limita a leer y a solicitar restauraciones en ese bucket. Un bucket de origen con SSE-KMS necesita que se añada `kms:Decrypt` a los roles de ingesta, algo que esta plantilla no añade
### Pasos
```bash
cd solutions/data-lifecycle/archive-verify-delete
cp samconfig.toml.example samconfig.toml   # replace every <PLACEHOLDER>
sam build && sam deploy
```
Después del despliegue, asocie la política del Access Point. El script genera, a partir de los ARN de los roles de las salidas de la pila, una política que concede `s3:DeleteObject` solo al rol de la función `delete` y `s3:PutObject` solo a los roles de restauración. Cuando la ingesta está desplegada, también se incluyen los dos roles de ingesta de las salidas (la función lee y lista, la máquina de estados escribe).
```bash
aws cloudformation describe-stacks --stack-name <stack> --query 'Stacks[0].Outputs' > outputs.json
python3 tools/render_access_point_policy.py --outputs outputs.json \
  --access-point-arn arn:aws:s3:<region>:<account>:accesspoint/<name> > ap-policy.json
aws s3control put-access-point-policy --account-id <account> --name <name> --policy file://ap-policy.json
aws sns list-subscriptions-by-topic --topic-arn <NotificationTopicArn> \
  --query 'Subscriptions[].SubscriptionArn'   # no PendingConfirmation left
```
Si el Access Point ya tiene una política, esto la reemplaza; combine antes las instrucciones existentes.
Para usar Fargate, construya la imagen desde la raíz del repositorio, súbala a su propio repositorio de ECR e indíquela en `FargateImageUri`.
```bash
docker build --platform linux/arm64 \
  -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
```
Ejecute primero sin indicar `dryRun` (es decir, `true`).
```bash
aws stepfunctions start-execution --state-machine-arn <ArchiveStateMachineArn> \
  --input '{"olderThanDays": 365, "prefix": "projects/", "maxFiles": 20, "excludePatterns": ["*.vmdk"]}'
```
Para borrar, pase `"dryRun": false` como booleano JSON e indique en `requestedBy` la entidad principal que inicia la ejecución. La cadena `"false"` es un error de entrada y no se borra nada.
## Estructura de directorios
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
La lógica de dominio (sumas de comprobación, validación de entradas, libro de registro, verificación tras la restauración) está en [`shared/archive_verify/`](../../../shared/archive_verify/) y se prueba en `shared/tests/`. Las lecturas y escrituras hacia el Access Point pasan por `shared/s3ap_helper.py`.
## Pruebas locales
```bash
python3 -m pytest solutions/data-lifecycle/archive-verify-delete/tests/ -v
python3 -m pytest shared/tests/test_archive_verify_*.py shared/tests/test_s3ap_helper_copy.py -v
```
Para confirmar que se detecta una decisión de borrado incorrecta, `test_does_not_delete_when_etag_changed` y `test_does_not_delete_when_size_differs_but_etag_equal` se ejecutaron una vez contra un stub sin la comparación de ETag; ambas fallaron con `assert 'DELETED' == 'CHANGED'`. La comprobación del registro de aprobación y la exclusión de 50 GiB se escribieron primero como pruebas y se ejecutaron una vez contra el código anterior, fallando con `assert 'DELETED' != 'DELETED'` y `KeyError: 'skippedTooLarge'`, antes de implementarlas.
## Success Metrics
### Outcome
Mover a clases de almacenamiento S3 Glacier los archivos que se leen pocas veces, tras la verificación y la aprobación humana, reducir el uso del volumen y poder encontrar y restaurar los archivos movidos a partir del libro de registro.
### Metrics
Los valores objetivo los fija el operador; aquí no se dan cifras.
| Categoría | Indicador | Definición |
|---|---|---|
| Business Outcome | Capacidad liberada | Diferencia del espacio usado del volumen antes y después de la ejecución (una vez ordenadas las instantáneas). `bytesDeleted` (`-result.json`) es el tamaño total de los archivos borrados, no el espacio liberado: mientras existan instantáneas el uso del volumen no baja, y con datos comprimidos o deduplicados se libera menos espacio que el tamaño lógico |
| Business Outcome | Ahorro mensual esperado de almacenamiento | (GB que salen del grupo de capacidad × diferencia de precio) − (almacenamiento de la clase de archivo, sobrecarga por objeto, cargos de recuperación). Precios: véase «Estimación de costes» más abajo |
| Technical KPI | Tasa de coincidencia de la verificación | `VERIFIED` ÷ (`VERIFIED` + `MISMATCH`) |
| Technical KPI | Archivos no borrados | Total de `CHANGED`, `MISMATCH` y `FAILED` |
| Technical KPI | Tasa de coincidencia de la verificación tras la restauración | `RESTORE_VERIFIED` ÷ (`RESTORE_VERIFIED` + `RESTORE_MISMATCH`) |
| Quality KPI | Archivos borrados sin aprobación | Debe ser 0. Contar los elementos `DELETED` con `approvedBy` o `approvedAt` vacíos |
| Cost KPI | Por ejecución: Lambda, Fargate, DynamoDB, solicitudes de S3, transiciones de estado y almacenamiento de la clase de archivo | Estimar con la fórmula de «Estimación de costes» a partir de una ejecución `dryRun=true` medida con un `maxFiles` pequeño |
| Go / No-Go | Técnico: en una ejecución en el entorno real, todos los archivos copiados pasan a `VERIFIED`, un archivo `CHANGED` creado a propósito no se borra, se rechaza la autoaprobación de quien inicia la ejecución y los archivos restaurados quedan como `RESTORE_VERIFIED`. De negocio: el ahorro esperado supera el coste de operación (esfuerzo de aprobación, atención de las solicitudes de restauración); están decididos el punto de entrada y el tiempo de respuesta objetivo de las solicitudes de restauración (incluido el tiempo de restauración de la clase); se ha informado a los usuarios | No usar `dryRun=false` en un volumen de producción hasta que se cumpla todo. Antes, nombre quién decide cada punto (propietario de los datos, aprobador, responsable de operaciones) |

La planificación de una prueba de concepto y las comprobaciones previas a producción están en la [lista de comprobación previa a producción](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/04-build/checklists/pre-production-review.md) y el [inventario previo a la migración](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/playbooks/01-assess/checklists/inventory.md) del FSx for ONTAP Adoption Playbook (ambos en japonés). Para la prueba de concepto de este patrón, subir `maxFiles` a 20, 200 y 2.000 mientras se registran la duración de la ejecución padre, las transiciones de estado y los segundos de Fargate permite obtener valores por archivo. Una tabla de plan de prueba de concepto está en [Empezar en su propio entorno](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/domains/data-utilization/notes/archive-use-cases-and-integrations.md#自環境での始め方) del Playbook (en japonés).
### Measurement Method
Historial y registros de ejecución de Step Functions (`/aws/vendedlogs/states/<stack>-archive` y `-restore`, sin datos de ejecución), `manifests/<runId>-result.json`, `manifests/<runId>-approval.json`, métricas EMF de CloudWatch (`FilesVerified`, `FilesDeleted`, `FilesMismatch`, `FilesChanged`, `FilesFailed`, `FilesStuckDeleting`, `BytesVerified`, `BytesDeleted`, `RestoreVerified`, `RestoreMismatch`, `ApprovalPendingHours`) y el libro de registro.

Alarmas (todas hacia el tema de notificación):

| Alarma | Condición |
|---|---|
| `ArchiveExecutionsFailedAlarm`, `RestoreExecutionsFailedAlarm` | Una o más ejecuciones fallidas, con tiempo de espera agotado o abortadas en 5 minutos |
| `ApprovalPendingAlarm` | Una solicitud de aprobación lleva esperando más de `ApprovalAlarmHours` (24 por defecto) |
| `FilesStuckDeletingAlarm` | Una ejecución terminó con elementos `DELETING` o `APPROVED` |
| `FilesMismatchAlarm` | Una copia archivada no coincidió (`MISMATCH`) |
| `RestoreMismatchAlarm` | Un archivo restaurado no coincidió con el libro de registro |
El tema de notificación está cifrado con una clave KMS administrada por el cliente. La clave administrada por AWS (`alias/aws/sns`) tiene una política de clave que no se puede editar, y EventBridge y las alarmas de CloudWatch solo pueden publicar en un tema cifrado con una clave administrada por el cliente que permita a las entidades principales de servicio `kms:GenerateDataKey*` y `kms:Decrypt` ([Amazon SNS key management](https://docs.aws.amazon.com/sns/latest/dg/sns-key-management.html), leída el 2026-11-26). La segunda ejecución confirmó que llegan las notificaciones de fallo de EventBridge y las notificaciones de las alarmas. [E-022]
## Performance Considerations
La concurrencia por defecto se basa en la medición siguiente. El resto son factores de diseño y no se midieron.
- El archivo de origen se lee dos veces: una a través del Access Point para calcular el hash y otra en el lado del servidor por `CopyObject`. Se facturan las solicitudes de lectura y, para los datos que están en el grupo de capacidad, también la lectura del grupo de capacidad
- La concurrencia es `MapConcurrency` (1 por defecto, tanto en archivo como en restauración). En una medición, una función Lambda leyó 5,3 GB (unos 4,94 GiB) a través del Access Point en 69,8 segundos, unos 76 MB/s en un solo flujo, que es aproximadamente el 60 % de la capacidad de rendimiento de 128 MBps de este entorno. Dos flujos serían unos 152 MB/s, por encima de esa capacidad. Cada archivo se lee dos veces y el mismo volumen atiende a sus usuarios, por lo que el valor por defecto es 1. Los archivos grandes con mayor concurrencia están en el punto siguiente. Con 1.000 archivos de 256 KiB, `MapConcurrency` 10 tardó 7 min 7 s en total frente a 69 min 10 s con 1. Antes de subirlo, observe `DataReadBytes` del sistema de archivos y la latencia de los clientes durante una ejecución
- Se midieron 4 archivos de 2 GiB (`GLACIER`, una ejecución de prueba que calcula el hash y copia) junto con una sonda NFSv3 en el mismo volumen que leía 4 KiB con `O_DIRECT` y escribía 4 KiB con `O_DSYNC` cada 0,5 segundos (2026-12-06 UTC, `SINGLE_AZ_1` de primera generación, 128 MBps, una ejecución por configuración). Ambas ejecuciones leyeron 16 GiB, porque cada archivo se lee dos veces. Con `MapConcurrency` 4, la fase de hash y copia terminó en 1 min 19 s, las lecturas del sistema de archivos alcanzaron unos 286 MB/s en el minuto de más actividad, `NetworkThroughputUtilization` subió hasta el 113 % y la CPU hasta el 43 %. La latencia de lectura de la sonda subió a p90 6,0 ms, p99 554 ms y un máximo de 575 ms (p50 en reposo 0,9 ms); el p99 de escritura fue de 8,3 ms. Con `MapConcurrency` 1 la fase tardó 4 min 30 s, las lecturas fueron de unos 72 MB/s, la utilización llegó al 58 % y la CPU al 18 %, y el p99 de lectura de la sonda fue de 2,7 ms con un máximo de 4,3 ms. Con archivos grandes en un sistema de archivos de 128 MBps, subir `MapConcurrency` por encima de 1 puede hacer que otros clientes vean latencias de lectura de cientos de milisegundos. Observe `DataReadBytes`, `NetworkThroughputUtilization` y la latencia de los clientes durante una ejecución
- El valor por defecto de 5 GiB de `LargeFileThresholdBytes` se deriva del límite de `CopyObject` en una sola solicitud. A la velocidad anterior, los 15 minutos de Lambda cubrirían unos 63 GiB, pero es un único dato
- El listado carga todos los resultados de `ListObjectsV2` en la memoria de una sola función Lambda. Por encima de unos pocos millones de objetos, divida el trabajo con `prefix`
- `selection=ATIME` recorre los directorios en profundidad. El límite de análisis es de 200.000 entradas (`ONTAP_SCAN_LIMIT`); al superarlo se devuelven resultados parciales
- El tiempo de espera de una restauración depende de la clase y de `tier`. AWS documenta para S3 Glacier Deep Archive menos de 12 horas en Standard y menos de 48 horas en Bulk. El valor por defecto de `RestoreMaxWaitHours` es 72. Para las clases con esperas largas, un `RestorePollMinutes` mayor supone menos transiciones de sondeo. En las restauraciones `Standard` y `Bulk` medidas, el primer archivo tardó 3 h 10 min y 5 h 28 min, y con el valor predeterminado 1 de `MapConcurrency` la espera de cada archivo se suma (véase la sección de restauración). En una restauración `Standard` a través del patrón, el primer archivo de S3 Glacier Deep Archive tardó unas 8 h 21 min (`MapConcurrency` 4, véase la sección de restauración)
- Las tareas de Fargate están limitadas por `FargateTimeoutSeconds` (7200 s por defecto). Todas las tareas (Task) tienen un `TimeoutSeconds`, y un tiempo de espera agotado se reintenta
## Estimación de costes
La factura se leyó para las dos ejecuciones de 1.000 archivos de 256 KiB (la tabla siguiente). A continuación figuran valores de uso medidos y condiciones publicadas por objeto para estimar.
Transiciones de estado por archivo en las dos ejecuciones (una de cada tipo):

| Ejecución | Transiciones de estado por archivo | Fuente |
|---|---|---|
| Archivo, ejecución de prueba | 17 (119 ÷ 7), 18 (72 ÷ 4) | Ejecución de siete archivos que incluye 5,5 GiB; ejecución de exclusiones y aprobación |
| Archivo, ejecución real (con borrados) | 18 (127 ÷ 7), 19,5 (78 ÷ 4) | Igual |
| Restauración (`Expedited`; la ejecución de exclusiones y aprobación con verificación) | 18 (107 ÷ 6), 14 (56 ÷ 4) | Igual |
Las clases con esperas largas añaden transiciones con cada sondeo.
El número de solicitudes de las ejecuciones de 1.000 archivos está en la sección de consumo anterior.

Factura de las ejecuciones de 1.000 archivos (todo el día 2026-11-30 UTC, ap-northeast-1, valores a nivel de cuenta de Cost Explorer). No había datos a nivel de recurso para S3, Lambda ni Step Functions, así que estos valores no están asignados a las dos ejecuciones. Otras solicitudes de S3 de ese día incluyen trabajo de otras sesiones y no se enumeran.

| Tipo de uso | Cantidad | Coste |
|---|---|---|
| Transiciones de estado de Step Functions | 32.975 | 0,82 USD |
| Solicitudes PUT a S3 Glacier Flexible Retrieval | 2.031 | 0,07 USD |
| Lambda | menos de 0,001 USD por tipo de uso | menos de 0,001 USD |

Por cada 1.000 archivos son unos 0,41 USD en transiciones de estado (unas 16,5 por archivo) y unos 0,035 USD en solicitudes PUT a Glacier. El almacenamiento y la duración mínima de almacenamiento se suman. Para su propia estimación, tome los precios de las páginas de precios para su región y fecha.
Condiciones de almacenamiento por objeto ([Comparing the Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html#sc-compare), leída el 2026-11-26):

| Clase | Duración mínima de almacenamiento | Sobrecarga por objeto, tamaño mínimo facturable |
|---|---|---|
| S3 Glacier Instant Retrieval | 90 días | Tamaño mínimo facturable por objeto de 128 KB |
| S3 Glacier Flexible Retrieval | 90 días | 40 KB de metadatos (32 KB a la tarifa de esta clase y 8 KB a la tarifa de S3 Standard) |
| S3 Glacier Deep Archive | 180 días | 40 KB de metadatos (mismo reparto) |
Fórmula: coste mensual ≈ archivos × transiciones por archivo × precio por transición + duración de Lambda y Fargate × precio + archivos × (precios de las solicitudes `CopyObject`, `HeadObject`, `DeleteObject` y similares) + almacenamiento (datos + archivos × sobrecarga) × precio de la clase + cargos de recuperación al restaurar. Tome los precios de [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) y [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/) para su región y fecha; aquí no se escribe ninguno.
## Governance Note
> Este patrón ofrece orientación sobre arquitectura técnica. No constituye asesoramiento legal, de cumplimiento ni regulatorio. Consulte a profesionales cualificados.
- El resultado de la verificación y la aprobación son señales de apoyo para la decisión final de una persona. No se usa IA
- El patrón no cumple requisitos de retención ni de inmutabilidad. No se usa Object Lock ni funciones similares, por lo que quien tenga permiso puede borrar
- Clasificación de las salidas: el libro de registro y los manifiestos contienen rutas de archivos, tamaños, hashes y atributos. Una ruta puede contener el nombre de una persona o un identificador de paciente o de caso, por lo que las salidas llevan por defecto `data_classification` `RESTRICTED` ("Restricted — Limited access" en `shared/data_classification.py`). Cuando la clasificación propia de los datos es más estricta, indíquela en el parámetro `DataClassification`. La clasificación la decide usted. El contenido de los archivos va al bucket de archivo; trátelo con la misma clasificación que los datos originales
- Human Review: la aprobación es obligatoria en cada ejecución. No hay aprobación automática basada en un valor de confianza. Por defecto, no se borra nada cuando quien inicia la ejecución y quien aprueba son la misma entidad principal. Se comparan valores declarados y no es una prueba de identidad; el control posterior es `userIdentity` de CloudTrail
- IAM: solo el rol de la función `delete` tiene `s3:DeleteObject` sobre el Access Point, y solo la máquina de estados de restauración y el rol de la tarea de Fargate de restauración tienen allí `s3:PutObject`. La tarea de Fargate de archivo solo copia y no puede borrar ni sobrescribir los archivos de origen. Ninguna entidad principal puede borrar elementos del libro de registro Cuando la ingesta está desplegada, el rol de la máquina de estados de ingesta también tiene `s3:PutObject` en el Access Point. La ingesta no borra nada.
- Auditoría: las aprobaciones y los borrados quedan registrados en el libro de registro (`approvedBy`, `approvedAt`, `requestedBy`, `deletedBy`, `deletedAt`), en `manifests/<runId>-approval.json` y en el historial y los registros de Step Functions. CloudTrail registra los borrados solo cuando un trail tiene activados los eventos de datos de S3. En la comprobación de la ruta de aprobación y restauración (2026-11-28), un trail con `resources.type` `AWS::S3::AccessPoint` registró 11 eventos `DeleteObject`, todos del rol de la función `delete`
- Número de copias: sin segunda copia, el objeto del bucket de archivo es la única copia después del borrado. La notificación de aprobación lo indica
## Restricciones y puntos sin verificar
- Una copia directa desde un Access Point a un bucket de otra región devolvió `AccessDenied` (un Access Point, una vez). La segunda copia solo tiene como destino buckets de la misma región
- Comprobado en un volumen de estilo UNIX. Un cambio de contenido que conserve el tamaño y el mtime no lo detecta la comprobación de ETag y tamaño (véase «Comportamientos confirmados en las ejecuciones de extremo a extremo»). No se comprobó si `chown` cambia el ETag
- La captura de atributos usa listados de directorio, y lee todo el directorio padre para un solo archivo; los directorios grandes son lentos
- El control de versiones del bucket de archivo no es Object Lock. Las versiones se conservan, pero quien tenga permiso también puede borrarlas
- Los archivos de más de 50 GiB no se seleccionan por defecto. Si se incluyen con `allowOversize: true`, una restauración solicita la restauración de S3 Glacier pero no los copia al Access Point, y el libro de registro anota `RESTORED_IN_BUCKET`; descárguelos desde la clave del bucket
- `requestedBy` y `approver` son valores declarados. Compruebe la separación por entidad principal con IAM y CloudTrail
- La ingesta lee un único bucket de origen por pila (`IngestSourceBucketName`). Una ejecución admite como máximo 1.000 objetos, y una sola función Lambda realiza las llamadas `HeadObject` del listado. No hay forma de reanudar una ejecución interrumpida; para ingerir otra vez el mismo contenido, use un `runId` nuevo. Las claves ya copiadas vuelven como `EXISTS`
- No medido para la ingesta (motivo: técnicamente difícil, o fuera del alcance de esta verificación): `INGEST_MISMATCH` cuando la copia difiere del origen (solo pruebas unitarias; no hay manera de corromper una copia a propósito), un bucket de origen con SSE-KMS, S3 Glacier Deep Archive y los niveles `Standard` y `Bulk`, una ejecución de 1.000 objetos y un `MapConcurrency` modificado, la verificación de la firma de un registro de aprobación de ingesta con `tools/verify_approval_chain.py` (el principal usado no era `AuditPrincipalArn`; la cabeza de la cadena coincidía) y la ingesta con `ApprovalSigning=false`
## Documentos relacionados
- [Architecture (EN)](docs/architecture.en.md)
- [Notas de compatibilidad de S3 Access Points](../../../docs/s3ap-compatibility-notes.md)
- [Comparación de 9 mecanismos para mover archivos a clases de archivo](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/blob/main/docs/ja/reference/comparison/archive-tiering-library-options.md) (en japonés)

---

<!-- playbook-reading:start -->
## Lectura previa al paso a producción

Cómo se traducen en decisiones de diseño las restricciones que aparecen después del despliegue está documentado en el [FSx for ONTAP Adoption Playbook](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook). El mismo contenido en dos lugares hace que la copia que deja de actualizarse sobreviva a la corregida.

- [Aprovechamiento de datos](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-utilization) — restricciones del acceso a través de un access point (todos los patrones)
- [Protección de datos](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/domains/data-protection) — donde se concentran las decisiones de este patrón
- [Construir](https://github.com/Yoshiki0705/FSx-for-ONTAP-Adoption-Playbook/tree/main/docs/en/playbooks/04-build) — revisar antes de producción (todos los patrones)
<!-- playbook-reading:end -->
