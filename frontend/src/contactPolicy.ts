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
export function contactDraft(p: Row, now: number) {
  // Expired rules are still available to import explicitly. Start from the
  // active parent so a new limit cannot silently renew unrelated preferences.
  const expiredRules = !!p.rules.expires_at && p.rules.expires_at <= now;
  const overrides = expiredRules ? {} : p.rules;
  return {
    base: p.inherited,
    expiredRules,
    pinned: Object.keys(overrides).filter(
      (k) => k !== "per_kind" || !p.kind_pins,
    ),
    kindPins: expiredRules && p.kind_pins ? [] : p.kind_pins,
    rules: { ...p.inherited, ...overrides },
  };
}

// Compare with the original parent so an unrelated edit never pins a newer inherited limit.
export function contactChanges(form: Row, original: Row, now: number) {
  const permissions: Row = {};
  for (const [key, command] of Object.entries<Row>(form.permissions)) {
    if (same(command, original.permissions[key])) continue;
    if (command.expires_at && command.expires_at <= now)
      throw new Error("单项权限的截止时间已过，请清除或延长有效期。");
    permissions[key] = command;
  }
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
  const changed = form.expiredRules
    ? !!names.length
    : names.length !== Object.keys(original.rules).length ||
      names.some((k) => !same(rules[k], original.rules[k])) ||
      !same(kindPins, original.kind_pins ?? undefined);
  if (changed && rules.expires_at && rules.expires_at <= now)
    throw new Error("联系策略的截止时间已过，请清除或延长有效期。");
  if (!changed && !Object.keys(permissions).length) return;
  return {
    ...(changed ? { rules, kind_pins: kindPins } : {}),
    ...(Object.keys(permissions).length ? { permissions } : {}),
  };
}
