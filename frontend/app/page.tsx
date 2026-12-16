import { DashboardClient } from "@/components/DashboardClient";
import { fetchRecommendations, fetchSummary } from "@/lib/api";
import type {
  FilterState,
  PerformanceImpact,
  RecommendationCategory,
  RecommendationItem,
  RecommendationStatus,
  SortField,
  SummaryResponse,
} from "@/types/finops";

export const dynamic = "force-dynamic";

interface PageProps {
  searchParams?: Record<string, string | string[] | undefined>;
}

function pickStr(val: string | string[] | undefined): string {
  return Array.isArray(val) ? (val[0] ?? "") : (val ?? "");
}

function parseInitialFilters(searchParams?: Record<string, string | string[] | undefined>): FilterState {
  const cat = pickStr(searchParams?.category);
  const st = pickStr(searchParams?.status);
  const imp = pickStr(searchParams?.impact);
  const sort = pickStr(searchParams?.sort);
  const service = pickStr(searchParams?.service);

  const validCat: Array<"all" | RecommendationCategory> = ["all", "ai", "infra"];
  const validStatus: Array<"all" | RecommendationStatus> = [
    "all",
    "pending",
    "accepted",
    "rejected",
    "resolved",
  ];
  const validImpact: Array<"all" | PerformanceImpact> = ["all", "low", "medium", "high"];
  const validSort: SortField[] = ["priority", "savings", "confidence", "impact"];

  return {
    category: validCat.includes(cat as "all" | RecommendationCategory)
      ? (cat as "all" | RecommendationCategory)
      : "all",
    status: validStatus.includes(st as "all" | RecommendationStatus)
      ? (st as "all" | RecommendationStatus)
      : "all",
    impact: validImpact.includes(imp as "all" | PerformanceImpact)
      ? (imp as "all" | PerformanceImpact)
      : "all",
    service,
    sort: validSort.includes(sort as SortField) ? (sort as SortField) : "priority",
  };
}

export default async function Page({ searchParams }: PageProps) {
  const initialFilters = parseInitialFilters(searchParams);

  let initialSummary: SummaryResponse | null = null;
  let initialRecommendations: RecommendationItem[] = [];
  let initialError: string | null = null;

  try {
    const [sumRes, recRes] = await Promise.all([
      fetchSummary(),
      fetchRecommendations({
        category: initialFilters.category,
        status: initialFilters.status,
        impact: initialFilters.impact,
        sort: initialFilters.sort,
      }),
    ]);
    initialSummary = sumRes;
    initialRecommendations = recRes.items;
  } catch (err) {
    initialError = err instanceof Error ? err.message : "Failed to reach the analysis API.";
  }

  return (
    <DashboardClient
      initialSummary={initialSummary}
      initialRecommendations={initialRecommendations}
      initialError={initialError}
      initialFilters={initialFilters}
    />
  );
}
