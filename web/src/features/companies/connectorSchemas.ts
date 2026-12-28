export type ConnectorType =
  | "greenhouse"
  | "lever"
  | "ashby"
  | "smartrecruiters"
  | "workday"
  | "apple"
  | "amazon"
  | "oracle_recruiting"
  | "eightfold"
  | "rippling"
  | "comeet"
  | "ukg_pro"
  | "google_careers"
  | "serpapi_google_jobs";

export const CONNECTOR_OPTIONS: ReadonlyArray<{
  value: ConnectorType;
  label: string;
}> = [
  { value: "greenhouse", label: "Greenhouse" },
  { value: "lever", label: "Lever" },
  { value: "ashby", label: "Ashby" },
  { value: "smartrecruiters", label: "SmartRecruiters" },
  { value: "workday", label: "Workday" },
  { value: "apple", label: "Apple" },
  { value: "amazon", label: "Amazon" },
  { value: "oracle_recruiting", label: "Oracle Recruiting Cloud" },
  { value: "eightfold", label: "Eightfold" },
  { value: "rippling", label: "Rippling" },
  { value: "comeet", label: "Comeet" },
  { value: "ukg_pro", label: "UKG Pro Recruiting" },
  { value: "google_careers", label: "Google Careers XML" },
  { value: "serpapi_google_jobs", label: "SerpApi Google Jobs" },
];

export const WORKDAY_INSTANCE_PRESETS = ["wd1", "wd3", "wd5", "wd503"] as const;

export const COMPANY_ID_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;

export function isSupportedConnectorType(value: string): value is ConnectorType {
  return CONNECTOR_OPTIONS.some((option) => option.value === value);
}

/** Derive a backend-valid lowercase company ID slug from a display name. */
export function slugifyCompanyId(name: string): string {
  const normalized = name
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, "$1-$2")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "");
  return normalized.slice(0, 128).replace(/^[-_]+|[-_]+$/g, "");
}

/** Return default connector_config_json values for a given connector type. */
export function getDefaultConnectorConfig(
  connectorType: ConnectorType,
): Record<string, unknown> {
  switch (connectorType) {
    case "greenhouse":
      return { board_token: "" };
    case "lever":
      return { site: "" };
    case "ashby":
      return { job_board_name: "" };
    case "smartrecruiters":
      return { company_identifier: "" };
    case "workday":
      return {
        tenant: "",
        wd_instance: "wd5",
        site: "",
        search_text: "",
        limit: 20,
        max_pages: 5,
      };
    case "apple":
      return {
        locale: "en-us",
        queries: [],
        max_pages: 3,
      };
    case "amazon":
      return {
        query: "",
        max_pages: 3,
        result_limit: 100,
      };
    case "oracle_recruiting":
      return {
        host: "",
        site_number: "",
        search_text: "",
        limit: 100,
        max_pages: 5,
      };
    case "eightfold":
      return {
        host: "",
        domain: "",
        search_text: "",
        location: "",
        max_pages: 5,
      };
    case "rippling":
      return {
        slug: "",
      };
    case "comeet":
      return {
        company_uid: "",
        token: "",
      };
    case "ukg_pro":
      return {
        host: "",
        tenant: "",
        board_id: "",
        search_text: "",
        limit: 50,
        max_pages: 5,
      };
    case "google_careers":
      return {
        query: "",
        employer: "",
        max_jobs: 500,
      };
    case "serpapi_google_jobs":
      return {
        query: "",
        company_match: "",
        location: "United States",
        gl: "us",
        hl: "en",
        chips: "date_posted:week",
        max_pages: 1,
        min_refresh_hours: 24,
      };
  }
}

/** Normalize an existing config by applying defaults without dropping extra keys. */
export function hydrateConnectorConfig(
  connectorType: ConnectorType,
  rawConfig?: Record<string, unknown> | null,
): Record<string, unknown> {
  const defaults = getDefaultConnectorConfig(connectorType);
  if (!rawConfig || typeof rawConfig !== "object" || Array.isArray(rawConfig)) {
    return defaults;
  }
  return {
    ...defaults,
    ...rawConfig,
  };
}

/** Merge guided field updates into existing config, preserving unknown keys. */
export function mergeConnectorConfig(
  existing: Record<string, unknown>,
  updates: Record<string, unknown>,
): Record<string, unknown> {
  return {
    ...existing,
    ...updates,
  };
}

