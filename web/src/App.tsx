import { BrowserRouter, Routes, Route, NavLink, Navigate } from "react-router-dom";
import Chat from "./pages/Chat";
import Dashboard from "./pages/Dashboard";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <BrowserRouter>
      <div className="flex h-screen flex-col bg-white text-gray-900">
        <nav className="flex items-center gap-4 border-b border-gray-200 px-4 py-2 text-sm font-medium">
          <span className="mr-4 text-base font-bold text-olive-700">Ollive</span>
          <NavLink
            to="/chat"
            className={({ isActive }) =>
              isActive ? "text-olive-700 border-b-2 border-olive-600 pb-1" : "text-gray-500 hover:text-gray-800"
            }
          >
            Chat
          </NavLink>
          <NavLink
            to="/dashboard"
            className={({ isActive }) =>
              isActive ? "text-olive-700 border-b-2 border-olive-600 pb-1" : "text-gray-500 hover:text-gray-800"
            }
          >
            Dashboard
          </NavLink>
          <NavLink
            to="/settings"
            className={({ isActive }) =>
              isActive ? "text-olive-700 border-b-2 border-olive-600 pb-1" : "text-gray-500 hover:text-gray-800"
            }
          >
            Settings
          </NavLink>
        </nav>
        <div className="flex-1 overflow-hidden">
          <Routes>
            <Route path="/" element={<Navigate to="/chat" replace />} />
            <Route path="/chat" element={<Chat />} />
            <Route path="/chat/:id" element={<Chat />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </div>
      </div>
    </BrowserRouter>
  );
}
