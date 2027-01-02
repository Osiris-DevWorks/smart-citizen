# Smart Citizen — Legal y cumplimiento

> Esta página es una traducción proporcionada para tu comodidad. En caso de discrepancia, la versión en inglés prevalece.

Esta página reúne en un solo lugar todos los avisos legales, de licencias y de tratamiento de datos de Smart Citizen. Si algo de aquí entra en conflicto con los archivos `LICENSE` o `NOTICE` distribuidos junto al ejecutable, esos archivos prevalecen.

## Reconocimiento de Star Citizen / Cloud Imperium

Smart Citizen es una **herramienta comunitaria no oficial** para Star Citizen. No está desarrollada, respaldada ni patrocinada por Cloud Imperium Games (CIG) ni Roberts Space Industries (RSI), ni afiliada a ellas de ninguna manera. Smart Citizen se acoge a las directrices «Made by the Community» de CIG para contenido y herramientas creados por la comunidad.

**Star Citizen®**, **Roberts Space Industries®** y **Cloud Imperium®** son marcas registradas de Cloud Imperium Rights LLC y Cloud Imperium Rights Ltd. Todos los datos del juego Star Citizen, incluido el contenido de `Data.p4k`, los modelos de naves y componentes, los nombres de objetos, los textos de misión y el trasfondo, son propiedad intelectual de Cloud Imperium Rights LLC.

Aparte de las imágenes de naves, los logotipos de fabricantes y el símbolo del aUEC que muestra el overlay (ver *Software de terceros incluido*), Smart Citizen no redistribuye ningún contenido de CIG ni de RSI. La aplicación lee archivos de **tu propia instalación con licencia de Star Citizen** en tu equipo local y escribe los textos personalizados por el usuario de vuelta en esa misma instalación. Ningún contenido propiedad de CIG sale de tu ordenador a través de Smart Citizen.

## Licencia de Smart Citizen

