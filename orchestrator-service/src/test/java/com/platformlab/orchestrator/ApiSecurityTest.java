package com.platformlab.orchestrator;

import java.time.Instant;
import java.util.Base64;
import java.util.Date;

import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.RSASSASigner;
import com.nimbusds.jose.jwk.RSAKey;
import com.nimbusds.jose.jwk.gen.RSAKeyGenerator;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = {"JWT_ISSUER=https://issuer.test", "spring.datasource.url=jdbc:h2:mem:jwt;MODE=PostgreSQL;DATABASE_TO_LOWER=TRUE;DEFAULT_NULL_ORDERING=HIGH"})
@AutoConfigureMockMvc
@AutoConfigureObservability
@ActiveProfiles({"memory", "jwt"})
class ApiSecurityTest {
    @Autowired MockMvc mvc;
    private static RSAKey signer;

    @DynamicPropertySource
    static void keys(DynamicPropertyRegistry registry) throws JOSEException {
        signer = new RSAKeyGenerator(2048).generate();
        String data = Base64.getEncoder().encodeToString(signer.toRSAPublicKey().getEncoded());
        registry.add("JWT_PUBLIC_KEY", () -> "-----BEGIN PUBLIC KEY-----\n" + data + "\n-----END PUBLIC KEY-----");
    }

    private JWTClaimsSet.Builder claims(String scope) {
        return new JWTClaimsSet.Builder().issuer("https://issuer.test").audience("orchestrator-service")
                .subject("analyst").claim("scope", scope).expirationTime(Date.from(Instant.now().plusSeconds(300)));
    }

    private String bearer(JWTClaimsSet.Builder claims, RSAKey key) throws JOSEException {
        var jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.RS256), claims.build());
        jwt.sign(new RSASSASigner(key));
        return "Bearer " + jwt.serialize();
    }

    @Test
    void probesAndMetricsRemainAvailable() throws Exception {
        mvc.perform(get("/actuator/health/readiness")).andExpect(status().isOk());
        mvc.perform(get("/actuator/prometheus")).andExpect(status().isOk());
        mvc.perform(get("/api/needs")).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/needs")).andExpect(status().isUnauthorized());
    }

    @Test
    void rejectsUntrustedOrInvalidTokens() throws Exception {
        for (String token : new String[]{
                bearer(claims("needs.read"), new RSAKeyGenerator(2048).generate()),
                bearer(claims("needs.read").issuer("https://other.test"), signer),
                bearer(claims("needs.read").audience("catalog"), signer),
                bearer(claims("needs.read").expirationTime(null), signer),
                bearer(claims("needs.read").expirationTime(new Date(0)), signer)}) {
            mvc.perform(get("/api/needs").header("Authorization", token)).andExpect(status().isUnauthorized());
        }
    }

    @Test
    void enforcesIndependentReadAndWriteScopes() throws Exception {
        String read = bearer(claims("needs.read"), signer);
        String write = bearer(claims("needs.write"), signer);
        mvc.perform(get("/api/needs").header("Authorization", read)).andExpect(status().isOk());
        mvc.perform(get("/api/needs/123").header("Authorization", write)).andExpect(status().isForbidden());
        mvc.perform(post("/api/needs").header("Authorization", read)).andExpect(status().isForbidden());
        mvc.perform(post("/api/needs").header("Authorization", write).contentType("application/json").content("""
                {"requester":"analyst","productType":"imagery","region":"east","priority":1}
                """)).andExpect(status().isCreated());
    }
}
