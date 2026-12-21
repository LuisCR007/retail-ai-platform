terraform {
  required_version = ">= 1.9"
  required_providers {
    snowflake = {
      source  = "snowflakedb/snowflake"
      version = "= 2.24.0"
    }
  }
}

# Sin credenciales en el codigo: el provider lee SNOWFLAKE_ORGANIZATION_NAME, SNOWFLAKE_ACCOUNT_NAME, SNOWFLAKE_USER,
# SNOWFLAKE_PRIVATE_KEY, etc. del entorno. Este repo NO aplica nada: la prueba la corre el dueno de la cuenta.
provider "snowflake" {
  role = "ACCOUNTADMIN" # crear resource monitors y roles lo exige; usar una cuenta de prueba
}

# Cuota baja: la prueba de 30 dias trae creditos limitados y una consulta olvidada no debe agotarlos.
resource "snowflake_resource_monitor" "tienda" {
  name         = "TIENDA_MONITOR"
  credit_quota = var.cuota_creditos
  # Sin frequency/start_timestamp (el provider exige ambos juntos) Snowflake usa ciclo mensual desde la creacion.
  notify_triggers           = [75, 90]
  suspend_trigger           = 100
  suspend_immediate_trigger = 110
}

resource "snowflake_warehouse" "tienda" {
  name                = "TIENDA_WH"
  warehouse_size      = "XSMALL"
  auto_suspend        = 60
  auto_resume         = "true"
  initially_suspended = true
  resource_monitor    = snowflake_resource_monitor.tienda.fully_qualified_name
}

resource "snowflake_database" "tienda" {
  name = "TIENDA"
}

resource "snowflake_schema" "raw" {
  database = snowflake_database.tienda.name
  name     = "RAW"
  comment  = "Eventos CDC tal como llegan de Kafka (RECORD_METADATA, RECORD_CONTENT)"
}

resource "snowflake_schema" "analitica" {
  database = snowflake_database.tienda.name
  name     = "ANALITICA"
  comment  = "Vistas para BI: ventas netas, devoluciones y RFM"
}

resource "snowflake_account_role" "ingesta" {
  name    = "TIENDA_INGESTA"
  comment = "Lo usa el Snowflake Kafka Connector: escribe solo en RAW"
}

resource "snowflake_account_role" "bi_lectura" {
  name    = "TIENDA_BI_LECTURA"
  comment = "Solo lectura sobre ANALITICA para Power BI"
}

# --- ingesta: escribe en RAW, nada mas ---
resource "snowflake_grant_privileges_to_account_role" "ingesta_db" {
  account_role_name = snowflake_account_role.ingesta.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.tienda.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "ingesta_raw" {
  account_role_name = snowflake_account_role.ingesta.name
  privileges        = ["USAGE", "CREATE TABLE", "CREATE STAGE", "CREATE PIPE"]
  on_schema {
    schema_name = snowflake_schema.raw.fully_qualified_name
  }
}

# --- BI: lee ANALITICA y usa el warehouse; no ve RAW ---
resource "snowflake_grant_privileges_to_account_role" "bi_db" {
  account_role_name = snowflake_account_role.bi_lectura.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.tienda.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "bi_schema" {
  account_role_name = snowflake_account_role.bi_lectura.name
  privileges        = ["USAGE"]
  on_schema {
    schema_name = snowflake_schema.analitica.fully_qualified_name
  }
}

resource "snowflake_grant_privileges_to_account_role" "bi_vistas" {
  account_role_name = snowflake_account_role.bi_lectura.name
  privileges        = ["SELECT"]
  on_schema_object {
    all {
      object_type_plural = "VIEWS"
      in_schema          = snowflake_schema.analitica.fully_qualified_name
    }
  }
}

resource "snowflake_grant_privileges_to_account_role" "bi_vistas_futuras" {
  account_role_name = snowflake_account_role.bi_lectura.name
  privileges        = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "VIEWS"
      in_schema          = snowflake_schema.analitica.fully_qualified_name
    }
  }
}

resource "snowflake_grant_privileges_to_account_role" "bi_warehouse" {
  account_role_name = snowflake_account_role.bi_lectura.name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.tienda.name
  }
}
