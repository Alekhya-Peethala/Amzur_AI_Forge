import { useState } from "react";
import ReactMarkdown from "react-markdown";
import { getAttachmentUrl, getGeneratedImageUrl } from "../../lib/api.js";

function SQLResultDisplay({ meta }) {
  const [showSQL, setShowSQL] = useState(false);
  const [showTable, setShowTable] = useState(true);

  if (!meta) return null;

  const { sql, columns, rows, row_count, truncated } = meta;

  return (
    <div className="mt-3 space-y-2">
      {/* SQL toggle */}
      <button
        onClick={() => setShowSQL(!showSQL)}
        className="flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400 hover:underline"
      >
        <svg className={`w-3 h-3 transition-transform ${showSQL ? "rotate-90" : ""}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 5l7 7-7 7" />
        </svg>
        {showSQL ? "Hide" : "Show"} Generated SQL
      </button>
      {showSQL && sql && (
        <pre className="text-xs bg-gray-900 text-green-400 p-3 rounded-lg overflow-x-auto">
          <code>{sql}</code>
        </pre>
      )}

      {/* Results table */}
      {columns && columns.length > 0 && rows && rows.length > 0 && (
        <>
          <button
            onClick={() => setShowTable(!showTable)}
            className="flex items-center gap-1.5 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
          >
            <svg className={`w-3 h-3 transition-transform ${showTable ? "rotate-90" : ""}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 5l7 7-7 7" />
            </svg>
            {showTable ? "Hide" : "Show"} Results ({row_count} row{row_count !== 1 ? "s" : ""}{truncated ? ", truncated" : ""})
          </button>
          {showTable && (
            <div className="overflow-x-auto max-h-72 overflow-y-auto border border-gray-200 dark:border-gray-700 rounded-lg">
              <table className="min-w-full text-xs">
                <thead className="bg-gray-50 dark:bg-gray-800 sticky top-0">
                  <tr>
                    {columns.map((col) => (
                      <th key={col} className="px-3 py-2 text-left font-semibold text-gray-600 dark:text-gray-300 border-b border-gray-200 dark:border-gray-700 whitespace-nowrap">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, i) => (
                    <tr key={i} className={i % 2 === 0 ? "bg-white dark:bg-gray-900" : "bg-gray-50 dark:bg-gray-850"}>
                      {columns.map((col) => (
                        <td key={col} className="px-3 py-1.5 border-b border-gray-100 dark:border-gray-800 whitespace-nowrap">
                          {row[col] === null ? <span className="text-gray-400 italic">NULL</span> : String(row[col])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function AttachmentPreview({ attachment }) {
  const url = attachment.url || getAttachmentUrl(attachment.id);
  const { attachment_type, file_name, mime_type, file_size } = attachment;
  const sizeLabel = file_size > 1024 * 1024
    ? `${(file_size / (1024 * 1024)).toFixed(1)}MB`
    : `${(file_size / 1024).toFixed(0)}KB`;

  if (attachment_type === "image") {
    return (
      <a href={url} target="_blank" rel="noopener noreferrer" className="block mt-2">
        <img
          src={url}
          alt={file_name}
          className="max-w-xs max-h-64 rounded-lg border border-gray-200 dark:border-gray-700"
          loading="lazy"
        />
      </a>
    );
  }

  if (attachment_type === "video") {
    return (
      <div className="mt-2">
        <video
          src={url}
          controls
          className="max-w-sm max-h-64 rounded-lg border border-gray-200 dark:border-gray-700"
          preload="metadata"
        />
      </div>
    );
  }

  if (attachment_type === "code") {
    return (
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="flex items-center gap-2 mt-2 px-3 py-2 bg-gray-50 dark:bg-gray-900 rounded-lg border border-gray-200 dark:border-gray-700 text-sm hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
      >
        <svg className="w-4 h-4 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" />
        </svg>
        <span className="truncate">{file_name}</span>
        <span className="text-gray-400 text-xs">{sizeLabel}</span>
      </a>
    );
  }

  if (attachment_type === "table") {
    return (
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="flex items-center gap-2 mt-2 px-3 py-2 bg-gray-50 dark:bg-gray-900 rounded-lg border border-gray-200 dark:border-gray-700 text-sm hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
      >
        <svg className="w-4 h-4 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M3 10h18M3 14h18M3 6h18M3 18h18M9 6v12M15 6v12" />
        </svg>
        <span className="truncate">{file_name}</span>
        <span className="text-gray-400 text-xs">{sizeLabel}</span>
      </a>
    );
  }

  // Default: document / generic file download
  const indexingLabel = attachment.indexing_status === "ready"
    ? "Indexed"
    : attachment.indexing_status === "processing"
    ? "Indexing..."
    : attachment.indexing_status === "failed"
    ? "Index failed"
    : null;

  const indexingColor = attachment.indexing_status === "ready"
    ? "text-green-600"
    : attachment.indexing_status === "processing"
    ? "text-yellow-600"
    : attachment.indexing_status === "failed"
    ? "text-red-500"
    : "";

  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="flex items-center gap-2 mt-2 px-3 py-2 bg-gray-50 dark:bg-gray-900 rounded-lg border border-gray-200 dark:border-gray-700 text-sm hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
    >
      <svg className="w-4 h-4 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
      </svg>
      <span className="truncate">{file_name}</span>
      <span className="text-gray-400 text-xs">{sizeLabel}</span>
      {indexingLabel && (
        <span className={`text-xs font-medium ${indexingColor}`}>{indexingLabel}</span>
      )}
    </a>
  );
}

export default function ChatMessage({ role, content, attachments, generatedImages, sqlMeta }) {
  const isUser = role === "user";

  // Strip markdown image links from old assistant messages that have generatedImages
  let displayContent = content;
  if (!isUser && generatedImages && generatedImages.length > 0) {
    displayContent = content.replace(/!\[.*?\]\(\/api\/images\/[^)]+\)\n*/g, "").trim();
  }

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} mb-4`}>
      <div
        className={`max-w-[75%] rounded-2xl px-4 py-3 ${
          isUser
            ? "bg-blue-600 text-white"
            : "bg-gray-100 text-gray-900 dark:bg-gray-800 dark:text-gray-100"
        }`}
      >
        {isUser ? (
          <p className="whitespace-pre-wrap">{content}</p>
        ) : (
          <div className="prose prose-sm dark:prose-invert max-w-none">
            <ReactMarkdown>{displayContent}</ReactMarkdown>
          </div>
        )}
        {!isUser && sqlMeta && <SQLResultDisplay meta={sqlMeta} />}
        {attachments && attachments.length > 0 && (
          <div className="mt-1">
            {attachments.map((att) => (
              <AttachmentPreview key={att.id} attachment={att} />
            ))}
          </div>
        )}
        {generatedImages && generatedImages.length > 0 && (
          <div className="mt-2">
            {generatedImages.map((img) => (
              <a
                key={img.id}
                href={getGeneratedImageUrl(img.id)}
                target="_blank"
                rel="noopener noreferrer"
                className="block mt-2"
              >
                <img
                  src={getGeneratedImageUrl(img.id)}
                  alt={img.prompt || img.file_name}
                  className="max-w-sm max-h-80 rounded-lg border border-gray-200 dark:border-gray-700 shadow-sm"
                  loading="lazy"
                />
              </a>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
