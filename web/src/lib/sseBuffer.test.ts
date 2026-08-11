import { describe, expect, it } from "vitest";
import { extractCompleteEvents } from "./sseBuffer";

describe("extractCompleteEvents", () => {
  it("(a) reassembles a data: line split across two reads with no token loss", () => {
    // First read ends in the middle of the JSON value
    const chunk1 = 'event: chunk\ndata: {"del';
    const chunk2 = 'ta": "hello"}\n\n';

    const { events: e1, remaining: r1 } = extractCompleteEvents(chunk1);
    expect(e1).toHaveLength(0);
    // r1 carries the incomplete block forward
    expect(r1).toBe(chunk1);

    const { events: e2, remaining: r2 } = extractCompleteEvents(r1 + chunk2);
    expect(e2).toHaveLength(1);
    expect(e2[0].eventType).toBe("chunk");
    expect(JSON.parse(e2[0].data)).toEqual({ delta: "hello" });
    expect(r2).toBe("");
  });

  it("(b) processes multiple events arriving in one read in order", () => {
    const chunk = [
      'event: chunk\ndata: {"delta":"hello"}\n\n',
      'event: chunk\ndata: {"delta":" world"}\n\n',
      "event: done\ndata: {}\n\n",
    ].join("");

    const { events, remaining } = extractCompleteEvents(chunk);
    expect(events).toHaveLength(3);
    expect(events[0].eventType).toBe("chunk");
    expect(JSON.parse(events[0].data)).toEqual({ delta: "hello" });
    expect(events[1].eventType).toBe("chunk");
    expect(JSON.parse(events[1].data)).toEqual({ delta: " world" });
    expect(events[2].eventType).toBe("done");
    expect(remaining).toBe("");
  });
});
