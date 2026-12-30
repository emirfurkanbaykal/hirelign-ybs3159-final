PRAGMA foreign_keys=ON;
CREATE TABLE hl_campaigns (
	id VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	target VARCHAR, 
	title VARCHAR, 
	body VARCHAR, 
	state VARCHAR, 
	v INTEGER, 
	is_synthetic BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_hl_campaigns_t ON hl_campaigns (t);
CREATE TABLE hl_candidates (
	id VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	name VARCHAR, 
	channel VARCHAR, 
	job VARCHAR, 
	src VARCHAR, 
	active BOOLEAN, 
	archived BOOLEAN, 
	external_id CHAR(32), 
	is_synthetic BOOLEAN NOT NULL, 
	privacy_at BIGINT, 
	v INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (external_id)
);
CREATE INDEX ix_hl_candidates_t ON hl_candidates (t);
CREATE TABLE hl_skills (
	id VARCHAR NOT NULL, 
	label VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (label)
);
CREATE TABLE hl_staff (
	id VARCHAR NOT NULL, 
	email VARCHAR, 
	role VARCHAR, 
	digest VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (email)
);
CREATE TABLE hl_activities (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	k VARCHAR, 
	score FLOAT, 
	target_position VARCHAR(120), 
	source VARCHAR(60), 
	"trigger" VARCHAR(12), 
	ok BOOLEAN, 
	ms INTEGER, 
	tokens INTEGER, 
	rating INTEGER, 
	err VARCHAR, 
	eligible BOOLEAN, 
	c VARCHAR, 
	is_synthetic BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE, 
	FOREIGN KEY(c) REFERENCES hl_campaigns (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_activities_c ON hl_activities (c);
CREATE INDEX ix_hl_activities_t ON hl_activities (t);
CREATE INDEX ix_hl_activities_u ON hl_activities (u);
CREATE TABLE hl_consents (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	allow BOOLEAN, 
	origin VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_consents_t ON hl_consents (t);
CREATE INDEX ix_hl_consents_u ON hl_consents (u);
CREATE TABLE hl_declarations (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	state VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_declarations_t ON hl_declarations (t);
CREATE INDEX ix_hl_declarations_u ON hl_declarations (u);
CREATE TABLE hl_notes (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	body VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_notes_t ON hl_notes (t);
CREATE INDEX ix_hl_notes_u ON hl_notes (u);
CREATE TABLE hl_recipients (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	c VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	click BIGINT, 
	PRIMARY KEY (id), 
	UNIQUE (c, u), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE, 
	FOREIGN KEY(c) REFERENCES hl_campaigns (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_recipients_c ON hl_recipients (c);
CREATE INDEX ix_hl_recipients_t ON hl_recipients (t);
CREATE INDEX ix_hl_recipients_u ON hl_recipients (u);
CREATE TABLE hl_reviews (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	title VARCHAR, 
	body VARCHAR, 
	state VARCHAR, 
	owner VARCHAR, 
	priority VARCHAR, 
	resolution VARCHAR, 
	first BIGINT, 
	resolved BIGINT, 
	v INTEGER, 
	is_synthetic BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_reviews_t ON hl_reviews (t);
CREATE INDEX ix_hl_reviews_u ON hl_reviews (u);
CREATE TABLE hl_sessions (
	id VARCHAR NOT NULL, 
	staff VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(staff) REFERENCES hl_staff (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_sessions_staff ON hl_sessions (staff);
CREATE INDEX ix_hl_sessions_t ON hl_sessions (t);
CREATE TABLE hl_tickets (
	id VARCHAR NOT NULL, 
	u VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	title VARCHAR, 
	body VARCHAR, 
	state VARCHAR, 
	owner VARCHAR, 
	priority VARCHAR, 
	resolution VARCHAR, 
	first BIGINT, 
	resolved BIGINT, 
	v INTEGER, 
	is_synthetic BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(u) REFERENCES hl_candidates (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_tickets_t ON hl_tickets (t);
CREATE INDEX ix_hl_tickets_u ON hl_tickets (u);
CREATE TABLE hl_analysis_skills (
	id VARCHAR NOT NULL, 
	activity VARCHAR NOT NULL, 
	skill VARCHAR NOT NULL, 
	missing BOOLEAN, 
	PRIMARY KEY (id), 
	UNIQUE (activity, skill), 
	FOREIGN KEY(activity) REFERENCES hl_activities (id) ON DELETE CASCADE, 
	FOREIGN KEY(skill) REFERENCES hl_skills (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_analysis_skills_activity ON hl_analysis_skills (activity);
CREATE INDEX ix_hl_analysis_skills_skill ON hl_analysis_skills (skill);
CREATE TABLE hl_messages (
	id VARCHAR NOT NULL, 
	ticket VARCHAR NOT NULL, 
	t BIGINT NOT NULL, 
	email VARCHAR, 
	name VARCHAR, 
	mail_status VARCHAR, 
	privacy_at BIGINT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket) REFERENCES hl_tickets (id) ON DELETE CASCADE
);
CREATE INDEX ix_hl_messages_t ON hl_messages (t);
CREATE INDEX ix_hl_messages_ticket ON hl_messages (ticket);
