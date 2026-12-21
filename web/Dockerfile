# Contexto: raiz del repo (docker build -f web/Dockerfile .)
FROM node:24-alpine AS build
WORKDIR /src
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
RUN npx ng build

FROM nginxinc/nginx-unprivileged:1.31.7-alpine
COPY --from=build /src/dist/web/browser /usr/share/nginx/html
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
