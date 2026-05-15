import { useState, useRef } from "react";

const MAX_FILE_SIZE_MB = 20;
const ACCEPTED_TYPES = [
  "image/*", "video/*", "text/*",
  ".csv", ".xlsx", ".xls", ".pdf",
  ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp", ".go", ".rs",
  ".json", ".yaml", ".yml", ".toml", ".xml", ".html", ".css", ".sql", ".md",
  ".tex", ".sh",
].join(",");

export default function InputBar({ onSend, onAttach, disabled }) {
  const [input, setInput] = useState("");
  const [files, setFiles] = useState([]);
  const [dragOver, setDragOver] = useState(false);
  const fileInputRef = useRef(null);

  function handleSubmit(e) {
    e.preventDefault();
    const trimmed = input.trim();
    if ((!trimmed && files.length === 0) || disabled) return;

    if (files.length > 0) {
      onAttach(files, trimmed);
    } else {
      onSend(trimmed);
    }
    setInput("");
    setFiles([]);
  }

  function handleFileSelect(e) {
    const selected = Array.from(e.target.files || []);
    addFiles(selected);
    e.target.value = "";
  }

  function addFiles(newFiles) {
    const valid = newFiles.filter((f) => {
      if (f.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
        alert(`${f.name} exceeds ${MAX_FILE_SIZE_MB}MB limit`);
        return false;
      }
      return true;
    });
    setFiles((prev) => [...prev, ...valid]);
  }

  function removeFile(index) {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  }

  function handleDrop(e) {
    e.preventDefault();
    setDragOver(false);
    const dropped = Array.from(e.dataTransfer.files || []);
    addFiles(dropped);
  }

  function handleDragOver(e) {
    e.preventDefault();
    setDragOver(true);
  }

  function handleDragLeave(e) {
    e.preventDefault();
    setDragOver(false);
  }

  return (
    <div
      onDrop={handleDrop}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      className={`border-t bg-white dark:bg-gray-900 ${dragOver ? "ring-2 ring-blue-400 ring-inset" : ""}`}
    >
      {files.length > 0 && (
        <div className="flex flex-wrap gap-2 px-4 pt-3">
          {files.map((f, i) => (
            <div key={i} className="flex items-center gap-1.5 px-2 py-1 bg-gray-100 dark:bg-gray-800 rounded-lg text-xs text-gray-700 dark:text-gray-300">
              <span className="truncate max-w-32">{f.name}</span>
              <span className="text-gray-400">({(f.size / 1024).toFixed(0)}KB)</span>
              <button
                type="button"
                onClick={() => removeFile(i)}
                className="ml-1 text-gray-400 hover:text-red-500"
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}
      <form onSubmit={handleSubmit} className="flex gap-3 p-4">
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept={ACCEPTED_TYPES}
          onChange={handleFileSelect}
          className="hidden"
        />
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={disabled}
          className="flex items-center justify-center w-10 h-10 rounded-xl border border-gray-300 dark:border-gray-600 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-50 transition-colors"
          title="Attach files"
        >
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" />
          </svg>
        </button>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={files.length > 0 ? "Add a message (optional)..." : "Type a message..."}
          disabled={disabled}
          className="flex-1 rounded-xl border border-gray-300 px-4 py-3 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 dark:bg-gray-800 dark:border-gray-600 dark:text-white"
        />
        <button
          type="submit"
          disabled={disabled || (!input.trim() && files.length === 0)}
          className="rounded-xl bg-blue-600 px-6 py-3 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          Send
        </button>
      </form>
    </div>
  );
}
