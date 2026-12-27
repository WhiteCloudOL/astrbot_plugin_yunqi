import { clone, type Row } from "./state";

export const presetContacts = [
  "private",
  "group_open",
  "observe",
  "group_reply",
  "air_model",
];

export function applyPreset(
  config: Row,
  source: Row,
  id: string,
  catalog: Row,
) {
  const next = clone(config);
  next.preset = id;
  next.base_preset =
    id === "custom" ? source.base_preset || next.base_preset || "" : id;
  next.features = [
    ...next.features.filter(
      (k: string) => !catalog.preset_features.includes(k),
    ),
    ...source.features.filter((k: string) =>
      catalog.preset_features.includes(k),
    ),
  ];
  next.account_cap = source.account_cap;
  next.proactive_delivery = source.proactive_delivery ?? false;
  next.creative = {
    ...next.creative,
    auto_draw: source.creative?.auto_draw ?? false,
    auto_space: source.creative?.auto_space ?? false,
  };
  for (const key of catalog.preset_fields) next.rules[key] = source.rules[key];
  const settings = source.contacts || source.rules?.contacts;
  if (settings) {
    for (const key of presetContacts) {
      if (Object.hasOwn(settings, key))
        next.rules.contacts[key] = settings[key];
      else delete next.rules.contacts[key];
    }
  }
  return next;
}
