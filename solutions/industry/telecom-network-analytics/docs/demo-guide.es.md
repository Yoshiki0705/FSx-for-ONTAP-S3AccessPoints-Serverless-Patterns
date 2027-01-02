# Análisis de redes de telecomunicaciones — Detección de anomalías en CDR y registros de red Demo Guide

🌐 **Language / 言語**: [日本語](demo-guide.md) | [English](demo-guide.en.md) | [한국어](demo-guide.ko.md) | [简体中文](demo-guide.zh-CN.md) | [繁體中文](demo-guide.zh-TW.md) | [Français](demo-guide.fr.md) | [Deutsch](demo-guide.de.md) | Español

## Executive Summary

Esta demo muestra una canalización de análisis automático de CDR (registros detallados de llamadas) y registros de equipos de red. Las estadísticas de tráfico con Athena y la detección de anomalías con Bedrock automatizan la detección temprana de fallos de red y los informes de cumplimiento.

**Mensaje clave de la demo**: la IA analiza automáticamente los CDR y los registros de red, detecta anomalías en tiempo real y genera automáticamente el informe diario.

**Duración estimada**: 3 a 5 minutos

---

## Target Audience & Persona

| Elemento | Detalles |
|------|------|
| **Puesto** | Ingeniero de operaciones de red / operador de NOC |
| **Trabajo diario** | Supervisión de la red, atención de fallos, análisis de tráfico, elaboración de informes de cumplimiento |
| **Desafío** | Detectar pronto anomalías en un gran volumen de CDR y registros, y automatizar los informes al regulador |
| **Resultado esperado** | Menor MTTR (tiempo medio de recuperación) y menor esfuerzo de elaboración de informes |

### Persona: Sr./Sra. Tanaka (ingeniero de operaciones de red)

- Procesa cada día millones de CDR y grandes cantidades de syslog
- «Quiero que el sistema detecte automáticamente las anomalías y revisar solo las alertas importantes»
- Quiere automatizar el informe mensual de calidad de la red para el regulador

---

## Demo Scenario: Detección de anomalías y automatización de informes en una red de telecomunicaciones

### Visión general del flujo de trabajo

```
CDR / registros de red  →  detección automática  →  análisis estadístico / detección de anomalías  →  informe diario
 (FSx for ONTAP)              S3 AP        Athena / Bedrock        S3 + alerta de SNS
```

---

## Procedimiento paso a paso de despliegue y verificación

### Step 1: Comprobar los requisitos previos

```bash
# Comprobar la versión de la AWS CLI
aws --version   # v2.x obligatoria

# Comprobar la versión de la SAM CLI
sam --version   # 1.x o superior

# Comprobar la versión de Python
python3 --version  # 3.9 o superior

# Comprobar las credenciales de AWS
aws sts get-caller-identity
```

### Step 2: Clonar el repositorio y cambiar de directorio

```bash
git clone https://github.com/Yoshiki0705/FSx-for-ONTAP-S3AccessPoints-Serverless-Patterns.git fsxn-s3ap-serverless-patterns
cd fsxn-s3ap-serverless-patterns/solutions/industry/telecom-network-analytics
```

### Step 3: Colocar los datos de ejemplo para la prueba

Colocar los datos de ejemplo en el volumen de FSx for ONTAP con la siguiente estructura:

```
/cdr/
  2026/06/02/morning.csv       # Archivo CDR (formato CSV)
  2026/06/02/afternoon.csv
  2026/06/02/evening.parquet   # Archivo CDR (formato Parquet)
/syslog/
  2026/06/02/router01.log      # Syslog en formato RFC 5424
  2026/06/02/switch01.log
```

**Datos de ejemplo de CDR (formato CSV)**:
```csv
caller_id,callee_id,duration_sec,timestamp,cell_tower_id
09012345678,09098765432,120,2026-06-02T09:15:30Z,TOWER-001
09087654321,09011112222,45,2026-06-02T09:16:00Z,TOWER-002
```

