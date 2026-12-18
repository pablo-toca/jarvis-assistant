# Jarvis Assistant

Asistente de voz personal en Python diseñado para productividad, estudio y control del PC, con personalidad dinámica, monitor de concentración y sistema de plugins.

## Características principales

* **Control y automatización (`max_logic.py`, `keys_logic.py`):** apertura y gestión de ventanas, ejecución de atajos de teclado, búsqueda y organización segura de archivos (con opción de deshacer), validación de planes de acción y cambio de idioma español/inglés.
* **Modo estudio (`study_logic.py`):** gestión de exámenes y fechas en lenguaje natural, estadísticas de estudio, planificación de bloques por prioridad, quizzes automáticos, repaso espaciado (algoritmo SM-2 con exportación TSV) y búsqueda semántica.
* **Monitor de concentración (`attention_logic.py`):** detección de uso del móvil, ausencias y distracciones con avisos escalonados, tolerancia a parpadeos y resumen de sesión.
* **Personalidad y voz (`persona.py`, `eyes_dynamic.py`):** respuestas con tono configurable, limpieza de texto para síntesis de voz (TTS), chistes y ojos animados reactivos al estado de ánimo.
* **Utilidades y entretenimiento (`misc_logic.py`, `taste_logic.py`, `music_id.py`):** aprendizaje de gustos y recomendaciones, identificación de música y búsqueda en YouTube, dados, moneda, cuentas atrás y datos curiosos.
* **Plugins seguros:** arquitectura extensible con filtro de seguridad integrado (incluye `multiverso.py` y `protocolo_vengadores.py`).

## Seguimiento ocular (proyecto relacionado)

El módulo de seguimiento ocular (*eye tracker*) se mantiene en un repositorio independiente para mantener ambos proyectos limpios y desacoplados:

* **Eye Tracker:** [Enlace al repositorio]([https://github.com/TU_USUARIO/TU_REPO_EYE_TRACKER](https://github.com/pablo-toca/Eye-Tracker))

## Estructura del proyecto

```text
jarvis-assistant/
├── jarvis.py                 # Punto de entrada principal
├── attention_logic.py        # Monitor de concentración
├── eyes_dynamic.py           # Animación dinámica de ojos
├── keys_logic.py             # Parseo y validación de atajos de teclado
├── max_logic.py              # Idioma, archivos, ventanas y filtro de plugins
├── misc_logic.py             # Utilidades rápidas y datos curiosos
├── music_id.py               # Identificación musical y búsqueda en YouTube
├── persona.py                # Personalidad y limpieza de texto para voz
├── study_logic.py            # Fechas, SM-2, planes de estudio y búsqueda semántica
├── taste_logic.
