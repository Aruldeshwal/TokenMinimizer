"use client";

import { useEffect, useId, useState, type DragEvent } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileSpreadsheet,
  RotateCcw,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { postIngestUpload } from "@/lib/api";
import type { IngestUploadResponse, UploadDatasetSlot } from "@/types/finops";

interface SlotMeta {
  slot: UploadDatasetSlot;
  label: string;
  defaultFilename: string;
  accept: string;
  description: string;
  group: "core" | "reference";
}

const SLOT_METADATA: SlotMeta[] = [
  {
    slot: "cur",
    label: "AWS CUR 2.0",
    defaultFilename: "cur_export.parquet",
    accept: ".parquet,.csv",
    description: "Billing line items (.parquet or .csv) with effective cost and resource tags",
    group: "core",
  },
  {
    slot: "telemetry",
    label: "Hourly Telemetry",
    defaultFilename: "telemetry_hourly.parquet",
    accept: ".parquet,.csv",
    description: "Hourly CPU, memory, latency, and connection metrics (.parquet or .csv)",
    group: "core",
  },
  {
    slot: "gateway",
    label: "AI Gateway Logs",
    defaultFilename: "gateway_requests.parquet",
    accept: ".parquet,.csv",
    description: "Token counts, salted prompt hashes, model_id, retries (.parquet or .csv)",
    group: "core",
  },
  {
    slot: "model_pricing",
    label: "Model Pricing",
    defaultFilename: "model_pricing.csv",
    accept: ".csv",
    description: "Bedrock / model rates per 1k tokens (.csv)",
    group: "reference",
  },
  {
    slot: "instance_pricing",
    label: "Instance Pricing",
    defaultFilename: "instance_pricing.csv",
    accept: ".csv",
    description: "EC2 / RDS hourly rates and Graviton equivalents (.csv)",
    group: "reference",
  },
  {
    slot: "routing_matrix",
    label: "Routing Matrix",
    defaultFilename: "routing_matrix.csv",
    accept: ".csv",
    description: "Eligible source-to-target model downgrade pairs (.csv)",
    group: "reference",
  },
  {
    slot: "commitment_terms",
    label: "Commitment Terms",
    defaultFilename: "commitment_terms.csv",
    accept: ".csv",
    description: "Savings Plan discount terms (.csv)",
    group: "reference",
  },
];

