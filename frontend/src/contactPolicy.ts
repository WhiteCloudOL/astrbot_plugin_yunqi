import type { Row } from "./state";

export const direct = [
  "private",
  "daily",
  "interest",
  "reconnect",
  "promise",
  "ritual",
  "care",
];
export const groups = ["group_open", "observe", "group_reply", "air_model"];
export const membership = ["observe", "air_model", "group_reply"];

export function contactDefault(rules: Row, key: string, groupReply?: boolean) {
  const modelAir = ["quiet", "natural", "active"].includes(rules.air);
  if (key === "group_reply" || key === "air_model") return modelAir;
  if (key === "observe")
    return (
      rules.air !== "off" ||
      (groupReply ?? rules.contacts?.group_reply ?? false)
    );
  return direct.includes(key);
}

export function capabilities(kind?: string) {
  if (kind === "private") return direct;
  if (kind === "group") return groups;
  if (kind === "member") return membership;
  return [...direct, ...groups];
}

export const same = (a: unknown, b: unknown) =>
  JSON.stringify(a) === JSON.stringify(b);

// A contact receives resolved limits and the exact set of categories it owns.
export function contactDraft(p: Row) {
  return {
    base: p.inherited,
    pinned: Object.keys(p.rules).filter(
      (k) => k !== "per_kind" || !p.kind_pins,
    ),
    kindPins: p.kind_pins,
    rules: { ...p.inherited, ...p.rules },
  };
}

// Compare with the original parent so an unrelated edit never pins a newer inherited limit.
export function contactRuleChanges(form: Row, original: Row) {
  const rules: Row = {};
  let kindPins: string[] | undefined;
  for (const [key, value] of Object.entries(form.rules || {})) {
    if (key === "per_kind" && form.kindPins) {
      const current = form.rules.per_kind;
      const parent = form.base.per_kind;
      kindPins = [
        ...new Set<string>([
          ...form.kindPins,
          ...Object.keys({ ...parent, ...current }).filter(
            (k) => parent[k] !== current[k],
          ),
        ]),
      ].sort();
      if (kindPins.length) rules[key] = current;
    } else if (
      key !== "contacts" &&
      (form.pinned.includes(key) || !same(value, form.base[key]))
    ) {
      rules[key] = value;
    }
  }
  const names = Object.keys(rules);
  if (
    names.length === Object.keys(original.rules).length &&
    names.every((k) => same(rules[k], original.rules[k])) &&
    same(kindPins, original.kind_pins ?? undefined)
  )
    return;
  return { rules, kind_pins: kindPins };
}
