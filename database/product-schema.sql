-- =============================================================================
-- ShipScale Product Service Database Schema (MySQL 8.4)
-- Database ownership: product-service exclusively owns shipscale_products.
-- =============================================================================

CREATE DATABASE IF NOT EXISTS shipscale_products
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE shipscale_products;

CREATE TABLE IF NOT EXISTS products (
  id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(120) NOT NULL,
  description TEXT NOT NULL,
  price DECIMAL(10, 2) NOT NULL,
  stock INT NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT chk_products_price_positive CHECK (price > 0),
  CONSTRAINT chk_products_stock_non_negative CHECK (stock >= 0),
  INDEX idx_products_name (name),
  INDEX idx_products_stock (stock)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
