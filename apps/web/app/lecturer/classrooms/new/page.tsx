"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import type { components } from "@classbridge/shared-types";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Input } from "@/components/Input";
import { apiRequest } from "@/lib/api";

type Classroom = components["schemas"]["ClassroomResponse"];

export default function CreateClassroomPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const classroom = await apiRequest<Classroom>("/classrooms", {
        method: "POST",
        body: JSON.stringify({
          course: form.get("course"),
          topic: form.get("topic"),
          duration_minutes: Number(form.get("duration_minutes")),
        }),
      });
      router.push(`/lecturer/classrooms/${classroom.id}`);
    } catch (cause) {
      if (cause instanceof Error && cause.message === "Please log in.") {
        router.push("/login");
      } else {
        setError(
          cause instanceof Error
            ? cause.message
            : "Unable to create classroom.",
        );
      }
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
        <h1 className="mb-6 mt-4 text-3xl font-bold">Create a classroom</h1>
        <form className="grid gap-4" onSubmit={submit}>
          <Input label="Course" name="course" maxLength={160} required />
          <Input label="Topic" name="topic" maxLength={240} required />
          <Input
            label="Duration in minutes"
            name="duration_minutes"
            type="number"
            min={1}
            max={600}
            required
          />
          {error && <Alert>{error}</Alert>}
          <Button disabled={loading} type="submit">
            {loading ? "Creating classroom…" : "Create classroom"}
          </Button>
        </form>
      </Card>
    </main>
  );
}
