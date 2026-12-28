# Publicación segura de MiniShazam

Este proyecto usa datos locales. Antes de publicar, revisa tanto los archivos como
los mensajes de commit, nombres de ramas, capturas y datos de autor.

## Configuración por clon

Revisa primero [los hooks](.githooks/) y [el comprobador](scripts/check_publication.py).
Usa Python 3.13 y [Gitleaks](https://github.com/gitleaks/gitleaks/releases)
(probado con 8.30.1) en el PATH o en `.venv/bin/gitleaks`. El escáner es una
herramienta de desarrollo local. No se distribuye con la app.

```sh
git config --get core.hooksPath
git config --local core.hooksPath .githooks
git config --get user.email
```

Si ya hay hooks configurados, integra las comprobaciones sin reemplazar los
controles existentes. Para mantener privado tu correo usa la dirección
[noreply de tu cuenta](https://docs.github.com/en/account-and-profile/reference/email-addresses-reference)
en la configuración local de Git. Comprueba también los metadatos del autor y
del committer antes de publicar. Cambiar la configuración solo afecta al futuro.

## Archivos y controles

- Se admite texto UTF-8 de hasta 512 KiB por archivo en las rutas de código,
  documentación, pruebas y configuración enumeradas en el comprobador.
  Para añadir un tipo nuevo, revisa la necesidad, los derechos y el contenido,
  y actualiza la lista y las pruebas. La plantilla HTML sí es código fuente.
- Los tres WAV sintéticos originales se aceptan solo con su contenido
  conocido. Mantén FMA, grabaciones, bases, archivos comprimidos, informes
  de ejecución, CSV, visualizaciones generadas y capturas dentro de `data/`.
  Nunca publiques claves, archivos de entorno ni rutas personales.
- El control de commit lee el índice completo de Git. El control de push
  revisa los commits salientes y sus mensajes, incluidas versiones intermedias.
  También bloquea envíos directos a `main` y referencias distintas de ramas.
  Las ramas de revisión de un repositorio público también son públicas.
- Los hooks son locales, se pueden omitir y requieren activación en cada clon.
  No sustituyen las reglas de GitHub ni garantizan detectar toda información
  sensible. No compartas archivos pickle ni cargues índices de terceros.

## Revisión antes de enviar

1. Trabaja en una rama de revisión. Prepara solo rutas específicas con
   `git add -- ruta`. Revisa `git diff --cached --name-status`,
   `git diff --cached` y `git diff --cached --check`.
2. Ejecuta `python3 scripts/check_publication.py staged` y
   `python3 -m unittest discover -s tests` con el entorno activo.
   Verifica que el proyecto incluye los módulos nuevos de los que depende.
3. Antes del push, actualiza las referencias remotas y revisa
   `git log --format=fuller origin/main..HEAD` y
   `git diff --stat origin/main...HEAD`. Confirma el destino y solicita
   revisión por pull request solo después de aprobar lo que se hará público.
4. Si aparece un secreto, detén la publicación. Si estuvo expuesto, revócalo
   o rótalo y avisa al responsable por un canal privado. No pegues valores
   en issues, logs o capturas. Retirar un archivo en el siguiente commit
   conserva las versiones ya publicadas en el historial.

## Configuración remota y CI

La rama principal requiere PR también para el administrador, con cero
aprobaciones obligatorias y sin borrado ni push forzado. Dependabot tiene
activas las alertas y actualizaciones de seguridad. Actions requiere acciones
de GitHub fijadas por SHA completo y aprobación para ejecutar flujos de forks
externos. El token predeterminado es de lectura sin aprobación de PR.

El [flujo de CI](.github/workflows/ci.yml) se ejecuta en PR hacia main y en envíos a main.
Usa un runner efímero con permisos de lectura, sin credenciales persistentes ni
subida de artefactos. Verifica la instantánea, audita dependencias, ejecuta pruebas
y genera una base temporal solo con la demo sintética. Revisa el contenido del PR
antes de autorizar flujos externos. El código del PR puede modificar el propio
comprobador. Para fusionar se exige una rama actualizada y el resultado
correcto de `verify` emitido por GitHub Actions.

## Dependencias y datos

- `requirements.txt` incluye las ocho dependencias de la app. Las dependencias
  opcionales de la API local se fijan aparte en `requirements-lab.txt`.
  Para cada actualización revisa la versión y los hashes SHA-256 de las ruedas no
  retiradas en PyPI. Verifica en un entorno nuevo con los comandos del README
  y ejecuta `pip-audit --strict --disable-pip --no-deps -r requirements.txt -r requirements-lab.txt`
  desde un entorno de herramientas separado. Revisa los [avisos](docs/licencias.md).
- El micrófono se procesa en memoria. El evaluador de archivos escribe recortes
  temporales. Ejecuta el análisis con datos locales de confianza.
- Usa el laboratorio interactivo solo en un equipo de confianza. No publiques
  su puerto ni uses túneles. La API local no autentica a otros procesos del
  equipo y devuelve 256 muestras de la señal, nombres de pistas sin directorios
  ni extensiones y datos derivados del índice experimental. Usa archivos de
  confianza. Los extractos e índice se mantienen en memoria. La calibración
  opcional lee 24 WAV al arrancar desde un directorio local de confianza
  indicado por consola. Su endpoint solo admite un objeto vacío y devuelve
  recuentos agregados, sin rutas ni audio. El servidor solo sirve cuatro
  archivos de interfaz: `docs/lab.html`, `docs/lab.js`, `docs/lab.css` y el
  procesador de audio `docs/lab-mic.js`. No guardes resultados ni datos de
  audio en esas rutas.
- La fase 08 pide permiso al navegador únicamente al iniciar la captura.
  Envía fragmentos acumulativos PCM16 por HTTP a `127.0.0.1`. Solo
  `POST /api/live` admite audio, en bloques de medio segundo (máximo
  441 000 bytes por petición) y exige el origen local exacto. Los otros POST
  siguen limitados a 4096 bytes JSON. No se persiste la grabación. Detener
  o salir corta el flujo; una solicitud ya enviada puede terminar de procesarse.
  Los resultados derivados permanecen visibles hasta limpiarlos o cerrar la página.
  No captures audio de terceros sin su consentimiento.
- La fase 09 acepta por consola un directorio de índice local de confianza.
  Conserva `postings.bin` y `manifest.json` juntos bajo `data/`. Contienen
  huellas y nombres de pistas. El servidor mapea el índice en solo lectura;
  no lo reemplaces mientras esté en uso. Los resultados pueden incluir el
  nombre sin extensión y los votos de todas las pistas con coincidencias.
  No uses índices externos: la comprobación del formato no autentica los datos.
- La fase 10 procesa archivos locales de confianza. Solo la consola selecciona
  las carpetas, el informe y las pistas que se comparan. Los MP3 se decodifican
  en memoria mediante ffmpeg. Mantén informes y registros en `data/results/`;
  el registro incluye IDs y posiciones. La interfaz muestra estadísticas,
  perfiles de votos y, si se configura, los nombres sin extensión de dos pistas
  con sus tiempos de alineación. No se envían muestras de esa comparación.
- La fase 11 usa voz local de confianza con permiso de uso. Guarda la voz,
  los informes y los registros con IDs y posiciones en `data/results/`.
  La compresión y las mezclas se hacen en memoria. El navegador recibe
  recuentos agregados del informe y, en la demo, huellas visualizadas como
  picos y votos, no el audio de voz. Solo la consola elige archivos; la API
  permite seleccionar únicamente las condiciones preparadas al arrancar.
- La fase 12 reutiliza los permisos y límites de captura de la fase 08.
  Con el informe adaptativo se exponen también picos de la demo y recuentos
  del estudio. El último corte puede provocar hasta dos búsquedas extra en
  memoria; detener el micrófono no interrumpe una búsqueda ya iniciada.
  Los registros de evaluación incluyen IDs, posiciones y decisiones.
- La fase 13 guarda en local el plan de muestreo, metadatos, tiempos y
  resultados por pista. Mantén todo el directorio bajo `data/results/`.
  Reanuda únicamente tus propios estudios. La consola configura el único
  informe agregado que puede releer `GET /api/scale` (máximo 64 KiB).
  La etiqueta manual del micrófono se compara en la pestaña, sin enviarla
  ni incorporarla al estudio. Usa **Limpiar** al terminar la captura.
- La fase 14 usa un índice espectral auxiliar de confianza. Mantén sus
  descriptores, los IDs de entrada, los candidatos y los informes en
  `data/`. No sustituyas los archivos mientras estén mapeados. El manifiesto
  comprueba compatibilidad, no autentica el contenido. `POST /api/tuning`
  solo recibe un tipo de efecto y un entero acotado. Devuelve candidatos,
  estimaciones y tiempos, no muestras. La ruta de micrófono no cambia.
- La fase 15 reutiliza las búsquedas de la fase 08 y no añade rutas de
  captura. Solo la consola selecciona los dos informes locales de confianza.
  La interfaz recibe métricas agregadas de los estudios y la evidencia de
  la consulta en curso. Mantén las listas de IDs y los resultados por pista
  en `data/results/`. La etiqueta de comprobación no sale de la pestaña.
- La fase 16 reconstruye consultas desde estudios y fuentes locales de
  confianza. Conserva informes, IDs, mapas y capturas en `data/results/`.
  El servidor lee por consola un informe de hasta 256 KiB. Expone dos curvas,
  IDs y picos de hasta 13 comparaciones, no los audios de esos ejemplos.
  El deslizador no envía peticiones. No hay nuevas rutas de captura.
- La fase 17 procesa MP3 locales de confianza mediante ffmpeg. Guarda los
  índices de ocho segundos y sus manifiestos en `data/db/`; no los mezcles
  con el catálogo v1 ni los reemplaces durante la evaluación. Conserva listas
  de IDs, registros, informes y capturas en `data/results/`. La consola puede
  cargar un informe de hasta 64 KiB. El navegador recibe recuentos, claves,
  IDs y tiempos de la demostración, no los MP3 ni el índice completo.
- La lectura restringida de v2 bloquea referencias globales de Python, pero
  persiste el riesgo de consumo excesivo de recursos. No descargues ni importes
  bases externas. Consulta las [advertencias de Python](https://docs.python.org/3/library/pickle.html).
