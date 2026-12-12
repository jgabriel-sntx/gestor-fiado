# Um contêiner só, para o plano grátis do Render: site, entregador e ponte do WhatsApp.
FROM node:22-bookworm-slim AS ponte
WORKDIR /ponte
COPY whatsapp/package.json whatsapp/package-lock.json ./
RUN npm ci --ignore-scripts --omit=optional --no-fund --no-audit
COPY whatsapp/servidor.mjs ./

FROM python:3.14-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home app
COPY --from=ponte /usr/local/bin/node /usr/local/bin/node
COPY --from=ponte /ponte /ponte
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN SECRET_KEY=so-para-montar python manage.py collectstatic --noinput
ENV PYTHONUNBUFFERED=1 PONTE_PASTA=/ponte
USER app
CMD ["python", "servir.py"]
