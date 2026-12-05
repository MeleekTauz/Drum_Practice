# Drum Class

App de escritorio (Windows) para practicar batería con cualquier canción:

1. **Aísla la batería** con IA (Demucs `htdemucs_ft`, GPU CUDA).
2. **Detecta tempo, beats y compases** (beat_this).
3. **Transcribe golpes** con IA (ADTOF): bombo, caja, hi-hat, toms y platos, y los cuantiza a compás / tiempo / subdivisión ("2 y", "3 a", tresillos).
4. Muestra la **partitura de batería** (Verovio) con cursor sincronizado.
5. Práctica: canción sin batería / solo batería, velocidad 40–130 % sin cambiar tono, loop por compases, metrónomo con cuenta previa.

## Instalación

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
.venv\Scripts\python -m pip install -r requirements.txt
```

## Uso

```powershell
.venv\Scripts\python -m drum_class.app
```

Botón **📂 Abrir canción…** (o Ctrl+O, o arrastrar el archivo) para mp3/wav/flac/ogg, o **pega un link de YouTube** en el campo de arriba y pulsa Enter (requiere [Node.js](https://nodejs.org)). El audio de YouTube se descarga temporalmente solo para procesarlo y se borra. La primera vez descarga modelos y procesa (~1 min); después queda en cache (`%USERPROFILE%\.drum_class\cache`).

- Click en nota/compás: saltar ahí · Shift+click en compás: marcar loop · Espacio: play/pausa
- Si los compases quedan desfasados: panel "Ajustes de compás" (tiempos por compás / desplazar inicio).

## Tests

```powershell
.venv\Scripts\python -m pytest -q -s
```
