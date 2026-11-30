# Análisis forense básico en un ecommerce con Stripe

El ejercicio genera **5,000 pedidos y 5,000 registros de pago sintéticos** de un día. Una importación histórica dejó 12 pedidos marcados como pagados en la tienda. Sus pagos en el proveedor simulado todavía requieren un medio de pago.

## Por qué usar Docker

Cada paso se ejecuta en un contenedor nuevo con la misma versión de Python y SQLite. Un volumen conserva los pedidos, las retenciones y los cambios entre ejecuciones. Las capturas CSV quedan en la computadora para poder revisarlas y verificar sus hashes. El contenedor ejecuta el escenario sin red ni puertos publicados. [Volúmenes de Docker](https://docs.docker.com/engine/storage/volumes/)

## Requisitos

Git y Docker con el comando ``docker compose``. En Windows, usa contenedores Linux. [Instalar Docker Compose](https://docs.docker.com/compose/install/)

```sh
git clone https://github.com/alexismejiaf/basic-forensic-analysis.git
cd basic-forensic-analysis
mkdir evidencia
docker compose config --quiet
```

Si la carpeta ``evidencia`` ya existe, reutilízala. La primera ejecución descarga la imagen de Python.

## Demostración paso a paso

### 1. Preparar el día de operaciones

```sh
docker compose run --rm -T --interactive=false forense iniciar
```

El resultado esperado es **5,000 pedidos y 5,000 registros de pago**. Volver a ejecutar ``iniciar`` conserva el estado del ensayo. Los datos del comercio y del proveedor están en tablas separadas de SQLite.

### 2. Exportar el día completo

```sh
docker compose run --rm -T --interactive=false forense exportar dia-01 --desde 2026-11-30T00:00:00Z --hasta 2026-12-01T00:00:00Z
```

``evidencia/dia-01/`` contiene ``pedidos.csv``, ``pagos.csv``, ``eventos.csv``, el intervalo de captura y ``SHA256SUMS``. El inicio se incluye y el final es exclusivo. Usa un nombre nuevo para otra captura.

### 3. Identificar las transacciones que se investigarán

```sh
docker compose run --rm -T --interactive=false forense analizar dia-01
```

La regla busca pedidos que la tienda da por pagados y los cruza con el proveedor mediante el ``PaymentIntent``. Marca los que carecen de confirmación o tienen diferencias de importe o moneda. Los 5,000 registros del caso producen **12 hallazgos**. La salida muestra hora UTC, pedido, referencia del pago, estado y origen del cambio. Todos apuntan a ``lote-0900``.

La primera línea identifica ``LAB-101`` y ``pi_demo_101``. Puedes consultar el estado y el historial de ese pedido:

```sh
docker compose run --rm -T --interactive=false forense pedido LAB-101
```

Si ya tienes una alerta con hora, también puedes exportar el intervalo acotado y aplicar la misma regla:

```sh
docker compose run --rm -T --interactive=false forense exportar ventana-01 --desde 2026-11-30T09:00:00Z --hasta 2026-11-30T09:15:00Z
docker compose run --rm -T --interactive=false forense analizar ventana-01
```

### 4. Contener solo los pedidos afectados

```sh
docker compose run --rm -T --interactive=false forense contener dia-01
docker compose run --rm -T --interactive=false forense pedido LAB-101
docker compose run --rm -T --interactive=false forense despachar LAB-102
```

La primera ejecución retiene los **12 pedidos discrepantes**. ``LAB-101`` queda ``retenido``. El ejercicio registra el despacho legítimo de ``LAB-102`` mientras se investiga el lote. Repetir ese último comando informa cero entregas adicionales.

### 5. Erradicar la causa simulada

```sh
docker compose run --rm -T --interactive=false forense erradicar
docker compose run --rm -T --interactive=false forense pedido LAB-101
```

El historial del backend vincula los cambios a la importación histórica. El laboratorio deshabilita el lote en SQLite y corrige el estado del pago de los 12 pedidos a ``pendiente``. Los pedidos siguen retenidos hasta conciliarlos.

### 6. Recuperar y verificar

```sh
docker compose run --rm -T --interactive=false forense recuperar dia-01
docker compose run --rm -T --interactive=false forense pedido LAB-101
docker compose run --rm -T --interactive=false forense verificar dia-01
```

La recuperación coteja estado, importe y moneda con el proveedor simulado. Se esperan **12 pedidos conciliados como pendientes de pago**, **0 retenidos sin resolver** y **SHA-256 OK**. ``LAB-101`` queda pendiente de pago y su historial conserva las acciones ejecutadas. Las capturas originales siguen disponibles para la revisión.

### Repetir con datos nuevos

Usa el prefijo ``docker compose -p forense-ensayo-02`` en cada comando, incluido ``iniciar``, y elige nuevos nombres de captura. Cada proyecto tiene su propio volumen.

## Alcance del ejercicio

El escenario representa una jornada de operaciones y usa referencias y estados sintéticos del proveedor. El volumen conserva los cambios reales del laboratorio. Los pasos validan la identificación, la contención selectiva y la conciliación en el conjunto simulado. [Estados de PaymentIntent](https://docs.stripe.com/api/payment_intents/object) · [Respuesta a incidentes de NIST](https://doi.org/10.6028/NIST.SP.800-61r3)
