import { useState, useEffect } from "react";
import { createTicket, getTickets, updateTicketStatus } from "../../lib/api.js";

export default function TicketsModal({ onClose, activeThreadId }) {
  const [tab, setTab] = useState("create");
  const [message, setMessage] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [tickets, setTickets] = useState([]);
  const [ticketsLoading, setTicketsLoading] = useState(false);
  const [updatingTicketId, setUpdatingTicketId] = useState(null);
  const [statusError, setStatusError] = useState("");

  useEffect(() => {
    if (tab === "list") loadTickets();
  }, [tab]);

  async function loadTickets() {
    setTicketsLoading(true);
    try {
      const data = await getTickets();
      setTickets(data);
    } catch (e) {
      console.error("Failed to load tickets:", e);
    } finally {
      setTicketsLoading(false);
    }
  }

  async function handleStatusUpdate(ticketId, newStatus) {
    if (!confirm(`Are you sure you want to change this ticket's status to "${newStatus}"?`)) return;
    setUpdatingTicketId(ticketId);
    setStatusError("");
    try {
      await updateTicketStatus(ticketId, newStatus);
      setTickets((prev) =>
        prev.map((t) => (t.ticket_id === ticketId ? { ...t, status: newStatus } : t))
      );
    } catch (err) {
      setStatusError(err.message);
    } finally {
      setUpdatingTicketId(null);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!message.trim() || message.trim().length < 10) {
      setError("Please describe your issue in at least 10 characters.");
      return;
    }
    setError("");
    setResult(null);
    setIsSubmitting(true);
    try {
      const data = await createTicket(message.trim(), activeThreadId || null);
      setResult(data);
      setMessage("");
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  }

  function priorityColor(priority) {
    switch (priority?.toLowerCase()) {
      case "high": return "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400";
      case "medium": return "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400";
      case "low": return "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400";
      default: return "bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300";
    }
  }

  function statusColor(status) {
    switch (status?.toLowerCase()) {
      case "open": return "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400";
      case "in_progress": return "bg-purple-100 text-purple-700 dark:bg-purple-900/30 dark:text-purple-400";
      case "resolved": return "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400";
      case "closed": return "bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300";
      default: return "bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300";
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-xl w-full max-w-2xl max-h-[85vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b dark:border-gray-700">
          <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Support Tickets</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Tabs */}
        <div className="flex border-b dark:border-gray-700">
          <button
            onClick={() => setTab("create")}
            className={`flex-1 py-3 text-sm font-medium transition-colors ${
              tab === "create"
                ? "text-rose-600 border-b-2 border-rose-600"
                : "text-gray-500 hover:text-gray-700 dark:text-gray-400"
            }`}
          >
            Create Ticket
          </button>
          <button
            onClick={() => setTab("list")}
            className={`flex-1 py-3 text-sm font-medium transition-colors ${
              tab === "list"
                ? "text-rose-600 border-b-2 border-rose-600"
                : "text-gray-500 hover:text-gray-700 dark:text-gray-400"
            }`}
          >
            My Tickets
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {tab === "create" && (
            <div>
              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    Describe your issue
                  </label>
                  <textarea
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    placeholder="Describe the issue you need help with... (min 10 characters)"
                    rows={5}
                    className="w-full px-4 py-3 border border-gray-300 dark:border-gray-600 rounded-xl bg-white dark:bg-gray-700 text-gray-900 dark:text-white placeholder-gray-400 focus:ring-2 focus:ring-rose-500 focus:border-transparent resize-none"
                    disabled={isSubmitting}
                  />
                </div>
                {error && (
                  <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
                )}
                <button
                  type="submit"
                  disabled={isSubmitting || message.trim().length < 10}
                  className="w-full py-3 px-4 bg-rose-600 text-white rounded-xl font-medium hover:bg-rose-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  {isSubmitting ? "Submitting..." : "Submit Ticket"}
                </button>
              </form>

              {result && (
                <div className="mt-6 p-4 bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-xl">
                  <h3 className="text-sm font-semibold text-green-800 dark:text-green-300 mb-2">
                    Ticket Created Successfully
                  </h3>
                  <div className="space-y-1 text-sm text-green-700 dark:text-green-400">
                    <p><span className="font-medium">Ticket ID:</span> {result.ticket_id}</p>
                    <p><span className="font-medium">Category:</span> {result.category}</p>
                    <p><span className="font-medium">Priority:</span> {result.priority}</p>
                    <p><span className="font-medium">Assigned to:</span> {result.assigned_team}</p>
                    <p><span className="font-medium">Status:</span> {result.status}</p>
                    <p><span className="font-medium">Summary:</span> {result.summary}</p>
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === "list" && (
            <div>
              {ticketsLoading && (
                <p className="text-center text-gray-500 py-8">Loading tickets...</p>
              )}
              {!ticketsLoading && tickets.length === 0 && (
                <p className="text-center text-gray-500 py-8">No tickets found.</p>
              )}
              {statusError && (
                <p className="text-sm text-red-600 dark:text-red-400 mb-3">{statusError}</p>
              )}
              {!ticketsLoading && tickets.length > 0 && (
                <div className="space-y-3">
                  {tickets.map((ticket) => (
                    <div
                      key={ticket.ticket_id}
                      className="p-4 border border-gray-200 dark:border-gray-700 rounded-xl hover:bg-gray-50 dark:hover:bg-gray-750"
                    >
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-sm font-mono font-medium text-gray-900 dark:text-white">
                          {ticket.ticket_id}
                        </span>
                        <div className="flex items-center gap-2">
                          <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${priorityColor(ticket.priority)}`}>
                            {ticket.priority}
                          </span>
                          <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${statusColor(ticket.status)}`}>
                            {ticket.status}
                          </span>
                        </div>
                      </div>
                      <p className="text-sm text-gray-700 dark:text-gray-300 line-clamp-2 mb-2">
                        {ticket.issue}
                      </p>
                      <div className="flex items-center justify-between text-xs text-gray-500 dark:text-gray-400">
                        <span>{ticket.category} • {ticket.assigned_team || "Unassigned"}</span>
                        <span>{new Date(ticket.created_at).toLocaleDateString()}</span>
                      </div>
                      {ticket.status !== "closed" && (
                        <div className="mt-3 flex items-center gap-2">
                          {ticket.status === "open" && (
                            <button
                              onClick={() => handleStatusUpdate(ticket.ticket_id, "in_progress")}
                              disabled={updatingTicketId === ticket.ticket_id}
                              className="text-xs px-3 py-1 bg-purple-100 text-purple-700 dark:bg-purple-900/30 dark:text-purple-400 rounded-lg font-medium hover:bg-purple-200 disabled:opacity-50 transition-colors"
                            >
                              {updatingTicketId === ticket.ticket_id ? "Updating..." : "Mark In Progress"}
                            </button>
                          )}
                          {(ticket.status === "open" || ticket.status === "in_progress") && (
                            <button
                              onClick={() => handleStatusUpdate(ticket.ticket_id, "resolved")}
                              disabled={updatingTicketId === ticket.ticket_id}
                              className="text-xs px-3 py-1 bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400 rounded-lg font-medium hover:bg-green-200 disabled:opacity-50 transition-colors"
                            >
                              {updatingTicketId === ticket.ticket_id ? "Updating..." : "Resolve"}
                            </button>
                          )}
                          <button
                            onClick={() => handleStatusUpdate(ticket.ticket_id, "closed")}
                            disabled={updatingTicketId === ticket.ticket_id}
                            className="text-xs px-3 py-1 bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300 rounded-lg font-medium hover:bg-gray-200 disabled:opacity-50 transition-colors"
                          >
                            {updatingTicketId === ticket.ticket_id ? "Updating..." : "Close Ticket"}
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
