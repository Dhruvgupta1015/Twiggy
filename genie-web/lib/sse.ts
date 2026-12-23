import { API_BASE, ApiError } from "./api";

export type GenieEvent =
  | { type: "tool_call"; name: string; args: Record<string, unknown> }
  | { type: "tool_result"; name: string; ok: boolean; result: { ok: boolean; data?: unknown; error?: { code: string; message: string } } }
  | { type: "message"; text: string }
  | { type: "error"; code: string; message: string }
  | { type: "done"; turn_id: string | null; tool_calls: number };

/** Sends one chat message and calls onEvent for every server-sent event as it arrives. */
export async function streamChat(
  token: string,
  conversationId: string,
  message: string,
  onEvent: (event: GenieEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_BASE}/api/genie/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ conversation_id: conversationId, message }),
    signal,
  });

  if (!response.ok || !response.body) {
    let code = "http_error";
    let text = `Request failed (${response.status}).`;
    try {
      const body = (await response.json()) as { error?: { code: string; message: string } };
      if (body.error) {
        code = body.error.code;
        text = body.error.message;
      }
    } catch {
      // keep the generic message
    }
    throw new ApiError(response.status, code, text);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      for (const line of frame.split("\n")) {
        if (line.startsWith("data: ")) {
          onEvent(JSON.parse(line.slice(6)) as GenieEvent);
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}
