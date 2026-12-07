package com.platformlab.orchestrator;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.hamcrest.Matchers.hasItem;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class NeedControllerTest {

    @Autowired
    private MockMvc mvc;

    private static String body(String productType, String region, int priority) {
        return """
                {"requester":"analyst-1","productType":"%s","region":"%s","priority":%d}
                """.formatted(productType, region, priority);
    }

    @Test
    void tasksTheMostReliableSupplier() throws Exception {
        mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content(body("imagery", "east", 2)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("TASKED"))
                .andExpect(jsonPath("$.supplier").value("bravo"));
    }

    @Test
    void reportsUnfulfillableWhenNoSupplierCoversTheRegion() throws Exception {
        mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content(body("imagery", "north", 3)))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.status").value("UNFULFILLABLE"));
    }

    @Test
    void rejectsInvalidRequests() throws Exception {
        mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content(body("", "east", 9)))
                .andExpect(status().isBadRequest());
    }

    @Test
    void returnsNotFoundForUnknownNeed() throws Exception {
        mvc.perform(get("/api/needs/does-not-exist")).andExpect(status().isNotFound());
        mvc.perform(get("/api/needs/00000000-0000-0000-0000-000000000000")).andExpect(status().isNotFound());
    }

    @Test
    void storedNeedCanBeReadBackAndFiltered() throws Exception {
        String json = mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content(body("map", "west", 4)))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String id = com.jayway.jsonpath.JsonPath.read(json, "$.id");

        mvc.perform(get("/api/needs/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.supplier").value("charlie"))
                .andExpect(jsonPath("$.priority").value(4));
        mvc.perform(get("/api/needs").param("region", "west").param("status", "TASKED"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id", hasItem(id)));
    }

    @Test
    void filterNeedsBothRegionAndStatus() throws Exception {
        mvc.perform(get("/api/needs").param("region", "west")).andExpect(status().isBadRequest());
    }

    @Test
    void rejectsFieldsLongerThanTheirColumns() throws Exception {
        mvc.perform(post("/api/needs").contentType(MediaType.APPLICATION_JSON).content(body("x".repeat(51), "east", 1)))
                .andExpect(status().isBadRequest());
    }

    @Test
    void exposesKubernetesProbes() throws Exception {
        mvc.perform(get("/actuator/health/readiness")).andExpect(status().isOk());
        mvc.perform(get("/actuator/health/liveness")).andExpect(status().isOk());
    }
}
