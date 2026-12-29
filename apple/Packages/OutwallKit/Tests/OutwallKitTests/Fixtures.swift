import Foundation

enum TestFixtures {
    static let healthJSON = """
    {
      "status": "ok",
      "database": "sqlite",
      "default_user_id": "local-default",
      "worker_status": "idle",
      "scheduler_status": "idle"
    }
    """

    static func jobSummaryJSON(
        id: String = "job-1",
        companyId: String = "apple",
        title: String = "Senior Systems Engineer",
        flare: String? = "green",
        aiScore: Int? = 91,
        triageStatus: String = "scored",
        salaryStatus: String = "meets_floor",
        salaryMin: Int? = 220000,
        salaryMax: Int? = 250000,
        salaryCurrency: String? = "CAD",
        workplaceType: String? = nil,
        requiresLeetcode: Bool = false
    ) -> String {
        let flareVal = flare.map { "\"\($0)\"" } ?? "null"
        let scoreVal = aiScore.map(String.init) ?? "null"
        let salMinVal = salaryMin.map(String.init) ?? "null"
        let salMaxVal = salaryMax.map(String.init) ?? "null"
        let salCurrVal = salaryCurrency.map { "\"\($0)\"" } ?? "null"
        let workplaceVal = workplaceType.map { "\"\($0)\"" } ?? "null"
        let leetcodeVal = requiresLeetcode ? "true" : "false"

        return """
        {
          "id": "\(id)",
          "company_id": "\(companyId)",
          "external_id": "ext-\(id)",
          "title": "\(title)",
          "location_raw": "Toronto, ON, Canada",
          "locations": ["Toronto, ON, Canada"],
          "team": "Core Platform",
          "url": "https://jobs.example.com/\(id)",
          "posted_date": "2026-12-16",
          "salary_min": \(salMinVal),
          "salary_max": \(salMaxVal),
          "salary_currency": \(salCurrVal),
          "salary_raw": null,
          "workplace_type": \(workplaceVal),
          "requires_leetcode": \(leetcodeVal),
          "first_seen_at": "2026-12-16T10:15:30.123456+00:00",
          "last_seen_at": "2026-12-17T08:00:00Z",
          "matched_territory_id": "terr-toronto",
          "matched_territory": "toronto",
          "matched_territories": ["toronto"],
          "pre_score": 82,
          "matched_keywords": ["swift", "distributed systems"],
          "salary_status": "\(salaryStatus)",
          "triage_status": "\(triageStatus)",
          "filter_reason": null,
          "flare": \(flareVal),
          "ai_score": \(scoreVal),
          "landing_odds": "High",
          "scoring_provider": "gemini",
          "scoring_model": "gemini-2.5-flash",
          "scored_at": "2026-12-17T08:01:00.654321+00:00",
          "status_updated_at": null,
          "tailored_resume_count": 1,
          "applied_tailor_session_id": null,
          "updated_at": "2026-12-17T08:01:00.654321+00:00"
        }
        """
    }

    static func jobListJSON(items: [String], total: Int? = nil) -> String {
        let count = total ?? items.count
        return """
        {
          "total": \(count),
          "limit": 50,
          "offset": 0,
          "items": [\(items.joined(separator: ","))]
        }
        """
    }

    static let jobDetailUnlistedJSON = """
    {
      "id": "job-unlisted",
      "company_id": "nvidia",
      "external_id": "ext-unlisted",
      "title": "Staff Distributed Systems Architect",
      "location_raw": "Remote - Canada",
      "locations": ["Remote - Canada"],
      "team": "Infrastructure",
      "url": "https://jobs.example.com/job-unlisted",
      "posted_date": null,
      "salary_min": null,
      "salary_max": null,
      "salary_currency": null,
      "salary_raw": null,
      "workplace_type": null,
      "requires_leetcode": true,
      "first_seen_at": "2026-12-16T10:15:30.123456+00:00",
      "last_seen_at": "2026-12-17T08:00:00Z",
      "matched_territory_id": "terr-toronto",
      "matched_territory": "toronto",
      "matched_territories": ["toronto"],
      "pre_score": 88,
      "matched_keywords": ["cuda", "go", "kubernetes"],
      "salary_status": "unlisted",
      "triage_status": "scored",
      "filter_reason": "Salary not disclosed; preserved per policy",
      "flare": "green",
      "ai_score": 93,
      "landing_odds": "High",
      "scoring_provider": "gemini",
      "scoring_model": "gemini-2.5-flash",
      "scored_at": "2026-12-17T09:00:00.500000+00:00",
      "status_updated_at": null,
      "tailored_resume_count": 2,
      "applied_tailor_session_id": null,
      "updated_at": "2026-12-17T09:00:00.500000+00:00",
      "description_text": "Design low-latency control planes and GPU scheduling services.",
      "min_base_floor": 190000,
      "floor_currency": "CAD",
      "best_archetype": "Distributed Systems Lead",
      "dealbreakers": [],
      "why_fit": "Strong match on control-plane architecture and telemetry pipelines.",
      "main_gap": "Limited production CUDA kernel authoring experience.",
      "resume_angle": "Emphasize multi-region scheduling and observability.",
      "notes": "Follow up with hiring manager."
    }
    """

