-- Create database
CREATE DATABASE IF NOT EXISTS fic_data;

-- Create a new user (only with local access) and grant privileges to this user on the new database
GRANT ALL PRIVILEGES ON fic_data.* TO 'fic_db_user'@'%' IDENTIFIED BY 'secret1234';

-- After modifying the MariaDB grant tables, execute the following command in order to apply the changes
FLUSH PRIVILEGES;

-- Change to the created database
USE fic_data;

-- Create table for containers telemetry
CREATE TABLE IF NOT EXISTS telemetry (
    id MEDIUMINT NOT NULL AUTO_INCREMENT,
    container_id VARCHAR(50) NOT NULL,
    latitude FLOAT NOT NULL,
    longitude FLOAT NOT NULL,
    temperature FLOAT NOT NULL,
    humidity FLOAT NOT NULL,
    door_open TINYINT,
    current_driver_id VARCHAR(50) NOT NULL,
    refrigerator_fan FLOAT NOT NULL,
    time_stamp FLOAT8 NOT NULL,
    PRIMARY KEY (id)
);

-- Create indexes for better query performance
CREATE INDEX IF NOT EXISTS idx_container_id ON telemetry(container_id);
CREATE INDEX IF NOT EXISTS idx_time_stamp ON telemetry(time_stamp);

-- Query over table telemetry
SELECT container_id, latitude, longitude, temperature, humidity, refrigerator_fan,
       door_open, current_driver_id, time_stamp
FROM telemetry ORDER BY container_id DESC;
