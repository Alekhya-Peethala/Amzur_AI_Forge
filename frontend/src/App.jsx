import { useState, useRef, useEffect } from "react";
import ChatMessage from "./components/chat/ChatMessage.jsx";
import InputBar from "./components/chat/InputBar.jsx";
import SpreadsheetModal from "./components/spreadsheet/SpreadsheetModal.jsx";
import ResearchModal from "./components/research/ResearchModal.jsx";
import ResearchMCPModal from "./components/research/ResearchMCPModal.jsx";
import { TicTacToeModal } from "./components/tictactoe/TicTacToeModal.jsx";
import TicketsModal from "./components/tickets/TicketsModal.jsx";
import Login from "./pages/Login.jsx";
import { getMe, getThreads, getThreadMessages, renameThread, deleteThread, logout, streamMessage, streamRespond, uploadAttachment, generateImage, uploadPDF, getSQLSchemas, streamSQLQuery } from "./lib/api.js";

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [threads, setThreads] = useState([]);
  const [activeThreadId, setActiveThreadId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [editingThreadId, setEditingThreadId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const [dbMode, setDbMode] = useState(false);
  const [dbSchemas, setDbSchemas] = useState([]);
  const [selectedSchema, setSelectedSchema] = useState("");
  const [schemasLoading, setSchemaLoading] = useState(false);
  const [showSpreadsheet, setShowSpreadsheet] = useState(false);
  const [showResearch, setShowResearch] = useState(false);
  const [showResearchMCP, setShowResearchMCP] = useState(false);
  const [showTicTacToe, setShowTicTacToe] = useState(false);
  const [showTickets, setShowTickets] = useState(false);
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
    setDbMode(false);
    setDbSchemas([]);
    setSelectedSchema("");
  }

  async function toggleDbMode() {
    const newMode = !dbMode;
    setDbMode(newMode);
    if (newMode && dbSchemas.length === 0) {
      setSchemaLoading(true);
      try {
        const data = await getSQLSchemas();
        setDbSchemas(data.schemas || []);
        if (data.schemas?.length > 0 && !selectedSchema) {
          setSelectedSchema(data.schemas[0]);
        }
      } catch (e) {
        console.error("Failed to load schemas:", e);
        setDbSchemas([]);
      } finally {
        setSchemaLoading(false);
      }
    }
  }

  async function selectThread(thread) {
    setActiveThreadId(thread.id);
    try {
      const data = await getThreadMessages(thread.id);
      setMessages(
        (data.messages || []).map((m) => ({
          role: m.role,
          content: m.content,
          attachments: m.attachments || [],
          generatedImages: m.generated_images || [],
        }))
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

  async function handleAttach(files, text) {
    setIsLoading(true);
    let threadId = activeThreadId;
    const originalText = text || "";
    try {
      // Separate PDF files from other files
      const pdfFiles = files.filter((f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf"));
      const otherFiles = files.filter((f) => f.type !== "application/pdf" && !f.name.toLowerCase().endsWith(".pdf"));

      const uploadedNames = [];

      // Upload PDFs via RAG endpoint
      for (const file of pdfFiles) {
        const sendText = uploadedNames.length === 0 ? originalText : "";
        setMessages((prev) => [
          ...prev,
          { role: "user", content: sendText || `[Uploaded PDF: ${file.name}]`, attachments: [], generatedImages: [] },
          { role: "assistant", content: `Indexing **${file.name}**...`, attachments: [], generatedImages: [] },
        ]);
        const result = await uploadPDF(file, threadId, sendText);
        if (result.thread_id) {
          threadId = result.thread_id;
          setActiveThreadId(threadId);
        }
        uploadedNames.push(file.name);
      }

      // Upload non-PDF files via regular attachment endpoint
      let sendText = pdfFiles.length === 0 ? originalText : "";
      for (const file of otherFiles) {
        const result = await uploadAttachment(file, threadId, sendText);
        if (result.thread_id) {
          threadId = result.thread_id;
          setActiveThreadId(threadId);
        }
        uploadedNames.push(file.name);
        sendText = "";
      }

      // Reload thread messages to show all saved messages
      if (threadId) {
        const data = await getThreadMessages(threadId);
        const loadedMsgs = (data.messages || []).map((m) => ({
          role: m.role,
          content: m.content,
          attachments: m.attachments || [],
          generatedImages: m.generated_images || [],
        }));
        setMessages(loadedMsgs);

        // If there are non-PDF attachments, trigger AI analysis via streamRespond
        if (otherFiles.length > 0) {
          const prompt = originalText
            ? originalText
            : `Please analyze the attached file(s): ${uploadedNames.join(", ")}. Provide a brief summary and key points.`;

          setMessages((prev) => [...prev, { role: "assistant", content: "", attachments: [] }]);

          const result = await streamRespond(prompt, threadId, (partial) => {
            setMessages((prev) => [
              ...prev.slice(0, -1),
              { role: "assistant", content: partial, attachments: [] },
            ]);
          });

          if (result.threadId) {
            setActiveThreadId(result.threadId);
          }
        }
      }
      loadThreads();
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `Upload error: ${error.message}`, attachments: [] },
      ]);
    } finally {
      setIsLoading(false);
    }
  }

  function isImageGenRequest(msg) {
    const lower = msg.toLowerCase().trim();
    const prefixes = ["/imagine ", "generate an image", "generate image", "create an image", "create image", "draw ", "paint "];
    if (prefixes.some((p) => lower.startsWith(p))) return true;
    const genVerbs = ["generate", "create", "make", "draw", "paint", "design", "produce", "want", "need", "give me", "show me", "get me"];
    const genNouns = ["image", "picture", "photo", "illustration", "artwork", "painting", "portrait", "visual"];
    return genVerbs.some((v) => lower.includes(v)) && genNouns.some((n) => lower.includes(n));
  }

  async function handleSend(text) {
    const userMsg = { role: "user", content: text, attachments: [], generatedImages: [] };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setIsLoading(true);

    // Database query mode
    if (dbMode && selectedSchema) {
      try {
        let sqlMeta = null;
        setMessages([...updatedMessages, { role: "assistant", content: "Querying database...", attachments: [], generatedImages: [], sqlMeta: null }]);

        const result = await streamSQLQuery(
          text,
          selectedSchema,
          activeThreadId,
          (meta) => {
            sqlMeta = meta;
            setMessages([
              ...updatedMessages,
              { role: "assistant", content: "", attachments: [], generatedImages: [], sqlMeta: meta },
            ]);
          },
          (partial) => {
            setMessages([
              ...updatedMessages,
              { role: "assistant", content: partial, attachments: [], generatedImages: [], sqlMeta },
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
          { role: "assistant", content: `Database query error: ${error.message}`, attachments: [], generatedImages: [] },
        ]);
      } finally {
        setIsLoading(false);
      }
      return;
    }

    // Check if this is an image generation request
    if (isImageGenRequest(text)) {
      try {
        setMessages([...updatedMessages, { role: "assistant", content: "Generating image...", attachments: [], generatedImages: [] }]);

        const result = await generateImage(text, activeThreadId);

        if (result.thread_id && !activeThreadId) {
          setActiveThreadId(result.thread_id);
        }

        // Reload thread messages to get the full state including generated image
        const threadId = result.thread_id || activeThreadId;
        if (threadId) {
          const data = await getThreadMessages(threadId);
          setMessages(
            (data.messages || []).map((m) => ({
              role: m.role,
              content: m.content,
              attachments: m.attachments || [],
              generatedImages: m.generated_images || [],
            }))
          );
        }
        loadThreads();
      } catch (error) {
        setMessages([
          ...updatedMessages,
          { role: "assistant", content: `Image generation failed: ${error.message}`, attachments: [], generatedImages: [] },
        ]);
      } finally {
        setIsLoading(false);
      }
      return;
    }

    try {
      setMessages([...updatedMessages, { role: "assistant", content: "", attachments: [], generatedImages: [] }]);

      const result = await streamMessage(
        text,
        activeThreadId,
        (partial) => {
          setMessages([
            ...updatedMessages,
            { role: "assistant", content: partial, attachments: [], generatedImages: [] },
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
        { role: "assistant", content: `Error: ${error.message}`, attachments: [], generatedImages: [] },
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
        <div className="p-4 border-b space-y-2">
          <button
            onClick={startNewChat}
            className="w-full py-2 px-4 bg-blue-600 text-white rounded-xl text-sm font-medium hover:bg-blue-700 transition-colors"
          >
            + New Chat
          </button>
          <button
            onClick={() => setShowSpreadsheet(true)}
            className="w-full py-2 px-4 bg-emerald-600 text-white rounded-xl text-sm font-medium hover:bg-emerald-700 transition-colors flex items-center justify-center gap-1.5"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
            Spreadsheet
          </button>
          <button
            onClick={() => setShowResearch(true)}
            className="w-full py-2 px-4 bg-purple-600 text-white rounded-xl text-sm font-medium hover:bg-purple-700 transition-colors flex items-center justify-center gap-1.5"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
            </svg>
            Research
          </button>
          <button
            onClick={() => setShowResearchMCP(true)}
            className="w-full py-2 px-4 bg-cyan-600 text-white rounded-xl text-sm font-medium hover:bg-cyan-700 transition-colors flex items-center justify-center gap-1.5"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
            </svg>
            Research (MCP)
          </button>
          <button
            onClick={() => setShowTicTacToe(true)}
            className="w-full py-2 px-4 bg-orange-600 text-white rounded-xl text-sm font-medium hover:bg-orange-700 transition-colors flex items-center justify-center gap-1.5"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M14.828 14.828a4 4 0 01-5.656 0M9 10h.01M15 10h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            Tic Tac Toe
          </button>
          <button
            onClick={() => setShowTickets(true)}
            className="w-full py-2 px-4 bg-rose-600 text-white rounded-xl text-sm font-medium hover:bg-rose-700 transition-colors flex items-center justify-center gap-1.5"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M15 5v2m0 4v2m0 4v2M5 5a2 2 0 00-2 2v3a2 2 0 110 4v3a2 2 0 002 2h14a2 2 0 002-2v-3a2 2 0 110-4V7a2 2 0 00-2-2H5z" />
            </svg>
            Support Tickets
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
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-xl font-semibold text-gray-900 dark:text-white">
                Amzur AI Chat
              </h1>
              <p className="text-sm text-gray-500">Powered by Gemini via LiteLLM</p>
            </div>
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-2 cursor-pointer select-none">
                <span className={`text-xs font-medium ${dbMode ? "text-emerald-600 dark:text-emerald-400" : "text-gray-400"}`}>
                  DB Query
                </span>
                <button
                  onClick={toggleDbMode}
                  className={`relative w-10 h-5 rounded-full transition-colors ${dbMode ? "bg-emerald-500" : "bg-gray-300 dark:bg-gray-600"}`}
                >
                  <span className={`absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform ${dbMode ? "translate-x-5" : ""}`} />
                </button>
              </label>
              {dbMode && (
                <select
                  value={selectedSchema}
                  onChange={(e) => setSelectedSchema(e.target.value)}
                  disabled={schemasLoading}
                  className="text-sm border border-gray-300 dark:border-gray-600 rounded-lg px-2 py-1 bg-white dark:bg-gray-800 dark:text-white focus:ring-2 focus:ring-emerald-500 focus:outline-none"
                >
                  {schemasLoading && <option>Loading...</option>}
                  {!schemasLoading && dbSchemas.length === 0 && <option>No databases</option>}
                  {dbSchemas.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto px-6 py-4">
          {messages.length === 0 && (
            <div className="flex items-center justify-center h-full text-gray-400">
              <p>Send a message to start chatting</p>
            </div>
          )}
          {messages.map((msg, i) => (
            <ChatMessage key={i} role={msg.role} content={msg.content} attachments={msg.attachments} generatedImages={msg.generatedImages} sqlMeta={msg.sqlMeta} />
          ))}
          <div ref={messagesEndRef} />
        </main>

        <InputBar onSend={handleSend} onAttach={handleAttach} disabled={isLoading} />
      </div>

      {showSpreadsheet && <SpreadsheetModal onClose={() => setShowSpreadsheet(false)} />}
      {showResearch && <ResearchModal onClose={() => setShowResearch(false)} />}
      {showResearchMCP && <ResearchMCPModal onClose={() => setShowResearchMCP(false)} />}
      {showTicTacToe && <TicTacToeModal onClose={() => setShowTicTacToe(false)} />}
      {showTickets && <TicketsModal onClose={() => setShowTickets(false)} activeThreadId={activeThreadId} />}
    </div>
  );
}
