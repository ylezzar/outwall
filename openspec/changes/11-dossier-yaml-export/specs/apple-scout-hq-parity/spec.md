# Spec Delta

## ADDED Requirements

### Requirement: Native Dossier Master YAML Export Action
The native macOS and iOS Dossier view SHALL provide an export action that calls `GET /api/v1/dossier/export-yaml`, decodes `DossierYamlExportResponse`, and lets the user copy or share/save the returned `master_experience.yaml` content locally, with loading and error state handling.

#### Scenario: Export action fetches and exposes downloadable YAML
- **WHEN** the user triggers the Dossier export action with a configured Dossier
- **THEN** the client MUST call `GET /api/v1/dossier/export-yaml`, decode `filename == "master_experience.yaml"` and `yaml_content`, expose the YAML text for copying, and make the exported file available for local share/save

#### Scenario: Export failure displays an error and clears loading state
- **WHEN** `GET /api/v1/dossier/export-yaml` returns `404 Not Found` or another error
- **THEN** the view model MUST stop its export loading state, set an error message from the API error, and keep the current Dossier unchanged

#### Scenario: Export view model behavior is verified offline
- **WHEN** offline Swift Testing runs `ScoutHQParityTests` with a mocked `OutwallAPIClientProtocol`
- **THEN** tests MUST verify export response decoding, the correct request path/method, loading and success state, and error handling with zero live network calls

### Requirement: Native Dossier Load and Save Preserve New Structured Fields
`DossierViewModel` SHALL store `publicationRecords` and `optionalAcademicExperience` decoded from `DossierResponse` and SHALL include both fields in the `DossierUpsertRequest` sent by `PUT /api/v1/dossier` so native saves do not clear them.

#### Scenario: Loading and saving a Dossier carries publication records and optional academic experience
- **WHEN** `DossierViewModel.loadDossier()` decodes a Dossier containing `publication_records` with authors and `optional_academic_experience` roles, and the user calls `saveDossier()`
- **THEN** the view model properties MUST hold the decoded values and the `PUT /api/v1/dossier` JSON body MUST include the same `publication_records` and `optional_academic_experience` fields
