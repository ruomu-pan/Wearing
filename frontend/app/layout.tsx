import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "今天穿什么？",
  description: "可解释的 Agent 智能衣橱与穿搭推荐",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <header className="border-b bg-white">
          <div className="mx-auto flex max-w-6xl items-center gap-6 px-6 py-4">
            <Link href="/" className="font-semibold">
              今天穿什么？
            </Link>
            <nav className="flex gap-4 text-sm text-gray-600">
              <Link href="/wardrobe">衣橱录入</Link>
              <Link href="/recommend">穿搭对话</Link>
              <Link href="/favorites">我的收藏</Link>
              <Link href="/account">账号</Link>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
