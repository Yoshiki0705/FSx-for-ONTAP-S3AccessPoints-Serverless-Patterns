# Guía de configuración de FPolicy

🌐 **Language / 言語**: [日本語](fpolicy-setup-guide.md) | [English](fpolicy-setup-guide-en.md) | [한국어](fpolicy-setup-guide-ko.md) | [简体中文](fpolicy-setup-guide-zh-CN.md) | [繁體中文](fpolicy-setup-guide-zh-TW.md) | [Français](fpolicy-setup-guide-fr.md) | [Deutsch](fpolicy-setup-guide-de.md) | Español

**Phase 10 — Integración basada en eventos de ONTAP FPolicy**

## Descripción general

Esta guía describe los pasos de configuración para reenviar, mediante la función FPolicy de FSx for ONTAP,
los eventos de operaciones sobre archivos
a servicios de AWS (SQS → EventBridge → Step Functions).

## Requisitos previos

### Lado de AWS
- La pila `shared/cfn/fpolicy-ingestion.yaml` está desplegada
- La pila `shared/cfn/fpolicy-routing.yaml` está desplegada
- Se ha obtenido la URL de la SQS Ingestion Queue
- Se ha obtenido el ARN de la Lambda FPolicy Engine

### Lado de ONTAP
- El sistema de archivos de FSx for ONTAP está creado
- La SVM (Storage Virtual Machine) está configurada
- Es posible acceder con permisos de administrador

## Arquitectura

```
ONTAP SVM (operaciones sobre archivos)
  → FPolicy Engine (servidor externo / Lambda)
    → SQS Ingestion Queue
      → SQS → EventBridge Bridge Lambda
        → EventBridge Custom Bus
          → EventBridge Rule por UC
            → Step Functions
```

## Procedimiento de configuración de ONTAP FPolicy

### Step 1: Registrar el motor externo de FPolicy

```bash
# Registrar el motor externo con la ONTAP CLI (formato recomendado en ONTAP 9.11+)
# Note: el prefijo `vserver` está en desuso, pero mantiene la compatibilidad con versiones anteriores
# Indicar la Function URL de la Lambda FPolicy Engine o el punto de conexión del ALB

fpolicy policy external-engine create \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine \
  -primary-servers <fpolicy_engine_endpoint_ip> \
  -port 9898 \
  -extern-engine-type asynchronous \
  -ssl-option no-auth
```

**Descripción de los parámetros:**
- `-vserver`: nombre de la SVM
- `-engine-name`: nombre identificador del motor (libre)
- `-primary-servers`: IP del punto de conexión del FPolicy Engine
- `-port`: puerto de escucha del FPolicy Engine
- `-extern-engine-type`: `asynchronous` (modo asíncrono = solo notificación, sin bloqueo)
- `-ssl-option`: configuración de SSL (se recomienda `server-auth` en producción)

### Step 2: Definir los eventos de FPolicy

```bash
# Definir las operaciones sobre archivos que se van a supervisar
fpolicy policy event create \
  -vserver <svm_name> \
  -event-name fpolicy-file-events \
  -protocol cifs \
  -file-operations create,write,delete,rename \
  -filters first-write
```

**Descripción de los parámetros:**
- `-event-name`: nombre de la definición del evento
- `-protocol`: protocolo supervisado (`cifs` = SMB, `nfsv3`, `nfsv4`)
- `-file-operations`: operaciones supervisadas
- `-filters`: `first-write` = notificar solo la primera escritura (reduce duplicados)

### Step 3: Crear la política de FPolicy

```bash
# Crear la política de FPolicy
fpolicy policy create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -events fpolicy-file-events \
  -engine fpolicy-aws-engine \
  -is-mandatory false
```

**Descripción de los parámetros:**
- `-policy-name`: nombre de la política
- `-events`: definición de evento creada en el Step 2
- `-engine`: motor externo creado en el Step 1
- `-is-mandatory`: `false` = permitir las operaciones sobre archivos aunque falle la conexión con el motor

### Step 4: Habilitar la política de FPolicy

```bash
# Habilitar la política (prioridad 1 = máxima prioridad)
fpolicy enable \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -sequence-number 1
```

