import Link from "next/link";
import { Card } from "@/components/Card";

export default function HomePage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col justify-center gap-8 p-6">
      <header className="max-w-2xl">
        <p className="font-semibold text-sky-900">ClassBridge AI</p>
        <h1 className="mt-2 text-4xl font-bold text-slate-950">
          Learning support that brings everyone into the classroom.
        </h1>
        <p className="mt-4 text-lg text-slate-800">
          ClassBridge AI supplements interpreters and accommodations. It does
          not replace them.
        </p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <h2 className="text-2xl font-bold">I’m teaching</h2>
          <p className="my-3 text-slate-800">
            Sign in or register to create a classroom and share its join code.
          </p>
          <Link
            className="inline-flex min-h-11 items-center rounded-md bg-sky-800 px-4 py-2 font-semibold text-white hover:bg-sky-900"
            href="/login"
          >
            Lecturer sign in
          </Link>
        </Card>
        <Card>
          <h2 className="text-2xl font-bold">I’m a student</h2>
          <p className="my-3 text-slate-800">
            Enter the six-character code from your lecturer to join.
          </p>
          <Link
            className="inline-flex min-h-11 items-center rounded-md border border-slate-700 px-4 py-2 font-semibold text-slate-950 hover:bg-slate-100"
            href="/join"
          >
            Join a classroom
          </Link>
        </Card>
      </div>
    </main>
  );
}
