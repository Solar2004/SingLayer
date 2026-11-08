# Análisis de pista completa — 2026-10-04

Con la [extensión de enlace automático](AUTOMATIC_SOURCE.md) cargada, SoundCloud y YouTube inician el análisis completo por pista sin pegar enlaces. Sin ella, usa el método manual siguiente.

En **⋯ Ajustes → Analizar pista completa desde enlace**, pega el enlace exacto de la versión abierta en el navegador. El panel comprueba título y duración, descarga el audio completo, lo decodifica y analiza ventanas de 24 segundos con avance de 16 segundos, incluyendo el final. Los tiempos resultantes siguen la posición del reproductor al avanzar o retroceder. No se sustituye un remix por una búsqueda de la versión original.

Se utiliza el motor seleccionado: Whisper.cpp Vulkan o CrisperWhisper CPU (si Whisper está validado, un Crisper guardado de otra sesión vuelve a automático al abrir el panel; en CPU tarda minutos por canción y oye poco en pistas aceleradas). En automático, los remixes, mashups y recortes conservan el texto acústico. Para el resto, **la letra es la del catálogo y el audio solo decide cómo colocarla**: al terminar la pista la transcripción se convierte en palabras con tiempo y cada catálogo se contrasta con ellas. Las líneas oídas fijan un reloj (velocidad y desfase), las anclas se agrupan en tramos (un corte o un bucle cambia el desfase) y la cobertura de la voz decide el escalón:

- **Verificada** (cobertura ≥ 60 %): líneas colocadas por tramos; las frases que ningún tramo explica quedan transcritas.
- **Reloj estimado**: hay reloj por palabras pero menos cobertura; todas las líneas sobre ese reloj.
- **Reloj por la forma de la voz**: sin palabras reconocidas, los inicios de frase oídos siguen los inicios de línea del catálogo a una velocidad.
- **Reloj aproximado por duración**: solo la relación entre la duración del catálogo y la del audio.
- **Sin ajustar**: tiempos del catálogo tal cual.

Solo se abandona el catálogo con evidencia de otra canción: muchas palabras oídas y ninguna línea de ningún catálogo. Una pista sped up, slowed o con reverb nunca pasa por eso a transcripción. La franja bajo la actividad muestra la etapa en curso (oír, catálogo, reloj, tramos, veredicto), el motor y su motivo. Puedes elegir solo transcripción para mostrar el texto acústico original. Detalles de la entrega en HANDOFF.md.

El audio temporal se elimina al terminar o cancelar. Se guardan hasta 16 resultados de transcripción y tiempos en `~/.cache/singlayer/full-track` (o bajo `XDG_CACHE_HOME`); borra esa carpeta para eliminarlos. Cambiar de pista cancela el trabajo pendiente. El botón **Cancelar análisis completo** detiene el proceso de descarga/análisis.

## Entrega progresiva

Las primeras letras aparecen por fragmentos mientras se prepara el resto, con prioridad al segundo actual. Whisper.cpp tarda en la RX 590 unos 9 s por ventana de 24 s (flash attention lo dejaría en 4,5 s, pero whisper.cpp desactiva con ella los tiempos DTW que separan la voz de la música inicial; se mantiene desactivada). Si el catálogo llega después de que el análisis haya empezado, el panel lo coloca igualmente sobre las frases oídas: la transcripción nunca sustituye a una letra conocida. Repetir una versión ya analizada consulta caché local antes de la web; hasta16 resultados por24horas/modelo. [Mediciones y límites de velocidad](PROGRESSIVE_TIMING.md).

## Límites

- Enlaces HTTPS públicos de YouTube, SoundCloud, Bandcamp, Vimeo, Mixcloud, Dailymotion y Audiomack; pista individual, hasta 15 minutos y 100 MB. No se ha probado cada servicio.
- `yt-dlp[default]==2026.8.19` y FFmpeg; YouTube se probó con Node 24.15.0 como runtime JavaScript. El analizador usa Node cuando está disponible en PATH.
- Sin cookies del navegador: acceso restringido, login o descargas bloqueadas producen un error. Se comprueba la duración decodificada para rechazar previews o descargas incompletas.
- WebNowPlaying no entrega la URL de la página: la extensión propia aporta el enlace exacto. Sin ella, hay que pegarlo manualmente. La lectura de Brave volvió a funcionar, pero la herramienta bloqueó su página de extensiones; la instalación debe completarse manualmente una vez.
- Puede tardar varios minutos. Transcripción y tiempos acústicos son estimados: voces muy alteradas e instrumentales todavía pueden producir errores. No se garantiza sincronización perfecta.

## Pruebas reales

| Prueba | Resultado |
|---|---|
| [SoundCloud: Night Changes sped up](https://soundcloud.com/kaja_roblox-cz/night-changes-sped-up) | Audio completo 177,3405625 s; 11 ventanas; 42 líneas; última frase termina en 175,9005625 s; 5 coincidencias únicas con catálogo; descarga + Whisper Vulkan en 145,24 s |
| Repetir SoundCloud | Caché en 1,7 s; sin nueva descarga ni inferencia |
| Panel Qt + protocolo del overlay | Resultado real aceptado: 42 líneas, fuente `full-audio`; navegación por tiempos y seek verificados |
| [YouTube: One Direction - Night Changes](https://www.youtube.com/watch?v=syFZfO_wfMQ) | Descarga y decodificación completas: 240,2104375 s, archivo 4.019.932 bytes. No se ejecutó ASR completo sobre esta segunda pista |

188 pruebas pasan, incluidos rechazo de pista equivocada, cobertura del último segundo, conservación de tiempos, remix sin sustitución de texto, resultado vacío, cancelación con limpieza del proceso y reproducción de la línea de tiempo completa. Ruff y `git diff --check` pasan. No se distribuyen audio ni letras completas de estas canciones.
