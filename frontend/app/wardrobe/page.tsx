"use client";

import { useEffect, useRef, useState } from "react";
import { deleteJson, getJson, patchJson, postForm, postJson, toMediaUrl } from "@/lib/api";

type Profile = { id: number; nickname: string; email?: string | null };
type WardrobeItem = {
  id: number;
  profile_id: number;
  category: string;
  name: string;
  season_tags: string[];
  style_tags: string[];
  usage_tags: string[];
  color: string;
  layer_role: string;
  favorite_score: number;
  rain_safe: boolean;
  image_path: string | null;
  metadata_json?: { description?: string; hidden_seasons?: string[] };
};
type UploadState = {
  key: string;
  name: string;
  status: "pending" | "uploading" | "success" | "failed";
  message: string;
};

const CATEGORY_LABELS: Record<string, string> = {
  top: "上装",
  outer: "外套",
  bottom: "下装",
  shoes: "鞋履",
  accessory: "配饰",
};
const LAYER_ROLE_LABELS: Record<string, string> = {
  base: "内搭",
  mid: "中层",
  outer: "外套",
  bottom: "下装",
  shoes: "鞋履",
  accessory: "配饰",
};
const SEASONS = ["春", "夏", "秋", "冬"];
const CATEGORY_OPTIONS = [
  ["top", "上装"],
  ["bottom", "下装"],
  ["shoes", "鞋履"],
  ["outer", "外套"],
  ["accessory", "配饰"],
] as const;

