const API_BASE = "/api";

export async function login(email, password) {
  const response = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Login failed");
  }

  return response.json();
}

export async function register(email, password, name) {
  const response = await fetch(`${API_BASE}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password, name }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Registration failed");
  }

  return response.json();
}

export async function logout() {
  await fetch(`${API_BASE}/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
}

export async function getMe() {
  const response = await fetch(`${API_BASE}/auth/me`, {
    credentials: "include",
  });

  if (!response.ok) return null;
  return response.json();
}

export function getGoogleAuthUrl() {
  return `${API_BASE}/auth/google`;
}

// Thread CRUD
export async function getThreads() {
  const response = await fetch(`${API_BASE}/threads`, {
    credentials: "include",
  });

  if (!response.ok) {
    throw new Error("Failed to load threads");
  }

  return response.json();
}

export async function createThread(title) {
  const response = await fetch(`${API_BASE}/threads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ title }),
  });

  if (!response.ok) {
    throw new Error("Failed to create thread");
  }

  return response.json();
}

export async function getThreadMessages(threadId) {
  const response = await fetch(`${API_BASE}/threads/${threadId}`, {
    credentials: "include",
  });

  if (!response.ok) {
    throw new Error("Failed to load thread messages");
  }

  return response.json();
}

export async function renameThread(threadId, title) {
  const response = await fetch(`${API_BASE}/threads/${threadId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ title }),
  });

  if (!response.ok) {
    throw new Error("Failed to rename thread");
  }

  return response.json();
}

export async function deleteThread(threadId) {
  const response = await fetch(`${API_BASE}/threads/${threadId}`, {
    method: "DELETE",
    credentials: "include",
  });

  if (!response.ok) {
    throw new Error("Failed to delete thread");
  }
}

// Chat
export async function sendMessage(message, threadId) {
  const response = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ message, thread_id: threadId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to get response");
  }

  return response.json();
}

// Attachments
export async function uploadAttachment(file, threadId, messageText) {
  const formData = new FormData();
  formData.append("file", file);
  if (threadId) formData.append("thread_id", threadId);
  if (messageText) formData.append("message_text", messageText);

  const response = await fetch(`${API_BASE}/attachments/upload`, {
    method: "POST",
    credentials: "include",
    body: formData,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Upload failed");
  }

  return response.json();
}

export function getAttachmentUrl(attachmentId) {
  return `${API_BASE}/attachments/${attachmentId}/file`;
}

export function getGeneratedImageUrl(imageId) {
  return `${API_BASE}/images/${imageId}/file`;
}

export async function generateImage(prompt, threadId) {
  const response = await fetch(`${API_BASE}/images/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ prompt, thread_id: threadId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Image generation failed");
  }

  return response.json();
}

export async function streamMessage(message, threadId, onChunk) {
  const response = await fetch(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ message, thread_id: threadId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to get response");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let fullText = "";
  let returnedThreadId = threadId;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const text = decoder.decode(value, { stream: true });
    const lines = text.split("\n");

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const raw = line.slice(6);
        try {
          const parsed = JSON.parse(raw);
          if (typeof parsed === "string") {
            fullText += parsed;
            onChunk(fullText);
          } else if (parsed.done) {
            returnedThreadId = parsed.thread_id;
          } else if (parsed.error) {
            throw new Error(parsed.error);
          }
        } catch (e) {
          if (e.message && !e.message.includes("JSON")) throw e;
        }
      }
    }
  }

  return { text: fullText, threadId: returnedThreadId };
}

export async function streamRespond(message, threadId, onChunk) {
  const response = await fetch(`${API_BASE}/chat/respond`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ message, thread_id: threadId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to get response");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let fullText = "";
  let returnedThreadId = threadId;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const text = decoder.decode(value, { stream: true });
    const lines = text.split("\n");

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const raw = line.slice(6);
        try {
          const parsed = JSON.parse(raw);
          if (typeof parsed === "string") {
            fullText += parsed;
            onChunk(fullText);
          } else if (parsed.done) {
            returnedThreadId = parsed.thread_id;
          } else if (parsed.error) {
            throw new Error(parsed.error);
          }
        } catch (e) {
          if (e.message && !e.message.includes("JSON")) throw e;
        }
      }
    }
  }

  return { text: fullText, threadId: returnedThreadId };
}

// RAG - PDF Upload
export async function uploadPDF(file, threadId, messageText) {
  const formData = new FormData();
  formData.append("file", file);
  if (threadId) formData.append("thread_id", threadId);
  if (messageText) formData.append("message_text", messageText);

  const response = await fetch(`${API_BASE}/rag/upload`, {
    method: "POST",
    credentials: "include",
    body: formData,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "PDF upload failed");
  }

  return response.json();
}

export async function getThreadDocuments(threadId) {
  const response = await fetch(`${API_BASE}/rag/documents/${threadId}`, {
    credentials: "include",
  });

  if (!response.ok) return [];
  return response.json();
}

// Database SQL Q&A
export async function getSQLSchemas() {
  const response = await fetch(`${API_BASE}/sql/schemas`, {
    credentials: "include",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to list databases");
  }
  return response.json();
}

export async function getSQLSchemaDetail(database) {
  const response = await fetch(`${API_BASE}/sql/schemas/${encodeURIComponent(database)}`, {
    credentials: "include",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to get schema detail");
  }
  return response.json();
}

export async function streamSQLQuery(question, database, threadId, onMeta, onChunk) {
  const response = await fetch(`${API_BASE}/sql/query/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ question, database, thread_id: threadId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "SQL query failed");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let fullText = "";
  let returnedThreadId = threadId;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const text = decoder.decode(value, { stream: true });
    const lines = text.split("\n");

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const raw = line.slice(6);
        try {
          const parsed = JSON.parse(raw);
          if (parsed.sql) {
            // Metadata event with SQL and results
            if (onMeta) onMeta(parsed);
          } else if (typeof parsed === "string") {
            fullText += parsed;
            onChunk(fullText);
          } else if (parsed.done) {
            returnedThreadId = parsed.thread_id;
          } else if (parsed.error) {
            throw new Error(parsed.error);
          }
        } catch (e) {
          if (e.message && !e.message.includes("JSON")) throw e;
        }
      }
    }
  }

  return { text: fullText, threadId: returnedThreadId };
}

