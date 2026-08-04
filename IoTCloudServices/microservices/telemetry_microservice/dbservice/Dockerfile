FROM mariadb:latest

ENV MYSQL_ROOT_PASSWORD=secret1234
ADD initial_script_telemetries.sql /docker-entrypoint-initdb.d/ddl.sql
EXPOSE 3306
