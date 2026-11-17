-- Generated from the SQLAlchemy models (SQLite development schema).
-- Source of truth: app/models/*.py - regenerate with:
--   python -m app.scripts.dump_schema

CREATE TABLE ai_analysis (
	analysis_id INTEGER NOT NULL, 
	complaint_id INTEGER NOT NULL, 
	category VARCHAR(50) NOT NULL, 
	sub_issue VARCHAR(80) NOT NULL, 
	priority VARCHAR(10) NOT NULL, 
	confidence FLOAT, 
	model_version VARCHAR(50) NOT NULL, 
	analyzed_at DATETIME NOT NULL, 
	PRIMARY KEY (analysis_id), 
	FOREIGN KEY(complaint_id) REFERENCES complaints (complaint_id) ON DELETE CASCADE
);

CREATE TABLE alembic_version (
	version_num VARCHAR(32) NOT NULL, 
	CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

CREATE TABLE bookings (
	booking_id INTEGER NOT NULL, 
	request_id INTEGER NOT NULL, 
	customer_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	booking_status VARCHAR(30) NOT NULL, 
	requested_at DATETIME NOT NULL, 
	accepted_at DATETIME, 
	started_at DATETIME, 
	completed_at DATETIME, 
	cancelled_at DATETIME, 
	PRIMARY KEY (booking_id), 
	FOREIGN KEY(request_id) REFERENCES service_requests (request_id) ON DELETE CASCADE, 
	FOREIGN KEY(customer_id) REFERENCES customers (customer_id) ON DELETE CASCADE, 
	FOREIGN KEY(provider_id) REFERENCES providers (provider_id) ON DELETE CASCADE
);

CREATE TABLE complaint_status_history (
	history_id INTEGER NOT NULL, 
	complaint_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	note VARCHAR(255), 
	changed_at DATETIME NOT NULL, 
	PRIMARY KEY (history_id), 
	FOREIGN KEY(complaint_id) REFERENCES complaints (complaint_id) ON DELETE CASCADE
);

CREATE TABLE complaints (
	complaint_id INTEGER NOT NULL, 
	reference_no VARCHAR(20), 
	customer_id INTEGER NOT NULL, 
	complaint_text_urdu TEXT NOT NULL, 
	category VARCHAR(50), 
	sub_issue VARCHAR(80), 
	priority VARCHAR(10), 
	location VARCHAR(255), 
	latitude FLOAT, 
	longitude FLOAT, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (complaint_id), 
	CONSTRAINT uq_complaints_reference_no UNIQUE (reference_no), 
	FOREIGN KEY(customer_id) REFERENCES customers (customer_id) ON DELETE CASCADE
);

CREATE TABLE customers (
	customer_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	address VARCHAR(255), 
	city VARCHAR(100), 
	area VARCHAR(100), 
	latitude FLOAT, 
	longitude FLOAT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (customer_id), 
	FOREIGN KEY(user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE notifications (
	notification_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	booking_id INTEGER, 
	type VARCHAR(20) NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	message TEXT NOT NULL, 
	is_read BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (notification_id), 
	FOREIGN KEY(user_id) REFERENCES users (user_id) ON DELETE CASCADE, 
	FOREIGN KEY(booking_id) REFERENCES bookings (booking_id) ON DELETE CASCADE
);

CREATE TABLE otp_verifications (
	otp_id INTEGER NOT NULL, 
	booking_id INTEGER NOT NULL, 
	otp_hash VARCHAR(64) NOT NULL, 
	nonce INTEGER NOT NULL, 
	expires_at DATETIME NOT NULL, 
	attempt_count INTEGER NOT NULL, 
	verified BOOLEAN NOT NULL, 
	verified_at DATETIME, 
	created_at DATETIME NOT NULL, delivery_channel VARCHAR(10), sent_at DATETIME, send_count INTEGER DEFAULT '0' NOT NULL, 
	PRIMARY KEY (otp_id), 
	FOREIGN KEY(booking_id) REFERENCES bookings (booking_id) ON DELETE CASCADE
);

CREATE TABLE password_reset_tokens (
	reset_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	used BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (reset_id), 
	FOREIGN KEY(user_id) REFERENCES users (user_id) ON DELETE CASCADE
);

CREATE TABLE provider_assignments (
	assignment_id INTEGER NOT NULL, 
	request_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	match_score FLOAT NOT NULL, 
	distance_km FLOAT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	assigned_at DATETIME NOT NULL, 
	PRIMARY KEY (assignment_id), 
	FOREIGN KEY(request_id) REFERENCES service_requests (request_id) ON DELETE CASCADE, 
	FOREIGN KEY(provider_id) REFERENCES providers (provider_id) ON DELETE CASCADE
);

CREATE TABLE providers (
	provider_id INTEGER NOT NULL, 
	user_id INTEGER, 
	external_id VARCHAR(30), 
	name VARCHAR(120) NOT NULL, 
	phone VARCHAR(30), 
	service_type VARCHAR(30) NOT NULL, 
	skills VARCHAR(255), 
	experience_years INTEGER NOT NULL, 
	latitude FLOAT, 
	longitude FLOAT, 
	service_area VARCHAR(255), 
	hourly_rate FLOAT NOT NULL, 
	availability_status VARCHAR(20) NOT NULL, 
	rating_average FLOAT NOT NULL, 
	completed_jobs INTEGER NOT NULL, 
	verification_status VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (provider_id), 
	FOREIGN KEY(user_id) REFERENCES users (user_id) ON DELETE SET NULL
);

CREATE TABLE ratings (
	rating_id INTEGER NOT NULL, 
	booking_id INTEGER NOT NULL, 
	from_user_id INTEGER NOT NULL, 
	from_role VARCHAR(20) NOT NULL, 
	to_user_id INTEGER, 
	rating INTEGER NOT NULL, 
	comment TEXT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (rating_id), 
	CONSTRAINT uq_ratings_booking_from UNIQUE (booking_id, from_role), 
	CONSTRAINT ck_ratings_range CHECK (rating >= 1 AND rating <= 5), 
	FOREIGN KEY(booking_id) REFERENCES bookings (booking_id) ON DELETE CASCADE, 
	FOREIGN KEY(from_user_id) REFERENCES users (user_id) ON DELETE CASCADE, 
	FOREIGN KEY(to_user_id) REFERENCES users (user_id) ON DELETE SET NULL
);

CREATE TABLE service_requests (
	request_id INTEGER NOT NULL, 
	complaint_id INTEGER NOT NULL, 
	customer_id INTEGER NOT NULL, 
	service_type VARCHAR(30) NOT NULL, 
	priority VARCHAR(10), 
	latitude FLOAT, 
	longitude FLOAT, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (request_id), 
	FOREIGN KEY(complaint_id) REFERENCES complaints (complaint_id) ON DELETE CASCADE, 
	FOREIGN KEY(customer_id) REFERENCES customers (customer_id) ON DELETE CASCADE
);

CREATE TABLE users (
	user_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	email VARCHAR(255), 
	phone VARCHAR(20), 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (user_id)
);

CREATE UNIQUE INDEX ix_ai_analysis_complaint_id ON ai_analysis (complaint_id);

CREATE INDEX ix_bookings_customer_id ON bookings (customer_id);

CREATE INDEX ix_bookings_provider_id ON bookings (provider_id);

CREATE INDEX ix_bookings_request_id ON bookings (request_id);

CREATE INDEX ix_complaint_status_history_complaint_id ON complaint_status_history (complaint_id);

CREATE INDEX ix_complaints_customer_id ON complaints (customer_id);

CREATE INDEX ix_complaints_reference_no ON complaints (reference_no);

CREATE INDEX ix_complaints_status ON complaints (status);

CREATE UNIQUE INDEX ix_customers_user_id ON customers (user_id);

CREATE INDEX ix_notifications_booking_id ON notifications (booking_id);

CREATE INDEX ix_notifications_is_read ON notifications (is_read);

CREATE INDEX ix_notifications_user_id ON notifications (user_id);

CREATE UNIQUE INDEX ix_otp_verifications_booking_id ON otp_verifications (booking_id);

CREATE UNIQUE INDEX ix_password_reset_tokens_token_hash ON password_reset_tokens (token_hash);

CREATE INDEX ix_password_reset_tokens_user_id ON password_reset_tokens (user_id);

CREATE INDEX ix_provider_assignments_provider_id ON provider_assignments (provider_id);

CREATE INDEX ix_provider_assignments_request_id ON provider_assignments (request_id);

CREATE UNIQUE INDEX ix_providers_external_id ON providers (external_id);

CREATE INDEX ix_providers_service_type ON providers (service_type);

CREATE UNIQUE INDEX ix_providers_user_id ON providers (user_id);

CREATE INDEX ix_ratings_booking_id ON ratings (booking_id);

CREATE INDEX ix_ratings_from_user_id ON ratings (from_user_id);

CREATE INDEX ix_ratings_to_user_id ON ratings (to_user_id);

CREATE UNIQUE INDEX ix_service_requests_complaint_id ON service_requests (complaint_id);

CREATE INDEX ix_service_requests_customer_id ON service_requests (customer_id);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE UNIQUE INDEX ix_users_phone ON users (phone);

CREATE INDEX ix_users_role ON users (role);
