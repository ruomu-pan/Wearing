"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { getJson, postJson, toMediaUrl } from "@/lib/api";

type OutfitPart = {
  layer: string;
  item_id: number;
  item_name: string;
  reasons: string[];
  image_path?: string | null;
};
type Outfit = {
  outfit_id: string;
  score: number;
  explanation: string;
  is_fallback: boolean;
  citations?: Array<{
    chunk_id: number;
    title: string;
    claim: string;
    source?: string | null;
  }>;
  parts: OutfitPart[];
};
type Recommendation = {
  weather: Record<string, unknown>;
  temperature_profile: { label: string; allowed_seasons: string[] };
  outfits: Outfit[];
  purchase_suggestions: Array<{
    category: string;
    title: string;
    reason: string;
    keywords: string[];
    style: string;
    color: string;
    fit_advice?: string | null;
    body_advice?: string | null;
    image_url?: string | null;
  }>;
  rag_sources: string[];
  llm_used: boolean;
  trace_id: string;
};
type ChatResponse = {
  parsed_request: {
    goal?: string;
    style_override?: string | null;
    layering?: boolean;
    keywords?: string[];
    target_date?: string;
    exclude_item_ids?: number[];
    required_slots?: string[];
  };
  recommendation: Recommendation;
  thread_id?: string | null;
  run_id?: string | null;
  context_manifest?: Record<string, unknown>;
};
type ConversationDetail = {
  thread: {
    id: string;
    current_request?: Record<string, unknown>;
  };
  messages: Array<{
    role: string;
    content: string;
  }>;
  runs: Array<{
    id: string;
    status: string;
    result?: ChatResponse | null;
  }>;
};
type WardrobeItem = {
  id: number;
  name: string;
  image_path: string | null;
  metadata_json?: { description?: string };
};
type FavoriteSummary = {
  id: number;
  outfit: {
    parts?: OutfitPart[];
  };
};

const LAYER_LABELS: Record<string, string> = {
  outer: "外套",
  mid: "中层",
  base: "内搭",
  bottom: "下装",
  shoes: "鞋履",
  accessory: "配饰",
  socks: "袜子",
};

