# Créditos y licencias

NOVA FUSIÓN (`N.O.V.A.FUSION.claude.py` y sus módulos `nova_*_claude.py`) toma
ideas y diseños de estos proyectos. El código de NOVA FUSIÓN está escrito
desde cero en español, pero se reconoce el trabajo original como pide su
licencia.

## OpenUltron

- Repositorio: https://github.com/codeWithNitish01/OpenUltron
- Copyright 2026 Nitish (https://github.com/codeWithNitish01)
- Licencia: Apache 2.0 (copia en `licencias/LICENSE-OpenUltron.txt`, aviso en
  `licencias/NOTICE-OpenUltron.txt`)
- Lo que se tomó como idea:
  - comandos instantáneos sin IA (`nova_comandos_claude.py`)
  - teclas multimedia, brillo y bloqueo de Windows (`nova_pc_claude.py`)
  - "di sí primero" para acciones riesgosas, ocultar secretos, registro de
    acciones y datos no confiables (`nova_seguridad_claude.py`)
  - tabla de proveedores compatibles con OpenAI (NVIDIA, OpenRouter, Gemini...)
    con respaldo local (`nova_cerebro_claude.py`)
  - clima con Open-Meteo, búsqueda con ddgs y ver la pantalla con un modelo de
    visión (`nova_herramientas_claude.py`)
  - modo piloto con UI Automation y su lenguaje de órdenes (`nova_piloto_claude.py`)

## OpenJarvis

- Repositorio: https://github.com/open-jarvis/OpenJarvis
- Copyright The OpenJarvis Authors and contributors (Hazy Research y Scaling
  Intelligence Lab, Stanford University)
- Licencia: Apache 2.0 (copia en `licencias/LICENSE-OpenJarvis.txt`)
- Lo que se tomó como idea: "local primero" (la nube solo cuando hace falta),
  trazas de cada respuesta para medir el uso del cerebro, y el diagnóstico
  (`--diagnostico`). OpenUltron también es un trabajo derivado de OpenJarvis.

## Freefall

- Repositorio: https://github.com/walidboulanouar/freefall
- Licencia: MIT
- Origen de la idea del modo piloto que OpenUltron adaptó.

## Servicios que usa NOVA FUSIÓN

- Open-Meteo (https://open-meteo.com): clima, gratis y sin llave.
- edge-tts: la voz de NOVA.

NOVA FUSIÓN es un proyecto independiente: no está afiliado ni respaldado por
los autores de OpenUltron, OpenJarvis o Freefall.
