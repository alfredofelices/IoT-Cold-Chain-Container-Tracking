FROM mariadb:latest

ENV MYSQL_ROOT_PASSWORD=secret1234
ADD initial_script_devices.sql /docker-entrypoint-initdb.d/ddl.sql
EXPOSE 3306
