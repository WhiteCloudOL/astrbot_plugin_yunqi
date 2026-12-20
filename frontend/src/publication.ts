import type { Row } from "./state";

export const postDestinations = {
  wall: "本地动态墙",
  qzone: "QQ 空间",
  misskey: "Misskey",
} as const satisfies Record<string, string>;

export const postVisibility: Record<string, Record<string, string>> = {
  wall: { private: "仅自己", followers: "关注者", public: "公开" },
  qzone: { private: "仅自己", friends: "QQ 好友", public: "所有人" },
  misskey: { followers: "关注者", public: "公开" },
};

export type PublisherOption = {
  value: string;
  title: string;
  description?: string;
  avatarKey?: string;
};

export function publisherOption(account: Row): PublisherOption {
  const description = [
    account.nickname ? account.title : "",
    account.version ? "SnowLuma " + account.version : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    value: account.key,
    title: account.nickname || account.title,
    description,
    avatarKey: account.avatar_key || undefined,
  };
}

export function postLabel(row: Row) {
  const target = postDestinations[row.target as keyof typeof postDestinations];
  const scope = postVisibility[row.target]?.[row.visibility];
  return [target, scope].filter(Boolean).join(" · ");
}
