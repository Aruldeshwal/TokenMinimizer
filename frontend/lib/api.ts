import type {
  DecisionRequest,
  DecisionResponse,
  FilterState,
  IngestRunResponse,
  IngestUploadResponse,
  RecommendationDetailResponse,
  RecommendationListResponse,
  ReconciliationDetailResponse,
  SummaryResponse,
  UploadDatasetSlot,
} from "@/types/finops";

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly detail: string;

  constructor(status: number, detail: string, code = "api_error") {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

export function getApiBaseUrl(): string {
  return (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1").replace(
    /\/+$/,
    ""
  );
}

async function parseError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { detail?: unknown; code?: string };
    const detailStr =
      typeof body.detail === "string"
        ? body.detail
        : body.detail
          ? JSON.stringify(body.detail)
          : `Request failed with status ${res.status}`;
    return new ApiError(res.status, detailStr, body.code ?? "api_error");
  } catch {
    return new ApiError(res.status, `Request failed with status ${res.status}`);
  }
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const res = await fetch(url, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  return (await res.json()) as T;
}

export async function fetchSummary(): Promise<SummaryResponse> {
  return fetchJson<SummaryResponse>("/summary");
}

export async function fetchRecommendations(
  filters?: Partial<FilterState>
): Promise<RecommendationListResponse> {
  const params = new URLSearchParams();
  if (filters?.category && filters.category !== "all") {
    params.set("category", filters.category);
  }
  if (filters?.status && filters.status !== "all") {
    params.set("status", filters.status);
  } else {
    params.set("status", "all");
  }
  if (filters?.impact && filters.impact !== "all") {
    params.set("impact", filters.impact);
  }
  if (filters?.sort) {
    params.set("sort", filters.sort);
  }
  params.set("limit", "200");
  const qs = params.toString();
  return fetchJson<RecommendationListResponse>(`/recommendations${qs ? `?${qs}` : ""}`);
}

export async function fetchRecommendationDetail(id: string): Promise<RecommendationDetailResponse> {
  return fetchJson<RecommendationDetailResponse>(`/recommendations/${encodeURIComponent(id)}`);
}

export async function postDecision(
  id: string,
  payload: DecisionRequest
): Promise<DecisionResponse> {
  return fetchJson<DecisionResponse>(`/recommendations/${encodeURIComponent(id)}/decision`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

const UPLOAD_FORM_FIELD: Record<UploadDatasetSlot, string> = {
  cur: "cur_file",
  telemetry: "telemetry_file",
  gateway: "gateway_file",
  model_pricing: "model_pricing_file",
  instance_pricing: "instance_pricing_file",
  routing_matrix: "routing_matrix_file",
  commitment_terms: "commitment_terms_file",
};

export async function postIngestRun(options?: {
  datasetId?: string | null;
}): Promise<IngestRunResponse> {
  const hasDataset = Boolean(options?.datasetId);
  return fetchJson<IngestRunResponse>("/ingest/run", {
    method: "POST",
    ...(hasDataset ? { body: JSON.stringify({ dataset_id: options?.datasetId }) } : {}),
  });
}

export async function postIngestUpload(
  files: Partial<Record<UploadDatasetSlot, File>>,
  options?: { datasetId?: string | null }
): Promise<IngestUploadResponse> {
  const form = new FormData();
  (Object.entries(files) as Array<[UploadDatasetSlot, File | undefined]>).forEach(
    ([slot, file]) => {
      if (file) {
        form.append(UPLOAD_FORM_FIELD[slot], file);
      }
    }
  );
  if (options?.datasetId) {
    form.append("dataset_id", options.datasetId);
  }

  const res = await fetch(`${getApiBaseUrl()}/ingest/upload`, {
    method: "POST",
    cache: "no-store",
    body: form,
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  return (await res.json()) as IngestUploadResponse;
}

export async function fetchReconciliation(): Promise<ReconciliationDetailResponse> {
  return fetchJson<ReconciliationDetailResponse>("/reconciliation");
}
