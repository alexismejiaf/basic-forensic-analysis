# Análisis forense básico en un ecommerce con Stripe

El comercio marca el pedido ficticio `LAB-101` como pagado. El registro simulado del proveedor indica que todavía requiere un medio de pago. La decisión inicial es retener el despacho y preservar la evidencia.

El ejercicio usa un contenedor sin red ni puertos publicados. Lee registros sintéticos de solo lectura. La captura y la verificación de integridad ocurren en Docker. Las líneas `PASS` del segundo escenario representan los resultados esperados de pruebas de recuperación.

## Requisitos

- Docker con el comando `docker compose`. Docker Desktop lo incluye. En Linux está disponible como complemento de Docker Engine. [Instalar Docker Compose](https://docs.docker.com/compose/install/)
- Git para clonar el repositorio.

Comprueba que Docker esté iniciado y que Compose esté disponible.

```sh
docker info
docker compose version
```

## Demostración paso a paso

### 1. Clonar y validar

```sh
git clone https://github.com/alexismejiaf/basic-forensic-analysis.git
cd basic-forensic-analysis
docker compose config --quiet
```

### 2. Arrancar y revisar el incidente

```sh
docker compose up -d pagos
docker compose logs --no-color --timestamps pagos
```

La primera ejecución descarga Alpine si hace falta. Espera a que aparezcan las tres líneas del escenario. Si la salida todavía está vacía, repite el comando de registros.

Busca `estado=pagado`, `estado=requires_payment_method` y `alerta=estado_inconsistente`. La fecha que añade Docker corresponde a la ejecución. Las horas `09:00Z` a `09:02Z` pertenecen al caso ficticio. La letra `Z` indica UTC.

### 3. Capturar los registros y calcular SHA-256

Usa una carpeta nueva por ensayo. Si `ensayo-01` ya existe, cambia ese nombre antes de ejecutar el bloque. Comprueba que la captura contiene las tres líneas anteriores.

**macOS**

```sh
evidencia=evidencia/ensayo-01
(
  umask 077
  mkdir -p evidencia &&
    mkdir "$evidencia" &&
    docker compose logs --no-color --timestamps pagos > "$evidencia/pagos.log" &&
    shasum -a 256 "$evidencia/pagos.log" > "$evidencia/SHA256SUMS"
)
```

**Linux**

Usa el bloque de macOS y sustituye `shasum -a 256` por `sha256sum`.

**Windows PowerShell**

```powershell
$evidencia = 'evidencia/ensayo-01'
New-Item -ItemType Directory -Path evidencia -Force | Out-Null
New-Item -ItemType Directory -Path $evidencia -ErrorAction Stop | Out-Null
docker compose logs --no-color --timestamps pagos | Set-Content -Encoding utf8 "$evidencia/pagos.log"
(Get-FileHash "$evidencia/pagos.log" -Algorithm SHA256).Hash |
    Set-Content -Encoding ascii "$evidencia/SHA256.txt"
```

Para la cadena de custodia, registra el nombre del archivo, el origen, la fecha y hora UTC, quién lo recolectó y el hash. El hash permite comprobar si la copia conserva los mismos bytes desde la captura.

### 4. Contener el servicio

```sh
docker compose stop pagos
docker compose ps -a pagos
```

El servicio debe figurar como `Exited`. Esto representa la contención del componente afectado. En el caso del ecommerce, la medida inicial retiene los despachos de los pedidos en revisión.

### 5. Representar la erradicación y revisar la recuperación

En el caso de estudio, el equipo investiga y corrige la causa antes de recuperar el flujo de pagos. En la demo, el archivo de recuperación representa el escenario posterior a esa corrección.

```sh
docker compose --env-file escenarios/recuperacion.env up -d --force-recreate pagos
docker compose logs --no-color --timestamps pagos
```

Comprueba que aparecen cuatro líneas `PASS`. Corresponden a un pago confirmado, una firma inválida rechazada, un evento duplicado sin segunda entrega y la conciliación de `LAB-101` como pendiente.

### 6. Verificar la evidencia original

Ejecuta el bloque de tu plataforma en la misma terminal. La verificación debe devolver `OK`.

**macOS**

```sh
shasum -a 256 -c "$evidencia/SHA256SUMS"
```

**Linux**

```sh
sha256sum -c "$evidencia/SHA256SUMS"
```

**Windows PowerShell**

```powershell
$esperado = (Get-Content "$evidencia/SHA256.txt").Trim()
$actual = (Get-FileHash "$evidencia/pagos.log" -Algorithm SHA256).Hash
if ($actual -ne $esperado) { throw 'El SHA-256 no coincide' }
Write-Output 'SHA-256 OK'
```

### 7. Cerrar o repetir

```sh
docker compose down
```

Las capturas quedan en `evidencia/`. Para repetir el ejercicio, vuelve al paso 2 y crea una carpeta nueva en el paso 3.

## Archivos del laboratorio

| Archivo | Función |
| --- | --- |
| `compose.yaml` | Define el contenedor aislado que emite los registros. |
| `escenarios/incidente.log` | Contiene el pedido inconsistente y su alerta. |
| `escenarios/recuperacion.log` | Representa los resultados esperados de recuperación. |
| `escenarios/recuperacion.env` | Selecciona el registro de recuperación al recrear el servicio. |

Referencias técnicas. [NIST SP 800-61 Rev. 3](https://doi.org/10.6028/NIST.SP.800-61r3), [NIST SP 800-86](https://doi.org/10.6028/NIST.SP.800-86), [Docker Compose logs](https://docs.docker.com/reference/cli/docker/compose/logs/).
