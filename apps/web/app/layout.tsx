import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ClassBridge AI",
  description:
    "Accessible classroom learning support that supplements interpreters and accommodations.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
