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
