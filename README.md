# Volante · Escuelas de manejo

Proyecto final de Desarrollo Web Full Stack II (tema 18, *Escuelas de manejo*).

Las escuelas de manejo agendan clases por teléfono, se les cruzan instructores y autos y no saben cuántas clases le quedan a cada alumno. **Volante** es una plataforma donde varias escuelas administran sus paquetes, su flota y su personal; sus alumnos compran paquetes en línea, presentan el examen teórico y agendan sus clases prácticas sin choques.

- **Sitio publicado:** https://volante.22130836.fs2.jcarlos19.com
- **Equipo:** Luis Mora Sosa (22130836) y Edwin Emiliano Guerrero Contreras (22131373).
- **Alcance:** base y módulo +2 (examen con preguntas al azar, tiempo límite y 3 intentos).

## Roles

| Rol | Dónde | Qué hace |
|---|---|---|
| Plataforma | grupo de Django con el permiso propio `escuelas.aprobar_escuela` | Aprueba o rechaza las escuelas registradas. |
| Dirección | membresía en una escuela | Paquetes, vehículos, banco de preguntas, invitaciones, indicadores; marca clases tomadas. |
| Recepción | membresía | Invita alumnos, agenda por ellos, cancela y reprograma, manda autos a mantenimiento, ve el avance de cada alumno. |
| Instructor | membresía | Ve sus clases, las marca como tomadas, escribe preguntas del examen y ve el avance de los alumnos (sin sus correos). |
| Alumno | membresía | Compra paquetes, presenta el examen, agenda, cancela y reprograma sus clases. |

### Nombre visible y privacidad

El registro pide nombre y apellidos, y cada quien los cambia en **Mi perfil** (`/cuentas/perfil/`). En todo el sitio y en los correos se muestra ese nombre (`UsuarioPersonalizado.nombre_visible`); quien todavía no lo tiene ve un aviso para agregarlo, y mientras tanto se muestra su nombre de usuario, nunca su correo. El correo solo lo ven dirección y recepción (Miembros, Instructores, al agendar por un alumno) y la plataforma al aprobar escuelas.

Cualquier usuario registra una escuela; queda pendiente hasta que la plataforma la aprueba. El dueño invita a su personal y a sus alumnos por correo con un enlace de un solo uso que vence a los 7 días. Desde **Miembros** se puede cancelar una invitación pendiente (`DeleteView` con `SuccessMessageMixin`): su enlace deja de servir; recepción solo cancela las de alumnos. Un usuario puede pertenecer a varias escuelas con roles distintos.

## Reglas del tema y dónde se cumplen

| Regla | Servidor | Base de datos |
|---|---|---|
| Cada clase necesita instructor y vehículo libres a esa hora, del tipo que eligió el alumno | `clases/reglas.py`: `elegir_instructor`, `elegir_vehiculo` | `UniqueConstraint` condicionales `instructor_libre`, `vehiculo_libre`, `alumno_sin_dos_clases_a_la_vez` |
| Sin examen teórico aprobado no hay prácticas | `revisar_alumno` usa `examen.reglas.aprobo_examen` | `un_solo_examen_aprobado` |
| Máximo 2 prácticas por día | `revisar_alumno` (día local; la cancelada a tiempo libera el lugar) | — |
| Cancelar con menos de 24 horas cuenta como tomada | `cancelar` (exactamente 24 h antes todavía es a tiempo) | — |
| Vehículo en mantenimiento: no se agenda y sus clases quedan por reprogramar | `vehiculo_a_mantenimiento`, `elegir_vehiculo` | — |
| Clases disponibles = compradas (pagadas) − consumidas | `saldo` | `compra_con_practicas_tiene_transmision` |
| +2: preguntas al azar por tema, tiempo límite en el servidor, 3 intentos con 24 h entre ellos | `examen/reglas.py` | `maximo_tres_intentos`, `numero_de_intento_unico` |

**Avance del alumno** (`/o/<escuela>/alumnos/`, dirección, recepción e instructores): examen, prácticas compradas, tomadas y disponibles, porcentaje de avance y próxima clase, en una sola consulta con subconsultas anotadas; búsqueda sin acentos y filtro por examen. El alumno ve su propio avance en el inicio de su escuela.

Lo que vence (invitaciones, intentos del examen) se calcula al consultarlo; nada se ejecuta solo. Las operaciones que compiten (agendar, iniciar un intento, aceptar una invitación) bloquean la fila con `select_for_update` y la base de datos rechaza lo que se cuele.

## Modelo de datos

13 modelos propios en 3 apps (`escuelas`, `clases`, `examen`), además del usuario personalizado de `cuentas`.

