import { useState, useEffect, useCallback } from "react";
import { newTicTacToeGame, makeTicTacToeMove, getTicTacToeHistory } from "../../lib/api.js";

const STATUS_LABELS = {
  in_progress: "Your turn",
  user_wins: "You win!",
  agent_wins: "Agent wins!",
  draw: "It's a draw!",
  thinking: "Agent thinking...",
};

const STATUS_COLORS = {
  in_progress: "text-blue-600",
  user_wins: "text-green-600",
  agent_wins: "text-red-600",
  draw: "text-yellow-600",
  thinking: "text-purple-600",
};

export function TicTacToeModal({ onClose }) {
  const [gameId, setGameId] = useState(null);
  const [board, setBoard] = useState([["","",""],["","",""],["","",""]]);
  const [status, setStatus] = useState("in_progress");
  const [winner, setWinner] = useState(null);
  const [winningLine, setWinningLine] = useState(null);
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState(null);
  const [showHistory, setShowHistory] = useState(false);
  const [history, setHistory] = useState([]);
  const [agentMove, setAgentMove] = useState(null);

  const startGame = useCallback(async () => {
    setError(null);
    setWinner(null);
    setWinningLine(null);
    setAgentMove(null);
    try {
      const data = await newTicTacToeGame();
      setGameId(data.game_id);
      setBoard(data.board);
      setStatus(data.status);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    startGame();
  }, [startGame]);

  async function handleCellClick(row, col) {
    if (status !== "in_progress" || thinking || board[row][col] !== "") return;

    // Optimistic: show user move immediately
    const newBoard = board.map((r) => [...r]);
    newBoard[row][col] = "X";
    setBoard(newBoard);
    setThinking(true);
    setError(null);
    setAgentMove(null);

    try {
      const data = await makeTicTacToeMove(gameId, row, col);
      setBoard(data.board);
      setStatus(data.status);
      setWinner(data.winner);
      setWinningLine(data.winning_line);
      if (data.agent_move) {
        setAgentMove(data.agent_move);
      }
    } catch (e) {
      // Revert optimistic update
      newBoard[row][col] = "";
      setBoard(newBoard);
      setError(e.message);
    } finally {
      setThinking(false);
    }
  }

  async function loadHistory() {
    try {
      const data = await getTicTacToeHistory();
      setHistory(data);
      setShowHistory(true);
    } catch (e) {
      setError(e.message);
    }
  }

  function isWinningCell(row, col) {
    if (!winningLine) return false;
    return winningLine.some(([r, c]) => r === row && c === col);
  }

  const displayStatus = thinking ? "thinking" : status;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="bg-white dark:bg-gray-800 rounded-2xl shadow-2xl w-full max-w-md mx-4">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b dark:border-gray-700">
          <div>
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Tic Tac Toe</h2>
            <p className="text-sm text-gray-500 dark:text-gray-400">Play against AI (Gemini)</p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => showHistory ? setShowHistory(false) : loadHistory()}
              className="text-sm text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
            >
              {showHistory ? "Game" : "History"}
            </button>
            <button
              onClick={onClose}
              className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
        </div>

        {showHistory ? (
          /* History View */
          <div className="px-6 py-4 max-h-96 overflow-y-auto">
            {history.length === 0 ? (
              <p className="text-sm text-gray-500 text-center py-8">No games played yet</p>
            ) : (
              <div className="space-y-2">
                {history.map((g) => (
                  <div
                    key={g.game_id}
                    className="flex items-center justify-between px-3 py-2 rounded-lg bg-gray-50 dark:bg-gray-700"
                  >
                    <span className="text-sm text-gray-600 dark:text-gray-300">
                      {new Date(g.created_at).toLocaleDateString()}
                    </span>
                    <span
                      className={`text-sm font-medium ${
                        g.status === "user_wins"
                          ? "text-green-600"
                          : g.status === "agent_wins"
                          ? "text-red-600"
                          : g.status === "draw"
                          ? "text-yellow-600"
                          : "text-gray-500"
                      }`}
                    >
                      {g.status === "user_wins"
                        ? "Won"
                        : g.status === "agent_wins"
                        ? "Lost"
                        : g.status === "draw"
                        ? "Draw"
                        : "In Progress"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          /* Game View */
          <div className="px-6 py-6">
            {/* Status */}
            <div className="text-center mb-6">
              <p className={`text-lg font-semibold ${STATUS_COLORS[displayStatus] || "text-gray-600"}`}>
                {STATUS_LABELS[displayStatus] || status}
              </p>
              {thinking && (
                <div className="flex items-center justify-center gap-1 mt-2">
                  <span className="w-2 h-2 bg-purple-500 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                  <span className="w-2 h-2 bg-purple-500 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                  <span className="w-2 h-2 bg-purple-500 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                </div>
              )}
            </div>

            {/* Board */}
            <div className="grid grid-cols-3 gap-2 max-w-64 mx-auto">
              {board.map((row, ri) =>
                row.map((cell, ci) => (
                  <button
                    key={`${ri}-${ci}`}
                    onClick={() => handleCellClick(ri, ci)}
                    disabled={cell !== "" || status !== "in_progress" || thinking}
                    className={`
                      aspect-square rounded-xl text-3xl font-bold
                      flex items-center justify-center
                      transition-all duration-200
                      ${isWinningCell(ri, ci)
                        ? "bg-green-100 dark:bg-green-900/40 ring-2 ring-green-500"
                        : agentMove && agentMove.row === ri && agentMove.col === ci
                        ? "bg-orange-50 dark:bg-orange-900/20"
                        : "bg-gray-100 dark:bg-gray-700"
                      }
                      ${cell === "" && status === "in_progress" && !thinking
                        ? "hover:bg-blue-50 dark:hover:bg-blue-900/30 cursor-pointer hover:scale-105"
                        : "cursor-default"
                      }
                    `}
                  >
                    {cell === "X" && (
                      <span className="text-blue-600 dark:text-blue-400">X</span>
                    )}
                    {cell === "O" && (
                      <span className="text-red-500 dark:text-red-400">O</span>
                    )}
                  </button>
                ))
              )}
            </div>

            {/* Legend */}
            <div className="flex items-center justify-center gap-6 mt-4 text-sm text-gray-500 dark:text-gray-400">
              <span><span className="text-blue-600 font-bold">X</span> = You</span>
              <span><span className="text-red-500 font-bold">O</span> = AI</span>
            </div>

            {/* Error */}
            {error && (
              <div className="mt-4 px-3 py-2 bg-red-50 dark:bg-red-900/20 rounded-lg text-sm text-red-600 dark:text-red-400 text-center">
                {error}
              </div>
            )}

            {/* New Game button */}
            <div className="mt-6 text-center">
              <button
                onClick={startGame}
                className="px-6 py-2 bg-blue-600 text-white text-sm font-medium rounded-xl hover:bg-blue-700 transition-colors"
              >
                New Game
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