    static let companiesJSON = """
    [
      {
        "id": "apple",
        "name": "Apple",
        "connector_type": "apple",
        "connector_config_json": {"locale": "en-us"},
        "broad_portal": true,
        "requires_leetcode": true,
        "enabled": true,
        "last_checked_at": "2026-12-17T08:00:00Z",
        "last_error": null
      },
      {
        "id": "nvidia",
        "name": "NVIDIA",
        "connector_type": "workday",
        "connector_config_json": {"site": "NVIDIAExternalCareerSite"},
        "broad_portal": false,
        "requires_leetcode": true,
        "enabled": true,
        "last_checked_at": null,
        "last_error": null
      }
    ]
    """

    static let territoriesJSON = """
    [
      {
        "id": "terr-toronto",
        "user_id": "local-default",
        "slug": "toronto",
        "label": "Toronto, ON",
        "country": "CA",
        "currency": "CAD",
        "min_base_salary": 190000,
        "priority": 10,
        "patterns_json": ["toronto", "ontario"],
        "exclude_patterns_json": ["intern"],
        "ambiguous_city_json": {},
        "state_abbrev": "ON",
        "remote_only": false
      }
    ]
    """

    static let expeditionJSON = """
    {
      "id": "exp-1",
      "triggered_by_user_id": "local-default",
      "started_at": "2026-12-17T10:00:00.123456+00:00",
      "finished_at": "2026-12-17T10:00:05.123456+00:00",
      "status": "completed",
      "trigger_source": "manual",
      "company_ids": ["apple", "nvidia"],
      "stats": {
        "raw_fetched": 120,
        "new_unseen": 18,
        "territory_matched": 11,
        "passed_pre_filter": 9,
        "salary_rejected": 1,
        "ready_for_flare": 8,
        "queued_for_scoring": 8,
        "errors": {}
      },
      "raw_fetched": 120,
      "new_unseen": 18,
      "territory_matched": 11,
      "passed_pre_filter": 9,
      "salary_rejected": 1,
      "ready_for_flare": 8,
      "queued_for_scoring": 8,
      "errors": {},
      "scoring": null
    }
    """

    static func scoringQueueJSON(
        status: String = "running",
        paused: Bool = false,
        completedInRun: Int = 2,
        pendingBacklog: Int = 5
    ) -> String {
        """
        {
          "user_id": "local-default",
          "status": "\(status)",
          "paused": \(paused ? "true" : "false"),
          "queued_count": 3,
          "in_flight_count": 1,
          "completed_count": 12,
          "failed_count": 0,
          "pending_flare_backlog": \(pendingBacklog),
          "completed_in_run": \(completedInRun),
          "failed_in_run": 0,
          "active_provider": "gemini",
          "active_model": "gemini-2.5-flash",
          "fallback_index": 0,
          "fallback_chain": [
            {
              "provider": "gemini",
              "model": "gemini-2.5-flash",
              "configured": true,
              "reason": null
            }
          ],
          "scoring_rpm": 12,
          "cooldown_until": null,
          "consecutive_failures": 0,
          "last_error": null,
          "last_activity_at": "2026-12-17T10:01:00Z",
          "updated_at": "2026-12-17T10:01:00Z"
        }
        """
    }

    static let scoreAllJSON = """
    {
      "status": "accepted",
      "enqueued_count": 5,
      "total_pending_backlog": 5,
      "queue": \(scoringQueueJSON(status: "running", paused: false, completedInRun: 0, pendingBacklog: 5))
    }
    """

    static let scheduleJSON = """
    {
      "id": "sched-1",
      "user_id": "local-default",
      "enabled": true,
      "cron_expression": "0 8 * * *",
      "timezone": "America/Toronto",
      "company_ids": null,
      "max_batch": 50,
      "auto_score": true,
      "notify_enabled": true,
      "notify_min_flare": "green",
      "next_run_at": "2026-12-18T13:00:00Z",
      "last_run_at": "2026-12-17T13:00:00Z",
      "last_expedition_id": "exp-1",
      "last_status": "completed",
      "last_error": null,
      "running_lock_active": false,
      "notification_channels": {
        "webhook_configured": true,
        "ntfy_configured": true,
        "email_configured": false
      },
      "updated_at": "2026-12-17T13:00:00Z"
    }
    """

    static let testNotificationJSON = """
    {
      "configured_count": 2,
      "sent_count": 2,
      "results": [
        {
          "channel": "ntfy",
          "ok": true,
          "detail": "Delivered test digest",
          "error": null
        },
        {
          "channel": "webhook",
          "ok": true,
          "detail": "200 OK",
          "error": null
        }
      ]
    }
    """
}
