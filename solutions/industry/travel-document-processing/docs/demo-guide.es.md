# Viajes y hostelería — Procesamiento de documentos de reserva / análisis de imágenes de inspección de instalaciones Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Esta demo muestra una canalización de análisis automático de documentos de reserva e imágenes de inspección de instalaciones de hoteles y ryokan. La extracción de datos de reserva con Textract/Comprehend y el análisis del estado de las instalaciones con Rekognition/Bedrock automatizan la eficiencia operativa y el mantenimiento de la calidad de las instalaciones.

**Mensaje clave de la demo**: la IA analiza automáticamente los documentos de reserva para extraer datos estructurados, y genera automáticamente puntuaciones de estado y recomendaciones de mantenimiento a partir de las imágenes de inspección de las instalaciones.

**Duración estimada**: 3 a 5 minutos

---

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **Puesto** | Responsable de operaciones de una cadena hotelera / responsable de gestión de instalaciones |
| **Trabajo diario** | Gestión de reservas, inspección de instalaciones, planificación del mantenimiento, gestión de la calidad |
| **Desafío** | Procesamiento manual de un gran número de documentos de reserva y conocimiento cuantitativo del estado de las instalaciones |
| **Resultado esperado** | Menor tiempo de procesamiento de documentos y visibilidad de la calidad de las instalaciones |

---

## Demo Scenario: Automatización del procesamiento de documentos de reserva y del análisis del estado de las instalaciones

### Visión general del flujo de trabajo

```
Documentos de reserva / imágenes de instalaciones  →  detección automática  →  extracción de datos / análisis de estado  →  generación de informes
 (FSx for ONTAP)           S3 AP      Textract / Rekognition    S3 + SNS
```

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/travel-document-processing
```

### Step 3: Colocar los datos de ejemplo para la prueba

Colocar los datos de ejemplo en el volumen de FSx for ONTAP con la siguiente estructura:

```
/reservations/
  2026/06/booking-confirmation-001.pdf    # Confirmación de reserva
  2026/06/cancellation-notice-002.pdf     # Aviso de cancelación
  2026/06/guest-correspondence-003.pdf    # Correspondencia con huéspedes
/inspections/
  2026/06/room-101-bathroom.jpg           # Imagen de inspección de una habitación
  2026/06/lobby-entrance.png              # Imagen de inspección de zonas comunes
  2026/06/exterior-wall-north.tiff        # Imagen de inspección del exterior
```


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
  --stack-name fsxn-travel-demo \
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
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 --query "executionArn" --output text)
```

### Step 6: Comprobar los resultados de salida

```bash
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-travel-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text --region ap-northeast-1)

TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/${TODAY}/ --region ap-northeast-1

# Comprobar el resumen del procesamiento de reservas
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/reservation-summary.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Comprobar el informe del estado de las instalaciones
aws s3 cp s3://${OUTPUT_BUCKET}/reports/${TODAY}/facility-condition.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

---

## Lista de verificación

| Elemento verificado | Cómo comprobarlo | Resultado esperado |
|------------|---------|--------------|
| Detección de documentos de reserva | Registro de Step Functions | Discovery devuelve el número de archivos de documentos |
| Extracción de datos | reservation-summary.json | Incluye el nombre del huésped, las fechas, el tipo de habitación y el importe |
| Compatibilidad multilingüe | Probar con un documento en inglés | Detección de idioma + elección de un modelo adecuado |
| Análisis del estado de las instalaciones | facility-condition.json | Incluye una puntuación de limpieza (0–100) |
| Recomendaciones de mantenimiento | facility-condition.json | Incluye las recomendaciones generadas por Bedrock |
| Gestión de errores | Directorio errors/ | Registros de error de los documentos cuya extracción falló |

---

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Tiempo de espera agotado de la Lambda Discovery | Fallo de acceso al S3 AP | Comprobar la configuración de NetworkOrigin |
| Error de Textract | Configuración de Cross-Region incompleta | Comprobar la configuración de conexión a us-east-1 |
| Fallo en la detección de idioma | Mala calidad del escaneo | Se recomienda un escaneo de alta resolución |
| `AccessDenied` | Formato de ARN erróneo en la política de IAM | Comprobar el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}` |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Limpieza

```bash
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1
aws cloudformation delete-stack --stack-name fsxn-travel-demo --region ap-northeast-1
aws cloudformation wait stack-delete-complete --stack-name fsxn-travel-demo --region ap-northeast-1
```

---

*Este documento es una guía de producción de vídeos de demostración para presentaciones técnicas.*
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc20-demo/step-functions-graph-view.png)

## Guía de captura

### Preparación

```bash
# Crear el paquete de Lambda
cd solutions/industry/travel-document-processing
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

