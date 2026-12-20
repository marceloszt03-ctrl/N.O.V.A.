# N.O.V.A.

Asistente personal en español, estilo mayordomo, que corre 100 % en tu compu
con un modelo local (Phi-3 en formato `.gguf`).

Hay tres versiones:

- `N.O.V.A.ALPHA.claude.py`: texto, solo modelo local.
- `N.O.V.A.BETA.claude.py`: voz, solo modelo local.
- **`N.O.V.A.FUSION.claude.py`**: NOVA + lo mejor de
  [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) y
  [OpenJarvis](https://github.com/open-jarvis/OpenJarvis). Ver abajo y `CREDITOS.md`.

## Cómo correrla

```bash
pip install -r requirements.txt
```

- **Versión de texto:** `python N.O.V.A.ALPHA.claude.py`
- **Versión de voz:** `python N.O.V.A.BETA.claude.py` (micrófono + bocinas; si no hay
  micrófono, cambia sola a modo escrito)

El modelo se busca en `MODEL_PATH` (en `nova_nucleo_claude.py`). Si no está ahí, NOVA
busca cualquier `.gguf` en su carpeta, en `modelos/`, en Descargas y en
Documentos. También puedes usar variables de entorno:

| Variable      | Para qué                                                 |
|---------------|----------------------------------------------------------|
| `NOVA_MODELO` | ruta del `.gguf`                                         |
| `NOVA_HILOS`  | hilos del procesador (por defecto, todos)                |
| `NOVA_GPU`    | capas en la tarjeta de video (por defecto 0 = solo CPU)  |
| `NOVA_DEBUG`  | `0` para no ver mensajes de depuración                   |

## NOVA FUSIÓN

```bash
python N.O.V.A.FUSION.claude.py --diagnostico   # primero: revisa qué tienes
python N.O.V.A.FUSION.claude.py                 # voz
python N.O.V.A.FUSION.claude.py --escrito       # escribes, NOVA habla
python N.O.V.A.FUSION.claude.py --texto         # todo escrito
```

**Cerebros** (se elige solo, local primero como OpenJarvis):

| Motor | Qué es | Herramientas |
|---|---|---|
| local | Phi-3 en tu compu (el de siempre) | no |
| ollama | cualquier modelo de [Ollama](https://ollama.com) en tu compu | sí |
| nube | NVIDIA / OpenRouter (gratis), Gemini, Groq, OpenAI, DeepSeek, Claude | sí |

Las pláticas normales van al modelo local. Lo que necesita datos en vivo o
usar la PC (clima, noticias, buscar, pantalla) o es difícil (explicar, código)
va a Ollama o a la nube, si tienes. Si uno falla, contesta el siguiente.
Para la nube: copia `llaves.env.ejemplo` como `llaves.env` y pon una llave.

**Lo nuevo** (además de todo lo de abajo):

| Qué | Ejemplos | Necesita |
|---|---|---|
| Volumen y música (al instante) | "súbele", "volumen al 40", "pausa", "siguiente canción", "silencio" | Windows |
| Pantalla y PC | "brillo al 70", "bloquea la compu", "toma una captura", "cuánta batería me queda" | Windows (psutil para batería) |
| Apagar / reiniciar / suspender | "apaga la compu" → te pregunta "¿seguro?" y espera tu "sí" | Windows |
| Clima | "¿cómo está el clima en Monterrey?", "va a llover hoy" | internet |
| Resumen del día | "buenos días", "qué tengo hoy" (fecha, clima, alarmas, recordatorios, tareas) | |
| Ver tu pantalla | "¿qué hay en mi pantalla?" | Ollama con `qwen2.5vl:3b` o nube |
| Modo piloto | "piloto, abre la calculadora y suma 12 más 30" (Esc o mover el mouse lo detiene) | Windows, `uiautomation`, Ollama o nube |
| Con Ollama o nube | "busca quién ganó el partido", "noticias de tecnología", "pon un recordatorio en 20 minutos y agrega a la agenda comprar pan" | |
| Diagnóstico | "estadísticas del cerebro", "qué has hecho en la pc" | |

**Seguridad** (idea de OpenUltron): lo riesgoso siempre pide un "sí"; NOVA no
obedece órdenes escritas en páginas web, la pantalla o el portapapeles; oculta
contraseñas, llaves y tarjetas antes de mandar algo al modelo; y guarda un
registro de lo que hizo en la PC (`nova_acciones.jsonl`).

## Qué sabe hacer

| Módulo | Ejemplos |
|---|---|
| Plática (`nova_nucleo_claude`) | "hola, ¿cómo estás?", "nueva conversación", "ayuda" |
| Hora y fecha | "¿qué hora es?", "¿qué día es hoy?" |
| Memoria (`nova_memoria_claude`) | "recuerda que mi perro se llama Max", "qué recuerdas", "olvida el recuerdo 2". Si le cuentas algo de ti, te ofrece guardarlo. |
| Alarmas (`nova_alarmas_claude`) | "alarma a las 7:30 pm", "despiértame a las 6 y media", "alarma para mañana a las 7", "qué alarmas tengo", "quita la alarma de las 7" |
| Recordatorios (`nova_seguimiento_claude`) | "recuérdame en media hora que saque la ropa", "recuérdame a las 5 de la tarde que llame a mi mamá", "recuérdame que compre leche" (pregunta cuándo), "qué recordatorios tengo" |
| Agenda (`nova_agenda_claude`) | "agrega tarea comprar filamento", "qué tareas tengo", "ya terminé la tarea comprar filamento", "qué tengo pendiente" |
| Páginas (`nova_paginas_claude`) | "abre youtube", "busca gatos en youtube", "googlea el clima", "agrega la página github es github punto com" |
| Apps (`nova_apps_claude`, Windows) | "abre spotify", "inicia vs code" |
| Archivos (`nova_archivos_claude`, Windows) | "abre el archivo tesis final", "busca la carpeta proyecto nova" |

En la versión de voz puedes interrumpir a NOVA hablando, o callarla con
"para", "silencio" o "cállate". Al principio de `N.O.V.A.BETA.claude.py` hay opciones
(`PALABRA_OBLIGATORIA`, `SOLO_INTERRUMPIR_CON_NOVA`, voz, velocidad).

## Pruebas

```bash
python -m pytest tests
```

Las pruebas usan versiones de mentira del modelo, el micrófono y las bocinas
(`tests/falsos/`), así que corren en cualquier compu y no tocan tus datos.

## Carpetas

- `originales/`: copias de seguridad intactas de las versiones OG y Copia.
- `backups/`: la primera versión (con Ollama).
- `licencias/`: licencias de OpenUltron y OpenJarvis (Apache 2.0).
- Tus datos (`memory.json`, `recuerdos.json`, `agenda.json`, `paginas.json`)
  se crean junto a los scripts y no se suben a GitHub. Tampoco `llaves.env`,
  `nova_trazas.jsonl` ni `nova_acciones.jsonl`.