```mermaid
erDiagram
    Usuario ||--o{ Membresia : tiene
    Escuela ||--o{ Membresia : "miembros (M2M)"
    Escuela ||--o{ Invitacion : envia
    Escuela ||--o{ Paquete : vende
    Escuela ||--o{ Vehiculo : "flota"
    Escuela ||--o{ Compra : registra
    Escuela ||--o{ Clase : agenda
    Paquete ||--o{ Compra : "se compra en"
    Usuario ||--o{ Compra : "alumno"
    Usuario ||--o{ Clase : "alumno / instructor"
    Vehiculo ||--o{ Clase : "se usa en"
    Clase ||--o{ HistorialClase : "cambios de estado"
    Escuela ||--o{ Tema : ""
    Tema ||--o{ Pregunta : agrupa
    Pregunta ||--o{ Opcion : "una correcta"
    Intento }o--o{ Pregunta : "M2M por Respuesta"
    Usuario ||--o{ Intento : presenta
```

- **Membresía** es la tabla intermedia de la relación muchos a muchos entre usuarios y escuelas, con el rol: así un usuario es alumno en una escuela e instructor en otra.
- **Compra** copia el precio y las clases del paquete: si el paquete cambia después, lo comprado no.
- **Clase** guarda la transmisión que pagó el alumno; el vehículo asignado siempre es de ese tipo.
- **Intento** y **Pregunta** se unen por **Respuesta**, que guarda el orden y la opción elegida.
- Los objetos privados usan UUID en sus URL; las escuelas, su slug (`/o/autoescuela-centro/...`).

### Aislamiento entre escuelas

Está resuelto en un solo lugar: `escuelas/mixins.py`. Toda vista bajo `/o/<slug>/` hereda `MiembroEscuelaMixin`, que responde 404 si no eres miembro y 403 si tu rol no está en `roles`, y filtra `get_queryset()` por la escuela. Un objeto de otra escuela responde 404 aunque se conozca su UUID.

### Flujo de una clase

```mermaid
stateDiagram-v2
    [*] --> Agendada: alumno o recepción
    Agendada --> Tomada: su instructor o dirección, ya iniciada
    Agendada --> Cancelada: alumno, recepción o dirección (24 h o más antes)
    Agendada --> CanceladaTarde: lo mismo con menos de 24 h
    Agendada --> PorReprogramar: el vehículo entra a mantenimiento
    PorReprogramar --> Agendada: nueva hora, instructor y vehículo libres
    PorReprogramar --> Cancelada: sin castigo
```

Cada cambio queda en `HistorialClase`: quién, cuándo, de qué estado a cuál y un comentario. Una transición inválida enviada a mano se rechaza.

## Pagos, correos, archivos, búsqueda y panel

- **Stripe Checkout** con tarjeta y OXXO (`clases/pagos.py`). El monto sale del paquete guardado. El webhook verifica la firma; si Stripe repite un evento no se duplica nada (`update()` solo sobre compras pendientes). OXXO queda pendiente hasta `async_payment_succeeded`.
- **Correos en texto y HTML:** invitación, escuela revisada, pago confirmado, clase agendada, clase cancelada y clase por reprogramar.
- **Archivos:** logos y fotos con miniatura generada con Pillow; tarjeta de circulación validada como PDF de verdad (extensión, tamaño y primeros bytes).
- **Búsqueda:** directorio público (`/directorio/`) y lista de clases, sin acentos (`unaccent`), con filtros combinables y paginación que los conserva.
- **Panel de indicadores** por mes para dirección: ingresos, clases por estado, por instructor y uso de cada vehículo, con `annotate` y `aggregate`.
- **Ingreso con redes sociales** (allauth): Discord, GitHub, GitLab y Google. Cada botón aparece solo si su proveedor tiene llaves en el `.env` (`DISCORD_CLIENT_ID`, `GITHUB_CLIENT_ID`, …). En el menú de la cuenta, **Cuentas conectadas** liga o desliga redes. Cerrar sesión pide confirmación y solo sale por POST.
- **Rendimiento:** `assertNumQueries` en todas las listas, índices en lo que se filtra y el directorio en caché con Redis; la caché se invalida con señales al cambiar escuelas, paquetes o vehículos.

## Desarrollo

```
$ cp .env.ejemplo .env
$ python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # pégala en SECRET_KEY
$ docker compose up -d --build
$ docker compose exec web python manage.py migrate
$ docker compose exec web python manage.py crear_grupos
$ docker compose exec web python manage.py createsuperuser
```

Abre http://127.0.0.1:8000/. Los correos aparecen en `docker compose logs web`.

**Datos de ejemplo.** Registra una escuela desde el sitio, apruébala en *Por aprobar* y carga sus paquetes, cinco vehículos con foto y tarjeta, y 18 preguntas del examen:

```
$ docker compose exec web python manage.py cargar_demo autoescuela-centro
```

