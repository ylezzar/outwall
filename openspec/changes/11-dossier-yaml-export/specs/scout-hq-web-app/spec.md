# Spec Delta

## ADDED Requirements

### Requirement: Dossier Master YAML Export Action and Browser Download
The Dossier view SHALL provide an `Export Master YAML` button next to the runtime YAML import card that calls `GET /api/v1/dossier/export-yaml` and downloads `master_experience.yaml` from the returned `yaml_content`, while showing loading, success, and error feedback and leaving import behavior unchanged.

#### Scenario: Clicking Export Master YAML downloads the returned YAML file
- **WHEN** the user has a configured Dossier on the Dossier view and clicks `Export Master YAML`
- **THEN** the client MUST call `GET /api/v1/dossier/export-yaml`, create a browser file download named `master_experience.yaml` with the exact `yaml_content` body, and display a success status message

#### Scenario: Export shows loading state and prevents duplicate clicks
- **WHEN** the export request is in flight after the user clicks `Export Master YAML`
- **THEN** the button MUST be disabled and show a loading label until the request completes

#### Scenario: Export failure surfaces an error without losing Dossier state
- **WHEN** `GET /api/v1/dossier/export-yaml` returns `404 Not Found` or another HTTP/network error
- **THEN** the view MUST display an alert with the API error detail and keep the Dossier form and YAML import draft unchanged

#### Scenario: Existing YAML import behavior remains unchanged
- **WHEN** the user imports YAML through the import card while the export action exists
- **THEN** the client MUST continue posting `{ yaml_content }` to `POST /api/v1/dossier/import-yaml` and preserve pasted drafts on `422` errors as before