### Step 5: Configurar el ámbito (opcional)

```bash
# Para supervisar solo determinados volúmenes o directorios
fpolicy policy scope create \
  -vserver <svm_name> \
  -policy-name fpolicy-aws-notify \
  -volumes-to-include vol1,vol2 \
  -export-policies-to-include default
```

## Comprobación del funcionamiento

### Comprobar el estado de la conexión de FPolicy

```bash
# Comprobar el estado de la conexión del motor de FPolicy
fpolicy show-engine \
  -vserver <svm_name> \
  -engine-name fpolicy-aws-engine

# Comprobar el estado de la política de FPolicy
fpolicy show \
  -vserver <svm_name>
```

### Crear un archivo de prueba

```bash
# Crear un archivo de prueba mediante SMB/NFS
echo "test" > /mnt/fsxn/vol1/products/test-fpolicy.txt

# Comprobar si el mensaje ha llegado a la cola de SQS
aws sqs get-queue-attributes \
  --queue-url <ingestion_queue_url> \
  --attribute-names ApproximateNumberOfMessages
```

### Comprobar los eventos de EventBridge

```bash
# Revisar los registros de la Lambda Bridge en CloudWatch Logs
aws logs filter-log-events \
  --log-group-name /aws/lambda/fsxn-fpolicy-bridge-<stack_name> \
  --start-time $(date -d '5 minutes ago' +%s000)
```

## Solución de problemas

### Problema 1: el motor de FPolicy no se conecta

**Síntoma**: estado `disconnected` en `fpolicy show-engine`

**Causas y soluciones:**
1. Comprobar que el Security Group permite el tráfico entrante por el puerto 9898
2. Comprobar que la IP del punto de conexión del FPolicy Engine es correcta
3. Comprobar que la Lambda FPolicy Engine o la tarea de ECS está en ejecución

### Problema 2: los eventos no llegan a SQS

**Síntoma**: la cola de SQS sigue vacía después de operar sobre archivos

**Causas y soluciones:**
1. Comprobar que la política de FPolicy está habilitada (`fpolicy show`)
2. Comprobar que el volumen de destino está incluido en el ámbito
3. Buscar errores en CloudWatch Logs de la Lambda FPolicy Engine
4. Comprobar que `-is-mandatory false` está configurado (con true, un fallo de conexión bloquea las operaciones sobre archivos)

### Problema 3: fallo en la validación del esquema

**Síntoma**: se acumulan mensajes en la DLQ

**Causas y soluciones:**
1. Revisar el campo `validation_errors` de los mensajes de la DLQ
2. Revisar la lógica de conversión de eventos del FPolicy Engine
3. Comprobar la coherencia con el JSON Schema (`shared/schemas/fpolicy-event-schema.json`)

### Problema 4: la regla de EventBridge no coincide

**Síntoma**: SQS → EventBridge funciona, pero Step Functions no se inicia

**Causas y soluciones:**
1. Revisar el patrón de la regla de EventBridge (prefijo de ruta de archivo, extensión)
2. Comprobar en CloudTrail el estado de entrega del evento de EventBridge
3. Comprobar que el rol de ejecución de Step Functions tiene el permiso `states:StartExecution`

## Consideraciones de seguridad

### Configuración recomendada para producción

1. **SSL/TLS**: habilitar la comunicación cifrada con `-ssl-option server-auth`
2. **Aislamiento de red**: colocar el FPolicy Engine en una Private Subnet
3. **IAM de mínimo privilegio**: permitir a la Lambda FPolicy Engine únicamente el envío a SQS
4. **Supervisión de la DLQ**: configurar una alarma sobre el número de mensajes de la DLQ
5. **Retención de registros**: configurar el período de retención de CloudWatch Logs (se recomiendan 30 días)

### Precauciones para el empaquetado de Lambda (experiencia del despliegue de la Phase 10)

