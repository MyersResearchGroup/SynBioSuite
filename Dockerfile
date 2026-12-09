
# ==========================================
# Stage 1: Build frontend
# ==========================================
FROM node:20-bookworm AS frontend

# Install internal CA certificate
COPY certs/internal-root-ca.crt \
    /usr/local/share/ca-certificates/internal-root-ca.crt

RUN update-ca-certificates

WORKDIR /frontend

COPY frontend/package*.json ./
COPY frontend/public/vendor/xlsx-0.20.3.tgz ./public/vendor/xlsx-0.20.3.tgz

RUN npm install

COPY frontend/ ./

# Same-origin backend requests
ARG VITE_SYNBIOSUITE_API=""

# External services
ARG VITE_IBIOSIM_API="https://ibiosimconnector-api.azurewebsites.net/api/orchestrators/analyze"
ARG VITE_SBOL_CANVAS_URL="https://sbolcanvas.nist.gov"
ARG VITE_SEQIMPROVE_URL="https://seqimprove.nist.gov"

RUN NODE_OPTIONS="--max-old-space-size=8192" \
    VITE_SYNBIOSUITE_API="" \
    npm run build


# ==========================================
# Stage 2: SynBioSuite Python backend
# ==========================================
FROM tiangolo/uwsgi-nginx-flask:python3.10

USER root

# ==========================================
# Install system dependencies and CA support
# ==========================================
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*


# ==========================================
# Install internal Caddy CA
# ==========================================
COPY certs/caddy-local-root.crt \
    /usr/local/share/ca-certificates/caddy-local-root.crt


# ==========================================
# Install NIST CA certificates
# ==========================================
COPY certs/2036-07-27_NISTIssuingCA03.crt \
    /usr/local/share/ca-certificates/2036-07-27_NISTIssuingCA03.crt

COPY certs/2038-08-01_NISTRoot02.crt \
    /usr/local/share/ca-certificates/2038-08-01_NISTRoot02.crt


# ==========================================
# Update system certificate trust store
# ==========================================
RUN chmod 644 /usr/local/share/ca-certificates/*.crt && \
    update-ca-certificates


# ==========================================
# Configure Python SSL certificate trust
# ==========================================
ENV REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt


# ==========================================
# Backend configuration
# ==========================================
WORKDIR /app

ENV STATIC_PATH=/app/app/static
ENV LISTEN_PORT=5003

RUN mkdir -p /app/data /app/uploads


# ==========================================
# Install backend dependencies
# ==========================================
COPY backend/requirements.txt /app/

RUN python -m pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt


# ==========================================
# Install SynBioSuite backend application
# ==========================================
COPY backend/sbs_server/ /app/

RUN chown -R www-data:www-data /app/uploads && \
    chmod 755 /app/uploads


# ==========================================
# Install compiled frontend
# ==========================================
COPY --from=frontend /frontend/dist/ \
    /usr/share/nginx/html/synbiosuite/


# ==========================================
# Configure Nginx
# ==========================================
COPY docker/nginx.conf \
    /etc/nginx/conf.d/synbiosuite.conf


# ==========================================
# Runtime entrypoint
# ==========================================
COPY --chmod=755 docker/entrypoint.sh /app/prestart.sh


# ==========================================
# Expose application port
# ==========================================
EXPOSE 5002
