-- Submitted needs and the supplier each one was tasked to.
-- Flyway owns the schema; Hibernate runs with ddl-auto=validate and fails
-- startup if the entity and this table ever drift apart.
CREATE TABLE needs (
    id           UUID                     PRIMARY KEY,
    requester    VARCHAR(100)             NOT NULL,
    product_type VARCHAR(50)              NOT NULL,
    region       VARCHAR(50)              NOT NULL,
    priority     INTEGER                  NOT NULL CHECK (priority BETWEEN 1 AND 5),
    status       VARCHAR(20)              NOT NULL,
    supplier     VARCHAR(100),
    submitted_at TIMESTAMP WITH TIME ZONE NOT NULL
);

-- Status board and "what's open in my region" are the common reads.
CREATE INDEX idx_needs_status ON needs (status);
CREATE INDEX idx_needs_region_status ON needs (region, status);