1. **Versión de jsonschema**: usar `4.17.x`. La versión `4.18+` depende de `rpds-py` y causa problemas de compatibilidad de binarios nativos en entornos Lambda ARM64
2. **Ubicación del archivo de esquema**: colocar `fpolicy-event-schema.json` en el mismo directorio que `handler.py`
3. **Variable de entorno SCHEMA_PATH**: indicar `fpolicy-event-schema.json` (ruta relativa) en las variables de entorno de Lambda
4. **Script de empaquetado**: usar `scripts/package_fpolicy_lambdas.sh` para obtener una compilación reproducible
5. **Guard Hook**: `Resource: "*"` infringe las reglas de Guard. Usar el formato `arn:aws:cloudwatch:${Region}:${AccountId}:*`

### Limitaciones de EventBridge Archive

Un recurso EventBridge Archive puede fallar en la PropertyValidation de CloudFormation.
Si se necesita un Archive, créelo manualmente fuera de la pila principal o añádalo mediante una actualización de la pila.

### Experiencia del despliegue del FPolicy Server (ECS Fargate)

#### Problema de conexión de FPolicy a través de NLB (importante)

**Resultado de la verificación: el handshake de ONTAP FPolicy no se completó a través del paso TCP de un NLB.**

- El NLB establece la conexión TCP, pero el handshake NEGO_REQ/RESP de FPolicy no se completa
- Se presume que la causa es la interacción entre la gestión de sesiones de la external-engine de ONTAP FPolicy y la ruta de destino NLB/Fargate (conservación de la IP de origen, interferencia de las comprobaciones de estado, semántica de reutilización de conexiones, etc.)
- Es una observación en este entorno de verificación y no se afirma como limitación general del NLB
- En la external-engine de ONTAP, indicar **la Private IP directa de la tarea de Fargate**
- El NLB se usa solo para comprobaciones de estado + descubrimiento de servicios

#### Supuestos operativos de Fargate Direct IP

- Diseño basado en `DesiredCount=1` (la Lambda IP Updater registra en ONTAP la IP de una única tarea)
- Como ONTAP inicia la conexión TCP, hay que permitir **inbound TCP 9898** en el Security Group
- Con `is-mandatory: false`, los eventos se descartan mientras el servidor está desconectado (las operaciones sobre archivos continúan)
- Si no se admite ninguna pérdida de eventos, considere ONTAP Persistent Store (9.14.1+)
- La Lambda IP Updater detecta ECS Task State Change y actualiza automáticamente mediante la API REST de ONTAP

#### Configuración del tiempo de espera

- Configurar `conn.settimeout` del servidor en **300 segundos o más**
- El valor predeterminado de `keep_alive_interval` en ONTAP es de 2 minutos (120 segundos)
- Si el tiempo de espera es menor o igual que keep_alive_interval, la conexión se corta antes de recibir KEEP_ALIVE

#### Requisitos de VPC Endpoints

ECS Fargate (Private Subnet) requiere obligatoriamente los siguientes VPC Endpoints:

| Endpoint | Type | Uso |
|----------|------|------|
| `com.amazonaws.<region>.ecr.dkr` | Interface | Descarga de imágenes de contenedor |
| `com.amazonaws.<region>.ecr.api` | Interface | Obtención del token de autenticación de ECR |
| `com.amazonaws.<region>.s3` | Gateway | Capas de imagen de ECR (a través de S3) |
| `com.amazonaws.<region>.logs` | Interface | Salida a CloudWatch Logs |
| `com.amazonaws.<region>.sts` | Interface | Autenticación del rol de IAM |
| `com.amazonaws.<region>.sqs` | Interface | Envío de mensajes a SQS (modo realtime) |

#### Configuración del Security Group

```
FPolicy Server SG:
  Inbound: TCP 9898 from 10.0.0.0/8 (VPC CIDR — NLB health check + ONTAP data LIF)
  Outbound: TCP 443 to 0.0.0.0/0 (a través de VPC Endpoints)

VPC Endpoint SG (default SG):
  Inbound: TCP 443 from 10.0.0.0/16 (todo el CIDR de la VPC)
```

#### Configuración de eventos NFSv3

Los eventos de FPolicy deben crearse por protocolo:

