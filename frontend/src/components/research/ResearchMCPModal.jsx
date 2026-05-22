import { useState, useRef, useEffect } from "react";
import ReactMarkdown from "react-markdown";
import { streamResearchMCP, getResearchMCPHistory, getResearchMCPDigest } from "../../lib/api.js";

const STAGES = [
  "Generating search queries",
  "Searching arXiv (MCP)",
  "Ranking papers",
  "Evaluating evidence",
  "Generating digest",
];

function stageFromMessage(msg) {
  const lower = msg.toLowerCase();
  if (lower.includes("generated") && lower.includes("queries")) return 0;
  if (lower.includes("searching arxiv")) return 1;
  if (lower.includes("found") && lower.includes("papers")) return 1;
  if (lower.includes("ranked") || lower.includes("ranking")) return 2;
  if (lower.includes("evidence evaluation")) return 3;
  if (lower.includes("refined") || lower.includes("refin")) return 3;
  if (lower.includes("digest")) return 4;
  return -1;
}

export default function ResearchMCPModal({ onClose }) {
  const [topic, setTopic] = useState("");
  const [isRunning, setIsRunning] = useState(false);
  const [statusMessages, setStatusMessages] = useState([]);
  const [digestContent, setDigestContent] = useState("");
  const [currentStage, setCurrentStage] = useState(-1);
  const [error, setError] = useState(null);
  const [history, setHistory] = useState([]);
  const [showHistory, setShowHistory] = useState(false);
  const [viewingDigest, setViewingDigest] = useState(null);
  const digestRef = useRef(null);

  useEffect(() => {
    if (digestRef.current) {
      digestRef.current.scrollTop = digestRef.current.scrollHeight;
    }
  }, [digestContent]);

  async function loadHistory() {
    try {
      const data = await getResearchMCPHistory();
      setHistory(data);
      setShowHistory(true);
    } catch (e) {
      console.error("Failed to load MCP research history:", e);
    }
  }

  async function viewDigest(id) {
    try {
      const data = await getResearchMCPDigest(id);
      setViewingDigest(data);
      setDigestContent(data.digest_content);
      setShowHistory(false);
    } catch (e) {
      setError(e.message);
    }
  }

  async function handleResearch() {
    if (!topic.trim() || isRunning) return;
    setIsRunning(true);
    setStatusMessages([]);
    setDigestContent("");
    setCurrentStage(-1);
    setError(null);
    setViewingDigest(null);

    let accumulated = "";
    try {
      await streamResearchMCP(
        topic.trim(),
        (statusMsg) => {
          setStatusMessages((prev) => [...prev, statusMsg]);
          const stage = stageFromMessage(statusMsg);
          if (stage >= 0) setCurrentStage(stage);
        },
        (chunk) => {
          accumulated += chunk;
          setDigestContent(accumulated);
          setCurrentStage(4);
        }
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setIsRunning(false);
    }
  }

  function handleCopy() {
    navigator.clipboard.writeText(digestContent).catch(() => {});
  }

  function handleDownload() {
    const blob = new Blob([digestContent], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `research-mcp-digest-${topic.slice(0, 30).replace(/\s+/g, "-")}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-xl w-full max-w-4xl max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b dark:border-gray-700">
          <div>
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white flex items-center gap-2">
              Research Digest Agent
              <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-cyan-100 text-cyan-700 dark:bg-cyan-900 dark:text-cyan-300">
                MCP
              </span>
            </h2>
            <p className="text-sm text-gray-500 dark:text-gray-400">
              Search arXiv via MCP server and generate a structured research digest
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={loadHistory}
              className="text-sm px-3 py-1.5 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700 rounded-lg transition-colors"
            >
              History
            </button>
            <button
              onClick={onClose}
              className="p-1.5 hover:bg-gray-100 dark:hover:bg-gray-700 rounded-lg transition-colors"
            >
              <svg className="w-5 h-5 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
        </div>

        {/* History view */}
        {showHistory && (
          <div className="flex-1 overflow-y-auto p-6">
            <button
              onClick={() => setShowHistory(false)}
              className="text-sm text-cyan-600 hover:underline mb-4"
            >
              &larr; Back to Research
            </button>
            {history.length === 0 ? (
              <p className="text-gray-500 text-center py-8">No past MCP research digests</p>
            ) : (
              <div className="space-y-2">
                {history.map((item) => (
                  <button
                    key={item.id}
                    onClick={() => viewDigest(item.id)}
                    className="w-full text-left p-3 rounded-lg border dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                  >
                    <div className="flex items-center gap-2">
                      <p className="font-medium text-gray-900 dark:text-white truncate flex-1">{item.topic}</p>
                      <span className="text-xs px-1.5 py-0.5 rounded bg-cyan-100 text-cyan-700 dark:bg-cyan-900 dark:text-cyan-300">
                        MCP
                      </span>
                    </div>
                    <p className="text-xs text-gray-500 mt-1">
                      {item.papers_found_count} papers &middot; {new Date(item.created_at).toLocaleDateString()}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Main content */}
        {!showHistory && (
          <>
            {/* Input */}
            <div className="px-6 py-4 border-b dark:border-gray-700">
              <div className="flex gap-2">
                <input
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleResearch()}
                  placeholder="e.g. What are recent findings on GLP-1 agonists for obesity?"
                  disabled={isRunning}
                  className="flex-1 px-4 py-2.5 rounded-xl border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-900 dark:text-white placeholder-gray-400 focus:ring-2 focus:ring-cyan-500 focus:outline-none disabled:opacity-50"
                />
                <button
                  onClick={handleResearch}
                  disabled={isRunning || !topic.trim()}
                  className="px-5 py-2.5 bg-cyan-600 text-white rounded-xl font-medium hover:bg-cyan-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors whitespace-nowrap"
                >
                  {isRunning ? "Researching..." : "Research"}
                </button>
              </div>
            </div>

            {/* Progress stages */}
            {(isRunning || statusMessages.length > 0) && (
              <div className="px-6 py-3 border-b dark:border-gray-700 bg-gray-50 dark:bg-gray-750">
                <div className="flex items-center gap-3 text-xs">
                  {STAGES.map((stage, i) => (
                    <div key={i} className="flex items-center gap-1.5">
                      <div className={`w-2 h-2 rounded-full ${
                        i < currentStage ? "bg-green-500"
                        : i === currentStage ? "bg-cyan-500 animate-pulse"
                        : "bg-gray-300 dark:bg-gray-600"
                      }`} />
                      <span className={`${
                        i <= currentStage
                          ? "text-gray-800 dark:text-gray-200"
                          : "text-gray-400 dark:text-gray-500"
                      }`}>
                        {stage}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Status log + digest */}
            <div className="flex-1 overflow-y-auto p-6 space-y-4" ref={digestRef}>
              {/* Agent activity log */}
              {statusMessages.length > 0 && (
                <div className="bg-gray-50 dark:bg-gray-900 rounded-lg p-4">
                  <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-2">
                    Agent Activity (MCP)
                  </h3>
                  <div className="space-y-1 text-sm max-h-40 overflow-y-auto">
                    {statusMessages.map((msg, i) => (
                      <div key={i} className="flex items-start gap-2 text-gray-600 dark:text-gray-300">
                        <span className="text-green-500 mt-0.5">&#10003;</span>
                        <span>{msg}</span>
                      </div>
                    ))}
                    {isRunning && (
                      <div className="flex items-center gap-2 text-cyan-500">
                        <svg className="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                        </svg>
                        <span>Working...</span>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Error */}
              {error && (
                <div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 text-red-700 dark:text-red-300 text-sm">
                  {error}
                </div>
              )}

              {/* Digest */}
              {digestContent && (
                <div>
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-300">
                      Research Digest {isRunning && <span className="text-cyan-500 font-normal ml-2">generating...</span>}
                    </h3>
                    {!isRunning && digestContent && (
                      <div className="flex gap-2">
                        <button
                          onClick={handleCopy}
                          className="text-xs px-3 py-1 text-gray-600 dark:text-gray-300 border border-gray-300 dark:border-gray-600 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                        >
                          Copy
                        </button>
                        <button
                          onClick={handleDownload}
                          className="text-xs px-3 py-1 text-gray-600 dark:text-gray-300 border border-gray-300 dark:border-gray-600 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                        >
                          Download .md
                        </button>
                      </div>
                    )}
                  </div>
                  <div className="prose dark:prose-invert prose-sm max-w-none bg-white dark:bg-gray-800 border dark:border-gray-700 rounded-lg p-6">
                    <ReactMarkdown>{digestContent}</ReactMarkdown>
                  </div>
                </div>
              )}

              {/* Empty state */}
              {!isRunning && !digestContent && statusMessages.length === 0 && !error && (
                <div className="flex flex-col items-center justify-center py-16 text-gray-400">
                  <svg className="w-16 h-16 mb-4 opacity-50" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
                  </svg>
                  <p className="text-sm">Enter a research topic and click Research to start</p>
                  <p className="text-xs mt-1 text-gray-400">Uses MCP protocol to search arXiv, rank papers, and generate a digest</p>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
