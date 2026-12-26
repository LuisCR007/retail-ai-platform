# Contexto: raiz del repo (docker build -f web/Dockerfile .)
FROM node:24-alpine AS build
WORKDIR /src
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
RUN npx ng build

FROM nginxinc/nginx-unprivileged:1.31.7-alpine
# Parches del sistema publicados despues de la imagen base (p. ej. brotli CVE-2026-111497); se vuelve al usuario sin privilegios.
USER root
RUN apk upgrade --no-cache
USER 101
COPY --from=build /src/dist/web/browser /usr/share/nginx/html
ENV BUSCADOR_HOST=buscador PEDIDOS_HOST=pedidos ASISTENTE_HOST=asistente
COPY web/nginx.conf /etc/nginx/templates/default.conf.template
EXPOSE 8080
