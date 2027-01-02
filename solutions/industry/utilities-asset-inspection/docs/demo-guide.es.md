# Energía y servicios públicos — Inspección por drones / Detección de anomalías SCADA Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Esta demo muestra una canalización en la que servicios de IA/ML analizan automáticamente los archivos de FSx for ONTAP a través de S3 Access Points.

**Duración estimada**: 3 a 5 minutos

---

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **Puesto** | Director de gestión de instalaciones de una compañía eléctrica / responsable de mantenimiento de la red de distribución |
| **Trabajo diario** | Inspección con drones de instalaciones de transporte y distribución, supervisión de datos SCADA, planificación del mantenimiento |
| **Desafío** | Enorme cantidad de tiempo en la revisión visual de imágenes de drones, decisión de prioridad de las alarmas SCADA |
| **Resultado esperado** | Detección automática de anomalías en imágenes de drones y análisis integrado de registros SCADA |

---

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

```bash
aws --version          # AWS CLI v2
sam --version          # SAM CLI
python3 --version      # Python 3.9+
aws sts get-caller-identity
```

### Step 2: Clonar el repositorio y cambiar de directorio

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/utilities-asset-inspection
```

### Step 3: Colocar los datos de ejemplo para la prueba

Coloque los datos de ejemplo en el volumen de FSx for ONTAP.


**Ejemplo de montaje NFS y colocación de archivos:**

```bash
# Montaje NFS de FSx for ONTAP
sudo mount -t nfs <FSx-ONTAP-DATA-LIF-IP>:/vol1 /mnt/fsxn

# Colocar los datos de ejemplo
cp -r sample-data/* /mnt/fsxn/<prefix>/
```

### Step 4: Compilación y despliegue con SAM

```bash
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

cp samconfig.toml.example samconfig.toml
# Editar samconfig.toml

sam deploy \
  --stack-name fsxn-utilities-inspection-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Ejecutar el flujo de trabajo manualmente

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1
```

### Step 6: Comprobar los resultados de salida

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-utilities-inspection-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1
```

---

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Tiempo de espera agotado de la Lambda Discovery | Fallo de acceso al S3 AP | Comprobar la configuración de NetworkOrigin |
| `AccessDenied` | Formato de ARN erróneo en la política de IAM | Comprobar el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}` |
| Error del servicio de IA/ML | Configuración de la región | Comprobar la configuración de Cross-Region |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Limpieza

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-utilities-inspection-demo --region ap-northeast-1
```

---

*Este documento es una guía de producción de vídeos de demostración para presentaciones técnicas.*
---

## Destino de salida: seleccionable con OutputDestination

Este patrón permite elegir dónde se escriben los resultados de IA mediante el parámetro `OutputDestination`.

| Modo | Descripción |
|--------|------|
| `STANDARD_S3` (predeterminado) | Escribir en un nuevo bucket de S3 |
| `FSXN_S3AP` | Volver a escribir en el mismo volumen a través del S3 AP de FSx for ONTAP (los usuarios de NFS/SMB pueden consultarlo directamente) |

```bash
# Modo STANDARD_S3 (predeterminado)
sam deploy --parameter-overrides OutputDestination=STANDARD_S3 ...

# Modo FSXN_S3AP (no data movement)
sam deploy --parameter-overrides OutputDestination=FSXN_S3AP OutputS3APPrefix=ai-outputs/ ...
```

Consulte [output-destination-patterns.md](../../../../docs/output-destination-patterns.md) para más detalles.

---

## Capturas de pantalla de UI/UX verificadas

### Estado de la verificación

- ⏳ **Verificación E2E**: no realizada (despliegue y ejecución previstos)
- 📸 **Capturas de UI/UX**: no realizadas (se tomarán tras la verificación)

### Lista de capturas recomendada

Se prevé capturar las siguientes pantallas durante la verificación:

- Pantalla de ejecución correcta del flujo de trabajo de Step Functions
- Estructura de directorios del bucket de S3 de salida
- Vista previa JSON del resultado del procesamiento de IA/ML
- Correo de notificación de SNS
- Panel de métricas de CloudWatch

---


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc25-demo/step-functions-graph-view.png)

## Guía de captura

### Preparación

```bash
# Crear el paquete de Lambda
cd solutions/industry/utilities-asset-inspection
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

# Desplegar
sam deploy --guided
```

### Procedimiento de captura

1. **Colocar los datos de ejemplo**: cargar archivos de prueba a través del S3 AP
2. **Ejecutar el flujo de trabajo**: ejecutar Step Functions manualmente
3. **Capturar las pantallas**:
   - Gráfico de ejecución de Step Functions (estado SUCCEEDED)
   - Vista general del bucket de S3 de salida
   - Vista previa del JSON del resultado del procesamiento de IA
   - Correo de notificación de SNS (confirmar recepción)
4. **Enmascarado**: enmascarar automáticamente con `python3 scripts/mask_uc_demos.py <stack-name>`

### Elementos que enmascarar

- ID de cuenta de AWS (12 dígitos)
- ID de recursos (vpc-xxx, subnet-xxx, etc.)
- Direcciones IP
- Direcciones de correo electrónico
- Nombre de usuario que muestra el navegador

> Consulte [`docs/screenshots/MASK_GUIDE.md`](../../../../docs/screenshots/MASK_GUIDE.md) para más detalles.