```bash
# Para CIFS (SMB)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_cifs_events \
  -protocol cifs -file-operations create,write,delete,rename

# Para NFSv3 (se crea como evento independiente)
fpolicy policy event create \
  -vserver SVM_NAME -event-name fpolicy_nfs_events \
  -protocol nfsv3 -file-operations create,write,delete,rename

# Asociar ambos eventos a la política
# REST API: {"events": [{"name": "fpolicy_cifs_events"}, {"name": "fpolicy_nfs_events"}]}
```

## Procedimiento de prueba de SMB (CIFS) (se requiere Active Directory)

### Requisitos previos (adicionales para SMB)

- AWS Managed Microsoft AD (o Self-Managed AD)
- La SVM de FSx for ONTAP se ha unido al dominio de AD (**la configuración de AD debe incluirse al crear la SVM**)
- Se ha creado un recurso compartido CIFS

### Pasos para construir el entorno SMB

```bash
# 1. Crear AWS Managed Microsoft AD (20-30 minutos)
aws ds create-microsoft-ad \
  --name fpolicy.local --short-name FPOLICY \
  --password '<AD_PASSWORD>' \
  --vpc-settings VpcId=<VPC>,SubnetIds=<SUBNET1>,<SUBNET2> \
  --edition Standard --region ap-northeast-1

# 2. Crear la SVM de FSx for ONTAP (con unión a AD)
# Importante: no se puede añadir CIFS después a una SVM existente solo para NFS (restricción de FSx for ONTAP)
aws fsx create-storage-virtual-machine \
  --file-system-id <FS_ID> --name FPolicySMB \
  --active-directory-configuration \
    'NetBiosName=FPOLSMB,SelfManagedActiveDirectoryConfiguration={DomainName=fpolicy.local,UserName=Admin,Password=<AD_PASSWORD>,DnsIps=[<AD_DNS1>,<AD_DNS2>],OrganizationalUnitDistinguishedName="OU=Computers,OU=fpolicy,DC=fpolicy,DC=local"}' \
  --root-volume-security-style NTFS

# 3. Crear el volumen (estilo de seguridad NTFS)
aws fsx create-volume --volume-type ONTAP --name smb_test_vol \
  --ontap-configuration '{
    "JunctionPath": "/smb_test",
    "StorageVirtualMachineId": "<SVM_ID>",
    "SizeInMegabytes": 1024,
    "SecurityStyle": "NTFS"
  }'

# 4. Crear el recurso compartido CIFS (API REST de ONTAP)
curl -sk -u fsxadmin:<PASS> -X POST \
  'https://<MGMT_IP>/api/protocols/cifs/shares' \
  -H 'Content-Type: application/json' \
  -d '{"svm":{"uuid":"<SVM_UUID>"},"name":"smb_test","path":"/smb_test"}'

# 5. Configuración de FPolicy (eventos CIFS)
# Engine: usar el mismo fpolicy_aws_engine
# Event: protocol=cifs, file_operations=create,write,delete,rename
# Policy: la misma configuración

# 6. Prueba de SMB
smbclient //<SVM_IP>/smb_test -U 'FPOLICY\Admin%<AD_PASSWORD>' \
  --option='client min protocol=SMB2' \
  -c 'put /tmp/test.txt SMB-FPOLICY-TEST.txt'

# 7. Comprobar SQS
aws sqs receive-message --queue-url <QUEUE_URL> --max-number-of-messages 5
```

### Precauciones específicas de SMB

- **La configuración de AD es obligatoria al crear la SVM**: en FSx for ONTAP no se puede añadir después el protocolo CIFS a una SVM existente solo para NFS
- **Especificación de la OU**: con AWS Managed AD, usar `OU=Computers,OU=<domain>,DC=<domain>,DC=local`
- **Puerto SMB 445**: solo se abre si la SVM incluye el protocolo CIFS
- **Autenticación**: autenticarse con un usuario de AD (`DOMAIN\username`). No es posible la autenticación SMB con `fsxadmin`

---

## Documentos relacionados