Smart Citizen es software de código abierto bajo la **Licencia Apache, versión 2.0**. Puedes obtener una copia de la licencia en [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0). El texto completo de la licencia se distribuye en el archivo `LICENSE` junto al ejecutable, y el código fuente está disponible en el [repositorio de GitHub](https://github.com/Osiris-DevWorks/smart-citizen).

Salvo que la ley aplicable lo exija o se acuerde por escrito, el software distribuido bajo la licencia se distribuye **«TAL CUAL», sin garantías ni condiciones de ningún tipo**, ni expresas ni implícitas. Consulta la licencia para conocer el texto específico que rige los permisos y limitaciones.

## Software de terceros incluido

Smart Citizen incluye el siguiente software de terceros en su instalador. El texto de atribución completo de cada uno está en el archivo `NOTICE` junto al ejecutable.

- **unp4k / unforge**: incluidos en `assets/unp4k/` como `unp4k.exe` y `unforge.exe`. Osiris DevWorks distribuye su propio fork ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) del proyecto original [dolkensp/unp4k](https://github.com/dolkensp/unp4k), con extracción en paralelo y mejoras de rendimiento. Se usan para descomprimir `Data.p4k` y convertir los archivos de entidades de DataForge a XML. Con licencia **MIT**.
- **PyQt6**: framework de interfaz gráfica, de Riverbank Computing. Usado bajo la **GNU General Public License v3 (GPL-3.0)** para distribución no comercial; Riverbank también ofrece licencias comerciales. Smart Citizen es una herramienta comunitaria gratuita y de código abierto y cumple los términos de la GPL-3.0.
- **lxml**: biblioteca de análisis XML, de lxml.de. Usada bajo la licencia **BSD-3-Clause**.
- **grpcio**: biblioteca gRPC, de los gRPC Authors. Usada bajo la licencia **Apache 2.0**, solo para el flujo de telemetría del propio juego cuando lo activas.
- **Fuentes de los temas del overlay**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One y Teko, incluidas en `assets/fonts/makers/` para los temas de fabricantes de naves. Cada una tiene la **SIL Open Font License 1.1**, con el texto de su licencia al lado. Los nombres y logos de los fabricantes que muestran estos temas son marcas de Star Citizen de Cloud Imperium Rights LLC, usadas aquí como contenido de fans.
- **segno**: biblioteca de códigos QR, de Lars Heuer. Usada bajo la licencia **BSD 3-Clause**, solo para dibujar el código QR de la vista en tableta de la pestaña Superposición.
- **PyAV** y **FFmpeg** (con x264) — bibliotecas de vídeo, del proyecto PyAV y de los desarrolladores de FFmpeg y x264. PyAV se usa bajo la **licencia BSD 3-Clause**, FFmpeg y x264 bajo la **GNU General Public License v2 o posterior**, solo para escribir los clips de pantalla de Citizen Guard.
- **Vistas superiores de naves**: las imágenes de cada nave vista desde arriba que la pestaña Nave del overlay dibuja dentro de su indicador de escudos, incluidas en `assets/ship_tops/`. Renders de naves cortesía de [Starjump Fleetviewer](https://hangar.link/fleet/canvas), a través de Battlestations de Osiris DevWorks. Las naves son contenido de Star Citizen de Cloud Imperium Rights LLC, usado aquí como contenido de fans.
- **Símbolo del aUEC**: el símbolo del propio juego para su moneda, que se muestra en la pestaña Ganancias del overlay. Es contenido de Star Citizen de Cloud Imperium Rights LLC, usado aquí como contenido de fans.
- **Voces de Safe Citizen**: las alertas habladas incluidas en `assets/sounds/safe_citizen/`, creadas de antemano con el modelo de texto a voz Kokoro de hexgrad (voces Mujer UK, Hombre UK y Mujer US), usado bajo la licencia **Apache 2.0**, y el modelo de texto a voz Supertonic de Supertone (voz Hombre US), usado bajo la licencia **OpenRAIL-M**. Smart Citizen reproduce las grabaciones y no incluye ninguno de los dos modelos.

La biblioteca estándar de Python y las demás dependencias de ejecución empaquetadas por PyInstaller llevan sus propias licencias; consulta la Python Software Foundation License en [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Privacidad y tratamiento de datos

Smart Citizen es una **aplicación de escritorio local**. No transmite tus ediciones, tu `user.ini`, tu `base.ini`, tus personalizaciones ni ningún otro contenido de tu equipo a ningún servidor operado por Osiris DevWorks ni por terceros.

### Lo que se queda en tu equipo

Todo. Tus ediciones de localización, copias de seguridad, configuración de la aplicación y caché de DataForge viven exclusivamente en tu disco local:

- **Configuración**: en el Registro de Windows bajo `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` en la instalación estándar, o en `config.json` junto al ejecutable en la versión portable.
- **Ediciones del usuario + copias de seguridad**: `Documents\Smart Citizen\{canal}\` por defecto (configurable en la pestaña Configuración; la versión portable usa `<carpeta-del-exe>\data\` en su lugar).
- **Caché XML de DataForge**: `%LOCALAPPDATA%\Smart Citizen\{canal}\cache\dataforge\`.
- **Volcados de errores + exportaciones manuales del registro**: `Documents\Smart Citizen\logs\` (o el equivalente portable), escritos solo cuando la aplicación falla o cuando haces clic en *Exportar* en la pestaña Registro.
- **Smart Sync** — solo si lo activas. Smart Citizen escribe tus planos poseídos, tus ediciones de textos y tus ajustes en la carpeta que elijas en la pestaña Configuración, y lee de ella los archivos de tus otros PC. Si esa carpeta es una carpeta en la nube (OneDrive, Dropbox, Google Drive), es ese servicio el que copia los archivos; Smart Citizen por sí mismo no envía nada.

### Lo que sale por la red

Smart Citizen realiza peticiones de red salientes solo en ocho circunstancias:

- **Comprobación de actualizaciones**: una pequeña petición sin autenticación a `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` aproximadamente cada 6 horas para comparar la versión instalada con la última publicada en GitHub. Devuelve solo metadatos de la versión (nombre de la etiqueta, URL de la versión); no se envía ningún estado de Smart Citizen.
- **Descargas de idiomas**: al cambiar a un idioma distinto del inglés, Smart Citizen descarga el `global.ini` traducido por la comunidad para ese idioma desde la URL configurada (por defecto el repositorio de GitHub [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization)). La descarga se guarda en caché localmente; no se envía nada desde tu equipo.
- **Fuentes remotas configuradas por el usuario**: si has configurado una fuente de datos apuntando a una URL `http(s)://` en la pestaña Configuración, Smart Citizen consulta esa URL al refrescar los archivos de origen. De fábrica esto solo aplica a la forma de URL «GitHub raw» de la fuente `global`; la configuración estándar desde la v1.0 lee `base.ini` de tu extracción local de Data.p4k.
- **Lista de tiendas del buscador de objetos de SCO** — Mientras el overlay funciona con la sección Buscador de objetos activada, Smart Citizen descarga la lista de tiendas y precios desde la API de [UEX](https://uexcorp.space) (`api.uexcorp.uk`), como mucho cada 12 horas. Son dos peticiones simples que solo envían el nombre y la versión de la app; no se envía nada de tu equipo. La lista se guarda en caché localmente. Desactiva el Buscador de objetos en la pestaña Superposición para detenerlo.
- **Precios de la pestaña Mercancías del SCO** — Mientras el overlay funciona con su sección Mercancías activada, Smart Citizen descarga precios de mercancías, terminales comerciales y tamaños de bodega de las naves desde la API de [UEX](https://uexcorp.space) (`api.uexcorp.uk`), como mucho una vez por hora o cuando pulsas Actualizar. Cuando indicas dónde estás u ordenas por cercanía, también pide a UEX la distancia entre pares de terminales, una pequeña petición por par, y la guarda 30 días. Las peticiones solo llevan el nombre y la versión de la aplicación y los números de terminal; tu saldo, tu nave y tu ubicación se quedan en tu equipo. Todo se guarda en caché localmente. Desactiva la sección Mercancías en la pestaña Superposición para detenerlo.
- **Temporizador de los Hangares ejecutivos del SCO** — Mientras el overlay funciona con su sección Info activada, Smart Citizen lee los ajustes del temporizador de hangares de [exec.xyxyll.com](https://exec.xyxyll.com) (el temporizador de Hangares ejecutivos de Xyxyll, licencia MIT), como mucho una vez cada 6 horas. Es una petición simple que solo lleva el nombre y la versión de la app; no se envía nada de tu equipo. Los ajustes se guardan en caché localmente, y el reloj mundial de arriba solo usa el reloj de tu PC. Desactiva la sección Info en la pestaña Superposición para detenerlo.
- **Vinculación de la cuenta de Battlestations**: solo si haces clic en **Vincular cuenta** en la pestaña Superposición. Tu navegador abre Battlestations (`battlestations.osiris-devworks.com`, de Osiris DevWorks), donde inicias sesión con Discord y pulsas Permitir; Smart Citizen nunca ve tus datos de Discord. Después guarda una clave de vínculo, cifrada con tu cuenta de Windows y nunca incluida en una copia de seguridad de la configuración ni en Smart Sync. Mientras estés vinculado, el Resolver pide a `api-battlestations.osiris-devworks.com` el equipamiento que guardaste para la nave minera que muestra, una vez por nave en cada sesión; la petición lleva solo la clave y el nombre de la nave. **Desvincular** en la pestaña Superposición, o Aplicaciones vinculadas en la web, elimina la clave.
- **Equipamiento de la pestaña Nave**: solo mientras el overlay funciona con la pestaña Nave y la telemetría del juego activadas. La primera vez que pilotas una nave en cada sesión, Smart Citizen pide a `api-battlestations.osiris-devworks.com` el equipamiento de esa nave: el que guardaste si tu cuenta está vinculada, si no el de serie. La petición lleva solo el nombre de la nave y, con la cuenta vinculada, la clave del vínculo. Desactiva la pestaña Nave para detenerlo.

### La superposición de Smart Citizen

La superposición está apagada hasta que la inicias. Mientras funciona, todo lo que lee se queda en tu equipo:

- **Pantalla** — captura una pequeña zona alrededor del indicador del escáner minero para leer el número de la señal. **Detección automática**, en la ventana «Definir área», busca el número en toda la pantalla. Las capturas se leen en memoria y no se guardan.
- **Game.log** — lee el registro de Star Citizen para encontrar los blueprints que recibes y, para la pestaña Ganancias, las misiones que aceptas y completas, lo que compras y vendes, y las naves que reclamas.
- **Windows** — pregunta a Windows qué ventana está en primer plano y si el puntero del ratón está visible, para que el cajón deje pasar tus clics al juego mientras apuntas. También pregunta en qué pantalla está el juego. La pestaña Superposición también lo pregunta mientras la tienes abierta, igual que **Inicio automático** con Star Citizen, para ver cuándo se inicia y se cierra el juego.
- **Modo de ventana** — la pestaña Superposición lee el modo de ventana guardado en tu perfil del juego, para avisarte si el juego no está en Sin bordes (Borderless).
- **Atajo del cajón** — solo si defines uno. Mientras Star Citizen está en primer plano, pregunta a Windows si la tecla del atajo está pulsada, y las teclas Ctrl, Alt, Mayús y Win solo cuando lo está. No pregunta por ninguna otra tecla y nunca recibe lo que escribes.

Nunca lee la memoria del juego y nunca se engancha ni se inyecta en él. No envía nada al juego salvo que actives **Activar los controles del juego** (ver más abajo).

**Activar la telemetría del juego**, en la pestaña Superposición, está desactivado hasta que lo actives. Mientras está activado, Smart Citizen añade tres líneas al `user.cfg` de Star Citizen en cada canal instalado (desactivarlo las quita) y, mientras la superposición está en marcha, lee el flujo de telemetría que el propio juego ofrece en este PC (127.0.0.1, puerto 2942) para rellenar las pestañas Nave, Jugador, Info y Ganancias del cajón y las pestañas de la vista en tableta. Por sí sola, esta opción solo lee ese flujo y nunca envía órdenes al juego. Nada de lo que lee sale de tu ordenador, salvo lo que la **Vista en tableta** muestra en tu propia red. En Star Citizen 5.0 también lee la frase de acceso del flujo de tu perfil de juego cada vez que se conecta y solo la envía al juego en este PC. Una frase de acceso que pegues en la pestaña Superposición se guarda en los ajustes de Smart Citizen en este PC y nunca se exporta ni se sincroniza.

**Ganancias**, en la pestaña Superposición, está desactivado hasta que lo actives. Durante una sesión anota cada vez que tus aUEC suben o bajan, lo que compras, vendes y reclamas y, con **Registrar misiones completadas** activado, las misiones que completas. Solo se guarda la última sesión, en los ajustes de Smart Citizen en este PC. Nunca se exporta ni se sincroniza, y al iniciar una nueva sesión se reemplaza.

**Notas**, en la pestaña Superposición, está desactivado hasta que lo actives. Lo que escribes ahí, y cuándo iniciaste un temporizador, se guarda en los ajustes de Smart Citizen en este PC y va en una copia de seguridad de ajustes. Nunca se sincroniza. Mientras la vista en tableta está activada, cualquier dispositivo de tu red doméstica que abra su página puede leer y cambiar tus notas.

**Safe Citizen** solo le pide algo al juego cuando tocas un botón en una tableta: Salir del cuántico pide al flujo de telemetría del juego la acción propia del juego `v_toggle_qdrive_engagement` y Apagar energía `v_power_set_off`, una vez por cada toque. Nunca se envía nada por lo que muestren la telemetría o la pantalla, y no envía teclas ni ninguna otra entrada. Mientras Safe Citizen está activado, lee el flujo de telemetría (cuando Activar la telemetría del juego está activado) aunque la superposición esté detenida. Para mostrar tus propias teclas, lee las asignaciones de teclas guardadas en tu perfil del juego (`actionmaps.xml`). Para detectar una interdicción, captura más o menos una vez por segundo, mientras vuelas, el recuadro que colocaste en tu pantalla y lo lee con el lector de texto de Windows, en tu PC. Las imágenes no se guardan ni se envían.

**Citizen Guard** está desactivado hasta que lo actives. Mientras está activado, pregunta a Windows cada pocos segundos qué programas están conectados al puerto de telemetría del juego (127.0.0.1:2942), con el archivo y el firmante de cada uno, y lee `user.cfg` y tu perfil del juego para los ajustes de telemetría. Con la comprobación de teclas pregunta a Windows si están pulsadas las teclas y botones de joystick que asignaste a apagado, eyección y autodestrucción, y ninguna otra tecla. Con Guardar clip guarda en memoria los últimos segundos de la pantalla del juego. Los incidentes, los clips y los programas de tu confianza se quedan en este PC, en `Documents\Smart Citizen\incidents` y los ajustes de Smart Citizen; no se envía nada a ninguna parte, y tú eliges qué adjuntar a un ticket del soporte de CIG. Solo cambia `user.cfg` cuando pulsas Arreglar o Desactivar, y solo cierra un programa cuando pulsas Cerrar programa.

**Activar los controles del juego**, en la pestaña Superposición, está desactivado hasta que lo actives, y también necesita que **Game Telemetry Actions** esté activado en las opciones del propio juego. Mientras está activado, puedes usar los controles de la nave, de minería, de recuperación y en primera persona desde la superposición, como el tren de aterrizaje, las puertas, la energía, las ayudas de vuelo, los ajustes de disparo, las solicitudes de aterrizaje, el acoplamiento y el inicio de un salto cuántico. Smart Citizen solo envía un control cuando lo usas, nunca por sí mismo, y solo por el flujo que el juego ofrece en este PC. No envía pulsaciones de teclas ni entradas del ratón, y no puede disparar armas, eyectarte ni autodestruir la nave.

**Vista en tableta**, en la pestaña Superposición, está desactivada hasta que la actives. Mientras está activada y la superposición funciona, Smart Citizen sirve las pestañas del cajón como una página web desde este PC (puerto 8765, o el siguiente libre) solo a tabletas, teléfonos y otros PC de tu red local. Cualquiera en esa red puede abrir la página, ver lo que muestra el cajón (también tu cartera y tu ubicación, cuando la telemetría del juego está activada) y usarla como en el cajón. Nada sale a Internet. La página no puede usar los controles del juego salvo que también actives **Activar los controles del juego en la vista en tableta**, desactivado hasta que lo actives. Mientras está activado, cualquiera en esa red puede usarlos.

### Lo que Smart Citizen **no** hace

- Nada de telemetría, analítica ni informes de uso de ningún tipo.
- No se recopila, almacena ni transmite información personal identificable.
- Sin subidas de datos en segundo plano.
- Sin informes de errores automáticos a un servidor remoto: los volcados de errores se escriben **solo localmente** bajo `Documents\Smart Citizen\logs\`. Si quieres compartir uno en un informe de error, copias y pegas el archivo tú mismo.
- Sin cuentas, sin inicio de sesión, sin identidad remota.

Si descubres un comportamiento que contradiga lo anterior, abre un informe de error en [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues).

## Declaración de uso de IA

Partes del código fuente de Smart Citizen se escribieron con la ayuda de **Claude**, el asistente de programación de IA de Anthropic. El código generado es **revisado y aprobado por un mantenedor humano antes de fusionarse**: la IA no hace commits directamente y se trata igual que cualquier otra contribución de código: leída, probada y aceptada solo por sus méritos.

En concreto:

- La asistencia de IA acelera el desarrollo de generadores, clasificadores, refactorizaciones y pruebas; los commits creados con ayuda de IA llevan un sufijo `Co-Authored-By: Claude` en su mensaje, para que el historial sea auditable.
- Toda la lógica de análisis de datos del juego Star Citizen, la clasificación de misiones y las reglas de tratamiento de textos están diseñadas por los mantenedores humanos y validadas contra muestras reales de la caché de DataForge.
- Algunas traducciones de la interfaz y la documentación de Smart Citizen están generadas por IA como marcadores de posición hasta que lleguen traducciones humanas. Se registran, por idioma y por texto, en `languages/TRANSLATIONS.md`, y se sustituyen a medida que llegan traducciones humanas. Las traducciones humanas existentes nunca son modificadas por la IA.
- **La aplicación en sí no contiene ninguna función de IA ni de aprendizaje automático.** Smart Citizen no incluye ningún modelo, no llama a ningún servicio de IA en tiempo de ejecución y no transmite tus ediciones ni los datos del juego Star Citizen a ningún proveedor de IA.
- Las frases de voz de Safe Citizen se crearon con modelos de texto a voz antes del lanzamiento (consulta los créditos de arriba). La aplicación reproduce esas grabaciones; no ejecuta ningún modelo.

## Comunicar cuestiones legales

Si crees que Smart Citizen infringe un derecho de autor, una marca u otro derecho que te pertenezca — o si tienes una pregunta sobre cómo trata la aplicación tus datos — abre una incidencia o contacta con los mantenedores a través del [Discord de Osiris DevWorks](https://discord.gg/BNzRegKZ7k).
