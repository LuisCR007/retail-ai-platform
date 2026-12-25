# Contexto: raiz del repo (docker build -f buscador/Dockerfile .)
FROM rust:1.100.1-slim-trixie AS build
WORKDIR /src
COPY buscador/ .
RUN cargo build --release --locked

FROM gcr.io/distroless/cc-debian13:nonroot
COPY --from=build /src/target/release/buscador /buscador
COPY catalogo/catalogo.json /catalogo.json
COPY recomendador/recomendaciones.json /recomendaciones.json
ENV CATALOGO=/catalogo.json RECOMENDACIONES=/recomendaciones.json
EXPOSE 8080
ENTRYPOINT ["/buscador"]
