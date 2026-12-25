# Debezium Connect (incluye el conector PostgreSQL) + Snowflake Kafka Connector (Snowpipe Streaming).
FROM quay.io/debezium/connect:3.3.1.Final
# El conector de Snowflake se publica como jar en Maven Central; fija la version al probarla.
ARG SNOWFLAKE_CONNECTOR_VERSION=3.2.0
RUN mkdir -p /kafka/connect/snowflake && curl -fsSL -o /kafka/connect/snowflake/snowflake-kafka-connector.jar \
    "https://repo1.maven.org/maven2/com/snowflake/snowflake-kafka-connector/${SNOWFLAKE_CONNECTOR_VERSION}/snowflake-kafka-connector-${SNOWFLAKE_CONNECTOR_VERSION}.jar"