**Datos de ejemplo de Syslog (formato RFC 5424)**:
```
<34>1 2026-06-02T09:20:00Z router01 kernel - - link-down interface GigabitEthernet0/1
<165>1 2026-06-02T09:21:00Z switch01 system - - CPU utilization 85% exceeds threshold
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
# Compilación con SAM
# Requisito: se necesita AWS SAM CLI. sam build empaqueta automáticamente el código y la capa compartida.
sam build

# Desplegar (copiar samconfig.toml.example y editarlo)
cp samconfig.toml.example samconfig.toml
# Editar parameter_overrides en samconfig.toml

# O desplegar directamente
sam deploy \
  --stack-name fsxn-telecom-demo \
  --parameter-overrides \
    S3AccessPointAlias=<your-s3ap-alias> \
    S3AccessPointName=<your-s3ap-name> \
    VpcId=<your-vpc-id> \
    PrivateSubnetIds=<subnet-1>,<subnet-2> \
    NotificationEmail=<your-email@example.com> \
    CdrSuffixFilter=".csv,.asn1,.parquet" \
    AnomalyThresholdStdDev=3 \
    CapacityThresholdPercent=80 \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --region ap-northeast-1
```

### Step 5: Verificar el despliegue

```bash
# Comprobar el estado de la pila
aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].StackStatus" \
  --region ap-northeast-1

# Listar las funciones Lambda
aws lambda list-functions \
  --query "Functions[?contains(FunctionName, 'telecom')].FunctionName" \
  --region ap-northeast-1
```

### Step 6: Ejecutar el flujo de trabajo manualmente

```bash
# Obtener el ARN de Step Functions
STATE_MACHINE_ARN=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='WorkflowStateMachineArn'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Ejecutar el flujo de trabajo manualmente
EXECUTION_ARN=$(aws stepfunctions start-execution \
  --state-machine-arn $STATE_MACHINE_ARN \
  --region ap-northeast-1 \
  --query "executionArn" \
  --output text)

echo "Execution ARN: $EXECUTION_ARN"
```

### Step 7: Supervisar el estado de la ejecución

```bash
# Comprobar el estado de la ejecución
aws stepfunctions describe-execution \
  --execution-arn $EXECUTION_ARN \
  --query "status" \
  --region ap-northeast-1

# Comprobar el historial de ejecución por paso
aws stepfunctions get-execution-history \
  --execution-arn $EXECUTION_ARN \
  --region ap-northeast-1 \
  --output table
```

### Step 8: Comprobar los resultados de salida

```bash
# Obtener el nombre del bucket de salida
OUTPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name fsxn-telecom-demo \
  --query "Stacks[0].Outputs[?OutputKey=='OutputBucketName'].OutputValue" \
  --output text \
  --region ap-northeast-1)

# Comprobar el informe con la fecha de hoy
TODAY=$(date +%Y-%m-%d)
aws s3 ls s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/ --region ap-northeast-1

# Comprobar las estadísticas de tráfico de CDR
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/cdr-stats.json \
  - --region ap-northeast-1 | python3 -m json.tool

# Comprobar los resultados de la detección de anomalías
aws s3 cp \
  s3://${OUTPUT_BUCKET}/reports/daily/${TODAY}/anomalies.json \
  - --region ap-northeast-1 | python3 -m json.tool
```

### Step 9: Comprobar las métricas de CloudWatch

```bash
# Comprobar las métricas de estadísticas de procesamiento
aws cloudwatch get-metric-statistics \
  --namespace FSxN-S3AP-Patterns \ # allow:naming
  --metric-name SuccessCount \
  --dimensions Name=UseCase,Value=telecom-network-analytics \
  --start-time $(date -v-1H +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum \
  --region ap-northeast-1
```

---

## Lista de verificación

| Elemento verificado | Cómo comprobarlo | Resultado esperado |
|------------|---------|--------------|
| Detección de archivos CDR | Registro de ejecución de Step Functions | El paso Discovery devuelve el número de archivos CDR |
| Estadísticas de tráfico de Athena | Comprobar el bucket de S3 de salida | Se ha generado `cdr-stats.json` |
| Análisis de syslog | Registro de ejecución de Step Functions | El paso Log Analyzer se completa |
| Detección de anomalías | Comprobar `anomalies.json` | Incluye registros con marca de anomalía (según los datos de prueba) |
| Informe diario | Comprobar el bucket de S3 | `network-health.json` existe bajo `reports/daily/{today}/` |
| Alerta de SNS | Comprobar la recepción del correo | Solo llega un correo de notificación si hay una anomalía grave |

---

## Solución de problemas

