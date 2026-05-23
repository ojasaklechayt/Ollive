import { useEffect, useState } from "react";
import { api } from "../api";
import type { ProviderKey } from "../types";

const PROVIDERS = ["gemini", "openai", "anthropic"];

type TestState = "idle" | "loading" | "ok" | "error";

export default function Settings() {
  const [keys, setKeys] = useState<ProviderKey[]>([]);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const [testing, setTesting] = useState<Record<string, TestState>>({});
  const [error, setError] = useState<Record<string, string>>({});

  useEffect(() => {
    api.providers.list().then(setKeys).catch(console.error);
  }, []);

  function getKey(provider: string) {
    return keys.find((k) => k.provider === provider);
  }

  async function handleSave(provider: string) {
    const key = inputs[provider]?.trim();
    if (!key) return;
    setSaving(provider);
    setError((prev) => ({ ...prev, [provider]: "" }));
    try {
      const saved = await api.providers.upsert(provider, key);
      setKeys((prev) => {
        const existing = prev.find((k) => k.provider === provider);
        if (existing) return prev.map((k) => (k.provider === provider ? saved : k));
        return [...prev, saved];
      });
      setInputs((prev) => ({ ...prev, [provider]: "" }));
    } catch (e: unknown) {
      setError((prev) => ({ ...prev, [provider]: (e as Error).message }));
    } finally {
      setSaving(null);
    }
  }

  async function handleDelete(provider: string) {
    await api.providers.delete(provider);
    setKeys((prev) => prev.filter((k) => k.provider !== provider));
  }

  async function handleTest(provider: string) {
    setTesting((prev) => ({ ...prev, [provider]: "loading" }));
    try {
      await api.providers.test(provider);
      setTesting((prev) => ({ ...prev, [provider]: "ok" }));
    } catch {
      setTesting((prev) => ({ ...prev, [provider]: "error" }));
    }
    setTimeout(() => setTesting((prev) => ({ ...prev, [provider]: "idle" })), 3000);
  }

  return (
    <div className="max-w-2xl mx-auto p-6">
      <h1 className="text-xl font-bold text-gray-800 mb-6">Provider API Keys</h1>
      <div className="space-y-4">
        {PROVIDERS.map((provider) => {
          const existing = getKey(provider);
          const testState = testing[provider] ?? "idle";
          return (
            <div key={provider} className="rounded-xl border border-gray-200 p-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <p className="font-medium text-gray-800 capitalize">{provider}</p>
                  {existing && (
                    <p className="text-xs text-gray-400">{existing.key_hint}</p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {existing && (
                    <>
                      <button
                        onClick={() => handleTest(provider)}
                        disabled={testState === "loading"}
                        className={`text-xs px-2 py-1 rounded-md border transition-colors ${
                          testState === "ok"
                            ? "border-green-500 text-green-600"
                            : testState === "error"
                            ? "border-red-400 text-red-500"
                            : "border-gray-300 text-gray-500 hover:border-gray-400"
                        }`}
                      >
                        {testState === "loading" ? "Testing…" : testState === "ok" ? "✓ OK" : testState === "error" ? "✗ Failed" : "Test"}
                      </button>
                      <button
                        onClick={() => handleDelete(provider)}
                        className="text-xs text-red-400 hover:text-red-600"
                      >
                        Remove
                      </button>
                    </>
                  )}
                </div>
              </div>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={inputs[provider] ?? ""}
                  onChange={(e) => setInputs((prev) => ({ ...prev, [provider]: e.target.value }))}
                  placeholder={existing ? "Replace key…" : "Paste API key…"}
                  className="flex-1 rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-olive-500 focus:ring-1 focus:ring-olive-500 outline-none"
                  onKeyDown={(e) => e.key === "Enter" && handleSave(provider)}
                />
                <button
                  onClick={() => handleSave(provider)}
                  disabled={saving === provider || !inputs[provider]?.trim()}
                  className="rounded-md bg-olive-600 px-3 py-1.5 text-sm text-white hover:bg-olive-700 disabled:opacity-40 transition-colors"
                >
                  {saving === provider ? "Saving…" : existing ? "Update" : "Save"}
                </button>
              </div>
              {error[provider] && (
                <p className="mt-1 text-xs text-red-500">{error[provider]}</p>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
