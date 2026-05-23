import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { Conversation } from "../types";

interface Props {
  onNew: () => void;
  refresh: number;
}

export default function ConversationList({ onNew, refresh }: Props) {
  const [convs, setConvs] = useState<Conversation[]>([]);
  const { id } = useParams();
  const navigate = useNavigate();

  useEffect(() => {
    api.conversations.list().then(setConvs).catch(console.error);
  }, [refresh]);

  async function handleDelete(e: React.MouseEvent, convId: string) {
    e.stopPropagation();
    await api.conversations.delete(convId);
    setConvs((prev) => prev.filter((c) => c.id !== convId));
    if (id === convId) navigate("/chat");
  }

  return (
    <div className="flex h-full flex-col border-r border-gray-200 bg-gray-50 w-64 shrink-0">
      <div className="p-3 border-b border-gray-200">
        <button
          onClick={onNew}
          className="w-full rounded-md bg-olive-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-olive-700 transition-colors"
        >
          + New chat
        </button>
      </div>
      <div className="flex-1 overflow-y-auto">
        {convs.length === 0 && (
          <p className="p-4 text-xs text-gray-400">No conversations yet.</p>
        )}
        {convs.map((c) => (
          <div
            key={c.id}
            onClick={() => navigate(`/chat/${c.id}`)}
            className={`group flex cursor-pointer items-start gap-1 px-3 py-2 hover:bg-gray-100 ${
              id === c.id ? "bg-olive-50 border-l-2 border-olive-500" : ""
            }`}
          >
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-gray-800">
                {c.title ?? `${c.provider} / ${c.model}`}
              </p>
              <p className="text-xs text-gray-400">{c.provider}</p>
            </div>
            <button
              onClick={(e) => handleDelete(e, c.id)}
              className="hidden group-hover:block text-gray-400 hover:text-red-500 text-xs px-1"
            >
              ✕
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
