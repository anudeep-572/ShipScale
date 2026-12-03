-- =============================================================================
-- ShipScale Order Service Database Schema (MySQL 8.4)
-- Database ownership: order-service exclusively owns shipscale_orders.
-- Note: Cross-service references (product_id) are validated via REST APIs,
-- never via cross-database foreign keys or direct SQL joins.
-- =============================================================================

CREATE DATABASE IF NOT EXISTS shipscale_orders
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE shipscale_orders;

CREATE TABLE IF NOT EXISTS orders (
  id INT UNSIGNED NOT NULL AUTO_INCREMENT,
  product_id INT UNSIGNED NOT NULL,
  product_name VARCHAR(120) NOT NULL,
  unit_price DECIMAL(10, 2) NOT NULL,
  quantity INT NOT NULL,
  total_price DECIMAL(12, 2) NOT NULL,
  status ENUM(
    'PENDING',
    'CONFIRMED',
    'PROCESSING',
    'SHIPPED',
    'DELIVERED',
    'CANCELLED'
  ) NOT NULL DEFAULT 'CONFIRMED',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT chk_orders_quantity_positive CHECK (quantity > 0),
  CONSTRAINT chk_orders_total_non_negative CHECK (total_price >= 0),
  INDEX idx_orders_product_id (product_id),
  INDEX idx_orders_status (status),
  INDEX idx_orders_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
