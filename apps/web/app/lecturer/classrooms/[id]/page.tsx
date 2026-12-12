"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import type { components } from "@classbridge/shared-types";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { CaptionView } from "@/components/CaptionView";
import { apiRequest } from "@/lib/api";
import { useRealtime } from "@/lib/realtime";

type Classroom = components["schemas"]["ClassroomResponse"];

export default function ClassroomReadyPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [classroom, setClassroom] = useState<Classroom | null>(null);
  const [error, setError] = useState("");
  const [actionLoading, setActionLoading] = useState(false);
  const [joinUrl, setJoinUrl] = useState("");
  const realtime = useRealtime(
    classroom?.id ?? "",
    classroom !== null,
    classroom?.status ?? "waiting",
  );

  useEffect(() => {
    apiRequest<Classroom>(`/classrooms/${params.id}`)
      .then(setClassroom)
      .catch((cause: unknown) => {
        if (cause instanceof Error && cause.message === "Please log in.")
          router.push("/login");
        else
          setError(
            cause instanceof Error
              ? cause.message
              : "Unable to load classroom.",
          );
      });
  }, [params.id, router]);

  useEffect(() => {
    if (classroom && typeof window !== "undefined") {
      setJoinUrl(`${window.location.origin}/join?code=${classroom.join_code}`);
    }
  }, [classroom]);

  async function transition(action: "start" | "end") {
    if (!classroom) return;
    setError("");
    setActionLoading(true);
    try {
      await apiRequest(`/realtime/classrooms/${classroom.id}/${action}`, {
        method: "POST",
      });
      setClassroom((current) =>
        current
          ? {
              ...current,
              status: action === "start" ? "in_progress" : "ended",
            }
          : current,
      );
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : `Unable to ${action} session.`,
      );
    } finally {
      setActionLoading(false);
    }
  }

  async function logout() {
    try {
      await apiRequest<void>("/auth/logout", { method: "POST" });
      router.push("/");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign out.");
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl items-center justify-center p-6">
      <Card>
        <Link href="/" className="font-medium">
          ← Home
        </Link>
        <h1 className="mb-4 mt-4 text-3xl font-bold">Classroom ready</h1>
        {!classroom && !error && <p role="status">Loading classroom…</p>}
        {error && <Alert>{error}</Alert>}
        {classroom && (
          <div className="grid gap-4">
            <p className="text-lg">
              {classroom.course}: {classroom.topic}
            </p>
            <p>Duration: {classroom.duration_minutes} minutes</p>
            <div className="rounded-lg bg-sky-50 p-5 text-center">
              <p className="font-medium">Share this join code with students</p>
              <p
                aria-label={`Join code ${classroom.join_code}`}
                className="my-2 text-4xl font-bold tracking-[0.25em] text-slate-950"
              >
                {classroom.join_code}
              </p>
              <p>Status: {classroom.status}</p>
            </div>
            <p className="font-semibold" role="status">
              {realtime.participantsCount} students connected
            </p>
            {joinUrl && (
              <div className="flex flex-col items-center gap-2">
                <p>Scan to join this classroom</p>
                <QRCodeSVG
                  value={joinUrl}
                  size={180}
                  level="M"
                  title={`Join ${classroom.course} classroom`}
                />
                <Link href={`/join?code=${classroom.join_code}`}>
                  {joinUrl}
                </Link>
              </div>
            )}
            <div className="flex flex-wrap gap-3">
              {classroom.status === "waiting" && (
                <Button
                  disabled={actionLoading}
                  onClick={() => void transition("start")}
                >
                  {actionLoading ? "Starting…" : "Start session"}
                </Button>
              )}
              {classroom.status === "in_progress" && (
                <Button
                  disabled={actionLoading}
                  onClick={() => void transition("end")}
                >
                  {actionLoading ? "Ending…" : "End session"}
                </Button>
              )}
            </div>
            {classroom.status !== "waiting" && (
              <CaptionView
                finals={realtime.finals}
                partial={realtime.partial}
              />
            )}
            <Button variant="secondary" onClick={logout}>
              Sign out
            </Button>
          </div>
        )}
      </Card>
    </main>
  );
}