| Síntoma | Causa | Solución |
|------|------|--------|
| Tiempo de espera agotado de la Lambda Discovery | Falla el acceso desde la VPC al S3 AP | Comprobar la configuración de NetworkOrigin. Con un AP Internet Origin, ejecutar fuera de la VPC o pasar por una NAT Gateway |
| Error de análisis de CDR | El formato del archivo no es el esperado | Comprobar el parámetro `CdrSuffixFilter`. El detalle del error se registra en `errors/cdr/` |
| Falla la consulta de Athena | Configuración del grupo de trabajo incompleta | Comprobar la configuración del grupo de trabajo de Athena y del bucket de resultados de consultas |
| Falla la llamada a Bedrock | Acceso al modelo no permitido | Habilitar el acceso al modelo en la consola de Bedrock |
| `AccessDenied` en el S3 AP | Formato de ARN erróneo en la política de IAM | Comprobar que se usa el formato `arn:aws:s3:{region}:{account}:accesspoint/{name}` |

> Si tiene problemas con el despliegue o la ejecución, consulte la [guía de despliegue](../../../../docs/en/deployment-guide.md#troubleshooting) común.
> Recoge los errores de despliegue habituales y, además, el síntoma «la ejecución termina bien pero el resultado está vacío», clasificados por síntoma.

---

## Storyboard (5 secciones / 3 a 5 minutos)

### Section 1: Problem Statement（0:00–0:45）

**Resumen de la narración**:
> Cada día se acumulan millones de CDR y registros de red. El análisis manual tarda en detectar anomalías, y elaborar los informes para el regulador también requiere esfuerzo.

**Key Visual**: lista de archivos CDR, estado de acumulación de archivos syslog

### Section 2: Data Discovery（0:45–1:30）

**Resumen de la narración**:
> EventBridge Scheduler inicia el flujo de trabajo cada día a las 00:00 UTC. La Lambda Discovery detecta automáticamente los archivos CDR y syslog a través del S3 AP.

**Key Visual**: grafo de Step Functions, registro de ejecución del paso Discovery

### Section 3: Traffic Analysis（1:30–2:30）

**Resumen de la narración**:
> El CDR Analyzer agrega las estadísticas de llamadas con Athena. Calcula el volumen de llamadas por franja horaria, la duración media de las llamadas y el pico de conexiones simultáneas.

**Key Visual**: resultados de consulta de Athena, gráfico de estadísticas de tráfico

### Section 4: Anomaly Detection（2:30–3:45）

**Resumen de la narración**:
> Bedrock compara con la línea base de 7 días y detecta anomalías superiores a 3σ. También detecta automáticamente desde el syslog eventos de link-down y fallos de equipos.

**Key Visual**: JSON de resultados de detección de anomalías, lista de eventos de fallo de equipos

### Section 5: Daily Report（3:45–5:00）

**Resumen de la narración**:
> La Lambda Report genera automáticamente el informe diario de estado de la red. Se guarda en S3 y, si hay una anomalía grave, se lanza una alerta de SNS. Los operadores solo tienen que comprobar y actuar.

**Key Visual**: JSON del informe de estado de la red, correo de notificación de SNS

---

## Limpieza

```bash
# Eliminar los datos del bucket de salida
aws s3 rm s3://${OUTPUT_BUCKET} --recursive --region ap-northeast-1

# Eliminar la pila
aws cloudformation delete-stack \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

# Esperar a que termine la eliminación
aws cloudformation wait stack-delete-complete \
  --stack-name fsxn-telecom-demo \
  --region ap-northeast-1

echo "Limpieza completada"
```

---

## Technical Notes

| Componente | Función |
|--------------|------|
| Step Functions | Orquestación del flujo de trabajo (Map State en paralelo) |
| Lambda (Discovery) | Detección de archivos CDR/syslog desde el S3 AP |
| Lambda (CDR Analyzer) | Análisis de CDR + estadísticas de tráfico de Athena |
| Lambda (Log Analyzer) | Análisis de Syslog RFC 5424 + detección de fallos de equipos |
| Lambda (Anomaly Detector) | Detección de anomalías de 3σ con Bedrock |
| Lambda (Report) | Generación del informe diario + alerta de SNS |

### Respaldo

| Escenario | Respuesta |
|---------|------|
| Falla la consulta de Athena | Registrar el error tras 3 reintentos con exponential backoff |
| Falla la inferencia de Bedrock | Notificar por SNS tras 3 reintentos con exponential backoff |
| Falla el análisis de CDR | Registrar el error en `errors/cdr/` y seguir procesando los demás archivos |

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


![Step Functions Graph View (SUCCEEDED)](../../../../docs/screenshots/masked/uc18-demo/step-functions-execution-succeeded.png)

## Guía de captura

### Preparación

```bash
# Crear el paquete de Lambda
cd solutions/industry/telecom-network-analytics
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

