FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

ENV PIP_REQUIRE_HASHES=0
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends gcc \
 && rm -rf /var/lib/apt/lists/*

RUN rm -f /etc/pip.conf /root/.config/pip/pip.conf /root/.pip/pip.conf || true

COPY requirements.txt .

RUN python -m pip install --upgrade pip \
 && pip install --no-cache-dir --retries 10 --timeout 120 -U setuptools wheel

RUN pip install --no-cache-dir --retries 10 --timeout 120 \
      --index-url https://download.pytorch.org/whl/cpu \
      torch torchvision torchaudio

RUN pip install --no-cache-dir --retries 10 --timeout 120 -r requirements.txt

COPY app ./app

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