// Spreadsheet query
export async function uploadSpreadsheet(file) {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${API_BASE}/spreadsheet/upload`, {
    method: "POST",
    credentials: "include",
    body: formData,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "File upload failed");
  }

  return response.json();
}

export async function loadGoogleSheet(url) {
  const response = await fetch(`${API_BASE}/spreadsheet/load-sheet`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ url }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to load Google Sheet");
  }

  return response.json();
}

export async function querySpreadsheet(question, sessionId) {
  const response = await fetch(`${API_BASE}/spreadsheet/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ question, session_id: sessionId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Query failed");
  }

  return response.json();
}

// Research Digest Agent
export async function streamResearch(topic, onStatus, onContent) {
  const response = await fetch(`${API_BASE}/research/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ topic }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Research request failed");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let digestId = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const text = decoder.decode(value, { stream: true });
    const lines = text.split("\n");

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const raw = line.slice(6);
        try {
          const parsed = JSON.parse(raw);
          if (parsed.type === "status" && onStatus) {
            onStatus(parsed.message);
          } else if (parsed.type === "content" && onContent) {
            onContent(parsed.text);
          } else if (parsed.type === "done") {
            digestId = parsed.digest_id;
          } else if (parsed.type === "error") {
            throw new Error(parsed.message);
          }
        } catch (e) {
          if (e.message && !e.message.includes("JSON")) throw e;
        }
      }
    }
  }

  return { digestId };
}

export async function getResearchHistory() {
  const response = await fetch(`${API_BASE}/research/history`, {
    credentials: "include",
  });
  if (!response.ok) return [];
  return response.json();
}

export async function getResearchDigest(digestId) {
  const response = await fetch(`${API_BASE}/research/${digestId}`, {
    credentials: "include",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to load digest");
  }
  return response.json();
}

// Tic Tac Toe
export async function newTicTacToeGame() {
  const response = await fetch(`${API_BASE}/tictactoe/new`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to create game");
  }
  return response.json();
}

export async function makeTicTacToeMove(gameId, row, col) {
  const response = await fetch(`${API_BASE}/tictactoe/move`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ game_id: gameId, row, col }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Invalid move");
  }
  return response.json();
}

export async function getTicTacToeHistory() {
  const response = await fetch(`${API_BASE}/tictactoe/history`, {
    credentials: "include",
  });
  if (!response.ok) return [];
  return response.json();
}

// Research Digest Agent (MCP)
export async function streamResearchMCP(topic, onStatus, onContent) {
  const response = await fetch(`${API_BASE}/research-mcp/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ topic }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "MCP research request failed");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let digestId = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const text = decoder.decode(value, { stream: true });
    const lines = text.split("\n");

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const raw = line.slice(6);
        try {
          const parsed = JSON.parse(raw);
          if (parsed.type === "status" && onStatus) {
            onStatus(parsed.message);
          } else if (parsed.type === "content" && onContent) {
            onContent(parsed.text);
          } else if (parsed.type === "done") {
            digestId = parsed.digest_id;
          } else if (parsed.type === "error") {
            throw new Error(parsed.message);
          }
        } catch (e) {
          if (e.message && !e.message.includes("JSON")) throw e;
        }
      }
    }
  }

  return { digestId };
}

export async function getResearchMCPHistory() {
  const response = await fetch(`${API_BASE}/research-mcp/history`, {
    credentials: "include",
  });
  if (!response.ok) return [];
  return response.json();
}

export async function getResearchMCPDigest(digestId) {
  const response = await fetch(`${API_BASE}/research-mcp/${digestId}`, {
    credentials: "include",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to load MCP digest");
  }
  return response.json();
}

// Support Tickets (n8n Sidecar)
export async function createTicket(message, threadId) {
  const response = await fetch(`${API_BASE}/tickets/create`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ message, thread_id: threadId || null }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to create ticket");
  }
  return response.json();
}

export async function getTickets() {
  const response = await fetch(`${API_BASE}/tickets`, {
    credentials: "include",
  });
  if (!response.ok) return [];
  return response.json();
}

export async function getTicket(ticketId) {
  const response = await fetch(`${API_BASE}/tickets/${ticketId}`, {
    credentials: "include",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Ticket not found");
  }
  return response.json();
}

export async function updateTicketStatus(ticketId, status) {
  const response = await fetch(`${API_BASE}/tickets/${ticketId}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ status }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to update ticket status");
  }
  return response.json();
}
