"use client";

import { useEffect, useState } from "react";
import { deleteJson, getJson, toMediaUrl } from "@/lib/api";

type Favorite = {
  id: number;
  outfit_id: string;
  name: string | null;
  outfit: {
    explanation?: string;
    parts?: Array<{
      layer: string;
      item_id?: number;
      item_name: string;
      reasons?: string[];
      image_path?: string | null;
    }>;
  };
  created_at: string;
};

export default function FavoritesPage() {
  const [favorites, setFavorites] = useState<Favorite[]>([]);
  const [message, setMessage] = useState("");

  useEffect(() => {
    void getJson("/auth/me")
      .then(load)
      .catch(() => setMessage("请先登录"));
  }, []);

  async function load() {
    try {
      setFavorites(await getJson<Favorite[]>("/favorites"));
    } catch (error) {
      setMessage(String(error));
    }
  }

  async function remove(id: number) {
    await deleteJson(`/favorites/${id}`);
    await load();
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">我的收藏</h1>
      {message && <p className="text-sm text-red-600">{message}</p>}
      {favorites.length === 0 && <p className="text-sm text-gray-500">还没有收藏搭配。</p>}
      {favorites.map((favorite) => (
        <article key={favorite.id} className="rounded-3xl bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">{favorite.name || favorite.outfit_id}</h2>
            <button className="text-xs text-red-500" onClick={() => remove(favorite.id)}>取消收藏</button>
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {favorite.outfit.parts?.map((part, index) => (
              <div key={`${favorite.id}-${index}`} className="rounded-2xl bg-gray-50 p-3">
                <div className="flex h-28 items-center justify-center">
                  {part.image_path ? (
                    <img
                      src={toMediaUrl(part.image_path)}
                      alt={part.item_name}
                      className="h-full w-full object-contain"
                    />
                  ) : (
                    <span className="text-xs text-gray-400">暂无图片</span>
                  )}
                </div>
                <div className="mt-2 text-xs text-gray-500">{part.layer}</div>
                <div className="text-sm font-medium">{part.item_name}</div>
              </div>
            ))}
          </div>
          {favorite.outfit.explanation && (
            <p className="mt-3 text-sm leading-relaxed text-gray-600">{favorite.outfit.explanation}</p>
          )}
        </article>
      ))}
    </div>
  );
}
