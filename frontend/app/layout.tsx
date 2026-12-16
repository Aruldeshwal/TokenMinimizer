import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "TokenMinimizer — Cloud & AI FinOps",
  description:
    "Unified AWS CUR 2.0, telemetry, and AI gateway spend optimization and governance console.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-bg font-sans text-text-primary antialiased">
        {children}
      </body>
    </html>
  );
}