- [README de arquitectura basada en eventos (inicio rápido)](../event-driven/README.md)
- [Diseño de la arquitectura basada en eventos](../event-driven/architecture-design.md)
- [Referencia de configuración de FPolicy](../event-driven/fpolicy-configuration-reference.md)
- [Arquitectura de despliegue del FPolicy Server](../event-driven/fpolicy-server-deployment-architecture.md)
- [Guía de migración](../event-driven/migration-guide.md)
- [Documentación de ONTAP FPolicy](https://docs.netapp.com/us-en/ontap/nas-audit/fpolicy-config-types-concept.html)
- [FSx for ONTAP FPolicy](https://docs.aws.amazon.com/fsx/latest/ONTAPGuide/file-access-auditing.html)

---

## Procedimiento de verificación E2E (se requiere acceso desde dentro de la VPC)

Los siguientes pasos deben ejecutarse desde una instancia EC2 dentro de la VPC.

### Requisitos previos

- Se puede acceder por SSH a una instancia EC2 de la VPC
- Se puede acceder por SSH al punto de conexión de administración de la SVM de FSx for ONTAP (<SVM_MGMT_IP>)
- Se conoce la contraseña de fsxadmin

### Step 1: Comprobar la Private IP del NLB

```bash
aws ec2 describe-network-interfaces \
  --filters "Name=description,Values=ELB net/fp-nlb-fsxn-fp-srv/*" \
  --query 'NetworkInterfaces[*].PrivateIpAddress' --output text
```

### Step 2: Configuración de ONTAP FPolicy (CLI de administración de la SVM)

```bash
# Conectarse por SSH desde EC2 a la SVM de FSx for ONTAP
ssh fsxadmin@<SVM_MGMT_IP>

# Crear el motor externo
fpolicy policy external-engine create \
  -vserver FSxN_OnPre \
  -engine-name fpolicy_aws_engine \
  -primary-servers <NLB_PRIVATE_IP> \
  -port 9898 \
  -extern-engine-type asynchronous

# Definir el evento
fpolicy policy event create \
  -vserver FSxN_OnPre \
  -event-name fpolicy_file_events \
  -protocol cifs \
  -file-operations create,write,delete,rename

# Crear la política
fpolicy policy create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -events fpolicy_file_events \
  -engine fpolicy_aws_engine \
  -is-mandatory false

# Configurar el ámbito
fpolicy policy scope create \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -volumes-to-include "*"

# Habilitar
fpolicy enable \
  -vserver FSxN_OnPre \
  -policy-name fpolicy_aws \
  -sequence-number 1

# Comprobar la conexión
fpolicy show-engine -vserver FSxN_OnPre
```

### Step 3: Crear un archivo de prueba

```bash
# Montar con NFSv4.1 (recomendado)
# Importante: vers=4 se negocia como NFSv4.2, que FPolicy no admite
sudo mount -t nfs -o vers=4.1 <SVM_IP>:/vol1 /mnt/fsxn

# Crear el archivo de prueba
echo "fpolicy e2e test $(date)" > /mnt/fsxn/test-fpolicy-event.txt
```

### Step 4: Comprobar los registros del FPolicy Server

```bash
aws logs filter-log-events \
  --log-group-name "/ecs/fsxn-fpolicy-server-fsxn-fp-srv" \
  --start-time $(python3 -c "import time; print(int((time.time()-60)*1000))") \
  --region ap-northeast-1 \
  --query 'events[*].message' --output text
```

Registros esperados:
```
[Handshake] Policy=fpolicy_aws | Session=...
[Event] /vol1/test-fpolicy-event.txt
[SQS] Sent: /vol1/test-fpolicy-event.txt (create)
```

### Step 5: Comprobar los mensajes de SQS

```bash
aws sqs receive-message \
  --queue-url "https://sqs.${AWS_REGION}.amazonaws.com/${AWS_ACCOUNT_ID}/fsxn-fpolicy-ingestion-<STACK_NAME>" \
  --max-number-of-messages 5 \
  --region ${AWS_REGION}
```

### Step 6: Comprobar los eventos de EventBridge

Comprobar que los eventos llegan al bus personalizado de EventBridge `fsxn-fpolicy-events`.
Para ello, cree una regla de prueba en CloudWatch Logs.
