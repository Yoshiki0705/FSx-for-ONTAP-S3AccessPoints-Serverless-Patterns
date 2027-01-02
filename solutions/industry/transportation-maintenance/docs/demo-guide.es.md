# Transporte y ferrocarril — Análisis de imágenes de inspección de equipos / gestión de informes de mantenimiento Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Esta demo muestra cómo detectar automáticamente indicadores de deterioro a partir de imágenes de inspección de equipos ferroviarios, con un mecanismo de detección con umbral bajo y marcado para revisión humana en infraestructuras críticas para la seguridad. También presenta la clasificación automática de la prioridad de mantenimiento según la tendencia de deterioro de 12 meses.

**Mensaje clave de la demo**: la IA detecta el deterioro en las imágenes de inspección y clasifica su gravedad. En infraestructuras críticas para la seguridad, un umbral bajo más la revisión humana obligatoria minimizan el riesgo de pasar por alto un hallazgo.

**Duración estimada**: 3 a 5 minutos

---

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **Puesto** | Jefe de mantenimiento de vía de una compañía ferroviaria / responsable de gestión de equipos de un operador de transporte |
| **Trabajo diario** | Inspección periódica de vehículos y vías, gestión de informes de mantenimiento, atención de incidencias |
| **Desafío** | La comprobación visual de las imágenes de inspección lleva tiempo y la consolidación de los informes de mantenimiento es manual |
| **Resultado esperado** | Detección automática de anomalías en las imágenes de inspección y estructuración de los informes de mantenimiento |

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
cd fsxn-s3ap-serverless-patterns/solutions/industry/transportation-maintenance
```

### Step 3: Colocar los datos de ejemplo para la prueba

```
/inspections/
  route-A/2026-06-01/
    track-section-01.jpg         # Vía general (umbral estándar 80 %)
    bridge-span-01.jpg           # Puente (umbral crítico para la seguridad 60 %)
    signal-unit-01.png           # Equipo de señalización (umbral crítico para la seguridad 60 %)
    rail-joint-01.tiff           # Junta de carril (umbral crítico para la seguridad 60 %)
/maintenance-reports/
  2026/06/report-route-A.pdf     # Informe de mantenimiento (PDF)
  2026/06/lifecycle-data.xlsx    # Datos del ciclo de vida (Excel)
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
  --stack-name fsxn-transport-demo \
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
  --stack-name fsxn-transport-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text --region ap-northeast-1)

aws stepfunctions start-execution --state-machine-arn $STATE_MACHINE_ARN --region ap-northeast-1
```

---

## Lista de verificación

| Elemento verificado | Resultado esperado |
|------------|--------------|
| Detección de imágenes | Las imágenes se detectan por ruta y fecha |
| Detección con umbral estándar | Las imágenes de vía general se detectan con el umbral del 80 % |
| Detección con umbral crítico para la seguridad | Los puentes, las señales y las juntas de carril se detectan con el umbral del 60 % |
| Marcado para revisión humana | Las detecciones < 90 % llevan `human_review_required: true` |
| Clasificación de gravedad | Cuatro niveles: critical/major/minor/observation |
| Marcado de baja resolución | Las imágenes < 1024×768 llevan `requires-reinspection` |
| Extracción de informes de mantenimiento | Se estructuran el historial de reparaciones y los datos del ciclo de vida |
| Clasificación por prioridad | Clasificación ordenada por gravedad × antigüedad del componente |

---

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Tiempo de espera agotado de Discovery | Fallo de acceso al S3 AP | Comprobar la configuración de NetworkOrigin |
| Sin resultado de Rekognition | Mala calidad de imagen | Comprobar resolución y contraste |
| Textract falla | Configuración de Cross-Region incompleta | Comprobar la configuración de conexión a us-east-1 |
| `AccessDenied` | Formato de ARN de IAM erróneo | Comprobar el formato del ARN del access point |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Limpieza

```bash
aws cloudformation delete-stack --stack-name fsxn-transport-demo --region ap-northeast-1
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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc22-demo/step-functions-graph-view.png)

## Guía de captura

### Preparación

```bash
# Crear el paquete de Lambda
cd solutions/industry/transportation-maintenance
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