export default function RecommendPage() {
  const [profileName, setProfileName] = useState("");
  const [message, setMessage] = useState("明天上课穿什么？");
  const [chat, setChat] = useState<Array<{ role: "user" | "assistant"; text: string }>>([]);
  const [result, setResult] = useState<ChatResponse | null>(null);
  const [wardrobe, setWardrobe] = useState<WardrobeItem[]>([]);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [previousRequest, setPreviousRequest] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [favoriteMessage, setFavoriteMessage] = useState("");
  const [favoritedSignatures, setFavoritedSignatures] = useState<Set<string>>(new Set());

  useEffect(() => {
    void getJson<{ profile: { nickname: string } }>("/auth/me")
      .then((data) => setProfileName(data.profile.nickname))
      .catch(() => setProfileName(""));
    void getJson<WardrobeItem[]>("/wardrobe").then(setWardrobe).catch(() => undefined);
    void getJson<FavoriteSummary[]>("/favorites")
      .then((favorites) => {
        setFavoritedSignatures(
          new Set(
            favorites
              .map((favorite) => outfitSignature(favorite.outfit as Outfit))
              .filter(Boolean),
          ),
        );
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    const storedThreadId = window.localStorage.getItem("aiwardrobe_thread_id");
    if (!storedThreadId) return;
    void getJson<ConversationDetail>(`/conversations/${storedThreadId}`)
      .then((detail) => {
        setThreadId(detail.thread.id);
        setPreviousRequest(detail.thread.current_request || null);
        setChat(
          detail.messages.map((entry) => ({
            role: entry.role === "assistant" ? "assistant" : "user",
            text: entry.content,
          })),
        );
        const latestResult = detail.runs.find(
          (run) => run.status === "completed" && run.result,
        )?.result;
        if (latestResult) setResult(latestResult);
      })
      .catch(() => {
        window.localStorage.removeItem("aiwardrobe_thread_id");
      });
  }, []);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    if (!message.trim() || !profileName) return;
    setLoading(true);
    setError("");
    setFavoriteMessage("");
    setChat((current) => [...current, { role: "user", text: message.trim() }]);
    try {
      const historyForRequest = [
        ...chat,
        { role: "user", text: message.trim() },
      ].slice(-10).map((entry) => ({ role: entry.role, content: entry.text }));
      const data = await postJson<ChatResponse>("/chat/recommendation", {
        message: message.trim(),
        history: historyForRequest,
        previous_request: previousRequest,
        thread_id: threadId,
        client_message_id:
          typeof crypto !== "undefined" && "randomUUID" in crypto
            ? crypto.randomUUID()
            : `${Date.now()}-${Math.random().toString(16).slice(2)}`,
      });
      setResult(data);
      if (data.thread_id) {
        setThreadId(data.thread_id);
        window.localStorage.setItem("aiwardrobe_thread_id", data.thread_id);
      }
      setPreviousRequest(data.parsed_request as Record<string, unknown>);
      const weather = data.recommendation.weather;
      const excludedCount = data.parsed_request.exclude_item_ids?.length || 0;
      const requiredSlots = data.parsed_request.required_slots || [];
      const summary = [
        `已为 ${String(weather.date || data.parsed_request.target_date || "当天")} 生成 ${data.recommendation.outfits.length} 套穿搭方案。`,
        excludedCount > 0 ? `已排除你不想穿的 ${excludedCount} 件衣物，相关候选分数已置为 0。` : "",
        requiredSlots.length > 0
          ? `已按追问要求加入：${requiredSlots.map((slot) => LAYER_LABELS[slot] || slot).join("、")}。`
          : "",
        `天气：${String(weather.condition || "未知")}，早晨 ${String(weather.morning_temp ?? "--")}°C，晚间 ${String(weather.evening_temp ?? "--")}°C。`,
      ].filter(Boolean).join(" ");
      setChat((current) => [
        ...current,
        {
          role: "assistant",
          text: summary,
        },
      ]);
    } catch (err) {
      setError(`推荐失败：${String(err)}`);
    } finally {
      setLoading(false);
    }
  }

  function startNewConversation() {
    setThreadId(null);
    setChat([]);
    setResult(null);
    setPreviousRequest(null);
    setError("");
    setFavoriteMessage("");
    window.localStorage.removeItem("aiwardrobe_thread_id");
  }

  async function favorite(outfit: Outfit) {
    const signature = outfitSignature(outfit);
    if (favoritedSignatures.has(signature)) {
      setFavoriteMessage("已收藏");
      window.setTimeout(() => setFavoriteMessage(""), 1800);
      return;
    }
    try {
      await postJson("/favorites", {
        outfit_id: outfit.outfit_id,
        name: `${result?.parsed_request.goal || "日常"}搭配`,
        outfit,
      });
      setFavoritedSignatures((current) => new Set(current).add(signature));
      setFavoriteMessage("已收藏");
      window.setTimeout(() => setFavoriteMessage(""), 1800);
    } catch (err) {
      setFavoriteMessage(String(err));
    }
  }

  function outfitSignature(outfit: Pick<Outfit, "parts">): string {
    return (outfit.parts || [])
      .map((part) => `${part.layer}:${part.item_id}`)
      .sort()
      .join("|");
  }

  function imageFor(itemId: number) {
    return wardrobe.find((item) => item.id === itemId)?.image_path;
  }

  function itemLabel(part: OutfitPart) {
    if (part.item_name && !/[?�]/.test(part.item_name)) return part.item_name;
    const wardrobeItem = wardrobe.find((item) => item.id === part.item_id);
    const description = wardrobeItem?.metadata_json?.description?.trim();
    return description
      ? description.slice(0, 22)
      : `${LAYER_LABELS[part.layer] || "衣物"} #${part.item_id}`;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">今天穿什么？</h1>
          <p className="text-sm text-gray-600">直接告诉 Agent 今天的场景、风格和感受。</p>
        </div>
        <div className="flex items-center gap-3">
          {threadId && (
            <button
              type="button"
              onClick={startNewConversation}
              className="rounded-lg border border-gray-200 px-3 py-1.5 text-sm text-gray-600 hover:bg-gray-50"
            >
              新对话
            </button>
          )}
          {!profileName && <Link href="/account" className="text-sm text-blue-600">先登录</Link>}
        </div>
      </div>

      <div className="rounded-3xl bg-white p-5 shadow-sm">
        <div className="max-h-96 space-y-3 overflow-y-auto">
          {chat.length === 0 && <p className="text-sm text-gray-400">例如：明天约会，想穿优雅一点，不要太甜。</p>}
          {chat.map((entry, index) => (
            <div key={`${entry.role}-${index}`}
              className={`max-w-[85%] rounded-2xl px-4 py-2 text-sm ${
                entry.role === "user" ? "ml-auto bg-blue-600 text-white" : "bg-gray-100 text-gray-800"
              }`}>
              {entry.text}
            </div>
          ))}
        </div>
        <form onSubmit={send} className="mt-4 flex gap-2">
          <input className="flex-1 rounded-xl border p-3 text-sm" value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder="例如：今天上课，想简约一点，可以叠穿…" />
          <button className="rounded-xl bg-blue-600 px-4 py-2 text-white disabled:opacity-50"
            disabled={loading || !profileName}>
            {loading ? "思考中…" : "发送"}
          </button>
        </form>
        {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
      </div>

      {result && (
        <section className="space-y-4">
          <div className="rounded-3xl bg-white p-5 shadow-sm">
            <h2 className="font-semibold">
              {String(result.recommendation.weather.date || result.parsed_request.target_date || "今天")} ·{" "}
              {String(result.recommendation.weather.condition || "天气")} · {result.recommendation.temperature_profile.label}
            </h2>
            <p className="mt-1 text-sm text-gray-600">
              室外 {String(result.recommendation.weather.outdoor_min ?? "--")}–{String(result.recommendation.weather.outdoor_max ?? "--")}°C ·
              体感 {String(result.recommendation.weather.feels_like_min ?? "--")}–{String(result.recommendation.weather.feels_like_max ?? "--")}°C ·
              室内约 {String(result.recommendation.weather.indoor_temperature ?? "--")}°C
            </p>
            <p className="mt-1 text-sm text-gray-500">
              早晨 {String(result.recommendation.weather.morning_temp ?? "--")}°C ·
              晚间 {String(result.recommendation.weather.evening_temp ?? "--")}°C ·
              降水概率 {String(result.recommendation.weather.precipitation_probability ?? "--")}%
            </p>
            <p className="mt-1 text-sm text-gray-500">
              识别关键词：{result.parsed_request.keywords?.join("、") || "无"} ·
              {result.recommendation.llm_used ? " Agent 已生成解释" : " 使用规则解释"}
            </p>
            {Boolean(result.parsed_request.required_slots?.length) && (
              <p className="mt-1 text-sm text-gray-500">
                Agent 指令：必须加入
                {result.parsed_request.required_slots?.map(
                  (slot) => LAYER_LABELS[slot] || slot,
                ).join("、")}
              </p>
            )}
            {Array.isArray(result.recommendation.weather.tips) && (
              <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-blue-800">
                {(result.recommendation.weather.tips as string[]).map((tip) => <li key={tip}>{tip}</li>)}
              </ul>
            )}
          </div>

          {result.recommendation.outfits.map((outfit) => (
            <div key={outfit.outfit_id} className="rounded-3xl bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{outfit.outfit_id.replace("outfit-", "方案 ")}</h3>
                <button
                  className={`text-2xl leading-none ${favoritedSignatures.has(outfitSignature(outfit)) ? "text-amber-500" : "text-gray-300"}`}
                  title={favoritedSignatures.has(outfitSignature(outfit)) ? "已收藏" : "收藏搭配"}
                  aria-label={favoritedSignatures.has(outfitSignature(outfit)) ? "已收藏" : "收藏搭配"}
                  onClick={() => favorite(outfit)}
                >
                  {favoritedSignatures.has(outfitSignature(outfit)) ? "★" : "☆"}
                </button>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {outfit.parts.map((part) => (
                  <div key={`${outfit.outfit_id}-${part.layer}`} className="rounded-2xl bg-gray-50 p-3">
                    <div className="flex h-28 items-center justify-center">
                      {imageFor(part.item_id) ? (
                        <img src={toMediaUrl(imageFor(part.item_id))} alt={itemLabel(part)}
                          className="h-full w-full object-contain" />
                      ) : <span className="text-xs text-gray-400">暂无图片</span>}
                    </div>
                    <div className="mt-2 text-xs text-gray-500">{LAYER_LABELS[part.layer] || part.layer}</div>
                    <div className="text-sm font-medium">{itemLabel(part)}</div>
                  </div>
                ))}
              </div>
              <p className="mt-4 text-sm leading-relaxed text-gray-700">{outfit.explanation}</p>
              {Boolean(outfit.citations?.length) && (
                <div className="mt-3 rounded-2xl bg-blue-50 px-3 py-2 text-xs text-blue-900">
                  <span className="font-medium">知识依据：</span>
                  {outfit.citations?.map((citation) => citation.title).join("、")}
                </div>
              )}
            </div>
          ))}

          {result.recommendation.purchase_suggestions.length > 0 && (
            <div className="rounded-3xl bg-white p-5 shadow-sm">
              <h3 className="font-semibold">袜子、配饰与补充建议</h3>
              {result.recommendation.purchase_suggestions.map((item) => (
                <div key={item.category} className="mt-4 grid gap-4 rounded-2xl border p-3 sm:grid-cols-[180px_1fr]">
                  <div className="flex min-h-32 items-center justify-center overflow-hidden rounded-xl bg-gradient-to-br from-slate-100 to-blue-50">
                    {item.image_url ? (
                      <img
                        src={toMediaUrl(item.image_url)}
                        alt={item.title}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="px-4 text-center">
                        <div className="text-xs uppercase tracking-widest text-blue-500">
                          {LAYER_LABELS[item.category] || item.category}
                        </div>
                        <div className="mt-2 font-medium text-slate-700">{item.title}</div>
                        <div className="mt-1 text-[11px] text-slate-400">购买示意</div>
                      </div>
                    )}
                  </div>
                  <div className="text-sm text-gray-600">
                    <div className="font-medium text-gray-900">{item.title}</div>
                    <div className="mt-1">{item.reason}</div>
                    <div className="mt-2 grid gap-1 text-xs text-gray-500 sm:grid-cols-2">
                      <div>风格：{item.style}</div>
                      <div>颜色：{item.color}</div>
                      <div className="sm:col-span-2">关键词：{item.keywords.join("、")}</div>
                    </div>
                    {item.fit_advice && (
                      <div className="mt-2 text-xs text-slate-600">版型建议：{item.fit_advice}</div>
                    )}
                    {item.body_advice && (
                      <div className="mt-1 text-xs text-blue-700">尺码建议：{item.body_advice}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
      {favoriteMessage && (
        <div className="fixed bottom-8 left-1/2 z-50 -translate-x-1/2 rounded-full bg-gray-900 px-5 py-2 text-sm text-white shadow-lg">
          {favoriteMessage}
        </div>
      )}
    </div>
  );
}
