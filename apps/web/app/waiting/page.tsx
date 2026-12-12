"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { CaptionView } from "@/components/CaptionView";
import { Card } from "@/components/Card";
import { useRealtime } from "@/lib/realtime";

export default function WaitingRoomPage() {
  const router = useRouter();
  const [classroomId, setClassroomId] = useState("");
  const [course, setCourse] = useState("");
  const [topic, setTopic] = useState("");
  const realtime = useRealtime(classroomId, Boolean(classroomId));

  useEffect(() => {
    const id = sessionStorage.getItem("classbridge:classroom-id");
    const participantToken = sessionStorage.getItem(
      "classbridge:participant-token",
    );
    if (!id || !participantToken) {
      router.replace("/join");
      return;
    }
    setClassroomId(id);
    setCourse(sessionStorage.getItem("classbridge:course") ?? "");
    setTopic(sessionStorage.getItem("classbridge:topic") ?? "");
  }, [router]);

  function leave() {
    sessionStorage.removeItem("classbridge:participant-token");
    sessionStorage.removeItem("classbridge:join-code");
    sessionStorage.removeItem("classbridge:classroom-id");
    sessionStorage.removeItem(`classbridge:last-seq:${classroomId}`);
    router.push("/join");
  }

  const connectionLabel = {
    connected: "Connected",
    reconnecting: "Reconnecting",
    offline: "Offline",
  }[realtime.connection];

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl items-center justify-center p-6">
      <Card className="max-w-3xl">
        <Link href="/" className="font-medium">
          ← Home
        </Link>
        <h1 className="mb-4 mt-4 text-3xl font-bold">Your classroom</h1>
        <p className="text-xl font-semibold">{course}</p>
        <p className="mb-4">Topic: {topic}</p>
        <p
          className="mb-5 inline-flex min-h-11 items-center gap-2 rounded border border-slate-700 px-3 font-semibold text-slate-950"
          role="status"
          aria-label={`Connection status: ${connectionLabel}`}
        >
          <span
            aria-hidden="true"
            className={`h-3 w-3 rounded-full ${
              realtime.connection === "connected"
                ? "bg-green-700"
                : realtime.connection === "reconnecting"
                  ? "bg-amber-700"
                  : "bg-red-800"
            }`}
          />
          {connectionLabel}
        </p>
        {realtime.connection === "offline" && (
          <Alert>
            The live connection is offline. We’ll retry automatically; your
            transcript will be recovered when the connection returns.
          </Alert>
        )}
        {realtime.status === "waiting" && (
          <p className="rounded-md bg-sky-50 p-4 text-slate-950" role="status">
            You’re connected. Please wait for your lecturer to begin.
          </p>
        )}
        {realtime.status === "in_progress" && (
          <section className="mt-5 grid gap-3" aria-labelledby="live-heading">
            <h2 id="live-heading" className="text-2xl font-bold">
              Live captions
            </h2>
            <CaptionView finals={realtime.finals} partial={realtime.partial} />
          </section>
        )}
        {realtime.status === "ended" && (
          <p className="my-4 rounded-md bg-sky-50 p-4 font-semibold text-slate-950">
            This session has ended. The transcript above is available to review.
          </p>
        )}
        <div className="mt-5 flex gap-3">
          {realtime.connection === "offline" && (
            <Button variant="secondary" onClick={realtime.reconnect}>
              Reconnect now
            </Button>
          )}
          <Button variant="secondary" onClick={leave}>
            Leave classroom
          </Button>
        </div>
      </Card>
    </main>
  );
}
