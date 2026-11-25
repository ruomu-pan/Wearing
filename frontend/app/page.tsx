import Link from "next/link";

export default function Home() {
  return (
    <section className="space-y-8">
      <div className="rounded-3xl bg-white p-8 shadow-sm">
        <p className="text-sm text-gray-500">Agent + RAG 智能衣橱</p>
        <h1 className="mt-2 max-w-3xl text-3xl font-semibold leading-tight">
          今天穿什么？让衣橱、天气与个人偏好共同完成一套可解释的穿搭。
        </h1>
        <p className="mt-4 max-w-2xl text-gray-600">
          系统会保留每个类别的 Top-K 候选，结合天气、场景、个人风格与叠穿层，
          生成 1-3 套可解释搭配，并在衣橱不足时生成隐私感知的购买建议。
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Link
          href="/wardrobe"
          className="rounded-2xl bg-white p-6 shadow-sm transition hover:-translate-y-0.5"
        >
          <h2 className="text-xl font-semibold">录入衣橱</h2>
          <p className="mt-2 text-sm text-gray-600">添加衣物、季节、风格、层和场景标签。</p>
        </Link>
        <Link
          href="/recommend"
          className="rounded-2xl bg-white p-6 shadow-sm transition hover:-translate-y-0.5"
        >
          <h2 className="text-xl font-semibold">生成搭配</h2>
          <p className="mt-2 text-sm text-gray-600">输入目标与城市，查看候选、理由和补购建议。</p>
        </Link>
      </div>
    </section>
  );
}
