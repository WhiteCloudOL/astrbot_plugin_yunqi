import { expect, test } from "@playwright/test";
import { contactChanges, contactDraft } from "../src/contactPolicy";

const conversation = {
  inherited: { daily_cap: 1, per_kind: { interest: 2 }, use_timing: false },
  rules: {
    expires_at: 2000,
    daily_cap: 2,
    topics: ["手作"],
    per_kind: { daily: 3 },
  },
  kind_pins: ["daily", "interest"],
  permissions: {
    mention: { effect: "deny", expires_at: 2000 },
    learn: { effect: "deny", expires_at: null },
  },
};

test("a new rule on an expired policy does not renew old limits or replay denials", () => {
  const form = structuredClone({
    ...contactDraft(conversation, 2000),
    permissions: conversation.permissions,
  });
  expect(form.rules.daily_cap).toBe(1);
  expect(form.rules.per_kind).toEqual({ interest: 2 });
  expect(contactChanges(form, conversation, 2000)).toBeUndefined();
  form.rules.use_timing = true;
  expect(contactChanges(form, conversation, 2000)).toEqual({
    rules: { use_timing: true },
    kind_pins: [],
  });
});

test("a changed permission keeps its expiry and cannot be saved after it expires", () => {
  const form = structuredClone({
    ...contactDraft(conversation, 1900),
    permissions: conversation.permissions,
  });
  form.permissions.mention.effect = "allow";
  expect(contactChanges(form, conversation, 1900)).toEqual({
    permissions: { mention: { effect: "allow", expires_at: 2000 } },
  });
  expect(() => contactChanges(form, conversation, 2000)).toThrow(/截止时间/);
  form.permissions.mention.effect = "deny";
  form.rules.daily_cap = 4;
  expect(() => contactChanges(form, conversation, 2000)).toThrow(/截止时间/);
});
