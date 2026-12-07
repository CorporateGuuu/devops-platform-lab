package com.platformlab.orchestrator;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Runs the service against a real PostgreSQL in a throwaway container: Flyway
 * migrates it, Hibernate validates the schema, and the API reads and writes real rows.
 * Skipped (not failed) on machines without Docker; CI runs it on every push.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("postgres")
@Testcontainers(disabledWithoutDocker = true)
class NeedPersistencePostgresTest {

    @Container
    @ServiceConnection
    static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>("postgres:16-alpine");

    @Autowired
    private MockMvc mvc;

    @Autowired
    private JdbcTemplate jdbc;

    @Test
    void flywayAppliedTheMigrationToPostgres() {
        assertThat(jdbc.queryForObject("select version()", String.class)).startsWith("PostgreSQL 16");
        assertThat(jdbc.queryForObject(
                "select count(*) from flyway_schema_history where version = '1' and success", Integer.class))
                .isEqualTo(1);
    }

    @Test
    void submittedNeedIsWrittenToTheNeedsTable() throws Exception {
        String json = mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content("""
                        {"requester":"analyst-pg","productType":"report","region":"west","priority":1}
                        """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.supplier").value("bravo"))
                .andReturn().getResponse().getContentAsString();
        String id = com.jayway.jsonpath.JsonPath.read(json, "$.id");

        assertThat(jdbc.queryForObject(
                "select status || ':' || supplier from needs where id = ?", String.class, UUID.fromString(id)))
                .isEqualTo("TASKED:bravo");

        mvc.perform(get("/api/needs/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.requester").value("analyst-pg"));
    }

    @Test
    void databaseEnforcesThePriorityRangeEvenIfTheApiIsBypassed() {
        assertThatThrownBy(() -> jdbc.update("""
                insert into needs (id, requester, product_type, region, priority, status, submitted_at)
                values (?, 'x', 'imagery', 'east', 9, 'TASKED', now())
                """, UUID.randomUUID()))
                .isInstanceOf(DataIntegrityViolationException.class);
    }
}
