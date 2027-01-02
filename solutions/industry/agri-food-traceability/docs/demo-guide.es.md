# Agricultura y alimentación — Análisis de imágenes aéreas de parcelas / gestión de documentos de trazabilidad Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Esta demo muestra una canalización que detecta anomalías de cultivos en imágenes de dron de terrenos agrícolas y clasifica automáticamente los documentos de trazabilidad. El análisis de vegetación con Rekognition/Bedrock y la extracción de la información de lotes con Textract/Comprehend automatizan la gestión de la seguridad alimentaria.

**Mensaje clave de la demo**: la IA detecta automáticamente anomalías de cultivos en las imágenes de dron, y clasifica y estructura automáticamente los documentos de trazabilidad por lote.

**Duración estimada**: 3 a 5 minutos

---

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **Puesto** | Director de control de calidad de una empresa agrícola / responsable de trazabilidad de un fabricante de alimentos |
| **Trabajo diario** | Supervisión de parcelas, gestión de certificados de origen, gestión de documentos de trazabilidad |
| **Desafío** | Gestión manual de un gran número de imágenes de parcelas y documentos de envío, detección temprana del riesgo de falsificación del origen |
| **Resultado esperado** | Análisis automático de imágenes aéreas y digitalización de los documentos de trazabilidad |

---

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

```bash
aws --version && sam --version && python3 --version
aws sts get-caller-identity
```

### Step 2: Clonar el repositorio y cambiar de directorio

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/agri-food-traceability
```

### Step 3: Colocar los datos de ejemplo para la prueba

```
/aerial/
  field-A/2026-06-01/drone-001.tiff   # GeoTIFF (con metadatos GPS)
  field-B/2026-06-01/drone-002.jpg    # JPEG with EXIF GPS
/traceability/
  harvest/lot-2026-001.pdf            # Registro de cosecha
  shipping/manifest-2026-001.pdf      # Manifiesto de envío
  inspection/cert-2026-001.pdf        # Certificado de inspección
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
sam deploy \
  --stack-name fsxn-agri-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Ejecutar el flujo de trabajo y comprobar los resultados

```bash
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-agri-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Lista de verificación

| Elemento verificado | Resultado esperado |
|------------|--------------|
| Detección de imágenes | Se detectan archivos GeoTIFF/JPEG |
| Análisis de anomalías de cultivos | Se clasifican las anomalías con confianza ≥ 0.70 |
| Ubicación sin verificar | Las imágenes sin GPS pasan a "location-unverified" |
| Extracción de trazabilidad | Se extraen el ID de lote, la fecha y el origen |
| Documentos de baja confianza | Los documentos < 0.80 pasan a "review-required" |
| Generación del informe | Se completa en 120 segundos |

---

## Limpieza

```bash
aws cloudformation delete-stack --stack-name fsxn-agri-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc21-demo/step-functions-graph-view.png)

## Guía de captura

### Preparación

```bash
# Crear el paquete de Lambda
cd solutions/industry/agri-food-traceability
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

---

## Documentación relacionada

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.
