import { useState, useRef, useEffect } from "react";
import ChatMessage from "./components/chat/ChatMessage.jsx";
import InputBar from "./components/chat/InputBar.jsx";
import Login from "./pages/Login.jsx";
import { getMe, getThreads, getThreadMessages, renameThread, deleteThread, logout, streamMessage } from "./lib/api.js";

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [threads, setThreads] = useState([]);
  const [activeThreadId, setActiveThreadId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [editingThreadId, setEditingThreadId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Check auth on mount
  useEffect(() => {
    getMe()
      .then((u) => {
        if (u) {
          setUser(u);
          loadThreads();
        }
      })
      .finally(() => setAuthChecked(true));
  }, []);

  async function loadThreads() {
    try {
      const data = await getThreads();
      setThreads(data);
    } catch (e) {
      console.error("Failed to load threads:", e);
    }
  }

  function handleLogin(u) {
    setUser(u);
    loadThreads();
  }

  async function handleLogout() {
    await logout();
    setUser(null);
    setThreads([]);
    setMessages([]);
    setActiveThreadId(null);
  }

  async function selectThread(thread) {
    setActiveThreadId(thread.id);
    try {
      const data = await getThreadMessages(thread.id);
      setMessages(
        (data.messages || []).map((m) => ({ role: m.role, content: m.content }))
      );
    } catch (e) {
      console.error("Failed to load messages:", e);
    }
  }

  function startNewChat() {
    setActiveThreadId(null);
    setMessages([]);
  }

  async function handleRenameThread(threadId) {
    if (!editTitle.trim()) return;
    try {
      await renameThread(threadId, editTitle.trim());
      setEditingThreadId(null);
      setEditTitle("");
      loadThreads();
    } catch (e) {
      console.error("Failed to rename thread:", e);
    }
  }

  async function handleDeleteThread(threadId) {
    if (!confirm("Delete this thread and all its messages?")) return;
    try {
      await deleteThread(threadId);
      if (activeThreadId === threadId) {
        setActiveThreadId(null);
        setMessages([]);
      }
      loadThreads();
    } catch (e) {
      console.error("Failed to delete thread:", e);
    }
  }

  async function handleSend(text) {
    const userMsg = { role: "user", content: text };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setIsLoading(true);

    const history = updatedMessages.map((m) => ({
      role: m.role,
      content: m.content,
    }));

    try {
      setMessages([...updatedMessages, { role: "assistant", content: "" }]);

      const result = await streamMessage(
        text,
        history.slice(0, -1),
        activeThreadId,
        (partial) => {
          setMessages([
            ...updatedMessages,
            { role: "assistant", content: partial },
          ]);
        }
      );

      if (result.threadId && !activeThreadId) {
        setActiveThreadId(result.threadId);
      }

      loadThreads();
    } catch (error) {
      setMessages([
        ...updatedMessages,
        { role: "assistant", content: `Error: ${error.message}` },
      ]);
    } finally {
      setIsLoading(false);
    }
  }

  if (!authChecked) {
    return (
      <div className="flex items-center justify-center h-screen bg-gray-50 dark:bg-gray-900">
        <p className="text-gray-500">Loading...</p>
      </div>
    );
  }

  if (!user) {
    return <Login onLogin={handleLogin} />;
  }

  return (
    <div className="flex h-screen bg-white dark:bg-gray-900">
      {/* Sidebar */}
      <aside className="w-72 border-r bg-gray-50 dark:bg-gray-800 flex flex-col">
        <div className="p-4 border-b">
          <button
            onClick={startNewChat}
            className="w-full py-2 px-4 bg-blue-600 text-white rounded-xl text-sm font-medium hover:bg-blue-700 transition-colors"
          >
            + New Chat
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto p-2 space-y-1">
          {threads.map((thread) => (
            <div
              key={thread.id}
              className={`group flex items-center rounded-lg transition-colors ${
                activeThreadId === thread.id
                  ? "bg-blue-100 dark:bg-blue-900"
                  : "hover:bg-gray-200 dark:hover:bg-gray-700"
              }`}
            >
              {editingThreadId === thread.id ? (
                <form
                  onSubmit={(e) => { e.preventDefault(); handleRenameThread(thread.id); }}
                  className="flex-1 flex items-center px-2 py-1 gap-1"
                >
                  <input
                    autoFocus
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    onBlur={() => setEditingThreadId(null)}
                    className="flex-1 px-2 py-1 text-sm rounded border border-gray-300 dark:border-gray-600 dark:bg-gray-700 dark:text-white"
                  />
                </form>
              ) : (
                <>
                  <button
                    onClick={() => selectThread(thread)}
                    className={`flex-1 text-left px-3 py-2 text-sm truncate ${
                      activeThreadId === thread.id
                        ? "text-blue-800 dark:text-blue-200"
                        : "text-gray-700 dark:text-gray-300"
                    }`}
                  >
                    {thread.title || "New chat"}
                  </button>
                  <div className="hidden group-hover:flex items-center pr-1 gap-0.5">
                    <button
                      onClick={() => { setEditingThreadId(thread.id); setEditTitle(thread.title || ""); }}
                      className="p-1 rounded hover:bg-gray-300 dark:hover:bg-gray-600 text-gray-500 dark:text-gray-400"
                      title="Rename"
                    >
                      <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/>
                      </svg>
                    </button>
                    <button
                      onClick={() => handleDeleteThread(thread.id)}
                      className="p-1 rounded hover:bg-red-100 dark:hover:bg-red-900/40 text-gray-500 dark:text-gray-400 hover:text-red-600"
                      title="Delete"
                    >
                      <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/>
                      </svg>
                    </button>
                  </div>
                </>
              )}
            </div>
          ))}
        </nav>
        <div className="p-4 border-t">
          <div className="flex items-center gap-2 mb-2">
            {user.picture && (
              <img src={user.picture} alt="" className="w-7 h-7 rounded-full" />
            )}
            <span className="text-sm text-gray-600 dark:text-gray-400 truncate">
              {user.name || user.email}
            </span>
          </div>
          <button
            onClick={handleLogout}
            className="w-full py-2 px-4 text-sm text-red-600 border border-red-300 rounded-xl hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors"
          >
            Logout
          </button>
        </div>
      </aside>

      {/* Main Chat */}
      <div className="flex-1 flex flex-col">
        <header className="border-b px-6 py-4 bg-white dark:bg-gray-900">
          <h1 className="text-xl font-semibold text-gray-900 dark:text-white">
            Amzur AI Chat
          </h1>
          <p className="text-sm text-gray-500">Powered by Gemini via LiteLLM</p>
        </header>

        <main className="flex-1 overflow-y-auto px-6 py-4">
          {messages.length === 0 && (
            <div className="flex items-center justify-center h-full text-gray-400">
              <p>Send a message to start chatting</p>
            </div>
          )}
          {messages.map((msg, i) => (
            <ChatMessage key={i} role={msg.role} content={msg.content} />
          ))}
          <div ref={messagesEndRef} />
        </main>

        <InputBar onSend={handleSend} disabled={isLoading} />
      </div>
    </div>
  );
}