function inferSlotFromFilename(filename: string): UploadDatasetSlot | null {
  const lower = filename.toLowerCase();
  if (lower.includes("model_pricing") || lower.includes("model-pricing")) return "model_pricing";
  if (lower.includes("instance_pricing") || lower.includes("instance-pricing")) {
    return "instance_pricing";
  }
  if (lower.includes("routing_matrix") || lower.includes("routing-matrix")) return "routing_matrix";
  if (lower.includes("commitment_terms") || lower.includes("commitment-terms")) {
    return "commitment_terms";
  }
  if (lower.includes("telemetry")) return "telemetry";
  if (lower.includes("gateway")) return "gateway";
  if (lower.includes("cur")) return "cur";
  return null;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

interface UnassignedFile {
  id: string;
  file: File;
  targetSlot: UploadDatasetSlot;
}

interface DatasetUploadModalProps {
  open: boolean;
  activeDatasetId: string | null;
  activeUploadedSlots: string[];
  busy: boolean;
  onClose: () => void;
  onUploadSuccess: (res: IngestUploadResponse) => Promise<void>;
  onResetToDemo: () => Promise<void>;
}

export function DatasetUploadModal({
  open,
  activeDatasetId,
  activeUploadedSlots,
  busy,
  onClose,
  onUploadSuccess,
  onResetToDemo,
}: DatasetUploadModalProps) {
  const dropInputId = useId();
  const [selectedFiles, setSelectedFiles] = useState<Partial<Record<UploadDatasetSlot, File>>>({});
  const [unassigned, setUnassigned] = useState<UnassignedFile[]>([]);
  const [draggingAll, setDraggingAll] = useState(false);
  const [draggingSlot, setDraggingSlot] = useState<UploadDatasetSlot | null>(null);
  const [showReference, setShowReference] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !uploading && !busy) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, uploading, busy, onClose]);

  if (!open) {
    return null;
  }

  const handleBatchFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setErrorMsg(null);

    const nextSelected = { ...selectedFiles };
    const nextUnassigned: UnassignedFile[] = [...unassigned];

    Array.from(fileList).forEach((file, idx) => {
      const inferred = inferSlotFromFilename(file.name);
      if (inferred) {
        nextSelected[inferred] = file;
        if (SLOT_METADATA.find((m) => m.slot === inferred)?.group === "reference") {
          setShowReference(true);
        }
      } else {
        const defaultSlot: UploadDatasetSlot = file.name.toLowerCase().endsWith(".csv")
          ? "model_pricing"
          : "cur";
        nextUnassigned.push({
          id: `${Date.now()}-${idx}-${file.name}`,
          file,
          targetSlot: defaultSlot,
        });
      }
    });

    setSelectedFiles(nextSelected);
    setUnassigned(nextUnassigned);
  };

  const assignSlotFile = (slot: UploadDatasetSlot, file: File | null) => {
    setErrorMsg(null);
    setSelectedFiles((prev) => {
      const copy = { ...prev };
      if (file) {
        copy[slot] = file;
      } else {
        delete copy[slot];
      }
      return copy;
    });
  };

  const handleDropAll = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDraggingAll(false);
    handleBatchFiles(e.dataTransfer.files);
  };

  const handleSlotDrop = (slot: UploadDatasetSlot, e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDraggingSlot(null);
    const file = e.dataTransfer.files?.[0] ?? null;
    if (file) {
      assignSlotFile(slot, file);
    }
  };

  const mergedPayload: Partial<Record<UploadDatasetSlot, File>> = { ...selectedFiles };
  for (const item of unassigned) {
    mergedPayload[item.targetSlot] = item.file;
  }
  const queuedCount = Object.keys(mergedPayload).length;

  const handleSubmit = async () => {
    if (queuedCount === 0 || uploading || busy) return;
    setUploading(true);
    setErrorMsg(null);
    try {
      const res = await postIngestUpload(mergedPayload, {
        datasetId: activeDatasetId,
      });
      setSelectedFiles({});
      setUnassigned([]);
      await onUploadSuccess(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleReset = async () => {
    if (uploading || busy) return;
    setUploading(true);
    setErrorMsg(null);
    try {
      await onResetToDemo();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to reset to demo dataset.");
    } finally {
      setUploading(false);
    }
  };

  const coreSlots = SLOT_METADATA.filter((s) => s.group === "core");
  const refSlots = SLOT_METADATA.filter((s) => s.group === "reference");

  const renderSlotRow = (meta: SlotMeta) => {
    const file = selectedFiles[meta.slot];
    const isActivePrev = activeUploadedSlots.includes(meta.slot);
    const isDragging = draggingSlot === meta.slot;
    return (
      <div
        key={meta.slot}
        data-testid={`upload-slot-${meta.slot}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDraggingSlot(meta.slot);
        }}
        onDragLeave={() => setDraggingSlot(null)}
        onDrop={(e) => handleSlotDrop(meta.slot, e)}
        className={`flex flex-wrap items-center justify-between gap-3 rounded-card border px-3.5 py-2.5 transition-colors ${
          isDragging
            ? "border-ai-accent bg-ai-accent/10"
            : "border-border bg-surface-elevated/60"
        }`}
      >
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-text-primary">{meta.label}</span>
            <span className="font-mono text-[11px] text-text-muted">{meta.defaultFilename}</span>
            {!file && (
              <span className="rounded-badge border border-border px-1.5 py-0.5 text-[10px] text-text-muted">
                {isActivePrev ? "Keeping previous upload" : "Demo fallback if omitted"}
              </span>
            )}
          </div>
          <p className="mt-0.5 text-[11px] text-text-muted">{meta.description}</p>
        </div>

        <div className="flex items-center gap-2">
          {file ? (
            <div className="flex items-center gap-2 rounded-badge border border-ai-accent/40 bg-ai-accent/10 px-2.5 py-1 text-xs text-text-primary">
              <FileSpreadsheet className="h-3.5 w-3.5 text-ai-accent" />
              <span className="max-w-[180px] truncate font-mono text-[11px]">{file.name}</span>
              <span className="text-[10px] text-text-muted">{formatFileSize(file.size)}</span>
              <button
                type="button"
                aria-label={`Remove ${meta.label} file`}
                onClick={() => assignSlotFile(meta.slot, null)}
                className="text-text-muted hover:text-danger"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <label className="cursor-pointer rounded-badge border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text-primary hover:bg-white/5">
              Choose file
              <input
                type="file"
                accept={meta.accept}
                className="sr-only"
                onChange={(e) => {
                  const chosen = e.target.files?.[0] ?? null;
                  if (chosen) assignSlotFile(meta.slot, chosen);
                  e.target.value = "";
                }}
              />
            </label>
          )}
        </div>
      </div>
    );
  };

  return (
    <div
      data-testid="upload-dataset-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      onClick={() => {
        if (!uploading && !busy) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Upload dataset files"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-card border border-border bg-surface shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-text-primary">
              Analyze Custom Data (.parquet / .csv)
            </h2>
            <p className="mt-0.5 text-xs text-text-muted">
              Drop one or more billing, telemetry, or AI gateway files. Unchanged slots use the
              active baseline.
            </p>
          </div>
          <button
            type="button"
            disabled={uploading || busy}
            onClick={onClose}
            aria-label="Close upload modal"
            className="rounded-badge border border-border p-1 text-text-muted hover:text-text-primary disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="space-y-4 overflow-y-auto px-5 py-4">
          {/* Batch Drag & Drop Zone */}
          <div
            data-testid="upload-dropzone"
            onDragOver={(e) => {
              e.preventDefault();
              setDraggingAll(true);
            }}
            onDragLeave={() => setDraggingAll(false)}
            onDrop={handleDropAll}
            className={`flex flex-col items-center justify-center rounded-card border-2 border-dashed px-4 py-6 text-center transition-colors ${
              draggingAll
                ? "border-ai-accent bg-ai-accent/10"
                : "border-border bg-surface-elevated/40 hover:border-ai-accent/60"
            }`}
          >
            <Upload className="h-6 w-6 text-ai-accent" />
            <p className="mt-2 text-xs font-medium text-text-primary">
              Drag and drop CUR, Telemetry, AI Gateway, or Pricing files here
            </p>
            <p className="mt-1 text-[11px] text-text-muted">
              Supports Parquet & CSV · Raw prompt/completion text columns are rejected automatically
            </p>
            <label
              htmlFor={dropInputId}
              className="mt-3 cursor-pointer rounded-badge border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-primary hover:bg-white/5"
            >
              Browse files…
            </label>
            <input
              id={dropInputId}
              type="file"
              multiple
              accept=".parquet,.csv"
              className="sr-only"
              onChange={(e) => {
                handleBatchFiles(e.target.files);
                e.target.value = "";
              }}
            />
          </div>

          {/* Unrecognized filenames -> manual slot picker */}
          {unassigned.length > 0 && (
            <div className="space-y-2 rounded-card border border-warning/35 bg-warning/10 p-3">
              <div className="text-xs font-semibold text-warning">
                Assign dropped files to a dataset role
              </div>
              {unassigned.map((entry) => (
                <div
                  key={entry.id}
                  className="flex flex-wrap items-center justify-between gap-2 text-xs"
                >
                  <span className="truncate font-mono text-[11px] text-text-primary">
                    {entry.file.name} ({formatFileSize(entry.file.size)})
                  </span>
                  <div className="flex items-center gap-2">
                    <select
                      aria-label={`Dataset role for ${entry.file.name}`}
                      value={entry.targetSlot}
                      onChange={(e) => {
                        const val = e.target.value as UploadDatasetSlot;
                        setUnassigned((prev) =>
                          prev.map((u) => (u.id === entry.id ? { ...u, targetSlot: val } : u))
                        );
                      }}
                      className="rounded-badge border border-border bg-surface px-2 py-1 text-xs text-text-primary"
                    >
                      {SLOT_METADATA.map((s) => (
                        <option key={s.slot} value={s.slot}>
                          {s.label} ({s.defaultFilename})
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={() =>
                        setUnassigned((prev) => prev.filter((u) => u.id !== entry.id))
                      }
                      aria-label={`Remove ${entry.file.name}`}
                      className="text-text-muted hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Core Data Slots */}
          <div className="space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
              Telemetry & Billing Sources
            </div>
            {coreSlots.map(renderSlotRow)}
          </div>

          {/* Reference CSVs */}
          <div>
            <button
              type="button"
              onClick={() => setShowReference((prev) => !prev)}
              className="flex items-center gap-1.5 text-xs font-medium text-text-muted hover:text-text-primary"
            >
              {showReference ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              <span>Reference Price Books & Routing CSVs (optional)</span>
            </button>
            {showReference && <div className="mt-2 space-y-2">{refSlots.map(renderSlotRow)}</div>}
          </div>

          {errorMsg && (
            <div
              data-testid="upload-error"
              className="rounded-card border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-xs text-danger"
            >
              {errorMsg}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-3">
          <div>
            {activeDatasetId && (
              <button
                type="button"
                data-testid="reset-demo-dataset"
                disabled={uploading || busy}
                onClick={() => void handleReset()}
                className="inline-flex items-center gap-1.5 rounded-badge border border-border px-3 py-1.5 text-xs font-medium text-text-muted hover:text-text-primary disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Reset to demo dataset</span>
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={uploading || busy}
              onClick={onClose}
              className="rounded-badge border border-border px-3 py-1.5 text-xs font-medium text-text-muted hover:text-text-primary disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="button"
              data-testid="upload-submit"
              disabled={queuedCount === 0 || uploading || busy}
              onClick={() => void handleSubmit()}
              className="inline-flex items-center gap-2 rounded-badge bg-ai-accent px-4 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Upload className="h-3.5 w-3.5" />
              <span>
                {uploading
                  ? "Uploading & Analyzing..."
                  : `Upload & Analyze${queuedCount > 0 ? ` (${queuedCount})` : ""}`}
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
