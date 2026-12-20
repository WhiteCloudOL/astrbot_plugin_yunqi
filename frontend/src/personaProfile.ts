type ProfileField = {
  title: string;
  kind?: "text" | "long";
  placeholder?: string;
  help?: string;
  span?: boolean;
};

export const profileFields: Record<string, ProfileField> = {
  label: { title: "角色显示名" },
  aliases: {
    title: "别名与称呼",
    placeholder: "例如 小云、云酱",
    help: "多个别名用顿号或逗号分开，可以用于识别群内对角色的称呼。",
  },
  age: { title: "年龄", placeholder: "如 22 岁、成年、年龄不详" },
  birthday: {
    title: "生日",
    placeholder: "如 6月18日、2000-06-18",
    help: "明确的公历日期会作为角色自己的特殊日期。",
  },
  gender: { title: "性别" },
  species: { title: "种族或物种" },
  home: { title: "常住地点", span: true },
  occupation: { title: "身份、职业与学业", kind: "long", span: true },
  persona: { title: "角色经历与背景", kind: "long", span: true },
  personality: { title: "性格特点", kind: "long" },
  values: { title: "价值观与原则", kind: "long" },
  baseline: { title: "平常的心情", span: true },
  goals: { title: "生活目标", kind: "long", span: true },
  interests: {
    title: "兴趣与爱好",
    kind: "long",
    placeholder: "可用顿号分开具体爱好",
  },
  likes: { title: "喜欢的事物", kind: "long" },
  dislikes: { title: "不喜欢的事物", kind: "long" },
  habits: { title: "生活习惯", kind: "long" },
  diet: { title: "饮食偏好", kind: "long" },
  skills: { title: "能力与专长", kind: "long" },
  appearance: { title: "稳定形象", kind: "long" },
  wardrobe: { title: "衣着偏好", kind: "long" },
  voice: { title: "语气与表达", kind: "long" },
  social_style: { title: "社交行为风格", kind: "long" },
  examples: { title: "场景示例", kind: "long" },
  boundaries: { title: "始终遵守的边界", kind: "long", span: true },
};

export const profileSections = {
  profile: {
    title: "身份与背景",
    keys: [
      "label",
      "aliases",
      "age",
      "birthday",
      "gender",
      "species",
      "home",
      "occupation",
      "persona",
    ],
  },
  traits: {
    title: "性格与目标",
    keys: ["personality", "values", "baseline", "goals"],
  },
  living: {
    title: "生活与喜好",
    keys: ["interests", "likes", "dislikes", "habits", "diet", "skills"],
  },
  expression: {
    title: "形象与表达",
    keys: [
      "appearance",
      "wardrobe",
      "voice",
      "social_style",
      "examples",
      "boundaries",
    ],
  },
};
