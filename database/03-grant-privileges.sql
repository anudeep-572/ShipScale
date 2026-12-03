-- Grant the application user privileges on the Order Service database
-- (MySQL Docker entrypoint automatically grants privileges only on MYSQL_DATABASE).
GRANT ALL PRIVILEGES ON shipscale_products.* TO 'shipscale_user'@'%';
GRANT ALL PRIVILEGES ON shipscale_orders.* TO 'shipscale_user'@'%';
FLUSH PRIVILEGES;
