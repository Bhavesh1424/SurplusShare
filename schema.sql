CREATE DATABASE IF NOT EXISTS surplusshare
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE surplusshare;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  email VARCHAR(191) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('donor', 'receiver', 'admin') NOT NULL,
  organization_name VARCHAR(150) NULL,
  phone VARCHAR(25) NOT NULL,
  area VARCHAR(80) NOT NULL,
  is_verified BOOLEAN NOT NULL DEFAULT FALSE,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS listings (
  id INT AUTO_INCREMENT PRIMARY KEY,
  donor_id INT NOT NULL,
  food_name VARCHAR(150) NOT NULL,
  food_type ENUM('Veg', 'Non-Veg', 'Vegan') NOT NULL DEFAULT 'Veg',
  meals_count INT UNSIGNED NOT NULL,
  quantity_note VARCHAR(120) NULL,
  area VARCHAR(80) NOT NULL,
  address VARCHAR(255) NOT NULL,
  prepared_at DATETIME NOT NULL,
  expiry_time DATETIME NOT NULL,
  status ENUM('Available', 'Claimed', 'Collected', 'Expired', 'Cancelled') NOT NULL DEFAULT 'Available',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_listings_donor FOREIGN KEY (donor_id) REFERENCES users(id) ON DELETE RESTRICT,
  INDEX idx_listings_board (status, expiry_time),
  INDEX idx_listings_area (area, status),
  INDEX idx_listings_donor (donor_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS claims (
  id INT AUTO_INCREMENT PRIMARY KEY,
  listing_id INT NOT NULL UNIQUE,
  receiver_id INT NOT NULL,
  confirmed_by INT NULL,
  claimed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  collected_at DATETIME NULL,
  CONSTRAINT fk_claims_listing FOREIGN KEY (listing_id) REFERENCES listings(id) ON DELETE CASCADE,
  CONSTRAINT fk_claims_receiver FOREIGN KEY (receiver_id) REFERENCES users(id) ON DELETE RESTRICT,
  CONSTRAINT fk_claims_confirmer FOREIGN KEY (confirmed_by) REFERENCES users(id) ON DELETE SET NULL,
  INDEX idx_claims_receiver (receiver_id)
) ENGINE=InnoDB;
