# Contexto: raiz del repo (docker build -f pedidos/Dockerfile .)
FROM mcr.microsoft.com/dotnet/sdk:10.0.404-alpine3.24 AS build
WORKDIR /src
COPY global.json .
COPY pedidos/ pedidos/
RUN dotnet publish pedidos -c Release -o /app

FROM mcr.microsoft.com/dotnet/aspnet:10.0.15-alpine3.24
WORKDIR /app
COPY --from=build /app .
COPY catalogo/catalogo.json .
ENV ASPNETCORE_HTTP_PORTS=8080 CATALOGO=/app/catalogo.json
USER 1654
EXPOSE 8080
ENTRYPOINT ["dotnet", "Pedidos.dll"]
