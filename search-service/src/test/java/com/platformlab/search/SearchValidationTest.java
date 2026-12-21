package com.platformlab.search;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

import java.io.IOException;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class SearchValidationTest {
    @ParameterizedTest
    @ValueSource(strings = {"", "?q= ", "?q=map&limit=0", "?q=map&limit=51", "?q=map&offset=-1", "?q=map&offset=9951"})
    void rejectsInvalidSearchBeforeCallingElasticsearch(String query, @Autowired MockMvc mvc) throws Exception {
        mvc.perform(get("/api/search" + query)).andExpect(status().isBadRequest());
    }

    @Test
    void rejectsIncompleteOrAmbiguousSnapshots() {
        Product product = new Product("map", "Terrain map");
        assertThatThrownBy(() -> CatalogIndex.validate(List.of())).isInstanceOf(IOException.class);
        assertThatThrownBy(() -> CatalogIndex.validate(List.of(product, product))).isInstanceOf(IOException.class);
        assertThatThrownBy(() -> CatalogIndex.validate(List.of(new Product("map", " ")))).isInstanceOf(IOException.class);
    }
}
