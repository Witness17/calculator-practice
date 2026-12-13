CREATE DATABASE IF NOT EXISTS work_calculator CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE work_calculator;
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  login VARCHAR(60) NOT NULL UNIQUE,
  display_name VARCHAR(120) NOT NULL,
  password_hash VARCHAR(160) NOT NULL,
  role ENUM('admin','user') NOT NULL DEFAULT 'user',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS calculations (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  project VARCHAR(150) NOT NULL,
  hours DECIMAL(12,2) NOT NULL,
  rate DECIMAL(12,2) NOT NULL,
  expenses DECIMAL(12,2) NOT NULL DEFAULT 0,
  total DECIMAL(14,2) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_calculations_user FOREIGN KEY (user_id) REFERENCES users(id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  INDEX idx_calculations_user_created (user_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
-- Учётные записи создаются приложением при первом подключении: admin 1/1 и user 2/1.

-- Пример создания отдельной учётной записи приложения.
-- Замените CHANGE_ME на свой сложный пароль и ограничьте host адресом
-- сервера/подсети, например 'work_app'@'192.168.1.%', а не открывайте доступ всему Интернету.
-- CREATE USER 'work_app'@'192.168.1.%' IDENTIFIED BY 'CHANGE_ME';
-- GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX ON work_calculator.* TO 'work_app'@'192.168.1.%';
-- FLUSH PRIVILEGES;
