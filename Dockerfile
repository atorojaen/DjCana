# Usa una imagen base de Python
FROM python:3.11-slim

# Actualiza e instala dependencias del sistema necesarias
RUN apt update && apt install -y \
    ffmpeg \
    gcc \
    libnacl-dev \
    libffi-dev \
    python3-dev \
    && apt clean

# Establece el directorio de trabajo
WORKDIR /app

# Copia los archivos del proyecto al contenedor
COPY . .

# Instala las dependencias de Python
RUN pip install --no-cache-dir -r requirements.txt

# Comando para iniciar la aplicación
CMD ["python", "djCana.py"]
