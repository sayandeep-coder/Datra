/**
 * API contracts (mirror of docs/api/openapi.json). Every response from the backend is validated at runtime with these
 * schemas, so a contract drift shows up as a clear error instead of a broken render.
 */
import { z } from "zod";

const uuid = z.string().min(1);
const scalar = z.union([z.string(), z.number(), z.boolean(), z.null()]);

export const AxisSchema = z.object({ label: z.string(), unit: z.string().nullable().optional(), type: z.enum(["category", "time", "numeric"]).default("category") });
export const SeriesSchema = z.object({ name: z.string(), values: z.array(z.number().nullable()) });

export const ChartSpecSchema = z.object({
  kind: z.enum(["line", "bar", "histogram", "box", "scatter", "kpi", "map"]),
  title: z.string(),
  x: AxisSchema.nullable().optional(),
  y: AxisSchema.nullable().optional(),
  labels: z.array(z.string()).default([]),
  series: z.array(SeriesSchema).default([]),
  unit: z.string().nullable().optional(),
  notes: z.string().nullable().optional(),
});
export type ChartSpec = z.infer<typeof ChartSpecSchema>;

export const TableSchema = z.object({
  title: z.string(),
  columns: z.array(z.string()),
  rows: z.array(z.array(scalar)),
  total_rows: z.number(),
  truncated: z.boolean().default(false),
});
export type TableData = z.infer<typeof TableSchema>;

export const MetricSchema = z.object({ name: z.string(), value: z.number().nullable(), unit: z.string().nullable().optional(), description: z.string().nullable().optional() });
export type Metric = z.infer<typeof MetricSchema>;

export const EvidenceSchema = z.object({
  kind: z.enum(["sql", "document", "definition"]),
  id: z.string(),
  summary: z.string(),
  score: z.number().nullable().optional(),
  detail: z.record(z.string(), scalar).default({}),
});
export type Evidence = z.infer<typeof EvidenceSchema>;

export const ContextSchema = z.object({
  session_id: z.string(),
  intent: z.string(),
  metric: z.string().nullable().optional(),
  filters: z.record(z.string(), scalar).default({}),
  date_range: z.string().nullable().optional(),
});

export const EnvelopeSchema = z.object({
  schema_version: z.string().optional(),
  status: z.enum(["ok", "no_data", "clarification", "unsupported", "error"]),
  answer: z.string(),
  metrics: z.array(MetricSchema).default([]),
  tables: z.array(TableSchema).default([]),
  charts: z.array(ChartSpecSchema).default([]),
  evidence: z.array(EvidenceSchema).default([]),
  warnings: z.array(z.string()).default([]),
  context: ContextSchema.nullable().optional(),
  follow_ups: z.array(z.string()).default([]),
});
export type Envelope = z.infer<typeof EnvelopeSchema>;

/** Discriminated artifact union (stable ids come from the backend). */
export const ArtifactSchema = z.discriminatedUnion("kind", [
  z.object({ id: z.string(), kind: z.literal("chart"), spec: ChartSpecSchema }),
  z.object({ id: z.string(), kind: z.literal("table"), spec: TableSchema }),
]);
export type Artifact = z.infer<typeof ArtifactSchema>;

export const MessageStatus = z.enum(["pending", "complete", "failed", "cancelled", "interrupted"]);
export type MessageStatusT = z.infer<typeof MessageStatus>;

export const MessageSchema = z.object({
  id: uuid,
  conversation_id: uuid,
  sequence: z.number(),
  role: z.enum(["user", "assistant"]),
  text: z.string(),
  status: MessageStatus,
  response: EnvelopeSchema.nullable().optional(),
  artifacts: z.array(z.unknown()).default([]),
  run_id: z.string().nullable().optional(),
  created_at: z.string(),
});
export type Message = Omit<z.infer<typeof MessageSchema>, "artifacts"> & { artifacts: Artifact[] };

export const MessageListSchema = z.object({ items: z.array(MessageSchema), next_cursor: z.number().nullable().optional() });

export const ConversationSchema = z.object({
  id: uuid,
  title: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
  last_message_at: z.string(),
  archived_at: z.string().nullable().optional(),
});
export type Conversation = z.infer<typeof ConversationSchema>;
export const ConversationListSchema = z.object({ items: z.array(ConversationSchema), next_cursor: z.string().nullable().optional() });

export const SessionSchema = z.object({ authenticated: z.boolean(), csrf_token: z.string().nullable().optional(), expires_in: z.number().nullable().optional() });

export const RunStatus = z.enum(["running", "completed", "failed", "cancelled", "interrupted"]);
export type RunStatusT = z.infer<typeof RunStatus>;
export const RunSchema = z.object({
  id: uuid,
  conversation_id: uuid,
  status: RunStatus,
  cancel_requested: z.boolean().default(false),
  user_message_id: uuid,
  assistant_message_id: uuid,
  error_code: z.string().nullable().optional(),
});
export type Run = z.infer<typeof RunSchema>;

export const RunReferenceSchema = z.object({ run_id: uuid, status: RunStatus, user_message_id: uuid, assistant_message_id: uuid });

// ---- SSE events (data member of each frame) ------------------------------------------------------------------
const SidebarUpdate = z.object({ id: uuid, title: z.string(), last_message_at: z.string(), updated_at: z.string() });

export const StreamEventSchema = z.discriminatedUnion("event", [
  z.object({ event: z.literal("run.started"), seq: z.number(), data: z.object({ run_id: uuid, conversation_id: uuid, user_message_id: uuid, assistant_message_id: uuid }) }),
  z.object({
    event: z.literal("progress"),
    seq: z.number(),
    data: z.object({ stage: z.string(), label: z.string(), state: z.enum(["started", "done"]) }),
  }),
  z.object({ event: z.literal("answer.delta"), seq: z.number(), data: z.object({ message_id: uuid, text: z.string() }) }),
  z.object({ event: z.literal("artifact"), seq: z.number(), data: z.object({ message_id: uuid, id: z.string(), kind: z.enum(["chart", "table"]), spec: z.unknown() }) }),
  z.object({
    event: z.literal("run.completed"),
    seq: z.number(),
    data: z.object({ run_id: uuid, conversation_id: uuid, message_id: uuid, status: z.string(), response: EnvelopeSchema, conversation: SidebarUpdate }),
  }),
  z.object({
    event: z.literal("run.error"),
    seq: z.number(),
    data: z.object({ run_id: uuid, code: z.string(), message: z.string(), retryable: z.boolean(), message_id: uuid.nullable().optional() }),
  }),
  z.object({ event: z.literal("run.cancelled"), seq: z.number(), data: z.object({ run_id: uuid, message_id: uuid }) }),
]);
export type StreamEvent = z.infer<typeof StreamEventSchema>;

export const ErrorBodySchema = z.object({ error: z.object({ code: z.string(), message: z.string(), request_id: z.string().optional(), details: z.unknown().optional() }) });
