import { modules } from "./labels";
import type { Row } from "./state";

export type RetryRule = {
  attempts?: number | null;
  fallback?: string | null;
};
export type ModelPolicy = Record<string, RetryRule>;

/** Resolve both policy fields independently, leaving the local entry editable. */
export function modelPolicy(
  catalog: Row,
  picks: Row,
  policy: ModelPolicy,
  purpose: string,
  global = false,
) {
  const rule = catalog.rules[purpose];
  const chain: string[] = rule?.order || [];
  const layers: [string, Row, ModelPolicy][] = [
    [global ? "全局" : catalog.scopeName || "本范围", picks, policy],
  ];
  if (!global) {
    for (const parent of catalog.parents || []) {
      if (parent.source !== "全局")
        layers.push([
          parent.source,
          parent.models || {},
          parent.model_policy || {},
        ]);
    }
    layers.push(["全局", catalog.defaults || {}, catalog.default_policy || {}]);
  }

  let primary = "";
  let attempts: number | undefined;
  let fallback: string | undefined;
  let attemptSource = "内置默认";
  let fallbackSource = "内置默认";
  for (const [i, [scope, models, policies]] of layers.entries()) {
    for (const key of [...chain, "default"]) {
      if (!primary && key !== "default") primary = models[key] || "";
      if (!i && key === purpose) continue;
      const entry = policies[key];
      if (!entry) continue;
      const source = scope + (key === "default" ? "默认" : modules[key] || key);
      if (attempts === undefined && entry.attempts != null) {
        attempts = entry.attempts;
        attemptSource = source;
      }
      // An empty value deliberately disables a fallback further up the chain.
      if (
        key !== "default" &&
        fallback === undefined &&
        entry.fallback != null
      ) {
        fallback = entry.fallback;
        fallbackSource = source;
      }
    }
  }
  const session = !primary && !!rule?.session;
  if (session && rule.kind === "text") primary = catalog.resolved?.id || "";
  const allowed = new Set<string>(rule?.ids);
  const compatible: Row[] = rule
    ? catalog.items.filter(
        (item: Row) => item.kind === rule.kind && allowed.has(item.id),
      )
    : [];
  const selected = compatible.find((item) => item.id === primary);
  const inherited = compatible.find((item) => item.id === fallback);
  return {
    primary,
    primaryName:
      selected?.title || primary || (session ? "跟随实际会话" : "未选择"),
    choices: compatible,
    attempts: attempts ?? 3,
    attemptSource,
    fallback: fallback ?? "",
    fallbackSource,
    fallbackName: inherited?.title || fallback || "不使用备选",
  };
}
