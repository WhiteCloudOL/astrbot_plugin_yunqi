import { zone, type Row } from "./state";

export type BudgetDrafts = Record<string, { label: string; values: Row }>;

export function dailyQuota(data: Row) {
  const row = data.items.find(
    (r: Row) =>
      !r.inherited &&
      r.dimension === "global" &&
      r.period === "day" &&
      r.metric === "total",
  );
  return {
    id: row?.id || "",
    revision: row?.revision || 0,
    dimension: "global",
    period: "day",
    metric: "total",
    timezone: row?.timezone || zone.value,
    cap: row?.cap ?? null,
    mode: row?.mode || "estimate",
  };
}

export function validBudget(row: Row) {
  return (
    row.cap === null ||
    (Number.isInteger(row.cap) && row.cap >= 0 && row.cap <= 1e13)
  );
}
