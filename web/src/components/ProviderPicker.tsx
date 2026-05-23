import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { PROVIDER_MODELS } from "../types";

interface Props {
  onStart: (provider: string, model: string) => void;
}

export default function ProviderPicker({ onStart }: Props) {
  const [configured, setConfigured] = useState<string[]>([]);
  const [provider, setProvider] = useState("");
  const [model, setModel] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    api.providers.list().then((keys) => {
      const active = keys.filter((k) => k.is_active).map((k) => k.provider);
      setConfigured(active);
      if (active.length > 0 && !provider) {
        setProvider(active[0]);
        setModel(PROVIDER_MODELS[active[0]]?.[0] ?? "");
      }
    });
  }, []);

  useEffect(() => {
    if (provider) setModel(PROVIDER_MODELS[provider]?.[0] ?? "");
  }, [provider]);

  if (configured.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 text-center p-8">
        <p className="text-gray-500 text-sm">No API keys configured yet.</p>
        <button
          onClick={() => navigate("/settings")}
          className="rounded-md bg-olive-600 px-4 py-2 text-sm text-white hover:bg-olive-700"
        >
          Add a key in Settings
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8">
      <h2 className="text-lg font-semibold text-gray-700">Start a new conversation</h2>
      <div className="flex gap-3 items-end flex-wrap justify-center">
        <div className="flex flex-col gap-1">
          <label className="text-xs text-gray-500 font-medium">Provider</label>
          <select
            value={provider}
            onChange={(e) => setProvider(e.target.value)}
            className="rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-olive-500 focus:ring-1 focus:ring-olive-500 outline-none"
          >
            {configured.map((p) => (
              <option key={p} value={p}>{p}</option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1">
          <label className="text-xs text-gray-500 font-medium">Model</label>
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-olive-500 focus:ring-1 focus:ring-olive-500 outline-none"
          >
            {(PROVIDER_MODELS[provider] ?? []).map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </div>
        <button
          onClick={() => provider && model && onStart(provider, model)}
          disabled={!provider || !model}
          className="rounded-md bg-olive-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-olive-700 disabled:opacity-40 transition-colors"
        >
          Start
        </button>
      </div>
    </div>
  );
}
