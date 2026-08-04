# ── Imagen base ──────────────────────────────────────────────────────────
FROM mirror.gcr.io/library/python:3.11.1

# ── Copiar código fuente ──────────────────────────────────────────────────
COPY code /etc/usr/src/app

# ── Directorio de trabajo ─────────────────────────────────────────────────
WORKDIR /etc/usr/src/app

# ── Instalar dependencias ─────────────────────────────────────────────────
COPY code/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Arrancar la Unidad de Control ─────────────────────────────────────────
CMD ["python", "ControlUnitSimulator.py"]