**Redes sociales en tu computadora.** Registra una aplicación de desarrollo en cada proveedor con la URL de retorno `http://127.0.0.1:8000/cuentas/<proveedor>/login/callback/` (`discord`, `github`, `gitlab` o `google`) y pon su client ID y su secreto en el `.env`. En producción se registra otra aplicación con `https://volante.22130836.fs2.jcarlos19.com/cuentas/<proveedor>/login/callback/`.

**Formato y dependencias.** El código está formateado con Black (`black .`). `pip-audit -r requirements.txt` no encuentra vulnerabilidades conocidas (Django 5.2.20 LTS, Pillow 13.0.0, certifi 2026.10.18 y oauthlib 4.0.1).

**Stripe en tu computadora.** Pon tus llaves de prueba en `STRIPE_SECRET_KEY` y `STRIPE_WEBHOOK_SECRET` y agrega `COMPOSE_PROFILES=stripe` al `.env`: se levanta Stripe CLI y reenvía los eventos a `/pagos/webhook/`.

### Pruebas

```
$ docker compose exec web python manage.py test
```

Cada vista protegida se prueba con cada rol, con un miembro de otra escuela y con un usuario anónimo (la tabla completa de 23 páginas está en `clases/tests/test_matriz_roles.py`), el aislamiento entre escuelas, cada regla con sus casos límite (horas que se tocan, exactamente 24 h, el último intento, doble envío, datos alterados) y el webhook, incluido el evento repetido. GitHub Actions las corre con cada `git push`.

## Producción

En el servidor de OCI, en `/srv/escuelas-manejo` (puertos 8020 y 8021):

```
$ bash deploy/preparar_env.sh volante.22130836.fs2.jcarlos19.com   # .env con claves nuevas
$ bash deploy/poner_variable.sh STRIPE_SECRET_KEY                   # pide el valor sin mostrarlo
$ bash deploy/poner_variable.sh STRIPE_WEBHOOK_SECRET
$ docker compose up -d --build
$ docker compose exec web python manage.py migrate
$ docker compose exec web python manage.py crear_grupos
$ docker compose exec web python manage.py createsuperuser
```

Nginx con `deploy/volante.conf` y `certbot --nginx`; después se activan en el `.env` `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `SESSION_COOKIE_SECURE` y `CSRF_COOKIE_SECURE`; con HSTS activo también se activan `SECURE_HSTS_INCLUDE_SUBDOMAINS` y `SECURE_HSTS_PRELOAD`, y `check --deploy` queda limpio. Los errores llegan por correo a `ADMINS`. PostgreSQL tiene healthcheck y Django espera a que esté listo.

**Respaldo diario con cron** (`deploy/respaldar.sh`, base de datos y archivos, 7 días):

```
$ cp deploy/respaldar.sh ~/respaldar-volante.sh
$ (crontab -l 2>/dev/null; grep -v "^#" deploy/crontab) | crontab -
```

**Restaurar** (primero respalda lo actual):

```
$ bash deploy/restaurar.sh ~/respaldos-volante/volante-AAAA-MM-DD.sql.gz ~/respaldos-volante/media-AAAA-MM-DD.tgz
```

Cada actualización: pruebas, commit y push; en el servidor `git pull`, `docker compose up -d --build` y `migrate`.

## Créditos de las fotos de ejemplo

Las fotos de `clases/datos/vehiculos/` vienen de Wikimedia Commons, reducidas a 1280 px, y se usan con su licencia:

| Vehículo | Foto | Autor | Licencia |
|---|---|---|---|
| Nissan Versa | [2020 Nissan Versa SR front NYIAS 2019](https://commons.wikimedia.org/wiki/File:2020_Nissan_Versa_SR_front_NYIAS_2019.jpg) | Kevauto | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| Chevrolet Aveo | [CHEVROLET AVEO SEDAN (T300)](https://commons.wikimedia.org/wiki/File:CHEVROLET_AVEO_SEDAN_(T300).jpg) | Dinkun Chen | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| Volkswagen Vento | [2022 Volkswagen Vento 2.0 GLI](https://commons.wikimedia.org/wiki/File:2022_Volkswagen_Vento_2.0_GLI.jpg) | Maxi-Napo-99 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) |
| Kia Rio | [Kia Rio4 1.4 EX sedan 2023](https://commons.wikimedia.org/wiki/File:Kia_Rio4_1.4_EX_sedan_2023.jpg) | RL GNZLZ | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0) |
| Toyota Yaris | [Toyota Yaris 1.5E Sedan 2021](https://commons.wikimedia.org/wiki/File:Toyota_Yaris_1.5E_Sedan_2021_(52677028712).jpg) | RL GNZLZ from Chile | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0) |

Las tarjetas de circulación de ejemplo dicen "documento de ejemplo, sin validez oficial".
