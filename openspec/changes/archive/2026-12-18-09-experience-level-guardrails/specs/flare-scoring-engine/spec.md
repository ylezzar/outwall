# Spec Delta

## ADDED Requirements

### Requirement: Deterministic Two-Tier Experience-Level Guardrails
For newly scored jobs, the scoring engine SHALL include the candidate's `effective_years_of_experience`, `yoe_green_max_years`, and `yoe_amber_max_years` in the scoring prompt when known, and SHALL enforce deterministic two-tier YoE rules before persisting any score: capping `green` to `amber` (`Stretch`, `score <= 74`) inside the Amber band and forcing `red` (`Skip`, `score <= 35`) above the Amber ceiling, with Red rules taking precedence over Amber caps.

#### Scenario: Mandatory experience within Green stretch preserves Green Flare
- **WHEN** a candidate has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, `yoe_amber_max_overage == 4` and an LLM returns `green` (`score: 88`) for a role requiring `"8+ years of experience"` or `"7–10 years of software engineering experience"` (lower bound `7`)
- **THEN** deterministic YoE enforcement MUST NOT trigger and MUST preserve `flare = "green"`, `landing_odds = "High"`, and `score = 88`

#### Scenario: Mandatory experience in Amber band caps Green Flare to Amber
- **WHEN** a candidate has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, `yoe_amber_max_overage == 4` and an LLM returns `green` (`score: 88`, `landing_odds: "High"`) for a role requiring `"9+ years"` or `"10+ years of software engineering experience"`
- **THEN** the engine MUST downgrade the result to `flare = "amber"`, `landing_odds = "Stretch"`, `score <= 74`, append an experience-gap explanation to `main_gap`, set `hard_rule_triggered = true`, and record the reason in `hard_rule_reasons`, while leaving already-`amber` or already-`red` verdicts unchanged

#### Scenario: Mandatory experience above Amber ceiling forces Red Flare
- **WHEN** a candidate has `effective_years_of_experience == 6`, `yoe_green_max_overage == 2`, `yoe_amber_max_overage == 4` and an LLM returns `green` or `amber` (`score: 80`) for a role requiring `"11+ years"` or `"12+ years of industry experience"`
- **THEN** deterministic enforcement MUST override the result to `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, set `hard_rule_triggered = true`, and append the experience dealbreaker to `dealbreakers` and `hard_rule_reasons`

#### Scenario: Preferred-only mentions and company history do not trigger YoE rules
- **WHEN** a job lists `"12+ years of distributed systems"` only under `Preferred Qualifications` (or with a nice-to-have/bonus cue) or mentions `"For over 15 years, Acme Corp has delivered networking products"`
- **THEN** deterministic YoE extraction MUST ignore those lines and preserve the LLM's `green` verdict

#### Scenario: Degree-equivalency tracks resolve against candidate education
- **WHEN** a candidate holds an `M.A.Sc.` degree with `effective_years_of_experience == 6` (`green <= 8`, `amber <= 10`) and Job A requires `"BS + 10 years, MS + 8 years, or PhD + 5 years"` while Job B requires `"BS + 12 years or MS + 10 years"`
- **THEN** Job A MUST resolve to `8` years and preserve `green`, while Job B MUST resolve to `10` years and cap a `green` verdict to `amber`

#### Scenario: Red hard rules take precedence over Amber experience cap
- **WHEN** an LLM returns `green` (`score: 88`) for a role requiring both `"10+ years of experience"` (Amber band) and `"Active TS/SCI security clearance"` (Red hard rule) for a candidate without clearance
- **THEN** the engine MUST enforce `flare = "red"`, `landing_odds = "Skip"`, `score <= 35`, and include the clearance dealbreaker in `dealbreakers`

#### Scenario: Missing effective YoE skips deterministic YoE gating safely
- **WHEN** the candidate's dossier has `effective_years_of_experience == null`
- **THEN** scoring prompts MUST omit numeric YoE bounds and deterministic YoE rules MUST NOT trigger or alter the LLM verdict
