"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import type { components } from "@classbridge/shared-types";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Input } from "@/components/Input";
import { apiRequest } from "@/lib/api";

type JoinResult = components["schemas"]["StudentJoinResponse"];

export default function StudentJoinPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [prefillCode, setPrefillCode] = useState("");

  useEffect(() => {
    const code = new URLSearchParams(window.location.search).get("code");
    if (code) setPrefillCode(code.toUpperCase().slice(0, 6));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const result = await apiRequest<JoinResult>("/participants/join", {
        method: "POST",
        body: JSON.stringify({
          join_code: String(form.get("join_code")).toUpperCase(),
          display_name: form.get("display_name"),
        }),
      });
      sessionStorage.setItem(
        "classbridge:participant-token",
        result.participant_token,
      );
      sessionStorage.setItem(
        "classbridge:join-code",
        result.classroom.join_code,
      );
      sessionStorage.setItem(
        "classbridge:classroom-id",
        result.classroom.classroom_id,
      );
      sessionStorage.setItem("classbridge:course", result.classroom.course);
      sessionStorage.setItem("classbridge:topic", result.classroom.topic);
      router.push("/waiting");
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Unable to join classroom.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl items-center justify-center p-6">
      <Card>
        <Link href="/" className="font-medium">
          ← Home
        </Link>
        <h1 className="mb-2 mt-4 text-3xl font-bold">Join a classroom</h1>
        <p className="mb-6 text-slate-800">
          Enter the code shared by your lecturer.
        </p>
        <form className="grid gap-4" onSubmit={submit}>
          <Input
            label="Six-character join code"
            name="join_code"
            autoCapitalize="characters"
            value={prefillCode}
            onChange={(event) =>
              setPrefillCode(event.target.value.toUpperCase())
            }
            minLength={6}
            maxLength={6}
            required
          />
          <Input
            label="Name to display"
            name="display_name"
            maxLength={80}
            autoComplete="nickname"
            required
          />
          {error && <Alert>{error}</Alert>}
          <Button disabled={loading} type="submit">
            {loading ? "Joining…" : "Join classroom"}
          </Button>
        </form>
      </Card>
    </main>
  );
}
