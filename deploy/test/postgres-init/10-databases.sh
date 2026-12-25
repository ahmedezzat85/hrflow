#!/bin/sh
# Test stack only, made-up data. One database and owner login per service, plus a runtime login for the Support
# service that has row access only. PUBLIC can connect to neither database, so each login reaches only its own.
set -e
psql -v ON_ERROR_STOP=1 \
     -v hr_user="$HRFLOW_DB_USER" -v hr_pass="$HRFLOW_DB_PASSWORD" -v hr_db="$HRFLOW_DB_NAME" \
     -v so_user="$SUPPORT_OWNER_USER" -v so_pass="$SUPPORT_OWNER_PASSWORD" \
     -v sa_user="$SUPPORT_APP_USER" -v sa_pass="$SUPPORT_APP_PASSWORD" -v s_db="$SUPPORT_DB_NAME" \
     --username "$POSTGRES_USER" --dbname postgres <<'SQL'
CREATE ROLE :"hr_user" LOGIN PASSWORD :'hr_pass' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE :"hr_db" OWNER :"hr_user";
REVOKE ALL ON DATABASE :"hr_db" FROM PUBLIC;

CREATE ROLE :"so_user" LOGIN PASSWORD :'so_pass' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE :"sa_user" LOGIN PASSWORD :'sa_pass' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE :"s_db" OWNER :"so_user";
REVOKE ALL ON DATABASE :"s_db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"s_db" TO :"sa_user";
SQL
