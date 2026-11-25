import { expect, Page, test } from "@playwright/test";

const API = "http://127.0.0.1:8010/api";

function uniqueEmail(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}@example.com`;
}

async function registerThroughUi(page: Page, email: string) {
  await page.goto("/account");
  await page.getByRole("button", { name: "注册" }).click();
  await page.getByLabel("昵称").fill("端到端测试");
  await page.getByLabel("邮箱").fill(email);
  await page.getByLabel("密码").fill("strong-password-123");
  await page.getByRole("button", { name: "创建账号" }).click();
  await expect(page.getByRole("heading", { name: "我的账号" })).toBeVisible();
}

async function cleanup(page: Page) {
  await page.request.delete(`${API}/profiles/me`);
}

async function createItem(page: Page, payload: Record<string, unknown>) {
  const response = await page.request.post(`${API}/wardrobe`, { data: payload });
  expect(response.ok()).toBeTruthy();
  return response.json();
}

test("用户注册、会话持久化和退出", async ({ page }) => {
  const email = uniqueEmail("auth");
  await registerThroughUi(page, email);
  await page.reload();
  await expect(page.getByText(email)).toBeVisible();
  await page.getByRole("button", { name: "退出登录" }).click();
  await expect(page.getByLabel("密码")).toBeVisible();
  await cleanup(page);
});

test("衣柜创建、移动分类和从当前分类删除", async ({ page }) => {
  await registerThroughUi(page, uniqueEmail("wardrobe"));
  const item = await createItem(page, {
    category: "top",
    name: "E2E移动测试外套",
    style_tags: ["休闲"],
    season_tags: ["春", "秋"],
    usage_tags: ["日常"],
    color: "卡其色",
    formality: 2,
    layer_role: "outer",
    favorite_score: 3,
    rain_safe: false,
    image_path: "/uploads/ab964d70856c4e0b8ece2a6651ba868d.png",
    metadata_json: {},
  });
  await page.goto("/wardrobe");
  await page.getByRole("button", { name: /外套/ }).click();
  await expect(page.getByText("E2E移动测试外套")).toBeVisible();

  await page.getByLabel("移动到").selectOption("bottom");
  await page.getByRole("button", { name: /下装/ }).click();
  await expect(page.getByText("E2E移动测试外套", { exact: true })).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "从当前分类移除" }).click();
  await expect(page.getByText("E2E移动测试外套", { exact: true })).toHaveCount(0);
  expect(item.id).toBeTruthy();
  await cleanup(page);
});

test("推荐结果收藏并显示星标与收藏图片", async ({ page }) => {
  await registerThroughUi(page, uniqueEmail("favorite"));
  const image = "/uploads/ab964d70856c4e0b8ece2a6651ba868d.png";
  const base = await createItem(page, {
    category: "top",
    name: "E2E白色内搭",
    style_tags: ["简约"],
    season_tags: ["春", "秋"],
    usage_tags: ["日常"],
    color: "白色",
    formality: 2,
    layer_role: "base",
    favorite_score: 3,
    rain_safe: false,
    image_path: image,
    metadata_json: {},
  });
  const bottom = await createItem(page, {
    category: "bottom",
    name: "E2E灰色长裤",
    style_tags: ["休闲"],
    season_tags: ["春", "秋"],
    usage_tags: ["日常"],
    color: "灰色",
    formality: 2,
    layer_role: "bottom",
    favorite_score: 3,
    rain_safe: false,
    image_path: image,
    metadata_json: {},
  });
  const shoes = await createItem(page, {
    category: "shoes",
    name: "E2E休闲鞋",
    style_tags: ["休闲"],
    season_tags: ["春", "秋"],
    usage_tags: ["日常"],
    color: "白色",
    formality: 1,
    layer_role: "shoes",
    favorite_score: 3,
    rain_safe: true,
    image_path: image,
    metadata_json: {},
  });

  await page.route("**/api/chat/recommendation", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        parsed_request: {
          goal: "日常",
          style_override: "休闲",
          keywords: ["上课", "休闲"],
          target_date: "2026-11-25",
          exclude_item_ids: [],
          required_slots: ["shoes"],
        },
        recommendation: {
          profile_id: 0,
          weather: {
            date: "2026-11-25",
            condition: "多云",
            morning_temp: 18,
            evening_temp: 21,
            outdoor_min: 18,
            outdoor_max: 24,
            feels_like_min: 18,
            feels_like_max: 24,
            indoor_temperature: 23,
            precipitation_probability: 10,
            tips: ["早晚偏凉，建议带轻薄外套。"],
          },
          temperature_profile: {
            label: "微凉",
            allowed_seasons: ["春", "秋"],
            layers: ["base", "outer"],
          },
          outfits: [{
            outfit_id: "outfit-1",
            score: 30,
            explanation: "完整测试方案",
            is_fallback: true,
            parts: [
              { layer: "base", item_id: base.id, item_name: base.name, reasons: [], image_path: image },
              { layer: "bottom", item_id: bottom.id, item_name: bottom.name, reasons: [], image_path: image },
              { layer: "shoes", item_id: shoes.id, item_name: shoes.name, reasons: [], image_path: image },
            ],
          }],
          candidates_by_category: {},
          purchase_suggestions: [],
          rag_sources: [],
          trace_id: "e2e-trace",
          llm_used: false,
        },
      }),
    });
  });

  await page.goto("/recommend");
  await page.getByPlaceholder(/今天上课/).fill("明天上课穿什么？");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("完整测试方案")).toBeVisible();
  await page.getByRole("button", { name: "收藏搭配" }).click();
  await expect(page.getByText("已收藏", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "已收藏" }).click();

  await page.goto("/favorites");
  await expect(page.getByText("E2E白色内搭")).toBeVisible();
  await expect(page.locator(`img[src*="ab964d70856c4e0b8ece2a6651ba868d.png"]`).first()).toBeVisible();
  await expect(page.locator("article")).toHaveCount(1);
  await cleanup(page);
});

test("账号身体数据与鞋码保存", async ({ page }) => {
  const email = uniqueEmail("body");
  await registerThroughUi(page, email);
  await page.getByLabel("身高（cm）").fill("175");
  await page.getByLabel("体重（kg）").fill("68");
  await page.getByLabel("鞋码").fill("39");
  await page.getByLabel("尺码标准").selectOption("EU");
  await page.getByLabel(/我同意系统在本地使用/).check();
  await page.getByRole("button", { name: "保存修改" }).click();
  await expect(page.getByText("账号信息已更新")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("鞋码")).toHaveValue("39");
  await cleanup(page);
});

test("未登录访问受保护页面会提示登录", async ({ page }) => {
  await page.context().clearCookies();
  await page.goto("/wardrobe");
  await expect(page.getByText(/401|请先登录|Unauthorized/)).toBeVisible();
});

test("上传非图片文件会被拒绝", async ({ page }) => {
  await registerThroughUi(page, uniqueEmail("upload-boundary"));
  await page.goto("/wardrobe");
  await page.locator('input[type="file"]').setInputFiles({
    name: "not-an-image.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not an image"),
  });
  await page.getByRole("button", { name: "批量上传并识别" }).click();
  await expect(page.getByText(/仅支持|有效图片|不支持/)).toBeVisible();
  await cleanup(page);
});

test("追问后使用上一轮上下文生成修改方案", async ({ page }) => {
  await registerThroughUi(page, uniqueEmail("followup"));
  let requestCount = 0;
  await page.route("**/api/chat/recommendation", async (route) => {
    requestCount += 1;
    const title = requestCount === 1 ? "初始方案" : "调整后的方案";
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        parsed_request: {
          goal: "日常",
          keywords: requestCount === 1 ? ["上课"] : ["上课", "不要运动鞋"],
          target_date: "2026-11-26",
          exclude_item_ids: requestCount === 1 ? [] : [10],
          required_slots: [],
        },
        recommendation: {
          profile_id: 0,
          weather: { date: "2026-11-26", condition: "多云", morning_temp: 18, evening_temp: 21, precipitation_probability: 10, tips: [] },
          temperature_profile: { label: "微凉", allowed_seasons: ["春", "秋"], layers: ["base"] },
          outfits: [{
            outfit_id: `outfit-${requestCount}`,
            score: 20,
            explanation: title,
            is_fallback: true,
            parts: [{ layer: "base", item_id: 1, item_name: title, reasons: [], image_path: null }],
          }],
          candidates_by_category: {},
          purchase_suggestions: [],
          rag_sources: [],
          trace_id: `followup-${requestCount}`,
          llm_used: false,
        },
      }),
    });
  });
  await page.goto("/recommend");
  await page.getByPlaceholder(/今天上课/).fill("明天上课穿什么？");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("初始方案").first()).toBeVisible();
  await page.getByPlaceholder(/今天上课/).fill("我不想穿运动鞋。");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("调整后的方案").first()).toBeVisible();
  await expect(page.getByText(/已排除你不想穿的 1 件/)).toBeVisible();
  expect(requestCount).toBe(2);
  await cleanup(page);
});

test("衣服不足时展示购买建议", async ({ page }) => {
  await registerThroughUi(page, uniqueEmail("purchase-boundary"));
  await page.route("**/api/chat/recommendation", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        parsed_request: {
          goal: "日常",
          keywords: ["上课"],
          target_date: "2026-11-26",
          exclude_item_ids: [],
          required_slots: ["shoes"],
        },
        recommendation: {
          profile_id: 0,
          weather: { date: "2026-11-26", condition: "雨", morning_temp: 18, evening_temp: 21, precipitation_probability: 80, tips: ["雨天建议防滑鞋。"] },
          temperature_profile: { label: "微凉", allowed_seasons: ["春", "秋"], layers: ["base"] },
          outfits: [],
          candidates_by_category: {},
          purchase_suggestions: [
            { category: "shoes", title: "防泼水防滑短靴", reason: "雨天没有可用鞋履。", keywords: ["防水鞋"], style: "休闲", color: "黑色" },
            { category: "socks", title: "速干中筒袜", reason: "雨天备用。", keywords: ["速干袜"], style: "基础", color: "深灰" },
            { category: "accessory", title: "简约腕表", reason: "补充完整度。", keywords: ["腕表"], style: "简约", color: "银色" },
          ],
          rag_sources: [],
          trace_id: "purchase-fallback",
          llm_used: false,
        },
      }),
    });
  });
  await page.goto("/recommend");
  await page.getByPlaceholder(/今天上课/).fill("下雨天穿什么？");
  await page.getByRole("button", { name: "发送" }).click();
  await expect(page.getByText("袜子、配饰与补充建议")).toBeVisible();
  await expect(page.getByText("防泼水防滑短靴").first()).toBeVisible();
  await expect(page.getByText("速干中筒袜").first()).toBeVisible();
  await cleanup(page);
});
