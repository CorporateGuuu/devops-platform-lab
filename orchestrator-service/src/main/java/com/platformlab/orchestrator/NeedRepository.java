package com.platformlab.orchestrator;

import com.platformlab.common.NeedStatus;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.UUID;

interface NeedRepository extends JpaRepository<NeedEntity, UUID> {

    /** Newest first, so the status board shows recent work at the top. */
    List<NeedEntity> findAllByOrderBySubmittedAtDesc();

    List<NeedEntity> findByRegionAndStatusOrderBySubmittedAtDesc(String region, NeedStatus status);
}