export default function WardrobePage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [items, setItems] = useState<WardrobeItem[]>([]);
  const [uploads, setUploads] = useState<UploadState[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [message, setMessage] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editForm, setEditForm] = useState({
    name: "",
    category: "top",
    layer_role: "base",
    color: "",
    style_tags: "",
    season_tags: "",
    usage_tags: "",
    rain_safe: false,
  });
  const [loading, setLoading] = useState(false);
  const [selectedSeason, setSelectedSeason] = useState("春");
  const [selectedCategory, setSelectedCategory] = useState("top");
  const cancelledUploads = useRef<Set<string>>(new Set());

  useEffect(() => {
    async function boot() {
      const data = await getJson<{ profile: Profile }>("/auth/me");
      setProfile(data.profile);
      await loadWardrobe();
    }
    void boot().catch((error) => setMessage(String(error)));
  }, []);

  async function loadWardrobe() {
    setLoading(true);
    try {
      setItems(await getJson<WardrobeItem[]>("/wardrobe"));
    } catch (error) {
      setMessage(`衣橱加载失败：${String(error)}`);
    } finally {
      setLoading(false);
    }
  }

  async function uploadOne(file: File, key: string, refresh = true) {
    const body = new FormData();
    body.append("file", file);
    setUploads((current) =>
      current.map((item) => item.key === key ? { ...item, status: "uploading", message: "识别中…" } : item),
    );
    try {
      const result = await postForm<WardrobeItem>("/upload", body);
      setUploads((current) =>
        current.map((item) => item.key === key
          ? { ...item, status: "success", message: `已加入衣柜：${result.name}` }
          : item),
      );
      if (refresh) {
        await loadWardrobe();
      }
    } catch (error) {
      setUploads((current) =>
        current.map((item) => item.key === key
          ? { ...item, status: "failed", message: String(error) }
          : item),
      );
    }
  }

  async function uploadAll() {
    if (!profile) {
      setMessage("请先登录");
      return;
    }
    if (files.length === 0) {
      setMessage("请选择要上传的衣物图片");
      return;
    }
    setMessage("");
    const next = files.map((file, index) => ({
      key: `${file.name}-${file.lastModified}-${index}`,
      name: file.name,
      status: "pending" as const,
      message: "等待上传",
    }));
    setUploads(next);
    cancelledUploads.current = new Set();
    let cursor = 0;
    async function worker() {
      while (cursor < next.length) {
        const index = cursor;
        cursor += 1;
        if (cancelledUploads.current.has(next[index].key)) continue;
        await uploadOne(files[index], next[index].key, false);
      }
    }
    await Promise.all([worker(), worker(), worker()]);
    await loadWardrobe();
  }

  async function retryUpload(upload: UploadState) {
    const index = Number(upload.key.split("-").at(-1));
    const file = files[index];
    if (file) {
      cancelledUploads.current.delete(upload.key);
      await uploadOne(file, upload.key);
    }
  }

  function removePendingUpload(upload: UploadState) {
    if (upload.status !== "pending") return;
    cancelledUploads.current.add(upload.key);
    setUploads((current) => current.filter((item) => item.key !== upload.key));
  }

  function beginEdit(item: WardrobeItem) {
    setEditingId(item.id);
    setEditForm({
      name: displayName(item),
      category: item.category,
      layer_role: item.layer_role,
      color: item.color || "",
      style_tags: (item.style_tags || []).join(","),
      season_tags: (item.season_tags || []).join(","),
      usage_tags: (item.usage_tags || []).join(","),
      rain_safe: Boolean(item.rain_safe),
    });
  }

  async function saveItem(item: WardrobeItem) {
    try {
      const splitTags = (value: string) =>
        value.split(/[,，]/).map((part) => part.trim()).filter(Boolean);
      await patchJson(`/wardrobe/items/${item.id}`, {
        name: editForm.name,
        category: editForm.category,
        layer_role: editForm.layer_role,
        color: editForm.color,
        style_tags: splitTags(editForm.style_tags),
        season_tags: splitTags(editForm.season_tags),
        usage_tags: splitTags(editForm.usage_tags),
        rain_safe: editForm.rain_safe,
      });
      setEditingId(null);
      await loadWardrobe();
    } catch (error) {
      setMessage(String(error));
    }
  }

  async function rateItem(item: WardrobeItem, score: number) {
    try {
      await patchJson(`/wardrobe/items/${item.id}`, { favorite_score: score });
      await loadWardrobe();
    } catch (error) {
      setMessage(String(error));
    }
  }

  async function recutItem(item: WardrobeItem) {
    try {
      await postJson(`/wardrobe/items/${item.id}/cutout`, {});
      setMessage(`已重新抠图：${displayName(item)}`);
      await loadWardrobe();
    } catch (error) {
      setMessage(`重新抠图失败：${String(error)}`);
    }
  }

  async function removeItem(item: WardrobeItem) {
    if (
      !window.confirm(
        `只从“${selectedSeason} / ${CATEGORY_LABELS[selectedCategory]}”移除“${displayName(item)}”？其他分类和季节会保留。`,
      )
    ) {
      return;
    }
    try {
      await deleteJson(
        `/wardrobe/items/${item.id}/membership?season=${encodeURIComponent(selectedSeason)}&category=${encodeURIComponent(selectedCategory)}`,
      );
      setMessage("已从当前分类移除");
      await loadWardrobe();
    } catch (error) {
      setMessage(String(error));
    }
  }

  function categoryKeys(item: WardrobeItem): string[] {
    if (item.category === "top" && item.layer_role === "outer") {
      return ["outer"];
    }
    return [item.category];
  }

  async function moveItem(item: WardrobeItem, targetCategory: string) {
    const target = targetCategory === "outer"
      ? { category: "top", layer_role: "outer" }
      : targetCategory === "top"
        ? { category: "top", layer_role: "base" }
        : targetCategory === "bottom"
          ? { category: "bottom", layer_role: "bottom" }
          : targetCategory === "shoes"
            ? { category: "shoes", layer_role: "shoes" }
            : { category: "accessory", layer_role: "accessory" };
    try {
      await patchJson(`/wardrobe/items/${item.id}`, target);
      setMessage(`已将“${displayName(item)}”移动到${CATEGORY_LABELS[targetCategory]}`);
      await loadWardrobe();
    } catch (error) {
      setMessage(`移动分类失败：${String(error)}`);
    }
  }

  function seasonMatches(item: WardrobeItem, season: string): boolean {
    if ((item.metadata_json?.hidden_seasons || []).includes(season)) {
      return false;
    }
    const tags = item.season_tags || [];
    if (tags.length === 0 || tags.some((tag) => !tag || tag.includes("?") || tag.includes("�"))) {
      return true;
    }
    return tags.some((tag) => tag.includes("四季") || tag.includes(season));
  }

  const visibleItems = Array.from(
    new Map(
      items
        .filter(
          (item) =>
            seasonMatches(item, selectedSeason) &&
            categoryKeys(item).includes(selectedCategory),
        )
        .map((item) => [item.id, item] as const),
    ).values(),
  );

  function displayName(item: WardrobeItem) {
    const valid = item.name && /[\u4e00-\u9fffA-Za-z]/.test(item.name) && !/[?�]/.test(item.name);
    if (valid) return item.name;
    const description = item.metadata_json?.description?.trim();
    return description
      ? description.slice(0, 22)
      : `${CATEGORY_LABELS[item.category] || "衣物"} #${item.id}`;
  }

  return (
    <div className="space-y-8">
      <section className="rounded-3xl bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">赛博衣柜</h1>
            <p className="mt-1 text-sm text-gray-600">
              按季节分组，再按上装、下装、鞋履、外套和配饰展示；同一小分类不会重复。
            </p>
          </div>
          <div className="rounded-xl border px-3 py-2 text-sm text-gray-600">
            {profile ? `${profile.nickname} · ${profile.email || "已登录"}` : "未登录"}
          </div>
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-[360px_1fr]">
          <div className="space-y-4">
            <div className="rounded-2xl bg-blue-50 p-4 text-sm text-blue-900">
              <h2 className="font-semibold">拍摄指南</h2>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                <li>使用纯色背景，避免与衣服颜色接近。</li>
                <li>正面平铺或挂拍，保持衣领和轮廓完整。</li>
                <li>光线均匀，避免强烈阴影和反光。</li>
                <li>鞋子成双入镜，配饰单独拍摄。</li>
                <li>单张图片不超过 10MB。</li>
              </ul>
            </div>
            <input className="w-full rounded-xl border p-2 text-sm" type="file" multiple
              accept="image/jpeg,image/png,image/webp"
              onChange={(event) => {
                const selected = Array.from(event.target.files || []);
                setFiles(selected);
                setUploads(selected.map((file, index) => ({
                  key: `${file.name}-${file.lastModified}-${index}`,
                  name: file.name,
                  status: "pending",
                  message: "等待上传",
                })));
              }} />
            <button onClick={uploadAll}
              className="w-full rounded-xl bg-blue-600 px-4 py-2 text-white disabled:opacity-50"
              disabled={!profile || files.length === 0}>
              批量上传并识别
            </button>
            <div className="space-y-2">
              {uploads.map((upload) => (
                <div key={upload.key} className="rounded-xl border p-3 text-xs">
                  <div className="font-medium">{upload.name}</div>
                  <div className={upload.status === "failed" ? "text-red-600" : "text-gray-500"}>
                    {upload.message}
                  </div>
                  {upload.status === "failed" && (
                    <button className="mt-1 text-blue-600" onClick={() => retryUpload(upload)}>
                      仅重试这一张
                    </button>
                  )}
                  {upload.status === "pending" && (
                    <button className="mt-1 text-red-500" onClick={() => removePendingUpload(upload)}>
                      删除等待项
                    </button>
                  )}
                </div>
              ))}
            </div>
            {message && <p className="text-sm text-gray-600">{message}</p>}
          </div>

          <div className={loading ? "opacity-50" : ""}>
            <div className="mb-4 flex flex-wrap gap-2">
              {SEASONS.map((season) => (
                <button key={season}
                  onClick={() => setSelectedSeason(season)}
                  className={`rounded-full px-5 py-2 text-sm ${
                    selectedSeason === season ? "bg-blue-600 text-white" : "bg-white text-gray-700 shadow-sm"
                  }`}>
                  {season}
                </button>
              ))}
            </div>
            <div className="mb-6 flex flex-wrap gap-2">
              {CATEGORY_OPTIONS.map(([key, label]) => {
                const count = items.filter(
                  (item) => seasonMatches(item, selectedSeason) && categoryKeys(item).includes(key),
                ).length;
                return (
                  <button key={key}
                    onClick={() => setSelectedCategory(key)}
                    className={`rounded-full px-4 py-1.5 text-sm ${
                      selectedCategory === key ? "bg-gray-900 text-white" : "bg-gray-100 text-gray-700"
                    }`}>
                    {label} {count}
                  </button>
                );
              })}
            </div>

            {visibleItems.length === 0 && (
              <div className="rounded-2xl border border-dashed p-8 text-center text-gray-500">
                这个季节还没有{CATEGORY_LABELS[selectedCategory] || "衣物"}。
              </div>
            )}
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {visibleItems.map((item) => (
                <div key={item.id} className="rounded-2xl bg-white p-4 shadow-sm">
                  <div className="flex aspect-square items-center justify-center rounded-xl bg-gray-50">
                    {item.image_path ? (
                      <img src={toMediaUrl(item.image_path)} alt={displayName(item)}
                        className="h-full w-full object-contain" />
                    ) : (
                      <span className="text-sm text-gray-400">暂无图片（旧数据）</span>
                    )}
                  </div>
                  {editingId === item.id ? (
                    <div className="mt-3 space-y-2 rounded-xl bg-gray-50 p-3">
                      <input className="w-full rounded-lg border p-1.5 text-sm" value={editForm.name}
                        onChange={(event) => setEditForm({ ...editForm, name: event.target.value })}
                        placeholder="衣物名称" />
                      <div className="grid grid-cols-2 gap-2">
                        <select className="rounded-lg border p-1.5 text-sm" value={editForm.category}
                          onChange={(event) => setEditForm({ ...editForm, category: event.target.value })}>
                          <option value="top">上装</option>
                          <option value="bottom">下装</option>
                          <option value="shoes">鞋履</option>
                          <option value="accessory">配饰</option>
                        </select>
                        <select className="rounded-lg border p-1.5 text-sm" value={editForm.layer_role}
                          onChange={(event) => setEditForm({ ...editForm, layer_role: event.target.value })}>
                          <option value="base">内搭</option>
                          <option value="mid">中层</option>
                          <option value="outer">外套</option>
                          <option value="bottom">下装</option>
                          <option value="shoes">鞋履</option>
                          <option value="accessory">配饰</option>
                        </select>
                      </div>
                      <input className="w-full rounded-lg border p-1.5 text-sm" value={editForm.color}
                        onChange={(event) => setEditForm({ ...editForm, color: event.target.value })}
                        placeholder="颜色，如：白色" />
                      <input className="w-full rounded-lg border p-1.5 text-sm" value={editForm.style_tags}
                        onChange={(event) => setEditForm({ ...editForm, style_tags: event.target.value })}
                        placeholder="风格标签，用逗号分隔" />
                      <input className="w-full rounded-lg border p-1.5 text-sm" value={editForm.season_tags}
                        onChange={(event) => setEditForm({ ...editForm, season_tags: event.target.value })}
                        placeholder="季节标签，如：春,秋,冬" />
                      <input className="w-full rounded-lg border p-1.5 text-sm" value={editForm.usage_tags}
                        onChange={(event) => setEditForm({ ...editForm, usage_tags: event.target.value })}
                        placeholder="场景标签，如：通勤,约会" />
                      {editForm.category === "shoes" && (
                        <label className="flex items-center gap-2 text-xs text-gray-700">
                          <input type="checkbox" checked={editForm.rain_safe}
                            onChange={(event) => setEditForm({ ...editForm, rain_safe: event.target.checked })} />
                          可在雨天穿着
                        </label>
                      )}
                      <div className="flex gap-3">
                        <button className="text-xs text-blue-600" onClick={() => saveItem(item)}>保存修改</button>
                        <button className="text-xs text-gray-500" onClick={() => setEditingId(null)}>取消</button>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-3 flex items-center justify-between gap-2">
                      <div className="truncate text-sm font-medium">{displayName(item)}</div>
                      <button className="text-xs text-gray-400"
                        onClick={() => beginEdit(item)}>
                        编辑
                      </button>
                    </div>
                  )}
                  <div className="mt-2 text-xs text-gray-500">
                    {item.season_tags?.join(" / ") || "季节未识别"} ·
                    {LAYER_ROLE_LABELS[item.layer_role] || item.layer_role} ·{" "}
                    {item.style_tags.join(" / ") || "无风格标签"}
                  </div>
                  {item.category === "shoes" && (
                    <div className={`mt-1 text-xs ${item.rain_safe ? "text-emerald-600" : "text-gray-400"}`}>
                      {item.rain_safe ? "可雨天穿" : "未标记雨天适用"}
                    </div>
                  )}
                  <label className="mt-2 flex items-center gap-2 text-xs text-gray-500">
                    移动到
                    <select
                      className="rounded-lg border p-1 text-xs text-gray-700"
                      value={categoryKeys(item)[0]}
                      onChange={(event) => void moveItem(item, event.target.value)}
                    >
                      {CATEGORY_OPTIONS.map(([key, label]) => (
                        <option key={key} value={key}>{label}</option>
                      ))}
                    </select>
                  </label>
                  <div className="mt-2 flex items-center justify-between">
                    <div className="flex gap-1">
                      {[1, 2, 3, 4, 5].map((score) => (
                        <button key={score} onClick={() => rateItem(item, score)}
                          className={score <= item.favorite_score ? "text-amber-500" : "text-gray-300"}>
                          ★
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-3">
                      {item.image_path && (
                        <button className="text-xs text-blue-600" onClick={() => recutItem(item)}>
                          重新抠图
                        </button>
                      )}
                      <button className="text-xs text-red-500" onClick={() => removeItem(item)}>
                        从当前分类移除
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
