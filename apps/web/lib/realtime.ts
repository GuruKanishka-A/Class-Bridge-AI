"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { components } from "@classbridge/shared-types";
import { apiRequest } from "@/lib/api";

type ServerEvent = components["schemas"]["RealtimeServerEvent"];
type CaptionFinal = components["schemas"]["CaptionFinalEvent"];
type SessionStatus = "waiting" | "in_progress" | "ended";
type ConnectionStatus = "connected" | "reconnecting" | "offline";

const HEARTBEAT_INTERVAL_MS = Number(
  process.env.NEXT_PUBLIC_WS_HEARTBEAT_MS ?? "15000",
);
const MAX_RECONNECT_DELAY_MS = 30_000;

function websocketBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_WS_BASE_URL) {
    return process.env.NEXT_PUBLIC_WS_BASE_URL;
  }
  const apiOrigin =
    process.env.NEXT_PUBLIC_API_BASE_URL ?? window.location.origin;
  return `${apiOrigin.replace(/^http/, "ws")}/api/v1/realtime/ws`;
}

export function useRealtime(
  classroomId: string,
  enabled: boolean,
  initialStatus: SessionStatus = "waiting",
) {
  const [connection, setConnection] = useState<ConnectionStatus>("offline");
  const [status, setStatus] = useState<SessionStatus>(initialStatus);
  const [finals, setFinals] = useState<CaptionFinal[]>([]);
  const [partial, setPartial] = useState("");
  const [participantsCount, setParticipantsCount] = useState(0);
  const [socketRevision, setSocketRevision] = useState(0);
  const cursor = useRef<number | null>(null);
  const pending = useRef<Map<number, CaptionFinal>>(new Map());
  const socketRef = useRef<WebSocket | null>(null);
  const stopped = useRef(false);
  const ended = useRef(false);
  const sendResume = useCallback(() => {
    const socket = socketRef.current;
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(
        JSON.stringify({
          type: "resume",
          last_seen_seq: cursor.current,
        }),
      );
    }
  }, []);

  const addFinal = useCallback(
    (event: CaptionFinal) => {
      if (cursor.current === null) cursor.current = event.seq - 1;
      if (event.seq <= cursor.current) return;
      if (event.seq > cursor.current + 1) {
        pending.current.set(event.seq, event);
        sendResume();
        return;
      }
      const accepted: CaptionFinal[] = [event];
      cursor.current = event.seq;
      while (pending.current.has(cursor.current + 1)) {
        const next = pending.current.get(cursor.current + 1);
        pending.current.delete(cursor.current + 1);
        if (next) {
          accepted.push(next);
          cursor.current = next.seq;
        }
      }
      if (typeof window !== "undefined") {
        window.sessionStorage.setItem(
          `classbridge:last-seq:${classroomId}`,
          String(cursor.current),
        );
      }
      setFinals((previous) => {
        const all = new Map(previous.map((item) => [item.seq, item]));
        for (const final of accepted) all.set(final.seq, final);
        return Array.from(all.values()).sort(
          (left, right) => left.seq - right.seq,
        );
      });
      setPartial("");
    },
    [classroomId, sendResume],
  );

  useEffect(() => {
    if (!enabled || !classroomId) {
      setConnection("offline");
      return;
    }
    stopped.current = false;
    ended.current = false;
    const storedCursor = window.sessionStorage.getItem(
      `classbridge:last-seq:${classroomId}`,
    );
    cursor.current = storedCursor === null ? null : Number(storedCursor);
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let heartbeatTimer: ReturnType<typeof setInterval> | undefined;
    let attempts = 0;

    async function connect() {
      if (stopped.current || ended.current) return;
      setConnection("reconnecting");
      let socket: WebSocket | null = null;
      try {
        const ticketResponse = await apiRequest<
          components["schemas"]["TicketResponse"]
        >("/realtime/ticket", {
          method: "POST",
          body: JSON.stringify({ classroom_id: classroomId }),
        });
        if (stopped.current) return;
        const url = new URL(websocketBaseUrl());
        url.searchParams.set("ticket", ticketResponse.ticket);
        socket = new WebSocket(url);
        socketRef.current = socket;
        socket.onopen = () => {
          attempts = 0;
          setConnection("connected");
          socket?.send(
            JSON.stringify({
              type: "resume",
              last_seen_seq: cursor.current,
            }),
          );
          heartbeatTimer = setInterval(() => {
            if (socket?.readyState === WebSocket.OPEN) {
              socket.send(JSON.stringify({ type: "heartbeat" }));
            }
          }, HEARTBEAT_INTERVAL_MS);
        };
        socket.onmessage = (message) => {
          let event: ServerEvent;
          try {
            event = JSON.parse(message.data) as ServerEvent;
          } catch {
            return;
          }
          if (event.version !== 1) return;
          switch (event.type) {
            case "session.started":
              setStatus("in_progress");
              break;
            case "session.ended":
              ended.current = true;
              setStatus("ended");
              setPartial("");
              break;
            case "caption.partial":
              setPartial(event.text);
              break;
            case "caption.final":
              addFinal(event);
              break;
            case "participants.count":
              setParticipantsCount(event.count);
              break;
          }
        };
        socket.onclose = () => {
          if (heartbeatTimer) clearInterval(heartbeatTimer);
          if (socketRef.current === socket) socketRef.current = null;
          if (stopped.current || ended.current) {
            setConnection("offline");
            return;
          }
          setConnection(attempts >= 6 ? "offline" : "reconnecting");
          const base = Math.min(MAX_RECONNECT_DELAY_MS, 500 * 2 ** attempts);
          attempts += 1;
          const delay = base * (0.8 + Math.random() * 0.4);
          reconnectTimer = setTimeout(() => void connect(), delay);
        };
        socket.onerror = () => socket?.close();
      } catch {
        if (stopped.current) return;
        setConnection("offline");
        const base = Math.min(MAX_RECONNECT_DELAY_MS, 500 * 2 ** attempts);
        attempts += 1;
        reconnectTimer = setTimeout(
          () => void connect(),
          base * (0.8 + Math.random() * 0.4),
        );
      }
    }

    void connect();
    return () => {
      stopped.current = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (heartbeatTimer) clearInterval(heartbeatTimer);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [addFinal, classroomId, enabled, socketRevision]);

  const reconnect = useCallback(() => {
    ended.current = false;
    setSocketRevision((revision) => revision + 1);
  }, []);

  const orderedFinals = useMemo(
    () => [...finals].sort((left, right) => left.seq - right.seq),
    [finals],
  );
  return {
    connection,
    status,
    finals: orderedFinals,
    partial,
    participantsCount,
    reconnect,
    lastSequence: cursor.current,
  };
}
