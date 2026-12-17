export type RecommendationCategory = "infra" | "ai";
export type RecommendationStatus = "pending" | "accepted" | "rejected" | "resolved";
export type PerformanceImpact = "low" | "medium" | "high";
export type DriftQuality = "ok" | "warning" | "critical";
export type SortField = "priority" | "savings" | "confidence" | "impact";

export type EvidencePrimitive = string | number | boolean | null;
export type EvidenceValue =
  | EvidencePrimitive
  | Array<string | number | Record<string, string | number>>;

export interface WindowSummary {
  start: string;
  end: string;
  days: number;
}

export interface ReconciliationSummaryBlock {
  cur_ai_spend: number;
  gateway_computed_spend: number;
  attributed_ai_spend: number;
  shadow_ai_spend: number;
  drift_usd: number;
  drift_pct: number;
  quality: DriftQuality;
  warning_count: number;
}

export interface RecommendationCountsBlock {
  pending: number;
  accepted: number;
  rejected: number;
  resolved: number;
}

export interface ServiceSpendItem {
  service_name: string;
  infra_spend: number;
  ai_spend: number;
}

export interface RuleSavingsItem {
  rule_type: string;
  category: RecommendationCategory;
  savings: number;
}

export interface SummaryResponse {
  window: WindowSummary;
  total_monthly_spend: number;
  infra_spend: number;
  ai_spend: number;
  potential_monthly_savings: number;
  accepted_monthly_savings: number;
  savings_pct_of_spend: number;
  ai_waste_usd: number;
  ai_waste_percentage: number;
  recommendation_counts: RecommendationCountsBlock;
  spend_by_service: ServiceSpendItem[];
  savings_by_rule: RuleSavingsItem[];
  reconciliation: ReconciliationSummaryBlock;
  last_run_at: string | null;
}

export interface RecommendationItem {
  id: string;
  category: RecommendationCategory;
  rule_type: string;
  service_name: string;
  resource_identifier: string;
  title: string;
  estimated_monthly_savings: number;
  performance_impact: PerformanceImpact;
  impact_summary: string;
  confidence_score: number;
  priority_score: number;
  status: RecommendationStatus;
  basis: string;
  rationale: string;
  evidence: Record<string, EvidenceValue>;
  created_at: string;
  updated_at: string;
}

export interface RecommendationListResponse {
  total: number;
  items: RecommendationItem[];
}

export interface AuditSummaryItem {
  decision: "accepted" | "rejected";
  owner: string;
  note: string | null;
  created_at: string;
}

export interface RecommendationDetailResponse extends RecommendationItem {
  audit: AuditSummaryItem[];
  first_seen_run_id: string;
  last_seen_run_id: string;
}

export interface DecisionRequest {
  decision: "accepted" | "rejected";
  owner?: string;
  note?: string | null;
}

export interface DecisionResponse {
  id: string;
  status: "accepted" | "rejected";
  owner: string;
  note: string | null;
  updated_at: string;
  accepted_monthly_savings: number;
}

export interface ReconciliationWarningItem {
  model_id: string;
  drift_pct: number;
  quality: "warning" | "critical";
}

export interface ReconciliationByModelItem {
  model_id: string;
  cur_cost: number;
  gateway_cost: number;
  drift_usd: number;
  drift_pct: number;
  quality: DriftQuality;
  shadow_spend: number;
}

export interface ShadowSpendItem {
  model_id: string;
  cur_cost: number;
  gateway_cost: number;
  reason: string;
}

export interface ReconciliationDetailResponse {
  summary: ReconciliationSummaryBlock;
  warnings: ReconciliationWarningItem[];
  by_model: ReconciliationByModelItem[];
  shadow_spend: ShadowSpendItem[];
}

export interface DataQualityBlock {
  quarantined_cur_rows: number;
  unpriced_requests: number;
  unattributed_gateway_rows: number;
  insufficient_history_resources: number;
  orphan_telemetry_resources: number;
  untagged_cur_spend_usd: number;
}

export interface IngestRunResponse {
  run_id: string;
  status: "completed" | "failed";
  window: WindowSummary;
  duration_ms: number;
  records_processed: {
    cur_rows: number;
    telemetry_rows: number;
    ai_gateway_rows: number;
  };
  recommendations_generated: number;
  recommendations_resolved: number;
  total_potential_monthly_savings: number;
  reconciliation: ReconciliationSummaryBlock;
  data_quality: DataQualityBlock;
}

export type UploadDatasetSlot =
  | "cur"
  | "telemetry"
  | "gateway"
  | "model_pricing"
  | "instance_pricing"
  | "routing_matrix"
  | "commitment_terms";

export interface IngestUploadResponse extends IngestRunResponse {
  dataset_id: string;
  uploaded_slots: string[];
}

export interface FilterState {
  category: "all" | RecommendationCategory;
  status: "all" | RecommendationStatus;
  impact: "all" | PerformanceImpact;
  service: string;
  sort: SortField;
}
