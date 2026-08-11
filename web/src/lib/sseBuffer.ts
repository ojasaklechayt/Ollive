export interface SseEvent {
  eventType: string;
  data: string;
}

/**
 * Splits buffer on blank-line boundaries (SSE event separators).
 * Returns all complete events and the remaining incomplete data
 * so callers can prepend it to the next chunk.
 */
export function extractCompleteEvents(buffer: string): { events: SseEvent[]; remaining: string } {
  const events: SseEvent[] = [];
  const blocks = buffer.split(/\n\n/);
  // Last element is either empty (buffer ended with \n\n) or an incomplete block
  const remaining = blocks.pop() ?? "";

  for (const block of blocks) {
    if (!block.trim()) continue;
    let eventType = "";
    let data = "";
    for (const line of block.split("\n")) {
      if (line.startsWith("event: ")) {
        eventType = line.slice(7).trim();
      } else if (line.startsWith("data: ")) {
        data = line.slice(6).trim();
      }
    }
    if (eventType !== "" || data !== "") {
      events.push({ eventType, data });
    }
  }

  return { events, remaining };
}
