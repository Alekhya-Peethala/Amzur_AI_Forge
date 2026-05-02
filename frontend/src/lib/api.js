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
export async function sendMessage(message, history, threadId) {
  const response = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ message, history, thread_id: threadId }),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error?.detail?.message || "Failed to get response");
  }

  return response.json();
}

export async function streamMessage(message, history, threadId, onChunk) {
  const response = await fetch(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ message, history, thread_id: threadId }),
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
