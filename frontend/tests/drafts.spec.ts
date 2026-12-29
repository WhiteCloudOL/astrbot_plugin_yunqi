import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

test("scope drafts survive navigation and failed saves without accepting edits in flight", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (
      url.origin !== "http://dashboard.test" ||
      (url.pathname !== "/" && !url.pathname.startsWith("/assets/"))
    )
      return route.abort();
    const file = url.pathname === "/" ? "index.html" : url.pathname.slice(1);
    return route.fulfill({ path: resolve("../views/dashboard", file) });
  });
  let release!: () => void;
  const pending = new Promise<void>((resolve) => (release = resolve));
  let submitted = "";
  await page.exposeFunction(
    "apiPost",
    async (operation: string, body: { params: { draft: string } }) => {
      switch (operation) {
        case "bootstrap":
          return {
            worlds: [],
            options: {},
            enabled: true,
            now: 1700000000,
            guide: "saved",
          };
        case "setup":
          return { settings: { revision: 1 } };
        case "quotas":
          return { key: "global", items: [] };
        case "model_scope":
          return {};
        case "prompts":
          return {
            slots: [{ id: "outreach", name: "主动消息", background: true }],
          };
        case "prompt":
          return {
            slot: "outreach",
            instructions: "初始说明",
            revision: 1,
            fields: [],
          };
        case "prompt_save":
          submitted = body.params.draft;
          await pending;
          throw new Error("保存失败，请重试");
        default:
          throw new Error("Unexpected request " + operation);
      }
    },
  );
  await page.addInitScript(() => {
    Object.assign(window, {
      AstrBotPluginView: {
        ready: async () => ({ isDark: false }),
        onContext: () => () => {},
        apiPost: Reflect.get(window, "apiPost"),
      },
    });
  });
  await page.goto("http://dashboard.test/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const warns = () =>
    page.evaluate(
      () =>
        !window.dispatchEvent(new Event("beforeunload", { cancelable: true })),
    );
  await button("模型与用量").click();
  await button("限额").click();
  const limit = page.getByRole("switch", { name: "限制每日 Token 用量" });
  await limit.click();
  await button("提示词").click();
  const prompt = page.getByRole("textbox", { name: "任务说明" });
  await expect(prompt).toHaveValue("初始说明");
  expect(await warns()).toBe(true);
  await button("限额").click();
  await expect(limit).toHaveAttribute("aria-checked", "true");
  await button("撤销").click();
  expect(await warns()).toBe(false);
  await button("提示词").click();
  await prompt.fill("保留我的修改");
  await button("保存提示词").click();
  try {
    await expect.poll(() => submitted).toBe("保留我的修改");
    await page.locator("#prompt-editor textarea").focus();
    await page.keyboard.type("unexpected");
  } finally {
    release();
  }
  await expect(prompt).toBeEditable();
  await expect(prompt).toHaveValue("保留我的修改");
  expect(await warns()).toBe(true);
  expect(errors).toEqual([]);
});
