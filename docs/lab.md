# Laboratorio interactivo

Sigue el [arranque local](../README.md#interactive-lab-optional). La interfaz
envía parámetros a FastAPI y dibuja el resultado calculado en Python. No usa
servicios externos ni carga de archivos desde el navegador. Solo la fase 08
ofrece micrófono. En las fases 01 a 06 la consulta dura un segundo y el índice
usa hasta tres segundos por pista en memoria. Para
cambiar de pista, detén el servidor y arráncalo con otro `--wav`. Usa `--port`
si el puerto predeterminado está ocupado.

## 01 · Señal

- **Aliasing**. Un seno de 6000 Hz muestreado a 8000 Hz aparece en 2000 Hz.
  Prueba 16000 Hz. Los tonos se generan en la rejilla elegida, mientras que
  el WAV se remuestrea con filtrado polifásico antes de añadir ruido.
- **Fuga espectral**. Compara una ventana rectangular con Hann, Hamming y
  Blackman. Observa la anchura del máximo y los lóbulos laterales. En tonos
  estables se muestra la ventana central. Para pulsos y WAV se toma el máximo
  por frecuencia entre todas las ventanas.
- **Dos frecuencias**. Aumenta N, sin cambiar la tasa de muestreo. Compara con
  **Relleno con ceros**, donde la FFT crece pero el tiempo observado no.
  La distancia entre filas es `tasa / tamaño FFT`. La FFT admite hasta 4096
  muestras. Al aumentar N se limita automáticamente el relleno.
- **Dos pulsos**. Reduce N y el salto para distinguir dos eventos separados
  por 50 ms en el espectrograma. El salto es un número entero de muestras.
  El solapamiento se recalcula como `100 × (1 − salto / N)`.

## 02 · Constelación

Compara cinco criterios sobre máximos de 3 × 3 con umbral estricto en dB.
Se quita el interior de las mesetas como en el motor de referencia. La opción
adaptativa exige también un margen sobre la mediana de cada columna. Regiones
limita el número por bloque de 8 columnas y 32 filas. Prominencia aproxima
el contraste contra la media local de 9 × 9, no la prominencia topográfica.
Supresión conserva primero los máximos más intensos y excluye vecinos cercanos.

Selecciona **Supervivencia** y sube el ruido. Es ruido gaussiano aditivo con
semilla 42 y desviación estándar σ en unidades de amplitud, no en dB.
Los puntos conservados coinciden exactamente en tiempo y frecuencia con el
análisis sin ruido usando los mismos parámetros. La vista limita cada conjunto
a los 1500 puntos más intensos después del filtrado y avisa si aplica el límite.
El color del espectrograma usa máximos agrupados y escala de −100 a 0 dB.
El detector opera antes de reducir la resolución de la imagen.

## 03 · Huellas

Selecciona un ancla y mueve los límites temporales (saltos), el ancho de banda
(filas) y el máximo de destinos. El rectángulo se recorta al área visible.
Los candidatos se ordenan por tiempo y frecuencia. Solo cuentan los que entran
en la zona, incluidos los bordes. Con espera cero se admiten pares simultáneos.

Agrupar filas y saltos aplica división entera antes de empaquetar
`(f1 << 24) | (f2 << 12) | dt`. Las repeticiones son pares menos claves únicas.
La cifra por agrupación cuenta cuántas claves distintas se pierden respecto a
esos mismos pares sin cuantizar. Los bytes estiman solo el almacenamiento
compacto del entero, no el consumo real del índice.

## 04 · Índice invertido

Los WAV se leen al arrancar. La referencia de origen contiene hasta tres
segundos e intenta situar la consulta a un segundo de su comienzo, sin salirse
del archivo. En los tonos, la referencia es la señal sintética limpia de un
segundo. Para las demás pistas se toman los primeros tres segundos como máximo.
Usa hasta tres opciones `--compare` o las demos B y C por defecto. Los archivos
repetidos por ruta se omiten. El número junto al nombre distingue pistas homónimas.

La API recalcula un índice experimental en memoria con los mismos parámetros
de análisis y emparejamiento. El ruido afecta solo a la consulta. Solo se envían
las listas de apariciones de claves de la consulta. Cada aparición almacena
pista y tiempo de ancla. La estimación de espacio supone 5 bytes por clave
y 4 por aparición, sin medir el diccionario ni la memoria real de Python.

Pulsa una huella en la fase 03 o mueve el control de la fase 04. La cobertura
es la fracción de pistas incluidas que contienen la clave, no una probabilidad
de acierto. La diferencia entre las columnas de aparición y de consulta es el
desfase propuesto en saltos. No es el intervalo entre los dos picos del par.

## 05 · Reconocimiento

**Acumular hasta aquí** incluye la huella seleccionada. **Reproducir** avanza
por orden de ancla, no reproduce audio. Cada aparición aporta un voto por
pista y desfase exacto. El máximo por pista es su puntuación. Las coordenadas
idénticas se dibujan una sola vez pero conservan la multiplicidad de los votos.
La tabla ordena empates por ID y señala empates en el primer puesto. Los
gráficos siguen al líder o a la pista elegida. **Inspeccionar huella** vuelve
a la última clave procesada. Retroceder reconstruye los votos desde cero.

El recorrido se detiene antes de superar 200 000 votos y anuncia si el
resultado es parcial. El tiempo de ancla no mide latencia ni la duración de
audio necesaria: la consulta completa se analiza antes de iniciar el recorrido.
El desfase se mide desde el inicio del extracto de referencia, no del WAV completo.

Con los tres WAV del ejemplo del README, selecciona **WAV local** y **Final**.
Después excluye el origen y repite. Un candidato equivocado puede superar el
umbral de cinco votos. No uses este ensayo como calibración de la app.

## 06 · Robustez

Selecciona **WAV local**, prueba **Sala con eco** o **Altavoz saturado** y
compara las constelaciones y los votos finales. **Quitar efectos** conserva
los parámetros de análisis. El ruido de las fases 01, 02 y 06 es el mismo.
El origen y la tabla de referencia siempre usan la señal limpia.

La consulta pasa por cinco reflexiones discretas (23 a 173 ms, no una sala
medida), un filtro paso bajo Butterworth de cuarto orden (0 lo desactiva),
recorte simétrico respecto al pico absoluto y ruido aditivo, en ese orden.
Un recorte del 75 % deja el techo al 25 % del pico. Las curvas muestran la
raíz de la media de cuadrados (RMS) de cada bloque de 20 ms. Para los picos
se compara la celda exacta; para las huellas, la clave y el tiempo de ancla.
Si una aparición se repite, solo se conservan las repeticiones comunes.
No son votos: la búsqueda también considera otros desfases en el catálogo.

## 07 · Calibración y ROC

**Ejecutar 96 consultas** usa el motor original, no los parámetros interactivos.
Con `--calibration-dir`, al arrancar se eligen 24 archivos de la lista ordenada
de WAV locales sin reemplazo (semilla 730). Se toman dos segundos centrales por
archivo y se rechazan fragmentos idénticos. Usa una grabación distinta por WAV:
no se detectan ediciones de la misma canción. Sin ese parámetro se generan
24 mezclas de barridos de frecuencia, incluso si se especificó `--wav`.

Cada mitad tiene seis referencias limpias en un índice propio y otras seis
pistas ausentes. Se consulta un segundo por pista, con inicio aleatorio
reproducible (semillas 731 y 732). A la versión limpia se suman tres versiones
con el mismo ruido gaussiano escalado por RMS para obtener 20, 10 y 0 dB de SNR.
A 0 dB la potencia del ruido iguala la de la señal. La calibración se cancela
si un fragmento supera 12 000 picos o una consulta supera un millón de votos.
Solo se conserva en caché el informe agregado, no los índices.

El control recorre los umbrales enteros que cambian la decisión en el grupo
de ajuste, además de 5 como referencia. Se acepta un máximo **mayor o igual**
al umbral; sin votos se rechaza. El desempate de pista sigue al motor original.

- La curva ROC muestra la proporción de desconocidas aceptadas (FP / negativas)
  frente a la sensibilidad (VP / positivas). La línea discontinua es la diagonal.
- La precisión es VP / (VP + FP); no se define si no hay aceptaciones.
  Aquí VP significa aceptar una pista conocida, incluso con una identidad
  equivocada. Las identificaciones correctas se cuentan por separado.
- El umbral sugerido minimiza FP + FN en ajuste. En empate se prefieren menos
  FP y luego el menor umbral. La segunda mitad evalúa esa decisión fija.

Cada pista se consulta cuatro veces. Ni las 48 consultas de prueba son
independientes ni un catálogo de seis pistas representa la base completa.
No se modifica el umbral de la aplicación.

## 08 · Reconocimiento en vivo

Abre [En vivo](http://127.0.0.1:8765/#listen). Prueba primero **Demo sin
micrófono**. No reproduce el WAV: analiza desde `--start` en pasos de medio
segundo hasta completar cinco segundos o agotar los bloques disponibles.
Después reproduce una de las pistas de la tabla en un altavoz, pulsa
**Iniciar micrófono** y concede permiso. **Detener** corta la captura;
**Limpiar** retira la última visualización. Al ocultar la pestaña se detiene.
Si el navegador no permite AudioWorklet a 44 100 Hz, usa la demo.

El índice de esta fase usa el motor original y un máximo de 30 segundos por
archivo. El tramo de `--wav` comienza en `--start` o antes si no quedan 30 s.
Cada `--compare` comienza en cero. El índice no usa `--calibration-dir`, la
base de la app ni los ajustes de las fases anteriores.

El navegador envía al servidor local PCM16 mono a 44 100 Hz. Cada actualización
recalcula la consulta desde cero con todo lo oído: no suma resultados de
ventanas solapadas. Si una petición sigue en curso se usa el corte más reciente
al terminar. Cambiar el borde final puede cambiar los picos y sus pares, así
que los votos no siempre crecen. La constelación resalta los últimos 500 ms y
ajusta el eje vertical. Si hay más de 3000 picos se dibuja una muestra.

El histograma cuenta los votos por desfase de la pista líder. El máximo es
su puntuación. El inicio estimado suma al inicio del tramo el desfase en
saltos multiplicado por `512 / 44100`. Se muestran los empates y se conserva
el umbral de 5 votos de la app. Una pista no indexada puede superarlo.
Para acotar el trabajo, se rechazan referencias con más de 75 000 picos y
consultas que superen 25 000 picos o un millón de votos.

## 09 · Catálogo

Sigue el [arranque con índice compacto](../README.md#full-catalog-optional).
En **Probar demo**, la fase 08 calcula los cortes crecientes y la fase 09
busca solo el último corte en el catálogo completo. **Iniciar micrófono**
también lo hace al completar cinco segundos. No se necesita otra grabación.
Un resultado provisional de la fase 08 solo considera su tabla pequeña.

Cada aparición ocupa ocho bytes: clave v2 de 36 bits, ID de pista de 10 bits
y tiempo de ancla de 16 bits, con dos bits sin usar. Se utiliza la detección
original y una versión vectorizada del emparejamiento. El índice se ordena
por clave, pista y tiempo. Para cada clave de consulta se localiza su rango
mediante búsqueda binaria. Cada aparición vota por una pista y un desfase,
incluidas las repeticiones. Los votos se procesan en lotes. Se rechazan
consultas de más de 50 millones de votos en vez de presentar resultados parciales.

La tabla ordena por máximo de votos en un desfase y desempata por ID como
`recognise_topk`. Si hay varios desfases máximos se presenta el menor.
Las filas de 300 y 500 pistas usan las primeras rutas ordenadas del mismo
índice cuando existen. El tiempo corresponde a una sola búsqueda completa,
no a tres ejecuciones. La caché de disco puede cambiar mucho esa medición.

Prueba **Retirar la pista de la demo**: se quita su ID de las tablas sin
recalcular los votos independientes de otras pistas. Si un rival alcanza
el umbral hay una falsa aceptación por ID. Sube el umbral por encima del
máximo para rechazar la consulta. Es una simulación, no una estimación
de la tasa de error en canciones desconocidas. El origen se infiere
por el nombre del WAV sin extensión; otras grabaciones pueden compartir
contenido. Para el micrófono no hay etiqueta conocida y la opción se desactiva.

## 10 · Confianza y discriminación

Abre [la comparación](http://127.0.0.1:8765/#discrimination) con el índice
de la fase 09. Ejecuta **Analizar demo** y después **Retirar la pista de la
demo** en la sección anterior. Compara la altura y la dispersión del primer
y segundo candidato. Cada barra conserva el máximo de 32 desfases. Los ejes
verticales son independientes; compara también las cifras. Ambos métodos
usan el mismo ranking compacto y el umbral original de cinco votos. En un
empate el original puede aceptar sin discriminar entre los líderes.

La regla experimental solo acepta si también alcanza dos mínimos:

- Ventaja relativa: `100 × (máximo − segundo) / máximo`. Si no hay rival,
  el segundo vale cero. Sin votos se rechaza.
- Concentración: `100 × máximo / votos totales del líder`. No es una
  probabilidad y no depende del número de votos de las demás pistas.

Sin informe se usan 25 % y 1 % como ejemplos. Con un [informe local](../README.md#confidence-experiment-optional),
**Restaurar regla** recupera el ajuste. Mover los controles no recalcula el
informe ni cambia la aplicación. El servidor verifica que el identificador
del manifiesto y los recuentos sean compatibles, no el contenido del audio.

El evaluador elige sin reemplazo dos grupos de igual tamaño. En cada uno
usa `--per-class` WAV indexados y otros tantos WAV o MP3 con IDs ausentes
del catálogo. El ID es el nombre sin extensión; una grabación compartida
entre distintos archivos no queda descartada. Se toma un fragmento aleatorio
de cinco segundos por pista, sin efectos, usando la misma semilla de selección.
La primera mitad ajusta las combinaciones de ventaja (10, 25, 50, 75, 90 %)
y concentración (0,5, 1, 2, 5, 10, 20 %). Se minimiza la suma de ID erróneas,
rechazos de conocidas y aceptaciones de desconocidas. En empate se prefieren
menos falsas aceptaciones, menos ID erróneas y luego menores mínimos en ese
orden. La segunda mitad prueba la regla fija sobre el mismo catálogo completo.
Comparar estas dos reglas no demuestra que sean mejores que cualquier otro
umbral de votos. Hace falta otra prueba para evaluar cambios posteriores.

Para investigar coincidencias entre archivos usa `--inspect-pair` y
`--start-sample`. El análisis local busca la mayor similitud coseno absoluta
al desplazar cinco segundos de la primera señal sobre la segunda. Informa el
coseno con su signo y comprueba la igualdad exacta de las muestras mono
remuestreadas. La coincidencia solo se refiere a ese tramo, no a canciones
completas. Este caso no se usa para elegir la regla.

## 11 · Robustez acústica

Abre [la prueba](http://127.0.0.1:8765/#robustness) tras generar el
[informe local](../README.md#acoustic-robustness-optional). El evaluador
reconstruye los dos grupos de la fase 10 con su semilla y excluye sus IDs.
Para que esto funcione, usa las mismas carpetas sin añadir ni quitar archivos.
El manifiesto identifica el catálogo, no el conjunto de pistas ausentes.
Cada pista nueva aporta un solo fragmento de cinco segundos y seis consultas:

| Condición | Qué cambia en la consulta |
| --- | --- |
| Limpia | Nada. Es la referencia de las otras cinco. |
| Ambiente | Ruido gaussiano filtrado a 900 Hz, con relación señal/ruido de 10 dB. |
| Voces | Un tramo del archivo local de voz a 5 dB de relación señal/ruido. |
| MP3 | Compresión mono a 64 kb/s y decodificación. La correlación compensa el retardo del codificador. |
| Distancia | Cinco reflejos al 85 %, paso bajo a 3500 Hz, amplitud dividida entre cuatro y ruido a 10 dB. No equivale a una distancia en metros. |
| Velocidad | Remuestreo 50/51: un 2 % más rápido y más agudo. Se rellena el final con silencio. |

Elige **ID correcta** y después **Falso positivo**. La primera tasa usa como
denominador las pistas indexadas; la segunda, las ausentes por ID. Una pista
conocida puede acertarse, confundirse con otra o rechazarse. Ambas reglas
usan los mismos votos. La experimental conserva el ajuste de la fase 10,
independientemente de los controles de la página.

**Examinar condición** muestra intervalos de Wilson del 95 % para cada
proporción. No son intervalos para la diferencia entre reglas. Incluso con
cero errores en 30 pistas, el límite superior ronda el 11 %. No sumes las
seis versiones como si fueran pistas distintas. Las condiciones controladas
no miden la respuesta de un altavoz, sala o micrófono reales.

No se descartan los silencios. Si el fragmento contiene solo ceros, el
nivel de interferencia proporcional también es cero. Un rechazo en ese
caso no demuestra que el sistema distinga una conversación de una canción.

Con `--demo-speech` y cinco segundos disponibles desde `--start`, el enlace
a la fase 08 selecciona el mismo efecto sobre el WAV de la demo, no una
pista del informe. Pulsa **Demo sin micrófono**. Compara los picos, el
desfase y los votos con **Limpia**. Al acelerar la señal cambian tanto las
frecuencias como los tiempos entre picos: ¿sigue apareciendo un máximo claro?

## 12 · Reconocimiento adaptativo

Abre [el experimento](http://127.0.0.1:8765/#adaptive) con el
[informe de tres reglas](../README.md#adaptive-recognition-optional).
Elige un WAV con al menos cinco segundos disponibles. La señal acelerada
un 2 % se genera con el mismo remuestreo que en la fase 11.

Un pico a 2 s y 1000 Hz pasa a unos 1,961 s y 1020 Hz. El gráfico proyecta
los picos limpios usando `(t/v, f*v)` y redondea a la celda más cercana
para buscar vecinos en la señal acelerada. Compara 0 % con +2 % y varía
la tolerancia en saltos y filas de la FFT. Se muestran hasta 400 picos
limpios y 3000 medidos. Una tolerancia mayor también crea coincidencias
casuales. Esta visualización no altera las huellas ni los votos.

Pulsa **Probar demo a +2 %**. El motor no recibe la velocidad como pista.
Primero busca el audio recibido en todo el catálogo. La regla adaptativa:

1. Acepta si pasa la regla del informe de la fase 10 o si tiene al menos
   40 votos alineados, 50 % de ventaja y 0,5 % de concentración. Sin votos
   rechaza de inmediato.
2. En otro caso, evalúa las hipótesis −2 % y +2 %. Para deshacer el cambio
   de velocidad multiplica el número de muestras por 0,98 o 1,02, recorta
   o rellena hasta cinco segundos y vuelve a extraer las huellas.
3. Acepta solo si exactamente una corrección alcanza 40 votos, 50 % de
   ventaja y 1 % de concentración. Si las dos pasan, se abstiene incluso
   si proponen la misma pista. No se suman los votos de distintos intentos.

Son umbrales experimentales fijos, no probabilidades. Las dos hipótesis no
cubren cambios arbitrarios de tempo ni cambios de tono independientes.
La evaluación excluye por ID las muestras de 10 y 11 reconstruidas a partir
de las semillas. Mantén intactos los archivos de entrada. Las seis versiones
de una misma pista no son observaciones independientes. El piloto no basta
para elegir una regla de producción.

**Prueba física:** desde la fase 08, inicia el micrófono con permiso y usa
una fuente autorizada conocida. Repite en silencio y con una pista ausente.
Compara el líder de la fase 09, la decisión de la 10 y los intentos de la
12 para cada captura. La fase 12 usa los umbrales guardados, no los controles
de la 10. No hay etiqueta automática para el micrófono y sus resultados no
se incorporan al informe. Pulsa **Limpiar** al terminar.

## 13 · Evaluación a escala

Abre [la comparación](http://127.0.0.1:8765/#scale) tras iniciar el
[estudio local](../README.md#scale-study-optional). El muestreo reconstruye
y excluye los IDs de las fases 10, 11 y 12. No descarta que dos archivos
con distinto nombre compartan audio. **Actualizar** lee el último informe
sin iniciar otra evaluación. Cada avance representa una pista del catálogo
y otra ausente. Los datos parciales pueden cambiar mucho.

Las tres reglas comparten los mismos votos iniciales y los umbrales de la
fase 12. A las seis condiciones de la 11 se suman velocidades de −1 % y
+1 % y cambios de tono de un semitono en ambos sentidos. Los dos primeros
cambian tiempo y frecuencia. Para los otros se modifica la tasa de muestreo
y se compensa el tempo con `atempo` de ffmpeg. Esto puede introducir
artefactos. Cada consulta se recorta o completa con ceros hasta cinco
segundos. No se añaden nuevas hipótesis al reconocedor.

**ID correcta**, **ID errónea** y **Rechazo de conocida** se calculan sobre
las pistas conocidas. **Falso positivo** usa las ausentes. Compara cada
condición por separado: las 2000 consultas previstas no son 2000 pistas
independientes. El estudio no sustituye una prueba con micrófono.

El tiempo inicial incluye extracción de picos, huellas y búsqueda en el
índice completo. El total incluye además la decisión y, si se necesitan,
dos correcciones y búsquedas. Se excluyen la preparación de los efectos,
la captura, la red y el dibujo. El P95 resume la cola de latencia. La carga
del equipo y la caché de páginas influyen en ambos tiempos. El índice se
abre en solo lectura: un directorio en memoria guarda la última entrada de
cada bloque de 2048 registros para localizar los límites de cada clave.

Para comprobar una captura, indica el ID esperado sin extensión o marca
**Ausente del catálogo**, usa **Ir al micrófono** y graba con permiso desde
la fase 08. Vuelve a la 13 para contrastar la decisión adaptativa con tu
etiqueta. Las demos no se consideran capturas. **Limpiar** borra la etiqueta
y la decisión de la pestaña.

## 14 · Alineación espectral

Abre [la demo](http://127.0.0.1:8765/#tuning) con el
[índice auxiliar](../README.md#spectral-alignment-optional). No es el
algoritmo de Wang ni una descripción del Shazam comercial. Es otra manera
de resolver el problema sin tocar las huellas del motor original.

1. Selecciona **Tono**, aplica un semitono y pulsa **Identificar fragmento**.
   La frecuencia se multiplica por `2^(1/12)`. El tempo debería variar poco.
2. Prueba **Velocidad** a +1,5 %. Ahora cambian la duración y las frecuencias.
   Compara el inicio estimado y la diferencia entre los dos primeros resultados.
3. Para comparar la misma señal con los motores anteriores, completa una
   demo o una captura con permiso en la fase 08. El botón de la fase 14
   solo procesa el WAV, sin activar el micrófono.

**Selección.** Cada 50 ms se calcula una FFT de 8192 muestras con ventana
Hann. Se interpola su magnitud en 240 bandas logarítmicas a partir de 180 Hz,
con 48 bandas por octava. Un semitono corresponde a cuatro bandas. Restar
una media local suavizada resalta el relieve espectral. Se normaliza cada
cuadro y se cuantizan las referencias a enteros de 8 bits. Cinco resúmenes
consecutivos de un segundo se comparan con bloques del catálogo separados
por 250 ms, probando desplazamientos de frecuencia. Se retienen hasta seis
pistas. Si se pierde la correcta aquí, la segunda etapa no puede recuperarla.

**Alineación.** Cerca de cada posición candidata se buscan desplazamientos
de hasta seis bandas y pendientes temporales del −4 % al +4 % en pasos de
0,25 puntos. La puntuación es la media de productos escalares de cuadros
alineados. Se interpola el pico de frecuencia con una parábola y se ajusta
una recta ponderada a los máximos temporales locales para estimar la velocidad
entre pasos. Estos refinamientos no cambian el ranking. Se acepta con una
puntuación mínima de 0,40 y una ventaja mínima de 0,09. Son umbrales de
laboratorio, no probabilidades. Un líder rechazado no identifica la pista.

**Evaluación.** El informe compara los mismos fragmentos que la fase 13.
El tiempo espectral incluye extracción, selección y alineación, pero no
preparación del efecto, lectura inicial del índice, red ni las otras búsquedas
de la fase 08. No extrapoles la diferencia entre ejecuciones a otro equipo.
La evaluación independiente usa la semilla 1401, 30 pistas conocidas y
30 ausentes. Diez variantes de una pista siguen siendo una sola fuente.
La separación por ID no descarta grabaciones duplicadas con nombres distintos.

## 15 / Decisión híbrida

Abre [la fase 15](http://127.0.0.1:8765/#hybrid) con el catálogo y el índice
de la fase 14. Prueba **Limpia**, **Ambiente** y **Distancia** en el mismo
fragmento si configuraste la voz de la fase 11. El resultado depende del WAV
y del instante de inicio. No se necesita micrófono para la demo.

1. Si el líder espectral alcanza 0,40 y aventaja al segundo por al menos
   0,09, se acepta sin consultar votos. No hay veto por huellas en esta ruta.
2. Si no hay líder, su puntuación es inferior a 0,20 o la ventaja no llega
   a 0,06, se rechaza. En los demás casos se consultan las huellas originales
   del fragmento, sin probar correcciones de velocidad.
3. Se acepta solo si ambos líderes tienen la misma ID y el primer pico de
   votos alineados alcanza 40. Además, (primero − segundo) / primero debe
   alcanzar el 50 % y primero / votos de esa pista debe alcanzar el 0,5 %.
   Si no hay evidencia suficiente, se rechaza. No se suman escalas distintas.

La fase 08 ya busca las huellas para explicar los votos. El lab reutiliza esa
respuesta al terminar los cinco segundos y marca cuándo los votos son solo
referencia. Para comprobar una captura propia, escribe la ID esperada o marca
**Ausente del catálogo** en la fase 13. Compara las decisiones y pulsa
**Limpiar**. La etiqueta no interviene en el reconocimiento.

**Cómo interpretar la comparación.** El [evaluador](../evaluate_tuning.py)
con `--hybrid` sí omite búsquedas innecesarias. Mide las dos estrategias sobre
el mismo audio y registra la latencia del híbrido, incluida la búsqueda por
huellas cuando se activa. P99 y máximo permiten detectar esperas poco comunes.
No son tiempos de captura ni de la interfaz. Los umbrales se eligieron con
la muestra de diseño. La opción `--fresh-reports` reconstruye y excluye las
muestras anteriores, incluida la de semilla 1401, y selecciona 30 conocidas
y 30 ausentes con semilla 1501. La separación es por ID, no por artista.
Cada pista aporta diez consultas relacionadas. No uses los resultados de
validación para ajustar umbrales sin reservar otra muestra.

Esta regla puede recuperar rechazos, pero no elimina falsas aceptaciones
espectrales. Revisa **Falso positivo** además de **ID correcta**. Es un
experimento del lab, no una descripción del sistema comercial de Shazam.

## 16 / Coherencia temporal

En [la fase 16](http://127.0.0.1:8765/#coherence), elige un falso positivo
de la fase 15 y alterna **Consulta**, **Referencia** y **Superponer**.
Compáralo con el control correcto. Estos mapas no usan la cuadrícula lineal
del motor original: son máximos locales de las 240 bandas logarítmicas de
la fase 14, con un máximo de 350 por señal. Una columna representa 50 ms.

**Verificación.** Se corrige el tono de la consulta en pasos de un cuarto
de semitono. La posición de referencia para el cuadro t es el desplazamiento
en cuadros más t × (1 + velocidad / 100), redondeada al cuadro más cercano.
Se descartan posiciones fuera de la pista. Se resta de cada banda su media
temporal y se mide el coseno entre las dos matrices aplanadas. Con menos de
80 cuadros comunes o energía residual insuficiente se usa cero. Así, una
frecuencia sostenida por sí sola no prueba que coincidan los cambios.

La evidencia es el máximo entre cero, la ventaja espectral sobre el segundo
y la mitad de la correlación. El umbral experimental fijo es 0,16. Una
aceptación espectral se conserva con ventaja ≥ 0,16 o correlación ≥ 0,32.
No se recuperan rechazos ni se eliminan confirmaciones por huellas. Estas
cifras son decisiones del experimento, no probabilidades ni reglas del paper.

**ROC parcial.** La entrada es la decisión de la fase 15, no todas las
puntuaciones candidatas. **Sin filtro** reproduce esa decisión. Al aumentar
el umbral se pueden perder aceptaciones, pero nunca ganarlas. Cada punto
usa como denominador las conocidas (eje vertical) o las ausentes (horizontal).
La detección no garantiza una ID correcta: revisa la tabla de errores.
La curva puede ser vertical si no hubo falsos positivos iniciales.

- **Diseño** usa la antigua validación de 30 + 30 pistas (semilla 1501).
  Sus errores inspiraron la regla y ya no sirven como prueba independiente.
- **Validación** usa 100 + 100 pistas (semilla 1601), excluyendo por ID las
  muestras anteriores. Diez variantes de la misma pista no son diez pistas.
  Si ajustas el umbral tras ver estos datos, reserva otra muestra para validarlo.

El deslizador simula 101 umbrales en el navegador. Las capturas y demos de
cinco segundos de la fase 08 usan siempre la regla fija y muestran la nueva
decisión por separado. El campo de latencia del informe corresponde solo al
híbrido de referencia, no incluye el filtro ni reconstruir los ejemplos.

## 17 / Colisiones y escala

En [la fase 17](http://127.0.0.1:8765/#collisions), pulsa **Inicio** y
**+1 aparición** o **Reproducir**. Cada fila es una clave (frecuencia del
ancla, frecuencia del destino, diferencia de tiempo). Dos pistas pueden
compartir ese mismo trío. Repetirlo varias veces en una sola pista no
cuenta como colisión entre pistas. El orden por clave ilustra un índice
invertido, no el orden en que se procesaron los MP3.

1. Elige una clave y revisa los pares de pista y tiempo. Los tiempos se
   expresan en saltos de 512 muestras a 44.100 Hz.
2. Resta el tiempo del ancla consultada al de cada aparición. Cada resultado
   suma un voto en la celda (pista, desfase). Un pico de varios votos en
   la misma celda es más informativo que muchas coincidencias dispersas.
3. Pulsa **Final** y compara el máximo con el inicio real. Activa **Excluir
   origen**: se omiten sus votos sin eliminar sus entradas del índice.
   El gráfico muestra el máximo de las demás pistas por desfase, no su suma.

La animación muestra hasta 32 claves distintas con 2 a 16 apariciones,
compartidas por el origen y al menos otra pista. Se toma la primera ancla
elegible por clave en una consulta limpia con tope de 48 picos/s. Es una
selección explicativa. La evaluación usa **todas** las claves, incluidas
las repetidas y las de listas largas, y no filtra por la respuesta esperada.

**Formato.** Un registro de 64 bits guarda 36 bits para la clave, 13 para
la pista y 12 para el tiempo; quedan tres libres. El identificador máximo
es 8191. Los archivos se ordenan por clave, pista y tiempo y se mapean en
solo lectura. La tabla mide el tamaño de las apariciones a ocho bytes cada
una, no la RAM del proceso, el manifiesto ni el tamaño de un índice de
canciones completas. Los catálogos pequeños son prefijos del mismo orden
aleatorio, no copias adicionales del índice.

**Muestreo.** Se barajan los MP3 ordenados por ruta (semilla 1701) y se
decodifican los primeros ocho segundos en mono. Se registran fallos de
decodificación, archivos cortos y pistas sin pares. En la cuadrícula Hann
de 4096 muestras se conservan máximos locales hasta 5500 Hz por encima
de −50 dB. Por cada cuarto de segundo se eligen como máximo 4, 12 o 24
picos y se forman pares con hasta diez destinos. El tope nominal por segundo
no es la densidad observada. La selección difiere de la del motor v2.

Se eligen 100 pistas con pares en las tres densidades de las primeras 300
entradas (semilla 1702). Por cada una se usa un corte de tres segundos,
con inicio entre los segundos 1 y 4, y su copia con ruido blanco a 5 dB.
Se comparan las mismas consultas en 300, 500, 999 y todas las entradas.
La decisión exige un máximo único de al menos cinco votos. Aciertos,
errores de ID y rechazos se miden con el origen presente; la cuarta cifra
se obtiene excluyéndolo y volviendo a elegir ganador. Es una ausencia
simulada por ID, no una muestra independiente de música desconocida.
Los porcentajes no miden el motor híbrido ni el sistema comercial.

## Referencia

La tabla final usa el [motor original](../fingerprint.py) sin ruido y con su
configuración fija sobre la misma fuente. Las propiedades de los tonos definen
la fuente y, por tanto, afectan a ambas rutas. El motor busca entre los diez
puntos siguientes, sin la banda experimental ni su desempate por frecuencia.
No se espera igualdad de pares aun si se igualan los picos. Para estudiar
alineación, votos y reconstrucción de Fourier, usa el [visor offline](auditoria.md).
