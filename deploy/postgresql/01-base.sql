-- À lancer en tant que postgres : sudo -u postgres psql -v pwd="'mot-de-passe'" -f 01-base.sql
CREATE ROLE mindmapper LOGIN PASSWORD :pwd;
CREATE DATABASE mindmapper OWNER mindmapper ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE mindmapper FROM PUBLIC;
\connect mindmapper
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
