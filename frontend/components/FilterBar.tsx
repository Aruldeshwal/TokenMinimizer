"use client";

import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";
import type {
  FilterState,
  PerformanceImpact,
  RecommendationCategory,
  RecommendationStatus,
  SortField,
} from "@/types/finops";

interface FilterBarProps {
  filters: FilterState;
  onChange: (next: FilterState) => void;
}

export function FilterBar({ filters, onChange }: FilterBarProps) {
  const [searchInput, setSearchInput] = useState(filters.service);

  useEffect(() => {
    setSearchInput(filters.service);
  }, [filters.service]);

  useEffect(() => {
    const timer = setTimeout(() => {
      if (searchInput !== filters.service) {
        onChange({ ...filters, service: searchInput });
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput, filters, onChange]);

  const setCategory = (category: "all" | RecommendationCategory) => {
    onChange({ ...filters, category });
  };

  const hasActiveFilters =
    filters.category !== "all" ||
    filters.status !== "all" ||
    filters.impact !== "all" ||
    filters.service.trim() !== "" ||
    filters.sort !== "priority";

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-border bg-surface px-4 py-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => setCategory("all")}
          className={`rounded-badge px-3 py-1.5 text-xs font-medium transition-colors ${
            filters.category === "all"
              ? "bg-white/15 text-text-primary"
              : "text-text-muted hover:bg-white/5 hover:text-text-primary"
          }`}
        >
          All
        </button>
        <button
          type="button"
          data-testid="filter-category-ai"
          onClick={() => setCategory("ai")}
          className={`rounded-badge px-3 py-1.5 text-xs font-medium transition-colors ${
            filters.category === "ai"
              ? "bg-ai-accent/25 text-ai-accent"
              : "text-text-muted hover:bg-white/5 hover:text-text-primary"
          }`}
        >
          AI workloads
        </button>
        <button
          type="button"
          data-testid="filter-category-infra"
          onClick={() => setCategory("infra")}
          className={`rounded-badge px-3 py-1.5 text-xs font-medium transition-colors ${
            filters.category === "infra"
              ? "bg-infra-accent/25 text-infra-accent"
              : "text-text-muted hover:bg-white/5 hover:text-text-primary"
          }`}
        >
          Infrastructure
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <label className="flex items-center gap-1.5 text-xs text-text-muted">
          <span>Status</span>
          <select
            data-testid="filter-status"
            value={filters.status}
            onChange={(e) =>
              onChange({
                ...filters,
                status: e.target.value as "all" | RecommendationStatus,
              })
            }
            className="rounded-badge border border-border bg-surface-elevated px-2.5 py-1.5 text-xs text-text-primary focus:outline-none focus:ring-2 focus:ring-ai-accent"
          >
            <option value="all">All</option>
            <option value="pending">Pending</option>
            <option value="accepted">Accepted</option>
            <option value="rejected">Rejected</option>
            <option value="resolved">Resolved</option>
          </select>
        </label>

        <label className="flex items-center gap-1.5 text-xs text-text-muted">
          <span>Impact</span>
          <select
            aria-label="Filter by impact"
            value={filters.impact}
            onChange={(e) =>
              onChange({
                ...filters,
                impact: e.target.value as "all" | PerformanceImpact,
              })
            }
            className="rounded-badge border border-border bg-surface-elevated px-2.5 py-1.5 text-xs text-text-primary focus:outline-none focus:ring-2 focus:ring-ai-accent"
          >
            <option value="all">All</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </label>

        <label className="flex items-center gap-1.5 text-xs text-text-muted">
          <span>Sort</span>
          <select
            aria-label="Sort recommendations"
            value={filters.sort}
            onChange={(e) =>
              onChange({
                ...filters,
                sort: e.target.value as SortField,
              })
            }
            className="rounded-badge border border-border bg-surface-elevated px-2.5 py-1.5 text-xs text-text-primary focus:outline-none focus:ring-2 focus:ring-ai-accent"
          >
            <option value="priority">Priority</option>
            <option value="savings">Savings</option>
            <option value="confidence">Confidence</option>
            <option value="impact">Impact</option>
          </select>
        </label>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-text-muted" />
          <input
            type="search"
            aria-label="Search service"
            placeholder="Filter service..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            className="w-40 rounded-badge border border-border bg-surface-elevated py-1.5 pl-8 pr-2.5 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ai-accent"
          />
        </div>

        {hasActiveFilters && (
          <button
            type="button"
            onClick={() => {
              setSearchInput("");
              onChange({
                category: "all",
                status: "all",
                impact: "all",
                service: "",
                sort: "priority",
              });
            }}
            className="inline-flex items-center gap-1 rounded-badge border border-border px-2.5 py-1.5 text-xs text-text-muted hover:text-text-primary"
          >
            <X className="h-3 w-3" />
            Clear
          </button>
        )}
      </div>
    </div>
  );
}
