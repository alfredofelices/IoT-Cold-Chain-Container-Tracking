-- Create database
CREATE DATABASE IF NOT EXISTS fic_data;

-- Create a new user (with access from any host) and grant privileges to this user on the new database
GRANT ALL PRIVILEGES ON fic_data.* TO 'fic_db_user'@'%' IDENTIFIED BY 'secret1234';

-- After modifying the MariaDB grant tables, execute the following command in order to apply the changes
FLUSH PRIVILEGES;

-- Change to the created database
USE fic_data;

-- Create table for storing containers identification and configuration information
CREATE TABLE IF NOT EXISTS containers (
    id MEDIUMINT NOT NULL AUTO_INCREMENT,
    container_id VARCHAR(50) NOT NULL,
    container_hostname VARCHAR(255),
    sensors_rate INT DEFAULT 0,
    telemetry_rate INT DEFAULT 0,
    status TINYINT DEFAULT 0,
    UNIQUE (container_id),
    PRIMARY KEY (id),
    INDEX idx_container_id (container_id),
    INDEX idx_status (status)
);

-- Insert sample pre-authorized containers
INSERT IGNORE INTO containers (container_id, container_hostname, sensors_rate, telemetry_rate, status)
VALUES ('UC3M-Container-1', '', 500, 1000, 0);
INSERT IGNORE INTO containers (container_id, container_hostname, sensors_rate, telemetry_rate, status)
VALUES ('UC3M-Container-2', '', 500, 1000, 0);
INSERT IGNORE INTO containers (container_id, container_hostname, sensors_rate, telemetry_rate, status)
VALUES ('UC3M-Container-3', '', 500, 1000, 0);
INSERT IGNORE INTO containers (container_id, container_hostname, sensors_rate, telemetry_rate, status)
VALUES ('UC3M-Container-4', '', 500, 1000, 0);
INSERT IGNORE INTO containers (container_id, container_hostname, sensors_rate, telemetry_rate, status)
VALUES ('UC3M-Container-5', '', 500, 1000, 0);
