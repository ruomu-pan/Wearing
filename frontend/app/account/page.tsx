"use client";

import { useEffect, useState } from "react";
import { deleteJson, getJson, patchJson, postJson } from "@/lib/api";

type Profile = {
  id: number;
  email: string | null;
  nickname: string;
  home_location: string | null;
  explicit_style: string | null;
  height_cm: number | null;
  weight_kg: number | null;
  shoe_size: number | null;
  shoe_size_system: string | null;
  measurements_available: boolean;
  measurements_masked: Record<string, string> | null;
};

type AuthResponse = { profile: Profile };

type BodyFields = {
  height_cm: string;
  weight_kg: string;
  bust_cm: string;
  waist_cm: string;
  hip_cm: string;
  shoe_size: string;
  shoe_size_system: string;
  measurements_consent: boolean;
};

const EMPTY_BODY_FIELDS: BodyFields = {
  height_cm: "",
  weight_kg: "",
  bust_cm: "",
  waist_cm: "",
  hip_cm: "",
  shoe_size: "",
  shoe_size_system: "EU",
  measurements_consent: false,
};

function numberOrNull(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

function bodyPayload(fields: BodyFields) {
  return {
    height_cm: numberOrNull(fields.height_cm),
    weight_kg: numberOrNull(fields.weight_kg),
    bust_cm: numberOrNull(fields.bust_cm),
    waist_cm: numberOrNull(fields.waist_cm),
    hip_cm: numberOrNull(fields.hip_cm),
    shoe_size: numberOrNull(fields.shoe_size),
    shoe_size_system: fields.shoe_size_system || "EU",
    measurements_consent: fields.measurements_consent,
  };
}

function bodyUpdatePayload(fields: BodyFields) {
  return Object.fromEntries(
    Object.entries(bodyPayload(fields)).filter(([, value]) => value !== null),
  );
}

function BodyFieldsEditor({
  value,
  onChange,
}: {
  value: BodyFields;
  onChange: (next: BodyFields) => void;
}) {
  const field = (
    key: keyof Pick<
      BodyFields,
      "height_cm" | "weight_kg" | "bust_cm" | "waist_cm" | "hip_cm"
    >,
    label: string,
    placeholder: string,
  ) => (
    <label className="block text-sm">
      {label}
      <input
        type="number"
        min="1"
        className="mt-1 w-full rounded-xl border p-2"
        value={value[key]}
        onChange={(event) => onChange({ ...value, [key]: event.target.value })}
        placeholder={placeholder}
      />
    </label>
  );

  return (
    <div className="space-y-3 rounded-2xl bg-gray-50 p-4">
      <div>
        <h3 className="text-sm font-medium">身体数据（可选）</h3>
        <p className="mt-1 text-xs text-gray-500">
          仅用于购买建议和版型适配，不直接发送给解释用大模型。
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3">
        {field("height_cm", "身高（cm）", "例如 175")}
        {field("weight_kg", "体重（kg）", "例如 65")}
        {field("bust_cm", "胸围（cm）", "例如 90")}
        {field("waist_cm", "腰围（cm）", "例如 72")}
        {field("hip_cm", "臀围（cm）", "例如 96")}
      </div>
      <div className="grid grid-cols-[1fr_120px] gap-3">
        <label className="block text-sm">
          鞋码
          <input
            type="number"
            min="1"
            step="0.5"
            className="mt-1 w-full rounded-xl border p-2"
            value={value.shoe_size}
            onChange={(event) => onChange({ ...value, shoe_size: event.target.value })}
            placeholder="例如 38.5"
          />
        </label>
        <label className="block text-sm">
          尺码标准
          <select
            className="mt-1 w-full rounded-xl border p-2"
            value={value.shoe_size_system}
            onChange={(event) =>
              onChange({ ...value, shoe_size_system: event.target.value })
            }
          >
            <option value="EU">EU</option>
            <option value="CN">CN</option>
            <option value="US">US</option>
            <option value="UK">UK</option>
          </select>
        </label>
      </div>
      <label className="flex items-start gap-2 text-xs text-gray-700">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={value.measurements_consent}
          onChange={(event) =>
            onChange({ ...value, measurements_consent: event.target.checked })
          }
        />
        <span>我同意系统在本地使用这些身体数据生成尺码和购买建议。</span>
      </label>
    </div>
  );
}

export default function AccountPage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [registerNickname, setRegisterNickname] = useState("");
  const [nickname, setNickname] = useState("");
  const [homeLocation, setHomeLocation] = useState("");
  const [style, setStyle] = useState("");
  const [bodyFields, setBodyFields] = useState<BodyFields>(EMPTY_BODY_FIELDS);
  const [message, setMessage] = useState("");

  function hydrate(profileValue: Profile) {
    setProfile(profileValue);
    setNickname(profileValue.nickname);
    setHomeLocation(profileValue.home_location || "");
    setStyle(profileValue.explicit_style || "");
    setBodyFields({
      ...EMPTY_BODY_FIELDS,
      height_cm: profileValue.height_cm ? String(profileValue.height_cm) : "",
      weight_kg: profileValue.weight_kg ? String(profileValue.weight_kg) : "",
      shoe_size: profileValue.shoe_size ? String(profileValue.shoe_size) : "",
      shoe_size_system: profileValue.shoe_size_system || "EU",
      measurements_consent: Boolean(profileValue.measurements_masked),
    });
  }

  useEffect(() => {
    void getJson<AuthResponse>("/auth/me")
      .then((data) => hydrate(data.profile))
      .catch(() => setProfile(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  async function submitAuth(event: React.FormEvent) {
    event.preventDefault();
    setMessage("");
    try {
      const data = authMode === "register"
        ? await postJson<AuthResponse>("/auth/register", {
            email: email.trim(),
            password,
            nickname: registerNickname.trim() || "新用户",
          })
        : await postJson<AuthResponse>("/auth/login", {
            email: email.trim(),
            password,
          });
      hydrate(data.profile);
      setPassword("");
      setMessage(authMode === "register" ? "注册成功" : "登录成功");
    } catch (error) {
      setMessage(String(error));
    }
  }

  function locate() {
    if (!navigator.geolocation) {
      setMessage("当前浏览器不支持定位");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude } = position.coords;
        setHomeLocation(`${latitude.toFixed(4)},${longitude.toFixed(4)}`);
        setMessage("已获取当前位置，保存后用于天气推荐");
      },
      () => setMessage("定位失败，请允许浏览器获取位置后重试"),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  async function saveProfile() {
    try {
      const updated = await patchJson<Profile>("/profiles/me", {
        nickname,
        home_location: homeLocation,
        explicit_style: style,
        ...bodyUpdatePayload(bodyFields),
      });
      hydrate(updated);
      setMessage("账号信息已更新");
    } catch (error) {
      setMessage(`保存失败：${String(error)}`);
    }
  }

  async function logout() {
    await postJson("/auth/logout", {});
    setProfile(null);
    setMessage("已退出登录");
  }

  async function deleteAccount() {
    if (!profile || !window.confirm("确定删除账号及全部衣物、收藏和推荐记录吗？")) return;
    try {
      await deleteJson("/profiles/me");
      setProfile(null);
      setMessage("账号及关联数据已删除");
    } catch (error) {
      setMessage(`删除失败：${String(error)}`);
    }
  }

  if (checkingAuth) {
    return <p className="text-sm text-gray-500">正在检查登录状态…</p>;
  }

  if (!profile) {
    return (
      <div className="mx-auto max-w-md rounded-3xl bg-white p-6 shadow-sm">
        <div className="mb-5 flex rounded-xl bg-gray-100 p-1">
          <button
            className={`flex-1 rounded-lg px-4 py-2 text-sm ${authMode === "login" ? "bg-white shadow-sm" : "text-gray-500"}`}
            onClick={() => setAuthMode("login")}
          >
            登录
          </button>
          <button
            className={`flex-1 rounded-lg px-4 py-2 text-sm ${authMode === "register" ? "bg-white shadow-sm" : "text-gray-500"}`}
            onClick={() => setAuthMode("register")}
          >
            注册
          </button>
        </div>
        <form onSubmit={submitAuth} className="space-y-4">
          {authMode === "register" && (
            <label className="block text-sm">
              昵称
              <input
                className="mt-1 w-full rounded-xl border p-2"
                value={registerNickname}
                onChange={(event) => setRegisterNickname(event.target.value)}
                required
              />
            </label>
          )}
          <label className="block text-sm">
            邮箱
            <input
              type="email"
              className="mt-1 w-full rounded-xl border p-2"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </label>
          <label className="block text-sm">
            密码
            <input
              type="password"
              minLength={8}
              className="mt-1 w-full rounded-xl border p-2"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </label>
          <button className="w-full rounded-xl bg-blue-600 px-4 py-2 text-white">
            {authMode === "register" ? "创建账号" : "登录"}
          </button>
        </form>
        {message && <p className="mt-3 text-sm text-gray-600">{message}</p>}
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4 rounded-3xl bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">我的账号</h1>
          <p className="mt-1 text-sm text-gray-500">{profile.email}</p>
        </div>
        <button className="text-sm text-gray-500" onClick={() => void logout()}>
          退出登录
        </button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm">
          昵称
          <input className="mt-1 w-full rounded-xl border p-2" value={nickname}
            onChange={(event) => setNickname(event.target.value)} />
        </label>
        <label className="block text-sm">
          常用位置
          <div className="mt-1 flex gap-2">
            <input className="w-full rounded-xl border p-2" value={homeLocation}
              onChange={(event) => setHomeLocation(event.target.value)}
              placeholder="城市/地区或纬度,经度" />
            <button type="button" onClick={locate} className="rounded-xl bg-gray-900 px-3 text-white">
              定位
            </button>
          </div>
        </label>
        <label className="block text-sm sm:col-span-2">
          默认风格（可选）
          <input className="mt-1 w-full rounded-xl border p-2" value={style}
            onChange={(event) => setStyle(event.target.value)}
            placeholder="如：简约、休闲、正式" />
        </label>
      </div>

      <BodyFieldsEditor value={bodyFields} onChange={setBodyFields} />
      <div className="flex flex-wrap gap-3">
        <button className="rounded-xl bg-blue-600 px-4 py-2 text-white" onClick={() => void saveProfile()}>
          保存修改
        </button>
        <button className="rounded-xl border border-red-200 px-4 py-2 text-red-600" onClick={() => void deleteAccount()}>
          删除账号
        </button>
      </div>
      {message && <p className="text-sm text-gray-600">{message}</p>}
    </div>
  );
}
