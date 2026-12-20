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

// A draft keeps its original parent snapshot, so a concurrent defaults change
// cannot turn unchanged inherited values into contact overrides on save.
export function contactRules(form: Row) {
  const rules: Row = {};
  for (const [key, value] of Object.entries(form.rules || {})) {
    if (
      key === "contacts" ||
      (!form.pinned.includes(key) && same(value, form.base[key]))
    )
      continue;
    rules[key] = value;
  }
  return rules;
}