export function parseCommaSeparatedQueries(raw: string): string[] {
  return raw
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export function formatQueriesInput(config: Record<string, unknown>): string {
  const queries = config.queries;
  if (Array.isArray(queries)) {
    return queries.map((item) => String(item).trim()).filter(Boolean).join(", ");
  }
  if (typeof config.query === "string" && config.query.trim()) {
    return config.query.trim();
  }
  return "";
}

export function getStringConfigValue(
  config: Record<string, unknown>,
  key: string,
  fallback = "",
): string {
  const value = config[key];
  return typeof value === "string" ? value : value == null ? fallback : String(value);
}

export function getNumberConfigValue(
  config: Record<string, unknown>,
  key: string,
  fallback: number,
): number {
  const value = config[key];
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) && value !== "" && value != null ? parsed : fallback;
}

export function validateConnectorJsonText(
  raw: string,
): { ok: true; value: Record<string, unknown> } | { ok: false; error: string } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: true, value: {} };
  }
  try {
    const parsed: unknown = JSON.parse(trimmed);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return { ok: false, error: "Connector config JSON must be a JSON object." };
    }
    return { ok: true, value: parsed as Record<string, unknown> };
  } catch (err) {
    return {
      ok: false,
      error: err instanceof Error ? `Invalid JSON: ${err.message}` : "Invalid JSON syntax.",
    };
  }
}

export function validateCompanyDraft(input: {
  id: string;
  name: string;
  connectorType: ConnectorType;
  config: Record<string, unknown>;
}): string | null {
  if (!input.name.trim()) {
    return "Company name is required.";
  }
  if (!COMPANY_ID_PATTERN.test(input.id.trim())) {
    return "Company ID must match ^[a-z0-9][a-z0-9_-]*$ (lowercase letters, digits, hyphens, underscores).";
  }

  switch (input.connectorType) {
    case "greenhouse":
      if (!getStringConfigValue(input.config, "board_token").trim()) {
        return "Greenhouse board_token is required.";
      }
      return null;
    case "lever":
      if (!getStringConfigValue(input.config, "site").trim()) {
        return "Lever site is required.";
      }
      return null;
    case "ashby":
      if (!getStringConfigValue(input.config, "job_board_name").trim()) {
        return "Ashby job_board_name is required.";
      }
      return null;
    case "smartrecruiters":
      if (!getStringConfigValue(input.config, "company_identifier").trim()) {
        return "SmartRecruiters company_identifier is required.";
      }
      return null;
    case "workday":
      if (!getStringConfigValue(input.config, "tenant").trim()) {
        return "Workday tenant is required.";
      }
      if (!getStringConfigValue(input.config, "site").trim()) {
        return "Workday site is required.";
      }
      return null;
    case "oracle_recruiting":
      if (!getStringConfigValue(input.config, "host").trim()) {
        return "Oracle Recruiting Cloud host is required.";
      }
      if (!getStringConfigValue(input.config, "site_number").trim()) {
        return "Oracle Recruiting Cloud site_number is required.";
      }
      return null;
    case "eightfold":
      if (!getStringConfigValue(input.config, "host").trim()) {
        return "Eightfold host is required.";
      }
      if (!getStringConfigValue(input.config, "domain").trim()) {
        return "Eightfold domain is required.";
      }
      return null;
    case "rippling":
      if (!getStringConfigValue(input.config, "slug").trim()) {
        return "Rippling slug is required.";
      }
      return null;
    case "comeet":
      if (!getStringConfigValue(input.config, "company_uid").trim()) {
        return "Comeet company_uid is required.";
      }
      if (!getStringConfigValue(input.config, "token").trim()) {
        return "Comeet token is required.";
      }
      return null;
    case "ukg_pro":
      if (!getStringConfigValue(input.config, "host").trim()) {
        return "UKG Pro host is required.";
      }
      if (!getStringConfigValue(input.config, "tenant").trim()) {
        return "UKG Pro tenant is required.";
      }
      if (!getStringConfigValue(input.config, "board_id").trim()) {
        return "UKG Pro board_id is required.";
      }
      return null;
    case "serpapi_google_jobs": {
      const hasApiKey = Object.keys(input.config).some(
        (key) => key.trim().toLowerCase() === "api_key",
      );
      if (hasApiKey) {
        return "Do not store api_key in connector config. Set OUTWALL_SERPAPI_API_KEY in .env instead.";
      }
      if (!getStringConfigValue(input.config, "query").trim()) {
        return "SerpApi Google Jobs query is required.";
      }
      return null;
    }
    case "google_careers":
    case "apple":
    case "amazon":
      return null;
  }
}
