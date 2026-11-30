-- One-time Snowflake setup for the Riverside Coffee demo.
-- Run as ACCOUNTADMIN in a Snowsight worksheet. Safe to rerun.
--
-- What it creates:
--   * Two small warehouses that shut off after 60 seconds idle
--   * A resource monitor that suspends them at a monthly credit cap
--   * The RIVERSIDE database with RAW, STAGING, and MARTS schemas
--   * Three roles, each with only what it needs:
--       LOADER       writes raw files into RAW
--       TRANSFORMER  reads RAW, builds STAGING and MARTS (dbt)
--       REPORTER     reads MARTS only (chatbot, MCP server, web app)
--   * Service users for each role that sign in with a key pair (no passwords)

use role accountadmin;

-- ------------------------------------------------------------ cost controls
create resource monitor if not exists riverside_monthly
    with credit_quota = 20
    frequency = monthly
    start_timestamp = immediately
    triggers
        on 75 percent do notify
        on 100 percent do suspend
        on 110 percent do suspend_immediate;

create warehouse if not exists transform_wh
    warehouse_size = xsmall
    auto_suspend = 60
    auto_resume = true
    initially_suspended = true
    comment = 'Loading and dbt builds';

create warehouse if not exists reporting_wh
    warehouse_size = xsmall
    auto_suspend = 60
    auto_resume = true
    initially_suspended = true
    statement_timeout_in_seconds = 60
    comment = 'Chatbot, MCP server, and web app queries';

alter warehouse transform_wh set resource_monitor = riverside_monthly;
alter warehouse reporting_wh set resource_monitor = riverside_monthly;

-- ------------------------------------------------------------ database
create database if not exists riverside;
create schema if not exists riverside.raw;
create schema if not exists riverside.staging;
create schema if not exists riverside.marts;
create schema if not exists riverside.dev;

-- ------------------------------------------------------------ roles
create role if not exists loader;
create role if not exists transformer;
create role if not exists reporter;
grant role loader to role sysadmin;
grant role transformer to role sysadmin;
grant role reporter to role sysadmin;

grant usage on warehouse transform_wh to role loader;
grant usage on warehouse transform_wh to role transformer;
grant usage on warehouse reporting_wh to role reporter;

grant usage on database riverside to role loader;
grant usage on database riverside to role transformer;
grant usage on database riverside to role reporter;

-- LOADER: owns the raw tables and stage
grant usage, create table, create stage, create file format on schema riverside.raw to role loader;

-- TRANSFORMER: reads raw, builds everything downstream
grant usage on schema riverside.raw to role transformer;
grant select on all tables in schema riverside.raw to role transformer;
grant select on future tables in schema riverside.raw to role transformer;
grant all on schema riverside.staging to role transformer;
grant all on schema riverside.marts to role transformer;
grant all on schema riverside.dev to role transformer;

-- REPORTER: read-only on MARTS, nothing else
grant usage on schema riverside.marts to role reporter;
grant select on all tables in schema riverside.marts to role reporter;
grant select on future tables in schema riverside.marts to role reporter;
grant select on all views in schema riverside.marts to role reporter;
grant select on future views in schema riverside.marts to role reporter;

-- ------------------------------------------------------------ service users
-- Paste each public key (the text between the BEGIN/END lines of the .pub file,
-- with no line breaks) into the matching ALTER USER line below, then run it.
create user if not exists riverside_loader
    type = service default_role = loader default_warehouse = transform_wh;
create user if not exists riverside_dbt
    type = service default_role = transformer default_warehouse = transform_wh;
create user if not exists riverside_reporter
    type = service default_role = reporter default_warehouse = reporting_wh;

grant role loader to user riverside_loader;
grant role transformer to user riverside_dbt;
grant role reporter to user riverside_reporter;

-- alter user riverside_loader   set rsa_public_key = '<loader public key>';
-- alter user riverside_dbt      set rsa_public_key = '<dbt public key>';
-- alter user riverside_reporter set rsa_public_key = '<reporter public key>';
